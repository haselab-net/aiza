"""🛡 root cards' routes in aiza-gateway (the deployment notes): the user is the login's own, never the request's;
not on the /api/ or shared paths (never anyone's backend); POST needs this site's Origin; the option and
credential are checked for shape before aiza-unlockd is asked.

    python3 -m unittest discover -s tests -v
"""
import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer

from test_gateway_login import G

CARD = "0123456789abcdef"


class RootCardRoutesTest(unittest.TestCase):
    def setUp(self):
        self.saved = {k: getattr(G, k) for k in ("unlockd_call", "_proxy_to_backend_marker")} if hasattr(G, "_proxy_to_backend_marker") \
            else {"unlockd_call": G.unlockd_call}
        self.asked = []
        G.unlockd_call = lambda req, timeout=20: self.asked.append(req) or {"ok": True, "cards": [], "options": {}}
        self.user = "alice"
        self.saved_cu = G.Handler._current_username
        self.saved_proxy = G.Handler._proxy_to_backend
        def current_user(handler):
            handler._pending_unlock_key = "test-login-key"
            return self.user
        G.Handler._current_username = current_user
        self.proxied = []
        G.Handler._proxy_to_backend = lambda h, *a, **k: self.proxied.append(a) or h._send_json(599, {})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), G.Handler)
        threading.Thread(target=self.server.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        G.Handler._current_username = self.saved_cu
        G.Handler._proxy_to_backend = self.saved_proxy
        for k, v in self.saved.items():
            setattr(G, k, v)

    def req(self, method, path, body=None, origin="https://ai.example.org"):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=5)
        h = {"Host": "ai.example.org", "Content-Type": "application/json"}
        if origin:
            h["Origin"] = origin
        c.request(method, path, body=json.dumps(body).encode() if body is not None else None, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, json.loads(data or b"{}")

    def test_the_user_is_the_logins(self):
        self.assertEqual(self.req("GET", "/agents/root-cards?user=bob")[0], 200)
        self.req("POST", f"/agents/root-cards/{CARD}/begin", {"option": 1, "user": "bob"})
        self.req("POST", f"/agents/root-cards/{CARD}/finish", {"credential": {"id": "x"}, "user": "bob"})
        self.assertEqual([(r["verb"], r["user"]) for r in self.asked],
                         [("card-list", "alice"), ("card-begin", "alice"), ("card-finish", "alice")])
        self.assertEqual([r.get("unlock_key") for r in self.asked],
                         [None, "test-login-key", "test-login-key"])
        self.assertEqual(self.proxied, [])

    def test_refusals(self):
        self.user = None
        self.assertEqual(self.req("GET", "/agents/root-cards")[0], 401)
        self.assertEqual(self.req("POST", f"/agents/root-cards/{CARD}/begin", {"option": 0})[0], 401)
        self.user = "alice"
        self.assertEqual(self.req("POST", f"/agents/root-cards/{CARD}/begin", {"option": 0}, origin="https://evil.example")[0], 403)
        self.assertEqual(self.req("POST", f"/agents/root-cards/{CARD}/begin", {"option": 0}, origin=None)[0], 403)
        for bad in ({"option": "0"}, {"option": True}, {"option": 9}, {}):
            self.assertEqual(self.req("POST", f"/agents/root-cards/{CARD}/begin", bad)[0], 400)
        self.assertEqual(self.req("POST", f"/agents/root-cards/{CARD}/finish", {"credential": "x"})[0], 400)
        self.assertEqual(self.req("POST", "/agents/root-cards/../begin", {"option": 0})[0] in (403, 404), True)
        self.assertEqual(self.asked, [])

    def test_not_through_a_backend_or_a_share(self):
        self.req("GET", "/agents/api/root-cards")
        self.req("GET", "/agents/shared/bob/root-cards")
        self.assertEqual(self.asked, [])


if __name__ == "__main__":
    unittest.main()
