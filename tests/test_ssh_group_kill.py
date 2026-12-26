"""ssh/scp in a process group of their own (2026-12-06): on a timeout the whole group goes, so
ProxyJump's hop (`ssh -W host:22 jump`, a child of ssh) is not left behind under init.

    python3 -m unittest tests.test_ssh_group_kill -v
"""
import os
import subprocess
import tempfile
import time
import unittest

from test_shared_search import B


class SshGroupKillTest(unittest.TestCase):
    def test_a_timeout_takes_the_children_too(self):
        with tempfile.TemporaryDirectory() as d:
            pidf = os.path.join(d, "gc.pid")
            with self.assertRaises(subprocess.TimeoutExpired):
                B._ssh_subprocess_run(["sh", "-c", f"sleep 300 & echo $! > {pidf}; wait"], 1)
            pid = int(open(pidf).read())
            for _ in range(20):
                try:
                    with open(f"/proc/{pid}/stat") as f:
                        if f.read().split()[2] == "Z":
                            break
                except OSError:
                    break
                time.sleep(0.1)
            else:
                self.fail("the child of the timed-out command is still running")

    def test_like_subprocess_run(self):
        r = B._ssh_subprocess_run(["sh", "-c", "cat; echo err >&2; exit 3"], 5, input="hi", text=True)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (3, "hi", "err\n"))
        r = B._ssh_subprocess_run(["sh", "-c", "printf x"], 5)
        self.assertEqual(r.stdout, b"x")

    def test_ssh_invoke_never_raises(self):
        orig = B._ssh_subprocess_run

        def slow(argv, timeout, **kw):
            return orig(["sleep", "5"], 0.2)
        B._ssh_subprocess_run = slow
        try:
            r = B._ssh_invoke(next(iter(B.SSH_MACHINES)) if B.SSH_MACHINES else "x", "true", timeout=0.2)
        finally:
            B._ssh_subprocess_run = orig
        self.assertEqual(r.returncode, 1)
        self.assertIn("timed out", r.stderr)


if __name__ == "__main__":
    unittest.main()
