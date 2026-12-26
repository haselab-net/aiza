"""The 新着 tab in a room of the public demo (ext/digest/gateway.py,
2026-11-28): /email/ goes to the seat's own digest server, signed as that
seat; its page gets the seat's prefix and the room's CSP. Outside a room
the route is not this extension's (nginx sends /email/ to the box).

    python3 -m unittest discover -s ext/digest/tests -v
"""
import hashlib
import hmac
import importlib.util
import io
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def load_gateway_ext():
    spec = importlib.util.spec_from_file_location("digest_gateway_under_test", ROOT / "ext" / "digest" / "gateway.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class FakeDigest(BaseHTTPRequestHandler):
    key = b""
    seen = []

    def log_message(self, *a):
        pass

    def _answer(self):
        u, exp, sig = (self.headers.get(k) for k in ("X-Aiza-User", "X-Aiza-Exp", "X-Aiza-Sig"))
        want = hmac.new(self.key, f"{u}\n{exp}".encode(), hashlib.sha256).hexdigest()
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        FakeDigest.seen.append((self.command, self.path, u, body))
        if sig != want:
            self.send_response(403)
            self.end_headers()
            return
        data = b'<html><a href="/agents/">a</a><script>x()</script></html>' if self.path.startswith("/email/") else b"ok"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = _answer


class Ctx:
    @staticmethod
    def page_csp(data):
        return "script-src 'self' 'sha256-x'" if b"<script>" in data else "script-src 'self'"

    @staticmethod
    def seat_links(data, base):
        return data.replace(b'href="/', b'href="' + base.encode() + b"/") if base else data


class H:
    """The parts of the gateway's handler the route uses."""

    def __init__(self, path, demo, method="GET", body=b""):
        self.path, self._demo = path, demo
        self.headers = {"Content-Length": str(len(body)), "Content-Type": "application/json"}
        self.rfile = io.BytesIO(body)
        self.wfile = io.BytesIO()
        self.status, self.sent, self.json = None, {}, None

    def send_response(self, code):
        self.status = code

    def send_header(self, k, v):
        self.sent[k.lower()] = v

    def end_headers(self):
        pass

    def _send_json(self, code, obj):
        self.status, self.json = code, obj


class DemoRoomRoute(unittest.TestCase):
    def setUp(self):
        self.G = load_gateway_ext()
        self.tmp = tempfile.TemporaryDirectory()
        self.G.KEY_DIR = self.tmp.name
        FakeDigest.key = b"seatkey"
        FakeDigest.seen = []
        Path(self.tmp.name, "demo1.key").write_text("seatkey\n")
        self.srv = HTTPServer(("127.0.0.1", 0), FakeDigest)
        self.G.PORT0 = self.srv.server_address[1] - 1     # demo1 -> this port
        threading.Thread(target=self.srv.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.demo = {"user": "demo1", "role": "owner", "base": "/r/" + "a" * 24}

    def tearDown(self):
        if self.srv:
            self.srv.shutdown()
            self.srv.server_close()
        self.tmp.cleanup()

    def test_page_signed_as_the_seat_with_prefix_and_csp(self):
        h = H("/email/", self.demo)
        self.assertTrue(self.G.handle(h, Ctx, "GET"))
        self.assertEqual(h.status, 200)
        self.assertIn(b'href="/r/' + b"a" * 24 + b'/agents/"', h.wfile.getvalue())
        self.assertIn("'sha256-", h.sent.get("content-security-policy", ""))
        self.assertEqual(FakeDigest.seen[-1][2], "demo1")

    def test_post_passes_the_body(self):
        h = H("/email/status", self.demo, "POST", b'{"id":"sample:1","status":"\\u65e2\\u8aad"}')
        self.assertTrue(self.G.handle(h, Ctx, "POST"))
        self.assertEqual(h.status, 200)
        self.assertEqual(FakeDigest.seen[-1][:2], ("POST", "/email/status"))
        self.assertIn(b"sample:1", FakeDigest.seen[-1][3])

    def test_not_a_room_or_not_a_seat(self):
        self.assertFalse(self.G.handle(H("/email/", None), Ctx, "GET"))
        self.assertFalse(self.G.handle(H("/email/", dict(self.demo, role="door")), Ctx, "GET"))
        self.assertFalse(self.G.handle(H("/email/", dict(self.demo, user="root")), Ctx, "GET"))
        self.assertFalse(self.G.handle(H("/emailx", self.demo), Ctx, "GET"))
        self.assertEqual(FakeDigest.seen, [])

    def test_server_down_is_502(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.G.PORT0 = 1     # nothing listens there
        h = H("/email/", self.demo)
        self.assertTrue(self.G.handle(h, Ctx, "GET"))
        self.assertEqual(h.status, 502)
        self.srv = None


if __name__ == "__main__":
    unittest.main()
