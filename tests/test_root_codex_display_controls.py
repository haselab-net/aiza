"""Owner root Codex display and one-use control HTTP contract, fully synthetic."""
import contextlib
import getpass
import http.client
import json
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import test_codex_display as display_tests

B = display_tests.B
UNLOCKD_CALL = B._unlockd_call
THREAD = "019a0000-0000-7000-8000-000000000001"
WINDOW = "a" * 48
START = "c" * 48


class RootCodexDisplayControlsTest(unittest.TestCase):
    sid = display_tests.CodexDisplayTest.sid
    _stop_server = display_tests.CodexDisplayTest._stop_server

    def setUp(self):
        display_tests.CodexDisplayTest.setUp(self)
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for name in ("in.sock", "out.sock"):
            sock = stack.enter_context(socket.socket(socket.AF_UNIX))
            sock.bind(str(self.root / name))
        self.observed = {"thread": THREAD, "control_generation": START, "model": "fixture-old", "mode": None,
                         "control_api": True, "models": ["fixture-old", "fixture-new"], "modes": ["default", "plan"]}
        self.window_generation = WINDOW
        self.available = {"ok": True, "available": True, "protocol": 1}
        self.before_commit = lambda: None
        self.on_commit = self.commit_success
        self.requests = []
        stack.enter_context(patch.multiple(
            B, chat_root=lambda sid: self.root if sid == self.sid else None,
            chat_write=self.display_request, _unlockd_call=self.management,
            _unlock_window_snapshot=lambda tier: {"tier": tier, "generation": self.window_generation,
                                                 "expires_at": self.window["expires_at"]},
            _window_still_authorized=lambda tier, gen: tier == "root" and gen == self.window_generation,
            _codex_control_views={}, _codex_control_pending=set(), _codex_control_epoch=0,
        ))

    def reply(self, request_id, **fields):
        B._chat_line(self.sid, {"type": "control_response", "response": {"request_id": request_id, **fields}}, {})

    def display_request(self, sid, obj):
        self.assertEqual(sid, self.sid)
        self.assertEqual(obj["request"], {"subtype": "read_codex_display"})
        self.reply(obj["request_id"], subtype="success", response=dict(self.observed))

    def management(self, verb, **fields):
        self.requests.append((verb, fields))
        self.assertEqual(B._REQ.unlock_key, "root-window")
        self.assertEqual(fields["sid"], self.sid)
        self.assertEqual(fields["thread"], THREAD)
        self.assertEqual(fields["control_generation"], START)
        self.assertEqual(fields["socket_ids"], B._codex_relay_ids(self.sid))
        self.assertEqual(fields["expires_at"], self.window["expires_at"])
        if fields["generation"] != self.window_generation:
            self.assertEqual(verb, "root-codex-control-status")
            return {"ok": True, "available": False, "protocol": 1}
        if verb == "root-codex-control-status":
            return self.available
        self.assertEqual(verb, "root-codex-control")
        self.before_commit()
        return self.on_commit(fields)

    def commit_success(self, fields, **overrides):
        field = fields["field"]
        self.observed[field] = fields["value"]
        operation = fields["operation_id"]
        body = {"operation_id": operation, "thread": THREAD, "control_generation": START,
                "field": field, "model": self.observed["model"], "mode": self.observed["mode"]}
        self.reply("aiza-root-control-" + operation, subtype="success", response={**body, **overrides})
        return {"ok": True, "status": "written", "operation_id": operation}

    def http(self, method="GET", body=None, *, headers=None, path=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        headers = {"X-Aiza-Unlock-Key": "root-window", **(headers or {})}
        if isinstance(body, dict):
            body = json.dumps(body)
        try:
            connection.request(method, path or f"/sessions/{self.sid}/codex-display", body, headers)
            response = connection.getresponse()
            return response.status, response.getheader("Cache-Control"), json.loads(response.read())
        finally:
            connection.close()

    def view(self):
        status, cache, data = self.http()
        self.assertEqual(status, 200)
        self.assertIn("no-store", cache)
        self.assertRegex(data["view_id"], r"^[A-Za-z0-9_-]{43}$")
        self.assertEqual(set(data), {"kind", "model", "mode", "models", "modes", "view_id"})
        return data["view_id"]

    def writes(self):
        return [fields for verb, fields in self.requests if verb == "root-codex-control"]

    def test_get_requires_strict_management_protocol_and_modern_wrapper(self):
        for version in (None, True, 1.0, 2):
            with self.subTest(version=version):
                self.available = {"ok": True, "available": True, "protocol": version}
                status, _, legacy = self.http()
                self.assertEqual(status, 200)
                self.assertEqual(legacy, {"kind": "codex-display", "model": "fixture-old", "mode": None})
        self.available["protocol"] = 1
        self.assertIsNone(self.http()[2]["mode"])
        self.assertEqual(self.http()[2]["modes"], ["default", "plan"])
        self.observed.pop("control_api")
        self.assertNotIn("view_id", self.http()[2])
        self.assertFalse(self.writes())

    def test_confirmed_model_returns_actual_value_and_one_use_replacement_view(self):
        view = self.view()
        status, cache, body = self.http("POST", {"view_id": view, "model": "fixture-new"})
        self.assertEqual(status, 200)
        self.assertIn("no-store", cache)
        self.assertEqual(body["model"], "fixture-new")
        self.assertNotEqual(body["view_id"], view)
        self.assertIn(body["view_id"], B._codex_control_views)
        self.assertEqual(self.http("POST", {"view_id": view, "model": "fixture-new"})[0], 409)
        self.assertEqual(len(self.writes()), 1)

    def test_post_rejects_duplicate_json_fields_two_selections_and_wrong_types(self):
        view = self.view()
        invalid = [
            '{"view_id":"%s","view_id":"%s","mode":"plan"}' % (view, view),
            '{"view_id":"%s","mode":"plan","mode":"default"}' % view,
            '{"view_id":"%s","model":"fixture-new","model":"fixture-old"}' % view,
            '{"view_id":"%s","field":"mode","field":"model","value":"plan"}' % view,
            '{"view_id":"%s","mode":{"value":"plan","value":"default"}}' % view,
            {"view_id": view, "mode": "plan", "model": "fixture-new"},
            {"view_id": view, "mode": True}, {"view_id": view, "model": 1},
            {"view_id": [view], "mode": "plan"}, {"view_id": None, "mode": "plan"},
        ]
        for payload in invalid:
            with self.subTest(payload=payload):
                self.assertEqual(self.http("POST", payload)[0], 400)
        self.assertFalse(self.writes())

    def test_shared_browser_and_expired_view_cannot_commit(self):
        view = self.view()
        change = {"view_id": view, "model": "fixture-new"}
        self.assertEqual(self.http("POST", change, headers={"X-Aiza-On-Behalf-Of": "foreign"})[0], 403)
        self.assertEqual(self.http("POST", change, headers={"X-Aiza-Via": "session-ref"})[0], 403)
        self.assertEqual(self.http("POST", change, path=f"/shared/me/sessions/{self.sid}/codex-display")[0], 404)
        self.assertEqual(self.http("POST", change, path=f"/sessions/{self.sid}//codex-display")[0], 404)
        expiry, *record = B._codex_control_views[view]
        B._codex_control_views[view] = (time.monotonic() - 1, *record)
        self.assertEqual(self.http("POST", change)[0], 409)
        self.assertFalse(self.writes())

    def test_reauthentication_and_manager_downgrade_are_closed(self):
        view = self.view()
        self.window_generation = "d" * 48
        self.assertEqual(self.http("POST", {"view_id": view, "model": "fixture-new"})[0], 409)
        view = self.view()
        self.available.pop("protocol")
        self.assertEqual(self.http("POST", {"view_id": view, "model": "fixture-new"})[0], 503)
        self.assertEqual(self.http("POST", {"view_id": view, "model": "fixture-new"})[0], 409)
        self.assertFalse(self.writes())

    def test_parallel_duplicate_and_sibling_views_write_only_once(self):
        sibling, view = self.view(), self.view()
        self.assertEqual(self.http("POST", {"view_id": sibling, "model": "fixture-new"})[0], 409)
        entered, release = threading.Event(), threading.Event()

        def block():
            entered.set()
            self.assertTrue(release.wait(2))

        self.before_commit = block
        with ThreadPoolExecutor(1) as pool:
            pending = pool.submit(self.http, "POST", {"view_id": view, "model": "fixture-new"})
            try:
                self.assertTrue(entered.wait(2))
                self.assertEqual(self.http("POST", {"view_id": view, "model": "fixture-new"})[0], 409)
                self.assertEqual(self.http("POST", {"view_id": sibling, "model": "fixture-new"})[0], 409)
                self.assertNotIn("view_id", self.http()[2])
            finally:
                release.set()
            self.assertEqual(pending.result(timeout=3)[0], 200)
        self.assertEqual(len(self.writes()), 1)

    def test_missing_receipt_cannot_redispatch_or_leak_a_waiter(self):
        self.on_commit = lambda fields: {"ok": True, "status": "written", "operation_id": fields["operation_id"]}
        view = self.view()
        with patch.object(B, "_CODEX_CONTROL_REPLY_WAIT", 0.02):
            status, _, result = self.http("POST", {"view_id": view, "model": "fixture-new"})
        self.assertEqual(status, 502)
        self.assertNotIn("view_id", result)
        operation = self.writes()[0]["operation_id"]
        self.reply("aiza-root-control-" + operation, subtype="success", response={})
        self.assertFalse(B._codex_control_waiters)
        self.assertFalse(B._codex_control_pending)
        self.assertEqual(self.http("POST", {"view_id": view, "model": "fixture-new"})[0], 409)
        self.assertEqual(len(self.writes()), 1)

    def test_management_socket_uses_owner_and_browser_context_from_the_request(self):
        path = self.root / "manager.sock"
        requests = []
        errors = []
        with socket.socket(socket.AF_UNIX) as manager:
            manager.bind(str(path))
            manager.listen()
            manager.settimeout(3)

            def serve():
                try:
                    for _ in range(3):
                        conn, _ = manager.accept()
                        with conn, conn.makefile("rb") as source:
                            req = json.loads(source.readline())
                            requests.append(req)
                            if req["verb"] == "root-codex-control":
                                result = self.commit_success(req)
                            else:
                                result = self.available
                            conn.sendall((json.dumps(result) + "\n").encode())
                except (OSError, ValueError, KeyError) as exc:
                    errors.append(str(exc))

            thread = threading.Thread(target=serve)
            thread.start()
            try:
                with patch.multiple(B, _unlockd_call=UNLOCKD_CALL, UNLOCKD_SOCK_PATH=str(path)):
                    view = self.view()
                    self.assertEqual(self.http("POST", {"view_id": view, "model": "fixture-new"})[0], 200)
            finally:
                thread.join(4)
        self.assertFalse(thread.is_alive())
        self.assertFalse(errors)
        self.assertEqual([req["verb"] for req in requests],
                         ["root-codex-control-status", "root-codex-control-status", "root-codex-control"])
        for req in requests:
            self.assertEqual(req["user"], getpass.getuser())
            self.assertEqual(req["unlock_key"], "root-window")
            self.assertEqual(req["generation"], WINDOW)
            self.assertEqual(req["thread"], THREAD)
            self.assertNotIn("view_id", req)

    def test_confirmed_reply_before_window_replacement_is_not_returned(self):
        def commit_then_replace_window(fields):
            result = self.commit_success(fields)
            self.window_generation = "e" * 48
            return result

        self.on_commit = commit_then_replace_window
        view = self.view()
        status, _, body = self.http("POST", {"view_id": view, "model": "fixture-new"})
        self.assertEqual(status, 409)
        self.assertNotIn("model", body)
        self.assertNotIn("view_id", body)
        self.assertEqual(len(self.writes()), 1)

    def test_wrong_browser_cannot_consume_the_current_owner_view(self):
        view = self.view()
        with patch.object(B, "_has_browser_unlock_key", return_value=True):
            status, _, _ = self.http("POST", {"view_id": view, "model": "fixture-new"},
                                     headers={"X-Aiza-Unlock-Key": "different-window"})
        self.assertEqual(status, 409)
        self.assertFalse(self.writes())
        self.assertEqual(self.http("POST", {"view_id": view, "model": "fixture-new"})[0], 200)

    def test_mode_unconfirmed_and_mismatched_receipts_never_emit_success(self):
        def unconfirmed(fields):
            operation = fields["operation_id"]
            self.reply("aiza-root-control-" + operation, subtype="error", status="sent_unconfirmed")
            return {"ok": True, "status": "written", "operation_id": operation}

        self.on_commit = unconfirmed
        view = self.view()
        status, _, body = self.http("POST", {"view_id": view, "mode": "plan"})
        self.assertEqual(status, 502)
        self.assertEqual(body["control_status"], "sent_unconfirmed")
        self.assertNotIn("view_id", body)
        self.assertEqual(self.http("POST", {"view_id": view, "mode": "plan"})[0], 409)

        for override in ({"thread": "different"}, {"control_generation": "d" * 48},
                         {"operation_id": "e" * 32}, {"field": "mode"}, {"model": "fixture-old"}):
            with self.subTest(override=override):
                self.on_commit = lambda fields: self.commit_success(fields, **override)
                status, _, body = self.http("POST", {"view_id": self.view(), "model": "fixture-new"})
                self.assertEqual(status, 502)
                self.assertNotIn("view_id", body)
        self.assertEqual(len(self.writes()), 6)
