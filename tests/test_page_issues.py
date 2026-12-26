"""論点 on the page (the deployment notes, 2026-11-30): the row's mark (stage,
who decides, opinions awaited), 人の番 showing an opinion asked of the
viewer, and the 論点の場: opinions, one's own AI's draft sent with one
press, options, the decision the AI recorded (correct / withdraw).

    python3 -m unittest discover -s tests -v
"""
import json
import re
import subprocess
import tempfile
import unittest

from page_harness import T0, serve
from test_page_flow import CHROME
from test_page_tree import PROBE

ISSUE = "n0000000000c1"
EXTRA = [{"id": ISSUE, "parent": "n00000000000a", "title": "会議の曜日", "kind": "issue", "created_ts": T0,
          "issue": {"stage": "decided", "decider": "u", "advisors": ["u", "v"], "informed": [], "due": None, "text": "週の会議をいつにするか",
                    "origin": {"by": "human"}, "supersedes": None, "superseded_by": None,
                    "opinions": [{"who": "v", "text": "火曜がよい", "sources": [], "drafted_by_ai": True, "edited": False, "ts": T0}],
                    "options": [{"id": "o1", "title": "火曜", "pros": "皆が空いている", "cons": "", "sources": [], "by": "v"}],
                    "decision": {"text": "火曜にする", "alternatives": "", "reason": "", "sources": [{"kind": "session", "ref": "aaaaaaaaaa00"}],
                                 "where": "session", "ts": T0, "by": "u", "check": "ai"}},
          "asks": [{"who": "u", "state": "waiting", "since": T0}, {"who": "v", "state": "answered", "since": T0}]}]
DRAFTS = {"drafts": {ISSUE: [{"id": "d1", "text": "水曜もありうる", "sources": [{"kind": "session", "ref": "aaaaaaaaaa00"}], "ts": T0}]}}

CANDS = {"candidates": [{"id": "c1", "ts": T0, "title": "研究の方針をどうするか", "why": "方針が決まらないと進まない",
                         "source": {"kind": "session", "ref": "aaaaaaaaaa01"}, "state": "open"}]}

# behind the passkey window: only how many, and which window opens them
LOCKED_DRAFTS = {"drafts": {}, "locked": {ISSUE: {"n": 1, "tier": "root"}}}
LOCKED_CANDS = {"candidates": CANDS["candidates"], "locked": {"n": 2, "tier": "root"}}

LOCKED_CASES = {
    "locked draft": [
        ("window.ensureUnlocked = (tier) => { (out.tiers = out.tiers || []).push(tier); return Promise.resolve(); }", 300),
        ("document.querySelector('.wtree .tissue').click()", 600),
        ("const p = document.querySelector('.aiza-pop-issue'); out.text = p.textContent;"
         " [...p.querySelectorAll('button')].find((b) => b.textContent.includes('解錠して見る')).click()", 800),
        ("out.open = !!document.querySelector('.aiza-pop-issue')", 100),
    ],
    "locked candidates": [
        ("window.ensureUnlocked = (tier) => { (out.tiers = out.tiers || []).push(tier); return Promise.resolve(); }", 300),
        ("const b = document.getElementById('issue-cand-btn'); out.btn = b.hidden ? null : b.textContent; b.click()", 400),
        ("const p = document.querySelector('.aiza-pop-issue'); out.cand = p.textContent;"
         " [...p.querySelectorAll('button')].find((b) => b.textContent.includes('解錠して')).click()", 800),
        ("out.open = !!document.querySelector('.aiza-pop-issue')", 100),
    ],
}

CASES = {
    "the row and 人の番": [
        ("", 300),
        ("const b = document.querySelector('.wtree .tissue'); out.row = b ? b.textContent : null;"
         " document.querySelector('#tree-filter .view-tab[data-f=you]').click()", 400),
        (f"out.inYou = !!document.querySelector('.wtree [data-id=\"{ISSUE}\"]')", 100),
    ],
    "the 論点の場": [
        ("", 300),
        ("document.querySelector('.wtree .tissue').click()", 600),
        ("const p = document.querySelector('.aiza-pop-issue'); out.open = !!p;"
         " out.secs = [...p.querySelectorAll('.issue-sec')].map((e) => e.textContent);"
         " out.text = p.textContent;"
         " out.buttons = [...p.querySelectorAll('button')].map((b) => b.textContent);"
         " [...p.querySelectorAll('button')].find((b) => b.textContent === 'この下書きを出す').click()", 600),
        ("document.querySelector('.wtree .tissue').click()", 600),
        ("const p = document.querySelector('.aiza-pop-issue'); p.querySelector('textarea[placeholder=\"あなたの意見\"]').value = '木曜でも';"
         " [...p.querySelectorAll('button')].find((b) => b.textContent === '意見を出す').click()", 600),
    ],
    "candidates": [
        ("", 300),
        ("const b = document.getElementById('issue-cand-btn'); out.btn = b.hidden ? null : b.textContent; b.click()", 400),
        ("const p = document.querySelector('.aiza-pop-issue'); out.cand = p ? p.textContent : null;"
         " [...p.querySelectorAll('button')].find((b) => b.textContent === '論点にする').click()", 500),
    ],
}


