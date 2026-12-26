"""Fewer connections through the jump host (2026-12-10, the user): a machine that does not
answer is probed less and less often (what only displays keeps the last answer meanwhile; acting on it
still asks at once; a wake asks at once), and what a person waits on (↻ 再開) tries ssh once more when it
could not connect.

    python3 -m unittest tests.test_ssh_backoff -v
"""
import subprocess
import unittest
import unittest.mock

from test_shared_search import B


class SshBackoffTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.answer = 255
        self.now = 1_800_000_000.0

        def run(machine, argv, **kw):
            self.calls.append(machine)
            return subprocess.CompletedProcess(argv, self.answer, "", "")
        self.p = [unittest.mock.patch.object(B, "_ssh_run", run),
                  unittest.mock.patch.object(B.time, "time", lambda: self.now)]
        for p in self.p:
            p.start()
        B._ssh_reachable_cache.clear()
        B._ssh_down.clear()

    def tearDown(self):
        for p in self.p:
            p.stop()
        B._ssh_reachable_cache.clear()
        B._ssh_down.clear()

    def listing(self):
        """What a list asks: wait=False, its probe in the background, waited for here."""
        r = B.ssh_reachable("m", wait=False)
        done = B._ssh_reachable_probing.get("m")
        if done is not None:
            done.wait(5)
        return r

    def test_a_machine_that_does_not_answer_is_asked_less_often(self):
        self.assertFalse(B.ssh_reachable("m", wait=True))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(B._ssh_down["m"][0], 1)
        waits = []
        for _ in range(7):
            n0 = len(self.calls)
            # past the 10 s cache, before the wait: not asked
            self.now += B.SSH_REACHABLE_CACHE_TTL + 1
            self.assertFalse(self.listing())
            asked_early = len(self.calls) > n0
            self.now = B._ssh_down["m"][1] + 0.1
            self.assertFalse(self.listing())
            waits.append((asked_early, B._ssh_down["m"][0]))
        self.assertTrue(all(not early for early, _ in waits[:3]), waits)
        self.assertLessEqual(B._ssh_down["m"][1] - self.now, B.SSH_DOWN_MAX + 1)
        # acting on it asks at once; an answer ends the waiting
        self.answer = 0
        self.now += B.SSH_REACHABLE_CACHE_TTL + 1       # past the cache; still inside the wait
        n0 = len(self.calls)
        self.assertTrue(B.ssh_reachable("m", wait=True))
        self.assertEqual(len(self.calls), n0 + 1)
        self.assertNotIn("m", B._ssh_down)

    def test_the_wait_doubles_up_to_its_ceiling(self):
        got = []
        for _ in range(10):
            B._ssh_reachable_probe("m")
            got.append(round(B._ssh_down["m"][1] - self.now))
        self.assertEqual(got[:4], [B.SSH_DOWN_FIRST, B.SSH_DOWN_FIRST * 2, B.SSH_DOWN_FIRST * 4, B.SSH_DOWN_FIRST * 8])
        self.assertEqual(got[-1], B.SSH_DOWN_MAX)


class SshAgainTest(unittest.TestCase):
    def test_once_more_only_when_ssh_could_not_connect(self):
        seq = []

        def invoke(machine, cmd, **kw):
            seq.append(cmd)
            return subprocess.CompletedProcess([], 255 if len(seq) == 1 else 0, "ok", "")
        with unittest.mock.patch.object(B, "_ssh_invoke", invoke), unittest.mock.patch.object(B, "SSH_AGAIN_WAIT", 0):
            self.assertEqual(B._ssh_invoke_again("m", "x").returncode, 0)
            self.assertEqual(len(seq), 2)
            seq.clear()
            seq.append("pre")              # the first call now answers 0: no second try
            self.assertEqual(B._ssh_invoke_again("m", "x").returncode, 0)
            self.assertEqual(len(seq), 2)

        def refused(machine, cmd, **kw):
            seq.append(cmd)
            return subprocess.CompletedProcess([], 3, "", "")
        seq.clear()
        with unittest.mock.patch.object(B, "_ssh_invoke", refused), unittest.mock.patch.object(B, "SSH_AGAIN_WAIT", 0):
            self.assertEqual(B._ssh_invoke_again("m", "x").returncode, 3)
            self.assertEqual(len(seq), 1)           # an answer from the machine: never again


if __name__ == "__main__":
    unittest.main()
