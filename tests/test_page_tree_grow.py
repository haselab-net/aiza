"""The tree as it grows by itself (aiza-tree-grow, 2026-12-06), in headless Chrome against
the stand-in backend:
- G1: a 予定 (/tree's planned: true) is drawn faint, in its place under its parent;
- G4: the open children with later: true fold into one 「🗓 予定 N 件」 row per parent,
  opened by a press (they stay open: nothing is sent);
- the chats that joined a branch (joined) are named on its row (2026-12-24);
  and a question of one of them is in 「あなたの番」;
- G5: a branch made from past work (links.source) shows 📜 元のセッション in its pen, with 開く;

    python3 -m unittest tests.test_page_tree_grow -v
"""
import unittest
from concurrent.futures import ThreadPoolExecutor

from page_harness import T0
from test_page_flow import CHROME
import test_page_tree as TT
from test_page_tree import A, B

P, L1, L2, K, W = "n0000000000p1", "n0000000000l1", "n0000000000l2", "n0000000000k1", "n0000000000e1"
EXTRA = [
    {"id": P, "parent": A, "title": "予定の子", "created_ts": T0, "planned": True, "links": {"plan": "aaaaaaaaaa00"}},
    {"id": L1, "parent": A, "title": "たたむ一", "created_ts": T0, "later": True},
    {"id": L2, "parent": A, "title": "たたむ二", "created_ts": T0, "later": True},
    {"id": K, "parent": A, "title": "動いている子", "created_ts": T0, "links": {"source": "aaaaaaaaaa00"}, "source_owner": "u",
     "joined": [{"owner": "u", "session": "aaaaaaaaaa01", "role": "helper", "label": "手伝い", "ball": {"kind": "ai"}},
                {"owner": "u", "session": "aaaaaaaaaa02", "role": "review", "label": "見る係", "done_ts": 5, "ball": {"kind": "done"}}]},
    {"id": W, "parent": A, "title": "加わった人が聞く子", "created_ts": T0, "ball": {"kind": "ai"},
     "joined": [{"owner": "u", "session": "aaaaaaaaaa01", "role": "helper", "label": "聞く係", "ball": {"kind": "person"}}]},
]
ROWS = "out.rows = [...document.querySelectorAll('.wtree .tnode')].map((e) => e.textContent.replace(/\\s+/g, ' ').trim())"
CASES = {
    "fold": [
        (ROWS + "; out.faint = [...document.querySelectorAll('.wtree .tnode.tplanned')].map((e) => e.dataset.id);"
         " const r = q('.wtree .later-fold'); out.fold = r ? r.textContent.trim() : null;"
         " const j = q('.wtree .tjoined'); out.joined = j ? j.textContent.replace(/\\s+/g, ' ').trim() : null;"
         " out.op = r ? getComputedStyle(q('.wtree .tnode.tplanned > .tmain')).opacity : null", 200),
        ("q('.wtree .later-fold .tvis').click()", 400),
        ("out.opened = [...document.querySelectorAll('.wtree .tnode')].map((e) => e.dataset.id).filter(Boolean);"
         " out.unfold = q('.wtree .later-fold').textContent.trim()", 200),
    ],
    "turn": [
        ("q('#tree-filter [data-f=you]').click()", 400),
        ("out.ids = [...document.querySelectorAll('.wtree .tnode')].map((e) => e.dataset.id).filter(Boolean)", 200),
    ],
    "source": [
        (f"more('{K}')", 400), ("item('元のチャット')", 400),
        ("out.src = menu().textContent;"
         " out.btns = [...menu().querySelectorAll('button, a.jump')].map((x) => x.textContent.trim())", 200),
    ],
}


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageTreeGrowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(max_workers=3) as pool:
            cls.results = dict(zip(CASES, pool.map(lambda k: TT.PageTreeTest.run_case(CASES[k], extra=EXTRA), CASES)))

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out)
        self.assertEqual(out["errors"], [])
        return out

    def test_a_question_of_one_who_joined_is_your_turn(self):
        ids = self.got("turn")["ids"]
        self.assertIn(W, ids)
        self.assertNotIn(K, ids)

    def test_planned_is_faint_and_later_folds(self):
        out = self.got("fold")
        self.assertEqual(out["faint"], [P])
        self.assertEqual(float(out["op"]), 0.5)
        self.assertTrue(out["fold"].endswith("予定 2 件"), out["fold"])
        # 加わった人 (2026-12-24, 決まり 5): beside the branch, ✓ once it reported
        self.assertRegex(out["joined"] or "", r"手伝い.* · .*見る係")
        rows = " | ".join(out["rows"])
        self.assertIn("予定の子", rows)
        self.assertIn("動いている子", rows)
        self.assertNotIn("たたむ一", rows)
        self.assertIn(L1, out["opened"])
        self.assertIn(L2, out["opened"])
        self.assertIn(B, out["opened"])
        self.assertNotIn("🗓", out["unfold"])
        self.assertEqual([b for m, p, b in out["log"] if m == "POST" and p == "/tree"], [])   # folding sends nothing

    def test_source_session_is_shown(self):
        out = self.got("source")
        self.assertTrue(out["src"], out)
        self.assertIn("開く", out["btns"])
        self.assertEqual([b for m, p, b in out["log"] if m == "POST" and p == "/tree"], [])


if __name__ == "__main__":
    unittest.main()
