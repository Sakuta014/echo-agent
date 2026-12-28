"""Local protocol doubles exercise the real adapters without sending data to providers."""
import asyncio
import gzip
import json
import os
import struct
from unittest.mock import patch

from aiohttp import web, WSMsgType
from aiohttp.test_utils import AioHTTPTestCase, TestServer

from packages.echo_harness.chat import ARK_BASE, ARK_MODEL, chat_config
from server.app import create_app
from server.providers import breeze, volc


def result(text, final):
    payload = gzip.compress(json.dumps({"result": {"text": text}}).encode())
    return struct.pack(">BBBBiI", 17, 147 if final else 145, 17, 0,
                       -2 if final else 1, len(payload)) + payload


def doubles(log):
    async def asr(request):
        assert request.headers["X-Api-Key"] == "fake-asr"
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        cfg = await ws.receive_bytes()
        assert cfg[:4] == bytes.fromhex("11101100")
        assert json.loads(gzip.decompress(cfg[8:]))["audio"]["rate"] == 16000
        async for msg in ws:
            if msg.type != WSMsgType.BINARY:
                break
            data = msg.data
            assert len(data)-8 == int.from_bytes(data[4:8], "big")
            pcm = gzip.decompress(data[8:])
            if data[1] == 0x22:
                await ws.send_bytes(result("你好", True))
                break
            log.append(("asr", len(pcm)))
            await ws.send_bytes(result("你", False))
        return ws

    async def llm(request):
        assert request.headers["Authorization"] == "Bearer fake-llm"
        text = (await request.json())["messages"][-1]["content"]
        log.append(("llm", text))
        return web.json_response({"choices": [{"message":{"content": "听到了。"}}]})

    async def tts(request):
        assert request.headers["xi-api-key"] == "fake-tts"
        body = await request.json()
        assert body["model_id"] == "breeze-tts-2"
        log.append(("tts", body["text"]))
        response = web.StreamResponse(headers={"Content-Type": "audio/pcm"})
        await response.prepare(request)
        await response.write(bytes(101))
        await asyncio.sleep(.01)
        await response.write(bytes(9499))
        return response

    app = web.Application()
    app.add_routes([web.get("/asr", asr), web.post("/chat/completions", llm),
                    web.post("/tts/{voice}/stream", tts)])
    return app


class VoiceTest(AioHTTPTestCase):
    async def get_application(self):
        self.log = []
        remote = TestServer(doubles(self.log))
        await remote.start_server()
        self.addAsyncCleanup(remote.close)
        self.enterContext(patch.object(volc, "URL", str(remote.make_url("/asr").with_scheme("ws"))))
        self.enterContext(patch.object(breeze, "URL", str(remote.make_url("/tts"))))
        self.enterContext(patch.dict(os.environ, {
            "VOLC_API_KEY":"fake-asr", "TTS":"fake-tts", "LLM_API_KEY":"fake-llm",
            "LLM_BASE_URL":str(remote.make_url("/")), "ASR_PROVIDER":"volc", "TTS_PROVIDER":"breeze",
            "NO_PROXY":"127.0.0.1,localhost",
        }, clear=True))
        return create_app()

    async def test_voice(self):
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode":"voice"})
            self.assertEqual((await ws.receive_json())["type"], "asr")
            await ws.send_bytes(bytes(6400))
            self.assertEqual((await ws.receive_json())["text"], "你")
            await ws.send_str("stop")
            packets, events = [], []
            async for msg in ws:
                if msg.type == WSMsgType.BINARY:
                    packets.append(len(msg.data))
                else:
                    events.append(msg.json()["type"])
            self.assertEqual(events, ["partial","transcript","llm","reply","tts","done"])
            self.assertEqual(sum(packets), 9600)
            self.assertTrue(all(size % 2 == 0 for size in packets))
            self.assertEqual(self.log, [("asr",6400),("llm","你好"),("tts","听到了。")])

    async def test_bypass(self):
        for mode in ("text", "preview"):
            async with asyncio.timeout(5), self.client.ws_connect("/api/turn") as ws:
                await ws.send_json({"mode":mode, "text":"试听"})
                async for msg in ws:
                    pass
        self.assertEqual(self.log, [("llm","试听"),("tts","听到了。"),("tts","试听")])

    async def test_missing_key(self):
        for name in ("VOLC_API_KEY","VOLC_ACCESS_TOKEN","VOLC_APP_ID"):
            os.environ.pop(name, None)
        async with self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode":"voice"})
            await ws.receive_json()
            error = await ws.receive_json()
            self.assertEqual((error["type"], error["stage"]), ("error", "asr"))
        info = await (await self.client.get("/api/config")).text()
        self.assertNotIn("fake-", info)

    async def test_cloud_credentials(self):
        with patch.dict(os.environ, {"BYTE_PLUS": "fake-asr", "byte_llm": "fake-ark",
                                    "TTS": "fake-tts"}, clear=True):
            self.assertEqual(chat_config(), (ARK_BASE, ARK_MODEL, "fake-ark"))
            self.assertEqual(volc.headers()["X-Api-Key"], "fake-asr")
            self.assertEqual(volc.headers()["X-Api-Resource-Id"], "volc.seedasr.sauc.duration")
            info = await (await self.client.get("/api/config")).json()
            self.assertEqual(info["model"], ARK_MODEL)
            self.assertEqual(info["ready"], {"asr": True, "llm": True, "tts": True})
            self.assertNotIn("fake-", str(info))
            del os.environ["byte_llm"]
            self.assertFalse(chat_config()[2])
            self.assertFalse((await (await self.client.get("/api/config")).json())["ready"]["llm"])

    async def test_endpoint_isolation(self):
        os.environ.update(byte_llm="fake-ark", BYTE_PLUS="other-asr", LLM_MODEL="qwen")
        self.assertEqual(volc.headers()["X-Api-Key"], "fake-asr")
        self.assertEqual(chat_config()[1:], ("qwen", "fake-llm"))
        del os.environ["LLM_API_KEY"]
        self.assertFalse(chat_config()[2])
        os.environ["DEEPSEEK_API_KEY"] = "fake-deepseek"
        self.assertFalse(chat_config()[2])
        del os.environ["LLM_BASE_URL"], os.environ["LLM_MODEL"], os.environ["byte_llm"]
        self.assertEqual(chat_config(), ("https://api.deepseek.com", "deepseek-flash", "fake-deepseek"))

    async def test_cancel(self):
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode":"voice"})
            await ws.send_bytes(bytes(6400))
            await ws.receive_json()
            await ws.receive_json()
        await asyncio.sleep(.05)
        self.assertEqual(self.log, [("asr",6400)])

    async def test_provider_error(self):
        with self.assertRaisesRegex(RuntimeError, "45000001"):
            volc.parse(struct.pack(">BBBBII", 17, 240, 16, 0, 45000001, 0))
