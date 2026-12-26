"""木を仕組みで育てる (aiza-tree-grow, 2026-12-06, the user and the aiza 担当): the tree grows by itself
instead of by more prompts to the sessions.
G1: a child made by aiza-tree split (or the page's 枝を作る under a branch a session holds) is that
session's 予定 (links.plan), not its 担当; linking it makes it the 担当 and the plan goes.
G4: an open branch nobody is on is not closed but marked "later" (the page folds it under 予定 N 件):
no 担当 / 予定 session, theirs done / archived / gone, or 14 days with nothing.
G2/F1〜F5: the user's own words from the page (only those). Since 2026-12-24 (決まり 1・2) they make no branch and
no tree: only when the session's branch is closed are they judged, by their own small model -- the same work
opens it again, going back to another open branch around ties the session to that, else its AI is told once.
The Email box's sessions keep their own way (a branch 「新着の仕事」). Short answers and the same text twice are not judged.
G5: a tree put together from past work (会議の準備): aiza-tree split --source <session> names the session the
work was done in (links.source: shown, never held), --done makes it done, --plan nobody's 予定.
G6: a 協力's answer to whoever asked goes on the request's branch it is on (no branch of its own, the
branch not relinked, nor closed by what the answer says: 決まり 6).

    python3 -m unittest test_tree_grow -v
"""
import tempfile
import unittest
import unittest.mock

from test_shared_search import B
from test_tree_store import load as load_store
import test_tree_node_handoff as H

S1, S2 = "aaaaaaaaaa01", "aaaaaaaaaa02"


class StorePlanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.S = load_store(self.tmp.name)
        self.S.in_lab = lambda u: u in {"alice"}
        self.S.notify_members = lambda *a: None

    def test_a_plan_until_linked(self):
        top = self.S.handle("alice", {"op": "add", "title": "研究", "links": {"session": S1}})["node"]
        kid = self.S.handle("alice", {"op": "add", "parent": top["id"], "title": "予定", "links": {"plan": S1}})["node"]
        self.assertEqual((kid["links"], kid["plan_owner"]), ({"plan": S1}, "alice"))
        self.assertNotIn("session_owner", kid)
        # its session still says where it is (the plan is no 担当): top keeps the ball
        self.S.handle("alice", {"op": "ball", "session": S1, "ball": {"kind": "person", "text": "見て"}})
        nodes = {n["id"]: n for n in self.S.handle("alice", {"op": "list"})["nodes"]}
        self.assertIsNone(nodes[kid["id"]].get("ball"))
        self.assertTrue(any((n.get("ball") or {}).get("text") == "見て" and n["id"] != kid["id"] for n in nodes.values()))
        # linked: the 担当, the plan gone
        n = self.S.handle("alice", {"op": "update", "id": kid["id"], "relink": True,
                                    "links": {"plan": S1, "session": S1}, "ball": {"kind": "ai"}})["node"]
        self.assertEqual(n["links"], {"session": S1})
        self.assertIsNone(n.get("plan_owner"))
        with self.assertRaises(ValueError):
            self.S.handle("alice", {"op": "add", "title": "x", "links": {"plan": "../x"}})


    def test_the_theme_mark(self):
        """テーマの印 (the deployment notes): a bool, the writer's; not on a root or その他; it stays when the
        theme closes (settle) and is opened again by a new branch under it."""
        top = self.S.handle("alice", {"op": "add", "title": "研究"})["node"]
        th = self.S.handle("alice", {"op": "add", "parent": top["id"], "title": "🔌 回路"})["node"]
        self.assertTrue(self.S.handle("alice", {"op": "update", "id": th["id"], "theme": True})["node"]["theme"])
        for bad in ({"id": th["id"], "theme": "yes"}, {"id": top["id"], "theme": True}):
            with self.assertRaises(ValueError):
                self.S.handle("alice", dict(bad, op="update"))
        kid = self.S.handle("alice", {"op": "add", "parent": th["id"], "title": "a"})["node"]
        self.S.handle("alice", {"op": "update", "id": kid["id"], "state": "done"})
        nodes = {n["id"]: n for n in self.S.handle("alice", {"op": "list"})["nodes"]}
        self.assertEqual((nodes[th["id"]]["state"], nodes[th["id"]]["theme"]), ("done", True))
        self.S.handle("alice", {"op": "add", "parent": th["id"], "title": "b"})
        nodes = {n["id"]: n for n in self.S.handle("alice", {"op": "list"})["nodes"]}
        self.assertEqual(nodes[th["id"]]["state"], "open")
        self.assertFalse(self.S.handle("alice", {"op": "update", "id": th["id"], "theme": False})["node"]["theme"])


