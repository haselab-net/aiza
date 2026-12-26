"""Fixed-range background proof; foreground append must not rescan history."""
import json
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import test_shell_claude_recovery as recovery
from test_shell_claude_watcher import B, OLD, assistant
from test_usage import line


class BackgroundTest(unittest.TestCase):
    setUp = recovery.RecoveryTest.setUp
    tearDown = recovery.RecoveryTest.tearDown
    write = recovery.RecoveryTest.write
    shown = recovery.RecoveryTest.shown
    start = recovery.RecoveryTest.start
    settle = recovery.RecoveryTest.settle
    stop = recovery.RecoveryTest.stop
    cursor = recovery.RecoveryTest.cursor
    consumed = recovery.RecoveryTest.consumed
    usage = recovery.RecoveryTest.usage

    def test_large_prefix_append_reads_delta_until_background_deadline(self):
        source = self.proj / (OLD + '.jsonl')
        source.write_text(json.dumps({'padding': 'x' * (4 << 20)}) + '\n' + assistant('A'))
        B.append_event(self.sid, {'type': 'agent_output', 'text': 'A', 'ai': True})
        B._shell_transcript_save(self.sid, source, source.stat().st_size, source.stat())
        events = self.root / self.sid / 'events.jsonl'
        counts = {'main_source': 0, 'main_events': 0, 'bg_source': 0, 'bg_events': 0}
        lock = threading.Lock()
        original_open = B.sb_open
        cycle = [0.0]
        cpu = []
        bg_cpu = []
        original_query, original_accept, original_run = B.tmux_query, B._ShellCheckpointWorker.accept, B._ShellCheckpointWorker._run
        # An append is two notices (written, closed). Read between them, the second makes the watcher read the whole
        # file once more, to be safe. So each append is made at the start of a look of the watcher, which goes on
        # when both are in: the notices come in order, and a file made after the append is seen after them.
        appends = []
        def query(*a, **kw):
            if appends:
                with B.fs_watch(self.proj, 'after') as after:
                    self.assertTrue(after.live)
                    self.write(OLD, assistant(appends.pop(0)))
                    (self.proj / 'after').write_text('')
                    after.event.wait(10)
            cycle[0] = time.thread_time()
            return original_query(*a, **kw)
        def accept(worker, *a, **kw):
            result = original_accept(worker, *a, **kw)
            cpu.append(time.thread_time() - cycle[0])
            return result
        def run(worker, candidate):
            original_run(worker, candidate)
            bg_cpu.append(worker.result['cpu_seconds'])
        class ReadProbe:
            def __init__(self, file, kind):
                self.file, self.kind = file, kind
            def __getattr__(self, name):
                return getattr(self.file, name)
            def __enter__(self):
                self.file.__enter__(); return self
            def __exit__(self, *a):
                return self.file.__exit__(*a)
            def read(self, *a):
                value = self.file.read(*a)
                key = ('bg_' if threading.current_thread().name.startswith('shell-verify-') else 'main_') + self.kind
                with lock:
                    counts[key] += len(value if isinstance(value, bytes) else value.encode())
                return value
            def __iter__(self):
                return self
            def __next__(self):
                value = next(self.file)
                key = ('bg_' if threading.current_thread().name.startswith('shell-verify-') else 'main_') + self.kind
                with lock:
                    counts[key] += len(value if isinstance(value, bytes) else value.encode())
                return value
        def opened(path, *a, **kw):
            file = original_open(path, *a, **kw)
            return ReadProbe(file, 'source' if Path(path) == source else 'events') if Path(path) in (source, events) else file
        # The watcher makes its worker right after its first read of the whole file: counted from there on,
        # however late that read comes (2026-12-24: a fixed 0.3 s was not enough on a busy machine)
        first_read = threading.Event()
        original_init = B._ShellCheckpointWorker.__init__
        def init(worker, *a, **kw):
            original_init(worker, *a, **kw)
            first_read.set()
        with patch.object(B, 'SHELL_VERIFY_INTERVAL', .5), patch.object(B, '_note_claude_cwd', return_value=True), \
                patch.object(B._ShellCheckpointWorker, '__init__', init):
            self.start(); self.assertTrue(first_read.wait(10)); self.settle(timeout=.1)
            before = self.cursor().read_bytes()
            with patch.object(B, 'sb_open', side_effect=opened), patch.object(B, 'tmux_query', side_effect=query), \
                    patch.object(B._ShellCheckpointWorker, 'accept', accept), patch.object(B._ShellCheckpointWorker, '_run', run):
                delta = ''.join(assistant(text) for text in ('B', 'C', 'D', 'E'))
                appends += ['B', 'C', 'D', 'E']
                self.settle(lambda: 'E' in self.shown())
                self.assertEqual(self.cursor().read_bytes(), before)
                self.assertEqual(counts['bg_source'], 0)
                self.assertEqual(counts['main_source'], len(delta.encode()))
                self.settle(lambda: json.loads(self.cursor().read_text())['pos'] == source.stat().st_size)
            self.stop()
        self.assertGreater(counts['bg_source'], 4 << 20)
        self.assertLess(counts['bg_source'], (4 << 20) + 2048)
        print('append measurement', json.dumps(dict(counts, appends=4, interval=.5, main_cpu_ms=round(sum(cpu)*1000, 3),
                                                     bg_cpu_ms=round(sum(bg_cpu)*1000, 3))))

    def test_provisional_cursor_is_never_used_after_restart(self):
        self.consumed()
        old = self.cursor().read_bytes()
        row = line('one'); row['message']['content'][0]['text'] = 'B'
        with patch.object(B, 'SHELL_VERIFY_INTERVAL', 10):
            self.start(); self.write(OLD, json.dumps(row) + '\n')
            self.settle(lambda: 'B' in self.shown()); self.stop()
        self.assertEqual(self.cursor().read_bytes(), old)
        self.start(); self.settle(lambda: self.cursor().read_bytes() != old)
        self.assertEqual(self.shown(), ['A', 'B'])
        self.assertEqual(self.usage()['by_model']['claude-opus-5-5']['messages'], 1)

    def test_continuous_appends_do_not_move_verification_target(self):
        self.consumed()
        entered, release = threading.Event(), threading.Event()
        captures = []
        original = B._shell_transcript_save
        def hold(sid, path, pos, st, **kw):
            first = not entered.is_set()
            if first:
                entered.set(); release.wait(3)
            result = original(sid, path, pos, st, **kw)
            if first:
                captures.append((pos, path.stat().st_size, result['pos'] if result else None))
            return result
        with patch.object(B, '_shell_transcript_save', side_effect=hold):
            self.start(); self.write(OLD, assistant('B'))
            self.assertTrue(entered.wait(3))
            for i in range(10):
                self.write(OLD, assistant(f'new-{i}'))
                time.sleep(.01)
            release.set()
            self.settle(lambda: captures and 'new-9' in self.shown())
        self.assertEqual(captures[0][0], captures[0][2])
        self.assertGreater(captures[0][1], captures[0][0])
        self.assertEqual(len(self.shown()), 12)

    def test_prefix_rewrite_plus_append_is_found_by_background(self):
        a = line('a'); a['message']['content'][0]['text'] = 'A'
        b = line('b'); b['message']['content'][0]['text'] = 'B'
        self.write(OLD, json.dumps(a) + '\n')
        self.start(); self.settle(lambda: self.cursor().exists())
        detected, repaired = [], []
        original_run, original_append = B._ShellCheckpointWorker._run, B.append_event
        def run(worker, candidate):
            original_run(worker, candidate)
            if worker.result.get('changed'):
                detected.append(time.monotonic())
        def append(sid, event):
            result = original_append(sid, event)
            if event.get('text') == 'Z':
                repaired.append(time.monotonic())
            return result
        changed_at = time.monotonic()
        a['message']['content'][0]['text'] = 'Z'
        with patch.object(B._ShellCheckpointWorker, '_run', run), patch.object(B, 'append_event', side_effect=append):
            # in one write, never shorter in between: a file seen empty is started again without the background
            with open(self.proj / (OLD + '.jsonl'), 'r+b', buffering=0) as f:
                f.write((json.dumps(a) + '\n' + json.dumps(b) + '\n').encode())
            self.settle(lambda: 'Z' in self.shown())
        self.assertEqual(sorted(self.shown()), ['A', 'B', 'Z'])
        self.assertEqual(self.usage()['by_model']['claude-opus-5-5']['messages'], 2)
        self.assertTrue(detected and repaired)
        print('rewrite delays', json.dumps({'interval': B.SHELL_VERIFY_INTERVAL,
                                           'poll': B.CLAUDE_FOREGROUND_POLL_INTERVAL,
                                           'detection_seconds': round(detected[0] - changed_at, 4),
                                           'repair_seconds': round(repaired[0] - changed_at, 4)}))

    def test_verification_error_retries_same_frozen_boundary(self):
        self.consumed()
        failed = threading.Event()
        original = B._shell_transcript_save
        attempts = []
        def once(sid, path, pos, st, **kw):
            attempts.append(pos)
            if len(attempts) == 1:
                failed.set()
                raise OSError('verification unavailable')
            return original(sid, path, pos, st, **kw)
        with patch.object(B, '_shell_transcript_save', side_effect=once):
            self.start(); self.write(OLD, assistant('B'))
            self.assertTrue(failed.wait(3))
            self.write(OLD, assistant('C'))
            self.settle(lambda: len(attempts) >= 2 and 'C' in self.shown())
        self.assertEqual(attempts[0], attempts[1])
        self.assertEqual(self.shown(), ['A', 'B', 'C'])

    def test_same_size_rewrite_does_not_wait_for_background_interval(self):
        self.consumed()
        with patch.object(B, 'SHELL_VERIFY_INTERVAL', 10):
            self.start(); self.settle(timeout=.1)
            (self.proj / (OLD + '.jsonl')).write_text(assistant('C'))
            started = time.monotonic()
            self.settle(lambda: 'C' in self.shown())
            self.assertLess(time.monotonic() - started, 2)
            self.assertEqual(self.shown(), ['A', 'C'])
            self.stop()
