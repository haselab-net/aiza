"""Starting the digest from the page (GET/POST /digest/setup) and the box's
Google login (POST /digest/setup/login on the notify listener): the steps
run the shared setup.mjs as this user; what needs the box's screen runs in
the box; the Google login runs here and hands back only its approval URL.

    python3 -m unittest discover -s ext/digest/tests -v
"""
import io
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

from digest_helpers import WithDigest


class FakePopen:
    def __init__(self, out, rc=0):
        self.stdout = io.StringIO(out)
        self.returncode = None
        self._rc = rc

    def poll(self):
        return self.returncode

    def wait(self):
        self.returncode = self._rc
        return self._rc

    def kill(self):
        self.returncode = -9


class DigestSetupTest(WithDigest):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.calls = []
        self.answer = SimpleNamespace(returncode=0, stdout='{"steps": [], "ready": false}\n', stderr="")
        self.popen_out = "Open this URL\n\nhttps://accounts.google.com/o/oauth2/auth?x=1\n\nWaiting...\n"
        D = self.D
        self.saved = (D.subprocess.run, D.subprocess.Popen, D.api, D.has_digest)

        def run(cmd, **kw):
            self.calls.append((cmd, kw.get("input"), kw.get("env")))
            return self.answer

        def popen(cmd, **kw):
            self.calls.append((cmd, None, kw.get("env")))
            return FakePopen(self.popen_out)
        D.subprocess.run = run
        D.subprocess.Popen = popen
        real = D.api

        class Api:
            mailbox = {"dir": self.dir, "container_name": "mail"}

            def __getattr__(self, k):
                return getattr(real, k)
        D.api = Api()
        D.has_digest = lambda: False

    def tearDown(self):
        D = self.D
        D.subprocess.run, D.subprocess.Popen, D.api, D.has_digest = self.saved
        self.tmp.cleanup()
        super().tearDown()

    def test_status_runs_setup_against_the_box_directory(self):
        code, st = self.D.route_setup_status(None, (), {}, None)
        self.assertEqual(code, 200)
        self.assertFalse(st["running"])
        cmd, _, env = self.calls[-1]
        self.assertEqual(cmd[:3], ["node", self.D.SETUP_JS, "status"])
        self.assertEqual(env["DIGEST_DATA"], f"{self.dir}/digest")
        self.assertEqual(env["MAILBOX_HOME"], str(self.dir))

    def test_init_passes_name_and_sources_as_arguments(self):
        code, _ = self.D.route_setup(None, (), {}, {"action": "init", "name": " 佐藤 ", "sources": ["calendar", "discord"]})
        self.assertEqual(code, 200)
        self.assertEqual(self.calls[-1][0][2:7], ["init", "--name", "佐藤", "--sources", "calendar,discord"])

    def test_init_refuses_bad_input(self):
        for body in ({"action": "init", "name": ""}, {"action": "init", "name": "x" * 41},
                     {"action": "init", "name": "a", "sources": ["../x"]}, {"action": "init", "name": "a", "sources": "gmail"},
                     {"action": "rm"}, {"action": "open", "what": "a b"}, "x"):
            self.assertEqual(self.D.route_setup(None, (), {}, body)[0], 400, body)
        self.assertEqual(self.calls, [])

    def test_open_runs_in_the_box_with_the_command_quoted(self):
        self.answer = SimpleNamespace(returncode=0, stdout="箱のブラウザの画面(…): https://h.example/sandbox-box/mail/port9011/tok/\n", stderr="")
        code, d = self.D.route_setup(None, (), {}, {"action": "open", "what": "discord"})
        self.assertEqual((code, d["screen"]), (200, "https://h.example/sandbox-box/mail/port9011/tok/"))
        cmd, script, _ = self.calls[-1]
        self.assertEqual(cmd, ["sandbox", "box", "mail", str(self.dir)])
        self.assertEqual(script, f"node {self.D.SETUP_JS} open discord\n")

    def test_whoami_runs_in_the_box(self):
        code, _ = self.D.route_setup(None, (), {}, {"action": "whoami", "what": "discord"})
        self.assertEqual(code, 200)
        self.assertEqual(self.calls[-1][1], f"node {self.D.SETUP_JS} whoami discord\n")
        self.assertEqual(self.D.route_setup(None, (), {}, {"action": "whoami", "what": "$(x)"})[0], 400)

    def test_google_login_needs_the_entries_first(self):
        code, d = self.D.route_setup(None, (), {}, {"action": "login", "which": "gmail"})
        self.assertEqual(code, 400)

    def test_google_login_hands_back_the_approval_url(self):
        (self.dir / "gmail.py").write_text("")
        code, d = self.D.route_setup(None, (), {}, {"action": "login", "which": "gmail"})
        self.assertEqual((code, d["url"]), (200, "https://accounts.google.com/o/oauth2/auth?x=1"))
        cmd, _, env = self.calls[-1]
        self.assertEqual(cmd, ["python3", str(self.dir / "gmail.py"), "login"])
        self.assertEqual(env["MAILBOX_DIR"], str(self.dir))

    def test_google_login_shown_in_the_box_screen_on_request(self):
        (self.dir / "gcal.py").write_text("")
        self.answer = SimpleNamespace(returncode=0, stdout="箱のブラウザの画面: https://h.example/sandbox-box/mail/port9011/t/\n", stderr="")
        code, d = self.D.route_setup(None, (), {}, {"action": "login", "which": "calendar", "screen": True})
        self.assertEqual(code, 200)
        self.assertEqual(d["screen"], "https://h.example/sandbox-box/mail/port9011/t/")
        self.assertIn(" show 'https://accounts.google.com/o/oauth2/auth?x=1'", self.calls[-1][1])

    def test_the_box_may_only_ask_for_a_google_login(self):
        (self.dir / "gmail.py").write_text("")
        self.assertEqual(self.D.route_box_login(None, (), {}, {"which": "gmail"})[0], 200)
        self.assertEqual(self.D.route_box_login(None, (), {}, {"which": "gmail", "cmd": "x"})[0], 400)
        self.assertEqual(self.D.route_box_login(None, (), {}, {"which": "drive"})[0], 400)

    def test_a_failed_login_says_why(self):
        (self.dir / "gmail.py").write_text("")
        self.popen_out = "No OAuth client file\n"
        code, d = self.D.route_setup(None, (), {}, {"action": "login", "which": "gmail"})
        self.assertEqual(code, 500)
        self.assertIn("OAuth", d["error"])


if __name__ == "__main__":
    import unittest
    unittest.main()
