#!/usr/bin/env python3
"""API de demo. Sin dependencias. No imprime el token."""

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PORT = int(os.environ.get("PORT", "8080"))
MESSAGE = os.environ.get("MESSAGE", "sin MESSAGE")
TOKEN = os.environ.get("API_TOKEN", "")
VERSION = os.environ.get("APP_VERSION", "dev")
RELEASE = os.environ.get("RELEASE", "")


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlparse(self.path)
        if path.path == "/health":
            self._send(200, {"ok": True})
            return
        if path.path == "/burn":
            raw = parse_qs(path.query).get("seconds", ["3"])[0]
            try:
                seconds = int(raw)
            except ValueError:
                self._send(400, {"error": "seconds debe ser un entero"})
                return
            seconds = max(1, min(seconds, 30))
            deadline = time.time() + seconds
            while time.time() < deadline:
                pass
            self._send(200, {"burned": seconds, "version": VERSION})
            return
        if path.path != "/":
            self._send(404, {"error": "not found"})
            return
        body = {
            "message": MESSAGE,
            "version": VERSION,
            "token_set": bool(TOKEN),
            "token_len": len(TOKEN),
        }
        if RELEASE:
            body["release"] = RELEASE
        self._send(200, body)


if __name__ == "__main__":
    print(
        f"listening on {PORT} version={VERSION} token_set={bool(TOKEN)}",
        flush=True,
    )
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
