"""ⓘ 説明を見る in the chat's bar (2026-12-05, the user), in
headless Chrome against the stand-in backend: the same mode as the list's ⓘ. While on, a tap on a
button shows what it does (its title) and does not do it; the key row's buttons now have one too.

    python3 -m unittest tests.test_page_chat_tips -v
"""
import unittest

import test_page_share as S
from page_harness import sessions
from test_page_flow import CHROME

S0 = "aaaaaaaaaa00"
SESS = sessions({"rev": 0})
SETTINGS = {"gets": {"/sessions": {"sessions": SESS}}}
TOASTS = "[...document.querySelectorAll('.aiza-toast span')].map((x) => x.textContent)"


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageChatTipsTest(unittest.TestCase):
    def test_long_explanation_wraps_and_scrolls(self):
        for width in (390, 1280):
            with self.subTest(width=width):
                out = S.run_case(SETTINGS, [
                    ("document.getElementById('tips-btn').click()", 100),
                    ("""const b = document.createElement('button');
                    b.title = '長い説明です。'.repeat(9) + 'a'.repeat(100);
                    document.body.appendChild(b); b.click();""", 150),
                    ("""const el = document.querySelector('.aiza-toast.explanation');
                    const s = el.firstElementChild, r = el.getBoundingClientRect();
                    out.wrap = s.clientHeight > parseFloat(getComputedStyle(s).lineHeight) * 2 &&
                      s.scrollWidth <= s.clientWidth + 1 && r.left >= 0 && r.right <= innerWidth;
                    const b = document.createElement('button');
                    b.title = '長い説明'.repeat(500) + '末尾'; document.body.appendChild(b); b.click();""", 150),
                    ("""const el = document.querySelector('.aiza-toast.explanation');
                    el.scrollTop = el.scrollHeight;
                    out.end = el.scrollTop > 0 && el.textContent.endsWith('末尾') &&
                      el.scrollHeight - el.clientHeight - el.scrollTop < 2 &&
                      document.querySelectorAll('.aiza-toast.explanation').length === 1;
                    document.getElementById('tips-btn').click();
                    out.gone = !document.querySelector('.aiza-toast.explanation');""", 100),
                ], width=width, height=844)
                self.assertEqual(out["errors"], [])
                for key in ("wrap", "end", "gone"):
                    self.assertTrue(out[key], out)

    def test_tips_in_the_chat(self):
        out = S.run_case(SETTINGS, [
            (f"location.hash = '#{S0}'", 1500),
            ("const b = document.getElementById('chat-tips-btn'), r = b.getBoundingClientRect();"
             " out.shown = r.width > 0 && r.height > 0 && r.right <= window.innerWidth; b.click()", 300),
            ("out.on = document.body.classList.contains('tips-on');"
             " out.both = document.getElementById('tips-btn').classList.contains('on');"
             " document.getElementById('share-btn').click()", 300),
            ("out.pane = document.getElementById('share-pane').classList.contains('visible');"
             " const esc = [...document.querySelectorAll('#key-modrow button')].find((x) => x.textContent === 'Esc');"
             " out.escTitle = esc && esc.title; out.untitled = [...document.querySelectorAll('#chat-header button, #key-modrow button, #key-grid button')]"
             ".filter((x) => !x.hidden && !x.title).map((x) => x.id || x.textContent); out.toasts = " + TOASTS, 100),
            ("document.getElementById('chat-tips-btn').click()", 300),
            ("out.off = !document.body.classList.contains('tips-on')", 100),
        ])
        self.assertEqual(out["errors"], [])
        self.assertTrue(out["shown"])
        self.assertTrue(out["on"])
        self.assertTrue(out["both"])                              # one mode with the list's ⓘ
        self.assertFalse(out["pane"])                             # ⋯ was not opened, only explained
        self.assertTrue(any(x.startswith("メニュー ☰") for x in out["toasts"]), out["toasts"])   # tips.js: what it is and what it opens
        self.assertIn("Escape", out["escTitle"])
        self.assertEqual(out["untitled"], [])
        self.assertTrue(out["off"])


if __name__ == "__main__":
    unittest.main()
