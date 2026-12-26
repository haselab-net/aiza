"""aiza-port, from a chat to the gateway: whose devbox it is comes from the backend's own user, and a port is opened
only when the owner allows it on a card aiza made itself, whichever chat asked (2026-12-24).

    python3 -m unittest discover -s tests -v
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_shared_search import B

SID, MAIL, SSH, GONE = "aaaaaaaaaaa1", "aaaaaaaaaaa2", "aaaaaaaaaaa3", "aaaaaaaaaaa4"


class PortsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sent, self.cards, self.lines, self.told, self.fail = [], [], [], [], None
        self.window, self.asked = True, []
        self.metas = {SID: {"tmux_location": "container", "label": "図\nの\u202e頁"}, MAIL: {"preset": next(iter(B.MAIL_PRESETS)), "tmux_location": "host"},
                      SSH: {"tmux_location": "ssh:win1"}, GONE: {"tmux_location": "container", "archived": True}}
        for k, v in {"GATE_DIR": Path(self.tmp.name) / "gate", "load_meta": lambda s: self.metas.get(s), "_peer_call": self.peer,
                     "append_event": lambda s, ev: (self.cards if ev["type"] == "ask" else self.lines).append(ev) or dict(ev, seq=1, ts=1.0),
                     "_out_tell": lambda s, text: self.told.append(text), "set_task": lambda *a, **k: None,
                     "require_unlock_if_outside_sandbox": self.unlock,
                     "_task_push_later": lambda *a, **k: None, "_ask_store_put": lambda *a, **k: None, "_ask_open": {}}.items():
            p = mock.patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)

    def unlock(self, location, **k):
        self.asked.append(location)
        if not self.window:
            raise B.UnlockRequired("locked", tier="host")

    def peer(self, r, timeout=30):
        self.sent.append(r)
        if self.fail:
            raise LookupError(self.fail)
        if r["do"] == "url":
            return {"ok": True, "url": "https://b/", "ready": True}
        if r.get("dry"):
            return {"ok": True, "port": r["port"], "for": r.get("for"), "hours": r.get("hours", 24)}
        return {"ok": True, "ports": [{"port": 3000, "exp": 0, "for": None, "url": "https://b/"}]}

    def test_opening_waits_for_the_owner(self):
        for sid in (SID, MAIL):
            self.sent.clear(), self.cards.clear(), self.told.clear()
            st, msg = B.ports_from_session(sid, {"do": "open", "port": 3000, "hours": 2, "for": ["x"], "owner": "root", "op": "events", "dry": False})
            ask = {"op": "apps_port", "do": "open", "port": 3000, "hours": 2, "for": ["x"]}
            self.assertEqual((st, self.sent), ("ok", [{**ask, "dry": True}]), msg)
            card = self.cards[0]
            for word in ("番号: 3000", "見せる相手: x", "2 時間", "頼んだチャット"):
                self.assertIn(word, card["summary"])
            self.assertFalse(card["can_session"])
            B.out_answer(sid, card["gate_out"], True)
            self.assertEqual(self.sent[1:], [ask])
            self.assertIn("許可", self.told[0])
            self.assertRaises(Exception, B.out_answer, sid, card["gate_out"], True)      # once
            self.assertEqual(len(self.sent), 2)

    def test_the_chats_name_is_one_line_of_the_card(self):
        B.ports_from_session(SID, {"do": "open", "port": 3000})
        text = self.cards[0]["summary"]
        self.assertIn("頼んだチャット(チャットの名前。AI が付けた物): 「図 の頁」\n", text)
        self.assertIn("見せる相手: この AI座 の全員\n", text)

    def test_allowing_needs_the_passkey(self):
        B.ports_from_session(SID, {"do": "open", "port": 3000})
        self.assertIn("パスキー", self.cards[0]["summary"])
        oid, self.window = self.cards[0]["gate_out"], False
        self.assertRaises(B.UnlockRequired, B.out_answer, SID, oid, True)
        self.assertEqual((len(self.sent), self.told), (1, []))
        self.assertNotIn("answer", B._gate_load(SID)["outs"][oid])            # the card stays
        self.window = True
        B.out_answer(SID, oid, True)
        self.assertEqual((len(self.sent), self.asked), (2, ["host", "host"]))

    def test_the_content_page_asks_for_it_too(self):
        src = (Path(__file__).resolve().parent.parent / "bin" / "aiza-backend").read_text()
        call = src.index('text = out_answer(session_id, parts[3], body["allow"]')
        self.assertIn("except UnlockRequired as e:\n                return self._unlock_required(e)", src[call:call + 250])

    def test_not_allowed(self):
        B.ports_from_session(SID, {"do": "open", "port": 3000})
        self.window = False                                                   # refusing needs no passkey
        B.out_answer(SID, self.cards[0]["gate_out"], False)
        self.assertEqual([r.get("dry") for r in self.sent], [True])
        self.assertIn("許可しませんでした", self.told[0])

    def test_the_box_cannot_answer_or_make_one(self):
        B.ports_from_session(SID, {"do": "open", "port": 3000})
        oid = self.cards[0]["gate_out"]
        for op in ("out-check", "out-done"):
            r = B.gate_request(SID, {"op": op, "out": oid, "id": oid})
            self.assertFalse(r.get("ok"), (op, r))
        self.assertRaises(ValueError, B.out_validate, {"kind": "ports", "port": 3000})
        self.assertEqual(len(self.sent), 1)

    def test_few_cards_at_a_time(self):
        got = [B.ports_from_session(SID, {"do": "open", "port": 3000 + i})[0] for i in range(B.DESK_CHAT_OPEN_CARDS + 1)]
        self.assertEqual(got, ["ok"] * B.DESK_CHAT_OPEN_CARDS + ["failed"])

    def test_the_rest_needs_no_card(self):
        self.assertEqual(B.ports_from_session(SID, {"do": "url", "port": 1}), ("ok", "https://b/"))
        for do in ("list", "close"):
            st, msg = B.ports_from_session(MAIL, {"do": do, "port": 3000})
            self.assertEqual(st, "ok")
            self.assertIn("全員", msg)
        self.fail = "だめ"
        self.assertEqual(B.ports_from_session(SID, {"do": "open", "port": 1}), ("failed", "だめ"))
        self.assertEqual(self.cards, [])

    def test_not_from_everywhere(self):
        for sid in (SSH, GONE, "nobody", "../x"):
            self.assertIn(B.ports_from_session(sid, {"do": "open", "port": 3000})[0], ("denied", "failed"), sid)
        self.assertEqual((self.sent, self.cards), ([], []))
        self.assertIn("ports", B.ROLE_REFUSED)

    def test_the_line_in_the_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "talkto.jsonl"
            p.write_text(json.dumps({"ts": 1, "id": "0" * 16, "ports": {"do": "list"}}) + "\n")
            with mock.patch.object(B, "ports_from_session", lambda s, r: ("ok", f"{s} {r}")), \
                    mock.patch.object(B, "_write_talkto_status", lambda path, i, out: self.got.append((i, out))):
                self.got = []
                B._relay_talkto_items(SID, p, [("0" * 16, ("ports", {"do": "list"}))])
            self.assertEqual(self.got, [("0" * 16, ("ok", f"{SID} {{'do': 'list'}}"))])


if __name__ == "__main__":
    unittest.main()
