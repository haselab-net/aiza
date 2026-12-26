"""Turning the digest on from the page (POST /digest/on): the same command a
member runs by hand (sudo mailbox-digest-ctl on), only when the box holds the
digest; GET /tasks/digest says whether it runs.

    python3 -m unittest discover -s ext/digest/tests -v
"""
import subprocess
from types import SimpleNamespace

from digest_helpers import WithDigest


class DigestOnTest(WithDigest):
    def setUp(self):
        super().setUp()
        self.calls = []
        self.answer = {"is-active": "inactive\n", "on": 0}
        self.saved = (self.D.subprocess.run, self.D.has_digest, self.D.digest_counts)

        def run(cmd, **kw):
            self.calls.append(cmd)
            if cmd[:2] == ["systemctl", "is-active"]:
                return SimpleNamespace(returncode=0, stdout=self.answer["is-active"], stderr="")
            return SimpleNamespace(returncode=self.answer["on"], stdout="", stderr="見つからない: ~/mailbox/digest/start.sh")
        self.D.subprocess.run = run
        self.D.has_digest = lambda: self.has
        self.D.digest_counts = lambda: None
        self.has = True

    def tearDown(self):
        self.D.subprocess.run, self.D.has_digest, self.D.digest_counts = self.saved
        super().tearDown()

    def test_counts_say_whether_it_runs(self):
        self.assertFalse(self.D.route_counts(None, (), {}, None)[1]["running"])
        self.answer["is-active"] = "active\n"
        self.assertTrue(self.D.route_counts(None, (), {}, None)[1]["running"])

    def test_counts_say_whether_there_is_a_box(self):
        self.has = False
        self.assertEqual(self.D.route_counts(None, (), {}, None)[1]["box"], bool(self.D.api.mailbox))

    def test_on_runs_the_members_command(self):
        status, body = self.D.route_on(None, (), {}, None)
        self.assertEqual((status, body), (200, {"ok": True}))
        self.assertEqual(self.calls[-1], ["sudo", "-n", "/usr/local/sbin/mailbox-digest-ctl", "on"])

    def test_no_digest_in_the_box_runs_nothing(self):
        self.has = False
        status, body = self.D.route_on(None, (), {}, None)
        self.assertEqual(status, 400)
        self.assertEqual(self.calls, [])

    def test_a_failure_says_why(self):
        self.answer["on"] = 1
        status, body = self.D.route_on(None, (), {}, None)
        self.assertEqual(status, 500)
        self.assertIn("start.sh", body["error"])
