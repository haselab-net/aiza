"""Where the page's notes go (pops.js toast, aiza-model#ui-ops U8, 2026-12-05), in headless Chrome
against the stand-in backend, on a session's page:
- above the chat's input, and still above it when the input grows to several lines;
- above the on-screen keyboard (a stand-in visualViewport that shrinks);
- swiped sideways, a note goes away;
- the chat scrolled by hand: the notes step aside; a tap brings them back;
- while a note is up the chat has its height of room at the bottom (--toast-space), a chat at its
  bottom stays there, and the room goes with the note.

    python3 -m unittest discover -s tests -v
"""
import unittest

import test_page_failures as F   # (not its class itself: unittest would run it here again)
from test_page_flow import CHROME

FIRST = F.PAGE + "?limit=50"
HIST = {FIRST: [{"body": {"events": [F.ev(i, f"行 {i} " + "あ" * 80) for i in range(1, 40)], "has_more": False}}],
        F.STREAM: [{"sse": []}]}
GEO = r"""
  const box = () => document.querySelector('.aiza-toasts');
  const r = (e) => e ? e.getBoundingClientRect() : null;
  window.__geo = () => ({ toastBottom: box() ? Math.round(r(box()).bottom) : null, tb: box() ? box().style.getPropertyValue('--toast-bottom') : null, composerTop: Math.round(r(document.getElementById('composer')).top),
    n: box() ? box().children.length : 0, aside: box() ? box().classList.contains('aside') : null,
    space: getComputedStyle(document.documentElement).getPropertyValue('--toast-space').trim() });
  window.__atEnd = () => { const m = document.getElementById('messages'); return m.scrollHeight - m.scrollTop - m.clientHeight < 4; };
"""
SWIPE = r"""
  const t = document.querySelector('.aiza-toast'); const b = t.getBoundingClientRect(); const x = b.left + 20, y = b.top + 10;
  const pe = (type, dx) => t.dispatchEvent(new PointerEvent(type, { bubbles: true, clientX: x + dx, clientY: y, pointerId: 1 }));
  pe('pointerdown', 0); pe('pointermove', 40); pe('pointermove', 120); pe('pointerup', 120);
"""
CASES = {
    "above the input, and above it grown": (HIST, [
        (GEO + "window.aizaPops.toast('知らせ', { ms: 60000 })", 300),
        ("out.first = window.__geo(); const t = document.getElementById('text'); t.value = '1\\n2\\n3\\n4\\n5'; t.dispatchEvent(new Event('input', { bubbles: true }))", 400),
        ("out.grown = window.__geo()", 50),
    ]),
    "above the keyboard": (HIST, [
        (GEO + r"""
          const vv = new EventTarget(); vv.height = window.innerHeight - 300; vv.offsetTop = 0; vv.width = window.innerWidth;
          Object.defineProperty(window, 'visualViewport', { value: vv, configurable: true });
          window.aizaPops.toast('知らせ', { ms: 60000 })""", 300),
        ("out.kb = window.__geo(); out.seen = window.innerHeight - 300;"
         " window.visualViewport.height = window.innerHeight; window.visualViewport.dispatchEvent(new Event('resize'))", 300),
        ("out.closed = window.__geo()", 50),
    ]),
    "swiped away": (HIST, [
        (GEO + "window.aizaPops.toast('知らせ', { ms: 60000 })", 300),
        (SWIPE, 300),
        ("out.after = window.__geo()", 50),
    ]),
    "steps aside when scrolled by hand": (HIST, [
        (GEO + "window.aizaPops.toast('知らせ', { ms: 60000 })", 300),
        ("document.getElementById('messages').dispatchEvent(new TouchEvent('touchmove', { bubbles: true }))", 200),
        ("out.scrolled = window.__geo(); document.querySelector('.aiza-toast').click()", 200),
        ("out.tapped = window.__geo(); out.open = document.querySelector('.aiza-toast').classList.contains('open')", 50),
    ]),
    "room at the bottom of the chat": (HIST, [
        (GEO + "const m = document.getElementById('messages'); m.scrollTop = m.scrollHeight", 300),
        ("out.before = [window.__geo().space, window.__atEnd()]; window.__el = window.aizaPops.toast('知らせ', { ms: 60000 })", 400),
        ("out.up = [window.__geo().space, window.__atEnd()]; window.__el.remove()", 400),
        ("out.gone = [window.__geo().space, window.__atEnd()]", 50),
    ]),
}


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageToastTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = {k: F.PageFailureTest.run_case(*v) for k, v in CASES.items()}

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out, out.get("thrown"))
        self.assertEqual(out["errors"], [])
        return out

    def test_above_the_input_and_above_it_grown(self):
        out = self.got("above the input, and above it grown")
        self.assertLessEqual(out["first"]["toastBottom"], out["first"]["composerTop"])
        self.assertLess(out["grown"]["composerTop"], out["first"]["composerTop"])   # the input did grow
        self.assertLessEqual(out["grown"]["toastBottom"], out["grown"]["composerTop"])

    def test_above_the_keyboard(self):
        out = self.got("above the keyboard")
        self.assertLessEqual(out["kb"]["toastBottom"], out["seen"])
        self.assertGreater(out["closed"]["toastBottom"], out["kb"]["toastBottom"])

    def test_swiped_away(self):
        self.assertEqual(self.got("swiped away")["after"]["n"], 0)

    def test_steps_aside_when_scrolled_by_hand(self):
        out = self.got("steps aside when scrolled by hand")
        self.assertTrue(out["scrolled"]["aside"])
        self.assertFalse(out["tapped"]["aside"])
        self.assertFalse(out["open"])   # the tap only brought it back

    def test_room_at_the_bottom_of_the_chat(self):
        out = self.got("room at the bottom of the chat")
        self.assertIn(out["before"][0], ("", "0px"))
        self.assertTrue(out["before"][1])
        self.assertNotIn(out["up"][0], ("", "0px"))
        self.assertTrue(out["up"][1])   # still at its bottom: the last line above the note
        self.assertEqual(out["gone"][0], "0px")
        self.assertTrue(out["gone"][1])


if __name__ == "__main__":
    unittest.main()
