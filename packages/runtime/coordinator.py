import asyncio
import aiohttp

from packages.diagnostics import current
from packages.asr.registry import make_asr
from packages.llm.registry import role_config
from packages.llm.providers.volc.client import BASE as ARK
from packages.llm.providers.openai_compatible.client import progress
from packages.tts.registry import make_tts
from packages.runtime.tws.think_first import SynthesisError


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


async def turn(ws, http, start, queue, flow, session, trace=None):
    stage = "input"

    # Each turn runs in its own asyncio task. Children inherit this trace.
    current.set(trace)

    async def audio(pcm):
        first = trace and trace.mark("pcm")
        await ws.send_bytes(pcm)
        if first:
            await emit("timeline", times=trace.snapshot())

    async def emit(kind, **data):
        if trace:
            if kind == "tws":
                trace.mark(data["phase"])
            elif kind == "latency":
                trace.mark(data["role"] + ".first")
            elif kind in ("transcript", "reply", "tts"):
                trace.mark(kind)
            elif kind in ("done", "error"):
                data["times"] = trace.snapshot()
        await ws.send_json({"type": kind, **data})

    if session.trace:
        progress.set(lambda phase: emit("transport", phase=phase))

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
            session.preconnect(http)
            stage = "tts"
            session.synthesizer(http).warm()
            stage = "asr"
            await emit(stage)
            asr = make_asr(http)
            async with asyncio.timeout(85):
                text = (await asr.recognize(chunks(), lambda s: emit("partial", text=s))).strip()
        if not text or len(text) > 2000:
            raise ValueError("未识别到语音或输入超过 2000 字")
        await emit("transcript", text=text)
        stage = "tts"
        tts = session.synthesizer(http)
        tts.warm()
        if mode != "preview":
            stage = "tws"
            await emit("llm")
            async with asyncio.timeout(120):
                await flow.run(http, text, emit, tts, audio, history)
        else:
            stage = "tts"
            if len(text) > 1000:
                raise ValueError("超过单次合成的 1000 字限制")
            await emit(stage, rate=tts.rate)
            sent = False
            async for pcm in tts.stream(text):
                await audio(pcm)
                sent = True
            if not sent:
                raise RuntimeError("空音频")
        await emit("done")
    except Exception as exc:
        if isinstance(exc, SynthesisError):
            stage, exc = "tts", exc.__cause__
        if not ws.closed:
            message = type(exc).__name__
            if isinstance(exc, aiohttp.ClientResponseError) and stage == "tts" and exc.status == 401:
                message = "HTTP 401，语音合成鉴权失败，请检查 TTS 密钥"
            elif isinstance(exc, aiohttp.ClientResponseError):
                message = f"HTTP {exc.status}，请检查鉴权、资源或额度"
            elif type(exc) in (RuntimeError, ValueError):
                message = str(exc)
            elif isinstance(exc, TimeoutError):
                message = "服务超时"
            await emit("error", stage=stage, message=message)
    finally:
        if not session.persistent:
            await ws.close()


async def warm_ark(http):
    # TLS only. No credentials, prompt or generation request.
    try:
        async with http.head(ARK + "/chat/completions", allow_redirects=False,
                             timeout=aiohttp.ClientTimeout(total=3)) as response:
            await response.read()
    except (aiohttp.ClientError, TimeoutError):
        pass


class CallSession:
    def __init__(self, persistent, trace=False):
        self.persistent = persistent
        self.trace = trace
        self.warming = []
        self.tts = None

    def preconnect(self, http):
        if not self.warming and role_config("HARNESS")[0] == ARK:
            self.warming = [asyncio.create_task(warm_ark(http)) for _ in range(2)]

    def synthesizer(self, http):
        if self.tts is None:
            self.tts = make_tts(http)
        return self.tts

    async def close(self):
        for task in self.warming:
            task.cancel()
        if self.warming:
            await asyncio.gather(*self.warming, return_exceptions=True)
        if self.tts:
            await self.tts.close()
