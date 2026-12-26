"""A tmux that does not answer is not a session that is gone (2026-12-01:
under heavy disk load the 15 s `tmux list-sessions` timed out, the empty
answer was read as "the session is gone", and a running long session was
marked ended three times while its Claude kept running). Why these tests:
list_tmux_sessions(strict=True) says None for a timeout or a failed exec,
an empty set only for tmux's own "no server"; live_tmux_names for the
container is that strict answer (its callers all treat None as unknown).

    python3 -m unittest discover -s tests -v
"""
import subprocess
import unittest
from unittest import mock

from test_shared_search import B


def ran(rc, out="", err=""):
    return subprocess.CompletedProcess([], rc, stdout=out, stderr=err)


class LivenessUnknownTest(unittest.TestCase):
    def q(self, fn):
        return mock.patch.object(B, "tmux_query", fn)

    def test_timeout_is_unknown(self):
        def slow(*a, **k):
            raise subprocess.TimeoutExpired("tmux", 15)
        with self.q(slow):
            self.assertIsNone(B.list_tmux_sessions(strict=True))
            self.assertIsNone(B.live_tmux_names("container"))
            self.assertEqual(B.list_tmux_sessions(), set())       # the lists keep their old answer

    def test_failed_exec_is_unknown_but_no_server_is_empty(self):
        with self.q(lambda *a, **k: ran(125, err="Error: container state improper")):
            self.assertIsNone(B.list_tmux_sessions(strict=True))
        with self.q(lambda *a, **k: ran(1, err="no server running on /tmp/tmux-1000/default")):
            self.assertEqual(B.list_tmux_sessions(strict=True), set())
        with self.q(lambda *a, **k: ran(0, out="abc\nwork\n")):
            self.assertEqual(B.list_tmux_sessions(strict=True), {"abc", "work"})


if __name__ == "__main__":
    unittest.main()
