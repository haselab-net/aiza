"""Tabs as Radix's (2026-12-17): 状態/名前/仕事/全文 is one Tab stop, the arrows and Home/End move and choose, the
panel is tied to its tab; 仕事・設定 and the views are a nav with aria-current, not a tablist.

    python3 -m unittest test_tabs_keys -v
"""
import unittest

from page_run import run_page
from test_page_flow import CHROME
from test_page_top_bar import UNLOCKED, probe

KEY = "const key = (k) => document.activeElement.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true }));"
STEPS = [
    ("window.__s = document.querySelector('[data-mode=state]'); window.__n = document.querySelector('[data-mode=name]'); window.__w = document.querySelector('#search-bar [data-mode=work]'); window.__f = document.querySelector('[data-mode=full]');"
     "window.__n.click(); window.__n.focus();", 300),
    (KEY + "out.stops0 = [window.__n.tabIndex, window.__f.tabIndex]; out.panel = [window.__n.getAttribute('aria-controls'), window.__f.getAttribute('aria-controls')]; key('ArrowRight')", 200),
    (KEY + "out.work = document.activeElement === window.__w; key('ArrowRight')", 200),
    (KEY + "out.right = [document.activeElement === window.__f, window.__f.getAttribute('aria-selected'), window.__n.tabIndex, window.__f.tabIndex]; key('ArrowRight')", 200),
    (KEY + "out.wrap = document.activeElement === window.__s; key('End')"   # 状態 | 名前 | 仕事 | 全文: past the last is the first
   , 200),
    ("out.end = document.activeElement === window.__f; "
     "const nav = (id) => { const e = document.getElementById(id); return [e.tagName, e.getAttribute('role'), [...e.querySelectorAll('[role=tab]')].length]; };"
     "out.nav = [nav('tabs'), nav('work-views')]; out.cur = [...document.querySelectorAll('#tabs [aria-current]')].map((x) => x.dataset.tab)", 50),
]


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class TabsKeysTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_page(probe(STEPS), {"ext": [], "gets": UNLOCKED}, 3000 + sum(w for _, w in STEPS), start="/work/search", width=1200)

    def test_tabs(self):
        o = self.out
        self.assertNotIn("thrown", o, o.get("thrown"))
        self.assertEqual(o["stops0"], [0, -1], o)
        self.assertEqual(o["panel"], ["name-results", "search-results"], o)
        self.assertTrue(o["work"], o)
        self.assertEqual(o["right"], [True, "true", -1, 0], o)
        self.assertTrue(o["wrap"], o)
        self.assertTrue(o["end"], o)
        self.assertEqual(o["nav"], [["NAV", None, 0], ["NAV", None, 0]], o)
        self.assertEqual(o["cur"], ["work"], o)


if __name__ == "__main__":
    unittest.main()
