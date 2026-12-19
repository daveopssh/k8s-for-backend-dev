#!/usr/bin/env python3
"""API de demo. Sin dependencias. No imprime el token."""

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PORT = int(os.environ.get("PORT", "8080"))
MESSAGE = os.environ.get("MESSAGE", "sin MESSAGE")
TOKEN = os.environ.get("API_TOKEN", "")
VERSION = os.environ.get("APP_VERSION", "dev")
RELEASE = os.environ.get("RELEASE", "")


# --- Métricas en formato de texto de Prometheus, sin dependencias -------------
# Solo se cuentan rutas conocidas: una ruta inventada por un cliente se agrupa
# en "other". Un label con valores sin límite hace crecer la memoria de
# Prometheus (cardinalidad), y es un error clásico.
KNOWN_PATHS = {"/", "/health", "/burn", "/fail"}
BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30)


class Metrics:
    def __init__(self):
        self._lock = threading.Lock()
        self._requests = {}  # (path, status) -> total
        self._duration = {}  # path -> [conteo por bucket..., suma, total]

    def observe(self, path, status, seconds):
        path = path if path in KNOWN_PATHS else "other"
        with self._lock:
            key = (path, str(status))
            self._requests[key] = self._requests.get(key, 0) + 1
            hist = self._duration.setdefault(path, [0] * len(BUCKETS) + [0.0, 0])
            for i, upper in enumerate(BUCKETS):
                if seconds <= upper:
                    hist[i] += 1
            hist[-2] += seconds
            hist[-1] += 1

    def render(self):
        with self._lock:
            requests = dict(self._requests)
            duration = {path: list(hist) for path, hist in self._duration.items()}
        lines = [
            "# HELP http_requests_total Peticiones HTTP atendidas.",
            "# TYPE http_requests_total counter",
        ]
        for (path, status), total in sorted(requests.items()):
            lines.append(f'http_requests_total{{path="{path}",status="{status}"}} {total}')
        lines += [
            "# HELP http_request_duration_seconds Duración de las peticiones.",
            "# TYPE http_request_duration_seconds histogram",
        ]
        for path, hist in sorted(duration.items()):
            for upper, count in zip(BUCKETS, hist):
                lines.append(
                    f'http_request_duration_seconds_bucket{{path="{path}",le="{upper}"}} {count}'
                )
            lines.append(
                f'http_request_duration_seconds_bucket{{path="{path}",le="+Inf"}} {hist[-1]}'
            )
            lines.append(f'http_request_duration_seconds_sum{{path="{path}"}} {hist[-2]:.6f}')
            lines.append(f'http_request_duration_seconds_count{{path="{path}"}} {hist[-1]}')
        version = VERSION.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        lines += [
            "# HELP app_info Versión que está corriendo.",
            "# TYPE app_info gauge",
            f'app_info{{version="{version}"}} 1',
        ]
        return "\n".join(lines) + "\n"


METRICS = Metrics()


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body):
        METRICS.observe(self._path, code, time.perf_counter() - self._start)
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlparse(self.path)
        self._start = time.perf_counter()
        self._path = path.path
        if path.path == "/metrics":
            data = METRICS.render().encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path.path == "/fail":
            self._send(500, {"error": "fallo simulado"})
            return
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
