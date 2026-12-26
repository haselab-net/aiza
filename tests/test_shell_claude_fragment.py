import json
import threading
import unittest
from unittest.mock import patch

import test_shell_claude_background as background
from test_shell_claude_watcher import B, OLD, assistant
from test_usage import line


class IndependentBackground(unittest.TestCase):
    setUp = background.BackgroundTest.setUp
    tearDown = background.BackgroundTest.tearDown
    write = background.BackgroundTest.write
    start = background.BackgroundTest.start
    stop = background.BackgroundTest.stop
    settle = background.BackgroundTest.settle
    shown = background.BackgroundTest.shown
    cursor = background.BackgroundTest.cursor
    consumed = background.BackgroundTest.consumed
    usage = background.BackgroundTest.usage

    def test_rewritten_partial_record_does_not_leave_wrong_usage_after_replay(self):
        self.consumed()
        source = self.proj / (OLD + '.jsonl')
        prefix = source.read_bytes()
        row = line('one', input_tokens=10)
        row['message']['content'][0]['text'] = 'B'
        old = (json.dumps(row) + '\n').encode()
        row['message']['usage']['input_tokens'] = 90
        new = (json.dumps(row) + '\n').encode()
        split = old.index(b'"input_tokens": 10') + len(b'"input_tokens": 10')
        self.assertEqual(len(old), len(new))
        self.assertEqual(old[split:], new[split:])
        processed_partial = threading.Event()
        accept = B._ShellCheckpointWorker.accept
        def notice_partial(worker, receipt, pos, state, st):
            result = accept(worker, receipt, pos, state, st)
            if pos == len(prefix) and st.st_size == len(prefix) + split:
                processed_partial.set()
            return result
        with patch.object(B._ShellCheckpointWorker, 'accept', notice_partial):
            self.start()
            self.write(OLD, old[:split].decode())
            self.assertTrue(processed_partial.wait(2))
            with source.open('r+b') as f:
                f.seek(len(prefix))
                f.write(new)
            self.settle(lambda: json.loads(self.cursor().read_text())['pos'] == source.stat().st_size)
            self.assertEqual(json.loads(self.cursor().read_text())['pos'], source.stat().st_size)
        self.assertEqual(self.shown(), ['A', 'B'])
        usage = self.usage()['by_model']['claude-opus-5-5']
        self.assertEqual(usage['messages'], 1)
        self.assertEqual(usage['input'], 90)

    def test_background_proof_does_not_hold_publish_lock_across_full_read(self):
        self.consumed()
        source = self.proj / (OLD + '.jsonl')
        entered, release, finished = threading.Event(), threading.Event(), threading.Event()
        state = B._shell_prefix_state
        def slow(f, pos, **kwargs):
            if str(f.name) == str(source) and threading.current_thread().name.startswith('shell-verify-') and not entered.is_set():
                entered.set()
                release.wait(3)
            return state(f, pos, **kwargs)
        def append():
            B.append_event(self.sid, {'type': 'system', 'text': 'concurrent'})
            finished.set()
        writer = threading.Thread(target=append)
        with patch.object(B, '_shell_prefix_state', side_effect=slow):
            self.start()
            self.write(OLD, assistant('B'))
            self.assertTrue(entered.wait(2))
            try:
                writer.start()
                independent = finished.wait(.25)
            finally:
                release.set()
                writer.join(3)
            self.settle(lambda: json.loads(self.cursor().read_text())['pos'] == source.stat().st_size)
        self.assertTrue(finished.is_set())
        self.assertTrue(independent, 'the event publisher is blocked by background source hashing')

    def test_other_session_on_same_lock_stripe_is_not_delayed_by_background_read(self):
        self.consumed()
        source = self.proj / (OLD + '.jsonl')
        stripe = hash(self.sid) % len(B._event_publish_locks)
        same = different = None
        for n in range(10000):
            sid = f"cccc{n:012x}"
            if hash(sid) % len(B._event_publish_locks) == stripe:
                same = sid
            else:
                different = sid
            if same and different:
                break
        self.assertTrue(same and different)
        for sid in (same, different):
            folder = self.root / sid
            folder.mkdir()
            (folder / 'events.jsonl').touch()
        entered, release = threading.Event(), threading.Event()
        done = {sid: threading.Event() for sid in (same, different)}
        original = B._shell_prefix_state
        def slow(f, pos, **kwargs):
            if str(f.name) == str(source) and threading.current_thread().name.startswith('shell-verify-') and not entered.is_set():
                entered.set()
                release.wait(3)
            return original(f, pos, **kwargs)
        def append(sid):
            B.append_event(sid, {'type': 'system', 'text': 'other session'})
            done[sid].set()
        writers = [threading.Thread(target=append, args=(sid,), daemon=True) for sid in (same, different)]
        with patch.object(B, '_shell_prefix_state', side_effect=slow):
            self.start()
            self.write(OLD, assistant('B'))
            self.assertTrue(entered.wait(2))
            try:
                for writer in writers:
                    writer.start()
                self.assertTrue(done[different].wait(.25))
                collision_progressed = done[same].wait(.25)
            finally:
                release.set()
                for writer in writers:
                    writer.join(3)
        self.assertTrue(done[same].is_set())
        self.assertTrue(collision_progressed, 'a different session on the same stripe waited for proof')

    def test_complete_rewritten_record_is_seen_before_following_partial_record_finishes(self):
        self.consumed()
        source = self.proj / (OLD + '.jsonl')
        prefix = source.read_bytes()
        stale = assistant('x' * 120)[:-15].encode()
        complete = line('valid', input_tokens=90)
        complete['message']['content'][0]['text'] = 'B'
        complete = (json.dumps(complete) + '\n').encode()
        stale = stale.ljust(len(complete) + 50, b' ')
        next_partial = assistant('Y' * 200).rstrip('\n').encode()
        self.assertNotIn(b'\n', (complete + next_partial)[len(stale):])
        first_seen, released = threading.Event(), threading.Event()
        accept = B._ShellCheckpointWorker.accept
        def pause(worker, receipt, pos, state, st):
            value = accept(worker, receipt, pos, state, st)
            if pos == len(prefix) and st.st_size == len(prefix) + len(stale) and not first_seen.is_set():
                first_seen.set()
                released.wait(2)
            return value
        real_watch = B.fs_watch
        class SourceWatch:
            dir, name, live = str(source.parent), source.name, True
            event = threading.Event()
            def clear(self):
                self.event.clear()
            def poke(self):
                self.event.set()
            def close(self):
                pass
        source_watch = SourceWatch()
        def watch(directory, name=None):
            if str(directory) == str(source.parent) and name == source.name:
                return source_watch
            return real_watch(directory, name)
        with patch.object(B._ShellCheckpointWorker, 'accept', pause), patch.object(B, 'fs_watch', side_effect=watch):
            self.start()
            self.write(OLD, stale.decode())
            self.assertTrue(first_seen.wait(2))
            try:
                with source.open('r+b') as f:
                    f.seek(len(prefix))
                    f.write(complete + next_partial)
                source_watch.event.set()
            finally:
                released.set()
            self.settle(lambda: 'B' in self.shown(), timeout=1.2)
            displayed_before_next_newline = self.shown()
            cursor_before_next_newline = json.loads(self.cursor().read_text())['pos']
            self.write(OLD, '\n')
            self.settle(lambda: 'B' in self.shown() and json.loads(self.cursor().read_text())['pos'] == source.stat().st_size)
            self.assertEqual(self.usage()['by_model']['claude-opus-5-5']['input'], 90)
            self.assertEqual(self.usage()['by_model']['claude-opus-5-5']['messages'], 1)
            self.assertEqual(displayed_before_next_newline, ['A', 'B'],
                             f'complete line waited for the next newline, checkpoint={cursor_before_next_newline}')
