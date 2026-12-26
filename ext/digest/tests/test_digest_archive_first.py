"""新着まとめのアーカイブ is first in 🗄 アーカイブ, over the finished trees and the folders (2026-12-26, the user)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

import test_page_folders as PF  # noqa: E402
import test_page_tree_views as TV  # noqa: E402
from page_harness import sessions  # noqa: E402
from page_run import budget, run_page  # noqa: E402
from test_page_flow import CHROME  # noqa: E402

PUT = dict(sessions({"rev": 0})[-4], id="dddddddddd09", label="片付けた新着", archived=True, stopped=True, alive=False, group="digest")
SETTINGS = {"ext": ["digest"], "folders": {"folders": [{"id": "digest", "name": "Digest"}]}, "tree_extra": TV.EXTRA,
            "gets": {"/sessions": {"sessions": sessions({"rev": 0}) + [PUT]}}}


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class DigestArchiveFirstTest(unittest.TestCase):
    def test_first(self):
        steps = [
            ("", 1200),
            ("document.getElementById('archive-toggle-btn').click()", 500),
            ("const l = document.getElementById('archived-list');"
             " out.folds = [...l.querySelectorAll('.fold-row .fold-name')].map((e) => e.textContent);"
             " out.first = l.firstElementChild.id; out.rows = l.querySelectorAll(':scope > .session-row').length", 100)]
        out = run_page(PF.probe(steps), SETTINGS, budget(steps))
        self.assertNotIn("unfinished", out)
        self.assertNotIn("thrown", out)
        self.assertEqual(out["errors"], [])
        self.assertEqual((out["first"], out["folds"]), ("ext-archives", ["新着まとめのアーカイブ", "済んだ木"]))
        self.assertGreater(out["rows"], 0)


if __name__ == "__main__":
    unittest.main()
