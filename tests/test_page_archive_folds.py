"""🗄 アーカイブ: 済んだ木 opens and closes like its other folds and this browser remembers it (2026-12-26, the
user). Headless Chrome, the stand-in backend.

    python3 -m unittest discover -s tests -v
"""
import unittest

import test_page_folders as PF
import test_page_tree_views as TV
from page_run import budget, run_page
from test_page_flow import CHROME

SHOWN = ("((d) => { const b = d.querySelector('#archived-list .done-trees-toggle');"
         " return [!!d.querySelector('.wtree .tnode[data-id=\"" + TV.DR + "\"]'), b && b.getAttribute('aria-expanded'),"
         " b && b.querySelector('.fold-name').textContent]; })")
PRESS = "document.querySelector('#archived-list .done-trees-toggle').click()"
OPEN = "document.getElementById('archive-toggle-btn').click()"
# the page opened again in this browser: a frame of it
AGAIN = ("const f = document.createElement('iframe'); f.id = 'again'; f.src = '/work'; f.style.cssText = 'width:420px;height:800px';"
         " document.body.appendChild(f)", 4000)
IN = "document.getElementById('again').contentDocument"


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageArchiveFoldsTest(unittest.TestCase):
    def run_steps(self, steps, **settings):
        out = run_page("if (window.top === window) {" + PF.probe(steps) + "}", settings, budget(steps))
        self.assertNotIn("unfinished", out)
        self.assertNotIn("thrown", out)
        self.assertEqual(out["errors"], [])
        return out

    def test_finished_trees_close_and_stay_closed(self):
        out = self.run_steps([
            (OPEN, 400),
            (f"out.first = {SHOWN}(document); {PRESS}", 300),
            (f"out.closed = {SHOWN}(document)", 100), AGAIN,
            (f"{IN}.getElementById('archive-toggle-btn').click()", 400),
            (f"out.again = {SHOWN}({IN}); {PRESS}", 300),
            (f"out.reopened = {SHOWN}(document)", 100)], tree_extra=TV.EXTRA)
        self.assertEqual(out["first"], [True, "true", "済んだ木"])
        self.assertEqual(out["closed"], [False, "false", "済んだ木"])
        self.assertEqual(out["again"], out["closed"])
        self.assertEqual(out["reopened"], out["first"])

    def test_a_finished_tree_found_by_name_opens_the_fold(self):
        out = self.run_steps([
            (OPEN, 400), (PRESS, 300),
            ("document.querySelector('#work-views a[data-view=search]').click(); document.getElementById('search-tab-name').click();"
             " const i = document.getElementById('search-input'); i.value = '終わった木'; i.dispatchEvent(new Event('input'))", 500),
            (f"document.querySelector('.name-hit[data-node=\"{TV.DR}\"]').click()", 900),
            (f"out.at = {SHOWN}(document)", 100)], tree_extra=TV.EXTRA)
        self.assertEqual(out["at"], [True, "true", "済んだ木"])


if __name__ == "__main__":
    unittest.main()
