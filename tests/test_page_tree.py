"""The work tree's ⋯ panels, its drag and its people view, in headless
Chrome against the stand-in backend (the deployment notes): what the
user picks and types there goes to the store as the right request.
- 🧑‍🤝‍🧑 共有: who sees (self / lab) and who writes (chips, the name
  filter, Enter on one match); やめる sends nothing;
- 🤖 AI のセッションを作る: 新規 makes the session and ties the node to it,
  既存 picks one from the session list's folder tree;
- 🌳 枝を作る by a title or from a GitHub repository (owner/name checked);
- 🏷️ 名前を変更, ✓ 済みにする, 📁 the root's session folder;
- someone else's node: 🤛 引き取る, 💬 参照 (no ✍ 共同作業 by oneself since 2026-12-08);
- ↕ 並べ替え: a row dragged before another or into one;
- 人と AI: each open leaf in the column of who holds it.

    python3 -m unittest discover -s tests -v
"""
import json
import re
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

from page_harness import NEW, T0, serve
from page_run import budget, steps_js, with_until
from test_page_flow import CHROME

A, B, D = "n00000000000a", "n00000000000b", "n00000000000d"   # 親の仕事, 子の仕事 (under A), 共有の仕事 (v's)
E = "n00000000000e"   # one more root of mine (tree_extra)
G = "n00000000000g"   # a 要判断 under it whose sessions moved on (受け持ったチャット, 2026-11-29)
EXTRA = [{"id": E, "parent": None, "title": "三つ目の仕事", "created_ts": T0}]   # after 親の仕事 (T0 - 100)
HELD = [{"id": G, "parent": E, "title": "判断の枝", "created_ts": T0, "ball": {"kind": "person", "who": "u", "text": "案を見て"},
          "held": [{"session": "aaaaaaaaaa01", "owner": "u", "role": "lead", "from": T0 - 7200, "to": T0 - 3600,
                    "label": "前の係", "ball": {"kind": "person", "text": "案を見て"}},
                   {"session": "cccccccccc01", "owner": "v", "role": "helper", "from": T0 - 7200, "to": T0 - 3600}]}]
# a branch with a 説明 (2026-12-15, the user), and one without
H, J = "n00000000000h", "n00000000000j"
DESCS = [{"id": H, "parent": E, "title": "説明の枝", "created_ts": T0,
          "desc": {"text": "何を: 枝に説明の欄。\nなぜ: 木だけで続きができるように。\n済み: 両ホストに配備。\n四行目。", "by": "u", "ts": T0}},
         {"id": J, "parent": E, "title": "説明なし", "created_ts": T0}]
EXTRA_OF = {"受け持ったチャット: 直しを頼む": EXTRA + HELD, "the 説明": EXTRA + DESCS}   # only that case has it (the others count rows)
F1 = "f0000000001"
# v's tree moved to the top by this user (tree_top): the cases below work on it there. One never
# moved starts in 共有されたもの (2026-12-08; FOLDERS_OF).
FOLDERS = {"folders": [{"id": F1, "name": "研究"}], "assign": {}, "tree_top": ["n00000000000d"]}
FOLDERS_NEW = {"folders": [{"id": F1, "name": "研究"}], "assign": {}, "tree_top": []}
FOLDERS_OF = {"another's tree in the shared section": FOLDERS_NEW}
QUERY_OF = {"a first look": "?firstlook"}

