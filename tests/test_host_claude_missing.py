"""A user with no Claude Code of their own on the host (the deployment notes):
the host's sign-in, sign-out and the keys login are refused saying why, and no
session is made that would end as it starts (2026-12-22)."""
import unittest

from test_shared_search import B


class HostClaudeMissingTest(unittest.TestCase):
    def setUp(self):
        def never(*a, **k):
            raise AssertionError("a session was made or looked for")
        stubs = {"HOST_CLAUDE_BIN": "/nonexistent/claude", "require_unlock_if_outside_sandbox": lambda scope: None,
                 "create_session": never, "list_sessions": never}
        self.saved = {k: getattr(B, k) for k in stubs}
        for k, v in stubs.items():
            setattr(B, k, v)

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(B, k, v)

    def test_login_logout_and_keys_login_are_refused(self):
        for act in (lambda: B.start_claude_login("host"), lambda: B.claude_auth_logout_scope("host"),
                    B._start_keys_login):
            with self.assertRaisesRegex(ValueError, "入っていません"):
                act()

    def test_the_status_row_says_so(self):
        self.assertEqual(B.claude_auth_status_host(), {"error": B.HOST_CLAUDE_MISSING})


if __name__ == "__main__":
    unittest.main()
