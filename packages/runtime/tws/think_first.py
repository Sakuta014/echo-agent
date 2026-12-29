import asyncio
import time
from contextlib import aclosing

from integrations.alicization.tws_backend import CloudStreams, TurnContext, TwsConfig, TwsTurnEngine
from packages.runtime.playback import Playback


class SynthesisError(Exception):
    """Distinguish synthesis failures from concurrent model failures."""


class ThinkFirst(Playback):
    def __init__(self, device_tools=()):
        super().__init__()
        self.device_tools = device_tools

    async def run(self, http, question, emit, tts, send, history=()):
        self.rate = tts.rate
        cfg = TwsConfig(enabled=True, think_mode="always", first_segment="think_first",
                        first_think_tokens=8, think_first_tokens=96, pace_tokens=20,
                        pace_max_tokens=96, max_pending_segments=1, max_segment_tokens=64)
        ctx = TurnContext(messages=[*history, {"role":"user", "content":question}], lang="zh")
        queue = asyncio.Queue(maxsize=2)
        cancelled = asyncio.Event()
        parts = []

        async def publish(text):
            if not text or (not parts and not text.strip()):
                return
            parts.append(text)
            await emit("reply", text="".join(parts))
            await queue.put(text)

        streams = CloudStreams(http, emit, publish, self.device_tools)
        engine = TwsTurnEngine(streams, cfg)

        async def clause(text, index, tokens, final):
            self.seen = index + 1
            # Final text has already been streamed without waiting for punctuation.
            if not streams.final_started:
                await publish(text)

        async def ignore(*args):
            return

        async def generate():
            await engine.run(ctx, user_text=question, monitor=self.monitor,
                             cancelled=cancelled, on_clause=clause, on_event=ignore, on_tool_call=ignore)
            if not parts:
                raise RuntimeError("Talker 未产生可播放内容")
            await queue.put(None)

        async def chunks(first):
            yield first
            while (text := await queue.get()) is not None:
                yield text

        async def synthesize():
            first = await queue.get()
            await emit("tts", rate=self.rate)
            start = time.monotonic()
            self.pending = 1
            try:
                async with aclosing(tts.stream_input(chunks(first))) as audio:
                    async for pcm in audio:
                        if not self.sent:
                            self.lead = time.monotonic() - start
                            self.pending = 0
                        self.sent += len(pcm)//2
                        await send(pcm)
                if not self.sent:
                    raise RuntimeError("空音频")
            except Exception as exc:
                raise SynthesisError() from exc

        tasks = [asyncio.create_task(generate()), asyncio.create_task(synthesize())]
        try:
            await asyncio.gather(*tasks)
        finally:
            cancelled.set()
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
