"""Nonroot root-Codex control tests with real revocable Unix fd transfers."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import pwd
import queue
import socket
import struct
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from codex_root_control_input import _RootControlReceiver
from test_chat_relay import R as relay
from unlockd_cases import D


@unittest.skipIf(os.geteuid() == 0, "nonroot relay fixture")
class RootCodexControlTest(unittest.TestCase):
    sid = "0123456789ab"
    thread = "01234567-0123-0123-0123-0123456789ab"
    mode = "plan"

    def setUp(self):
        self.user = pwd.getpwuid(os.geteuid()).pw_name
        self.uid = os.geteuid()
        self.browser_key = "synthetic-unlock-key"
        self.generation = "1" * 48
        self.control_generation = "2" * 48
        self.expires_at = int(time.time()) + 60
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.directory = self.root / self.user / self.sid
        self.directory.mkdir(parents=True)
        # unlockd refuses a relay directory others may write (st_mode & 0o022): set it, not the umask's
        for d in (self.root / self.user, self.directory):
            d.chmod(0o755)
        self.source, writer = os.pipe()
        os.set_blocking(self.source, False)
        self.addCleanup(os.close, self.source)
        stdin = os.fdopen(writer, "wb")
        self.addCleanup(stdin.close)
        self.child = SimpleNamespace(poll=lambda: None, stdin=stdin)
        self.input_lock = threading.Lock()
        self.dispatcher, self.endpoint = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.addCleanup(self.dispatcher.close)
        self.accepted = queue.Queue()
        receiver = _RootControlReceiver(self.endpoint, self.accepted.put, os.getpid(), self.uid)
        self.addCleanup(self.stop_receiver, receiver)
        self.before_lend = lambda: None
        self.server = self.listener("in.sock")
        self.out = self.listener("out.sock")
        settings = patch.multiple(
            D, _ROOT_CODEX_RELAY_DIR=self.root, _ROOT_CODEX_RELAY_UID=self.uid,
            _unlocks={self.user: {self.browser_key: D.UnlockWindow(time.time(), self.expires_at, "root", self.generation)}},
            _root_codex_operations={}, _audit=lambda *a, **kw: None, _revoke_access=lambda _user: True)
        settings.start()
        self.addCleanup(settings.stop)

    @staticmethod
    def stop_receiver(receiver):
        receiver.close()
        receiver.thread.join(2)

    def listener(self, name):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.addCleanup(sock.close)
        sock.bind(str(self.directory / name))
        sock.listen()
        sock.settimeout(2)
        return sock

    def request(self, **changes):
        ids = []
        for filename in ("in.sock", "out.sock"):
            st = (self.directory / filename).lstat()
            ids.append([st.st_dev, st.st_ino, st.st_ctime_ns])
        request = {"verb": "root-codex-control", "user": self.user, "unlock_key": self.browser_key,
                   "sid": self.sid, "generation": self.generation, "expires_at": self.expires_at,
                   "thread": self.thread, "control_generation": self.control_generation,
                   "socket_ids": ids, "operation_id": "3" * 32, "field": "mode", "value": self.mode}
        request.update(changes)
        return request

    def receive_once(self):
        conn, _ = self.server.accept()
        with conn:
            line = next(relay.read_lines(conn, 512))
            self.assertEqual(json.loads(line), {"type": "aiza_root_codex_control_lease", "sid": self.sid})
            self.before_lend()
            relay.lend_codex_control(conn, self.dispatcher, self.child)

    def call(self, request):
        with ThreadPoolExecutor(1) as jobs:
            receiver = jobs.submit(self.receive_once)
            result = D.verb_root_codex_control(self.uid, os.getpid(), request)
            receiver.result(3)
        return result

    def read(self):
        return [self.accepted.get(timeout=1)]

    def assert_empty(self):
        with self.assertRaises(queue.Empty):
            self.accepted.get(timeout=0.03)
        with self.assertRaises(BlockingIOError):
            os.read(self.source, 4096)

    def test_fixed_frame_status_no_write_and_operation_is_once(self):
        request = self.request()
        probe = {k: v for k, v in request.items() if k not in ("operation_id", "field", "value")}
        probe["verb"] = "root-codex-control-status"
        with ThreadPoolExecutor(1) as jobs:
            receiver = jobs.submit(self.receive_once)
            self.assertEqual(D.verb_root_codex_control_status(self.uid, os.getpid(), probe),
                             {"ok": True, "available": True, "protocol": 1})
            receiver.result(3)
        self.assert_empty()
        self.assertEqual(D._root_codex_operations, {})
        self.assertEqual(self.call(request)["status"], "written")
        self.assertEqual(self.read(), [{
            "type": "control_request", "request_id": "aiza-root-control-" + request["operation_id"],
            "request": {"subtype": "set_root_codex_control", "thread": self.thread,
                        "control_generation": self.control_generation, "field": "mode", "value": "plan"}
        }])
        self.assertEqual(D.verb_root_codex_control(self.uid, 1, request)["status"], "written")
        self.assertEqual(D.verb_root_codex_control(self.uid, 1, dict(request, value="default"))["status"], "not_sent")
        self.assert_empty()

    def test_runtime_fixed_frame_and_lock_rejection(self):
        request = self.request(verb="root-codex-runtime", action="fast", value=False)
        del request["field"]
        with ThreadPoolExecutor(1) as jobs:
            receiver = jobs.submit(self.receive_once)
            self.assertEqual(D.verb_root_codex_runtime(self.uid, 1, request)["status"], "written")
            receiver.result(3)
        self.assertEqual(self.read(), [{
            "type": "control_request", "request_id": "aiza-root-runtime-" + request["operation_id"],
            "request": {"subtype": "root_codex_runtime", "thread": self.thread,
                        "control_generation": self.control_generation, "action": "fast", "value": False}
        }])
        self.assertEqual(D.verb_root_codex_runtime(self.uid, 1, request)["status"], "written")
        for bad in (dict(request, value=0), dict(request, action="shell"), dict(request, command="ignored")):
            with self.assertRaises(D.BadRequest):
                D.verb_root_codex_runtime(self.uid, 1, bad)
        D.verb_lock(self.uid, 1, {"user": self.user})
        self.assertEqual(D.verb_root_codex_runtime(self.uid, 1, dict(request, operation_id="6"*32))["status"], "not_sent")
        self.assert_empty()

    def test_runtime_relay_strips_private_error_and_rejects_extra_fields(self):
        r = relay.Relay(self.user, self.uid, window=lambda: True, codex_child=True)
        rid = "aiza-root-runtime-" + "1"*32
        body = {"thread": self.thread, "control_generation": self.control_generation,
                "action": "read", "effort": "high", "efforts": ["low", "high"], "fast": False,
                "can_fast": True, "can_compact": True, "context": {"used": 80, "limit": 100}}
        def line(**response):
            return {"type": "control_response", "response": {"request_id": rid, **response}}
        self.assertEqual(r.out(line(subtype="success", response=body))["response"]["response"], body)
        self.assertIsNone(r.out(line(subtype="success", response=dict(body, context={"used": True, "limit": 100}))))
        self.assertIsNone(r.out(line(subtype="success", response=dict(body, config_path="/synthetic/private"))))
        failed = r.out(line(subtype="error", error="private detail", status="rejected"))
        self.assertNotIn("private detail", json.dumps(failed))
        normal = {"type": "control_request", "request_id": rid, "request": {
            "subtype": "root_codex_runtime", "thread": self.thread,
            "control_generation": self.control_generation, "action": "compact", "value": None}}
        self.assertIsNone(r.take(normal, from_root=True))

    def test_wrong_owner_browser_generation_tier_and_arbitrary_selection_never_lend(self):
        with patch.object(D, "_root_codex_control_channel") as lend:
            for update in ({"unlock_key": "other-browser"}, {"generation": "a" * 48},
                           {"expires_at": int(time.time())-1}, {"expires_at": self.expires_at+1}):
                self.assertEqual(D.verb_root_codex_control(self.uid, 1, self.request(**update))["status"], "not_sent")
            for update in ({"value": "full-access"}, {"field": "input", "value": "no"},
                           {"command": "arbitrary"}, {"sid": "../elsewhere"}):
                with self.assertRaises(D.BadRequest):
                    D.verb_root_codex_control(self.uid, 1, self.request(**update))
            with self.assertRaises(PermissionError):
                D.verb_root_codex_control(self.uid + 1, 1, self.request())
            D._unlocks[self.user][self.browser_key] = D.UnlockWindow(time.time(), self.expires_at, "host", self.generation)
            self.assertEqual(D.verb_root_codex_control(self.uid, 1, self.request())["status"], "not_sent")
            lend.assert_not_called()
        self.assert_empty()

    def test_lock_before_final_write_and_expiry_while_waiting_never_send(self):
        for cause in ("lock", "expiry"):
            with self.subTest(cause=cause):
                restored = dict(D._unlocks[self.user])
                ready, resume = threading.Event(), threading.Event()
                request = self.request(operation_id=("4" if cause == "lock" else "5") * 32)
                self.before_lend = lambda: ready.set() or resume.wait(2)
                with ThreadPoolExecutor(2) as jobs:
                    receiver = jobs.submit(self.receive_once)
                    result = jobs.submit(D.verb_root_codex_control, self.uid, 1, request)
                    try:
                        self.assertTrue(ready.wait(1))
                        if cause == "lock":
                            D.verb_lock(self.uid, 1, {"user": self.user})
                        else:
                            D._unlocks[self.user] = {self.browser_key: D.UnlockWindow(time.time()-10, time.time()-1, "root", self.generation)}
                    finally:
                        resume.set()
                    self.assertEqual(result.result(3)["status"], "not_sent")
                    receiver.result(3)
                self.assert_empty()
                D._unlocks[self.user] = restored

    def test_final_write_holds_same_lock_and_lock_never_overtakes_it(self):
        started, proceed, locking = threading.Event(), threading.Event(), threading.Event()
        original = socket.socket.send

        def write(sock, wire, *args):
            if b"aiza-root-control-" in wire:
                started.set()
                self.assertTrue(proceed.wait(2))
            return original(sock, wire, *args)

        def lock():
            locking.set()
            return D.verb_lock(self.uid, 1, {"user": self.user})

        with patch.object(socket.socket, "send", write), ThreadPoolExecutor(3) as jobs:
            receiver = jobs.submit(self.receive_once)
            result = jobs.submit(D.verb_root_codex_control, self.uid, 1, self.request())
            try:
                self.assertTrue(started.wait(1))
                close = jobs.submit(lock)
                self.assertTrue(locking.wait(1))
                self.assertFalse(close.done())
                self.assertIn(self.user, D._unlocks)
                self.assert_empty()
            finally:
                proceed.set()
            self.assertEqual(result.result(3)["status"], "written")
            self.assertTrue(close.result(3)["ok"])
            receiver.result(3)
        self.assertEqual(len(self.read()), 1)
        self.assertNotIn(self.user, D._unlocks)

    def test_replaced_relay_socket_after_lending_proof_is_refused(self):
        request = self.request()

        def exchange_out():
            (self.directory / "out.sock").rename(self.directory / "out.old")
            self.listener("out.sock")

        self.before_lend = exchange_out
        self.assertEqual(self.call(request)["status"], "not_sent")
        self.assert_empty()

    def _borrow(self, connection):
        packet, controls, _, _ = connection.recvmsg(9, socket.CMSG_SPACE(4), socket.MSG_CMSG_CLOEXEC)
        self.assertEqual(packet[:1], b"L")
        self.assertEqual(len(packet), 9)
        _, _, encoded = controls[0]
        fd, = struct.unpack("i", encoded)
        return socket.socket(fileno=fd)

    def _write_normal(self):
        # Use the ordinary pipe while a protected loan is open.
        self.assertTrue(self.input_lock.acquire(timeout=0.1))
        try:
            self.child.stdin.write(b'ordinary input\n')
            self.child.stdin.flush()
        finally:
            self.input_lock.release()
        self.assertEqual(os.read(self.source, 4096), b'ordinary input\n')

    def test_old_writer_is_revoked_after_stalled_unlockd_and_normal_input_continues(self):
        lender, broker = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        with lender, broker, ThreadPoolExecutor(1) as jobs:
            serving = jobs.submit(relay.lend_codex_control, lender, self.dispatcher, self.child,
                                  lease_seconds=0.1)
            with self._borrow(broker) as writer:
                self._write_normal()
                # Keep the broker connection open beyond the reported 2.2s stall.
                threading.Event().wait(2.2)
                serving.result(0.2)
                self._write_normal()
                with self.assertRaises(BrokenPipeError):
                    writer.send(b"stale control\n")
        self.assert_empty()

    def test_closed_management_connection_revokes_held_writer_before_next_normal_input(self):
        lender, broker = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        with lender, broker, ThreadPoolExecutor(1) as jobs:
            serving = jobs.submit(relay.lend_codex_control, lender, self.dispatcher, self.child)
            with self._borrow(broker) as writer:
                broker.close()
                serving.result(0.2)
                self._write_normal()
                with self.assertRaises(BrokenPipeError):
                    writer.send(b"stale control\n")
        self.assert_empty()

    def test_busy_ordinary_stdin_cannot_interleave_with_control_packets(self):
        request = self.request()
        with self.input_lock:
            self.assertEqual(self.call(request)["status"], "written")
        self.assertEqual(self.read()[0]["request"]["value"], "plan")
        self.assert_empty()

    def _packet(self):
        return (json.dumps({
            "type": "control_request", "request_id": "aiza-root-control-" + "3"*32,
            "request": {"subtype": "set_root_codex_control", "thread": self.thread,
                        "control_generation": self.control_generation, "field": "mode", "value": "plan"}
        }) + "\n").encode()

    def _register(self, dispatcher, until):
        sender, receiver = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with receiver:
            dispatcher.sendmsg([struct.pack("!Q", until)],
                               [(socket.SOL_SOCKET, socket.SCM_RIGHTS, struct.pack("i", receiver.fileno()))])
        return sender

    def test_expired_queued_packet_is_discarded_even_if_sent_before_deadline(self):
        dispatcher, endpoint = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.addCleanup(endpoint.close)
        delivered = queue.Queue()
        with dispatcher, self._register(dispatcher, time.monotonic_ns() + 20_000_000) as sender:
            sender.sendall(self._packet())
            threading.Event().wait(0.05)
            receiver = _RootControlReceiver(endpoint, delivered.put, os.getpid(), self.uid)
            self.addCleanup(self.stop_receiver, receiver)
            with self.assertRaises(queue.Empty):
                delivered.get(timeout=0.1)

    def test_control_channel_rejects_wrong_peer_and_malformed_or_overlong_packets(self):
        dispatcher, endpoint = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with dispatcher, endpoint:
            with self.assertRaises(PermissionError):
                _RootControlReceiver(endpoint, self.accepted.put, os.getpid() + 1, self.uid)
        valid = self._packet()
        for packet in (b"x"*1025, valid + valid, valid.replace(b'"plan"', b'"full-access"'),
                       valid.replace(b'"value":', b'"value":"default","value":'),
                       valid.replace(b'"field":', br'"fi\u0065ld":"model","field":'),
                       valid.replace(b'"request":', b'"request":{},"request":'),
                       valid.replace(b'"mode"', b'"shell"')):
            with self.subTest(packet=packet[:30]), self._register(
                    self.dispatcher, time.monotonic_ns() + 1_000_000_000) as sender:
                sender.sendall(packet)
                self.assert_empty()
        with self._register(self.dispatcher, time.monotonic_ns() + 1_000_000_000) as sender:
            sender.sendall(valid)
            self.assertEqual(self.read()[0], json.loads(valid))

    def test_partial_or_unknown_delivery_never_retries(self):
        original = socket.socket.send

        def uncertain(sock, wire, *args):
            original(sock, wire, *args)
            raise OSError("synthetic lost outcome")

        request = self.request(field="model", value="gpt-5.example")
        with patch.object(socket.socket, "send", uncertain):
            self.assertEqual(self.call(request)["status"], "unknown")
        self.assertEqual(D.verb_root_codex_control(self.uid, 1, request)["status"], "unknown")
        self.assertEqual(len(self.read()), 1)
        self.assert_empty()
