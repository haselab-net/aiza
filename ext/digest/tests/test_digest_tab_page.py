"""The tabs with an extension's own tab (the deployment notes, 2026-11-25): 新着
(the digest extension's /inbox) between 仕事 and 設定. The same probe and
steps as tests/test_page_flow.py, with this extension loaded by the stand-in.

    python3 -m unittest discover -s tests -v
"""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

from page_harness import serve  # noqa: E402
from test_page_flow import CHROME, flow_probe, seen  # noqa: E402

# The page is "list" | "chat" | "auth" as in test_page_flow, then
# " overlay:ext:digest" while the 新着 tab's frame is shown.
INBOX = "list overlay:ext:digest"
# What a start may be (window.aizaDigestInbox.startOk, the same check the page's answer uses). The requests themselves,
# through postMessage in real time: test_digest_inbox_bridge.py.
BRIDGE_ASK = r"""
const ok = window.aizaDigestInbox.startOk, base = { preset: 'mail-tui', label: '見積もり', cwd: 'digest', group: 'digest' };
document.body.dataset.start = [ok(base), ok({ ...base, preset: 'agent', cwd: '' }), ok({ ...base, preset: 'claude-tui' }),
  ok({ ...base, label: 'a\nb' }), ok({ ...base, cwd: '../x' }), ok({ ...base, group: 'other' }), ok({ ...base, resume: '; rm' }),
  ok({ ...base, initial_message: 'x'.repeat(9000) })].map(Number).join('');
"""


FLOWS = {
    "新着 between 仕事 and 設定": ("", [
        ("has", "#tabs a[data-tab=work] ~ #ext-slot-tabs a[data-tab=inbox]", "list"),
        ("has", "#ext-slot-tabs ~ a[data-tab=settings]", "list"),
        ("click", "#tabs a[data-tab=inbox]", INBOX),
        ("has", "#email-overlay.as-tab iframe[src='/email/']", INBOX),
        ("none", "#work-views:not([hidden])", INBOX),
        ("click", "#tabs a[data-tab=settings]", "auth"),
        ("none", "#email-overlay:not([hidden])", "auth"),
        ("click", "#tabs a[data-tab=inbox]", INBOX),
        ("click", "#tabs a[data-tab=work]", "list"),
        ("none", "#email-overlay:not([hidden])", "list")]),
    # The top bar's ⋯ on 新着 (2026-12-10, the user): its menu is a child of body, and
    # 新着 hid all of body but the bar and itself; what floats over any page stays (the menu, dialogs, toasts)
    "⋯ opens on 新着": ("", [
        ("click", "#tabs a[data-tab=inbox]", INBOX),
        ("eval", "document.getElementById('top-more-btn').click(); const st = (q) => { const e = document.querySelector(q); return e ? getComputedStyle(e).display : 'none'; };"
                 " document.body.dataset.tm = st('#top-more-menu') === 'none' ? 'off' : 'on'", INBOX),
        ("has", "body[data-tm=on]", INBOX)]),
    "/inbox opened directly": ("/inbox", [("wait", None, INBOX), ("has", "#tabs a.on[data-tab=inbox]", INBOX),
                                          ("none", "#email-overlay .digest-login:not([hidden])", INBOX)]),   # the digest is not on
    # 新着まとめの Claude logged out / run out (2026-12-03): said over the page, with 「ログインし直す」
    "the digest's Claude logged out": ("/inbox", [("wait", None, INBOX), ("wait", None, INBOX),
                                                  ("has", "#email-overlay .digest-login:not([hidden]) button", INBOX)],
                                       {"/claude-auth": {"mail": {"loggedIn": False}}}),
    "the digest's Claude run out": ("/inbox", [("wait", None, INBOX), ("wait", None, INBOX),
                                               ("has", "#email-overlay .digest-login:not([hidden])", INBOX)],
                                    {"/claude-auth": {"mail": {"loggedIn": True, "expired": True}}}),
    "the digest's Claude logged in": ("/inbox", [("wait", None, INBOX), ("wait", None, INBOX),
                                                 ("none", "#email-overlay .digest-login:not([hidden])", INBOX)],
                                      {"/claude-auth": {"mail": {"loggedIn": True, "expired": False}}}),
    "a session over 新着, back to 新着": ("/inbox", [
        ("wait", None, INBOX),
        ("eval", "window.aizaExt.app.openSessionById('aaaaaaaaaa01')", "chat"),
        ("back", None, INBOX)]),
    "a session over 新着, ← back to 新着": ("/inbox", [
        ("wait", None, INBOX),
        ("eval", "window.aizaExt.app.openSessionById('aaaaaaaaaa01')", "chat"),
        ("click", "#back-btn", INBOX)]),
    # The digest's page asks the aiza page (2026-11-29, the user): only
    # these requests, only on sessions of the digest group; the answers land on the frame and are copied
    # to the page's body for the checks below.
    "the digest's page asks only what it may": ("/inbox", [
        ("wait", None, INBOX), ("wait", None, INBOX), ("wait", None, INBOX),
        ("eval", BRIDGE_ASK, INBOX),
        ("has", "body[data-start='11000000']", INBOX)]),
    "the 📨 row of 番ごと is the 新着 tab": ("", [
        ("click", "#work-views a[data-view=search]", "list"),
        ("eval", "window.aizaExt.linkHandler('/email/')('/email/')", INBOX),
        ("has", "#tabs a.on[data-tab=inbox]", INBOX)]),
}


