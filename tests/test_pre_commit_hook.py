"""The commit hook works in the published copy too, which has no .tryflow.toml: the changed tests still run,
and a failing one still refuses the commit.

    python3 -m unittest discover -s tests -p test_pre_commit_hook.py -v
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / ".githooks" / "pre-commit"


class PreCommit(unittest.TestCase):
    def commit(self, body, toml=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "tests").mkdir()
            (d / "hooks").mkdir()
            shutil.copy2(HOOK, d / "hooks" / "pre-commit")
            (d / "tests" / "test_a.py").write_text(f"import unittest\nclass T(unittest.TestCase):\n    def test(self): {body}\n")
            if toml:
                (d / ".tryflow.toml").write_text(toml)
            git = ["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.hooksPath=hooks"]
            subprocess.run([*git, "init", "-q"], env=env, check=True)
            subprocess.run([*git, "add", "tests"], env=env, check=True)
            return subprocess.run([*git, "commit", "-qm", "x"], env=env, capture_output=True).returncode == 0

    def test_without_the_deploy_settings(self):
        self.assertTrue(self.commit("pass"))
        self.assertFalse(self.commit("self.fail()"))

    def test_the_quick_checks_still_run_where_they_are(self):
        self.assertTrue(self.commit("pass", 'quick = "true"\n'))
        self.assertFalse(self.commit("pass", 'quick = "false"\n'))


if __name__ == "__main__":
    unittest.main()
