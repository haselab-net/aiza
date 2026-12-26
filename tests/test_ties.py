"""つながり as one list (aiza-ties-1206, 2026-12-06): ties_of reads the 🔗 link,
the store's 🤝 teams and aiza-spawn's ⤵ record as one kind with a role and a
time limit; the stronger role is kept when two meet; `talkto --list` shows it.

    python3 -m unittest tests.test_ties -v
"""
import getpass
import json
import time
import unittest
import unittest.mock

import test_link_groups as G
from test_link_groups import A, B, B2, C, D

ME = getpass.getuser()
E = "aaaaaaaaaaa5"


class TiesTest(unittest.TestCase):
    meta, had_a_turn, tearDown = G.LinkGroupTest.meta, G.LinkGroupTest.had_a_turn, G.LinkGroupTest.tearDown

    def setUp(self):
        G.LinkGroupTest.setUp(self)
        (self.root / E).mkdir()
        self.meta(E, label="child")
        self.saved.update({n: getattr(B, n) for n in ("_teams_now", "SPAWN_PATH") if n not in self.saved})
        self.teams = []
        B._teams_now = lambda: self.teams
        B.SPAWN_PATH = self.root / "spawned.json"

    def roles(self, sid):
        return {t["session"]: (t["role"], t["dir"], t["expires_ts"]) for t in B.ties_of(sid)}

    def test_tree_lists_only_own_team_connections(self):
        teams = [
            {"lead": {"owner": ME, "session": A, "label": "lead label"},
             "helpers": [{"owner": ME, "session": C, "ts": 123},
                         {"owner": ME, "session": D, "spawn": True, "label": "child label"},
                         {"owner": "other", "session": B2, "label": "private helper"}]},
            {"lead": {"owner": "other", "session": B2, "label": "private lead"},
             "helpers": [{"owner": ME, "session": E}]},
            {"lead": {"owner": ME, "session": E},
             "helpers": [{"owner": "other", "session": B2}]},
        ]
        with unittest.mock.patch.object(B, "tree_call", return_value={"user": ME, "nodes": [], "teams": teams}):
            out = B.tree_list()
        self.assertEqual(out, {"user": ME, "nodes": [], "teams": [
            {"lead": {"owner": ME, "session": A},
             "helpers": [{"owner": ME, "session": C}, {"owner": ME, "session": D, "spawn": True}]}
        ]})

    def test_none(self):
        self.assertEqual(B.ties_of(A), [])
        self.assertEqual(B.link_list_from_session(A)[0], "no_link")
        self.assertIn("✎ の ＋ 接続", B.link_list_from_session(A)[1])

    def test_link_team_and_spawn(self):
        rec = B.create_link(A, B2)
        self.teams = [{"lead": {"session": A, "owner": ME},
                       "helpers": [{"session": C, "owner": ME}, {"session": D, "owner": ME},
                                   {"session": E, "owner": ME, "spawn": True}]}]
        B.SPAWN_PATH.write_text(json.dumps({E: {"parent": A, "ts": time.time(), "label": "child"}}))
        self.assertEqual(self.roles(A), {B2: ("peer", "both", rec["expires_ts"]), C: ("helper", "both", None),
                                         D: ("helper", "both", None), E: ("child", "both", None)})
        self.assertEqual(self.roles(C), {A: ("lead", "both", None), D: ("cohelper", "both", None)})
        self.assertEqual(self.roles(E), {A: ("parent", "both", None)})
        self.assertEqual(self.roles(B2), {A: ("peer", "both", rec["expires_ts"])})
        lines = B.link_list_from_session(A)[1].splitlines()
        self.assertIn("4件", lines[0])
        self.assertTrue(lines[1].endswith("🐝 協力"), lines)
        self.assertTrue(lines[3].endswith("・⤵ 子"), lines[3])
        self.assertIn("🔗 連携(あと", lines[4])

    def test_a_link_beside_a_helper(self):
        # a 🔗 has a row of its own beside a 🐝 (2026-12-10: ✂ takes off its row's alone)
        B.create_link(A, C, forever=True)
        self.teams = [{"lead": {"session": A, "owner": ME}, "helpers": [{"session": C, "owner": ME}, {"session": D, "owner": ME}]}]
        self.assertEqual([(t["session"], t["role"]) for t in B.ties_of(A)], [(C, "helper"), (D, "helper"), (C, "peer")])
        self.assertEqual([(t["session"], t["role"]) for t in B.ties_of(C)], [(A, "lead"), (A, "peer"), (D, "cohelper")])
        self.assertEqual(B._tie_role(A, C), "helper")                          # the stronger for the words
        lines = B.link_list_from_session(A)[1].splitlines()
        self.assertIn("3件", lines[0])

    def test_the_stronger_team_role_is_shown(self):
        self.teams = [{"lead": {"session": A, "owner": ME}, "helpers": [{"session": C, "owner": ME}]}]
        B.SPAWN_PATH.write_text(json.dumps({C: {"parent": A, "ts": time.time(), "label": "child"}}))
        self.assertEqual([(t["session"], t["role"]) for t in B.ties_of(A)], [(C, "helper")])

    def test_someone_elses_team_is_left_out(self):
        self.teams = [{"lead": {"session": A, "owner": "someone"}, "helpers": [{"session": C, "owner": ME}]}]
        self.assertEqual(self.roles(C), {})

    def test_extend_a_peer_link(self):
        rec = B.create_link(A, B2)
        was = rec["expires_ts"]
        # the pair's time (2026-12-10): either side extends it, both see it
        self.assertGreater(B.link_extend(A, 24 * 3600, peer=B2)["expires_ts"], was)
        now = B.ties_of(A)[0]["expires_ts"]
        self.assertEqual(now, B.ties_of(B2)[0]["expires_ts"])
        self.assertLessEqual(now, time.time() + 24 * 3600 + 1)                 # at most 24 hours
        B.link_extend(B2, 60, peer=A)
        self.assertEqual(B.ties_of(A)[0]["expires_ts"], now)                    # never sooner
        B.link_extend(B2, forever=True)                                         # no peer: each of its pairs
        self.assertIsNone(B.ties_of(A)[0]["expires_ts"])
        with self.assertRaises(ValueError):
            B.link_extend(C, 60)                                                # in no link
        with self.assertRaises(ValueError):
            B.link_extend(A, 60, peer=C)                                        # no such pair

    def test_a_parents_talkto_goes_down_as_aiza_spawn_tell(self):
        B.SPAWN_PATH.write_text(json.dumps({E: {"parent": A, "ts": time.time(), "label": "child", "pkind": "root"}}))
        got = []
        self.saved.update({n: getattr(B, n) for n in ("deliver", "note_talkto_sent") if n not in self.saved})
        B.deliver = lambda sid, body, *a, **k: (got.append((sid, body, k.get("origin"))), ("typed", ""))[1]
        B.note_talkto_sent = lambda *a, **k: None
        t = B.TalktoText("下へ")
        t.to = E[:8]
        self.assertEqual(B._relay_to_partner(A, t)[0], "ok")
        self.assertEqual(len(got), 1)
        sid, body, origin = got[0]
        self.assertEqual((sid, origin), (E, A))
        self.assertTrue(body.startswith(f"[⤴ 親「{B._label_for(E, A)}」(ルート)から"), body)   # aiza-spawn --tell's words
        t.node = "n0123456789ab"
        self.assertEqual(B._relay_to_partner(A, t)[0], "bad_node")            # a branch goes down too (2026-12-24), a real one
        self.assertEqual(len(got), 1)
        B.SPAWN_PATH.write_text(json.dumps({E: {"parent": A, "ts": time.time() - 2 * 86400, "label": "child"}}))
        t.node = None
        self.assertEqual(B._relay_to_partner(A, t)[0], "ok")                  # no time limit (2026-12-15) ...
        self.meta(E, archived=True)
        self.assertEqual(B._relay_to_partner(A, t)[0], "expired")             # ... until the child is archived, as --tell

    def test_a_name_that_is_not_one_child_alone_is_refused(self):
        # the leak review (2026-12-06): never a guess when what goes down is an upper kind's text
        F = "aaaaaaaaaaa6"
        (self.root / F).mkdir()
        self.meta(F, label="child")
        now = time.time()
        B.SPAWN_PATH.write_text(json.dumps({E: {"parent": A, "ts": now, "label": "child"}, F: {"parent": A, "ts": now, "label": "child"}}))
        got, acc = [], []
        self.saved.update({n: getattr(B, n) for n in ("deliver", "note_talkto_sent") if n not in self.saved})
        B.deliver = lambda sid, body, *a, **k: (got.append(sid), ("typed", ""))[1]
        B.note_talkto_sent = lambda *a, **k: None
        t = B.TalktoText("下へ")
        t.to = "child"
        self.assertEqual(B._relay_to_partner(A, t)[0], "no_target")          # P1: two children
        t.to = F
        self.assertEqual(B._relay_to_partner(A, t)[0], "ok")                 # an ID names one
        self.assertEqual(got, [F])
        B.SPAWN_PATH.write_text(json.dumps({E: {"parent": A, "ts": now, "label": "child"}}))
        self.meta(B2, label="child")
        B.create_link(A, B2)
        t.to = "child"
        self.assertEqual(B._relay_to_partner(A, t)[0], "no_target")          # P2: a child and a peer
        self.assertEqual(got, [F])
        B.SPAWN_PATH.write_text(json.dumps({E: {"parent": A, "ts": now - 2 * 86400, "label": "child"}}))
        self.meta(E, archived=True)                                           # closed by the child's archive
        t.to = E
        self.assertEqual(B._relay_to_partner(A, t, accepted=lambda: acc.append(1))[0], "expired")
        self.assertEqual(acc, [])                                            # P3: no early 「送りました」