class SplitPlanTest(unittest.TestCase):
    def setUp(self):
        self.me = B.getpass.getuser()
        self.nodes = [{"id": "n0000000000a1", "title": "研究", "owner": self.me, "links": {"session": S1}, "linked_ts": 1}]
        self.calls = []

        def tree(req):
            self.calls.append(req)
            if req["op"] == "list":
                return {"ok": True, "nodes": self.nodes, "teams": []}
            return {"ok": True, "node": {"id": "n0000000000b1", "title": req.get("title"), "links": req.get("links") or {}}}
        for k, v in {"tree_call": tree, "load_meta": lambda sid: {"id": sid, "label": "x"}, "load_task": lambda sid: None}.items():
            p = unittest.mock.patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)

    def test_split_makes_a_plan_of_this_session(self):
        st, msg = B._tree_from_session(S1, {"cmd": "split", "desc": "試しの説明", "title": "部品を選ぶ"})
        self.assertEqual(st, "ok", msg)
        add = [c for c in self.calls if c["op"] == "add"][-1]
        self.assertEqual((add["parent"], add["links"]), ("n0000000000a1", {"plan": S1}))
        self.assertIn("予定", msg)
        self.assertIn("aiza-tree link n0000000000b1", msg)

    def test_the_pages_add_under_a_held_branch(self):
        self.assertEqual(B.tree_plan_links("n0000000000a1", self.nodes), {"plan": S1})
        self.nodes[0]["owner"] = "someone-else"
        self.assertEqual(B.tree_plan_links("n0000000000a1", self.nodes), {})
        self.assertEqual(B.tree_plan_links("n00000000000f", self.nodes), {})


