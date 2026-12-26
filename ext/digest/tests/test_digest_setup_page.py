"""Starting the mail digest from the page (digest-setup.js, the deployment notes):
a member's first use of their Email box, which nobody tries again once
theirs runs. In headless Chrome against the core's stand-in backend
(tests/page_standalone), on a page of the test's own that mounts it the
way /email/ does (the site's email-off.html): no Email box, choosing what to
read and then the steps, each login's button, ▶ and its refusal.
test_digest_setup.py checks the server's side of the same steps.

    python3 -m unittest discover -s ext/digest/tests -v
"""
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

from page_run import posted  # noqa: E402
from page_standalone import EVERY, run_standalone  # noqa: E402
from test_page_flow import CHROME  # noqa: E402

STATIC = ROOT / "ext" / "digest" / "static"
# What /email/ is while the digest is off, reduced to the mount.
SHELL = """<!doctype html><html lang="ja"><head><meta charset="utf-8"><title>t</title></head><body>
<main id="setup"></main>
<script src="/agents/i18n.js"></script>
<script src="/agents/ext/digest/digest-setup.js"></script>
<script>window.aizaDigestSetup.mount(document.getElementById("setup"));</script>
</body></html>"""
PAGE = "/agents/setup-test.html"

CHOICES = [{"id": "gmail", "label": "Gmail", "required": True}, {"id": "calendar", "label": "カレンダー"},
           {"id": "discord", "label": "Discord", "url": "https://discord.com/app"}]
FRESH = {"steps": [{"id": "choose", "label": "使うものを選ぶ", "done": False}, {"id": "entries", "label": "箱の準備", "done": False}],
         "choices": CHOICES, "sources": [], "name": "", "running": False, "ready": False}
LEFT = {"steps": [{"id": "choose", "label": "使うものを選ぶ", "done": True},
                  {"id": "entries", "label": "箱の準備", "done": True},
                  {"id": "gmail", "label": "Gmail にログイン", "done": False, "login": "google"},
                  {"id": "claude", "label": "箱の Claude Code にログイン", "done": False},
                  {"id": "discord", "label": "Discord にログイン", "done": False, "login": "box", "whoami": True}],
        "choices": CHOICES, "sources": ["gmail", "discord"], "name": "山田", "running": False, "ready": False}
READY = dict(LEFT, ready=True, steps=[dict(s, done=True, **({"account": "yamada"} if s.get("whoami") else {})) for s in LEFT["steps"]])
TAP = lambda label: (f"const b = [...document.querySelectorAll('#setup button, #setup a.btn')].find((x) => x.textContent === {label!r});"
                     f" if (b) b.click(); else out.missing = {label!r}")
SEEN = ("out.msg = text('#setup .msg'); out.status = text('#setup .status');"
        " out.steps = [...document.querySelectorAll('#setup ol.steps li')].map((l) => [l.className, l.querySelector('.label').textContent,"
        " [...l.querySelectorAll('button, a.btn')].map((b) => b.textContent)]);"
        " out.links = [...document.querySelectorAll('#setup .links a')].map((a) => [a.textContent, a.getAttribute('href')])")

# name: (faults, [(js, wait ms)])
OFF = {"state": "off", "available": True}
ON = {"state": "on", "available": True}
CASES = {
    "off": ({"GET /digest/power": EVERY(OFF), "GET /digest/setup": EVERY(LEFT)}, [
        (SEEN + "; out.resume = text('#setup button')", 8500),
    ]),
    "cancel": ({"GET /digest/power": EVERY(ON), "GET /digest/setup": EVERY(READY)}, [
        ("window.confirm = () => { out.confirmed = true; return false }; " + TAP("新着まとめを止める"), 300),
    ]),
    "stop": ({"GET /digest/power": EVERY(ON), "GET /digest/setup": EVERY(READY), "POST /digest/power": EVERY(OFF)}, [
        ("window.confirm = () => true; " + TAP("新着まとめを止める") + "; b.click()", 600),
        (SEEN + "; out.resume = text('#setup button')", 100),
    ]),
    "closeleft": ({"GET /digest/power": EVERY(dict(ON, state="partial", paused=True)), "POST /digest/power": EVERY(OFF)}, [
        ("window.confirm = () => true; " + TAP("箱の共有画面を閉じる"), 600),
        (SEEN, 100),
    ]),
    "partial": ({"GET /digest/power": EVERY(dict(ON, state="partial")), "POST /digest/power": EVERY(OFF)}, [
        ("window.confirm = () => true; " + TAP("新着まとめを止める"), 600),
        (SEEN, 100),
    ]),
    "resume": ({"GET /digest/power": [{"body": OFF}, *EVERY(ON)], "POST /digest/power": EVERY(ON),
                "GET /digest/setup": EVERY(dict(READY, running=True))}, [
        (TAP("新着まとめを再開"), 600),
        (SEEN, 100),
    ]),
    "unknown": ({"GET /digest/power": EVERY(OFF), "POST /digest/power": [{"status": 502, "body": {}}]}, [
        (TAP("新着まとめを再開"), 600),
        (SEEN, 100),
    ]),
    "no Email box": ({"GET /digest/setup": [{"every": True, "status": 404, "body": {"error": "no box"}}]}, [
        (SEEN, 100),
    ]),
    "choose, then the steps": ({"GET /digest/setup": EVERY(FRESH), "POST /digest/setup": EVERY(LEFT)}, [
        ("out.form = [...document.querySelectorAll('#setup form.choose label.src')].map((l) => [l.textContent.trim(),"
         " l.querySelector('input').checked, l.querySelector('input').disabled]); " + SEEN, 100),
        ("const f = document.querySelector('#setup form.choose'); f.querySelector('label.name input').value = ' 山田 ';"
         " f.querySelectorAll('label.src input')[2].click(); f.requestSubmit()", 800),
        (SEEN, 100),
    ]),
    "the logins": ({"GET /digest/setup": EVERY(LEFT), "POST /digest/setup": EVERY(dict(
        LEFT, url="https://accounts.google.com/o/oauth2/auth?x=1", screen="https://h/novnc/"))}, [
        (TAP("Google でログイン"), 800),
        (SEEN + "; out.claude = document.querySelector('#setup a.btn').getAttribute('href'); " + TAP("ログインできた"), 800),
        ("out.after = text('#setup .status')", 100),
    ]),
    "ready, ▶": ({"GET /digest/setup": EVERY(READY), "POST /digest/on": [{"body": {"ok": True}}]}, [
        (SEEN, 100),
        (TAP("▶ 新着まとめを動かす"), 300),
        ("out.on = text('#setup .status')", 100),
    ]),
    "▶ refused": ({"GET /digest/setup": EVERY(READY), "POST /digest/on": [{"status": 500, "body": {"error": "sudo failed"}}]}, [
        (TAP("▶ 新着まとめを動かす"), 800),
        ("out.on = text('#setup .status')", 100),
    ]),
}


