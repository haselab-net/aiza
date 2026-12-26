"""The gateway's doors that say no: nginx's question for a box's page (sandbox-auth), another person's Email screen
(box-view: the auth request, the buttons, root's grants file) and the end of a Google login. A refusal gives no
container's address and no login, and does not reach the owner's backend.

    python3 -m unittest discover -s tests -v
"""
import http.client
import json
import os
import socketserver
import tempfile
import threading
import time
import types
import unittest
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from unittest import mock

import test_gateway_proxy as base
from test_gateway_proxy import G, ME, OTHER

SIG = {"ip": "10.0.0.9", "user": ME, "exp": 1, "sig": "SIG"}


class Backend(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    """A user's backend that answers what the test says: answers[path before ?] = (status, object)."""
    daemon_threads = True

    def __init__(self, path, name, seen, answers):
        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = 20

            def log_message(self, *a):
                pass

            def one(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                seen.append((name, self.path, {k.lower(): v for k, v in self.headers.items()}, json.loads(body or b"{}")))
                code, obj = answers.get((name, self.path.split("?")[0]), (404, {"error": "none"}))
                out = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
            do_GET = do_POST = one
        super().__init__(path, H)


class Doors(base.ProxyTest):
    # the fixture only: the other file's tests are its own
    for _n in [n for n in dir(base.ProxyTest) if n.startswith("test")]:
        locals()[_n] = None
    del _n

    def setUp(self):
        super().setUp()
        self.asked, self.answers = [], {}
        for user in (ME, OTHER):
            b = Backend(str(Path(self.tmp.name) / f"{user}-2.sock"), user, self.asked, self.answers)
            threading.Thread(target=b.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
            old, self.backends[user] = self.backends[user], b
            old.shutdown()
            old.server_close()
        self.patch("box_view_person_ok", lambda u: u in (ME, OTHER))
        self.patch("box_view_has_box", lambda u: True)
        self.patch("box_view_hint_add", lambda *a: None)
        self.unlocked(True)

    def patch(self, name, v, obj=G):
        p = mock.patch.object(obj, name, v)
        p.start()
        self.addCleanup(p.stop)

    def unlocked(self, yes, tier="host", code=200):
        self.answers[ME, "/unlock/status"] = (code, {"unlocked": yes, "tier": tier})

    def ask(self, path, body=None, login=True, **headers):
        """-> (status, headers, body, whose backend was asked for what)"""
        self.asked.clear()
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=15)
        h = {k.replace("_", "-"): v for k, v in headers.items()}
        if login is not False:
            h["Cookie"] = f"{G.SESSION_COOKIE}={self.cookie if login is True else login}"
        if h.get("Origin", "") is None:
            del h["Origin"]
        elif body is not None:
            h.setdefault("Origin", f"http://127.0.0.1:{self.server.server_port}")
        try:
            c.request("GET" if body is None else "POST", G.BASE_PATH + path,
                      json.dumps(body) if isinstance(body, dict) else body, h)
            r = c.getresponse()
            return r.status, r.headers, r.read().decode(), [(n, p.split("?")[0]) for n, p, _, _ in self.asked]
        finally:
            c.close()

    def no_address(self, r, code, msg=None):
        self.assertEqual(r[0], code, msg)
        self.assertEqual([k for k in r[1] if k.lower() == "x-container-ip" or k.lower().startswith("x-aiza-")], [], msg)
        self.assertNotIn("10.0.0.9", r[2], msg)

    def bad_logins(self):
        """No cookie, a made-up one, one changed, one signed by another secret, one logged out."""
        keep = G.COOKIE_SECRET_FILE
        other = Path(self.tmp.name) / "other"
        other.write_bytes(b"o" * 32)
        G.COOKIE_SECRET_FILE = str(other)
        forged = G.make_session_cookie(ME)[0]
        G.COOKIE_SECRET_FILE = keep
        gone = G.make_session_cookie(ME)[0]
        self.assertEqual(self.ask("/api/me", login=gone)[0], 200)
        self.assertEqual(self.ask("/logout", b"", login=gone)[0] // 100 in (2, 3), True)
        flip = self.cookie[:-1] + ("A" if self.cookie[-1] != "A" else "B")
        return (False, "x", flip, forged, gone)


class SandboxAuthTest(Doors):
    PATH = "/api/sandbox-auth"

    def setUp(self):
        super().setUp()
        self.answers[ME, "/container-ip"] = self.answers[OTHER, "/container-ip"] = (200, SIG)
        p = mock.patch.object(G, "SANDBOX_SAME_ORIGIN", True); p.start(); self.addCleanup(p.stop)

    def test_closed_on_this_name(self):
        with mock.patch.object(G, "SANDBOX_SAME_ORIGIN", False):
            for h in ({}, {"X_Sandbox_Box": "mail"}, {"X_Sandbox_Owner": OTHER}):
                r = self.ask(self.PATH, **h)
                self.no_address(r, 403, h)
                self.assertEqual(r[3], [], h)

    def test_ones_own(self):
        code, h, _, asked = self.ask(self.PATH, X_Sandbox_Box="mail", X_Sandbox_Unlock="host")
        self.assertEqual((code, h["X-Container-IP"], h["X-Aiza-Sig"], asked), (200, "10.0.0.9", "SIG", [(ME, "/container-ip")]))
        self.assertEqual(self.asked[0][1], "/container-ip?box=mail&unlock=host")

    def test_no_login(self):
        for login in self.bad_logins():
            r = self.ask(self.PATH, login=login)
            self.no_address(r, 401, login)
            self.assertEqual(r[3], [])

    def test_an_odd_box_or_window_is_not_asked_about(self):
        for h in ({"X_Sandbox_Box": "../x"}, {"X_Sandbox_Box": "a&unlock="}, {"X_Sandbox_Box": "A"}, {"X_Sandbox_Box": "a" * 33},
                  {"X_Sandbox_Unlock": "root"}, {"X_Sandbox_Unlock": "host&box=mail"}, {"X_Sandbox_Unlock": "none"}):
            r = self.ask(self.PATH, **h)
            self.no_address(r, 403, h)
            self.assertEqual(r[3], [], h)

    def test_who_asks_is_the_logins_name(self):
        self.ask(self.PATH, X_Aiza_Requester=OTHER, X_Aiza_Unlock_Key="k")
        self.assertEqual(self.asked[0][2]["x-aiza-requester"], ME)
        self.assertNotEqual(self.asked[0][2].get("x-aiza-unlock-key"), "k")

    def test_the_backends_no(self):
        for answer, code in (((403, {"unlock_required": True, **SIG}), 403), ((403, SIG), 502), ((500, SIG), 502), ((200, {"error": "x"}), 502)):
            self.answers[ME, "/container-ip"] = answer
            self.no_address(self.ask(self.PATH), code, answer)


class BoxViewTest(Doors):
    AUTH = "/api/box-view-auth"

    def setUp(self):
        super().setUp()
        self.answers[OTHER, "/box-view"] = (200, {"ok": True, "state": "waiting", "port": 9012, "token": "0" * 32, **SIG})

    def auth(self, login=True, **over):
        h = {"X_Box_View_Internal": "1", "X_Box_View_Owner": OTHER, "X_Box_View_Box": "mail", "X_Box_View_Port": "9012", **over}
        return self.ask(self.AUTH, login=login, **{k: v for k, v in h.items() if v is not None})

    def test_the_screen_with_a_login_a_window_and_the_owners_yes(self):
        code, h, _, asked = self.auth()
        self.assertEqual((code, h["X-Container-IP"]), (200, "10.0.0.9"))
        self.assertEqual(asked, [(ME, "/unlock/status"), (OTHER, "/box-view")])
        self.assertEqual((self.asked[1][2]["x-aiza-on-behalf-of"], self.asked[1][3]), (ME, {"action": "ip", "box": "mail", "port": 9012}))

    def test_the_auth_request_refuses(self):
        for v in (None, "", "0", "true"):                                  # not nginx's own
            r = self.auth(X_Box_View_Internal=v)
            self.no_address(r, 404, v)
            self.assertEqual(r[3], [])
        for login in self.bad_logins():
            r = self.auth(login=login)
            self.no_address(r, 401, login)
            self.assertEqual(r[3], [])
        for h in ({"X_Box_View_Owner": ME}, {"X_Box_View_Owner": "root"}, {"X_Box_View_Owner": None}, {"X_Box_View_Box": "../x"},
                  {"X_Box_View_Box": None}, {"X_Box_View_Port": "22"}, {"X_Box_View_Port": "8080"}, {"X_Box_View_Port": "90120"},
                  {"X_Box_View_Port": None}):
            r = self.auth(**h)
            self.no_address(r, 403, h)
            self.assertEqual(r[3], [], h)

    def test_no_window_of_ones_own(self):
        for args in ((False,), (True, None), (True, "other"), ("yes",), (True, "host", 403)):
            self.unlocked(*args)
            r = self.auth()
            self.no_address(r, 403, args)
            self.assertEqual(r[3], [(ME, "/unlock/status")])               # the owner is not asked
            r = self.ask("/api/box-view/open", {"owner": OTHER, "box": "mail"})
            self.assertEqual((r[0], r[3]), (403, [(ME, "/unlock/status")]), args)

    def test_the_owners_no(self):
        for answer, code in (((403, SIG), 403), ((500, SIG), 502), ((200, {**SIG, "sig": ""}), 502), ((200, {**SIG, "ip": None}), 502)):
            self.answers[OTHER, "/box-view"] = answer
            self.no_address(self.auth(), code, answer)

    def test_the_buttons_refuse(self):
        good = {"owner": OTHER, "box": "mail"}
        for what in ("open", "done", "ask"):
            path = f"/api/box-view/{what}"
            for login in (False, "x"):
                r = self.ask(path, good, login=login)
                self.assertEqual((r[0], r[3]), (401, []), what)
            for origin in ("https://evil.example.com", "null", "http://127.0.0.1:1", None):
                r = self.ask(path, good, Origin=origin)
                self.assertEqual((r[0], r[3]), (403, []), (what, origin))
            for body in ({"owner": ME, "box": "mail"}, {"owner": "root", "box": "mail"}, {"owner": [OTHER], "box": "mail"}, {}, b"[]", b"no"):
                r = self.ask(path, body)
                self.assertEqual((r[0], r[3]), (400, []), (what, body))
            r = self.ask(path, b" " * 4097)
            self.assertEqual((r[0], r[3]), (413, []), what)
        for box in ("../x", "", None, 3):
            r = self.ask("/api/box-view/open", {"owner": OTHER, "box": box})
            self.assertEqual((r[0], r[3]), (400, []), box)

    def test_an_open_goes_only_to_the_boxes_own_page(self):
        r = self.ask("/api/box-view/open", {"owner": OTHER, "box": "mail"})
        self.assertEqual((r[0], json.loads(r[2])), (200, {"url": f"/sandbox-box-guest/{OTHER}/mail/port9012/{'0' * 32}/"}))
        ok = self.answers[OTHER, "/box-view"][1]
        for bad in ({"port": 22}, {"port": 9041}, {"port": "9012"}, {"token": "../../x"}, {"token": None}, {"ok": False}):
            self.answers[OTHER, "/box-view"] = (200, {**ok, **bad})
            r = self.ask("/api/box-view/open", {"owner": OTHER, "box": "mail"})
            self.assertEqual((r[0], "url" in r[2]), (502, False), bad)
        self.answers[OTHER, "/box-view"] = (403, ok)
        self.assertEqual(self.ask("/api/box-view/open", {"owner": OTHER, "box": "mail"})[0], 403)

    def test_the_lists_need_a_login(self):
        for path in ("/api/box-view/mine", "/api/box-view/people"):
            self.assertEqual(self.ask(path, login=False)[0], 401)


class BoxViewGrantsTest(unittest.TestCase):
    """Root's file of who may open whose box."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name) / "etc"
        self.dir.mkdir(mode=0o755)
        self.file = self.dir / "grants.json"
        self.good = {"viewer": "alice", "owner": "bob", "box": "mail", "expires_ts": time.time() + 60}
        self.owner = {"dir": 0, "file": 0}
        stat, fstat = os.stat, os.fstat

        def as_owner(st, uid):
            return types.SimpleNamespace(st_uid=uid, st_mode=st.st_mode, st_size=st.st_size)
        for obj, name, v in ((G, "BOX_VIEW_GRANTS_PATH", str(self.file)),
                             (G.os, "stat", lambda p, *a, **k: as_owner(stat(p), self.owner["dir"]) if str(p) == str(self.dir) else stat(p, *a, **k)),
                             (G.os, "fstat", lambda fd: as_owner(fstat(fd), self.owner["file"]))):
            p = mock.patch.object(obj, name, v)
            p.start()
            self.addCleanup(p.stop)
        self.put(self.good)

    def put(self, *grants):
        self.file.write_text(json.dumps({"grants": list(grants)}))
        self.file.chmod(0o644)

    def test_a_live_grant(self):
        self.assertEqual(G.box_view_grants(), [self.good])

    def test_a_file_that_is_not_roots_alone(self):
        for self.owner in ({"dir": 1000, "file": 0}, {"dir": 0, "file": 1000}):
            self.assertEqual(G.box_view_grants(), [], self.owner)
        self.owner = {"dir": 0, "file": 0}
        for path, mode, back in ((self.file, 0o664, 0o644), (self.file, 0o646, 0o644), (self.dir, 0o775, 0o755), (self.dir, 0o757, 0o755)):
            path.chmod(mode)
            self.assertEqual(G.box_view_grants(), [], oct(mode))
            path.chmod(back)
        self.assertEqual(len(G.box_view_grants()), 1)
        self.file.rename(self.dir / "real.json")
        self.file.symlink_to(self.dir / "real.json")
        self.assertEqual(G.box_view_grants(), [])

    def test_a_grant_that_is_over_or_odd(self):
        for bad in ({"expires_ts": time.time() - 1}, {"expires_ts": None}, {"expires_ts": True}, {"expires_ts": "9999999999"},
                    {"expires_ts": float("nan")}, {"owner": "alice"}, {"viewer": "*"}, {"viewer": ["alice"]}, {"owner": "../x"}, {"box": "../x"}, {"box": None}):
            self.put({**self.good, **bad})
            self.assertEqual(G.box_view_grants(), [], bad)
        for raw in ("[]", "no", '{"grants": ["x"]}', ""):
            self.file.write_text(raw)
            self.assertEqual(G.box_view_grants(), [], raw)


class GoogleLoginTest(Doors):
    CLAIMS = {"email": "Me@Example.com", "email_verified": True}

    def setUp(self):
        super().setUp()
        self.claims, self.users, self.looked, self.codes = dict(self.CLAIMS), [ME], [], []
        self.patch("load_oauth_client", lambda: {"client_id": "cid", "client_secret": "s"})
        self.patch("find_usernames_for_email", lambda e: self.looked.append(e) or list(self.users))
        self.patch("ext_signup", lambda *a: False)
        self.patch("make_email_proof", lambda e: "c0de" + "0" * 8)

        def exchange(h, client, code):
            self.codes.append(code)
            if isinstance(self.claims, Exception):
                raise self.claims
            return dict(self.claims)
        self.patch("_exchange_code_for_claims", exchange, G.Handler)

    def back(self, query="code=c1&state=st", cookies=None):
        """Google sends the browser back. -> (status, Location, whether a login was given, body)"""
        self.looked.clear()
        self.codes.clear()
        jar = {G.OAUTH_STATE_COOKIE: "st"} if cookies is None else cookies
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=15)
        try:
            c.request("GET", f"{G.BASE_PATH}/oauth2callback?{query}", headers={"Cookie": "; ".join(f"{k}={v}" for k, v in jar.items())})
            r = c.getresponse()
            body = r.read().decode() if r.status != 302 else ""
            sent = [v.split(";")[0].partition("=") for k, v in r.getheaders() if k.lower() == "set-cookie"]
            return r.status, r.getheader("Location"), any("session" in k and v for k, _, v in sent), body
        finally:
            c.close()

    def test_a_registered_address(self):
        self.assertEqual(self.back()[:3], (302, G.BASE_PATH + "/", True))
        self.assertEqual(self.looked, ["me@example.com"])

    def test_a_login_this_browser_did_not_start(self):
        for query, cookies in (("code=c1&state=st", {}), ("code=c1&state=other", None), ("code=c1", None), ("code=c1", {}), ("state=st", None),
                               ("code=c1&state=", {G.OAUTH_STATE_COOKIE: ""})):
            got = self.back(query, cookies)
            self.assertEqual((got[0], got[2], self.codes), (400, False, []), query)      # the code is not even used

    def test_googles_no(self):
        self.assertEqual(self.back("error=access_denied&state=st&code=c1")[0::2], (400, False))
        self.assertEqual(self.codes, [])
        self.claims = RuntimeError("SECRET detail")
        got = self.back()
        self.assertEqual((got[0], got[2], "SECRET" in got[3]), (502, False, False))

    def test_an_address_google_has_not_verified(self):
        for v in (False, None, 0, ""):
            self.claims = {**self.CLAIMS, "email_verified": v}
            got = self.back()
            self.assertEqual((got[0], got[2], self.looked), (403, False, []), v)
        self.claims = {"email": "me@example.com"}
        self.assertEqual(self.back()[0::2], (403, False))

    def test_an_address_of_no_one_or_of_two(self):
        self.users = []
        self.claims["email"] = "<b>x</b>@example.com"
        self.patch("STATIC_DIR", Path(self.tmp.name))
        self.assertEqual(self.back()[0::2], (403, False))                  # a deployment with no page for it
        (Path(self.tmp.name) / "not_registered.html").write_text("{{EMAIL}} {{CODE}}")
        got = self.back()                                                  # the page, with a code for the address
        self.assertEqual((got[0], got[2], got[3]), (200, False, "&lt;b&gt;x&lt;/b&gt;@example.com c0de" + "0" * 8))
        self.users = [ME, OTHER]
        got = self.back()
        self.assertEqual((got[0], got[2]), (403, False))
        self.assertNotIn(OTHER, got[3])

    def test_goes_nowhere_else_after_it(self):
        for n in ("//evil.example.com/", "https://evil.example.com/", "/\\evil.example.com", "evil"):
            self.assertFalse(G.is_safe_next_path(n), n)
            self.assertEqual(self.back(cookies={G.OAUTH_STATE_COOKIE: "st", G.NEXT_COOKIE: n})[1], G.BASE_PATH + "/", n)
        self.assertEqual(self.back(cookies={G.OAUTH_STATE_COOKIE: "st", G.NEXT_COOKIE: "/sandbox/port9000/"})[1], "/sandbox/port9000/")


del Doors   # the fixture: nothing of its own to run

if __name__ == "__main__":
    unittest.main()
