"""The tree's nesting as a sidebar's (2026-12-16): the indent one step per level (--tree-indent) and no
further past the 4th, a 1px line under an open branch's children, and 『この枝から見る』 from a
branch's ⋯ (only that branch, the way down above it: ↑, 全体 › …), in headless Chrome against the
stand-in backend.

    python3 -m unittest discover -s tests -v
"""
import unittest
from concurrent.futures import ThreadPoolExecutor

import test_page_tree as TT
from page_harness import T0
from test_page_flow import CHROME

R = "n0000000000r9"
C = ["n0000000000c%d" % i for i in range(1, 7)]   # C[0] at level 1 ... C[5] at level 6
EXTRA = [{"id": R, "parent": None, "title": "深い仕事", "created_ts": T0}]
for i, nid in enumerate(C):
    EXTRA.append({"id": nid, "parent": C[i - 1] if i else R, "title": "%d段目" % (i + 1), "created_ts": T0 + i})
EXTRA.append({"id": "n0000000000x1", "parent": C[5], "title": "葉", "created_ts": T0 + 9})
EXTRA.append({"id": "n0000000000w1", "parent": C[0], "title": "後の枝", "created_ts": T0 + 10, "later": True})

LEFT = "const left = (id) => Math.round(q(`.wtree .tnode[data-id=\"${id}\"] .tog`).getBoundingClientRect().left);"
IDS = "const ids = () => [...document.querySelectorAll('.wtree .tnode[data-id]')].map((r) => r.dataset.id);"
CASES = {
    "the indent and the line": [(
        LEFT + f" out.lefts = {[R] + C!r}.map(left);"
        f" const k = q('.wtree .tnode[data-id=\"{C[0]}\"]').parentElement;"
        " out.line = k ? getComputedStyle(k, '::before').width : null;"
        " out.frame = [...document.querySelectorAll('.wtree .tbox')].map((b) => getComputedStyle(b).borderLeftWidth);", 100)],
    # 予定 N 件 opened: its branches a step in, with a line from just under its own chevron (2026-12-24, the user)
    "the line under 予定": [
        ("q('.wtree .later-fold .tog').click()", 300),
        ("const f = q('.wtree .later-fold'), box = f.parentElement, line = getComputedStyle(box, '::before'), v = f.querySelector('svg').getBoundingClientRect();"
         " out.held = box.classList.contains('tbox') && !!box.querySelector('.tkids [data-id=n0000000000w1]');"
         " const b = box.getBoundingClientRect(); out.dx = Math.abs(b.left + parseFloat(line.left) - (v.left + v.width / 2));"
         " out.top = b.top + parseFloat(line.top) - v.top; out.foot = Math.abs(parseFloat(line.bottom)); out.mark = v.height;", 100)],
    "from this branch": [
        (f"more('{C[1]}')", 300),
        ("item('この枝から見る')", 400),
        (IDS + " out.from = ids(); out.path = q('.wtree .tree-path').textContent.replace(/\\s+/g, ' ').trim();"
         + LEFT + f" out.topLeft = left('{C[1]}'); q('.wtree .tree-path .tpath-up').click()", 400),
        (IDS + " out.up = ids()[0]; press(q('.wtree .tree-path'), '全体')", 400),
        (IDS + f" out.whole = ids().includes('{R}'); out.noPath = !q('.wtree .tree-path')", 100),
    ],
}


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageTreeFromTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(max_workers=2) as pool:
            cls.results = dict(zip(CASES, pool.map(lambda k: TT.PageTreeTest.run_case(CASES[k], extra=EXTRA), CASES)))

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out)
        self.assertNotIn("missing", out)
        self.assertEqual(out["errors"], [])
        return out

    def test_indent(self):
        out = self.got("the indent and the line")
        lefts = out["lefts"]   # levels 0..6; the window is narrow: 12px a level
        self.assertEqual([b - a for a, b in zip(lefts, lefts[1:])], [12, 12, 12, 12, 0, 0], lefts)
        self.assertEqual(out["line"], "1px")
        self.assertTrue(out["frame"] and all(w == "0px" for w in out["frame"]), out["frame"])

    def test_the_line_under_later(self):
        out = self.got("the line under 予定")
        self.assertTrue(out["held"])
        self.assertLessEqual(out["dx"], 1)
        self.assertTrue(out["mark"] * 15 / 24 < out["top"] <= out["mark"], out)   # under the V drawn (15 of 24), within its box
        self.assertEqual(out["foot"], 0)

    def test_from_this_branch(self):
        out = self.got("from this branch")
        self.assertEqual(out["from"][0], C[1])
        self.assertNotIn(R, out["from"])
        self.assertNotIn(C[0], out["from"])
        self.assertIn("全体›深い仕事›1段目›2段目", out["path"].replace(" ", ""))
        self.assertEqual(out["up"], C[0])
        self.assertTrue(out["whole"])
        self.assertTrue(out["noPath"])


if __name__ == "__main__":
    unittest.main()