class SourceTest(SplitPlanTest):
    """G5."""
    def test_cli(self):
        from test_issues import load, ROOT
        T = load("aiza_tree_cli_g5", ROOT / "bin" / "aiza-tree")
        D = ["--desc", "何を・なぜ・済みの条件"]
        self.assertEqual(T.split_req(D + ["--under", "n0000000000a1", "--source", S2, "--done", "回路図", "を描いた"]),
                         {"cmd": "split", "title": "回路図 を描いた", "under": "n0000000000a1", "source": S2, "done": True,
                          "desc": "何を・なぜ・済みの条件"})
        self.assertEqual(T.split_req(["部品", "--plan", "--source=" + S2, "--desc=説明"]),
                         {"cmd": "split", "title": "部品", "source": S2, "plan": True, "desc": "説明"})
        self.assertEqual(T.split_req(D + ["題"]), {"cmd": "split", "title": "題", "desc": "何を・なぜ・済みの条件"})
        # without --desc: the backend decides (refused but from the Email box, 2026-12-15)
        self.assertEqual(T.split_req(["題"]), {"cmd": "split", "title": "題"})
        self.assertIsNone(T.split_req(["--desc", "  ", "題"]))
        self.assertIsNone(T.split_req(["--desc", "x" * 10001, "題"]))
        with unittest.mock.patch("sys.stderr"):
            for bad in (["--source", "../x", "t"], ["--done", "--plan", "t"], ["--done"], ["--source"]):
                self.assertIsNone(T.split_req(bad), bad)

    def test_done_from_a_past_session(self):
        st, msg = B._tree_from_session(S1, {"cmd": "split", "desc": "試しの説明", "under": "n0000000000a1", "title": "回路図を描いた", "source": S2, "done": True})
        self.assertEqual(st, "ok", msg)
        add, upd = [c for c in self.calls if c["op"] in ("add", "update")]
        self.assertEqual(add["links"], {"source": S2})               # not held, no plan
        self.assertEqual((upd["id"], upd["state"]), ("n0000000000b1", "done"))
        self.assertIn("済み", msg)

    def test_a_plan_of_nobody(self):
        st, msg = B._tree_from_session(S1, {"cmd": "split", "desc": "試しの説明", "title": "次の実験", "plan": True, "source": S2})
        self.assertEqual([c["links"] for c in self.calls if c["op"] == "add"], [{"source": S2}])
        self.assertEqual([c for c in self.calls if c["op"] == "update"], [])

    def test_an_unknown_source(self):
        with unittest.mock.patch.object(B, "load_meta", lambda sid: None if sid == S2 else {"id": sid}):
            st, msg = B._tree_from_session(S1, {"cmd": "split", "desc": "試しの説明", "title": "x", "source": S2})
        self.assertEqual(st, "failed")
        self.assertEqual([c for c in self.calls if c["op"] == "add"], [])

    def test_store_keeps_it_unheld(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        St = load_store(tmp.name)
        St.in_lab = lambda u: True
        St.notify_members = lambda *a: None
        top = St.handle("alice", {"op": "add", "title": "今の", "links": {"session": S2}})["node"]
        n = St.handle("alice", {"op": "add", "title": "前の", "links": {"source": S2}})["node"]
        self.assertEqual((n["links"], n["source_owner"]), ({"source": S2}, "alice"))
        St.handle("alice", {"op": "ball", "session": S2, "ball": {"kind": "person", "text": "見て"}})
        nodes = {x["id"]: x for x in St.handle("alice", {"op": "list"})["nodes"]}
        self.assertEqual(nodes[top["id"]]["ball"]["text"], "見て")   # its place did not move
        self.assertIsNone(nodes[n["id"]].get("ball"))


class ReleaseTest(unittest.TestCase):
    """2026-12-06, the 担当: an その他 stayed 🤖 on a session deleted a week before. A session deleted or
    archived lets its open branches go (nobody's: G4 folds them), its その他 too; an その他 is done by its ID."""
    def setUp(self):
        self.me = B.getpass.getuser()
        self.metas = {S1: {"id": S1}, S2: {"id": S2, "archived": True}}
        self.nodes = [
            {"id": "n0000000000a1", "title": "親", "owner": self.me, "state": "open", "links": {}},
            {"id": "n0000000000a2", "parent": "n0000000000a1", "title": "その他", "rest": True, "owner": self.me, "state": "open",
             "links": {"session": "aaaaaaaaaa09"}, "ball": {"kind": "ai"}},                      # gone
            {"id": "n0000000000a3", "parent": "n0000000000a1", "title": "枝", "owner": self.me, "state": "open",
             "links": {"session": S2, "handoff": "h000000000001"}, "ball": {"kind": "person"}},   # archived
            {"id": "n0000000000a4", "parent": "n0000000000a1", "title": "動いている", "owner": self.me, "state": "open",
             "links": {"session": S1}},
            {"id": "n0000000000a5", "title": "済んだ", "owner": self.me, "state": "done", "links": {"session": "aaaaaaaaaa09"}},
            {"id": "n0000000000a6", "title": "人の", "owner": "other", "state": "open", "links": {"session": "aaaaaaaaaa09"}}]
        self.calls = []

        def tree(req):
            self.calls.append(req)
            return {"ok": True, "nodes": self.nodes, "teams": []} if req["op"] == "list" else {"ok": True, "node": {}}
        for k, v in {"tree_call": tree, "load_meta": lambda sid: self.metas.get(sid), "load_task": lambda sid: None}.items():
            p = unittest.mock.patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)

    def test_gone_and_archived_let_go(self):
        self.assertEqual(B.tree_release(), ["n0000000000a2", "n0000000000a3"])
        ups = [c for c in self.calls if c["op"] == "update"]
        self.assertEqual([(u["id"], u["links"], u["ball"]) for u in ups], [("n0000000000a2", {}, None), ("n0000000000a3", {}, None)])
        self.calls.clear()
        self.assertEqual(B.tree_release({S1}), ["n0000000000a4"])         # named (as it is archived or deleted)

    def test_an_others_rest_by_its_id(self):
        st, msg = B._tree_from_session(S1, {"cmd": "done", "id": "n0000000000a2"})
        self.assertEqual(st, "ok", msg)
        self.assertEqual([c for c in self.calls if c["op"] == "update"], [{"op": "update", "id": "n0000000000a2", "state": "done"}])

    def test_a_rest_nobody_holds_is_a_plan(self):
        self.nodes[1]["links"] = {}
        B.tree_later(self.nodes, self.me)
        self.assertTrue(self.nodes[1].get("later"))


