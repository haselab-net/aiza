"""図を選ぶ (aiza 2026-12-06) on the page: a node whose figures the presenter has not chosen
starts from the two their AI picked, each marked 🤖 (its why on ⓘ); a touch tells the
backend (the AI never picks for it again); saved, only the counts go with the set; the
preparation page marks the items not saved yet and saves them all at once.

    python3 -m unittest tests.test_page_meet_figpick -v
"""
import unittest

from test_page_flow import CHROME
from test_page_meet import BAR, DECK_EXTRA, DECK_NODES, FIGS, LIFT, LONG, PLANNED, A, run_case

PICKS = [{"owner": "v", "session": "cccccccccc01", "file": "table.csv", "why": "差が見える表"},
         {"owner": "u", "session": "aaaaaaaaaa00", "file": "plot.png", "why": "新しい版"}]
GETS = {"/meetings": {"meetings": [PLANNED]}, "/meetings/m0000000000e1": {"meeting": PLANNED, "nodes": DECK_NODES},
        "/meet/explain": {"items": {}, "queued": [], "figpick": {"picks": PICKS, "touched": False}},
        "/meet/figpick": {"nodes": {A: {"picks": PICKS}}},
        "/meet/files": {"files": [{"file": "plot.png"}, {"file": "old.png"}]},
        "/shared/v/sessions/cccccccccc01/outbox-dirs": {"dir": "", "subdirs": [], "files": [{"name": "table.csv"}]},
        "/meet/deck": {"ok": True}}
PREP = "const p = document.querySelector('.aiza-pop-meet');"
CASES = {
    "row": [
        ("", 500),
        (f"{BAR}.click()", 1200),
        (PREP + " out.head_ai = p.querySelectorAll('.meet-prep-row-head .meet-fig-ai').length;"
         " out.save_all = [...p.querySelectorAll('.meet-fig-ai-save')].map((b) => b.textContent);"
         " p.querySelector('.meet-prep-row').open = true", 1500),
        (PREP + " const f = p.querySelector('.meet-figs'); out.ai = [...f.querySelectorAll('.meet-fig')].filter((c) => c.querySelector('.meet-fig-ai'))"
         ".map((c) => [c.querySelector('.meet-fig-name').textContent, c.querySelector('.meet-fig-ai').dataset.tip]);"
         " out.order = [...f.querySelectorAll('.meet-item .meet-ttl')].map((e) => e.textContent);"
         " out.hint = !!f.querySelector('.meet-fig-ai-hint'); " + LONG(1), 700),
        (LIFT(1), 1200),
        (FIGS + " document.querySelector('.pick-band-end').click()", 300),
        ("const f = document.querySelector('.aiza-pop-meet .meet-figs'); [...f.querySelectorAll('button')].find((b) => b.textContent === '選んだ図を保存').click()", 800),
        ("out.hint_after = !!document.querySelector('.aiza-pop-meet .meet-fig-ai-hint')", 100),
    ],
    "all": [
        ("", 500),
        (f"{BAR}.click()", 1200),
        (PREP + " p.querySelector('.meet-fig-ai-save').click()", 1200),
        (PREP + " out.left = p.querySelectorAll('.meet-prep-row-head .meet-fig-ai, .meet-fig-ai-save').length", 100),
    ],
}


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageMeetFigpickTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = {k: run_case(GETS, v, DECK_EXTRA) for k, v in CASES.items()}

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out, out.get("thrown"))
        self.assertEqual(out.get("errors"), [], out.get("errors"))
        return out

    def posts(self, out, path):
        return [b for m, p, b in out["log"] if m == "POST" and p == path]

    def test_it_starts_from_the_ai_picks(self):
        out = self.got("row")
        self.assertEqual(out["head_ai"], 1)
        self.assertEqual(len(out["save_all"]), 1)
        self.assertEqual(out["order"], ["1. table.csv (v)", "2. plot.png"])          # in the AI's order
        self.assertEqual(sorted(n for n, _ in out["ai"]), ["plot.png → 実験A", "table.csv (v) → 実験B"])
        self.assertTrue(any("新しい版" in tip for _, tip in out["ai"]), out["ai"])
        self.assertTrue(out["hint"])
        # a touch is told once; saved: the set with the counts only, the hint gone
        self.assertEqual(self.posts(out, "/meet/figpick"), [{"node": A}])
        sets = [b for b in self.posts(out, "/meet/deck") if "set" in b]
        self.assertEqual(len(sets), 1)
        self.assertEqual((sets[0]["ai_picked"], sets[0]["ai_changed"]), (2, 1))
        self.assertNotIn("why", str(sets[0]))
        self.assertFalse(out["hint_after"])

    def test_all_saved_at_once(self):
        out = self.got("all")
        sets = [b for b in self.posts(out, "/meet/deck") if "set" in b]
        self.assertEqual(sets, [{"node": A, "set": [{k: p[k] for k in ("session", "owner", "file")} for p in PICKS],
                                 "ai_picked": 2, "ai_changed": 0}])
        self.assertEqual(out["left"], 0)
        self.assertEqual(self.posts(out, "/meet/figpick"), [])


if __name__ == "__main__":
    unittest.main()
