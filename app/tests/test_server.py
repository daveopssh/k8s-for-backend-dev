"""Pruebas de la API de demo. Solo biblioteca estándar.

Arrancan el servidor real en un puerto libre de 127.0.0.1 y le hacen
peticiones HTTP, igual que lo haría el readiness probe o un cliente.
Se ejecutan desde `app/`:  python -m unittest discover -s tests -v
"""

import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402


def get_text(url):
    """GET que devuelve (status, content-type, texto)."""
    with urllib.request.urlopen(url, timeout=5) as resp:
        return resp.status, resp.headers["Content-Type"], resp.read().decode()


def sample(text, name, **labels):
    """Valor de una muestra del formato de Prometheus, o None si no existe."""
    wanted = {f'{k}="{v}"' for k, v in labels.items()}
    for line in text.splitlines():
        if line.startswith(name + "{") and wanted <= set(line[line.index("{") + 1 : line.rindex("}")].split(",")):
            return float(line.rsplit(" ", 1)[1])
    return None


def get(url):
    """GET que devuelve (status, json) tanto en 2xx como en 4xx."""
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as err:
        with err:
            return err.code, json.load(err)


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Puerto 0: el sistema elige uno libre, así las pruebas no chocan con nada.
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)

    def test_health(self):
        status, body = get(f"{self.base}/health")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"ok": True})

    def test_root_reports_config(self):
        with (
            mock.patch.object(server, "MESSAGE", "hola"),
            mock.patch.object(server, "VERSION", "9.9"),
            mock.patch.object(server, "TOKEN", ""),
            mock.patch.object(server, "RELEASE", ""),
        ):
            status, body = get(f"{self.base}/")
        self.assertEqual(status, 200)
        self.assertEqual(body["message"], "hola")
        self.assertEqual(body["version"], "9.9")
        self.assertFalse(body["token_set"])
        self.assertEqual(body["token_len"], 0)
        self.assertNotIn("release", body)

    def test_root_never_returns_the_token(self):
        secret = "s3cr3t-token-value"
        with mock.patch.object(server, "TOKEN", secret):
            status, body = get(f"{self.base}/")
        self.assertEqual(status, 200)
        self.assertTrue(body["token_set"])
        self.assertEqual(body["token_len"], len(secret))
        self.assertNotIn(secret, json.dumps(body))

    def test_root_includes_release_when_set(self):
        with mock.patch.object(server, "RELEASE", "r42"):
            _, body = get(f"{self.base}/")
        self.assertEqual(body["release"], "r42")

    def test_unknown_path_is_404(self):
        status, body = get(f"{self.base}/nope")
        self.assertEqual(status, 404)
        self.assertEqual(body, {"error": "not found"})

    def test_burn_rejects_non_integer(self):
        status, body = get(f"{self.base}/burn?seconds=abc")
        self.assertEqual(status, 400)
        self.assertIn("error", body)

    def test_burn_runs_and_reports_seconds(self):
        # 1 s es el mínimo que acepta el handler.
        status, body = get(f"{self.base}/burn?seconds=1")
        self.assertEqual(status, 200)
        self.assertEqual(body["burned"], 1)

    def test_fail_returns_500(self):
        status, body = get(f"{self.base}/fail")
        self.assertEqual(status, 500)
        self.assertIn("error", body)

    def test_metrics_format_and_counters(self):
        def total(path, status):
            _, _, text = get_text(f"{self.base}/metrics")
            return sample(text, "http_requests_total", path=path, status=status) or 0

        before_ok, before_fail = total("/", "200"), total("/fail", "500")
        get(f"{self.base}/")
        get(f"{self.base}/fail")
        status, content_type, text = get_text(f"{self.base}/metrics")
        self.assertEqual(status, 200)
        self.assertTrue(content_type.startswith("text/plain"))
        self.assertEqual(sample(text, "http_requests_total", path="/", status="200"), before_ok + 1)
        self.assertEqual(sample(text, "http_requests_total", path="/fail", status="500"), before_fail + 1)
        self.assertIn("# TYPE http_request_duration_seconds histogram", text)
        self.assertIsNotNone(sample(text, "http_request_duration_seconds_bucket", path="/", le="+Inf"))
        self.assertIsNotNone(sample(text, "http_request_duration_seconds_count", path="/"))

    def test_metrics_groups_unknown_paths(self):
        # Cardinalidad acotada: rutas inventadas no crean series nuevas.
        get(f"{self.base}/ruta-inventada-1")
        get(f"{self.base}/ruta-inventada-2")
        _, _, text = get_text(f"{self.base}/metrics")
        self.assertNotIn("ruta-inventada", text)
        self.assertGreaterEqual(sample(text, "http_requests_total", path="other", status="404"), 2)

    def test_metrics_exposes_version_but_never_the_token(self):
        secret = "s3cr3t-token-value"
        with mock.patch.object(server, "TOKEN", secret), mock.patch.object(server, "VERSION", "abc123"):
            get(f"{self.base}/")
            _, _, text = get_text(f"{self.base}/metrics")
        self.assertIn('app_info{version="abc123"} 1', text)
        self.assertNotIn(secret, text)


if __name__ == "__main__":
    unittest.main()
