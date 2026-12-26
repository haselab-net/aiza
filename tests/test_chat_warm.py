"""🤖 チャットを始める takes a chat started ahead (段1 of the headless-chat plan, 2026-12-09):
only a request for just that kind (devbox Claude, the default folder, a new conversation,
prompts skipped) takes it, and until then no listing sees it.

    python3 -m unittest discover -s tests -v
"""
import threading
import unittest
from unittest import mock

from test_shared_search import B

WARM = "a0a0a0a0a0a0"


class ChatWarmTest(unittest.TestCase):
    def setUp(self):
        self.metas = {WARM: {"id": WARM, "preset": "claude-tui", "label": "claude-tui", "stopped": False}}
        self.saved = []
        self.resized = []
        for k, v in {"load_meta": lambda sid: dict(self.metas[sid]) if sid in self.metas else None,
                     "save_meta": lambda sid, m: self.saved.append((sid, dict(m))),
                     "live_tmux_names": lambda loc: [WARM],
                     "resize_session": lambda sid, c, r=None: self.resized.append((sid, c, r)),
                     "_chat_warm_save": lambda sid: None,
                     "_chat_warm": {"id": WARM, "ts": 0, "ready": True, "preset": "claude-tui"}}.items():
            p = mock.patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(threading, "Thread", lambda target, args=(), daemon=None: mock.Mock(start=lambda: None))
        p.start()
        self.addCleanup(p.stop)
        B._chat_warm_ids.add(WARM)
        self.addCleanup(B._chat_warm_ids.discard, WARM)

    def test_taken_named_and_shown(self):
        meta = B.chat_take({"preset": "claude-tui", "label": "調べもの", "cols": 80, "rows": 30}, None)
        self.assertEqual(meta["id"], WARM)
        self.assertEqual(self.saved[-1][1]["label"], "調べもの")
        self.assertNotIn(WARM, B._chat_warm_ids)
        self.assertIsNone(B._chat_warm)
        self.assertIn(WARM, B._chat_taken_ready)     # its first message goes at once
        B._chat_taken_ready.discard(WARM)

    def test_not_for_another_kind(self):
        for body, cwd in [({"preset": "codex-tui"}, None),
                          ({"preset": "claude-tui", "resume": "x"}, None),
                          ({"preset": "claude-tui", "skip_permissions": False}, None),
                          ({"preset": "claude-tui", "issue": "o/r#1"}, None),
                          ({"preset": "claude-tui"}, "project")]:
            with mock.patch.object(B, "resolve_workdir", lambda c: c or None):
                self.assertIsNone(B.chat_take(body, cwd), body)
        self.assertIn(WARM, B._chat_warm_ids)

    def test_only_the_kind_it_is(self):
        # a 会話だけ one for a 会話だけ start, not for one with the screen, and the other way round
        B._chat_warm = {"id": WARM, "ts": 0, "ready": True, "preset": "claude-chat"}
        self.assertIsNone(B.chat_take({"preset": "claude-tui"}, None))
        meta = B.chat_take({"preset": "claude-chat", "label": "話"}, None)
        self.assertEqual(meta["id"], WARM)
        self.assertEqual(self.saved[-1][1]["label"], "話")
        B._chat_taken_ready.discard(WARM)

    def test_one_kept_the_other_kind_replaces_a_ready_one(self):
        ended, made = [], []
        with mock.patch.object(B, "_chat_warm_ok", lambda p: True), \
                mock.patch.object(B, "_chat_warm_discard", lambda sid: ended.append(sid)), \
                mock.patch.object(B, "create_session", lambda p, l, warm=False: made.append(p) or {"id": "c0c0c0c0c0c0"}), \
                mock.patch.object(B, "_chat_warm_ready", lambda sid, w: True), \
                mock.patch.object(threading, "Thread", lambda target, args=(), daemon=None: mock.Mock(start=lambda: target(*args))):
            self.assertFalse(B.chat_warm("claude-tui"))          # the same kind: kept
            self.assertTrue(B.chat_warm("claude-chat"))
        self.assertEqual((ended, made), ([WARM], ["claude-chat"]))
        self.assertEqual((B._chat_warm["id"], B._chat_warm["preset"]), ("c0c0c0c0c0c0", "claude-chat"))

    def test_not_one_still_coming_up_or_gone(self):
        B._chat_warm = {"id": WARM, "ts": 0, "ready": False, "preset": "claude-tui"}
        self.assertIsNone(B.chat_take({"preset": "claude-tui"}, None))
        B._chat_warm = {"id": WARM, "ts": 0, "ready": True, "preset": "claude-tui"}
        with mock.patch.object(B, "live_tmux_names", lambda loc: []), \
                mock.patch.object(B, "_chat_warm_discard", lambda sid: None):
            self.assertIsNone(B.chat_take({"preset": "claude-tui"}, None))
        self.assertIsNone(B._chat_warm)

    def test_hidden_from_listing(self):
        with mock.patch.object(B, "session_roots", lambda: [self._root()]):
            self.assertEqual([d.name for d in B.iter_session_dirs()], ["b0b0b0b0b0b0"])

    def _root(self):
        import tempfile
        from pathlib import Path
        d = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, d)
        (d / WARM).mkdir()
        (d / "b0b0b0b0b0b0").mkdir()
        return d


if __name__ == "__main__":
    unittest.main()
