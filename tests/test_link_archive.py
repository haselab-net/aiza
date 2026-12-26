"""An archived session leaves its talkto link (the deployment notes,
2026-11-27, the user).
Restoring it does not rejoin; links that already hold an archived session
are cleaned up by expire_links.

    python3 -m unittest discover -s tests -v
"""
import tempfile
import unittest
from unittest import mock

from test_link_groups import A, B2, C, D, LinkGroupTest
from test_shared_search import B


class LinkArchiveTest(unittest.TestCase):
    setUp, tearDown, meta, had_a_turn = LinkGroupTest.setUp, LinkGroupTest.tearDown, LinkGroupTest.meta, LinkGroupTest.had_a_turn

    def _members(self):
        return [rec["members"] for rec in B._load_links().values()]

    def test_archive_leaves_group(self):
        B.create_link(A, B2, forever=True)
        B.create_link(C, A)
        B.archive_session(C, True)
        self.assertEqual(self._members(), [[A, B2]])
        self.assertTrue(any(sid == A and "アーカイブ" in ev.get("text", "") for sid, ev in self.events))
        B.archive_session(C, False)  # restoring does not rejoin
        self.assertEqual(self._members(), [[A, B2]])

    def test_no_archived_one_joins_whichever_way(self):
        # 11 of aiza-verbs B (2026-12-05): two links becoming one refuse it too
        B.create_link(A, B2)
        B.create_link(C, D)
        self.meta(D, archived=True)
        for x, y in ((A, D), (D, A), (B2, D)):
            with self.assertRaises(ValueError):
                B.create_link(x, y)
        self.assertEqual(sorted(map(sorted, self._members())), [sorted([A, B2]), sorted([C, D])])

    def test_ids_are_checked(self):
        # 12 of aiza-verbs B: the ids' shape
        for bad in ("../x", "", None, "AAAAAAAAAAA1"):
            with self.assertRaises(ValueError):
                B.create_link(A, bad)

    def test_archive_of_pair_ends_link(self):
        B.create_link(A, B2, forever=True)
        B.archive_session(B2, True)
        self.assertEqual(self._members(), [])
        self.assertEqual(B.link_list_from_session(A)[0], "no_link")

    def test_old_archived_member_swept(self):
        B.create_link(A, B2, forever=True)
        B.create_link(C, A)
        self.meta(B2, archived=True)  # archived before this change / by archive-on-exit
        B.expire_links()
        self.assertEqual(self._members(), [[A, C]])

    def test_archive_leaves_its_team_linked_or_not(self):
        # 🤝 協力 (the deployment notes): an archived helper with no link left
        # (2026-11-27, the user) leaves its team,
        # before the archive answers (the page refreshes right after).
        calls = []
        with tempfile.NamedTemporaryFile() as sock, \
                mock.patch.object(B, "TREE_SOCK", sock.name), \
                mock.patch.object(B, "tree_call", lambda req: calls.append(req) or {"ok": True}):
            B.archive_session(C, True)
            left = lambda: [c for c in calls if c.get("op") == "team_left"]   # noqa: E731 (its branches are let go too, in a thread)
            self.assertEqual(left(), [{"op": "team_left", "session": C}])
            B.archive_session(C, True)       # already archived: nothing again
            B.archive_session(C, False)      # restoring does not rejoin
            self.assertEqual(len(left()), 1)

    def test_a_gone_helper_leaves_its_team_when_the_tree_is_read(self):
        # Archived some other way (an archive-on-exit marker, an extension's
        # end, before archive_session let teams go) or gone: the next look at
        # the tree lets it go (2026-11-28, the user).
        self.meta(C, archived=True)
        gone = "cccc0000000000ee"
        nodes = [{"id": "n000000000001", "owner": "u", "helpers": [
            {"owner": "u", "session": C}, {"owner": "u", "session": gone}, {"owner": "u", "session": A},
            {"owner": "v", "session": B2}]}]
        left = []
        with mock.patch.object(B, "tree_call", lambda req: {"ok": True, "user": "u", "nodes": nodes}), \
                mock.patch.object(B, "_team_left", lambda sids, wait=False: left.extend(sids)):
            out = B.tree_list()
        self.assertEqual(sorted(left), sorted([C, gone]))   # not the one still here, not someone else's
        hs = {h["session"]: h.get("gone") for h in out["nodes"][0]["helpers"]}
        self.assertEqual((hs[C], hs[gone], hs[A]), (True, True, False))

    def test_archived_on_exit_leaves_its_team(self):
        left = []
        (self.root / C / B.ARCHIVE_ON_EXIT).write_text("")
        with mock.patch.object(B, "_team_left", lambda sids, wait=False: left.extend(sids)):
            m = B.load_meta(C)
            m["stopped"] = True
            B.save_meta(C, m)
        self.assertTrue(B.load_meta(C)["archived"])
        self.assertEqual(left, [C])


if __name__ == "__main__":
    unittest.main()


class TieTakesBackTest(unittest.TestCase):
    """＋接続 with an archived one of one's own takes it back first (2026-12-17, the user)."""
    setUp, tearDown, meta, had_a_turn = LinkGroupTest.setUp, LinkGroupTest.tearDown, LinkGroupTest.meta, LinkGroupTest.had_a_turn

    def test_an_archived_one_is_taken_back_and_tied(self):
        self.meta(B2, archived=True)
        with mock.patch.object(B, "ties_of", return_value=[{"session": B2, "role": "peer"}]):
            B.ties_set(A, B2, "peer", forever=True)
        self.assertFalse(B.load_meta(B2).get("archived"))
        self.assertEqual([sorted(rec["members"]) for rec in B._load_links().values()], [sorted([A, B2])])

    def test_the_rule_is_said_in_words(self):
        self.assertIn("アーカイブ", B.TIE_RULE_WORDS["cannot link an archived session"])
