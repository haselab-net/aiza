"""A link's time limit, one per pair of sessions (2026-12-10, the user via the aiza 担当): two links joined for 3 hours are joined by pairs that end in 3 hours, and the pairs inside
each keep theirs; a pair that ends goes alone (both told), one with no pair left is out; talkto,
ties_of and the rows say each pair's own time; ⏱ extends one pair; records from before (v1) become
a pair for every two members, until the earlier of the two members' times.

    python3 -m unittest test_link_pairs -v
"""
import json
import time
import unittest
import unittest.mock

import test_link_groups
from test_link_groups import A, B2, C, D
from test_shared_search import B


class LinkPairsTest(unittest.TestCase):
    setUp = test_link_groups.LinkGroupTest.setUp
    tearDown = test_link_groups.LinkGroupTest.tearDown
    meta = test_link_groups.LinkGroupTest.meta
    had_a_turn = test_link_groups.LinkGroupTest.had_a_turn

    def pair(self, a, b):
        return next(t["expires_ts"] for t in B.ties_of(a) if t["session"] == b)

    def peers(self, sid):
        return sorted(t["session"] for t in B.ties_of(sid) if t["role"] == "peer")

    def texts(self, sid):
        return [e["text"] for s, e in self.events if s == sid and e.get("type") == "system"]

    def end(self, a, b):
        raw = json.loads(B.LINKS_PATH.read_text())
        raw["pairs"][B._pkey(a, b)]["expires_ts"] = time.time() - 1
        B.LINKS_PATH.write_text(json.dumps(raw))

    def test_two_timed_links_joined(self):
        B.create_link(A, B2, 3600)
        B.create_link(C, D, 2 * 3600)
        B.create_link(A, C, 3 * 3600)
        self.assertAlmostEqual(self.pair(A, B2), time.time() + 3600, delta=5)
        self.assertAlmostEqual(self.pair(C, D), time.time() + 2 * 3600, delta=5)
        for x, y in ((A, C), (A, D), (B2, C), (B2, D)):
            self.assertAlmostEqual(self.pair(x, y), time.time() + 3 * 3600, delta=5)
        raw = json.loads(B.LINKS_PATH.read_text())
        self.assertEqual(raw["version"], 2)
        self.assertEqual(sorted(p["made"] for p in raw["pairs"].values()), ["merge"] * 4 + ["page"] * 2)

    def test_a_timed_and_a_forever_link_joined(self):
        B.create_link(A, B2, forever=True)
        B.create_link(C, D, 3600)
        B.create_link(B2, D, 3 * 3600)
        self.assertIsNone(self.pair(A, B2))                                   # forever stays forever
        self.assertAlmostEqual(self.pair(C, D), time.time() + 3600, delta=5)
        self.assertAlmostEqual(self.pair(A, C), time.time() + 3 * 3600, delta=5)
        # what the list's rows show (link.members[].expires_ts, _pair_exp): each pair's time with this one
        rec = B._link_for_session(B._load_links(), A)[1]
        self.assertIsNone(B._pair_exp(rec, A, B2))
        self.assertAlmostEqual(B._pair_exp(rec, A, D), time.time() + 3 * 3600, delta=5)
        self.assertIsNone(B._own_exp(rec, A))
        # `talkto --list`: the remaining time per pair, none for the forever one
        rows = B.link_list_from_session(A)[1].splitlines()[1:]
        self.assertNotIn("切れる", next(r for r in rows if r.startswith(B2)))
        self.assertIn("あと3時間で切れる", next(r for r in rows if r.startswith(C)))

    def test_one_pair_ends_alone(self):
        B.create_link(A, B2, forever=True)
        B.create_link(C, A, 3600)                    # C joins: C-A, C-B2
        self.end(C, A)
        self.events.clear()
        B.expire_links()
        self.assertEqual(self.peers(A), [B2])
        self.assertEqual(self.peers(C), [B2])        # still with B2
        self.assertIn("との連携が期限で切れました", self.texts(A)[-1])
        self.assertIn("との連携が期限で切れました", self.texts(C)[-1])
        self.assertEqual(self.texts(B2), [])
        t = B.TalktoText("やあ")
        t.to = A
        with unittest.mock.patch.object(B, "team_mates", lambda sid: []):
            self.assertEqual(B._relay_to_partner(C, t)[0], "no_target")     # not over the ended pair
        self.end(C, B2)
        self.events.clear()
        B.expire_links()
        self.assertEqual(self.peers(C), [])
        self.assertIn("これで連携から外れました", self.texts(C)[-1])
        self.assertEqual(self.peers(A), [B2])

    def test_a_talkto_over_an_ended_pair(self):
        B.create_link(A, B2, 3600)
        self.end(A, B2)
        t = B.TalktoText("やあ")
        t.all = True
        with unittest.mock.patch.object(B, "team_mates", lambda sid: []):
            self.assertEqual(B._relay_to_partner(A, t)[0], "expired")
        self.assertEqual(json.loads(B.LINKS_PATH.read_text())["pairs"], {})

    def test_extend_and_cut_one_pair(self):
        B.create_link(A, B2, 3600)
        B.create_link(C, A, 3600)
        got = B.link_extend(C, 5 * 3600, peer=A)
        self.assertAlmostEqual(got["expires_ts"], time.time() + 5 * 3600, delta=5)
        self.assertAlmostEqual(self.pair(A, C), time.time() + 5 * 3600, delta=5)
        self.assertAlmostEqual(self.pair(C, B2), time.time() + 3600, delta=5)   # the others stay
        self.assertAlmostEqual(self.pair(A, B2), time.time() + 3600, delta=5)
        B.ties_drop(A, C)                                                       # ✂ on a row: that pair
        self.assertEqual(self.peers(A), [B2])
        self.assertEqual(self.peers(C), [B2])
        B.break_link(B2)                                                        # 切る: all of its own
        self.assertEqual((self.peers(A), self.peers(C)), ([], []))

    def test_a_record_from_before(self):
        exp = time.time() + 1800
        B.LINKS_PATH.write_text(json.dumps({
            "L": {"members": [A, B2, C], "created_ts": 1.0, "expires_ts": None,
                  "member_expires": {A: exp, B2: None, C: None}, "untold": [C]},
            "M": {"members": [D, "aaaaaaaaaaa5"], "created_ts": 1.0, "expires_ts": exp}}))
        self.assertAlmostEqual(self.pair(A, B2), exp, delta=1)                  # the earlier of the two
        self.assertIsNone(self.pair(B2, C))
        self.assertAlmostEqual(self.pair(D, "aaaaaaaaaaa5"), exp, delta=1)
        self.assertIsNotNone(B.link_resumed_note(C))                            # its mark kept
        raw = json.loads(B.LINKS_PATH.read_text())
        self.assertEqual((raw["version"], len(raw["pairs"]), raw["sessions"]), (2, 4, {}))

    def test_resumed_under_a_new_id(self):
        B.create_link(A, B2, 3600)
        B.link_replace_member(B2, D)
        self.assertEqual(self.peers(A), [D])
        self.assertAlmostEqual(self.pair(A, D), time.time() + 3600, delta=5)


if __name__ == "__main__":
    unittest.main()
