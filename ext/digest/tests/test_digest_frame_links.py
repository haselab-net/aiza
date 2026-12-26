"""Links from inside the 新着 tab's frame to /agents/ (ext/digest/static/digest.js):
the frame's clicks on them are caught and done in the page. The setup page's
「もう一度ログイン」 (/agents/?digest-claude, target _top) used to be caught
and only hide the frame, so the Email box's Claude login never started
(2026-11-29, the user).

    python3 -m unittest discover -s ext/digest/tests -v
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

from page_harness import serve, sessions  # noqa: E402
from page_run import STEPS as PROBE_STEPS, run_page, steps_js  # noqa: E402
from test_page_failures import PROBE  # noqa: E402
from test_page_flow import CHROME, flow_probe, seen  # noqa: E402

INBOX = "list overlay:ext:digest"
# A link as the setup page (digest-setup.js) has it, clicked in the frame.
CLICK_IN_FRAME = ("const d = document.querySelector('#email-overlay iframe').contentDocument;"
                  " const a = d.createElement('a'); a.href = '/agents/?digest-claude'; a.target = '_top';"
                  " a.textContent = 'login'; d.body.appendChild(a); a.click();")
STEPS = [("click", "#tabs a[data-tab=inbox]", INBOX),
         ("eval", CLICK_IN_FRAME, "chat")]


def run(steps):
    srv = serve(flow_probe(steps), ext=["digest"],
                gets={"/tasks/digest": {"digest": None, "mailbox": False, "box": True, "watches": {}}})
    try:
        with tempfile.TemporaryDirectory() as prof:
            r = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={prof}",
                                f"--virtual-time-budget={5000 + 1200 * len(steps)}", "--window-size=420,800",
                                "--dump-dom", f"http://127.0.0.1:{srv.server_address[1]}/agents/"],
                               capture_output=True, text=True, timeout=90)
    finally:
        srv.shutdown()
        srv.server_close()
    m = re.search(r'<pre id="probe-out">(.*?)</pre>', r.stdout, re.S)
    got = json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")) \
        if m else {"unfinished": True}
    return got, srv.state["log"]


@unittest.skipUnless(CHROME, "headless Chrome is needed")
class DigestFrameLinksTest(unittest.TestCase):
    def test_the_setup_pages_login_link_starts_the_email_boxs_login(self):
        got, log = run(STEPS)
        self.assertNotIn("unfinished", got)
        self.assertEqual(seen(got, STEPS), [want for _, _, want in STEPS])
        self.assertEqual(got["errors"], [])
        self.assertEqual([b for m, p, b in log if m == "POST" and p == "/claude-auth/login"], [{"scope": "mail"}])

    def test_the_tickets_pages_stay_in_the_frame(self):
        # The passkey window / the setup at /agents/inbox-ticket (the inbox origin sends the frame there):
        # shown in the tab, not taken for a way out to /agents (which looped, 2026-12-02).
        steps = [("click", "#tabs a[data-tab=inbox]", INBOX),
                 ("eval", "document.querySelector('#email-overlay iframe').src = '/agents/inbox-ticket?next=/email/'", INBOX),
                 ("eval", "window.__ticketAt = document.querySelector('#email-overlay iframe').contentWindow.location.pathname", INBOX)]
        got, log = run(steps)
        self.assertNotIn("unfinished", got)
        self.assertEqual(seen(got, steps), [want for _, _, want in steps])
        self.assertEqual(got["errors"], [])


@unittest.skipUnless(CHROME, "headless Chrome is needed")
class DigestArchiveTest(unittest.TestCase):
    def test_the_digest_archive_folds_inside_the_main_archive(self):
        current = sessions({"rev": 0})
        archived = next(s for s in current if s.get("archived"))
        archived["group"] = "digest"
        other = dict(archived, id="bbbbbbbbbb09", label="other", owner="v")
        settings = {
            "ext": ["digest"],
            "folders": {"folders": [{"id": "digest", "name": "📨 Digest"}]},
            "gets": {
                "/sessions": {"sessions": current},
                "/shared-with-me": {"sessions": [other]},
                "/tasks/digest": {"digest": None, "mailbox": False, "box": True, "watches": {}},
            },
        }
        toggle = "'#archived-list .ext-archive-toggle-btn'"
        row = f"'#archived-list [data-session-id={archived['id']}]'"
        other_row = f"'#archived-list [data-session-id={other['id']}]'"
        dom = """
          const find = (sel) => document.querySelector(sel);
          const visible = (sel) => !!find(sel)?.getClientRects().length;
          const click = (sel) => find(sel).click();
          const archive = "#archive-toggle-btn";
        """
        steps = [
            ("", 0, "document.querySelector('#shared-toggle-btn').getClientRects().length > 0"
                     " && window.aizaExt.folder('digest')"),
            (f"out.initial = [visible({toggle}), find(archive).querySelector('.fold-n').textContent]; click('#shared-toggle-btn')", 0),
            ("out.sharedBefore = find('#shared-list').getBoundingClientRect().bottom <= find(archive).getBoundingClientRect().top;"
             " click(archive)", 0),
            (f"out.digest = [visible({toggle}), find({toggle})?.querySelector('.fold-name').textContent, visible({row})];"
             f" click({toggle})", 0),
            (f"out.open = [visible({row}), visible({other_row})]; click(archive)", 0),
            (f"out.hidden = [visible({toggle}), visible({row})]; click(archive)", 0),
            (f"out.reopened = visible({row}); click({toggle}); out.closed = !visible({row})", 0),
        ]
        probe = PROBE.replace(PROBE_STEPS, dom + "const steps = " + steps_js(steps) + ";")
        out = run_page(probe, settings, budget=12000)
        self.assertNotIn("unfinished", out)
        self.assertNotIn("thrown", out)
        self.assertEqual(out["errors"], [])
        self.assertEqual(out["initial"], [False, "(1)"])
        self.assertTrue(out["sharedBefore"])
        self.assertEqual(out["digest"], [True, "新着まとめのアーカイブ", False])
        self.assertEqual(out["open"], [True, False])
        self.assertEqual(out["hidden"], [False, False])
        self.assertTrue(out["reopened"] and out["closed"])


if __name__ == "__main__":
    unittest.main()
