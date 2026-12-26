"""Bind cursor commits to append receipts, using only synthetic files."""
import json
import os
import unittest
from unittest.mock import patch
import test_shell_claude_recovery as recovery
from test_shell_claude_watcher import B, OLD, assistant


class ReceiptTest(unittest.TestCase):
    setUp = recovery.RecoveryTest.setUp
    tearDown = recovery.RecoveryTest.tearDown
    write = recovery.RecoveryTest.write
    shown = recovery.RecoveryTest.shown
    start = recovery.RecoveryTest.start
    settle = recovery.RecoveryTest.settle
    stop = recovery.RecoveryTest.stop
    cursor = recovery.RecoveryTest.cursor
    consumed = recovery.RecoveryTest.consumed

    def replaced_after_append(self, same_inode):
        self.consumed()
        events = self.root / self.sid / 'events.jsonl'
        old_events, old_cursor = events.read_bytes(), self.cursor().read_bytes()
        original = B._shell_transcript_save
        remaining = [1]
        rejected = []
        def swap(sid, path, pos, st, **kw):
            if remaining[0] and any(ev.get('text') == 'B' for ev in kw['chat_receipt']['events']):
                remaining[0] -= 1
                if same_inode:
                    events.write_bytes(old_events)
                else:
                    temp = events.with_suffix('.snapshot')
                    temp.write_bytes(old_events); os.replace(temp, events)
                result = original(sid, path, pos, st, **kw)
                rejected.append(result is None and self.cursor().read_bytes() == old_cursor)
                return result
            return original(sid, path, pos, st, **kw)
        with patch.object(B, '_shell_transcript_save', side_effect=swap):
            self.start(); self.write(OLD, assistant('B'))
            self.settle(lambda: rejected and 'B' in self.shown() and
                        json.loads(self.cursor().read_text())['pos'] == (self.proj / (OLD + '.jsonl')).stat().st_size)
        self.assertEqual(rejected, [True])
        self.assertEqual(self.shown(), ['A', 'B'])
        self.assertTrue(self.thread.is_alive())

    def test_atomic_snapshot_replacement_after_append(self):
        self.replaced_after_append(False)

    def test_same_inode_snapshot_replacement_after_append(self):
        self.replaced_after_append(True)
