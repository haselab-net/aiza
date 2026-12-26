"""The work tree's rows and folds, in headless Chrome against the stand-in
backend (the deployment notes): what a row says (その他 and the state of
the session holding it, 訳/原文, an issue, a repository, a desk report, the
cost), the folds (済みの枝, 済みの引き継ぎ, 終了済み) and the bar's filters,
＋ 新しい仕事; the ⋯ items the other tree tests leave (↩ 引き取りを取り消す,
↻ GitHub から読み直す, 共有(根で設定), Email in 🤖 AI のセッションを作る), the
balloon closing on a scroll; 週のまとめ with entries; /agents/#tree=<id>.

    python3 -m unittest discover -s tests -v
"""
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

import test_page_tree as TT
from page_harness import T0
from page_run import posted, run_page, steps_js
from test_page_flow import CHROME

A, B = TT.A, TT.B
R0, DR, FOL, TK = "n0000000000r0", "n0000000000d0", "n0000000000f0", "n0000000000t0"
K1, K2, K3, K4, K5, K6, K7 = ("n0000000000k%d" % i for i in range(1, 8))
S1 = "aaaaaaaaaa01"
EXTRA = [
    # someone else's ball (あなたの番's 皆, 2026-11-28)
    {"id": "n0000000000v0", "parent": None, "title": "人に頼んだ件", "created_ts": T0, "ball": {"kind": "person", "who": "v", "since": T0}},
    {"id": R0, "parent": None, "title": "整理の仕事", "created_ts": T0, "links": {"repo": "org/repo"}},
    {"id": K1, "parent": R0, "title": "済んだ枝", "state": "done", "created_ts": T0 + 1},
    {"id": K2, "parent": R0, "title": "渡した件", "state": "done", "created_ts": T0 + 2,
     "links": {"handoff": "h1", "session": S1}, "session_label": "s1", "session_owner": "u"},
    {"id": K3, "parent": R0, "title": "その他", "rest": True, "created_ts": T0 + 3, "links": {"session": S1}},
    {"id": K4, "parent": R0, "title": "開いた枝", "created_ts": T0 + 4, "tr": {"title": "Open branch", "ball": "訳の球"},
     "ball": {"kind": "ai", "text": "原の球", "since": T0}, "usage": {"cost": 0.5, "tokens": 100}, "links": {"session": "aaaaaaaaaa02"}},
    {"id": K5, "parent": R0, "title": "課題", "created_ts": T0 + 5, "links": {"issue": "org/repo#3"}},
    {"id": K6, "parent": R0, "title": "窓口", "created_ts": T0 + 6, "links": {"ref": "desk/u/1234/abc"},
     "report_pos": {"events": 5}},
    {"id": DR, "parent": None, "title": "終わった木", "state": "done", "created_ts": T0 + 7},
    {"id": FOL, "parent": A, "title": "合わせる枝", "follows": True, "created_ts": T0 + 8},
    {"id": TK, "parent": None, "title": "引き取った仕事", "created_ts": T0 + 9, "taken": {"by": "u", "state": "taken"}},
    {"id": K7, "parent": TK, "title": "その他", "rest": True, "created_ts": T0 + 10, "links": {"session": "aaaaaaaaaa77"}},
]
WEEK = {"back": 0, "since": T0 - 3 * 86400, "until": T0, "user": "u", "partial": False, "trees": [
    {"id": R0, "title": "親の仕事", "owner": "u", "session": None, "done": 1, "new": 1, "stuck": 1, "last": T0 - 3600,
     "stuck_ids": [{"id": B, "title": "子の仕事", "session": None}],
     "days": [{"date": time.strftime("%Y-%m-%d", time.localtime(T0 - 3600)), "events": [
         {"ts": T0 - 7200, "id": K4, "kind": "new", "title": "開いた枝", "parent": R0, "minor": False, "text": "開いた枝"},
         {"ts": T0 - 5000, "id": K4, "kind": "note", "title": "開いた枝", "parent": R0, "minor": False, "text": "途中の結果"},
         {"kind": "fold", "ts": T0 - 4000, "parent": R0, "title": "親の仕事", "n": 1, "events": [
             {"ts": T0 - 4000, "id": K1, "kind": "done", "title": "済んだ枝", "parent": R0, "minor": True}]},
         {"ts": T0 - 3600, "id": K4, "kind": "ball", "title": "開いた枝", "parent": R0, "minor": False,
          "ball": {"kind": "person", "who": "u", "need": "check"}}]}]}]}
