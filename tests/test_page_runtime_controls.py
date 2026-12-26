"""Conversation settings in Chromium with a synthetic runtime-controls backend."""
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import page_harness as H
import test_page_chat as C
import test_page_folders as PF
from page_run import posted, run_page
from test_page_compose_controls import DRIVER, NODE
from test_page_flow import CHROME

SID = C.S0
NEXT = "aaaaaaaaaaf1"
PATH = f"/sessions/{SID}/runtime-controls"
BUTTON = "document.querySelector('#runtime-controls-btn')"
PANEL = "document.querySelector('.aiza-pop-runtime-controls')"
CONFIRM = "document.querySelector('.aiza-pop-confirm')"
READY = f"!{BUTTON}.hidden && {BUTTON}.offsetWidth"
# rcTurns reads the rendered history once when the picker opens.
# The settings button can be ready before its target turn is on screen.
TURNS = f"""{READY} && document.querySelector('#messages .bubble.user[data-seq="104"]')"""
OPEN = (f"setComposerResponding(false); {BUTTON}.click()", 0, f"{PANEL}?.querySelector('section')")
HELP = r"""
  window.runtimePanel = () => document.querySelector('.aiza-pop-runtime-controls');
  window.action = (name, index = 0) => runtimePanel().querySelectorAll(`[data-runtime-action="${name}"]`)[index];
  window.confirmRuntime = () => document.querySelector('.aiza-pop-confirm');
  window.acceptRuntime = () => confirmRuntime().querySelector('.pop-ok, .pop-danger').click();
  window.pickTurn = (index, seq) => {
    const select = runtimePanel().querySelectorAll('select')[index];
    select.value = String(seq);
    select.dispatchEvent(new Event('change', {bubbles: true}));
  };
"""
STATE = dict(kind="claude", pane=False, effort="low", efforts=["low", "high"], fast=None, can_fast=True,
             can_compact=True, can_new=True, can_fork=True, can_restore=False,
             context={"used": 150, "limit": 200}, view_id="first-view")
CC = dict(kind="chat", mode="default", modes=["default", "plan"], model="claude-opus-4",
          models=["claude-opus-4", "claude-sonnet-4"])
HISTORY = [
    C.ev(100, "user_message", text="My first turn"),
    C.ev(101, "agent_output", text="An answer"),
    C.ev(102, "user_message", text="Shared input", **{"from": "peer"}),
    C.ev(103, "user_message", text="Not submitted", submit=False),
    C.ev(104, "user_message", text="My latest turn"),
    C.ev(105, "agent_output", text="The conversation is idle"),
]
WORDS = {
    "ja": ("会話の設定", "使用料金", "ファイルは戻りません"),
    "en": ("Conversation settings", "usage costs", "does not restore files"),
    "zh-CN": ("对话设置", "使用费用", "不会恢复文件"),
}


