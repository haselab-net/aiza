"""tests/run_all.py: the whole suite side by side loses no test and no failure. Each case is a small
folder of its own, run by a copy of the real script.

    python3 -m unittest discover -s tests -p test_run_all.py -v
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import run_all

HERE = Path(__file__).resolve().parent
GOOD = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): pass\n    def test_b(self): pass\n"


class RunAllTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "tests").mkdir()
        for f in ("run_all.py", "heavy_lock.py"):
            shutil.copy(HERE / f, self.root / "tests" / f)
        self.put("test_good.py", GOOD)

    def put(self, name, text):
        p = self.root / name if "/" in name else self.root / "tests" / name
        p.parent.mkdir(exist_ok=True)
        p.write_text(text)

    def go(self, *args, **env):
        p = subprocess.run([sys.executable, "tests/run_all.py", *args], cwd=self.root, capture_output=True, text=True, timeout=60,
                           env=dict(os.environ, TESTLOCK_HELD="1", **env))
        return p.returncode, p.stdout

    def test_all_pass(self):
        self.put("test_more.py", GOOD + "    @unittest.skip('x')\n    def test_c(self): pass\n")
        rc, out = self.go()
        self.assertEqual(rc, 0, out)
        self.assertIn("Ran 5 tests", out)
        self.assertIn("(2 files, found 5;", out)
        self.assertIn("OK (failures=0, skipped=1)", out)

    def test_one_failure_fails_the_whole_and_the_rest_still_runs(self):
        self.put("test_bad.py", GOOD + "    def test_c(self): self.fail('here')\n")
        rc, out = self.go()
        self.assertEqual(rc, 1)
        self.assertIn("FAIL: test_bad.py: test_bad.T.test_c", out)
        self.assertIn("Ran 5 tests", out)

    def test_a_file_that_cannot_be_imported_fails(self):
        self.put("test_bad.py", "import no_such_module_here\n")
        self.assertEqual(self.go()[0], 1)

    def test_a_file_that_ends_early_fails(self):
        self.put("test_exit.py", GOOD + "    def test_c(self):\n        import os; os._exit(0)\n")
        rc, out = self.go()
        self.assertEqual(rc, 1)
        self.assertIn("FAIL: test_exit.py: no result (rc=0)", out)

    def test_a_class_that_skips_itself_is_no_loss(self):
        self.put("test_skip.py", GOOD + "    @classmethod\n    def setUpClass(cls): raise unittest.SkipTest('no tool')\n")
        rc, out = self.go()
        self.assertEqual(rc, 0, out)
        self.assertIn("Ran 2 tests", out)

    def test_a_folders_own_script_is_part_of_it(self):
        self.put("other/test.sh", '[ -z "$CLAUDECODE" ] || exit 3\nexit 0\n')
        rc, out = self.go("--sh", "other", CLAUDECODE="1")
        self.assertEqual(rc, 0, out)
        self.assertIn("other/test.sh rc=0", out)
        self.put("other/test.sh", "exit 1\n")
        rc, out = self.go("--sh", "other")
        self.assertEqual(rc, 1)
        self.assertIn("FAIL: other/test.sh: rc=1", out)


class CountTest(unittest.TestCase):
    def result(self, **kw):
        r = {"rc": 0, "took": 1.0, "planned": 2, "ran": 2, "skipped": 0, "ok": True, "bad": [], "lost": []}
        return dict(r, **kw)

    def why(self, done, counts, whole):
        run = run_all.Run({}, "")
        run.done = done
        return run_all.summary(run, counts, whole)

    def test_counts(self):
        self.assertEqual(self.why({"test_a.py": self.result()}, {"test_a.py": 2}, 2), [])
        self.assertTrue(self.why({"test_a.py": self.result()}, {"test_a.py": 2}, 3))                 # a file left out
        self.assertTrue(self.why({}, {"test_a.py": 2}, 2))                                          # not run
        self.assertTrue(self.why({"test_a.py": self.result(planned=1)}, {"test_a.py": 2}, 2))
        self.assertTrue(self.why({"test_a.py": self.result(lost=["test_a.T.test_b"])}, {"test_a.py": 2}, 2))

    def test_not_started(self):
        planned = ["m.A.test_1", "m.B.test_1", "m.B.test_2"]
        self.assertEqual(run_all.not_started(planned, ["m.A.test_1"], []), ["m.B.test_1", "m.B.test_2"])
        self.assertEqual(run_all.not_started(planned, ["m.A.test_1"], ["setUpClass (m.B)"]), [])
        self.assertEqual(run_all.not_started(planned, [], ["setUpModule (m)"]), [])

    def test_the_lanes_name_files_that_exist(self):
        for f in run_all.ALONE | run_all.ALSO_PAGE | run_all.LONG.keys():
            self.assertTrue((HERE / f).is_file(), f)


if __name__ == "__main__":
    unittest.main()
