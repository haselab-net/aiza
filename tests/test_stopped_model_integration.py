"""Synthetic owner HTTP -> Chrome stopped-model display, no real session inputs."""
import unittest
from unittest.mock import patch
import test_codex_display as D
import page_harness as H
import test_page_folders as PF
from page_run import run_page
from test_page_flow import CHROME

class StoppedModelIntegration(unittest.TestCase):
    sid = D.CodexDisplayTest.sid
    setUp = D.CodexDisplayTest.setUp
    _stop_server = D.CodexDisplayTest._stop_server
    get = D.CodexDisplayTest.get

    def test_owner_http_and_chrome_history(self):
        B = D.B
        self.meta.update(created_ts=12345)
        headers = {"X-Aiza-Unlock-Key": "root-window"}
        with patch.object(B, "_chat_state", return_value={"gen": 1}), \
             patch.object(B, "_root_codex_exchange", return_value={"model": "test-confirmed", "mode": "plan"}), \
             patch.object(B, "_last_display_models", {}):
            self.assertEqual(self.get(headers)[2]["model"], "test-confirmed")
            self.meta.update(stopped=True, alive=False)
            status, response_headers, state = self.get(headers)
            self.assertEqual(status, 200)
            self.assertIn("no-store", dict((k.lower(), v) for k, v in response_headers)["cache-control"])
            self.assertEqual(state["model"], "test-confirmed")
            self.assertTrue(state["model_last_confirmed"])
            self.assertEqual(state["models"], [])
            self.assertEqual(state["modes"], [])
            self.assertNotIn("view_id", state)
            for extra in ({"X-Aiza-Via": "session-ref"}, {"X-Aiza-On-Behalf-Of": "synthetic-other"}):
                self.assertEqual(self.get(dict(headers, **extra))[0], 403)
            with patch.object(B, "_unlock_window_snapshot", return_value=None):
                self.assertIsNone(self.get(headers)[2]["model"])
            with patch.object(B, "_unlock_window_snapshot", return_value={"generation": "other"}):
                self.assertIsNone(self.get(headers)[2]["model"])
            with patch.object(B, "_unlock_window_snapshot", return_value={"generation": "synthetic-generation"}):
                self.assertIsNone(self.get({"X-Aiza-Unlock-Key": "other-browser"})[2]["model"])
            self.meta["created_ts"] += 1
            self.assertIsNone(self.get(headers)[2]["model"])
        if not CHROME:
            self.fail("Chrome required for integration")
        sessions = H.sessions({"rev": 0})
        sid = sessions[0]["id"]
        sessions[0].update(preset="root-shell", tmux_location="root", launch="codex",
                           chat=True, stopped=True, alive=False)
        path = f"/sessions/{sid}/codex-display"
        settings = {"faults": {
            "GET /sessions": [{"every": True, "body": {"sessions": sessions}}],
            "GET /unlock/status": [{"every": True, "body": {"ok": True, "unlocked": True,
                  "enrolled": True, "tier": "root", "expires_at": 4102444800}}],
            f"GET {path}": [{"every": True, "body": state}],
        }}
        steps = [
            (f"location.hash = '#{sid}'", 2000),
            ("out.model = document.querySelector('.cc-model')?.textContent;"
             "out.disabled = document.querySelector('.cc-model')?.disabled;"
             "window.dispatchEvent(new Event('aiza-root-locked'));"
             "out.locked = document.querySelector('.cc-model')?.textContent;", 50),
        ]
        for width in (390, 1280):
            out = run_page(PF.probe(steps), settings, PF.budget(steps), width=width)
            self.assertEqual(out.get("errors"), [])
            self.assertNotIn("thrown", out)
            self.assertIn("test-confirmed", out["model"])
            self.assertTrue("最終確認" in out["model"] or "Last confirmed" in out["model"])
            self.assertTrue(out["disabled"])
            self.assertNotIn("test-confirmed", out["locked"])
            self.assertFalse(any(m == "POST" and p.endswith("/codex-display") for m, p, _ in out["log"]))
