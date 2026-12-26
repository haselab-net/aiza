"""Root Codex controls against the actual page and a synthetic API."""
import json
import unittest

import page_harness as H
import test_page_folders as PF
from page_run import run_page
from test_page_flow import CHROME


MENU = ".aiza-pop-cc-menu"
CONFIRM = ".aiza-pop-confirm"
OPTION = f"document.querySelector('{MENU} .cc-opt:last-of-type')"


@unittest.skipUnless(CHROME, "headless Chrome is needed")
class RootCodexControlsPageTest(unittest.TestCase):
    def setUp(self):
        self.sessions = H.sessions({"rev": 0})
        self.root = self.sessions[0]
        self.root.update(preset="root-shell", tmux_location="root", launch="codex", chat=True)
        self.sid = self.root["id"]
        self.path = f"/sessions/{self.sid}/codex-display"
        self.initial = {"kind": "codex-display", "model": "fixture-old", "mode": "default",
                        "models": ["fixture-old", "fixture-new"], "modes": ["default", "plan", "invalid"],
                        "view_id": "first-view"}

    def run_controls(self, steps, get=None, post=None, width=390):
        routes = {
            "GET /sessions": [{"every": True, "body": {"sessions": self.sessions}}],
            "GET /unlock/status": [{"every": True, "body": {"ok": True, "unlocked": True,
                                    "tier": "root", "expires_at": 4102444800}}],
            f"GET {self.path}": get or [{"body": self.initial, "every": True}],
        }
        if post:
            routes[f"POST {self.path}"] = post
        out = run_page(PF.probe(steps), {"faults": routes}, PF.budget(steps), width=width)
        self.assertNotIn("unfinished", out, out)
        self.assertNotIn("thrown", out, out)
        self.assertEqual(out["errors"], [], out)
        self.assertFalse(any(m == "POST" and p.endswith(("/cc", "/messages")) for m, p, _ in out["log"]), out)
        out["posts"] = [data for method, path, data in out["log"] if method == "POST" and path == self.path]
        return out

    def open_owner(self, *, explicit=False, ready="!document.querySelector('.cc-model').disabled"):
        code = (f"window.aizaExt.app.openSession({json.dumps(dict(self.root, owner='u'))})"
                if explicit else f"location.hash = '#{self.sid}'")
        return code, 0, f"window.__aizaSession() === '{self.sid}' && !document.querySelector('#cc-bar').hidden && {ready}"

    def test_self_owned_cancel_duplicate_menu_and_confirmed_mode(self):
        initial = dict(self.initial, mode=None)
        next_state = dict(initial, mode="plan", view_id="next-view")
        final_state = dict(next_state, model="fixture-new", view_id="final-view")
        steps = [
            self.open_owner(explicit=True),
            (f"out.beforeMode = document.querySelector('.cc-mode').textContent;"
             f"const realFetch = window.fetch; let observed = null;"
             f"window.fetch = (url, options) => {{"
             f"if (!String(url).endsWith('{self.path}')) return realFetch(url, options);"
             f"if (options?.method === 'POST') return realFetch(url, options).then(async response => {{"
             f"  if (response.ok) observed = await response.clone().json(); return response; }});"
             f"return observed ? Promise.resolve(new Response(JSON.stringify(observed))) : realFetch(url, options);"
             f"}};", 0),
            ("document.querySelector('.cc-model').click()", 0, OPTION),
            (f"document.querySelector('.cc-mode').dispatchEvent(new MouseEvent('click'));"
             f"out.menus = document.querySelectorAll('{MENU}').length; {OPTION}.click()",
             0, f"document.querySelector('{CONFIRM} .pop-cancel')"),
            (f"document.querySelector('{CONFIRM} .pop-cancel').click()", 0, f"!document.querySelector('{CONFIRM}')"),
            ("document.querySelector('.cc-mode').click()", 0, OPTION),
            (f"out.modeOptions = document.querySelectorAll('{MENU} .cc-opt').length; {OPTION}.click()",
             0, f"document.querySelector('{CONFIRM} .pop-ok')"),
            (f"document.querySelector('{CONFIRM} .pop-ok').click()", 0,
             "document.querySelector('.cc-mode').textContent.includes('プラン') && !document.querySelector('.cc-model').disabled"),
            ("document.querySelector('.cc-model').click()", 0, OPTION),
            (f"{OPTION}.click()", 0, f"document.querySelector('{CONFIRM} .pop-ok')"),
            (f"document.querySelector('{CONFIRM} .pop-ok').click()", 0,
             "document.querySelector('.cc-model').textContent.includes('fixture-new')"),
        ]
        for width in (390, 1280):
            with self.subTest(width=width):
                out = self.run_controls(steps, get=[{"body": initial, "every": True}],
                                        post=[{"body": next_state}, {"body": final_state}], width=width)
                self.assertIn("不明", out["beforeMode"])
                self.assertEqual(out["menus"], 1)
                self.assertEqual(out["modeOptions"], 2)
                self.assertEqual(out["posts"], [{"view_id": "first-view", "mode": "plan"},
                                                {"view_id": "next-view", "model": "fixture-new"}])

    def test_mode_change_without_receipt_is_not_a_permission_or_a_rejection(self):
        steps = [
            self.open_owner(),
            ("out.mode = document.querySelector('.cc-mode').textContent;"
             "out.title = document.querySelector('.cc-mode').title;"
             "document.querySelector('.cc-mode').click()", 0, OPTION),
            (f"{OPTION}.click()", 0, f"document.querySelector('{CONFIRM} .pop-ok')"),
            (f"document.querySelector('{CONFIRM} .pop-ok').click()", 0,
             "document.querySelector('.aiza-toasts')?.textContent.includes('変更を送りました')"),
            ("out.note = document.querySelector('.aiza-toasts').textContent;", 100),
        ]
        out = self.run_controls(steps, post=[{"status": 502, "body": {
            "error": "not confirmed", "control_status": "sent_unconfirmed"}}])
        self.assertIn("通常", out["mode"])
        self.assertEqual(out["title"], "Codex のモード")
        self.assertIn("反映はまだ確認できていません", out["note"])
        self.assertEqual(out["posts"], [{"view_id": "first-view", "mode": "plan"}])

    def test_409_does_not_allow_reused_view_or_resend(self):
        steps = [
            self.open_owner(),
            ("document.querySelector('.cc-model').click()", 0, OPTION),
            (f"{OPTION}.click()", 0, f"document.querySelector('{CONFIRM} .pop-ok')"),
            (f"document.querySelector('{CONFIRM} .pop-ok').click()", 0,
             "document.querySelector('.aiza-toasts').textContent.includes('stale fixture view')"),
            ("document.querySelector('.cc-model').click();", 2300),
            (f"out.disabled = document.querySelector('.cc-model').disabled;"
             f"out.menu = !!document.querySelector('{MENU}');", 0),
        ]
        out = self.run_controls(steps, post=[{"status": 409, "body": {"error": "stale fixture view"}}])
        self.assertEqual(out["posts"], [{"view_id": "first-view", "model": "fixture-new"}])
        self.assertTrue(out["disabled"])
        self.assertFalse(out["menu"])

    def test_lock_drops_pending_operation_response(self):
        next_state = dict(self.initial, model="fixture-new", view_id="next-view")
        steps = [
            self.open_owner(),
            (f"const realFetch = window.fetch; let postStarted = false;"
             f"window.fetch = (url, opts) => {{"
             f"if (!String(url).endsWith('{self.path}')) return realFetch(url, opts);"
             f"if (opts?.method === 'POST') {{ postStarted = true; window.changeSignal = opts.signal;"
             f"return realFetch(url, opts).then(response => new Promise(resolve => "
             f"window.finishChange = () => resolve(response))); }}"
             f"if (postStarted) return Promise.resolve(new Response(JSON.stringify({{error:'locked'}}), {{status:403}}));"
             f"return realFetch(url, opts); }};"
             "document.querySelector('.cc-model').click()", 0, OPTION),
            (f"{OPTION}.click()", 0, f"document.querySelector('{CONFIRM} .pop-ok')"),
            (f"document.querySelector('{CONFIRM} .pop-ok').click()", 0, "!!window.finishChange"),
            ("out.pending = document.querySelector('.cc-model').textContent;"
             "window.dispatchEvent(new CustomEvent('aiza-root-locked')); window.finishChange();", 120),
            ("out.after = document.querySelector('.cc-model').textContent;"
             "out.disabled = document.querySelector('.cc-model').disabled;"
             "out.aborted = window.changeSignal.aborted;", 0),
        ]
        out = self.run_controls(steps, post=[{"body": next_state}])
        self.assertEqual(out["posts"], [{"view_id": "first-view", "model": "fixture-new"}])
        self.assertNotIn("fixture-old", out["pending"])
        self.assertNotIn("fixture-new", out["after"])
        self.assertTrue(out["disabled"])
        self.assertTrue(out["aborted"])

    def test_missing_post_response_expires_and_resumes_reads_without_resending(self):
        changed = dict(self.initial, model="fixture-new", view_id="late-post-view")
        observed = dict(self.initial, model="fresh-reading", view_id="observation-view")
        steps = [
            self.open_owner(),
            (f"const realFetch = window.fetch, realTimeout = window.setTimeout; let postStarted = false;"
             f"window.setTimeout = (callback, delay, ...args) => {{"
             f"  if (delay === CC_ROOT_POST_WAIT) {{ window.expireChange = callback; return realTimeout(() => {{}}, delay); }}"
             f"  return realTimeout(callback, delay, ...args); }};"
             f"window.fetch = (url, opts) => {{"
             f"if (!String(url).endsWith('{self.path}')) return realFetch(url, opts);"
             f"if (opts?.method === 'POST') {{ postStarted = true; window.changeSignal = opts.signal;"
             f"return realFetch(url, opts).then(response => new Promise(resolve => "
             f"window.finishLostChange = () => resolve(response))); }}"
             f"if (postStarted) return Promise.resolve(new Response(JSON.stringify({json.dumps(observed)})));"
             f"return realFetch(url, opts); }};"
             "document.querySelector('.cc-model').click()", 0, OPTION),
            (f"{OPTION}.click()", 0, f"document.querySelector('{CONFIRM} .pop-ok')"),
            (f"out.timerBeforeApproval = !!window.expireChange; document.querySelector('{CONFIRM} .pop-ok').click();",
             0, "!!window.expireChange && !!window.finishLostChange"),
            ("window.expireChange();", 0, "document.querySelector('.cc-model').textContent.includes('fresh-reading')"),
            ("out.unconfirmed = document.querySelector('.aiza-toasts').textContent.includes('確認できません');"
             "out.aborted = window.changeSignal.aborted; window.finishLostChange();", 300),
            ("out.observed = document.querySelector('.cc-model').textContent;", 0),
        ]
        out = self.run_controls(steps, post=[{"body": changed}])
        self.assertFalse(out["timerBeforeApproval"])
        self.assertTrue(out["unconfirmed"])
        self.assertTrue(out["aborted"])
        self.assertIn("fresh-reading", out["observed"])
        self.assertEqual(out["posts"], [{"view_id": "first-view", "model": "fixture-new"}])

    def test_old_operation_read_is_dropped_after_same_session_changes(self):
        for update in ({}, {"stopped": True, "alive": False}, {"read_only": True}):
            with self.subTest(update=update):
                steps = [
                    self.open_owner(),
                    (f"const realFetch = window.fetch; let held = false;"
                     f"window.fetch = (url, opts) => {{"
                     f"if (!held && String(url).endsWith('{self.path}')) {{ held = true;"
                     f"return realFetch(url, opts).then(response => new Promise(resolve => "
                     f"window.finishOldRead = () => resolve(response))); }}"
                     f"return realFetch(url, opts); }};"
                     "document.querySelector('.cc-model').click()", 0, "!!window.finishOldRead"),
                    (f"window.aizaExt.app.openSession({json.dumps(dict(self.root, **update))});"
                     "window.finishOldRead();", 280),
                    (f"out.menu = !!document.querySelector('{MENU}');"
                     "out.disabled = document.querySelector('.cc-model').disabled;", 0),
                ]
                out = self.run_controls(steps, width=1280)
                self.assertFalse(out["menu"])
                self.assertEqual(out["posts"], [])
                if update:
                    self.assertTrue(out["disabled"])

    def test_unchanged_values_still_update_operation_availability_and_choices(self):
        old = {name: self.initial[name] for name in ("kind", "model", "mode")}
        changed = dict(self.initial, models=["fixture-other"], view_id="changed-choices")
        steps = [
            self.open_owner(ready="document.querySelector('.cc-model').textContent.includes('fixture-old')"),
            (f"out.before = document.querySelector('.cc-model').disabled;"
             f"const realFetch = window.fetch; window.rootFixture = {json.dumps(self.initial)};"
             f"window.fetch = (...args) => String(args[0]).endsWith('{self.path}') ?"
             f"Promise.resolve(new Response(JSON.stringify(window.rootFixture))) : realFetch(...args);",
             0, "!document.querySelector('.cc-model').disabled"),
            (f"out.after = document.querySelector('.cc-model').disabled;"
             f"window.rootFixture = {json.dumps(changed)};", 0, "ccNow.models.includes('fixture-other')"),
            ("out.model = document.querySelector('.cc-model').textContent;"
             "document.querySelector('.cc-model').click();", 0, OPTION),
            (f"out.option = {OPTION}.querySelector('.cc-id').textContent;", 0),
        ]
        out = self.run_controls(steps, get=[{"body": old, "every": True}])
        self.assertTrue(out["before"])
        self.assertFalse(out["after"])
        self.assertIn("fixture-old", out["model"])
        self.assertEqual(out["option"], "fixture-other")
        self.assertEqual(out["posts"], [])

    def test_root_screen_without_observation_explains_recovery(self):
        self.root.update(chat=False, codex_display_source="root-tui-observer")
        steps = [self.open_owner(ready="document.querySelector('.cc-model-status').textContent.includes('再開')"),
                 ("out.visible = document.querySelector('.cc-model-status').getClientRects().length > 0;", 50)]
        for width in (390, 1280):
            with self.subTest(width=width):
                out = self.run_controls(steps, get=[{"every": True, "body": {
                    "kind": "codex-display", "model": None, "mode": None}}], width=width)
                self.assertTrue(out["visible"])
                self.assertEqual(out["posts"], [])

    def test_observed_root_screen_is_read_only_even_with_choices(self):
        self.root.update(chat=False, codex_display_source="root-tui-observer")
        steps = [self.open_owner(ready="document.querySelector('.cc-model').textContent.includes('fixture-old')"),
                 ("out.disabled = ['.cc-model', '.cc-mode'].every(s => document.querySelector(s).disabled);"
                  "document.querySelector('.cc-mode').click(); document.querySelector('.cc-model').click();"
                  "out.menu = !!document.querySelector('.aiza-pop-cc-menu');", 100)]
        for width in (390, 1280):
            with self.subTest(width=width):
                out = self.run_controls(steps, width=width)
                self.assertTrue(out["disabled"])
                self.assertFalse(out["menu"])
                self.assertEqual(out["posts"], [])

    def test_display_only_when_operation_fields_are_missing(self):
        old = {name: self.initial[name] for name in ("kind", "model", "mode")}
        steps = [
            self.open_owner(ready="document.querySelector('.cc-model').textContent.includes('fixture-old')"),
            ("document.querySelector('.cc-model').click(); document.querySelector('.cc-mode').click();"
             f"out.menu = !!document.querySelector('{MENU}');"
             "out.disabled = document.querySelector('.cc-model').disabled && document.querySelector('.cc-mode').disabled;", 0),
        ]
        for width in (390, 1280):
            with self.subTest(width=width):
                out = self.run_controls(steps, get=[{"body": old, "every": True}], width=width)
                self.assertTrue(out["disabled"])
                self.assertFalse(out["menu"])
                self.assertEqual(out["posts"], [])

    def test_foreign_owner_cannot_open_either_menu(self):
        meta = json.dumps(dict(self.root, owner="foreign", share_mode="write"))
        steps = [
            (f"window.aizaExt.app.openSession({meta})", 300, f"window.__aizaSession() === '{self.sid}'"),
            ("document.querySelector('.cc-model').click(); document.querySelector('.cc-mode').click();"
             f"out.menu = !!document.querySelector('{MENU}');", 0),
        ]
        out = self.run_controls(steps, width=1280)
        self.assertFalse(out["menu"])
        self.assertFalse(any(p == self.path for _, p, _ in out["log"]), out)
