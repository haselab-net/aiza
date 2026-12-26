"""/sandbox/<owner>/port<N>/ (nginx asks sandbox-auth): one's own container only. Another person's page would come
from this site's own origin and could act as whoever opens it.

    python3 -m unittest discover -s tests -v
"""
import http.client
import unittest
from unittest import mock

import test_gateway_proxy as base
from test_gateway_proxy import G, ME, OTHER


class SandboxOwnerTest(base.ProxyTest):
    # the fixture only: the other file's tests are its own
    for _n in [n for n in dir(base.ProxyTest) if n.startswith("test")]:
        locals()[_n] = None
    del _n

    def setUp(self):
        super().setUp()
        p = mock.patch.object(G, "SANDBOX_SAME_ORIGIN", True)      # a deployment that has them on this name
        p.start()
        self.addCleanup(p.stop)

    def ask(self, **headers):
        """(status, whose backend was asked)"""
        self.seen.clear()
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        c.request("GET", f"{G.BASE_PATH}/api/sandbox-auth", headers={"Cookie": f"{G.SESSION_COOKIE}={self.cookie}", **headers})
        r = c.getresponse()
        r.read()
        c.close()
        return r.status, [s[0] for s in self.seen]

    def test_ones_own_only(self):
        for h in ({}, {"X-Sandbox-Owner": ""}, {"X-Sandbox-Owner": ME}, {"X-Sandbox-Box": "mail", "X-Sandbox-Owner": OTHER}):
            self.assertEqual(self.ask(**h)[1], [ME], h)
        for who in (OTHER, "nobody-here"):      # the two look the same
            self.assertEqual(self.ask(**{"X-Sandbox-Owner": who}), (403, []), who)

    def test_never_anothers_on_this_name(self):
        with mock.patch.object(G, "SANDBOX_OTHERS", True):       # it opens them on the boxes' own names only
            for who in (OTHER, "nobody-here"):
                self.assertEqual(self.ask(**{"X-Sandbox-Owner": who}), (403, []), who)

    def test_closed_unless_the_deployment_takes_it(self):
        with mock.patch.object(G, "SANDBOX_SAME_ORIGIN", False):
            for h in ({}, {"X-Sandbox-Box": "mail"}, {"X-Sandbox-Owner": OTHER}):
                self.assertEqual(self.ask(**h), (403, []), h)

    def test_never_anothers_here_once_boxes_have_their_names(self):
        with mock.patch.object(G, "SANDBOX_OTHERS", True), mock.patch.object(G, "APPS_BASE", "box.example.test"):
            self.assertEqual(self.ask(**{"X-Sandbox-Owner": OTHER}), (403, []))
            self.assertEqual(self.ask()[1], [ME])


if __name__ == "__main__":
    unittest.main()
