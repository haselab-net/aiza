"""枝の作り方と閉じ方の決まり (2026-12-24, the user), on a real store and the backend's own functions
(test_tree_scenarios' World). By their numbers:
3 only a 担当 makes branches; 4 a branch with it: a request, without: word passed on; 5 any number join one branch,
its 担当 stays, --hand-over changes it; 6 a joined session's / 協力's / child's 済み is a report, the 担当 closes;
7 asked on a closed branch: that branch opens; 8 the branch gone away from is decided (link --prev, prev), else told
once, and at the archive; 9 work with no branch: told once; 10 the same title refused, alike ones and over five shown.
And: a tree from before (no "joined") is read as it was; what an Email box said stays its owner's.

    python3 -m unittest test_tree_rules -v
"""
import importlib.machinery
import importlib.util
import json
import unittest
from pathlib import Path
from unittest import mock

from test_shared_search import B
from test_tree_scenarios import World, KINDS, L, H, A, D, X, M

ROOT = Path(__file__).resolve().parent.parent


class RulesTest(unittest.TestCase):
    def setUp(self):
        self.w = w = World(self)
        for sid, label in ((L, "担当"), (H, "協力"), (A, "別の担当"), (D, "ひとり")):
            w.session(sid, label)
        self.top = w.S.handle(w.me, {"op": "add", "title": "開発", "desc": "まとめ"})["node"]["id"]
        self.job = w.S.handle(w.me, {"op": "add", "parent": self.top, "title": "上のバー", "desc": "溢れを直す"})["node"]["id"]
        w.link(L, self.job)
        w.S.handle(w.me, {"op": "help", "id": self.job, "session": H})
        self.nudges, self.pushes = [], []
        for k, v in {"_nudge_add": lambda m, sid, t: self.nudges.append((sid, t)),
                     "send_push_notification": lambda sid, m, **kw: self.pushes.append(m)}.items():
            p = mock.patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)

    def cmd(self, sid, **req):
        return B.tree_from_session(sid, req)

    def n(self, nid=None):
        return self.w.S.load()[nid or self.job]

    def finish(self):
        """The 担当 closes it itself (its 済み alone waits while helpers are in its team: 2026-11-27)."""
        self.assertEqual(self.cmd(L, cmd="done")[0], "ok")
        self.assertEqual(self.n()["state"], "done")

    def child(self, sid):
        """sid as an aiza-spawn child."""
        p = mock.patch.object(B, "spawn_parent_of", lambda s: {"parent": L} if s == sid else None)
        p.start()
        self.addCleanup(p.stop)

    # --- 3 ---
    def test_3_a_helper_and_a_child_make_no_branch(self):
        self.child(D)
        count = len(self.w.S.load())
        for sid in (H, D):
            for req in ({"cmd": "split", "title": "x", "desc": "y"}, {"cmd": "split", "title": "x", "desc": "y", "under": self.job},
                        {"cmd": "reopen", "id": self.job}, {"cmd": "issue", "action": "new", "title": "x"}):
                st, msg = self.cmd(sid, **req)
                self.assertEqual(st, "failed", (sid, req))
                self.assertIn("提案: ", msg)
        self.assertEqual(len(self.w.S.load()), count)

    def test_3_a_helper_with_helpers_of_its_own_makes_them(self):
        w = self.w
        teams = w.S.load_teams()
        teams[f"{w.me}/{H}"] = {"lead": {"owner": w.me, "session": H}, "helpers": [{"owner": w.me, "session": A}]}
        w.S.save_teams(teams)
        self.assertIsNone(B.tree_worker(H))
        self.assertEqual(self.cmd(H, cmd="split", title="協力の中の仕事", desc="何を", under=self.job)[0], "ok")

    def test_3_no_branch_by_the_chats_name(self):
        st, msg = self.cmd(D, cmd="split", title="グラフを描く", desc="測定のグラフ")
        self.assertEqual(st, "ok", msg)
        n = self.w.by_title("グラフを描く")
        self.assertEqual((n.get("parent"), n["links"]["session"]), (None, D))
        self.assertFalse(any(x["title"] == "ひとり" for x in self.w.S.load().values()))

    # --- 4 ---
    def test_4_spawn_needs_a_branch(self):
        with mock.patch.object(B, "spawn_kind_of", lambda s: "root" if s == L else None):
            st, msg = B.spawn_from_session(L, {"op": "new", "kind": "devbox", "label": "子", "task": "直して"})
            self.assertEqual(st, "error")
            self.assertIn("--node", msg)
            st, msg = B.spawn_from_session(L, {"op": "new", "kind": "devbox", "label": "子", "node": "n0000000000ff"})
            self.assertEqual(st, "error", msg)
            self.assertIn("作っていません", msg)

    def test_4_the_child_gets_the_branch(self):
        w, first, new = self.w, [], "aaaaaaaaab01"
        w.S.handle(w.me, {"op": "note", "id": self.job, "text": "作業場 ~/w"})

        def create(preset, label):
            w.session(new, label)
            return {"id": new}
        with mock.patch.multiple(B, spawn_kind_of=lambda s: "root" if s == L else None, create_session=create,
                                 _load_spawned=lambda: {}, _save_spawned=lambda d: None, _spawn_live=lambda d: [],
                                 save_meta=lambda *a: None, file_new_session=lambda *a: None, tree_help=lambda *a, **kw: None,
                                 load_folders=lambda: {"assign": {}}, _spawn_first_message=lambda *a: first.append(a)):
            st, msg = B.spawn_from_session(L, {"op": "new", "kind": "devbox", "label": "子", "node": self.job})
        self.assertEqual(st, "ok", msg)
        self.assertIn("溢れを直す", first[0][1])
        self.assertIn("作業場 ~/w", first[0][1])
        (e,) = self.n()["joined"]
        self.assertEqual((e["session"], e["by"]), (new, L))
        self.assertEqual(self.n()["links"]["session"], L)

    def test_4_no_line_on_what_the_user_sends_or_a_report(self):
        self.assertTrue(B.talkto_is_answer(H, L))           # to its own 担当
        self.assertFalse(B.talkto_is_answer(L, H))

    # --- 5・6 ---
    def test_5_joins_and_6_reports(self):
        w = self.w
        B.create_link(L, A, forever=True)
        self.assertEqual(w.talk(L, "協力", "", node=self.job)[0], "delivered")
        self.assertEqual(w.talk(L, "別の担当", "", node=self.job)[0], "delivered")
        self.assertEqual(self.n()["links"]["session"], L)
        w.status(L, "snooze", "二人を待つ")
        self.assertEqual(self.cmd(H, cmd="done")[0], "ok")
        self.assertEqual((self.n()["state"], self.n()["ball"]["kind"]), ("open", "sleep"))
        w.status(A, "done", "見ました")
        self.assertEqual((self.n()["state"], self.n()["ball"]["wait"]), ("open", "lead"))
        self.assertIn("👥 ✓ 協力 協力", self.cmd(L, cmd="show")[1])
        self.assertEqual(self.cmd(L, cmd="done")[0], "ok")
        self.assertEqual(self.n()["state"], "done")

    def test_5_an_answer_to_the_asker_names_its_branch(self):
        """What the returned turn is told apart by (_handoff_said_by_talkto): a 協力's and a child's."""
        w = self.w
        w.talk(L, "協力", "", node=self.job)
        self.assertEqual(w.talk(H, "担当", "できました")[0], "delivered")
        sent = [e for e in w.events[H] if e["type"] == "talkto_sent"][-1]
        self.assertEqual((sent["to_ids"], sent["node"]), ([L], self.job))
        w.handoffs.append({"id": "h" + "1" * 12, "from": L, "to": D, "node": self.job, "ts": 1})
        w.S.handle(w.me, {"op": "join", "id": self.job, "session": D, "by": L, "handoff": "h" + "1" * 12})
        self.child(D)
        with mock.patch.multiple(B, spawn_reply_up=lambda *a: ("ok", ""), _spawn_channel_open=lambda *a: True):
            self.assertEqual(B._relay_to_partner(D, B.TalktoText("できました"))[0], "ok")
        self.assertEqual([e for e in w.events[D] if e["type"] == "talkto_sent"][-1]["node"], self.job)

    def test_5_a_persons_turn_is_not_taken(self):
        w = self.w
        w.talk(L, "協力", "", node=self.job)
        w.status(L, "you", "どちらにしますか", need="decide")
        w.status(H, "done", "できた")
        self.assertEqual(self.n()["ball"]["kind"], "person")

    def test_5_hand_over(self):
        w = self.w
        self.assertEqual(w.talk(L, "協力", "", node=self.job, hand_over=True)[0], "delivered")
        self.assertEqual(self.n()["links"]["session"], H)
        w.status(H, "done", "できた")
        self.assertEqual(self.n()["state"], "done")         # its 担当 now: its 済み closes

    def test_5_joining_shares_nothing(self):
        w = self.w
        w.S.handle(w.me, {"op": "update", "id": self.top, "visibility": "lab"})
        w.talk(L, "協力", "", node=self.job)
        with mock.patch.object(w.S, "can_write", lambda n, u: False), self.assertRaises(PermissionError):
            w.S.handle("another", {"op": "join", "id": self.job, "session": A})
        self.assertEqual([e["owner"] for e in self.n()["joined"]], [w.me])

    def test_6_a_helper_does_not_close_what_others_hold(self):
        st, msg = self.cmd(H, cmd="done", id=self.job)
        self.assertEqual(st, "failed", msg)
        st, msg = self.cmd(D, cmd="done", id=self.job)          # nor another chat
        self.assertEqual(st, "failed", msg)
        self.assertEqual(self.n()["state"], "open")

    def test_6_a_childs_own_branch(self):
        w = self.w
        self.child(D)
        kid = w.split(L, "子の分")
        w.link(D, kid)
        w.status(D, "done", "できた")
        n = self.n(kid)
        self.assertEqual((n["state"], n["ball"]["kind"], n["ball"]["wait"]), ("open", "ai", "lead"))
        self.assertEqual(self.cmd(L, cmd="done", id=kid)[0], "ok")
        self.assertEqual(self.n(kid)["state"], "done")

    # --- what one who joined says after its 済み (監査, 2026-12-24) ---
    def helped(self):
        """別の担当 (A) holds a branch of its own, a 🙋 on it, and joined the job."""
        w = self.w
        own = w.split(A, "別の仕事", under=self.top)
        w.link(A, own)
        w.status(A, "you", "どちらにしますか", need="decide")
        B.create_link(L, A, forever=True)
        self.assertEqual(w.talk(L, "別の担当", "", node=self.job)[0], "delivered")
        return own

    def still_asks(self, own):
        n = self.n(own)
        self.assertEqual((n["state"], (n["ball"] or {}).get("kind")), ("open", "person"))

    def test_joined_a_the_same_done_again_closes_nothing(self):
        w, own = self.w, self.helped()
        w.status(A, "done", "見ました")
        self.assertEqual(self.n()["ball"].get("wait"), "lead")
        self.still_asks(own)
        B.save_task(A, dict(B.load_task(A), seen=True))         # its chat is opened
        B.save_task(A, dict(B.load_task(A), auto_stopped=True))
        self.still_asks(own)
        (sid, text), = self.nudges                              # told once where it stands
        self.assertEqual(sid, A)
        self.assertIn(own, text)

    def test_joined_b_a_word_of_thanks(self):
        w, own = self.w, self.helped()
        w.status(A, "done", "見ました")
        w.status(A, "working")
        self.still_asks(own)
        w.status(A, "done", "どういたしまして")
        self.still_asks(own)
        st, msg = self.cmd(A, cmd="done")                       # nor by a bare aiza-tree done
        self.assertEqual(st, "failed", msg)
        self.still_asks(own)
        self.assertEqual(len(self.nudges), 1)
        w.link(A, own)                                          # on its own again
        w.status(A, "done", "できた")
        self.assertEqual(self.n(own)["state"], "done")

    def test_joined_c_the_branch_closed_under_it(self):
        w, own = self.w, self.helped()
        w.status(A, "working")
        self.finish()
        w.status(A, "done", "見ました")
        self.still_asks(own)
        # opened again by hand: nobody waits for the one who was at work then
        w.S.handle(w.me, {"op": "update", "id": self.job, "state": "open"})
        self.assertFalse(w.S.joins_open(self.n()))
        w.status(A, "done", "もう一度")
        self.still_asks(own)
        self.assertTrue(self.n()["joined"][0]["gone_ts"])

    def test_joined_d_no_reply_to_the_other_asker(self):
        w, own = self.w, self.helped()
        nodes = lambda: list(w.S.load().values())
        self.assertEqual(B.tree_place_of(A, nodes())[0]["id"], self.job)
        w.status(A, "done", "見ました")
        self.assertEqual(B.tree_place_of(A, nodes()), (None, None))
        hid = "h" + "0" * 12
        w.S.handle(w.me, {"op": "update", "id": own, "links": {"session": A, "handoff": hid}})
        w.handoffs.append({"id": hid, "from": D, "to": A, "tracked": True, "node": own, "ts": 1})
        with mock.patch.object(B, "_handoff_reply_route", lambda h: {"way": "x"}):
            decl = {"state": "done", "text": "どういたしまして"}
            self.assertIsNone(B._handoff_reply_context(A, decl, w.now + 1))
            self.assertEqual(B._handoff_reply_context(A, dict(decl, node=own), w.now + 1)["branch"], own)

    def test_joined_naming_its_own_branch_goes_back_to_it(self):
        w, own = self.w, self.helped()
        w.status(A, "done", "見ました")
        B.save_task(A, {"state": "snooze", "text": "部品待ち", "ts": w.now, "node": own})
        self.assertEqual(self.n(own)["ball"]["kind"], "sleep")
        w.status(A, "done", "できた")
        self.assertEqual(self.n(own)["state"], "done")

    def test_joined_and_at_work_naming_its_own_branch(self):
        """Neither the words nor the 済み go to the one it joined; what it says next, unnamed, does."""
        w, own = self.w, self.helped()
        w.status(A, "working")
        say = lambda state, text, **kw: B.save_task(A, dict({"state": state, "text": text, "ts": w.now}, **kw))
        say("snooze", "自分の枝の話", node=own)
        self.assertEqual((self.n(own)["ball"]["kind"], self.n(own)["ball"]["text"]), ("sleep", "自分の枝の話"))
        self.assertNotIn("自分の枝の話", json.dumps(self.n(), ensure_ascii=False))
        say("snooze", "頼まれた枝の話")
        self.assertEqual(self.n()["joined"][0]["ball"]["text"], "頼まれた枝の話")
        self.assertEqual(self.n(own)["ball"]["text"], "自分の枝の話")
        say("done", "自分の枝は済み", node=own)
        self.assertEqual(self.n(own)["state"], "done")
        self.assertTrue(w.S.joins_open(self.n()))
        self.assertNotIn("自分の枝は済み", json.dumps(self.n(), ensure_ascii=False))

    def test_names_one_of_two_branches_it_holds(self):
        w = self.w
        k, j = w.split(A, "片方", under=self.top), w.split(A, "もう片方", under=self.top)
        w.link(A, k)
        w.link(A, j)
        self.assertEqual(B.tree_place_of(A, list(w.S.load().values()), k)[0]["id"], k)
        for _ in range(2):                  # the second: the same state again (its chat is opened)
            B.save_task(A, {"state": "done", "text": "できた", "ts": w.now, "node": k})
            self.assertEqual((self.n(k)["state"], self.n(j)["state"]), ("done", "open"))
        B.save_task(A, {"state": "snooze", "text": "待つ", "ts": w.now})
        self.assertEqual(self.n(j)["ball"]["kind"], "sleep")

    def test_names_one_it_holds_as_a_helper_is_a_report(self):
        w = self.w
        k, j = w.split(L, "協力の片方"), w.split(L, "協力のもう片方")
        w.link(H, k)
        w.link(H, j)
        B.save_task(H, {"state": "done", "text": "できた", "ts": w.now, "node": k})
        self.assertEqual((self.n(k)["state"], self.n(k)["ball"]["wait"]), ("open", "lead"))
        self.assertNotIn("reported", self.n(j))

    def test_taken_by_another_is_not_handed_over_to_it(self):
        w = self.w
        w.S.handle(w.me, {"op": "update", "id": self.job, "links": {"session": A}, "handed": True})
        self.child(D)
        w.S.handle(w.me, {"op": "take", "id": self.job, "session": D})
        self.assertNotIn("handed", self.n())
        w.status(D, "done", "できた")
        self.assertEqual((self.n()["state"], self.n()["ball"]["wait"]), ("open", "lead"))
        w.S.handle(w.me, {"op": "untake", "id": self.job})
        self.assertEqual((self.n()["links"]["session"], self.n().get("handed")), (A, True))

    def test_not_left_behind_while_others_work_on_it(self):
        w = self.w
        w.talk(L, "協力", "", node=self.job)
        b = w.split(L, "次の仕事", under=self.top)
        w.link(L, b)
        self.assertNotIn("left", self.n())
        w.status(H, "done", "できた")
        self.assertEqual(self.n()["ball"]["wait"], "lead")
        self.restart()
        self.assertNotIn("left", self.n())
        self.assertEqual(self.n()["ball"]["wait"], "lead")
        w.link(L, self.job)                 # looks at it, and goes on elsewhere again: still its turn there
        w.link(L, b)
        self.assertNotIn("left", self.n())
        self.assertEqual(self.n()["ball"]["wait"], "lead")
        w.S.handle(w.me, {"op": "update", "id": self.job, "state": "done"})
        w.S.handle(w.me, {"op": "update", "id": self.job, "state": "open", "ball": {"kind": "ai"}})
        nodes = w.S.load()
        nodes[self.job]["joined"][0]["gone_ts"] = 1
        w.S.save(nodes)
        self.restart()
        self.assertTrue(self.n().get("left"))       # nobody on it any more: as before

    def test_not_left_behind_when_opened_by_a_request(self):
        w = self.w
        self.finish()
        b = w.split(L, "次の仕事", under=self.top)
        w.link(L, b)
        w.talk(L, "協力", "", node=self.job)
        self.assertEqual(self.n()["state"], "open")
        self.restart()
        self.assertNotIn("left", self.n())

    def restart(self):
        nodes = self.w.S.load()
        self.w.S.migrate(nodes)
        self.w.S.save(nodes)

    def test_joined_a_persons_turn_on_a_branch_with_no_lead(self):
        w = self.w
        free = w.S.handle(w.me, {"op": "add", "parent": self.top, "title": "担当なし",
                                 "ball": {"kind": "person", "who": w.me, "text": "見て"}})["node"]["id"]
        w.S.handle(w.me, {"op": "join", "id": free, "session": A})
        self.assertEqual(self.n(free)["ball"]["text"], "見て")
        w.status(A, "done", "見ました")
        self.assertEqual((self.n(free)["ball"]["kind"], self.n(free)["ball"]["text"]), ("person", "見て"))
        # with nobody's turn on it: the reports are its owner's to check
        bare = w.S.handle(w.me, {"op": "add", "parent": self.top, "title": "担当も番もなし"})["node"]["id"]
        w.S.handle(w.me, {"op": "join", "id": bare, "session": D})
        self.assertEqual(self.n(bare)["ball"]["kind"], "ai")
        w.status(D, "done", "見ました")
        b = self.n(bare)["ball"]
        self.assertEqual((b["kind"], b["who"], b["need"], b["text"]), ("person", w.me, "check", w.S.JOINS_DONE_NO_LEAD))

    def test_joined_all_done_and_then_the_lead_is_archived(self):
        w = self.w
        w.talk(L, "協力", "", node=self.job)
        w.status(H, "done", "できた")
        self.assertEqual(self.n()["ball"]["wait"], "lead")
        w.archive(L)
        n = self.n()
        self.assertNotIn("session", n["links"])
        self.assertEqual({k: n["ball"].get(k) for k in ("kind", "who", "need", "text")},
                         {"kind": "person", "who": w.me, "need": "check", "text": w.S.JOINS_DONE_NO_LEAD})
        # one still at work: nobody's turn yet, the owner's once it is done; nobody joined: as before
        a, b = w.split(A, "働く人が居る", under=self.top), w.split(A, "ひとりの", under=self.top)
        w.link(A, a)
        w.S.handle(w.me, {"op": "join", "id": a, "session": D})
        w.link(A, b)
        w.archive(A)
        self.assertNotEqual((self.n(a)["ball"] or {}).get("kind"), "person")
        self.assertIsNone(self.n(b)["ball"])
        w.status(D, "done", "できた")
        self.assertEqual((self.n(a)["ball"]["kind"], self.n(a)["ball"]["text"]), ("person", w.S.JOINS_DONE_NO_LEAD))

    def test_joined_one_who_takes_it_over_is_its_lead(self):
        w = self.w
        w.S.handle(w.me, {"op": "join", "id": self.job, "session": A})
        w.S.handle(w.me, {"op": "take", "id": self.job, "session": A})
        self.assertNotIn("joined", self.n())
        w.status(A, "done", "できた")
        self.assertEqual(self.n()["state"], "done")

    def test_6_a_child_whose_parent_is_gone_is_on_its_own(self):
        w = self.w
        w.S.handle(w.me, {"op": "team_left", "session": H})
        self.child(D)
        kid = w.split(L, "子の分")
        w.link(D, kid)
        self.assertEqual(B.tree_worker(D), "child")
        w.archive(L)
        self.assertIsNone(B.tree_worker(D))
        w.status(D, "done", "できた")
        self.assertEqual(self.n(kid)["state"], "done")

    def test_6_a_child_with_helpers_is_a_child(self):
        w = self.w
        self.child(D)
        kid = w.split(L, "子の分")
        w.link(D, kid)
        w.S.save_teams(dict(w.S.load_teams(), **{f"{w.me}/{D}": {"lead": {"owner": w.me, "session": D},
                                                                "helpers": [{"owner": w.me, "session": A}]}}))
        self.assertEqual(B.tree_worker(D), "child")
        w.status(D, "done", "できた")
        self.assertEqual((self.n(kid)["state"], self.n(kid)["ball"]["wait"]), ("open", "lead"))

    # --- 7 ---
    def test_7_asked_on_a_closed_branch_opens_it(self):
        w = self.w
        self.finish()
        st, msg = w.talk(L, "協力", "もう少し", node=self.job)
        self.assertEqual(st, "delivered", msg)
        self.assertIn("開き直します", msg)
        self.assertEqual(self.n()["state"], "open")
        self.assertFalse(any("続き" in x["title"] for x in w.S.load().values()))
        w.status(H, "done", "できた")
        self.assertEqual((self.n()["state"], self.n()["ball"]["wait"]), ("open", "lead"))

    def test_7_link_opens_it(self):
        self.w.status(L, "done", "済んだ")
        self.finish()
        st, msg = self.cmd(L, cmd="link", id=self.job)
        self.assertEqual(st, "ok", msg)
        self.assertEqual(self.n()["state"], "open")
        self.assertNotEqual(self.n()["ball"]["kind"], "done")

    # --- 8 ---
    def test_8_link_with_prev(self):
        w = self.w
        for how, want in (("check", ("open", "person", "check")), ("keep", ("open", "ai", None)), ("done", ("done", "done", None))):
            a, b = w.split(L, f"前の{how}", under=self.top), w.split(L, f"次の{how}", under=self.top)
            w.link(L, a)
            st, msg = self.cmd(L, cmd="link", id=b, prev=how)
            self.assertEqual(st, "ok", msg)
            self.assertNotIn("aiza-tree prev", msg)
            n = self.n(a)
            self.assertEqual((n["state"], n["ball"]["kind"], n["ball"].get("need")), want, how)
            self.assertFalse(n.get("left"))

    def test_8_told_at_the_link_and_once_at_the_end_of_the_turn(self):
        w = self.w
        b = w.split(L, "次の仕事", under=self.top)
        st, msg = self.cmd(L, cmd="link", id=b)
        self.assertIn(f"「上のバー」({self.job})", msg)
        meta = B.load_meta(L)
        for _ in range(2):
            B.tree_turn_ended(L, meta, "you", 0, B.time.time())
        self.assertEqual(len(self.nudges), 1)
        self.assertIn(self.job, self.nudges[0][1])
        self.assertEqual(self.cmd(L, cmd="prev", id=self.job, how="done")[0], "ok")
        self.assertEqual(self.n()["state"], "done")
        self.assertEqual(self.cmd(D, cmd="prev", id=b, how="done")[0], "failed")       # not its branch

    def test_8_the_archive_tells_the_owner(self):
        self.w.archive(L)
        self.assertEqual(len(self.pushes), 1)
        self.assertNotIn("上のバー", self.pushes[0])           # no title on a lock screen
        said = self.w.events[L][-1]["text"]                    # nor in the chat: whom it is shared with
        self.assertIn("1 本", said)
        self.assertNotIn("上のバー", said)

    def test_8_a_branch_waiting_for_its_team_is_decided(self):
        self.w.status(L, "done", "済んだ")
        self.assertEqual(self.n()["ball"].get("wait"), "team")
        self.w.archive(L)
        self.assertEqual(self.pushes, [])

    def test_8_keep_leaves_a_persons_turn_and_done_says_so(self):
        w = self.w
        for state, kind in (("you", "person"), ("snooze", "sleep")):
            a, b = w.split(L, f"待つ{kind}", under=self.top), w.split(L, f"次の{kind}", under=self.top)
            w.link(L, a)
            w.status(L, state, "待ち", need="decide" if state == "you" else None)
            st, msg = self.cmd(L, cmd="link", id=b, prev="keep")
            self.assertEqual(st, "ok", msg)
            self.assertEqual((self.n(a)["ball"]["kind"], self.n(a)["ball"]["text"]), (kind, "待ち"))
            st, msg = self.cmd(L, cmd="prev", id=a, how="keep")
            self.assertEqual(self.n(a)["ball"]["kind"], kind)
            st, msg = self.cmd(L, cmd="prev", id=a, how="done")
            self.assertEqual("🙋" in msg, kind == "person", msg)
            self.assertEqual(self.n(a)["state"], "done")
        a, b = w.split(L, "聞いた", under=self.top), w.split(L, "その次", under=self.top)
        w.link(L, a)
        w.status(L, "you", "どちら", need="decide")
        self.assertIn("🙋", self.cmd(L, cmd="link", id=b, prev="done")[1])

    def test_8_a_box_title_stays_out(self):
        w = self.w
        w.session(M, "箱", "mail")
        with mock.patch.object(B, "spawn_kind_of", lambda s: "mail" if s == M else None):
            n = w.S.handle(w.me, {"op": "add", "title": "見積の返事", "links": {"session": M}, "parent": self.top})["node"]["id"]
            w.archive(M)
            b = w.split(D, "別の仕事", under=self.top)
            w.link(D, n)
            st, msg = self.cmd(D, cmd="link", id=b)
            B.tree_turn_ended(D, B.load_meta(D), "you", 0, B.time.time())
            w.link(D, n)
            w.archive(D)
        self.assertIn(n, msg)
        self.assertIn(n, self.nudges[-1][1])
        for text in (msg, self.nudges[-1][1], self.w.events[D][-1]["text"]):
            self.assertNotIn("見積", text)

    def test_8_an_archived_one_who_joined_is_not_waited_for(self):
        w = self.w
        w.talk(L, "協力", "", node=self.job)
        w.status(L, "snooze", "協力を待つ")
        w.S.handle(w.me, {"op": "team_left", "session": H})
        self.assertEqual(self.n()["ball"]["wait"], "lead")

    # --- 9 ---
    def test_9_work_without_a_branch_is_told_once(self):
        w, meta, now = self.w, B.load_meta(D), B.time.time()
        B.tree_turn_ended(D, meta, "you", now - 10, now + 10)
        self.assertEqual(self.nudges, [])                       # only answered
        w.events[D] = [{"type": "tool_diff", "ts": now, "tu": "t", "file": "a"}]
        for _ in range(2):
            B.tree_turn_ended(D, meta, "you", now - 10, now + 10)
        self.assertEqual(len(self.nudges), 1)
        self.assertIn("枝が無いまま", self.nudges[0][1])
        w.session(X, "寝る")
        B.tree_turn_ended(X, B.load_meta(X), "snooze", now - 10, now + 10)
        self.assertEqual(self.nudges[-1][0], X)
        w.events[H] = w.events[D]
        B.tree_turn_ended(H, B.load_meta(H), "you", now - 10, now + 10)      # a helper: its 担当's matter
        self.assertEqual(self.nudges[-1][0], X)

    # --- 10 ---
    def test_10_same_and_alike_titles(self):
        w = self.w
        st, msg = self.cmd(L, cmd="split", title="上の バー!", desc="x", under=self.top)
        self.assertEqual(st, "failed")
        self.assertIn(self.job, msg)
        st, msg = self.cmd(L, cmd="split", title="上のバーの色", desc="x", under=self.top)
        self.assertEqual(st, "ok")
        self.assertIn(self.job, msg)
        self.finish()
        st, msg = self.cmd(A, cmd="split", title="上のバー", desc="x", under=self.top)
        self.assertEqual(st, "failed")
        self.assertIn("reopen", msg)

    def test_10_a_box_title_is_not_shown(self):
        w = self.w
        w.session(M, "箱", "mail")
        with mock.patch.object(B, "spawn_kind_of", lambda s: "mail" if s == M else None):
            n = w.S.handle(w.me, {"op": "add", "title": "見積の返事を書く", "links": {"session": M}})["node"]
            st, msg = self.cmd(L, cmd="split", title="見積の返事を書いた", desc="x", under=self.top)
        self.assertEqual(st, "ok", msg)
        self.assertNotIn(n["id"], msg)

    def test_10_more_than_five_under_one(self):
        msgs = [self.cmd(L, cmd="split", title=t, desc="x", under=self.job)[1]
                for t in ("赤いペン", "地図", "音声入力", "予算表", "写真", "電源")]
        self.assertFalse(any("6 本" in m for m in msgs[:5]))
        self.assertIn("6 本", msgs[5])
        self.w.S.handle(self.w.me, {"op": "update", "id": self.job, "theme": True})
        self.assertNotIn("本になりました", self.cmd(L, cmd="split", title="別件", desc="x", under=self.job)[1])

    # --- the tree from before, the Email box ---
    def test_a_tree_from_before_reads_as_it_was(self):
        self.assertNotIn("joined", self.n())
        self.assertEqual(B.tree_place_of(L, list(self.w.S.load().values()))[0]["id"], self.job)
        self.w.S.handle(self.w.me, {"op": "team_left", "session": H})
        self.w.status(L, "done", "済んだ")
        self.assertEqual(self.n()["state"], "done")

    def test_a_joined_roots_chat_is_not_named_without_its_window(self):
        w = self.w
        for sid in (H, A):
            w.S.handle(w.me, {"op": "join", "id": self.job, "session": sid})
        with mock.patch.object(B, "session_locks", lambda *a, **kw: lambda sid, gone=None: sid == A):
            got = next(n for n in B.tree_list()["nodes"] if n["id"] == self.job)["joined"]
        self.assertEqual({e["session"]: e["label"] for e in got}, {H: "協力", A: B.LOCKED_NAME})

    def test_a_home_pcs_chat_asked_to_fix_gives_no_name_nor_words(self):
        """直しを頼む ties it to a branch another chat leads: neither the store (its history too), nor another
        chat's aiza-tree gets its name or words; the page only with the window open."""
        w, secret = self.w, "ひみつの名前"
        with mock.patch.dict(KINDS, home={"tmux_location": "ssh:home1", "preset": "claude-tui-home1"}):
            w.session(X, secret, "home")
        w.S.handle(w.me, {"op": "ball", "session": L, "ball": {"kind": "ai"}})
        nodes = w.S.load()
        nodes[self.job].setdefault("held", []).append({"owner": w.me, "session": X, "role": "lead", "from": 1, "to": 2})
        w.S.save(nodes)
        self.assertTrue(B.is_home(B.load_meta(X)))
        store = B.tree_call                                     # the World's, with what tree_call does before it
        p = mock.patch.object(B, "tree_call", lambda req: store(B._tree_home_bare(req)))
        p.start()
        self.addCleanup(p.stop)
        with mock.patch.object(B, "session_locks", lambda *a, **kw: lambda sid, gone=None: False), \
                mock.patch.object(B, "_home_window_open", lambda: False):
            self.assertTrue(B.tree_fix(self.job, X, "ここを直して", force=True)["ok"])
            self.assertEqual([e["session"] for e in self.n()["joined"]], [X])
            w.status(X, "snooze", "ひみつの文")
            page = json.dumps(B.tree_list(), ensure_ascii=False)
        self.assertEqual(self.n()["joined"][0]["ball"]["kind"], "sleep")
        with mock.patch.object(B, "_home_window_open", lambda: True):       # to a chat never
            st, said = self.cmd(L, cmd="show")
        self.assertIn(B.HOME_LABEL, said)
        w.S.handle(w.me, {"op": "team_left", "session": X})
        kept = Path(w.S.HISTORY).read_text() + json.dumps(w.S.load(), ensure_ascii=False)
        for text in (page, said, kept):
            self.assertNotIn("ひみつ", text)

    def test_a_joined_boxs_words_are_its_owners(self):
        w = self.w
        w.S.handle(w.me, {"op": "join", "id": self.job, "session": M})
        w.S.handle(w.me, {"op": "ball", "session": M, "ball": {"kind": "ai", "text": "相手の名前"}, "private": True})
        self.assertEqual(w.S.redact_for(self.n(), w.me)["joined"][0]["ball"]["text"], "相手の名前")
        self.assertNotIn("相手の名前", json.dumps(w.S.redact_for(self.n(), "another"), ensure_ascii=False))
        self.assertNotIn("相手の名前", json.dumps(self.n().get("ball"), ensure_ascii=False))
        self.assertNotIn("相手の名前", Path(w.S.HISTORY).read_text())


class CliTest(unittest.TestCase):
    def mod(self, name):
        loader = importlib.machinery.SourceFileLoader(name.replace("-", "_") + "_cli", str(ROOT / "bin" / name))
        m = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        with mock.patch("sys.dont_write_bytecode", True):
            loader.exec_module(m)
        return m

    def test_talkto(self):
        p = self.mod("talkto").parse
        node = "n0123456789ab"
        self.assertEqual(p(["--to", "x", "--node", node, "--review", "見て"])[-1], "review")
        self.assertEqual(p(["--hand-over", "--to", "x", "--node", node])[-1], "hand_over")
        with mock.patch("sys.stderr"):
            self.assertEqual(p(["--to", "x", "--review", "見て"]), 2)
            self.assertEqual(p(["--to", "x", "--node", node, "--review", "--hand-over"]), 2)

    def test_spawn(self):
        p = self.mod("aiza-spawn").parse
        self.assertEqual(p(["--kind", "devbox", "--label", "x", "--node", "n0123456789ab"]),
                         {"op": "new", "kind": "devbox", "label": "x", "node": "n0123456789ab"})
        with self.assertRaises(ValueError):
            p(["--kind", "devbox", "--label", "x"])


if __name__ == "__main__":
    unittest.main()
