"""Explicitly billed cloud check. Run with python -m scripts.smoke_voice."""
import asyncio
import subprocess
import time

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

from server.app import create_app


async def turn(client, pcm=None):
    audio = bytearray()
    expected = iter(["asr", "transcript", "llm", "reply", "tts", "done"]
                    if pcm else ["transcript", "tts", "done"])
    phases = []
    reply = ""
    async with client.ws_connect("/api/turn") as ws:
        if pcm:
            await ws.send_json({"mode": "voice"})
            for offset in range(0, len(pcm), 6400):
                await ws.send_bytes(pcm[offset:offset + 6400])
                await asyncio.sleep(.2)
            await ws.send_str("stop")
        else:
            await ws.send_json({"mode": "preview", "text": "请问，中国的首都是哪里？"})
        start = time.monotonic()
        async for msg in ws:
            if msg.type == WSMsgType.BINARY:
                if not audio:
                    print(f"First PCM after {time.monotonic() - start:.2f}s")
                audio.extend(msg.data)
                continue
            event = msg.json()
            kind = event["type"]
            if kind == "error":
                raise RuntimeError(f'{event["stage"]} failed: {event["message"]}')
            if kind == "tws":
                phases.append(event["phase"])
                print("TWS", event["phase"])
                continue
            if kind == "reply":
                previous, reply = reply, event["text"]
                if previous:
                    continue
            if kind in ("partial", "latency"):
                continue
            if kind != next(expected, None):
                raise RuntimeError(f"Unexpected event: {kind}")
            if kind == "transcript":
                print(kind, event["text"])
            if kind == "tts" and event["rate"] != 24000:
                raise RuntimeError("Expected 24 kHz audio")
            if kind == "done":
                if pcm:
                    print("reply", reply)
                if pcm and not {"harness.start", "harness.done", "talker.final"} <= set(phases):
                    raise RuntimeError("Missing Think-First events")
                if not any(audio) or len(audio) % 2:
                    raise RuntimeError("Missing, silent or incomplete PCM")
                print(f"Received {len(audio) / 48000:.2f}s of audio")
                return audio
    raise RuntimeError("Disconnected before done")


async def main():
    async with TestClient(TestServer(create_app())) as client:
        config = await (await client.get("/api/config")).json()
        if not all(config["ready"].values()):
            raise RuntimeError(f'Missing credentials: {config["ready"]}')
        print(config["asr"], config["model"], config["talker"], config["tts"])
        source = await turn(client)
        pcm = subprocess.check_output([
            "ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", "24000", "-i", "-",
            "-ar", "16000", "-f", "s16le", "-",
        ], input=source)
        if not pcm:
            raise RuntimeError("Empty resampled input")
        await turn(client, pcm)


if __name__ == "__main__":
    asyncio.run(main())
