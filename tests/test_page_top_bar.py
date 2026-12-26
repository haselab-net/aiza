"""The top bar of the session list (#top-header) on a phone and wide (2026-12-05, the user):
the mic, the extensions' links (📖) and the 🔓 are in one ⋯, ⓘ stays on the bar, nothing runs off
sideways or overlaps, at 320 and 390 wide and on a wide screen. Here the core alone (the mic and the 🔓);
with the host's extensions (their tab, 📖) in ext/site/tests/test_site_top_bar.py, on the same TopBarCase. Headless Chrome's window is at least
500 wide, so the narrow ones are the page in an iframe of that width.

    python3 -m unittest test_page_top_bar -v
"""
import unittest
from concurrent.futures import ThreadPoolExecutor

import test_page_failures as F   # (not its class itself: unittest would run it here again)
from page_run import STEPS, run_page, steps_js
from test_page_flow import CHROME

UNLOCKED = {"/unlock/status": {"ok": True, "unlocked": True, "enrolled": True, "tier": "root", "expires_at": 4102444800}}

HELPERS = r"""
  const doc = (w) => w ? document.getElementById('fr' + w).contentDocument : document;
  const rbox = (e) => { const r = e.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.right)]; };
  const shown = (e) => !!e && !!e.offsetParent && e.getBoundingClientRect().width > 0;
  const measure = (d) => {
    const de = d.documentElement, h = d.getElementById('top-header'), tabs = d.getElementById('tabs');
    const vw = de.clientWidth;
    const movable = [d.getElementById('voice-btn'), ...d.querySelectorAll('#ext-slot-header-links > *'), d.querySelector('#top-header > .unlock-badge')].filter(Boolean);
    const pieces = [d.getElementById('about-btn'), ...d.querySelectorAll('#tabs .tab'), d.getElementById('tips-btn'), d.getElementById('top-more-btn')].filter(shown);
    const boxes = pieces.map(rbox);
    let overlap = 0, outside = 0;
    boxes.forEach((b, i) => { if (b[0] < 0 || b[1] > vw) outside++; if (i && b[0] < boxes[i - 1][1] - 1) overlap++; });
    return { vw, doc_over: de.scrollWidth - vw, head_over: h.scrollWidth - h.clientWidth, tabs_over: tabs.scrollWidth - tabs.clientWidth,
             tips: shown(d.getElementById('tips-btn')), more: shown(d.getElementById('top-more-btn')),
             movable: movable.length, on_bar: movable.filter(shown).length, overlap, outside,
             order: pieces.map((e) => e.id || e.dataset.tab), dot: d.getElementById('top-more-btn').classList.contains('unlocked') };
  };
"""

MAKE = r"""
  for (const w of [320, 390]) { const f = document.createElement('iframe'); f.id = 'fr' + w;
    f.style.cssText = `width:${w}px;height:700px;border:0`; f.src = location.pathname + '?w=' + w; document.body.append(f); }
"""

STEPS_NARROW = [
    (MAKE, 3500),
    ("out.w320 = measure(doc(320)); out.w390 = measure(doc(390)); out.top = measure(doc());"
     "doc(320).getElementById('top-more-btn').click()", 200),
    ("const d = doc(320), m = d.getElementById('top-more-menu'), r = m.getBoundingClientRect();"
     "out.menu = [...m.children].map((c) => c.className === 'top-more-part' ? [...c.querySelectorAll('button, a.jump')].filter((b) => !b.hidden).map((b) => b.className.split(' ')[0]) : c.textContent.trim());"
     "out.menu_in = r.left >= 0 && r.right <= d.documentElement.clientWidth && !m.hidden;"
     "out.untipped = [...m.querySelectorAll('button:not([hidden]), .top-more-head'), d.getElementById('top-more-btn'), d.getElementById('tips-btn')].filter((b) => !(b.title || '').trim()).map((b) => b.className || b.id);"
     "const h = m.querySelector('.top-more-head'), cs = (e) => getComputedStyle(e);"
     "out.line_over = cs(h).borderTopStyle === 'solid' && parseFloat(cs(h).borderTopWidth) > 0 ? cs(h).borderTopWidth + ' ' + cs(h).borderTopColor : null;"
     "out.line_under = cs(h.nextElementSibling).borderBottomWidth + ' ' + cs(h.nextElementSibling).borderBottomColor;"
     "out.bg_was = m.querySelector('.top-more-part .speak-bg').classList.contains('on');"
     "m.querySelector('.top-more-part .speak-bg').click()", 300),
    ("const d = doc(320), m = d.getElementById('top-more-menu');"
     "out.still_open = !m.hidden; out.no_popup = !d.querySelector('.audio-menu');"
     "out.bg_now = m.querySelector('.top-more-part .speak-bg').classList.contains('on');"
     "m.querySelector('.top-more-part .settings').click()", 300),
    ("const d = doc(320); out.closed_on_settings = d.getElementById('top-more-menu').hidden;"
     "out.tab_after = d.querySelector('#tabs .tab.on').dataset.tab", 100),
]
STEPS_WIDE = [("out.wide = measure(doc())", 2500)]


