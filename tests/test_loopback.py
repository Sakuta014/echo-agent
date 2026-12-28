import io
import threading
import unittest
import wave
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

from server.__main__ import Handler, LIMIT


class LoopbackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = server.server_port
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)

    def request(self, body=None, mime="audio/wav", **headers):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=3)
        self.addCleanup(conn.close)
        if body is None:
            conn.request("GET", "/")
        else:
            conn.request("POST", "/api/loopback", body, {"Content-Type": mime, **headers})
        response = conn.getresponse()
        return response.status, response.read()

    def test_page(self):
        self.assertIn(b"MediaRecorder", self.request()[1])

    def test_audio(self):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", ""))
            wav.writeframes(bytes(3200))
        data = buf.getvalue()
        self.assertEqual(self.request(data), (200, data))

    def test_invalid_requests(self):
        self.assertEqual(self.request(b"x", "text/html")[0], 415)
        self.assertEqual(self.request(b"x", Origin="https://example.org")[0], 403)
        self.assertEqual(self.request(b"", **{"Content-Length": str(LIMIT+1)})[0], 413)
