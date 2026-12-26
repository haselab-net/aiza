"""The room's screen page (static/meet-screen.html, the deployment notes) in
headless Chrome against a stand-in gateway: a code while it is not joined,
then the live meeting -- the open tree, the node shown with its summary and
its 「見せる」 image, the changes marked -- everything put in as text.

    python3 -m unittest discover -s tests -v
"""
import http.server
import json
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from test_page_flow import CHROME

STATIC = Path(__file__).resolve().parents[1] / "static"
# the emoji audit (test_page_no_emoji reads out["left"])
AUDIT = (Path(__file__).resolve().parent / "emoji_audit.js").read_text()
A, B = "n0000000000d1", "n0000000000d2"
LIVE = {"paired": True, "meeting": {"id": "m0000000000e1", "title": "週の会議", "state": "live", "presenter": "v", "cur": B,
                                    "open": [A], "since": 1790000000, "questions": 2, "rev": 3,
                                    "mode": "tree", "turn": 0, "roots": [A],
                                    "agenda": [{"who": "v", "minutes": 10, "nodes": [A], "state": "now", "started": 1790000000, "extra": 0,
                                                "links": [{"title": "デモ", "url": "https://example.org/", "embed": False}]},
                                               {"who": "w", "minutes": 5, "nodes": [B], "state": "waiting", "started": None, "extra": 0, "links": []}]},
        "nodes": [{"id": A, "parent": None, "title": "<img src=x onerror=alert(1)>研究の根", "state": "open", "changes": [], "questions": 0, "shows": []},
                  {"id": B, "parent": A, "title": "実験A", "state": "open",
                   "ball": {"kind": "person", "who": "v", "text": "見て"}, "changes": ["new", "decided"], "questions": 2,
                   "shows": [{"i": 0, "file": "fig1.png", "by": "v"}, {"i": 1, "file": "data.csv", "by": "v"}],
                   "summary": {"text": "条件Aで差が出た"}, "tr": {"title": "Experiment A"}}]}


OPEN_DEFAULT = {"paired": False, "name": "3F 会議室", "mark": ["🍎", "#e5534b"]}
OPEN = [OPEN_DEFAULT]          # what POST /agents/meet/screen/code answers (None: 401, log in)

