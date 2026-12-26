"""Only synthetic state and ephemeral keys; no real config, sessions or sockets."""
import ast
import base64
import concurrent.futures
import copy
import json
import os
import socket
import struct
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
import aiza_gate_receipt as R
from aiza_gate_receipt_store import Store
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization


class Receipts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.key = Ed25519PrivateKey.generate()
        self.c = {'peers': {str(os.getuid()): 'synthetic-series'}, 'key_generation': 'test-1',
                  'public_keys': {'test-1': base64.b64encode(self.key.public_key().public_bytes(
                      serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()}}
        (self.root / 'signing.key').write_bytes(self.key.private_bytes(
            serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption()))
        (self.root / 'signing.key').chmod(0o600)
        self.store = Store(self.root, self.c)
        self.store.initialize()

    def event(self, n=1, op='out-card'):
        return {**(dict(phase='start', approval='b' * 64, attempt='1', trial_id='c' * 32, ending='', policy='retryable', retry_left='0') if op == 'out-check' else R.report_fields()), 'event_id': f'{n:032x}', 'session': 'synthetic', 'operation_id': 'o000000000001',
                'operation': op, 'hash': 'a' * 64, 'result': 'accepted'}

    def test_initialization_preserves_residual_state(self):
        for entry in ('head.json', 'head.tmp', 'records.sqlite', 'records.sqlite-journal', 'unexpected'):
            with self.subTest(entry=entry), tempfile.TemporaryDirectory() as d:
                path = Path(d)
                (path / entry).write_bytes(b'preserve')
                with self.assertRaises(FileExistsError):
                    Store(path, self.c).initialize()
                self.assertEqual((path / entry).read_bytes(), b'preserve')
                self.assertEqual(set(os.listdir(path)), {entry, 'lock'})

    def test_initialization_key_and_lock(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            (path / 'signing.key').write_bytes(bytes(32))
            (path / 'signing.key').chmod(0o600)
            store = Store(path, self.c)
            with self.assertRaisesRegex(ValueError, 'wrong key'):
                store.initialize()
            (path / 'lock').chmod(0o644)
            with self.assertRaisesRegex(ValueError, 'unsafe lock'):
                store.initialize()
            self.assertFalse((path / 'records.sqlite').exists())

    def test_offline_only(self):
        import runpy
        cli = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'bin/aiza-gate-receiptd'))
        load = cli['offline_config']
        admin = dict(self.c, administrative_only=True, service_uid=os.getuid())
        for bad in ({'enabled': True}, {}, {'enabled': 0}, PermissionError()):
            with patch.dict(load.__globals__, checked_json=unittest.mock.Mock(side_effect=[bad, admin])):
                with self.assertRaises((ValueError, PermissionError)):
                    load()
        for bad in (dict(admin, enabled=False), dict(admin, administrative_only=1), dict(admin, service_uid=-1)):
            with patch.dict(load.__globals__, checked_json=unittest.mock.Mock(side_effect=[FileNotFoundError(), bad])):
                with self.assertRaises(ValueError):
                    load()
        with patch.dict(load.__globals__, checked_json=unittest.mock.Mock(side_effect=[{'enabled': False}, admin])):
            self.assertEqual(load(), admin)
        with self.store.lock(create=False), self.store.db(readonly=True) as db:
            self.store.check_key()
            self.assertEqual(self.store.check(db)['seq'], 0)
            with self.assertRaises(__import__('sqlite3').OperationalError):
                db.execute('DELETE FROM records')

    def test_roundtrip_restart_and_replay(self):
        receipt = self.store.append(os.getuid(), self.event(op='out-check'))
        R.verify(receipt, self.c['public_keys'])
        restarted = Store(self.root, self.c)
        with restarted.lock(), restarted.db() as db:
            self.assertEqual(restarted.check(db)['seq'], 1)
        with self.assertRaises(ValueError):
            restarted.append(os.getuid(), self.event(2, 'out-check'))

    def test_unregistered_peer_and_body(self):
        with self.assertRaises(ValueError):
            self.store.append(os.getuid() + 12345, self.event())
        with self.assertRaises(ValueError):
            self.store.append(os.getuid(), dict(self.event(), body='synthetic private text'))

    def test_missing_tail_and_unknown_key(self):
        self.store.append(os.getuid(), self.event())
        with self.store.db() as db:
            db.execute('DELETE FROM records')
        with self.assertRaises(ValueError):
            self.store.append(os.getuid(), self.event(2))
        receipt = {'record': {}, 'signature': ''}
        with self.assertRaises(ValueError):
            R.verify(receipt, {})

    def test_missing_head_never_initializes(self):
        (self.root / 'head.json').unlink()
        with self.assertRaises(FileNotFoundError):
            self.store.append(os.getuid(), self.event())

    def test_head_write_failure_is_not_success(self):
        with patch.object(self.store, 'head', side_effect=OSError('synthetic disk failure')):
            with self.assertRaises(OSError):
                self.store.append(os.getuid(), self.event())
        with self.assertRaises(ValueError):
            self.store.append(os.getuid(), self.event(2))

    def test_parallel_and_duplicate_event(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            receipts = list(executor.map(lambda n: self.store.append(os.getuid(), self.event(n)), range(1, 9)))
        self.assertEqual(sorted(r['record']['seq'] for r in receipts), list(range(1, 9)))
        with self.assertRaises(Exception):
            self.store.append(os.getuid(), self.event())

    def test_symlink_key(self):
        p = self.root / 'signing.key'
        p.rename(self.root / 'other.key')
        p.symlink_to('other.key')
        with self.assertRaises(OSError):
            self.store.append(os.getuid(), self.event())

    def test_default_disabled(self):
        with patch.object(R, 'CONFIG', self.root / 'absent'):
            self.assertIsNone(R.record_result('synthetic', {}, {'ok': True}))

    def test_key_generation_and_changed_record(self):
        receipt = self.store.append(os.getuid(), self.event())
        with self.assertRaises(KeyError):
            R.verify(receipt, {})
        changed = copy.deepcopy(receipt)
        changed['record']['event']['operation_id'] = 'o000000000002'
        from cryptography.exceptions import InvalidSignature
        with self.assertRaises(InvalidSignature):
            R.verify(changed, self.c['public_keys'])
        self.c['key_generation'] = 'test-2'
        key = Ed25519PrivateKey.generate()
        self.c['public_keys']['test-2'] = base64.b64encode(key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
        (self.root / 'signing.key').write_bytes(key.private_bytes(
            serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption()))
        self.store.append(os.getuid(), self.event(2))
        with self.store.db() as db:
            self.assertEqual(self.store.check(db)['seq'], 2)

    def test_socket_peer_and_receipt_binding(self):
        path = str(self.root / 'synthetic.sock')
        c = dict(self.c, socket=path, service_uid=os.getuid())
        event = self.event()
        errors = []
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(path)
            listener.listen(1)
            def serve():
                try:
                    conn, _ = listener.accept()
                    with conn:
                        conn.settimeout(3)
                        _, uid, _ = struct.unpack('3i', conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                        received = R.receive_line(conn)
                        receipt = self.store.append(uid, received)
                        conn.sendall(R.packed({'ok': True, 'receipt': receipt}) + b'\n')
                except Exception as exc:
                    errors.append(exc)
            thread = threading.Thread(target=serve)
            thread.start()
            receipt = R.submit(c, event)
            thread.join(5)
            self.assertFalse(thread.is_alive())
            self.assertEqual(errors, [])
            self.assertEqual(receipt['record']['peer_uid'], os.getuid())

    def test_client_rejects_wrong_server_uid(self):
        path = str(self.root / 'synthetic.sock')
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(path)
            listener.listen(1)
            with self.assertRaisesRegex(ValueError, 'unexpected receipt service'):
                R.submit(dict(self.c, socket=path, service_uid=os.getuid() + 12345), self.event())

    def backend(self):
        # Execute the production gate functions, with synthetic dependencies only.
        path = Path(__file__).resolve().parents[1] / 'bin/aiza-backend'
        names = {'gate_request', '_gate_request_unsigned', '_gate_receipt_transition', '_gate_receipt_start_pending', '_gate_after'}
        nodes = [n for n in ast.parse(path.read_text()).body if isinstance(n, ast.FunctionDef) and n.name in names]
        state = {'outs': {'o000000000001': {'hash': 'a' * 64, 'answer': 'allow', 'kind': 'slack', 'ask': 'synthetic-ask', 'answer_ts': 1}}}
        fence_dir = self.root / 'synthetic-gate-fences'
        fence_dir.mkdir(exist_ok=True)
        env = {'os': os, '_gate_path': lambda session: fence_dir / (session + '.json'), '_out_reply': lambda *a: ({}, ''), 'time': __import__('time'),
               '_gate_lock': threading.Lock(), '_gate_load': lambda s: copy.deepcopy(state),
               '_gate_save': lambda s, v: state.update(copy.deepcopy(v)), 'log': lambda s: None,
               'hashlib': __import__('hashlib'), 'json': json, 'secrets': __import__('secrets'),
               'OUT_NO_REUSE': ('mail', 'trash', 'slack-reaction'), 'OUT_REUSE_MAX': 3, 'OUT_NOTE_MAX': 300,
               'OUT_KINDS': {'slack': 'synthetic slack'}, 'OUT_OWN': (), 'append_event': lambda *a: None,
               'gate_research': lambda *a, **kw: None, '_odd': lambda s: s,
               'ask_close': lambda *a: None, 'load_meta': lambda s: {},
               '_out_load': lambda *a: {}, '_out_card_post': lambda *a: {'ok': True, 'card': 'synthetic-card'}}

        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), env)
        return env['gate_request'], state

    def test_gate_failure_consumes_without_permission(self):
        gate, state = self.backend()
        request = {'op': 'out-check', 'id': 'o000000000001', 'hash': 'a' * 64}
        with patch.object(R, 'config', return_value=self.c), patch.object(R, 'submit', side_effect=OSError('synthetic unavailable')):
            result = gate('synthetic', request)
        self.assertFalse(result['ok'])
        self.assertTrue(result['receipt_error'])
        self.assertTrue(state['outs'][request['id']]['used'])
        with patch.object(R, 'record_result', return_value=None):
            self.assertFalse(gate('synthetic', request)['ok'])

    def test_gate_success_only_after_receipt(self):
        gate, state = self.backend()
        request = {'op': 'out-check', 'id': 'o000000000001', 'hash': 'a' * 64}
        def receive(c, event):
            self.assertTrue(state['outs'][request['id']]['used'])
            return self.store.append(os.getuid(), event)
        with patch.object(R, 'config', return_value=self.c), patch.object(R, 'submit', side_effect=receive):
            self.assertTrue(gate('synthetic', request)['ok'])

    def test_retry_right_enabled_and_disabled(self):
        for enabled in (False, True):
            gate, state = self.backend()
            req = {'op': 'out-check', 'id': 'o000000000001', 'hash': 'a' * 64}
            with patch.object(R, 'config', return_value=self.c if enabled else None), patch.object(
                    R, 'submit', side_effect=lambda c, e: self.store.append(os.getuid(), e)):
                for attempt in range(1, 5):
                    self.assertTrue(gate('synthetic', req)['ok'], (enabled, attempt))
                    self.assertFalse(gate('synthetic', req)['ok'])
                    done = gate('synthetic', dict(req, op='out-done', ok=False, before_send=True))
                    self.assertTrue(done['ok'], done)
                    if attempt < 4:
                        self.assertEqual(done['reuse_left'], 3 - attempt)
                    else:
                        self.assertNotIn('reuse_left', done)
                self.assertFalse(gate('synthetic', req)['ok'])

    def test_nonretryable_outcomes(self):
        cases = [('mail', False, True), ('trash', False, True), ('slack-reaction', False, True),
                 ('slack', True, True), ('slack', False, False)]
        for n, (kind, ok, before) in enumerate(cases):
            gate, state = self.backend()
            req = {'op': 'out-check', 'id': 'o000000000001', 'hash': 'a' * 64}
            state['outs'][req['id']]['kind'] = kind
            with patch.object(R, 'config', return_value=self.c), patch.object(
                    R, 'submit', side_effect=lambda c, e: self.store.append(os.getuid(), e)):
                self.assertTrue(gate('synthetic' + str(n), req)['ok'])
                done = gate('synthetic' + str(n), dict(req, op='out-done', ok=ok, before_send=before))
                self.assertNotIn('reuse_left', done)
                self.assertFalse(gate('synthetic' + str(n), req)['ok'])

    def test_end_ack_loss_recovers_without_losing_retry(self):
        gate, state = self.backend()
        req = {'op': 'out-check', 'id': 'o000000000001', 'hash': 'a' * 64}
        def send(c, e):
            return self.store.append(os.getuid(), e)
        with patch.object(R, 'config', return_value=self.c), patch.object(R, 'submit', side_effect=send):
            self.assertTrue(gate('synthetic', req)['ok'])
            def lost(c, e):
                send(c, e)
                raise TimeoutError('synthetic lost ack')
            with patch.object(R, 'submit', side_effect=lost):
                self.assertFalse(gate('synthetic', dict(req, op='out-done', ok=False, before_send=True))['ok'])
            rec = state['outs'][req['id']]
            self.assertTrue(rec['used'])
            self.assertNotIn('tries', rec)
            self.assertFalse(gate('synthetic', req)['ok'])
            saved = copy.deepcopy(state)
            gate, state = self.backend()
            state.update(saved)
            done = gate('synthetic', dict(req, op='out-done', ok=False, before_send=True))
            self.assertEqual(done['reuse_left'], 2)
            self.assertTrue(gate('synthetic', req)['ok'])

    def test_start_unconfirmed_timeout_crash_and_wrong_target_block_end(self):
        for index, failure in enumerate(('timeout', 'crash', 'wrong-target')):
            with self.subTest(failure=failure):
                gate, state = self.backend()
                req = {'op': 'out-check', 'id': 'o000000000001', 'hash': 'a' * 64}
                session = 'synthetic-start-' + str(index)
                def uncertain(c, event):
                    self.assertFalse(state['outs'][req['id']]['_receipt_trial']['start_confirmed'])
                    receipt = self.store.append(os.getuid(), event)
                    if failure == 'crash':
                        raise SystemExit('synthetic process death before START acknowledgement')
                    if failure == 'timeout':
                        raise TimeoutError('synthetic lost START acknowledgement')
                    changed = copy.deepcopy(receipt)
                    changed['record']['event']['trial_id'] = 'f' * 32
                    return changed
                with patch.object(R, 'config', return_value=self.c), patch.object(R, 'submit', side_effect=uncertain):
                    if failure == 'crash':
                        with self.assertRaises(SystemExit):
                            gate(session, req)
                    else:
                        self.assertFalse(gate(session, req)['ok'])
                saved = copy.deepcopy(state)
                gate, state = self.backend()
                state.update(saved)
                with patch.object(R, 'config', return_value=self.c), patch.object(
                        R, 'submit', side_effect=lambda c, e: self.store.append(os.getuid(), e)):
                    self.assertFalse(gate(session, dict(req, op='out-done', ok=False, before_send=True))['ok'])
                    self.assertFalse(gate(session, req)['ok'])
                rec = state['outs'][req['id']]
                self.assertTrue(rec['used'])
                self.assertFalse(rec['_receipt_trial']['start_confirmed'])
                self.assertNotIn('tries', rec)
                with patch.object(R, 'config', return_value=None):
                    self.assertFalse(gate(session, dict(req, op='out-done', ok=False, before_send=True))['ok'])

    def test_start_confirmation_save_failure_keeps_fence_across_restart(self):
        for index, wrote_before_failure in enumerate((False, True)):
            with self.subTest(wrote_before_failure=wrote_before_failure):
                gate, state = self.backend()
                req = {'op': 'out-check', 'id': 'o000000000001', 'hash': 'a' * 64}
                session = 'synthetic-save-' + str(index)
                save = gate.__globals__['_gate_save']
                count = 0
                def fail_confirmation(s, v):
                    nonlocal count
                    count += 1
                    if count == 2:
                        if wrote_before_failure:
                            save(s, v)  # rename succeeded, fsync failed: disk may contain True
                        raise OSError('synthetic confirmation storage failure')
                    save(s, v)
                gate.__globals__['_gate_save'] = fail_confirmation
                with patch.object(R, 'config', return_value=self.c), patch.object(
                        R, 'submit', side_effect=lambda c, e: self.store.append(os.getuid(), e)):
                    result = gate(session, req)
                    self.assertFalse(result['ok'])
                    self.assertTrue(result['receipt_error'])
                saved = copy.deepcopy(state)
                gate, state = self.backend()
                state.update(saved)
                with patch.object(R, 'config', return_value=self.c), patch.object(
                        R, 'submit', side_effect=lambda c, e: self.store.append(os.getuid(), e)):
                    self.assertFalse(gate(session, dict(req, op='out-done', ok=False, before_send=True))['ok'])
                    self.assertFalse(gate(session, req)['ok'])
                self.assertTrue(state['outs'][req['id']]['used'])
                self.assertNotIn('tries', state['outs'][req['id']])

    def test_start_confirmation_is_saved_before_permission(self):
        gate, state = self.backend()
        req = {'op': 'out-check', 'id': 'o000000000001', 'hash': 'a' * 64}
        saves = []
        save = gate.__globals__['_gate_save']
        def track(s, v):
            saves.append(v['outs'][req['id']]['_receipt_trial']['start_confirmed'])
            save(s, v)
        gate.__globals__['_gate_save'] = track
        def confirmed(c, event):
            self.assertEqual(saves, [False])
            return self.store.append(os.getuid(), event)
        with patch.object(R, 'config', return_value=self.c), patch.object(R, 'submit', side_effect=confirmed):
            self.assertTrue(gate('synthetic', req)['ok'])
        self.assertEqual(saves, [False, True])
        rec = state['outs'][req['id']]
        self.assertTrue(rec['_receipt_trial']['start_confirmed'])
        self.assertFalse(gate.__globals__['_gate_receipt_start_pending']('synthetic', req['id'], rec['_receipt_trial'], 'check'))

    def test_trial_gaps_binding_and_fallback_generation(self):
        start = self.event(op='out-check')
        start['policy'] = 'single'
        self.store.append(os.getuid(), start)
        with self.assertRaises(ValueError):
            self.store.append(os.getuid(), dict(start, event_id='2' * 32, attempt='2'))
        end = dict(start, event_id='3' * 32, phase='end', operation='out-done', ending='fallback')
        for field, value in [('hash', 'd' * 64), ('approval', 'd' * 64), ('trial_id', 'd' * 32)]:
            with self.assertRaises(ValueError):
                self.store.append(os.getuid(), dict(end, **{field: value}))
        self.store.append(os.getuid(), end)
        new_start = dict(start, event_id='4' * 32, approval='e' * 64, trial_id='e' * 32, policy='retryable')
        self.store.append(os.getuid(), new_start)
        with self.assertRaises(ValueError):
            self.store.append(os.getuid(), dict(new_start, event_id='5' * 32, approval='f' * 64))

    def test_backend_fallback_requires_new_approval(self):
        gate, state = self.backend()
        req = {'op': 'out-check', 'id': 'o000000000001', 'hash': 'a' * 64}
        rec = state['outs'][req['id']]
        rec.update(kind='form', via_plan='o000000000002', used=1)
        with patch.object(R, 'config', return_value=self.c), patch.object(
                R, 'submit', side_effect=lambda c, e: self.store.append(os.getuid(), e)):
            gate.__globals__['_gate_receipt_transition']('synthetic', copy.deepcopy(state), req['id'], 'start')
            old_approval = state['outs'][req['id']]['_receipt_trial']['approval']
            done = gate('synthetic', dict(req, op='out-done', ok=False, before_send=True, fallback=True))
            self.assertTrue(done.get('fallback'), done)
            self.assertFalse(gate('synthetic', req)['ok'])
            rec = state['outs'][req['id']]
            rec.update(answer='allow', answer_ts=2)
            self.assertTrue(gate('synthetic', req)['ok'])
            self.assertNotEqual(state['outs'][req['id']]['_receipt_trial']['approval'], old_approval)
            self.assertEqual(state['outs'][req['id']]['_receipt_trial']['attempt'], '1')

    def test_concurrent_same_trial(self):
        def start(n):
            try:
                self.store.append(os.getuid(), self.event(n, 'out-check'))
                return True
            except ValueError:
                return False
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(start, (1, 2))), [False, True])

    def test_lock_deadline_and_late_commit_consumption(self):
        with self.store.lock():
            begun = time.monotonic()
            with self.assertRaises(TimeoutError):
                self.store.append(os.getuid(), self.event(), deadline=begun + 0.05)
            self.assertLess(time.monotonic() - begun, 0.3)
        head = self.store.head
        def slow_head(value):
            head(value)
            time.sleep(0.08)
        with patch.object(self.store, 'head', side_effect=slow_head):
            with self.assertRaises(TimeoutError):
                self.store.append(os.getuid(), self.event(op='out-check'), deadline=time.monotonic() + 0.05)
        with self.assertRaises(ValueError):
            self.store.append(os.getuid(), self.event(2, 'out-check'))
        with self.store.db() as db:
            self.assertEqual(self.store.check(db)['seq'], 1)

    def test_absolute_receive_deadline(self):
        a, b = socket.socketpair()
        with a, b:
            stop = threading.Event()
            def trickle():
                while not stop.wait(0.015):
                    try:
                        b.sendall(b' ')
                    except OSError:
                        return
            t = threading.Thread(target=trickle)
            t.start()
            begun = time.monotonic()
            try:
                with self.assertRaises((TimeoutError, socket.timeout)):
                    R.receive_line(a, begun + 0.08)
                self.assertLess(time.monotonic() - begun, 0.25)
            finally:
                stop.set(); t.join()

    def test_peer_slots_and_fair_progress(self):
        from aiza_gate_receipt_server import Connections
        c = copy.deepcopy(self.c)
        c['peers']['123456'] = 'synthetic-other'
        pool = Connections(Store(self.root, c), c, total_seconds=0.4)
        slow, slow_peer = socket.socketpair()
        duplicate, duplicate_peer = socket.socketpair()
        fast, fast_peer = socket.socketpair()
        try:
            self.assertTrue(pool.admit(slow, os.getuid(), time.monotonic()))
            self.assertFalse(pool.admit(duplicate, os.getuid(), time.monotonic()))
            self.assertTrue(pool.admit(fast, 123456, time.monotonic()))
            fast_peer.sendall(R.packed(self.event()) + b'\n')
            answer = R.receive_line(fast_peer, time.monotonic() + 0.3)
            self.assertTrue(answer['ok'])
            self.assertIn(os.getuid(), pool.active)  # other UID completed while slow peer still occupies its one slot
            with pool.lock:
                workers = list(pool.threads)
            for worker in workers:
                worker.join(0.6)
            self.assertFalse(pool.active)
        finally:
            slow_peer.close(); duplicate_peer.close(); fast_peer.close()



if __name__ == '__main__':
    unittest.main()
