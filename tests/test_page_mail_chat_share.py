"""The page's side of co-working an Email 会話だけ chat (test_mail_chat_cowork): the warning, then the share sent
again with the yes; "no" shares nothing. In headless Chrome, by itself (test_page_share is a long one).

    python3 -m unittest test_page_mail_chat_share -v
"""
import copy
import unittest

import test_page_share as S
from page_harness import sessions
from page_run import posted
from test_page_flow import CHROME
from test_page_share import OPEN, PANE, S1, S2, SHARE, SHARE_DLG

# An Email 会話だけ chat to co-work (2026-12-25): refused with confirm_required till the owner's yes to the warning
MAILS = sessions({"rev": 0})
for x in MAILS:
    if x["id"] == S2:
        x.update(preset="mail-tui", tmux_location="host", chat=True)


def MAIL_CHAT(answer):
    return ({"gets": {"/sessions": {"sessions": MAILS}},
             "faults": {SHARE: [{"status": 409, "body": {"error": "x", "confirm_required": "mail_chat_cowork"}},
                                {"body": {"shared_with": ["bob"], "shared_read": []}}]}}, [
        OPEN(S2), PANE, SHARE_DLG,
        (f"window.__asked = []; window.confirm = (m) => {{ window.__asked.push(m); return {answer}; }};"
         " out.mode = document.getElementById('share-mode').value;"
         " document.getElementById('share-username').value = 'bob'; document.getElementById('share-mode').value = 'write';"
         " document.getElementById('share-add-btn').click()", 1000),
        ("out.asked = window.__asked; out.rows = shareRows(dlg())", 100),
    ])


SWITCH = f"POST /sessions/{S2}/switch"
SHARED = copy.deepcopy(MAILS)
for x in SHARED:
    if x["id"] == S2:
        x.update(claude_session_id="c", launch="claude", shared_with=["bob"])


def SCREEN(answer):
    return ({"gets": {"/sessions": {"sessions": SHARED}},
             "faults": {SWITCH: [{"status": 409, "body": {"error": "x", "confirm_required": "mail_chat_screen", "names": ["bob", "carol"]}},
                                 {"body": next(x for x in SHARED if x["id"] == S2)}]}}, [
        OPEN(S2), PANE,
        (f"window.__asked = []; window.confirm = (m) => {{ window.__asked.push(m); return {answer}; }};"
         " pane().querySelector('[data-act=switch-kind-btn], #switch-kind-btn').click()", 1000),
        ("out.asked = window.__asked", 100),
    ])


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageMailChatShareTest(unittest.TestCase):
    def test_an_email_chat_is_co_worked_only_after_the_warning(self):
        yes, no = (S.run_case(*MAIL_CHAT(answer)) for answer in ("true", "false"))
        first = {"username": "bob", "mode": "write"}
        self.assertEqual(posted(yes, SHARE), [first, dict(first, confirmed=True)])
        self.assertEqual(posted(no, SHARE), [first])
        self.assertEqual((yes["rows"], no["rows"], no["alerts"]), (["bob · 共同作業"], ["まだ誰とも共有していません"], []))
        for out in (yes, no):
            self.assertEqual([k for k in ("unfinished", "thrown", "missing") if k in out] + out["errors"], [])
            self.assertEqual((len(out["asked"]), out["mode"]), (1, "read"))
            for words in ("bob", "AI が動きます", "メール", "箱のファイル", "許可のカード", "許可のカードが出ない操作", "これまでの会話", "依頼として届いた仕事の説明", "次にあなたが文を送った時"):
                self.assertIn(words, out["asked"][0])

    def test_a_screen_for_a_shared_one_only_after_the_warning(self):
        yes, no = (S.run_case(*SCREEN(answer)) for answer in ("true", "false"))
        self.assertEqual(posted(yes, SWITCH), [{"to": "tui"}, {"to": "tui", "confirmed": ["bob", "carol"]}])
        self.assertEqual(posted(no, SWITCH), [{"to": "tui"}])
        for out in (yes, no):
            self.assertEqual([k for k in ("unfinished", "thrown", "missing") if k in out] + out["errors"] + out["alerts"], [])
            self.assertEqual(len(out["asked"]), 1)
            for words in ("bob、carol", "画面をそのまま見る", "キーで操作", "止める", "ファイルを添付", "画面を外せません"):
                self.assertIn(words, out["asked"][0])

    def test_the_dialog_says_whose_turn_holds_the_box(self):
        held = copy.deepcopy(MAILS)
        for x in held:
            if x["id"] == S1:       # another of the box's: ended, shared with nobody
                x.update(preset="mail-tui", tmux_location="host", guest_turn=True, alive=False, stopped=True, label="<b>止まった物")
        read = ("out.turns = [...dlg().querySelectorAll('.share-turns')].map((e) => [e.textContent, e.querySelectorAll('a').length, e.querySelectorAll('b').length])", 100)
        out, none = (S.run_case({"gets": {"/sessions": {"sessions": rows}}}, [OPEN(S2), PANE, SHARE_DLG, read]) for rows in (held, MAILS))
        self.assertEqual(none["turns"], [])
        [(words, links, bold)] = out["turns"]
        self.assertIn("相手の番のまま", words)
        self.assertTrue(words.endswith("<b>止まった物"), words)
        self.assertEqual((links, bold), (1, 0))


if __name__ == "__main__":
    unittest.main()
