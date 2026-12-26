"""No emoji left in the page's own words (2026-12-16, the user): in headless Chrome against the
stand-in backend, the screens and states of test_page_tips_all are opened and every shown text is read
(tests/emoji_audit.js): an emoji (Extended_Pictographic, and the marks ▶ ✓ ✕ ☰) outside an icon
(static/icons.js's span.ic) fails. A guard for what draws a word without passing it through icons.js.

Also (2026-12-16, the lead: 会議の画面と拡張のページも): the meeting's pop (test_page_meet's walks), the
room's screen (meet-screen.html, test_page_meet_screen's states), and the to-do list (test_page_todo's);
an extension's own words are its own test's (ext/<name>/tests).

Not asked (emoji_audit.js SKIP): what a person or the AI wrote ([data-raw], a message's text), what one
types (input, textarea), code and pre. A select's options are asked too (the page's own words there).

    python3 -m unittest tests.test_page_no_emoji -v
"""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor

import test_page_meet as M
import test_page_meet_screen as MS
import test_page_share as S
import test_page_tips_all as T
import test_page_todo as TD
from page_run import budget, run_page
from test_page_flow import CHROME

AUDIT = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "emoji_audit.js"), encoding="utf-8").read()


def look(name):
    return (f"out.left = out.left || {{}}; out.left[{name!r}] = window.__emojiAudit()", 100)


def cases():
    """test_page_tips_all's walks, with the emoji audit where it looked for missing words."""
    out = {}
    for case, (settings, steps) in T.CASES.items():
        new = []
        for st in steps:
            if st[0].startswith("out.miss ="):
                new.append(look(st[0].split("out.miss[", 1)[1].split("]", 1)[0].strip("'\"")))
            else:
                new.append(st)
        out[case] = (settings, new)
    return out


CASES = cases()
# The start screen with a folder to choose: its 置く場所 then has the page's own words in its options
# (without one the audit saw none, 2026-12-23).
CASES["start"] = ({"folders": {"folders": [{"id": "f0000000001", "name": "研究"}], "assign": {}}}, CASES["start"][1])


def run(settings, steps):
    probe = S.probe(steps).replace("(function () {", "(function () {\n" + AUDIT, 1)
    return run_page(probe, settings, budget(steps))


def audited(steps, prefix):
    """steps with the audit defined first and read after each step (a walk of another test)."""
    out = [(AUDIT, 0)]
    for i, st in enumerate(steps):
        out += [st, look(f"{prefix} {i}")]
    return out


TODO_CASES = ["the groups", "the tree and back"]


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageNoEmojiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(max_workers=5) as pool:
            cls.results = dict(zip(CASES, pool.map(lambda v: run(*v), CASES.values())))
            meet = {k: pool.submit(M.run_case, v[0], audited(v[1], k), *v[2:]) for k, v in M.CASES.items()}
            todo = {k: pool.submit(TD.run_case, TD.CASES[k][0], audited(TD.CASES[k][1], k))
                    for k in TODO_CASES}
            screen = {k: pool.submit(MS.run, v) for k, v in
                      {"live": [MS.LIVE], "to pair": [MS.OPEN_DEFAULT], "log in": [None]}.items()}
            cls.meet = {k: f.result() for k, f in meet.items()}
            cls.todo = {k: f.result() for k, f in todo.items()}
            cls.screen = {k: f.result() for k, f in screen.items()}

    def check(self, name, out=None):
        out = self.results[name] if out is None else out
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out)
        for where, got in out["left"].items():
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

    def test_the_meeting(self):
        for k, out in self.meet.items():
            with self.subTest(k):
                self.check(k, out)

    def test_the_rooms_screen(self):
        for k, out in self.screen.items():
            with self.subTest(k):
                self.assertIsNotNone(out, k)
                self.assertEqual(out["left"], [], k)

    def test_the_todo_list(self):
        for k, out in self.todo.items():
            with self.subTest(k):
                self.check(k, out)



if __name__ == "__main__":
    unittest.main()
