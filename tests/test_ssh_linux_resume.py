"""A Claude on a Linux ssh machine in the user's own account ("per_user", no "drives"): choosing its folder,
resuming a stopped chat and switching its screen on and off (the deployment notes). The machine is
played as in test_ssh_claude_per_user: its commands run in a local bash with a throwaway $HOME. Both kinds:
Claude's directory in that account's ~/.claude, and the shared key's directory on this host ("keyshare").

    python3 -m unittest discover -s tests -v
"""
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_shared_search import B
import test_ssh_claude_per_user as P

CONV = "0f0e0d0c-0000-4000-8000-000000000001"
OTHER = "0f0e0d0c-0000-4000-8000-000000000002"
REAL = {n: getattr(B, n) for n in ("resolve_ssh_workdir", "_remote_claude_project_dir_key")}


class Machine(unittest.TestCase):
    keyshare = False

    def setUp(self):
        self.p = P.PerUserTest("test_a_session_from_before_keeps_the_shared_directory")
        self.p.setUp()
        self.addCleanup(self.p.tearDown)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(os.path.realpath(tmp.name))
        self.home = Path(os.path.realpath(self.p.home))
        self.shared = root / "raid" / "shared"
        self.outside = root / "home" / "aiza-other" / "secret-name"
        for d in (self.home / "work" / "sub", self.home / ".hidden", self.shared / "team", self.outside):
            d.mkdir(parents=True)
        (self.home / "notes.txt").write_text("")
        cfg = root / "config"
        cfg.write_text("Host m\n    User aiza-me\n")
        self.keys = root / "keys"
        (self.keys / P.ME / "claude").mkdir(parents=True, mode=0o700)
        spec = {"claude": "/usr/local/bin/aiza-claude", "bash": "/usr/bin/bash", "tmux": "/usr/bin/tmux", "per_user": True,
                **({"keyshare": True} if self.keyshare else {})}
        stubs = {**REAL, "SSH_MACHINES": {"m": spec, "none": {"claude": "/x/claude"}}, "SSH_USER_CONFIG_PATH": cfg,
                 "KEYS_ROOT": self.keys, "SSH_AGAIN_WAIT": 0, "_ssh_own_homes": {},
                 "spawn_kind_of": lambda sid: "ssh", "_ssh_run": self.ssh_run,
                 "_graceful_claude_exit": lambda *a, **k: None}       # the played pane never says it ended
        if self.keyshare:      # its sshfs mount is not played: where the pane finds it
            stubs["ssh_prepare_claude_dir"] = lambda m, skip=True: "/remote/keys"
            stubs["keys_sandbox"] = lambda argv, *a, **k: argv      # bubblewrap may not be here
        p = mock.patch.multiple(B, **stubs)
        p.start()
        self.addCleanup(p.stop)

    @staticmethod
    def ssh_run(machine, argv, **kw):
        return B._ssh_invoke(machine, " ".join(B.shlex.quote(a) for a in argv))

    def claude_dir(self):
        return self.keys / P.ME / "claude" if self.keyshare else self.home / ".claude"

    def log(self, folder, conv=CONV, words="hello"):
        """What Claude there keeps of a conversation that ran in `folder`."""
        d = self.claude_dir() / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(folder))
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{conv}.jsonl").write_text(json.dumps({"type": "mode"}) + "\n" + json.dumps(
            {"type": "user", "cwd": str(folder), "message": {"content": words}}) + "\n")
        return d / f"{conv}.jsonl"

    def get(self, path):
        h, got = B.Handler.__new__(B.Handler), []
        h.path, h.headers = path, {}
        h._json = lambda c, o, **k: got.append((c, o))
        h.do_GET()
        return got[0]

    def dirs(self, d=""):
        return self.get("/ssh-workdirs?machine=m&dir=" + B.urllib.parse.quote(str(d)))

    def pane(self):
        """The last started pane's (folder, words after its options)."""
        a = self.p.respawned()
        return (a[a.index("-c") + 1] if "-c" in a[:a.index("--")] else None), a[a.index("--") + 1:]

    def chat(self, cwd=None, **kw):
        meta = B.create_session("claude-tui-m", "x", cwd=cwd and str(cwd), **kw)
        self.assertTrue(B.chat_is(meta["id"]))
        return meta

    def stopped(self, meta):
        meta = dict(meta, stopped=True, alive=False)
        B.save_meta(meta["id"], meta)
        return meta


