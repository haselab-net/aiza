"""A session's home branch shows 🏠 in the tree (2026-12-15, aiza-tree home), headless Chrome against the stand-in backend.

    python3 -m unittest discover -s tests -v
"""
import unittest

import test_page_tree as TT
from page_harness import T0
from page_run import run_page, steps_js
from test_page_flow import CHROME

R = "n0000000000r0"
EXTRA = [{"id": R, "parent": None, "title": "居場所の木", "created_ts": T0, "home_of": "aaaaaaaaaa01", "home_owner": "u"},
         {"id": "n0000000000k1", "parent": R, "title": "ふつうの枝", "created_ts": T0 + 1}]
STEPS = [("location.hash = '#tree=" + R + "'", 1500),
         ("out.rows = [...document.querySelectorAll('.wtree .tnode')].map((r) => r.textContent.trim().slice(0, 20))", 100)]


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class HomeMarkTest(unittest.TestCase):
    def test_only_the_home_has_the_mark(self):
        out = run_page(TT.PROBE.replace("__STEPS__", steps_js(STEPS)), {"faults": {}, "folders": TT.FOLDERS, "tree_extra": EXTRA},
                       6000 + sum(w for _, w in STEPS), height=1600)
        self.assertEqual(out["errors"], [])
        self.assertTrue([r for r in out["rows"] if "🏠 居場所" in r], out["rows"])
        self.assertTrue([r for r in out["rows"] if r.startswith("ふつうの枝")], out["rows"])
        self.assertFalse([r for r in out["rows"] if "🏠 ふつう" in r])