@unittest.skipUnless(CHROME, "headless Chrome is needed")
class RuntimeControlsPageTest(unittest.TestCase):
    def setUp(self):
        self.sessions = H.sessions({"rev": 0})
        self.session = self.sessions[0]
        self.session.update(preset="claude-chat", tmux_location="container", alive=True)
        self.target = dict(self.session, id=NEXT, label="New conversation")
        self.sessions.append(self.target)

    def page(self, steps, *, width=390, lang="ja", state=STATE, routes=None):
        faults = {
            "GET /sessions": [{"body": {"sessions": self.sessions}, "every": True}],
            "GET /prefs": [{"body": {"lang": lang}, "every": True}],
            f"GET {PATH}": [{"body": state, "every": True}],
            f"GET /sessions/{SID}/cc": [{"body": CC, "every": True}],
            f"GET /sessions/{SID}/events/page?limit=50": [
                {"body": {"events": HISTORY, "has_more": False}, "every": True},
            ],
            "GET /unlock/status": [
                {"body": {"ok": True, "unlocked": True, "tier": "root", "expires_at": 4102444800}, "every": True},
            ],
        }
        faults.update(routes or {})
        flow = [(HELP, 0), *steps]
        out = run_page(PF.probe(flow), {"faults": faults}, PF.budget(flow), width=width, height=900)
        self.assertNotIn("unfinished", out, out)
        self.assertNotIn("thrown", out, out)
        self.assertEqual(out["errors"], [], out)
        return out

    def own(self, condition=READY):
        return f"location.hash = '#{SID}'", 0, condition

    def test_languages_layout_fast_unknown_and_cancel(self):
        for lang, (title, price, no_files) in WORDS.items():
            for width in (390, 1280):
                with self.subTest(lang=lang, width=width):
                    out = self.page([
                        self.own("document.querySelector('.cc-model')?.textContent.includes('Opus')"), OPEN,
                        ("const box = runtimePanel().querySelector('.box').getBoundingClientRect();"
                         "out.layout = [box.left, box.right, box.bottom, innerWidth, innerHeight];"
                         f"out.title = {BUTTON}.textContent;"
                         "out.legacy = [document.querySelector('.cc-model').hidden, document.querySelector('.cc-mode').hidden];"
                         "out.fork = runtimePanel().textContent;"
                         "out.context = runtimePanel().querySelector('progress').value;"
                         "out.buttons = [...runtimePanel().querySelector('progress').nextElementSibling.children]"
                         ".map(b => b.textContent);"
                         "out.inline = action('compact').offsetTop === action('new').offsetTop;"
                         "out.fast = [...runtimePanel().querySelectorAll('[data-runtime-action=fast]')].map(b => b.disabled);"
                         "action('fast').click()", 0, CONFIRM),
                        ("out.warning = confirmRuntime().querySelector('.pop-text').textContent;"
                         "confirmRuntime().querySelector('.pop-cancel').click()", 100),
                    ], width=width, lang=lang)
                    self.assertIn(title, out["title"])
                    self.assertIn(price, out["warning"])
                    self.assertIn(no_files, out["fork"])
                    self.assertEqual(out["legacy"], [False, False])
                    self.assertEqual(out["context"], 150)
                    self.assertEqual(out["buttons"], {
                        "ja": ["文脈を圧縮", "文脈を消去"], "en": ["Compress context", "Clear context"],
                        "zh-CN": ["压缩上下文", "清除上下文"]}[lang])
                    self.assertTrue(out["inline"])
                    self.assertEqual(out["fast"], [False, False])
                    left, right, bottom, viewport, height = out["layout"]
                    self.assertGreaterEqual(left, 0)
                    self.assertLessEqual(right, viewport)
                    if width == 390:
                        self.assertEqual(bottom, height)
                    else:
                        self.assertLess(bottom, height)
                    self.assertEqual(posted(out, "POST " + PATH), [])

    def test_fork_selects_only_submitted_own_turns_and_opens_the_returned_session(self):
        out = self.page([
            self.own(TURNS), OPEN,
            ("out.options = [...runtimePanel().querySelector('select').options].map(o => o.value);"
             "out.note = runtimePanel().textContent; pickTurn(0, 100);"
             "runtimePanel().querySelector('.runtime-apply').click()", 0, CONFIRM),
            ("out.confirm = confirmRuntime().querySelector('.pop-text').textContent; acceptRuntime()", 0,
             f"window.__aizaSession() === '{NEXT}'"),
        ], routes={f"POST {PATH}": [{"body": {"ok": True, "session_id": NEXT}}]})
        self.assertEqual(out["options"], ["", "104", "100"])
        self.assertIn("ファイルを復元できません", out["note"])
        self.assertIn("直前", out["confirm"])
        self.assertEqual(posted(out, "POST " + PATH), [
            {"view_id": "first-view", "action": "fork", "value": 100},
        ])

    def test_restore_only_offered_for_matching_checkpoints_and_requires_overwrite_confirmation(self):
        out = self.page([
            self.own(TURNS), OPEN,
            ("out.options = [...runtimePanel().querySelectorAll('select')[1].options].map(o => o.value);"
             "pickTurn(1, 104); runtimePanel().querySelectorAll('.runtime-apply')[1].click()", 0, CONFIRM),
            ("out.warning = confirmRuntime().querySelector('.pop-text').textContent;"
             "out.danger = !!confirmRuntime().querySelector('.pop-danger'); acceptRuntime()", 0,
             "runtimePanel()?.querySelector('section') && !runtimePanel()?.querySelectorAll('select')[1]"),
        ], state=dict(STATE, can_restore=True, restore_seqs=[104, 102, True, "100"]),
            routes={f"POST {PATH}": [{"body": {"ok": True}}]})
        self.assertEqual(out["options"], ["", "104"])
        self.assertIn("上書き", out["warning"])
        self.assertTrue(out["danger"])
        self.assertEqual(posted(out, "POST " + PATH), [
            {"view_id": "first-view", "action": "restore", "value": 104},
        ])

    def test_actions_require_a_fresh_view_and_wait_for_active_response(self):
        states = [STATE, dict(STATE, effort="high", view_id="next-view"),
                  dict(STATE, fast=False, view_id="third-view"),
                  dict(STATE, can_new=True, view_id="final-view")]
        out = self.page([
            self.own(), OPEN,
            ("setComposerResponding(true); out.blocked = [action('compact').disabled, action('new').disabled,"
             "action('fast').disabled, action('effort', 1).disabled]; setComposerResponding(false); action('effort', 1).click()", 0,
             "action('effort', 1)?.classList.contains('on')"),
            ("setComposerResponding(false); action('fast', 1).click()", 0, CONFIRM),
            ("acceptRuntime()", 0, "action('fast', 1)?.classList.contains('on')"),
            ("action('compact').click()", 0, CONFIRM),
            ("out.compact = confirmRuntime().querySelector('.pop-text').textContent; acceptRuntime()", 0,
             "action('new') && !action('new').disabled && !action('fast', 1).classList.contains('on')"),
            ("action('new').click()", 0, CONFIRM),
            ("acceptRuntime()", 0, f"window.__aizaSession() === '{NEXT}'"),
        ], routes={
            f"GET {PATH}": [{"body": state} for state in states],
            f"POST {PATH}": [{"body": {"ok": True}}] * 3 + [{"body": {"ok": True, "session_id": NEXT}}],
        })
        self.assertEqual(out["blocked"], [True, True, True, True])
        self.assertIn("トークン", out["compact"])
        self.assertEqual(posted(out, "POST " + PATH), [
            {"view_id": "first-view", "action": "effort", "value": "high"},
            {"view_id": "next-view", "action": "fast", "value": False},
            {"view_id": "third-view", "action": "compact", "value": None},
            {"view_id": "final-view", "action": "new", "value": None},
        ])

    def test_pane_and_old_api_never_send_runtime_actions(self):
        for agent, new_command in (("claude", "/clear"), ("codex", "/new")):
            with self.subTest(agent=agent):
                self.session.update(preset=f"{agent}-tui")
                out = self.page([self.own(), OPEN, (
                    "out.commands = [...runtimePanel().querySelectorAll('code')].map(x => x.textContent);"
                    "out.actions = runtimePanel().querySelectorAll('select, [data-runtime-action]').length;", 80)],
                    state=dict(STATE, kind=agent, pane=True))
                self.assertIn(new_command, out["commands"])
                self.assertIn("/compact", out["commands"])
                self.assertEqual(out["actions"], 0)
                self.assertEqual(posted(out, "POST " + PATH), [])
        self.session.update(preset="codex-chat")
        out = self.page([
            self.own(), (f"{BUTTON}.click()", 0, f"{PANEL}?.textContent.includes('取得できません')"),
            ("out.actions = runtimePanel().querySelectorAll('select, button:not(.close)').length", 100),
        ], routes={f"GET {PATH}": [{"status": 404, "body": {"error": "unsupported"}}]})
        self.assertEqual(out["actions"], 0)
        self.assertEqual(posted(out, "POST " + PATH), [])

    def test_shared_and_read_only_sessions_have_no_runtime_route(self):
        for restrictions in ({"owner": "other", "share_mode": "write"}, {"read_only": True}):
            with self.subTest(restrictions=restrictions):
                meta = json.dumps(dict(self.session, **restrictions))
                out = self.page([
                    (f"window.aizaExt.app.openSession({meta})", 0, f"window.__aizaSession() === '{SID}'"),
                    (f"out.hidden = {BUTTON}.hidden; {BUTTON}.click();", 200),
                    (f"out.closed = !{PANEL}", 0),
                ])
                self.assertTrue(out["hidden"])
                self.assertTrue(out["closed"])
                self.assertFalse(any(path.endswith("/runtime-controls") for _, path, _ in out["log"]), out["log"])

    def test_late_get_cannot_reopen_settings_after_session_switch(self):
        other = json.dumps(self.target)
        out = self.page([
            self.own(),
            (f"const fetchLive = window.fetch;"
             f"window.fetch = (url, opts) => String(url).endsWith('{PATH}') ?"
             f"fetchLive(url, opts).then(reply => new Promise(resolve => window.finishRead = () => resolve(reply)))"
             f": fetchLive(url, opts); {BUTTON}.click()", 0, "!!window.finishRead"),
            (f"window.aizaExt.app.openSession({other});", 0,
             f"window.__aizaSession() === '{NEXT}' && !{PANEL}"),
            ("window.finishRead()", 150),
            (f"out.closed = !{PANEL}; out.session = window.__aizaSession()", 0),
        ])
        self.assertTrue(out["closed"])
        self.assertEqual(out["session"], NEXT)
        self.assertEqual(posted(out, "POST " + PATH), [])

    def test_lock_discards_confirmation_and_a_late_successful_post(self):
        self.session.update(preset="root-shell", tmux_location="root", launch="claude", chat=True)
        unlocked = f"{READY} && unlockTier === 'root'"
        out = self.page([
            self.own(unlocked), OPEN,
            ("action('new').click()", 0, CONFIRM),
            ("window.dispatchEvent(new Event('aiza-root-locked'));", 0, f"!{CONFIRM} && !{PANEL}"),
            OPEN,
            (f"const fetchLive = window.fetch;"
             f"window.fetch = (url, opts) => String(url).endsWith('{PATH}') && opts?.method === 'POST' ?"
             f"fetchLive(url, opts).then(reply => new Promise(resolve => window.finishPost = () => resolve(reply)))"
             f": fetchLive(url, opts); action('new').click()", 0, CONFIRM),
            ("acceptRuntime()", 0, "!!window.finishPost"),
            ("window.dispatchEvent(new Event('aiza-root-locked')); window.finishPost()", 150),
            (f"out.closed = !{PANEL}; out.session = window.__aizaSession()", 0),
        ], routes={f"POST {PATH}": [{"body": {"ok": True, "session_id": NEXT}}]})
        self.assertTrue(out["closed"])
        self.assertEqual(out["session"], SID)
        self.assertEqual(posted(out, "POST " + PATH), [
            {"view_id": "first-view", "action": "new", "value": None},
        ])

    def test_http_error_reloads_but_never_retries_or_reuses_a_consumed_view(self):
        out = self.page([
            self.own(), OPEN,
            ("action('fast').click()", 0, CONFIRM),
            ("acceptRuntime()", 0,
             "runtimePanel()?.querySelector('section') && !action('fast')"),
            ("out.error = document.querySelector('.aiza-toasts').textContent;"
             "out.closed = !confirmRuntime(); out.input = runtimePanel().querySelectorAll('select').length; runtimePanel().querySelector('.close').click()", 80),
        ], routes={f"POST {PATH}": [{"status": 409, "body": {"error": "stale view"}}]})
        self.assertIn("stale view", out["error"])
        self.assertTrue(out["closed"])
        self.assertEqual(out["input"], 0)
        self.assertEqual(posted(out, "POST " + PATH), [
            {"view_id": "first-view", "action": "fast", "value": True},
        ])
        self.assertEqual(sum(path == PATH and method == "GET" for method, path, _ in out["log"]), 2)

    def test_missing_response_times_out_aborts_and_recovers_with_a_fresh_get(self):
        out = self.page([
            self.own(), OPEN,
            (f"const fetchLive = window.fetch, schedule = window.setTimeout;"
             "window.setTimeout = (cb, ms, ...args) => schedule(cb, ms === 45000 ? 250 : ms, ...args);"
             f"window.fetch = (url, opts) => String(url).endsWith('{PATH}') && opts?.method === 'POST' ?"
             "fetchLive(url, opts).then(() => new Promise(() => {"
             "opts.signal.addEventListener('abort', () => out.aborted = true, {once: true});"
             "})) : fetchLive(url, opts); action('compact').click()", 0, CONFIRM),
            ("acceptRuntime()", 0, "out.aborted && action('compact') && !action('compact').disabled"),
            ("out.note = document.querySelector('.aiza-toasts').textContent; runtimePanel().querySelector('.close').click()", 50),
        ], routes={
            f"GET {PATH}": [{"body": STATE}, {"body": dict(STATE, view_id="fresh-view")}],
            f"POST {PATH}": [{"body": {"ok": True}}],
        })
        self.assertTrue(out["aborted"])
        self.assertIn("結果を確認できませんでした", out["note"])
        self.assertEqual(posted(out, "POST " + PATH), [
            {"view_id": "first-view", "action": "compact", "value": None},
        ])
        self.assertEqual(sum(method == "GET" and path == PATH for method, path, _ in out["log"]), 2)

    def test_loads_older_messages_for_fork_picker(self):
        out = self.page([
            self.own(TURNS), OPEN,
            ("runtimePanel().querySelector('.runtime-older').click()", 0,
             "Array.from(runtimePanel()?.querySelectorAll('option') || []).some(o => o.value === '79')"),
            ("pickTurn(0, 79); runtimePanel().querySelector('.runtime-apply').click()", 0, CONFIRM),
            ("acceptRuntime()", 0, f"window.__aizaSession() === '{NEXT}'"),
        ], routes={
            f"GET /sessions/{SID}/events/page?limit=50": [
                {"body": {"events": HISTORY, "has_more": True}, "every": True},
            ],
            f"GET /sessions/{SID}/events/page?before=100&limit=50": [
                {"body": {"events": [C.ev(79, "user_message", text="An earlier turn")], "has_more": False}},
            ],
            f"POST {PATH}": [{"body": {"ok": True, "session_id": NEXT}}],
        })
        self.assertEqual(posted(out, "POST " + PATH), [
            {"view_id": "first-view", "action": "fork", "value": 79},
        ])

    @unittest.skipUnless(NODE, "node is needed to emulate the exact viewport")
    def test_exact_phone_and_desktop_viewports(self):
        server = H.serve("", faults={
            "GET /sessions": [{"body": {"sessions": self.sessions}, "every": True}],
            f"GET {PATH}": [{"body": STATE, "every": True}],
        })
        wait_for = """async (fn) => {
          for (let i = 0; i < 100; i++) {
            if (fn()) return true;
            await new Promise(resolve => setTimeout(resolve, 50));
          }
          throw new Error('settings UI did not finish loading');
        }"""
        measure = f"""(async () => {{
          await ({wait_for})(() => !!{PANEL}?.querySelector('progress'));
          const rect = {PANEL}.querySelector('.box').getBoundingClientRect();
          return [innerWidth, innerHeight, rect.left, rect.right, rect.bottom];
        }})()"""
        try:
            # Chromium helpers can still release their profile files after the browser exits.
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
                chrome = subprocess.Popen(
                    [CHROME, "--headless=new", "--no-sandbox", "--disable-gpu",
                     f"--user-data-dir={profile}", "--remote-debugging-port=0", "about:blank"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                try:
                    port_file = Path(profile) / "DevToolsActivePort"
                    deadline = time.monotonic() + 15
                    while not port_file.is_file() or not port_file.stat().st_size:
                        self.assertIsNone(chrome.poll())
                        self.assertLess(time.monotonic(), deadline, "Chrome did not publish its DevTools port")
                        time.sleep(.05)
                    port = port_file.read_text().splitlines()[0]
                    url = f"http://127.0.0.1:{server.server_address[1]}/agents/#{SID}"
                    steps = []
                    for width in (390, 1280):
                        steps.extend([
                            {"emulate": {"width": width, "height": 900, "mobile": width == 390, "touch": width == 390}},
                            {"nav": True},
                            {"eval": f"({wait_for})(() => !!{BUTTON}?.offsetWidth)", "keep": False},
                            {"eval": f"{BUTTON}.click()", "keep": False},
                            {"eval": measure},
                        ])
                    run = subprocess.run([NODE, str(DRIVER), port, url], input=json.dumps(steps),
                                         capture_output=True, check=True, text=True, timeout=30)
                    result = json.loads(run.stdout)
                    self.assertTrue(result["ok"], result)
                    phone, desktop = result["out"]
                    self.assertEqual(phone, [390, 900, 0, 390, 900])
                    width, height, left, right, bottom = desktop
                    self.assertEqual(width, 1280)
                    self.assertGreater(left, 0)
                    self.assertLess(right, width)
                    self.assertLess(bottom, height)
                finally:
                    if chrome.poll() is None:
                        chrome.terminate()
                        try:
                            chrome.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            chrome.kill()
                            chrome.wait(timeout=5)
        finally:
            server.shutdown()
            server.server_close()

    def test_codex_chat_without_a_view_only_shows_observed_values(self):
        self.session.update(preset="codex-chat")
        out = self.page([
            self.own(), OPEN,
            ("out.content = runtimePanel().textContent;"
             "out.options = runtimePanel().querySelectorAll('select, [data-runtime-action]').length;"
             "out.usage = runtimePanel().querySelector('progress').value;", 80),
        ], state=dict(STATE, kind="codex", view_id=None, effort="xhigh", fast=True))
        self.assertIn("非常に高い", out["content"])
        self.assertIn("オン", out["content"])
        self.assertIn("ファイルを復元できません", out["content"])
        self.assertEqual(out["options"], 0)
        self.assertEqual(out["usage"], 150)
        self.assertEqual(posted(out, "POST " + PATH), [])

    def test_mail_start_mode_is_display_only(self):
        for setting, word in [(True, "確認なし（箱と関所で守る）"), (False, "確認あり"), ("false", "不明")]:
            with self.subTest(setting=setting):
                self.session.update(preset="mail-tui", tmux_location="host", chat=True, skip_permissions=setting)
                out = self.page([self.own(READY + " && document.querySelector('.cc-mode')?.textContent"), OPEN,
                    ("out.label=runtimePanel().querySelector('.mail-start-mode')?.textContent;"
                     "const btn=document.querySelector('.cc-mode');out.bar=btn.textContent;"
                     "out.disabled=btn.disabled;btn.click()", 80)],
                    routes={f"GET /sessions/{SID}/cc":[{"body":dict(CC, mode=None, mode_read_only=True), "every":True}]})
                self.assertEqual(out["label"], word)
                self.assertIn(word, out["bar"])
                self.assertTrue(out["disabled"])
                self.assertEqual(posted(out, "POST " + PATH), [])
                self.assertEqual(posted(out, f"POST /sessions/{SID}/cc"), [])

    def test_mail_chat_on_host_uses_runtime_controls_without_host_unlock(self):
        self.session.update(preset="mail-tui", tmux_location="host", chat=True)
        out = self.page([
            self.own(),
            ("updateUnlockBadge({unlocked: false})", 0, "!unlockTier"),
            OPEN,
            ("out.hostLocked = !unlockTier; out.available = !action('compact').disabled;"
             "action('compact').click()", 0, CONFIRM),
            ("acceptRuntime()", 0,
             "document.querySelector('.aiza-toasts')?.textContent.includes('圧縮を依頼しました')"),
            ("out.toast = document.querySelector('.aiza-toasts').textContent;", 70),
        ], routes={
            "GET /unlock/status": [{"body": {"ok": True, "unlocked": False}, "every": True}],
            "POST /unlock/begin-assertion": [{"status": 403, "body": {"error": "fixture locked"}, "every": True}],
            f"POST {PATH}": [{"body": {"ok": True}}],
        })
        self.assertTrue(out["hostLocked"])
        self.assertTrue(out["available"])
        self.assertEqual(out["toast"], "圧縮を依頼しました")
        self.assertEqual(posted(out, "POST " + PATH), [
            {"view_id": "first-view", "action": "compact", "value": None},
        ])

    def test_owner_named_root_sessions_use_the_own_path_for_settings_and_new_chat(self):
        root = dict(preset="root-shell", tmux_location="root", launch="claude", chat=True, owner="u")
        self.session.update(root)
        self.target.update(root)
        session = json.dumps(self.session)
        out = self.page([
            (f"window.aizaExt.app.openSession({session})", 0, f"{READY} && unlockTier === 'root'"),
            OPEN,
            ("action('new').click()", 0, CONFIRM),
            ("acceptRuntime()", 0, f"window.__aizaSession() === '{NEXT}'"),
            ("out.targetOwner = chatNow.owner", 100),
        ], routes={f"POST {PATH}": [{"body": {"ok": True, "session_id": NEXT}}]})
        self.assertIsNone(out["targetOwner"])
        self.assertEqual(posted(out, "POST " + PATH), [
            {"view_id": "first-view", "action": "new", "value": None},
        ])
        self.assertTrue(all(path == PATH for _, path, _ in out["log"] if path.endswith("/runtime-controls")))

    def test_named_root_share_still_has_no_runtime_route(self):
        root = dict(self.session, preset="root-shell", tmux_location="root", launch="claude", chat=True)
        for shared in (dict(root, owner="u", share_mode="write"), dict(root, owner="other")):
            with self.subTest(owner=shared["owner"]):
                meta = json.dumps(shared)
                out = self.page([
                    (f"window.aizaExt.app.openSession({meta})", 0, f"window.__aizaSession() === '{SID}'"),
                    (f"out.hidden = {BUTTON}.hidden; {BUTTON}.click()", 100),
                    (f"out.closed = !{PANEL}", 0),
                ])
                self.assertTrue(out["hidden"])
                self.assertTrue(out["closed"])
                self.assertFalse(any(path.endswith("/runtime-controls") for _, path, _ in out["log"]))

    def test_settings_explain_busy_and_relay_then_dismiss(self):
        for reason, label in [("busy", "応答"), ("relay", "停止して再開"), ("restart", "古い中継")]:
            with self.subTest(reason=reason):
                out = self.page([
                    self.own(), OPEN,
                    ("out.content = runtimePanel().innerText; document.dispatchEvent("
                     "new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));out.closed=!runtimePanel()", 30),
                ], state=dict(STATE, reason=reason, view_id=None))
                self.assertIn(label, out["content"])
                self.assertTrue(out["closed"])

    def test_background_poll_updates_in_place_and_outside_click_closes(self):
        out = self.page([
            self.own(TURNS), OPEN,
            ("window.oldPicker = runtimePanel().querySelector('select');"
             "window.oldBar = runtimePanel().querySelector('progress');"
             "pickTurn(0,104);out.before=oldPicker.value;const now=Date.now;Date.now=()=>now()+20000;ccContextChanged();"
             "Date.now=now", 0, "oldBar.value===175"),
            ("out.kept=oldBar.isConnected && oldPicker.isConnected && oldPicker.value==='104';"
             "runtimePanel().click();out.closed=!runtimePanel()", 0),
        ], routes={f"GET {PATH}": [
            {"body": STATE}, {"every": True, "body": dict(STATE, context=dict(used=175, limit=200),
                                                          view_id="fresh")}]})
        self.assertEqual(out["before"], "104")
        self.assertTrue(out["kept"])
        self.assertTrue(out["closed"])

    def test_locked_settings_explain_and_recover_in_place(self):
        self.session.update(preset="root-shell", tmux_location="root", launch="claude", chat=True)
        out = self.page([
            self.own(),
            (f"updateUnlockBadge({{unlocked:false}}); {BUTTON}.click()", 0,
             f"{PANEL}?.textContent.includes('解錠')"),
            ("window.original=runtimePanel();out.actions=!!action('fast');"
             "updateUnlockBadge({unlocked:true,tier:'root',expires_at:4102444900});"
             "ccContextChanged()", 0, "!!action('fast')"),
            ("out.kept=runtimePanel()===original;runtimePanel().click()", 0),
        ])
        self.assertFalse(out["actions"])
        self.assertTrue(out["kept"])
        self.assertEqual(posted(out, "POST " + PATH), [])

    def test_window_extension_keeps_panel_and_updates_values(self):
        self.session.update(preset="root-shell", tmux_location="root", launch="claude", chat=True)
        for width in (390, 1280):
            with self.subTest(width=width):
                out = self.page([
                    self.own(f"{TURNS} && unlockTier === 'root'"), OPEN,
                    ("window.original = runtimePanel(); pickTurn(0, 104);"
                     "updateUnlockBadge({unlocked:true,tier:'root',expires_at:4102444900});"
                     "ccContextChanged(); out.kept = runtimePanel() === original", 50),
                    ("if (out.kept) {setComposerResponding(true);setComposerResponding(false)}", 1800),
                    ("out.used = runtimePanel()?.querySelector('progress')?.value;"
                     "out.turn = runtimePanel()?.querySelector('select')?.value;"
                     "out.same = runtimePanel() === original;"
                     "runtimePanel()?.querySelector('.close').click();out.closed = !runtimePanel()", 0),
                ], width=width, routes={f"GET {PATH}": [
                    {"body": STATE}, {"every": True, "body": dict(STATE, context=dict(used=170, limit=200),
                                                                  view_id="fresh")}]})
                self.assertTrue(out["kept"])
                self.assertTrue(out["same"])
                self.assertEqual(out["used"], 170)
                self.assertEqual(out["turn"], "104")
                self.assertTrue(out["closed"])
                self.assertEqual(posted(out, "POST " + PATH), [])

    def test_replaced_launch_timestamp_discards_same_session_confirmation(self):
        self.session.update(created_ts=1700000000)
        out = self.page([
            self.own(), OPEN,
            ("action('new').click()", 0, CONFIRM),
            (f"window.aizaExt.app.findSession('{SID}').created_ts += 1; ccContextChanged()", 0,
             f"!{CONFIRM} && !{PANEL}"),
            ("out.session = window.__aizaSession()", 100),
        ])
        self.assertEqual(out["session"], SID)
        self.assertEqual(posted(out, "POST " + PATH), [])
