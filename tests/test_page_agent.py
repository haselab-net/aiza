"""The page's flows with the agent (Claude Agent SDK, one turn per message) in place of Claude Code: the same
stand-in list, its Claude sessions as the agent preset (page_harness serve(agent=True)), and the same flows as
test_page_flow -- the list, opening one, sending, the state card, ↻ resume, stop (2026-11-29, the user).

    python3 -m unittest discover -s tests -v
"""
import json
import re
import subprocess
import tempfile
import unittest

from page_harness import serve
from test_page_flow import CHROME, FLOWS, PageFlowTest, flow_probe, seen

# The same flows, where the agent does what it should otherwise: an ended one is not replaced by a new id
# (↻ opens the same session again; a message to it goes to it, a turn needs no process to wait for), and
# only Claude Code's conversations move into the Email box.
AGENT_FLOWS = dict(FLOWS)
AGENT_FLOWS["resume an ended session from its chat"] = ("#aaaaaaaaaa05", [
    ("wait", None, "chat @aaaaaaaaaa05"), ("click", "#chat-dot", "chat @aaaaaaaaaa05"), ("back", None, "list")])
AGENT_FLOWS["send to a stopped session: resumed first, then sent"] = ("#aaaaaaaaaa05", [
    ("wait", None, "chat @aaaaaaaaaa05"),
    ("eval", "document.getElementById('text').value = 'x'; document.getElementById('run-btn').click()", "chat @aaaaaaaaaa05"),
    ("back", None, "list")])
del AGENT_FLOWS["share pane: move to the Email box"]


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class AgentPageFlowTest(PageFlowTest):
    def run_flow(self, start, steps, static=None):
        probe = flow_probe(steps)
        srv = serve(probe, agent=True)
        try:
            with tempfile.TemporaryDirectory() as prof:
                path = start if start.startswith("/") else f"/agents/{start}"
                url = f"http://127.0.0.1:{srv.server_address[1]}{path}"
                r = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu",
                                    f"--user-data-dir={prof}", f"--virtual-time-budget={4000 + 1200 * len(steps)}",
                                    "--window-size=420,800", "--dump-dom", url],
                                   capture_output=True, text=True, timeout=90)
        finally:
            srv.shutdown()
            srv.server_close()
        m = re.search(r'<pre id="probe-out">(.*?)</pre>', r.stdout, re.S)
        self.assertIsNotNone(m, "the probe did not finish")
        return json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">"))

    def test_flows(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = dict(zip(AGENT_FLOWS, pool.map(lambda kv: self.try_flow(*kv[1]), AGENT_FLOWS.items())))
        for name, (start, steps) in AGENT_FLOWS.items():
            with self.subTest(name):
                got = results[name]
                if isinstance(got, Exception):
                    raise got
                self.assertEqual(seen(got, steps), [want for _, _, want in steps], name)
                self.assertEqual(got["errors"], [], name)
                self.assertNotIn("missing", got, name)

    def test_what_the_agent_sends(self):
        """↻ on an ended agent asks to resume that same session; a message to an ended one goes to it."""
        logs = {}
        for name in ("resume an ended session from its chat", "send to a stopped session: resumed first, then sent"):
            start, steps = AGENT_FLOWS[name]
            srv = serve(flow_probe(steps), agent=True)
            try:
                with tempfile.TemporaryDirectory() as prof:
                    subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={prof}",
                                    f"--virtual-time-budget={4000 + 1200 * len(steps)}", "--window-size=420,800", "--dump-dom",
                                    f"http://127.0.0.1:{srv.server_address[1]}/agents/{start}"], capture_output=True, text=True, timeout=90)
            finally:
                srv.shutdown()
                srv.server_close()
            logs[name] = [(p, b) for m, p, b in srv.state["log"] if m == "POST" and "/unlock/" not in p
                          and not p.endswith("/watching") and p not in ("/ask/warm", "/chat/warm")]   # (the list keeps a 💬 聞く and a chat warm)
        [(p, b)] = logs["resume an ended session from its chat"]
        self.assertEqual((p, b["preset"], b["resume"], b["replace_session"]), ("/sessions", "agent", "c0ffee", "aaaaaaaaaa05"))
        [(p, b)] = logs["send to a stopped session: resumed first, then sent"]
        self.assertRegex(b.pop("send_id", ""), r"^[A-Za-z0-9_-]{8,64}$")     # 送る印 (the deployment's changelog)
        self.assertEqual((p, b), ("/sessions/aaaaaaaaaa05/messages", {"text": "x", "submit": True, "typed": True}))



import test_page_chat as C  # noqa: E402
import test_page_failures as F  # noqa: E402


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class AgentPageChatTest(C.PageChatTest):
    """The chat's tests -- the state card and its answers, questions, the action cards, messages, attachments --
    on an agent session. Its screen and its subagents are Claude Code's own (a pane the agent has not)."""
    @classmethod
    def setUpClass(cls):
        from concurrent.futures import ThreadPoolExecutor
        cases = {k: v for k, v in C.CASES.items() if not k.startswith(("screen", "agents"))}
        with ThreadPoolExecutor(max_workers=4) as pool:
            cls.results = dict(zip(cases, pool.map(lambda v: F.PageFailureTest.run_case(*v, agent=True), cases.values())))

    def test_the_screen_pane_its_older_lines_and_back_to_live(self):
        self.skipTest("Claude Code's screen: the agent has no pane")

    def test_a_late_screen_does_not_show_in_another_session(self):
        self.skipTest("Claude Code's screen: the agent has no pane")

    def test_the_subagents_list_and_a_log(self):
        self.skipTest("Claude Code's subagents list")

    def test_the_screen_panel_is_drawn_again(self):
        self.skipTest("Claude Code's screen: the agent has no pane")

    def test_a_late_subagents_list_does_not_show_in_another_session(self):
        self.skipTest("Claude Code's subagents list")


if __name__ == "__main__":
    unittest.main()
