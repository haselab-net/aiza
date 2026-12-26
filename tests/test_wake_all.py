"""寝かせの起こしを全ての AI・場所に (2026-12-15).

(2) A root shell woken by root at its 寝かせ date (WAKE_BY_ROOT): root says how it went in
WAKE_DONE/<user>/<session> (aiza-resume-after-boot wake_report); the backend waits for "ok" and otherwise pushes, so the date is never
lost. Only root's own file, written after the ask, counts.

    python3 -m unittest tests.test_wake_all -v
"""
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from site_ext import load_rab, needs_site  # noqa: E402
from test_shared_search import load_backend  # noqa: E402

B = load_backend()
SID = "aaaaaaaaaa01"


R = load_rab("aiza_rab_wake")


class RootWakeWatchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        (self.dir / B.getpass.getuser()).mkdir()
        self.pushed = []
        for p in (patch.object(B, "ROOT_WAKE_DONE", str(self.dir)),
                  patch.object(B, "ROOT_WAKE_DONE_UID", os.getuid()),
                  patch.object(B, "_task_push_due", lambda sid, meta, task: self.pushed.append(sid))):
            p.start()
            self.addCleanup(p.stop)

    def answer(self, word, mtime=None):
        f = self.dir / B.getpass.getuser() / SID
        f.write_text(word + "\n")
        if mtime is not None:
            os.utime(f, (mtime, mtime))

    def test_ok_in_time_is_no_push(self):
        since = time.time()
        self.answer("ok")
        B._root_wake_watch(SID, {}, {"text": "x"}, since, wait=1, every=0.05)
        self.assertEqual(self.pushed, [])

    def test_ng_or_no_answer_is_the_push(self):
        since = time.time()
        self.answer("ng not-linked")
        B._root_wake_watch(SID, {}, {}, since, wait=1, every=0.05)
        self.assertEqual(self.pushed, [SID])
        (self.dir / B.getpass.getuser() / SID).unlink()
        B._root_wake_watch(SID, {}, {}, time.time(), wait=0.2, every=0.05)
        self.assertEqual(self.pushed, [SID, SID])

    def test_an_old_answer_or_not_roots_does_not_count(self):
        since = time.time()
        self.answer("ok", mtime=since - 3600)               # from an earlier wake
        B._root_wake_watch(SID, {}, {}, since, wait=0.2, every=0.05)
        self.assertEqual(self.pushed, [SID])
        self.answer("ok")
        with patch.object(B, "ROOT_WAKE_DONE_UID", os.getuid() + 1):   # the user's own file, not root's
            B._root_wake_watch(SID, {}, {}, since, wait=0.2, every=0.05)
        self.assertEqual(self.pushed, [SID, SID])
        target = self.dir / "elsewhere"
        target.write_text("ok\n")
        (self.dir / B.getpass.getuser() / SID).unlink()
        os.symlink(target, self.dir / B.getpass.getuser() / SID)    # a link: not followed
        self.assertIsNone(B._root_wake_result(SID, since - 10))

    def test_the_date_starts_the_watch_when_root_is_asked(self):
        started = []

        class T:
            def __init__(self, target, args, daemon):
                started.append((target, args))

            def start(self):
                pass
        meta = {"stopped": True, "tmux_location": "root", "preset": "root-shell"}
        with (patch.object(B, "_wake_for_talkto", lambda sid, meta, wake_text=None: B.WAKE_BY_ROOT),
              patch.object(B.threading, "Thread", T)):
            B._task_wake_at_until(SID, meta, {"text": "x", "until": time.time()})
        self.assertEqual(len(started), 1)
        self.assertIs(started[0][0], B._root_wake_watch)
        self.assertEqual(started[0][1][0], SID)
        self.assertEqual(self.pushed, [])                    # not yet: the watch decides


