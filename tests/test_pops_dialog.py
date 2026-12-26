"""pops.js's dialogs behave as Radix's (shadcn Dialog/AlertDialog), in headless Chrome:
named and described, the page behind inert, Tab wraps, Escape closes only the topmost, focus
returns to the opener, a destructive question starts on Cancel.

    python3 -m unittest discover -s tests -v
"""
import unittest

import test_page_failures as F
from test_page_flow import CHROME
from test_page_toasts import HIST

CASE = (HIST, [
    ("window.__popManual = true; const b = document.createElement('button'); b.id = 'opener'; b.textContent = 'x'; document.body.appendChild(b); b.focus();"
     " window.__r = []; window.aizaPops.confirm('消しますか', { title: '確認', danger: true }).then((v) => window.__r.push(['a', v]))", 200),
    ("const bx = document.querySelector('.aiza-pop .box');"
     " out.name = !!document.getElementById(bx.getAttribute('aria-labelledby'));"
     " out.desc = !!document.getElementById(bx.getAttribute('aria-describedby'));"
     " out.focus = document.activeElement.className; out.inert = document.getElementById('composer').closest('[inert]') !== null;"
     " const btns = [...bx.querySelectorAll('button')];"
     " out.nbtn = btns.length;"
     " btns[btns.length - 1].focus(); document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true }));"
     " out.wrapped = document.activeElement === btns[0];"
     " window.aizaPops.confirm('二つ目').then((v) => window.__r.push(['b', v]))", 200),
    ("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }))", 200),
    ("out.afterEsc1 = [document.querySelectorAll('.aiza-pop').length, JSON.stringify(window.__r)]; "
     "document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }))", 200),
    ("out.afterEsc2 = [document.querySelectorAll('.aiza-pop').length, JSON.stringify(window.__r)];"
     " out.back = document.activeElement.id; out.inertGone = document.getElementById('composer').closest('[inert]') === null", 50),
])

ERR = (HIST, [
    ("window.__popManual = true; const el = window.aizaPops.open('ask', 'x'); const i = document.createElement('input'); el.querySelector('.pop-body').appendChild(i); window.__i = i;"
     " const e = el.querySelector('.pop-err'); e.textContent = '足りません'; e.hidden = false;", 200),
    ("out.invalid = [window.__i.getAttribute('aria-invalid'), !!document.getElementById(window.__i.getAttribute('aria-describedby'))];"
     " out.border = getComputedStyle(window.__i).borderColor; window.__i.dispatchEvent(new Event('input', { bubbles: true }))", 100),
    ("out.cleared = window.__i.getAttribute('aria-invalid')", 50),
])

TOAST = (HIST, [
    ("window.__popManual = true; window.__t = window.aizaPops.toast('長い知らせ', { ms: 600, detail: '詳細' }); window.__k = window.__t.querySelector('.toast-key'); window.__k.focus()", 100),
    ("out.isButton = window.__k.tagName; out.name = window.__k.getAttribute('aria-label'); window.__k.click()", 100),
    ("out.open = [window.__t.classList.contains('open'), window.__k.getAttribute('aria-expanded'), !!window.__t.querySelector('.detail')]", 900),
    ("out.kept = window.__t.isConnected; window.__k.click()", 100),
    ("window.__k.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))", 100),
    ("out.escaped = !window.__t.isConnected", 50),
])
TIP = (HIST, [
    ("window.__popManual = true; const b = document.createElement('button'); b.id = 'tipb'; b.title = '補足'; b.setAttribute('aria-label', '名前'); b.textContent = 'i'; document.body.appendChild(b); document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', bubbles: true }));"
     " b.dispatchEvent(new FocusEvent('focusin', { bubbles: true }))", 150),
    ("const tip = document.querySelector('[role=tooltip]'); out.tip = tip ? tip.textContent : null; out.title = document.getElementById('tipb').hasAttribute('title');"
     " out.desc = document.getElementById('tipb').getAttribute('aria-describedby');"
     " document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))", 100),
    ("out.gone = !document.querySelector('[role=tooltip]'); out.back = document.getElementById('tipb').getAttribute('title')", 50),
])


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PopsDialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = F.PageFailureTest.run_case(*CASE)

    def test_dialog(self):
        o = self.out
        self.assertNotIn("unfinished", o)
        self.assertNotIn("thrown", o, o.get("thrown"))
        self.assertTrue(o["name"]); self.assertTrue(o["desc"])
        self.assertEqual(o["focus"], "pop-cancel")   # danger: Cancel first
        self.assertTrue(o["inert"])
        self.assertTrue(o["wrapped"])
        self.assertEqual(o["afterEsc1"][0], 1)       # only the topmost closed
        self.assertEqual(o["afterEsc1"][1], '[["b",false]]')
        self.assertEqual(o["afterEsc2"][0], 0)
        self.assertEqual(o["back"], "opener")        # focus returned
        self.assertTrue(o["inertGone"])

    def test_error_is_described(self):
        o = F.PageFailureTest.run_case(*ERR)
        self.assertNotIn("thrown", o, o.get("thrown"))
        self.assertEqual(o["invalid"], ["true", True], o)
        self.assertIsNone(o["cleared"], o)

    def test_toast_is_a_button_and_waits(self):
        o = F.PageFailureTest.run_case(*TOAST)
        self.assertNotIn("thrown", o, o.get("thrown"))
        self.assertEqual((o["isButton"], o["name"]), ("BUTTON", "長い知らせ"), o)
        self.assertEqual(o["open"], [True, "true", True], o)
        self.assertTrue(o["kept"], o)       # open (and focused): past its time, still there
        self.assertTrue(o["escaped"], o)

    def test_tooltip_on_focus(self):
        o = F.PageFailureTest.run_case(*TIP)
        self.assertNotIn("thrown", o, o.get("thrown"))
        self.assertEqual(o["tip"], "補足", o)
        self.assertFalse(o["title"], o)     # the browser's own note is not shown with it
        self.assertEqual(o["desc"], "aiza-tip", o)
        self.assertTrue(o["gone"], o)
        self.assertEqual(o["back"], "補足", o)


if __name__ == "__main__":
    unittest.main()
