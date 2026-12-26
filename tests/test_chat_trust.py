"""会話だけ in a folder nobody said yes to: Claude's -p never asks, so a chat that starts with
confirmations gets the user's own settings only there, and says so (devbox, host, ssh machine, root).

    python3 -m unittest discover -s tests -v
"""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_kind_place as K
from test_kind_place import B

ROOT = Path(__file__).resolve().parent.parent
_l = importlib.machinery.SourceFileLoader("aiza_chat_relay_trust", str(ROOT / "bin" / "aiza-chat-relay"))
R = importlib.util.module_from_spec(importlib.util.spec_from_loader(_l.name, _l))
_l.exec_module(R)
FLAGS = "--setting-sources user"


def record(*folders, no=()):
    return json.dumps({"projects": {**{str(f): {"hasTrustDialogAccepted": True} for f in folders},
                                    **{str(f): {"hasTrustDialogAccepted": False} for f in no}}})


class FolderTrustedTest(unittest.TestCase):
    def test_the_backend_and_the_relay_agree(self):
        for text, folder, want in (
                (record("/h/a"), "/h/a", True), (record("/h/a"), "/h/a/b/c", True), (record("/h/a/"), "/h/a", True),
                (record("/"), "/h/a", True), (record("/h/a"), "/h/ab", False), (record("/h/a"), "/h", False),
                (record("/h/a"), "/H/a", False), (record(""), "/h/a", False), (record(no=["/h/a"]), "/h/a", False),
                (record("/h/a"), "/h/a/../b", False), (record("/h/a"), "", False), (record("/h/a"), "h/a", False),
                ('{"projects": {"/h/a": {"hasTrustDialogAccepted": "yes"}}}', "/h/a", False),
                ('{"projects": []}', "/h/a", False), ("{}", "/h/a", False), ("[]", "/h/a", False),
                ("", "/h/a", False), ("{", "/h/a", False)):
            for mod in (B, R):
                self.assertIs(mod.folder_trusted(text, folder), want, (mod.__name__, text, folder))

    def test_a_windows_folder(self):
        for key in ("C:/Work/a", "c:\\work\\A"):
            self.assertTrue(B.folder_trusted(record(key), "C:/work/a/b"))
            self.assertFalse(B.folder_trusted(record(key), "D:/work/a"))
        for text in (None, record("/"), record("")):
            self.assertFalse(B.folder_trusted(text, "C:/work"))


