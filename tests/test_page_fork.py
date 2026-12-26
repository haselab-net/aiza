"""⎇ 分岐 in the chat's ⋯ (the deployment notes, 2026-12-02), in headless Chrome against
the stand-in backend: shown for one's own Claude only (not a shell, not an
extension's group's session); pressed, it asks the name (「<元> 分岐」, with
what the first turn costs), forks with it and opens the fork. The chat's
「⎇ ここで分岐」 line comes after the bubble of its point, with a link to each
other way and 「消えた分岐」 for one that is gone.

    python3 -m unittest tests.test_page_fork -v
"""
import unittest

import test_page_share as S
from page_harness import sessions
from page_run import posted
from test_page_flow import CHROME

S0, S1, S2 = "aaaaaaaaaa00", "aaaaaaaaaa01", "aaaaaaaaaa02"
SESS = sessions({"rev": 0})
SESS[0] = dict(SESS[0], claude_session_id="9548bfee-988a-44c8-813e-99bf3a36b0d0")
SESS[1] = dict(SESS[1], claude_session_id="0f0f0f0f-0000-4000-8000-000000000000", group="feed")
SESS[2] = dict(SESS[2], claude_session_id="0e0e0e0e-0000-4000-8000-000000000000", preset="shell")
SESS.append(dict(SESS[0], id="aaaaaaaaaa0e", label="m", preset="mail-tui", created_ts=SESS[0]["created_ts"] - 5))   # an Email box's own Claude
MARKS = {"marks": [{"seq": 1, "links": [{"id": S2, "label": "s2", "archived": True}, {"gone": True}]}]}
SETTINGS = {"gets": {"/sessions": {"sessions": SESS}, f"/sessions/{S0}/forks": MARKS}}
ASK = "const P = (q) => document.querySelector('.aiza-pop-ask ' + q); "
FORK = "⎇ 分岐"
# The ⋯ pane opened / closed whatever it was (moving between sessions may keep it as it was)
OPEN_PANE = ("const sp = document.getElementById('share-pane');"
             " if (!sp.classList.contains('visible')) document.getElementById('share-btn').click()", 500)
SHUT = "const sq = document.getElementById('share-pane'); if (sq.classList.contains('visible')) document.getElementById('share-btn').click()"


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageForkTest(unittest.TestCase):
    def test_move_devbox_chat_to_email(self):
        from page_harness import CAPS, MAILED
        source = dict(SESS[0], preset="claude-chat", chat=True)
        dest = dict(MAILED, tmux_location="host", chat=True)
        settings = {"gets": {"/sessions": {"sessions": [source, dest]},
                             "/capabilities": dict(CAPS, mailbox={"label": "Email", "codex": False, "chat": True})},
                    "faults": {f"POST /sessions/{S0}/to-mailbox": [{"status": 200, "body": dest}]}}
        out = S.run_case(settings, [
            (f"location.hash = '#{S0}'", 2500), OPEN_PANE,
            ("document.getElementById('move-mail-btn').click()", 1500),
            OPEN_PANE, ("out.hash=location.hash;out.reverse=!!document.getElementById('move-mail-btn')", 100),
        ])
        self.assertEqual(out["errors"], [])
        self.assertEqual(len(posted(out, f"POST /sessions/{S0}/to-mailbox")), 1)
        self.assertEqual(out["hash"], "#" + dest["id"])
        self.assertFalse(out["reverse"])

    def test_move_devbox_codex_chat_to_email_when_codex_is_ready(self):
        from page_harness import CAPS, MAILED
        source = dict(SESS[0], preset="codex-chat", chat=True)
        dest = dict(MAILED, tmux_location="host")
        settings = {"gets": {"/sessions": {"sessions": [source, dest]},
                             "/capabilities": dict(CAPS, mailbox={"label": "Email", "codex": True, "chat": True})},
                    "faults": {f"POST /sessions/{S0}/to-mailbox": [{"status": 200, "body": dest}]}}
        out = S.run_case(settings, [
            (f"location.hash = '#{S0}'", 2500), OPEN_PANE,
            ("document.getElementById('move-mail-btn').click()", 1500),
        ])
        self.assertEqual(out["errors"], [])
        self.assertEqual(len(posted(out, f"POST /sessions/{S0}/to-mailbox")), 1)

    def test_codex_chat_move_button_hidden_without_box_codex(self):
        from page_harness import CAPS
        source = dict(SESS[0], preset="codex-chat", chat=True)
        settings = {"gets": {"/sessions": {"sessions": [source]},
                             "/capabilities": dict(CAPS, mailbox={"label": "Email", "codex": False, "chat": True})}}
        out = S.run_case(settings, [
            (f"location.hash = '#{S0}'", 2500), OPEN_PANE,
            ("out.move = !!document.getElementById('move-mail-btn')", 100),
        ])
        self.assertEqual(out["errors"], [])
        self.assertFalse(out["move"])

    def test_fork_from_the_chat(self):
        out = S.run_case(SETTINGS, [
            ("location.hash = '#aaaaaaaaaa0e'", 3000), OPEN_PANE,     # first: a host one opened from the list
            ("out.mail = paneButtons(); " + SHUT, 300),
            ("history.back()", 1200),                               # to the list first (a host chat's hash change)
            (f"location.hash = '#{S1}'", 1500), OPEN_PANE,
            ("out.feed = paneButtons(); " + SHUT, 300),
            (f"location.hash = '#{S2}'", 1500), OPEN_PANE,
            ("out.shell = paneButtons(); " + SHUT, 300),
            (f"location.hash = '#{S0}'", 1500),
            ("const m = document.querySelector('#messages .fork-mark');"
             " out.mark = m && m.textContent; out.after = m && m.previousElementSibling.dataset.seq;"
             " out.links = m ? [...m.querySelectorAll('a')].map((a) => a.getAttribute('href')) : null", 100),
            OPEN_PANE,
            ("window.__popManual = true; out.own = paneButtons(); " + SHUT, 300),
            # 2026-12-18: the fork is in a message's ⋯ menu (not in ≡)
            ("const b = [...document.querySelectorAll('#messages .bubble.user .bubble-more')].pop(); b.click()", 400),
            ("out.items = [...document.querySelectorAll('.bubble-menu:not([hidden]) button')].map((x) => x.textContent);"
             " document.querySelector('.bubble-menu:not([hidden]) button').click()", 600),
            (ASK + "out.text = P('.pop-text').textContent; const i = P('input'); out.name = i.value;"
             " i.value = '別の道'; P('.pop-ok').click()", 1500),
            ("out.hash = location.hash", 100),
        ])
        self.assertEqual(out["errors"], [])
        self.assertNotIn("missing", out)
        for k in ("own", "mail", "feed", "shell"):
            self.assertNotIn(FORK, out[k])                    # ≡ has no fork any more
        self.assertEqual(out["items"][0], "ここからチャットを分岐")
        self.assertIn("会話全体を読み直す", out["text"])
        self.assertEqual(out["name"], "s0 分岐")
        self.assertEqual(posted(out, f"POST /sessions/{S0}/fork"), [{"at": 1, "label": "別の道"}])   # from the message (the deployment notes)
        self.assertEqual(out["hash"], "#aaaaaaaaaa07")       # the fork, opened
        self.assertEqual(out["after"], "1")
        self.assertIn("⎇ ここで分岐", out["mark"])
        self.assertIn("🗄 s2", out["mark"])
        self.assertIn("消えた分岐", out["mark"])
        self.assertEqual(out["links"], [f"#{S2}"])


if __name__ == "__main__":
    unittest.main()