def run(start, steps, login=None):
    probe = flow_probe(steps)
    # The digest's counts for 番ごと's 📨 row (GET /tasks/digest), as the backend answers with none yet;
    # with `login` (the 新着まとめ's Claude), as one whose digest is on.
    gets = {"/tasks/digest": {"digest": None, "mailbox": False, "box": True, "watches": {}}}
    if login:
        gets = {"/tasks/digest": {"digest": {"counts": {}}, "mailbox": True, "box": True, "watches": {}}, **login}
    srv = serve(probe, ext=["digest"], gets=gets)
    try:
        with tempfile.TemporaryDirectory() as prof:
            path = start if start.startswith("/") else f"/agents/{start}"
            r = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={prof}",
                                f"--virtual-time-budget={5000 + 1200 * len(steps)}", "--window-size=420,800",
                                "--dump-dom", f"http://127.0.0.1:{srv.server_address[1]}{path}"],
                               capture_output=True, text=True, timeout=90)
    finally:
        srv.shutdown()
        srv.server_close()
    m = re.search(r'<pre id="probe-out">(.*?)</pre>', r.stdout, re.S)
    if not m:
        return {"unfinished": True}
    return json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">"))


@unittest.skipUnless(CHROME, "headless Chrome is needed")
class DigestTabPageTest(unittest.TestCase):
    def test_inbox_shares_drawer_header_and_keeps_frame(self):
        from test_page_folder_icon_alignment import FolderPageDriver
        for width in (390, 1280):
            with self.subTest(width=width):
                def act(js):
                    return {"eval": js, "keep": False}
                probe = {"eval": """(() => {
                  const rect = s => document.querySelector(s).getBoundingClientRect();
                  const header = rect('#top-header'), frame = rect('#email-overlay iframe');
                  const reachable = s => {
                    const r = rect(s);
                    return document.querySelector(s).contains(document.elementFromPoint(r.x+r.width/2, r.y+r.height/2));
                  };
                  return [reachable('#tabs [data-tab=work]'),reachable('#tabs [data-tab=settings]'),
                          reachable('#tabs [data-tab=inbox].on'),header.height>0 && header.bottom<=frame.top,
                          frame.height>100 && frame.right<=rect('#list-drawer').right+1,
                          reachable(matchMedia('(min-width: 900px)').matches ? '#list-divider' : '#drawer-close'),
                          window.savedFrame.scrollY,window.__aizaPageErrors];
                })()"""}
                steps = [act("document.querySelector('#tabs [data-tab=inbox]').click()"), {"wait": 420},
                         act("window.savedFrame=document.querySelector('#email-overlay iframe').contentWindow; savedFrame.document.body.style.height='3000px'; savedFrame.scrollTo(0,350)"),
                         probe, act("window.aizaExt.app.openSessionById('aaaaaaaaaa01')"), {"wait": 420}]
                if width == 390:
                    steps += [act("document.getElementById('back-btn').click()"), {"wait": 350}]
                steps += [probe, act("document.querySelector('#tabs [data-tab=settings]').click()"), {"wait": 250},
                          {"eval": "window.__aizaTab()"}, act("document.querySelector('#tabs [data-tab=work]').click()"),
                          {"wait": 250}, {"eval": "window.__aizaTab()"}]
                out, _ = FolderPageDriver.drive(self, width, steps, ext=["digest"], gets={"/tasks/digest":{"digest":None}})
                self.assertEqual(out, [[True]*5 + [False,350,[]], [True]*6 + [350,[]], "settings", "work/tree"])

    def test_flows(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = dict(zip(FLOWS, pool.map(lambda kv: run(*kv[1]), FLOWS.items())))
        for name, (start, steps, *_) in FLOWS.items():
            with self.subTest(name):
                got = results[name]
                self.assertNotIn("unfinished", got, name)
                self.assertEqual(seen(got, steps), [want for _, _, want in steps], name)
                self.assertEqual(got["errors"], [], name)
                self.assertNotIn("missing", got, name)


if __name__ == "__main__":
    unittest.main()
