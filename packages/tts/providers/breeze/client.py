import os
import re

URL = "https://api.breeze.blue/v1/text-to-speech"


class BreezeTTS:
    rate = 24000

    def __init__(self, http):
        self.http = http

    async def stream(self, text):
        if not os.getenv("TTS"):
            raise ValueError("缺少 TTS 密钥")
        voice = voice_id()
        if not re.fullmatch(r"[\w-]+", voice):
            raise ValueError("无效的 BREEZE_VOICE_ID")
        async with self.http.post(
            f"{URL}/{voice}/stream", params={"output_format": "pcm"},
            headers={"xi-api-key": os.environ["TTS"]},
            json={"model_id": "breeze-tts-2", "language_code": "zh", "text": text},
            allow_redirects=False,
        ) as response:
            response.raise_for_status()
            if response.content_type not in ("audio/pcm", "application/octet-stream", "audio/raw"):
                raise RuntimeError("Breeze 未返回 PCM")
            tail = b""
            async for packet in response.content.iter_chunked(4800):
                data = tail + packet
                end = len(data) // 2 * 2
                if end:
                    yield data[:end]
                tail = data[end:]
            if tail:
                raise RuntimeError("Breeze 音频帧不完整")


create = BreezeTTS


def configured():
    return bool(os.getenv("TTS"))


def voice_id():
    return os.getenv("BREEZE_VOICE_ID", "voc_t8fg3jzdg7yu")
