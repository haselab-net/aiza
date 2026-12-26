"""A 🤝 協力 is its own way for talkto (2026-12-04, the user's GO on
aiza-states (2)): the team (teams.json) is the one record; talkto goes
between the 担当 and its helpers and no one else; making one makes no link
and leaves a link the 担当 was in as it was (no more "forever" for the
whole group); a link going does not end a team; aiza-spawn's children are
not on this way (they talk to their parent by their own).

    python3 -m unittest discover -s tests -v
"""
import json
import unittest

from test_shared_search import B
from test_link_names import LinkNamesTest, R, M, D, talk


class TeamRouteTest(unittest.TestCase):
    setUp_base = LinkNamesTest.setUp
    tearDown_base = LinkNamesTest.tearDown

    def setUp(self):
        self.setUp_base()
        me = B.getpass.getuser()
        self.me = me
        self.teams = [{"lead": {"owner": me, "session": R}, "helpers": [{"owner": me, "session": D}]}]
        self.saved_tn = B._teams_now
        B._teams_now = lambda: self.teams

    def tearDown(self):
        B._teams_now = self.saved_tn
        self.tearDown_base()

    def test_helper_and_lead_talk_with_no_link(self):
        self.assertIsNone(B._link_for_session(B._load_links(), D)[0])
        st, _ = B._relay_to_partner(D, talk("終わりました", to=R))
        self.assertEqual(st, "delivered")
        self.assertEqual([s for s, _, _ in self.sent], [R])
        st, msg = B.link_list_from_session(R)
        self.assertEqual(st, "list")
        self.assertIn(D, msg)
        self.assertIn("🐝", msg)

    def test_the_leads_link_group_is_not_reached(self):
        # R is also in a link with M; the helper D does not reach M through the team
        B.create_link(R, M)
        self.sent.clear()                      # the link's own notes to its members
        self.assertEqual(B.team_mates(D), [R])
        st, _ = B._relay_to_partner(D, talk("x", to=M))
        self.assertEqual(st, "no_target")
        self.assertEqual(self.sent, [])

    def test_helping_makes_no_link_and_keeps_the_leads_link_as_it_was(self):
        link = B.create_link(R, M)
        before = B._load_links()[link["id"]]["expires_ts"]
        saved = (B.tree_call, B._send_or_note)
        self.addCleanup(lambda: (setattr(B, "tree_call", saved[0]), setattr(B, "_send_or_note", saved[1])))
        calls = []
        B.tree_call = lambda req: calls.append(req) or {"ok": True, "teams": self.teams, "nodes": []}
        told = []
        B._send_or_note = lambda sid, text: told.append(sid) or True
        self.teams = []
        B.tree_help(None, D, lead=R)
        self.assertEqual([c["op"] for c in calls if c["op"] != "list"], ["help"])
        self.assertIsNone(B._link_for_session(B._load_links(), D)[0])                 # no link for the team
        self.assertEqual(B._load_links()[link["id"]]["expires_ts"], before)           # not made forever
        self.assertEqual(sorted(told), sorted([D, R]))                                 # both told how to talk

    def test_a_link_going_leaves_the_team(self):
        B.create_link(R, M)
        saved = B._team_left
        self.addCleanup(lambda: setattr(B, "_team_left", saved))
        left = []
        B._team_left = lambda sids, wait=False, link=False: left.append(sids)
        B.break_link(R)
        self.assertEqual(left, [])

    def test_a_spawned_child_is_not_on_the_team_way(self):
        self.teams = [{"lead": {"owner": self.me, "session": R},
                       "helpers": [{"owner": self.me, "session": D, "spawn": True}]}]
        self.assertEqual(B.team_mates(D), [])
        self.assertEqual(B.team_mates(R), [])


if __name__ == "__main__":
    unittest.main()
