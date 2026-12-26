"""Synthetic local shell checkpoint lifecycle; never uses real transcripts."""
import json
import os
import time
import unittest
from unittest.mock import patch
import test_shell_claude_watcher as watcher
from test_shell_claude_watcher import B, OLD, assistant
from test_usage import line


class CheckpointTest(unittest.TestCase):
    setUp = watcher.WatcherTest.setUp
    tearDown = watcher.WatcherTest.tearDown
    write = watcher.WatcherTest.write
    shown = watcher.WatcherTest.shown
    start = watcher.WatcherTest.start
    settle = watcher.WatcherTest.settle

    def stop(self):
        p = self.root / self.sid / 'meta.json'
        d = json.loads(p.read_text()); d['stopped'] = True; p.write_text(json.dumps(d))
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())
        self.thread = None
        d['stopped'] = False; p.write_text(json.dumps(d))

    def cursor(self):
        return B.SHELL_TRANSCRIPT_POS_DIR / (self.sid + '.json')

    def consumed(self, text='A'):
        self.write(OLD, assistant(text))
        self.start()
        self.settle(lambda: self.cursor().exists())
        self.assertEqual(self.shown(), [text])
        self.stop()

    def test_eof_and_identical_fresh_reply(self):
        self.consumed()
        with patch.object(B, '_split_assistant_text_events', wraps=B._split_assistant_text_events) as split:
            self.start(); self.settle(timeout=.1)
            self.assertEqual(split.call_count, 0)
            self.write(OLD, assistant('A'))
            self.settle(lambda: len(self.shown()) == 2)
        self.assertEqual(self.shown(), ['A', 'A'])

    def test_large_gap(self):
        self.consumed()
        self.write(OLD, json.dumps({'padding': 'x' * (B.TRANSCRIPT_POS_CATCHUP_MAX + 10)}) + '\n' + assistant('B'))
        with patch.object(B, '_split_assistant_text_events', wraps=B._split_assistant_text_events) as split:
            self.start(); self.settle(lambda: 'B' in self.shown())
            self.assertNotIn(assistant('A').encode(), split.call_args_list[0].args[0])
        self.assertEqual(self.shown(), ['A', 'B'])

    def test_partial_line_restart(self):
        whole = assistant('B')
        self.write(OLD, assistant('A') + whole[:20])
        self.start(); self.settle(lambda: self.cursor().exists()); self.stop()
        self.assertEqual(json.loads(self.cursor().read_text())['pos'], len(assistant('A')))
        self.write(OLD, whole[20:])
        self.start(); self.settle(lambda: 'B' in self.shown())
        self.assertEqual(self.shown(), ['A', 'B'])

    def test_replaced_and_truncated(self):
        self.consumed()
        path = self.proj / (OLD + '.jsonl')
        new = path.with_suffix('.new'); new.write_text(assistant('A') + assistant('B')); os.replace(new, path)
        self.start(); self.settle(lambda: 'B' in self.shown())
        path.write_text(assistant('C'))
        self.settle(lambda: 'C' in self.shown())
        self.assertEqual(self.shown(), ['A', 'B', 'C'])

    def test_same_inode_rewritten_across_restart(self):
        self.consumed()
        (self.proj / (OLD + '.jsonl')).write_text(assistant('C'))
        self.start(); self.settle(lambda: 'C' in self.shown())
        self.assertEqual(self.shown(), ['A', 'C'])

    def test_append_before_checkpoint_failure(self):
        self.consumed()
        with patch.object(B, '_shell_transcript_save', side_effect=OSError('injected')) as failure:
            self.start(); self.write(OLD, assistant('B'))
            self.settle(lambda: failure.call_count > 0); self.stop()
        self.assertEqual(self.shown(), ['A', 'B'])
        self.write(OLD, assistant('C'))
        self.start(); self.settle(lambda: 'C' in self.shown())
        self.assertEqual(self.shown(), ['A', 'B', 'C'])

    def test_usage_write_failure_does_not_advance(self):
        self.consumed()
        old = self.cursor().read_bytes()
        msg = line('usage1'); msg['message']['content'][0]['text'] = 'B'
        original = B.sb_write_text_atomic
        def fail(path, data, *a, **kw):
            if path.name == B.USAGE_FILENAME:
                raise OSError('injected usage failure')
            return original(path, data, *a, **kw)
        self.write(OLD, json.dumps(msg) + '\n')
        with patch.object(B, 'sb_write_text_atomic', side_effect=fail) as failure:
            self.start(); self.settle(lambda: failure.call_count > 0); self.stop()
        self.assertEqual(self.cursor().read_bytes(), old)
        self.assertEqual(self.shown(), ['A'])
        self.start(); self.settle(lambda: 'B' in self.shown()); self.stop()
        data = json.loads((self.root / self.sid / B.USAGE_FILENAME).read_text())
        self.assertEqual(data['by_model']['claude-opus-5-5']['messages'], 1)
        self.start(); self.settle(timeout=.1)
        self.assertEqual(self.shown(), ['A', 'B'])

    def test_append_failure_does_not_advance(self):
        self.consumed()
        old = self.cursor().read_bytes()
        msg = line('append-failed'); msg['message']['content'][0]['text'] = 'B'
        self.write(OLD, json.dumps(msg) + '\n')
        with patch.object(B, 'append_event', side_effect=OSError('injected append failure')) as failure:
            self.start(); self.settle(lambda: failure.call_count > 0); self.stop()
        self.assertEqual(self.cursor().read_bytes(), old)
        self.start(); self.settle(lambda: 'B' in self.shown())
        self.assertEqual(self.shown(), ['A', 'B'])

        data = json.loads((self.root / self.sid / B.USAGE_FILENAME).read_text())
        self.assertEqual(data['by_model']['claude-opus-5-5']['messages'], 1)

    def test_metadata_only_change_settles(self):
        self.consumed()
        self.start()
        self.settle(timeout=.15)
        p = self.proj / (OLD + '.jsonl')
        with patch.object(B, '_shell_prefix_digest', wraps=B._shell_prefix_digest) as scan:
            stamp = p.stat().st_mtime_ns + 1000000000
            os.utime(p, ns=(stamp, stamp))
            self.settle(lambda: scan.call_count > 0, timeout=.5)
            self.assertGreater(scan.call_count, 0)
            settled = scan.call_count
            self.settle(timeout=.1)
            self.assertEqual(scan.call_count, settled)
            self.assertTrue(self.thread.is_alive())
        self.assertEqual(self.shown(), ['A'])

    def test_recheck_requires_same_observation(self):
        path = self.proj / (OLD + '.jsonl')
        original = B._shell_prefix_digest
        for kind in ('replace', 'touch', 'truncate', 'denied'):
            with self.subTest(kind=kind):
                path.write_bytes(b'abc')
                st = path.stat()
                def concurrent(f, pos):
                    if kind == 'truncate':
                        path.write_bytes(b'')
                    value = original(f, pos)
                    if kind == 'replace':
                        tmp = path.with_suffix('.tmp')
                        tmp.write_bytes(b'xyz')
                        tmp.replace(path)
                    elif kind == 'touch':
                        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1000000000))
                    return value
                with patch.object(B, '_shell_prefix_digest', side_effect=concurrent):
                    if kind == 'denied':
                        with patch.object(B, 'sb_stat', side_effect=PermissionError):
                            with self.assertRaises(PermissionError):
                                B._shell_recheck_prefix(path, st, 3)
                    elif kind == 'truncate':
                        with self.assertRaises(OSError):
                            B._shell_recheck_prefix(path, st, 3)
                    else:
                        self.assertIsNone(B._shell_recheck_prefix(path, st, 3))

    def test_same_inode_live_rewrite(self):
        self.consumed()
        self.start(); self.settle(timeout=.1)
        (self.proj / (OLD + '.jsonl')).write_text(assistant('C'))
        self.settle(lambda: 'C' in self.shown())
        self.assertEqual(self.shown(), ['A', 'C'])

    def test_usage_ids_survive_retention_window_and_rotation(self):
        with patch.object(B, 'USAGE_IDS_KEEP', 2):
            rows = []
            for i in range(4):
                row = line(str(i)); row['message']['content'][0]['text'] = str(i)
                rows.append(json.dumps(row) + '\n')
            self.write(OLD, ''.join(rows))
            self.start(); self.settle(lambda: len(self.shown()) == 4); self.stop()
            path = self.proj / (OLD + '.jsonl')
            new = path.with_suffix('.new'); new.write_text(''.join(rows)); os.replace(new, path)
            self.start(); self.settle(timeout=.1); self.stop()
        data = json.loads((self.root / self.sid / B.USAGE_FILENAME).read_text())
        self.assertEqual(data['by_model']['claude-opus-5-5']['messages'], 4)
        self.assertEqual(self.shown(), ['0', '1', '2', '3'])

    def test_missing_chat_rebuilds_history(self):
        self.consumed()
        (self.root / self.sid / 'events.jsonl').write_text('')
        self.start(); self.settle(lambda: self.shown() == ['A'])
        self.assertEqual(self.shown(), ['A'])

    def test_large_history_resume_validates_prefix_without_json_replay(self):
        payload = assistant('history') * 20000
        self.write(OLD, payload)
        path = self.proj / (OLD + '.jsonl')
        events = self.root / self.sid / 'events.jsonl'
        events.write_text(json.dumps({'type': 'agent_output', 'text': 'history'}) + '\n')
        B._shell_transcript_save(self.sid, path, path.stat().st_size, path.stat())
        sizes = []
        with path.open('rb') as f:
            class Reader:
                def seek(self, pos):
                    return f.seek(pos)
                def read(self, size):
                    value = f.read(size); sizes.append(len(value)); return value
            t = time.perf_counter()
            pos, chat_pos = B._shell_transcript_resume(self.sid, path, Reader(), path.stat())
            elapsed = time.perf_counter() - t
        self.assertEqual(pos, len(payload))
        self.assertEqual(chat_pos, events.stat().st_size)
        self.assertEqual(sum(sizes), len(payload) + 128)
        print(f"checkpoint synthetic: {len(payload)} transcript bytes, {sum(sizes)} read, {elapsed:.6f}s")

    def test_resume_open_permission_failure_retries(self):
        self.consumed()
        original = B.sb_open
        remaining = [1]
        def denied(path, *a, **kw):
            if path == self.proj / (OLD + '.jsonl') and remaining[0]:
                remaining[0] -= 1
                raise PermissionError('synthetic')
            return original(path, *a, **kw)
        with patch.object(B, 'sb_open', side_effect=denied), patch.object(
                B, '_note_transcript_read_failure', wraps=B._note_transcript_read_failure) as failure:
            self.start(); self.write(OLD, assistant('B'))
            self.settle(lambda: 'B' in self.shown())
            self.assertGreaterEqual(failure.call_count, 1)
        self.assertEqual(self.shown(), ['A', 'B'])

    def test_save_refuses_source_changed_during_batch(self):
        self.write(OLD, assistant('A'))
        path = self.proj / (OLD + '.jsonl')
        before = path.stat()
        path.write_text(assistant('B'))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 1000))
        B._shell_transcript_save(self.sid, path, before.st_size, before)
        self.assertFalse(self.cursor().exists())
