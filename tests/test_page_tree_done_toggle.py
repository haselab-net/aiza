"""A branch's Toggle for finished branches (2026-12-24, the user): ON shows the finished ones right under
that branch only, a level at a time; OFF is for that branch and everything under it, what each remembered
too. In headless Chrome against the stand-in backend.

    python3 -m unittest discover -s tests -v
"""
import unittest
from concurrent.futures import ThreadPoolExecutor

import test_page_tree as TT
from page_harness import T0
from test_page_flow import CHROME

R, O, D, OD, DD, DDD, P, PO, POD = ("n0000000000%s" % s for s in ("r1", "e1", "d1", "e2", "d2", "d3", "p1", "p2", "p3"))
N = lambda i, parent, done=False: {"id": i, "parent": parent, "title": i, "created_ts": T0, **({"state": "done"} if done else {})}
EXTRA = [N(R, None),
         N(O, R), N(OD, O, True),                       # an open branch with a finished one
         N(D, R, True), N(DD, D, True), N(DDD, DD, True),   # finished in finished in finished
         N(P, None), N(PO, P), N(POD, PO, True)]        # a root with no finished branch of its own
SEE = ("const see = (...ids) => ids.map((i) => { const r = q(`.wtree .tnode[data-id=\"${i}\"]`); if (!r) return '-';"
       " const b = r.querySelector('.done-toggle'); return !b ? 'row' : b.getAttribute('aria-pressed') === 'true' ? 'on' : 'off'; });"
       " const flip = (i) => q(`.wtree .tnode[data-id=\"${i}\"] .done-toggle`).click();"
       " const kept = () => JSON.parse(localStorage.getItem('aiza-tree-show-done') || '[]').sort();")
RS = "...see(%s)" % ", ".join(map(repr, (R, O, OD, D, DD, DDD)))
PS = "...see(%s)" % ", ".join(map(repr, (P, PO, POD)))


def flips(ids, rows):
    """out.seen: the rows before, then after each Toggle in ids is pressed."""
    return ([(SEE + f" out.seen = [[{rows}]]; flip('{ids[0]}')", 300)]
            + [(SEE + f" out.seen.push([{rows}]); flip('{i}')", 300) for i in ids[1:]]
            + [(SEE + f" out.seen.push([{rows}]); out.kept = kept()", 100)])


CASES = {
    "one level at a time, all off": flips([R, D, DD, O, R, R], RS),
    "off in the middle": flips([R, D, DD, O, D, D], RS),
    "a root with none of its own": flips([PO, P], PS),
}


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class DoneToggleTest(unittest.TestCase):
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

    def test_on_is_one_level_and_off_is_all_below(self):
        out = self.got("one level at a time, all off")
        self.assertEqual(out["seen"], [
            # R      O      OD     D      DD     DDD
            ["off", "off", "-", "-", "-", "-"],
            ["on", "off", "-", "off", "-", "-"],         # R on: only what is right under it
            ["on", "off", "-", "on", "off", "-"],
            ["on", "off", "-", "on", "on", "row"],
            ["on", "on", "row", "on", "on", "row"],
            ["off", "off", "-", "-", "-", "-"],          # R off: everything under it
            ["on", "off", "-", "off", "-", "-"]])        # on again: nothing remembered below
        self.assertEqual(out["kept"], [R])

    def test_off_in_the_middle_leaves_the_rest(self):
        out = self.got("off in the middle")
        self.assertEqual(out["seen"][-2:], [["on", "on", "row", "off", "-", "-"], ["on", "on", "row", "on", "off", "-"]])
        self.assertEqual(out["kept"], sorted([R, O, D]))

    def test_a_root_with_none_of_its_own_turns_off_what_is_below(self):
        out = self.got("a root with none of its own")
        self.assertEqual(out["seen"], [["row", "off", "-"], ["on", "on", "row"], ["row", "off", "-"]])
        self.assertEqual(out["kept"], [])


if __name__ == "__main__":
    unittest.main()
