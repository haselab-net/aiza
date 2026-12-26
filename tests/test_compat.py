"""aiza-compat daily (the deployment notes, 2026-11-09): when it checks, what it
reports and remembers. The checks and the version probes are stubbed.

    python3 -m unittest discover -s tests -v
"""
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "bin" / "aiza-compat"


def load():
    loader = importlib.machinery.SourceFileLoader("aiza_compat_under_test", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def vers(claude="2.1.319", codex="0.155.0", box="2.1.319"):
    return {"claude": {"root": claude, "box:alice": box}, "codex": {"shared": codex}, "ssh": {"m": "2.1.319"}}


class DailyTest(unittest.TestCase):
    def setUp(self):
        self.m = load()
        self.tmp = tempfile.TemporaryDirectory()
        self.m.STATE = Path(self.tmp.name) / "state.json"
        self.m._run = lambda *a, **k: self.fail("daily must not run an updater")
        self.now = vers()
        self.m.versions = lambda ssh=True: self.now
        self.m.probe_versions = lambda now, save=True: []   # ProbeTest
        self.runs = 0
        self.fail = []        # (area, name) failing on every run
        self.flaky = []       # failing on the first run only
        self.unavailable = []

        def run_checks(live=True):
            self.runs += 1
            c = self.m.Checks()
            c.unavailable = list(self.unavailable)
            for key in [("tui", "a"), ("tui", "b")]:
                bad = key in self.fail or (key in self.flaky and self.runs == 1)
                c.results.append((key[0], key[1], not bad, "detail" if bad else ""))
            return c
        self.m.run_checks = run_checks

    def tearDown(self):
        self.tmp.cleanup()

    def day(self):
        d = Path(self.tmp.name) / f"d{self.runs}"
        rc = self.m.daily(d)
        return rc, (d / "aiza-compat.md").read_text()

    def test_first_day_checks_then_quiet(self):
        rc, md = self.day()
        self.assertEqual((rc, self.runs), (0, 1))
        self.assertIn("版の変化なし", md)   # nothing to compare with yet
        rc, md = self.day()
        self.assertEqual((rc, self.runs), (0, 1))  # same versions: no live run
        self.assertIn("省いた", md)

    def test_new_version_is_reported_and_checked(self):
        self.day()
        self.now = vers(claude="2.1.330", box="2.1.330")
        rc, md = self.day()
        self.assertEqual((rc, self.runs), (0, 2))
        self.assertIn("版が変わった: claude: 2.1.330 (前: 2.1.319)", md)
        self.assertEqual(json.loads(self.m.STATE.read_text())["tested"]["claude"], "2.1.330")

    def test_failure_retried_then_reported_and_rechecked_next_day(self):
        self.day()
        self.now = vers(codex="0.160.0")
        self.fail = [("tui", "b")]
        rc, md = self.day()
        self.assertEqual(rc, 1)
        self.assertIn("aiza-compat FAIL tui: b", md)
        self.assertNotIn("FAIL tui: a", md)
        st = json.loads(self.m.STATE.read_text())
        self.assertTrue(st["failing"])
        self.assertEqual(st["tested"]["codex"], "0.155.0")   # not marked as tested
        self.fail = []
        before = self.runs
        rc, md = self.day()                                  # same versions, but it failed: check again
        self.assertEqual((rc, self.runs), (0, before + 1))

    def test_flaky_failure_not_reported(self):
        self.day()
        self.now = vers(claude="2.1.331", box="2.1.331")
        self.flaky = [("tui", "a")]
        rc, md = self.day()
        self.assertEqual(rc, 0)
        self.assertNotIn("FAIL", md)

    def test_account_unavailable_is_not_a_failure_but_retried(self):
        self.day()
        self.now = vers(claude="2.1.332", box="2.1.332")
        self.unavailable = ["check_claude_tui: You've hit your weekly limit"]
        rc, md = self.day()
        self.assertEqual(rc, 0)
        self.assertIn("試せなかった", md)
        self.assertEqual(json.loads(self.m.STATE.read_text())["tested"]["claude"], "2.1.319")


class HookFileTest(unittest.TestCase):
    """The live check reads the hook's lines from $AIZA_TALKTO. Since
    2026-11-14 (codex-audit-fixes) aiza-task-hook writes only to a file named
    talkto_out.jsonl, as the backend names it; the check must use that name."""

    def test_hook_writes_where_the_check_reads(self):
        import os
        import subprocess
        m = load()
        hook = SCRIPT.parent / "aiza-task-hook"
        with tempfile.TemporaryDirectory() as d:
            talkto = Path(d) / getattr(m, "TALKTO_NAME", "talkto.jsonl")
            env = dict(os.environ, AIZA_TALKTO=str(talkto))
            env.pop("TMUX_PANE", None)
            payload = {"hook_event_name": "Stop", "session_id": "s1", "last_assistant_message": "OK"}
            subprocess.run([sys.executable, str(hook), "event"], input=json.dumps(payload),
                           text=True, env=env, check=True, timeout=30)
            stops = [h["task"] for h in m._hook_lines(talkto) if "task" in h]
            self.assertEqual([s.get("session_id") for s in stops], ["s1"])



class ClaudeHomeTest(unittest.TestCase):
    """Under the daily check's own login the root Claude writes to $CLAUDE_CONFIG_DIR itself (no .claude below it):
    the checks look there through aiza's own <home>/.claude helpers."""

    def setUp(self):
        import os
        self.os = os
        self.m = load()
        self.saved = os.environ.get("CLAUDE_CONFIG_DIR")

    def tearDown(self):
        if self.saved is None:
            self.os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            self.os.environ["CLAUDE_CONFIG_DIR"] = self.saved

    def test_without_it_roots_own(self):
        self.os.environ.pop("CLAUDE_CONFIG_DIR", None)
        self.assertEqual(self.m.claude_home(), Path("/root"))

    def test_with_it_a_home_whose_claude_is_that_dir(self):
        with tempfile.TemporaryDirectory() as conf:
            (Path(conf) / "projects").mkdir()
            self.os.environ["CLAUDE_CONFIG_DIR"] = conf
            home = self.m.claude_home()
            try:
                self.assertEqual((home / ".claude" / "projects").resolve(), (Path(conf) / "projects").resolve())
                self.assertTrue(home.name.startswith("aiza-compat-home-"))
            finally:
                (home / ".claude").unlink()
                home.rmdir()


class ProbeTest(unittest.TestCase):
    """案 A: a version the filter does not know is probed from a local copy whose
    sha256 is the release manifest's, and a PASS goes into root's list. Nothing here is run: the probe,
    the manifest and the installs are made up."""

    def setUp(self):
        import hashlib
        self.m = load()
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.m.STATE = t / "state.json"
        self.m.PROBED_LIST = t / "filter-versions.json"
        self.m.FILTER = t / "filter"
        self.m.FILTER.write_text('CHECKED_VERSIONS = {"2.1.347", "2.1.348"}    # x\n')
        self.m.PROBE = t / "probe.py"
        self.m.PROBE.write_text("")
        inst = t / "inst"
        inst.mkdir()
        self.m.INSTALLS = (str(inst),)
        self.m.ROOT_CLAUDE = str(t / "shared")
        (inst / "2.1.360").write_bytes(b"the real one")
        (inst / "2.1.361").write_bytes(b"not what was released")
        self.sums = {v: hashlib.sha256(b"the real one").hexdigest() for v in ("2.1.360", "2.1.361")}
        self.m.release_sum = lambda v: self.sums[v]
        self.verdict = {"2.1.360": "PASS 2.1.360"}
        self.ran = []

        def run(cmd, timeout=60, **kw):
            exe = cmd[-1]
            self.ran.append((cmd, Path(exe).read_bytes(), kw))
            out = self.verdict.get(self.current, "FAIL 1: input lines with an origin came back: []")
            return self.m.subprocess.CompletedProcess(cmd, 0 if out.startswith("PASS") else 1, out + "\n", "")
        self.m._run = run
        self.m.as_user = lambda *cmd, home=None: self.fail("the probe is not run as the box's user")

    def tearDown(self):
        self.tmp.cleanup()

    def probe(self, *vs, save=True):
        lines = []
        for v in vs:
            self.current = v
            lines += self.m.probe_versions({"claude": {"root": v, "box:a": "2.1.347"}}, save)
        return lines

    def test_shared_install_without_individual_versions(self):
        m = self.m
        m.INSTALLS = ()
        link = Path(self.tmp.name) / "link"
        link.symlink_to(m.ROOT_CLAUDE)
        self.assertEqual(m._ver_from_link(link, "2.1.360"), "2.1.360")
        Path(m.ROOT_CLAUDE).write_bytes(b"the real one")
        self.probe("2.1.360")
        self.assertEqual(len(self.ran), 1)
        self.assertNotEqual(self.ran[0][0][-1], m.ROOT_CLAUDE)
        Path(m.ROOT_CLAUDE).write_bytes(b"wrong")
        self.probe("2.1.361")
        self.assertEqual(len(self.ran), 1)

    def test_a_pass_goes_into_the_list_from_a_checked_copy(self):
        lines = self.probe("2.1.360")
        self.assertIn("2.1.360 を足した", lines[0])
        self.assertEqual(set(self.m.probed_list()), {"2.1.360"})
        self.assertEqual(self.m.probed_list()["2.1.360"]["sha256"], self.sums["2.1.360"])
        cmd, data, kw = self.ran[0]
        self.assertEqual(data, b"the real one")
        self.assertNotIn(str(self.m.INSTALLS[0]), cmd[-1])      # the copy is run, not the install
        # 監査: root's seat, a clean environment, an empty root-made HOME as its folder
        self.assertEqual(cmd[:3], ["python3", "-I", str(self.m.PROBE)])
        env = kw["env"]
        self.assertEqual(set(env), {"PATH", "HOME", "LANG", "CLAUDE_CONFIG_DIR"})
        self.assertEqual(kw["cwd"], env["HOME"])
        self.assertEqual(Path(env["HOME"]).parent, Path(cmd[-1]).parent)
        self.assertNotIn("sandhome", json.dumps(env))
        self.assertEqual(oct(self.m.PROBED_LIST.stat().st_mode & 0o777), "0o644")
        self.assertEqual(self.probe("2.1.360"), [])                # known now: not again

    def test_a_copy_unlike_the_release_is_not_run(self):
        lines = self.probe("2.1.361")
        self.assertIn("写しがこのホストに無い", lines[0])
        self.assertEqual(self.ran, [])
        self.assertEqual(self.m.probed_list(), {})

    def test_a_failing_probe_adds_nothing_and_is_a_fail(self):
        self.sums["2.1.361"] = __import__("hashlib").sha256(b"not what was released").hexdigest()
        lines = self.probe("2.1.361")
        self.assertIn("aiza-compat FAIL filter: 2.1.361", lines[0])
        self.assertEqual(self.m.probed_list(), {})

    def test_the_filters_own_versions_and_no_manifest(self):
        self.assertEqual(self.probe("2.1.347"), [])
        def gone(v):
            raise OSError("no route")
        self.m.release_sum = gone
        self.assertIn("配布の目録", self.probe("2.1.360")[0])
        self.assertEqual(self.ran, [])

    def test_the_first_pass_makes_the_folder(self):
        # 監査
        self.m.PROBED_LIST = Path(self.tmp.name) / "none-yet" / "filter-versions.json"
        self.assertIn("を足した", self.probe("2.1.360")[0])
        self.assertEqual(set(self.m.probed_list()), {"2.1.360"})
        self.assertEqual(oct(self.m.PROBED_LIST.parent.stat().st_mode & 0o777), "0o755")

    def test_no_save_writes_nothing(self):
        self.assertIn("を足した", self.probe("2.1.360", save=False)[0])
        self.assertFalse(self.m.PROBED_LIST.exists())


class CodexHomeTest(unittest.TestCase):
    """The Codex checks' own HOME (監査 付記, the user's (a) 12/17): only the login, copied by the
    user itself, aiza's hook and its trust; removed afterwards, a refreshed login put back. Run as this
    test's own user (sudo replaced by env); the trust tool is a stand-in."""

    def setUp(self):
        import getpass
        self.m = load()
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.user = t / "sandhome"
        (self.user / ".codex").mkdir(parents=True)
        self.src = self.user / ".codex/auth.json"
        self.src.write_text('{"made": "up"}')
        (self.user / ".codex/hooks.json").write_text('{"hooks": {"Stop": [{"hooks": [{"command": "/devbox/own"}]}]}}')
        self.m.CHECK_USER = self.m.CODEX_USER = getpass.getuser()
        self.m.user_home = lambda: self.user
        self.m.as_user = lambda *cmd, home=None: ["env", f"HOME={home}", *cmd]
        trust = t / "trust"
        trust.write_text("#!/bin/sh\necho trusted > \"$HOME/.codex/config.toml\"\n")
        trust.chmod(0o755)
        self.m.CODEX_TRUST = str(trust)

    def tearDown(self):
        self.tmp.cleanup()

    def test_only_the_login_and_aizas_hook(self):
        with self.m.CodexHome() as home:
            self.assertEqual(sorted(p.name for p in (home / ".codex").iterdir()), ["auth.json", "config.toml", "hooks.json"])
            self.assertEqual((home / ".codex/auth.json").read_text(), '{"made": "up"}')
            hooks = json.loads((home / ".codex/hooks.json").read_text())["hooks"]
            self.assertEqual(sorted(hooks), ["PermissionRequest", "PreToolUse", "SessionStart", "Stop"])
            self.assertEqual({h["command"] for g in hooks.values() for x in g for h in x["hooks"]}, {self.m.CODEX_HOOK})
            self.assertEqual(hooks["PreToolUse"][0]["matcher"], "apply_patch")
            self.assertEqual((home / ".codex/config.toml").read_text(), "trusted\n")
            self.assertEqual(oct(home.stat().st_mode & 0o777), "0o700")
            self.assertNotIn(str(self.user), str(home))
        self.assertFalse(home.exists())
        self.assertEqual(self.src.read_text(), '{"made": "up"}')

    def test_a_login_refreshed_in_the_copy_goes_back(self):
        with self.m.CodexHome() as home:
            (home / ".codex/auth.json").write_text('{"made": "refreshed"}')
        self.assertEqual(self.src.read_text(), '{"made": "refreshed"}')
        self.assertFalse(Path(str(self.src) + ".aiza-compat").exists())

    def test_not_over_the_users_own_newer_one(self):
        with self.m.CodexHome() as home:
            (home / ".codex/auth.json").write_text('{"made": "refreshed"}')
            self.src.write_text('{"made": "the users own"}')
        self.assertEqual(self.src.read_text(), '{"made": "the users own"}')

    def test_a_linked_login_is_not_copied(self):
        # 監査: a devbox could point the login at another box's
        other = Path(self.tmp.name) / "another-boxs-login.json"
        other.write_text('{"made": "another"}')
        before = set(Path(tempfile.gettempdir()).glob("aiza-compat-codex-home-*"))
        for make in (lambda: self.src.symlink_to(other), lambda: os.link(other, self.src)):
            self.src.unlink()
            make()
            with self.assertRaises(self.m.Unavailable):
                with self.m.CodexHome():
                    pass
            self.assertEqual(set(Path(tempfile.gettempdir()).glob("aiza-compat-codex-home-*")), before)
        self.assertEqual(other.read_text(), '{"made": "another"}')

    def test_a_linked_codex_folder_is_not_walked(self):
        real = Path(self.tmp.name) / "elsewhere"
        real.mkdir()
        (real / "auth.json").write_text('{"made": "elsewhere"}')
        import shutil as sh
        sh.rmtree(self.user / ".codex")
        (self.user / ".codex").symlink_to(real)
        with self.assertRaises(self.m.Unavailable):
            with self.m.CodexHome():
                pass

    def test_root_writes_nothing_into_the_users_folders(self):
        # hooks.json is written by the user's own process, from stdin
        real_open = os.open
        def no_root_open(path, flags, *a, **k):
            if flags & os.O_CREAT:
                raise AssertionError(f"root created {path}")
            return real_open(path, flags, *a, **k)
        self.m.os.open = no_root_open
        try:
            with self.m.CodexHome() as home:
                self.assertTrue((home / ".codex/hooks.json").is_file())
        finally:
            self.m.os.open = real_open

    def test_the_write_back_is_a_whole_new_file(self):
        with self.m.CodexHome() as home:
            (home / ".codex/auth.json").write_text('{"made": "refreshed"}')
        st = self.src.stat()
        self.assertEqual((self.src.read_text(), st.st_nlink, oct(st.st_mode & 0o777)), ('{"made": "refreshed"}', 1, "0o600"))
        self.assertEqual(sorted(p.name for p in (self.user / ".codex").iterdir()), ["auth.json", "hooks.json"])

    def test_no_login_no_checks(self):
        self.src.unlink()
        before = set(Path(tempfile.gettempdir()).glob("aiza-compat-codex-home-*"))
        with self.assertRaises(RuntimeError):
            with self.m.CodexHome():
                pass
        self.assertEqual(set(Path(tempfile.gettempdir()).glob("aiza-compat-codex-home-*")), before)   # not left

if __name__ == "__main__":
    unittest.main()