def run_case(faults, steps, static=STATIC):
    """static: another copy of the digest's page files (a check that the tests notice them broken)."""
    faults = {"GET /digest/power": EVERY(dict(ON, state="unconfigured")), **faults}
    return run_standalone({"ext/digest": static, "setup-test.html": SHELL}, PAGE, "", faults, steps)


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class DigestSetupPageTest(unittest.TestCase):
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

    def test_power(self):
        out = self.got("off")
        self.assertEqual(out["resume"], "新着まとめを再開")
        self.assertEqual(len(posted(out, "GET /digest/power")), 1)
        self.assertEqual(posted(out, "GET /digest/setup"), [])
        self.assertEqual(posted(out, "POST /digest/setup"), [])
        out = self.got("cancel")
        self.assertTrue(out["confirmed"])
        self.assertEqual(posted(out, "POST /digest/power"), [])
        out = self.got("closeleft")
        self.assertEqual(posted(out, "POST /digest/power"), [{"action": "close-screen"}])
        self.assertEqual(out["msg"], "新着まとめは停止中です。")
        for name in ("stop", "partial"):
            out = self.got(name)
            self.assertEqual(posted(out, "POST /digest/power"), [{"action": "stop"}])
            self.assertEqual(out["msg"], "新着まとめは停止中です。")
            self.assertEqual(out["steps"], [])
        out = self.got("resume")
        self.assertEqual(posted(out, "POST /digest/power"), [{"action": "resume"}])
        self.assertTrue(out["steps"])
        out = self.got("unknown")
        self.assertEqual(posted(out, "POST /digest/power"), [{"action": "resume"}])
        self.assertEqual(posted(out, "GET /digest/setup"), [])
        self.assertIn("状態を確認できません", out["msg"])

    def test_no_email_box_says_so(self):
        out = self.got("no Email box")
        self.assertEqual(out["msg"], "この利用者には Email の箱がありません。")
        self.assertEqual(out["steps"], [])

    def test_it_starts_with_choosing_then_lists_the_steps(self):
        out = self.got("choose, then the steps")
        self.assertEqual(out["msg"], "この箱にはまだ新着まとめがありません。")
        self.assertEqual(out["form"], [["Gmail", True, True], ["カレンダー", False, False],
                                       ["Discord (箱のブラウザでログイン)", False, False]])
        inits = [b for b in posted(out, "POST /digest/setup") if b.get("action") == "init"]
        self.assertEqual(inits, [{"action": "init", "name": "山田", "sources": ["gmail", "discord"]}])
        self.assertEqual([s[:2] for s in out["steps"]], [["done", "使うものを選ぶ"], ["done", "箱の準備"], ["todo", "Gmail にログイン"],
                                                        ["todo", "箱の Claude Code にログイン"], ["todo", "Discord にログイン"]])
        self.assertEqual(out["steps"][2][2], ["Google でログイン"])
        self.assertEqual(out["steps"][3][2], ["ログイン"])
        self.assertEqual(out["steps"][4][2], ["箱のブラウザで開く", "ログインできた"])

    def test_the_logins(self):
        out = self.got("the logins")
        acts = posted(out, "POST /digest/setup")
        self.assertIn({"action": "login", "which": "gmail", "screen": True}, acts)
        self.assertEqual(out["links"], [["箱の画面で開く", "https://h/novnc/"],
                                        ["このブラウザで開く", "https://accounts.google.com/o/oauth2/auth?x=1"]])
        self.assertEqual(out["claude"], "/agents/?digest-claude")
        tail = [a["action"] for a in acts if a.get("action") in ("whoami", "close", "confirm")]
        self.assertEqual(tail[-3:], ["whoami", "close", "confirm"])   # the name read before the box's browser closes
        self.assertEqual(out["after"], "")

    def test_ready_turns_on(self):
        out = self.got("ready, ▶")
        self.assertEqual(out["msg"], "新着まとめは止まっています。")
        self.assertEqual(posted(out, "POST /digest/on"), [None])
        self.assertEqual(out["on"], "動かしています…(箱の中で動き出すまで数十秒)")

    def test_a_refusal_to_turn_on_is_said(self):
        out = self.got("▶ refused")
        self.assertEqual(out["on"], "動かせませんでした: sudo failed")


if __name__ == "__main__":
    unittest.main()
