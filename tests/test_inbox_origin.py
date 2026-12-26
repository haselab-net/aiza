"""The 新着まとめ's page from an origin of its own (2026-11-29, the user): aiza hands a one-time ticket to a logged-in user whose host passkey window is open; the inbox origin
makes it a short cookie of its own; nginx asks /agents/api/inbox-auth for each request there.

    python3 -m unittest discover -s tests -v
"""
import http.client
import io
import json
import tempfile
import threading
import time
import unittest
import urllib.parse
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_gateway_login import G


class FakeResp:
    def __init__(self, status, body):
        self.status, self._b = status, json.dumps(body).encode()

    def read(self):
        return self._b


class InboxOriginTest(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp(prefix="aiza-test-inbox-"))
        (d / "cookie_secret").write_bytes(b"test-secret")
        self.saved = {k: getattr(G, k) for k in ("COOKIE_SECRET_FILE", "INBOX_URL", "INBOX_HOST", "backend_socket_path_for",
                                                  "backend_request", "backend_conn_put", "STATIC_DIR", "session_chain_alive")}
        G._inbox_keys.clear()
        G.session_chain_alive = lambda chain, user: self.chain_alive and chain == "chain-1" and user == "alice"
        G.STATIC_DIR = d / "static"          # no host pages here (as where the full tests run): the plain answers
        G.COOKIE_SECRET_FILE = str(d / "cookie_secret")
        G.INBOX_URL, G.INBOX_HOST = "https://inbox.example.org", "inbox.example.org"
        self.window_open = True
        self.asked = []

        self.chain_alive = True
        self.unlock_keys = []

        def backend_request(sock, method, path, timeout=None, headers=None):
            self.asked.append((path, headers.get("X-Aiza-Requester")))
            if path == "/unlock/status":
                self.unlock_keys.append(headers.get("X-Aiza-Unlock-Key"))
                return None, FakeResp(200, {"unlocked": self.window_open, "tier": "host" if self.window_open else None})
            if "unlock=host" in path and not self.window_open:
                return None, FakeResp(403, {"error": "unlock required", "unlock_required": True})
            return None, FakeResp(200, {"ip": "172.17.0.9", "user": headers["X-Aiza-Requester"], "exp": 9, "sig": "s1g"})
        G.backend_socket_path_for = lambda u: "/run/x.sock"
        G.backend_request = backend_request
        G.backend_conn_put = lambda *a: None
        self.user = "alice"
        self.saved_cu = G.Handler._current_username
        def cu(h):
            if self.user:
                h._pending_chain = "chain-1"   # the login's chain, as check_and_rotate_session gives it
            return self.user
        G.Handler._current_username = cu
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), G.Handler)
        threading.Thread(target=self.server.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        G.Handler._current_username = self.saved_cu
        for k, v in self.saved.items():
            setattr(G, k, v)

    def get(self, path, host="ai.example.org", cookie=None):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=5)
        c.request("GET", path, headers={"Host": host, **({"Cookie": cookie} if cookie else {})})
        r = c.getresponse()
        body = r.read()
        c.close()
        return r, body

    def ticket_url(self, nxt="/email/mail?id=x"):
        r, _ = self.get("/agents/inbox-ticket?next=" + nxt)
        self.assertEqual(r.status, 302)
        loc = r.getheader("Location")
        self.assertTrue(loc.startswith("https://inbox.example.org/_inbox/login?t="), loc)
        return loc[len("https://inbox.example.org"):]

    def test_ticket_once_then_the_inbox_cookie_then_the_box(self):
        path = self.ticket_url()
        self.assertEqual(self.asked[-1], ("/container-ip?box=mail&unlock=host", "alice"))   # the passkey window was asked
        r, _ = self.get(path, host="ai.example.org")                       # not on aiza's own origin
        self.assertEqual(r.status, 404)
        r, _ = self.get(path, host="inbox.example.org")
        self.assertEqual(r.status, 302)
        self.assertEqual(r.getheader("Location"), "/email/mail?id=x")
        cookie = r.getheader("Set-Cookie")
        self.assertIn("HttpOnly; Secure; SameSite=Lax; Max-Age=900", cookie)
        self.assertNotIn("Domain", cookie)
        r, _ = self.get(path, host="inbox.example.org")                    # once only
        self.assertEqual(r.status, 403)
        value = cookie.split(";")[0]
        r, _ = self.get("/agents/api/inbox-auth", host="inbox.example.org", cookie=value)
        self.assertEqual(r.status, 200)
        self.assertEqual((r.getheader("X-Container-IP"), r.getheader("X-Aiza-User"), r.getheader("X-Aiza-Sig")), ("172.17.0.9", "alice", "s1g"))
        r, _ = self.get("/agents/api/inbox-auth", host="inbox.example.org")
        self.assertEqual(r.status, 401)
        # an aiza session cookie's value is not an inbox cookie, nor is a ticket
        r, _ = self.get("/agents/api/inbox-auth", host="inbox.example.org", cookie=G.INBOX_COOKIE + "=" + G.inbox_ticket("alice"))
        self.assertEqual(r.status, 401)

    def test_no_ticket_without_the_window_or_a_login(self):
        self.window_open = False
        r, body = self.get("/agents/inbox-ticket?next=/email/")
        self.assertEqual(r.status, 403)                                     # unlock required (a host shows its passkey page), no ticket
        self.assertTrue(json.loads(body)["unlock_required"])
        self.assertNotIn("inbox.example.org", body.decode(errors="replace") + (r.getheader("Location") or ""))
        self.user = None
        r, _ = self.get("/agents/inbox-ticket?next=/email/")
        self.assertEqual(r.status, 302)
        self.assertFalse(r.getheader("Location").startswith("https://inbox"))

    def test_next_stays_on_the_inbox(self):
        for bad in ("//evil.example/x", "/agents/api/sessions", "https://evil.example/", "/email/../agents/"):
            loc = self.ticket_url(urllib.parse.quote(bad, safe=""))
            q = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)
            self.assertEqual(q["next"], ["/email/"], bad)
        loc = self.ticket_url("/email/settings")
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)["next"], ["/email/settings"])

    def test_next_arrives_as_it_was(self):
        for n in ("/email/?q=%E3%81%82&b=2", "/email/?q=100%25", "/email/a%20b"):
            r, _ = self.get(self.ticket_url(n), host="inbox.example.org")
            self.assertEqual((r.status, r.getheader("Location")), (302, n))

    def test_off_without_the_setting(self):
        G.INBOX_URL = ""
        r, _ = self.get("/agents/inbox-ticket?next=/email/")
        self.assertNotEqual(r.status, 302)


    # Kept alive while in use (2026-12-05, the user's approval after the 漏洩対策 audit)
    def cookie_from_ticket(self):
        r, _ = self.get(self.ticket_url(), host="inbox.example.org")
        return r.getheader("Set-Cookie")

    def near_end(self, set_cookie, left=100):
        d = G.inbox_cookie_read(set_cookie.split(";")[0].split("=", 1)[1])
        return G.INBOX_COOKIE + "=" + G.sign("inbox:" + json.dumps({**d, "e": int(time.time()) + left})), d

    def test_the_cookie_carries_only_a_name_for_the_login(self):
        sc = self.cookie_from_ticket()
        d = G.inbox_cookie_read(sc.split(";")[0].split("=", 1)[1])
        self.assertRegex(d["k"], r"^[0-9a-f]{24}$")
        self.assertNotIn("chain-1", json.dumps(d))
        self.assertNotIn(G.unlock_key_for("chain-1"), sc)
        self.assertEqual(G._inbox_keys[d["k"]]["chain"], "chain-1")

    def test_not_near_its_end_nothing_is_asked(self):
        sc = self.cookie_from_ticket()
        n = len(self.asked)
        r, _ = self.get("/agents/api/inbox-auth", host="inbox.example.org", cookie=sc.split(";")[0])
        self.assertEqual(r.status, 200)
        self.assertIsNone(r.getheader("X-Inbox-Cookie"))
        self.assertNotIn("/unlock/status", [p for p, _ in self.asked[n:]])

    def test_near_its_end_with_the_window_open_it_is_renewed_alike(self):
        sc = self.cookie_from_ticket()
        old, d = self.near_end(sc)
        n = len(self.asked)
        r, _ = self.get("/agents/api/inbox-auth", host="inbox.example.org", cookie=old)
        self.assertEqual(r.status, 200)
        new = r.getheader("X-Inbox-Cookie")
        self.assertTrue(new)
        # C3: the same attributes as the login's cookie, only the value differs; k is kept, e moves on
        self.assertEqual(new.split(";", 1)[1], sc.split(";", 1)[1])
        nd = G.inbox_cookie_read(new.split(";")[0].split("=", 1)[1])
        self.assertEqual(nd["k"], d["k"])
        self.assertGreater(nd["e"], int(time.time()) + 800)
        # C2: only the read-only status, with that browser's window key; never the touching container-ip?unlock=host
        self.assertEqual([p for p, _ in self.asked[n:]], ["/container-ip?box=mail", "/unlock/status"])
        self.assertEqual(self.unlock_keys[-1], G.unlock_key_for("chain-1"))

    def test_window_closed_login_gone_or_another_person_not_renewed(self):
        sc = self.cookie_from_ticket()
        old, d = self.near_end(sc)
        self.chain_alive = False                                            # C1: logged out / login no longer live
        r, _ = self.get("/agents/api/inbox-auth", host="inbox.example.org", cookie=old)
        self.assertEqual(r.status, 200)
        self.assertIsNone(r.getheader("X-Inbox-Cookie"))
        self.assertNotIn(d["k"], G._inbox_keys)                            # and the name is gone
        sc = self.cookie_from_ticket()
        old, d = self.near_end(sc)
        self.chain_alive, self.window_open = True, False                    # the window closed
        r, _ = self.get("/agents/api/inbox-auth", host="inbox.example.org", cookie=old)
        self.assertIsNone(r.getheader("X-Inbox-Cookie"))
        self.assertNotIn(d["k"], G._inbox_keys)
        self.window_open = True
        sc = self.cookie_from_ticket()
        _, d = self.near_end(sc)
        other = G.INBOX_COOKIE + "=" + G.sign("inbox:" + json.dumps({"u": "bob", "e": int(time.time()) + 100, "k": d["k"]}))
        r, _ = self.get("/agents/api/inbox-auth", host="inbox.example.org", cookie=other)
        self.assertIsNone(r.getheader("X-Inbox-Cookie"))                   # someone else's name

    def test_the_name_before(self):
        # a page open during the update goes on to its cookie's end; one of this version is taken under its own name only
        exp = {"u": "alice", "e": int(time.time()) + 100}
        for d, want in ((exp, 200), ({**exp, "v": 2}, 401)):
            r, _ = self.get("/agents/api/inbox-auth", host="inbox.example.org", cookie="aiza_inbox=" + G.sign("inbox:" + json.dumps(d)))
            self.assertEqual(r.status, want, d)
        sc = self.cookie_from_ticket()
        self.assertTrue(sc.startswith("__Host-aiza_inbox=") and "; Secure" in sc and "Domain" not in sc, sc)
        self.assertIn("v", G.inbox_cookie_read(sc.split(";")[0].split("=", 1)[1]))

    def test_names_go_at_logout_or_lock_and_past_the_limit(self):
        for _ in range(G.INBOX_KEYS_PER_USER + 3):
            self.cookie_from_ticket()
        self.assertEqual(sum(1 for v in G._inbox_keys.values() if v["u"] == "alice"), G.INBOX_KEYS_PER_USER)
        G.inbox_keys_drop(chain="chain-1")                                  # what logout and a manual lock do
        self.assertEqual(G._inbox_keys, {})


    def test_the_access_log_never_keeps_a_one_time_value(self):
        lines = []
        saved = G.log
        G.log = lines.append
        try:
            h = G.Handler.__new__(G.Handler)
            h.log_message('"%s" %s %s', "GET /_inbox/login?t=SECRETTICKET&next=/email/PLACE1 HTTP/1.1", "302", "-")
            h.log_message('"%s" %s %s', "GET /agents/oauth2callback?state=S1&code=C1 HTTP/1.1", "302", "-")
            h.log_message('"%s" %s %s', "GET /agents/passkey-register?user=alice&token=T1 HTTP/1.1", "200", "-")
            h.log_message('"%s" %s %s', "GET /agents/api/search?q=ASKED1 HTTP/1.1", "200", "-")
            h.log_message('"%s" %s %s', "GET /agents/api/shared/bob/search?q=ASKED2%20x&n=1 HTTP/1.1", "200", "-")
            h.log_message("code %d, message %s", 400, "Bad request syntax ('GET /search?q=a ASKED3 HTTP/1.1')")
        finally:
            G.log = saved
        text = "\n".join(lines)
        for secret in ("SECRETTICKET", "S1", "C1", "T1", "PLACE1", "ASKED"):
            self.assertNotIn(secret, text)
        self.assertIn("/_inbox/login?t=…&next=…", text)
        self.assertIn("user=alice", text)
        self.assertIn("/agents/api/shared/bob/search?q=…&n=1 HTTP/1.1", text)


if __name__ == "__main__":
    unittest.main()
