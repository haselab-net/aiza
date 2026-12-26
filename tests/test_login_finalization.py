import io
import json
from pathlib import Path
import queue
import tempfile
import unittest
from unittest.mock import patch

from test_shared_search import B
import test_root_login as root_cases
from test_relay_login import R


class IndependentSafety(unittest.TestCase):
    def test_old_shared_login_history_is_not_opened_by_search(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            login = root / 'aabb00000001'
            ordinary = root / 'aabb00000002'
            for directory, preset in ((login, 'codex-login'), (ordinary, 'shell')):
                directory.mkdir()
                (directory / 'meta.json').write_text(json.dumps({
                    'id': directory.name, 'preset': preset, 'tmux_location': 'container',
                    'label': 'fixture', 'shared_with': ['fixture-viewer'],
                }))
                (directory / 'events.jsonl').write_text(json.dumps({
                    'type': 'agent_output', 'text': 'synthetic-search-marker', 'seq': 1,
                }) + '\n')
            old_open = B.sb_open
            opened_logs = []
            def record(path, *args, **kwargs):
                if Path(path).name == 'events.jsonl':
                    opened_logs.append(Path(path).parent.name)
                return old_open(path, *args, **kwargs)
            with patch.object(B, 'iter_session_dirs', return_value=[login, ordinary]), \
                 patch.object(B, 'sb_open', side_effect=record), patch.object(B, 'research_view'):
                for viewer in (None, 'fixture-viewer'):
                    hits = B.search_events('synthetic-search-marker', viewer)['hits']
                    self.assertEqual({hit['session_id'] for hit in hits}, {ordinary.name})
            self.assertEqual(opened_logs, [ordinary.name, ordinary.name])

    def test_live_login_output_goes_to_owner_view_without_disk_write(self):
        sid = 'aabb00000003'
        q = queue.Queue()
        meta = {'preset': 'codex-login', 'pty_login': True}
        event = {'type': 'agent_output', 'text': 'synthetic-output-marker'}
        with patch.object(B, 'load_meta', return_value=meta), \
             patch.dict(B._subscribers, {sid: [q]}), patch.object(B, '_append_line') as disk:
            B.append_event(sid, event)
            delivered = q.get_nowait()
            self.assertEqual(B.event_for_viewer(sid, delivered, None)['text'], event['text'])
            self.assertNotIn(event['text'], repr(B.event_for_viewer(sid, delivered, 'fixture-viewer')))
            disk.assert_not_called()

    def test_root_input_ack_requires_boolean_true(self):
        class FakeSock:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def settimeout(self, timeout): pass
            def sendall(self, data): pass
            def makefile(self, mode): return io.BytesIO(b'{"ok": 1}\n')
        with patch.dict(B._root_login_bindings, {'fixture': {'launch': 'fake'}}), \
             patch.object(B, '_chat_root_sock', return_value=FakeSock()):
            with self.assertRaises(RuntimeError):
                B._root_login_send('fixture', {'type': 'login_line', 'text': 'synthetic'})

    def test_terminal_frame_is_available_before_relay_signals_eof(self):
        ordering = []
        login = R.Login(lambda: True, lambda notice: ordering.append((notice['type'], login.ended.is_set())))
        login.finish(0)
        self.assertEqual(ordering, [('login_end', False)])
        self.assertTrue(login.ended.is_set())


class IndependentRoot(unittest.TestCase):
    setUp = root_cases.RootLoginTest.setUp
    tearDown = root_cases.RootLoginTest.tearDown
    sock = root_cases.RootLoginTest.sock

    def test_successful_end_drops_per_launch_window_binding(self):
        sid = root_cases.SID
        self.out = [{'type': 'login_end', 'ok': True}]
        B.root_login_run(sid, 'claude')
        self.assertTrue(self.meta['stopped'])
        self.assertIn(sid, self.deleted)
        self.assertNotIn(sid, B._root_login_bindings)

    def test_unconfirmed_stop_retains_recovery_state(self):
        sid = root_cases.SID
        self.fail_in = 1
        with self.assertRaises((B.ChatNotSent, RuntimeError)):
            B.root_login_stop(sid)
        self.assertFalse(self.meta.get('stopped'))
        self.assertIn(sid, B._root_login_cancelled)
