import asyncio
import os
import re
from uuid import uuid4

import aiohttp

URL = "wss://api.breeze.blue/v1/text-to-speech"


def configuration_error():
    key = os.getenv("TTS")
    if not key or not key.strip():
        return "请配置 Breeze 专用密钥 TTS"
    for name in ("byte_llm", "LLM_API_KEY", "HARNESS_API_KEY", "TALKER_API_KEY",
                 "BYTE_PLUS", "VOLC_API_KEY", "VOLC_ACCESS_TOKEN"):
        if key.strip() == os.getenv(name, "").strip():
            return f"TTS 与 {name} 重复，请换用 Breeze 专用密钥"
    return None


class BreezeTTS:
    rate = 24000

    def __init__(self, http):
        if error := configuration_error():
            raise ValueError(error)
        self.http = http
        self.ws = None
        self.opening = None

    def warm(self):
        if self.opening is None and (self.ws is None or self.ws.closed):
            self.opening = asyncio.create_task(self.connect())

    async def connect(self):
        voice = voice_id()
        if not re.fullmatch(r"[\w-]+", voice):
            raise ValueError("无效的 BREEZE_VOICE_ID")
        self.ws = await self.http.ws_connect(
            f"{URL}/{voice}/stream-input-bidi",
            params={"model_id": "breeze-tts-2.6", "language_code": "zh",
                    "inactivity_timeout_seconds": "180", "enable_logging": "false"},
            headers={"xi-api-key": os.environ["TTS"]}, compress=0)
        if (await self.ws.receive_json(timeout=10)).get("type") != "session.ready":
            raise RuntimeError("Breeze 会话未就绪")

    async def close(self):
        if self.opening:
            self.opening.cancel()
            await asyncio.gather(self.opening, return_exceptions=True)
            self.opening = None
        if self.ws:
            await self.ws.close()
            self.ws = None

    def stream(self, text):
        async def single():
            yield text
        return self.stream_input(single())

    async def stream_input(self, chunks):
        """One turn per reply, with concurrent text upload and PCM download."""
        sender = None
        turn = uuid4().hex
        completed = False
        try:
            async with asyncio.timeout(60):
                # Retry a stale idle socket only before sending any billable text.
                for attempt in range(2):
                    reused = self.opening is None and self.ws is not None and not self.ws.closed
                    self.warm()
                    if self.opening:
                        await self.opening
                        self.opening = None
                    ws = self.ws
                    try:
                        await ws.send_json({"type": "turn.start", "turn_id": turn})
                        event = await ws.receive_json(timeout=10)
                        # Usage receipts for the previous turn may arrive after turn.done.
                        while event.get("type", "").startswith("usage."):
                            event = await ws.receive_json(timeout=10)
                        if event.get("type") == "turn.started" and event.get("turn_id", turn) == turn:
                            break
                        raise RuntimeError("Breeze 无法启动合成")
                    except (aiohttp.ClientError, OSError, TypeError, TimeoutError, RuntimeError):
                        if attempt or not reused:
                            raise
                        await self.close()
                async def upload():
                    try:
                        async for text in chunks:
                            if text:
                                await ws.send_json({"type":"text.append", "turn_id":turn, "text":text})
                        await ws.send_json({"type":"turn.end", "turn_id":turn})
                    except Exception:
                        # Wake the reader even when the failing producer sent no text.
                        await ws.close()
                        raise

                sender = asyncio.create_task(upload())
                tail = b""
                async for msg in ws:
                    if msg.type == aiohttp.WSMsgType.BINARY:
                        data = tail + msg.data
                        end = len(data) // 2 * 2
                        if end:
                            yield data[:end]
                        tail = data[end:]
                        continue
                    if msg.type != aiohttp.WSMsgType.TEXT:
                        break
                    event = msg.json()
                    if event.get("type") == "error":
                        raise RuntimeError("Breeze 合成失败，请检查音色与模型权限")
                    if event.get("turn_id") == turn and event.get("type") == "turn.done":
                        if not sender.done():
                            raise RuntimeError("Breeze 在文本发送结束前完成合成")
                        await sender
                        if tail:
                            raise RuntimeError("Breeze 音频帧不完整")
                        completed = True
                        return
                if sender.done():
                    await sender
                raise RuntimeError("Breeze WebSocket 提前断开")
        finally:
            if sender:
                sender.cancel()
                await asyncio.gather(sender, return_exceptions=True)
            if not completed:
                await self.close()


create = BreezeTTS


def configured():
    return configuration_error() is None


def voice_id():
    return os.getenv("BREEZE_VOICE_ID", "voc_t8fg3jzdg7yu")
