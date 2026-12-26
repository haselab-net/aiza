"""Owner root runtime controls, with synthetic relay observations and receipts."""
import io
import json
from types import SimpleNamespace
import time
import unittest
from unittest.mock import Mock, patch

from test_shared_search import load_backend

B = load_backend()
SID = "aabb00112233"
THREAD = "01234567-0123-0123-0123-0123456789ab"


class RootRuntimeBackendTest(unittest.TestCase):
    def setUp(self):
        self.kind = "claude"
        self.window = ("root", "1"*48, int(time.time()) + 30)
        self.socket_ids = ((1, 2, 3), (4, 5, 6))
        self.effort = "medium"
        self.fast = False
        self.calls = []
        self.confirm_change = True
        self.meta = {"id": SID, "owner": B.getpass.getuser(), "preset": "root-shell",
                     "tmux_location": "root", "launch": self.kind, "alive": True}
        fixture = patch.multiple(
            B, _REQ=SimpleNamespace(), load_meta=lambda _sid: self.meta,
            _codex_display_window=lambda _location: self.window,
            _window_still_authorized=lambda _tier, generation: self.window and self.window[1] == generation,
            spawn_kind_of=lambda _sid: "root", chat_is=lambda _sid: True,
            chat_root=lambda _sid: "/isolated/relay", chat_mail=lambda _sid: None,
            _codex_relay_ids=lambda _sid: self.socket_ids, _codex_conv_of=lambda _sid: THREAD,
            _root_codex_exchange=lambda _sid, _window: {
                "thread": THREAD, "control_generation": "3"*48, "socket_ids": self.socket_ids},
            _unlockd_call=self.unlockd)
        fixture.start()
        self.addCleanup(fixture.stop)

    def accessor(self, action, value=None):
        return B.root_runtime_control(SID, self.meta, action, value)

    def unlockd(self, verb, **args):
        self.calls.append((verb, args))
        if verb == "root-claude-mode-status":
            return {"ok": True, "protocol": 1, "available": True, "mode": "plan",
                    "relay_generation": "2"*48, "modes": list(B._ROOT_CLAUDE_MODES)}
        op, action = args["operation_id"], args["action"]
        if self.kind == "claude":
            self.assertEqual(verb, "root-claude-runtime")
            prefix = "aiza-root-claude-runtime-"
            body = {"relay_generation": args["relay_generation"], "action": action}
            if action == "settings":
                body.update(effort=self.effort, fast=self.fast, can_fast=True, can_compact=True)
            elif action == "context":
                body["context"] = {"used": 20, "limit": 100}
            elif action == "effort" and self.confirm_change:
                self.effort = args["value"]
            elif action == "fast" and self.confirm_change:
                self.fast = args["value"]
        else:
            self.assertEqual(verb, "root-codex-runtime")
            prefix = "aiza-root-runtime-"
            if action == "fast":
                self.fast = args["value"]
            body = {"thread": THREAD, "control_generation": "3"*48, "action": action,
                    "effort": self.effort, "efforts": ["medium", "high"], "fast": self.fast,
                    "can_fast": True, "can_compact": True, "context": {"used": 20, "limit": 100}}
        B._chat_line(SID, {"type": "control_response", "response": {
            "request_id": prefix + op, "subtype": "success", "response": body}}, {})
        return {"ok": True, "status": "written", "operation_id": op}

    def test_claude_effort_needs_actual_readback_and_consumes_binding(self):
        state = self.accessor("read")
        self.assertEqual(state, {"effort": "medium", "efforts": ["low", "medium", "high"],
                                 "fast": False, "can_fast": True, "can_compact": True,
                                 "context": {"used": 20, "limit": 100}})
        self.confirm_change = False
        with self.assertRaises(RuntimeError):
            self.accessor("effort", "high")
        n = len(self.calls)
        with self.assertRaises(PermissionError):
            self.accessor("effort", "high")
        self.assertEqual(len(self.calls), n)
        self.confirm_change = True
        self.accessor("read")
        self.assertEqual(self.accessor("effort", "high")["effort"], "high")

    def test_unset_effort_can_be_selected_only_with_a_working_relay(self):
        self.effort = None
        state = self.accessor("read")
        self.assertIsNone(state["effort"])
        self.assertIn("high", state["efforts"])
        self.assertEqual(self.accessor("effort", "high")["effort"], "high")
        self.assertEqual(B._root_claude_runtime_state({}, None)["efforts"], [])

    def test_claude_fast_uses_readback_and_compact_clears_old_context(self):
        self.accessor("read")
        self.assertTrue(self.accessor("fast", True)["fast"])
        self.accessor("read")
        self.assertIsNone(self.accessor("compact")["context"])
        self.assertTrue(self.fast)

    def test_codex_fast_and_compact_use_distinct_bounded_selections(self):
        self.kind = self.meta["launch"] = "codex"
        self.assertTrue(self.accessor("read")["can_compact"])
        self.assertTrue(self.accessor("fast", True)["fast"])
        self.accessor("read")
        self.assertTrue(self.accessor("compact")["can_compact"])
        self.assertEqual([args["action"] for _, args in self.calls], ["read", "fast", "read", "compact"])
        self.assertTrue(all(args["thread"] == THREAD for _, args in self.calls))

    def test_old_window_or_socket_and_other_owner_never_dispatch(self):
        self.accessor("read")
        original = self.window
        n = len(self.calls)
        self.window = ("root", "9"*48, original[2])
        with self.assertRaises(PermissionError):
            self.accessor("effort", "high")
        self.assertEqual(len(self.calls), n)
        self.window = original
        self.accessor("read")
        n = len(self.calls)
        self.socket_ids = ((1, 2, 3), (4, 6, 6))
        with self.assertRaises(LookupError):
            self.accessor("effort", "high")
        self.meta["owner"] = "another-owner"
        with self.assertRaises(LookupError):
            self.accessor("read")
        self.assertEqual(len(self.calls), n)


class RootRuntimeBrowserKeyTest(unittest.TestCase):
    def test_only_the_runtime_verbs_relay_the_current_browser_key(self):
        wire = Mock()
        wire.makefile.side_effect = lambda _mode: io.BytesIO(b'{"ok":true}\n')
        with patch.multiple(B, _REQ=SimpleNamespace(unlock_key="synthetic-browser-key"),
                            UNLOCKD_SOCK_PATH="/synthetic/unlockd.sock"), patch.object(B.socket, "socket", return_value=wire):
            for verb in ("root-claude-runtime", "root-codex-runtime", "unrelated"):
                self.assertTrue(B._unlockd_call(verb, sid=SID)["ok"])
        sent = [json.loads(c.args[0]) for c in wire.sendall.call_args_list]
        self.assertEqual([row.get("unlock_key") for row in sent],
                         ["synthetic-browser-key", "synthetic-browser-key", None])