def run(states):
    seq = list(states)

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path == "/agents/meet/screen/code":
                if OPEN[0] is None:
                    return self.send(401, json.dumps({"error": "login", "login": "/agents/meet/screen/login"}).encode(), "application/json")
                return self.send(200, json.dumps(OPEN[0]).encode(), "application/json")
            self.send(404, b"", "text/plain")

        def do_GET(self):
            p = self.path.split("?")[0]
            if p == "/screen":
                html = (STATIC / "meet-screen.html").read_text().replace(
                    "</body>", '<script src="/agents/probe.js"></script></body>')
                return self.send(200, html.encode(), "text/html; charset=utf-8")
            if p == "/agents/probe.js":
                js = (AUDIT + "window.__errs=[];addEventListener('error',(e)=>window.__errs.push(e.message));"
                      "setTimeout(()=>{const o={code:document.getElementById('sname').textContent,mark:document.getElementById('mark').textContent,"
                      "login:!document.getElementById('login').hidden,form:!document.getElementById('name-form').hidden,"
                      "waitHidden:document.getElementById('wait').hidden,head:document.getElementById('m-title').textContent,points:document.getElementById('points').hidden?null:[...document.querySelectorAll('#points li')].map((e)=>e.textContent),pageno:document.getElementById('pageno').hidden?null:document.getElementById('pageno').textContent,summaryHidden:document.getElementById('summary').hidden,kids:document.querySelectorAll('#kids li').length,meta:document.getElementById('m-meta').textContent,title:document.getElementById('cur-title').textContent,"
                      "summary:document.getElementById('summary').textContent,outline:[...document.querySelectorAll('#outline .row')].map((r)=>r.textContent),"
                      "imgs:[...document.querySelectorAll('#files img')].map((i)=>i.getAttribute('src')),files:document.getElementById('files').textContent,"
                      "corner:document.getElementById('corner').hidden?null:document.getElementById('corner').textContent,"
                      "waitWho:document.getElementById('w-who').textContent,waitNodes:document.getElementById('w-nodes').textContent,"
                      "material:document.getElementById('material').hidden?null:document.getElementById('material').textContent,"
                      "strike:[...document.querySelectorAll('#outline .ttl,#kids .ttl')].filter((e)=>getComputedStyle(e).textDecorationLine.includes('line-through')).length,"
                      "doneIcons:[...document.querySelectorAll('#outline .done .ttl svg,#kids .done .ttl svg')].filter((e)=>e.getBoundingClientRect().width>0).length,"
                      "fit:getComputedStyle(document.getElementById('main')).getPropertyValue('--fit').trim(),"
                      "over:document.getElementById('main').scrollHeight>document.getElementById('main').clientHeight+1,"
                      "injected:document.querySelectorAll('#show img:not([src*=\"meet/screen/file\"])').length,errs:window.__errs,left:window.__emojiAudit()};"
                      "const pre=document.createElement('pre');pre.id='probe-out';pre.textContent=JSON.stringify(o);document.body.appendChild(pre);},5000);")
                return self.send(200, js.encode(), "application/javascript")
            if p == "/agents/meet/screen/state":
                body = seq.pop(0) if len(seq) > 1 else seq[0]
                if body is None:
                    return self.send(401, b"{}", "application/json")
                return self.send(200, json.dumps(body).encode(), "application/json")
            f = STATIC / p[len("/agents/"):] if p.startswith("/agents/") else None
            if f and f.is_file():
                kind = {".js": "application/javascript", ".css": "text/css"}.get(f.suffix, "text/plain")
                return self.send(200, f.read_bytes(), kind)
            self.send(404, b"", "text/plain")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever,
                     kwargs={"poll_interval": 0.05}, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory() as prof:
            r = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={prof}",
                                "--virtual-time-budget=8000", "--window-size=1600,900", "--dump-dom",
                                f"http://127.0.0.1:{srv.server_address[1]}/screen"], capture_output=True, text=True, timeout=120)
    finally:
        srv.shutdown()
        srv.server_close()
    import re
    m = re.search(r'<pre id="probe-out">(.*?)</pre>', r.stdout, re.S)
    return json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")) if m else None


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class MeetScreenPageTest(unittest.TestCase):
    def test_a_practice(self):
        # ▶ 練習する on the room's screen (2026-12-03): the same view, its code kept in the head
        pr = json.loads(json.dumps(LIVE))
        pr.update(practice=True, screen={"id": "s1", "name": "3F 会議室", "mark": ["🍎", "#e5534b"]})
        pr["meeting"].update(title="", practice=True, since=None, agenda=[{"who": "v", "nodes": [A], "state": "presenting", "links": []}])
        out = run([pr])
        self.assertEqual(out["errs"], [])
        self.assertTrue(out["waitHidden"])
        self.assertEqual(out["head"], "▶ v さんの発表の練習")
        self.assertIn("3F 会議室", out["meta"])
        self.assertTrue(out["title"].startswith("Experiment A"))
        self.assertIn("条件Aで差が出た", out["summary"])
        # the presenter's own rows (2026-12-10): the items chosen, numbered, nothing under them
        self.assertEqual(out["outline"], ["1. <img src=x onerror=alert(1)>研究の根"])
        self.assertEqual(out["injected"], 0)

    def test_done_is_not_struck_through(self):
        # 2026-12-10: a node done is muted with a ✓, never struck through (it reads as taken back)
        v = json.loads(json.dumps(LIVE))
        for n in v["nodes"]:
            n["state"] = "done"
        v["nodes"].append({"id": "n0000000000d3", "parent": B, "title": "子", "state": "done", "changes": [], "questions": 0, "shows": []})
        v["meeting"]["page"] = 9
        out = run([v])
        self.assertEqual(out["errs"], [])
        self.assertGreaterEqual(out["kids"], 1)
        self.assertEqual(out["strike"], 0)
        self.assertGreaterEqual(out["doneIcons"], 3)

    def test_a_long_slide_fits(self):
        # 枠に収める (2026-12-10): a short one at full size; a long one shrinks to fit the frame
        out = run([LIVE])
        self.assertEqual(out["fit"], "1")
        self.assertFalse(out["over"])
        v = json.loads(json.dumps(LIVE))
        v["nodes"][1]["summary"] = {"text": "x", "did": "長い。" * 120, "why": "理由。" * 60, "found": "分かった。" * 60}
        out = run([v])
        self.assertLess(float(out["fit"]), 1)
        self.assertFalse(out["over"])

    def test_points_and_screens(self):
        # 要点 and 画面分け (2026-12-03): the points under the title; 3 figures by themselves on
        # two screens (2, then 1), 「1/2」 in the corner; the files and children on the last
        v = json.loads(json.dumps(LIVE))
        b = v["nodes"][1]
        b["shows"] = [{"i": i, "file": f"g{i}.png", "by": "v"} for i in range(3)] + [{"i": 3, "file": "data.csv", "by": "v"}]
        b["summary"] = {"text": "x", "did": "回した", "points": ["指令値 0.5 で回った", "電圧 3V では回らない"]}
        v["nodes"].append({"id": "n0000000000d3", "parent": B, "title": "子", "state": "open", "changes": [], "questions": 0, "shows": []})
        out = run([v])
        self.assertEqual(out["errs"], [])
        self.assertEqual(out["points"], ["指令値 0.5 で回った", "電圧 3V では回らない"])
        self.assertTrue(out["summaryHidden"])                     # the points stand for the summary
        self.assertEqual(out["pageno"], "1/2")
        self.assertEqual([i.split("i=")[1] for i in out["imgs"]], ["0", "1"])
        self.assertNotIn("data.csv", out["files"])
        self.assertEqual(out["kids"], 0)
        v["meeting"]["page"] = 1
        out = run([v])
        self.assertEqual(out["pageno"], "2/2")
        self.assertIsNone(out["points"])
        self.assertEqual([i.split("i=")[1] for i in out["imgs"]], ["2"])
        self.assertIn("data.csv", out["files"])
        self.assertEqual(out["kids"], 1)
        # one screen: no number; no points: the summary as before
        out = run([LIVE])
        self.assertIsNone(out["pageno"])
        self.assertIsNone(out["points"])
        self.assertFalse(out["summaryHidden"])

    def test_open_first(self):
        # 2026-12-10: no code -- its mark and name, big, and a name to set
        out = run([None, OPEN[0]])
        self.assertEqual((out["code"], out["mark"]), ("3F 会議室", "🍎"))
        self.assertTrue(out["form"])
        self.assertFalse(out["login"])
        self.assertFalse(out["waitHidden"])
        self.assertEqual(out["errs"], [])

    def test_a_login_first(self):
        # no pass on this PC: the Google login of the lab (a screen account)
        OPEN[0] = None
        try:
            out = run([None])
        finally:
            OPEN[0] = OPEN_DEFAULT
        self.assertTrue(out["login"])
        self.assertFalse(out["form"])
        self.assertEqual(out["errs"], [])

    def test_the_live_meeting(self):
        out = run([LIVE])
        self.assertTrue(out["waitHidden"])
        self.assertTrue(out["title"].startswith("Experiment A"))        # translated, as the tree is
        self.assertIn("新しい", out["title"])
        self.assertIn("決まった", out["title"])
        self.assertEqual(out["summary"], "条件Aで差が出た")
        self.assertEqual(out["imgs"], [f"/agents/meet/screen/file?node={B}&i=0"])
        self.assertIn("📎 data.csv", out["files"])
        self.assertEqual(len(out["outline"]), 2)
        self.assertIn("<img src=x onerror=alert(1)>研究の根", out["outline"][0])
        self.assertEqual(out["injected"], 0)                              # a title is text, never markup
        self.assertEqual(out["errs"], [])

    def test_corner(self):
        out = run([LIVE])
        self.assertIn("発表 v", out["corner"])
        self.assertIn("次 w", out["corner"])
        self.assertIn("残り -", out["corner"])        # long past its time: shown as over

    def test_waiting_for_the_next(self):
        import copy
        v = copy.deepcopy(LIVE)
        v["meeting"].update(mode="wait", turn=1)
        out = run([v])
        self.assertEqual(out["waitWho"], "次は w さん")
        self.assertIn("Experiment A", out["waitNodes"])     # the next one's nodes, translated

    def test_a_link_that_refuses_frames(self):
        import copy
        v = copy.deepcopy(LIVE)
        v["meeting"].update(mode="material", material={"kind": "link", "i": 0})
        out = run([v])
        self.assertIn("このサイトは枠の中に出せません", out["material"])
        self.assertIn("https://example.org/", out["material"])
        self.assertEqual(out["errs"], [])


if __name__ == "__main__":
    unittest.main()
