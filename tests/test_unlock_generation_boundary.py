"""Synthetic boundary regressions for pinned protected-session reads."""
import io
import json
import queue
import threading
import tempfile
import time
import urllib.request
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
import unittest
from unittest.mock import mock_open, patch
from pathlib import Path

from site_ext import load_rab, needs_site
from test_shared_search import B

RESUME = load_rab("aiza_resume_after_boot_test")


class ReadGenerationTest(unittest.TestCase):
    def test_mixed_cli_and_browser_credentials_authorize_neither(self):
        request = threading.local()
        with patch.object(B, "_REQ", request), patch.object(B, "_root_cli_ok", return_value=True):
            B._set_request_unlock_key({"X-Aiza-Root-Cli": "cli", "X-Aiza-Unlock-Key": "browser"})
            self.assertFalse(request.root_cli)
            self.assertFalse(B._has_browser_unlock_key())
            B._set_request_unlock_key({"X-Aiza-Root-Cli": "cli"})
            self.assertTrue(request.root_cli)
            self.assertFalse(B._has_browser_unlock_key())

    def test_snapshot_requires_the_browser_key_and_never_touches(self):
        request = threading.local()
        request.unlock_key = "browser-secret"
        request.root_cli = False
        reply = {"ok": True, "unlocked": True, "tier": "root", "expires_at": int(time.time()) + 60,
                 "generation": "a" * 48}
        with patch.object(B, "_REQ", request), patch.object(B, "_unlockd_call", return_value=reply) as call:
            snap = B._unlock_window_snapshot("root")
        self.assertEqual(snap, {"tier": "root", "generation": "a" * 48,
                                "expires_at": reply["expires_at"]})
        self.assertEqual([item.args[0] for item in call.call_args_list], ["window-snapshot", "authz"])
        self.assertEqual(call.call_args_list[0].kwargs, {"tier": "root"})
        request.unlock_key = ""
        with patch.object(B, "_REQ", request), patch.object(B, "_unlockd_call") as call:
            self.assertIsNone(B._unlock_window_snapshot("root"))
        call.assert_not_called()
        request.unlock_key = "browser-secret"
        with patch.object(B, "_REQ", request), patch.object(
                B, "_unlockd_call", return_value={**reply, "tier": "host"}):
            self.assertIsNone(B._unlock_window_snapshot("root"))

    def test_protected_read_pins_the_internal_snapshot_without_touch(self):
        request = threading.local()
        request.window_generation = None
        request.share_waived = False
        request.share_viewer = None
        request.share_mode = None
        snapshot = {"tier": "root", "generation": "internal-pin", "expires_at": int(time.time()) + 60}
        with patch.object(B, "_REQ", request), patch.object(B, "load_meta", return_value={"tmux_location": "root"}), \
             patch.object(B, "share_mode", return_value=None), patch.object(B, "share_waives_window", return_value=False), \
             patch.object(B, "session_unlock_location", return_value="root"), \
             patch.object(B, "_unlock_window_snapshot", return_value=snapshot), \
             patch.object(B, "require_unlock_if_outside_sandbox") as touch:
            meta, denied = B.resolve_session_access("aabb12341234", None, passive=True)
        self.assertEqual(meta, {"tmux_location": "root"})
        self.assertIsNone(denied)
        self.assertEqual(request.window_generation, "internal-pin")
        touch.assert_not_called()

    def test_unlock_status_public_serializer_preserves_status_but_strips_generation(self):
        status = {"ok": True, "unlocked": True, "tier": "root", "expires_at": 4200000000,
                  "enrolled": True, "enrolled_root": True, "generation": "private-pin"}
        self.assertEqual(B._public_unlock_status(status), {k: v for k, v in status.items() if k != "generation"})

    def test_public_status_and_capabilities_never_return_generation(self):
        old = {name: getattr(B, name) for name in ("_unlockd_call", "reachable_ssh_machines",
                                                    "root_shell_allowed", "login_list_allowed", "MAILBOX")}
        calls = []
        B._unlockd_call = lambda verb, **fields: (calls.append((verb, fields, getattr(B._REQ, "unlock_key", None)))
                                                    or {"ok": True, "unlocked": True, "tier": "root",
                                                        "expires_at": 4200000000, "enrolled": True,
                                                        "enrolled_root": True, "generation": "private-pin"})
        B.reachable_ssh_machines = lambda _asleep: []
        B.root_shell_allowed = lambda: True
        B.login_list_allowed = lambda: True
        B.MAILBOX = None
        server = ThreadingHTTPServer(("127.0.0.1", 0), B.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            results = []
            for path in ("/unlock/status", "/capabilities"):
                req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}{path}",
                                             headers={"X-Aiza-Unlock-Key": "synthetic-browser-key"})
                with urllib.request.urlopen(req, timeout=10) as resp:
                    results.append(json.loads(resp.read()))
            self.assertNotIn("generation", results[0])
            self.assertTrue(results[0]["unlocked"])
            self.assertNotIn("generation", results[1]["unlock"])
            self.assertEqual([item[0] for item in calls], ["status", "status"])
            self.assertEqual([item[2] for item in calls], ["synthetic-browser-key"] * 2)
        finally:
            server.shutdown()
            server.server_close()
            for name, value in old.items():
                setattr(B, name, value)

    def test_root_auto_denial_needs_verified_transcript_source(self):
        row = {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "synthetic-tool", "is_error": True,
             "content": "denied by the Claude Code auto mode"}]}}
        raw = (json.dumps(row) + "\n").encode()
        with patch.object(B, "chat_root", return_value=True), patch.object(B, "_tool_lines_by_id", {}), \
             patch.object(B, "_auto_denied_turn", {}):
            _, untrusted = B._split_assistant_text_events(raw, "synthetic")
            _, trusted = B._split_assistant_text_events(raw, "synthetic", root_auto_denied_source=True)
        self.assertFalse(any(e.get("denied") is not None for e in untrusted))
        self.assertTrue(any(e.get("denied") is not None for e in trusted))

    def test_root_auto_denial_requires_the_selected_root_transcript_provenance(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            path = root / ".claude" / "projects" / "conversation-1.jsonl"
            path.parent.mkdir(parents=True)
            meta = {"claude_session_id": "conversation-1", "preset": "root-shell", "launch": "claude"}
            source = SimpleNamespace(st_uid=0)
            with patch.object(B, "_claude_home_for_location", return_value=root):
                self.assertTrue(B._trusted_root_auto_denied_source("root", source, path, meta))
                self.assertFalse(B._trusted_root_auto_denied_source("host", source, path, meta))
                self.assertFalse(B._trusted_root_auto_denied_source("root", SimpleNamespace(st_uid=1000), path, meta))
                self.assertFalse(B._trusted_root_auto_denied_source("root", source, path.with_name("other.jsonl"), meta))
                self.assertFalse(B._trusted_root_auto_denied_source("root", source, root / "outside.jsonl", meta))
                self.assertFalse(B._trusted_root_auto_denied_source("root", source, path, meta | {"launch": "codex"}))

    def test_touch_rejects_old_or_mismatched_generation_and_returns_the_pin(self):
        request = threading.local()
        request.window_generation = None
        for reply, pin in (({"ok": True}, None), ({"ok": True, "generation": "bad"}, None),
                           ({"ok": True, "generation": "b" * 48}, "a" * 48)):
            request.window_generation = pin
            with patch.object(B, "_REQ", request), \
                 patch.object(B, "_location_requires_unlock", return_value=True), \
                 patch.object(B, "_tier_for_location", return_value="root"), \
                 patch.object(B, "_unlockd_call", return_value=reply):
                with self.assertRaises(B.UnlockRequired):
                    B.require_unlock_if_outside_sandbox("root")
        request.window_generation = None
        with patch.object(B, "_REQ", request), \
             patch.object(B, "_location_requires_unlock", return_value=True), \
             patch.object(B, "_tier_for_location", return_value="root"), \
             patch.object(B, "_unlockd_call", return_value={"ok": True, "generation": "a" * 48}):
            self.assertEqual(B.require_unlock_if_outside_sandbox("root"), "a" * 48)
            self.assertEqual(request.window_generation, "a" * 48)

    def test_explicit_no_touch_paths_return_no_generation(self):
        request = threading.local()
        request.window_generation = None
        request.share_waived = True
        with patch.object(B, "_REQ", request), patch.object(B, "_location_requires_unlock", return_value=False), \
             patch.object(B, "_unlockd_call") as unlockd:
            self.assertIsNone(B.require_unlock_if_outside_sandbox("container"))
            unlockd.assert_not_called()

    def test_invalid_window_generations_are_refused_before_io(self):
        from test_ask_hook import load_hook
        from test_chat_relay import R
        hook = load_hook()
        with patch.object(B, "_unlockd_call") as daemon, patch.object(hook, "open_session_dir") as session, \
             patch("socket.socket") as sock:
            for bad in ("", "a" * 47, "a" * 49, "A" * 48, "z" * 48, "あ" * 48, 42, []):
                self.assertFalse(B._window_still_authorized("root", bad))
                self.assertFalse(hook.root_window_open("/unused", generation=bad))
                self.assertFalse(R.window_open("fixture", generation=bad))
                if RESUME:          # the site's own (ext/site): not in the public repository
                    self.assertFalse(RESUME._root_generation_open("fixture", bad))
            daemon.assert_not_called()
            session.assert_not_called()
            sock.assert_not_called()

    def test_authz_requires_the_same_generation_and_a_live_expiry(self):
        live = {"ok": True, "generation": "a" * 48, "expires_at": time.time() + 30}
        with patch.object(B, "_unlockd_call", return_value=live):
            self.assertTrue(B._window_still_authorized("host", "a" * 48))
        for reply in ({"ok": True, "generation": "a" * 48},
                      {"ok": True, "generation": "a" * 48, "expires_at": time.time() - 1},
                      {"ok": True, "generation": "b" * 48, "expires_at": time.time() + 30}):
            with patch.object(B, "_unlockd_call", return_value=reply):
                self.assertFalse(B._window_still_authorized("host", "a" * 48))

    def test_email_chat_keeps_host_generation_out_of_fifo(self):
        sid = "abababababababab"
        with patch.object(B, "_REQ", SimpleNamespace(window_generation="host-pin")), \
             patch.object(B, "load_meta", return_value={"preset": "mail-tui", "tmux_location": "container"}), \
             patch.object(B, "spawn_kind_of", return_value="mail"), \
             patch.object(B, "_chat_open_in", return_value=123), patch.object(B.os, "close"), \
             patch.object(B, "_chat_write_fifo") as write:
            for extra in ({}, {"unlock_generation": "host-pin"}):
                B.chat_write(sid, {"type": "control_response", **extra})
                self.assertEqual(json.loads(write.call_args.args[2]), {"type": "control_response"})

    def test_email_resume_accepts_only_the_current_window_generation(self):
        with patch.object(B, "load_meta", return_value={"preset": "mail-tui", "tmux_location": "container"}), \
             patch.object(B, "spawn_kind_of", return_value="mail"), \
             patch.object(B, "_window_still_authorized", side_effect=lambda tier, generation:
                          tier == "host" and generation == "email-g1"):
            self.assertTrue(B._session_read_authorized("synthetic", None, "email-g1"))
            self.assertFalse(B._session_read_authorized("synthetic", None, "email-old"))

    def test_protected_read_requires_the_exact_issuing_generation(self):
        with patch.object(B, "load_meta", return_value={"tmux_location": "host"}), \
             patch.object(B, "session_unlock_location", return_value="host"), \
             patch.object(B, "_window_still_authorized", side_effect=lambda tier, gen: tier == "host" and gen == "g1"):
            self.assertTrue(B._session_read_authorized("synthetic", None, "g1"))
            self.assertFalse(B._session_read_authorized("synthetic", None, "g2"))
            self.assertFalse(B._session_read_authorized("synthetic", None, None))

    def test_share_expiry_stops_a_reader_even_without_a_window_gate(self):
        mode = ["read"]
        with patch.object(B, "load_meta", return_value={"shared_read": ["reader"]}), \
             patch.object(B, "share_mode", side_effect=lambda _m, _v: mode[0]), \
             patch.object(B, "share_waives_window", return_value=True), \
             patch.object(B, "session_unlock_location") as location:
            self.assertTrue(B._session_read_authorized("synthetic", "reader", None))
            mode[0] = None
            self.assertFalse(B._session_read_authorized("synthetic", "reader", None))
            location.assert_not_called()

    def test_write_share_downgrade_stops_the_existing_sse_stream(self):
        mode = ["write"]
        with patch.object(B, "load_meta", return_value={"shared_with": ["reader"]}), \
             patch.object(B, "share_mode", side_effect=lambda _m, _v: mode[0]), \
             patch.object(B, "share_waives_window", return_value=True):
            self.assertTrue(B._session_read_authorized("synthetic", "reader", None, "write"))
            mode[0] = "read"
            self.assertFalse(B._session_read_authorized("synthetic", "reader", None, "write"))

    def test_slow_user_append_cannot_be_overtaken_by_an_agent_event(self):
        sid = "abababababababab"
        entered, release, second = threading.Event(), threading.Event(), threading.Event()
        published, stored = queue.Queue(), []

        def write(path, line):
            event = json.loads(line)
            if event["type"] == "user_message":
                entered.set()
                release.wait(3)
            stored.append(event["seq"])

        def reply():
            second.set()
            B.append_event(sid, {"type": "agent_output"})

        with patch.object(B, "_next_seq", {sid: 1}), patch.object(B, "_host_ids", set()), \
             patch.object(B, "session_dir", return_value=Path("/synthetic")), \
             patch.object(B, "_append_line", side_effect=write), patch.object(B, "limit_note_event"), \
             patch.object(B, "_subscribers", {sid: [published]}):
            user = threading.Thread(target=B.append_event, args=(sid, {"type": "user_message"}))
            agent = threading.Thread(target=reply)
            user.start()
            self.assertTrue(entered.wait(2))
            agent.start()
            self.assertTrue(second.wait(2))
            agent.join(.1)
            release.set()
            user.join(2)
            agent.join(2)
            self.assertEqual(stored, [1, 2])
            self.assertEqual([published.get_nowait()["seq"] for _ in stored], stored)

    def test_sse_reconnect_skips_old_rows_without_one_unlock_call_per_row(self):
        sid = "abababababababab"
        handler = object.__new__(B.Handler)
        handler.headers = {"Last-Event-ID": "32000"}
        handler.wfile = io.BytesIO()
        handler.send_response = handler.send_header = handler.end_headers = lambda *_: None
        handler._on_behalf_of = lambda: None
        rows = io.StringIO("".join(json.dumps({"seq": n, "type": "user_message"}) + "\n"
                                   for n in range(1, 32002)))
        with patch.object(B, "load_meta", return_value={}), \
             patch.object(B, "_session_read_authorized", return_value=True) as auth, \
             patch.object(B, "session_dir", return_value=Path("/synthetic")), \
             patch.object(B, "sb_exists", return_value=True), \
             patch.object(B, "sb_open", return_value=rows), \
             patch.object(B, "event_for_viewer", side_effect=lambda sid, ev, v: ev), \
             patch.object(B, "_ask_for_page", side_effect=lambda sid, ev: ev), \
             patch.object(B, "_taken_upto", side_effect=BrokenPipeError), \
             patch.object(B, "_subscribers", {}):
            handler._sse(sid, {})
        body = handler.wfile.getvalue()
        self.assertEqual(body.count(b"user_message"), 1)
        self.assertIn(b"id: 32001", body)
        self.assertLess(auth.call_count, 140)

    def test_stream_rechecks_between_replayed_events_and_after_revocation(self):
        calls = iter((True, True, False))
        handler = object.__new__(B.Handler)
        handler.headers = {}
        handler.wfile = io.BytesIO()
        handler.close_connection = False
        handler.send_response = lambda *_a, **_kw: None
        handler.send_header = lambda *_a, **_kw: None
        handler.end_headers = lambda: None
        handler._on_behalf_of = lambda: "reader"
        handler._unlock_required = lambda *_a: self.fail("stream should end after revocation")
        sid = "abababababababab"
        with patch.object(B, "load_meta", return_value={"shared_read": ["reader"]}), \
             patch.object(B, "share_mode", return_value="read"), \
             patch.object(B, "share_waives_window", return_value=True), \
             patch.object(B, "_session_read_authorized", side_effect=lambda *_a: next(calls)), \
             patch.object(B, "session_dir", return_value=type("P", (), {"__truediv__": lambda _s, _x: "/synthetic/events.jsonl"})()), \
             patch.object(B, "sb_exists", return_value=True), \
             patch.object(B, "sb_open", return_value=io.StringIO(json.dumps({"type": "synthetic", "seq": 1}) + "\n")), \
             patch.object(B, "event_for_viewer", side_effect=lambda _sid, _ask, _viewer: _ask), \
             patch.object(B, "_ask_for_page", side_effect=lambda _sid, ev: ev), \
             patch.object(B, "_taken_upto", return_value=None), \
             patch.object(B, "_subscribers", {}), \
             patch.object(B, "_subscribers_lock"):
            handler._sse(sid, {})
        body = handler.wfile.getvalue()
        self.assertEqual(body, b"")
        self.assertEqual(handler.close_connection, True)

    def test_sse_uses_its_own_read_share_to_filter_screen(self):
        handler = object.__new__(B.Handler)
        handler.headers = {}
        handler.wfile = io.BytesIO()
        handler.send_response = handler.send_header = handler.end_headers = lambda *a: None
        handler._on_behalf_of = lambda: "reader"
        with patch.object(B, "load_meta", return_value={"shared_with": ["reader"]}), \
             patch.object(B, "share_mode", return_value="read"), \
             patch.object(B, "share_waives_window", return_value=True), \
             patch.object(B, "session_dir", return_value=Path("/synthetic")), \
             patch.object(B, "sb_exists", return_value=False), patch.object(B, "_taken_upto", return_value=0), \
             patch.object(B, "queue") as qmod, patch.object(B, "_subscribers", {}):
            qmod.Empty = queue.Empty
            qmod.Queue.return_value.get.side_effect = [{"type": "screen", "screen": "secret"}, BrokenPipeError()]
            handler._sse("abababababababab", {})
        self.assertIn(b"user_taken", handler.wfile.getvalue())
        self.assertNotIn(b"screen", handler.wfile.getvalue())

    def test_share_downgrade_after_sse_entry_blocks_screen_before_stream_starts(self):
        mode = ["write"]
        q = queue.Queue()
        q.put({"type": "screen", "screen": "synthetic secret"})
        handler = object.__new__(B.Handler)
        handler.headers = {}
        handler.wfile = io.BytesIO()
        handler.close_connection = False
        handler.send_response = lambda *_a, **_kw: None
        handler.send_header = lambda *_a, **_kw: None
        handler.end_headers = lambda: mode.__setitem__(0, "read")
        handler._on_behalf_of = lambda: "reader"
        handler._unlock_required = lambda *_a: self.fail("stream should end after downgrade")
        sid = "abababababababab"
        with patch.object(B, "load_meta", return_value={"shared_with": ["reader"]}), \
             patch.object(B, "share_mode", side_effect=lambda _m, _v: mode[0]), \
             patch.object(B, "share_waives_window", return_value=True), \
             patch.object(B, "_session_read_authorized", wraps=B._session_read_authorized), \
             patch.object(B, "session_dir", return_value=Path("/synthetic")), \
             patch.object(B, "sb_exists", return_value=False), \
             patch.object(B, "queue") as qmod, \
             patch.object(B, "_subscribers", {}), patch.object(B, "_subscribers_lock"):
            qmod.Queue.return_value = q
            handler._sse(sid, {})
        self.assertEqual(mode[0], "read")
        self.assertEqual(handler.wfile.getvalue(), b"")
        self.assertTrue(handler.close_connection)

    @needs_site
    def test_root_wake_replay_checks_generation_at_the_final_handoff(self):
        entries = [
            {"text": "old unmarked request"},
            {"text": "internal relay", "source": "relay", "origin_session": "sender-valid",
             "generation_required": False},
            {"text": "forged relay label", "source": "relay", "generation_required": False},
            {"text": "current browser answer", "source": "browser", "generation_required": True, "unlock_generation": "g1"},
            {"text": "stale browser answer", "source": "browser", "generation_required": True, "unlock_generation": "old"},
            {"text": "generationless browser answer", "source": "browser", "generation_required": True},
        ]
        with patch.object(RESUME, "_root_generation_open", side_effect=lambda _u, g: g == "g1"), \
             patch.object(RESUME, "_linked_pair", side_effect=lambda _u, target, origin:
                          target == "synthetic" and origin == "sender-valid"):
            self.assertEqual(RESUME._authorized_request_texts("synthetic-user", "synthetic", entries),
                             ["internal relay", "current browser answer"])

    @needs_site
    def test_root_wake_internal_origin_must_share_the_live_pair_with_target(self):
        root_id, origin_id = "aaaaaaaaaaaaaaa1", "bbbbbbbbbbbbbbb2"
        links = {"version": 2, "pairs": {"pair": {"a": root_id, "b": origin_id,
                                                         "expires_ts": time.time() + 30}}}
        with patch("builtins.open", mock_open(read_data=json.dumps(links))):
            self.assertTrue(RESUME._linked_pair("synthetic-user", root_id, origin_id))
            self.assertFalse(RESUME._linked_pair("synthetic-user", root_id, "ccccccccccccccc3"))
        links["pairs"]["pair"]["expires_ts"] = time.time() - 1
        with patch("builtins.open", mock_open(read_data=json.dumps(links))):
            self.assertFalse(RESUME._linked_pair("synthetic-user", root_id, origin_id))


if __name__ == "__main__":
    unittest.main()
