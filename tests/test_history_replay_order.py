"""Synthetic old logs and a paused atomic replacement. No real conversations."""
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

from test_shared_search import B


def rows(numbers):
    return b''.join(json.dumps(dict(seq=n, position=i)).encode()+b'\n'
                    for i, n in enumerate(numbers))


class Replay(unittest.TestCase):
    def test_gaps_out_of_order_duplicates_and_overflow(self):
        f = io.BytesIO(rows([8, 5, 2, 2, 1, None, '7', True, 1.1, -1, 2**53, 4, 6, 7]))
        seen = []
        last = B._replay_history(f, 0, lambda: True,
                                 lambda e: not seen.append((e['seq'], e['position'])), capacity=2)
        self.assertEqual([n for n, _ in seen], [1, 2, 4, 5, 6, 7, 8])
        self.assertIn((2, 2), seen)
        self.assertEqual(last, 8)
        self.assertEqual(B._replay_history(f, 8, lambda: True, self.fail), 8)

    def test_position_is_for_same_fd_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'events.jsonl'
            p.write_bytes(rows([3, 1]))
            other = p.with_suffix('.new')
            other.write_bytes(rows([7]))
            seen = []
            with p.open('rb') as f:
                def auth():
                    if other.exists():
                        os.replace(other, p)
                    return True
                self.assertEqual(B._replay_history(f, 0, auth, lambda e: not seen.append(e['seq'])), 3)
            self.assertEqual(seen, [1, 3])

    def test_cut_or_modified_indexed_data_stops_replay(self):
        for edit in (lambda f: f.truncate(0), lambda f: f.write(b'X')):
            f = io.BytesIO(rows([3]))
            def auth():
                if f.tell():
                    f.seek(0)
                    edit(f)
                return True
            self.assertIsNone(B._replay_history(f, 0, auth, self.fail))

    def test_revocation_scanning_and_before_projection(self):
        for data, calls in [(b'bad\n'*256+rows([1]), [True, False]),
                            (rows([3]), [True, False]), (rows([3]), [True, True, False])]:
            self.assertIsNone(B._replay_history(io.BytesIO(data), 0, iter(calls).__next__, self.fail))

    def test_append_does_not_extend_snapshot(self):
        f = io.BytesIO(rows([1]))
        def send(e):
            f.write(rows([2]))
            return True
        self.assertEqual(B._replay_history(f, 0, lambda: True, send), 1)

    def test_replace_serializes_with_append_and_releases_on_error(self):
        sid = 'a'*16
        class Interrupted(Exception):
            pass
        for migration in (False, True):
            with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(2) as pool:
                d = Path(tmp) / sid
                d.mkdir()
                p = d / 'events.jsonl'
                p.write_bytes(rows([1]))
                entered, resume, writing = threading.Event(), threading.Event(), threading.Event()
                replace = B.sb_replace
                def pause(src, dst):
                    entered.set()
                    self.assertTrue(resume.wait(3))
                    replace(src, dst)
                    raise Interrupted()
                def writer():
                    writing.set()
                    B.append_event(sid, {'type':'test'})
                def edit():
                    if migration:
                        B.migrate_talkto_sent_ids()
                    else:
                        B._redact_session_files(sid, {}, None, None)
                def change(data, *args):
                    return data.replace(b'position', b'edited'), 1
                def redact(path, *args):
                    return B._redact_rewrite(path, change), None
                with patch.multiple(B, _next_seq={sid:2}, _host_ids=set(),
                                    TALKTO_SENT_IDS_DONE=d/'marker', session_dir=lambda s:d,
                                    iter_session_dirs=lambda:[d], _label_of=lambda s:'synthetic',
                                    talkto_sent_to_ids=change, _redact_jsonl_file=redact,
                                    is_pty_login=lambda s:False, sb_replace=pause,
                                    limit_note_event=lambda *a:None):
                    a = pool.submit(edit)
                    self.assertTrue(entered.wait(2))
                    b = pool.submit(writer)
                    self.assertTrue(writing.wait(2))
                    try:
                        self.assertFalse(b.done())
                        self.assertTrue(B._event_publish_lock(sid).locked())
                    finally:
                        resume.set()
                    with self.assertRaises(Interrupted):
                        a.result(3)
                    b.result(3)
                self.assertEqual([json.loads(x)['seq'] for x in p.read_bytes().splitlines()], [1, 2])
                self.assertIn(b'edited', p.read_bytes())
