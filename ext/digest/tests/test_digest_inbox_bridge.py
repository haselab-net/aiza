"""The digest's page asks the aiza page (2026-11-29, the user): from the
新着 tab's frame, by postMessage, only the digest's requests on the digest's sessions, answered to the frame.
In a real browser through the DevTools protocol (real time: the answers come after a fetch or two).

    python3 -m unittest discover -s tests -v
"""
import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

from page_harness import serve  # noqa: E402
from free_port import free_port

CHROME = shutil.which("google-chrome") or shutil.which("chromium")

# Run inside the frame (the page's CSP forbids eval there, so the DevTools protocol runs it in the frame): ask the aiza
# page, and return each answer (or none after 5 s).
ASK = r"""
(async () => {
  const got = {};
  window.addEventListener('message', e => { if (e.data && e.data.aizaInbox === 1) got[e.data.id] = e.data.error ? 'err:' + e.data.error : JSON.stringify(e.data.result); });
  const ask = (id, op, args) => parent.postMessage({ aizaInbox: 1, id, op, args, tap: false }, location.origin);
  ask(1, 'sessions', {});
  ask(2, 'start', { preset: 'claude-tui', label: 'digest: x', cwd: 'digest', group: 'digest' });
  ask(3, 'send', { sid: 'aaaaaaaaaa01', text: 'hi' });
  ask(4, 'run', {});
  ask(5, 'start', { preset: 'mail-tui', label: 'digest: 見積もり', cwd: 'digest', group: 'digest', initial_message: '項目です', evil: 1, skip_permissions: false });
  // 読み上げ (2026-12-03): aiza's voice settings, read and written here -- only those
  ask(7, 'speak_prefs', {});
  ask(8, 'speak_set', { key: 'aiza-speak-voice-en', value: 'Google US English' });
  ask(9, 'speak_set', { key: 'aiza-token', value: 'x' });
  ask(10, 'speak_set', { key: 'aiza-speak-sink', value: 'x' });
  ask(11, 'tts', { voice: '../x', text: 'a' });
  for (let i = 0; i < 50 && Object.keys(got).length < 10; i++) await new Promise(r => setTimeout(r, 100));
  return got;
})()
"""
# The aiza page itself posting the same: not the frame, so no answer reaches anyone (checked from the page).
FROM_PAGE = r"""
(async () => {
  let answered = false;
  const w = document.querySelector('#email-overlay iframe').contentWindow;
  w.addEventListener('message', e => { if (e.data && e.data.aizaInbox === 1 && e.data.id === 6) answered = true; });
  window.addEventListener('message', e => { if (e.data && e.data.aizaInbox === 1 && e.data.id === 6 && 'result' in e.data) answered = true; });
  window.postMessage({ aizaInbox: 1, id: 6, op: 'sessions', args: {} }, location.origin);
  await new Promise(r => setTimeout(r, 1500));
  return answered;
})()
"""


def cdp_eval(port, tab, expr, in_frame=False):
    """expr's value, in the page -- or in its (first) frame, in a world of its own (in_frame)."""
    js = ("const [port, tab, expr, inFrame] = process.argv.slice(1);"
          "const t = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find(x => x.id === tab);"
          "const ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);"
          "let n = 0; const pend = {}; ws.onmessage = e => { const m = JSON.parse(e.data); if (pend[m.id]) pend[m.id](m); };"
          "const send = (method, params) => new Promise(r => { const i = ++n; pend[i] = r; ws.send(JSON.stringify({ id: i, method, params })); });"
          "let ctx; if (inFrame === '1') { const tree = (await send('Page.getFrameTree', {})).result.frameTree;"
          "  const fr = tree.childFrames[0].frame.id; ctx = (await send('Page.createIsolatedWorld', { frameId: fr, worldName: 'test' })).result.executionContextId; }"
          "const m = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true, ...(ctx ? { contextId: ctx } : {}) });"
          "console.log(JSON.stringify(m.result.result.value ?? m.result)); ws.close();")
    r = subprocess.run(["node", "--input-type=module", "-e", js, str(port), tab, expr, "1" if in_frame else "0"],
                       capture_output=True, text=True, timeout=60)
    return json.loads(r.stdout or "null")


@unittest.skipUnless(CHROME, "headless Chrome is needed")
class InboxBridgeTest(unittest.TestCase):
    def test_only_the_digests_requests_from_the_frame(self):
        srv = serve("", ext=["digest"], gets={"/tasks/digest": {"digest": None, "mailbox": True, "box": True, "watches": {}}})
        port = free_port()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as prof:   # Chrome's helpers may still write after it is killed
            chrome = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--remote-debugging-port={port}",
                                       f"--user-data-dir={prof}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                for _ in range(100):
                    try:
                        urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1)
                        break
                    except OSError:
                        time.sleep(0.1)
                url = f"http://127.0.0.1:{srv.server_address[1]}/inbox"
                tab = json.loads(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/json/new?{url}", method="PUT"),
                                                        timeout=10).read())["id"]
                time.sleep(2)
                cdp_eval(port, tab, "localStorage.setItem('aiza-speak-rate', '1.5'); localStorage.setItem('aiza-speak-sink', 'dev1');"
                                    " localStorage.setItem('aiza-lang', 'ja'); localStorage.setItem('aiza-other', 'no'); 1")
                got = cdp_eval(port, tab, ASK, in_frame=True)
                stored = cdp_eval(port, tab, "[localStorage.getItem('aiza-speak-voice-en'), localStorage.getItem('aiza-token'),"
                                             " localStorage.getItem('aiza-speak-sink')]")
                from_page = cdp_eval(port, tab, FROM_PAGE)
            finally:
                chrome.kill()
                chrome.wait()
                srv.shutdown()
                srv.server_close()
        self.assertIsInstance(got, dict, got)
        self.assertIn("1", got, json.dumps(got, ensure_ascii=False)[:800])
        self.assertEqual(json.loads(got["1"]), {"sessions": []}, got)                  # the stand-in has no digest session
        self.assertEqual(got["2"], "err:not a session of the mail digest")         # not the digest's kind
        self.assertEqual(got["3"], "err:not a session of the mail digest")         # not a digest session
        self.assertEqual(got["4"], "err:unknown request")
        self.assertIn("id", json.loads(got["5"]))                                  # started ...
        made = [b for m, p, b in srv.state["log"] if m == "POST" and p == "/sessions"]
        self.assertEqual(made, [{"preset": "mail-tui", "label": "digest: 見積もり", "cwd": "digest", "group": "digest",
                                 "cols": 100, "rows": 40, "initial_message": "項目です", "chat": True}])  # ... with only what the page allows, 会話だけ
        self.assertIs(from_page, False)                                            # only the frame is answered
        self.assertEqual(json.loads(got["7"]), {"prefs": {"aiza-speak-rate": "1.5", "aiza-lang": "ja"}})   # not the output device, nothing else
        self.assertEqual(json.loads(got["8"]), {"ok": True})
        self.assertEqual((got["9"], got["10"], got["11"]), ("err:bad setting", "err:bad setting", "err:bad tts"))
        self.assertEqual(stored, ["Google US English", None, "dev1"])


if __name__ == "__main__":
    unittest.main()
