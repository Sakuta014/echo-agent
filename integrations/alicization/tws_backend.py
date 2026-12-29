"""Alicization schedules F/A; Echo supplies independent cloud streams and playback feedback."""
import sys
from time import monotonic
from contextlib import aclosing
from pathlib import Path

from packages.harness.agent import StreamingHarness
from packages.talker.text import Talker

SOURCE = Path(__file__).resolve().parents[2] / "vendor/Alicization/src"
if not (SOURCE / "alicization/brain/tws").is_dir():
    raise ImportError("Run git submodule update --init vendor/Alicization")
if str(SOURCE) not in sys.path:
    sys.path.insert(0, str(SOURCE))

from alicization.brain.tws import PlaybackMonitor, StreamPiece, TurnContext, TwsConfig, TwsTurnEngine
from alicization.brain.tws.pace import estimate_tokens
from alicization.brain.tws.spoken import SpokenPipeline


class CloudStreams:
    def __init__(self, http, emit, publish):
        self.publish = publish
        self.final_started = False
        self.harness = StreamingHarness(http)
        self.talker = Talker(http)
        self.emit = emit
        self.reported = set()

    async def first_text(self, role, started, text):
        if role not in self.reported and text.strip():
            self.reported.add(role)
            await self.emit("latency", role=role, ms=round((monotonic() - started) * 1000))

    async def stream_think(self, ctx, **kwargs):
        await self.emit("tws", phase="harness.start")
        started = monotonic()
        async with aclosing(self.harness.formulate(ctx.messages[-1]["content"], ctx.messages[:-1])) as stream:
            async for delta in stream:
                await self.first_text("harness", started, delta)
                yield StreamPiece(reasoning=delta, reasoning_tokens=max(1, estimate_tokens(delta)))
        await self.emit("tws", phase="harness.done")
        # No direct answer on F. An empty direct continuation forces the engine
        # through the final Talker path even for a one-word question.
        yield StreamPiece(think_closed=True, finish_reason="stop")

    async def stream_speak(self, ctx, *, kind, thought, spoken, **kwargs):
        if kind not in ("think", "final"):
            raise RuntimeError("仅支持 Think-First")
        await self.emit("tws", phase="talker."+kind)
        started = monotonic()
        # Speculative text may still be discarded by the engine. Only stream
        # irrevocable final generation directly, through its spoken-text filters.
        pipeline = None
        if kind == "final":
            self.final_started = True
            pipeline = SpokenPipeline(lang=ctx.lang)
        response = self.talker.speak(ctx.messages[-1]["content"], thought, spoken, kind == "final", ctx.messages[:-1])
        async with aclosing(response) as stream:
            async for text in stream:
                await self.first_text("talker", started, text)
                if pipeline:
                    await self.publish(pipeline.push(text))
                yield StreamPiece(text=text, text_tokens=max(1, estimate_tokens(text)))
        if pipeline:
            await self.publish(pipeline.seal(drop_partial_tool=True))
        yield StreamPiece(finish_reason="stop")

    async def probe_once(self, *args, **kwargs):
        raise RuntimeError("未启用额外校验模型")