# The page opened on the list; the to-do list's tree; then each step (JS run
# in the page) with the wait before the next. `out` (with the page's errors)
# is written into the page for the test to read.
PROBE = with_until(r"""
(function () {
  const out = {};
  window.__alerts = [];
  window.confirm = () => true; window.prompt = () => null; window.alert = (m) => window.__alerts.push(String(m));
  // A made-up pointer cannot be captured (no such pointer is down).
  Element.prototype.setPointerCapture = function () {};
  // The clipboard of a page nobody looks at waits for a permission forever.
  Object.defineProperty(navigator, "clipboard", { value: { writeText: async (s) => { window.__copied = s; } } });
  const q = (sel) => document.querySelector(sel);
  const menu = () => [...document.querySelectorAll(".tmenu")].find((m) => !m.hidden);
  const more = (id) => { const b = q(`.wtree [data-id="${id}"] button.tmore`); if (b) b.click(); else out.missing = "⋯ " + id; };
  const press = (root, text) => {
    const bs = [...(root || document).querySelectorAll("button")].filter((x) => !x.disabled);
    const b = bs.find((x) => x.textContent.trim() === text) || bs.find((x) => x.textContent.includes(text));  // 「結ぶ」 and 「GitHub と結ぶ」
    if (b) b.click(); else out.missing = (out.missing ? out.missing + "; " : "") + text;
  };
  const item = (text) => press(menu(), text);
  // A row of 仕事's list selected (its title tapped once): the top row's ＋ work on it.
  const sel = (id) => { const b = q(`.wtree [data-id="${id}"] .tmain`); if (b) b.click(); else out.missing = "row " + id; };
  const field = (root, i) => [...root.querySelectorAll("input:not([type=radio]), select")].filter((x) => !x.hidden && !x.closest("[hidden]"))[i || 0];
  const set = (el, v) => { el.value = v; el.dispatchEvent(new Event("input", { bubbles: true })); el.dispatchEvent(new Event("change", { bubbles: true })); };
  const enter = (el) => el.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
  const texts = (sel) => [...document.querySelectorAll(sel)].map((e) => e.textContent.trim());
  const ptr = (el, type, y) => el.dispatchEvent(new PointerEvent(type, { button: 0, pointerId: 7, clientY: y, clientX: 10, bubbles: true }));
  const mid = (id, f) => { const r = q(`.wtree .tnode[data-id="${id}"]`).getBoundingClientRect(); return r.top + r.height * f; };
  const steps = [
    // 仕事's tree (the deployment notes 段5): the work tree in the list's folders.
    [() => q("#work-views a[data-view=tree]").click(), 900],
    [() => {}, 900],
  ].concat(__STEPS__);
  let i = 0;
  function next() {
    if (i === steps.length) {
      out.alerts = window.__alerts;
      out.hash = location.hash;
      out.errors = (window.__aizaPageErrors || ["no checkPage"]).concat(window.__jsErrors || []);
      const pre = document.createElement("pre"); pre.id = "probe-out";
      pre.textContent = JSON.stringify(out); document.body.appendChild(pre);
      return;
    }
    const [fn, wait] = steps[i++];
    try { fn(); } catch (e) { out.thrown = String(e) + " (step " + i + ")"; }
    setTimeout(next, wait);
  }
  setTimeout(next, 2500);
})();
""")

