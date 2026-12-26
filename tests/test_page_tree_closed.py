"""A closed tree stays closed: the rows drawn under a root closed with ▶, in headless Chrome against the
stand-in backend (2026-12-15, the user).
Run it to see which rows remain for a root that has many sessions of the viewer's inside.

    python3 -m unittest discover -s tests -v
"""
import unittest

import test_page_tree as TT
from page_harness import T0
from page_run import run_page, steps_js
from test_page_flow import CHROME

R = "n0000000000r0"
# the stand-in's sessions: 01 running, 05 ended (stopped, still listed), 09 archived; the rest are not in the list at all
SIDS = ["aaaaaaaaaa01", "aaaaaaaaaa05", "aaaaaaaaaa09", "aaaaaaaaaa31", "aaaaaaaaaa32", "aaaaaaaaaa33"]
KIDS = [{"id": "n0000000000k%d" % i, "parent": R, "title": "枝%d" % i, "created_ts": T0 + i,
         "links": {"session": sid}, "session_owner": "u"} for i, sid in enumerate(SIDS, 1)]
EXTRA = [{"id": R, "parent": None, "title": "大きな木", "created_ts": T0}] + KIDS
ROWS = ("out.rows = [...document.querySelectorAll('.wtree .tnode, .wtree .tsession-wrap')].map((r) => r.dataset.sid ? 'session:' + r.dataset.sid"
        " : 'node:' + r.textContent.trim().slice(0, 14))")
row = lambda i: f"q('.wtree .tnode[data-id=\"{i}\"]')"
STEPS = [
    (f"{row(R)}.querySelector('.tmain').click()", 300),          # close it
    ("out.todo = [...document.querySelectorAll('.wtree .tnode')].length", 100),
    ("location.hash = '#tree=" + R + "'", 1500),                 # the 仕事 tab's tree (bare)
    (ROWS, 100),
]


def probe(steps):
    return TT.PROBE.replace("__STEPS__", steps_js(steps))


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class ClosedTreeTest(unittest.TestCase):
    def test_what_remains_when_it_is_closed(self):
        out = run_page(probe(STEPS), {"faults": {}, "folders": TT.FOLDERS, "tree_extra": EXTRA},
                       6000 + sum(w for _, w in STEPS), height=1600)
        self.assertEqual(out["errors"], [])
        at = next(i for i, r in enumerate(out["rows"]) if "大きな木" in r)
        rows = out["rows"][at:]            # the stand-in's own trees come before it
        # closed: the root, then only the chats the list shows (running and ended), never a branch's title
        self.assertFalse([r for r in rows if r.startswith("node:枝")], rows)
        self.assertEqual([r for r in rows if r.startswith("session:")], ["session:aaaaaaaaaa01", "session:aaaaaaaaaa05"])
