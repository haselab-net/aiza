"""発表の形の会議室の画面 (the deployment notes, 2026-11-30), in the gateway:
/screen opens a screen only with the pass of a roster Google login (the lab's
domain; a screen account or a lab member, 2026-12-10); a lab member's phone
picks it from the list of open screens and joins it to their meeting; the
screen's cookie then reads that meeting's view and its 「見せる」 files only
(a file from the backend of whoever marked it), and nothing else.

    python3 -m unittest discover -s tests -v
"""
import http.client
import json
import re
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from test_gateway_login import load_gateway

G = load_gateway()
MID = "m0123456789ab"
NODE = "n0123456789ab"


class MeetScreenTest(unittest.TestCase):
    def setUp(self):
        self.static = Path(tempfile.mkdtemp(prefix="aiza-test-meet-"))
        (self.static / "meet-screen.html").write_text("SCREEN")
        (self.static / "login.html").write_text("LOGIN")
        self.state = {"state": "live", "moderator": "alice", "agenda": [{"who": "dave"}], "holder": "dave"}
        self.calls = []
        self.user = None

        def backend_json(user, method, path, body=None, timeout=20):
            self.calls.append((user, method, path, body))
            if path.startswith("/meet/practice-file"):
                return 200, {"by": user, "session": "abcdefabcdef", "file": "練習.png"}
            if path.startswith("/meet/practice-screen"):
                if user != "erin":
                    return 404, {"error": "no such node"}
                return 200, {"meeting": {"state": "live", "presenter": "erin", "agenda": [{"who": "erin", "nodes": [NODE]}],
                                         "turn": 0, "cur": NODE, "practice": True}, "nodes": [{"id": NODE, "title": "練習の枝"}]}
            if path.startswith(f"/meet/{MID}/screen-file"):
                return 200, {"by": "bob", "session": "abcdefabcdef", "file": "図 1.png"}
            if path.startswith(f"/meet/{MID}/screen"):
                if user not in (self.state["moderator"], "dave"):
                    return 404, {"error": "no such meeting"}
                return 200, {"meeting": dict(self.state, id=MID), "nodes": [{"id": NODE, "title": "実験"}]}
            return 200, {"ok": True}
        proxied = self.proxied = []

        def proxy(handler, method, path, qs_raw="", target_username=None, on_success=None, as_user=None):
            proxied.append((method, path, as_user, target_username))
            return handler._send_json(200, {"proxied": True})
        self.key = "k" * 43
        tree = lambda req: {"ok": True, "meeting": MID, "moderator": "alice"} if req.get("key") == self.key else None
        for k, v in {"STATIC_DIR": self.static, "backend_json": backend_json, "_meet_screens": {}, "_meet_share": {},
                     "tree_gateway_call": tree}.items():
            p = mock.patch.object(G, k, v)
            p.start()
            self.addCleanup(p.stop)
        d = Path(tempfile.mkdtemp(prefix="aiza-test-pass-"))
        (d / "key").write_text("ab" * 32)
        (d / "conf.json").write_text(json.dumps({"domain": "lab.example", "accounts": ["TV@lab.example", "x@other.example"]}))
        self.lab = {"alice", "dave", "erin", "frank", "gina"}
        for k, v in {"MEET_PASS_KEY_FILE": str(d / "key"), "MEET_SCREEN_CONF": str(d / "conf.json"),
                     "meet_lab_users": lambda: set(self.lab)}.items():
            p = mock.patch.object(G, k, v)
            p.start()
            self.addCleanup(p.stop)
        self.passdir = d
        for k, v in {"_proxy_to_backend": proxy, "_current_username": lambda h: self.user}.items():
            p = mock.patch.object(G.Handler, k, v)
            p.start()
            self.addCleanup(p.stop)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), G.Handler)
        threading.Thread(target=self.server.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def req(self, method, path, cookie=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        h = {"Content-Type": "application/json"}
        if cookie:
            h["Cookie"] = cookie
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse()
        data = r.read()
        headers = {k.lower(): v for k, v in r.getheaders()}
        c.close()
        try:
            data = json.loads(data)
        except ValueError:
            pass
        return r.status, headers, data

    def pass_ck(self, kind="acct", ident="tv@lab.example", **kw):
        return f"{G.MEET_PASS_COOKIE}={G.meet_pass_make(kind, ident, **kw)}"

    def screen(self, name=None):
        st, h, d = self.req("POST", "/agents/meet/screen/code", self.pass_ck(), {"name": name} if name else None)
        self.assertEqual(st, 200)
        ck = h["set-cookie"]
        self.assertIn("HttpOnly", ck)
        self.assertIn("Path=/agents/meet/screen", ck)
        ck = ck.split(";")[0]
        return ck, G._meet_screens[ck.split("=", 1)[1]]["id"]

    def pair(self, sid, user="alice"):
        self.user = user
        try:
            return self.req("POST", "/agents/api/meet/pair", body={"meeting": MID, "screen": sid})
        finally:
            self.user = None

    def listed(self, user="alice"):
        self.user = user
        try:
            return self.req("GET", "/agents/api/meet/screens")
        finally:
            self.user = None

    def test_the_page_opens_without_login(self):
        st, _, d = self.req("GET", "/screen")
        self.assertEqual((st, d), (200, b"SCREEN"))

    def test_the_first_address_goes_on_to_screen(self):
        # /screen since 2026-12-10: a screen left open, a bookmark -- sent on
        for p in ("/agents/meet/screen", "/agents/meet/screen/"):
            st, h, _ = self.req("GET", p)
            self.assertEqual((st, h.get("location")), (302, "/screen"))

    def test_a_screen_needs_the_pass_of_a_roster_login(self):
        # no pass: where to log in, and no screen
        st, h, d = self.req("POST", "/agents/meet/screen/code")
        self.assertEqual((st, d), (401, {"error": "login", "login": "/agents/meet/screen/login"}))
        self.assertNotIn("set-cookie", h)
        self.assertEqual(G._meet_screens, {})
        bad = [
            f"{G.MEET_PASS_COOKIE}=xx.yy",                                       # not signed
            self.pass_ck(ident="old@lab.example"),                                # an account taken off the list
            self.pass_ck("user", "zoe"),                                          # not in the lab group
            self.pass_ck("dom", "@old.example"),                                  # another domain
            self.pass_ck(now=G.time.time() - G.MEET_PASS_TTL - 10),               # past its 7 days
        ]
        good = self.pass_ck("user", "dave")
        (self.passdir / "key").write_text("cd" * 32)                              # a new key ends every pass
        bad.append(good)
        for ck in bad:
            self.assertEqual(self.req("POST", "/agents/meet/screen/code", ck)[0], 401, ck)
        self.assertEqual(self.req("POST", "/agents/meet/screen/code", self.pass_ck("user", "dave"))[0], 200)
        self.assertEqual(self.req("POST", "/agents/meet/screen/code", self.pass_ck())[0], 200)   # the list is read lowercased
        self.assertEqual(self.req("POST", "/agents/meet/screen/code", self.pass_ck("dom", "@lab.example"))[0], 200)
        self.lab.discard("dave")                                                  # out of the lab: the pass stops
        self.assertEqual(self.req("POST", "/agents/meet/screen/code", self.pass_ck("user", "dave"))[0], 401)

    def test_the_pass_holds_no_name(self):
        v = G.meet_pass_make("user", "dave")
        body = G.base64.urlsafe_b64decode(v.split(".")[0] + "==").decode()
        self.assertNotIn("dave", body)
        self.assertEqual(sorted(json.loads(body)), ["h", "iat", "k"])

    def test_open_then_picked_then_view(self):
        ck, sid = self.screen("3F 会議室")
        d = self.req("GET", "/agents/meet/screen/state", ck)[2]
        self.assertEqual((d["paired"], d["name"]), (False, "3F 会議室"))
        self.assertEqual(len(d["mark"]), 2)
        self.assertNotIn("id", d)
        self.assertEqual(self.req("GET", "/agents/meet/screen/state")[0], 401)          # no cookie
        # the list: lab members only, the id not the cookie
        self.assertEqual(self.listed(None)[0], 401)
        self.assertEqual(self.listed("zoe")[0], 403)
        st, _, d = self.listed()
        self.assertEqual(d["screens"], [{"id": sid, "name": "3F 会議室", "mark": d["screens"][0]["mark"], "kind": "acct", "busy": False}])
        self.assertNotIn(ck.split("=", 1)[1], json.dumps(d))
        self.assertEqual(self.pair("0" * 16)[0], 404)
        st, _, d = self.pair(sid)
        self.assertEqual((st, d["screen"]["name"]), (200, "3F 会議室"))
        self.assertIn(("alice", "POST", "/tree", {"op": "meet", "action": "screen", "meeting": MID}), self.calls)
        self.assertTrue(self.listed()[2]["screens"][0]["busy"])
        st, _, d = self.req("GET", "/agents/meet/screen/state?lang=en", ck)
        self.assertTrue(d["paired"])
        self.assertEqual(d["screen"]["name"], "3F 会議室")
        self.assertEqual(d["nodes"][0]["id"], NODE)
        self.assertIn(("alice", "GET", f"/meet/{MID}/screen?lang=en", None), self.calls)
        # another meeting may not take it
        self.assertEqual(self.pair(sid)[0], 409)
        # a file: from the backend of whoever marked it, as them
        st, _, d = self.req("GET", f"/agents/meet/screen/file?node={NODE}&i=0", ck)
        self.assertEqual(self.proxied, [("GET", "/sessions/abcdefabcdef/files/%E5%9B%B3%201.png", "bob", None)])
        self.assertEqual(self.req("GET", "/agents/meet/screen/file?node=../x&i=0", ck)[0], 400)
        # the meeting ends: open again
        self.state["state"] = "ended"
        d = self.req("GET", "/agents/meet/screen/state", ck)[2]
        self.assertFalse(d["paired"])
        self.assertEqual(d["name"], "3F 会議室")

    def test_a_stopped_screen_leaves_the_list_in_a_minute(self):
        ck, sid = self.screen()
        for s in G._meet_screens.values():
            s["seen"] -= G.MEET_SCREEN_IDLE - 5
        self.assertEqual(self.req("GET", "/agents/meet/screen/state", ck)[0], 200)      # polling keeps it
        for s in G._meet_screens.values():
            s["seen"] -= G.MEET_SCREEN_IDLE + 1
        self.assertEqual(self.listed()[2]["screens"], [])
        self.assertEqual(self.pair(sid)[0], 404)
        self.assertEqual(self.req("GET", "/agents/meet/screen/state", ck)[0], 401)

    def test_too_many_open_a_new_one_is_refused(self):
        with mock.patch.object(G, "MEET_SCREENS_FREE_MAX", 2):
            a, _ = self.screen()
            self.screen()
            st, h, _ = self.req("POST", "/agents/meet/screen/code", self.pass_ck())
            self.assertEqual(st, 503)
            self.assertEqual(self.req("GET", "/agents/meet/screen/state", a)[0], 200)     # the old ones stay

    def test_names(self):
        a, _ = self.screen("会議室")
        b, _ = self.screen("会議室")                                  # taken: opened with none
        self.assertEqual(self.req("GET", "/agents/meet/screen/state", b)[2]["name"], "")
        self.assertEqual(self.req("POST", "/agents/meet/screen/name", b, {"name": "会議室"})[0], 409)
        self.req("POST", "/agents/meet/screen/name", a, {"name": "Room A"})
        self.assertEqual(self.req("POST", "/agents/meet/screen/name", b, {"name": "ＲＯＯＭ ａ"})[0], 409)   # looks the same
        self.assertEqual(self.req("POST", "/agents/meet/screen/name", b, {"name": " 2F\u202e\x07  ゼミ室" + "x" * 40})[0], 200)
        self.assertEqual(self.req("GET", "/agents/meet/screen/state", b)[2]["name"], ("2F ゼミ室" + "x" * 40)[:G.MEET_NAME_MAX])
        self.assertEqual(self.req("POST", "/agents/meet/screen/name", None, {"name": "x"})[0], 401)

    def test_only_ones_own_meeting(self):
        ck, sid = self.screen()
        self.state["moderator"] = "carol"
        self.state["agenda"] = []
        self.assertEqual(self.pair(sid)[0], 404)
        self.assertFalse(self.req("GET", "/agents/meet/screen/state", ck)[2]["paired"])

    def test_unpaired_screen_reads_no_file(self):
        ck, sid = self.screen()
        self.assertEqual(self.req("GET", f"/agents/meet/screen/file?node={NODE}&i=0", ck)[0], 401)
        self.assertEqual(self.proxied, [])

    def test_a_presenter_joins_it_and_the_meeting_keeps_it(self):
        ck, sid = self.screen()
        self.assertEqual(self.pair(sid, user="dave")[0], 200)           # a presenter in the agenda
        self.calls.clear()
        self.assertTrue(self.req("GET", "/agents/meet/screen/state", ck)[2]["paired"])
        self.assertEqual(self.calls[0][0], "alice")      # read through the moderator's backend

    def test_unpair_by_who_joined_it_or_the_moderator(self):
        a, sa = self.screen()
        b, sb = self.screen()
        self.pair(sa, user="dave")
        self.pair(sb, user="alice")
        self.user = "dave"                              # a presenter: the one they joined only
        self.assertEqual(self.req("POST", "/agents/api/meet/unpair", body={"meeting": MID})[0], 200)
        self.user = None
        self.assertFalse(self.req("GET", "/agents/meet/screen/state", a)[2]["paired"])
        self.assertTrue(self.req("GET", "/agents/meet/screen/state", b)[2]["paired"])
        self.pair(sa, user="dave")
        self.user = "alice"                             # the moderator: all of the meeting
        self.assertEqual(self.req("POST", "/agents/api/meet/unpair", body={"meeting": MID})[0], 200)
        self.user = None
        self.assertFalse(self.req("GET", "/agents/meet/screen/state", a)[2]["paired"])
        self.assertFalse(self.req("GET", "/agents/meet/screen/state", b)[2]["paired"])

    # the login of the room's PC (2026-12-10): its own state, no aiza session
    def login_patches(self, claims, users=()):
        got = []
        for k, v in {"load_oauth_client": lambda: {"client_id": "cid", "client_secret": "s"},
                     "find_usernames_for_email": lambda e: list(users)}.items():
            x = mock.patch.object(G, k, v)
            x.start()
            self.addCleanup(x.stop)
        x = mock.patch.object(G.Handler, "_exchange_code_for_claims", lambda h, c, code: got.append(code) or dict(claims))
        x.start()
        self.addCleanup(x.stop)
        return got

    def start_login(self):
        st, h, _ = self.req("GET", "/agents/meet/screen/login")
        self.assertEqual(st, 302)
        loc = h["location"]
        self.assertIn("hd=lab.example", loc)
        self.assertIn("nonce=", loc)
        ck = h["set-cookie"].split(";")[0]
        self.assertTrue(ck.startswith(G.MEET_LOGIN_COOKIE + "="))
        state, nonce = ck.split("=", 1)[1].split(".")
        return ck, state, nonce

    def finish(self, ck, state):
        return self.req("GET", f"/agents/oauth2callback?code=c1&state={state}", ck)

    def test_screen_login_a_screen_account(self):
        claims = {"email": "TV@lab.example", "email_verified": True, "hd": "lab.example"}
        self.login_patches(claims)
        ck, state, nonce = self.start_login()
        claims["nonce"] = nonce
        self.login_patches(claims)
        st, h, _ = self.finish(ck, state)
        self.assertEqual((st, h["location"]), (302, "/screen"))
        sc = h["set-cookie"]
        self.assertIn(G.MEET_PASS_COOKIE + "=", sc)
        self.assertIn("Path=/agents/meet/screen", sc)
        self.assertNotIn(G.SESSION_COOKIE, sc)                         # no aiza login comes of it
        v = re.search(G.MEET_PASS_COOKIE + r"=([^;,]+)", sc).group(1)
        self.assertEqual(G.meet_pass_check(v), "acct")

    def test_screen_login_a_lab_member_and_refusals(self):
        base = {"email": "dave@lab.example", "email_verified": True, "hd": "lab.example"}
        for claims, users, want in (
                (dict(base), ["dave"], 302),
                (dict(base), ["zoe"], 302),                                # the domain is enough (the user, 12-10)
                (dict(base), [], 302),
                (dict(base, hd=None), ["dave"], 403),                      # no hd in the token: not the domain's
                (dict(base, hd="other.example"), ["dave"], 403),           # the token's hd, not the request's
                (dict(base, email="dave@other.example"), ["dave"], 403),
                (dict(base, email_verified=False), ["dave"], 403),
                (dict(base, nonce="wrong"), ["dave"], 403)):
            self.login_patches({})
            ck, state, nonce = self.start_login()
            claims.setdefault("nonce", nonce)
            self.login_patches(claims, users)
            st, h, _ = self.finish(ck, state)
            self.assertEqual(st, want, (claims, users))
            if want != 302:
                self.assertNotIn(G.MEET_PASS_COOKIE + "=a", h.get("set-cookie", "").replace(G.MEET_PASS_COOKIE + "=;", ""))

    def test_any_account_of_the_domain(self):
        claims = {"email": "ob@lab.example", "email_verified": True, "hd": "lab.example"}
        self.login_patches({})
        ck, state, nonce = self.start_login()
        claims["nonce"] = nonce
        self.login_patches(claims, [])
        st, h, _ = self.finish(ck, state)
        self.assertEqual(st, 302)
        v = re.search(G.MEET_PASS_COOKIE + r"=([^;,]+)", h["set-cookie"]).group(1)
        self.assertEqual(G.meet_pass_check(v), "dom")
        self.assertNotIn(G.SESSION_COOKIE, h["set-cookie"])
        # the settings name another domain: that pass is over
        (self.passdir / "conf.json").write_text(json.dumps({"domain": "new.example", "accounts": []}))
        self.assertIsNone(G.meet_pass_check(v))

    def test_the_two_logins_never_cross(self):
        got = self.login_patches({"email": "tv@lab.example", "email_verified": True, "hd": "lab.example"})
        ck, state, nonce = self.start_login()
        # the screen's state against the aiza login's cookie only: refused, nothing exchanged
        st, h, _ = self.req("GET", f"/agents/oauth2callback?code=c1&state={state}", f"{G.OAUTH_STATE_COOKIE}=other")
        self.assertEqual(st, 400)
        self.assertEqual(got, [])
        # the aiza login's state is never taken as the screen's
        st, h, _ = self.req("GET", "/agents/oauth2callback?code=c1&state=plain",
                            f"{G.OAUTH_STATE_COOKIE}=plain; {G.MEET_LOGIN_COOKIE}={state}.{nonce}")
        self.assertNotIn(G.MEET_PASS_COOKIE, h.get("set-cookie", ""))

    def test_no_online_room_set(self):
        # none configured: the view address is framed nowhere and gives no CORS
        for k, v in {"MEET_VIEW_ORIGIN": "", "MEET_VIEW_FRAMERS": "'none'"}.items():
            x = mock.patch.object(G, k, v)
            x.start()
            self.addCleanup(x.stop)
        st, h, _ = self.req("GET", f"/agents/meet/v/{self.key}")
        csp = h.get("content-security-policy-report-only") or h.get("content-security-policy")
        self.assertIn("frame-ancestors 'none'", csp)
        st, h, _ = self.req("GET", f"/agents/meet/v/{self.key}/state?lang=en")
        self.assertNotIn("access-control-allow-origin", h)

    def test_the_origin_is_read_from_its_file(self):
        d = Path(tempfile.mkdtemp(prefix="aiza-test-origin-"))
        f = d / "meet-view-origin"
        with mock.patch.object(G, "MEET_VIEW_ORIGIN_CONF", str(f)):
            self.assertEqual(G._meet_view_origin_conf(), "")
            f.write_text("https://meet.example\n")
            self.assertEqual(G._meet_view_origin_conf(), "https://meet.example")
            f.write_text("javascript:alert(1)\n")
            self.assertEqual(G._meet_view_origin_conf(), "")
        # the env's value goes through the same check (漏洩対策 12-06)
        for bad in ("*", "https://meet.example; script-src *", "https://meet.example/path", "http://meet.example"):
            self.assertEqual(G._meet_view_origin_ok(bad), "")
        self.assertEqual(G._meet_view_origin_ok(" https://meet.example:8443 "), "https://meet.example:8443")

    def test_online_room_address(self):
        # the page: framed by the online meeting room only (its origin set per deployment)
        for k, v in {"MEET_VIEW_ORIGIN": "https://meet.example", "MEET_VIEW_FRAMERS": "https://meet.example"}.items():
            x = mock.patch.object(G, k, v)
            x.start()
            self.addCleanup(x.stop)
        st, h, _ = self.req("GET", f"/agents/meet/v/{self.key}")
        self.assertEqual(st, 200)
        csp = h.get("content-security-policy-report-only") or h.get("content-security-policy")
        self.assertIn("frame-ancestors https://meet.example", csp)
        self.assertNotIn("set-cookie", h)
        # the state: through the moderator's backend, CORS for the room without credentials
        st, h, d = self.req("GET", f"/agents/meet/v/{self.key}/state?lang=en")
        self.assertEqual((st, d["paired"], d["nodes"][0]["id"]), (200, True, NODE))
        self.assertEqual(h["access-control-allow-origin"], "https://meet.example")
        self.assertNotIn("access-control-allow-credentials", h)
        self.assertIn(("alice", "GET", f"/meet/{MID}/screen?lang=en", None), self.calls)
        st, _, _ = self.req("GET", f"/agents/meet/v/{self.key}/file?node={NODE}&i=0")
        self.assertEqual(self.proxied[-1], ("GET", "/sessions/abcdefabcdef/files/%E5%9B%B3%201.png", "bob", None))
        # a wrong key, or the meeting over: nothing
        self.assertEqual(self.req("GET", f"/agents/meet/v/{'x' * 43}/state")[0], 404)

    def test_the_room_screen_may_frame_links(self):
        st, h, _ = self.req("GET", "/screen")
        csp = h.get("content-security-policy-report-only") or h.get("content-security-policy")
        self.assertIn("frame-src 'self' https:", csp)
        self.assertIn("frame-ancestors 'self'", csp)

    def as_(self, user, method, path, body=None, cookie=None):
        self.user = user
        try:
            return self.req(method, path, cookie, body)
        finally:
            self.user = None

    def test_screen_share_signalling(self):
        ck, sid = self.screen()
        self.pair(sid)
        other, _ = self.screen()                           # a screen of no meeting: nothing
        self.assertEqual(self.req("GET", "/agents/meet/screen/share", other)[0], 401)
        # only the presenter now (dave holds it), not the moderator nor anyone else
        self.assertEqual(self.as_("alice", "POST", "/agents/api/meet/share", {"meeting": MID, "action": "start"})[0], 403)
        st, _, d = self.as_("dave", "POST", "/agents/api/meet/share", {"meeting": MID, "action": "start"})
        self.assertEqual(st, 200)
        share = d["share"]
        self.assertEqual(self.req("GET", "/agents/meet/screen/share", ck)[2], {"share": share, "offer": None})
        self.assertEqual(self.req("POST", "/agents/meet/screen/share", ck, {"action": "want", "share": share})[0], 200)
        peers = self.as_("dave", "GET", f"/agents/api/meet/share?meeting={MID}")[2]["peers"]
        self.assertEqual([(p["offered"], p["answer"]) for p in peers], [(False, None)])
        self.assertEqual(self.as_("dave", "POST", "/agents/api/meet/share",
                                  {"meeting": MID, "action": "offer", "peer": peers[0]["peer"], "sdp": "v=0 offer"})[0], 200)
        self.assertEqual(self.req("GET", "/agents/meet/screen/share", ck)[2]["offer"], "v=0 offer")
        self.req("POST", "/agents/meet/screen/share", ck, {"action": "answer", "share": share, "sdp": "v=0 answer"})
        peers = self.as_("dave", "GET", f"/agents/api/meet/share?meeting={MID}")[2]["peers"]
        self.assertEqual(peers[0]["answer"], "v=0 answer")
        # a stale share id is refused; stopping ends it for the screen
        self.assertEqual(self.req("POST", "/agents/meet/screen/share", ck, {"action": "want", "share": "old"})[0], 409)
        self.as_("dave", "POST", "/agents/api/meet/share", {"meeting": MID, "action": "stop"})
        self.assertEqual(self.req("GET", "/agents/meet/screen/share", ck)[2], {"share": None})
        # the turn moves on: dave may not start again
        self.state["holder"] = "alice"
        self.assertEqual(self.as_("dave", "POST", "/agents/api/meet/share", {"meeting": MID, "action": "start"})[0], 403)

    # ▶ 練習する on the room's screen (the deployment notes, 2026-12-03)
    def practice(self, action, user="erin", **kw):
        self.user = user
        try:
            return self.req("POST", "/agents/api/meet/practice", body=dict({"action": action, "nodes": [NODE], "cur": NODE}, **kw))
        finally:
            self.user = None

    def test_practice_follows_and_tells_no_one(self):
        ck, sid = self.screen("ゼミ室")
        self.assertEqual(self.practice("pair", screen="0" * 16)[0], 404)
        self.assertEqual(self.practice("pair", user=None, screen=sid)[0], 401)
        self.assertEqual(self.practice("pair", user="frank", screen=sid)[0], 404)     # not their items
        st, _, d = self.practice("pair", screen=sid, links=[{"url": "https://example.org/a", "title": "A"}])
        self.assertEqual((st, d["screen"]["name"]), (200, "ゼミ室"))
        st, _, d = self.req("GET", "/agents/meet/screen/state?lang=en", ck)
        self.assertTrue(d["paired"] and d["practice"])
        self.assertEqual(d["screen"]["name"], "ゼミ室")
        self.assertEqual(d["meeting"]["mode"], "tree")
        self.assertEqual(d["meeting"]["agenda"][0]["links"], [{"url": "https://example.org/a", "title": "A", "embed": False}])
        self.assertIn(("erin", "GET", f"/meet/practice-screen?nodes={NODE}&cur={NODE}&lang=en", None), self.calls)
        # 画面分け: the screen within the item
        self.assertEqual(d["meeting"]["page"], 0)
        self.assertEqual(self.practice("show", page=2)[0], 200)
        self.assertEqual(self.req("GET", "/agents/meet/screen/state", ck)[2]["meeting"]["page"], 2)
        self.assertEqual(self.practice("show", page=-1)[0], 400)
        # the phone moves: a figure full size
        self.assertEqual(self.practice("show", mode="material", material={"kind": "file", "node": NODE, "i": 2})[0], 200)
        d = self.req("GET", "/agents/meet/screen/state", ck)[2]
        self.assertEqual((d["meeting"]["mode"], d["meeting"]["material"]), ("material", {"kind": "file", "i": 2, "node": NODE}))
        self.req("GET", f"/agents/meet/screen/file?node={NODE}&i=2", ck)
        self.assertEqual(self.proxied[-1], ("GET", "/sessions/abcdefabcdef/files/%E7%B7%B4%E7%BF%92.png", "erin", None))
        self.assertIn(("erin", "GET", f"/meet/practice-file?nodes={NODE}&node={NODE}&i=2", None), self.calls)
        # nothing told or recorded: no /tree write
        self.assertFalse([c for c in self.calls if c[1] == "POST"])
        # someone else may not take it; bad input refused
        self.assertEqual(self.practice("pair", user="frank", screen=sid)[0], 404)
        self.assertEqual(self.practice("show", cur="n000000000000")[0], 400)
        self.assertEqual(self.practice("show", links=[{"url": "javascript:x"}])[0], 400)
        # closed: let go
        self.assertEqual(self.practice("unpair")[0], 200)
        self.assertFalse(self.req("GET", "/agents/meet/screen/state", ck)[2]["paired"])
        self.assertEqual(self.practice("show")[0], 404)          # the phone learns it is gone
        self.assertEqual(self.req("GET", f"/agents/meet/screen/file?node={NODE}&i=0", ck)[0], 401)

    def test_practice_lets_go_after_two_hours(self):
        ck, sid = self.screen()
        self.assertEqual(self.practice("pair", screen=sid)[0], 200)
        for s in G._meet_screens.values():
            s["practice"]["exp"] -= G.MEET_PRACTICE_TTL + 1
        self.assertFalse(self.req("GET", "/agents/meet/screen/state", ck)[2]["paired"])
        self.assertEqual(self.practice("show")[0], 404)

    def test_a_practicing_screen_and_a_meetings_are_not_taken(self):
        # 2026-12-10 (漏洩対策): in use, by a meeting or a practice, is not picked
        ck, sid = self.screen()
        self.assertEqual(self.practice("pair", screen=sid)[0], 200)
        self.assertEqual(self.pair(sid)[2], {"error": "busy"})
        self.assertTrue(self.listed()[2]["screens"][0]["busy"])
        self.assertTrue(self.req("GET", "/agents/meet/screen/state", ck)[2]["practice"])
        for s in G._meet_screens.values():
            s["practice"]["user"] = "gina"
        self.assertEqual(self.practice("pair", screen=sid)[2], {"error": "other"})
        self.assertEqual(self.practice("unpair", user="gina")[0], 200)
        self.assertEqual(self.pair(sid)[0], 200)
        st, _, d = self.practice("pair", screen=sid)
        self.assertEqual((st, d["error"]), (409, "meeting"))
        self.assertTrue(self.req("GET", "/agents/meet/screen/state", ck)[2]["paired"])

if __name__ == "__main__":
    unittest.main()
