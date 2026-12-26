"""A talkto to a session whose pane has a card open waits for the card to
close (the deployment notes, 2026-11-29): overnight four talktos to root-shell
were typed into its open AskUserQuestion card and lost (the keys went to the
card's menu). Why these tests: (1) with a card open nothing is typed, the
sender is told it goes in after the card, and it is kept on the host; (2)
when the card closes the kept ones go in, in order, with who sent them;
(3) while another card is still open they stay; (4) a restart keeps them;
(5) an outward action's card (the deployment notes), which holds no menu in the
pane and stays after Claude's turn, holds nothing (2026-11-30: three
talktos waited behind an outgoing mail's card); (6) one held past
TALKTO_HELD_TELL: the sender is told once that it has not gone in, and why.

    python3 -m unittest discover -s tests -v
"""
import json
import tempfile
import unittest
from pathlib import Path

from test_shared_search import B

A, T = "dddd00000000aa01", "dddd00000000aa02"


def to(name, text):
    t = B.TalktoText(text)
    t.to = name
    return t


NOTE = "\n" + B.CONTACT_NOTE     # no branch with it: only word passed on (決まり 4)


class TalktoHeldTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        names = ("LINKS_PATH", "STATE_DIR", "session_dir", "send_message", "append_event", "load_meta",
                 "_send_when_ready", "_talkto_release_later", "_ask_store_load", "handoff_record")
        self.saved = {n: getattr(B, n) for n in names}
        self.saved_open = dict(B._ask_open)
        B.STATE_DIR = self.root
        B.LINKS_PATH = self.root / "links.json"
        B.session_dir = lambda sid, *a, **kw: self.root / sid
        B.load_meta = lambda sid: (json.loads((self.root / sid / "meta.json").read_text())
                                   if (self.root / sid / "meta.json").is_file() else None)
        self.sent, self.ready_sent, self.events = [], [], []
        B.send_message = lambda sid, text, submit=True, from_user=None, **kw: self.sent.append((sid, text))
        B.append_event = lambda sid, ev: self.events.append((sid, ev)) or {"seq": 1}
        B._send_when_ready = lambda sid, body, who, origin=None, text=None: self.ready_sent.append((sid, body, who, origin)) or True
        B._talkto_release_later = lambda sid: B._talkto_release(sid)   # at once, in this thread
        B._ask_store_load = lambda sid: {}
        B.handoff_record = lambda *a, **kw: None
        for sid, label in ((A, "aiza"), (T, "root-shell")):
            (self.root / sid).mkdir()
            (self.root / sid / "meta.json").write_text(json.dumps(
                {"id": sid, "label": label, "tmux_location": "container", "preset": "claude-tui"}))
            (self.root / sid / "events.jsonl").write_text("")
        B.create_link(A, T)
        self.sleep = B.time.sleep
        B.time.sleep = lambda s: None

    def tearDown(self):
        B.time.sleep = self.sleep
        for n, v in self.saved.items():
            setattr(B, n, v)
        B._ask_open.clear()
        B._ask_open.update(self.saved_open)
        self.tmp.cleanup()

    def test_automatic_notice_waits_and_is_delivered_once(self):
        from unittest.mock import patch
        with patch.object(B, "_wait_input_ready", return_value=True):
            self.card("ask-1")
            B.send_initial_message(T, "notice", automatic_notice=True)
            self.assertEqual(self.sent, [])
            B._talkto_release(T)
            self.assertEqual(self.sent, [])
            B._ask_open.pop(T)
            B._talkto_release(T)
            B._talkto_release(T)
            self.assertEqual(self.sent, [(T, "notice")])

    def test_system_notices_wait_for_answer(self):
        from unittest.mock import patch
        self.card("ask-1")
        with patch.object(B, "send_message_waking") as wake:
            for who in ("🔐 AI座", "🌳 AI座", "🧪 tryflow"):
                self.assertEqual(B.deliver_or_line(T, "notice", who, "test"), "held")
            self.assertFalse(B._send_or_note(T, "link"))
            wake.assert_not_called()
            B._ask_open.pop(T)
            B._talkto_release(T)
            self.assertEqual(wake.call_count, 3)

    def test_late_notification_does_not_answer(self):
        self.events.clear()
        self.card("ask-1")
        with self.assertRaisesRegex(RuntimeError, "質問"):
            self.saved["send_message"](T, "notice", from_user="⏰ AI座")
        self.assertFalse(self.events)

    def card(self, ask_id):
        B._ask_open.setdefault(T, {})[ask_id] = {"type": "ask", "ask_id": ask_id, "kind": "question"}

    def test_kept_while_a_card_is_open_and_typed_after_it_closes(self):
        self.card("ask-1")
        status, msg = B._relay_to_partner(A, to("root-shell", "一つ目"))
        B._relay_to_partner(A, to("root-shell", "二つ目"))
        self.assertEqual(status, "delivered")
        self.assertIn("カードが閉じてから", msg)
        self.assertEqual(self.sent, [])                                  # nothing into the menu
        kept = json.loads((self.root / B.TALKTO_HELD_NAME).read_text())[T]
        self.assertEqual([k["text"] for k in kept], ["一つ目", "二つ目"])
        B.ask_close(T, "ask-1", "phone")
        self.assertEqual([(s, b, w, o) for s, b, w, o in self.ready_sent],
                         [(T, "一つ目" + NOTE, "🔗 連携「aiza」", A), (T, "二つ目" + NOTE, "🔗 連携「aiza」", A)])
        self.assertEqual(B._talkto_held_load(), {})

    def test_stays_while_another_card_is_open(self):
        self.card("ask-1")
        self.card("ask-2")
        B._relay_to_partner(A, to("root-shell", "待つ文"))
        B.ask_close(T, "ask-1", "phone")
        self.assertEqual(self.ready_sent, [])
        self.assertIn(T, B._talkto_held_load())
        B.ask_close(T, "ask-2", "terminal")
        self.assertEqual([b for _, b, _, _ in self.ready_sent], ["待つ文" + NOTE])

    def test_without_a_card_it_goes_straight_in(self):
        status, _ = B._relay_to_partner(A, to("root-shell", "すぐ"))
        self.assertEqual(status, "delivered")
        self.assertEqual([s for s, _ in self.sent], [T])
        self.assertFalse((self.root / B.TALKTO_HELD_NAME).exists())

    def test_a_restart_keeps_them(self):
        self.card("ask-1")
        B._relay_to_partner(A, to("root-shell", "再起動をまたぐ"))
        B._ask_open.clear()                     # the backend restarted; the card closed meanwhile
        for sid in list(B._talkto_held_load()):
            B._talkto_release_later(sid)
        self.assertEqual([b for _, b, _, _ in self.ready_sent], ["再起動をまたぐ" + NOTE])

    def test_an_outward_actions_card_holds_nothing(self):
        B._ask_open.setdefault(T, {})["ask-o"] = {"type": "ask", "ask_id": "ask-o", "kind": "permission", "gate_out": "o1"}
        status, msg = B._relay_to_partner(A, to("root-shell", "メールのカードの間に"))
        self.assertEqual(status, "delivered")
        self.assertNotIn("カードが閉じてから", msg)
        self.assertEqual([s for s, _ in self.sent], [T])
        self.assertFalse((self.root / B.TALKTO_HELD_NAME).exists())

    def test_held_ones_behind_an_outward_card_go_in_after_a_restart(self):
        # Held by the version before (behind the mail's card): the restart lets them in, once.
        B._talkto_hold(T, {"body": "保留1", "from_user": "🔗 aiza", "origin": A, "text": "保留1"})
        B._ask_store_load = lambda sid: {"ask-o": {"card": {"kind": "permission", "gate_out": "o1"}}} if sid == T else {}
        for sid in list(B._talkto_held_load()):
            B._talkto_release_later(sid)
        for sid in list(B._talkto_held_load()):
            B._talkto_release_later(sid)
        self.assertEqual([b for _, b, _, _ in self.ready_sent], ["保留1"])

    def test_the_sender_is_told_once_when_held_long(self):
        self.card("ask-1")
        B._relay_to_partner(A, to("root-shell", "長く待つ"))
        B._talkto_held_tell()
        self.assertEqual(self.sent, [])                                  # not yet
        d = B._talkto_held_load()
        d[T][0]["ts"] -= B.TALKTO_HELD_TELL + 1
        B._talkto_held_save(d)
        B._talkto_held_tell()
        B._talkto_held_tell()
        self.assertEqual(len(self.sent), 1)
        sid, text = self.sent[0]
        self.assertEqual(sid, A)
        self.assertIn("まだ入力に入っていません", text)
        self.assertIn("カード", text)
        self.assertIn(T, B._talkto_held_load())                         # still kept for when the card closes


if __name__ == "__main__":
    unittest.main()
