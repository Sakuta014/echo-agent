"""Local-only audio transport smoke test."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "clients" / "web"
LIMIT = 2 * 1024 * 1024


class Handler(BaseHTTPRequestHandler):
    def reply(self, content, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        if self.path != "/":
            return self.send_error(404)
        self.reply((WEB / "index.html").read_bytes(), "text/html; charset=utf-8")

    def do_POST(self):
        if self.path != "/api/loopback":
            return self.send_error(404)
        origin = self.headers.get("Origin")
        port = self.server.server_port
        if origin and origin not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
            return self.send_error(403)
        mime = self.headers.get_content_type()
        if mime not in {"audio/webm", "audio/ogg", "audio/mp4", "audio/wav"}:
            return self.send_error(415)
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self.send_error(400)
        if not 0 < size <= LIMIT:
            return self.send_error(413)
        self.reply(self.rfile.read(size), mime)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 8000), Handler) as server:
        print("http://127.0.0.1:8000")
        server.serve_forever()
