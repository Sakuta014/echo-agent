import io
from aiohttp.test_utils import AioHTTPTestCase

from server.app import create_app, LIMIT


class LoopbackTest(AioHTTPTestCase):
    async def get_application(self):
        return create_app()

    async def test_page(self):
        for path, label in [("/", "语音测试台"), ("/loopback", "MediaRecorder")]:
            response = await self.client.get(path)
            self.assertIn(label, await response.text())

    async def test_audio(self):
        pcm = bytes(3200)
        response = await self.client.post("/api/loopback", data=pcm, headers={"Content-Type":"audio/wav"})
        self.assertEqual(await response.read(), pcm)

    async def test_invalid_requests(self):
        for data, mime, expected in [(b"x","text/html",415),(bytes(LIMIT+1),"audio/wav",413)]:
            response = await self.client.post("/api/loopback", data=io.BytesIO(data), headers={"Content-Type":mime})
            self.assertEqual(response.status, expected)
        response = await self.client.get("/api/turn", headers={"Origin":"https://example.org"})
        self.assertEqual(response.status, 403)
