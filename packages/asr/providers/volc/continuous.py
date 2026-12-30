"""A SAUC stream per call. Browser stop seals a turn, never the upstream stream."""
import asyncio

import aiohttp

from . import client

SILENCE = bytes(5120)  # 160 ms, 16 kHz mono PCM16
SETTLE_TIMEOUT = 3.0


class Segments:
    """SAUC full results repeat previous sentences and revise the unfinished tail."""

    def __init__(self, offset):
        self.offset = offset
        self.text = ""
        self.duration = 0
        self.final = False
        self.changed = asyncio.Event()

    def update(self, result, duration):
        # Start timestamps can precede the first audio packet by hundreds of ms.
        current = {u["end_time"]: u for u in result.get("utterances", [])
                   if u.get("end_time", 0) > self.offset and u.get("text")}
        if not current:
            return
        self.text = "".join(current[k]["text"] for k in sorted(current))
        self.final = all(u.get("definite") is True for u in current.values())
        self.duration = duration or max(current)
        self.changed.set()


class ContinuousASR:
    def __init__(self, http):
        self.http = http
        self.ws = self.opening = self.reader = self.idle = None
        self.partial = self.segments = None
        self.recording = False
        self.position = 0

    def warm(self):
        if self.opening is None:
            self.opening = asyncio.create_task(self._open())

    async def _open(self):
        self.ws = await self.http.ws_connect(client.URL, headers=client.headers(), compress=0)
        await self.ws.send_bytes(client.config_frame(
            enable_nonstream=True, show_utterances=True, end_window_size=500, result_type="full"))
        self.position = 0
        self.reader = asyncio.create_task(self._read())
        self.idle = asyncio.create_task(self._silence())

    async def _read(self):
        async for msg in self.ws:
            if msg.type != aiohttp.WSMsgType.BINARY:
                break
            try:
                result, done, duration = client.decode(msg.data)
            except RuntimeError as exc:
                if "45000081" in str(exc):
                    raise ConnectionError("ASR packet timeout") from exc
                raise
            if self.segments:
                previous = self.segments.text
                self.segments.update(result, duration)
                if previous != self.segments.text:
                    await self.partial(self.segments.text)
            if done:
                break

    async def _silence(self):
        while not self.ws.closed and not self.reader.done():
            await asyncio.sleep(.16)
            if not self.recording:
                await self._write(SILENCE)

    async def _write(self, pcm):
        self.position += len(pcm)
        await self.ws.send_bytes(client.frame(pcm))

    def _check(self):
        for task in (self.reader, self.idle):
            if task.done():
                task.result()
                raise ConnectionError("ASR stream ended")

    async def _settle(self, speech_end):
        # The last confirmed sentence may already have arrived before stop.
        # Require coverage up to the last voiced frame, even after a short Smart Turn pause.
        seg = self.segments
        async with asyncio.timeout(SETTLE_TIMEOUT):
            while not (seg.final and seg.duration >= speech_end):
                changed = asyncio.create_task(seg.changed.wait())
                try:
                    await asyncio.wait([changed, self.reader, self.idle],
                                       return_when=asyncio.FIRST_COMPLETED)
                    self._check()
                finally:
                    changed.cancel()
                    await asyncio.gather(changed, return_exceptions=True)
                seg.changed.clear()
        return seg.text

    async def recognize(self, chunks, partial):
        # Keep only this bounded turn for one replay if the connection drops.
        replay = []
        self.recording = True
        self.partial = partial
        try:
            for attempt in range(2):
                try:
                    self.warm()
                    await self.opening
                    self._check()
                    self.segments = Segments(self.position // 32)
                    for pcm in replay:
                        await self._write(pcm)
                    async for pcm in chunks:
                        replay.append(pcm)
                        self._check()
                        await self._write(pcm)
                    end = self.position // 32
                    self.recording = False
                    try:
                        return await self._settle(end - getattr(chunks, "trailing_ms", 512))
                    except TimeoutError:
                        # No confirmed boundary. Never let a late sentence leak
                        # into the next turn or submit a partial transcript.
                        await self.close()
                        return ""
                except (aiohttp.ClientConnectionError, ConnectionError, TimeoutError):
                    await self.close()
                    self.recording = True
                    if attempt:
                        raise RuntimeError("ASR 连接中断，请重新说话") from None
        except BaseException:
            await self.close()
            raise
        finally:
            self.recording = False
            self.partial = self.segments = None

    async def close(self):
        tasks = [t for t in (self.opening, self.idle, self.reader) if t]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.opening = self.reader = self.idle = None
        ws, self.ws = self.ws, None
        if ws and not ws.closed:
            try:
                async with asyncio.timeout(1):
                    await ws.send_bytes(client.frame(b"", last=True))
                    await ws.close()
            except (aiohttp.ClientError, OSError, TimeoutError):
                await ws.close()
