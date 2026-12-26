"""Codex model controls keep verified state visible while the picker is loading or unavailable."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import page_harness as H
import test_page_folders as PF
from page_run import run_page
from test_page_flow import CHROME
from test_shared_search import B


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class CodexModelPageTest(unittest.TestCase):
    def page(self, state, width=420, shared=False, preset="codex-chat"):
        sessions = H.sessions({"rev": 0})
        sid = sessions[0]["id"]
        sessions[0].update(preset=preset if not shared else "codex-tui", chat=True)
        base = f"/sessions/{sid}"
        settings = {"faults": {
            "GET /sessions": [{"every": True, "body": {"sessions": sessions}}],
            f"GET {base}/cc": [{"every": True, "body": state}],
        }}
        steps = [
            ((f"window.aizaExt.app.openSession({{id:'cccccccccc01', owner:'v', preset:'codex-chat', chat:true}})"
              if shared else f"location.hash = '#{sid}'"), 2200),
            ("out.bar = !document.getElementById('cc-bar').hidden;"
             "out.model = document.querySelector('.cc-model')?.textContent || '';"
             "out.modelDisabled = document.querySelector('.cc-model')?.disabled;"
             "out.modelTitle = document.querySelector('.cc-model')?.title || '';"
             "out.status = document.querySelector('.cc-model-status')?.textContent || '';"
             "out.mode = document.querySelector('.cc-mode')?.textContent || '';"
             "out.modeDisabled = document.querySelector('.cc-mode')?.disabled;", 300),
        ]
        return run_page(PF.probe(steps), settings, PF.budget(steps), width=width)

    def protected_codex_display_page(self, *, width, response=None, status=200, owner=None):
        sessions = H.sessions({"rev": 0})
        sid = sessions[0]["id"]
        sessions[0].update(preset="root-shell", tmux_location="root", launch="codex", chat=True)
        path = f"/sessions/{sid}/codex-display"
        settings = {"faults": {
            "GET /unlock/status": [{"every": True, "body": {"ok": True, "unlocked": True,
                                   "enrolled": True, "tier": "root", "expires_at": 4102444800}}],
            "GET /sessions": [{"every": True, "body": {"sessions": sessions}}],
            f"GET {path}": [{"every": True, "status": status,
                             "body": response or {"error": "locked", "unlock_required": True, "tier": "root"}}],
        }}
        open_root = (f"window.aizaExt.app.openSession({{id:'{sid}', owner:{json.dumps(owner)}, "
                     "preset:'root-shell', tmux_location:'root', launch:'codex', chat:true})"
                     if owner is not None else f"location.hash = '#{sid}'")
        steps = [
            (open_root, 1800),
            ("out.model = document.querySelector('.cc-model')?.textContent || '';"
             "out.mode = document.querySelector('.cc-mode')?.textContent || '';"
             "out.modelDisabled = document.querySelector('.cc-model')?.disabled;"
             "out.modeDisabled = document.querySelector('.cc-mode')?.disabled;"
             "out.removeHidden = document.querySelector('.cc-remove-screen')?.hidden;"
             "out.bar = !document.getElementById('cc-bar').hidden;", 100),
        ]
        out = run_page(PF.probe(steps), settings, PF.budget(steps), width=width)
        out["displayRequests"] = [p for m, p, _ in out["log"] if m == "GET" and p.endswith("/codex-display")]
        out["ccRequests"] = [p for m, p, _ in out["log"] if p.endswith("/cc")]
        # Ignore page startup's independent passkey request before any display read.
        start = next(i for i, (m, p, _) in enumerate(out["log"]) if m == "GET" and p == path)
        out["unlockCeremonies"] = [p for _, p, _ in out["log"][start:] if "begin-assertion" in p]
        return out

    def test_root_conversation_display_is_read_only_at_phone_and_desktop_widths(self):
        for width in (390, 1280):
            with self.subTest(width=width):
                out = self.protected_codex_display_page(
                    width=width, response={"kind": "codex-display", "model": "gpt-5.2-codex", "mode": "plan"})
                self.assertEqual(out["errors"], [])
                self.assertTrue(out["bar"])
                self.assertIn("gpt-5.2-codex", out["model"])
                self.assertTrue(any(word in out["mode"] for word in ("Plan", "プラン")))
                self.assertTrue(out["modelDisabled"])
                self.assertTrue(out["modeDisabled"])
                self.assertTrue(out["removeHidden"])
                self.assertTrue(out["displayRequests"])
                self.assertEqual(out["ccRequests"], [])

    def test_display_poll_keeps_last_value_until_denied(self):
        sessions = H.sessions({"rev": 0})
        first = sessions[0]
        first.update(preset="root-shell", tmux_location="root", launch="codex", chat=True)
        path = f"/sessions/{first['id']}/codex-display"
        settings = {"faults": {
            "GET /unlock/status": [{"every": True, "body": {"ok": True, "unlocked": True,
                                    "tier": "root", "expires_at": 4102444800}}],
            "GET /sessions": [{"every": True, "body": {"sessions": sessions}}],
            f"GET {path}": [{"every": True, "body": {"kind": "codex-display",
                                                    "model": "test-current", "mode": "plan"}}],
        }}
        steps = [
            ("const orig = window.fetch; let reads = 0;"
             "window.fetch = (...args) => {"
             f"if (String(args[0]).endsWith('{path}') && ++reads > 1) "
             "return new Promise(resolve => window.denyRead = () => resolve("
             "new Response(JSON.stringify({error:'locked'}), {status:403})));"
             "return orig(...args);};"
             f"location.hash = '#{first['id']}'", 250,
             "document.querySelector('.cc-model')?.textContent.includes('test-current')"),
            ("out.initial = document.querySelector('#cc-bar').textContent;", 2400, "!!window.denyRead"),
            ("out.pending = document.querySelector('#cc-bar').textContent; window.denyRead();", 150),
            ("out.denied = document.querySelector('#cc-bar').textContent;", 50),
        ]
        for width in (390, 1280):
            with self.subTest(width=width):
                out = run_page(PF.probe(steps), settings, PF.budget(steps), width=width)
                self.assertEqual(out["errors"], [])
                self.assertIn("test-current", out["initial"])
                self.assertEqual(out["pending"], out["initial"])
                self.assertNotIn("test-current", out["denied"])

        # A lock must clear the display even before a pending read returns.
        steps[-2] = ("window.dispatchEvent(new Event('aiza-root-locked'));"
                     "out.locked = document.querySelector('#cc-bar').textContent;"
                     "window.denyRead();", 150)
        locked = run_page(PF.probe(steps), settings, PF.budget(steps), width=390)
        self.assertEqual(locked["errors"], [])
        self.assertIn("test-current", locked["initial"])
        self.assertNotIn("test-current", locked["locked"])

    def test_owner_tagged_self_root_uses_owner_route_but_foreign_owner_is_denied(self):
        own = self.protected_codex_display_page(
            width=390, owner="u",
            response={"kind": "codex-display", "model": "gpt-5.2-codex", "mode": "plan"})
        self.assertEqual(own["errors"], [])
        self.assertIn("gpt-5.2-codex", own["model"])
        self.assertTrue(any(p.endswith("/codex-display") and p.startswith("/sessions/")
                            for p in own["displayRequests"]))
        self.assertFalse(any(p.startswith("/shared/") for p in own["displayRequests"]))

        sessions = H.sessions({"rev": 0})
        sid = sessions[0]["id"]
        steps = [("window.aizaExt.app.openSession({id:'" + sid + "', owner:'other', preset:'root-shell', "
                  "tmux_location:'root', launch:'codex', chat:true})", 1500),
                 ("out.bar = !document.getElementById('cc-bar').hidden;", 100)]
        settings = {"faults": {"GET /sessions": [{"every": True, "body": {"sessions": sessions}}]}}
        foreign = run_page(PF.probe(steps), settings, PF.budget(steps), width=390)
        self.assertEqual(foreign["errors"], [])
        self.assertFalse(foreign["bar"])
        self.assertFalse(any(p.endswith("/codex-display") for _, p, _ in foreign["log"]))

    def test_missing_measurement_and_403_clear_to_unknown_without_unlock_retry(self):
        for width in (390, 1280):
            with self.subTest(width=width, status="unknown"):
                unknown = self.protected_codex_display_page(
                    width=width,
                    response={"kind": "codex-display", "model": None, "mode": None})
                self.assertEqual(unknown["errors"], [])
                self.assertIn("不明", unknown["model"])
                self.assertEqual(unknown["mode"], "🛡 不明")
                self.assertTrue(unknown["modelDisabled"])
                self.assertTrue(unknown["modeDisabled"])
            with self.subTest(width=width, status=403):
                denied = self.protected_codex_display_page(
                    width=width, status=403)
                self.assertEqual(denied["errors"], [])
                self.assertIn("不明", denied["model"])
                self.assertEqual(denied["mode"], "🛡 不明")
                # Begin with an unlocked session. Only the display poll sees expiry.
                self.assertTrue(denied["displayRequests"])
                self.assertEqual(denied["unlockCeremonies"], [])

    def test_host_shell_root_screenful_and_root_tui_never_use_display_route(self):
        for preset, place, chat in (("host-shell", "host", True),
                                    ("root-shell", "root", False),
                                    ("codex-tui", "root", False)):
            with self.subTest(preset=preset):
                sessions = H.sessions({"rev": 0})
                sid = sessions[0]["id"]
                sessions[0].update(preset=preset, tmux_location=place, launch="codex", chat=chat)
                steps = [(f"location.hash = '#{sid}'", 1400),
                         ("const bar = document.getElementById('cc-bar');"
                          "out.visible = [...bar.children].filter(el => !el.hidden && el.getClientRects().length)"
                          ".map(el => el.id || el.className);"
                          "out.legacyDisabled = [...bar.querySelectorAll('.cc-mode,.cc-model')]"
                          ".every(el => el.hidden && el.disabled);", 100)]
                settings = {"faults": {
                    "GET /sessions": [{"every": True, "body": {"sessions": sessions}}],
                    f"GET /sessions/{sid}/cc": [{"every": True, "body": {"kind": None}}],
                }}
                out = run_page(PF.probe(steps), settings, PF.budget(steps), width=390)
                self.assertEqual(out["errors"], [])
                self.assertEqual(out["visible"], ["runtime-controls-btn"])
                self.assertTrue(out["legacyDisabled"])
                self.assertFalse(any(p.endswith("/codex-display") for _, p, _ in out["log"]))

    def test_shared_codex_session_never_requests_display_or_existing_cc(self):
        sessions = H.sessions({"rev": 0})
        sid = sessions[0]["id"]
        sessions[0].update(preset="codex-tui", tmux_location="root", chat=False)
        steps = [
            ("window.aizaExt.app.openSession({id:'cccccccccc01', owner:'v', preset:'codex-tui', chat:false, tmux_location:'root'})", 1500),
            ("out.bar = !document.getElementById('cc-bar').hidden;", 100),
        ]
        settings = {"faults": {"GET /sessions": [{"every": True, "body": {"sessions": sessions}}]}}
        out = run_page(PF.probe(steps), settings, PF.budget(steps), width=390)
        self.assertEqual(out["errors"], [])
        self.assertFalse(out["bar"])
        self.assertFalse(any(p.endswith(("/codex-display", "/cc")) for _, p, _ in out["log"]))

    def test_late_display_reply_from_previous_session_is_discarded(self):
        sessions = H.sessions({"rev": 0})
        first, second = sessions[0], sessions[1]
        first.update(preset="root-shell", tmux_location="root", launch="codex", chat=True)
        second.update(preset="root-shell", tmux_location="root", launch="codex", chat=True)
        path_a = f"/sessions/{first['id']}/codex-display"
        path_b = f"/sessions/{second['id']}/codex-display"
        steps = [
            ("const original = window.fetch; window.fetch = (...args) => {"
             f"if (String(args[0]).endsWith('{path_a}')) return original(...args).then(r => new Promise(resolve => window.releaseA = () => resolve(r)));"
             "return original(...args);};"
             f"window.aizaExt.app.openSession({{id:'{first['id']}', owner:'u', preset:'root-shell', tmux_location:'root', launch:'codex', chat:true}})", 200, "!!window.releaseA"),
            (f"window.aizaExt.app.openSession({{id:'{second['id']}', preset:'root-shell', tmux_location:'root', launch:'codex', chat:true}});"
             "out.released=!!window.releaseA; window.releaseA()", 1600),
            ("out.model = document.querySelector('.cc-model')?.textContent || '';", 100),
        ]
        settings = {"faults": {
            "GET /sessions": [{"every": True, "body": {"sessions": sessions}}],
            f"GET {path_a}": [{"body": {"kind": "codex-display", "model": "old-thread-model", "mode": "default"}}],
            f"GET {path_b}": [{"every": True, "body": {"kind": "codex-display", "model": "current-thread-model", "mode": "plan"}}],
        }}
        out = run_page(PF.probe(steps), settings, PF.budget(steps), width=390)
        self.assertEqual(out["errors"], [])
        self.assertTrue(out["released"])
        self.assertIn("current-thread-model", out["model"])
        self.assertNotIn("old-thread-model", out["model"])
        self.assertFalse(any(p.endswith("/cc") for _, p, _ in out["log"]))

    def test_email_initial_confirmed_and_unknown_models_have_distinct_display(self):
        initial = self.page({"kind": "chat", "model": "default", "default_model": "claude-opus-5-5",
                             "model_initial": True, "model_change": "ready", "models": []}, preset="mail-tui")
        self.assertEqual(initial["errors"], [])
        self.assertIn("既定", initial["model"])
        self.assertIn("Opus", initial["model"])
        self.assertIn("ⓘ", initial["model"])
        self.assertIn("初回", initial["modelTitle"])

        confirmed = self.page({"kind": "chat", "model": "claude-sonnet-5-5",
                               "model_change": "ready", "models": []}, preset="mail-tui")
        self.assertEqual(confirmed["errors"], [])
        self.assertIn("Sonnet", confirmed["model"])
        self.assertNotIn("不明", confirmed["model"])

        unknown = self.page({"kind": "chat", "model": None, "model_unknown": True,
                             "model_change": "ready", "models": []}, preset="mail-tui")
        self.assertEqual(unknown["errors"], [])
        self.assertIn("不明", unknown["model"])
        self.assertIn("ⓘ", unknown["model"])
        self.assertIn("確認できない", unknown["modelTitle"])

    def test_another_version_than_picked_is_shown_and_asked_for_again(self):
        sessions = H.sessions({"rev": 0})
        sid = sessions[0]["id"]
        sessions[0].update(preset="mail-tui", chat=True)
        path = f"/sessions/{sid}/cc"
        base = {"kind": "chat", "model_change": "ready", "modes": [],
                "models": ["default", "claude-opus-5-6", "claude-sonnet-5-6"]}
        settings = {"faults": {
            "GET /sessions": [{"every": True, "body": {"sessions": sessions}}],
            f"GET {path}": [{"every": True, "body": dict(base, model="claude-opus-5-5", claude_old=True, model_mismatch={
                "asked": "claude-opus-5-6", "got": "claude-opus-5-5"})}],
            f"POST {path}": [{"every": True, "body": dict(base, model="claude-opus-5-6")}],
        }}
        steps = [
            ("const orig = window.fetch; window.fetch = (...a) => { if (a[1]?.method === 'POST' && "
             "String(a[0]).endsWith('/cc')) out.posted = a[1].body; return orig(...a); };"
             f"location.hash = '#{sid}'", 1500),
            ("const b = document.querySelector('.cc-model-retry');"
             "out.status = document.querySelector('.cc-model-status').textContent;"
             "out.shown = !b.hidden && !b.disabled; b.click();", 200),
        ]
        out = run_page(PF.probe(steps), settings, PF.budget(steps), width=390)
        self.assertEqual(out["errors"], [])
        self.assertIn("Opus 5.6 を選びましたが、Opus 5.5 のままです", out["status"])
        self.assertIn("古い版の Claude Code", out["status"])
        self.assertTrue(out["shown"])
        self.assertEqual(json.loads(out["posted"]), {"model": "claude-opus-5-6"})

    def test_email_mode_observation_is_visibly_unverified_and_read_only(self):
        observed = self.page({"kind": "chat", "model": "claude-sonnet-5-5", "model_change": "ready",
                              "mode": "plan", "mode_read_only": True, "mode_unverified": True,
                              "modes": [], "models": []}, preset="mail-tui")
        self.assertEqual(observed["errors"], [])
        self.assertIn("未検証", observed["mode"])
        self.assertIn("プラン", observed["mode"])
        self.assertTrue(observed["modeDisabled"])

        unknown = self.page({"kind": "chat", "model": None, "model_change": "ready", "model_unknown": True,
                             "mode": None, "mode_read_only": True, "modes": [], "models": []}, preset="mail-tui")
        self.assertEqual(unknown["errors"], [])
        self.assertEqual(unknown["mode"], "🛡 不明")
        self.assertTrue(unknown["modeDisabled"])

    def test_mobile_keeps_current_model_visible_while_catalogue_loads(self):
        out = self.page({"kind": "codex-chat", "model": "gpt-5.2-codex", "mode": "plan",
                         "models": [], "modes": ["default", "plan"], "model_change": "loading"})
        self.assertEqual(out["errors"], [])
        self.assertTrue(out["bar"])
        self.assertIn("5.2", out["model"])
        self.assertTrue(out["modelDisabled"])
        self.assertIn("取得中", out["status"])
        self.assertTrue(any(x in out["mode"] for x in ("プラン", "Plan")))

    def test_desktop_shows_unknown_and_unavailable_separately(self):
        out = self.page({"kind": "codex-chat", "mode": None, "models": [], "modes": [],
                         "model_change": "unavailable"}, width=1280)
        self.assertEqual(out["errors"], [])
        self.assertTrue(out["bar"])
        self.assertIn("不明", out["model"])
        self.assertTrue(out["modelDisabled"])
        self.assertIn("利用できません", out["status"])

    def test_screenful_codex_shows_verified_controls_read_only_when_api_is_missing(self):
        out = self.page({"kind": "codex-tui", "model": "gpt-5.2-codex", "mode": "plan",
                         "models": [], "modes": [], "model_change": "unavailable", "model_hint": "tui"},
                        width=1280, preset="codex-tui")
        self.assertEqual(out["errors"], [])
        self.assertTrue(out["bar"])
        self.assertIn("5.2", out["model"])
        self.assertTrue(out["modelDisabled"])
        self.assertTrue(any(x in out["mode"] for x in ("プラン", "Plan")))
        self.assertTrue(out["modeDisabled"])
        self.assertIn("/model", out["status"])
        self.assertIn("既定", out["status"])

    def test_tui_keeps_model_after_long_tool_output_then_clears_for_new_thread(self):
        sessions = H.sessions({"rev": 0})
        sid = sessions[0]["id"]
        thread = "thread-old"
        sessions[0].update(preset="codex-tui", chat=False, codex_resume_id=thread)
        with tempfile.TemporaryDirectory() as tmp:
            current = Path(tmp) / "rollout-date-thread-old.jsonl"
            next_thread = Path(tmp) / "rollout-date-thread-new.jsonl"
            context = {"type": "turn_context", "payload": {"model": "gpt-5.2-codex"}}
            current.write_text(json.dumps(context) + "\n")
            tool = {"type": "response_item", "payload": {"type": "function_call_output", "output": "x" * (1024 * 1024)}}
            with patch.multiple(B, load_meta=lambda _: sessions[0], cc_kind=lambda *_: "codex-tui",
                                _codex_rollout_of=lambda *_: str(current), _codex_conv_of=lambda _: thread):
                initial = B.cc_state(sid)
                with current.open("a") as f:
                    f.write(json.dumps(tool) + "\n")
                after_tool = B.cc_state(sid)
                thread = "thread-new"
                stale_scan = B.cc_state(sid)
                next_thread.write_text(json.dumps(tool) + "\n")
                current = next_thread
                switched = B.cc_state(sid)
        self.assertEqual(after_tool["model"], initial["model"])
        self.assertIsNone(stale_scan["model"])
        self.assertIsNone(switched["model"])

        base = f"/sessions/{sid}"
        settings = {"gets": {"/probe-long-tool": {}, "/probe-new-thread": {}}, "faults": {
            "GET /sessions": [{"every": True, "body": {"sessions": sessions}}],
            f"GET {base}/cc": [{"body": initial},
                              {"body": after_tool, "after": "GET /probe-long-tool"},
                              {"body": stale_scan, "after": "GET /probe-new-thread"},
                              {"body": switched, "every": True}],
        }}
        reads = f"performance.getEntriesByType('resource').filter(e => e.name.endsWith('{base}/cc')).length"
        steps = [
            (f"location.hash = '#{sid}'", 1000, f"{reads} >= 1"),
            ("out.before = document.querySelector('.cc-model').textContent;"
             "fetch('/agents/api/probe-long-tool')", 100, f"{reads} >= 2"),
            ("out.long = document.querySelector('.cc-model').textContent;"
             "fetch('/agents/api/probe-new-thread')", 100,
             "document.querySelector('.cc-model').textContent.includes('不明')"),
            ("out.switched = document.querySelector('.cc-model').textContent;", 100),
        ]
        out = run_page(PF.probe(steps), settings, PF.budget(steps), width=420)
        self.assertNotIn("unfinished", out, out)
        self.assertNotIn("thrown", out, out)
        self.assertEqual(out["errors"], [])
        self.assertIn("5.2", out["before"])
        self.assertEqual(out["long"], out["before"])
        self.assertIn("不明", out["switched"])
        self.assertNotIn("5.2", out["switched"])

    def screenful_switch(self, response, thread="thread-1"):
        sessions = H.sessions({"rev": 0})
        sid = sessions[0]["id"]
        sessions[0].update(preset="codex-tui", chat=False, label="Screenful Codex", codex_resume_id=thread)
        base = f"/sessions/{sid}"
        steps = [
            (f"location.hash = '#{sid}'", 2200),
            ("const b = document.querySelector('.cc-remove-screen');"
             "out.label = b.textContent; out.hidden = b.hidden; out.disabled = b.disabled;"
             "out.hint = document.querySelector('.cc-model-status').textContent; b.click()", 900),
            ("out.chatLabel = document.getElementById('chat-label').textContent;"
             "out.session = window.__aizaSession();"
             "out.model = document.querySelector('.cc-model').textContent;"
             "out.toast = [...document.querySelectorAll('.aiza-toast')].map(e => e.textContent).join(' ')", 100),
        ]
        settings = {"faults": {
            "GET /sessions": [{"every": True, "body": {"sessions": sessions}}],
            f"GET {base}/cc": [{"every": True, "body": {"kind": "codex-tui", "model": "gpt-5.2-codex",
                         "models": [], "modes": [], "model_change": "unavailable", "model_hint": "tui"}}],
            f"POST {base}/switch": [response],
        }}
        out = run_page(PF.probe(steps), settings, PF.budget(steps), width=420)
        self.assertNotIn("thrown", out, out)
        self.assertNotIn("unfinished", out, out)
        self.assertEqual(out["errors"], [])
        posts = [body for method, path, body in out["log"] if method == "POST" and path == f"{base}/switch"]
        return sid, out, posts

    def test_screenful_codex_offers_existing_same_thread_screen_switch(self):
        sid = H.sessions({"rev": 0})[0]["id"]
        response = {"body": {"id": sid, "preset": "codex-chat", "chat": True,
                             "codex_resume_id": "thread-1", "label": "Same conversation without screen"}}
        _, out, posts = self.screenful_switch(response)
        self.assertEqual(out["label"], "画面を外して変更")
        self.assertFalse(out["hidden"])
        self.assertFalse(out["disabled"])
        self.assertEqual(out["session"], sid)
        self.assertIn("Same conversation without screen", out["chatLabel"])
        self.assertEqual(posts, [{"to": "chat"}])
        self.assertNotIn("切り替えられませんでした", out["toast"])

    def test_screenful_codex_without_thread_disables_switch_without_hiding_model(self):
        _, out, posts = self.screenful_switch({"status": 400, "body": {"error": "missing thread"}}, thread=None)
        self.assertFalse(out["hidden"])
        self.assertTrue(out["disabled"])
        self.assertIn("会話 ID", out["hint"])
        self.assertIn("5.2", out["model"])
        self.assertEqual(posts, [])

    def test_screenful_codex_rejection_and_failure_keep_model_and_show_notification(self):
        for status, why in ((403, "切替を拒否しました"), (500, "切替に失敗しました")):
            with self.subTest(status=status):
                sid, out, posts = self.screenful_switch({"status": status, "body": {"error": why}})
                self.assertEqual(posts, [{"to": "chat"}])
                self.assertEqual(out["session"], sid)
                self.assertIn("Screenful Codex", out["chatLabel"])
                self.assertIn("5.2", out["model"])
                self.assertIn(why, out["toast"])

    def test_screenful_codex_unconfirmed_response_does_not_open_another_session(self):
        sid, out, posts = self.screenful_switch({"body": {"id": "aaaaaaaaaa99", "preset": "codex-tui"}})
        self.assertEqual(posts, [{"to": "chat"}])
        self.assertEqual(out["session"], sid)
        self.assertIn("5.2", out["model"])
        self.assertIn("画面の切り替えを確認できませんでした", out["toast"])

    def test_failed_switch_is_visible_but_does_not_claim_success(self):
        out = self.page({"kind": "codex-chat", "model": "gpt-5.2-codex", "mode": "default",
                         "models": ["gpt-5.2-codex"], "modes": ["default", "plan"],
                         "model_change": "failed"})
        self.assertEqual(out["errors"], [])
        self.assertTrue(out["bar"])
        self.assertIn("5.2", out["model"])
        self.assertIn("失敗", out["status"])

    def test_model_selection_stays_old_until_the_success_state_arrives(self):
        sessions = H.sessions({"rev": 0})
        sid = sessions[0]["id"]
        sessions[0].update(preset="codex-chat", chat=True)
        base = f"/sessions/{sid}"
        available = {"kind": "codex-chat", "model": "m1", "default_model": "m1", "mode": "default",
                     "models": ["m1", "m2"], "model_names": {"m1": "Model One", "m2": "Model Two"},
                     "modes": ["default", "plan"], "model_change": "available"}
        pending = dict(available, model_change="pending", pending_model="m2")
        confirmed = dict(available, model="m2")
        confirm_path = "/probe-model-confirmed"
        settings = {"gets": {confirm_path: {}}, "faults": {
            "GET /sessions": [{"every": True, "body": {"sessions": sessions}}],
            f"GET {base}/cc": [
                {"body": available},
                {"body": pending, "after": f"POST {base}/cc"},
                {"body": confirmed, "after": f"GET {confirm_path}", "every": True},
            ],
            f"POST {base}/cc": [{"body": pending}],
        }}
        button = "document.querySelector('.cc-model')"
        option = "[...document.querySelectorAll('.cc-opt')].find(b => b.querySelector('.cc-id')?.textContent === 'm2')"
        steps = [
            (f"location.hash = '#{sid}'", 0, f"{button}?.textContent.includes('Model One') && !{button}.disabled"),
            (f"{button}.click()", 0, option),
            (f"{option}.click()", 0, "document.querySelector('.cc-model-status').textContent.includes('確認中')"
             " && !document.querySelector('.cc-mode').disabled"),
            (f"out.pendingModel = {button}.textContent; fetch('/agents/api{confirm_path}')", 0,
             f"{button}.textContent.includes('Model Two') && !{button}.disabled"),
            (f"out.confirmedModel = {button}.textContent", 100),
        ]
        out = run_page(PF.probe(steps), settings, PF.budget(steps), width=420)
        self.assertNotIn("thrown", out, out)
        self.assertNotIn("unfinished", out, out)
        self.assertEqual(out["errors"], [])
        self.assertIn("Model One", out["pendingModel"])
        self.assertIn("Model Two", out["confirmedModel"])
        self.assertEqual([b for m, p, b in out["log"] if m == "POST" and p == f"{base}/cc"], [{"model": "m2"}])

    def test_mail_codex_resumes_only_after_explicit_confirmation_and_unlock(self):
        sessions = H.sessions({"rev": 0})
        sid = sessions[0]["id"]
        thread = "019a0000-0000-7000-8000-000000000000"
        selected = {"resume": thread, "generation": "1" * 64}
        sessions[0].update(preset="mail-shell", tmux_location="host", launch="codex",
                           stopped=True, alive=False, mail_codex_resume=selected)
        route = f"/sessions/{sid}/mail-codex-resume"
        started = dict(sessions[0], label="Same Codex conversation", alive=True, stopped=False)
        started.pop("mail_codex_resume")
        settings = {"faults": {
            "GET /sessions": [{"every": True, "body": {"sessions": sessions}}],
            f"POST {route}": [
                {"status": 403, "body": {"error": "unlock", "unlock_required": True, "tier": "host"}},
                {"status": 201, "body": started},
            ],
        }}
        dot = "document.querySelector('#chat-dot.resumable')"
        steps = [
            (f"location.hash = '#{sid}'", 0, dot),
            (f"out.confirmations = []; window.confirm = s => {{out.confirmations.push(s); return false;}}; {dot}.click()",
             0, "out.confirmations.length === 1 && !document.querySelector('.aiza-pop-confirm')"),
            (f"window.confirm = s => {{out.confirmations.push(s); return true;}}; {dot}.click()", 0,
             "document.getElementById('chat-label').textContent.includes('Same Codex conversation')"),
            ("out.session = window.__aizaSession();", 100),
        ]
        out = run_page(PF.probe(steps), settings, PF.budget(steps), width=420)
        self.assertNotIn("unfinished", out, out)
        self.assertNotIn("thrown", out, out)
        self.assertEqual(out["errors"], [])
        self.assertEqual(out["session"], sid)
        self.assertEqual(len(out["confirmations"]), 2)
        self.assertTrue(all(thread in text for text in out["confirmations"]))
        posts = [(path, body) for method, path, body in out["log"] if method == "POST"]
        requests = [body for path, body in posts if path == route]
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0], requests[1])
        self.assertEqual({k: requests[0][k] for k in selected}, selected)
        resume_steps = [path for path, _ in posts if path == route or path.startswith("/unlock/")]
        first = resume_steps.index(route)
        self.assertEqual(resume_steps[first:first + 4],
                         [route, "/unlock/begin-assertion", "/unlock/finish-assertion", route])
        self.assertFalse(any(path == "/sessions" or path.endswith("/messages") for path, _ in posts))

    def test_legacy_mail_codex_keeps_the_draft_and_only_resumes_manually(self):
        sessions = H.sessions({"rev": 0})
        sid = sessions[0]["id"]
        selected = {"resume": "019a0000-0000-7000-8000-000000000000", "generation": "1" * 64}
        sessions[0].update(preset="mail-shell", tmux_location="host", launch="codex",
                           stopped=True, alive=False, mail_codex_resume=selected)
        stale = dict(sessions[0])
        stale.pop("mail_codex_resume")
        route = f"/sessions/{sid}/mail-codex-resume"
        started = dict(stale, alive=True, stopped=False, created_ts=stale["created_ts"] + 1)
        settings = {"faults": {
            "GET /sessions": [{"every": True, "body": {"sessions": sessions}}],
            f"POST {route}": [{"status": 201, "body": started}],
        }}
        steps = [
            (f"window.aizaExt.app.openSession({json.dumps(stale)}); window.aizaExt.app.refreshSessions()", 400),
            ("out.ready = !!document.querySelector('#chat-dot.resumable');"
             "document.getElementById('text').value='draft'; document.getElementById('run-btn').click()", 800),
            ("out.draft = document.getElementById('text').value;"
             "window.confirm = () => true; document.querySelector('#chat-dot.resumable').click()", 900),
        ]
        out = run_page(PF.probe(steps), settings, PF.budget(steps), width=420)
        self.assertTrue(out.get("ready"), out)
        self.assertEqual(out["draft"], "draft")
        posts = [(path, body) for method, path, body in out["log"] if method == "POST"
                 and path in (route, "/sessions", f"/sessions/{sid}/messages")]
        self.assertEqual([p for p, _ in posts], [route], out)
        self.assertEqual({k: posts[0][1][k] for k in selected}, selected)

    def test_bound_mail_codex_follows_the_state_api_with_its_run_token(self):
        sessions = H.sessions({"rev": 0})
        sid = sessions[0]["id"]
        route = f"/sessions/{sid}/mail-codex-state"
        messages = f"/sessions/{sid}/messages"
        token = "a" * 64
        sessions[0].update(preset="mail-shell", tmux_location="host", launch="codex",
                           stopped=True, alive=False, mail_codex_lifecycle=True)
        live = [dict(sessions[0], stopped=False, alive=True, mail_codex_lifecycle=False), *sessions[1:]]
        settings = {"faults": {
            "GET /sessions": [{"every": True, "body": {"sessions": sessions}}],
            f"POST {route}": [{"body": {"ok": True, "mail_run": token}}],
            f"POST {messages}": [{"status": 202, "body": {"ok": True}}],
        }}
        steps = [
            (f"window.aizaExt.app.openSession({json.dumps(sessions[0])}); window.aizaExt.app.refreshSessions()", 300),
            (f"const real = window.fetch; window.fetch = (path, ...args) => "
             f"String(path).split('?')[0].endsWith('/agents/api/sessions') && out.resumed"
             f" ? Promise.resolve(new Response({json.dumps(json.dumps({'sessions': live}))}))"
             f" : real(path, ...args).then(r => {{ if (String(path).endsWith('{route}') && r.ok) out.resumed = true; return r; }});"
             "document.getElementById('text').value='draft'; document.getElementById('run-btn').click()", 1500),
        ]
        out = run_page(PF.probe(steps), settings, PF.budget(steps), width=420)
        self.assertNotIn("unfinished", out, out)
        self.assertEqual(out["errors"], [])
        posts = [(path, body) for method, path, body in out["log"] if method == "POST" and path in (route, messages)]
        self.assertEqual([p for p, _ in posts], [route, messages], out)
        self.assertEqual(posts[0][1], {"action": "resume"})
        self.assertEqual({k: posts[1][1][k] for k in ("wait_ready", "text", "mail_run")},
                         {"wait_ready": True, "text": "draft", "mail_run": token})

    def test_protected_claude_permission_mode_is_read_only(self):
        for preset, location, mode, word in (
            ("mail-tui", "host", None, "不明"),
        ):
            with self.subTest(preset=preset):
                sessions = H.sessions({"rev": 0})
                sid = sessions[0]["id"]
                sessions[0].update(preset=preset, tmux_location=location, launch="claude", chat=True)
                base = f"/sessions/{sid}"
                settings = {"faults": {
                    "GET /sessions": [{"every": True, "body": {"sessions": sessions}}],
                    f"GET {base}/cc": [{"every": True, "body": {"kind": "chat", "mode": mode,
                                          "mode_read_only": True, "modes": [], "models": []}}],
                }}
                button = "document.querySelector('.cc-mode')"
                steps = [
                    (f"location.hash = '#{sid}'", 0, f"{button} && !{button}.closest('[hidden]')"),
                    (f"out.text = {button}.textContent; out.title = {button}.title;"
                     f"out.disabled = {button}.disabled; {button}.click()", 100),
                    ("out.picker = !!document.querySelector('.aiza-pop-cc-menu');"
                     "out.modelHidden = document.querySelector('.cc-model').hidden", 100),
                ]
                out = run_page(PF.probe(steps), settings, PF.budget(steps), width=420)
                self.assertNotIn("thrown", out, out)
                self.assertNotIn("unfinished", out, out)
                self.assertEqual(out["errors"], [])
                self.assertIn("🛡", out["text"])
                self.assertIn(word, out["text"])
                self.assertIn("表示のみ", out["title"])
                self.assertNotIn("▾", out["text"])
                self.assertTrue(out["disabled"])
                self.assertFalse(out["picker"])
                self.assertTrue(out["modelHidden"])
                self.assertFalse(any(method == "POST" and path == f"{base}/cc" for method, path, _ in out["log"]))

    def test_shared_session_does_not_show_owner_controls(self):
        out = self.page({"kind": "codex-chat", "model": "gpt-5.2-codex", "models": ["gpt-5.2-codex"],
                         "model_change": "available"}, shared=True)
        self.assertEqual(out["errors"], [])
        self.assertFalse(out["bar"])


if __name__ == "__main__":
    unittest.main()
