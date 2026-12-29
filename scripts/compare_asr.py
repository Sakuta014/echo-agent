"""Billed ASR comparison. Use synthetic Chinese speech and no microphone data."""
import asyncio
import subprocess
import time
from unittest.mock import patch

import aiohttp

from packages.asr.providers.volc import client
from packages.asr.providers.volc.continuous import ContinuousASR
from packages.tts.providers.breeze.client import BreezeTTS


async def sample(tts, text):
    raw = b"".join([part async for part in tts.stream(text)])
    pcm = subprocess.check_output([
        "ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", "24000", "-i", "-",
        "-ar", "16000", "-f", "s16le", "-",
    ], input=raw)
    return pcm + bytes(16384)  # 512 ms of trailing silence


async def measure(asr, audio):
    start = time.monotonic()
    first = stop = None

    async def chunks():
        nonlocal stop
        for pos in range(0, len(audio), 5120):
            packet = audio[pos:pos + 5120]
            yield packet
            await asyncio.sleep(max(0, start + (pos + len(packet)) / 32000 - time.monotonic()))
        stop = time.monotonic()

    async def partial(text):
        nonlocal first
        if text and first is None:
            first = time.monotonic()

    # Browser sends in real time even while the provider handshake is pending.
    queue = asyncio.Queue()

    async def feed():
        async for part in chunks():
            await queue.put(part)
        await queue.put(None)

    async def read():
        while (part := await queue.get()) is not None:
            yield part

    async with asyncio.TaskGroup() as group:
        group.create_task(feed())
        transcript = await asr.recognize(read(), partial)
        end = time.monotonic()
    if not transcript or first is None:
        raise RuntimeError("No ASR result")
    print(f"first={(first-start)*1000:.0f}ms  after_stop={(end-stop)*1000:.0f}ms  {transcript}")
    return transcript


async def main():
    async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(connect=10)) as http:
        tts = BreezeTTS(http)
        try:
            samples = [await sample(tts, text) for text in ("你好。", "中国的首都是哪里？")]
        finally:
            await tts.close()
        print("Per turn")
        for audio in samples:
            await measure(client.VolcASR(http), audio)
        print("Continuous, with 2.5 s pre-roll")
        live = ContinuousASR(http)
        with patch.object(client, "headers", wraps=client.headers) as handshakes:
            try:
                live.warm()
                await asyncio.sleep(2.5)
                for audio in samples:
                    await measure(live, audio)
                    await asyncio.sleep(1)
                print("ASR handshakes:", handshakes.call_count)
            finally:
                await live.close()


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(), 90))
