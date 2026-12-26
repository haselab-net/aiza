"""A request straight to aiza-backend, past the gateway (no X-Aiza-Unlock-Key, no X-Aiza-Root-Cli), is
refused for a host/root action even while the user's window is open (the deployment notes, 2026-10-09:
only the browser that unlocked, the backend's own threads, and root's CLI key): the backend sends unlockd
an empty unlock_key, which never joined a window. The page's own request (its key) passes; the backend's
own thread sends no key and cannot obtain a browser generation. The fake unlockd here keeps aiza-unlockd's _key_allowed rule
(tests/unlockd_cases.py checks the real one).

    python3 -m unittest discover -s tests -v
"""
import json
import os
import socket
import tempfile
import threading
import unittest

from test_shared_search import B


class FakeUnlockd:
    def __init__(self, path, keys):
        self.keys, self.asked = keys, []
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.bind(path)
        self.s.listen(8)
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            with c:
                req = json.loads(c.makefile("rb").readline())
                self.asked.append(req)
                ok = "unlock_key" not in req or req["unlock_key"] in self.keys   # a root window: serves host
                reply = {"ok": True} if ok else {"ok": False, "error": "not unlocked"}
                if ok and req.get("unlock_key"):
                    reply["generation"] = "a" * 48
                c.sendall((json.dumps(reply) + "\n").encode())


class DirectRequestTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(prefix="aiza-test-ukey-")
        self.saved = B.UNLOCKD_SOCK_PATH
        B.UNLOCKD_SOCK_PATH = os.path.join(d, "u.sock")
        self.u = FakeUnlockd(B.UNLOCKD_SOCK_PATH, {"k-mine"})

    def tearDown(self):
        self.u.s.close()
        B.UNLOCKD_SOCK_PATH = self.saved

    def gate(self, headers, location="host"):
        out = {}

        def run():
            if headers is not None:
                B._set_request_unlock_key(headers)
            try:
                B.require_unlock_if_outside_sandbox(location)
                out["ok"] = True
            except B.UnlockRequired:
                out["ok"] = False
        t = threading.Thread(target=run)     # a fresh thread: _REQ is per thread
        t.start()
        t.join(10)
        return out["ok"], self.u.asked[-1]

    def test_the_browser_that_unlocked_passes(self):
        ok, req = self.gate({"X-Aiza-Unlock-Key": "k-mine"})
        self.assertTrue(ok)
        self.assertEqual((req["verb"], req["tier"], req["unlock_key"]), ("touch", "host", "k-mine"))

    def test_a_direct_request_without_a_key_is_refused(self):
        for loc in ("host", "root"):
            ok, req = self.gate({}, loc)
            self.assertFalse(ok, loc)
            self.assertEqual(req["unlock_key"], "", loc)      # empty, not left out: not the backend's own

    def test_another_browser_is_refused(self):
        self.assertFalse(self.gate({"X-Aiza-Unlock-Key": "k-other"})[0])

    def test_the_backends_own_thread_sends_no_key(self):
        ok, req = self.gate(None)
        self.assertFalse(ok)  # no generation for a protected operation
        self.assertNotIn("unlock_key", req)


if __name__ == "__main__":
    unittest.main()
