"""Serve a local, same-origin workspace without an additional web framework."""

import json
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from db_migrator.config.loader import unique_pairs

from .service import Studio, message

STATIC = Path(__file__).with_name("static")
MIME = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}


def server(path, demo=False, port=8765):
    studio = Studio(path, demo)
    token = secrets.token_hex(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def trusted(self):
            host = f"127.0.0.1:{http.server_port}"
            return (
                self.headers.get("Host") == host
                and self.headers.get("Origin", f"http://{host}") == f"http://{host}"
            )

        def respond(self, data, mime="application/json", status=200):
            if mime == "application/json":
                data = json.dumps(data, ensure_ascii=False, default=str)
            payload = data.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
                "object-src 'none'; form-action 'none'; img-src 'self' data:",
            )
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            if not self.trusted():
                return self.send_error(403)
            name = "index.html" if self.path == "/" else self.path[1:]
            if name not in {"index.html", "style.css", "app.js", "editors.js", "widgets.js"}:
                return self.send_error(404)
            asset = STATIC / name
            self.respond(asset.read_text("utf-8").replace("__TOKEN__", token), MIME[asset.suffix])

        def do_POST(self):
            if (
                not self.trusted()
                or self.headers.get("X-Studio") != token
                or self.headers.get_content_type() != "application/json"
                or not self.path.startswith("/api/")
            ):
                return self.send_error(403)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 8 * 1024 * 1024:
                    raise ValueError("请求体须在 8 MB 以内")
                body = json.loads(self.rfile.read(size), object_pairs_hook=unique_pairs)
                result = studio.dispatch(self.path[5:], body)
            except Exception as error:  # noqa: BLE001 - keep internal exceptions local
                return self.respond({"error": message(error)}, status=400)
            self.respond(result)

    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    return http


def serve(path, demo, port, launch):
    with server(path, demo, port) as http:
        address = f"http://127.0.0.1:{http.server_port}/"
        print(f"迁移工作台  {address}   Ctrl+C 停止服务", flush=True)
        if launch:
            webbrowser.open(address)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
