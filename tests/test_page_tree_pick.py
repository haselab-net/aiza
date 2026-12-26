"""まとめて扱う in the work tree (the deployment notes まとめて扱う, 2026-12-10, the user via the aiza 担当):
while ↕, a long press on one's own item starts picking, a tap picks or drops; a picked item's ✎ is 「N 件の項目」:
✓ 済み (one with open branches left is skipped and said), ↩ 開き直す, 移す, 🗑 消す (asked) for all of them through
the store's update / remove; 「N 件に〜しました(失敗 M 件)」 with 取り消す; what failed stays picked; what is for one
item only is pale and says so; another item's ✎ is that one alone and the picking ends. In headless Chrome against
the stand-in backend.

    python3 -m unittest discover -s tests -v
"""
import unittest

from page_harness import T0
from test_page_flow import CHROME
import test_page_tree as PT
from test_page_tree import EXTRA, FOLDERS

E = "n00000000000e"
X1, X2 = "n0000000000x1", "n0000000000x2"
KIDS = [{"id": X1, "parent": E, "title": "小枝の一", "created_ts": T0 - 50}, {"id": X2, "parent": E, "title": "小枝の二", "created_ts": T0 - 40}]

LONG = "(id) => { const r = q(`.wtree .tnode[data-id=\"${id}\"]`); ptr(r, 'pointerdown', mid(id, 0.5)); }"
UP = "(id) => { const r = q(`.wtree .tnode[data-id=\"${id}\"]`); ptr(r, 'pointerup', mid(id, 0.5)); r.click(); }"   # the lift's click
TAP = "(id) => q(`.wtree .tnode[data-id=\"${id}\"] .tmain`).click()"
PICKED = "[...document.querySelectorAll('.wtree .tnode.picked')].map((r) => r.dataset.id)"
TOASTS = "[...document.querySelectorAll('.aiza-toast')].map((x) => x.textContent).join('|')"
MARK = "window.__mark = () => window.__log = (window.__log || 0);"

STEPS = [
    ("q('#list-arrange-btn').click(); window.prompt = (l, v) => v; window.confirm = () => true", 600),
    (f"({LONG})('{X1}')", 700),                                   # held: picks 小枝の一
    (f"({UP})('{X1}')", 1200),
    (f"({TAP})('{X2}'); out.band = q('.pick-band').textContent; ", 300),
    (f"out.picked = {PICKED}; out.checks = [...document.querySelectorAll('.wtree .tnode.pick-on .pick-check')].length;"
     f" more('{X1}')", 300),
    ("out.menu = [...menu().querySelectorAll('p, button')].map((b) => b.textContent.trim() + (b.classList.contains('only-one') ? ' (pale)' : ''));"
     " press(menu(), '🏷️')", 300),
    (f"out.oneOnly = {TOASTS}; out.stillOpen = !!menu()", 300),   # the pale one: said, the menu stays
    ("item('済みにする')", 1200),
    (f"out.doneToast = {TOASTS}; out.afterDone = {PICKED}; out.bandAfterDone = !!q('.pick-band');"
     " const u = [...document.querySelectorAll('.undo-toast button:not(.toast-key)')].pop(); if (u) u.click(); else out.missing = 'undo'", 1200),
    # E (its 小枝の二 open, not picked) and 小枝の一: E skipped and said, left picked
    (f"({LONG})('{E}')", 700),
    (f"({UP})('{E}')", 1200),
    (f"({TAP})('{X1}'); more('{E}')", 300),
    ("item('済みにする')", 1200),
    (f"out.skipToast = {TOASTS}; out.afterSkip = {PICKED}", 100),
    # 移す, the first of two refused: it stays picked
    (f"({TAP})('{X2}'); fetch('/agents/api/__faults', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }},"
     " body: JSON.stringify({ 'POST /tree': [{ status: 403, body: { error: 'not yours' } }] }) })", 300),
    (f"out.beforeMove = {PICKED}; more('{E}')", 300),
    ("item('移す')", 1500),
    (f"out.moveToast = {TOASTS}; out.afterMove = {PICKED}", 100),
    # 消す: asked with the count, the deepest first
    (f"({TAP})('{X1}'); more('{E}')", 300),
    ("item('消す')", 1500),
    (f"out.afterRemove = {PICKED}; out.bandAtEnd = !!q('.pick-band')", 100),
    # another item's ✎ while picking: that one alone, the picking ends
    (f"({LONG})('{X1}')", 700),
    (f"({UP})('{X1}')", 1200),
    (f"({TAP})('{X2}'); more('{E}')", 300),
    ("out.single = [...menu().querySelectorAll('button')].some((b) => b.textContent.includes('枝を作る')); out.bandSingle = !!q('.pick-band')", 100),
]


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageTreePickTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = PT.PageTreeTest.run_case(STEPS, extra=EXTRA + KIDS, folders=FOLDERS)

    def ops(self):
        return [b for m, p, b in self.out["log"] if m == "POST" and p == "/tree"]

    def test_all(self):
        out = self.out
        self.assertNotIn("unfinished", out)
        self.assertNotIn("thrown", out)
        self.assertNotIn("missing", out)
        self.assertEqual(out["errors"], [])
        self.assertIn("2 件", out["band"])
        self.assertEqual(out["picked"], [X1, X2])
        self.assertGreaterEqual(out["checks"], 3)
        self.assertEqual(out["menu"][0], "2 件の項目")
        self.assertIn("✓ 済みにする", out["menu"])
        self.assertIn("🗑 消す", out["menu"])
        self.assertIn("🏷️ 名前を変更 (pale)", out["menu"])
        self.assertIn("1件のときだけ", out["oneOnly"])
        self.assertTrue(out["stillOpen"])
        ops = self.ops()
        # ✓: the deepest first (both leaves: the later first), then 取り消す
        self.assertEqual(ops[0:2], [{"op": "update", "id": X2, "state": "done"}, {"op": "update", "id": X1, "state": "done"}])
        self.assertIn("2 件に「済みにする」をしました", out["doneToast"])
        self.assertEqual(out["afterDone"], [])
        self.assertFalse(out["bandAfterDone"])
        self.assertEqual(sorted(o["id"] for o in ops[2:4]), sorted([X1, X2]))
        self.assertTrue(all(o["state"] == "open" for o in ops[2:4]))
        # E skipped (小枝の二 open under it), 小枝の一 done
        self.assertEqual(ops[4], {"op": "update", "id": X1, "state": "done"})
        self.assertIn("飛ばしました", out["skipToast"])
        self.assertEqual(out["afterSkip"], [E])
        # 移す: E and 小枝の二 (小枝の二 under E comes along), the first refused stays picked
        self.assertEqual(out["beforeMove"], [E, X2])
        moves = [o for o in ops if o["op"] == "update" and "order" in o]
        self.assertEqual([o["id"] for o in moves], [E])
        self.assertIn("失敗 1 件", out["moveToast"])
        self.assertEqual(out["afterMove"], [E])
        removes = [o for o in ops if o["op"] == "remove"]
        self.assertEqual([o["id"] for o in removes], [X1, E])
        self.assertEqual(out["afterRemove"], [])
        self.assertFalse(out["bandAtEnd"])
        self.assertTrue(out["single"])
        self.assertFalse(out["bandSingle"])


if __name__ == "__main__":
    unittest.main()
