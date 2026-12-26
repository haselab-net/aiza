"""The tree is read whole once, then only what changed, and a 説明 the list cut is read whole when a row
shows, opens or edits it (2026-12-22, 画面が重い), headless Chrome against the stand-in backend.

    python3 -m unittest test_page_tree_light -v
"""
import unittest

import test_page_tree as TT
from page_harness import T0
from page_run import run_page, steps_js
from test_page_flow import CHROME

R, K, D = "n0000000000r0", "n0000000000k1", "n0000000000k2"
FULL = "頭の続きまで全部の説明"
EXTRA = [{"id": R, "parent": None, "title": "軽い木", "created_ts": T0},
         {"id": K, "parent": R, "title": "開いた枝", "created_ts": T0 + 1,
          "desc": {"text": "頭の続き", "by": "u", "more": True, "h": "h1"}},
         {"id": D, "parent": R, "title": "もう一つ", "created_ts": T0 + 2}]
ROW = "document.querySelector('.wtree .tnode[data-id=\"%s\"] .tdesc')"
STEPS = [("location.hash = '#tree=" + K + "'", 1500),
         ("out.head = " + ROW % K + ".textContent", 100),
         (ROW % K + ".click()", 800),
         ("out.full = " + ROW % K + ".textContent", 100),
         # a change since: one node renamed, one gone, one new; the others stay as read
         ("const m = treeMerge(Object.assign({v: 'a'}, treeData), {base: 'a', v: 'b', user: 'u', gone: ['%s'], changed:"
          " [Object.assign({}, treeNodeById('%s'), {title: '改名', desc: {text: '頭の続き', by: 'u', more: true, h: 'h1'}}),"
          " {id: 'new', parent: '%s', title: '新'}]});"
          " out.merged = m.nodes.filter((n) => [ '%s', '%s', 'new', '%s' ].includes(n.id)).map((n) => [n.id, n.title]);"
          " out.kept = m.nodes.find((n) => n.id === '%s').desc.text; out.v = m.v; out.extra = 'changed' in m" % (D, K, R, R, K, D, K), 100)]


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class TreeLightTest(unittest.TestCase):
    def test_cut_desc_and_merge(self):
        out = run_page(TT.PROBE.replace("__STEPS__", steps_js(STEPS)),
                       {"faults": {}, "folders": TT.FOLDERS, "tree_extra": EXTRA,
                        "gets": {"/tree/desc": {"desc": {K: {"text": FULL, "by": "u"}}}}},
                       6000 + sum(w for _, w in STEPS), height=1600)
        self.assertEqual(out["errors"], [])
        self.assertEqual(out["head"], "頭の続き")
        self.assertEqual(out["full"], FULL)
        self.assertEqual(out["merged"], [[R, "軽い木"], [K, "改名"], ["new", "新"]])
        self.assertEqual((out["kept"], out["v"], out["extra"]), (FULL, "b", False))

    def test_usage_goes_to_the_sessions_branches(self):
        steps = [("const d = treeUsage({user: 'u', usage: {s1: 2}, nodes: [{id: 'a', owner: 'u', links: {session: 's1'}},"
                  " {id: 'b', owner: 'v', links: {session: 's1'}}, {id: 'c', owner: 'u', links: {}, usage: {cost: 9}}]});"
                  " out.usage = d.nodes.map((n) => n.usage || null)", 100)]
        out = run_page(TT.PROBE.replace("__STEPS__", steps_js(steps)), {"faults": {}, "folders": TT.FOLDERS},
                       6000 + sum(w for _, w in steps), height=1600)
        self.assertEqual(out["errors"], [])
        self.assertEqual(out["usage"], [{"cost": 2}, None, None])

    def test_edit_reads_the_whole_text_first(self):
        # a finished branch's row brings none of its text: the field must never start from the cut one
        extra = [dict(EXTRA[0]), dict(EXTRA[1], desc={"text": "頭", "by": "u", "more": True, "h": "h1"})]
        steps = [("location.hash = '#tree=" + K + "'", 1500),
                 ("more('%s')" % K, 500), ("item('説明を書き直す')", 800),
                 ("out.field = menu().querySelector('textarea').value", 100)]
        out = run_page(TT.PROBE.replace("__STEPS__", steps_js(steps)),
                       {"faults": {}, "folders": TT.FOLDERS, "tree_extra": extra,
                        "gets": {"/tree/desc": {"desc": {K: {"text": FULL, "by": "u"}}}}},
                       6000 + sum(w for _, w in steps), height=1600)
        self.assertEqual(out["errors"], [])
        self.assertEqual(out["field"], FULL)


if __name__ == "__main__":
    unittest.main()
