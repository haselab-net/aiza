"""Web registration of a host passkey, the backend's side (the deployment notes, 2026-12-15): the owner's own
page only; the first key only with a Google login within 15 minutes (the gateway's header); the verdict
always aiza-unlockd's; a web registration told to every device. aiza-unlockd is stubbed (its own rules:
unlockd_webreg_cases)."""
import http.client
import json
import threading
import time
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from test_shared_search import B


class PasskeyWebTest(unittest.TestCase):
    def setUp(self):
        self.calls, self.pushes = [], []
        self.answer = {"ok": True, "token": "t" * 43}

        def unlockd(verb, **fields):
            self.calls.append((verb, fields))
            if verb == "web-registration-status":
                return {"ok": True, "first_key": True}
            if verb == "finish-registration":
                return {"ok": True, "via": self.via, "tier": "host"}
            return dict(self.answer)
        self.via = "web-reauth"
        self.patches = patch.multiple(B, _unlockd_call=unlockd,
                                      send_push_notification=lambda sid, msg, **kw: self.pushes.append((msg, kw)))
        self.patches.start()
        self.addCleanup(self.patches.stop)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), B.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05})
        self.thread.start()
        self.addCleanup(self.stop)

    def stop(self):
        self.server.shutdown()
        self.thread.join(3)
        self.server.server_close()

    def req(self, method, path, body=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            conn.request(method, path, json.dumps(body) if body is not None else None,
                         {"Content-Type": "application/json", **headers})
            r = conn.getresponse()
            return r.status, json.loads(r.read() or b"{}")
        finally:
            conn.close()

    def test_first_needs_a_fresh_login(self):
        p = "/unlock/web-registration-token"
        self.assertEqual(self.req("POST", p, {"mode": "first"})[0], 403)                      # no header
        old = str(int(time.time()) - 16 * 60)
        self.assertEqual(self.req("POST", p, {"mode": "first"}, **{"X-Aiza-Login-At": old})[1].get("error"), "login_stale")
        self.assertEqual(self.calls, [])
        code, got = self.req("POST", p, {"mode": "first"}, **{"X-Aiza-Login-At": str(int(time.time()) - 60)})
        self.assertEqual((code, got["ok"], got["token"]), (200, True, "t" * 43))
        self.assertEqual(self.calls, [("mint-web-registration-token", {"mode": "first"})])

    def test_only_first_here_and_the_added_key_by_its_own_check(self):
        p = "/unlock/web-registration-token"
        for mode in ("reauth", "add", "root"):
            self.assertEqual(self.req("POST", p, {"mode": mode})[0], 400)
        for h in ({"X-Aiza-On-Behalf-Of": "someone"}, {"X-Aiza-Via": "xlink"}):
            self.assertEqual(self.req("POST", p, {"mode": "first"}, **h)[0], 403)
            self.assertEqual(self.req("GET", "/unlock/web-registration", **h)[0], 403)
            self.assertEqual(self.req("POST", "/unlock/begin-assertion",
                                      {"tier": "host", "purpose": "web-registration"}, **h)[0], 403)
        self.calls.clear()
        self.req("POST", "/unlock/begin-assertion", {"tier": "host", "purpose": "web-registration"})
        self.req("POST", "/unlock/begin-assertion", {"tier": "host"})
        self.assertEqual(self.calls, [("begin-assertion", {"tier": "host", "purpose": "web-registration"}),
                                      ("begin-assertion", {"tier": "host"})])
        self.answer = {"ok": False, "error": "web registration is not open now"}
        code, got = self.req("POST", p, {"mode": "first"}, **{"X-Aiza-Login-At": str(int(time.time()))})
        self.assertEqual((code, got["ok"]), (200, False))
        self.assertNotIn("token", got)
        self.assertEqual(self.req("GET", "/unlock/web-registration"), (200, {"first_key": True}))

    def test_a_web_registration_is_told_and_a_cli_one_is_not(self):
        self.req("POST", "/unlock/finish-registration", {"token": "x", "credential": {}})
        self.assertEqual(len(self.pushes), 1)
        self.assertTrue(self.pushes[0][1].get("always"))
        self.via = "cli"
        self.req("POST", "/unlock/finish-registration", {"token": "x", "credential": {}})
        self.assertEqual(len(self.pushes), 1)


class GatewayLoginAtTest(unittest.TestCase):
    def test_login_time_comes_from_the_store_and_the_header_only_for_the_token_route(self):
        import page_harness
        G = page_harness._GATEWAY
        store = {"sessions": {"j1": {"chain": "c1", "absolute_exp": 1_000_000 + G.SESSION_ABSOLUTE_TTL},
                              "j2": {"chain": "c2", "absolute_exp": "x"}}}
        with patch.object(G, "_session_store_read", lambda: store):
            self.assertEqual(G.chain_login_at("c1"), 1_000_000)
            self.assertIsNone(G.chain_login_at("c2"))
            self.assertIsNone(G.chain_login_at(None))
        src = Path(G.__file__).read_text()
        self.assertIn('backend_path.split("?")[0] == "/unlock/web-registration-token"', src)


if __name__ == "__main__":
    unittest.main()
