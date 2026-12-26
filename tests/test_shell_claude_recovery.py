"""Regression tests for audit; all state is synthetic."""
import json
import os
import time
import unittest
from unittest.mock import patch
import test_shell_claude_checkpoint as checkpoint
from test_shell_claude_watcher import B, OLD, assistant
from test_usage import line


class RecoveryTest(unittest.TestCase):
    setUp = checkpoint.CheckpointTest.setUp
    tearDown = checkpoint.CheckpointTest.tearDown
    write = checkpoint.CheckpointTest.write
    shown = checkpoint.CheckpointTest.shown
    start = checkpoint.CheckpointTest.start
    settle = checkpoint.CheckpointTest.settle
    stop = checkpoint.CheckpointTest.stop
    cursor = checkpoint.CheckpointTest.cursor
    consumed = checkpoint.CheckpointTest.consumed

    def usage(self):
        return json.loads((self.root / self.sid / B.USAGE_FILENAME).read_text())

    def test_event_failure_recovers_without_restart(self):
        self.consumed()
        original = B.append_event
        remaining = [1]
        def once(sid, event):
            if remaining[0] and event.get('text') == 'B':
                remaining[0] -= 1
                raise OSError('one event failure')
            return original(sid, event)
        with patch.object(B, 'append_event', side_effect=once):
            self.start()
            thread = self.thread
            self.write(OLD, assistant('B'))
            self.settle(lambda: 'B' in self.shown())
            self.assertTrue(thread.is_alive())
        self.assertEqual(self.shown(), ['A', 'B'])

    def test_supervisor_releases_started_flag(self):
        B._shell_claude_watchers_started.add(self.sid)
        self.consumed()
        self.assertNotIn(self.sid, B._shell_claude_watchers_started)

    def test_backfill_failure_is_not_completion(self):
        self.write(OLD, ''.join(json.dumps(line(str(i))) + '\n' for i in range(3)))
        transcript = self.proj / (OLD + '.jsonl')
        original = B.usage_note
        failed = [False]
        def once(sid, obj, **kw):
            if obj['message']['id'] == '1' and not failed[0]:
                failed[0] = True
                raise OSError('middle of backfill')
            return original(sid, obj, **kw)
        with patch.object(B, 'usage_note', side_effect=once):
            with self.assertRaises(OSError):
                B.usage_backfill(self.sid, transcript, synchronous=True)
        self.assertEqual(self.usage()['by_model']['claude-opus-5-5']['messages'], 1)
        self.assertNotIn('shell_backfill', self.usage())
        B.usage_backfill(self.sid, transcript, synchronous=True)
        B.usage_backfill(self.sid, transcript, synchronous=True)
        self.assertEqual(self.usage()['by_model']['claude-opus-5-5']['messages'], 3)
        self.assertIn(str(transcript), self.usage()['shell_backfill'])

    def test_legacy_and_codex_writers_retain_shell_ids(self):
        with patch.object(B, 'USAGE_IDS_KEEP', 2):
            for i in range(4):
                B.usage_note(self.sid, line(str(i)), strict=True)
            B.usage_note(self.sid, line('legacy'))
            B.usage_codex_note(self.sid, 'gpt-test', {'input_tokens': 5}, 'codex-event')
            for i in range(4):
                B.usage_note(self.sid, line(str(i)), strict=True)
        self.assertEqual(self.usage()['by_model']['claude-opus-5-5']['messages'], 5)
        self.assertEqual(self.usage()['by_model']['gpt-test']['messages'], 1)
        self.assertEqual(len(self.usage()['ids']), 6)

    def test_same_inode_same_tail_rewrite_at_restart(self):
        suffix = json.dumps({'padding': 'x' * 300}) + '\n'
        self.write(OLD, assistant('A') + suffix)
        self.start(); self.settle(lambda: self.cursor().exists()); self.stop()
        path = self.proj / (OLD + '.jsonl')
        before = path.stat()
        path.write_text(assistant('B') + suffix)
        # Even restored mtime cannot make ctime identical.
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertEqual(path.stat().st_ino, before.st_ino)
        self.start(); self.settle(lambda: 'B' in self.shown())
        self.assertEqual(self.shown(), ['A', 'B'])

    def test_same_inode_same_tail_live_rewrite(self):
        suffix = json.dumps({'padding': 'x' * 300}) + '\n'
        self.write(OLD, assistant('A') + suffix)
        self.start(); self.settle(lambda: self.cursor().exists())
        path = self.proj / (OLD + '.jsonl')
        before = path.stat()
        path.write_text(assistant('B') + suffix)
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.settle(lambda: 'B' in self.shown())
        self.assertEqual(self.shown(), ['A', 'B'])

    def test_stale_usage_mirror_is_repaired_at_eof(self):
        first = line('A'); first['message']['content'][0]['text'] = 'A'
        second = line('B'); second['message']['content'][0]['text'] = 'B'
        self.write(OLD, json.dumps(first) + '\n')
        self.start(); self.settle(lambda: self.cursor().exists())
        old = (self.root / self.sid / B.USAGE_FILENAME).read_bytes()
        self.write(OLD, json.dumps(second) + '\n')
        self.settle(lambda: 'B' in self.shown()); self.stop()
        usage_path = self.root / self.sid / B.USAGE_FILENAME
        usage_path.write_bytes(old)
        self.start(); self.settle(lambda: self.usage()['by_model']['claude-opus-5-5']['messages'] == 2)
        self.assertEqual(self.usage()['by_model']['claude-opus-5-5']['messages'], 2)
        usage_path.write_bytes(old)
        self.settle(lambda: self.usage()['by_model']['claude-opus-5-5']['messages'] == 2)
        self.assertEqual(self.usage()['by_model']['claude-opus-5-5']['messages'], 2)
        self.assertEqual(self.shown(), ['A', 'B'])

    def test_prefix_oserror_reaches_acl_recovery(self):
        self.consumed()
        self.start(); self.settle(timeout=.1)
        original = B._shell_prefix_digest
        remaining = [1]
        def once(f, pos):
            if remaining[0]:
                remaining[0] -= 1
                raise PermissionError('prefix permission')
            return original(f, pos)
        with patch.object(B, '_shell_prefix_digest', side_effect=once), patch.object(
                B, '_note_transcript_read_failure', wraps=B._note_transcript_read_failure) as failure:
            (self.proj / (OLD + '.jsonl')).write_text(assistant('B'))
            self.settle(lambda: 'B' in self.shown())
            self.assertGreaterEqual(failure.call_count, 1)
        self.assertEqual(self.shown(), ['A', 'B'])

    def test_mirror_write_failure_recovers_without_double_charge(self):
        self.consumed()
        row = line('one'); row['message']['content'][0]['text'] = 'B'
        original = B.sb_write_text_atomic
        remaining = [1]
        def once(path, data, *a, **kw):
            if path.name == B.USAGE_FILENAME and remaining[0]:
                remaining[0] -= 1
                raise OSError('one public mirror failure')
            return original(path, data, *a, **kw)
        with patch.object(B, 'sb_write_text_atomic', side_effect=once):
            self.start(); self.write(OLD, json.dumps(row) + '\n')
            self.settle(lambda: 'B' in self.shown())
            self.assertTrue(self.thread.is_alive())
        self.assertEqual(self.shown(), ['A', 'B'])
        self.assertEqual(self.usage()['by_model']['claude-opus-5-5']['messages'], 1)

    def test_usage_restore_permission_error_reaches_acl_path(self):
        row = line('one'); row['message']['content'][0]['text'] = 'A'
        self.write(OLD, json.dumps(row) + '\n')
        self.start(); self.settle(lambda: self.cursor().exists()); self.stop()
        original = B._shell_usage_protect
        remaining = [1]
        def once(sid):
            if remaining[0]:
                remaining[0] -= 1
                raise PermissionError('usage restoration')
            return original(sid)
        with patch.object(B, '_shell_usage_protect', side_effect=once), patch.object(
                B, '_note_transcript_read_failure', wraps=B._note_transcript_read_failure) as failure:
            self.start(); self.write(OLD, assistant('B'))
            self.settle(lambda: 'B' in self.shown())
            self.assertGreaterEqual(failure.call_count, 1)
        self.assertEqual(self.shown(), ['A', 'B'])

    def test_event_persisted_then_error_is_not_duplicated(self):
        self.consumed()
        original = B.append_event
        remaining = [1]
        def once(sid, event):
            result = original(sid, event)
            if remaining[0] and event.get('text') == 'B':
                remaining[0] -= 1
                raise OSError('after durable append')
            return result
        with patch.object(B, 'append_event', side_effect=once):
            self.start(); self.write(OLD, assistant('B'))
            self.settle(lambda: self.cursor().exists() and json.loads(self.cursor().read_text())['pos'] ==
                        (self.proj / (OLD + '.jsonl')).stat().st_size)
        self.assertEqual(self.shown(), ['A', 'B'])
        self.assertTrue(self.thread.is_alive())

    def test_chat_same_inode_same_tail_rewrite_invalidates_cursor(self):
        self.consumed()
        events = self.root / self.sid / 'events.jsonl'
        events.write_text(json.dumps({'type': 'agent_output', 'text': 'A'}) + '\n' +
                          json.dumps({'type': 'padding', 'text': 'z' * 300}) + '\n')
        transcript = self.proj / (OLD + '.jsonl')
        B._shell_transcript_save(self.sid, transcript, transcript.stat().st_size, transcript.stat())
        before = events.stat()
        events.write_text(events.read_text().replace('"A"', '"Q"'))
        os.utime(events, ns=(before.st_atime_ns, before.st_mtime_ns))
        with transcript.open('rb') as f:
            self.assertIsNone(B._shell_transcript_resume(self.sid, transcript, f, transcript.stat()))
        self.start(); self.settle(lambda: 'A' in self.shown())
        self.assertEqual(self.shown(), ['Q', 'A'])

    def test_live_rewrite_with_indistinguishable_stat_uses_notification_or_safety_check(self):
        suffix = json.dumps({'padding': 'x' * 300}) + '\n'
        with patch.object(B, '_shell_source_stamp', return_value=[0, 0, 0]):
            self.write(OLD, assistant('A') + suffix)
            self.start(); self.settle(lambda: self.cursor().exists())
            (self.proj / (OLD + '.jsonl')).write_text(assistant('B') + suffix)
            self.settle(lambda: 'B' in self.shown())
            self.assertEqual(self.shown(), ['A', 'B'])
            self.stop()

    def test_notification_is_retained_after_prefix_permission_error(self):
        with patch.object(B, '_shell_source_stamp', return_value=[0, 0, 0]):
            self.consumed()
            self.start(); self.settle(timeout=.1)
            original = B._shell_prefix_digest
            remaining = [1]
            def once(f, pos):
                if remaining[0]:
                    remaining[0] -= 1
                    raise PermissionError('notification-only source change')
                return original(f, pos)
            with patch.object(B, '_shell_prefix_digest', side_effect=once):
                (self.proj / (OLD + '.jsonl')).write_text(assistant('B'))
                self.settle(lambda: 'B' in self.shown())
            self.assertEqual(self.shown(), ['A', 'B'])
            self.stop()
