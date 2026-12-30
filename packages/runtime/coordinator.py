import asyncio
import aiohttp

from packages.asr.registry import make_asr
from packages.llm.registry import role_config
from packages.llm.providers.volc.client import BASE as ARK
from packages.llm.providers.openai_compatible.client import progress
from packages.tts.registry import make_tts
from packages.runtime.tws.think_first import SynthesisError
from integrations.alicization.overlap import classify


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


class AudioInput(asyncio.Queue):
    # Legacy clients send "stop" after exactly 16 silent frames.
    trailing_ms = 512
    exhausted = False

    def __aiter__(self):
        return self

    async def __anext__(self):
        # A continuous ASR reconnect can iterate again after the stop marker.
        if self.exhausted:
            raise StopAsyncIteration
        chunk = await self.get()
        if chunk is None:
            self.exhausted = True
            raise StopAsyncIteration
        return chunk


async def recognize(http, queue, session, partial):
    # A second utterance may start before the first definite arrives. Queue
    # its audio, never overwrite the shared continuous stream's callbacks.
    async with session.asr_lock, asyncio.timeout(85):
        asr = session.asr or make_asr(http)
        return (await asr.recognize(queue, partial)).strip()


async def overlap(ws, http, queue, session, use_model):
    async def partial(text):
        decision, _ = classify(text, sustained=True, use_model=use_model)
        await ws.send_json(dict(type="overlap.partial", text=text, decision=decision))

    try:
        text = await recognize(http, queue, session, partial)
        if len(text) > 2000:
            raise ValueError()
        decision, judge = classify(text, use_model=use_model)
    except Exception:
        text, decision, judge = "", "error", None
    await ws.send_json(dict(type="overlap.final", text=text, decision=decision, judge=judge))


async def turn(ws, http, start, queue, flow, session):
    stage = "input"

    async def emit(kind, **data):
        await ws.send_json({"type": kind, **data})

    if session.trace:
        progress.set(lambda phase: emit("transport", phase=phase))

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
            text = await recognize(http, queue, session, lambda s: emit("partial", text=s))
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
        self.asr = None
        self.asr_lock = asyncio.Lock()

    def preconnect(self, http):
        if not self.warming and role_config("HARNESS")[0] == ARK:
            self.warming = [asyncio.create_task(warm_ark(http)) for _ in range(2)]

    def synthesizer(self, http):
        if self.tts is None:
            self.tts = make_tts(http)
        return self.tts

    async def close(self):
        if self.asr:
            await self.asr.close()
        for task in self.warming:
            task.cancel()
        if self.warming:
            await asyncio.gather(*self.warming, return_exceptions=True)
        if self.tts:
            await self.tts.close()
