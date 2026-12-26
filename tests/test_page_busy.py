"""⏳ 処理中 (the deployment notes, 2026-12-10, the user): ui.busy marks a button
aria-busy="true" from the press to the end -- its presses in between do nothing, past 3 s 「処理中…」 beside it, on
failure a red edge a moment and the reason said; a press whose handler starts a change through api() is marked by
itself (a GET is not). The look is one rule of style.css: never pressed in, a light along the bottom edge. In
headless Chrome against the stand-in backend; the rules also as text.

    python3 -m unittest discover -s tests -v
"""
import re
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import test_page_folders as PF
from test_page_flow import CHROME

STATIC = Path(__file__).resolve().parent.parent / "static"

MK = ("const mk = (id) => { const b = document.createElement('button'); b.id = id; b.textContent = id;"
      " b.dataset.n = 0; b.addEventListener('click', () => { b.dataset.n = +b.dataset.n + 1; });"
      " document.getElementById('top-header').appendChild(b); return b; };")
CASES = {
    "busy": ({}, [
        ("", 1500),
        (MK + " const b = mk('b1'); let res; window._res = null; const p = new Promise((r) => { res = r; }); window._res = res;"
         " ui.busy(b, p).then((v) => { out.value = v; });"
         " out.on = b.getAttribute('aria-busy'); b.click();"
         " const st = getComputedStyle(b, '::after'); out.band = { content: st.content, anim: st.animationName, h: st.height };"
         " out.opacity = getComputedStyle(b).opacity; out.noteEarly = !!b.nextElementSibling && b.nextElementSibling.className", 3300),
        ("const b = document.getElementById('b1'); out.note = b.nextElementSibling && b.nextElementSibling.className === 'busy-note'"
         " ? b.nextElementSibling.textContent : null; window._res(7)", 200),
        (MK + " const b = document.getElementById('b1'); out.after = { busy: b.getAttribute('aria-busy'), note: !!document.querySelector('.busy-note'),"
         " n: b.dataset.n }; b.click(); out.n2 = b.dataset.n;"
         " const f = mk('b2'); ui.busy(f, Promise.reject(new Error('だめでした'))).catch((e) => { out.rethrown = e.message; })", 300),
        ("const f = document.getElementById('b2'); out.fail = { cls: f.classList.contains('busy-fail'), busy: f.getAttribute('aria-busy'),"
         " toast: [...document.querySelectorAll('.aiza-toast')].map((x) => x.textContent).join('|') }", 1300),
        (MK + " out.failAfter = document.getElementById('b2').classList.contains('busy-fail');"
         " const a = mk('b3'); a.addEventListener('click', () => { api('/ask/warm', { method: 'POST' }).catch(() => {}); });"
         " a.click(); out.auto = a.getAttribute('aria-busy');"
         " const g = mk('b4'); g.addEventListener('click', () => { api('/config').catch(() => {}); });"
         " g.click(); out.autoGet = g.getAttribute('aria-busy')", 1000),
        ("out.autoEnd = document.getElementById('b3').getAttribute('aria-busy')", 50),
    ]),
}


class BusyRuleTest(unittest.TestCase):
    """Without a browser: the open / on look one rule (tw.css), and a busy one's band."""

    def test_the_rule(self):
        css = (STATIC / "style.css").read_text()
        # open or on: shadcn's bg-accent (tw.css, 2026-12-16, the user)
        tw = (STATIC / "tw.css").read_text()
        self.assertIn('button:is([aria-expanded="true"], [aria-pressed="true"])', tw)
        self.assertNotIn(":active:not(:disabled, [aria-busy=\"true\"])", css)
        m = re.search(r'^\[aria-busy="true"\]::after \{([^}]*)\}', css, re.M)
        self.assertIsNotNone(m)
        self.assertIn("bottom: 0", m.group(1))
        self.assertIn("animation: busy-band", m.group(1))
        self.assertIn('button[aria-busy="true"]:active { box-shadow: none !important; transform: none !important; }', css)
        self.assertNotIn("#voice-bar.busy", css)
        self.assertNotIn("sessionops.starting", (STATIC / "sessionops.js").read_text())


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageBusyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(max_workers=2) as pool:
            cls.results = dict(zip(CASES, pool.map(lambda v: PF.run_case(*v), CASES.values())))

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out, name)
        return out

    def test_start_end_and_failure(self):
        out = self.got("busy")
        self.assertEqual(out["on"], "true")
        self.assertEqual(out["band"]["anim"], "busy-band")
        self.assertEqual(out["band"]["h"], "2px")
        self.assertLess(float(out["opacity"]), 1)
        self.assertFalse(out["noteEarly"])
        self.assertEqual(out["note"], "処理中…")                       # past 3 s
        self.assertEqual(out["value"], 7)
        self.assertEqual(out["after"], {"busy": None, "note": False, "n": "0"})   # the press in between did nothing
        self.assertEqual(out["n2"], "1")                                  # after: it works again
        self.assertTrue(out["fail"]["cls"])
        self.assertIsNone(out["fail"]["busy"])
        self.assertIn("だめでした", out["fail"]["toast"])
        self.assertEqual(out["rethrown"], "だめでした")
        self.assertFalse(out["failAfter"])
        self.assertEqual(out["auto"], "true")                            # a change through api(), by itself
        self.assertIsNone(out["autoGet"])                                # a GET: not
        self.assertIsNone(out["autoEnd"])


if __name__ == "__main__":
    unittest.main()
