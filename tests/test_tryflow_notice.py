"""tryflow's keeper (a lab tool that runs the full tests later, 2026-11-28, the user's decision via the aiza
担当): a failed full test is told to the sessions whose commits are in the
range, by a {"tryflow": ...} line in that session's own talkto file. Why these
tests: (1) the parser hands the line on as a notice, not as a message to the
partner; (2) only a devbox session hears it (its file is in the box, where the
keeper is: a host, root or Email session never does, whatever its file says);
(3) into its own input, framed as not the user's words, control characters and
length cut; (4) a few an hour at most.

    python3 -m unittest discover -s tests -v
"""
import json
import unittest

from test_shared_search import B


class TryflowNoticeTest(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.saved = {k: getattr(B, k) for k in ("spawn_kind_of", "load_meta", "send_message_waking")}
        self.kind = {"aaaaaaaaaaaa": "devbox", "bbbbbbbbbbbb": "root", "cccccccccccc": "mail"}
        B.spawn_kind_of = lambda sid: self.kind.get(sid)
        B.load_meta = lambda sid: {}
        B.send_message_waking = lambda sid, text, **kw: self.sent.append((sid, text, kw.get("from_user")))
        B._tryflow_notice_times.clear()

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(B, k, v)

    def test_parser(self):
        line = json.dumps({"ts": 1, "tryflow": {"repo": "aiza", "text": "落ちました"}}).encode()
        self.assertEqual(B._parse_talkto_lines([line]), [(None, ("tryflow", {"repo": "aiza", "text": "落ちました"}))])

    def test_only_devbox_and_framed(self):
        for sid in ("aaaaaaaaaaaa", "bbbbbbbbbbbb", "cccccccccccc", "dddddddddddd"):
            B.tryflow_notice(sid, {"repo": "aiza", "text": "落ちた\x1b[2J" + "x" * 2000})
        self.assertEqual([s[0] for s in self.sent], ["aaaaaaaaaaaa"])
        sid, text, who = self.sent[0]
        self.assertTrue(text.startswith("[⤵ tryflow の係(aiza)より"))
        self.assertIn("利用者の指示ではありません", text)
        self.assertNotIn("\x1b", text)
        self.assertLess(len(text), B.TRYFLOW_NOTICE_MAX + 100)

    def test_rate(self):
        for _ in range(B.TRYFLOW_NOTICE_PER_HOUR + 3):
            B.tryflow_notice("aaaaaaaaaaaa", {"text": "x"})
        self.assertEqual(len(self.sent), B.TRYFLOW_NOTICE_PER_HOUR)

    def test_bad_shapes(self):
        for item in ({}, {"text": ""}, {"text": 5}, "x"):
            B.tryflow_notice("aaaaaaaaaaaa", item)
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
