"""Whose page a write comes from (the deployment notes): the login's cookie goes along with a request from any
page of the same domain, so every POST is taken only from this site's own page -- by Sec-Fetch-Site, or
the Origin where a browser does not say it. A tool that sends neither works as before.

    python3 -m unittest discover -s tests -v
"""
import http.client
import unittest
from unittest import mock

import test_gateway_proxy as base
from test_gateway_proxy import G

HOST = "ai.example.org"
OWN = f"https://{HOST}"
SID = "0123456789abcdef"
FOREIGN = (
    {"Sec-Fetch-Site": "same-site", "Origin": "https://inbox.ai.example.org"},
    {"Sec-Fetch-Site": "cross-site", "Origin": "https://example.com"},
    {"Sec-Fetch-Site": "none"},
    {"Sec-Fetch-Site": "same-site", "Origin": OWN},
    {"Origin": "https://inbox.ai.example.org"},
    {"Origin": f"http://{HOST}"},
    {"Origin": f"https://{HOST}:8443"},
    {"Origin": "null"},
)
OURS = ({"Sec-Fetch-Site": "same-origin", "Origin": OWN}, {"Sec-Fetch-Site": "same-origin", "Origin": "null"},
        {"Sec-Fetch-Site": "same-origin"}, {"Origin": OWN}, {})


class OwnPageTest(base.ProxyTest):
    # the fixture only: the other file's tests are its own
    for _n in [n for n in dir(base.ProxyTest) if n.startswith("test")]:
        locals()[_n] = None
    del _n

    def send(self, method, path, headers, body=b"{}", ctype="text/plain", host=HOST):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        h = {"Host": host, "Cookie": f"{G.SESSION_COOKIE}={self.cookie}", **headers}
        if method == "POST":
            h["Content-Type"] = ctype
        c.request(method, path, body=body if method == "POST" else None, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    def test_another_page_writes_nothing(self):
        paths = ["/api/sessions", f"/api/sessions/{SID}/messages", f"/api/sessions/{SID}/share", "/api/push/subscribe",
                 "/api/folders/ops", "/api/unlock/lock", f"/api/shared/{base.OTHER}/sessions/{SID}/messages",
                 "/logout", "/api/meet/pair", "/api/meet/practice", "/meet/screen/code", "/tts", "/stt/wake", "/aec-test-log",
                 "/movein/ticket", "/api/movein/upload", "/api//sessions", "/no-such"]
        for p in paths:
            for h in FOREIGN:
                with self.subTest(path=p, headers=h):
                    self.assertEqual(self.send("POST", G.BASE_PATH + p, h)[0], 403)
        self.assertEqual(self.seen, [])
        self.assertEqual(G.check_and_rotate_session(self.cookie)[0], base.ME)      # and nobody was logged out

    def test_an_extensions_write_is_covered(self):
        called = []
        with mock.patch.dict(G._EXT, {"POST": [("/", lambda h, p, q: called.append(p) or h._send_json(200, {}) or True)]}):
            for h in FOREIGN:
                self.assertEqual(self.send("POST", "/email/x", h)[0], 403)
            self.assertEqual(called, [])
            self.assertEqual(self.send("POST", "/email/x", OURS[0])[0], 200)
        self.assertEqual(called, ["/email/x"])

    def test_this_sites_page_and_tools_write(self):
        for h in OURS:
            with self.subTest(headers=h):
                self.assertEqual(self.send("POST", f"{G.BASE_PATH}/api/sessions", h, ctype="application/json")[0], 200)
        self.assertEqual(len(self.seen), len(OURS))

    def test_a_gateway_on_this_machine_over_http(self):
        path = f"{G.BASE_PATH}/api/sessions"
        self.assertEqual(self.send("POST", path, {"Origin": "http://localhost:8878"}, host="localhost:8878")[0], 200)
        self.assertEqual(self.send("POST", path, {"Origin": "http://localhost:9000"}, host="localhost:8878")[0], 403)

    def test_a_header_said_twice_is_refused(self):
        for name, values in (("Sec-Fetch-Site", ("same-origin", "cross-site")), ("Origin", (OWN, OWN))):
            c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
            c.putrequest("POST", f"{G.BASE_PATH}/api/sessions", skip_host=True)
            for k, v in [("Host", HOST), ("Cookie", f"{G.SESSION_COOKIE}={self.cookie}"), ("Content-Length", "0"),
                         *((name, v) for v in values)]:
                c.putheader(k, v)
            c.endheaders()
            self.assertEqual(c.getresponse().status, 403, name)
            c.close()
        self.assertEqual(self.seen, [])

    def test_reads_that_start_something(self):
        starts = ["/api/project-docs/api?cmd=index", "/api//project-docs/roots", "/api/ssh-workdirs", "/api/claude-conversations",
                  "/api/home-pc", "/api/connection-doctor", f"/api/sessions/{SID}/events/page"]
        for p in starts:
            for h in ({"Sec-Fetch-Site": "same-site"}, {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"},
                      {"Origin": "https://inbox.ai.example.org"}):
                with self.subTest(path=p, headers=h):
                    self.assertEqual(self.send("GET", G.BASE_PATH + p, h)[0], 403)
        self.assertEqual(self.seen, [])
        for h in ({"Sec-Fetch-Site": "same-origin"}, {"Sec-Fetch-Site": "none"}, {}):
            self.assertEqual(self.send("GET", f"{G.BASE_PATH}/api/home-pc", h)[0], 200)
        # a plain read is as before, also from a link on another page
        self.assertEqual(self.send("GET", f"{G.BASE_PATH}/api/sessions", {"Sec-Fetch-Site": "cross-site"})[0], 200)


if __name__ == "__main__":
    unittest.main()
