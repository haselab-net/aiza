"""Runtime settings: browser view binding, private SDK replies and checkpoints."""
import http.client
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_codex_display as fixture

B = fixture.B


class RuntimeTest(unittest.TestCase):
    sid = fixture.CodexDisplayTest.sid
    _stop_server = fixture.CodexDisplayTest._stop_server

    def setUp(self):
        fixture.CodexDisplayTest.setUp(self)
        self.calls = []
        self.binding = object()

        def manager(sid, meta, action, value):
            if action == "read":
                B._REQ.root_runtime_binding = self.binding
            else:
                self.assertIs(B._REQ.root_runtime_binding, self.binding)
                self.calls.append((action, value))
            return dict(efforts=["low", "high", "unsupported"], fast=value if action == "fast" else True, can_fast=True,
                        context=dict(used=25, limit=100, text="private"), modes=["private"])

        self.stack = patch.multiple(B, create=True, root_runtime_control=manager,
                                    _response_state=lambda sid: False, _runtime_views={})
        self.stack.start()
        self.addCleanup(self.stack.stop)

    def request(self, body=None, **headers):
        h = {"X-Aiza-Unlock-Key": "root-window", **headers}
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            raw = json.dumps(body) if isinstance(body, dict) else body
            conn.request("GET" if body is None else "POST", f"/sessions/{self.sid}/runtime-controls", raw, h)
            res = conn.getresponse()
            self.assertIn("no-store", res.getheader("Cache-Control"))
            return res.status, json.loads(res.read())
        finally:
            conn.close()

    def test_binding_single_use_and_filter(self):
        code, data = self.request()
        self.assertEqual(code, 200)
        self.assertNotIn("private", json.dumps(data))
        self.assertEqual(data["efforts"], ["low", "high"])
        post = dict(view_id=data["view_id"], action="fast", value=False)
        sibling = dict(post, view_id=self.request()[1]["view_id"])
        self.assertEqual(self.request(post)[0], 200)
        for body in (post, sibling):
            self.assertEqual(self.request(body)[0], 409)
        self.assertEqual(self.calls, [("fast", False)])

    def test_no_extension_or_proxy(self):
        for h in ({"X-Aiza-Via": "xlink"}, {"X-Aiza-On-Behalf-Of": "fixture"}):
            self.assertEqual(self.request(**h)[0], 403)
        with patch.object(B, "_unlock_window_snapshot", return_value=None):
            self.assertEqual(self.request()[0], 403)
        token = self.request()[1]["view_id"]
        with patch.object(B, "_unlock_window_snapshot", return_value={"generation": "changed"}):
            self.assertEqual(self.request(dict(action="fast", value=True, view_id=token))[0], 409)
        self.assertFalse(self.calls)

    def test_strict_input_and_busy(self):
        self.assertEqual(self.request('{"action":"fast","action":"effort"}')[0], 400)
        for key, value in (("fast", 1), ("effort", "unsupported"), ("permission", "auto"), ("new", "bad")):
            self.assertEqual(self.request(dict(view_id=self.request()[1]["view_id"], action=key, value=value))[0], 400)
        token = self.request()[1]["view_id"]
        with patch.object(B, "_response_state", return_value=True):
            busy = self.request()[1]
            self.assertIsNone(busy["view_id"])
            self.assertEqual(busy["reason"], "busy")
            self.assertEqual(self.request(dict(action="fast", value=True, view_id=token))[0], 409)
        self.assertFalse(self.calls)

    def test_project_settings_before_persistence(self):
        reply = {"type": "control_response", "response": {"request_id": "aiza-runtime-x", "subtype": "success",
                 "response": {"effective": {"fastMode": False, "env": {"SECRET": "private"}},
                              "applied": {"effort": "low"}, "unknown": "private"}}}
        output = subprocess.check_output([sys.executable, "-I", "-c", B._RUNTIME_FILTER],
                                         input=(json.dumps(reply) + "\n").encode())
        self.assertNotIn(b"private", output)
        body = json.loads(output.splitlines()[1])["response"]["response"]
        self.assertEqual(body, {"effective": {"fastMode": False}, "applied": {"effort": "low"}})

    def test_claude_pipe_replacement_and_readback(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            os.mkfifo(d / "chat.in")
            (d / "chat.out").touch()
            state = {"ino": 5, "runtime_filter": 5}
            self.meta = {"preset": "claude-chat", "tmux_location": "container"}
            applied = {"effort": "low"}

            def write(sid, obj):
                req = obj["request"]
                if req["subtype"] == "apply_flag_settings":
                    self.assertEqual(req["settings"], {"effortLevel": "high"})
                    applied["effort"] = "high"
                B._chat_line(sid, {"type": "control_response", "response": {
                    "request_id": obj["request_id"], "subtype": "success",
                    "response": {"applied": applied, "effective": {"fastMode": False},
                                 "totalTokens": 20, "maxTokens": 500}}}, state)
            with patch.multiple(B, create=True, _chat_dir=lambda _: d, chat_write=write,
                                chat_mail=lambda _: None, chat_root=lambda _: None, _chat_state=lambda _: state,
                                spawn_kind_of=lambda _: "devbox", ensure_chat_tailer=lambda _: None,
                                runtime_history_caps=lambda *_: {}):
                code, data = self.request()
                self.assertEqual((code, data["context"]), (200, {"used": 20, "limit": 500}))
                self.assertEqual(self.request(dict(view_id=data["view_id"], action="effort", value="high"))[0], 200)
                self.assertEqual(applied["effort"], "high")
                token = self.request()[1]["view_id"]
                os.rename(d / "chat.in", d / "old")
                os.mkfifo(d / "chat.in")
                self.assertEqual(self.request(dict(view_id=token, action="compact", value=None))[0], 409)

    def test_new_root_chat_is_fresh_and_uses_original_safeguards(self):
        def create(preset, label, **kw):
            self.assertEqual(preset, self.meta["launch"] + "-root")
            self.assertTrue(B._REQ.chat_shell)
            self.assertEqual(kw, {"skip_permissions": False})
            return {"id": "bbbbbbbbbbbb"}

        with patch.object(B, "create_session", side_effect=create) as new:
            for launch in ("claude", "codex"):
                self.meta["launch"] = launch
                token = self.request()[1]["view_id"]
                body = dict(view_id=token, action="new", value=None)
                self.assertEqual(self.request(body), (200, {"ok": True, "session_id": "bbbbbbbbbbbb"}))
                self.assertEqual(self.request(body)[0], 409)
            self.assertEqual(new.call_count, 2)

    def test_checkpoint_needs_unique_match_and_successful_dry_run(self):
        uid = "01234567-0123-4567-89ab-0123456789ab"
        event = dict(type="user_message", text="example", seq=4)
        line = json.dumps(dict(type="user", sessionId=self.sid, uuid=uid, message=dict(content="example")))
        meta = {"claude_session_id": self.sid}
        with patch.multiple(B, _chat_state=lambda sid: {"ino": 312, "runtime_filter": 312},
                            _fork_cut=lambda *args: ([line], None, [event])), patch.object(B, "_runtime_rpc") as rpc:
            rpc.return_value = {"canRewind": False}
            self.assertEqual(B._runtime_restore_points(self.sid, meta), {})
            rpc.assert_called_once_with(self.sid, "rewind_files", user_message_id=uid, dry_run=True)
            rpc.return_value = {"canRewind": True}
            self.assertEqual(B._runtime_restore_points(self.sid, meta), {4: uid})
            with patch.object(B, "_fork_cut", return_value=([line, line], None, [event])):
                self.assertEqual(B._runtime_restore_points(self.sid, meta), {})
