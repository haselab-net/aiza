"""🧳 Desktop からの引っ越し through aiza-gateway (the deployment notes, 段1; the 漏洩対策 audit):
a receiver is made only with the login cookie and this site's own Origin; its upload needs its key (Bearer)
before the body is read, the same refusal for no receiver and a wrong key, five wrong keys end it, once only,
Content-Length only, 20 MB at most; the body goes to the person's own backend with the sha256 the gateway
counted; /api/movein/receive is never a client's, in any spelling; the key is in no log line.

    python3 -m unittest tests.test_gateway_movein -v
"""
import contextlib
import getpass
import hashlib
import http.client
import io
import json
import socketserver
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from test_gateway_login import load_gateway
from test_gateway_session import Clock

G = load_gateway()
ME = getpass.getuser()


class FakeBackend(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, path, seen, answers):
        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def address_string(self):
                return "backend"

            def do_GET(self):
                out = b'{"waiting": null}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n)
                seen.append((self.path, dict(self.headers), body))
                sha = hashlib.sha256(body).hexdigest()
                if answers.get("bad_sha"):
                    sha = "0" * 64
                out = json.dumps({"id": "x", "files": 3, "sha256": sha} if self.path.startswith("/movein/receive") else {"ok": True}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
        super().__init__(path, H)


class GatewayMoveInTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        (d / "secret").write_bytes(b"s" * 32)
        names = ("COOKIE_SECRET_FILE", "SESSION_STORE_PATH", "SESSION_STORE_LOCK_PATH", "time", "backend_socket_path_for")
        self.saved = {k: getattr(G, k) for k in names}
        G.COOKIE_SECRET_FILE = str(d / "secret")
        G.SESSION_STORE_PATH = d / "sessions.json"
        G.SESSION_STORE_LOCK_PATH = d / ".lock"
        G.time = Clock()
        G._movein.clear()
        G._movein_ips.clear()
        self.seen = []
        self.answers = {}
        self.backend = FakeBackend(str(d / "me.sock"), self.seen, self.answers)
        threading.Thread(target=self.backend.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()
        G.backend_socket_path_for = lambda user: self.backend.server_address
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), G.Handler)
        threading.Thread(target=self.server.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.host = f"127.0.0.1:{self.server.server_port}"
        self.cookie, _ = G.make_session_cookie(ME)
        self.err = io.StringIO()
        self.redirect = contextlib.redirect_stderr(self.err)
        self.redirect.__enter__()

    def tearDown(self):
        self.redirect.__exit__(None, None, None)
        self.server.shutdown()
        self.server.server_close()
        self.backend.shutdown()
        self.backend.server_close()
        for k, v in self.saved.items():
            setattr(G, k, v)
        G._movein.clear()
        G._movein_ips.clear()
        self.tmp.cleanup()

    def req(self, path, body=b"", headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        c.putrequest("POST", G.BASE_PATH + path, skip_accept_encoding=True)
        h = {"Content-Length": str(len(body))}
        h.update(headers or {})
        for k, v in h.items():
            if v is not None:
                c.putheader(k, v)
        c.endheaders()
        if body:
            try:
                c.send(body)
            except OSError:
                pass
        try:
            r = c.getresponse()
            out = r.status, json.loads(r.read() or b"{}")
        except (OSError, http.client.HTTPException):
            out = None, {}
        c.close()
        return out

    def ticket(self, origin=None, cookie=True):
        h = {"Origin": origin if origin is not None else f"https://{self.host}", "Content-Type": "application/json"}
        if cookie:
            h["Cookie"] = f"{G.SESSION_COOKIE}={self.cookie}"
        return self.req("/movein/ticket", b"{}", h)

    def up(self, rid, key, body=b"\x1f\x8bdata", **extra):
        h = {"Authorization": f"Bearer {key}", "Content-Type": "application/gzip", "X-Real-IP": extra.pop("ip", "192.0.2.1")}
        h.update(extra)
        return self.req(f"/movein/{rid}", body, h)

    def test_a_receiver_needs_the_cookie_and_this_sites_origin(self):
        self.assertEqual(self.ticket(cookie=False)[0], 401)
        self.assertEqual(self.ticket(origin="")[0], 403)
        self.assertEqual(self.ticket(origin="https://evil.example")[0], 403)
        st, t = self.ticket()
        self.assertEqual(st, 200)
        self.assertRegex(t["id"], r"^[0-9a-f]{32}$")
        self.assertEqual(t["host"], self.host)
        self.assertEqual(t["url"], f"https://{self.host}{G.BASE_PATH}/movein/{t['id']}")
        self.assertEqual(G._movein[t["id"]]["user"], ME)
        self.assertNotIn(t["key"], json.dumps({k: {**v} for k, v in G._movein.items()}))

    def test_the_upload_goes_to_ones_own_backend_once_with_the_sha(self):
        _, t = self.ticket()
        body = b"\x1f\x8b" + bytes(range(256)) * 10
        st, r = self.up(t["id"], t["key"], body)
        self.assertEqual(st, 200)
        sha = hashlib.sha256(body).hexdigest()
        self.assertEqual((r["sha256_8"], r["files"]), (sha[:8], 3))
        path, headers, got = self.seen[0]
        self.assertEqual((path, got), (f"/movein/receive?id={t['id']}", body))
        self.assertEqual((headers["X-Aiza-Movein-Receive"], headers["X-Aiza-Movein-Source"]), ("1", "desktop"))
        self.assertNotIn("Authorization", headers)
        self.assertEqual(self.up(t["id"], t["key"])[0], 403)          # once
        self.assertEqual(len(self.seen), 1)
        self.assertNotIn(t["key"], self.err.getvalue())               # the key in no log line

    def test_a_wrong_key_and_no_receiver_answer_the_same_and_five_end_it(self):
        _, t = self.ticket()
        st1, r1 = self.up("0" * 32, t["key"])
        st2, r2 = self.up(t["id"], "wrong")
        self.assertEqual((st1, r1), (st2, r2))
        self.assertEqual(st1, 403)
        for _ in range(3):
            self.up(t["id"], "wrong", ip="192.0.2.2")
        self.assertEqual(self.up(t["id"], "wrong", ip="192.0.2.3")[0], 403)
        self.assertNotIn(t["id"], G._movein)                            # five wrong keys: gone
        self.assertEqual(self.up(t["id"], t["key"], ip="192.0.2.4")[0], 403)
        self.assertEqual(self.seen, [])

    def test_a_new_receiver_drops_the_old_and_the_time_ends_it(self):
        _, t1 = self.ticket()
        _, t2 = self.ticket()
        self.assertEqual(self.up(t1["id"], t1["key"])[0], 403)
        G.time.now += G.MOVEIN_TTL + 1
        self.assertEqual(self.up(t2["id"], t2["key"])[0], 403)
        self.assertEqual(self.seen, [])

    def test_length_only_and_twenty_mb_at_most(self):
        _, t = self.ticket()
        self.assertEqual(self.up(t["id"], t["key"], b"", **{"Content-Length": "0"})[0], 413)
        self.assertEqual(self.up(t["id"], t["key"], b"", **{"Content-Length": str(G.MOVEIN_MAX + 1)})[0], 413)
        self.assertEqual(self.up(t["id"], t["key"], b"", **{"Content-Length": None, "Transfer-Encoding": "chunked"})[0], 411)
        self.assertEqual(self.seen, [])
        self.assertIn(t["id"], G._movein)                               # none of these used it

    def test_an_address_tries_ten_a_minute(self):
        for _ in range(10):
            self.up("1" * 32, "k", ip="198.51.100.7")
        self.assertEqual(self.up("1" * 32, "k", ip="198.51.100.7")[0], 429)

    def test_a_file_picked_needs_the_cookie_and_origin(self):
        h = {"Content-Type": "application/gzip", "Origin": f"https://{self.host}"}
        self.assertEqual(self.req("/api/movein/upload", b"\x1f\x8bx", h)[0], 401)
        ck = {**h, "Cookie": f"{G.SESSION_COOKIE}={self.cookie}"}
        self.assertEqual(self.req("/api/movein/upload", b"\x1f\x8bx", {**ck, "Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.seen, [])
        st, r = self.req("/api/movein/upload", b"\x1f\x8bx", ck)
        self.assertEqual(st, 200, r)
        self.assertEqual(self.seen[0][1]["X-Aiza-Movein-Source"], "file")
        self.assertEqual(r["sha256_8"], hashlib.sha256(b"\x1f\x8bx").hexdigest()[:8])

    def test_a_different_count_keeps_nothing(self):
        self.answers["bad_sha"] = True
        _, t = self.ticket()
        st, r = self.up(t["id"], t["key"])
        self.assertEqual(st, 502, r)
        self.assertEqual([p for p, _, _ in self.seen], [f"/movein/receive?id={t['id']}", "/movein/discard"])

    def test_receive_is_never_a_clients(self):
        _, t = self.ticket()
        ck = {"Cookie": f"{G.SESSION_COOKIE}={self.cookie}", "Content-Type": "application/gzip",
              "X-Aiza-Movein-Sha256": "0" * 64}
        for path in ("/api/movein/receive", "/api/movein/receive?id=" + t["id"], "/api//movein/receive",
                     "/api/movein//receive/", "/api/movein/receive/x"):
            self.assertEqual(self.req(path, b"x", ck)[0], 404, path)
        self.assertEqual(self.seen, [])


class PeerTicketTest(unittest.TestCase):
    """試験用: the peer socket's movein-ticket (the audit): closed without root's file, for the
    caller's own user and only the users written there, never root or a role's user."""

    def setUp(self):
        self.saved = {k: getattr(G, k) for k in ("_movein_peer_conf", "_role_users", "MOVEIN_PEER_CONF")}
        G._movein.clear()

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(G, k, v)
        G._movein.clear()

    def test_closed_without_roots_file(self):
        with tempfile.TemporaryDirectory() as d:
            G.MOVEIN_PEER_CONF = str(Path(d) / "movein-peer.json")
            self.assertIsNone(G._movein_peer_conf())                         # missing
            Path(G.MOVEIN_PEER_CONF).write_text(json.dumps({"users": [ME], "host": "h.example"}))
            self.assertIsNone(G._movein_peer_conf())                         # not root's
        self.assertEqual(G.peer_handle(ME, {"op": "movein-ticket"}), {"ok": False, "error": "not open for this user"})

    def test_only_the_users_written(self):
        G._movein_peer_conf = lambda: {"users": {ME, "root", "rolebot"}, "host": "h.example"}
        G._role_users = lambda: {"rolebot": {}}
        r = G.peer_handle(ME, {"op": "movein-ticket", "user": "someone"})    # a name it sends is not looked at
        self.assertTrue(r["ok"])
        self.assertEqual(G._movein[r["id"]]["user"], ME)
        self.assertEqual(r["url"], f"https://h.example{G.BASE_PATH}/movein/{r['id']}")
        for u in ("root", "rolebot", "stranger"):
            self.assertFalse(G.peer_handle(u, {"op": "movein-ticket"})["ok"], u)


if __name__ == "__main__":
    unittest.main()
