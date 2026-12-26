"""aiza-out slackflow (a channel's workflow filled in and sent) and form --file (a file for a type=file field)
(2026-12-18, the deployment notes). Only synthetic pages and fake data: the workflow, the channel and every value
here are made up for the test, and nothing real is named.

    python3 -m unittest discover -s tests -v
"""
import heavy_lock; heavy_lock.take()  # noqa: E702 -- one heavy test run at a time (waits while another goes on)
import hashlib
import http.server
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.parse
import urllib.request
from pathlib import Path

from test_out_gate import FakeAiza, OUT, S
from test_shared_search import B



def write_action(root, oid, action):
    """out_gate_fixtures.write_action, with the folder allowed to hold the kept files already."""
    d = Path(root) / ".out" / oid
    d.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(dict({"v": 1}, **action), ensure_ascii=False).encode()
    (d / "action.json").write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


CHAN = "https://ws.slack.com/archives/C0TESTCHAN1"
FIELDS = [{"label": "氏名", "value": "山田 太郎"}, {"label": "所属", "value": "一行目\n二行目"}]


class FlowGateTest(unittest.TestCase):
    """The host side: the card, the page, the kept files, the hash."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.events = []
        names = ("GATE_DIR", "load_meta", "MAILBOX", "MAIL_PRESETS", "MAIL_TREE_PRESETS", "append_event", "set_task",
                 "send_push_notification", "_out_tell", "ask_close", "sandbox_roots", "ASK_ANSWERS_DIR")
        self.saved = {k: getattr(B, k) for k in names}
        B.GATE_DIR = self.root / "gate"
        B.ASK_ANSWERS_DIR = self.root / "ask-answers"
        B.MAILBOX = {"dir": self.root / "box"}
        (self.root / "box").mkdir()
        B.sandbox_roots = lambda: [self.root / "box"]
        B.MAIL_PRESETS, B.MAIL_TREE_PRESETS = {"mail-tui"}, {"mail-tui", "mail-shell"}
        B.load_meta = lambda sid: {"preset": "mail-tui"} if sid == S else None
        B.append_event = lambda sid, ev: self.events.append((sid, ev)) or ev
        B.set_task = lambda sid, task: None
        B.send_push_notification = lambda sid, msg: None
        B._out_tell = lambda sid, text: None
        B.ask_close = lambda sid, ask, how, text=None: None
        B._out_mem.clear()
        with B._ask_lock:
            B._ask_open.clear()

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(B, k, v)
        B._out_mem.clear()
        self.tmp.cleanup()

    def gate(self, op, oid, h=None, **kw):
        return B.gate_request(S, dict({"op": op, "id": oid, "hash": h}, **kw))

    def att(self, oid, i, name, data):
        d = self.root / "box" / ".out" / oid / "att" / str(i)
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_bytes(data)
        return {"name": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "file": f"att/{i}/{name}"}

    def flow(self, oid, **kw):
        a = {"kind": "slackflow", "channel_url": CHAN, "channel": "#test", "workflow": "テスト申請", "fields": FIELDS}
        a.update(kw)
        return a

    def test_the_card_names_the_workflow_and_labels_and_the_page_holds_every_value(self):
        oid = "o000000000501"
        att = self.att(oid, 0, "申請書.pdf", b"%PDF-1.4 synthetic")
        h = write_action(self.root / "box", oid, self.flow(oid, attachments=[att]))
        r = self.gate("out-card", oid, h)
        self.assertTrue(r["ok"], r)
        ev = self.events[-1][1]
        self.assertEqual((ev["tool"], ev["gate_out"]), ("Slack のワークフローの送信", oid))
        s = ev["summary"]
        self.assertIn(CHAN, s)
        self.assertIn("ワークフロー「テスト申請」", s)
        self.assertIn("2 項目: 氏名, 所属", s)
        self.assertIn("申請書.pdf(18 バイト)", s)
        self.assertNotIn("山田", s)                                   # the values are on the page
        page = B.out_page(S, oid)
        self.assertEqual(page["action"]["fields"], FIELDS)
        self.assertEqual(page["action"]["workflow"], "テスト申請")
        self.assertEqual(B.out_attachment(S, oid, 0), ("申請書.pdf", b"%PDF-1.4 synthetic"))
        # an answer, one run, once
        self.assertFalse(self.gate("out-check", oid, h)["ok"])
        B.out_answer(S, oid, True)
        self.assertEqual(self.gate("out-check", oid, h)["kind"], "slackflow")
        self.assertFalse(self.gate("out-check", oid, h)["ok"])

    def test_a_workflow_stopped_before_the_send_may_run_again_once_sent_no(self):
        oid = "o000000000502"
        h = write_action(self.root / "box", oid, self.flow(oid))
        self.gate("out-card", oid, h)
        B.out_answer(S, oid, True)
        self.assertTrue(self.gate("out-check", oid, h)["ok"])
        self.assertEqual(self.gate("out-done", oid, h, ok=False, before_send=True)["reuse_left"], B.OUT_REUSE_MAX - 1)
        self.assertTrue(self.gate("out-check", oid, h)["ok"])
        self.assertNotIn("reuse_left", self.gate("out-done", oid, h, ok=False))
        self.assertFalse(self.gate("out-check", oid, h)["ok"])

    def test_workflow_shapes_that_are_refused_with_no_card(self):
        bad = {
            "not a Slack URL": self.flow("x", channel_url="https://evil.example/archives/C1"),
            "http": self.flow("x", channel_url="http://ws.slack.com/archives/C1"),
            "no workflow": self.flow("x", workflow=" "),
            "no fields": self.flow("x", fields=[]),
            "too many fields": self.flow("x", fields=[{"label": f"l{i}", "value": ""} for i in range(B.FLOW_FIELDS_MAX + 1)]),
            "a field with a selector": self.flow("x", fields=[{"label": "a", "value": "b", "selector": "#x"}]),
            "no label": self.flow("x", fields=[{"label": "", "value": "b"}]),
            "value not text": self.flow("x", fields=[{"label": "a", "value": 5}]),
            "attachment name": self.flow("x", attachments=[{"name": "../a", "size": 1, "sha256": "0" * 64, "file": "att/0/../a"}]),
            "attachment extra key": self.flow("x", attachments=[{"name": "a", "size": 1, "sha256": "0" * 64, "file": "att/0/a", "selector": "#f"}]),
        }
        for i, (what, a) in enumerate(bad.items()):
            oid = f"o{0x600 + i:012x}"
            h = write_action(self.root / "box", oid, a)
            r = self.gate("out-card", oid, h)
            self.assertFalse(r["ok"], what)
        self.assertEqual([e for _s, e in self.events if e.get("type") == "ask"], [])

    def test_changed_attachment_after_the_card_is_not_shown(self):
        oid = "o000000000503"
        att = self.att(oid, 0, "a.txt", b"one")
        h = write_action(self.root / "box", oid, self.flow(oid, attachments=[att]))
        self.assertTrue(self.gate("out-card", oid, h)["ok"])
        B._out_mem.clear()
        (self.root / "box" / ".out" / oid / "att" / "0" / "a.txt").write_bytes(b"two")
        self.assertIn("error", B.out_page(S, oid))

    def form(self, oid, files):
        return {"kind": "form", "url": "https://forms.example.ac.jp/apply", "fields": [{"selector": "#n", "value": "山田"}],
                "submit": "#go", "files": files}

    def test_form_files_are_on_the_card_and_bound(self):
        oid = "o000000000511"
        f = dict(self.att(oid, 0, "提出.pdf", b"%PDF synthetic"), selector="input[type=file]")
        h = write_action(self.root / "box", oid, self.form(oid, [f]))
        self.assertTrue(self.gate("out-card", oid, h)["ok"])
        s = self.events[-1][1]["summary"]
        self.assertIn("ファイル: 提出.pdf(14 バイト)→input[type=file]", s)
        self.assertEqual(B.out_attachment(S, oid, 0), ("提出.pdf", b"%PDF synthetic"))
        self.assertEqual(B.out_page(S, oid)["action"]["files"][0]["selector"], "input[type=file]")

    def test_form_file_shapes_that_are_refused(self):
        f = dict(self.att("o000000000512", 0, "a.pdf", b"x"), selector="#f")
        bad = {"empty files": self.form("x", []), "no selector": self.form("x", [{k: v for k, v in f.items() if k != "selector"}]),
               "wrong file path": self.form("x", [dict(f, file="att/1/a.pdf")]),
               "11 files": self.form("x", [dict(f, file=f"att/{i}/a.pdf") for i in range(11)])}
        tab = {"kind": "form", "tab": "ABCDEF0123456789ABCDEF0123456789", "url": "https://x.example/F", "title": "", "submit": "#b",
               "button": {"text": "x"}, "fields": [{"label": "a", "name": "a", "id": "a", "type": "text", "value": "v"}], "files": [f]}
        bad["a tab with files"] = tab
        for i, (what, a) in enumerate(bad.items()):
            oid = f"o{0x700 + i:012x}"
            self.assertFalse(self.gate("out-card", oid, write_action(self.root / "box", oid, a))["ok"], what)

    def test_a_form_with_files_never_goes_on_an_early_permission(self):
        # form-plan 2 and 3 pass a form with no card only without files: with files, the usual card
        v = {"outs": {"o000000000520": {"kind": "form-plan", "answer": "allow", "mode": 3, "answer_ts": time.time(),
                                        "url_key": "https://forms.example.ac.jp/apply", "hash": "0" * 64, "ts": time.time()}}}
        a = dict(self.form("o000000000521", [dict(self.att("o000000000521", 0, "a.pdf", b"x"), selector="#f")]), plan="o000000000520")
        mode, why = B._plan_grant(S, v, a, time.time())
        self.assertIsNone(mode)
        self.assertIn("ファイル", why)

    # 監査: a list of kept files belongs to the kinds that load it
    def test_other_kinds_with_a_list_of_files_are_refused(self):
        f = self.att("o000000000530", 0, "a.pdf", b"x")
        fs = dict(f, selector="#f")
        cases = {
            "slack with files": {"kind": "slack", "channel_url": CHAN, "text": "t", "files": [fs]},
            "discord with files": {"kind": "discord", "channel_url": "https://discord.com/channels/1/2", "text": "t", "files": [fs]},
            "slackflow with files": self.flow("x", files=[fs]),
            "form with attachments": dict(self.form("x", [fs]), attachments=[f]),
            "form without files but attachments": {"kind": "form", "url": "https://forms.example.ac.jp/a", "fields": [{"selector": "#n", "value": "v"}], "submit": "#g", "attachments": [f]},
            "trash with attachments": {"kind": "trash", "threads": [{"id": "0" * 16}], "attachments": [f]},
            "form-plan with files": {"kind": "form-plan", "url": "https://forms.example.ac.jp/a", "want": 1, "purpose": "p", "files": [fs]},
            "mail with attachments": {"kind": "mail", "eml": "message.eml", "eml_sha256": "0" * 64, "attachments": [f]},
        }
        for what, a in cases.items():
            with self.assertRaises(ValueError, msg=what):
                B.out_validate(dict(a, v=1))
        self.assertEqual(B._out_att_list({"kind": "slack", "attachments": [f], "files": [fs]}), [f])
        self.assertEqual(B._out_att_list({"kind": "form", "files": [fs], "attachments": [f]}), [fs])
        self.assertEqual(B._out_att_list({"kind": "mail", "files": [fs]}), [])


class FlowCliTest(unittest.TestCase):
    """aiza-out's preparing side, with no browser."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "s" / S).mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def run_out(self, aiza, *args):
        env = dict(os.environ, HOME=str(self.root), AIZA_GATE_URL=aiza.url, AIZA_TALKTO=str(self.root / "s" / S / "talkto"),
                   AIZA_OUT_DIR=str(self.root / ".out"), AIZA_OUT_GMAIL="/bin/false", CDP_PORT="9")
        return subprocess.run(["node", str(OUT), *args], env=env, capture_output=True, text=True, timeout=60)

    def test_slackflow_is_prepared_with_its_fields_and_files_bound(self):
        aiza = FakeAiza({"out-card": {"ok": True}})
        try:
            (self.root / "f.json").write_text(json.dumps(FIELDS))
            (self.root / "申請.pdf").write_bytes(b"%PDF x")
            r = self.run_out(aiza, "slackflow", "--channel-url", CHAN, "--channel", "#test", "--workflow", "テスト申請",
                             "--fields-file", str(self.root / "f.json"), "--attach", str(self.root / "申請.pdf"))
            self.assertEqual(r.returncode, 0, r.stderr)
            [card] = aiza.got
            raw = (self.root / ".out" / card["id"] / "action.json").read_bytes()
            self.assertEqual(card["hash"], hashlib.sha256(raw).hexdigest())
            a = json.loads(raw)
            self.assertEqual((a["kind"], a["workflow"], a["fields"]), ("slackflow", "テスト申請", FIELDS))
            self.assertEqual(a["attachments"][0]["sha256"], hashlib.sha256(b"%PDF x").hexdigest())
            B.out_validate(a)                                              # the shape aiza takes
            self.assertEqual((self.root / ".out" / card["id"] / "att" / "0" / "申請.pdf").read_bytes(), b"%PDF x")
        finally:
            aiza.close()

    def test_slackflow_refuses_a_thread_url_or_a_field_with_no_label(self):
        aiza = FakeAiza({"out-card": {"ok": True}})
        try:
            (self.root / "f.json").write_text(json.dumps(FIELDS))
            (self.root / "g.json").write_text(json.dumps([{"value": "x"}]))
            base = ["slackflow", "--workflow", "w"]
            self.assertEqual(self.run_out(aiza, *base, "--channel-url", CHAN + "/p1700000000000100", "--fields-file", str(self.root / "f.json")).returncode, 2)
            self.assertEqual(self.run_out(aiza, *base, "--channel-url", "https://ws.slack.com/", "--fields-file", str(self.root / "f.json")).returncode, 2)
            self.assertEqual(self.run_out(aiza, *base, "--channel-url", CHAN, "--fields-file", str(self.root / "g.json")).returncode, 2)
            self.assertEqual(self.run_out(aiza, "slackflow", "--channel-url", CHAN, "--fields-file", str(self.root / "f.json")).returncode, 2)
            self.assertEqual(aiza.got, [])
        finally:
            aiza.close()

    def test_form_file_is_copied_bound_and_checked_at_run(self):
        aiza = FakeAiza({"out-card": {"ok": True}, "out-check": {"ok": True}})
        try:
            (self.root / "f.json").write_text(json.dumps([{"selector": "#n", "value": "山田"}]))
            (self.root / "提出 書類.pdf").write_bytes(b"%PDF y")
            r = self.run_out(aiza, "form", "--url", "https://forms.example.ac.jp/apply", "--fields-file", str(self.root / "f.json"),
                             "--submit", "#go", "--file", f"input[type=file]={self.root / '提出 書類.pdf'}")
            self.assertEqual(r.returncode, 0, r.stderr)
            oid = aiza.got[0]["id"]
            d = self.root / ".out" / oid
            a = json.loads((d / "action.json").read_bytes())
            self.assertEqual([(x["selector"], x["name"], x["size"], x["file"]) for x in a["files"]],
                             [("input[type=file]", "提出 書類.pdf", 6, "att/0/提出 書類.pdf")])
            B.out_validate(a)
            (d / "att" / "0" / "提出 書類.pdf").write_bytes(b"%PDF z")      # the copy changed: not run, not even asked
            r = self.run_out(aiza, "run", oid)
            self.assertEqual(r.returncode, 1)
            self.assertIn("カードのときと違う", r.stderr)
            self.assertEqual([g["op"] for g in aiza.got], ["out-card"])
            # not a file, or with a tab
            self.assertEqual(self.run_out(aiza, "form", "--url", "https://forms.example.ac.jp/apply", "--fields-file", str(self.root / "f.json"),
                                          "--submit", "#go", "--file", "#f=/none/x.pdf").returncode, 2)
            self.assertEqual(self.run_out(aiza, "form", "--tab", "ABCDEF0123456789ABCDEF0123456789", "--submit", "#b", "--file", "#f=x").returncode, 2)
        finally:
            aiza.close()


