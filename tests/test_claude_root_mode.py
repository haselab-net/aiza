"""Root Claude mode API with a real HTTP handler and simulated management peer."""
import concurrent.futures
import http.client
import json
import socket
import time
import unittest
from unittest.mock import patch

import test_root_codex_display_controls as controls

B = controls.B


class ClaudeRootModeTest(unittest.TestCase):
    sid = controls.RootCodexDisplayControlsTest.sid
    _stop_server = controls.RootCodexDisplayControlsTest._stop_server
    reply = controls.RootCodexDisplayControlsTest.reply

    def setUp(self):
        controls.RootCodexDisplayControlsTest.setUp(self)
        self.meta["launch"] = "claude"
        self.mode = "plan"
        self.sent = []
        self.generation = "a" * 48
        self.after = lambda: None
        self.reply_fields = {}
        self.protocol = 1
        self.patcher = patch.multiple(B, _claude_mode_views={}, _claude_mode_pending=set(),
                                      _claude_mode_epoch=0, cc_note=lambda *a, **kw: None)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def display_request(self, *a):
        self.fail("No Claude setter through ordinary chat input")

    def commit_success(self, *a):
        self.fail("Unexpected Codex commit")

    def management(self, verb, **fields):
        self.assertEqual(fields["sid"], self.sid)
        self.assertEqual(fields["socket_ids"], B._codex_relay_ids(self.sid))
        self.assertEqual(fields["generation"], self.window_generation)
        self.assertEqual(B._REQ.unlock_key, "root-window")
        if verb == "root-claude-mode-status":
            return dict(ok=True, available=True, protocol=self.protocol, relay_generation=self.generation,
                        mode=self.mode, modes=list(B._ROOT_CLAUDE_MODES))
        self.assertEqual(verb, "root-claude-mode")
        self.assertEqual(fields["expected_mode"], self.mode)
        self.assertEqual(fields["relay_generation"], self.generation)
        self.sent.append(fields["mode"])
        self.mode = fields["mode"]
        op = fields["operation_id"]
        reply = dict(operation_id=op, relay_generation=self.generation, mode=self.mode)
        reply.update(self.reply_fields)
        self.reply("aiza-root-claude-mode-" + op, subtype="success", response=reply)
        self.after()
        return dict(ok=True, operation_id=op, status="written")

    def http(self, body=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=4)
        try:
            headers.setdefault("X-Aiza-Unlock-Key", "root-window")
            if isinstance(body, dict):
                body = json.dumps(body)
            conn.request("GET" if body is None else "POST", f"/sessions/{self.sid}/claude-mode",
                         body=body, headers=headers)
            r = conn.getresponse()
            self.assertIn("no-store", r.getheader("Cache-Control", ""))
            return r.status, json.loads(r.read())
        finally:
            conn.close()

    def choice(self):
        code, state = self.http()
        self.assertEqual(code, 200)
        self.assertEqual(state["mode"], self.mode)
        self.assertNotIn("bypassPermissions", state["modes"])
        return dict(view_id=state["view_id"], mode="acceptEdits")

    def test_success_and_replay(self):
        body = self.choice()
        code, result = self.http(body)
        self.assertEqual((code, result["mode"]), (200, "acceptEdits"))
        self.assertEqual(self.http(body)[0], 409)
        self.assertEqual(self.sent, ["acceptEdits"])

    def test_two_views_at_most_once(self):
        bodies = [self.choice(), self.choice()]
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(r[0] for r in pool.map(self.http, bodies)), [200, 409])
        self.assertEqual(len(self.sent), 1)

    def test_reject_target_or_window_change(self):
        for key, new in (("window_generation", "f"*48), ("generation", "e"*48), ("mode", "auto")):
            body = self.choice()
            setattr(self, key, new)
            self.assertEqual(self.http(body)[0], 409)
        body = self.choice()
        (self.root / "in.sock").unlink()
        with socket.socket(socket.AF_UNIX) as new:
            new.bind(str(self.root / "in.sock"))
            self.assertEqual(self.http(body)[0], 409)
        self.assertFalse(self.sent)

    def test_stale_and_invalid(self):
        body = self.choice()
        for bad in (dict(body, mode="bypassPermissions"), dict(body, mode=None),
                    dict(body, model="opus"), '{"mode":"auto","mode":"plan","view_id":"x"}'):
            self.assertEqual(self.http(bad)[0], 400)
        with patch.object(time, "monotonic", return_value=time.monotonic() + 40):
            self.assertEqual(self.http(body)[0], 409)
        self.assertFalse(self.sent)

    def test_scope(self):
        body = self.choice()
        for headers in ({"X-Aiza-Unlock-Key":"host"}, {"X-Aiza-Via":"xlink"}, {"X-Aiza-On-Behalf-Of":"other"}):
            self.assertEqual(self.http(**headers)[0], 403)
            self.assertEqual(self.http(body, **headers)[0], 403)
        for overrides in (dict(launch="codex"),dict(preset="host-shell"),dict(owner="other"),
                          dict(read_only=True),dict(share_mode="write"),dict(stopped=True)):
            with patch.dict(self.meta, overrides):
                self.assertEqual(self.http()[0], 404)
                self.assertEqual(self.http(body)[0], 404)
        self.assertFalse(self.sent)

    def test_unknown_current_and_unsupported_protocol(self):
        self.mode = None
        self.choice()
        self.protocol = True
        self.assertNotIn("view_id", self.http()[1])
        self.protocol = 1
        self.mode = "bypassPermissions"
        self.assertNotIn("view_id", self.http()[1])

    def test_late_reply_and_wrong_op(self):
        self.reply_fields["operation_id"] = "0"*32
        self.assertEqual(self.http(self.choice())[0], 502)
        self.reply_fields.clear()
        self.after = lambda: setattr(self, "generation", "f"*48)
        self.assertEqual(self.http(self.choice())[0], 502)
        self.assertEqual(len(self.sent), 2)
