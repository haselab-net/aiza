"""Where a login, the inbox's ticket and #open= send the browser: a path of this site only, as a browser reads it
(2026-12-24). It drops a tab or a line's end inside an address and reads a "\\" as "/".

    python3 -m unittest discover -s tests -v
"""
import http.client
import json
import re
import shutil
import subprocess
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

import test_gateway_proxy as base
from test_gateway_proxy import G, ME

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://ai.example.org"
AWAY = ["//evil.example.com/", "https://evil.example.com/", "/\\evil.example.com", "\\\\evil.example.com", "evil", "",
        "/\t/evil.example.com/", "/\t\\evil.example.com", "/\n/evil.example.com", "/\r/evil.example.com", "\t//evil.example.com",
        "/\x00/evil.example.com", "/\x0b/evil.example.com", "/\x1f/evil.example.com", "/\x7f/evil.example.com", "/\x85/evil.example.com",
        "/ok\r\nSet-Cookie: a=b"]
# as given -> as sent
KEPT = {"/sandbox/port9000/": None, "/agents/?a=1&b=2#0123abcd": None, "/work#open=%2Femail%2F%23x": None, "/a%20b/%E3%81%82": None,
        "/%2F/evil.example.com": None, "/%09/evil.example.com": None, "/%5Cevil.example.com": None, "/%252F/evil.example.com": None,
        "/資料/a b;c": "/%E8%B3%87%E6%96%99/a%20b%3Bc", "/／evil.example.com": "/%EF%BC%8Fevil.example.com",
        "/＼evil.example.com": "/%EF%BC%BCevil.example.com", "/\u2028/x": "/%E2%80%A8/x"}


def node(script, data):
    r = subprocess.run(["node", "-e", script, json.dumps(data)], capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


def origins(paths):
    """The site each address leads to from a page of SITE, by the URL rules browsers share."""
    return node(f"console.log(JSON.stringify(JSON.parse(process.argv[1]).map((p) => new URL(p, '{SITE}/agents/').origin)))", paths)


class NextPathTest(base.ProxyTest):
    for _n in [n for n in dir(base.ProxyTest) if n.startswith("test")]:
        locals()[_n] = None      # the fixture only
    del _n

    def setUp(self):
        super().setUp()
        for target, name, value in ((G, "load_oauth_client", lambda: {"client_id": "cid", "client_secret": "s"}),
                                    (G, "find_usernames_for_email", lambda e: [ME]),
                                    (G.Handler, "_exchange_code_for_claims",
                                     lambda h, client, code: {"email": "me@example.com", "email_verified": True})):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def get(self, path, cookie=""):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        try:
            c.request("GET", G.BASE_PATH + path, headers={"Cookie": cookie} if cookie else {})
            r = c.getresponse()          # (not read: the end of a login says no length)
            return r.status, r.getheader("Location"), [v for k, v in r.getheaders() if k.lower() == "set-cookie"]
        finally:
            c.close()

    def through(self, nxt):
        """A whole login with this next -> where it ends."""
        status, to, cookies = self.get("/login?next=" + urllib.parse.quote(nxt, safe=""))
        self.assertEqual(status, 302, nxt)
        jar = [c.split(";", 1)[0] for c in cookies]
        state = next(c.split("=", 1)[1] for c in jar if c.startswith(G.OAUTH_STATE_COOKIE + "="))
        status, to, _ = self.get(f"/oauth2callback?code=c&state={state}", "; ".join(jar))
        self.assertEqual(status, 302, nxt)
        return to

    def test_nowhere_else(self):
        for n in AWAY:
            with self.subTest(n):
                self.assertFalse(G.is_safe_next_path(n))
                self.assertEqual(self.through(n), G.BASE_PATH + "/")

    def test_a_cookie_of_its_own_making(self):
        for n in ("/\t/evil.example.com/", "//evil.example.com"):
            _, to, _ = self.get("/oauth2callback?code=c&state=st", f"{G.OAUTH_STATE_COOKIE}=st; {G.NEXT_COOKIE}={n}")
            self.assertEqual(to, G.BASE_PATH + "/", n)

    def test_this_site_as_before(self):
        for n, sent in KEPT.items():
            with self.subTest(n):
                self.assertEqual(self.through(n), sent or n)

    @unittest.skipUnless(shutil.which("node"), "node is needed")
    def test_as_a_browser_reads_it(self):
        self.assertIn("https://evil.example.com", origins(AWAY[:3] + ["/\t/evil.example.com/"]))   # the rules are the browser's
        self.assertEqual(set(origins([self.through(n) for n in [*AWAY, *KEPT]])), {SITE})


class InboxNextTest(unittest.TestCase):
    def test_under_email_only(self):
        for n in [*AWAY, "/email/../agents/", "/email/%2e%2e/agents/", "/email/%252e%252e/agents/", "/email/%25252e./agents/", "/email/%255c", "/email//x",
                  "/email/\x00", "/email/\x7f", "/email/\x85", "/email/" + "%25" * 9 + "2f", "/emailx", "/email/ x"]:
            with self.subTest(n):
                self.assertEqual(G.inbox_next(n), "/email/")

    def test_kept(self):
        for n, sent in {"/email": None, "/email/mail?id=x&b=2": None, "/email/?q=%E3%81%82%20b": None, "/email/?q=100%25": None,
                        "/email/?q=あ": "/email/?q=%E3%81%82"}.items():
            with self.subTest(n):
                self.assertEqual(G.inbox_next(n), sent or n)


@unittest.skipUnless(shutil.which("node"), "node is needed")
class OpenPathTest(unittest.TestCase):
    def test_the_pages_own(self):
        src = (ROOT / "static" / "app.js").read_text()
        body = src[src.index("  async function openPath(p) {"):]
        body = body[:body.index("\n  }\n") + 4]
        m = re.search(r"  function sitePath\(p\) \{.*?\n  \}\n", src, re.S)
        went = node("""(async () => {
  const location = { origin: "%s", assign: (u) => went.push(new URL(u, "%s/work").href) }, extLoaded = null;
  const window = { aizaBase: "", aizaExt: { linkHandler: () => null } };
  let went;
  %s
  const out = [];
  for (const p of JSON.parse(process.argv[1])) { went = []; await openPath(p); out.push(went[0] || null); }
  console.log(JSON.stringify(out));
})()""" % (SITE, SITE, (m.group(0) if m else "") + body), [*AWAY, "/.//evil.example.com", "/email/#x", "/資料/?a=1"])
        for p, to in zip(AWAY, went):
            self.assertTrue(to is None or to.startswith(SITE + "/"), (p, to))
        self.assertEqual(went[-2:], [SITE + "/email/#x", SITE + "/%E8%B3%87%E6%96%99/?a=1"])


if __name__ == "__main__":
    unittest.main()