class StartTest(unittest.TestCase):
    typed, respawned = K.KindPlaceTest.typed, K.KindPlaceTest.respawned

    def setUp(self):
        K.KindPlaceTest.setUp(self)
        self.addCleanup(K.KindPlaceTest.tearDown, self)
        self.home = Path(os.path.realpath(self.tmp.name)) / "home"
        self.folder = self.home / "work" / "clone"
        self.folder.mkdir(parents=True)
        p = mock.patch.multiple(B, HOME=self.home, SANDHOME=self.home, resolve_workdir=lambda cwd: cwd,
                                resolve_host_workdir=lambda cwd: cwd)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ, HOME=str(self.home))
        p.start()
        self.addCleanup(p.stop)

    def start(self, preset, cwd=None, skip=False):
        """(the started line has the flags, the chat says so)"""
        self.calls.clear()
        meta = B.create_session(preset, "x", cwd=cwd and str(cwd), skip_permissions=skip)
        line = " ".join(self.respawned()[1]) + " " + " ".join(self.typed()[-1:])
        events = B.session_dir(meta["id"]) / "events.jsonl"
        return FLAGS in line, events.exists() and (B.UNTRUSTED_NOTE if preset == "claude-chat" else B.UNTRUSTED_ASK_NOTE) in [
            json.loads(x).get("text") for x in events.read_text().splitlines()]

    def test_devbox_and_host(self):
        for preset in ("claude-chat", "claude-host"):
            with self.subTest(preset):
                (self.home / ".claude.json").unlink(missing_ok=True)
                self.assertEqual(self.start(preset, self.folder), (True, True))     # nothing known: no
                (self.home / ".claude.json").write_text(record(no=[self.folder]))
                self.assertEqual(self.start(preset, self.folder), (True, True))
                self.assertEqual(self.start(preset), (False, False))                # the home folder itself
                self.assertEqual(self.start(preset, self.folder, skip=True), (False, False))    # as before
                (self.home / ".claude.json").write_text(record(self.home / "work"))
                self.assertEqual(self.start(preset, self.folder), (False, False))

    def test_a_link_out_of_a_trusted_folder(self):
        other = self.home / "other"
        other.mkdir()
        (self.home / "work" / "link").symlink_to(other)
        (self.home / ".claude.json").write_text(record(self.home / "work"))
        self.assertEqual(self.start("claude-chat", self.home / "work" / "link"), (True, True))

    def test_starts_in_the_folder_that_was_judged(self):
        real = self.home / "work" / "good"
        real.mkdir()
        link = self.home / "work" / "link"
        link.symlink_to(real)
        (self.home / ".claude.json").write_text(record(real))
        self.assertEqual(self.start("claude-host", link), (False, False))
        a = next(a for _, a in self.calls if a[0] == "respawn-pane")
        self.assertEqual(a[a.index("-c") + 1], str(real))
        (self.home / "mine").mkdir()
        (self.home / "mine" / ".claude.json").write_text(record(real))
        with self.ssh():
            self.assertEqual(self.start_ssh(link), (False, False))
            a = next(a for _, a in self.calls if a[0] == "respawn-pane")
            self.assertEqual(a[a.index("-c") + 1], str(real))

    def test_a_name_with_a_line_end(self):
        (self.home / "mine").mkdir()
        (self.home / "mine" / ".claude.json").write_text(record(self.folder))
        for name in ("clone\n", "clone\nx", "clone\n/sub"):
            odd = self.home / "work" / name
            odd.mkdir(parents=True, exist_ok=True)
            for keyshare in (False, True):
                with self.ssh(keyshare=keyshare):
                    self.assertEqual(self.start_ssh(odd), (True, True), repr(name))

    def test_a_resumed_host_chat(self):
        meta = B.create_session("claude-host", "x", cwd=str(self.folder), skip_permissions=False)
        for trusted in (False, True):
            meta["stopped"] = True
            B.save_meta(meta["id"], meta)
            (self.home / ".claude.json").write_text(record(*([self.folder] if trusted else [])))
            self.calls.clear()
            with mock.patch.object(B, "find_transcript_cwd", lambda loc, cid: str(self.folder)), \
                 mock.patch.object(B, "list_sessions", lambda *a, **k: []):
                B.create_session("host-shell", None, resume=meta["claude_session_id"], replace_session=meta["id"],
                                 skip_permissions=False)
            self.assertIn("--resume", self.typed()[-1])
            self.assertEqual(FLAGS in self.typed()[-1], not trusted)

    def ssh(self, own=False, keyshare=False, fail=False):
        """The machine's shell is played by a bash here, with its own $HOME."""
        def invoke(machine, cmd, timeout=15, **kw):
            if fail:
                return subprocess.CompletedProcess(cmd, 255, "", "")
            return subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, timeout=20,
                                  env={"HOME": str(self.home), "PATH": "/usr/bin:/bin"})
        preset = {"command": ["/x/claude"], "location": "ssh:m", "width": 100}
        return mock.patch.multiple(
            B, SSH_MACHINES={"m": {"bash": "/bin/bash", "claude": "/x/claude", "drives": True}},
            CLAUDE_TUI_PRESETS={"claude-tui", "claude-tui-m"}, TMUX_PRESETS={**B.TMUX_PRESETS, "claude-tui-m": preset},
            PRESETS={**B.PRESETS, "claude-tui-m": preset}, _ask_sign_pub=lambda: None, _ssh_invoke=invoke,
            ssh_reachable_or_wake=lambda m: True, resolve_ssh_workdir=lambda m, p: p, ssh_per_user=lambda m: own,
            keyshare_machine=lambda m: keyshare, keys_read=lambda name, limit: record(self.folder).encode(),
            ssh_prepare_claude_dir=lambda m, skip=True: None if own else str(self.home / "mine"))

    def start_ssh(self, cwd=None, skip=False):
        with mock.patch.object(B, "_start_runtime", lambda preset, *a: (preset, True)):
            got = self.start("claude-tui-m", cwd, skip)
        self.assertIn("--permission-prompt-tool", " ".join(self.respawned()[1]))    # it is the one without a screen
        return got

    def test_ssh_machine(self):
        (self.home / "mine").mkdir()
        with self.ssh():
            self.assertEqual(self.start_ssh(self.folder), (True, True))
            (self.home / ".claude.json").write_text(record(self.folder))    # the shared account's, not this user's
            self.assertEqual(self.start_ssh(self.folder), (True, True))
            self.assertEqual(self.start_ssh(), (True, True))                # the shared account's home too
            self.assertEqual(self.start_ssh(self.folder, skip=True), (False, False))
            (self.home / "mine" / ".claude.json").write_text(record(self.folder))
            self.assertEqual(self.start_ssh(self.folder), (False, False))
        with self.ssh(fail=True):
            self.assertEqual(self.start_ssh(self.folder), (True, True))     # no answer: no

    def test_ssh_own_account_and_keyshare(self):
        with self.ssh(own=True):
            self.assertEqual(self.start_ssh(), (False, False))
            self.assertEqual(self.start_ssh(self.folder), (True, True))
            (self.home / ".claude.json").write_text(record(self.folder))
            self.assertEqual(self.start_ssh(self.folder), (False, False))
        with self.ssh(keyshare=True):       # the record is on this host
            self.assertEqual(self.start_ssh(self.folder), (False, False))
            self.assertEqual(self.start_ssh(self.home / "work"), (True, True))

    def test_the_relays_word_is_said_in_roots_chat_only(self):
        for root in (True, False):
            with mock.patch.object(B, "chat_root", lambda s: root), mock.patch.object(B, "append_event") as said:
                B._chat_line("abcdef012345", {"type": "aiza_untrusted_folder"}, {})
            self.assertEqual(said.called, root)


class RootRelayTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home = Path(os.path.realpath(t.name))
        self.folder = self.home / "clone"
        self.folder.mkdir()

    def flags(self, folder, cmd=("claude", "-p"), **env):
        return " ".join(R.untrusted_flags(list(cmd), folder and str(folder), {"HOME": str(self.home), **env}))

    def test_flags(self):
        self.assertEqual(self.flags(self.folder), FLAGS)
        self.assertEqual(self.flags(None), FLAGS)
        self.assertEqual(self.flags(self.home), "")
        self.assertEqual(self.flags(self.folder, ("/usr/local/bin/claude", "-p")), FLAGS)
        self.assertEqual(self.flags(self.folder, (R.CODEX_CHAT,)), "")
        (self.home / ".claude.json").write_text(record(self.folder))
        self.assertEqual(self.flags(self.folder), "")
        self.assertEqual(self.flags(self.folder, CLAUDE_CONFIG_DIR=str(self.folder)), FLAGS)

    def test_the_relay_starts_claude_with_them(self):
        """main() itself, its claude a script that writes down its arguments."""
        claude = self.home / "claude"
        claude.write_text('#!/bin/sh\necho "$@" > "$HOME/args"\n')
        claude.chmod(0o755)
        run = self.home / "run"
        old = os.getcwd()
        self.addCleanup(os.chdir, old)
        os.chdir(self.folder)
        for trusted in (False, True):
            run.mkdir(exist_ok=True)
            sfd = os.open(run, os.O_RDONLY)
            (self.home / ".claude.json").write_text(record(*([self.folder] if trusted else [])))
            out = []
            real = os.write
            with mock.patch.dict(os.environ, HOME=str(self.home)), \
                 mock.patch.object(R, "args_ok", lambda argv: ("u", "abcdef012345", [str(claude), "-p"], os.getuid())), \
                 mock.patch.object(R, "in_users_window", lambda user: True), \
                 mock.patch.object(R, "session_dir", lambda user, sid: (sfd, str(run))), \
                 mock.patch.object(R, "window_open", lambda *a, **k: False), \
                 mock.patch.object(R.signal, "signal"), \
                 mock.patch.object(R.os, "chown", lambda *a, **k: None), \
                 mock.patch.object(R.os, "write", lambda fd, b: out.append(b) or real(fd, b)):
                R.main([])
            os.close(sfd)
            self.assertEqual((self.home / "args").read_text().strip(), "-p" if trusted else "-p " + FLAGS)
            self.assertEqual(any(b"aiza_untrusted_folder" in b for b in out), not trusted)
            for f in run.iterdir():
                f.unlink()

    def test_claude_cannot_say_the_relays_word(self):
        self.assertIsNone(R.Relay("u", 1, window=lambda: True).out({"type": "aiza_untrusted_folder"}))


if __name__ == "__main__":
    unittest.main()