@needs_site
class WakeReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / "done"
        for p in (patch.object(R, "WAKE_DONE", str(self.dir)), patch.object(R, "WAKE_DONE_UID", os.getuid()),
                  patch.object(R, "log", lambda m: None)):
            p.start()
            self.addCleanup(p.stop)

    def test_the_result_is_left_by_name_in_the_users_directory(self):
        R.wake_report("alice", SID, "ok")
        f = self.dir / "alice" / SID
        self.assertEqual(f.read_text(), "ok\n")
        self.assertEqual(oct(f.stat().st_mode & 0o777), "0o644")
        self.assertEqual(oct((self.dir / "alice").stat().st_mode & 0o777), "0o711")
        R.wake_report("alice", SID, "ng not-typed")
        self.assertEqual(f.read_text(), "ng not-typed\n")

    def test_only_words_and_a_session_name(self):
        for sid, word in ((SID, "ok\nmore"), (SID, "ng Some Text"), ("../x", "ok"), (SID, "fine")):
            R.wake_report("alice", sid, word)
        self.assertFalse((self.dir / "alice").exists() and any((self.dir / "alice").iterdir()))

    def test_a_directory_not_roots_is_not_written(self):
        with patch.object(R, "WAKE_DONE_UID", os.getuid() + 1):
            R.wake_report("alice", SID, "ok")
        self.assertFalse((self.dir / "alice" / SID).exists())

    def test_old_results_go(self):
        R.wake_report("alice", "bbbbbbbbbb02", "ok")
        old = self.dir / "alice" / "bbbbbbbbbb02"
        os.utime(old, (time.time() - R.WAKE_DONE_KEEP - 10,) * 2)
        R.wake_report("alice", SID, "ok")
        self.assertFalse(old.exists())

    def test_wake_says_why_it_did_not(self):
        reqs = Path(self.tmp.name) / "wake"
        reqs.mkdir()
        (reqs / SID).write_text("")
        key = Path(self.tmp.name) / "key"
        key.write_text("k\n")
        said = []
        with (patch.object(R, "WAKE_DIR", str(reqs)), patch.object(R, "ROOT_CLI_KEY", str(key)),
              patch.object(R, "meta_path", lambda user, sid, loc="container": None),
              patch.object(R, "wake_report", lambda user, sid, result: said.append((sid, result)))):
            R.wake()
        self.assertEqual(said, [(SID, "ng no-meta")])