# name: [(js, wait ms)]
CASES = {
    # 2026-12-08: another's tree no one moved starts in 共有されたもの (by its owner), not at the top
    "another's tree in the shared section": [
        ("out.top = !!q('#sessions .wtree [data-id=\"n00000000000d\"]')", 100),
        ("q('#shared-toggle-btn').click()", 300),
        # a folder row since 2026-12-16: its name read
        ("const f = [...document.querySelectorAll('#shared-list .shared-folder')].find((b) => b.querySelector('.folder-name').textContent === 'v'); out.owner = f ? '📁 ' + f.querySelector('.folder-name').textContent : null; if (f) f.click()", 500),
        ("out.shared = !!q('#shared-list .wtree [data-id=\"n00000000000d\"]')", 100),
    ],
    # a browser that never opened or closed a tree: every tree closed at first (the root's child hidden)
    "a first look": [
        (f"out.root = !!q('.wtree [data-id=\"{A}\"]'); out.child = !!q('.wtree [data-id=\"{B}\"]');"
         " out.kept = localStorage.getItem('aiza-tree-closed')", 100),
    ],
    # the session's 共有の欄 (share.js drawShareSection, 2026-12-06): everyone sees it (lab), a person named
    # edits it too (members); each sent as it is pressed
    "share": [
        (f"more('{A}')", 500), ("item('共有')", 500),
        ("const p = menu().querySelector('.share-sec'); out.caption = p.querySelector('.share-caption').textContent;"
         " out.offered = [...p.querySelectorAll('datalist option')].map((o) => o.value);"
         " out.writeEveryone = !p.querySelector('.mode option[value=write]').disabled; p.querySelector('.add').click()", 1500),
        ("const p = menu().querySelector('.share-sec'); const t = p.querySelector('.target'); t.value = 'user'; t.dispatchEvent(new Event('change'));"
         " out.readUser = !p.querySelector('.mode option[value=read]').disabled; out.mode = p.querySelector('.mode').value;"
         " p.querySelector('.username').value = 'w'; p.querySelector('.add').click()", 1500),
    ],
    "share, closed": [
        (f"more('{A}')", 500), ("item('共有')", 500),
        ("out.panel = !!menu().querySelector('.share-sec'); document.body.click()", 1000),
        ("out.menu = !!menu()", 100),
    ],
    # ▶'s 新規 opens the start screen (the deployment notes 段3) with the item filled in.
    "work: a new session": [
        # its ⋯'s 🤖 AI のセッションを作る (2026-11-28: in the list's ⋯ again)
        (f"more('{A}')", 500), ("item('チャットを始める')", 800),
        ("out.places = [...q('#place').options].map((o) => o.value); out.title = q('#label').value;"
         " out.note = q('#start-note .what').textContent; set(q('#label'), 'T1'); q('#create-btn').click()", 2500),
    ],
    # 置く場所 (the deployment notes 段4): from the top's ⋯ AI のセッションを作る, an item of a tree.
    "the start screen's place: a tree item": [
        ("q('#top-place-row > .row-more').click(); q('#top-place-row .make-session-btn').click()", 800),
        ("const p = q('#start-place'); out.options = [...p.options].map((o) => o.value);"
         " out.words = [...p.options].map((o) => [o.value.slice(0, 2), o.textContent.trim()]);"
         " const mark = () => q('#start-place-row .nsb-icon .ic svg').innerHTML; out.marks = [mark()];"
         " const f = [...p.options].find((o) => o.value.startsWith('f:')); if (f) { p.value = f.value; p.dispatchEvent(new Event('change')); out.marks.push(mark()); }"
         f" p.value = 'n:{A}'; p.dispatchEvent(new Event('change'));"
         " out.marks.push(mark());"
         " out.label = q('#label').value; out.note = q('#start-note:not([hidden]) .what').textContent; q('#create-btn').click()", 2500),
    ],
    "受け持ったチャット: 直しを頼む": [
        (f"out.rowHeld = texts('.wtree [data-id=\"{G}\"] .tvis').join('|')", 100),
        (f"more('{G}')", 500), ("item('受け持ったチャット')", 500),
        ("out.held = [...menu().querySelectorAll('.theld')].map((r) => r.firstChild.textContent);"
         " out.buttons = [...menu().querySelectorAll('.theld')].map((r) => r.querySelectorAll('button, a.jump').length); out.openIsLink = [...menu().querySelectorAll('.theld a.jump')].map((a) => a.textContent + ' ' + /#[0-9a-f]+$/.test(a.getAttribute('href')));"
         " set(field(menu().querySelector('.theld')), '二つ目の案に'); press(menu().querySelector('.theld'), '直しを頼む')", 1500),
    ],
    "work: a new session, not linked": [
        (f"more('{A}')", 500), ("item('チャットを始める')", 800),
        ("q('#start-link').checked = false; q('#create-btn').click()", 2500),
    ],
    "child by a title": [
        # its ⋯'s 🌳 枝を作る (2026-11-28: in the list's ⋯ again)
        (f"more('{A}')", 500), ("item('枝を作る')", 500),
        ("const v = field(menu(), 0); set(v, '小さな仕事'); enter(v)", 1500),
    ],
    "child from GitHub": [
        (f"more('{A}')", 500), ("item('枝を作る')", 500), ("press(menu(), 'GitHub と結ぶ')", 300),
        ("const p = menu(); set(field(p, 0), 'not a repo'); press(p, '結ぶ')", 300),
        ("out.note = [...menu().querySelectorAll('.tpane span')].map((e) => e.textContent).join('|')", 100),
        ("const p = menu(); set(field(p, 0), 'org/repo'); press(p, '結ぶ')", 1500),
    ],
    "the 説明": [
        # shown under the title, two lines until tapped
        (f"const d = q('.wtree [data-id=\"{H}\"] .tdesc'); out.shown = d && d.textContent; out.folded = d && !d.classList.contains('open');"
         f" out.none = !q('.wtree [data-id=\"{J}\"] .tdesc'); d && d.click()", 400),
        (f"out.opened = q('.wtree [data-id=\"{H}\"] .tdesc').classList.contains('open')", 100),
        # ✎ 説明を書き直す: the old text in the field; the same text sends nothing; a new one is sent
        (f"more('{H}')", 500), ("item('説明を書き直す')", 500),
        ("const a = menu().querySelector('textarea'); out.old = a.value; out.left = menu().querySelector('.tdesc-left').textContent;"
         " press(menu(), '保存')", 500),
        (f"more('{H}')", 500), ("item('説明を書き直す')", 500),
        ("const a = menu().querySelector('textarea'); a.value = '新しい説明'; a.dispatchEvent(new Event('input', { bubbles: true })); press(menu(), '保存')", 1500),
        # one without: ✎ 説明を書く; the store's refusal shown in the panel, in the page's words
        (f"more('{J}')", 500), ("item('説明を書く')", 500),
        ("const a = menu().querySelector('textarea'); a.value = 'x@example.com'; press(menu(), '保存')", 1500),
        ("out.err = (menu() && menu().querySelector('.tdesc-err') || {}).textContent", 100),
    ],
    "rename and done": [
        (f"more('{B}')", 500), ("item('名前を変更')", 500),
        ("const v = field(menu(), 0); set(v, '子の仕事'); enter(v); out.sameKept = !!menu(); set(v, '新しい名前'); enter(v)", 1500),
        (f"more('{B}')", 500), ("item('済みにする')", 1500),
    ],
    "the root's session folder": [
        (f"more('{A}')", 500), ("item('置くフォルダ')", 500),
        ("const p = menu(); out.choices = [...field(p, 0).options].map((o) => o.textContent);"
         " set(field(p, 0), '+new'); out.parents = [...field(p, 1).options].map((o) => o.textContent);"
         f" set(field(p, 1), '{F1}'); set(field(p, 2), '新しい箱'); press(p, '決める')", 1500),
        (f"more('{E}')", 500), ("item('置くフォルダ')", 500),
        (f"const p = menu(); set(field(p, 0), '{F1}'); press(p, '決める')", 1500),
    ],
    "someone else's: take over": [
        (f"more('{D}')", 500), ("item('引き取る')", 500),
        ("out.note = q('#start-note .what').textContent; q('#create-btn').click()", 1500,
         "document.getElementById('start-modal').hidden && location.hash.length > 1"),
    ],
    # ✍ 共同作業 by oneself is gone (2026-12-08, the user's decision): 🤛 引き取る stays
    "someone else's: no co-work": [
        (f"more('{D}')", 500), ("out.items = [...menu().querySelectorAll('button')].map((b) => b.textContent.trim())", 100),
    ],
    "someone else's: a reference": [
        (f"more('{D}')", 500), ("item('参照')", 500),
        ("const p = menu(); out.token = field(p, 0).value; press(p, 'コピーする')", 500),
        ("out.note = [...menu().querySelectorAll('span')].map((e) => e.textContent).join('|'); out.copied = window.__copied", 100),
    ],
    "drag": [
        ("q('#list-arrange-btn').click()", 500),   # ↕ at 仕事's tree's top (段4)
        ("out.grips = [...document.querySelectorAll('.wtree .tnode[data-id]')].filter((r) => r.querySelector('.tgrip')?.textContent === '⠿').map((r) => r.dataset.id)", 100),
        # 三つ目 onto the top of 親の仕事: before it, among the roots
        (f"const g = q('.wtree .tnode[data-id=\"{E}\"] .tgrip'); ptr(g, 'pointerdown', mid('{E}', 0.5));"
         f" ptr(g, 'pointermove', mid('{A}', 0.1)); out.mark = q('.wtree .tnode[data-id=\"{A}\"]').className; ptr(g, 'pointerup', mid('{A}', 0.1))", 1500),
        # 子の仕事 onto the middle of 三つ目: its child
        (f"const g = q('.wtree .tnode[data-id=\"{B}\"] .tgrip'); ptr(g, 'pointerdown', mid('{B}', 0.5));"
         f" ptr(g, 'pointermove', mid('{E}', 0.5)); ptr(g, 'pointerup', mid('{E}', 0.5))", 1500),
        # a tap on ⠿ (no move): nothing
        (f"const g = q('.wtree .tnode[data-id=\"{E}\"] .tgrip'); ptr(g, 'pointerdown', mid('{E}', 0.5)); ptr(g, 'pointerup', mid('{E}', 0.5))", 1500),
    ],
    # 人と AI is part of 🙋 番ごと now (the deployment notes 段5): the tree's open
    # items no session of mine holds, by whose turn; nobody's folded.
    # ↕: a tree in no folder dragged onto a folder row goes in that folder (2026-11-26, the user).
    "drag a tree into a folder": [
        ("q('#list-arrange-btn').click()", 500),
        (f"const g = q('.wtree .tnode[data-id=\"{E}\"] .tgrip'); const f = q('#sessions > .session-row[data-folder-id=\"{F1}\"]').getBoundingClientRect();"
         f" ptr(g, 'pointerdown', mid('{E}', 0.5)); ptr(g, 'pointermove', f.top + f.height / 2);"
         f" out.mark = q('#sessions > .session-row[data-folder-id=\"{F1}\"]').className; ptr(g, 'pointerup', f.top + f.height / 2)", 1500),
    ],
    "people": [
        ("q('#work-views a[data-view=search]').click()", 900),
        ("out.groups = texts('#state-results .group.turns'); out.rows = texts('#state-results .tree .tnode .tmain');"
         " q('#state-results .group.turns.none').click()", 300),
        ("out.unfolded = texts('#state-results .tree .tnode .tmain').length", 100),
    ],
}


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageTreeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(max_workers=4) as pool:
            cls.results = dict(zip(CASES, pool.map(lambda k: cls.run_case(CASES[k], extra=EXTRA_OF.get(k),
                                                                          folders=FOLDERS_OF.get(k, FOLDERS),
                                                                          query=QUERY_OF.get(k, "")), CASES)))

    @staticmethod
    def run_case(steps, static=None, extra=None, folders=FOLDERS, query=""):
        """static: another copy of the page's files (a check that these
        tests notice it broken)."""
        js = steps_js(steps)
        srv = serve(PROBE.replace("__STEPS__", js), **({"static": static} if static else {}),
                    folders=folders, tree_extra=extra or EXTRA)
        try:
            with tempfile.TemporaryDirectory() as prof:
                url = f"http://127.0.0.1:{srv.server_address[1]}/agents/{query}"
                budget_ms = budget(steps, 6000)
                r = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={prof}",
                                    f"--virtual-time-budget={budget_ms}", "--window-size=420,900", "--dump-dom", url],
                                   capture_output=True, text=True, timeout=120)
        finally:
            srv.shutdown()
            srv.server_close()
        m = re.search(r'<pre id="probe-out">(.*?)</pre>', r.stdout, re.S)
        if not m:
            return {"unfinished": True, "log": srv.state["log"]}
        out = json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">"))
        out["log"] = srv.state["log"]
        out["folders"] = srv.state["folders"]
        return out

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out)
        self.assertNotIn("missing", out)
        self.assertEqual(out["errors"], [])
        return out

    @staticmethod
    def posted(out, path):
        return [b for m, p, b in out["log"] if m == "POST" and p == path]

    def tree_ops(self, out):
        return self.posted(out, "/tree")

    def test_share(self):
        out = self.got("share")
        self.assertEqual(out["caption"], "共有 — 全員は見るだけ・名前の人は編集も")
        self.assertEqual(out["offered"], ["v", "w"])                  # not the owner (me)
        self.assertFalse(out["writeEveryone"])                        # everyone: sees it only
        self.assertFalse(out["readUser"])                             # a person named: edits it too
        self.assertEqual(out["mode"], "write")
        self.assertEqual(self.tree_ops(out), [{"op": "update", "id": A, "visibility": "lab"},
                                              {"op": "update", "id": A, "members": ["w"]}])

    def test_share_closed_sends_nothing(self):
        out = self.got("share, closed")
        self.assertTrue(out["panel"])
        self.assertEqual(self.tree_ops(out), [])
        self.assertFalse(out["menu"])

    def test_work_in_a_new_session(self):
        out = self.got("work: a new session")
        self.assertIn("dev", out["places"])
        self.assertIn("mail", out["places"])
        self.assertIn("ssh:winbox", out["places"])            # any place: the start screen's
        self.assertEqual(out["title"], "親の仕事")   # the item's title to start with
        self.assertIn("のチャットになります", out["note"])
        made = self.posted(out, "/sessions")
        self.assertEqual(len(made), 1)
        self.assertEqual({k: made[0][k] for k in ("preset", "label", "skip_permissions")},
                         {"preset": "claude-chat", "label": "T1", "skip_permissions": True})   # 会話だけ is the default
        self.assertIn("「親の仕事」", made[0]["initial_message"])
        self.assertIn("指示を待ってください", made[0]["initial_message"])
        self.assertEqual(self.tree_ops(out), [{"op": "update", "id": A, "links": {"session": NEW["id"]}}])
        self.assertEqual(out["hash"], "#" + NEW["id"])

    def test_the_start_screens_place_is_a_tree_item(self):
        out = self.got("the start screen's place: a tree item")
        self.assertEqual(out["options"][0], "")                 # (in no folder)
        self.assertIn("n:" + A, out["options"])
        # no icon fits in an option: a folder is its name alone, a tree item begins with ・
        for value, word in out["words"]:
            self.assertEqual(word.startswith("・"), value == "n:", word)
        self.assertEqual(len(out["marks"]), len(set(out["marks"])), out["marks"])   # the mark follows the choice
        self.assertEqual(out["label"], "親の仕事")
        self.assertIn("のチャットになります", out["note"])
        made = self.posted(out, "/sessions")
        self.assertEqual(len(made), 1)
        self.assertIn("「親の仕事」", made[0]["initial_message"])
        self.assertEqual(self.tree_ops(out), [{"op": "update", "id": A, "links": {"session": NEW["id"]}}])

    def test_held_sessions_and_asking_to_fix(self):
        out = self.got("受け持ったチャット: 直しを頼む")
        self.assertIn("🕘 前の係", out["rowHeld"])           # the 要判断 row names who held it
        self.assertEqual(len(out["held"]), 2)
        self.assertIn("🧭 前の係", out["held"][0])
        self.assertIn("案を見て", out["held"][0])
        self.assertIn("🐝 v さんのチャット", out["held"][1])  # someone else's: whose only, no buttons
        self.assertEqual(out["buttons"], [3, 0])   # 開く, 直しを頼む, この文を消す (the deployment notes); none on another's
        self.assertEqual(out["openIsLink"], ["開く true"])   # 開く is a jump: a link to the session (the deployment notes)
        self.assertEqual(self.tree_ops(out), [{"op": "fix", "id": G, "session": "aaaaaaaaaa01", "text": "二つ目の案に"}])

    def test_a_new_session_left_unlinked(self):
        out = self.got("work: a new session, not linked")
        made = self.posted(out, "/sessions")
        self.assertEqual(len(made), 1)
        self.assertNotIn("initial_message", made[0])
        self.assertEqual(self.tree_ops(out), [])

    def test_child_by_a_title(self):
        out = self.got("child by a title")
        self.assertEqual(self.tree_ops(out), [{"op": "add", "parent": A, "title": "小さな仕事", "visibility": "self", "title_typed": True}])   # typed: its title_via (2026-12-10)

    def test_child_from_github(self):
        out = self.got("child from GitHub")
        self.assertIn("owner/name の形で書いてください", out["note"])
        self.assertEqual(self.tree_ops(out), [{"op": "update", "id": A, "links": {"repo": "org/repo"}},
                                              {"op": "sync", "id": A}])

    def test_the_desc(self):
        out = self.got("the 説明")
        self.assertIn("何を: 枝に説明の欄。", out["shown"])
        self.assertTrue(out["folded"])
        self.assertTrue(out["none"])
        self.assertTrue(out["opened"])
        self.assertTrue(out["old"].startswith("何を: 枝に説明の欄。"))
        self.assertIn("あと", out["left"])
        self.assertEqual([b for b in self.tree_ops(out) if b.get("op") == "desc"],
                         [{"op": "desc", "id": H, "text": "新しい説明"}, {"op": "desc", "id": J, "text": "x@example.com"}])
        self.assertEqual(out["err"], "メールアドレスの形の語があります(メールアドレスは書かない)")

    def test_rename_and_done(self):
        out = self.got("rename and done")
        self.assertTrue(out["sameKept"])   # the same title: nothing sent, the panel stays
        self.assertEqual(self.tree_ops(out), [{"op": "update", "id": B, "title": "新しい名前", "title_typed": True},
                                              {"op": "update", "id": B, "state": "done"}])

    def test_the_roots_session_folder(self):
        out = self.got("the root's session folder")
        self.assertIn("研究", out["choices"])
        self.assertIn("研究 の下に作る", out["parents"])
        ops = self.posted(out, "/folders/ops")
        self.assertEqual(len(ops), 2)
        put, root = ops[0]["ops"]
        self.assertEqual((put["op"], put["folder"]["name"], put["folder"]["parent"]), ("put", "新しい箱", F1))
        self.assertEqual(root, {"op": "tree_root", "node": A, "folder": put["folder"]["id"]})
        self.assertEqual(ops[1]["ops"], [{"op": "tree_root", "node": E, "folder": F1}])
        roots = {f["name"]: f["tree_roots"] for f in out["folders"]["folders"]}
        self.assertEqual(roots, {"研究": [E], "新しい箱": [A]})

    def test_take_over_someone_elses(self):
        out = self.got("someone else's: take over")
        self.assertIn("引き取ります", out["note"])
        ops = self.tree_ops(out)
        self.assertEqual([(o["op"], o["id"], o["preset"]) for o in ops], [("take", D, "claude-chat")])   # 会話だけ is the default
        self.assertEqual(out["hash"], "#aaaaaaaaaa09")

    def test_no_co_work_in_someone_elses(self):
        out = self.got("someone else's: no co-work")
        self.assertFalse([x for x in out["items"] if x.startswith("✍")], out["items"])
        self.assertTrue([x for x in out["items"] if x.startswith("🤛")], out["items"])
        self.assertFalse([p for m, p, _ in out["log"] if p.endswith("/join")])

    def test_a_reference_to_someone_elses(self):
        out = self.got("someone else's: a reference")
        self.assertTrue(out["token"].startswith("[AI座参照 s:v/cccccccccc01 "), out["token"])
        self.assertIn("参照をコピーしました", out["note"])
        self.assertEqual(out["copied"], out["token"])

    def test_anothers_tree_starts_in_the_shared_section(self):
        out = self.got("another's tree in the shared section")
        self.assertFalse(out["top"])
        self.assertTrue(out["owner"] and out["owner"].startswith("📁 v"), out["owner"])
        self.assertTrue(out["shared"])

    def test_a_first_look_has_the_trees_closed(self):
        out = self.got("a first look")
        self.assertTrue(out["root"])
        self.assertFalse(out["child"])
        self.assertIn(A, json.loads(out["kept"]))   # kept from then on

    def test_drag(self):
        out = self.got("drag")
        self.assertEqual(out["grips"], [A, B, D, E])   # v's root too: only to put it in a folder of mine (段4)
        self.assertIn("drop-before", out["mark"])
        ops = self.tree_ops(out)
        self.assertEqual(len(ops), 2, ops)
        self.assertEqual((ops[0]["id"], "parent" in ops[0]), (E, False))
        self.assertEqual(ops[0]["order"], T0 - 100 - 1)              # just before 親の仕事 (made at T0 - 100)
        self.assertEqual((ops[1]["id"], ops[1]["parent"]), (B, E))

    def test_a_tree_dragged_into_a_folder(self):
        out = self.got("drag a tree into a folder")
        self.assertIn("drop-into", out["mark"])
        self.assertEqual(self.posted(out, "/folders/ops"), [{"ops": [{"op": "tree_root", "node": E, "folder": F1}]}])
        self.assertEqual(self.tree_ops(out), [])

    def test_people(self):
        out = self.got("people")
        # 子の仕事 is mine, but its session is in the list already (🙋 あなたの番): not again here.
        self.assertEqual(out["groups"], ["○ まだ誰も持っていない (2)"])
        self.assertEqual(out["rows"], [])                             # nobody's: folded
        self.assertEqual(out["unfolded"], 2)


if __name__ == "__main__":
    unittest.main()
