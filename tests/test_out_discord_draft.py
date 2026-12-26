"""aiza-out discord and the draft it leaves (2026-12-03, the user from an Email box session):
Discord kept the copy of a text aiza-out had sent as the box's draft, and on the next open every
post stopped on 「入力欄に書きかけの文がある」 -- also other sessions' (one browser for the box).
Against a local stand-in channel (its draft in localStorage, kept also after a send, as Discord
did) and a stand-in gate, in headless Chrome: after a post the channel opened again has an empty
box; a draft that is the very text of a post that went out (~/.out, result ok) is taken out with
keys and the post goes on; anyone else's words stop it as before. Nothing leaves 127.0.0.1.

    python3 -m unittest tests.test_out_discord_draft -v
"""
import heavy_lock; heavy_lock.take()  # noqa: E702 -- one heavy test run at a time (waits while another goes on)
import json
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from free_port import free_port

ROOT = Path(__file__).resolve().parents[1]
CHROME = shutil.which("google-chrome") or shutil.which("chromium")
NODE = shutil.which("node")

CHANNEL = """<!doctype html><meta charset="utf-8"><body><ol id="msgs"></ol>
<div role="textbox" contenteditable="true" data-slate-editor="true" id="box"></div>
<script>
const box = document.getElementById('box'), K = 'draft';
box.innerText = localStorage.getItem(K) || '';
// the draft follows the editor's own input (a script's change of the text is not one)
box.addEventListener('input', () => localStorage.setItem(K, box.innerText.trim()));
box.addEventListener('keydown', (e) => {
  if (e.key !== 'Enter' || e.shiftKey) return;
  e.preventDefault();
  const t = box.innerText; if (!t.trim()) return;
  const n = document.querySelectorAll('li').length, li = document.createElement('li'), d = document.createElement('div');
  li.id = 'chat-messages-' + n; d.id = 'message-content-' + n; d.textContent = t; li.appendChild(d);
  document.getElementById('msgs').appendChild(li);
  localStorage.setItem('sent', String(Number(localStorage.getItem('sent') || 0) + 1));
  box.innerText = '';            // ...and, as Discord did, the sent text stays as the draft
});
</script>"""


