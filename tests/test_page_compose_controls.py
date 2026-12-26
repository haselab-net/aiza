"""Composer button width, tone and stop accessibility in Chrome at phone/desktop widths."""
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from page_harness import serve, sessions


CHROME = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
NODE = shutil.which("node")
DRIVER = Path(__file__).with_name("cdp_drive.mjs")
CLAUDE = "aaaaaaaaaa02"
CODEX = "aaaaaaaaaa10"
WORDS = {
    "ja": ("送信", "応答を止める(割り込み)"),
    "en": ("Send", "Stop response (interrupt)"),
    "zh-CN": ("发送", "停止回复（中断）"),
}


def session_list():
    rows = sessions({"rev": 0})
    claude = next(s for s in rows if s["id"] == CLAUDE)
    claude.update(preset="claude-chat", tmux_location="container", alive=True)
    codex = dict(claude, id=CODEX, label="Codex chat", preset="codex-chat")
    return [s for s in rows if s["id"] != CLAUDE] + [claude, codex]


MEASURE = r"""(() => {
  const rect = id => { const r=document.getElementById(id).getBoundingClientRect(); return +r.width.toFixed(2); };
  const attach=document.getElementById('attach-chat-btn');
  const prior=attach.getAttribute('style');
  // Recreate the base 86a302d composer button cascade for a same-Chrome baseline.
  attach.style.cssText='flex:none;width:auto;min-width:0;background:var(--accent);border:none;font-size:1.2rem;padding:0 0.9rem;cursor:pointer;color:white;border-radius:10px;font-weight:600';
  const before={attach:rect('attach-chat-btn'), input:rect('text'), color:getComputedStyle(attach).backgroundColor};
  if(prior===null) attach.removeAttribute('style'); else attach.setAttribute('style',prior);
  const stop=document.getElementById('run-btn');
  const after={attach:rect('attach-chat-btn'), input:rect('text'), color:getComputedStyle(attach).backgroundColor,
    border:getComputedStyle(attach).borderColor, stopVisible:!stop.classList.contains('hidden'),
    stopText:stop.textContent.trim(), stopTitle:stop.title, stopLabel:stop.getAttribute('aria-label'),
    primary:getComputedStyle(document.getElementById('run-btn')).backgroundColor,
    width:innerWidth};
  return {before,after,delta:+(after.input-before.input).toFixed(2)};
})()"""


