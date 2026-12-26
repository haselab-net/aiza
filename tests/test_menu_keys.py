"""The ⋯ of the top bar behaves as shadcn's DropdownMenu (Radix): opened, the first item has the
focus and the menu is on top; ArrowDown/Up, Home/End and a typed letter move; Escape closes it and
returns to the button; Tab closes it.

    python3 -m unittest test_menu_keys -v
"""
import unittest

import test_page_failures as F
from page_run import run_page
from test_page_flow import CHROME
from test_page_top_bar import HELPERS, MAKE, UNLOCKED, probe

KEY = "const key = (k, o = {}) => doc(320).activeElement.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true, ...o }));"
STEPS = [
    (MAKE, 3500),
    (KEY + "const d = doc(320); window.__btn = d.getElementById('top-more-btn'); window.__btn.focus(); window.__btn.click()", 300),
    ("const d = doc(320), m = d.getElementById('top-more-menu'); const items = [...m.querySelectorAll('[role=menuitem]')].filter((x) => x.getClientRects().length);"
     "out.role = m.getAttribute('role'); out.n = items.length; out.first = d.activeElement === items[0]; out.top = m.matches(':popover-open');"
     "out.expanded = window.__btn.getAttribute('aria-expanded');"
     "window.__items = items; " + KEY + " key('ArrowDown')", 100),
    ("out.down = doc(320).activeElement === window.__items[1]; " + KEY + " key('End')", 100),
    ("out.end = doc(320).activeElement === window.__items[window.__items.length - 1]; " + KEY + " key('ArrowDown')", 100),
    ("out.wrap = doc(320).activeElement === window.__items[0]; " + KEY + " key('ArrowUp')", 100),
    ("out.up_wrap = doc(320).activeElement === window.__items[window.__items.length - 1]; " + KEY + " key('Home')", 100),
    ("out.home = doc(320).activeElement === window.__items[0]; " + KEY + " key('Escape')", 100),
    ("const d = doc(320); out.closed = d.getElementById('top-more-menu').hidden; out.back = d.activeElement === window.__btn; window.__btn.click()", 200),
    ("const d = doc(320); out.reopened = !d.getElementById('top-more-menu').hidden; " + KEY + " key('Tab')", 100),
    ("const d = doc(320); out.tab_closed = d.getElementById('top-more-menu').hidden", 50),
]


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class MenuKeysTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_page(probe(STEPS), {"ext": [], "gets": UNLOCKED}, 4000 + sum(w for _, w in STEPS), start="/work", width=500)

    def test_keys(self):
        o = self.out
        self.assertNotIn("thrown", o, o.get("thrown"))
        self.assertEqual(o["role"], "menu", o)
        self.assertGreaterEqual(o["n"], 2, o)
        for k in ("first", "top", "down", "end", "wrap", "up_wrap", "home", "closed", "back", "reopened", "tab_closed"):
            self.assertTrue(o[k], (k, o))
        self.assertEqual(o["expanded"], "true")


if __name__ == "__main__":
    unittest.main()