class LaterTest(unittest.TestCase):
    def setUp(self):
        self.me = "me"
        self.now = 10_000_000
        self.metas = {S1: {"id": S1}, S2: {"id": S2, "archived": True}}
        self.tasks = {S1: {"state": "you"}}
        for k, v in {"load_meta": lambda sid: self.metas.get(sid), "load_task": lambda sid: self.tasks.get(sid)}.items():
            p = unittest.mock.patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)

    def node(self, i, parent="n000000000000", **kw):
        return dict({"id": f"n00000000000{i}", "parent": parent, "title": i, "owner": "me", "state": "open",
                     "links": {}, "updated_ts": self.now - 60}, **kw)

    def later(self, nodes):
        B.tree_later(nodes, self.me, self.now)
        return {n["id"][-1]: (bool(n.get("later")), bool(n.get("planned"))) for n in nodes}

    def test_who_is_on_it(self):
        nodes = [self.node("0", parent=None),                                         # a root: never
                 self.node("1"),                                                       # nobody
                 self.node("2", links={"session": S1}, session_owner="me"),            # its 担当 works
                 self.node("3", links={"plan": S1}, plan_owner="me"),                  # a plan of a working one
                 self.node("4", links={"session": S2}, session_owner="me"),            # its 担当 archived
                 self.node("5", links={"session": "aaaaaaaaaa09"}, session_owner="me"),   # gone
                 self.node("6", links={"session": S1}, session_owner="me", updated_ts=self.now - 15 * 86400),  # idle
                 self.node("7", links={"session": S1}, session_owner="me", left=True),   # 置き去り
                 self.node("8", state="done"),                                         # closed: not a plan
                 self.node("9", links={"issue": "o/r#1"}),                             # GitHub's
                 self.node("a", kind="issue"),                                         # 論点
                 self.node("b", rest=True, links={"session": S1}, session_owner="me")]   # その他 held
        got = self.later(nodes)
        self.assertEqual({k for k, v in got.items() if v[0]}, {"1", "4", "5", "6", "7"})
        self.assertEqual({k for k, v in got.items() if v[1]}, {"3"})
        self.tasks[S1] = {"state": "done"}
        for n in nodes:
            n.pop("later", None)
        self.assertTrue(self.later(nodes)["3"][0])           # the plan's session done
        # someone else's session: only nobody / idle
        x = self.node("c", links={"session": "aaaaaaaaaa09"}, session_owner="other")
        self.assertFalse(self.later([x])["c"][0])

    def test_a_parent_with_live_work_below_stays(self):
        nodes = [self.node("1"), self.node("2", parent="n000000000001", links={"session": S1}, session_owner="me"),
                 self.node("3", parent="n000000000001", state="done")]
        self.assertEqual(self.later(nodes)["1"], (False, False))
        nodes[1]["links"] = {}
        self.assertEqual(self.later(nodes)["1"], (True, False))


class ReplyOnRequestBranchTest(unittest.TestCase):
    """G6, on the --node test's world: the receiver RECV is on the request's branch NODE from SENDER."""
    tearDown = H.BackendNodeHandoffTest.tearDown
    talk = H.BackendNodeHandoffTest.talk

    def setUp(self):
        H.BackendNodeHandoffTest.setUp(self)
        self.talk("この直しを頼みます")
        self.nodes[0]["links"] = {"session": H.RECV, "handoff": self.handoffs[0]["id"]}
        self.sent.clear()
        self.calls.clear()

    def reply(self, text, to="担当"):
        t = B.TalktoText(text)
        t.to, t.all, t.node = to, False, None
        return B._relay_to_partner(H.RECV, t)

    def test_the_answer_goes_on_the_request_branch(self):
        status, msg = self.reply("直しました")
        self.assertEqual(status, "delivered", msg)
        h = self.handoffs[-1]
        self.assertEqual((h["from"], h["to"], h["branch"], h.get("reply"), h["tracked"]), (H.RECV, H.SENDER, H.NODE, True, True))
        self.assertNotIn("node", h)
        self.assertEqual(self.tied, [self.handoffs[0]])        # not relinked to the asker
        self.assertEqual([c for c in self.calls if c["op"] == "update"], [])

    def test_to_someone_else_it_is_as_before(self):
        self.reply("ついでに", to="ほか")
        self.assertNotIn("reply", self.handoffs[-1])

    def test_an_audits_result_closes_nothing(self):
        """決まり 6: only its 担当 and the user close a branch."""
        self.nodes[0]["title"] = "漏洩対策の監査"
        self.reply("監査の結果: 可。条件なし")
        self.assertEqual([c for c in self.calls if c["op"] == "update"], [])

    def test_an_answer_naming_the_request_branch_is_a_reply(self):
        """2026-12-06: the 協力 answered with --node <its request branch> and the asker was tied to it."""
        t = B.TalktoText("終わりました")
        t.to, t.all, t.node = "担当", False, H.NODE
        status, msg = B._relay_to_partner(H.RECV, t)
        self.assertEqual(status, "delivered", msg)
        h = self.handoffs[-1]
        self.assertEqual((h["to"], h.get("reply"), h["branch"]), (H.SENDER, True, H.NODE))
        self.assertNotIn("node", h)
        self.assertEqual(self.tied, [self.handoffs[0]])        # the asker not tied
        self.assertNotIn("依頼の枝", self.sent[-1][1])
        self.assertNotIn(B.CONTACT_NOTE, self.sent[-1][1])


