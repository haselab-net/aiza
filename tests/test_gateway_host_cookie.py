"""The login's cookie has a __Host- name (2026-12-24): a page of another name of the same domain cannot put another
login in its place. The names before it are read only for a login the version before made, and nobody is logged out
by the update, by putting that version back, or by updating again.

    python3 -m unittest discover -s tests -v
"""
import http.client
import importlib.machinery
import importlib.util
import json
import unittest
from pathlib import Path
from unittest import mock

import test_gateway_proxy as base
from site_ext import needs_site
from test_gateway_proxy import G, ME

ROOT = Path(__file__).resolve().parent.parent
HOST, OLD = "__Host-aiza_session", "aiza_session"


def load(path):
    loader = importlib.machinery.SourceFileLoader("host_cookie_" + path.name.replace("-", "_"), str(path))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


class Jar(dict):
    """A browser's cookies for this one name."""
    def take(self, headers):
        for h in headers:
            k, v = h.split(";", 1)[0].split("=", 1)
            if k.startswith("__Host-"):
                assert "; Secure" in h and "; Path=/;" in h + ";" and "domain" not in h.lower(), h
            if v and "Max-Age=0" not in h:
                self[k] = v
            else:
                self.pop(k, None)

    def header(self):
        return "; ".join(f"{k}={v}" for k, v in self.items())


