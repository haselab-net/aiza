"""A stopped devbox Claude with the screen is reopened as 会話だけ (2026-12-09, the user), and a
会話だけ one resumed to take a text does not wait for a screen it has none of.

    python3 -m unittest discover -s tests -v
"""
import subprocess
import unittest
from unittest import mock

from test_shared_search import B

SID, CONV = "d0d0d0d0d0d0", "0e000000-0000-4000-8000-00000000000a"


class ReopenAsChatTest(unittest.TestCase):
    def setUp(self):
        self.meta = {"id": SID, "preset": "claude-tui", "stopped": True, "tmux_location": "container",
                     "claude_session_id": CONV}
        self.chat = False
        self.kind = "devbox"
        for k, v in {"load_meta": lambda sid: dict(self.meta) if sid == SID else None,
                     "chat_is": lambda sid: self.chat,
                     "spawn_kind_of": lambda sid: self.kind}.items():
            p = mock.patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)

    def test_a_devbox_screen_chat(self):
        self.assertTrue(B.reopen_as_chat(SID, CONV, "claude-tui"))

    def test_not_these(self):
        cases = [({"shared_with": ["bob"]}, None), ({"shared_read": ["bob"]}, None), ({"issue": "o/r#1"}, None),
                 ({"desk": "n000000000001"}, None), ({"auto": True}, None), ({"stopped": False}, None),
                 ({"preset": "claude-tui-winbox"}, None), ({}, "mail"), ({}, "host")]
        for change, kind in cases:
            self.meta = dict({"id": SID, "preset": "claude-tui", "stopped": True, "tmux_location": "container",
                              "claude_session_id": CONV}, **change)
            self.kind = kind or "devbox"
            self.assertFalse(B.reopen_as_chat(SID, CONV, "claude-tui"), (change, kind))
        self.meta.pop("shared_with", None)
        self.kind = "devbox"
        self.assertFalse(B.reopen_as_chat(SID, "another", "claude-tui"))      # not its conversation
        self.assertFalse(B.reopen_as_chat(SID, CONV, "codex-tui"))
        self.chat = True
        self.assertFalse(B.reopen_as_chat(SID, CONV, "claude-tui"))           # already 会話だけ

    def test_a_chat_does_not_wait_for_a_screen(self):
        self.chat = True
        self.meta["stopped"] = False
        with mock.patch.object(B, "_chat_state", lambda sid: {"commands": []}):
            self.assertTrue(B._wait_prompt(SID, 5))
        with mock.patch.object(B, "_chat_state", lambda sid: {}):
            self.assertTrue(B._wait_prompt(SID, 0.3))       # running: chat.in keeps the text
        self.meta["stopped"] = True
        self.assertFalse(B._wait_prompt(SID, 0.3))


class StoppedToChatTest(unittest.TestCase):
    """--stopped-to-chat: the stopped ones only, a backup that undoes it, nothing of a running one touched."""

    def setUp(self):
        import json
        import tempfile
        from pathlib import Path
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        (base / "s").mkdir()
        mk = lambda i, **kw: dict({"id": i, "preset": "claude-tui", "stopped": True, "tmux_location": "container",
                                   "claude_session_id": CONV}, **kw)
        self.metas = {"a00000000001": mk("a00000000001"), "a00000000002": mk("a00000000002"),
                      "a00000000003": mk("a00000000003", stopped=False),
                      "a00000000004": mk("a00000000004", shared_with=["x"]),
                      "a00000000005": mk("a00000000005", auto=True),
                      "a00000000006": dict(mk("a00000000006"), preset="claude-chat")}
        for i in self.metas:
            (base / "s" / i).mkdir()
        self.rec = {"a00000000006"}
        self.base = base
        patches = {"SESSIONS_DIR": base / "s", "STATE_DIR": base,
                   "load_meta": lambda sid: json.loads(json.dumps(self.metas[sid])) if sid in self.metas else None,
                   "save_meta": lambda sid, m: self.metas.__setitem__(sid, m),
                   "chat_is": lambda sid: sid in self.rec,
                   "chat_record_add": lambda sid: self.rec.add(sid),
                   "chat_record_remove": lambda sid: self.rec.discard(sid),
                   "spawn_kind_of": lambda sid: "devbox",
                   "tmux_query": lambda *args: subprocess.CompletedProcess(args, 0, "", "")}
        for k, v in patches.items():
            p = mock.patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)

    def test_dry_changes_nothing(self):
        ids, skipped = B.stopped_to_chat(dry=True)
        self.assertEqual(ids, ["a00000000001", "a00000000002"])
        self.assertEqual(skipped, {"not-stopped-tui": 1, "shared": 1, "dispatcher-or-linked": 1})
        self.assertEqual(self.metas["a00000000001"]["preset"], "claude-tui")
        self.assertEqual(self.rec, {"a00000000006"})

    def test_live_pane_is_skipped_even_if_metadata_says_stopped(self):
        panes = subprocess.CompletedProcess([], 0, "a00000000001 0\na00000000002 1\n", "")
        with mock.patch.object(B, "tmux_query", return_value=panes):
            ids, skipped = B.stopped_to_chat(dry=True)
        self.assertEqual(ids, ["a00000000002"])
        self.assertEqual(skipped["live-pane"], 1)

    def test_rewrite_refuses_to_guess_when_tmux_cannot_be_checked(self):
        failure = subprocess.CompletedProcess([], 1, "", "unavailable")
        with mock.patch.object(B, "tmux_query", return_value=failure):
            with self.assertRaisesRegex(RuntimeError, "could not verify"):
                B.stopped_to_chat()
        self.assertEqual(self.rec, {"a00000000006"})

    def test_rewrite_and_undo(self):
        backup = self.base / "bk.json"
        ids, _ = B.stopped_to_chat(backup=backup)
        self.assertEqual(ids, ["a00000000001", "a00000000002"])
        for i in ids:
            self.assertEqual(self.metas[i]["preset"], "claude-chat")
            self.assertIn(i, self.rec)
        self.assertEqual(self.metas["a00000000003"]["preset"], "claude-tui")      # running: untouched
        self.assertEqual(B.stopped_to_chat()[0], [])                                # a second run: nothing
        self.assertEqual(B.stopped_to_chat_undo(backup), ids)
        self.assertEqual(self.metas["a00000000001"]["preset"], "claude-tui")
        self.assertEqual(self.rec, {"a00000000006"})                                # not the one that was a chat before


if __name__ == "__main__":
    unittest.main()
