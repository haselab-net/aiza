"""発表の準備の並べ替え (the deployment notes, 2026-12-04, the user) with real input: a finger (touch) at 390 wide and a mouse at 1100,
over the DevTools protocol (tests/cdp_drive.mjs) -- the handle ⠿ moves a row; a finger on the rest of the
row does not (the page scrolls as before); the keys ↑/↓ on the focused handle; the ✕ apart from it.

    python3 -m unittest discover -s tests -v
"""
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from page_harness import serve
from test_page_flow import CHROME
from test_page_meet import A, B, C, E, BAR, PLANNED, PREP_EXTRA, PREP_OPEN, TAB

HERE = Path(__file__).resolve().parent
NODE = shutil.which("node")
M = dict(PLANNED, agenda=[dict(PLANNED["agenda"][0], nodes=[A, B, C, E])])
GETS = {"/meetings": {"meetings": [M]}, "/meetings/m0000000000e1": {"meeting": M, "nodes": []},
        "/meet/explain": {"items": {}, "queued": []}, "meet:entry": {"ok": True, "meeting": M}}
ORDER = f"[...{TAB}.querySelectorAll('.meet-prep-row-head .meet-ttl')].map((e) => e.textContent.replace(/^\\d+\\. /, ''))"
# a point inside the k-th row's handle / title, in the viewport (all points are measured before the input starts)
AT = lambda k, part: {"eval": (f"(() => {{ const r = {TAB}.querySelectorAll('.meet-prep-row-head')[{k}];"
                               f" const b = r.querySelector('{part}').getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; }})()")}
BELOW = lambda k: {"eval": (f"(() => {{ const b = {TAB}.querySelectorAll('.meet-prep-row-head')[{k}].getBoundingClientRect();"
                            f" const g = {TAB}.querySelectorAll('.meet-grip')[0].getBoundingClientRect(); return [g.left + g.width / 2, b.bottom - 3]; }})()")}
OPEN_PREP = [{"nav": True}, {"wait": 1800}, {"eval": f"{BAR}.click(); true", "keep": False}, {"wait": 1200},
             {"eval": PREP_OPEN + "; true", "keep": False}, {"wait": 800},
             # 発表内容 in the middle of the screen, clear of the page's head (on a phone it comes below the trees)
             {"eval": f"{TAB}.querySelectorAll('.meet-prep-row')[1].scrollIntoView({{ block: 'center' }}); true", "keep": False}, {"wait": 200}]


def drive(width, height, touch, actions):
    srv = serve("", tree_extra=PREP_EXTRA, gets=GETS)
    prof = tempfile.mkdtemp()
    chrome = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={prof}",
                               "--remote-debugging-port=0", f"--window-size={max(width, 500)},{height}", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        port_file = Path(prof) / "DevToolsActivePort"
        # until Chrome has written its port (it is slow to start under load: not 10 s only), at most 90 s
        end = time.monotonic() + 90
        while not (port_file.exists() and port_file.read_text().strip()):
            if time.monotonic() > end or chrome.poll() is not None:
                raise RuntimeError("headless Chrome gave no DevTools port")
            time.sleep(0.1)
        port = port_file.read_text().split()[0]
        url = f"http://127.0.0.1:{srv.server_address[1]}/agents/"
        steps = [{"emulate": {"width": width, "height": height, "mobile": touch, "touch": touch}}] + OPEN_PREP + actions
        r = subprocess.run([NODE, str(HERE / "cdp_drive.mjs"), port, url], input=json.dumps(steps), capture_output=True, text=True, timeout=120)
        return json.loads(r.stdout or '{"ok": false, "error": "no output: %s"}' % r.stderr[-300:].replace('"', "'"))
    finally:
        chrome.kill()
        chrome.wait()
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(prof, ignore_errors=True)