class GrowTest(unittest.TestCase):
    def setUp(self):
        self.me = B.getpass.getuser()
        self.now = B.time.time()
        self.metas = {S1: {"id": S1, "label": "作業", "tmux_location": "container", "preset": "claude-tui"}}
        self.events = [{"type": "user_message", "text": "a"}]
        self.answer = {"verdict": "new", "parent": None, "title": "部品の発注"}
        self.calls, self.asked, self.told = [], [], []
        self.nodes = [
            {"id": "n0000000000r1", "parent": None, "title": "研究", "owner": self.me, "state": "open", "links": {}},
            {"id": "n0000000000b1", "parent": "n0000000000r1", "title": "基板", "owner": self.me, "state": "open", "links": {}},
            {"id": "n0000000000c1", "parent": "n0000000000b1", "title": "回路図を描く", "owner": self.me, "state": "open",
             "links": {"session": S1}, "linked_ts": 5, "ball": {"kind": "ai", "text": "回路図を直している"}, "updated_ts": self.now - 60},
            {"id": "n0000000000c2", "parent": "n0000000000b1", "title": "部品表", "owner": self.me, "state": "open", "links": {}},
            {"id": "n0000000000x1", "parent": None, "title": "別の木", "owner": self.me, "state": "open", "links": {}}]

        def tree(req):
            self.calls.append(req)
            if req["op"] == "list":
                return {"ok": True, "nodes": self.nodes, "teams": []}
            return {"ok": True, "node": {"id": "n0000000000f1"}}

        def claude(system, text, schema, model=None, timeout=None, host=False):
            self.asked.append((system, text, model, host))
            return self.answer
        for k, v in {"tree_call": tree, "load_meta": lambda sid: self.metas.get(sid), "load_task": lambda sid: {"text": "回路図を直した"},
                     "_issue_claude": claude, "events_page": lambda sid, limit=50: (self.events, False),
                     "spawn_parent_of": lambda sid: None, "_tree_grow_log": lambda *a: None,
                     "tree_closed_note": lambda sid, m, r, looked=False: self.told.append((sid, r)),
                     "_tree_grow_seen": {}, "_tree_grow_last": {}}.items():
            p = unittest.mock.patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)

    def close(self, ago=3600):
        self.nodes[2].update(state="done", ball={"kind": "done"}, updated_ts=self.now - ago)
        return self.nodes[2]

    def grow(self, text="次は部品を発注したい"):
        B._tree_grow_seen.clear()
        return B.tree_grow(S1, text, self.now)

    def adds(self):
        return [c for c in self.calls if c["op"] in ("add", "update")]

    def test_new_work_makes_no_branch(self):
        """決まり 1・2: on an open branch the words are not even judged; on a closed one the AI alone is told."""
        self.assertIsNone(self.grow())
        self.assertEqual(self.asked, [])
        self.close()
        self.assertEqual(self.grow(), "kept")
        system, text, model, host = self.asked[0]
        self.assertEqual(model, "haiku")
        self.assertIn("題: 回路図を描く(済んで閉じている)", text)
        self.assertIn("0. 基板〔今の枝の親〕\n1. 研究〔根〕\n2. 部品表〔兄弟〕", text)   # F1: ancestors and their open children
        self.assertNotIn("別の木", text)
        self.assertIn("次は部品を発注したい", text)
        self.assertEqual(self.adds(), [])
        self.assertEqual([(sid, r["closed"], r["parent"]) for sid, r in self.told], [(S1, "n0000000000c1", "n0000000000b1")])

    def test_the_status_line_may_point_at_a_branch(self):
        got = B.parse_task_line("終わりました。\n状態: 済み — 枝 n0123456789ab: 部品を発注した")
        self.assertEqual((got["state"], got["node"], got["text"]), ("done", "n0123456789ab", "部品を発注した"))
        got = B.parse_task_line("状態: 要判断 — 枝 n0123456789ab：どちらにしますか")
        self.assertEqual((got["node"], got["text"]), ("n0123456789ab", "どちらにしますか"))
        got = B.parse_task_line("状態: 済み — 枝 nXYZ: x")          # not an id: text as it is
        self.assertNotIn("node", got)
        self.assertEqual(got["text"], "枝 nXYZ: x")
        self.assertNotIn("node", B.parse_task_line("状態: 済み — 終わり"))

    def test_the_email_boxs_branches_are_no_candidates(self):
        """漏洩対策 12-06: titles of branches an Email box session holds or held stay out of the devbox's model."""
        self.metas["aaaaaaaaaa09"] = {"id": "aaaaaaaaaa09", "preset": "mail-tui"}
        self.nodes[3]["links"] = {"session": "aaaaaaaaaa09"}
        self.nodes.append({"id": "n0000000000c3", "parent": "n0000000000b1", "title": "メールの題", "owner": self.me,
                           "state": "open", "links": {}, "held": [{"session": "aaaaaaaaaa08", "kind": "mail-tui"}]})
        self.close()
        self.grow()
        text = self.asked[0][1]
        self.assertNotIn("部品表", text)
        self.assertNotIn("メールの題", text)
        self.assertIn("基板〔今の枝の親〕", text)

    def test_back_to_another_open_branch(self):
        """The user goes back to work on a branch around it (the evaluation, 2026-12-06): relinked, not a new one;
        not when someone else works on it or it has open children."""
        self.close()
        self.answer = {"verdict": "back", "parent": 2, "title": "部品表"}           # 2: 部品表〔兄弟〕
        self.assertEqual(self.grow("部品表の数を直して"), "back")
        (u,) = self.adds()
        self.assertEqual((u["op"], u["id"], u["links"]["session"], u["relink"]), ("update", "n0000000000c2", S1, True))
        self.calls.clear()
        self.nodes[3]["links"] = {"session": "aaaaaaaaaa07"}
        self.metas["aaaaaaaaaa07"] = {"id": "aaaaaaaaaa07"}
        self.assertEqual(self.grow("部品表をもう一度"), "kept")                       # someone else's: as unsure
        self.nodes[3]["links"] = {}
        self.answer = {"verdict": "back", "parent": 9, "title": "x"}                 # none of them
        self.assertEqual(self.grow("回路図に戻る話"), "kept")
        self.assertEqual(self.adds(), [])

    def test_same_unsure_and_no_answer_keep_it(self):
        self.close()
        for a in ({"verdict": "unsure", "title": "x"}, None):
            self.answer = a
            self.assertEqual(self.grow(f"もっと {a}"), "kept")
        self.assertEqual(self.adds(), [])

    def test_not_judged(self):
        self.close()
        for t in ("確認しました", "良いです。", "はい", "OK", "/compact", "!ls"):
            self.assertIsNone(self.grow(t), t)                    # F5
        self.assertEqual(self.grow("部品を発注したい"), "kept")
        self.assertIsNone(self.grow("部品を発注したい"))           # the same text again
        B._tree_grow_last.clear()
        B._tree_grow_seen[S1] = self.now
        self.assertIsNone(B.tree_grow(S1, "もう1つの話", self.now + 10))   # within a minute
        with unittest.mock.patch.object(B, "TREE_GROW_ROOT_HOST", False):
            self.metas[S1]["tmux_location"] = "root"
            self.assertIsNone(self.grow("root のセッション"))       # turned off: not judged
            self.metas[S1]["tmux_location"] = "host"
            self.assertIsNone(self.grow("host のセッション"))
        with unittest.mock.patch.object(B, "TREE_GROW_ROOT_HOST", True):    # after the audit
            for loc in ("root", "host"):
                self.metas[S1]["tmux_location"] = loc
                self.assertEqual(self.grow(f"{loc} の新しい仕事"), "kept", loc)
        self.assertEqual([h for _, _, _, h in self.asked], [False, True, True])   # root's, the host's: the host's Claude
        self.asked.clear()
        self.metas[S1]["tmux_location"] = "ssh:pc1"
        self.assertEqual(self.grow("ssh の機械のセッション"), "kept")   # ssh: 監査 可 12-06
        self.assertEqual(len(self.asked), 1)

    def test_closed_branch(self):
        c = self.close()
        self.answer = {"verdict": "same", "title": "回路図の直し"}
        self.assertEqual(self.grow("回路図のここも直して"), "reopened")   # F3: as the user's ↺
        (u,) = self.adds()
        self.assertEqual((u["op"], u["id"], u["state"], u["links"]["session"]), ("update", c["id"], "open", S1))
        self.calls.clear()
        self.close(30 * 86400)                                             # however long ago: the same branch (決まり 7)
        self.assertEqual(self.grow("回路図のここも"), "reopened")
        self.assertEqual([(u["op"], u["id"]) for u in self.adds()], [("update", c["id"])])

    def test_a_first_request_makes_no_tree(self):
        self.nodes[2]["links"] = {}
        self.assertIsNone(self.grow("ロボットの歩行を調べて"))
        self.assertEqual((self.adds(), self.asked), ([], []))

    def test_host_claude(self):
        calls = []
        with unittest.mock.patch.object(B, "_issue_claude", self.saved_issue_claude), \
             unittest.mock.patch.object(B.subprocess, "run", lambda cmd, **kw: calls.append((cmd, kw)) or unittest.mock.Mock(stdout="{}")), \
             unittest.mock.patch.object(B, "HOST_CLAUDE_BIN", "/nonexistent/claude"):
            self.assertIsNone(B._issue_claude("s", "t", {}, host=True))          # no host Claude: not judged
            self.assertEqual(calls, [])
            with unittest.mock.patch.object(B.os, "access", lambda p, m: True):
                B._issue_claude("s", "文", {}, host=True)
                B._issue_claude("s", "文", {})
        (h, hk), (d, dk) = calls
        self.assertEqual(h[0], "/nonexistent/claude")
        self.assertEqual(d[:5], ["sandbox", "--stdin", "exec", "--", "claude"])
        for cmd, kw in calls:
            self.assertNotIn("文", " ".join(cmd))                             # the words go by stdin only
            self.assertEqual(kw["input"], "文")

    saved_issue_claude = staticmethod(B._issue_claude)

    def test_short(self):
        for t in ("確認しました", "良いです", "お願いします。", "ok", "それでお願いします", "はい!"):
            self.assertTrue(B.tree_grow_short(t), t)
        for t in ("確認しましたが、ここが違います", "次は配線を"):
            self.assertFalse(B.tree_grow_short(t), t)


