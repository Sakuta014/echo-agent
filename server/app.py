"""One WebSocket per utterance. Closing it cancels the active cloud request."""
import asyncio
import os
import uuid
from pathlib import Path

import aiohttp
from aiohttp import web, WSMsgType

from packages.echo_harness.chat import ChatReasoner
from .providers import ASR_PROVIDERS, TTS_PROVIDERS, select

WEB = Path(__file__).resolve().parents[1] / "clients" / "web"
LIMIT = 2 * 1024 * 1024
HTTP = web.AppKey("http", aiohttp.ClientSession)


async def clients(app):
    async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=60, connect=10)) as http:
        app[HTTP] = http
        yield


@web.middleware
async def same_origin(request, handler):
    if request.path.startswith("/api/"):
        origin = request.headers.get("Origin")
        if request.url.host not in ("localhost", "127.0.0.1") or (
            origin and origin != f"{request.scheme}://{request.host}"
        ):
            raise web.HTTPForbidden()
    return await handler(request)


async def loopback(request):
    if request.content_type not in {"audio/webm", "audio/ogg", "audio/mp4", "audio/wav"}:
        raise web.HTTPUnsupportedMediaType()
    if not request.content_length or request.content_length > LIMIT:
        raise web.HTTPRequestEntityTooLarge(max_size=LIMIT, actual_size=request.content_length or 0)
    return web.Response(body=await request.read(), content_type=request.content_type,
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


async def config(request):
    return web.json_response({
        "asr": os.getenv("ASR_PROVIDER", "volc"), "tts": os.getenv("TTS_PROVIDER", "breeze"),
        "model": os.getenv("LLM_MODEL", "deepseek-flash"),
        "voice": os.getenv("BREEZE_VOICE_ID", "voc_t8fg3jzdg7yu"),
        "ready": {"asr": bool(os.getenv("VOLC_API_KEY") or
                              (os.getenv("VOLC_APP_ID") and os.getenv("VOLC_ACCESS_TOKEN"))),
                  "llm": bool(os.getenv("LLM_API_KEY") or os.getenv("DEEPSEEK_API_KEY")),
                  "tts": bool(os.getenv("TTS"))}})


async def turn(ws, http, start, queue):
    stage = "input"

    async def emit(kind, **data):
        await ws.send_json({"type": kind, **data})

    async def chunks():
        while (chunk := await queue.get()) is not None:
            yield chunk

    try:
        mode = start.get("mode")
        if mode not in ("voice", "text", "preview"):
            raise ValueError("无效模式")
        text = start.get("text", "").strip()
        if mode == "voice":
            stage = "asr"
            await emit(stage)
            asr = select("ASR", ASR_PROVIDERS, "volc", http)
            async with asyncio.timeout(85):
                text = (await asr.recognize(chunks(), lambda s: emit("partial", text=s))).strip()
        if not text or len(text) > 2000:
            raise ValueError("未识别到语音或输入超过 2000 字")
        await emit("transcript", text=text)
        if mode != "preview":
            stage = "llm"
            await emit(stage)
            text = await ChatReasoner(http).run(uuid.uuid4().hex, text)
            await emit("reply", text=text)
        stage = "tts"
        if len(text) > 1000:
            raise ValueError("超过单次合成的 1000 字限制")
        tts = select("TTS", TTS_PROVIDERS, "breeze", http)
        await emit(stage, rate=tts.rate)
        sent = False
        async for pcm in tts.stream(text):
            await ws.send_bytes(pcm)
            sent = True
        if not sent:
            raise RuntimeError("空音频")
        await emit("done")
    except Exception as exc:
        if not ws.closed:
            message = type(exc).__name__
            if isinstance(exc, aiohttp.ClientResponseError):
                message = f"HTTP {exc.status}，请检查鉴权、资源或额度"
            elif type(exc) in (RuntimeError, ValueError):
                message = str(exc)
            elif isinstance(exc, TimeoutError):
                message = "服务超时"
            await emit("error", stage=stage, message=message)
    finally:
        await ws.close()


async def voice(request):
    ws = web.WebSocketResponse(max_msg_size=16384, heartbeat=20)
    await ws.prepare(request)
    queue = asyncio.Queue(maxsize=320)
    task = None
    try:
        start = await ws.receive_json(timeout=10)
        if not isinstance(start, dict):
            raise ValueError()
        task = asyncio.create_task(turn(ws, request.app[HTTP], start, queue))
        recording = start.get("mode") == "voice"
        size = 0
        async for msg in ws:
            if recording and msg.type == WSMsgType.BINARY:
                size += len(msg.data)
                if size > 60 * 32000 or len(msg.data) % 2:
                    raise ValueError()
                queue.put_nowait(msg.data)
            elif recording and msg.type == WSMsgType.TEXT and msg.data == "stop":
                queue.put_nowait(None)
                recording = False
            else:
                break
    except (ValueError, TypeError, asyncio.QueueFull, TimeoutError):
        await ws.close(code=1008, message=b"invalid input")
    finally:
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    return ws


def create_app():
    app = web.Application(middlewares=[same_origin], client_max_size=LIMIT+1)
    app.cleanup_ctx.append(clients)

    async def page(request):
        return web.FileResponse(WEB / {"": "index.html", "loopback": "loopback.html",
                                       "mic.js": "mic.js", "app.js": "app.js"}[request.path[1:]])

    for path in ("/", "/loopback", "/mic.js", "/app.js"):
        app.router.add_get(path, page)
    app.router.add_get("/api/config", config)
    app.router.add_get("/api/turn", voice)
    app.router.add_post("/api/loopback", loopback)
    return app