@unittest.skipUnless(CHROME and NODE, "headless Chrome and node are needed")
class ComposerControlsPageTest(unittest.TestCase):
    def drive(self, width, lang):
        faults = {"GET /sessions": [{"every": True, "body": {"sessions": session_list()}}]}
        server = serve("", faults=faults)
        profile = tempfile.mkdtemp(prefix="aiza-chrome-composer-")
        chrome = None
        try:
            chrome = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu",
                                      f"--user-data-dir={profile}", "--remote-debugging-port=0", "about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            port_file = Path(profile) / "DevToolsActivePort"
            deadline = time.monotonic() + 30
            while not port_file.is_file() or not port_file.read_text().strip():
                if chrome.poll() is not None or time.monotonic() >= deadline:
                    self.fail("Chrome did not publish its DevTools port")
                time.sleep(0.05)
            port = port_file.read_text().split()[0]
            url = f"http://127.0.0.1:{server.server_address[1]}/agents/"
            actions = [
                {"emulate": {"width": width, "height": 900, "mobile": width == 390, "touch": width == 390}},
                {"nav": True}, {"wait": 800},
                {"eval": f"localStorage.setItem('aiza-lang',{json.dumps(lang)})", "keep": False},
                {"nav": True}, {"wait": 1200},
                {"eval": """(() => {
                  window.streams = [];
                  window.EventSource = class { constructor(){ streams.push(this); } close(){} };
                  const fetchReal = window.fetch;
                  window.sent = [];
                  window.fetch = (url, opts) => {
                    if (String(url).includes('/events/page')) return Promise.resolve(new Response('{"events":[],"has_more":false}'));
                    if (opts?.method === 'POST' && /(messages|interrupt|keys)$/.test(url)) {
                      sent.push([url.split('/').pop(), JSON.parse(opts.body || '{}')]);
                      return Promise.resolve(new Response('{}', {headers:{'Content-Type':'application/json'}}));
                    }
                    return fetchReal(url, opts);
                  };
                })()""", "keep": False},
            ]
            for sid, preset in [(CLAUDE, "claude-chat"), (CODEX, "codex-chat"),
                                (CLAUDE, "claude-tui"), (CODEX, "codex-tui")]:
                actions += [
                    {"eval": f"window.aizaExt.app.openSession({{...window.aizaExt.app.findSession('{sid}'),preset:'{preset}',task:null}})", "keep": False},
                    {"wait": 500}, {"eval": MEASURE},
                    {"eval": """(async () => {
                      const b=document.getElementById('run-btn'), box=document.getElementById('text');
                      const type=v=>{box.value=v;box.dispatchEvent(new Event('input',{bubbles:true}));};
                      const state=v=>streams.at(-1).onmessage({data:JSON.stringify({type:'response_state',responding:v})});
                      const snapshot=()=>[b.textContent,b.title,b.getAttribute('aria-label')];
                      const out={pane:!!document.getElementById('send-btn').offsetWidth};
                      sent.length=0;
                      const iconBox=()=>{
                        const icon=b.querySelector("svg"), r=icon.getBoundingClientRect(), a=b.getBoundingClientRect();
                        return [r.width,r.height,r.left+r.width/2-a.left-a.width/2,
                                r.top+r.height/2-a.top-a.height/2,icon.querySelector('circle')!==null];
                      };
                      if (!out.pane) {
                        type('\\n'); b.click();
                        box.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
                        await new Promise(r=>setTimeout(r,40));
                        out.blank=snapshot();
                      }
                      state(true); out.stop=snapshot(); out.square=iconBox();
                      type('queue'); out.send=snapshot(); out.arrow=iconBox();
                      box.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',isComposing:true,bubbles:true}));
                      out.ime=box.value;
                      b.click(); await new Promise(r=>setTimeout(r,40));
                      out.empty=snapshot();
                      b.click(); await new Promise(r=>setTimeout(r,40));
                      state(false); out.idle=snapshot();
                      type('enter'); box.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
                      await new Promise(r=>setTimeout(r,40));
                      if (out.pane) { type('literal'); document.getElementById('send-btn').click(); }
                      await new Promise(r=>setTimeout(r,40));
                      out.sent=sent; out.radius=getComputedStyle(b).borderRadius;
                      return out;
                    })()"""},
                ]
            run = subprocess.run([NODE, str(DRIVER), port, url], input=json.dumps(actions),
                                 capture_output=True, text=True, check=True, timeout=35)
            result = json.loads(run.stdout)
            self.assertTrue(result["ok"], result)
            return result["out"]
        finally:
            server.shutdown()
            server.server_close()
            if chrome is not None and chrome.poll() is None:
                chrome.terminate()
                try:
                    chrome.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    chrome.kill()
                    chrome.wait(timeout=5)
            shutil.rmtree(profile, ignore_errors=True)

    def test_claude_and_codex_controls_are_compact_quiet_and_labeled(self):
        for width in (390, 1280):
            for lang, label in WORDS.items():
                with self.subTest(width=width, lang=lang):
                    results = self.drive(width, lang)
                    self.assertEqual(len(results), 8)
                    for i in range(4):
                        view, actions = results[2*i:2*i+2]
                        pane = i >= 2
                        self.assertEqual(actions["pane"], pane)
                        if not pane:
                            self.assertEqual(actions["blank"], ["↑", label[0], label[0]])
                        self.assertEqual(view["after"]["width"], width)
                        self.assertTrue(view["after"]["stopVisible"], view)
                        self.assertEqual(view["after"]["stopText"], "↑")
                        self.assertEqual(actions["radius"], "50%")
                        # the marks large in the circle's middle (12/16 the user): ↑ 24px, 止める Lucide's square filled, 16px
                        self.assertEqual(actions["arrow"], [24, 24, 0, 0, False])
                        self.assertEqual(actions["square"], [16, 16, 0, 0, False])
                        for k in ("send", "idle"):
                            self.assertEqual(actions[k], ["↑", label[0], label[0]])
                        for k in ("stop", "empty"):
                            self.assertEqual(actions[k], ["■", label[1], label[1]])
                        self.assertEqual(actions["ime"], "queue")
                        calls = actions["sent"]
                        self.assertEqual([c[0] for c in calls], ["messages", "keys" if pane else "interrupt",
                                                               "messages"] + (["messages"] if pane else []), actions)
                        self.assertEqual(calls[0][1]["text"], "queue")
                        self.assertTrue(calls[0][1]["submit"])
                        self.assertEqual(calls[2][1]["text"], "enter")
                        if pane:
                            self.assertEqual(calls[1][1]["key"], "Escape")
                            self.assertFalse(calls[3][1]["submit"])
                            continue
                        self.assertEqual(view["after"]["color"], "oklch(0.269 0 0)")   # bg-secondary: shadcn neutral (#262626; tw.css, M10c 区画7)
                        self.assertEqual(view["after"]["border"], "oklch(1 0 0 / 0.1)")   # border-border (tw.css, M10c 区画7)
                        self.assertEqual(view["after"]["primary"], "oklch(0.922 0 0)")   # .btn default: bg-primary (B2, 12/16 the user)
                        self.assertLess(view["after"]["attach"], view["before"]["attach"], view)
                        self.assertGreater(view["delta"], 5, view)


if __name__ == "__main__":
    unittest.main()
