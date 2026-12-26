"""heavy_lock (2026-12-06): a page test run waits while another heavy run holds the user's lock,
without anyone writing `testlock`; one inside `testlock` (tryflow's keeper) or importing it twice
does not wait for itself.

    python3 -m unittest tests.test_heavy_lock -v
"""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# a child python that takes the lock as a page test does, says so, and holds it a while
CHILD = ("import sys, time; sys.path.insert(0, %r); import heavy_lock; heavy_lock.take();"
         " print('got', round(time.time(), 2), flush=True); time.sleep(float(sys.argv[1]))") % str(HERE)


class HeavyLockTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = {k: v for k, v in os.environ.items() if k not in ("TESTLOCK_HELD", "AIZA_TEST_NO_LOCK")}
        self.env = dict(env, HOME=self.tmp.name)       # a lock of its own, never the real one

    def child(self, hold, **env):
        return subprocess.Popen([sys.executable, "-c", CHILD, str(hold)], env=dict(self.env, **env),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def test_a_second_run_waits_for_the_first(self):
        a = self.child(1.5)
        self.assertTrue(a.stdout.readline().startswith("got"))
        t0 = time.time()
        b = self.child(0)
        out, err = b.communicate(timeout=30)
        a.communicate(timeout=30)
        self.assertGreater(time.time() - t0, 1.0)                      # it waited for a
        self.assertIn("待ちます", err)
        self.assertTrue((Path(self.tmp.name) / ".cache" / "testlock" / "heavy.lock").exists())

    def test_a_run_that_hangs_lets_go_of_it(self):
        a = self.child(25, AIZA_TEST_LOCK_LIMIT="0.5")
        out, err = a.communicate(timeout=15)
        self.assertEqual(a.returncode, 124, err)
        self.assertIn("止めます", err)

    def test_inside_testlock_it_does_not_wait(self):
        a = self.child(3)
        self.assertTrue(a.stdout.readline().startswith("got"))
        t0 = time.time()
        b = self.child(0, TESTLOCK_HELD="1")                           # as under tryflow's keeper
        b.communicate(timeout=30)
        self.assertLess(time.time() - t0, 2.5)
        a.kill()
        a.communicate()

    def test_taken_twice_in_one_process(self):
        code = ("import sys; sys.path.insert(0, %r); import heavy_lock; heavy_lock.take(); heavy_lock.take();"
                " import subprocess; print(subprocess.run([sys.executable, '-c', %r], capture_output=True, text=True, timeout=20).stdout)"
                ) % (str(HERE), "import sys; sys.path.insert(0, %r); import heavy_lock; heavy_lock.take(); print('child ok')" % str(HERE))
        r = subprocess.run([sys.executable, "-c", code], env=self.env, capture_output=True, text=True, timeout=30)
        self.assertIn("child ok", r.stdout, r.stderr)                 # its own test's python does not wait for it

    def test_a_quick_check_does_not_wait(self):
        # the commit hook's test_page_entries imports page_harness: the lock is taken by serve() alone
        a = self.child(3)
        self.assertTrue(a.stdout.readline().startswith("got"))
        t0 = time.time()
        r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r); import page_harness, test_page_flow; print('ok')" % str(HERE)],
                           env=self.env, capture_output=True, text=True, timeout=30)
        self.assertIn("ok", r.stdout, r.stderr)
        self.assertLess(time.time() - t0, 2.5)
        a.kill()
        a.communicate()

    def test_threads_at_once_do_not_wait_for_each_other(self):
        # page tests start their servers from several threads at once (the hang found 12-06)
        code = ("import sys, threading; sys.path.insert(0, %r); import heavy_lock;"
                " ts = [threading.Thread(target=heavy_lock.take) for _ in range(4)]; [t.start() for t in ts]; [t.join() for t in ts];"
                " print('all in')") % str(HERE)
        r = subprocess.run([sys.executable, "-c", code], env=self.env, capture_output=True, text=True, timeout=20)
        self.assertIn("all in", r.stdout, r.stderr)

    def test_the_sandhome_lock_is_the_one_testlock_takes(self):
        import heavy_lock
        (Path(self.tmp.name) / "sandhome").mkdir()
        self.assertEqual(heavy_lock.lock_path(self.tmp.name), os.path.join(self.tmp.name, "sandhome", ".cache", "testlock", "heavy.lock"))


if __name__ == "__main__":
    unittest.main()
