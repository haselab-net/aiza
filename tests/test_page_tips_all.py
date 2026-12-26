"""ⓘ 説明を見る on every screen (2026-12-05, the user), in headless Chrome against the stand-in backend: on each screen, in the states a person meets,
every shown thing one can press and every mark (an icon, a state's dot, a date) has words of its own
-- static/tips.js's table, else its data-tip or title (tests/tips_audit.js lists what has none).

Not asked (tests/tips_audit.js EXEMPT), and why:

| what | why |
|---|---|
| a message's own text in the chat (the bubbles' Markdown: links, code, tables) | what the AI or a person wrote, not the page's: its links are the writer's |
| the notes at the bottom (.aiza-toasts) | their words are themselves the explanation; ⓘ's own note is one |
| a pop's own text (.pop-text) and the fields a pop asks in (ui.ask's input) | the pop's question says what to write there |
| the meeting screens (meet.js, meet-screen) and the extensions' own pages (新着) | pages of their own with their own tests; not ⓘ's screens |

    python3 -m unittest tests.test_page_tips_all -v
"""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor

import test_page_folders as P
import test_page_share as S
from page_harness import T0, sessions
from page_run import budget, run_page
from test_page_flow import CHROME

AUDIT = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tips_audit.js"), encoding="utf-8").read()
S0, S2 = "aaaaaaaaaa00", "aaaaaaaaaa02"


def probe(steps):
    return S.probe(steps).replace("(function () {", "(function () {\n" + AUDIT, 1)


def run(settings, steps):
    return run_page(probe(steps), settings, budget(steps))


def miss(name):
    """A step that writes what has no words, under name (and, for a look by hand, what has only a title)."""
    return (f"out.miss = out.miss || {{}}; out.miss[{name!r}] = window.__tipsAudit();"
            f" out.titled = out.titled || {{}}; out.titled[{name!r}] = window.__tipsAudit(document.body, 'title')", 100)


# The list with each state a row can be in: your turn (each kind), snoozed, done, a folder.
SESS = sessions({"rev": 0})
SESS[1] = dict(SESS[1], task={"state": "you", "need": "check", "ts": T0, "text": "見て", "declared": True, "seen": False})
SESS[2] = dict(SESS[2], task={"state": "you", "need": "hand", "ts": T0, "text": "手を", "declared": True, "seen": False})
SESS.append(dict(SESS[0], id="aaaaaaaaaa03", label="snoozed", link=None, task={"state": "snooze", "until": T0 + 86400, "ts": T0}))
SESS.append(dict(SESS[0], id="aaaaaaaaaa04", label="decide", link=None, task={"state": "you", "ts": T0, "text": "決めて", "declared": True}))
SESS.append(dict(SESS[0], id="aaaaaaaaaa08", label="finished", link=None, task={"state": "done", "ts": T0, "seen": False}))
LIST = dict(P.FS, gets={"/sessions": {"sessions": SESS}})
OPEN_MENU = "const b = document.querySelector('#sessions .session-row:not(.folder-row) > .row-more'); b.click()"
TREE = "document.querySelector('#work-views a[data-view=%s]').click()"
START = "document.querySelector('#top-place-row > .row-more').click(); document.querySelector('#top-place-row .make-session-btn').click()"
SET = "const p = document.getElementById('%s'); p.value = '%s'; p.dispatchEvent(new Event('change'))"

CASES = {
    "list": (LIST, [
        miss("list"),
        ("more('fa')", 300), miss("a folder's ⋯"), ("document.body.click()", 200),
        (OPEN_MENU, 300), miss("a session's pen"), ("document.body.click()", 200),
        ("document.getElementById('archive-toggle-btn').click()", 800), miss("the archive"),
        ("const b = document.querySelector('#archived-list .row-more'); if (b) b.click()", 300), miss("an archived session's pen"),
        ("document.body.click(); document.getElementById('list-arrange-btn').click()", 400), miss("↕"),
        ("document.getElementById('arrange-done').click(); document.querySelector('#work-views a[data-view=search]').click()", 500), miss("探す"),
        ("document.querySelector('#work-views a[data-view=usage]').click(); setTimeout(() => { const s = document.querySelector('.usage-tabs [data-k=machines]'); if (s) s.click(); }, 300)", 1500), miss("the machines"),
    ]),
    "chat": ({}, [
        (f"location.hash = '#{S2}'", 2000), miss("chat"),
        ("document.getElementById('share-btn').click()", 600),
        ("const d = document.getElementById('share-ties'); if (d) d.open = true", 200), miss("the pen's panel"),
        ("document.getElementById('share-btn').click(); document.getElementById('chat-label').click()", 400), miss("the patrol bar"),
        ("document.getElementById('screen-btn').click()", 800), miss("the screen"),
        ("document.getElementById('agents-btn').click()", 800), miss("the subagents"),
        ("document.getElementById('audio-btn').click()", 400), miss("the audio menu"),
        ("document.body.click(); const b = document.querySelector('.bubble-more'); if (b) b.click()", 400), miss("a confirmation"),
    ]),
    "tree": ({}, [
        (TREE % "tree", 1200), miss("🌳 tree"),
        ("const b = document.querySelector('.wtree button.tmore'); if (b) b.click()", 500), miss("a branch's pen"),
        (TREE % "ball", 1000), miss("🙋 by turn"),
        # 📅 週の流れ is one of the tree's 表示するもの (2026-12-15), no tab of its own
        ("document.querySelector('#tree-filter [data-f=week]').click()", 1000), miss("📅 week"),
        (TREE % "usage", 1000), miss("📊 usage"),
    ]),
    "settings": ({}, [
        ("document.querySelector('.tab[data-tab=settings]').click();"
         " document.querySelectorAll('.set-card > h3[aria-expanded=false]').forEach((h) => h.click())", 0,
         "document.querySelector('#claude-auth-rows .auth-row')?.offsetHeight > 0 && "
         "document.querySelector('#passkey-web-card .passkey-web-add')?.offsetHeight > 0"),
        miss("settings"),
    ]),
    "start": ({}, [
        (START, 800), miss("start: Claude in the devbox"),
        (SET % ("kind", "shell"), 600), miss("start: a shell"),
        (SET % ("place", "host"), 600), miss("start: on the host"),
    ]),
}


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageTipsAllTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(max_workers=5) as pool:
            cls.results = dict(zip(CASES, pool.map(lambda v: run(*v), CASES.values())))

    def check(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out)
        self.assertEqual(out["errors"], [])
        for where, got in out["miss"].items():
            with self.subTest(where):
                self.assertEqual(got, [], where)

    def test_the_list(self):
        self.check("list")

    def test_the_chat(self):
        self.check("chat")

    def test_the_work_tree(self):
        self.check("tree")

    def test_the_settings(self):
        self.check("settings")

    def test_the_start_screen(self):
        self.check("start")


if __name__ == "__main__":
    unittest.main()
