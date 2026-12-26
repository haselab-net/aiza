"""Synthetic Codex usage replay across local and root reader retries."""
import contextlib
import json
import sqlite3
import unittest
from unittest.mock import patch

import test_shell_claude_recovery as recovery
from test_shell_claude_watcher import B


class CommitAudit(unittest.TestCase):
    setUp = recovery.RecoveryTest.setUp
    tearDown = recovery.RecoveryTest.tearDown
    usage = recovery.RecoveryTest.usage

    def public(self):
        return self.root / self.sid / B.USAGE_FILENAME

    def seed(self, n=180):
        data = {'ids': [f'old-{i}' for i in range(n)], 'identity_version': 1,
                'by_model': {'claude-opus-5-5': {'messages': n, 'output': n * 1000}}}
        self.public().write_text(json.dumps(data))
        return data

    def read_db(self):
        with contextlib.closing(sqlite3.connect(B._usage_db_path(self.sid))) as db:
            return B._usage_db_read(db)

    def tokens(self, data):
        return data.get('by_model', {}).get('gpt-test', {}).get('input', 0)

    def notice(self, tokens, *, rid=None):
        return {'type': 'aiza_codex_usage', 'usage_run': 'a'*32, 'session_id': 'thread_123456',
                'request_id': rid, 'turn_id': 'turn', 'model': 'gpt-test',
                'token_usage': {'input_tokens': tokens}}

    def attempt(self, st, notice):
        with patch.object(B, '_codex_conv_of', return_value='thread_123456'):
            B._codex_chat_usage_line(self.sid, st, notice)

    def state(self, rid=None):
        st = {'codex_usage_binding': ['a'*32, 'thread_123456']}
        if rid is not None:
            st['codex_usage_request'] = rid
        return st

    def test_correlated_response_for_same_turn_counts_only_new_delta(self):
        self.seed()
        B._shell_usage_protect(self.sid)
        st = self.state()
        self.attempt(st, self.notice(20))
        rid = 'aiza-usage-' + 'b'*32
        st['codex_usage_request'] = rid
        self.attempt(st, self.notice(30, rid=rid))
        self.assertEqual(self.tokens(self.read_db()), 30)

    def tailer_retry(self, *, correlated=False, after_commit=False):
        import threading
        import time

        self.seed()
        B._shell_usage_protect(self.sid)
        path = self.root / self.sid / B.CHAT_OUT
        rid = 'aiza-usage-' + 'b'*32 if correlated else None
        notice = self.notice(20, rid=rid)
        raw = json.dumps(notice) + '\n'
        path.write_text(raw)
        fs = path.stat()
        st = self.state(rid)
        st.update(ino=fs.st_ino, dev=fs.st_dev, off=0, pending={})
        failures = []
        saved = []
        done = threading.Event()
        method = '_usage_db_mirror' if after_commit else '_usage_db_open'
        original = getattr(B, method)
        def fail_once(*args):
            if not failures:
                failures.append(True)
                if after_commit:
                    raise OSError('temporary mirror failure')
                raise sqlite3.OperationalError('temporary SQL failure')
            return original(*args)
        def save(sid):
            saved.append(st['off'])
            if self.tokens(self.usage()) == 20:
                done.set()
        def meta(sid):
            return None if done.is_set() else {'preset': 'codex-chat', 'tmux_location': 'container'}
        thread = threading.Thread(target=B._tail_chat_out, args=(self.sid,), daemon=True)
        with patch.object(B, '_chat_state', return_value=st), patch.object(B, '_chat_dir', return_value=path.parent), \
             patch.object(B, '_chat_state_save', side_effect=save), patch.object(B, 'chat_is', return_value=True), \
             patch.object(B, 'load_meta', side_effect=meta), patch.object(B, '_codex_conv_of', return_value='thread_123456'), \
             patch.object(B, '_is_devbox_codex_chat', return_value=True), patch.object(B, '_request_codex_usage'), \
             patch.object(B, method, side_effect=fail_once):
            thread.start()
            # The relay itself waits .25 s before the retry; the rest is the machine's. That it took
            # one retry is checked by the saved offsets below, not by the clock.
            retried = done.wait(20)
            done.set()
            thread.join(2)
        self.assertTrue(failures)
        self.assertTrue(retried, f'relay did not retry the stored notice; saved offsets={saved}')
        self.assertEqual(saved, [0, len(raw)])

    def test_normal_chat_tailer_keeps_failed_record_until_processed(self):
        self.tailer_retry()

    def test_normal_chat_tailer_recovers_mirror_after_commit(self):
        self.tailer_retry(after_commit=True)

    def test_correlated_chat_tailer_keeps_failed_record_until_processed(self):
        self.tailer_retry(correlated=True)

    def test_correlated_chat_tailer_recovers_mirror_after_commit(self):
        self.tailer_retry(correlated=True, after_commit=True)

    def test_root_chat_tailer_keeps_failed_record_until_processed(self):
        self.root_retry(1, [0])

    def test_root_tailer_reconnects_at_failed_offset(self):
        self.root_retry(2, [0, 0])

    def root_retry(self, count, offsets):
        from contextlib import contextmanager
        from io import BytesIO
        self.seed()
        B._shell_usage_protect(self.sid)
        raw = (json.dumps(self.notice(20)) + '\n').encode()
        st = self.state()
        saved = []
        connections = []
        original = B._usage_db_open
        failures = []

        @contextmanager
        def relay(sid, socket):
            class Stream:
                def sendall(self, start):
                    connections.append(int(start))
                def settimeout(self, timeout):
                    pass
                def makefile(self, mode):
                    return BytesIO(raw[connections[-1]:])
            yield Stream()

        def fail_once(db):
            if len(failures) < count:
                failures.append(True)
                raise sqlite3.OperationalError('temporary SQL failure')
            return original(db)

        def meta(sid):
            return {'preset': 'codex-chat', 'tmux_location': 'root'} if not (saved and saved[-1]) and len(connections) <= 2 else None

        with patch.object(B, '_chat_state', return_value=st), patch.object(B, '_chat_root_sock', side_effect=relay), \
             patch.object(B, '_chat_state_save', side_effect=lambda sid: saved.append(st['off'])), \
             patch.object(B, 'chat_is', return_value=True), patch.object(B, 'chat_root', return_value=True), \
             patch.object(B, 'load_meta', side_effect=meta), patch.object(B, '_codex_conv_of', return_value='thread_123456'), \
             patch.object(B.time, 'sleep'), patch.object(B, '_usage_db_open', side_effect=fail_once):
            try:
                B._tail_chat_root(self.sid)
            except sqlite3.Error:
                pass
        self.assertEqual(connections, offsets)
        self.assertEqual(saved[-1], len(raw))
        self.assertTrue(failures)
        self.assertEqual(self.tokens(self.read_db()), 20,
                         f'relay failed to retry after first connection; offsets={connections}, saved={saved}')




    def test_correlated_failed_root_reply_survives_backend_restart(self):
        from io import BytesIO
        self.seed()
        B._shell_usage_protect(self.sid)
        rid = 'aiza-usage-' + 'b' * 32
        raw = (json.dumps(self.notice(20, rid=rid)) + '\n').encode()
        st = self.state(rid)
        opened = []
        devices = []
        original_state_save = B._chat_state_save
        def saved(sid):
            original_state_save(sid)
            devices.append(B._chat_state_path(sid).read_bytes())
        @contextlib.contextmanager
        def stream(sid, socket):
            class Stream:
                def sendall(self, position):
                    opened.append(int(position))
                def settimeout(self, timeout):
                    pass
                def makefile(self, mode):
                    return BytesIO(raw[opened[-1]:])
            yield Stream()
        def meta(sid):
            if devices:
                return None
            return {'preset': 'codex-chat', 'tmux_location': 'root'}
        with patch.object(B, '_chat_mem', {self.sid: st}), \
             patch.object(B, 'CHAT_STATE_DIR', self.root / 'chat-state'), \
             patch.object(B, '_chat_root_sock', side_effect=stream), \
             patch.object(B, '_chat_state_save', side_effect=saved), \
             patch.object(B, 'chat_is', return_value=True), patch.object(B, 'chat_root', return_value=True), \
             patch.object(B, 'load_meta', side_effect=meta), patch.object(B, '_codex_conv_of', return_value='thread_123456'), \
             patch.object(B.time, 'sleep'):
            with patch.object(B, '_usage_db_open', side_effect=sqlite3.OperationalError('restart during retry')):
                B._tail_chat_root(self.sid)
            self.assertEqual(json.loads(devices[0])['off'], 0)
            B._chat_mem.clear()
            devices.clear()
            B._tail_chat_root(self.sid)
            self.assertEqual(json.loads(devices[0])['off'], len(raw))
        self.assertEqual(opened, [0, 0])
        self.assertEqual(self.tokens(self.usage()), 20)

    def test_retry_is_bound_to_record_and_preserves_new_request(self):
        self.seed()
        B._shell_usage_protect(self.sid)
        original = self.notice(20, rid="old")
        retry = B._usage_retry_record(original, 100)
        for offset, notice in [(101, original), (100, self.notice(21, rid="old")),
                               (100, dict(original, usage_run="b"*32)),
                               (100, dict(original, request_id="unrelated"))]:
            st = dict(self.state("new"), off=offset, codex_usage_retry=retry)
            self.attempt(st, notice)
            self.assertEqual(self.tokens(self.usage()), 0)
            self.assertEqual(st["codex_usage_request"], "new")
        st = dict(self.state("new"), off=100, codex_usage_retry=retry)
        self.attempt(st, original)
        self.assertNotIn("codex_usage_retry", st)
        self.assertEqual(st["codex_usage_request"], "new")
        self.assertEqual(self.tokens(self.usage()), 20)
        self.attempt(st, self.notice(30, rid="new"))
        self.assertEqual(self.tokens(self.usage()), 30)


if __name__ == '__main__':
    unittest.main(verbosity=2)