class HostCookieTest(base.ProxyTest):
    # the fixture only: the other file's tests are its own
    for _n in [n for n in dir(base.ProxyTest) if n.startswith("test")]:
        locals()[_n] = None
    del _n

    def ask(self, jar, method="GET", path="/api/me"):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        c.request(method, G.BASE_PATH + path, headers={"Cookie": jar.header() if isinstance(jar, Jar) else jar})
        r = c.getresponse()
        r.read()
        got = [v for k, v in r.getheaders() if k.lower() == "set-cookie"]
        c.close()
        if isinstance(jar, Jar):
            jar.take(got)
        return r.status

    # ---- the version before: its store has no "hc", it knows the old name only
    def _store(self, change):
        d = json.loads(G.SESSION_STORE_PATH.read_text())
        change(d["sessions"])
        G.SESSION_STORE_PATH.write_text(json.dumps(d))

    def before_login(self):
        v, _ = G.make_session_cookie(ME)
        jti = json.loads(G.unsign(v))["jti"]
        self._store(lambda s: s[jti].pop("hc", None))
        return v

    def before_request(self, jar):
        """One request to the version before (it reads, rotates and sets the old name; new records have no mark)."""
        had = set(json.loads(G.SESSION_STORE_PATH.read_text())["sessions"])
        rec = json.loads(G.SESSION_STORE_PATH.read_text())["sessions"][json.loads(G.unsign(jar[OLD]))["jti"]]
        user, header, _, _ = G.check_and_rotate_session(jar[OLD], True)
        self._store(lambda s: [r.pop("hc", None) for j, r in s.items() if j not in had])
        self.assertEqual((user, rec["u"]), (ME, ME))
        if header:
            jar[OLD] = header.split(";", 1)[0].split("=", 1)[1]

    def test_another_logins_old_cookie_never_wins(self):
        for evil in (G.make_session_cookie(ME)[0], self.before_login()):
            for hdr in (f"{HOST}={self.cookie}; {OLD}={evil}", f"{OLD}={evil}; {HOST}={self.cookie}",
                        f"{HOST}={self.cookie}; {OLD}={evil}; {OLD}={self.cookie}; aigw_session={evil}"):
                h = G.Handler.__new__(G.Handler)
                h.headers = http.client.HTTPMessage()
                h.headers["Cookie"] = hdr
                self.assertEqual(h._current_username(), ME)
                self.assertEqual(h._pending_chain, self.chain, hdr)

    def test_a_login_of_this_version_is_not_taken_by_the_old_name(self):
        self.assertEqual(self.ask(f"{OLD}={self.cookie}"), 401)
        self.assertEqual(self.ask(f"aigw_session={self.cookie}"), 401)
        self.assertEqual(self.ask(f"{HOST}={self.cookie}"), 200)

    def test_an_odd_cookie_beside_it_hides_nothing(self):
        for odd in ('x={"a":1}', "a b=1", "=; ;;", 'q="'):
            self.assertEqual(self.ask(f"{odd}; {HOST}={self.cookie}"), 200, odd)

    def test_a_name_with_an_odd_byte_before_it_is_another_name(self):
        # a browser lets any page of the domain set these: they do not begin with "__Host-"
        evil = G.make_session_cookie(ME)[0]
        for b in "\xa0\x85\x1c\x1d\x1e\x1f\x0b\x0c":
            for name in (b + HOST, HOST + b):
                with self.subTest(name):
                    self.assertEqual(self.ask(f"{name}={evil}"), 401)
                    for hdr in (f"{name}={evil}; {HOST}={self.cookie}", f"{HOST}={self.cookie}; {name}={evil}"):
                        h = G.Handler.__new__(G.Handler)
                        h.headers = http.client.HTTPMessage()
                        h.headers["Cookie"] = hdr
                        self.assertEqual((h._current_username(), h._pending_chain), (ME, self.chain))
        for name in (n for n in vars(G) if n.endswith("_COOKIE") and isinstance(getattr(G, n), str)):
            self.assertNotIn(getattr(G, name), G.Cookies(f"\xa0{getattr(G, name)}=v"), name)
        self.assertEqual(self.ask(f" \t{HOST}={self.cookie}\t ;x=1"), 200)

    def test_a_value_that_is_not_ascii_is_only_refused(self):
        for v in ("a.\xe9", "\xe9.a", "\xe9", "a.b.\xff"):
            for name in (OLD, HOST, "aigw_session"):
                self.assertEqual(self.ask(f"{name}={v}"), 401, (name, v))
            self.assertEqual(self.ask(f"{OLD}={v}; {HOST}={self.cookie}"), 200, v)
            self.assertEqual(self.ask(f"{OLD}={v}; {OLD}={self.before_login()}"), 200, v)
            with mock.patch.object(G, "load_oauth_client", lambda: {"client_id": "c", "client_secret": "x"}):
                self.assertEqual(self.ask(f"{G.MEET_LOGIN_COOKIE}={v}", path="/oauth2callback?code=c&state=%C3%BC"), 400, v)
            with mock.patch.object(G, "_meet_pass_key", lambda: b"k"):
                self.assertIsNone(G.meet_pass_check(v))
            jar = Jar({OLD: v, HOST: G.make_session_cookie(ME)[0]})
            self.assertEqual(self.ask(jar, "POST", "/logout"), 200, v)
            self.assertEqual(dict(jar), {})

    def test_the_update_logs_nobody_out(self):
        jar = Jar({OLD: self.before_login()})
        self.assertEqual(self.ask(jar), 200)
        self.assertEqual(jar[HOST], jar[OLD])           # at the first request, not at the next rotation
        for _ in range(12):
            self.clock.now += 301
            self.assertEqual(self.ask(jar), 200)
            self.assertEqual(jar[HOST], jar[OLD])       # both kept up: either version knows it
        self.assertEqual(self.ask(f"{OLD}={jar[OLD]}"), 401)     # rotated with the new name seen: the old alone is over

    def test_a_tool_that_keeps_the_old_name_only(self):
        ck = self.before_login()
        for _ in range(4):
            jar = Jar({OLD: ck})
            self.assertEqual(self.ask(jar), 200)
            ck = jar[OLD]
            self.clock.now += 301
        self.clock.now += G.SESSION_ABSOLUTE_TTL
        self.assertEqual(self.ask(f"{OLD}={ck}"), 401)

    def test_the_version_before_put_back_and_updated_again(self):
        jar = Jar({OLD: self.before_login()})
        self.ask(jar)
        self.clock.now += 301
        self.ask(jar)
        fresh = Jar()
        v, exp = G.make_session_cookie(ME)               # and one who logged in on this version
        fresh.take([G._session_set_cookie_header(v, exp), OLD + G._session_set_cookie_header(v, exp)[len(HOST):]])
        for j in (jar, fresh):
            for _ in range(5):                           # put back for 25 minutes: only the old name moves on
                self.clock.now += 301
                self.before_request(j)
            self.assertNotEqual(j[HOST], j[OLD])
            for _ in range(3):                           # updated again: the newer cookie of the same login counts
                self.assertEqual(self.ask(j), 200)
                self.assertEqual(j[HOST], j[OLD])
                self.clock.now += 301

    def test_updated_again_with_a_rotation_under_way(self):
        # the version before rotated, its answer not in yet: the old name holds the one just replaced
        jar = Jar({HOST: self.cookie, OLD: self.cookie})
        for _ in range(2):
            self.clock.now += 301
            self.before_request(jar)
        self.clock.now += 301
        self.before_request(Jar(jar))
        self.clock.now += 5
        self.assertEqual(self.ask(jar), 200)
        self.assertEqual(jar[HOST], jar[OLD])
        self.assertEqual(self.ask(jar), 200)

    def test_logged_in_while_the_version_before_was_back(self):
        jar = Jar({HOST: self.cookie, OLD: self.cookie})
        self.clock.now += G.SESSION_ABSOLUTE_TTL + 1     # that one is over
        jar[OLD] = self.before_login()
        self.assertEqual(self.ask(jar), 200)
        self.assertEqual(jar[HOST], jar[OLD])

    def test_an_answer_overtaken_by_a_rotation(self):
        first = self.before_login()
        self.clock.now += 290
        slow, fast = Jar({OLD: first}), Jar({OLD: first})
        self.ask(slow)
        self.clock.now += 20
        self.ask(fast)                                   # rotated; the slow answer then lands on top of it
        jar = Jar({**fast, HOST: slow[HOST]})
        self.clock.now += 200
        self.assertEqual(self.ask(jar), 200)
        self.assertEqual(jar[HOST], fast[OLD])

    def test_logout_clears_and_ends_every_one(self):
        jar = Jar({HOST: self.cookie, OLD: self.cookie})
        other = self.before_login()
        keep = Jar({HOST: self.cookie, OLD: other})
        self.assertEqual(self.ask(jar, "POST", "/logout"), 200)
        self.assertEqual(dict(jar), {})
        self.ask(keep, "POST", "/logout")
        for v in (self.cookie, other):
            self.assertIsNone(G.check_and_rotate_session(v)[0])

    def test_switched_off(self):
        ck = self.before_login()
        with mock.patch.object(G, "OLD_LOGIN_COOKIE", False):
            self.assertEqual(self.ask(f"{OLD}={ck}"), 401)
            jar = Jar({HOST: self.cookie})
            self.clock.now += 301
            self.assertEqual(self.ask(jar), 200)
            self.assertNotIn(OLD, jar)

    def test_a_login_at_google_during_the_update_starts_again(self):
        with mock.patch.object(G, "load_oauth_client", lambda: {"client_id": "c", "client_secret": "x"}):
            for hdr, want in (("aiza_oauth_state=st", 302), ("aiza_oauth_state=other", 400), ("x=1", 400),
                              ("__Host-aiza_oauth_state=mine; aiza_oauth_state=st", 400)):
                self.assertEqual(self.ask(hdr, path="/oauth2callback?code=c&state=st"), want, hdr)

    def test_a_name_that_came_twice_is_not_taken(self):
        c = G.Cookies("aiza_screen_pass=mine; aiza_screen_pass=theirs; a=1")
        self.assertEqual(("aiza_screen_pass" in c, c["a"].value), (False, "1"))

    @mock.patch.object(G, "STATIC_DIR", ROOT / "static")
    def test_pages_say_who_may_frame_and_open_them(self):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        c.request("GET", G.BASE_PATH + "/", headers={"Cookie": f"{HOST}={self.cookie}"})
        r = c.getresponse()
        r.read()
        for h in ({}, {"If-None-Match": r.headers["ETag"]}):
            c.request("GET", G.BASE_PATH + "/", headers={"Cookie": f"{HOST}={self.cookie}", **h})
            r = c.getresponse()
            r.read()
            self.assertEqual(r.status, 304 if h else 200)
            self.assertIn("frame-ancestors 'self'", r.headers.get_all("Content-Security-Policy"))
            self.assertEqual(r.headers["Cross-Origin-Opener-Policy"], "same-origin-allow-popups")
        c.close()

    def test_reads_that_ask_a_machine(self):
        for p in ("claude-auth", "codex-auth", "container-ip"):
            c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
            c.request("GET", f"{G.BASE_PATH}/api/{p}", headers={"Cookie": f"{HOST}={self.cookie}", "Sec-Fetch-Site": "same-site"})
            self.assertEqual(c.getresponse().status, 403, p)
            c.close()


