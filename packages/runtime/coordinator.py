import asyncio
import aiohttp

from packages.asr.registry import make_asr
from packages.tts.registry import make_tts


def call_history(items):
    if not isinstance(items, list) or len(items) > 6:
        raise ValueError("通话记录过长")
    messages = []
    for pair in items:
        if (not isinstance(pair, list) or len(pair) != 2 or
                not all(isinstance(text, str) and len(text) <= 2000 for text in pair)):
            raise ValueError("通话记录格式错误")
        question, reply = pair
        messages.append({"role": "user", "content": question})
        if reply:
            messages.append({"role": "assistant", "content": reply})
    return messages


async def turn(ws, http, start, queue, flow):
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
        history = call_history(start.get("history", []))
        text = start.get("text", "").strip()
        if mode == "voice":
            stage = "asr"
            await emit(stage)
            asr = make_asr(http)
            async with asyncio.timeout(85):
                text = (await asr.recognize(chunks(), lambda s: emit("partial", text=s))).strip()
        if not text or len(text) > 2000:
            raise ValueError("未识别到语音或输入超过 2000 字")
        await emit("transcript", text=text)
        tts = make_tts(http)
        if mode != "preview":
            stage = "tws"
            await emit("llm")
            async with asyncio.timeout(120):
                await flow.run(http, text, emit, tts, ws.send_bytes, history)
        else:
            stage = "tts"
            if len(text) > 1000:
                raise ValueError("超过单次合成的 1000 字限制")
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
