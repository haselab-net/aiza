"""The user's own settings (GET/POST /prefs): the display language
(the deployment notes) and made_from_menu, set once they made something from a ⋯
(the deployment notes). Each POST changes only what it names.

    python3 -m unittest discover -s tests -v
"""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_shared_search import B


class PrefsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = B.STATE_DIR
        B.STATE_DIR = Path(self.tmp.name)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), B.Handler)
        threading.Thread(target=self.server.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        B.STATE_DIR = self.saved
        self.tmp.cleanup()

    def req(self, method, body=None):
        url = f"http://127.0.0.1:{self.server.server_port}/prefs"
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=10) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, None

    def test_each_post_keeps_the_other(self):
        self.assertEqual(self.req("GET"), (200, {}))
        self.assertEqual(self.req("POST", {"lang": "en"})[0], 200)
        self.assertEqual(self.req("POST", {"made_from_menu": True}), (200, {"lang": "en", "made_from_menu": True}))
        self.assertEqual(self.req("POST", {"lang": "ja"}), (200, {"lang": "ja", "made_from_menu": True}))
        self.assertEqual(self.req("GET"), (200, {"lang": "ja", "made_from_menu": True}))

    def test_bad_bodies_change_nothing(self):
        self.req("POST", {"lang": "en"})
        for body in ({}, {"lang": "xx"}, {"made_from_menu": False}, {"made_from_menu": "yes"}):
            self.assertEqual(self.req("POST", body)[0], 400, body)
        self.assertEqual(self.req("GET"), (200, {"lang": "en"}))


if __name__ == "__main__":
    unittest.main()
