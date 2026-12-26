"""A long input to an AI goes in as a file (the deployment notes, 2026-12-02): the
pane gets its head and the file's path, the chat keeps the whole text, and the
file is only in that session's own place."""
import heavy_lock; heavy_lock.take()  # noqa: E702 -- one heavy test run at a time (waits while another goes on)
import json
import os
import stat
import subprocess
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

from test_shared_search import B


class LongInputTest(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(B, "_trust_open", lambda *a: None)     # test_tui_trust has it
        p.start()
        self.addCleanup(p.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.dev = Path(self.tmp.name) / "dev"
        self.mail = Path(self.tmp.name) / "mail"
        self.dev.mkdir()
        self.mail.mkdir()
        self.calls = []
        self.headless = []
        stubs = {
            "session_roots": lambda: [self.dev, self.mail],
            "tmux_exec": self.fake_tmux,
            # text then Enter in one tmux call (then=[";", ...]): recorded as the two tmux commands it is
            "tmux_exec_text": lambda loc, args, text, then=None, **kw: (
                self.fake_tmux(loc, [*args, text]) if not then
                else (self.fake_tmux(loc, [*args, text]), self.fake_tmux(loc, then[1:]))[1]),
            "require_unlock_if_outside_sandbox": lambda location: None,
            "_start_stuck_input_check": lambda *a: None,
            "_run_claude_headless_turn": lambda sid, text: self.headless.append(text),
        }
        self.saved = {name: getattr(B, name) for name in stubs}
        for name, value in stubs.items():
            setattr(B, name, value)
        B._pending_user.clear()

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(B, name, value)
        B._pending_user.clear()
        self.tmp.cleanup()

    def fake_tmux(self, location, args, *a, **kw):
        self.calls.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    def session(self, sid, preset, root=None):
        d = (root or self.dev) / sid
        d.mkdir()
        (d / "meta.json").write_text(json.dumps({"id": sid, "preset": preset, "tmux_name": sid,
                                                  "tmux_location": "container"}))
        (d / "events.jsonl").write_text("")
        return d

    def events(self, d):
        return [json.loads(x) for x in (d / "events.jsonl").read_text().splitlines()]

    def typed(self):
        return [c[-1] for c in self.calls if c[:2] == ["send-keys", "-t"] and "-l" in c][-1]

    def long_text(self, n=2000):
        head = "一行目の依頼\n二行目\n三行目\n四行目\n五行目\n六行目は頭に入らない\n"
        return head + "あ" * (n - len(head))

    def test_short_input_is_typed_as_it_is(self):
        d = self.session("dddd00000001", "claude-tui")
        text = "x" * (B.LONG_INPUT_MIN - 1)
        B.send_message("dddd00000001", text)
        self.assertEqual(self.typed(), text)
        ev = self.events(d)[-1]
        self.assertEqual(ev["text"], text)
        self.assertNotIn("as_file", ev)
        self.assertFalse((d / "inbox").exists())

    def test_long_input_goes_as_a_file_with_its_head(self):
        d = self.session("dddd00000002", "claude-tui")
        text = self.long_text()
        B.send_message("dddd00000002", text)
        typed = self.typed()
        files = list((d / "inbox").iterdir())
        self.assertEqual(len(files), 1)
        f = files[0]
        self.assertRegex(f.name, B.LONG_INPUT_NAME_RE)
        self.assertEqual(f.read_text(), text)
        self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600)
        self.assertTrue(typed.startswith("一行目の依頼\n二行目\n三行目\n四行目\n五行目\n…\n"))
        self.assertNotIn("六行目", typed)
        self.assertIn(f"全文 {len(text)} 字はファイル {f} にあります", typed)
        self.assertLess(len(typed), 500)
        ev = self.events(d)[-1]
        self.assertEqual(ev["text"], text)                       # the chat keeps the whole
        self.assertEqual(ev["as_file"], {"path": str(f), "chars": len(text)})
        self.assertEqual(ev["sent_as"], typed)

    def test_the_head_is_cut_at_300_characters(self):
        d = self.session("dddd00000003", "claude-tui")
        B.send_message("dddd00000003", "い" * 3000)
        self.assertTrue(self.typed().startswith("い" * 300 + "\n…\n"))
        self.assertNotIn("い" * 301, self.typed())

    def test_a_plain_shell_gets_what_was_typed(self):
        d = self.session("dddd00000004", "shell")
        text = self.long_text()
        B.send_message("dddd00000004", text)
        self.assertEqual(self.typed(), text)
        self.assertFalse((d / "inbox").exists())

    def test_codex_gets_the_head_as_its_paste(self):
        d = self.session("dddd00000005", "codex-tui")
        B.send_message("dddd00000005", self.long_text())
        pasted = self.calls[0][-1]
        self.assertEqual(self.calls[0][:3], ["set-buffer", "-b", "aiza-send-dddd00000005"])
        self.assertIn("にあります。読んでから答えてください", pasted)
        self.assertEqual(len(list((d / "inbox").iterdir())), 1)

    def test_headless_turn_gets_the_head(self):
        d = self.session("dddd00000006", "claude")
        B.send_message("dddd00000006", self.long_text())
        self.assertEqual(len(self.headless), 1)
        self.assertIn("読んでから答えてください", self.headless[0])

    def test_commands_and_no_enter_are_not_files(self):
        d = self.session("dddd00000007", "claude-tui")
        B.send_message("dddd00000007", "/" + "x" * 2500)
        B.send_message("dddd00000007", "y" * 2500, submit=False)
        self.assertFalse((d / "inbox").exists())

    def test_claude_taking_it_matches_by_what_was_typed(self):
        # the ⏳ mark goes when Claude's log shows the typed head and path
        d = self.session("dddd00000008", "claude-tui")
        text = "短い頭\n" + "う" * 2500
        B.send_message("dddd00000008", text)
        typed = self.typed()
        hit = B._take_pending_user("dddd00000008", typed)
        self.assertEqual([e["text"] for e in hit], [text])

    def test_the_file_stays_in_its_own_sessions_place(self):
        # an Email session's file is in the Email box's tree, not the dev box's
        d = self.session("dddd00000009", "claude-tui", root=self.mail)
        B.send_message("dddd00000009", self.long_text())
        f = next((d / "inbox").iterdir())
        self.assertTrue(str(f).startswith(str(self.mail / "dddd00000009" / "inbox")))
        self.assertEqual(list(self.dev.rglob("*_aiza-input.md")), [])
        self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600)

    def test_old_files_are_swept_attachments_kept(self):
        d = self.session("dddd0000000a", "claude-tui")
        inbox = d / "inbox"
        inbox.mkdir()
        old, new, att = inbox / "1700000000000_aiza-input.md", inbox / "1800000000000_aiza-input.md", inbox / "1700000000000_photo.jpg"
        for p in (old, new, att):
            p.write_text("x")
        long_ago = time.time() - (B.LONG_INPUT_KEEP_DAYS + 1) * 86400
        os.utime(old, (long_ago, long_ago))
        os.utime(att, (long_ago, long_ago))
        self.assertEqual(B.sweep_long_inputs(), 1)
        self.assertFalse(old.exists())
        self.assertTrue(new.exists())
        self.assertTrue(att.exists())

    def test_the_sweep_does_not_follow_a_link(self):
        d = self.session("dddd0000000b", "claude-tui")
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        victim = outside / "1700000000000_aiza-input.md"
        victim.write_text("x")
        long_ago = time.time() - (B.LONG_INPUT_KEEP_DAYS + 1) * 86400
        os.utime(victim, (long_ago, long_ago))
        (d / "inbox").symlink_to(outside)
        B.sweep_long_inputs()
        self.assertTrue(victim.exists())

    def test_taking_the_message_out_removes_its_file(self):
        d = self.session("dddd0000000c", "claude-tui")
        B.send_message("dddd0000000c", self.long_text())
        ev = self.events(d)[-1]
        f = Path(ev["as_file"]["path"])
        saved = B.redact_session
        got = {}

        def fake(sid, meta, spec, row):
            got["row"] = row(dict(ev))[0]
            return {"replaced": 1, "waiting": False}
        B.redact_session = fake
        try:
            B.redact_message("dddd0000000c", {"tmux_location": "container"}, ev["seq"])
        finally:
            B.redact_session = saved
        self.assertFalse(f.exists())
        self.assertNotIn("sent_as", got["row"])
        self.assertNotIn("as_file", got["row"])

    def test_root_gets_the_whole_text_typed(self):
        # the leak review: no file root's Claude would read that this user could rewrite
        d = self.session("dddd0000000d", "claude-tui")
        meta = json.loads((d / "meta.json").read_text())
        (d / "meta.json").write_text(json.dumps(dict(meta, tmux_location="root")))
        text = self.long_text()
        self.assertEqual(B.long_input_as_file("dddd0000000d", dict(meta, tmux_location="root"), text), (text, None))
        self.assertFalse((d / "inbox").exists())

    def test_a_shared_viewer_sees_the_files_name_only(self):
        # the leak review
        ev = {"type": "user_message", "text": "t", "sent_as": "頭 /home/u/x/1_aiza-input.md",
              "as_file": {"path": "/home/u/sandhome/.aiza/s/inbox/1_aiza-input.md", "chars": 2400}}
        self.assertIs(B.long_input_for_viewer(ev, None), ev)
        seen = B.long_input_for_viewer(ev, "someone")
        self.assertEqual(seen["as_file"], {"path": "1_aiza-input.md", "chars": 2400})
        self.assertNotIn("sent_as", seen)
        self.assertIn("sent_as", ev)          # the stored one is untouched


if __name__ == "__main__":
    unittest.main()