class OwnClaudeDir(Machine):
    """A machine that shares the key."""

    # -- the folder

    def test_the_picker_walks_the_home(self):
        top = {"dir": "", "drives": [], "home": str(self.home), "subdirs": ["work"]}
        self.assertEqual(self.dirs(), (200, top))
        self.assertEqual(self.dirs(self.home), (200, top))
        self.assertEqual(self.dirs(self.home / "work")[1]["subdirs"], ["sub"])

    def test_nothing_outside_and_the_answer_does_not_say_what_is_there(self):
        (self.home / "link").symlink_to(self.outside.parent)
        (self.home / "team").symlink_to(self.shared / "team")
        beside = Path(str(self.home) + "-2")
        beside.mkdir()
        self.addCleanup(beside.rmdir)
        for d in (self.outside, self.outside.parent, self.outside / "not-there", "/", "/etc", self.home / "..", beside,
                  self.home / "work" / ".." / "..", self.home / "link", self.home / "link" / "secret-name",
                  self.shared, self.shared / "team", self.home / "team", "/raid/shared", self.home / "gone", self.home / "notes.txt",
                  "work", "-", f"{self.home}\n/etc", f"{self.home}/$(id)", "/c/w"):
            with self.subTest(str(d)):
                self.assertEqual(self.dirs(d), (400, {"error": B.SSH_FOLDER_REFUSED}))
                self.assertEqual(self.get("/claude-conversations?machine=m&dir=" + B.urllib.parse.quote(str(d)))[0], 400)
                with self.assertRaises(ValueError):
                    B.create_session("claude-tui-m", "x", cwd=str(d))
                with self.assertRaises(ValueError):
                    B.make_ssh_workdir("m", str(d), "new")
        self.assertEqual((os.listdir(self.outside), os.listdir(self.shared / "team")), ([], []))

    def test_a_link_inside_is_its_real_folder(self):
        (self.home / "w").symlink_to(self.home / "work")
        self.assertEqual(self.dirs(self.home / "w")[1]["dir"], str(self.home / "work"))
        self.assertEqual(self.chat(self.home / "w")["cwd"], str(self.home / "work"))

    def test_a_new_folder(self):
        self.assertEqual(B.make_ssh_workdir("m", "", "新 1"), str(self.home / "新 1"))
        self.assertEqual(B.make_ssh_workdir("m", str(self.home / "work"), "a:b"), str(self.home / "work" / "a:b"))
        self.assertTrue((self.home / "新 1").is_dir() and (self.home / "work" / "a:b").is_dir())
        for bad in ("", "..", ".x", "a/b", "a\nb"):
            with self.assertRaises(ValueError):
                B.make_ssh_workdir("m", "", bad)
        with self.assertRaisesRegex(ValueError, "already exists"):
            B.make_ssh_workdir("m", "", "work")

    def test_a_chat_starts_in_the_chosen_folder(self):
        meta = self.chat(self.home / "work" / "sub")
        self.assertEqual(self.pane()[0], str(self.home / "work" / "sub"))
        self.assertEqual(meta["cwd"], str(self.home / "work" / "sub"))
        self.assertIsNone(self.chat()["cwd"])
        self.assertIsNone(self.pane()[0])

    def test_no_answer_is_said_as_that(self):
        gone = lambda *a, **k: subprocess.CompletedProcess(a, 255, "", "")
        with mock.patch.object(B, "_ssh_invoke", gone):
            code, body = self.dirs(self.home / "work")
        self.assertEqual((code, body), (400, {"error": B.ssh_no_answer("m")}))

    def test_what_the_accounts_shell_says_first_is_not_the_answer(self):
        """A .bashrc that prints something, with a line end or not (the audit, 2026-12-25)."""
        played = B._ssh_invoke
        for says in ("echo welcome; echo /etc", "printf 'no line end '", "echo; echo"):
            with self.subTest(says), mock.patch.object(B, "_ssh_invoke", lambda m, cmd, **kw: played(m, f"{says}; {cmd}", **kw)):
                self.assertEqual(self.dirs(self.home / "work")[1]["dir"], str(self.home / "work"))
                self.assertEqual(self.dirs()[1]["home"], str(self.home))
                self.assertEqual(self.dirs(self.outside), (400, {"error": B.SSH_FOLDER_REFUSED}))
                meta = self.chat(self.home / "work")
                self.log(self.home / "work", meta["claude_session_id"])
                B.chat_switch(meta["id"], "tui")
                self.assertEqual(self.pane()[0], str(self.home / "work"))
                self.assertIn("--resume", self.pane()[1])

    # -- its conversations

    def test_the_folders_conversations(self):
        self.log(self.home / "work", CONV, "in work")
        self.log(self.home, OTHER, "at home")
        ask = lambda d: [(c["id"], c["summary"], c.get("shared")) for c in
                         self.get(f"/claude-conversations?machine=m&dir={d}")[1]["conversations"]]
        self.assertEqual(ask(self.home / "work"), [(CONV, "in work", None)])
        self.assertEqual(ask(""), [(OTHER, "at home", None)])

    def test_a_conversation_is_resumed_from_the_form(self):
        self.log(self.home / "work")
        meta = self.chat(self.home / "work", resume=CONV)
        folder, words = self.pane()
        self.assertEqual((folder, meta["cwd"], meta["claude_session_id"]), (str(self.home / "work"),) * 2 + (CONV,))
        self.assertEqual(words[-(2 + len(B.CHAT_FLAGS)):], ["--resume", CONV, *B.CHAT_FLAGS])
        with self.assertRaises(ValueError):
            B.create_session("claude-tui-m", "x", cwd=str(self.home), resume=CONV)     # not that folder's
        with self.assertRaises(ValueError):
            B.create_session("claude-tui-m", "x", resume=OTHER)                       # nowhere

    # -- ↻ and the switch

    def test_a_chat_already_stopped_goes_on(self):
        """The one the desk was told of: started with no folder, stopped, its log in the home's place."""
        for cwd in (None, self.home / "work"):
            with self.subTest(cwd=cwd):
                meta = self.stopped(self.chat(cwd))
                conv = meta["claude_session_id"]
                self.log(cwd or self.home, conv)
                again = B.create_session("claude-tui-m", None, cwd=meta["cwd"], resume=conv, replace_session=meta["id"])
                folder, words = self.pane()
                self.assertEqual((again["id"], again["claude_session_id"], folder), (meta["id"], conv, str(cwd or self.home)))
                self.assertIn("--resume", words)

    def test_the_screen_on_and_off(self):
        for cwd in (None, self.home / "work"):
            with self.subTest(cwd=cwd):
                meta = self.chat(cwd)
                conv = meta["claude_session_id"]
                self.log(cwd or self.home, conv)
                for to in ("tui", "chat", "tui"):
                    self.p.execs.clear()
                    got = B.chat_switch(meta["id"], to)
                    folder, words = self.pane()
                    self.assertEqual((got["id"], got["claude_session_id"], folder), (meta["id"], conv, str(cwd or self.home)))
                    self.assertEqual(B.chat_is(meta["id"]), to == "chat")
                    self.assertEqual(words[words.index("--resume") + 1], conv)
                    self.assertEqual("-p" in words, to == "chat")
                    self.assertIn("kill-session", [a[0] for _, a in self.p.execs])

    def test_never_written_starts_under_its_id(self):
        meta = self.chat()
        got = B.chat_switch(meta["id"], "tui")
        self.assertEqual(got["claude_session_id"], meta["claude_session_id"])
        self.assertIn("--session-id", self.pane()[1])

    def test_a_switch_that_cannot_be_made_stops_nothing(self):
        meta = self.chat(self.home / "work" / "sub")
        self.log(self.home / "work" / "sub", meta["claude_session_id"])
        self.p.execs.clear()
        (self.home / "work" / "sub").rmdir()
        with self.assertRaises(B.SwitchRefused):
            B.chat_switch(meta["id"], "tui")
        with mock.patch.object(B, "ssh_reachable_or_wake", lambda m: False), self.assertRaises(ValueError):
            B.chat_switch(meta["id"], "tui")
        self.assertEqual(self.p.execs, [])
        self.assertFalse(B.load_meta(meta["id"])["stopped"])

    def test_a_log_that_names_a_folder_outside_is_not_followed(self):
        for d in (self.outside, self.shared / "team"):
            meta = self.stopped(self.chat())
            self.log(d, meta["claude_session_id"])
            with self.assertRaisesRegex(ValueError, re.escape(B.SSH_FOLDER_REFUSED)):
                B.create_session("claude-tui-m", None, resume=meta["claude_session_id"], replace_session=meta["id"])

    def test_the_home_named_as_a_folder_is_not_asked_about(self):
        """Claude keeps no yes for the home: the screen's folder question there is answered as with none chosen."""
        B.resolve_ssh_workdir("m", str(self.home))
        self.assertFalse(B._trust_asks("ssh:m", "claude-tui-m", False, None))
        self.assertFalse(B._trust_asks("ssh:m", "claude-tui-m", False, str(self.home)))
        self.assertTrue(B._trust_asks("ssh:m", "claude-tui-m", False, str(self.home / "work")))

    # -- which machines

    def test_the_place_of_its_conversations_needs_no_cygpath(self):
        with mock.patch.object(B, "_ssh_run", side_effect=AssertionError):
            self.assertEqual(B._remote_claude_project_dir_key("m", "/home/aiza-me/a.b"), "-home-aiza-me-a-b")

    def test_not_one_with_drives_and_not_a_shared_account(self):
        with mock.patch.object(B, "reachable_ssh_machines", lambda asleep: ["m", "none"]):
            code, caps = self.get("/capabilities")
        self.assertEqual((caps["ssh_machines_drives"], caps["ssh_machines_folders"]), ([], ["m"]))
        self.assertEqual(self.get("/ssh-workdirs?machine=none&dir=")[0], 400)
        self.assertEqual(self.get("/claude-conversations?machine=none&dir=")[0], 400)
        self.assertFalse(B.ssh_resumes("none"))


class SharedKeyDir(OwnClaudeDir):
    """A machine that finds Claude's directory in the shared key's."""
    keyshare = True

    def test_from_before_the_shared_key_is_taken_over(self):
        d = self.home / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(self.home))
        d.mkdir(parents=True)
        (d / f"{CONV}.jsonl").write_text(json.dumps({"cwd": str(self.home)}) + "\n")
        self.chat(resume=CONV)
        self.assertEqual(self.pane()[0], str(self.home))
        self.assertTrue((self.claude_dir() / "projects" / d.name / f"{CONV}.jsonl").is_file())


class NoAccountYet(Machine):
    """A user with no account of their own there enters the shared one: its home is not theirs to walk."""

    def setUp(self):
        super().setUp()
        B.SSH_USER_CONFIG_PATH.write_text("Host *\n")

    def test_refused_as_before(self):
        self.assertEqual(self.dirs()[0], 400)
        with self.assertRaises(ValueError):
            B.create_session("claude-tui-m", "x", cwd=str(self.home / "work"))


if __name__ == "__main__":
    unittest.main()
