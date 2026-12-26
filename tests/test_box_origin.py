"""The apps in people's boxes on names of their own (AIZA_APPS_BASE, 2026-12-24): the ticket that takes a login there,
the cookie it becomes, who may open what (one's own; another's only at a port its owner opened), and that nothing of
this site is on those names. nginx's part is in test_box_origin_nginx.

    python3 -m unittest discover -s tests -v
"""
import hashlib
import http.client
import importlib.machinery
import importlib.util
import json
import os
import socketserver
import subprocess
import tempfile
import threading
import types
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from unittest import mock

import test_gateway_proxy as base
from test_gateway_proxy import G, ME, OTHER

ROOT = Path(__file__).resolve().parent.parent
BASE, SITE = "box.example.test", "ai.example.test"
PAGE = {"Sec-Fetch-Site": "none", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}


class BoxBackend(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    """A person's backend: where their box is, and who asked, signed."""
    daemon_threads = True

    def __init__(self, path, name, asked, ip="127.0.0.1"):
        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                who = self.headers.get("X-Aiza-Requester")
                asked.append((name, self.path, who))
                out = json.dumps({"ip": ip, "user": who, "exp": 9, "sig": f"{name}-signed"}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
        super().__init__(path, H)


class Boxes(base.ProxyTest):
    """The gateway with two people, their boxes' names, and other people's pages allowed."""
    for _n in [n for n in dir(base.ProxyTest) if n.startswith("test")]:
        locals()[_n] = None      # the fixture only
    del _n

    def setUp(self):
        super().setUp()
        self.asked = []
        for user in (ME, OTHER):
            b = BoxBackend(str(Path(self.tmp.name) / f"{user}-box.sock"), user, self.asked)
            threading.Thread(target=b.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
            old, self.backends[user] = self.backends[user], b
            old.shutdown()
            old.server_close()
        self.ports = Path(self.tmp.name) / "apps-ports.json"
        self.ready = Path(self.tmp.name) / "apps-names"
        self.ready.write_text("*\n")
        for k, v in {"APPS_BASE": BASE, "PUBLIC_HOST": SITE, "SANDBOX_OTHERS": True, "APPS_PORTS_PATH": self.ports, "APPS_READY_PATH": self.ready,
                     "box_view_person_ok": lambda u: u in (ME, OTHER, "third"), "_apps_people": {"at": 0.0, "map": {}},
                     "pwd": types.SimpleNamespace(getpwall=lambda: [types.SimpleNamespace(pw_name=u) for u in ("root", ME, OTHER, "third")],
                                                  getpwnam=G.pwd.getpwnam)}.items():
            p = mock.patch.object(G, k, v)
            p.start()
            self.addCleanup(p.stop)
        self.mine, self.mail = G.apps_label(ME, "devbox"), G.apps_label(ME, "mail")
        self.theirs, self.their_mail = G.apps_label(OTHER, "devbox"), G.apps_label(OTHER, "mail")

    def get(self, host, path, headers=None, method="GET"):
        """-> (status, headers, body)"""
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        try:
            c.request(method, path, headers={"Host": host, **(headers or {})})
            r = c.getresponse()
            return r.status, r.headers, r.read()
        finally:
            c.close()

    def login_cookie(self, value=None):
        return {"Cookie": f"{G.SESSION_COOKIE}={value or self.cookie}"}

    # nginx's three questions
    def say(self, label, uri, cookie="", **h):
        return self.get(f"{label}.{BASE}", "/_box/say", {**PAGE, "X-Box-Why": "login", "X-Box-Uri": uri, "X-Box-Method": "GET", "Cookie": cookie, **h})

    def auth(self, label, cookie, port="3000", owner="", box="", method="GET", **h):
        return self.get(f"{label}.{BASE}", f"{G.BASE_PATH}/api/box-auth",
                        {**PAGE, "Cookie": cookie, "X-Box-Port": port, "X-Sandbox-Owner": owner, "X-Sandbox-Box": box, "X-Box-Method": method, **h})

    def ticket(self, label, uri, login=None):
        """-> (the login address on the box's name or None, the nonce's cookie)"""
        st, h, _ = self.say(label, uri)
        self.assertEqual(st, 302)
        nonce = h["Set-Cookie"].split(";")[0]
        to = urllib.parse.urlsplit(h["Location"])
        self.assertEqual((to.scheme, to.netloc, to.path), ("https", SITE, f"{G.BASE_PATH}/box-ticket"))
        st, h, _ = self.get(SITE, f"{to.path}?{to.query}", {**PAGE, "Sec-Fetch-Site": "same-site", **self.login_cookie(login)})
        self.at_ticket = st
        return (h["Location"] if st == 302 else None), nonce

    def enter(self, label, uri, login=None):
        """The whole way in -> the box's cookie, or None."""
        to, nonce = self.ticket(label, uri, login)
        if to is None:
            return None
        self.assertTrue(to.startswith(f"https://{label}.{BASE}/_box/login?t="), to)
        st, h, _ = self.get(f"{label}.{BASE}", to.split(BASE, 1)[1], {**PAGE, "Cookie": nonce})
        self.assertEqual((st, h["Location"]), (302, uri))
        return h["Set-Cookie"].split(";")[0]

    def open_port(self, owner, port=3000, **kw):
        r = G.peer_handle(owner, {"op": "apps_port", "do": "open", "port": port, **kw})
        self.assertTrue(r["ok"], r)
        return r


class WayInTest(Boxes):
    def test_ones_own(self):
        ck = self.enter(self.mine, "/sandbox/port3000/a%20b?x=%2F1&y=2")
        st, h, _ = self.auth(self.mine, ck)
        self.assertEqual((st, h["X-Container-IP"], h["X-Aiza-User"], h["X-Aiza-Sig"]), (200, "127.0.0.1", ME, f"{ME}-signed"))
        self.assertEqual(self.auth(self.mine, ck, owner=ME)[0], 200)
        mail = self.enter(self.mail, "/sandbox-box/mail/port9100/")
        self.assertEqual(self.auth(self.mail, mail, port="9100", box="mail")[0], 200)
        self.assertEqual(self.asked, [(ME, "/container-ip", ME)] * 2 + [(ME, "/container-ip?box=mail", ME)])

    def test_the_cookies(self):
        st, h, _ = self.say(self.mine, "/sandbox/port3000/")
        self.assertRegex(h["Set-Cookie"], r"^__Host-aiza_box_n=[0-9a-f]{48}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=120$")
        again = self.say(self.mine, "/sandbox/port3000/", h["Set-Cookie"].split(";")[0])[1]       # a second tab: the same one
        self.assertEqual(again["Set-Cookie"], h["Set-Cookie"])
        to, nonce = self.ticket(self.mine, "/sandbox/port3000/")
        got = self.get(f"{self.mine}.{BASE}", to.split(BASE, 1)[1], {**PAGE, "Cookie": nonce})[1]["Set-Cookie"]
        self.assertRegex(got, r"^__Host-aiza_box=[^;]+; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=\d+$")
        self.assertNotIn(self.chain, str(G.unsign(got.split(";")[0].split("=", 1)[1])))

    def test_a_ticket_is_for_one_name_one_browser_once(self):
        uri = "/sandbox/port3000/"
        def use(to, nonce, label=self.mine):
            return self.get(f"{label}.{BASE}", to.split(BASE, 1)[1], {**PAGE, "Cookie": nonce})
        to, nonce = self.ticket(self.mine, uri)
        other_nonce = self.say(self.mine, uri)[1]["Set-Cookie"].split(";")[0]
        for n, label in (("", self.mine), (other_nonce, self.mine), (nonce, self.theirs)):
            st, h, _ = use(to, n, label)
            self.assertEqual((st, h["Set-Cookie"]), (403, None), (n, label))
        self.assertEqual(use(to[:-30].replace("?t=", "?t=x"), nonce)[0] in (403, 404), True)
        self.assertEqual(use(to, nonce)[0], 302)
        self.assertEqual(use(to, nonce)[0], 403)                      # once
        to, nonce = self.ticket(self.mine, uri)
        self.clock.now += G.BOX_TICKET_TTL + 1
        self.assertEqual(use(to, nonce)[0], 403)                      # late
        to, nonce = self.ticket(self.mine, uri)
        self.get(SITE, f"{G.BASE_PATH}/logout", self.login_cookie(), "POST")
        self.assertEqual(use(to, nonce)[0], 403)                      # logged out in between

    def test_used_again_by_one_who_is_in(self):
        to, nonce = self.ticket(self.mine, "/sandbox/port3000/")
        ck = self.enter(self.mine, "/sandbox/port3000/")
        path = to.split(BASE, 1)[1]
        self.assertEqual(self.get(f"{self.mine}.{BASE}", path, {**PAGE, "Cookie": nonce})[0], 302)
        st, h, _ = self.get(f"{self.mine}.{BASE}", path, {**PAGE, "Cookie": f"{nonce}; {ck}"})     # Back, a reload
        self.assertEqual((st, h["Location"]), (302, "/sandbox/port3000/"))

    def test_only_an_address_in_a_box(self):
        h64 = "0" * 64
        for n in ("", "//evil.example.com/", "https://evil.example.com/", "/\\evil.example.com", "/\t/evil.example.com/", "/agents/", "/", "/_box/login",
                  "/sandbox/port3000/../../agents/", "/sandbox/port3000/%2e%2e/x", "/sandbox/port3000/.%2E/x", "/sandbox/port3000/a\\b", "/sandbox/port3000/%5cb",
                  "/sandbox/port3000/\r\nSet-Cookie: a=b", "/sandbox/port3000/\x85", "/sandbox/port3000/#x", "/sandbox/port0/", "/sandbox/port70000/",
                  "/sandbox/port3000evil", "/sandbox/portx/", "/sandbox-box/port3000/", "/sandbox-box-guest/a/mail/port9000/"):
            with self.subTest(n):
                self.assertIsNone(G.apps_path(n))
                q = urllib.parse.quote(n, safe="")
                st, h, _ = self.get(SITE, f"{G.BASE_PATH}/box-ticket?for={self.mine}&h={h64}&next={q}", {**PAGE, **self.login_cookie()})
                self.assertEqual((st, h["Location"]), (400, None))
                st, h, _ = self.get(f"{self.mine}.{BASE}", f"/_box/login?t=x&next={q}", PAGE)
                self.assertEqual((st, h["Location"]), (404, None))
        for n in ("/sandbox/port3000", "/sandbox/port3000/@fs//x?u=https://a/..", "/sandbox/kan/port3000/", "/sandbox-box/mail/port9000/vnc.html?path=a%2Fb"):
            self.assertIsNotNone(G.apps_path(n), n)

    def test_not_logged_in_goes_to_the_login_and_comes_back(self):
        to = self.say(self.mine, "/sandbox/port3000/?a=1&b=2")[1]["Location"].split(SITE, 1)[1]
        st, h, _ = self.get(SITE, to, PAGE)
        self.assertEqual(st, 302)
        path, _, q = h["Location"].partition("?next=")
        self.assertEqual((path, urllib.parse.unquote(q)), (f"{G.BASE_PATH}/login", to))
        self.assertTrue(G.is_safe_next_path(to))

    def test_a_ticket_only_for_a_page_opened(self):
        to = self.say(self.mine, "/sandbox/port3000/")[1]["Location"].split(SITE, 1)[1]
        for h in ({"Sec-Fetch-Dest": "iframe"}, {"Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty"}):
            self.assertEqual(self.get(SITE, to, {**PAGE, **h, **self.login_cookie()})[0], 400)
            self.assertEqual(self.say(self.mine, "/sandbox/port3000/", **h)[0], 401)
        self.assertEqual(self.say(self.mine, "/sandbox/port3000/", **{"X-Box-Method": "POST"})[0], 401)


class WhoMayTest(Boxes):
    def test_a_cookie_is_for_one_name(self):
        self.open_port(OTHER)
        mine, theirs = self.enter(self.mine, "/sandbox/port3000/"), self.enter(self.theirs, f"/sandbox/{OTHER}/port3000/")
        self.assertEqual((self.auth(self.mine, mine)[0], self.auth(self.theirs, theirs)[0]), (200, 200))
        for label, ck, kw in ((self.theirs, mine, {}), (self.mine, theirs, {}), (self.mail, mine, {"box": "mail"}), (self.mine, "", {}),
                              (self.mine, self.login_cookie()["Cookie"], {}), (self.mine, f"{G.BOX_COOKIE}={self.cookie}", {}),
                              (self.mine, mine[:-1] + ("0" if mine[-1] != "0" else "1"), {}), (self.mine, "\xa0" + mine, {})):
            st, h, _ = self.auth(label, ck, **kw)
            self.assertEqual((st, h["X-Box-Why"]), (401, "login"), ck)

    def test_a_ticket_is_not_a_cookie(self):
        to, _ = self.ticket(self.mine, "/sandbox/port3000/")
        t = urllib.parse.parse_qs(urllib.parse.urlsplit(to).query)["t"][0]
        self.assertEqual(self.auth(self.mine, f"{G.BOX_COOKIE}={t}")[0], 401)
        ck = self.enter(self.mine, "/sandbox/port3000/").split("=", 1)[1]
        self.assertIsNone(G.box_take_ticket(ck, self.mine, "x"))
        self.assertEqual(self.get(SITE, f"{G.BASE_PATH}/api/me", self.login_cookie(ck))[0], 401)

    def test_a_logout_counts_at_once(self):
        ck = self.enter(self.mine, "/sandbox/port3000/")
        self.clock.now += 301
        h = self.get(SITE, f"{G.BASE_PATH}/api/me", self.login_cookie())[1]        # the login's cookie moves on: still that login
        self.assertEqual(self.auth(self.mine, ck)[0], 200)
        now = next(v for v in h.get_all("Set-Cookie") if v.startswith(G.SESSION_COOKIE)).split(";")[0].split("=", 1)[1]
        self.get(SITE, f"{G.BASE_PATH}/logout", self.login_cookie(now), "POST")
        self.assertEqual(self.auth(self.mine, ck)[0], 401)

    def test_no_longer_than_the_login(self):
        ck = self.enter(self.mine, "/sandbox/port3000/")
        self.clock.now += G.SESSION_ABSOLUTE_TTL + 1
        self.assertEqual(self.auth(self.mine, ck)[0], 401)

    def test_anothers_only_at_an_open_port(self):
        uri = f"/sandbox/{OTHER}/port3000/"
        self.assertIsNone(self.enter(self.theirs, uri))
        self.assertEqual(self.at_ticket, 403)
        closed = self.get(SITE, f"{G.BASE_PATH}/box-ticket?for={self.theirs}&h={'0' * 64}&next={uri}", {**PAGE, **self.login_cookie()})
        nobody = self.get(SITE, f"{G.BASE_PATH}/box-ticket?for=b{'a' * 15}&h={'0' * 64}&next={uri}", {**PAGE, **self.login_cookie()})
        self.assertEqual((closed[0], closed[2]), (nobody[0], nobody[2]))              # the two look the same
        self.open_port(OTHER)
        ck = self.enter(self.theirs, uri)
        self.asked.clear()
        st, h, _ = self.auth(self.theirs, ck, owner=OTHER)
        self.assertEqual((st, h["X-Aiza-User"], h["X-Aiza-Sig"], self.asked), (200, ME, f"{OTHER}-signed", [(OTHER, "/container-ip", ME)]))
        st, h, _ = self.auth(self.theirs, ck, port="3001")
        self.assertEqual((st, h["X-Box-Why"]), (403, "closed"))
        self.assertTrue(G.peer_handle(OTHER, {"op": "apps_port", "do": "close", "port": 3000})["ok"])
        self.assertEqual(self.auth(self.theirs, ck)[1]["X-Box-Why"], "closed")         # from the next request

    def test_for_some_and_for_a_time(self):
        self.open_port(OTHER, **{"for": ["third"]})
        ck = self.enter(self.mine, "/sandbox/port3000/")
        self.assertIsNone(self.enter(self.theirs, "/sandbox/port3000/"))
        self.open_port(OTHER, **{"for": [ME, "third"], "hours": 2})
        ck = self.enter(self.theirs, "/sandbox/port3000/")
        self.assertEqual(self.auth(self.theirs, ck)[0], 200)
        self.clock.now += 2 * 3600 + 1
        self.assertEqual(self.auth(self.theirs, ck)[1]["X-Box-Why"], "closed")

    def test_the_email_box_is_its_owners(self):
        self.open_port(OTHER, 9100)
        self.assertIsNone(self.enter(self.their_mail, "/sandbox-box/mail/port9100/"))
        ck = self.enter(self.mail, "/sandbox-box/mail/port9100/")
        for label, kw in ((self.mail, {"port": "9100"}), (self.mail, {"port": "9100", "box": "mail", "owner": ME})):     # the devbox's address on it
            self.assertEqual(self.auth(label, ck, **kw)[1]["X-Box-Why"], "bad")
        ck = self.enter(self.mine, "/sandbox/port3000/")
        for kw in ({"box": "mail"}, {"owner": OTHER}, {"port": "0"}, {"port": "x"}, {"port": ""}):
            self.assertEqual(self.auth(self.mine, ck, **kw)[1]["X-Box-Why"], "bad", kw)

    def test_others_closed_by_the_deployment(self):
        self.open_port(OTHER)
        with mock.patch.object(G, "SANDBOX_OTHERS", False):
            self.assertIsNone(self.enter(self.theirs, "/sandbox/port3000/"))
            self.assertIsNotNone(self.enter(self.mine, "/sandbox/port3000/"))

    def test_another_names_page(self):
        ck, me = self.enter(self.mine, "/sandbox/port3000/"), f"https://{self.mine}.{BASE}"
        yes = [{}, {"Sec-Fetch-Site": "same-site"}, {"Sec-Fetch-Site": "cross-site"},       # a link
               {"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty", "method": "POST", "Origin": me},
               {"Upgrade": "websocket", "Origin": me, "Sec-Fetch-Mode": "websocket", "Sec-Fetch-Dest": "websocket"}]
        no = [{"Sec-Fetch-Site": s, **h} for s in ("same-site", "cross-site") for h in (
            {"method": "POST", "Origin": f"https://{SITE}"}, {"Sec-Fetch-Dest": "iframe"}, {"Sec-Fetch-Mode": "no-cors", "Sec-Fetch-Dest": "image"},
            {"Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty", "Origin": f"https://{SITE}"})]
        no += [{"Upgrade": "websocket", "Origin": o} for o in (f"https://{SITE}", f"https://{self.theirs}.{BASE}", "null", me + ".evil", me.replace("https", "http"))]
        no += [{"Upgrade": "websocket"}, {"Sec-Fetch-Site": "none", "Upgrade": "websocket", "Origin": f"https://{SITE}"}]
        for want, hs in ((200, yes), (403, no)):
            for h in hs:
                self.assertEqual(self.auth(self.mine, ck, **h)[0], want, h)

    def test_a_browser_without_those_headers(self):
        ck = self.enter(self.mine, "/sandbox/port3000/")
        def ask(method, **h):
            return self.get(f"{self.mine}.{BASE}", f"{G.BASE_PATH}/api/box-auth", {"Cookie": ck, "X-Box-Port": "3000", "X-Box-Method": method, **h})[0]
        self.assertEqual((ask("GET"), ask("POST", Origin=f"https://{self.mine}.{BASE}"), ask("POST", Origin=f"https://{SITE}"), ask("POST", Origin="null")),
                         (200, 200, 403, 403))


class NothingElseThereTest(Boxes):
    def test_nothing_of_this_site_on_a_boxs_name(self):
        for host in (f"{self.mine}.{BASE}", f"{self.mine}.{BASE}:443", f"{self.mine}.{BASE}.", f"{self.mine.upper()}.{BASE}", f"x.{BASE}", BASE, f"a.{self.mine}.{BASE}"):
            for path in ("/agents/", "/agents/api/me", "/agents/login", "/work", "/agents/box-ticket", "/agents/box-go", "/_inbox/login", "/"):
                self.assertEqual(self.get(host, path, self.login_cookie())[0], 404, (host, path))
            self.assertEqual(self.get(host, "/agents/logout", self.login_cookie(), "POST")[0], 404, host)
        self.assertEqual(self.get(SITE, "/agents/api/me", self.login_cookie())[0], 200)          # nothing was logged out

    def test_nothing_of_the_boxes_on_this_sites(self):
        ck = self.enter(self.mine, "/sandbox/port3000/")
        for path in ("/agents/api/box-auth", "/agents/api/box-static-auth", "/_box/login?t=x&next=/sandbox/port1/", "/_box/say"):
            st, h, _ = self.get(SITE, path, {"Cookie": f"{ck}; {self.login_cookie()['Cookie']}", "X-Box-Port": "3000"})
            self.assertEqual((st == 404 or path.startswith("/agents/api/"), h["X-Container-IP"]), (True, None), path)     # /api/: one's own backend's

    def test_without_the_setting(self):
        with mock.patch.object(G, "APPS_BASE", ""):
            for path in ("/agents/box-ticket", "/agents/box-go"):
                self.assertEqual(self.get(SITE, path, {**PAGE, **self.login_cookie()})[0], 404)
            self.assertEqual(self.get(f"{self.mine}.{BASE}", "/agents/api/box-auth", {"X-Box-Port": "3000"})[0], 401)      # no such question
            self.assertEqual(self.get(f"{self.mine}.{BASE}", "/agents/api/me", self.login_cookie())[0], 200)       # any Host, as before
            self.assertFalse(G.peer_handle(ME, {"op": "apps_port", "do": "open", "port": 1})["ok"])
        for bad in ("", "nodots", "a b.c", "x.y/z", "*.a.b"):
            r = subprocess.run(["python3", str(ROOT / "bin/aiza-gateway"), "--apps-names"], env={**os.environ, "AIZA_APPS_BASE": bad},
                               capture_output=True, text=True, timeout=30)
            self.assertEqual(r.stdout.strip(), "", (bad, r.stderr[-300:]))

    def test_labels(self):
        ls = [self.mine, self.mail, self.theirs, self.their_mail]
        self.assertEqual(len(set(ls)), 4)
        for x in ls:
            self.assertRegex(x, r"^b[a-z2-7]{15}$")
        self.assertEqual({G.apps_whose(x) for x in ls}, {(u, k) for u in (ME, OTHER) for k in ("devbox", "mail")})
        self.assertIsNone(G.apps_whose(G.apps_label("root", "devbox")))
        self.assertIsNone(G.apps_whose("b" * 16))


class OldAddressTest(Boxes):
    def go(self, uri, login=True, **h):
        return self.get(SITE, f"{G.BASE_PATH}/box-go", {**PAGE, "X-Box-Uri": uri, "X-Box-Method": "GET", **(self.login_cookie() if login else {}), **h})

    def test_a_page_goes_on_to_its_name(self):
        self.open_port(OTHER)
        for uri, label in (("/sandbox/port3000/a?b=1&c=%2F", self.mine), (f"/sandbox/{ME}/port3000/", self.mine), (f"/sandbox/{OTHER}/port3000/x", self.theirs),
                           ("/sandbox-box/mail/port9000/vnc.html?path=a%2Fb", self.mail)):
            st, h, _ = self.go(uri)
            self.assertEqual((st, h["Location"]), (302, f"https://{label}.{BASE}{uri}"))
        self.assertEqual(self.go("/sandbox/port3000/資料/".encode().decode("latin-1"))[0] in (302, 404), True)

    def test_the_rest_is_told(self):
        for h in ({"Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty"}, {"X-Box-Method": "POST"}, {"Upgrade": "websocket"}, {"Sec-Fetch-Dest": "iframe"}):
            st, got, body = self.go("/sandbox/port3000/x", **h)
            self.assertEqual((st, got["Location"], json.loads(body)["url"]), (410, None, f"https://{self.mine}.{BASE}/sandbox/port3000/x"), h)

    def test_who_is_not_let_through(self):
        st, h, _ = self.go("/sandbox/port3000/?a=1&b=2", login=False)
        self.assertEqual((st, h["Location"]), (302, f"{G.BASE_PATH}/login?next=%2Fsandbox%2Fport3000%2F%3Fa%3D1%26b%3D2"))
        self.assertEqual(self.go("/sandbox/port3000/", login=False, **{"Sec-Fetch-Mode": "cors"})[0], 401)
        a, b = self.go(f"/sandbox/{OTHER}/port3000/"), self.go("/sandbox/nobody/port3000/")
        self.assertEqual((a[0], a[2]), (403, b[2]))
        for uri in ("", "/agents/", "/sandbox/port3000/../x", "//evil.example.com/"):
            self.assertEqual(self.go(uri)[0], 404, uri)

    def test_no_certificate_yet(self):
        self.ready.write_text(f"{self.mail}.{BASE}\n")
        self.assertEqual(self.go("/sandbox/port3000/")[0], 503)
        self.assertEqual(self.go("/sandbox-box/mail/port9000/")[0], 302)
        self.ready.unlink()
        self.assertEqual(self.go("/sandbox-box/mail/port9000/")[0], 503)

    def test_a_service_worker_left_there_goes(self):
        st, h, body = self.go("/sandbox/port3000/sw.js", login=False, **{"Service-Worker": "script", "Sec-Fetch-Dest": "serviceworker", "Sec-Fetch-Mode": "same-origin"})
        self.assertEqual((st, h["Content-Type"]), (200, "text/javascript"))
        self.assertIn(b"unregister", body)


class PortsTest(Boxes):
    def ask(self, owner=ME, **req):
        return G.peer_handle(owner, {"op": "apps_port", **req})

    def test_open_list_close(self):
        r = self.open_port(ME, 3000)
        now = self.clock.now
        self.assertEqual([(p["port"], p["for"], round(p["exp"] - now) in (86399, 86400), p["url"]) for p in r["ports"]],
                         [(3000, None, True, f"https://{self.mine}.{BASE}/sandbox/{ME}/port3000/")])
        self.open_port(ME, 5173, hours=1.5, **{"for": ["third", OTHER, OTHER]})
        self.assertEqual([p["for"] for p in self.ask(do="list")["ports"]], [None, [OTHER, "third"]])
        self.assertEqual(self.ask(OTHER, do="list")["ports"], [])                    # each their own
        self.assertFalse(self.ask(OTHER, do="close", port=3000)["ok"])
        self.assertEqual([p["port"] for p in self.ask(do="close", port=3000)["ports"]], [5173])
        self.assertFalse(self.ask(do="close", port=3000)["ok"])
        self.clock.now += 5401
        self.assertEqual(self.ask(do="list")["ports"], [])
        self.assertEqual(self.ports.stat().st_mode & 0o777, 0o600)

    def test_refused(self):
        for req in ({"do": "open"}, {"do": "open", "port": 0}, {"do": "open", "port": 65536}, {"do": "open", "port": "3000"}, {"do": "open", "port": True},
                    {"do": "open", "port": 1, "hours": 0}, {"do": "open", "port": 1, "hours": 169}, {"do": "open", "port": 1, "hours": float("nan")},
                    {"do": "open", "port": 1, "hours": True}, {"do": "open", "port": 1, "for": []}, {"do": "open", "port": 1, "for": "x"},
                    {"do": "open", "port": 1, "for": ["root"]}, {"do": "open", "port": 1, "for": [ME]}, {"do": "open", "port": 1, "for": [1]}, {"do": "x", "port": 1}, {}):
            self.assertFalse(self.ask(**req)["ok"], req)
        self.assertFalse(self.ask("root", do="open", port=1)["ok"])
        self.assertFalse(self.ports.exists())
        with mock.patch.object(G, "SANDBOX_OTHERS", False):
            self.assertFalse(self.ask(do="open", port=1)["ok"])
            self.assertEqual(self.ask(do="url", port=1)["url"], f"https://{self.mine}.{BASE}/sandbox/port1/")

    def test_dry_opens_nothing(self):
        self.assertEqual(self.ask(do="open", port=3000, dry=True, **{"for": ["third", OTHER]}),
                         {"ok": True, "port": 3000, "for": [OTHER, "third"], "hours": G.APPS_PORT_HOURS})
        self.assertFalse(self.ask(do="open", port=3000, dry=True, hours=169)["ok"])
        self.assertFalse(self.ports.exists())

    def settings(self, what="", body=None, cookie=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        try:
            c.request("GET" if body is None else "POST", f"{G.BASE_PATH}/api/apps-ports{what}", body=body and json.dumps(body),
                      headers={"Host": SITE, "Cookie": f"{G.SESSION_COOKIE}={self.cookie if cookie is None else cookie}", **headers})
            r = c.getresponse()
            out = r.read()
            return r.status, json.loads(out) if out.startswith(b"{") else out
        finally:
            c.close()

    def test_the_settings_page(self):
        self.open_port(ME, 3000)
        self.open_port(OTHER, 4000)
        st, r = self.settings()
        self.assertEqual((st, r["available"], [p["port"] for p in r["ports"]]), (200, True, [3000]))      # one's own only
        self.assertEqual(self.settings("/close", {"port": 4000, "owner": OTHER})[0], 400)
        self.assertEqual(self.settings("/close", {"port": 3000}, Origin="https://evil.example")[0], 403)
        self.assertEqual(self.settings("/close", {"port": 3000}, cookie="x")[0], 401)
        self.assertEqual(self.settings(cookie="x")[0], 401)
        self.assertTrue(G.apps_may(OTHER, (ME, "devbox"), 3000))
        self.assertEqual(self.settings("/close", {"port": 3000}), (200, {"available": True, "ports": []}))
        self.assertFalse(G.apps_may(OTHER, (ME, "devbox"), 3000))
        self.assertTrue(G.apps_may(ME, (OTHER, "devbox"), 4000))
        self.settings("/open", {"port": 3000, "do": "open"})                                             # a card's, never this
        self.settings("/close", {"port": 3001, "do": "open"})
        self.assertEqual(self.settings()[1]["ports"], [])
        for k, v in (("SANDBOX_OTHERS", False), ("APPS_BASE", "")):
            with mock.patch.object(G, k, v):
                self.assertEqual(self.settings(), (200, {"available": False}), k)

    def test_a_broken_file_opens_nothing(self):
        for text in ("{", "[]", "null", '{"%s": 1}' % OTHER, '{"%s": {"3000": {"exp": "x"}}}' % OTHER, '{"%s": {"3000": {"exp": 9e12, "for": "%s"}}}' % (OTHER, ME)):
            self.ports.write_text(text)
            self.assertFalse(G.apps_may(ME, (OTHER, "devbox"), 3000), text)
        self.open_port(OTHER)
        self.assertTrue(G.apps_may(ME, (OTHER, "devbox"), 3000))


def tool(name):
    loader = importlib.machinery.SourceFileLoader("box_origin_" + name.replace("-", "_"), str(ROOT / "bin" / name))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


class SetUpWrongTest(unittest.TestCase):
    def test_the_base(self):
        for ok in ("", "apps.example.test", "a-b.example.test"):
            self.assertEqual(G.apps_base(ok, SITE, ""), (ok, ""))
        for bad in ("example", "Apps.example.test", "https://a.example.test", "a.example.test:8443", "a.example.test/", SITE, SITE.partition(".")[2]):
            got, why = G.apps_base(bad, "x.test", SITE)
            self.assertEqual(got, "", bad)
            self.assertIn("AIZA_APPS_BASE", why)

    def test_the_log(self):
        said = []
        h = G.Handler.__new__(G.Handler)
        with mock.patch.object(G, "log", said.append):
            for path in ("/_box/login?t=SECRET&next=/sandbox/port1/?token=SECRET&code=SECRET", "/agents/login?next=/sandbox/port1/?a=1&key=SECRET",
                         "/agents/login?next=%2Fsandbox%2Fport1%2F%3Ftoken%3DSECRET", "/agents/box-ticket?for=b&next=/x?token=SECRET&b=SECRET"):
                h.log_message('"%s" %s %s', f"GET {path} HTTP/1.1", "302", "-")
        self.assertEqual(len(said), 4)
        self.assertNotIn("SECRET", "\n".join(said))
        self.assertTrue(all(x.endswith('HTTP/1.1" 302 -') for x in said), said)


class ToolsTest(unittest.TestCase):
    def test_aiza_ports_words(self):
        P = tool("aiza-port").parse
        self.assertEqual([P([]), P(["open", "3000"]), P(["open", "3000", "--for", "a,b", "--hours", "2"]), P(["close", "3000"]), P(["url", "80"])],
                         [{"do": "list"}, {"do": "open", "port": 3000}, {"do": "open", "port": 3000, "for": ["a", "b"], "hours": 2.0},
                          {"do": "close", "port": 3000}, {"do": "url", "port": 80}])
        for bad in (["open"], ["open", "x"], ["open", "3000", "--for", ","], ["open", "3000", "--for"], ["open", "3000", "bob"], ["close", "3000", "--hours", "1"],
                    ["shut", "1"], ["open", "3000", "--hours", "x"], ["open", "²"]):
            self.assertIsNone(P(bad), bad)

    def test_the_certificate(self):
        C = tool("aiza-apps-cert")
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "bin").mkdir()
            (d / "live").mkdir()
            names = [f"b{c * 15}.{BASE}" for c in "abc"]
            def script(name, text):
                (d / "bin" / name).write_text("#!/bin/sh\n" + text)
                (d / "bin" / name).chmod(0o755)
            script("gw", f'cat "{d}/people"\n')
            script("nginx", f'echo "nginx $*" >> "{d}/log"\n')
            script("systemctl", f'echo "systemctl $*" >> "{d}/log"\n')
            script("certbot", f'''echo "certbot $*" >> "{d}/log"; [ -e "{d}/broken" ] && exit 1
s=; while [ $# -gt 0 ]; do [ "$1" = -d ] && s="$s,DNS:$2"; shift; done
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -keyout /dev/null -out "{d}/live/cert.pem" -days 9 -subj /CN=x -addext "subjectAltName=${{s#,}}" 2>/dev/null
''')
            log = lambda: [x.split()[0] for x in (d / "log").read_text().splitlines()] if (d / "log").exists() else []
            (d / "env").write_text(f"AIZA_APPS_BASE={BASE}\n")
            ready = lambda: (d / "names").read_text().split() if (d / "names").exists() else None
            with mock.patch.multiple(C, ENV_FILE=d / "env", APPS_NAMES=d / "names", LIVE=d / "live", FAILED=d / "failed", GATEWAY=str(d / "bin/gw")), \
                    mock.patch.dict(os.environ, {"PATH": f"{d}/bin:{os.environ['PATH']}"}), mock.patch("sys.stdout"), mock.patch("sys.stderr"):
                (d / "people").write_text("\n".join(names[:2]))
                self.assertEqual((C.main(["--check"]), log()), (1, []))
                self.assertEqual((C.main([]), ready(), log()), (0, names[:2], ["certbot", "nginx", "systemctl"]))
                self.assertEqual((C.main([]), C.main(["--check"]), len(log())), (0, 0, 3))              # nothing to do
                (d / "people").write_text("\n".join(names))
                (d / "broken").touch()
                self.assertEqual((C.main([]), ready(), len(log())), (1, names[:2], 4))                   # the others go on
                self.assertEqual((C.main([]), len(log())), (1, 4))                                       # not again at once
                (d / "broken").unlink()
                self.assertEqual((C.main(["--now"]), ready(), (d / "failed").exists()), (0, names, False))
                (d / "people").write_text(names[0])                                                      # someone left
                self.assertEqual((C.main([]), ready(), len(log())), (0, names[:1], 7))
                (d / "people").write_text("\n".join(names))                                              # got it, but nginx will not
                (d / "failed").unlink(missing_ok=True)
                script("nginx", "exit 1\n")
                (d / "live" / "cert.pem").unlink()
                self.assertEqual((C.main([]), ready(), (d / "failed").exists()), (1, names[:1], True))
                n = len(log())
                self.assertEqual((C.main([]), ready(), len(log())), (1, names[:1], n))                   # certbot not again
                script("nginx", f'echo "nginx $*" >> "{d}/log"\n')
                self.assertEqual((C.main([]), ready(), log()[n:], (d / "failed").exists()), (0, names, ["nginx", "systemctl"], False))
                (d / "live" / "cert.pem").unlink()                                                       # certbot cut off
                run = C.subprocess.run
                def cut(cmd, *a, **k):
                    if cmd[0] == "certbot":
                        raise C.subprocess.TimeoutExpired(cmd, 1)
                    return run(cmd, *a, **k)
                with mock.patch.object(C.subprocess, "run", cut):
                    self.assertEqual((C.main([]), (d / "failed").exists()), (1, True))
                self.assertEqual((C.main([]), C.main(["--now"])), (1, 0))
                (d / "people").write_text("evil.example.com")
                self.assertRaises(RuntimeError, C.main, [])
                (d / "env").write_text("")
                self.assertEqual(C.main([]), 0)


if __name__ == "__main__":
    unittest.main()
