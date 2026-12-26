"""探す's 仕事 on the page (search.js runWorkSearch): GET /search/work's rows, one a chat, as it is typed."""
import json
import re
import subprocess
import tempfile
import unittest

from page_harness import T0, serve
from test_page_flow import CHROME
from test_page_tree import PROBE

HIT = {"label": "x", "archived": False, "stopped": False, "kind": "done", "text": "", "ts": T0, "seq": 1, "role": None, "marks": [], "at": ""}
ANSWER = {"locked": 2, "building": 0, "recent": False, "hits": [
    dict(HIT, session_id="aaaaaaaaaa01", label="s1", text="<b>needle</b> を直した", role="lead", marks=["needle"], at="needle"),
    dict(HIT, session_id="aaaaaaaaaa05", label="ended", stopped=True, kind="branch", text="枝の題 — 何か", role="helper", seq=None),
    dict(HIT, session_id="aaaaaaaaaa09", label="archived", archived=True, stopped=True, kind="check", text="見てほしい物")]}
ROWS = ("[...document.querySelectorAll('#search-results > .search-hit-row')].map((e) => ({ id: e.dataset.sessionId,"
        " label: e.querySelector('a.label').textContent, dot: !!e.querySelector('.dot.stopped'), role: !!e.querySelector('.trole'),"
        " text: e.querySelector('.snippet').textContent, marks: [...e.querySelectorAll('.snippet mark')].map((m) => m.textContent) }))")
STEPS = [
    ("document.querySelector('#work-views a[data-view=search]').click(); document.getElementById('search-tab-work').click()", 500),
    ("out.tabs = [...document.querySelectorAll('.search-modes [data-mode]')].map((b) => b.textContent);"
     " out.on = document.querySelector('.search-modes .on').dataset.mode; out.field = !!document.getElementById('search-input').offsetParent;"
     " const i = document.getElementById('search-input'); for (const v of ['直', '直し', '直した?']) { i.value = v; i.dispatchEvent(new Event('input', { bubbles: true })); }", 800),
    (f"out.rows = {ROWS}; out.status = document.getElementById('search-status').textContent;"
     " document.getElementById('search-tab-name').click()", 300),
    ("out.left = document.querySelectorAll('#search-results > *').length; document.getElementById('search-tab-work').click()", 500),
    ("out.kept = localStorage.getItem('aiza-search-mode'); document.querySelector('#search-results > .search-hit-row').click()", 800),
    ("out.hash = location.href", 100),
]
# 仕事 the one last used, and the page opened at 探す itself: before the page's later parts are there
AT_LOAD = [("localStorage.setItem('aiza-search-mode', 'work'); if (!sessionStorage.again) { sessionStorage.again = 1; location.href = '/work/search'; }", 1500),
           (f"out.on = document.querySelector('.search-modes .on').dataset.mode; out.shown = !!document.getElementById('search-results').offsetParent; out.rows = {ROWS}.length", 100)]

# 仕事's and 全文's rows when the passkey window closes, and when 探す is closed
OPEN = {"ok": True, "unlocked": True, "expires_at": 9999999999, "tier": "root"}
N = "document.querySelectorAll('#search-results > *').length"
SHUT = f"out.before.push({N}); updateUnlockBadge(%s); out.shut.push({N})"
WINDOW = [
    (f"out.before = []; out.shut = []; out.again = []; updateUnlockBadge({json.dumps(OPEN)});"
     " document.querySelector('#work-views a[data-view=search]').click(); document.getElementById('search-tab-work').click()", 500),
    (SHUT % json.dumps({"ok": True, "unlocked": False}), 500),
    (f"out.again.push({N}); updateUnlockBadge({json.dumps(OPEN)}); document.getElementById('search-tab-full').click();"
     " document.getElementById('search-input').value = 'needle'; document.getElementById('search-form').requestSubmit()", 500),
    (SHUT % json.dumps(dict(OPEN, tier="host")), 500),       # root's part closed
    (f"out.again.push({N}); ui.search.close(); out.closed = {N}", 100),
]


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class SearchWorkPageTest(unittest.TestCase):
    def run_steps(self, steps, probe=PROBE):
        js = "[" + ",".join(f"[() => {{ {s} }}, {w}]" for s, w in steps) + "]"
        srv = serve(probe.replace("__STEPS__", js), gets={"/search/work": ANSWER, "/unlock/status": OPEN})
        try:
            with tempfile.TemporaryDirectory() as prof:
                r = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={prof}",
                                    f"--virtual-time-budget={8000 + sum(w for _, w in steps)}", "--window-size=420,900", "--dump-dom",
                                    f"http://127.0.0.1:{srv.server_address[1]}/agents/"], capture_output=True, text=True, timeout=120)
        finally:
            srv.shutdown()
            srv.server_close()
        m = re.search(r'<pre id="probe-out">(.*?)</pre>', r.stdout, re.S)
        self.assertTrue(m, "unfinished")
        out = json.loads(m.group(1).replace("&quot;", '"').replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&"))
        self.assertEqual(out.get("errors"), [], out)
        return out, srv

    def test_the_page_opened_at_the_tab_itself(self):
        first = 'q("#work-views a[data-view=tree]").click()'     # the probe's own first step: it would close 探す
        self.assertIn(first, PROBE)
        out, _ = self.run_steps(AT_LOAD, PROBE.replace(first, "0"))
        self.assertEqual((out["on"], out["shown"], out["rows"]), ("work", True, 3))

    def test_the_rows_go_with_the_window_and_with_the_panel(self):
        out, srv = self.run_steps(WINDOW)
        self.assertEqual((out["before"], out["shut"], out["again"], out["closed"]), ([3, 1], [0, 0], [3, 1], 0))
        asked = [(m, p) for m, p, _ in srv.state["log"]]
        self.assertEqual(asked.count(("POST", "/search/work")), 2)
        self.assertEqual(asked.count(("GET", "/search?q=needle")), 2)

    def test_the_tab_asks_as_it_is_typed_and_opens_the_chat(self):
        out, srv = self.run_steps(STEPS)
        self.assertEqual((out["tabs"], out["on"], out["field"]), (["状態", "名前", "仕事", "全文"], "work", True))
        a, b, c = out["rows"]
        self.assertEqual((a["id"], a["dot"], a["role"], a["marks"]), ("aaaaaaaaaa01", False, True, ["needle"]))
        self.assertIn("<b>needle</b> を直した", a["text"])      # text, never markup
        self.assertEqual((b["dot"], b["role"], b["marks"]), (True, True, []))
        self.assertIn("枝の題 — 何か", b["text"])
        self.assertFalse(c["dot"])          # archived says it already
        self.assertIn("3", out["status"])
        self.assertIn("2", out["status"])   # the locked ones, counted
        self.assertEqual((out["left"], out["kept"]), (0, "work"))
        self.assertIn("aaaaaaaaaa01", out["hash"])
        asked = json.dumps([str(x) for x in srv.state["log"]], ensure_ascii=False)
        self.assertNotIn("/shared/v/search/work", asked)
        self.assertEqual([(m, p) for m, p, _ in srv.state["log"] if "/search" in p], [("POST", "/search/work")] * 3)
        self.assertEqual([b for _, p, b in srv.state["log"] if p == "/search/work"], [{"q": ""}, {"q": "直した?"}, {"q": "直した?"}])


if __name__ == "__main__":
    unittest.main()
