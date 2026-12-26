"""Nonroot root-Claude mode tests with real Unix socket and memfd cancellation."""
from concurrent.futures import ThreadPoolExecutor
import getpass
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from test_chat_relay import R
from unlockd_cases import D


@unittest.skipIf(os.geteuid() == 0, "nonroot relay fixture")
class RootClaudeModeManagementTest(unittest.TestCase):
    sid = "0123456789ab"
    user = getpass.getuser()
    key = "fixture-window"
    generation = "1" * 48

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.directory = self.root / self.user / self.sid
        self.directory.mkdir(parents=True)
        # unlockd refuses a relay directory others may write (st_mode & 0o022): set it, not the umask's
        # (a umask 002 made every case fail as "unprotected", 2026-12-15)
        for d in (self.root / self.user, self.directory):
            d.chmod(0o755)
        self.uid = os.geteuid()
        self.expires = int(time.time()) + 30
        self.relay = R.Relay(self.user, self.uid, window=lambda: True, claude_mode=True)
        self.relay.out({"type": "system", "subtype": "init", "permissionMode": "auto"})
        self.outcome = []
        self.relay.note = self.outcome.append
        self.source, self.writer = os.pipe()
        os.set_blocking(self.source, False)
        self.addCleanup(os.close, self.source)
        self.addCleanup(os.close, self.writer)
        self.before_receive = lambda: None
        self.before_write = lambda: None
        self.in_sock = self.listener("in.sock")
        self.out_sock = self.listener("out.sock")
        self.mode_sock = self.listener("mode.sock", socket.SOCK_SEQPACKET)
        self.scope(patch.multiple(
            D, _ROOT_CODEX_RELAY_DIR=self.root, _ROOT_CODEX_RELAY_UID=self.uid,
            _unlocks={self.user: {self.key: D.UnlockWindow(time.time(), self.expires, "root", self.generation)}},
            _root_claude_operations={}, _audit=lambda *a, **kw: None, _revoke_access=lambda _user: True))
        self.scope(patch.multiple(R, CLAUDE_MODE_OWNER_UID=self.uid, peer_uid=lambda _conn: 0))

    def scope(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)

    def listener(self, name, kind=socket.SOCK_STREAM):
        sock = socket.socket(socket.AF_UNIX, kind)
        self.addCleanup(sock.close)
        path = self.directory / name
        sock.bind(str(path))
        path.chmod(0o600)
        sock.listen()
        sock.settimeout(2)
        return sock

    def request(self, *, status=False, **changes):
        ids = []
        for filename in ("in.sock", "out.sock"):
            st = (self.directory / filename).lstat()
            ids.append([st.st_dev, st.st_ino, st.st_ctime_ns])
        request = {
            "verb": "root-claude-mode-status" if status else "root-claude-mode",
            "user": self.user, "unlock_key": self.key, "sid": self.sid,
            "generation": self.generation, "expires_at": self.expires, "socket_ids": ids,
        }
        if not status:
            request.update(relay_generation=self.relay.mode_generation,
                           operation_id="3"*32, expected_mode="auto", mode="plan")
        request.update(changes)
        return request

    def receive(self):
        conn, _ = self.mode_sock.accept()
        self.before_receive()
        R.receive_claude_mode(conn, self.relay, self.sid, self.write)

    def write(self, data, _until, _expires):
        self.before_write()
        return b"W" if os.write(self.writer, data) == len(data) else b"U"

    def call(self, request, *, status=False):
        with ThreadPoolExecutor(1) as jobs:
            received = jobs.submit(self.receive)
            verb = D.verb_root_claude_mode_status if status else D.verb_root_claude_mode
            result = verb(self.uid, os.getpid(), request)
            received.result(2)
        return result

    def read(self):
        return json.loads(os.read(self.source, 4096))

    def assert_empty(self):
        with self.assertRaises(BlockingIOError):
            os.read(self.source, 4096)

    def native(self, rid, body, subtype="success"):
        return self.relay.out({"type": "control_response",
                               "response": {"request_id": rid, "subtype": subtype, **body}})

    def test_runtime_reads_only_counts_and_applied_effort(self):
        for digit, action, subtype, native, result in (
                ("2", "settings", "get_settings", {"applied": {"effort": "high"}, "sources": ["private"]},
                 {"effort": "high", "fast": None, "can_fast": False, "can_compact": False}),
                ("3", "context", "get_context_usage", {"totalTokens": 12, "maxTokens": 100, "memoryFiles": ["private"]},
                 {"context": {"used": 12, "limit": 100}}),
                ("4", "effort", "apply_flag_settings", {}, {})):
            with self.subTest(action=action):
                req = self.request(operation_id=digit*32, verb="root-claude-runtime", action=action,
                                   value="high" if action == "effort" else None)
                del req["mode"], req["expected_mode"]
                with ThreadPoolExecutor(1) as jobs:
                    receiver = jobs.submit(self.receive)
                    self.assertEqual(D.verb_root_claude_runtime(self.uid, 1, req)["status"], "written")
                    receiver.result(2)
                frame = self.read()
                expected = {"subtype": subtype}
                if action == "effort":
                    expected["settings"] = {"effortLevel": "high"}
                self.assertEqual(frame["request"], expected)
                self.assertIsNone(self.relay.take(frame, from_root=True))
                self.assertIsNone(self.native("aiza-root-claude-runtime-" + "0"*32, {"response": native}))
                response = self.native(frame["request_id"], {"response": native})
                self.assertEqual(response["response"]["response"], {
                    "action": action, "relay_generation": self.relay.mode_generation, **result})
                self.assertNotIn("private", json.dumps(response))
                self.assertEqual(D.verb_root_claude_runtime(self.uid, 1, req)["status"], "written")
                self.assert_empty()

    def test_fast_only_writes_fixed_setting_and_filters_readback(self):
        req = self.request(verb="root-claude-runtime", action="fast", value=False)
        del req["mode"], req["expected_mode"]
        with ThreadPoolExecutor(1) as jobs:
            receiver = jobs.submit(self.receive)
            self.assertEqual(D.verb_root_claude_runtime(self.uid, 1, req)["status"], "written")
            receiver.result(2)
        frame = self.read()
        self.assertEqual(frame["request"], {"subtype": "apply_flag_settings", "settings": {"fastMode": False}})
        receipt = self.native(frame["request_id"], {})
        self.assertEqual(receipt["response"]["subtype"], "success")
        with self.assertRaises(D.BadRequest):
            D.verb_root_claude_runtime(self.uid, 1, dict(req, value=0))
        settings = dict(req, action="settings", value=None, operation_id="8"*32)
        with ThreadPoolExecutor(1) as jobs:
            receiver = jobs.submit(self.receive)
            self.assertEqual(D.verb_root_claude_runtime(self.uid, 1, settings)["status"], "written")
            receiver.result(2)
        frame = self.read()
        report = self.native(frame["request_id"], {"response": {
            "effective": {"fastMode": False, "permissions": ["fixture-secret"]}, "applied": {"effort": "high"}}})
        self.assertIs(report["response"]["response"]["fast"], False)
        self.assertNotIn("fixture-secret", json.dumps(report))

    def test_compact_waits_for_idle_and_requires_matched_replay_and_result(self):
        sid = "01234567-0123-0123-0123-0123456789ab"

        def event(kind, **fields):
            return self.relay.out({"type": kind, "session_id": sid, **fields})

        req = self.request(verb="root-claude-runtime", action="compact", value=None)
        del req["mode"], req["expected_mode"]

        def dispatch(number):
            with ThreadPoolExecutor(1) as jobs:
                receiver = jobs.submit(self.receive)
                status = D.verb_root_claude_runtime(self.uid, 1, dict(req, operation_id=number*32))
                receiver.result(2)
            return status["status"]

        event("system", subtype="init", permissionMode="auto")
        self.relay.claude_runtime_input({"type": "user"})
        self.assertEqual(dispatch("1"), "not_sent")
        self.assert_empty()
        event("result", subtype="success", is_error=False)
        self.relay.pending["approval"] = {"tool": "fixture"}
        self.assertEqual(dispatch("5"), "not_sent")
        self.assert_empty()
        self.relay.pending.clear()
        for digit, conflict, matched, expected in (
                ("2", False, True, "success"), ("3", True, True, "error"), ("4", False, False, "error")):
            with self.subTest(conflict=conflict, matched=matched):
                self.assertEqual(dispatch(digit), "written")
                command = self.read()
                self.assertEqual(command["message"], {"role": "user", "content": "/compact"})
                if conflict:
                    self.relay.claude_runtime_input({"type": "user"})
                event("system", subtype="compact_boundary", compact_metadata={"trigger": "manual"})
                event("user", uuid=command["uuid"] if matched else sid, isReplay=True)
                self.assertEqual(len(self.outcome), int(digit) - 2)
                event("result", subtype="success", is_error=False)
                self.assertEqual(self.outcome[-1]["response"]["subtype"], expected)
                if conflict:
                    event("result", subtype="success", is_error=False)
                duplicate = dict(req, operation_id=digit*32)
                self.assertEqual(D.verb_root_claude_runtime(self.uid, 1, duplicate)["status"], "written")
                self.assert_empty()

    def runtime_call(self, action, value, op):
        req = self.request(verb="root-claude-runtime", action=action, value=value, operation_id=op*32)
        del req["mode"], req["expected_mode"]
        with ThreadPoolExecutor(1) as jobs:
            receiver = jobs.submit(self.receive)
            result = D.verb_root_claude_runtime(self.uid, 1, req)
            receiver.result(2)
        return result["status"]

    def assert_runtime_uncertain(self, old):
        self.assertIsNone(self.native(old["request_id"], {}))
        self.assertEqual(self.runtime_call("effort", "low", "7"), "not_sent")
        self.assertEqual(self.runtime_call("fast", False, "8"), "not_sent")
        self.assertEqual(self.runtime_call("compact", None, "9"), "not_sent")
        self.assert_empty()
        self.assertEqual(self.runtime_call("settings", None, "a"), "written")
        read = self.read()
        response = self.native(read["request_id"], {"response": {
            "effective": {"fastMode": True}, "applied": {"effort": "high"}}})
        self.assertEqual(response["response"]["response"], {
            "relay_generation": self.relay.mode_generation, "action": "settings", "effort": None,
            "fast": None, "can_fast": False, "can_compact": False,
        })
        self.assertEqual(self.runtime_call("context", None, "b"), "written")
        read = self.read()
        response = self.native(read["request_id"], {"response": {"totalTokens": 12, "maxTokens": 100}})
        self.assertEqual(response["response"]["response"]["context"], {"used": 12, "limit": 100})
        self.assertEqual(self.call(self.request(operation_id="c"*32))["status"], "written")
        mode = self.read()
        self.assertEqual(mode["request"], {"subtype": "set_permission_mode", "mode": "plan"})
        self.assertEqual(self.native(mode["request_id"], {"response": {"mode": "plan"}})["response"]["subtype"],
                         "success")
        normal = self.relay.take({"type": "user", "message": {"content": "ordinary fixture input"}})
        self.assertEqual(normal["message"]["content"], "ordinary fixture input")

    def prepare_compact(self):
        sid = "01234567-0123-0123-0123-0123456789ab"
        self.relay.out({"type": "system", "session_id": sid, "subtype": "init", "permissionMode": "auto"})
        self.relay.claude_runtime_input({"type": "user"})
        self.relay.out({"type": "result", "session_id": sid, "subtype": "success", "is_error": False})

    def assert_compact_blocks_settings(self):
        command = self.read()
        self.assertEqual(self.runtime_call("effort", "high", "6"), "not_sent")
        self.assertEqual(self.runtime_call("fast", True, "7"), "not_sent")
        self.assert_empty()
        sid = "01234567-0123-0123-0123-0123456789ab"
        self.relay.out({"type": "system", "session_id": sid, "subtype": "compact_boundary",
                        "compact_metadata": {"trigger": "manual"}})
        self.relay.out({"type": "user", "session_id": sid, "uuid": command["uuid"], "isReplay": True})
        self.relay.out({"type": "result", "session_id": sid, "subtype": "success", "is_error": False})
        self.assertEqual(self.runtime_call("fast", True, "8"), "written")
        self.assertEqual(self.read()["request"]["settings"], {"fastMode": True})

    def test_compact_deadline_does_not_allow_overlapping_settings(self):
        self.prepare_compact()
        with patch.object(R, "CLAUDE_COMPACT_WAIT", 0):
            self.assertEqual(self.runtime_call("compact", None, "5"), "written")
        self.assert_compact_blocks_settings()

    def test_compact_unknown_write_does_not_allow_overlapping_settings(self):
        self.prepare_compact()
        write = self.write

        def ambiguous(data, until, expires):
            write(data, until, expires)
            return b"U"

        self.write = ambiguous
        self.assertEqual(self.runtime_call("compact", None, "5"), "unknown")
        self.write = write
        self.assert_compact_blocks_settings()

    def test_runtime_setter_deadline_rejects_later_commands_and_old_receipt(self):
        with patch.object(R, "CLAUDE_MODE_WAIT", 0.04):
            self.assertEqual(self.runtime_call("effort", "high", "5"), "written")
            old = self.read()
            deadline = time.monotonic() + 1
            while not self.outcome and time.monotonic() < deadline:
                time.sleep(0.005)
            self.assertEqual([record["response"]["status"] for record in self.outcome], ["unknown"])
        self.assert_runtime_uncertain(old)

    def test_runtime_setter_unknown_physical_write(self):
        write = self.write

        def ambiguous(data, until, expires):
            write(data, until, expires)
            return b"U"

        self.write = ambiguous
        self.assertEqual(self.runtime_call("fast", True, "5"), "unknown")
        old = self.read()
        self.write = write
        self.assert_runtime_uncertain(old)

    def test_runtime_setter_missing_terminal_record_is_unknown(self):
        pwrite = os.pwrite

        def lose_terminal_write(fd, data, offset):
            if data == b"W":
                raise OSError("fixture: terminal state not recorded")
            return pwrite(fd, data, offset)

        with patch.object(R.os, "pwrite", side_effect=lose_terminal_write):
            self.assertEqual(self.runtime_call("fast", True, "5"), "unknown")
        self.assert_runtime_uncertain(self.read())

    def test_status_expected_mode_ack_and_replay(self):
        observed = self.call(self.request(status=True), status=True)
        self.assertEqual(observed, {"ok": True, "available": True, "protocol": 1,
                                    "relay_generation": self.relay.mode_generation,
                                    "mode": "auto", "modes": ["default", "plan", "acceptEdits", "auto"]})
        operation = self.request()
        self.assertEqual(self.call(operation)["status"], "written")
        frame = self.read()
        self.assertEqual(frame["request"], {"subtype": "set_permission_mode", "mode": "plan"})
        self.assertIsNone(self.relay.take(frame))
        self.assertEqual(self.relay.mode, "auto")
        self.assertFalse(self.relay.mode_status()["available"])
        self.assertIsNone(self.native("aiza-root-claude-mode-" + "4"*32, {"response": {"mode": "plan"}}))
        self.assertEqual(self.native(frame["request_id"], {"response": {"mode": "plan"}})["response"]["response"],
                         {"operation_id": operation["operation_id"],
                          "relay_generation": self.relay.mode_generation, "mode": "plan"})
        self.assertEqual(self.relay.mode, "plan")
        self.assertEqual(D.verb_root_claude_mode(self.uid, 1, operation)["status"], "written")
        self.assertEqual(self.call(self.request(operation_id="5"*32))["status"], "not_sent")
        self.assert_empty()

    def test_rejected_or_malformed_native_reply_cannot_confirm(self):
        status = self.call(self.request())
        self.assertEqual(status["status"], "written")
        rid = self.read()["request_id"]
        denied = self.native(rid, {"error": "private text", "error_code": "fixture"}, "error")
        self.assertEqual(denied["response"]["status"], "rejected")
        self.assertNotIn("private text", json.dumps(denied))
        self.assertEqual(self.relay.mode, "auto")
        self.assertEqual(self.call(self.request(operation_id="4"*32))["status"], "written")
        bad = self.native(self.read()["request_id"], {"response": {"mode": "default"}})
        self.assertEqual(bad["response"]["status"], "unknown")
        self.assertIsNone(self.relay.mode_status()["mode"])
        self.assertEqual(self.call(self.request(operation_id="5"*32))["status"], "not_sent")
        self.assert_empty()

    def test_lost_ack_expires_pending_and_closes_control_for_same_generation(self):
        with patch.object(R, "CLAUDE_MODE_WAIT", 0.025):
            self.assertEqual(self.call(self.request())["status"], "written")
            rid = self.read()["request_id"]
            deadline = time.monotonic() + 1
            while not self.outcome and time.monotonic() < deadline:
                time.sleep(0.005)
            self.assertEqual([record["response"]["status"] for record in self.outcome], ["unknown"])
        self.assertIsNone(self.relay.mode_pending)
        self.assertFalse(self.relay.mode_status()["available"])
        self.assertIsNone(self.native(rid, {"response": {"mode": "plan"}}))
        self.assertEqual(self.call(self.request(operation_id="4"*32))["status"], "not_sent")
        self.assert_empty()

    def test_fence_cancels_late_relay_after_manager_times_out(self):
        entered, proceed = threading.Event(), threading.Event()
        self.before_receive = lambda: entered.set() or proceed.wait(2)
        operation = self.request()
        with ThreadPoolExecutor(2) as jobs:
            received = jobs.submit(self.receive)
            future = jobs.submit(D.verb_root_claude_mode, self.uid, 1, operation)
            try:
                self.assertTrue(entered.wait(1))
                self.assertEqual(future.result(2)["status"], "not_sent")
                D.verb_lock(self.uid, 1, {"user": self.user})
            finally:
                proceed.set()
            received.result(2)
        self.assert_empty()

    def test_write_without_terminal_fence_record_stays_unknown_and_is_not_replayed(self):
        pwrite = os.pwrite

        def lose_terminal_write(fd, data, offset):
            if data == b"W":
                raise OSError("fixture: terminal record lost after pipe write")
            return pwrite(fd, data, offset)

        operation = self.request()
        with patch.object(R.os, "pwrite", side_effect=lose_terminal_write):
            self.assertEqual(self.call(operation)["status"], "unknown")
        self.assertEqual(self.read()["request"]["mode"], "plan")
        self.assertEqual(D.verb_root_claude_mode(self.uid, 1, operation)["status"], "unknown")
        self.assert_empty()

    def test_null_expected_mode_requires_no_observed_initial_mode(self):
        newer = R.Relay(self.user, self.uid, window=lambda: True, claude_mode=True)
        newer.out({"type": "system", "subtype": "init"})
        self.relay = newer
        self.assertIsNone(self.call(self.request(status=True), status=True)["mode"])
        self.assertEqual(self.call(self.request())["status"], "not_sent")
        self.assert_empty()
        self.assertEqual(self.call(self.request(operation_id="6"*32, expected_mode=None))["status"], "written")
        self.assertEqual(self.read()["request"]["mode"], "plan")

    def test_actual_write_precedes_concurrent_explicit_lock(self):
        entered, proceed, locking = threading.Event(), threading.Event(), threading.Event()
        self.before_write = lambda: entered.set() or proceed.wait(2)

        def lock():
            locking.set()
            return D.verb_lock(self.uid, 1, {"user": self.user})

        with ThreadPoolExecutor(3) as jobs:
            received = jobs.submit(self.receive)
            change = jobs.submit(D.verb_root_claude_mode, self.uid, 1, self.request())
            try:
                self.assertTrue(entered.wait(1))
                locked = jobs.submit(lock)
                self.assertTrue(locking.wait(1))
                self.assertFalse(locked.done())
                self.assert_empty()
            finally:
                proceed.set()
            self.assertEqual(change.result(2)["status"], "written")
            self.assertTrue(locked.result(2)["ok"])
            received.result(2)
        self.assertEqual(self.read()["request"]["mode"], "plan")
        self.assertNotIn(self.user, D._unlocks)

    def test_permission_and_launch_allowlist(self):
        cmd = ["claude", "--settings", "/etc/claude-code/managed-settings.json",
               "--resume", "01234567-0123-0123-0123-0123456789ab",
               "--append-system-prompt-file", "/fixture/prompt", "--permission-mode", "auto", "-p",
               "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
               "--include-partial-messages", "--replay-user-messages", "--permission-prompt-tool", "stdio"]
        self.assertTrue(R.root_claude_mode_target(cmd))
        self.assertFalse(R.root_claude_mode_target(cmd + ["--dangerously-skip-permissions"]))
        self.assertFalse(R.root_claude_mode_target(cmd + ["--allow-dangerously-skip-permissions"]))
        self.assertFalse(R.root_claude_mode_target(["codex", *cmd[1:]]))
        self.assertFalse(R.root_claude_mode_target([part if part != "auto" else "bypassPermissions" for part in cmd]))
        with self.assertRaises(D.BadRequest):
            D.verb_root_claude_mode(self.uid, 1, self.request(mode="bypassPermissions"))
        with self.assertRaises(PermissionError):
            D.verb_root_claude_mode(self.uid + 1, 1, self.request())
        self.assertEqual(D.verb_root_claude_mode(self.uid, 1, self.request(unlock_key="other"))["status"], "not_sent")
        self.assert_empty()
