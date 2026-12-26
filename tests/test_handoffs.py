"""Handoffs followed until done (the plan's stage 2): a talkto that reached
another session, tracked once the sender ends its turn with
「済み — 〈相手〉へ引き継ぎ」, settled when the receiver declares 済み, closed
only by the sender.

    python3 -m unittest discover -s tests -v
"""
import json
import tempfile
import unittest
from pathlib import Path

from test_shared_search import B


class HandoffTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.saved = {k: getattr(B, k) for k in ("HANDOFFS_PATH", "session_dir")}
        B.HANDOFFS_PATH = self.root / "handoffs.json"
        B.session_dir = lambda sid: self.root / sid
        for sid, label in (("aaaaaaaaaa01", "A"), ("bbbbbbbbbb01", "B")):
            (self.root / sid).mkdir()
            (self.root / sid / "meta.json").write_text(json.dumps({"id": sid, "label": label}))

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(B, k, v)
        self.tmp.cleanup()

    def test_tracked_settled_closed(self):
        B.handoff_record("aaaaaaaaaa01", "bbbbbbbbbb01", "please  fix\\n the build", ts=100)
        self.assertEqual(B.handoffs_open(), [])              # not tracked until the sender says so
        B.handoff_turn_ended("aaaaaaaaaa01", {"state": "done", "text": "Bへ引き継ぎ"}, 90, 110)
        [h] = B.handoffs_open()
        self.assertEqual((h["from_label"], h["to_label"], h["head"], h["done_ts"]), ("A", "B", "please fix\\n the build", None))
        B.handoff_turn_ended("bbbbbbbbbb01", {"state": "snooze", "text": "x"}, 0, 150)
        self.assertIsNone(B.handoffs_open()[0]["done_ts"])   # waiting is not done
        B.handoff_turn_ended("bbbbbbbbbb01", {"state": "done", "text": "直した"}, 0, 200)
        self.assertEqual(B.handoffs_open()[0]["done_ts"], 200)
        self.assertTrue(B.handoff_close(h["id"]))
        self.assertEqual(B.handoffs_open(), [])
        self.assertFalse(B.handoff_close(h["id"]))

    def test_only_this_turn_and_only_a_handoff(self):
        B.handoff_record("aaaaaaaaaa01", "bbbbbbbbbb01", "old", ts=10)
        B.handoff_record("aaaaaaaaaa01", "bbbbbbbbbb01", "new", ts=100)
        B.handoff_turn_ended("aaaaaaaaaa01", {"state": "done", "text": "終わった"}, 90, 110)
        self.assertEqual(B.handoffs_open(), [])              # 済み without 引き継ぎ tracks nothing
        B.handoff_turn_ended("aaaaaaaaaa01", {"state": "done", "text": "Bへ引き継ぎ"}, 90, 110)
        self.assertEqual([h["head"] for h in B.handoffs_open()], ["new"])

    def test_bounded(self):
        for i in range(B.HANDOFF_KEEP + 20):
            B.handoff_record("aaaaaaaaaa01", "bbbbbbbbbb01", f"m{i}", ts=i)
        self.assertEqual(len(B._load_handoffs()), B.HANDOFF_KEEP)

    def test_a_handoff_makes_no_branch(self):
        """決まり 1・4 (2026-12-24): without a branch of its own it makes none at the turn's end (before: one per receiver)."""
        calls, saved = [], B.tree_call
        B.tree_call = lambda req: calls.append(req) or {"nodes": [], "teams": []}
        try:
            B.handoff_record("aaaaaaaaaa01", "bbbbbbbbbb01", "one", ts=100)
            B.handoff_turn_ended("aaaaaaaaaa01", {"state": "done", "text": "Bへ引き継ぎ"}, 90, 110)
        finally:
            B.tree_call = saved
        self.assertEqual([c for c in calls if c["op"] != "list"], [])
        self.assertNotIn("branch", B._load_handoffs()[0])


if __name__ == "__main__":
    unittest.main()