class Gate(BaseHTTPRequestHandler):
    seen = []

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
        Gate.seen.append(req)
        b = json.dumps({"ok": True, **({"reuse_left": 2} if req.get("before_send") else {})}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


@unittest.skipUnless(CHROME and NODE, "headless Chrome and node are needed")
class DiscordDraftTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        d = Path(cls.tmp.name)
        (d / "site").mkdir()
        (d / "site" / "chan.html").write_text(CHANNEL)
        site = d / "site"

        class Site(SimpleHTTPRequestHandler):
            def __init__(self, *a, **k):
                super().__init__(*a, directory=str(site), **k)

            def log_message(self, *a):
                pass
        cls.web = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        cls.gate = ThreadingHTTPServer(("127.0.0.1", 0), Gate)
        for s in (cls.web, cls.gate):
            threading.Thread(target=s.serve_forever,
                             kwargs={"poll_interval": 0.05}, daemon=True).start()
        cls.cdp = free_port()
        cls.chrome = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--remote-debugging-port={cls.cdp}",
                                       f"--user-data-dir={d / 'prof'}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{cls.cdp}/json/version", timeout=1)
                break
            except OSError:
                time.sleep(0.1)
        cls.url = f"http://127.0.0.1:{cls.web.server_address[1]}/chan.html"
        cls.out = d / "out"
        cls.out.mkdir()
        (d / "s" / "0123456789ab").mkdir(parents=True)
        cls.env = {"PATH": "/usr/bin:/bin", "HOME": str(d), "AIZA_OUT_DIR": str(cls.out), "CDP_PORT": str(cls.cdp),
                   "AIZA_GATE_URL": f"http://127.0.0.1:{cls.gate.server_address[1]}/gate",
                   "AIZA_TALKTO": str(d / "s" / "0123456789ab" / "talkto_out.jsonl")}
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        cls.chrome.kill()
        cls.chrome.wait()
        for s in (cls.web, cls.gate):
            s.shutdown()
            s.server_close()
        cls.tmp.cleanup()

    def prepared(self, text, ok=None):
        DiscordDraftTest.n += 1
        oid = "o%012x" % DiscordDraftTest.n
        d = self.out / oid
        d.mkdir()
        (d / "action.json").write_text(json.dumps({"kind": "discord", "channel_url": self.url, "channel": "", "text": text}))
        if ok is not None:
            (d / "result.json").write_text(json.dumps({"ok": ok}))
        return oid

    def run_out(self, oid):
        r = subprocess.run([NODE, str(ROOT / "bin" / "aiza-out"), "run", oid], env=self.env, capture_output=True, text=True, timeout=120)
        return r.returncode, (r.stdout + r.stderr).strip()

    def page(self, js):
        """js on the channel, opened in a tab of its own (as the next post would find it)."""
        src = ("const [port, url, js] = process.argv.slice(1);"
               "const t = await (await fetch(`http://127.0.0.1:${port}/json/new?${url}`, { method: 'PUT' })).json();"
               "await new Promise(r => setTimeout(r, 1500));"
               "const ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);"
               "const v = await new Promise(r => { ws.onmessage = e => r(JSON.parse(e.data)); ws.send(JSON.stringify({ id: 1, method: 'Runtime.evaluate', params: { expression: js, returnByValue: true } })); });"
               "console.log(JSON.stringify(v.result.result.value)); ws.close(); await fetch(`http://127.0.0.1:${port}/json/close/${t.id}`);")
        r = subprocess.run([NODE, "--input-type=module", "-e", src, str(self.cdp), self.url, js], capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout or "null")

    def test_1_a_post_leaves_no_draft(self):
        oid = self.prepared("一つ目の知らせ")
        code, said = self.run_out(oid)
        self.assertEqual(code, 0, said)
        self.assertNotIn("before_send", Gate.seen[-1])                       # it went out
        self.assertEqual([t["ok"] for t in json.loads((self.out / oid / "result.json").read_text())["tries"]], [True])
        self.assertIn("実行しました: 投稿した", said)
        self.assertNotIn("ただし", said)
        self.assertEqual(self.page("[document.getElementById('box').innerText.trim(), localStorage.getItem('draft')]"), ["", ""])

    def test_2_our_own_posted_text_left_is_taken_out(self):
        self.prepared("前に送った知らせ", ok=True)          # a post that went out
        self.page("localStorage.setItem('draft', '前に送った知らせ'); 1")
        code, said = self.run_out(self.prepared("二つ目の知らせ"))
        self.assertEqual(code, 0, said)
        self.assertEqual(self.page("[...document.querySelectorAll('li')].length"), 0)   # (each tab its own page)
        self.assertEqual(self.page("localStorage.getItem('draft')"), "")

    def test_3_someone_elses_words_stop_it(self):
        self.prepared("失敗した知らせ", ok=False)           # one that did not go out is not ours to take out
        for words in ("人が書きかけた文", "失敗した知らせ"):
            with self.subTest(words):
                self.page(f"localStorage.setItem('draft', {json.dumps(words)}); 1")
                sent = self.page("Number(localStorage.getItem('sent') || 0)")
                self.last = self.prepared("三つ目の知らせ")
                code, said = self.run_out(self.last)
                self.assertEqual(code, 1, said)
                self.assertIn("入力欄に書きかけの文がある(消さずに止めた)", said)
                self.assertEqual(self.page("localStorage.getItem('draft')"), words)       # left as it was
                self.assertEqual(self.page("Number(localStorage.getItem('sent') || 0)"), sent)
                # stopped before the send: told the gate so, and the same 許可 may run again (2026-12-03)
                self.assertTrue(Gate.seen[-1].get("before_send"))
                self.assertIn("同じ許可でもう一度 aiza-out run", said)
                tries = json.loads((self.out / self.last / "result.json").read_text())["tries"]
                self.assertEqual((tries[-1]["ok"], tries[-1]["before_send"], tries[-1]["reuse_left"]), (False, True, 2))


if __name__ == "__main__":
    unittest.main()
