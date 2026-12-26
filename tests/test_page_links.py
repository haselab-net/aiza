"""No 🔗 in the list any more (セッション連携 is made with the ✎'s 👥 ＋ since
2026-12-06, the deployment notes) and the Windows machines' blackboard writes
(the deployment notes), in headless Chrome against the stand-in backend: what
each tap asks of the server (POST /board) and what the page says.

    python3 -m unittest discover -s tests -v
"""
import json
import re
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

import test_page_failures as F   # (not its class itself: unittest would run it here again)
import test_page_list as L
from page_harness import BOARD, T0, serve
from page_run import budget, steps_js
from test_page_failures import CHROME

S2 = "aaaaaaaaaa02"
LINK, UNLINK = "POST /sessions/link", "POST /sessions/unlink"
OK = {LINK: [{"every": True, "body": {"ok": True}}], UNLINK: [{"every": True, "body": {"ok": True}}]}
# the blackboard after a write: my own hand-written line on winbox
CLAIMED = dict(BOARD, entries=BOARD["entries"] + [{"machine": "winbox", "user": "u", "state": "using", "source": "claim",
                                                   "what": "印刷", "since": T0, "key": "k2"}])

# Injection (2026-11-28): the blackboard file is written by everyone with a
# shell on the host, and #machine= by whoever sends a link -- text, never markup.
EVIL = '<img src=x onerror="window.__pwned=1"><svg onload="window.__pwned=2">'
EVIL_BOARD = dict(BOARD, entries=[
    {"machine": "winbox", "user": "u", "state": "using", "source": EVIL, "what": EVIL, "since": T0, "key": "k3"},
    {"machine": "winbox", "user": "v", "state": "ended", "ended_why": EVIL, "source": "claim", "since": T0,
     "ended_at": T0, "key": "k4"}])
PWNED = ("out.pwned = window.__pwned || null;"
         " out.tags = document.querySelectorAll('img[src=\"x\"], svg[onload]').length")

# name: (faults, [(js, wait ms)])
CASES = {
    # The list's 🔗 and its armed bar were taken out (2026-12-06): a つながり is made with the ✎'s 👥 ＋
    # (test_page_share), the same in the list and the chat
    "no 🔗 in the list": (OK, [
        (f"row('{S2}').querySelector('.row-more').click()", 300),
        ("out.linkBtns = document.querySelectorAll('.link-btn').length; out.bar = !!document.getElementById('link-armed-banner');"
         f" out.add = !!row('{S2}').querySelector('.session-menu [data-act=ties-add-btn]')", 100),
    ]),
    "the blackboard: write, change, take off": ({"POST /board": [{"every": True, "body": CLAIMED}]}, [
        ("document.querySelector('#work-views a[data-view=usage]').click(); setTimeout(() => { const s = document.querySelector('.usage-tabs [data-k=machines]'); if (s) s.click(); }, 300)", 1500),
        ("window.prompt = (m, d) => { (out.asked = out.asked || []).push(d); return '印刷'; };"
         " document.querySelector('#board-modal .use').click()", 800),
        ("out.lines = [...document.querySelectorAll('#board-modal .entry .what')].map((e) => e.textContent);"
         " const mine = [...document.querySelectorAll('#board-modal .entry')].find((e) => e.textContent.includes('印刷'));"
         " out.buttons = [...mine.querySelectorAll('button')].map((b) => b.textContent); mine.querySelector('button').click()", 800),
        ("const mine = [...document.querySelectorAll('#board-modal .entry')].find((e) => e.textContent.includes('印刷'));"
         " [...mine.querySelectorAll('button')].find((b) => b.textContent === '外す').click()", 800),
    ]),
    "injection: the blackboard's values stay text": ({"GET /board": [{"every": True, "body": EVIL_BOARD}]}, [
        ("document.querySelector('#work-views a[data-view=usage]').click(); setTimeout(() => { const s = document.querySelector('.usage-tabs [data-k=machines]'); if (s) s.click(); }, 300)", 1500),
        (PWNED + "; out.text = document.getElementById('board-modal').textContent.includes('onerror')", 100),
    ]),
    "injection: #machine= is a machine's name or this host": ({}, [
        ("location.hash = 'machine=' + encodeURIComponent(" + json.dumps(EVIL) + ")", 1500),
        (PWNED + "; out.presets = [...document.getElementById('preset').options].map((o) => o.value)", 100),
    ]),
    "the blackboard: a write refused": ({"POST /board": [{"status": 500, "body": {"error": "x"}}]}, [
        ("document.querySelector('#work-views a[data-view=usage]').click(); setTimeout(() => { const s = document.querySelector('.usage-tabs [data-k=machines]'); if (s) s.click(); }, 300)", 1500),
        ("window.prompt = () => '印刷'; document.querySelector('#board-modal .use').click()", 800),
    ]),
}