FLOW_PAGE = """<!doctype html><meta charset=utf-8><title>ch</title><body style="font:14px sans-serif">
<div id="box"><div data-qa="message_input_container"><div contenteditable="true" style="border:1px solid;min-height:30px"></div>
<button aria-label="ショートカット" id="sc">⚡</button></div></div>
<div id="menu" role="menu" hidden style="border:1px solid;padding:4px"></div>
<script>
const V = new URLSearchParams(location.search).get('v') || '';
// Slack's empty huddle dialog of 0x0, always on the page: not a modal
document.body.insertAdjacentHTML('afterbegin', '<div role="dialog" class="p-huddle_workspace" style="width:0;height:0;overflow:hidden"></div>');
if (V.startsWith('featured')) {
  // a workflow-first channel: no message box, a button per featured workflow (and hidden measuring copies), a guide
  // canvas in the side pane; covered: the guide drawn over the button
  const name = V === 'featured_other' ? '別の申請' : 'テスト申請';
  document.getElementById('box').innerHTML = '<div class="p-workspace__primary_view_footer--float"><button data-qa="feature-workflow" class="p-workflow_start_button"><span>▶ <span class="c-truncate"></span></span></button>' +
    '<button data-qa="workflow-composer-send-button" aria-label="メッセージを送信する">✉</button></div>' +
    '<div class="offscreen" data-qa="offset-container" style="position:absolute;left:-9999px"><button data-qa="hidden-feature-workflow"></button></div>' +
    '<div class="p-view_contents--secondary"><div role="dialog">申請の案内</div></div>';
  for (const b of document.querySelectorAll('[data-qa$="feature-workflow"]')) { b.setAttribute('aria-label', name); (b.querySelector('.c-truncate') || b).textContent = name; }
  if (V === 'featured_hidden') document.body.insertAdjacentHTML('beforeend', '<div role="dialog" data-qa="wizard_modal" style="display:none"><input><button>送信する</button></div>');
  const fb = document.querySelector('[data-qa="feature-workflow"]');
  fb.onclick = () => open();
  if (V === 'featured_skeleton') {   // drawn late: skeletons first, the real button after 2 s
    // another workflow's button already drawn: the count must wait for the skeleton
    fb.hidden = true; fb.insertAdjacentHTML('afterend', '<div data-qa="workflow-skeleton" class="p-workflow_start_button" style="width:88px;height:20px"></div><button data-qa="feature-workflow" aria-label="別の申請">▶ 別の申請</button>');
    setTimeout(() => { document.querySelector('[data-qa="workflow-skeleton"]').remove(); fb.hidden = false; }, 2000);
  }
  if (V === 'featured_covered') { const r = fb.getBoundingClientRect(); const c = document.createElement('div'); c.style.cssText = `position:fixed;left:0;top:0;width:${r.right + 20}px;height:${r.bottom + 20}px;background:#eee`; document.body.appendChild(c); }
}
const sc = document.getElementById('sc'), menu = document.getElementById('menu');
if (sc) sc.onclick = () => {
  menu.hidden = false;
  menu.innerHTML = '';
  for (const [n, d] of [['別の申請', '説明A'], ['テスト申請', '説明B'], ...(V === 'dup' ? [['テスト申請', '説明C']] : [])]) {
    const it = document.createElement('div'); it.setAttribute('role', 'menuitem'); it.style.padding = '6px';
    it.innerHTML = '<b></b><br><small></small>'; it.querySelector('b').textContent = n; it.querySelector('small').textContent = d;
    it.onclick = () => { menu.hidden = true; open(); }; menu.appendChild(it);
  }
};
function field(i, label, kind) {
  const w = document.createElement('div'); w.style.margin = '6px';
  const l = document.createElement('label'); l.htmlFor = 'f' + i; l.textContent = label; w.appendChild(l); w.appendChild(document.createElement('br'));
  const e = document.createElement(kind === 'textarea' ? 'textarea' : kind === 'select' ? 'select' : 'input'); e.id = 'f' + i;
  if (kind === 'select') e.innerHTML = '<option>a</option><option>b</option>';
  w.appendChild(e); return w;
}
function open() {
  const d = document.createElement('div'); d.setAttribute('role', 'dialog'); d.style.cssText = 'border:2px solid;padding:10px;margin:10px;background:#fff';
  if (V.startsWith('featured')) d.setAttribute('data-qa', 'wizard_modal');
  d.innerHTML = '<h2>テスト申請</h2>';
  d.appendChild(field(0, V === 'label' ? '氏名(漢字)' : '氏名 *', 'input'));
  if (V.startsWith('choice')) {
    // a Slack-like choice list (input role=combobox in a select box) and a date picker that redraws the day
    const w = document.createElement('div'); w.style.margin = '6px';
    // Slack's: an offscreen input (its class holds "select", its value stays empty) and the choice drawn beside it
    w.innerHTML = '<label for="f7">区分</label><br><div class="c-search-select"><div class="c-select_input__wrapper"><div class="c-select_input__input_container">' +
      '<input id="f7" role="combobox" class="c-select_input--offscreen" placeholder="オプションを選択する">' +
      (V === 'choice_stale' ? '<div class="c-select_input__content" style="display:none">教員</div>' : '') +   // a hidden old copy holding the value
      (V === 'choice_slow' ? '' : '<div class="c-select_input__content shown"></div>') + '</div></div></div>';   // choice_slow: no content until chosen
    const cb = w.querySelector('#f7'); let shown = w.querySelector('.shown');
    cb.onclick = () => {
      if (w.querySelector('[role=listbox]')) return;
      const lb = document.createElement('div'); lb.setAttribute('role', 'listbox');
      for (const o of (V === 'choice2' ? ['教員', '教員'] : ['学生', '教員', 'その他'])) {
        const it = document.createElement('div'); it.setAttribute('role', 'option'); it.textContent = o; it.style.padding = '4px';
        it.onclick = () => { lb.remove(); cb.value = '';
          if (V === 'choice_slow') setTimeout(() => { if (!shown) { shown = document.createElement('div'); shown.className = 'c-select_input__content shown'; cb.after(shown); } shown.textContent = o; }, 1200);   // drawn late
          else shown.textContent = V === 'choice_stale' ? 'その他' : o; }; lb.appendChild(it);   // choice_stale: shows another
      }
      (V === 'choice3' ? document.body : w).appendChild(lb);   // choice3: a list outside the modal, not tied to the box
    };
    d.appendChild(w);
    const w2 = document.createElement('div'); w2.style.margin = '6px';
    // Slack's date input: aria-label 日付 only; its name is the block's label (label for)
    w2.className = 'p-block_kit_input_block';
    w2.innerHTML = '<label for="f8">開始日</label><br><div class="p-block_kit_date_picker"><div class="c-date_picker__select_container" id="f8-label"><input id="f8" data-qa="date_picker_input" aria-label="日付" placeholder="日付を選択" readonly>' +
      '<button class="c-date_picker__select_btn" aria-label="カレンダーを開く">📅</button></div></div>';
    const dt = w2.querySelector('#f8');
    // Slack's: typing does not go in (readonly here); the calendar opens on its button, starts at 2026-11, moves by month
    // (前月/翌月), and a day's button (aria-label "YYYY年M月D日 (曜)") sets the input to YYYY年M月D日
    let ym = 2026 * 12 + 10;
    if (V === 'choice_calother') document.body.insertAdjacentHTML('beforeend', '<div id="othercal"><button aria-label="翌月">›</button><button class="c-date_picker_calendar__date" aria-label="2026年12月20日 (日)">20</button></div>');
    w2.querySelector('.c-date_picker__select_btn').onclick = () => {
      if (document.getElementById('cal')) return;
      const cal = document.createElement('div'); cal.id = 'cal'; cal.style.cssText = 'border:1px solid;padding:4px';
      const draw = () => {
        const y = Math.floor(ym / 12), m = ym % 12 + 1, n = new Date(y, m, 0).getDate();
        cal.innerHTML = '<button aria-label="前月">‹</button><button aria-label="翌月">›</button><br>';
        for (let k = 1; k <= n; k++) { const b = document.createElement('button'); b.className = 'c-date_picker_calendar__date';
          b.setAttribute('aria-label', `${y}年${m}月${k}日 (曜)`); b.textContent = k; b.onclick = () => { dt.value = `${y}年${m}月${k}日`; cal.remove(); }; cal.appendChild(b); }
        cal.querySelector('[aria-label="前月"]').onclick = () => { ym--; draw(); };
        cal.querySelector('[aria-label="翌月"]').onclick = () => { ym++; draw(); };
      };
      draw(); document.body.appendChild(cal);
      if (V === 'choice_calcover') { const c = document.createElement('button'); c.textContent = 'x'; c.onclick = () => fetch('/sent', { method: 'POST', body: JSON.stringify({ cover: true }) });
        c.style.cssText = 'position:absolute;left:0;top:0;width:100%;height:100%;opacity:0.5'; cal.style.position = 'relative'; cal.appendChild(c); }
    };
    d.appendChild(w2);
  }
  if (V === 'extra') d.appendChild(field(5, '金額', 'input'));
  d.appendChild(field(1, '所属', V === 'select' ? 'select' : 'textarea'));
  if (V === 'file' || V === 'filebusy' || V === 'filestuck') {
    const f = document.createElement('input'); f.type = 'file'; f.id = 'up'; d.appendChild(f);
    f.onchange = () => { const s = document.createElement('span'); s.id = 'nm'; d.appendChild(s);
      if (V === 'filestuck') s.innerHTML = '<progress></progress>'; else if (V === 'filebusy') { s.innerHTML = '<progress></progress>'; setTimeout(() => { s.textContent = f.files[0].name; }, 2500); } else s.textContent = f.files[0].name; };
  }
  const b = document.createElement('button'); b.textContent = V === 'next' ? '次へ' : V.startsWith('featured') ? '送信する' : '送信'; d.appendChild(b);
  const c = document.createElement('button'); c.textContent = 'キャンセル'; c.onclick = () => d.remove(); d.appendChild(c);
  b.onclick = () => {
    const f = d.querySelector('#up'); const busy = !!d.querySelector('progress');
    const sh = d.querySelector('.shown');
    fetch('/sent', { method: 'POST', body: JSON.stringify({ values: [...d.querySelectorAll('input:not([type=file]):not([role=combobox]),textarea,select')].map(e => e.value), ...(sh ? { chosen: sh.textContent } : {}), file: f && f.files[0] ? f.files[0].name : null, busy }) })
      .then(() => d.remove());
  };
  if (V.startsWith('featured')) { const x = document.createElement('button'); x.setAttribute('data-qa', 'wizard_modal_close'); x.setAttribute('aria-label', '閉じる'); x.textContent = '×'; x.onclick = () => d.remove();
    // featured_hiddenx: only a hidden close (0x0), and at the page's corner a button that must never be pressed
    if (V === 'featured_hiddenx') { x.style.display = 'none'; document.body.insertAdjacentHTML('afterbegin', '<button id="corner" style="position:fixed;left:0;top:0;width:12px;height:12px">.</button>');
      document.getElementById('corner').onclick = () => fetch('/sent', { method: 'POST', body: JSON.stringify({ corner: true }) }); }
    d.insertBefore(x, d.firstChild); }
  document.body.appendChild(d);
  if (V.startsWith('featured')) { const e = document.createElement('div'); e.setAttribute('role', 'dialog'); e.textContent = '情報をフォームで収集しています'; document.body.appendChild(e); }
  if (V === 'featured_two') { const e = d.cloneNode(true); e.querySelector('h2').textContent = '別の申請'; document.body.appendChild(e); }   // a second wizard shown
}
// Escape closes a plain modal; a wizard stays (Slack's did): its own close (×) closes it
document.addEventListener('keydown', e => { if (e.key === 'Escape') { const d = [...document.querySelectorAll('[role=dialog]:not(.p-huddle_workspace):not([data-qa=wizard_modal])')].pop(); if (d && !d.closest('.p-view_contents--secondary') && !document.querySelector('[role=dialog][data-qa=wizard_modal]')) d.remove(); } });
</script>"""

