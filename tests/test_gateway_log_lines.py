"""What the gateway writes in its log, and for whom (the deployment notes): the voice test page's lines only from
someone logged in, on this site's page; no mail address in the line of a refused login.

    python3 -m unittest discover -s tests -v
"""
import http.client
import json
import unittest
from unittest import mock

import test_gateway_proxy as base
from test_gateway_proxy import G

HOST = "ai.example.org"
OWN = {"Host": HOST, "Origin": f"https://{HOST}", "Sec-Fetch-Site": "same-origin"}


class TestPageLogTest(base.ProxyTest):
    # the fixture only: the other file's tests are its own
    for _n in [n for n in dir(base.ProxyTest) if n.startswith("test")]:
        locals()[_n] = None
    del _n

    def post(self, headers, cookie=True):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        h = dict(headers, **({"Cookie": f"{G.SESSION_COOKIE}={self.cookie}"} if cookie else {}))
        c.request("POST", f"{G.BASE_PATH}/aec-test-log", body=json.dumps({"kind": "marker"}), headers=h)
        r = c.getresponse()
        r.read()
        c.close()
        return r.status

    def test_only_a_logged_in_page_of_this_site_writes_the_log(self):
        lines = []
        with mock.patch.object(G, "PUBLIC_HOST", HOST), \
                mock.patch.object(G, "log", lambda m: lines.append(m) if m.startswith("aec-test ") else None):
            self.assertEqual(self.post(OWN, cookie=False), 401)
            self.assertEqual(self.post({"Host": HOST}), 403)
            self.assertEqual(lines, [])
            self.assertEqual(self.post(OWN), 200)
        self.assertEqual(len(lines), 1)
        self.assertIn("marker", lines[0])


class AmbiguousLoginTest(base.ProxyTest):
    for _n in [n for n in dir(base.ProxyTest) if n.startswith("test")]:
        locals()[_n] = None
    del _n

    def test_the_address_is_not_logged(self):
        lines = []
        with mock.patch.object(G, "log", lines.append), \
                mock.patch.object(G, "load_oauth_client", lambda: {"client_id": "c", "client_secret": "x"}), \
                mock.patch.object(G, "find_usernames_for_email", lambda e: ["user-a", "user-b"]), \
                mock.patch.object(G.Handler, "_exchange_code_for_claims",
                                  lambda h, c, code: {"email": "someone@example.org", "email_verified": True}):
            st, _, _ = self.req("GET", "/oauth2callback?code=c&state=s", {"Cookie": f"{G.OAUTH_STATE_COOKIE}=s"}, cookie=False)
        self.assertEqual(st, 403)
        said = [x for x in lines if x.startswith("login refused")]
        self.assertEqual(len(said), 1)
        self.assertNotIn("someone@example.org", " ".join(said))
        self.assertIn("user-a, user-b", said[0])


if __name__ == "__main__":
    unittest.main()
