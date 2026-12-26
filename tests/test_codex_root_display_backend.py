"""Synthetic owner-only root TUI observer checks; no conversation controls."""
import os
import time
import unittest
import threading
from unittest.mock import patch

from test_shared_search import load_backend

B = load_backend()
SID = "aabb00112233"


class RootTuiDisplayBackendTest(unittest.TestCase):
    def setUp(self):
        self.meta = {"id": SID, "preset": "root-shell", "launch": "codex",
                     "tmux_location": "root", "tmux_name": SID, "stopped": False,
                     "owner": B.getpass.getuser(), "alive": True}

    def test_tui_get_is_observation_only_and_control_endpoint_refuses(self):
        with patch.object(B, "spawn_kind_of", return_value="root"), \
             patch.object(B, "chat_is", return_value=False), \
             patch.object(B, "chat_root", return_value=None), \
             patch.object(B, "_codex_display_window", return_value=("root", "a" * 48, int(time.time()) + 100)), \
             patch.object(B, "_window_still_authorized", return_value=True), \
             patch.object(B, "_root_codex_tui_display", return_value={"model": "gpt-6-luna", "mode": None}), \
             patch.object(B, "_root_codex_exchange") as chat_exchange, \
             patch.object(B, "_codex_control_ready") as controls:
            got = B.codex_display_state(SID, self.meta)
            changed = B.codex_display_change(SID, self.meta, {"view_id": "x" * 43, "model": "fixture"})
        self.assertEqual(got, {"kind": "codex-display", "model": "gpt-6-luna", "mode": None})
        self.assertEqual(changed[0], 404)
        chat_exchange.assert_not_called()
        controls.assert_not_called()

    def test_only_owner_new_root_tui_gets_poll_hint(self):
        with patch.object(B, "spawn_kind_of", return_value="root"), \
             patch.object(B, "chat_is", return_value=False), \
             patch.object(B, "_root_codex_tui_runs", {SID: {"generation": "a" * 48}}):
            self.assertEqual(B._root_codex_tui_display_source(SID, self.meta), "root-tui-observer")
            self.assertIsNone(B._root_codex_tui_display_source(SID, self.meta, shared=True))
            self.assertIsNone(B._root_codex_tui_display_source(SID, {**self.meta, "owner": "other"}))

    def test_enabled_observer_uses_the_browser_snapshot_and_rejects_a_reopen(self):
        current = ["a" * 48]
        def daemon(verb, **fields):
            self.assertIn(verb, B._UNLOCK_KEY_VERBS)
            self.assertIn(verb, ("window-snapshot", "authz", "codex-display-register", "codex-display-read"))
            if verb != "window-snapshot":
                self.assertEqual(fields["generation"], current[0])
            return {"ok": True, "unlocked": True, "tier": "root", "generation": current[0],
                    "expires_at": int(time.time()) + 60, "known": True, "model": "gpt-6-luna", "mode": "plan"}
        with patch.dict(os.environ, {"AIZA_CODEX_ROOT_DISPLAY": "1"}), \
             patch.object(B.os.path, "isfile", return_value=True), patch.object(B.os, "access", return_value=True), \
             patch.object(B, "_REQ", threading.local()), patch.object(B, "_root_codex_tui_runs", {}), \
             patch.object(B, "_root_codex_tui_session", return_value="root"), \
             patch.object(B, "_unlockd_call", side_effect=daemon):
            B._REQ.unlock_key = "browser"
            self.assertEqual(B._register_root_codex_tui_run(SID)["generation"], current[0])
            self.assertEqual(B._root_codex_tui_display(SID, self.meta, B._codex_display_window("root")),
                             {"model": "gpt-6-luna", "mode": "plan"})
            current[0] = "b" * 48
            self.assertIsNone(B._root_codex_tui_display(SID, self.meta, B._codex_display_window("root")))

    def test_observer_requires_explicit_flag_and_no_generation_in_command(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(B.os.path, "isfile", return_value=True), \
             patch.object(B, "_codex_display_window") as window, patch.object(B, "_unlockd_call") as call:
            self.assertIsNone(B._register_root_codex_tui_run(SID))
            window.assert_not_called()
            call.assert_not_called()
        with patch.dict(os.environ, {"AIZA_CODEX_ROOT_DISPLAY": "1"}), \
             patch.object(B.os.path, "isfile", return_value=True), patch.object(B.os, "access", return_value=False), \
             patch.object(B, "_codex_display_window") as window, patch.object(B, "_unlockd_call") as call:
            self.assertIsNone(B._register_root_codex_tui_run(SID))
            window.assert_not_called()
            call.assert_not_called()
        with patch.dict(os.environ, {"AIZA_CODEX_ROOT_DISPLAY": "1"}), \
             patch.object(B.os.path, "isfile", return_value=True), \
             patch.object(B.os, "access", return_value=True), \
             patch.object(B, "_codex_display_window", return_value=("root", "a" * 48, 9999999999)), \
             patch.object(B, "_unlockd_call", return_value={"ok": True}) as call:
            thread = "019a0000-0000-7000-8000-000000000001"
            run = B._register_root_codex_tui_run(SID, thread)
            self.assertEqual(call.call_args.kwargs["expected_thread"], thread)
        self.assertEqual(run["generation"], "a" * 48)
        self.assertNotIn("nonce", run)


if __name__ == "__main__":
    unittest.main()
