"""Owner root Claude mode controls through the page and synthetic HTTP."""
import json
import unittest

import page_harness as H
import test_page_folders as PF
from page_run import run_page
from test_page_flow import CHROME

MODE = "document.querySelector('.cc-mode')"
MODEL = "document.querySelector('.cc-model')"
MENU = ".aiza-pop-cc-menu"
CONFIRM = ".aiza-pop-confirm"
DANGER = f"document.querySelector('{CONFIRM} .pop-danger')"
OK = f"document.querySelector('{CONFIRM} .pop-ok')"
CANCEL = f"document.querySelector('{CONFIRM} .pop-cancel')"
MODES = ["default", "plan", "acceptEdits", "auto"]


def option(index):
    return f"document.querySelectorAll('{MENU} .cc-opt')[{index}]"


@unittest.skipUnless(CHROME, "headless Chrome is needed")
class RootClaudeModePageTest(unittest.TestCase):
    def setUp(self):
        self.sessions = H.sessions({"rev": 0})
        self.root = self.sessions[0]
        self.root.update(preset="root-shell", tmux_location="root", launch="claude", chat=True)
        self.sid = self.root["id"]
        self.path = f"/sessions/{self.sid}/claude-mode"
        self.cc_path = f"/sessions/{self.sid}/cc"
        self.state = {"kind": "claude-mode", "mode": "plan", "modes": MODES, "view_id": "first-view"}
        self.cc = {"kind": "chat", "model": "claude-opus-4", "models": ["claude-opus-4", "claude-sonnet-4"],
                   "mode": "auto", "modes": ["auto", "bypassPermissions"]}

    def page(self, steps, *, state=None, posts=None, width=390, lang="ja"):
        routes = {
            "GET /sessions": [{"body": {"sessions": self.sessions}, "every": True}],
            "GET /prefs": [{"body": {"lang": lang}, "every": True}],
            "GET /unlock/status": [{"body": {"ok": True, "unlocked": True, "tier": "root",
                                             "expires_at": 4102444800}, "every": True}],
            f"GET {self.path}": [{"body": self.state if state is None else state, "every": True}],
            f"GET {self.cc_path}": [{"body": self.cc, "every": True}],
            f"POST {self.cc_path}": [{"body": dict(self.cc, model="claude-sonnet-4")}],
        }
        if posts:
            routes[f"POST {self.path}"] = posts
        out = run_page(PF.probe(steps), {"faults": routes}, PF.budget(steps), width=width)
        self.assertNotIn("unfinished", out, out)
        self.assertNotIn("thrown", out, out)
        self.assertEqual(out["errors"], [], out)
        return out, [(path, data) for method, path, data in out["log"] if method == "POST"
                     and path.endswith(("/claude-mode", "/cc"))]

    def open(self, *, explicit=False, condition=None):
        js = (f"window.aizaExt.app.openSession({json.dumps(dict(self.root, owner='u'))})"
              if explicit else f"location.hash = '#{self.sid}'")
        return js, 0, condition or f"window.__aizaSession() === '{self.sid}' && !{MODE}.disabled && !{MODEL}.disabled"

    def test_wider_change_requires_confirmation_success_has_no_view_and_rereads(self):
        confirmed = {"kind": "claude-mode", "mode": "acceptEdits", "modes": MODES}
        refreshed = dict(confirmed, view_id="next-view")
        back_to_plan = {"kind": "claude-mode", "mode": "plan", "modes": MODES}
        observed_plan = dict(back_to_plan, view_id="last-view")
        steps = [
            self.open(explicit=True),
            (f"const upstream = window.fetch; let changes = 0;"
             f"window.fetch = (url, opts) => {{"
             f"if (!String(url).endsWith('{self.path}')) return upstream(url, opts);"
             f"if (opts?.method === 'POST') return upstream(url, opts).then(r => {{ if (r.ok) changes++; return r; }});"
             f"if (changes) {{ out.reread = true; return Promise.resolve(new Response(JSON.stringify("
             f"changes === 1 ? {json.dumps(refreshed)} : {json.dumps(observed_plan)}))); }}"
             f"return upstream(url, opts); }};"
             f"{MODE}.click()", 0, option(2)),
            (f"out.initialMode = {MODE}.textContent; out.count = document.querySelectorAll('{MENU} .cc-opt').length;"
             f"{option(2)}.click()", 0, DANGER),
            (f"out.warning = document.querySelector('{CONFIRM} .pop-text').textContent; {CANCEL}.click()", 0, f"!{MODE}.disabled"),
            (f"{MODE}.click()", 0, option(2)),
            (f"{option(2)}.click()", 0, DANGER),
            (f"{DANGER}.click()", 0, f"out.reread && !{MODE}.disabled && {MODE}.textContent.includes('編集')"),
            (f"out.model = {MODEL}.textContent; {MODE}.click()", 0, option(1)),
            (f"{option(1)}.click()", 0, OK),
            (f"{OK}.click()", 0, f"!{MODE}.disabled && {MODE}.textContent.includes('プラン')"),
        ]
        for width in (390, 1280):
            with self.subTest(width=width):
                out, writes = self.page(steps, posts=[{"body": confirmed}, {"body": back_to_plan}], width=width)
                self.assertIn("プラン", out["initialMode"])
                self.assertEqual(out["count"], 4)
                self.assertIn("確認を求めずに", out["warning"])
                self.assertIn("Opus", out["model"])
                self.assertEqual(writes, [(self.path, {"view_id": "first-view", "mode": "acceptEdits"}),
                                          (self.path, {"view_id": "next-view", "mode": "plan"})])
                self.assertTrue(all(not path.startswith("/shared/") for _, path, _ in out["log"]
                                    if path.endswith("/claude-mode")))

    def test_unknown_warns_for_each_choice_and_model_stays_on_cc(self):
        steps = [self.open()]
        for index in range(4):
            steps += [(f"{MODE}.click()", 0, option(index)),
                      (f"{option(index)}.click()", 0, DANGER),
                      (f"{CANCEL}.click()", 0, f"!{MODE}.disabled")]
        steps += [(f"{MODEL}.click()", 0, option(1)),
                  (f"{option(1)}.click()", 0, f"{MODEL}.textContent.includes('Sonnet')")]
        _, writes = self.page(steps, state=dict(self.state, mode=None))
        self.assertEqual(writes, [(self.cc_path, {"model": "claude-sonnet-4"})])

    def test_warning_is_localized_in_english_and_chinese(self):
        for lang, warning in (("en", "without asking you first"), ("zh-CN", "无需您确认")):
            with self.subTest(lang=lang):
                steps = [
                    self.open(),
                    (f"{MODE}.click()", 0, option(2)),
                    (f"{option(2)}.click()", 0, DANGER),
                    (f"out.warning = document.querySelector('{CONFIRM} .pop-text').textContent; {CANCEL}.click()", 0),
                ]
                out, writes = self.page(steps, lang=lang)
                self.assertIn(warning, out["warning"])
                self.assertEqual(writes, [])

    def test_late_picker_get_after_lock_does_not_open_menu(self):
        steps = [
            self.open(),
            (f"const upstream = window.fetch; let held = false;"
             f"window.fetch = (url, opts) => {{"
             f"if (!String(url).endsWith('{self.path}')) return upstream(url, opts);"
             f"if (!held) {{ held = true; window.getSignal = opts.signal;"
             f"return upstream(url, opts).then(r => new Promise(resolve => window.lateRead = () => resolve(r))); }}"
             f"return Promise.resolve(new Response(JSON.stringify({{error:'locked'}}), {{status:403}})); }};"
             f"{MODE}.click()", 0, "!!window.lateRead"),
            ("window.dispatchEvent(new CustomEvent('aiza-root-locked')); window.lateRead();", 120),
            (f"out.aborted = window.getSignal.aborted; out.disabled = {MODE}.disabled;"
             f"out.menu = !!document.querySelector('{MENU}');", 0),
        ]
        out, writes = self.page(steps)
        self.assertTrue(out["aborted"])
        self.assertTrue(out["disabled"])
        self.assertFalse(out["menu"])
        self.assertEqual(writes, [])

    def test_old_relay_is_read_only_even_when_cc_reports_an_operable_mode(self):
        steps = [
            self.open(condition=f"!document.querySelector('#cc-bar').hidden && !{MODEL}.disabled"),
            (f"out.mode = {MODE}.textContent; out.disabled = {MODE}.disabled;"
             f"{MODE}.dispatchEvent(new MouseEvent('click')); out.menu = !!document.querySelector('{MENU}');", 0),
        ]
        out, writes = self.page(steps, state={"kind": "claude-mode", "mode": None, "modes": []})
        self.assertTrue(out["disabled"])
        self.assertIn("不明", out["mode"])
        self.assertFalse(out["menu"])
        self.assertEqual(writes, [])

    def test_lock_or_switch_discards_late_post(self):
        for lock in (True, False):
            with self.subTest(lock=lock):
                exit_view = ("window.dispatchEvent(new CustomEvent('aiza-root-locked'));"
                             if lock else f"window.aizaExt.app.openSession({json.dumps(self.sessions[1])});")
                steps = [
                    self.open(),
                    (f"const upstream = window.fetch; let sent = false;"
                     f"window.fetch = (url, opts) => {{"
                     f"if (!String(url).endsWith('{self.path}')) return upstream(url, opts);"
                     f"if (opts?.method === 'POST') {{ sent = true; window.postSignal = opts.signal;"
                     f"return upstream(url, opts).then(r => new Promise(resolve => window.lateMode = () => resolve(r))); }}"
                     f"return sent ? Promise.resolve(new Response(JSON.stringify({{error:'locked'}}), {{status:403}})) : upstream(url, opts); }};"
                     f"{MODE}.click()", 0, option(0)),
                    (f"{option(0)}.click()", 0, DANGER),
                    (f"{DANGER}.click()", 0, "!!window.lateMode"),
                    (exit_view + "window.lateMode();", 2200),
                    (f"out.aborted = window.postSignal.aborted; out.mode = {MODE}.textContent;", 0),
                ]
                out, writes = self.page(steps, posts=[{"body": {"kind": "claude-mode", "mode": "default", "modes": MODES}}])
                self.assertTrue(out["aborted"])
                self.assertNotIn("聞く", out["mode"])
                self.assertEqual(writes, [(self.path, {"view_id": "first-view", "mode": "default"})])

    def test_shared_and_root_screen_do_not_use_claude_mode(self):
        for update in ({"owner": "foreign", "share_mode": "write"}, {"chat": False}):
            with self.subTest(update=update):
                self.root.update(update)
                steps = [(f"window.aizaExt.app.openSession({json.dumps(self.root)})", 1800,
                          f"window.__aizaSession() === '{self.sid}'")]
                out, writes = self.page(steps)
                self.assertEqual(writes, [])
                self.assertFalse(any(path.endswith("/claude-mode") for _, path, _ in out["log"]))
                for name in update:
                    self.root.pop(name)
                self.root["chat"] = True
