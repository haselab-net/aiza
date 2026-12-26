"""aiza-out slack: a reply to a long thread (2026-12-25, a report: opening failed three times on one thread of
~25 replies, while opened by hand its first post was there after 2.4 s). The whole of post() runs in a headless
Chrome on a made-up Slack: every request is answered here (Fetch), nothing goes out. The thread's list draws only
the rows in view, as Slack's does, and may go to its end by itself a moment after it opened.

    python3 -m unittest discover -s tests -p test_out_slack_thread.py -v
"""
import heavy_lock; heavy_lock.take()  # noqa: E702 -- one heavy test run at a time (waits while another goes on)
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHROME = shutil.which("google-chrome") or shutil.which("chromium")
TS = "1700000000.000100"

PAGE = r"""<!doctype html><meta charset="utf-8"><body><div data-qa="threads_flexpane"><div data-qa="slack_kit_list">
<div id="s" style="height:600px;width:500px;overflow-y:scroll;position:relative"><div id="in"></div></div></div><div id="foot"></div></div><script>
const MODE = %s, ROOT = '1700000000.000100', H = 120;
if (/\/thread\//.test(location.pathname)) {
  const rows = [...Array(26)].map((_, i) => ({ ts: `17000000${String(i).padStart(2, '0')}.000100`, text: i === 24 || i === 12 ? 'お返事です(前に送った物)' : 'SECRET' + i }));
  if (MODE === 'other') rows[0].ts = '1699999999.000100';
  const s = document.getElementById('s'), inner = document.getElementById('in');
  const draw = () => {
    inner.style.height = rows.length * H + 'px';
    const a = Math.floor(s.scrollTop / H) - 1, b = a + 8;
    inner.innerHTML = rows.map((r, i) => i < a || i > b ? '' : `<div data-qa="virtual-list-item" data-item-key="${r.ts}" style="position:absolute;top:${i * H}px;height:${H}px;width:400px">` +
      `<div data-qa="message_container" class="${r.ts === ROOT ? 'c-message_kit__thread_message--root' : ''}"><div data-qa="message-text">${r.text}</div></div></div>`).join('');
  };
  s.addEventListener('scroll', draw);
  if (MODE === 'late') {        // the newest three come only 1.2 s after the list was brought to its end; the send is lost
    const rest = rows.splice(23);
    s.addEventListener('scroll', () => { if (s.scrollTop > 1500 && rest.length && !window.coming) { window.coming = true; setTimeout(() => { rows.push(...rest.splice(0)); draw(); }, 1200); } });
  }
  draw();
  window.sent = []; window.shots = 0;
  setTimeout(() => {
    document.getElementById('foot').innerHTML = `<div data-qa="reply_container"><div data-qa="message_input"><div contenteditable="true" style="width:300px;height:40px"></div></div>` +
      `<input type="checkbox" data-qa="threads_footer_broadcast_checkbox"><button data-qa="texty_send_button">送信</button></div>`;
    const e = document.querySelector('[contenteditable]');
    document.querySelector('button').onclick = () => {
      window.sent.push(e.innerText); e.textContent = '';
      if (MODE === 'lost' || MODE === 'late') return;
      if (MODE === 'middle') {        // not sent either, and the list draws its middle, not seen before the send
        Object.defineProperty(s, 'scrollTop', { get: () => 11 * H, set() {} }); draw(); return;
      }
      rows.push({ ts: '1700009999.000100', text: window.sent.at(-1) }); draw(); if (MODE !== 'still') s.scrollTop = s.scrollHeight;
    };
  }, 400);
  if (MODE !== 'stay' && MODE !== 'late') setTimeout(() => { s.scrollTop = s.scrollHeight; }, 900);      // on to the newest, by itself
}
</script>"""

