"""Codex quota notices in the session list, chat and task list."""
import unittest

import test_page_share as page
from page_harness import T0
from test_page_flow import CHROME


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageCodexLimitTest(unittest.TestCase):
    def test_mixed_providers_unknown_time_and_auth_error(self):
        codex, claude, auth, other = ("aaaaaaaaaa00", "aaaaaaaaaa01", "aaaaaaaaaa02", "aaaaaaaaaa03")

        def session(sid, preset, label, **fields):
            return dict(id=sid, preset=preset, label=label, alive=True, created_ts=T0,
                        tmux_location="container", **fields)

        wait = {"state": "snooze", "limit": True, "limit_known": True, "until": T0 + 7200}
        settings = {"gets": {
            "/sessions": {"sessions": [
                session(codex, "codex-chat", "Codex trial", codex_limit={"reset": None}),
                session(claude, "claude-chat", "Claude trial", task=wait),
                session(auth, "codex-chat", "Codex auth failure"),
                session(other, "claude-chat", "Other Claude trial", task=wait),
                session("aaaaaaaaaa04", "claude-chat", "Archived trial", task=wait, archived=True),
                session("aaaaaaaaaa05", "claude-chat", "Shared trial", task=wait, owner="test-owner"),
            ]},
            f"/sessions/{codex}/codex-usage": {"limit": {"reset": None}, "windows": [{"used": 100, "minutes": 300}]},
            f"/sessions/{codex}/slash": {"commands": [{"name": "usage", "src": "local"}]},
            f"/sessions/{auth}/codex-usage": {"limit": None},
        }, "faults": {
            f"GET /sessions/{auth}/events/page": [{"every": True, "body": {"events": [
                {"type": "system", "seq": 1, "ts": T0, "text": "unauthorized · 5h usage limit"}],
                "has_more": False}}],
        }}
        steps = [
            ("", 1100),
            (f"out.badges = ['{codex}', '{claude}', '{auth}'].map(id => row(id).querySelector('.limit-badge')?.textContent || '');"
             " out.claudeBar = !document.getElementById('limit-bar').hidden;"
             " out.noticeLinks = [...document.querySelectorAll('#limit-bar a')].map(a => new URL(a.href).hash);"
             f" document.querySelector('#limit-bar a[href=\"#{claude}\"]').click()", 1000),
            ("out.claudeHash = location.hash; history.back()", 900),
            ("out.afterNoticeBack = location.hash;"
             " document.querySelector('#work-views a[data-view=search]').click()", 1300),
            ("out.todo = document.querySelector('#state-results').textContent; location.hash = ''", 800),
            ("document.querySelector('#limit-bar a').click()", 1000),
            ("const n = document.getElementById('codex-chat-limit'); out.chat = !n.hidden && n.textContent;"
             " const c = document.getElementById('text'); c.value = '/u'; c.setSelectionRange(2, 2);"
             " c.dispatchEvent(new Event('input'))", 900),
            ("out.slash = document.getElementById('slash-pick').textContent;"
             " document.getElementById('text').value = '/usage'; document.getElementById('run-btn').click()", 700),
            ("out.usage = document.body.textContent.includes('300分枠で 100% 使用')", 100),
            (f"location.hash = '#{auth}'", 1100),
            ("out.authHidden = document.getElementById('codex-chat-limit').hidden;"
             " out.auth = document.body.textContent.includes('unauthorized · 5h usage limit')", 100),
        ]
        out = page.run_case(settings, steps)
        self.assertEqual(out["errors"], [])
        self.assertNotIn("thrown", out)
        self.assertIn("時刻不明", out["badges"][0])
        self.assertNotIn("Codex", out["badges"][1])
        self.assertTrue(out["badges"][1])
        self.assertEqual(out["badges"][2], "")
        self.assertTrue(out["claudeBar"])
        self.assertEqual(out["noticeLinks"], ["#" + sid for sid in (codex, claude, other)])
        self.assertEqual(out["claudeHash"], "#" + claude)
        self.assertEqual(out["afterNoticeBack"], "")
        for sid in (claude, codex):
            self.assertTrue(any(method == "GET" and path.split("?", 1)[0] == f"/sessions/{sid}/events/page"
                                for method, path, _ in out["log"]))
        self.assertIn("時刻不明", out["todo"])
        self.assertIn("時刻不明", out["chat"])
        self.assertIn("/usage", out["slash"])
        self.assertTrue(out["usage"])
        self.assertFalse(any(method == "POST" and path.endswith("/messages") for method, path, _ in out["log"]))
        self.assertTrue(out["authHidden"])
        self.assertTrue(out["auth"])
