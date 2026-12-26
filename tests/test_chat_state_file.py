"""A chat's kept state (_chat_state): a control request sent before anything read the file must not save
"pending": null over it, and a file that already has it is read as no cards (the desk's 502 on an ssh
chat, 2026-12-25: every resume and switch of it failed).

    python3 -m unittest discover -s tests -v
"""
import json
import pathlib
import tempfile
import unittest

from test_shared_search import B

SID = "a1b2c3d4e5f7"
CARD = {"c1": {"rid": "r1", "input": {}}}


class ChatStateFileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = {n: getattr(B, n) for n in ("CHAT_STATE_DIR", "load_meta", "chat_write", "chat_mail",
                                                 "require_unlock_if_outside_sandbox", "chat_is", "_ask_open_closable")}
        B.CHAT_STATE_DIR = pathlib.Path(self.tmp.name)
        B.load_meta = lambda sid: {"tmux_location": "container"}
        B.chat_write = lambda sid, obj: None
        B.chat_mail = lambda sid: None
        B.require_unlock_if_outside_sandbox = lambda location: None
        B.chat_is = lambda sid: True
        B._ask_open_closable = lambda sid: []
        B._chat_mem.pop(SID, None)

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        B._chat_mem.pop(SID, None)
        self.tmp.cleanup()

    def put(self, **kw):
        B._chat_state_path(SID).write_text(json.dumps(kw))

    def file(self):
        return json.loads(B._chat_state_path(SID).read_text())

    def test_a_control_request_first_keeps_what_the_file_holds(self):
        self.put(ino=5, off=70, pending=CARD, commands=["x"], next=3)
        self.assertEqual(B.chat_control(SID, {"subtype": "interrupt"}, before_send=lambda rid, st, **kw: None), "aiza-4")
        got = self.file()
        self.assertEqual((got["ino"], got["off"], got["pending"], got["next"]), (5, 70, CARD, 4))

    def test_a_null_in_the_file_is_no_cards(self):
        self.put(ino=5, off=70, pending=None, commands=None, next=1)
        st = B._chat_state(SID)
        self.assertEqual((st["pending"], st["commands"], st["off"]), ({}, [], 70))
        B._cards_orphan(SID)                             # what stopped every resume

    def test_nothing_held_writes_nothing(self):
        self.put(off=70, pending=CARD)
        B._chat_state_save(SID)
        self.assertEqual(self.file(), {"off": 70, "pending": CARD})


if __name__ == "__main__":
    unittest.main()