RUN = r"""
const out = {};
const mode = process.env.MODE, page = process.env.PAGE_HTML;
async function svcPostTab() {
  const tab = await cdpTab();
  const ws = tab.raw;
  ws.addEventListener('message', (e) => {
    const m = JSON.parse(e.data);
    if (m.method !== 'Fetch.requestPaused') return;
    const go = /^https:\/\/ws\.slack\.com\//.test(m.params.request.url);
    const body = go ? `<script>location.replace('https://app.slack.com/client/T1/C1')</script>` : page;
    tab.send('Fetch.fulfillRequest', { requestId: m.params.requestId, responseCode: 200,
      responseHeaders: [{ name: 'content-type', value: 'text/html; charset=utf-8' }], body: Buffer.from(body).toString('base64') });
  });
  await tab.send('Fetch.enable', { patterns: [{ urlPattern: '*' }] });
  return { ...tab, close: async () => { out.sent = await tab.ev('window.sent'); tab.leave(); } };
}
try { out.ok = await post('slack', { channel_url: 'https://ws.slack.com/archives/C1/p1700000005000100?thread_ts=1700000000.000100', thread_ts: '1700000000.000100', text: 'お返事です' }, '/tmp'); }
catch (e) { out.err = e.message; out.beforeSend = e.beforeSend; }
console.log(JSON.stringify(out)); process.exit(0);
"""


@unittest.skipUnless(CHROME and shutil.which("node"), "headless Chrome and node are needed")
class SlackThreadTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        src = (ROOT / "bin/aiza-out").read_text(encoding="utf-8")
        src = src[:src.index("const [cmd, ...rest] = process.argv")].replace("async function svcPostTab(", "async function svcPostTabReal(")
        src = src.replace("return { send, ev, close, leave };", "return { raw: ws, send, ev, close, leave };")
        assert "raw: ws" in src
        cls.src = src + RUN
        with ThreadPoolExecutor(7) as ex:
            cls.got = dict(zip(cls.MODES, ex.map(cls.run_one, cls.MODES)))

    MODES = ("stay", "down", "still", "other", "lost", "middle", "late")

    @classmethod
    def run_one(cls, mode):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            p = Path(d, "run.mjs")
            p.write_text(cls.src.split("\n", 1)[1] if cls.src.startswith("#!") else cls.src, encoding="utf-8")
            chrome = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", "--remote-debugging-port=0",
                                       f"--user-data-dir={d}/prof", "--no-first-run", "about:blank"],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            try:
                port = next(ln.split(":")[-1].split("/")[0] for ln in chrome.stderr if "DevTools listening" in ln)
                r = subprocess.run(["node", str(p)], capture_output=True, text=True, timeout=150,
                                   env={"PATH": os.environ["PATH"], "HOME": d, "CDP_PORT": port, "MODE": mode,
                                        "PAGE_HTML": PAGE % json.dumps(mode)})
                return json.loads(r.stdout.splitlines()[-1]) if r.stdout else {"err": r.stderr[-1500:]}
            finally:
                chrome.kill()
                chrome.wait()
                chrome.stderr.close()

    def test_the_reply_goes_once_wherever_the_list_stands(self):
        for mode in ("stay", "down", "still"):
            self.assertEqual(self.got[mode], {"ok": "投稿した(ts 1700009999.000100)", "sent": ["お返事です"]}, mode)

    def test_another_threads_pane_stops_before_the_send_and_says_what_was_there(self):
        g = self.got["other"]
        self.assertEqual((g["sent"], g["beforeSend"]), ([], True))
        self.assertRegex(g["err"], r"スレッド 1700000000\.000100 が開かない.*枠 あり.*投稿の行 \d+")
        self.assertNotIn("SECRET", g["err"])

    def test_an_older_reply_with_the_same_words_is_not_taken_for_this_one(self):
        for mode in ("lost", "middle", "late"):     # seen before the send; drawn only after it; drawn late at the end
            g = self.got[mode]
            self.assertNotIn("ok", g, mode)
            self.assertEqual((g["sent"], g["beforeSend"]), (["お返事です"], False), mode)


if __name__ == "__main__":
    unittest.main()
