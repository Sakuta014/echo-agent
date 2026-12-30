"""Optional persistent WebSocket per call. Closing it cancels the active cloud request."""
import asyncio
import json
from pathlib import Path

import aiohttp
from aiohttp import web, WSMsgType

from packages.tools import server_tools, tools_enabled
from packages.tools.device import Device
from packages.asr.registry import continuous_enabled, open_continuous, selected_asr
from packages.llm.registry import role_config
from packages.llm.providers.openai_compatible.client import transport_trace
from packages.tts.registry import selected_tts
from packages.runtime import smart_turn
from packages.runtime.coordinator import AudioInput, CallSession, overlap, turn
from packages.runtime.tws.think_first import ThinkFirst

WEB = Path(__file__).resolve().parents[1] / "clients" / "web"
LIMIT = 2 * 1024 * 1024
SMART = web.AppKey("smart_turn", smart_turn.SmartTurn)
HTTP = web.AppKey("http", aiohttp.ClientSession)


async def clients(app):
    model = await asyncio.to_thread(smart_turn.load)
    if model is not None:
        app[SMART] = model
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(keepalive_timeout=90),
                                     trace_configs=[transport_trace()], trust_env=True,
                                     timeout=aiohttp.ClientTimeout(total=60, connect=10)) as http:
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
        "tools_enabled": tools_enabled(),
        "server_tools": [tool.name for tool in server_tools(request.app[HTTP])],
        "smart_turn": SMART in request.app, "continuous": continuous_enabled(), "asr": asr_name, "tts": tts_name, "voice": tts.voice_id(),
        "model": model, "talker": talker, "strategy": "think_first",
        "tts_error": tts.configuration_error() if tts_name == "breeze" else None,
        "ready": {
            "asr": asr.configured(),
            "tts": tts.configured(),
            "llm": bool(base and model and key and talker_base and talker and talker_key),
        },
    })


async def score_endpoint(ws, model, check_id, pcm):
    try:
        score = await asyncio.to_thread(model.score, pcm)
        if not 0 <= score <= 1:
            score = None
    except Exception:
        score = None
    if not ws.closed:
        try:
            await ws.send_json(dict(type="endpoint.score", id=check_id, score=score))
        except ConnectionError:
            pass


async def voice(request):
    ws = web.WebSocketResponse(max_msg_size=16384, heartbeat=20)
    await ws.prepare(request)
    device = Device(ws)
    session = CallSession(request.query.get("persistent") == "1", request.query.get("trace") == "1")
    if session.persistent and request.query.get("continuous") == "1":
        session.asr = open_continuous(request.app[HTTP])
    task = probe = scoring = None
    audio = bytearray()
    recording = None
    try:
        async for msg in ws:
            if msg.type == WSMsgType.TEXT and msg.data != "stop":
                start = json.loads(msg.data)
                if not isinstance(start, dict):
                    raise ValueError()
                if start.get("type") == "endpoint.check" and recording == "voice":
                    check_id = start.get("id")
                    if type(check_id) is not int:
                        raise ValueError()
                    if SMART in request.app and audio and (not scoring or scoring.done()):
                        scoring = asyncio.create_task(score_endpoint(
                            ws, request.app[SMART], check_id, bytes(audio)))
                    else:
                        await ws.send_json(dict(type="endpoint.score", id=check_id, score=None))
                    continue
                if start.get("type") == "endpoint.stop" and recording == "voice":
                    trailing = start.get("silence_ms")
                    if type(trailing) is not int or not 0 <= trailing <= min(1024, size // 32):
                        raise ValueError()
                    queue.trailing_ms = trailing
                    queue.put_nowait(None)
                    recording = None
                    audio.clear()
                    continue
                if start.get("type") == "device.result":
                    device.resolve(start)
                    continue
                if start.get("type") == "cancel" and session.persistent:
                    for pending in (probe, task):
                        if pending:
                            pending.cancel()
                            await asyncio.gather(pending, return_exceptions=True)
                    audio.clear()
                    task = probe = None
                    recording = None
                    await ws.send_json({"type": "cancelled"})
                    continue
                if start.get("type") == "overlap" and session.persistent:
                    if not task or recording or (probe and not probe.done()):
                        raise ValueError()
                    queue = AudioInput(maxsize=400)
                    size = 0
                    recording = "overlap"
                    use_model = start.get("judge") != "rules"
                    probe = asyncio.create_task(overlap(ws, request.app[HTTP], queue, session, use_model))
                    continue
                if start.get("type") == "playback" and task and recording != "voice":
                    flow.feedback(start.get("samples"))
                    continue
                if recording or (probe and not probe.done()) or (task and (not session.persistent or not task.done())):
                    raise ValueError()
                queue = AudioInput(maxsize=400)
                audio.clear()
                flow = ThinkFirst(device.tools(start.get("device_tools", [])),
                                  speak_first=start.get("first_segment") == "speak_first",
                                  inspect_prompts=start.get("inspect_prompts") is True,
                                  serial=start.get("serial") is True)
                task = asyncio.create_task(turn(ws, request.app[HTTP], start, queue, flow, session))
                recording = "voice" if start.get("mode") == "voice" else None
                size = 0
            elif recording and msg.type == WSMsgType.BINARY:
                size += len(msg.data)
                if size > 60 * 32000 or size % 2:
                    raise ValueError()
                if recording == "voice" and SMART in request.app:
                    audio.extend(msg.data)
                    del audio[:-smart_turn.WINDOW * 2]
                queue.put_nowait(msg.data)
            elif recording and msg.type == WSMsgType.TEXT and msg.data == "stop":
                audio.clear()
                queue.put_nowait(None)
                recording = None
            else:
                raise ValueError()
    except (ValueError, TypeError, asyncio.QueueFull, TimeoutError):
        await ws.close(code=1008, message=b"invalid input")
    finally:
        try:
            for pending in (scoring, probe, task):
                if pending:
                    pending.cancel()
                    await asyncio.gather(pending, return_exceptions=True)
        finally:
            # aiohttp may cancel the handler during the peer's close handshake.
            cleanup = asyncio.create_task(session.close())
            try:
                await asyncio.shield(cleanup)
            except asyncio.CancelledError:
                await cleanup
                raise
    return ws


def create_app():
    app = web.Application(middlewares=[same_origin], client_max_size=LIMIT+1)
    app.cleanup_ctx.append(clients)

    async def page(request):
        return web.FileResponse(WEB / {"": "index.html", "loopback": "loopback.html",
                                       "endpoint.js":"endpoint.js", "mic.js": "mic.js", "app.js": "app.js",
                                       "speech.js":"speech.js", "device.js":"device.js", "trace.js":"trace.js"}[request.path[1:]])

    for path in ("/", "/loopback", "/endpoint.js", "/mic.js", "/app.js", "/speech.js", "/device.js", "/trace.js"):
        app.router.add_get(path, page)
    if (WEB / "vad").is_dir():
        app.router.add_static("/vad/", WEB / "vad")
    app.router.add_get("/api/config", config)
    app.router.add_get("/api/turn", voice)
    app.router.add_post("/api/loopback", loopback)
    return app