def probe(steps):
    return F.PROBE.replace(STEPS, HELPERS + "  const steps = " + steps_js(steps) + ";")


def run(steps, width, ext):
    return run_page(probe(steps), {"ext": ext, "gets": UNLOCKED}, 4000 + sum(w for _, w in steps), start="/work", width=width)


class TopBarCase:
    """The checks, for a page with EXT loaded: its tabs TABS; in ⋯ the LINKS (an extension's, first: 2026-12-06,
    the user), then 音声 and its buttons, then the 🔓."""
    EXT, TABS, LINKS = [], ["work", "settings"], []

    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(max_workers=2) as pool:
            cls.narrow, cls.wide = pool.map(lambda a: run(*a, cls.EXT), [(STEPS_NARROW, 500), (STEPS_WIDE, 1200)])

    def check_bar(self, m, vw):
        self.assertEqual(m["vw"], vw, m)
        self.assertEqual((m["doc_over"], m["head_over"], m["tabs_over"]), (0, 0, 0), m)   # nothing sideways
        self.assertEqual((m["overlap"], m["outside"]), (0, 0), m)
        self.assertTrue(m["tips"], m)            # ⓘ stays on the bar
        self.assertTrue(m["more"], m)
        self.assertEqual(m["movable"], len(self.LINKS) + 2, m)   # the mic, the links, the 🔓 ...
        self.assertEqual(m["on_bar"], 0, m)      # ... all in ⋯
        self.assertTrue(m["dot"], m)             # the window is open: ⋯ says so
        self.assertEqual(m["order"][0], "about-btn", m)
        self.assertEqual(m["order"][-2:], ["tips-btn", "top-more-btn"], m)
        self.assertEqual(m["order"][1:-2], self.TABS, m)

    def test_320(self):
        self.assertNotIn("unfinished", self.narrow)
        self.assertEqual(self.narrow["errors"], [])
        self.check_bar(self.narrow["w320"], 320)

    def test_390(self):
        self.check_bar(self.narrow["w390"], 390)

    def test_wide(self):
        self.assertNotIn("unfinished", self.wide)
        self.assertEqual(self.wide["errors"], [])
        self.check_bar(self.wide["wide"], 1200)
        self.check_bar(self.narrow["top"], 500)

    def test_the_menu(self):
        """One menu (2026-12-05, the user): 音声's own buttons laid out under its heading, the links above it, the 🔓 below."""
        out = self.narrow
        menu = out["menu"]
        n = len(self.LINKS)
        # every entry says what it is (ⓘ, 2026-12-05): a title on each, and the names stay short
        self.assertEqual(menu[:n], self.LINKS)
        self.assertEqual(menu[n], "音声")
        names = [c.split()[0] for c in menu[n + 1]]     # its own class first; on/off ones add "toggle"
        self.assertIn("voice", names)
        self.assertIn("speak-bg", names)
        self.assertIn("settings", names)
        self.assertEqual(menu[n + 2:], ["🔓root/host の鍵が開いています"])
        # 音声 has a line under it, and one over it when the links are above (2026-12-06, the user), the same line; none at the top of ⋯
        self.assertEqual(out["line_over"], out["line_under"] if n else None, out)
        self.assertTrue(out["menu_in"])
        self.assertEqual(out["untipped"], [])
        # its buttons work in place: the menu stays, no second popup, the state shows
        self.assertTrue(out["still_open"])
        self.assertTrue(out["no_popup"])
        self.assertNotEqual(out["bg_was"], out["bg_now"])
        # 設定 goes to 設定's tab and closes ⋯
        self.assertTrue(out["closed_on_settings"])
        self.assertEqual(out["tab_after"], "settings")


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageTopBarTest(TopBarCase, unittest.TestCase):
    pass


if __name__ == "__main__":
    unittest.main()