TREE = "POST /tree"
ROWS = "out.rows = [...document.querySelectorAll('.wtree .tnode')].map((r) => r.querySelector('.tt, .tvis') ? " \
       "[...r.querySelectorAll('.tt, .tvis, .tstale, .ttr')].map((e) => e.textContent.trim()).join(' | ') : r.textContent.trim())"
# 仕事's tree's 出すもの (the deployment notes 段4)
BAR = "const bar = () => document.getElementById('tree-filter'); "
row = lambda i: f"q('.wtree .tnode[data-id=\"{i}\"]')"

# name: (faults, [(js, wait ms)])
CASES = {
    "the rows": ({}, [(ROWS + f"; out.issue = {row(K5)}.querySelector('a.tt').href; out.k4 = {row(K4)}.textContent", 100)]),
    "訳 and 原文": ({}, [
        (f"{row(K4)}.querySelector('.ttr').click()", 300),
        (f"out.orig = {row(K4)}.querySelector('.tt').textContent + ' | ' + {row(K4)}.querySelector('.ttr').textContent;"
         f" {row(K4)}.querySelector('.ttr').click()", 300),
        (f"out.back = {row(K4)}.querySelector('.tt').textContent", 100),
    ]),
    # A finished tree is in 🗄 アーカイブ (段4), not at the tree's end.
    "the folds": ({}, [
        (f"q('.wtree .tnode[data-id=\"{R0}\"] .done-toggle').click()", 300),
        (ROWS + "; q('.wtree .handoff-fold .tvis').click()", 300),
        ("out.hand = !!" + row(K2) + "; out.notHere = !" + row(DR) + "; q('#archive-toggle-btn').click()", 300),
        ("out.done = !!" + row(DR) + "; q('#archive-toggle-btn').click()", 300),
        ("out.folded = !" + row(DR), 100),
    ]),
    # 済みの引き継ぎ opened alone, its parent's finished branches still folded (2026-12-05, the user): the row is drawn and opens to them
    "the handoffs' fold alone": ({}, [
        ("out.handRow = (q('.wtree .handoff-fold .tvis') || {}).textContent; q('.wtree .handoff-fold .tvis').click()", 300),
        ("out.hand = !!" + row(K2) + "; out.k1 = !" + row(K1), 100),
    ]),
    # ...at every level, n of them (treeLayout itself): the top of the whole tree, under an item, one folder's roots
    "the handoffs' fold at every level": ({}, [(
        "const H = (id, parent) => ({ id, parent, title: id, state: 'done', created_ts: 1, links: { handoff: 'h' + id } });"
        " const nodes = [H('t1', null), H('t2', null), H('t3', null), { id: 'p', parent: null, title: 'p', created_ts: 1 },"
        " H('c1', 'p'), H('c2', 'p'), { id: 'd1', parent: 'p', title: 'd1', state: 'done', created_ts: 1 }];"
        " const c = treeContext({ user: 'u', nodes });"
        " const items = (roots) => treeLayout(c, roots).flatMap((g) => g.items);"
        " const seen = (roots) => { const it = items(roots); return {"
        "   hands: it.filter((i) => i.kind === 'hand').map((i) => i.pkey + ':' + i.count),"
        "   drawn: it.filter((i) => i.kind === 'node' && i.n.links && i.n.links.handoff).map((i) => i.n.id),"
        "   doneFold: (it.find((i) => i.kind === 'doneFold') || {}).count || 0,"
        "   doneBranches: (it.find((i) => i.kind === 'doneBranches') || {}).count || 0 }; };"
        " treeHandoffsShown.clear(); out.closed = seen(null);"
        " treeHandoffsShown.add(''); treeHandoffsShown.add('p'); out.open = seen(null);"
        " out.rootsOnly = seen(['t1', 't2', 't3']); treeHandoffsShown.clear(); treeRerender();", 100)]),
    # the day it was made, on the row and whole in the ⋯ (2026-12-05, the user): today, 25/12/3 for another year
    "the branch's day": ({}, [
        (f"out.k4 = {row(K4)}.querySelector('.tdate').textContent; out.r0 = {row(R0)}.querySelector('.tdate').textContent;"
         # on days the test names, not today's: the year's first week and the minute after midnight are days too
         " const day = (y, m, d, h, min) => new Date(y, m - 1, d, h, min).getTime(), Real = Date;"
         " const shorts = (now, thens) => { window.Date = class extends Real { constructor(...a) { super(...(a.length ? a : [now])); } };"
         "   try { return thens.map((x) => treeDateShort(x / 1000)); } finally { window.Date = Real; } };"
         " const ago = (y, m, d, h, min) => [0, 1, 3, 6, 7, 400].map((n) => day(y, m, d - n, h, min));"
         " out.short = shorts(day(2026, 6, 20, 12, 0), ago(2026, 6, 20, 12, 0));"
         " out.newYear = shorts(day(2027, 1, 3, 12, 0), ago(2027, 1, 3, 12, 0));"
         " out.midnight = shorts(day(2026, 6, 20, 0, 1), [day(2026, 6, 20, 0, 0), day(2026, 6, 19, 23, 59)]);"
         f" {row(K1)} || q('.wtree .tnode[data-id=\"{R0}\"] .done-toggle').click()", 300),
        (f"more('{K1}')", 300),
        ("out.when = (menu().querySelector('.tmenu-when') || {}).textContent", 100),
    ]),
    "a row's own open and close": ({}, [
        # a tap opens and closes it (2026-11-28: no selected row any more)
        (f"{row(R0)}.querySelector('.tmain').click(); out.sel = !{row(R0)}.classList.contains('tsel')", 300),
        (f"out.closed = !{row(K4)}; {row(R0)}.querySelector('.tmain').click()", 300),
        (f"out.open = !!{row(K4)}; {row(R0)}.querySelector('.tog').click()", 300),
        (f"out.part = !{row(K4)}", 100),
        (f"out.none = !{row(K4)}", 100),
    ]),
    # a branch's own Toggle (ChevronsDown, aria-pressed): finished branches hidden, then shown in their sibling place
    "the done row": ({}, [
        (f"const b = () => q('.wtree .tnode[data-id=\"{R0}\"] .done-toggle'); out.btn = b().tagName + ':' + b().getAttribute('aria-pressed');"
         " out.k1 = !!" + row(K1) + "; const r = b().getBoundingClientRect(); const hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);"
         " out.hit = [r.width, r.height, hit && (hit.closest('.done-toggle') ? 'toggle' : hit.className || hit.tagName)]; b().focus(); out.focused = document.activeElement === b(); b().click()", 300),
        (f"out.after = q('.wtree .tnode[data-id=\"{R0}\"] .done-toggle').getAttribute('aria-pressed'); out.k1after = !!" + row(K1)
         + f"; out.label = q('.wtree .tnode[data-id=\"{R0}\"] .done-toggle').getAttribute('aria-label'); out.noRow = !q('.wtree .done-branches')", 100),
    ]),
    "the filters": ({}, [
        ("q('#work-views a[data-view=ball]').click()", 300),
        # 人の番's 2nd row: あなたの番 | 皆の番, kept in this browser (2026-12-18, the user)
        ("out.you = [...document.querySelectorAll('.wtree .tnode[data-id]')].map((r) => r.dataset.id); q('#turn-scope-row [data-scope=all]').click()", 300),
        ("out.everyone = [...document.querySelectorAll('.wtree .tnode[data-id]')].map((r) => r.dataset.id);"
         " out.scope = q('#turn-scope-row .on').dataset.scope; out.scopeKept = localStorage.getItem('aiza-turn-scope');"
         " q('#turn-scope-row [data-scope=me]').click(); out.scopeBack = q('#turn-scope-row .on').dataset.scope;"
         " out.widths = [...document.querySelectorAll('#work-views a')].map((b) => Math.round(b.getBoundingClientRect().width));"
         " out.stuckMark = [...document.querySelectorAll('.wtree .tstale')].length; q('#work-views a[data-view=usage]').click()", 800),
        ("out.view = window.__aizaTab(); out.path = location.pathname; q('#work-views a[data-view=tree]').click()", 300),
    ]),
    # The top's ⋯ 仕事(木)を作る (2026-11-28; the title asked by ui.ask, trimmed).
    "＋ 新しい仕事": ({}, [
        ("window.prompt = () => ' 新しい木 '; q('#top-place-row > .row-more').click(); q('#top-place-row .make-tree-btn').click()", 1000),
    ]),
    "⋯ 引き取りを取り消す": ({}, [
        ("window.confirm = (m) => { out.asked = m; return true; }", 0),
        (f"more('{TK}')", 500), ("item('引き取りを取り消す')", 500), ("press(menu().querySelector('div'), '取り消す')", 1000),
    ]),
    # asked first (36 of aiza-verbs B, 2026-12-05): a no sends nothing
    "⋯ 引き取りを取り消す, no": ({}, [
        ("window.confirm = (m) => false", 0),
        (f"more('{TK}')", 500), ("item('引き取りを取り消す')", 500), ("press(menu().querySelector('div'), '取り消す')", 1000),
    ]),
    "⋯ GitHub から読み直す": ({TREE: [{"body": {"ok": True, "changed": 2}}]}, [
        (f"more('{R0}')", 500), ("item('GitHub から読み直す')", 1000),
        ("out.toast = (q('.undo-toast span') || {}).textContent", 100),
    ]),
    "⋯ GitHub から読み直す refused": ({TREE: [{"status": 500, "body": {"error": "だめ"}}]}, [
        (f"more('{R0}')", 500), ("item('GitHub から読み直す')", 1000),
    ]),
    "⋯ 共有(根で設定)": ({}, [
        (f"more('{FOL}')", 500), ("item('共有(根で設定)')", 500),
        ("out.note = [...menu().querySelectorAll('span')].map((e) => e.textContent).join('|'); out.panel = !!menu().querySelector('.share-sec')", 100),
    ]),
    # The start screen's 何で × どこで (the deployment notes 段3): the Email box has no Codex here.
    "⋯ AI のセッションを作る in Email": ({}, [
        # its ⋯'s 🤖 AI のセッションを作る (in the list's ⋯ again, 2026-11-28)
        (f"more('{A}')", 500), ("item('チャットを始める')", 800),
        ("const k = q('#kind'); k.value = 'codex'; k.dispatchEvent(new Event('change'));"
         " out.mailWithCodex = q('#place option[value=mail]').disabled;"
         " k.value = 'claude'; k.dispatchEvent(new Event('change'));"
         " out.mailWithClaude = q('#place option[value=mail]').disabled", 100),
    ]),
    "the balloon closes on a scroll": ({}, [
        (f"more('{A}')", 500), ("out.open = !!menu(); document.dispatchEvent(new Event('scroll'))", 300),
        ("out.closed = !menu()", 100),
    ]),
    "週のまとめ": ({"GET /tree/week": [{"every": True, "body": WEEK}]}, [
        ("q('#work-views a[data-view=usage]').click()", 1000),
        ("out.on = texts('#work-views a[aria-current=page]');"
         " out.first = q('#todo-modal .wf-body').firstElementChild.textContent;"
         " out.head = texts('#todo-modal .wf-tree > summary'); out.days = texts('#todo-modal .wf-sec > summary'); out.secOpen = [...document.querySelectorAll('#todo-modal .wf-sec')].map((d) => d.open); out.sticky = 'sticky'; document.querySelectorAll('#todo-modal .wf-sec > summary').forEach((x) => x.click());"
         " out.rows = [...document.querySelectorAll('#todo-modal .wf-dayset > .wf-ev')].map((r) => r.querySelector('.wf-ico').textContent + r.querySelector('.wf-what').textContent);"
         " out.fold = texts('#todo-modal .wf-fold > summary'); out.next = q('#todo-modal .wf-step:last-of-type').disabled;"
         " q('#todo-modal .wf-step').click()", 800),
        ("out.url = location.pathname + location.search", 100),
    ]),
    # A link to a node: 仕事's tree, with the node in sight (段5).
    "#tree= a folded one, one not there": ({}, [
        ("q('#work-views a[data-view=ball]').click()", 500),
        (f"location.hash = '#tree={K2}'", 1500),
        (f"out.shown = !!{row(K2)}; out.view = window.__aizaTab(); location.hash = '#tree=n0000000000zz'", 1500),
    ]),
}