def run_case(faults, steps, static=None):
    """static: another copy of the page's files (a check that these tests
    notice it broken)."""
    js = steps_js(steps)
    probe = F.PROBE.replace("  const steps = __STEPS__;", L.HELPERS + "  const steps = " + js + ";")
    srv = serve(probe, faults=faults, **({"static": static} if static else {}))
    try:
        with tempfile.TemporaryDirectory() as prof:
            r = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={prof}",
                                f"--virtual-time-budget={budget(steps)}", "--window-size=420,1400",
                                "--dump-dom", f"http://127.0.0.1:{srv.server_address[1]}/agents/"],
                               capture_output=True, text=True, timeout=120)
    finally:
        srv.shutdown()
        srv.server_close()
    m = re.search(r'<pre id="probe-out">(.*?)</pre>', r.stdout, re.S)
    out = json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")) \
        if m else {"unfinished": True}
    out["log"] = srv.state["log"]
    return out


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageLinksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(max_workers=4) as pool:
            cls.results = dict(zip(CASES, pool.map(lambda v: run_case(*v), CASES.values())))

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out)
        self.assertNotIn("missing", out)
        self.assertEqual(out["errors"], [])
        return out

    @staticmethod
    def posted(out, what):
        method, path = what.split(" ")
        return [b for m, p, b in out["log"] if m == method and p == path]

    def test_no_link_button_in_the_list(self):
        out = self.got("no 🔗 in the list")
        self.assertEqual((out["linkBtns"], out["bar"], out["add"]), (0, False, True))

    def test_the_blackboard_write_change_and_take_off(self):
        out = self.got("the blackboard: write, change, take off")
        self.assertEqual(out["asked"][:2], ["", "印刷"])   # a new line starts empty; a change starts from the line
        self.assertIn("印刷", out["lines"])
        self.assertEqual(out["buttons"], ["📝", "外す"])
        self.assertEqual(self.posted(out, "POST /board"), [
            {"op": "use", "machine": "winbox", "what": "印刷"},
            {"op": "note", "key": "k2", "what": "印刷"},
            {"op": "done", "key": "k2"},
        ])

    def test_the_blackboards_values_are_never_markup(self):
        out = self.got("injection: the blackboard's values stay text")
        self.assertIsNone(out["pwned"])
        self.assertEqual(out["tags"], 0)
        self.assertTrue(out["text"])           # shown, as text

    def test_a_machine_in_the_link_is_never_markup(self):
        out = self.got("injection: #machine= is a machine's name or this host")
        self.assertIsNone(out["pwned"])
        self.assertEqual(out["tags"], 0)
        self.assertFalse(any("onerror" in p for p in out["presets"]))   # this host's kinds instead

    def test_a_refused_blackboard_write_is_said(self):
        out = self.got("the blackboard: a write refused")
        self.assertEqual(len(out["alerts"]), 1)
        self.assertIn("黒板を書き換えられませんでした", out["alerts"][0])


if __name__ == "__main__":
    unittest.main()