class LoginGrowSuppressionTest(unittest.TestCase):
    """Synthetic device-login screens must not reach title, classifier, or tracking code."""
    SCREEN = ("Synthetic sign-in page\nVisit https://auth.example.invalid/device\n"
              "Enter code SYNTHETIC-7Q4M\nDo not share this code")

    def test_all_trusted_login_presets_are_suppressed_with_or_without_a_tree(self):
        presets = {preset for preset, _label in (*B.CLAUDE_LOGIN_SCOPES.values(), *B.CODEX_LOGIN_SCOPES.values())}
        self.assertTrue(presets)
        for preset in sorted(presets):
            for existing_tree in (False, True):
                meta = {"id": S1, "preset": preset}
                if existing_tree:
                    meta["synthetic_tree"] = {"title": "合成の既存木"}
                with self.subTest(preset=preset, existing_tree=existing_tree):
                    calls = []
                    tree_lookup = unittest.mock.Mock(return_value=meta.get("synthetic_tree"))
                    with unittest.mock.patch.object(B, "load_meta", lambda sid, m=meta: m), \
                         unittest.mock.patch.object(B, "tree_call", lambda req: calls.append(("tree", req))), \
                         unittest.mock.patch.object(B, "_issue_claude", lambda *a, **k: calls.append(("classifier", a, k))), \
                         unittest.mock.patch.object(B, "_tree_grow_mail_judge", lambda text: calls.append(("mail", text))), \
                         unittest.mock.patch.object(B, "_tree_grow_log", lambda *a: calls.append(("log", a))), \
                         unittest.mock.patch.object(B, "tree_node_of_session", tree_lookup), \
                         unittest.mock.patch.object(B, "_tree_grow_last", {}), \
                         unittest.mock.patch.object(B, "_tree_grow_seen", {}):
                        self.assertIsNone(B.tree_grow(S1, self.SCREEN))
                        self.assertEqual(B._tree_grow_last, {})
                        self.assertEqual(B._tree_grow_seen, {})
                    self.assertEqual(calls, [])
                    tree_lookup.assert_not_called()

    def test_soon_does_not_schedule_or_inspect_a_login_screen(self):
        presets = {preset for preset, _label in (*B.CLAUDE_LOGIN_SCOPES.values(), *B.CODEX_LOGIN_SCOPES.values())}
        for preset in sorted(presets):
            with self.subTest(preset=preset), \
                 unittest.mock.patch.object(B, "load_meta", return_value={"id": S1, "preset": preset}), \
                 unittest.mock.patch.object(B.os.path, "exists", return_value=True), \
                 unittest.mock.patch.object(B.threading, "Thread", side_effect=AssertionError("input scheduled")):
                B.tree_grow_soon(S1, self.SCREEN)

    def test_ordinary_chat_still_schedules_the_same_input(self):
        screen = "通常の合成チャット本文"
        with unittest.mock.patch.object(B, "load_meta", return_value={"id": S1, "preset": "claude-tui"}), \
             unittest.mock.patch.object(B.os.path, "exists", return_value=True), \
             unittest.mock.patch.object(B.threading, "Thread") as thread:
            B.tree_grow_soon(S1, screen)
        thread.assert_called_once_with(target=B._tree_grow_safe, args=(S1, screen), daemon=True)
        thread.return_value.start.assert_called_once_with()


