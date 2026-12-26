"""A co-worker's send to a stopped chat, through the actual page in Chrome: resumed by the owner's backend
(…/resume, for_send), then sent there (2026-12-25).

    python3 -m unittest test_page_shared_send -v
"""
import json
import unittest

import test_page_chat as C
import test_page_failures as F
from test_page_flow import CHROME


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class SharedStoppedSendTest(unittest.TestCase):
    def test_a_co_workers_send_resumes_on_the_owners_side_then_sends(self):
        self.sends(preset="claude-tui", tmux_location="container")
        self.sends(preset="mail-tui", tmux_location="host", chat=True, send_only=True)     # an Email 会話だけ one

    def sends(self, **kind):
        path = f"/shared/tester/sessions/{C.S0}"
        meta = dict(id=C.S0, owner="tester", label="fixture", alive=False, stopped=True, share_mode="write",
                    claude_session_id="cccccccc-0000-0000-0000-000000000000", **kind)
        page = {"events": [C.ev(2, "agent_output", text="hi")], "has_more": False}
        out = F.PageFailureTest.run_case({
            "GET /shared/tester" + C.FIRST[4:]: [{"every": True, "body": page}],
            "POST " + path + "/resume": [{"every": True, "body": dict(meta, alive=True)}],
            "POST " + path + "/messages": [{"every": True, "body": {"ok": True}}],
        }, [("window.aizaExt.app.openSession(" + json.dumps(meta) + ")", 1000),
            ("const t=document.getElementById('text'); t.value='go on'; t.dispatchEvent(new Event('input'));"
             "document.getElementById('send-btn').click()", 1500)])
        posts = [(url, body) for method, url, body in out["log"]
                 if method == "POST" and url.endswith(("/messages", "/resume", "/sessions"))]
        self.assertEqual([url for url, _ in posts], [path + "/resume", path + "/messages"], out)
        self.assertTrue(posts[0][1]["for_send"])
        self.assertEqual((posts[1][1]["text"], posts[1][1]["wait_ready"]), ("go on", True))

    def test_the_checked_button_waits_for_the_resumed_chats_input(self):
        path = f"/shared/tester/sessions/{C.S0}"
        meta = dict(id=C.S0, owner="tester", preset="claude-tui", tmux_location="container", label="fixture",
                    alive=False, share_mode="write", claude_session_id="cccccccc-0000-0000-0000-000000000000")
        page = {"events": [C.ev(2, "agent_output", text="止まりました。\n\n状態: 要手伝い — ログインしてほしい")],
                "has_more": False}
        out = F.PageFailureTest.run_case({
            "GET /shared/tester" + C.FIRST[4:]: [{"every": True, "body": page}],
            "POST " + path + "/resume": [{"every": True, "body": dict(meta, alive=True)}],      # the same id
            "POST " + path + "/messages": [{"every": True, "body": {"ok": True}}],
        }, [("window.aizaExt.app.openSession(" + json.dumps(meta) + ")", 1000),
            ("document.querySelector('.status-card-ok').click()", 1500)])
        sent = [body for method, url, body in out["log"] if method == "POST" and url == path + "/messages"]
        self.assertEqual([(b["text"], b.get("wait_ready")) for b in sent], [("確認しました", True)], out)

    def test_a_fork_says_what_goes_and_sends_what_was_picked(self):
        """⎇ of a chat shared with one: co-worked, how to start is asked and the whole is what is on; shared
        read-only, it is not asked."""
        path = f"/shared/tester/sessions/{C.S0}"
        page = {"events": [C.ev(1, "user_message", text="q"), C.ev(2, "agent_output", text="hi")], "has_more": False}
        for mode, pick, want in (("write", None, {"at": 1, "label": "fixtureの分岐", "whole": True}),
                                 ("write", "text", {"at": 1, "label": "fixtureの分岐"}),
                                 ("read", None, {"at": 1, "label": "fixtureの分岐"})):
            with self.subTest(mode=mode, pick=pick):
                meta = dict(id=C.S0, owner="tester", preset="claude-chat", tmux_location="container", label="fixture",
                            alive=False, share_mode=mode, read_only=mode == "read", fork_ok=True)
                out = F.PageFailureTest.run_case({
                    "GET /shared/tester" + C.FIRST[4:]: [{"every": True, "body": page}],
                    "POST " + path + "/fork-shared": [{"every": True, "status": 400, "body": {"error": "x"}}],
                }, [("window.__popManual = true; window.aizaExt.app.openSession(" + json.dumps(meta) + ")", 1200),
                    ("document.querySelector('#messages .bubble.user .bubble-more').click()", 400),
                    ("document.querySelector('.bubble-menu:not([hidden]) button').click()", 600),
                    ("const P = (q) => [...document.querySelectorAll('.aiza-pop-ask ' + q)];"
                     "out.text = P('.pop-text').map((x) => x.textContent).join();"
                     "out.on = P('.pop-choice.on').map((x) => x.dataset.value); out.all = P('.pop-choice').length;"
                     + (f"P('.pop-choice[data-value={pick}]')[0].click();" if pick else "")
                     + "P('.pop-ok')[0].click()", 800)])
                self.assertEqual([b for m, u, b in out["log"] if m == "POST" and u == path + "/fork-shared"], [want], out)
                self.assertEqual((out["on"], out["all"]), ((["whole"], 2) if mode == "write" else ([], 0)))
                self.assertIn("管理者が読める", out["text"])
                self.assertEqual("AI への指示やメモ" in out["text"], mode == "write")


if __name__ == "__main__":
    unittest.main()