class ToolsTest(unittest.TestCase):
    """What logs in by a minted cookie works with either version of the gateway and of the minting tool."""
    MINTED = {"name": OLD, "value": "v", "domain": "h.example", "path": "/", "secure": True, "httpOnly": True,
              "sameSite": "Lax", "expires": 9}

    @needs_site
    def test_chrome_autologin(self):
        A = load(ROOT / "ext/site/host/usr/local/sbin/aiza-chrome-autologin")
        self.assertEqual([p["name"] for p in A.cookie_params(self.MINTED)], [OLD])
        old, new = A.cookie_params({**self.MINTED, "host_name": HOST})
        self.assertEqual((old["name"], old["domain"], "url" in old), (OLD, "h.example", False))
        self.assertEqual((new["name"], new["url"], "domain" in new), (HOST, "https://h.example/", False))

    @needs_site
    def test_mint(self):
        M = load(ROOT / "ext/site/host/usr/local/bin/aiza-mint-session-cookie")
        self.assertEqual((M.SESSION_COOKIE, M.HOST_COOKIE), (G.OLD_SESSION_COOKIE, G.SESSION_COOKIE))

    def test_cache_watch(self):
        W = load(ROOT / "bin/aiza-cache-watch")
        api = next(v for v in vars(W).values() if isinstance(v, type) and hasattr(v, "mint"))
        for extra in ({}, {"host_name": HOST}):
            with mock.patch.object(W.subprocess, "run", return_value=mock.Mock(stdout=json.dumps({**self.MINTED, **extra}))):
                self.assertEqual(api("probe").cookies, {OLD: "v", **({HOST: "v"} if extra else {})})


if __name__ == "__main__":
    unittest.main()
