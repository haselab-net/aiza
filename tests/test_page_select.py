"""Text to select and copy (2026-12-03, the user): a mouse
drag that leaves a selection inside what it was pressed on is not a click, so a session's row does
not open; a press that does not move still opens it; the chat's title can be selected.

    python3 -m unittest discover -s tests -v
"""
import unittest

import test_page_failures as F   # (not its class itself: unittest would run it here again)
from test_page_flow import CHROME

ROW = "document.querySelector('#view-list .session-row:not(.folder-row) .label')"
# a mouse press, the words of the row's title selected, the button let go 60 px to the right
DRAG = (f"const l = {ROW}, r = l.getBoundingClientRect();"
        " l.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, pointerType: 'mouse', clientX: r.left + 2, clientY: r.top + 4 }));"
        " const g = document.createRange(); g.selectNodeContents(l); getSelection().removeAllRanges(); getSelection().addRange(g);"
        " l.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, clientX: r.left + 62, clientY: r.top + 4 }));")
CLICK = (f"getSelection().removeAllRanges(); const l = {ROW}, r = l.getBoundingClientRect();"
         " l.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, pointerType: 'mouse', clientX: r.left + 2, clientY: r.top + 4 }));"
         " l.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, clientX: r.left + 2, clientY: r.top + 4 }));")
# (the stand-in opens a session first: back to the list)
BACK = ("document.getElementById('back-btn').click()", 1500)
CASES = {
    "a drag that selects": ({}, [BACK, (DRAG, 800), ("out.page = window.__aizaPage(); out.sel = getSelection().rangeCount ? getSelection().getRangeAt(0).toString() : ''", 100)]),
    "a click": ({}, [BACK, (CLICK, 1200), ("out.page = window.__aizaPage()", 100)]),
    "the chat's title": ({}, [BACK, (CLICK, 1500),
                              ("out.title = getComputedStyle(document.getElementById('chat-label')).userSelect;"
                               " out.link = getComputedStyle(document.createElement('a')).webkitUserDrag", 100)]),
}


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageSelectTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = {k: F.PageFailureTest.run_case(*v) for k, v in CASES.items()}

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out, out.get("thrown"))
        return out

    def test_a_drag_that_selects_does_not_open(self):
        out = self.got("a drag that selects")
        self.assertEqual(out["page"], "list")
        self.assertIn("login", out["sel"])

    def test_a_click_still_opens(self):
        self.assertEqual(self.got("a click")["page"], "chat")

    def test_the_chats_title_can_be_selected(self):
        self.assertNotEqual(self.got("the chat's title")["title"], "none")


if __name__ == "__main__":
    unittest.main()
