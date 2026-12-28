import asyncio
import time

from integrations.alicization.tws_backend import CloudStreams, TurnContext, TwsConfig, TwsTurnEngine
from packages.runtime.playback import Playback


class SynthesisError(Exception):
    """Distinguish synthesis failures from concurrent model failures."""


class ThinkFirst(Playback):
    async def run(self, http, question, emit, tts, send, history=()):
        self.rate = tts.rate
        cfg = TwsConfig(enabled=True, think_mode="always", first_segment="think_first",
                        first_think_tokens=8, think_first_tokens=96, pace_tokens=20,
                        pace_max_tokens=96, max_pending_segments=1, max_segment_tokens=64)
        engine = TwsTurnEngine(CloudStreams(http, emit), cfg)
        ctx = TurnContext(messages=[*history, {"role":"user", "content":question}], lang="zh")
        queue = asyncio.Queue(maxsize=2)
        cancelled = asyncio.Event()
        parts = []

        async def clause(text, index, tokens, final):
            self.pending += 1
            self.seen = index + 1
            parts.append(text)
            await emit("reply", text="".join(parts))
            await queue.put(text)

        async def ignore(*args):
            return

        async def generate():
            await engine.run(ctx, user_text=question, monitor=self.monitor,
                             cancelled=cancelled, on_clause=clause, on_event=ignore, on_tool_call=ignore)
            if not parts:
                raise RuntimeError("Talker 未产生可播放内容")
            await queue.put(None)

        async def synthesize():
            try:
                await play_segments()
            except Exception as exc:
                raise SynthesisError() from exc

        async def play_segments():
            while (text := await queue.get()) is not None:
                if not self.sent:
                    await emit("tts", rate=self.rate)
                start = time.monotonic()
                first = True
                async for pcm in tts.stream(text):
                    if first:
                        self.lead = time.monotonic() - start
                        first = False
                    self.sent += len(pcm)//2
                    await send(pcm)
                if first:
                    raise RuntimeError("空音频")
                self.pending -= 1
                if self.monitor.has_controller_ack:
                    self.feedback(self.played)

        tasks = [asyncio.create_task(generate()), asyncio.create_task(synthesize())]
        try:
            await asyncio.gather(*tasks)
        finally:
            cancelled.set()
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