def probe(steps):
    return TT.PROBE.replace("  const steps = [", BAR + "\n  const steps = [").replace("__STEPS__", steps_js(steps))


def run_case(faults, steps, static=None):
    return run_page(probe(steps), {"faults": faults, "folders": TT.FOLDERS, "tree_extra": EXTRA},
                    6000 + sum(w for _, w in steps), static=static, height=1600)


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageTreeViewsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(max_workers=4) as pool:
            cls.results = dict(zip(CASES, pool.map(lambda v: run_case(*v), CASES.values())))

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out)
        self.assertNotIn("missing", out)
        self.assertEqual(out["errors"], [])
        return out

    def test_what_the_rows_say(self):
        out = self.got("the rows")
        self.assertEqual(out["rows"], [
            "親の仕事", "子の仕事 | 5 日止まっている", "合わせる枝", "共有の仕事 | v", "人に頼んだ件",
            # a repository, a translated title, an issue, a desk report, その他 with its session's state
            "整理の仕事 | GitHub org/repo", "Open branch | 訳", "課題", "窓口 | 📮 desk · u · 1234",
            "その他 — 「s1」の作業 | 実行中 · 作業中",
            # the finished branches hidden (no row any more, 2026-12-18), and the handoff in its own fold (2026-12-05)
            "🔁 済みの引き継ぎ 1 件",
            "引き取った仕事", "その他(分ける前の作業の残り) | 担当のチャットはもうない"])   # the finished tree: in 🗄 アーカイブ (段4)
        self.assertEqual(out["issue"], "https://github.com/org/repo/issues/3")
        self.assertIn("訳の球", out["k4"])   # the ball translated too
        self.assertIn("≈$0.5", out["k4"])   # an earlier change: under $1 without trailing zeros

    def test_translation_and_original(self):
        out = self.got("訳 and 原文")
        self.assertEqual(out["orig"], "開いた枝 | 原文")
        self.assertEqual(out["back"], "Open branch")

    def test_the_folds_open(self):
        out = self.got("the folds")
        self.assertIn("済んだ枝", out["rows"])
        self.assertIn("🔁 済みの引き継ぎ 1 件", out["rows"])
        self.assertTrue(out["hand"])
        self.assertTrue(out["notHere"])
        self.assertTrue(out["done"])
        self.assertTrue(out["folded"])

    def test_the_handoffs_fold_opens_alone(self):
        out = self.got("the handoffs' fold alone")
        self.assertIn("済みの引き継ぎ 1 件", out["handRow"])
        self.assertTrue(out["hand"])          # drawn, though 済みの枝 is still folded
        self.assertTrue(out["k1"])            # ...which keeps the other finished branch

    def test_the_handoffs_fold_at_every_level(self):
        out = self.got("the handoffs' fold at every level")
        # folded: one row per level saying how many, none drawn; not among 終了済み or 済みの枝
        self.assertEqual(sorted(out["closed"]["hands"]), [":3", "p:2"])
        self.assertEqual((out["closed"]["drawn"], out["closed"]["doneFold"], out["closed"]["doneBranches"]), ([], 0, 0))
        self.assertEqual(out["open"]["drawn"], ["c1", "c2", "t1", "t2", "t3"])
        self.assertEqual(sorted(out["open"]["hands"]), [":3", "p:2"])
        self.assertEqual((out["open"]["doneFold"], out["open"]["doneBranches"]), (0, 0))
        self.assertEqual(sorted(out["rootsOnly"]["drawn"]), ["t1", "t2", "t3"])
        self.assertEqual(out["rootsOnly"]["hands"], [":3"])

    def test_the_branch_day(self):
        out = self.got("the branch's day")
        self.assertTrue(out["k4"])
        self.assertEqual(out["short"], ["今日", "昨日", "3日前", "6日前", "6/13", "25/5/16"])
        self.assertEqual(out["newYear"], ["今日", "昨日", "3日前", "6日前", "26/12/27", "25/11/29"])   # last year's from the 7th day
        self.assertEqual(out["midnight"], ["今日", "昨日"])
        self.assertRegex(out["when"], r"^できた: \d{4}/\d{1,2}/\d{1,2} \d\d:\d\d")

    def test_the_done_row(self):
        out = self.got("the done row")
        self.assertEqual((out["btn"], out["k1"], out["focused"]), ("BUTTON:false", False, True))
        self.assertEqual((out["after"], out["k1after"]), ("true", True))
        self.assertEqual(out["hit"][2], "toggle", out["hit"])   # a real tap reaches it
        self.assertIn("すぐ下の済んだ枝も出す", out["label"])
        self.assertTrue(out["noRow"])

    def test_a_row_opens_and_closes_and_its_mark_cycles(self):
        out = self.got("a row's own open and close")
        self.assertEqual([out[k] for k in ("sel", "closed", "open", "part", "none")], [True, True, True, True, True])

    def test_the_filters(self):
        out = self.got("the filters")
        self.assertEqual(out["you"], [A, B])                     # 子の仕事's ball is mine
        self.assertTrue(set(out["you"]) < set(out["everyone"]))  # 皆: someone else's balls too
        self.assertEqual((out["scope"], out["scopeKept"], out["scopeBack"]), ("all", "all", "me"))
        self.assertEqual(len(out["widths"]), 4)                  # 全部・人の番・探す・利用 (↕ is not a link)
        self.assertLessEqual(max(out["widths"]) - min(out["widths"]), 2)   # the four as wide
        self.assertGreater(out["stuckMark"], 0)                  # the N日止まり marks stay on the tree
        self.assertEqual((out["view"], out["path"]), ("work/usage", "/work/usage"))

    def test_a_new_job(self):
        out = self.got("＋ 新しい仕事")
        self.assertEqual(posted(out, TREE), [{"op": "add", "title": "新しい木"}])

    def test_untake(self):
        out = self.got("⋯ 引き取りを取り消す")
        self.assertEqual(posted(out, TREE), [{"op": "untake", "id": TK}])
        self.assertIn("止めてアーカイブ", out["asked"])
        self.assertEqual(posted(self.got("⋯ 引き取りを取り消す, no"), TREE), [])

    def test_resync_from_github(self):
        out = self.got("⋯ GitHub から読み直す")
        self.assertEqual(posted(out, TREE), [{"op": "sync", "id": R0}])
        self.assertEqual(out["toast"], "2 件を直しました")

    def test_resync_refused_is_said(self):
        out = self.got("⋯ GitHub から読み直す refused")
        self.assertEqual(out["alerts"], ["だめ"])

    def test_a_branch_that_follows_its_root_shares_from_the_root(self):
        out = self.got("⋯ 共有(根で設定)")
        self.assertIn("「親の仕事」の設定です", out["note"])
        self.assertTrue(out["panel"])

    def test_work_in_email_without_codex_is_claude(self):
        out = self.got("⋯ AI のセッションを作る in Email")
        self.assertEqual((out["mailWithCodex"], out["mailWithClaude"]), (True, False))

    def test_the_balloon_closes_on_a_scroll(self):
        out = self.got("the balloon closes on a scroll")
        self.assertTrue(out["open"])
        self.assertTrue(out["closed"])

    def test_the_week(self):
        out = self.got("週のまとめ")
        self.assertEqual(out["on"], ["📊 利用"])                      # 週の流れ is 利用's first tab
        self.assertTrue(out["first"].startswith("⏳"))                # the stuck branches first
        self.assertEqual(out["head"], ["🌳▼親の仕事済んだ 1・新しい 1・止まっている 1"])   # one tree: open, ▼ on its icon
        self.assertEqual(len(out["days"]), 2)                         # ⏳, the day
        self.assertTrue(out["days"][0].startswith("⏳▶") and out["days"][1].startswith("📅▶"))
        self.assertEqual(out["secOpen"], [False, False])              # closed at first
        self.assertEqual(out["sticky"], "sticky")                     # 表示するもの and the week stay put
        self.assertEqual(out["rows"], ["🌱枝ができた", "📝ノート", "🙋番 → 👀 あなた"])
        self.assertEqual(out["fold"], ["🔁▶ほか 1 件(親の仕事 の下の自動の枝)"])
        self.assertTrue(out["next"])                                  # no week after this one
        self.assertEqual(out["url"], "/work/week?back=1")             # ← 前の週

    def test_a_tree_link_opens_its_folds_and_one_not_there_is_said(self):
        out = self.got("#tree= a folded one, one not there")
        self.assertTrue(out["shown"])
        self.assertEqual(out["view"], "work/tree")
        self.assertEqual(out["alerts"], ["この枝は見られません(共有が外されたか、消されました)"])

if __name__ == "__main__":
    unittest.main()
