"""Owner-only, read-only Codex status for root conversations."""
import http.client
import json
from http.server import ThreadingHTTPServer
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from test_shared_search import load_backend

B = load_backend()


class CodexDisplayTest(unittest.TestCase):
    sid = "aaaaaaaaaa01"

    def setUp(self):
        self.meta = {"id": self.sid, "preset": "root-shell", "launch": "codex", "tmux_location": "root"}
        self.window = {"ok": True, "unlocked": True, "tier": "root", "expires_at": 2000000000}
        self.snapshot_calls = []

        def snapshot(tier):
            self.snapshot_calls.append(tier)
            return {"tier": tier, "generation": "synthetic-generation",
                    "expires_at": self.window["expires_at"]}

        self.patches = patch.multiple(
            B, create=True,
            _root_cli_ok=lambda _key: False,
            load_meta=lambda sid: self.meta if sid == self.sid else None,
            spawn_kind_of=lambda _sid: self.meta.get("tmux_location"),
            _unlock_window_snapshot=snapshot,
            _window_still_authorized=lambda tier, generation: (
                tier == self.meta.get("tmux_location") and generation == "synthetic-generation"),
            _has_browser_unlock_key=lambda: getattr(B._REQ, "unlock_key", "") == "root-window",
            chat_is=lambda sid: sid == self.sid,
            chat_root=lambda sid: Path("/synthetic/root-chat") if sid == self.sid else None,
            _codex_conv_of=lambda _sid: "019a0000-0000-7000-8000-000000000001",
        )
        self.patches.start()
        self.addCleanup(self.patches.stop)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), B.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05})
        self.thread.start()
        self.addCleanup(self._stop_server)

    def _stop_server(self):
        self.server.shutdown()
        self.thread.join(3)
        self.server.server_close()

    def get(self, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            conn.request("GET", f"/sessions/{self.sid}/codex-display", headers=headers or {})
            response = conn.getresponse()
            return response.status, response.getheaders(), json.loads(response.read())
        finally:
            conn.close()

    def test_root_live_observation_is_owner_only_and_uncached(self):
        observation = {"thread": "019a0000-0000-7000-8000-000000000001",
                       "control_generation": "a" * 48,
                       "model": "gpt-5.2-codex", "mode": "plan"}
        with patch.object(B, "_root_codex_exchange", return_value=observation):
            status, headers, body = self.get({"X-Aiza-Unlock-Key": "root-window"})
        self.assertEqual(status, 200)
        self.assertEqual(body, {"kind": "codex-display", "model": "gpt-5.2-codex", "mode": "plan"})
        h = {k.lower(): v for k, v in headers}
        self.assertIn("no-store", h["cache-control"])
        self.assertEqual(h["pragma"], "no-cache")
        self.assertEqual(self.snapshot_calls, ["root", "root"])

    def test_missing_browser_window_and_shared_request_are_denied(self):
        status, _headers, body = self.get()
        self.assertEqual(status, 403)
        self.assertNotIn("model", body)
        status, _headers, body = self.get({"X-Aiza-Unlock-Key": "root-window",
                                           "X-Aiza-On-Behalf-Of": "synthetic-collaborator"})
        self.assertEqual(status, 403)
        self.assertNotIn("model", body)
        status, _headers, body = self.get({"X-Aiza-Unlock-Key": "root-window",
                                           "X-Aiza-Via": "session-ref"})
        self.assertEqual(status, 403)
        self.assertNotIn("model", body)

    def test_unknown_observation_stays_null_and_window_change_discards_values(self):
        with patch.object(B, "_root_codex_exchange", return_value=None):
            status, _headers, body = self.get({"X-Aiza-Unlock-Key": "root-window"})
        self.assertEqual(status, 200)
        self.assertEqual(body, {"kind": "codex-display", "model": None, "mode": None})

        seen = []
        def changing(tier):
            seen.append(tier)
            return {"tier": tier, "generation": "g1" if len(seen) == 1 else "g2",
                    "expires_at": self.window["expires_at"]}
        with patch.object(B, "_unlock_window_snapshot", side_effect=changing, create=True), \
             patch.object(B, "_window_still_authorized", side_effect=lambda tier, gen: tier == "root" and gen in ("g1", "g2")):
            status, _headers, body = self.get({"X-Aiza-Unlock-Key": "root-window"})
        self.assertEqual(status, 200)
        self.assertEqual(body, {"kind": "codex-display", "model": None, "mode": None})
        self.assertEqual(seen, ["root", "root"])

    def test_missing_generation_reader_fails_closed(self):
        with patch.object(B, "_unlock_window_snapshot", None, create=True):
            status, _headers, body = self.get({"X-Aiza-Unlock-Key": "root-window"})
        self.assertEqual(status, 403)
        self.assertNotIn("model", body)

    def test_window_snapshot_requires_non_extending_generation_authz(self):
        self.patches.stop()
        calls = []
        replies = {
            "window-snapshot": {"ok": True, "unlocked": True, "tier": "root",
                       "expires_at": 2000000000, "generation": "d" * 48},
            "authz": {"ok": True, "authorized": True, "generation": "d" * 48, "expires_at": 2000000000},
        }
        def call(verb, **fields):
            calls.append((verb, fields))
            return replies[verb]
        with patch.object(B, "_unlockd_call", side_effect=call), \
             patch.object(B, "_has_browser_unlock_key", return_value=True):
            snapshot = B._unlock_window_snapshot("root")
        self.assertEqual(snapshot, {"tier": "root", "generation": "d" * 48,
                                    "expires_at": 2000000000})
        self.assertEqual([verb for verb, _ in calls], ["window-snapshot", "authz"])
        self.assertEqual(calls[1][1], {"tier": "root", "generation": "d" * 48})

    def test_public_unlock_status_never_returns_internal_generation(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            with patch.object(B, "_unlockd_call", return_value={
                    "ok": True, "unlocked": True, "tier": "root", "expires_at": 2000000000,
                    "generation": "e" * 48}):
                conn.request("GET", "/unlock/status", headers={"X-Aiza-Unlock-Key": "root-window"})
                response = conn.getresponse()
                body = json.loads(response.read())
            self.assertEqual(response.status, 200)
            self.assertNotIn("generation", body)
        finally:
            conn.close()

    def test_root_http_reads_only_structured_live_manager_values(self):
        response = {"thread": "019a0000-0000-7000-8000-000000000001",
                    "control_generation": "a" * 48,
                    "model": "gpt-5.2-codex", "mode": "plan"}
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp) / "in.sock", Path(tmp) / "out.sock"]
            sockets = []
            for path in paths:
                sock = socket.socket(socket.AF_UNIX)
                sock.bind(str(path))
                sockets.append(sock)

            def management_read(sid, request):
                self.assertEqual(request["request"]["subtype"], "read_codex_display")
                self.assertNotIn("text", request)
                B._chat_line(sid, {"type": "control_response", "response": {
                    "subtype": "success", "request_id": request["request_id"],
                    "response": response}}, {})

            with patch.object(B, "chat_root", return_value=Path(tmp)), \
                 patch.object(B, "chat_write", side_effect=management_read):
                status, headers, body = self.get({"X-Aiza-Unlock-Key": "root-window"})
            for sock in sockets:
                sock.close()
        self.assertEqual(status, 200)
        self.assertEqual(body, {"kind": "codex-display", "model": "gpt-5.2-codex", "mode": "plan"})
        self.assertNotIn("thread", body)
        self.assertNotIn("control_generation", body)
        self.assertIn("no-store", dict((k.lower(), v) for k, v in headers)["cache-control"])

    def test_root_old_window_generation_is_not_displayed(self):
        with patch.object(B, "_root_codex_exchange", return_value={
                "thread": "019a0000-0000-7000-8000-000000000001",
                "control_generation": "b" * 48,
                "model": "gpt-5.2-codex", "mode": "plan"}), \
             patch.object(B, "_window_still_authorized", return_value=False):
            status, _headers, body = self.get({"X-Aiza-Unlock-Key": "root-window"})
        self.assertEqual(status, 200)
        self.assertEqual(body, {"kind": "codex-display", "model": None, "mode": None})

    def test_root_relay_replacement_during_response_discards_old_startup(self):
        response = {"thread": "019a0000-0000-7000-8000-000000000001",
                    "control_generation": "f" * 48,
                    "model": "gpt-5.2-codex", "mode": "plan"}
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp) / "in.sock", Path(tmp) / "out.sock"]
            sockets = []
            for path in paths:
                sock = socket.socket(socket.AF_UNIX); sock.bind(str(path)); sockets.append(sock)

            def restart_after_reply(sid, request):
                B._chat_line(sid, {"type": "control_response", "response": {
                    "subtype": "success", "request_id": request["request_id"],
                    "response": response}}, {})
                paths[0].unlink()
                replacement = socket.socket(socket.AF_UNIX); replacement.bind(str(paths[0]))
                sockets.append(replacement)

            with patch.object(B, "chat_root", return_value=Path(tmp)), \
                 patch.object(B, "chat_write", side_effect=restart_after_reply):
                status, _headers, body = self.get({"X-Aiza-Unlock-Key": "root-window"})
            for sock in sockets:
                sock.close()
        self.assertEqual(status, 200)
        self.assertEqual(body, {"kind": "codex-display", "model": None, "mode": None})

    def test_non_codex_and_foreign_owner_session_are_not_exposed(self):
        self.meta["launch"] = "claude"
        status, _headers, _body = self.get({"X-Aiza-Unlock-Key": "root-window"})
        self.assertEqual(status, 404)
        self.meta.update(launch="codex", owner="another-user")
        status, _headers, _body = self.get({"X-Aiza-Unlock-Key": "root-window"})
        self.assertEqual(status, 404)

    def test_host_and_screen_tui_sessions_are_not_exposed(self):
        self.meta.update(preset="host-shell", tmux_location="host")
        status, _headers, _body = self.get({"X-Aiza-Unlock-Key": "root-window"})
        self.assertEqual(status, 404)
        self.meta.update(preset="codex-tui", tmux_location="root")
        status, _headers, _body = self.get({"X-Aiza-Unlock-Key": "root-window"})
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
