"""Synthetic only: extract handlers without importing host configuration."""
import ast
import io
import json
from pathlib import Path
import sys
import threading
import types
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'lib'))
import aiza_doctor as D


def extract(file, names, env):
    tree = ast.parse((ROOT / file).read_text())
    nodes = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), file, 'exec'), env)
    return env


class DoctorTest(unittest.TestCase):
    def test_collect_no_start_no_secrets_and_cache(self):
        ip = Mock(return_value='192.0.2.1 secret')
        r = D.collect(ip, {'secret': 'hidden'}, ['private-host'], {'private-host': (99, True)}, 100, 10)
        ip.assert_called_once_with(start=False)
        self.assertEqual(r['states']['ssh'], 'ok')
        self.assertNotIn('secret', json.dumps(r))
        self.assertNotIn('private', json.dumps(r))
        self.assertEqual(r['states']['mailbox'], 'unknown')
        r = D.collect(Mock(side_effect=RuntimeError('credential')), None, [], {}, 100, 10)
        self.assertEqual(r['states']['devbox'], 'unknown')
        self.assertEqual(r['states']['ssh'], 'unconfigured')
        self.assertEqual(r['states']['mailbox'], 'unconfigured')
        for cache, state in [({'x': (99, False)}, 'failure'), ({'x': (1, False)}, 'unknown'), ({}, 'unknown'), ({'x': (101, True)}, 'unknown')]:
            self.assertEqual(D.collect(ip, None, ['x'], cache, 100, 10)['states']['ssh'], state)

    def test_schema_rejects_raw_fields_and_oversize(self):
        for r in [{'version': True, 'states': D.unknown()['states']}, {**D.unknown(), 'error': 'secret'}, {'version': 1, 'states': {'backend': 'ok'}}, {'version': 1, 'states': dict.fromkeys(D.KEYS, '<script>')}]:
            with self.assertRaises(ValueError):
                D.validate(r)
        response = io.BytesIO(b'x' * 4097); response.status = 200
        with self.assertRaises(ValueError): D.read_response(response)
        self.assertIn('不明', D.render(D.unknown()))

    def gateway_env(self):
        env = {'doctor_unknown': D.unknown, 'doctor_request_report': D.request_report,
               'doctor_render': D.render, '_pool_lock': threading.Lock(), '_pool': {},
               'time': types.SimpleNamespace(monotonic=lambda: 100), 'POOL_MAX_IDLE_SECONDS': 300,
               'backend_socket_path_for': Mock(return_value='trusted-map'), '_is_role_admin': Mock(return_value=True)}
        return extract('bin/aiza-gateway', {'doctor_existing_connection', '_route_doctor'}, env)

    def test_gateway_auth_before_lookup_and_targets_rejected(self):
        env = self.gateway_env()
        h = types.SimpleNamespace(_current_username=Mock(return_value=None), _send_json=Mock(), _send_html=Mock())
        env['_route_doctor'](h, urlparse('/agents/doctor.json'))
        self.assertEqual(h._send_json.call_args.args[0], 401)
        env['_is_role_admin'].assert_not_called()
        env['backend_socket_path_for'].assert_not_called()
        h._current_username.return_value = 'synthetic-admin'
        env['_is_role_admin'].return_value = False
        env['_route_doctor'](h, urlparse('/agents/doctor.json'))
        self.assertEqual(h._send_json.call_args.args[0], 403)
        env['backend_socket_path_for'].assert_not_called()
        env['_is_role_admin'].return_value = True
        env['_route_doctor'](h, urlparse('/agents/doctor?user=other'))
        self.assertEqual(h._send_json.call_args.args[0], 400)
        env['backend_socket_path_for'].assert_not_called()
        env['_route_doctor'](h, urlparse('/agents/doctor.json'))
        self.assertEqual(h._send_json.call_args.args[2]['Cache-Control'], 'no-store')

    def test_gateway_pool_only_and_validated_response(self):
        env = self.gateway_env()
        self.assertEqual(env['doctor_existing_connection']('synthetic')['states']['backend'], 'unknown')
        c = Mock(); response = io.BytesIO(json.dumps({**D.unknown(), 'secret': 'hidden'}).encode()); response.status = 200
        c.getresponse.return_value = response
        env['_pool']['trusted-map'] = [(99, c)]
        r = env['doctor_existing_connection']('synthetic')
        self.assertEqual(c.auto_open, 0)
        c.connect.assert_not_called()
        c.close.assert_called_once()
        self.assertNotIn('hidden', json.dumps(r))
        self.assertEqual(r['states']['gateway'], 'ok')
        self.assertEqual(r['states']['backend'], 'unknown')
        for idle, sock in [(1, None), (-900, Mock())]:
            c = Mock(sock=sock); env['_pool']['trusted-map'] = [(idle, c)]
            env['doctor_existing_connection']('synthetic')
            c.request.assert_not_called()

    def test_backend_rejects_shares_and_restricted_transports(self):
        env = {'_set_request_unlock_key': Mock(), 'urlparse': urlparse,
               'parse_qs': __import__('urllib.parse', fromlist=['parse_qs']).parse_qs,
               '_shared_get_path_allowed': lambda p: False, '_REQ': types.SimpleNamespace(read_via='open'),
               '_ssh_reachable_cache_lock': threading.Lock(), '_ssh_reachable_cache': {},
               'container_ip': Mock(return_value='192.0.2.1'), 'MAILBOX': None, 'SSH_MACHINES': {},
               'time': types.SimpleNamespace(time=lambda: 100), 'SSH_REACHABLE_CACHE_TTL': 10}
        extract('bin/aiza-backend', {'do_GET'}, env)
        h = types.SimpleNamespace(path='/connection-doctor', headers={}, _on_behalf_of=lambda: 'other', _json=Mock(), _json_no_store=Mock())
        env['do_GET'](h); self.assertEqual(h._json.call_args.args[0], 403)
        env['container_ip'].assert_not_called()
        h._on_behalf_of = lambda: None
        h.headers = {'X-Aiza-Via': 'box'}
        env['do_GET'](h); self.assertEqual(h._json_no_store.call_args.args[0], 403)
        env['container_ip'].assert_not_called()
        h.headers = {}
        env['do_GET'](h); self.assertEqual(h._json_no_store.call_args.args[0], 200)
        env['container_ip'].assert_called_once_with(start=False)

    def test_cli_owner_socket_and_peer_checks(self):
        import stat
        directory = types.SimpleNamespace(st_mode=stat.S_IFDIR | 0o1777, st_uid=0)
        owned = types.SimpleNamespace(st_mode=stat.S_IFSOCK | 0o600, st_uid=1234, st_dev=1, st_ino=2)
        peer = Mock(); peer.getsockopt.return_value = D.struct.pack('3i', 12, 9999, 9999)
        with patch.object(D.os, 'geteuid', return_value=1234), patch.object(D.pwd, 'getpwuid', return_value=types.SimpleNamespace(pw_name='synthetic')), patch.object(D.os, 'lstat', side_effect=[directory, owned, owned]), patch.object(D.socket, 'socket', return_value=peer):
            with self.assertRaises(OSError): D.OwnBackend().connect()
        peer.connect.assert_called_once_with('/run/aiza-backend/synthetic-backend.sock')
        peer.close.assert_called_once()
        owned.st_uid = 9999
        with patch.object(D.os, 'geteuid', return_value=1234), patch.object(D.pwd, 'getpwuid', return_value=types.SimpleNamespace(pw_name='synthetic')), patch.object(D.os, 'lstat', side_effect=[directory, owned]), patch.object(D.socket, 'socket') as create:
            with self.assertRaises(OSError): D.OwnBackend().connect()
            create.assert_not_called()

    def test_successful_composition_and_deadline(self):
        env = self.gateway_env()
        body = D.collect(Mock(return_value='192.0.2.9'), None, [], {}, 100, 10)
        c = Mock(); response = io.BytesIO(json.dumps(body).encode()); response.status = 200
        c.getresponse.return_value = response
        env['_pool']['trusted-map'] = [(99, c)]
        result = env['doctor_existing_connection']('synthetic')
        self.assertEqual(result['states']['backend'], 'ok')
        self.assertEqual(result['states']['devbox'], 'ok')
        self.assertNotIn('192.0.2', D.render(result))
        with patch.object(D.threading, 'Timer') as timer:
            response = io.BytesIO(json.dumps(body).encode()); response.status = 200
            c.getresponse.return_value = response
            D.request_report(c)
            seconds, abort = timer.call_args.args
            self.assertGreater(seconds, 19)
            self.assertLessEqual(seconds, 20)
            abort()
            c.sock.dup.return_value.shutdown.assert_called_once_with(D.socket.SHUT_RDWR)
            c.sock.dup.return_value.close.assert_called()
            timer.return_value.join.assert_called_once()
            timer.return_value.cancel.assert_called_once()

    def test_connection_close_slow_body_absolute_deadline(self):
        import socket
        import time
        import http.client
        client, server = socket.socketpair()
        client.settimeout(0.1)
        stopped = threading.Event()
        handed_off = []

        class Connection(http.client.HTTPConnection):
            def getresponse(self):
                response = super().getresponse()
                handed_off.append(self.sock is None)
                return response

        conn = Connection('synthetic')
        conn.sock = client
        conn.auto_open = 0
        payload = json.dumps(D.unknown()).encode()

        def slow_server():
            try:
                request = b''
                while b'\r\n\r\n' not in request:
                    request += server.recv(4096)
                server.sendall(b'HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: '
                               + str(len(payload)).encode() + b'\r\n\r\n')
                for byte in payload:
                    if stopped.wait(0.02):
                        break
                    server.sendall(bytes([byte]))
            except OSError:
                pass
            finally:
                server.close()

        sender = threading.Thread(target=slow_server, daemon=True)
        sender.start()
        started = time.monotonic()
        try:
            with patch.object(D, 'REQUEST_TIMEOUT', 0.25):
                with self.assertRaises((ValueError, OSError, http.client.HTTPException)):
                    D.request_report(conn)
            self.assertEqual(handed_off, [True])
            self.assertLess(time.monotonic() - started, 0.8)
        finally:
            stopped.set()
            conn.close()
            client.close()
            sender.join(1)
        self.assertFalse(sender.is_alive())

    def test_cli_refuses_symlinks_changed_inode_and_arguments(self):
        import stat
        import subprocess
        directory = types.SimpleNamespace(st_mode=stat.S_IFDIR | 0o1777, st_uid=0)
        owned = types.SimpleNamespace(st_mode=stat.S_IFSOCK | 0o600, st_uid=1234, st_dev=1, st_ino=2)
        changed = types.SimpleNamespace(st_mode=stat.S_IFSOCK | 0o600, st_uid=1234, st_dev=1, st_ino=3)
        symlink = types.SimpleNamespace(st_mode=stat.S_IFLNK | 0o777, st_uid=1234, st_dev=1, st_ino=2)
        for stats, succeeds in [([directory, owned, owned], True), ([directory, owned, changed], False), ([directory, symlink], False)]:
            peer = Mock(); peer.getsockopt.return_value = D.struct.pack('3i', 12, 1234, 1234)
            with patch.object(D.os, 'geteuid', return_value=1234), patch.object(D.pwd, 'getpwuid', return_value=types.SimpleNamespace(pw_name='synthetic')), patch.object(D.os, 'lstat', side_effect=stats), patch.object(D.socket, 'socket', return_value=peer):
                conn = D.OwnBackend()
                if succeeds:
                    conn.connect(); self.assertIs(conn.sock, peer); conn.close()
                else:
                    with self.assertRaises(OSError): conn.connect()
        process = subprocess.run([sys.executable, '-I', str(ROOT / 'bin/aiza-doctor'), '/tmp/arbitrary'], capture_output=True, text=True)
        self.assertEqual(process.returncode, 1)
        self.assertEqual(process.stdout, '')
        self.assertIn('no arguments', process.stderr)

    def test_cli_failure_fixed_unknown(self):
        with patch.object(D, 'OwnBackend') as cls:
            cls.return_value.request.side_effect = OSError('private-path secret')
            self.assertEqual(D.local_report(), D.unknown())

if __name__ == '__main__': unittest.main()