class TiesWriteTest(unittest.TestCase):
    """段3 phase A: ties_set / ties_drop, the one way a つながり is written (they hand on to the link /
    the store's teams for now)."""
    meta, had_a_turn, tearDown = G.LinkGroupTest.meta, G.LinkGroupTest.had_a_turn, G.LinkGroupTest.tearDown
    setUp, roles = TiesTest.setUp, TiesTest.roles

    def test_a_peer(self):
        row = B.ties_set(A, B2, "peer", forever=True)
        self.assertEqual((row["role"], row["expires_ts"]), ("peer", None))
        self.assertEqual(B.ties_drop(A, B2)["role"], "peer")
        self.assertEqual(self.roles(A), {})
        with self.assertRaises(LookupError):
            B.ties_drop(A, B2)

    def test_a_helper_and_a_lead(self):
        calls = []

        def help_(node, sid, keep_branch=False, lead=None):
            calls.append(("help", sid, lead))
            self.teams = [{"lead": {"session": lead, "owner": ME}, "helpers": [{"session": sid, "owner": ME}]}]
        saved = (B.tree_help, B.tree_call)
        B.tree_help = help_
        B.tree_call = lambda req: calls.append((req["op"], req.get("session"))) or {"ok": True}
        try:
            self.assertEqual(B.ties_set(A, C, "helper")["role"], "helper")     # C helps A
            self.assertEqual(B.ties_set(D, A, "lead")["role"], "lead")         # D helps A
            self.assertEqual(B.ties_drop(A, D)["role"], "helper")
            self.assertEqual(B.ties_drop(D, A)["role"], "lead")
        finally:
            B.tree_help, B.tree_call = saved
        self.assertEqual(calls, [("help", C, A), ("help", D, A), ("unhelp", D), ("unhelp", D)])

    def test_a_link_and_a_helper_are_taken_off_one_by_one(self):
        calls = []
        saved = B.tree_call
        B.tree_call = lambda req: calls.append((req["op"], req.get("session"))) or {"ok": True}
        try:
            B.create_link(A, C, forever=True)
            self.teams = [{"lead": {"session": A, "owner": ME}, "helpers": [{"session": C, "owner": ME}]}]
            with self.assertRaises(ValueError):
                B.ties_drop(A, C)                                               # which? never one silently
            self.assertEqual((calls, len(B.ties_of(A))), ([], 2))
            with self.assertRaises(LookupError):
                B.ties_drop(A, C, "lead")                                       # C is not A's 担当
            self.assertEqual(B.ties_drop(A, C, "peer")["role"], "peer")
            self.assertEqual(calls, [])                                         # the 🐝 stays
            self.assertEqual([t["role"] for t in B.ties_of(A)], ["helper"])
            B.create_link(A, C, forever=True)
            self.assertEqual(B.ties_drop(A, C, "helper")["role"], "helper")
            self.assertEqual(calls, [("unhelp", C)])
            self.assertTrue(B._session_is_linked(A))                            # the 🔗 stays
            with self.assertRaises(ValueError):
                B.ties_drop(A, C, "nonsense")
        finally:
            B.tree_call = saved

    def test_refused(self):
        for a, b, role in ((A, A, "peer"), (A, "../x", "peer"), (A, C, "child"), (A, C, "cohelper")):
            with self.assertRaises(ValueError):
                B.ties_set(a, b, role)
        self.teams = [{"lead": {"session": A, "owner": ME}, "helpers": [{"session": C, "owner": ME}, {"session": D, "owner": ME}]}]
        with self.assertRaises(ValueError):
            B.ties_drop(C, D)                                                   # 同じ担当の協力: not a tie of its own


class TieNoteTest(unittest.TestCase):
    """The notice of a つながり made: one fixed line per role (aiza-ties-1206, 2026-12-06)."""
    def test_one_line_per_role(self):
        with unittest.mock.patch.object(B, "_label_for", lambda v, s: "相手"):
            for role, words in (("peer", "🔗 連携"), ("helper", "🐝 協力"), ("lead", "🧭 担当")):
                t = B.tie_note(role, A, C)
                self.assertTrue(t.startswith("[AI座 つながり] " + words), t)
                self.assertNotIn("\n", t)
            self.assertIn(f"{C}(「相手」)があなたの協力", B.tie_note("helper", A, C))
            self.assertIn(f"`talkto --to {C}`", B.tie_note("lead", A, C))


if __name__ == "__main__":
    unittest.main()