UPLOAD_PAGE = """<!doctype html><meta charset=utf-8><title>提出</title><body>
<form id="fm"><input id="n" name="n"><input type="file" id="up" name="up"><div id="st"></div>
<input type="text" id="notfile"><button type="button" id="go">送信</button></form>
<script>
const up = document.getElementById('up'), st = document.getElementById('st');
if (new URLSearchParams(location.search).get('old')) document.getElementById('fm').insertAdjacentHTML('beforeend', '<p>前に出したもの: 提出.pdf</p>');
if (new URLSearchParams(location.search).get('hop')) document.getElementById('n').oninput = () => location.replace('http://localhost:' + location.port + '/up');
up.onchange = () => { st.innerHTML = '<progress></progress> アップロード中'; const f = up.files[0];
  if (new URLSearchParams(location.search).get('clear')) { up.value = ''; }   // a file request page: its own list, the field emptied
  setTimeout(() => { st.textContent = f.name + ' ✔'; }, +(new URLSearchParams(location.search).get('t') || 2000)); };
if (new URLSearchParams(location.search).get('old')) up.onchange = () => { up.value = ''; };   // takes it and draws nothing new
document.getElementById('go').onclick = () => {
  const q = new URLSearchParams(location.search);
  if (q.get('after')) document.body.insertAdjacentHTML('beforeend', '<p>受け付けました ' + 'あ'.repeat(9000) + '</p>');
  if (q.get('after') === 'pw') document.body.insertAdjacentHTML('beforeend', '<input type="password" value="hunter2">');
  const box = { frame: '<iframe srcdoc="<input autocomplete=cc-number value=4111>"></iframe>', far: '<iframe src="http://localhost:' + location.port + '/far"></iframe>',
    sandbox: '<iframe sandbox src="/far"></iframe>', name: '<input name="otp" value="123456">', shown: '<input type="text" aria-label="パスワード" value="hunter2">',
    plain: '<input type="hidden" name="csrf_token" value="x"><input name="memo"><iframe srcdoc="<p>ok</p>"></iframe>' }[q.get('after')];
  if (box) document.body.insertAdjacentHTML('beforeend', box);
  if (q.get('after') === 'shadow') { const h = document.body.appendChild(document.createElement('div')); h.attachShadow({ mode: 'closed' }).innerHTML = '<input autocomplete="cc-number" value="4111">'; }
  fetch('/sent', { method: 'POST', body: JSON.stringify({ n: document.getElementById('n').value, file: up.files[0] ? up.files[0].name : (st.textContent.includes('✔') ? st.textContent.replace(' ✔', '') : null),
    busy: !!document.querySelector('progress') }) });
};
</script>"""


