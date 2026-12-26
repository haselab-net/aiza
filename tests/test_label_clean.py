"""A session's name is cleaned the one way on every road (R3 of aiza-verbs
B, 2026-12-05): no control or invisible format characters, trimmed, at most
LABEL_MAX -- made, renamed, adopted, forked, spawned. aiza-spawn's also
refuses a mail address or a phone number (an AI gives that name).

    python3 -m unittest discover -s tests -v
"""
import unittest
from unittest import mock

from test_shared_search import B


class CleanLabelTest(unittest.TestCase):
    def test_clean_label(self):
        self.assertEqual(B.clean_label(" 件\x1b[31m名‮​ "), "件[31m名")
        self.assertEqual(B.clean_label("x" * 500), "x" * B.LABEL_MAX)
        self.assertEqual(B.clean_label(None), "")

    def test_rename_goes_through_it(self):
        saved = {}
        with mock.patch.object(B, "load_meta", lambda sid: {"id": sid, "label": "a"}), \
             mock.patch.object(B, "save_meta", lambda sid, m: saved.update(m)):
            B.rename_session("0123456789ab", "\x07新しい​名前\n")
            self.assertEqual(saved["label"], "新しい名前")
            with self.assertRaises(ValueError):
                B.rename_session("0123456789ab", "​\x00")

    def test_spawn_still_refuses_a_phone_number(self):
        self.assertTrue(B._SPAWN_LABEL_BAD_RE.search("090-1234-5678"))


if __name__ == "__main__":
    unittest.main()