def load_relay():
    loader = importlib.machinery.SourceFileLoader("aiza_chat_relay_wake", str(ROOT / "bin/aiza-chat-relay"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


CSID = "0123abcd-0000-4000-8000-0123456789ab"


@needs_site
class RootChatComesBackAsChatTest(unittest.TestCase):
    """(5) A root 会話だけ resumed by root comes back as 会話だけ, its notice through the relay."""

    def test_the_line_is_the_relays_own_form(self):
        line = R.root_chat_line("alice", "bbbbbbbbbb02", CSID)
        argv = line.split()
        self.assertEqual(argv[0], R.CHAT_RELAY)
        Rel = load_relay()
        self.assertEqual(argv[1:4], ["alice", "bbbbbbbbbb02", "--"])
        self.assertTrue(Rel.root_claude_mode_target(argv[4:]))

    def test_odd_names_never_reach_roots_shell(self):
        for user, sid, csid in (("alice;id", "bbbbbbbbbb02", CSID), ("alice", "bb$(id)bbbb02", CSID),
                                ("alice", "bbbbbbbbbb02", CSID + " --dangerously-skip-permissions"),
                                ("alice", "BBBBBBBBBB02", CSID), ("", "bbbbbbbbbb02", CSID)):
            self.assertIsNone(R.root_chat_line(user, sid, csid), (user, sid, csid))

    def test_the_notice_goes_in_once_the_relay_is_up(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name) / "alice" / "bbbbbbbbbb02"
        d.mkdir(parents=True)
        given = []
        with (patch.object(R, "ROOT_CHAT_DIR", tmp.name),
              patch.object(R, "_chat_give", lambda d, text: given.append(text) or True)):
            self.assertFalse(R.root_chat_notice("alice", "bbbbbbbbbb02", "x", wait=0.2))
            (d / "in.sock").touch()
            self.assertTrue(R.root_chat_notice("alice", "bbbbbbbbbb02", "起きて", wait=2))
        self.assertEqual(given, ["起きて"])

    def deferred(self, chat, notice_ok=True, new_id="bbbbbbbbbb02", notice="起きて"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        sent = []

        def run(argv, **kw):
            sent.append(argv)
            return R.subprocess.CompletedProcess(argv, 0, "", "")
        e = {"user": "alice", "id": SID, "preset": "root-shell", "claude_session_id": CSID,
             "meta": str(Path(tmp.name) / SID / "meta.json")}
        meta = {"claude_session_id": CSID, "cwd": "/root/w", "label": "x"}
        with (patch.object(R.subprocess, "run", run), patch.object(R.time, "sleep", lambda s: None),
              patch.object(R, "backend", lambda *a, **k: (201, {"id": new_id, "chat": chat})),
              patch.object(R, "_root_only_dir", lambda p: p),
              patch.object(R, "root_chat_notice", lambda user, sid, text, *, entries=None: notice_ok),
              patch.object(R, "log", lambda m: None)):
            ok = R.root_deferred(e, meta, "key", "", notice=notice)
        keys = [a for a in sent if "send-keys" in a]
        return ok, e, keys

    def test_root_deferred_starts_a_chat_as_a_chat(self):
        ok, e, keys = self.deferred(chat=True)
        self.assertTrue(ok)
        self.assertEqual(len(keys), 1)
        self.assertTrue(keys[0][-2].startswith(R.CHAT_RELAY + " alice bbbbbbbbbb02 -- claude "))
        self.assertIn(f"--resume {CSID}", keys[0][-2])
        self.assertTrue(e["typed"])
        ok, e, keys = self.deferred(chat=True, notice_ok=False)
        self.assertFalse(e["typed"])                       # wake_report: ng not-typed, the push follows

    def test_screen_or_ambiguous_replies_and_odd_ids_stop(self):
        for value in (False, None, 1, "true"):
            ok, e, keys = self.deferred(chat=value, notice=None)
            self.assertFalse(ok)
            self.assertEqual(keys, [])
        ok, e, keys = self.deferred(chat=True, new_id="bbbbbbbbbb02;id")
        self.assertFalse(ok)
        self.assertEqual(keys, [])


class ResumableLaterTest(unittest.TestCase):
    """(4) _resumable_later by _wake_for_talkto's rules: a devbox Codex with its conversation is resumable."""

    def test_as_the_wake_takes_them(self):
        conv = {"s-codex": CSID}
        with patch.object(B, "_codex_conv_of", lambda sid: conv.get(sid)):
            rl = B._resumable_later
            self.assertTrue(rl({"preset": "codex-tui"}, "s-codex"))
            self.assertTrue(rl({"preset": "codex-chat"}, "s-codex"))
            self.assertFalse(rl({"preset": "codex-tui"}, "s-none"))                   # no conversation known
            self.assertFalse(rl({"preset": "codex-tui"}))
            self.assertTrue(rl({"preset": "host-shell", "launch": "codex", "tmux_location": "host"}, "s-codex"))
            self.assertFalse(rl({"preset": "root-shell", "launch": "codex", "tmux_location": "root"}, "s-codex"))
            self.assertTrue(rl({"preset": "claude-tui", "claude_session_id": "c"}))
            self.assertTrue(rl({"preset": "mail-tui", "claude_session_id": "c", "tmux_location": "host"}))
            self.assertTrue(rl({"preset": "root-shell", "launch": "claude", "claude_session_id": "c",
                                "tmux_location": "root"}))
            self.assertFalse(rl({"preset": "root-shell", "launch": "claude", "tmux_location": "root"}))
            self.assertFalse(rl({"preset": "host-shell", "claude_session_id": "c", "tmux_location": "host"}))
            self.assertFalse(rl({"preset": "claude-tui-m", "claude_session_id": "c", "tmux_location": "ssh:m"}))
            self.assertFalse(rl({"preset": "claude", "claude_session_id": "c"}))           # headless
            self.assertFalse(rl({"preset": "claude-tui", "claude_session_id": "c", "owner": "bob"}))


if __name__ == "__main__":
    unittest.main()