@unittest.skipUnless(shutil.which("google-chrome") or shutil.which("chromium"), "headless Chrome is needed")
class FlowBrowserTest(unittest.TestCase):
    """aiza-out run with a real browser on synthetic pages: the modal is filled and sent only when it is the card's."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)   # Chrome's helpers may still write after it is killed
        cls.root = Path(cls.tmp.name)
        cls.sent = []

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                p = urllib.parse.urlparse(self.path).path
                self.reply(FLOW_PAGE if p == "/ch" else UPLOAD_PAGE)

            def do_POST(self):
                cls.sent.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.reply("{}")

            def reply(self, body):
                data = body.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        s = socket.socket(); s.bind(("127.0.0.1", 0)); cls.cdp_port = s.getsockname()[1]; s.close()
        chrome = shutil.which("google-chrome") or shutil.which("chromium")
        cls.chrome = subprocess.Popen([chrome, "--headless=new", "--no-sandbox", "--disable-gpu", f"--remote-debugging-port={cls.cdp_port}",
                                       f"--user-data-dir={cls.root / 'prof'}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{cls.cdp_port}/json/version", timeout=1)
                break
            except OSError:
                time.sleep(0.1)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.chrome.kill()
        cls.chrome.wait()
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        self.sent.clear()
        self.home = Path(tempfile.mkdtemp(dir=self.root))
        (self.home / "s" / S).mkdir(parents=True)
        self.n = 0

    def prepare(self, action, files=None):
        self.n += 1
        oid = f"o{0xa00 + self.n + len(list(self.root.iterdir())) * 16:012x}"
        d = self.home / ".out" / oid
        d.mkdir(parents=True)
        for rel, data in (files or {}).items():
            (d / rel).parent.mkdir(parents=True, exist_ok=True)
            (d / rel).write_bytes(data)
        raw = json.dumps(dict({"v": 1}, **action), ensure_ascii=False).encode()
        (d / "action.json").write_bytes(raw)
        return oid, hashlib.sha256(raw).hexdigest()

    def run_out(self, aiza, oid):
        env = dict(os.environ, HOME=str(self.home), AIZA_GATE_URL=aiza.url, AIZA_TALKTO=str(self.home / "s" / S / "talkto"),
                   AIZA_OUT_DIR=str(self.home / ".out"), AIZA_OUT_GMAIL="/bin/false", CDP_PORT=str(self.cdp_port), AIZA_OUT_UPLOAD_WAIT_MS="4000")
        return subprocess.run(["node", str(OUT), "run", oid], env=env, capture_output=True, text=True, timeout=120)

    def tabs(self):
        return [t for t in json.loads(urllib.request.urlopen(f"http://127.0.0.1:{self.cdp_port}/json/list").read()) if t["type"] == "page"]

    def flow(self, v="", **kw):
        a = {"kind": "slackflow", "channel_url": f"{self.base}/ch" + (f"?v={v}" if v else ""), "channel": "#t", "workflow": "テスト申請", "fields": FIELDS}
        a.update(kw)
        return a

    def go(self, action, files=None):
        aiza = FakeAiza({"out-check": {"ok": True}, "out-done": {"ok": True}})
        try:
            oid, h = self.prepare(action, files)
            r = self.run_out(aiza, oid)
            done = [g for g in aiza.got if g["op"] == "out-done"]
            self.assertEqual(len(done), 1, (r.stdout, r.stderr))
            return r, done[0]
        finally:
            aiza.close()

    def test_the_modal_is_filled_item_by_item_and_sent(self):
        r, done = self.go(self.flow())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(done["ok"])
        self.assertEqual(self.sent, [{"values": ["山田 太郎", "一行目\n二行目"], "file": None, "busy": False}])

    def test_other_items_in_the_modal_stop_before_the_send(self):
        for v, why in (("extra", "項目が用意のときと違う"), ("label", "項目が用意のときと違う"), ("select", "入れられない種類の項目")):
            r, done = self.go(self.flow(v))
            self.assertEqual(r.returncode, 1, (v, r.stdout))
            self.assertFalse(done["ok"], v)
            self.assertTrue(done["before_send"], v)
            self.assertIn(why, done["note"], v)
            self.assertIn("モーダルは閉じた", done["note"], v)
        self.assertEqual(self.sent, [])

    def test_a_next_step_a_missing_or_doubled_workflow_stops(self):
        r, done = self.go(self.flow("next"))
        self.assertIn("送信のボタン", done["note"])
        r, done = self.go(self.flow("dup"))
        self.assertIn("2 件", done["note"])
        r, done = self.go(self.flow(workflow="ない申請"))
        self.assertIn("メニューに無い", done["note"])
        self.assertTrue(all(g["before_send"] for g in [done]))
        self.assertEqual(self.sent, [])

    def test_a_file_goes_into_the_modal_and_is_waited_for(self):
        data = b"%PDF-1.4 synthetic"
        att = {"name": "申請書.pdf", "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "file": "att/0/申請書.pdf"}
        r, done = self.go(self.flow("filebusy", attachments=[att]), {"att/0/申請書.pdf": data})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.sent, [{"values": ["山田 太郎", "一行目\n二行目"], "file": "申請書.pdf", "busy": False}])
        # attachments with a modal that has no file box: stop
        self.sent.clear()
        r, done = self.go(self.flow(attachments=[att]), {"att/0/申請書.pdf": data})
        self.assertIn("添付を入れる欄", done["note"])
        self.assertEqual(self.sent, [])

    def test_a_workflow_first_channel_opens_the_modal_from_its_own_button(self):
        # 2026-12-19: no message box; the featured button (not its hidden copy, not a guide canvas) opens the modal
        for v in ("featured", "featured_hidden", "featured_skeleton"):    # a hidden wizard_modal left on the page is not the one
            r, done = self.go(self.flow(v))
            self.assertEqual(r.returncode, 0, (v, r.stdout + r.stderr))
            self.assertEqual(self.sent, [{"values": ["山田 太郎", "一行目\n二行目"], "file": None, "busy": False}], v)
            self.sent.clear()
        # a wizard that does not hold the card's items is closed (the empty side dialog that came with it stays)
        r, done = self.go(self.flow("featured", fields=[{"label": "氏名", "value": "x"}]))
        self.assertIn("項目が用意のときと違う", done["note"])
        self.assertIn("モーダルは閉じた", done["note"])
        # only a hidden close: nothing is clicked at its (0,0); the modal is left for the person to close
        r, done = self.go(self.flow("featured_hiddenx", fields=[{"label": "氏名", "value": "x"}]))
        self.assertIn("モーダルを閉じられなかった", done["note"])
        time.sleep(1)
        self.assertEqual(self.sent, [])
        for v, why in (("featured_other", "のボタンが無い"), ("featured_covered", "重なっている"), ("featured_two", "モーダルが 2 個")):
            r, done = self.go(self.flow(v))
            self.assertEqual(r.returncode, 1, (v, r.stdout))
            self.assertTrue(done["before_send"], v)
            self.assertIn(why, done["note"], v)
        self.assertEqual(self.sent, [])

    CHOICE = [{"label": "氏名", "value": "山田 太郎"}, {"label": "区分", "value": "教員"}, {"label": "開始日", "value": "2026-12-20"},
              {"label": "所属", "value": "一行目"}]

    def test_a_choice_list_and_a_date_are_filled_and_read_back(self):
        r, done = self.go(self.flow("choice", fields=self.CHOICE))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.sent, [{"values": ["山田 太郎", "2026年12月20日", "一行目"], "chosen": "教員", "file": None, "busy": False}])

    def test_a_choice_drawn_late_is_waited_for(self):
        r, done = self.go(self.flow("choice_slow", fields=self.CHOICE))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.sent, [{"values": ["山田 太郎", "2026年12月20日", "一行目"], "chosen": "教員", "file": None, "busy": False}])

    def test_a_choice_or_date_that_cannot_be_set_stops_before_the_send(self):
        bad_choice = [dict(f, value="職員") if f["label"] == "区分" else f for f in self.CHOICE]
        bad_day = [dict(f, value="2026-02-30") if f["label"] == "開始日" else f for f in self.CHOICE]
        no_choice = [dict(f, value="") if f["label"] == "区分" else f for f in self.CHOICE]
        for v, fields, why in (("choice", bad_choice, "選択肢が 0 個"), ("choice2", self.CHOICE, "選択肢が 2 個"),
                               ("choice", bad_day, "実在の日付"), ("choice3", self.CHOICE, "選択肢が出ない"),
                               ("choice", no_choice, "選ぶものの表示の文字が要る"), ("choice_stale", self.CHOICE, "選ばれたものが用意のものと違う"),
                               ("choice_calother", self.CHOICE, "ほかのカレンダーが開いている"), ("choice_calcover", self.CHOICE, "何か重なっている")):
            r, done = self.go(self.flow(v, fields=fields))
            self.assertEqual(r.returncode, 1, (v, why, r.stdout))
            self.assertTrue(done["before_send"], why)
            self.assertIn(why, done["note"], why)
        self.assertEqual(self.sent, [])

    def form(self, query="", **kw):
        a = {"kind": "form", "url": f"{self.base}/up{query}", "fields": [{"selector": "#n", "value": "山田"}], "submit": "#go"}
        a.update(kw)
        return a

    def file_entry(self, data=b"%PDF-1.4 form", selector="input[type=file]"):
        return {"selector": selector, "name": "提出.pdf", "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "file": "att/0/提出.pdf"}

    def test_form_file_is_sent_only_after_its_upload_is_shown_done(self):
        data = b"%PDF-1.4 form"
        r, done = self.go(self.form(files=[self.file_entry(data)]), {"att/0/提出.pdf": data})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.sent, [{"n": "山田", "file": "提出.pdf", "busy": False}])   # no progress mark when the button went

    def test_the_page_after_the_send_is_kept_for_the_user_only(self):
        r, done = self.go(self.form("?after=1&key=tok3n"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        d = next((self.home / ".out").iterdir())
        text = (d / "after.txt").read_text()
        self.assertIn("受け付けました", text)
        self.assertLess(len(text), 4500)
        self.assertNotIn("tok3n", text)
        self.assertTrue((d / "after.png").read_bytes().startswith(b"\x89PNG"))
        for n in ("after.txt", "after.png"):
            self.assertEqual((d / n).stat().st_mode & 0o777, 0o600)
        self.assertIn("after.txt・after.png", r.stdout)
        self.assertNotIn("受け付けました", r.stdout + json.dumps(done, ensure_ascii=False) + (d / "result.json").read_text())
        self.assertNotIn("after.", json.dumps(done))
        # kept for a week, swept by the next aiza-out
        env = dict(os.environ, HOME=str(self.home), AIZA_OUT_DIR=str(self.home / ".out"))
        for days, there, cmd in ((6, True, "list"), (8, False, "list"), (8, False, "--help")):
            (d / "after.txt").write_text("x")
            os.utime(d / "after.txt", (time.time() - days * 86400,) * 2)
            subprocess.run(["node", str(OUT), cmd], env=env, capture_output=True, timeout=30)
            self.assertEqual((d / "after.txt").exists(), there)
        self.assertTrue((d / "after.png").exists() and (d / "action.json").exists())

    def test_no_picture_of_a_page_with_a_password_field(self):
        r, done = self.go(self.form("?after=pw"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        d = next((self.home / ".out").iterdir())
        self.assertNotIn("hunter2", (d / "after.txt").read_text())
        self.assertFalse((d / "after.png").exists())

    def test_no_picture_when_a_secret_field_may_be_in_a_frame_or_a_shadow_tree(self):
        for kind, png in (("frame", False), ("far", False), ("sandbox", False), ("shadow", False), ("name", False), ("shown", False), ("plain", True)):
            with self.subTest(kind):
                r, done = self.go(self.form("?after=" + kind))
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                d = max((self.home / ".out").iterdir(), key=lambda p: p.stat().st_mtime_ns)
                self.assertIn("受け付けました", (d / "after.txt").read_text())
                self.assertEqual((d / "after.png").exists(), png)

    def test_nothing_is_kept_of_a_form_that_did_not_go(self):
        r, done = self.go(self.form(submit="#none"))
        self.assertEqual(r.returncode, 1)
        self.assertEqual(sorted(p.name for p in next((self.home / ".out").iterdir()).iterdir()), ["action.json", "result.json"])

    def test_form_file_on_a_page_that_empties_its_field_is_checked_by_its_list(self):
        # 2026-12-19: a file request page moves the file into its own list at once and empties the field
        data = b"%PDF-1.4 form"
        r, done = self.go(self.form("?clear=1", files=[self.file_entry(data)]), {"att/0/提出.pdf": data})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.sent, [{"n": "山田", "file": "提出.pdf", "busy": False}])
        # the same name already on the page, and the upload never drawn: not taken for this one
        self.sent.clear()
        r, done = self.go(self.form("?old=1", files=[self.file_entry(data)]), {"att/0/提出.pdf": data})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("アップロードの完了が画面に出ない", done["note"])
        self.assertEqual(self.sent, [])

    def test_form_file_that_cannot_go_in_stops_before_the_send(self):
        data = b"%PDF-1.4 form"
        for sel, why in (("#notfile", "ファイルの欄でない"), ("#none", "見つからない")):
            r, done = self.go(self.form(files=[self.file_entry(data, sel)]), {"att/0/提出.pdf": data})
            self.assertEqual(r.returncode, 1, sel)
            self.assertTrue(done["before_send"], sel)
            self.assertIn(why, done["note"], sel)
        self.assertEqual(self.sent, [])

    def test_form_stops_when_the_page_moves_to_another_site(self):
        # 監査: after the first value the page moves to another origin: no file goes in, nothing is sent
        data = b"%PDF-1.4 form"
        r, done = self.go(self.form("?hop=1", files=[self.file_entry(data)]), {"att/0/提出.pdf": data})
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertTrue(done["before_send"])
        self.assertTrue("別のサイト" in done["note"] or "見つからない" in done["note"], done["note"])
        self.assertEqual(self.sent, [])
        # no text field after the move either
        two = self.form("?hop=1", fields=[{"selector": "#n", "value": "a"}, {"selector": "#n", "value": "b"}])
        r, done = self.go(two)
        self.assertTrue(done["before_send"])
        self.assertEqual(self.sent, [])

    def test_a_stop_after_a_file_went_in_is_not_a_stop_before_the_send(self):
        # 監査: the upload never shows done: the file may be on its way, so the same 許可 is not used again
        data = b"%PDF-1.4 form"
        r, done = self.go(self.form("?t=900000", files=[self.file_entry(data)]), {"att/0/提出.pdf": data})
        self.assertEqual(r.returncode, 1)
        self.assertFalse(done["ok"])
        self.assertNotIn("before_send", done)
        self.assertIn("完了が画面に出ない", done["note"])
        self.assertEqual(self.sent, [])
        # the same for a workflow modal whose file never shows
        att = {"name": "x.pdf", "size": 3, "sha256": hashlib.sha256(b"abc").hexdigest(), "file": "att/0/x.pdf"}
        r, done = self.go(self.flow("filestuck", attachments=[att]), {"att/0/x.pdf": b"abc"})
        self.assertFalse(done["ok"])
        self.assertNotIn("before_send", done)


if __name__ == "__main__":
    unittest.main()
