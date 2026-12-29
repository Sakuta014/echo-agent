"""Volcengine SAUC v3, asynchronous bidirectional WebSocket."""
import asyncio
import gzip
import json
import os
import struct
import uuid

from aiohttp import WSMsgType

URL = "wss://openspeech.bytedance.com/api/v3/sauc/bigmodel_async"


def api_key():
    return os.getenv("VOLC_API_KEY") or os.getenv("BYTE_PLUS")


def configured():
    return bool(api_key() or (os.getenv("VOLC_APP_ID") and os.getenv("VOLC_ACCESS_TOKEN")))


def headers():
    request = str(uuid.uuid4())
    result = {"X-Api-Resource-Id": os.getenv("VOLC_RESOURCE_ID", "volc.seedasr.sauc.duration"),
              "X-Api-Connect-Id": request, "X-Api-Request-Id": request, "X-Api-Sequence": "-1"}
    if key := api_key():
        result["X-Api-Key"] = key
    elif os.getenv("VOLC_APP_ID") and os.getenv("VOLC_ACCESS_TOKEN"):
        result.update({"X-Api-App-Key": os.environ["VOLC_APP_ID"],
                       "X-Api-Access-Key": os.environ["VOLC_ACCESS_TOKEN"]})
    else:
        raise ValueError("缺少 VOLC_API_KEY、BYTE_PLUS 或旧版 APP ID 和 Access Token")
    return result


def frame(data, *, config=False, last=False):
    payload = gzip.compress(data)
    kind = 0x10 if config else (0x22 if last else 0x20)
    return struct.pack(">BBBBI", 0x11, kind, 0x11 if config else 1, 0, len(payload)) + payload


def decode(data):
    kind, flags = data[1] >> 4, data[1] & 15
    offset = (data[0] & 15) * 4
    if kind == 15:
        code, = struct.unpack_from(">I", data, offset)
        raise RuntimeError(f"字节 ASR 错误 {code}")
    if kind != 9:
        raise RuntimeError("ASR 返回未知帧")
    if flags & 1:
        offset += 4
    size, = struct.unpack_from(">I", data, offset)
    payload = data[offset + 4:]
    if len(payload) != size:
        raise RuntimeError("ASR 返回帧不完整")
    if data[2] & 15 == 1:
        payload = gzip.decompress(payload)
    obj = json.loads(payload)
    result = obj.get("result") or {}
    if isinstance(result, list):
        result = result[0] if result else {}
    return result, bool(flags & 2), (obj.get("audio_info") or {}).get("duration", 0)


def parse(data):
    result, done, _ = decode(data)
    return result.get("text", ""), done


def config_frame(**options):
    config = {"user": {"uid": "echo-web"},
              "audio": {"format": "pcm", "codec": "raw", "rate": 16000, "bits": 16, "channel": 1},
              "request": {"model_name": "bigmodel", "enable_itn": True, "enable_punc": True, **options}}
    return frame(json.dumps(config).encode(), config=True)


class VolcASR:
    def __init__(self, http):
        self.http = http

    async def recognize(self, chunks, partial):
        async with self.http.ws_connect(URL, headers=headers(), compress=0) as ws:
            await ws.send_bytes(config_frame())
            packets = 0
            ended = False

            async def send():
                nonlocal packets, ended
                async for pcm in chunks:
                    await ws.send_bytes(frame(pcm))
                    packets += 1
                await ws.send_bytes(frame(b"", last=True))
                ended = True

            async def receive():
                transcript = ""
                async for msg in ws:
                    if msg.type != WSMsgType.BINARY:
                        raise RuntimeError("ASR 连接异常")
                    try:
                        text, done = parse(msg.data)
                    except RuntimeError as exc:
                        if "45000081" not in str(exc):
                            raise
                        tail = "已发" if ended else "未发"
                        raise RuntimeError(
                            f"45000081 等包超时 · 后端发出 {packets} 包 · 结束帧{tail}"
                        ) from exc
                    if text and text != transcript:
                        transcript = text
                        await partial(text)
                    if done:
                        return transcript
                raise RuntimeError("ASR 在终帧前断开")

            sender = asyncio.create_task(send())
            reader = asyncio.create_task(receive())
            try:
                finished, _ = await asyncio.wait([sender, reader], return_when=asyncio.FIRST_COMPLETED)
                if sender in finished:
                    sender.result()
                return await asyncio.wait_for(reader, 12)
            finally:
                for task in (reader, sender):
                    task.cancel()
                await asyncio.gather(sender, reader, return_exceptions=True)


create = VolcASR