class MailGrowTest(GrowTest):
    def test_back_to_another_open_branch(self):
        pass                    # no candidates in the box

    """The Email box's sessions: judged in the box, one word out, the fixed title, the same parent."""
    def setUp(self):
        super().setUp()
        self.metas[S1] = {"id": S1, "label": "メール", "preset": "mail-tui"}
        self.runs = []
        self.out = "box-ai-ro: noise\nnew\n"

        def run(cmd, input=None, **kw):
            self.runs.append((cmd, input))
            return unittest.mock.Mock(stdout=self.out, returncode=0)
        for k, v in {"MAILBOX": {"container_name": "mail", "dir": "/x/mailbox"}, "MAIL_PRESETS": {"mail-tui"},
                     "TREE_GROW_MAIL": True}.items():
            p = unittest.mock.patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)
        p = unittest.mock.patch.object(B.subprocess, "run", run)
        p.start()
        self.addCleanup(p.stop)

    def test_new_work_makes_no_branch(self):
        """Not so in the Email box: its own way stays (決まり 1's exception)."""
        self.assertEqual(self.grow("次は部品を発注したい"), "branch")
        self.assertEqual(self.asked, [])                                   # not the devbox's model
        (cmd, script), = self.runs
        self.assertEqual(cmd, ["sandbox", "box", "mail", "/x/mailbox"])
        self.assertIn("次は部品を発注したい", script)
        self.assertIn("grep -xE 'same|new|unsure' | head -1", script)      # one word out, filtered in the box
        self.assertNotIn("部品表", script)                                 # no other branches' titles go in
        (add,) = self.adds()
        self.assertEqual((add["parent"], add["title"]), ("n0000000000b1", "新着の仕事"))

    def test_same_unsure_and_no_answer_keep_it(self):
        for out in ("same\n", "unsure\n", "", "新着の題\n"):
            self.out = out
            self.assertEqual(self.grow(f"もっと書く {out!r}"), "kept")
        self.assertEqual(self.adds(), [])

    def test_closed_branch(self):
        c = self.nodes[2]
        c.update(state="done", ball={"kind": "done"}, updated_ts=self.now - 3600)
        self.out = "same\n"
        self.assertEqual(self.grow("回路図のここも直して"), "reopened")
        self.calls.clear()
        c["updated_ts"] = self.now - 2 * 86400
        self.assertEqual(self.grow("回路図のここも"), "branch")
        self.assertEqual((self.adds()[0]["title"], self.adds()[0]["continues"]), ("新着の仕事", c["id"]))

    def test_a_first_request_makes_no_tree(self):
        self.nodes[2]["links"] = {}
        self.assertIsNone(self.grow("ロボットの歩行を調べて"))            # no G3: the box's own route places it
        self.assertEqual(self.runs, [])

    def test_not_judged(self):
        self.assertEqual(self.grow("部品を発注したい"), "branch")
        with unittest.mock.patch.object(B, "TREE_GROW_MAIL", False):
            self.assertIsNone(self.grow("監査の前は動かない"))

    def test_on_after_the_audit(self):
        self.assertIs(self.saved_flag, True)

    saved_flag = B.TREE_GROW_MAIL

    def test_the_email_boxs_branches_are_no_candidates(self):
        pass                    # no candidates at all in the box

    def test_themes(self):
        self.nodes.append({"id": "n0000000000t1", "parent": "n0000000000r1", "title": "📦 調達", "owner": self.me,
                           "state": "open", "links": {}, "theme": True})
        self.nodes[1]["theme"] = True
        self.assertEqual(self.grow(), "branch")
        self.assertNotIn("調達", self.runs[-1][1])                      # no themes into the box
        add = [c for c in self.calls if c["op"] == "add"][0]
        self.assertEqual(add["parent"], "n0000000000b1")                # the same parent

    def test_a_theme_titled_outside_a_box(self):
        self.nodes.append({"id": "n0000000000t4", "parent": "n0000000000r1", "title": "🌳 研究室の木", "owner": self.me,
                           "state": "open", "links": {}, "theme": True, "title_via": "page"})
        self.assertEqual(self.grow(), "branch")
        self.assertNotIn("研究室の木", self.runs[-1][1])                  # still no themes into the box

    def test_host_claude(self):
        pass                    # the box's own


if __name__ == "__main__":
    unittest.main()