@unittest.skipUnless(CHROME and NODE, "headless Chrome and node are needed")
class MeetPrepDragTest(unittest.TestCase):
    FIRST = ["研究の根", "実験A — 研究の根", "実験B — 研究の根", "枝E — 別の木"]

    def check(self, r):
        self.assertTrue(r["ok"], r)
        return r["out"]

    def test_a_finger_at_390(self):
        out = self.check(drive(390, 800, True, [
            {"eval": ORDER},
            # the row's look: ▸ at the left, the handle at the right, ✕ apart from it, no ↑↓
            {"eval": f"(() => {{ const h = {TAB}.querySelectorAll('.meet-prep-row-head')[0], b = h.getBoundingClientRect();"
                     " const g = h.querySelector('.meet-grip').getBoundingClientRect(), x = h.querySelector('.meet-remove').getBoundingClientRect(),"
                     " w = h.querySelector('.meet-tw').getBoundingClientRect();"
                     " return { tw: Math.round(w.left - b.left), grip_right: Math.round(b.right - g.right), gap: Math.round(g.left - x.right),"
                     " grip_w: Math.round(g.width), arrows: /[↑↓]/.test(h.textContent), vw: document.documentElement.clientWidth,"
                     " overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth }; })()"},
            # a finger on the first row's handle, down past the third row
            {"touch": [AT(0, ".meet-grip"), BELOW(0), BELOW(1), BELOW(2), BELOW(2)]}, {"wait": 300},
            {"eval": ORDER},
            # a finger on a title moved up and down: no reordering
            {"touch": [AT(1, ".meet-ttl"), BELOW(2), BELOW(3)]}, {"wait": 300},
            {"eval": ORDER},
            {"eval": f"{TAB}.querySelectorAll('.meet-prep-row')[0].open"},
        ]))
        self.assertEqual(out[0], self.FIRST)
        look = out[1]
        self.assertFalse(look["arrows"])
        self.assertLess(look["tw"], 20)            # ▸ at the left
        self.assertLess(look["grip_right"], 12)    # ⠿ at the right
        self.assertGreaterEqual(look["gap"], 14)   # ✕ kept apart from it
        self.assertGreaterEqual(look["grip_w"], 40)
        self.assertEqual((look["vw"], look["overflow"]), (390, 0))
        self.assertEqual(out[2], ["実験A — 研究の根", "実験B — 研究の根", "研究の根", "枝E — 別の木"])
        self.assertEqual(out[3], out[2])           # the title's drag did not move anything
        self.assertFalse(out[4])                   # nor did the handle open the row

    def test_a_mouse_at_1100_and_the_keys(self):
        out = self.check(drive(1100, 800, False, [
            {"mouse": [AT(3, ".meet-grip"), BELOW(2), BELOW(1), AT(0, ".meet-ttl"), AT(0, ".meet-ttl")]}, {"wait": 300},
            {"eval": ORDER},
            # the keys on the focused handle: the second row down by one, and the handle stays focused
            {"eval": f"{TAB}.querySelectorAll('.meet-grip')[1].focus(); true", "keep": False},
            {"key": "ArrowDown"}, {"wait": 200},
            {"eval": ORDER},
            {"eval": f"[...{TAB}.querySelectorAll('.meet-grip')].indexOf(document.activeElement)"},
            # a click on the row (not the handle) opens it, as before
            {"mouse": [AT(0, ".meet-ttl")]}, {"wait": 300},
            {"eval": f"{TAB}.querySelectorAll('.meet-prep-row')[0].open + ' ' + {TAB}.querySelectorAll('.meet-prep-row .meet-tw')[0].textContent"},
        ]))
        self.assertEqual(out[0], ["枝E — 別の木", "研究の根", "実験A — 研究の根", "実験B — 研究の根"])
        self.assertEqual(out[1], ["枝E — 別の木", "実験A — 研究の根", "研究の根", "実験B — 研究の根"])
        self.assertEqual(out[2], 2)
        self.assertEqual(out[3], "true ▾")


if __name__ == "__main__":
    unittest.main()