def run_case(steps, drafts=DRAFTS, cands=CANDS):
    js = "[" + ",".join(f"[() => {{ {s} }}, {w}]" for s, w in steps) + "]"
    srv = serve(PROBE.replace("__STEPS__", js), tree_extra=EXTRA, gets={"/issue-drafts": drafts, "/issue-candidates": cands})
    try:
        with tempfile.TemporaryDirectory() as prof:
            r = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={prof}",
                                f"--virtual-time-budget={6000 + sum(w for _, w in steps)}", "--window-size=420,900", "--dump-dom",
                                f"http://127.0.0.1:{srv.server_address[1]}/agents/"], capture_output=True, text=True, timeout=120)
    finally:
        srv.shutdown()
        srv.server_close()
    m = re.search(r'<pre id="probe-out">(.*?)</pre>', r.stdout, re.S)
    out = json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")) if m else {"unfinished": True}
    out["log"] = srv.state["log"]
    return out


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageIssueTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = {k: run_case(v) for k, v in CASES.items()}
        cls.results.update({k: run_case(v, LOCKED_DRAFTS, LOCKED_CANDS) for k, v in LOCKED_CASES.items()})

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("missing", out, out)
        self.assertEqual(out.get("errors"), [], out.get("errors"))
        return out

    def posted(self, out, path):
        return [b for m, p, b in out["log"] if m == "POST" and p == path]

    def test_the_row_and_your_turn(self):
        out = self.got("the row and 人の番")
        self.assertIn("決定", out["row"])
        self.assertIn("⚖ u", out["row"])
        self.assertIn("意見待ち 1/2", out["row"])
        self.assertIn("AI が記録", out["row"])
        self.assertTrue(out["inYou"])        # an opinion asked of the viewer is their turn

    def test_the_issue_place(self):
        out = self.got("the 論点の場")
        self.assertTrue(out["open"])
        self.assertEqual(out["secs"], ["論点", "意見", "案", "決定", "履歴"])
        for s in ("週の会議をいつにするか", "v (AI の下書きを本人が出した): 火曜がよい", "火曜  ＋ 皆が空いている", "火曜にする",
                  "理由が記録されていません", "AI が記録(決める人が直せる)", "あなたの AI の下書き"):
            self.assertIn(s, out["text"])
        for b in ("この下書きを出す", "捨てる", "意見を出す", "意見を出さない", "意見を頼む", "案を足す", "直す", "取り消す", "見直しにする"):
            self.assertIn(b, out["buttons"])
        pub = self.posted(out, "/issue-drafts")
        self.assertEqual(pub, [{"issue": ISSUE, "draft": "d1", "action": "publish", "text": "水曜もありうる"}])
        ops = [b for b in self.posted(out, "/tree") if (b or {}).get("op") == "issue"]
        self.assertEqual(ops, [{"op": "issue", "action": "opinion", "id": ISSUE, "text": "木曜でも"}])


    def test_candidates_to_choose(self):
        out = self.got("candidates")
        self.assertEqual(out["btn"], "⚖️ 論点の候補 1")
        for x in ("研究の方針をどうするか", "方針が決まらないと進まない", "💬 s1", "あなたにだけ見えます"):
            self.assertIn(x, out["cand"])
        self.assertEqual(self.posted(out, "/issue-candidates"), [{"id": "c1", "action": "adopt"}])

    def test_a_draft_behind_the_window(self):
        out = self.got("locked draft")
        self.assertIn("AI の下書きがあります。解錠して見る", out["text"])
        self.assertNotIn("あなたの AI の下書き", out["text"])
        self.assertEqual((out["tiers"], out["open"]), (["root"], True))        # the window asked for, and drawn again
        self.assertEqual(self.posted(out, "/issue-drafts"), [])

    def test_candidates_behind_the_window(self):
        out = self.got("locked candidates")
        self.assertEqual(out["btn"], "⚖️ 論点の候補 3")
        self.assertIn("ルート・ホストのチャットからの候補 2 件も見る", out["cand"])
        self.assertIn("研究の方針をどうするか", out["cand"])
        self.assertEqual((out["tiers"], out["open"]), (["root"], True))


if __name__ == "__main__":
    unittest.main()
