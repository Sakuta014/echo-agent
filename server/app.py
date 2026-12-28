"""One WebSocket per utterance. Closing it cancels the active cloud request."""
import asyncio
import json
from pathlib import Path

import aiohttp
from aiohttp import web, WSMsgType

from packages.asr.registry import selected_asr
from packages.llm.registry import role_config
from packages.tts.registry import selected_tts
from packages.runtime.coordinator import turn
from packages.runtime.tws.think_first import ThinkFirst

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
    base, model, key = role_config("HARNESS")
    talker_base, talker, talker_key = role_config("TALKER")
    asr_name, asr = selected_asr()
    tts_name, tts = selected_tts()
    return web.json_response({
        "asr": asr_name, "tts": tts_name, "voice": tts.voice_id(),
        "model": model, "talker": talker, "strategy": "think_first",
        "ready": {
            "asr": asr.configured(),
            "tts": tts.configured(),
            "llm": bool(base and model and key and talker_base and talker and talker_key),
        },
    })


async def voice(request):
    ws = web.WebSocketResponse(max_msg_size=16384, heartbeat=20)
    await ws.prepare(request)
    queue = asyncio.Queue(maxsize=320)
    task = None
    try:
        start = await ws.receive_json(timeout=10)
        if not isinstance(start, dict):
            raise ValueError()
        flow = ThinkFirst()
        task = asyncio.create_task(turn(ws, request.app[HTTP], start, queue, flow))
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
            elif not recording and msg.type == WSMsgType.TEXT:
                ack = json.loads(msg.data)
                if not isinstance(ack, dict) or ack.get("type") != "playback":
                    raise ValueError()
                flow.feedback(ack.get("samples"))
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
