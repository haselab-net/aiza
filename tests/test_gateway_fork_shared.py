"""⎇ 共有から分岐 through aiza-gateway (the deployment notes, 2026-12-08): the owner's backend is asked
as the viewer (fork-export), the viewer's own backend gets the copy (fork-import) and the owner's is
told (fork-notice); a refusal by the owner's backend stops there; a client cannot reach fork-export,
fork-notice or fork-import itself.

    python3 -m unittest tests.test_gateway_fork_shared -v
"""
import getpass
import http.client
import json
import socketserver
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from test_gateway_login import load_gateway
from test_gateway_session import Clock

G = load_gateway()
ME = getpass.getuser()
OWNER = "someone"
SID = "aaaa00000001"


class FakeBackend(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, path, name, seen, answers):
        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def address_string(self):
                return "backend"

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                seen.append((name, self.path, self.headers.get("X-Aiza-On-Behalf-Of"), body))
                status, obj = answers.get((name, self.path), (404, {"error": "no"}))
                out = json.dumps(obj).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
        super().__init__(path, H)


class GatewayForkSharedTest(unittest.TestCase):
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
        self.seen = []
        self.answers = {
            (OWNER, f"/sessions/{SID}/fork-export"): (200, {"label": "調べもの", "transcript": "an older backend's", "events": [{"type": "user_message", "text": "one"}]}),
            (ME, "/sessions/fork-import"): (201, {"id": "bbbb00000001", "label": "x"}),
            (OWNER, f"/sessions/{SID}/fork-notice"): (200, {"ok": True}),
        }
        self.backends = {}
        for user in (ME, OWNER):
            b = FakeBackend(str(d / f"{user}.sock"), user, self.seen, self.answers)
            threading.Thread(target=b.serve_forever,
                             kwargs={"poll_interval": 0.05}, daemon=True).start()
            self.backends[user] = b
        G.backend_socket_path_for = lambda user: self.backends[user].server_address
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), G.Handler)
        threading.Thread(target=self.server.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.cookie, _ = G.make_session_cookie(ME)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        for b in self.backends.values():
            b.shutdown()
            b.server_close()
        G._backend_pool_clear() if hasattr(G, "_backend_pool_clear") else None
        for k, v in self.saved.items():
            setattr(G, k, v)
        self.tmp.cleanup()

    def post(self, path, body):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        c.request("POST", G.BASE_PATH + path, body=json.dumps(body),
                  headers={"Cookie": f"{G.SESSION_COOKIE}={self.cookie}", "Content-Type": "application/json"})
        r = c.getresponse()
        out = r.status, json.loads(r.read() or b"{}")
        c.close()
        return out

    def test_export_as_the_viewer_import_as_oneself_then_the_notice(self):
        st, made = self.post(f"/api/shared/{OWNER}/sessions/{SID}/fork-shared", {"at": 4, "label": "L"})
        self.assertEqual((st, made["id"]), (201, "bbbb00000001"))
        steps = [(who, path, behalf) for who, path, behalf, _ in self.seen]
        self.assertEqual(steps, [(OWNER, f"/sessions/{SID}/fork-export", ME), (OWNER, f"/sessions/{SID}/fork-notice", ME),
                                 (ME, "/sessions/fork-import", None)])
        self.assertEqual(self.seen[0][3], {"at": 4, "whole": False})
        imp = self.seen[2][3]
        self.assertEqual(imp["from"], {"owner": OWNER, "session": SID, "label": "調べもの"})
        self.assertEqual((imp["label"], imp["events"]), ("L", [{"type": "user_message", "text": "one"}]))
        self.assertNotIn("transcript", imp)      # the text only, whatever the owner's backend answers

    def test_the_conversation_itself_only_when_asked_for(self):
        for asked, goes in ((True, True), (1, False), ("yes", False)):
            self.seen.clear()
            self.post(f"/api/shared/{OWNER}/sessions/{SID}/fork-shared", {"whole": asked})
            self.assertEqual(self.seen[0][3]["whole"], goes)
            self.assertEqual(self.seen[1][3], {"whole": goes})       # the owner is told which
            self.assertEqual("transcript" in self.seen[2][3], goes)

    def test_the_owner_is_told_though_the_new_chat_is_not_made(self):
        self.answers[(ME, "/sessions/fork-import")] = (400, {"error": "上限"})
        st, got = self.post(f"/api/shared/{OWNER}/sessions/{SID}/fork-shared", {"whole": True})
        self.assertEqual((st, got["error"]), (400, "上限"))
        self.assertIn(f"/sessions/{SID}/fork-notice", [p for _, p, _, _ in self.seen])

    def test_one_at_a_time_of_each_chat(self):
        path = f"/api/shared/{OWNER}/sessions/{SID}/fork-shared"
        G._fork_shared_now.add((ME, OWNER, SID))
        try:
            self.assertEqual(self.post(path, {})[0], 409)
            self.assertEqual(self.seen, [])
        finally:
            G._fork_shared_now.clear()
        self.assertEqual(self.post(path, {})[0], 201)
        for _ in range(100):        # the gateway lets the chat go after its answer has gone out
            if not G._fork_shared_now:
                break
            time.sleep(0.05)
        self.assertEqual(G._fork_shared_now, set())

    def test_a_refusal_by_the_owners_backend_stops_there(self):
        self.answers[(OWNER, f"/sessions/{SID}/fork-export")] = (403, {"error": "このチャットは分岐できません"})
        st, _ = self.post(f"/api/shared/{OWNER}/sessions/{SID}/fork-shared", {})
        self.assertEqual(st, 403)
        self.assertEqual([p for _, p, _, _ in self.seen], [f"/sessions/{SID}/fork-export"])

    def test_the_inner_routes_are_not_a_clients(self):
        for path in (f"/api/shared/{OWNER}/sessions/{SID}/fork-export", f"/api/shared/{OWNER}/sessions/{SID}/fork-notice",
                     "/api/sessions/fork-import", "/api/sessions/fork-import/", "/api//sessions/fork-import",
                     "/api/sessions//fork-import//"):
            st, _ = self.post(path, {})
            self.assertIn(st, (403, 404), path)
        self.assertEqual(self.seen, [])

    def test_ones_own_and_a_bad_point(self):
        self.assertEqual(self.post(f"/api/shared/{ME}/sessions/{SID}/fork-shared", {})[0], 400)
        self.assertEqual(self.post(f"/api/shared/{OWNER}/sessions/{SID}/fork-shared", {"at": "4"})[0], 400)
        self.assertEqual(self.seen, [])


if __name__ == "__main__":
    unittest.main()
