"""設定's sign-in rows (the deployment notes): GET /claude-auth and /codex-auth
ask every place at once, each in its own thread, under one deadline for the
whole; ?scope= asks one place only, so the page draws each row as its answer
comes; an ssh machine that doesn't answer is "unreachable" at once (no wait
for its connect timeout). 2026-11-29: the places were asked one after
another and the page waited ~39 s for the last of 23 machines.

    python3 -m unittest discover -s tests -v
"""
import json
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from test_shared_search import B


class AuthStatusTest(unittest.TestCase):
    def setUp(self):
        self.saved = {n: getattr(B, n) for n in ("SSH_MACHINES", "ssh_reachable", "_ssh_invoke",
                                                  "claude_auth_status", "claude_auth_status_host", "claude_auth_status_root",
                                                  "codex_auth_status", "codex_auth_status_host", "codex_auth_status_root",
                                                  "MAILBOX", "MAILBOX_CLAUDE_BIN", "_unlockd_call")}
        self.waits = []
        B.SSH_MACHINES = {f"m{i}": {"claude": "claude"} for i in range(8)}
        B.ssh_reachable = lambda m, wait=True: (self.waits.append(wait), m != "m3")[1]

        self.cmds = []

        def ssh_invoke(machine, cmd, timeout=None, **k):
            self.cmds.append(cmd)
            time.sleep(0.5)   # one machine's answer takes a while
            return B.subprocess.CompletedProcess(cmd, 0, json.dumps({"loggedIn": True, "email": machine}), "")
        B._ssh_invoke = ssh_invoke
        slow = lambda value, s: (lambda: (time.sleep(s), value)[1])
        B.claude_auth_status = slow({"loggedIn": False}, 0.5)
        B.claude_auth_status_host = slow({"loggedIn": True}, 0.5)
        B.claude_auth_status_root = lambda: None
        B.MAILBOX = None                     # no Email box here (the Email box's row has its own test)
        self.touch_generation = "a" * 48
        self.touch_generationless = False

        def unlockd_call(verb, **fields):
            if verb == "touch":
                if self.touch_generationless:
                    # Legacy daemons returned success without identifying
                    # the window that was actually checked and extended.
                    return {"ok": True, "unlocked": True, "tier": fields.get("tier")}
                return {"ok": True, "unlocked": True, "tier": fields.get("tier"),
                        "generation": self.touch_generation}
            if verb == "authz":
                return {"ok": fields.get("generation") == self.touch_generation,
                        "generation": self.touch_generation,
                        "expires_at": time.time() + 60}
            raise AssertionError(f"unexpected unlockd verb: {verb}")

        B._unlockd_call = unlockd_call
        B.codex_auth_status = slow({"loggedIn": False, "text": "Not logged in"}, 0.5)
        B.codex_auth_status_host = lambda: (_ for _ in ()).throw(RuntimeError("broken"))
        B.codex_auth_status_root = lambda: None
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), B.Handler)
        threading.Thread(target=self.server.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        for n, fn in self.saved.items():
            setattr(B, n, fn)

    def get(self, path):
        url = f"http://127.0.0.1:{self.server.server_port}{path}"
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_every_place_at_once(self):
        t0 = time.monotonic()
        code, got = self.get("/claude-auth")
        took = time.monotonic() - t0
        self.assertEqual(code, 200)
        self.assertLess(took, 2.0)   # 10 places of 0.5 s each, one after another, would be 5 s
        self.assertEqual(set(got), {"container", "host", "root", *(f"ssh:m{i}" for i in range(8))})
        self.assertEqual(got["ssh:m0"]["email"], "m0")
        # The shared-account notice comes with every answer, also when the
        # machine does not answer (its shape is the machine's own): these
        # machines are a plain shared Linux account (the deployment notes, U1).
        self.assertEqual(got["ssh:m3"], {"unreachable": True, "shared_account": "linux"})
        self.assertEqual(got["root"], None)
        self.assertNotIn(True, self.waits)   # the status never waits on reachability
        # only this user's own Claude directory there (the deployment notes)
        own = f'CLAUDE_CONFIG_DIR="$HOME/.aiza-claude/{B.getpass.getuser()}" '
        self.assertTrue(self.cmds and all(c.startswith(own) and c.endswith(" auth status --json") for c in self.cmds), self.cmds)

    def test_one_place(self):
        self.assertEqual(self.get("/claude-auth?scope=ssh%3Am1")[1]["ssh:m1"]["email"], "m1")
        self.assertEqual(self.get("/claude-auth?scope=host"), (200, {"host": {"loggedIn": True}}))
        self.assertEqual(self.get("/codex-auth?scope=container")[1], {"container": {"loggedIn": False, "text": "Not logged in"}})
        self.assertEqual(self.get("/claude-auth?scope=nowhere")[0], 400)
        self.assertEqual(self.get("/codex-auth?scope=ssh%3Am1")[0], 400)   # Codex has no ssh places

    def test_auth_status_rejects_legacy_touch_without_generation(self):
        self.touch_generationless = True
        self.assertEqual(self.get("/claude-auth?scope=host"), (200, {"host": None}))

    def test_a_failing_place_is_its_own_error(self):
        code, got = self.get("/codex-auth")
        self.assertEqual(code, 200)
        self.assertIn("broken", got["host"]["error"])
        self.assertEqual(got["container"]["text"], "Not logged in")

    def test_the_email_boxs_claude(self):
        # The Email box's Claude (2026-12-03): asked with the box's HOME; only what the row shows
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            fake = os.path.join(d, "claude")
            with open(fake, "w") as f:
                f.write("#!/bin/sh\necho \"$HOME|$*\" > \"$HOME/asked\"\n"
                        "echo '{\"loggedIn\": true, \"email\": \"a@example.com\", \"orgName\": \"Lab\", \"orgId\": \"x\","
                        " \"subscriptionType\": \"team\", \"configDirectory\": \"/h\", \"loginExpiresAt\": \"2020-01-01T00:00:00.000Z\"}'\n")
            os.chmod(fake, 0o755)
            B.MAILBOX = {"dir": B.Path(d), "container_name": "mail", "label": "Email"}
            B.MAILBOX_CLAUDE_BIN = fake
            code, got = self.get("/claude-auth?scope=mail")
            with open(os.path.join(d, "asked")) as f:
                asked = f.read().strip()
        self.assertEqual(code, 200)
        self.assertEqual(got["mail"], {"loggedIn": True, "email": "a@example.com", "orgName": "Lab", "subscriptionType": "team",
                                       "loginExpiresAt": "2020-01-01T00:00:00.000Z", "expired": True})   # not orgId, not the directories
        self.assertEqual(asked, f"{d}|auth status --json")
        self.assertIn("mail", B._claude_auth_scopes())
        self.assertNotIn("mail", B._codex_auth_scopes())

    def test_the_deadline(self):
        B.claude_auth_status_root = lambda: (time.sleep(3), {"loggedIn": True})[1]
        t0 = time.monotonic()
        got = B.auth_status_all(B._claude_auth_scopes(), deadline=1)
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertIn("no answer", got["root"]["error"])
        self.assertEqual(got["host"], {"loggedIn": True})


class BacklogTest(unittest.TestCase):
    def test_many_requests_at_once_are_not_refused(self):
        # A full AF_UNIX backlog refuses a connect() instead of making it
        # wait; the page asks ~15 places at once.
        import os
        import socket
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "b.sock")
            srv = B.UnixHTTPServer(path, B.Handler, bind_and_activate=False)
            srv.server_bind = lambda: srv.socket.bind(path)
            srv.server_bind()
            srv.server_activate()   # listening, nobody accepting yet
            try:
                socks = []
                for _ in range(40):
                    c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    c.setblocking(False)
                    c.connect(path)   # BlockingIOError with the default backlog of 5
                    socks.append(c)
            finally:
                for c in socks:
                    c.close()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
