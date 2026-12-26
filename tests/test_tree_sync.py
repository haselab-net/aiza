"""A repository's issues as branches of the work tree (the plan's stage 4).

    python3 -m unittest discover -s tests -v
"""
import getpass
import tempfile
import unittest

from test_shared_search import B
from test_tree_store import load


def issue(n, title, state="OPEN", parent=None, assignees=(), **fields):
    return {"number": n, "title": title, "state": state, "parent": {"number": parent} if parent else None,
            "assignees": {"nodes": [{"login": a} for a in assignees]},
            "projectItems": {"nodes": [{"fieldValues": {"nodes": [
                {"name": v, "field": {"name": k}} for k, v in fields.items()]}}] if fields else []}}


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.S = load(self.tmp.name)
        self.S.in_lab = lambda u: True
        self.me = getpass.getuser()
        self.issues = [
            issue(1, "Stage 1"),
            issue(7, "第5段", parent=1),
            issue(12, "TTS", parent=7, assignees=["example-bot"], Status="In progress", Worker="Claude"),
            issue(13, "実機テスト", parent=7, Status="Blocked"),
            issue(3, "第1段", state="CLOSED"),
        ]
        self.saved = (B.tree_call, B._repo_issues, B._issue_sessions, B.BOT_LOGINS)
        B.BOT_LOGINS = ("example-bot",)
        B.tree_call = lambda req: self.S.handle(self.me, req)
        B._repo_issues = lambda o, r: self.issues
        B._issue_sessions = lambda ref, alive_only=True: []
        self.root = B.tree_call({"op": "add", "title": "webapp", "links": {"repo": "example-org/webapp"}})["node"]

    def tearDown(self):
        B.tree_call, B._repo_issues, B._issue_sessions, B.BOT_LOGINS = self.saved
        self.tmp.cleanup()

    def nodes(self):
        return {(n.get("links") or {}).get("issue"): n for n in B.tree_call({"op": "list"})["nodes"]}

    def test_branches_follow_sub_issues_and_fields(self):
        self.assertEqual(B.tree_sync_repo(self.root), 5)
        n = self.nodes()
        ref = lambda i: f"example-org/webapp#{i}"
        self.assertEqual(n[ref(1)]["parent"], self.root["id"])
        self.assertEqual(n[ref(12)]["parent"], n[ref(7)]["id"])
        self.assertEqual(n[ref(12)]["ball"]["kind"], "ai")
        self.assertEqual((n[ref(13)]["ball"]["kind"], n[ref(13)]["ball"]["who"]), ("person", self.me))
        self.assertEqual(n[ref(3)]["state"], "done")
        self.assertEqual(n[ref(7)]["title"], "#7 第5段")
        self.assertEqual(B.tree_sync_repo(self.root), 0)            # nothing changed: nothing written

    def test_changes_and_members_follow(self):
        B.tree_sync_repo(self.root)
        self.root = B.tree_call({"op": "update", "id": self.root["id"], "members": ["carol"]})["node"]
        self.issues[2] = issue(12, "TTS", state="CLOSED", parent=7)
        B.tree_sync_repo(self.root)
        n = self.nodes()
        self.assertEqual(n["example-org/webapp#12"]["state"], "done")
        self.assertEqual(n["example-org/webapp#7"]["members"], ["carol"])

    def test_a_session_on_the_issue_holds_the_ball(self):
        B._issue_sessions = lambda ref, alive_only=True: [{"id": "aaaaaaaaaa01", "created_ts": 1}] if ref.endswith("#13") else []
        B.tree_sync_repo(self.root)
        n = self.nodes()["example-org/webapp#13"]
        self.assertEqual(n["links"]["session"], "aaaaaaaaaa01")
        self.assertIsNone(n["ball"])                                # left to the session's own state


class FromSessionTest(unittest.TestCase):
    """aiza-tree find / link from inside a session, and the start rule."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.S = load(self.tmp.name)
        self.me = getpass.getuser()
        self.saved = (B.tree_call, B.load_meta, B.load_task)
        B.tree_call = lambda req: self.S.handle(self.me, req)
        B.load_meta = lambda sid: {"id": sid, "label": "セッション"}
        B.load_task = lambda sid: {"state": "working"}
        self.plan = B.tree_call({"op": "add", "title": "aiza の改善"})["node"]
        self.st4 = B.tree_call({"op": "add", "title": "段 4: Robot を入れる", "parent": self.plan["id"]})["node"]

    def tearDown(self):
        B.tree_call, B.load_meta, B.load_task = self.saved
        self.tmp.cleanup()

    def test_find_and_take_on(self):
        st, msg = B.tree_from_session("aaaaaaaaaa01", {"cmd": "find", "q": "robot 改善"})
        self.assertEqual(st, "ok")
        self.assertIn(self.st4["id"], msg)                     # matched through its parent's title
        st, msg = B.tree_from_session("aaaaaaaaaa01", {"cmd": "link", "id": self.st4["id"]})
        n = {x["id"]: x for x in B.tree_call({"op": "list"})["nodes"]}[self.st4["id"]]
        self.assertEqual((n["links"]["session"], n["ball"]["kind"]), ("aaaaaaaaaa01", "ai"))
        # Another session on the same item: refused, and told how to join (決まり 1・5, 2026-12-24: no
        # child with only the session's name).
        st, msg = B.tree_from_session("bbbbbbbbbb01", {"cmd": "link", "id": self.st4["id"]})
        self.assertEqual(st, "failed")
        self.assertIn(f"--node {self.st4['id']}", msg)
        kids = [x for x in B.tree_call({"op": "list"})["nodes"] if x.get("parent") == self.st4["id"]]
        self.assertEqual(kids, [])
        n = {x["id"]: x for x in B.tree_call({"op": "list"})["nodes"]}[self.st4["id"]]
        self.assertEqual(n["links"]["session"], "aaaaaaaaaa01")

    def test_split_from_the_rest_goes_under_its_parent(self):
        B.tree_from_session("aaaaaaaaaa01", {"cmd": "link", "id": self.st4["id"]})
        B.tree_from_session("aaaaaaaaaa01", {"cmd": "split", "desc": "試しの説明", "title": "A"})
        st, msg = B.tree_from_session("aaaaaaaaaa01", {"cmd": "split", "desc": "試しの説明", "title": "B"})
        self.assertIn("段 4", msg)
        kids = [x for x in B.tree_call({"op": "list"})["nodes"] if x.get("parent") == self.st4["id"]]
        self.assertEqual(sorted(k["title"] for k in kids), ["A", "B"])     # no その他 (2026-11-22)
        st, msg = B.tree_from_session("aaaaaaaaaa01", {})
        self.assertIn("段 4", [l for l in msg.splitlines() if not l.startswith(("↑", " "))][0])                       # the session holds it itself
        # done without an id: only the session's own part; the node waits for A and B.
        B.tree_from_session("aaaaaaaaaa01", {"cmd": "done"})
        ns = {x["id"]: x for x in B.tree_call({"op": "list"})["nodes"]}
        self.assertEqual((ns[self.st4["id"]]["state"], ns[self.st4["id"]]["ball"]["kind"]), ("open", "done"))
        self.assertTrue(all(k["state"] == "open" for k in ns.values() if k.get("parent") == self.st4["id"]))
        for k in [k for k in ns.values() if k.get("parent") == self.st4["id"]]:
            B.tree_call({"op": "update", "id": k["id"], "state": "done"})
        n = {x["id"]: x for x in B.tree_call({"op": "list"})["nodes"]}[self.st4["id"]]
        self.assertEqual(n["state"], "done")

    def test_done_ball_rest_and_open_children(self):
        # the consistency list (2026-12-04): #32 a done ball is not found;
        # #33 done by ID with open children is refused; #34 a その他 ID means its parent
        a = B.tree_call({"op": "add", "title": "親の仕事"})["node"]
        kid = B.tree_call({"op": "add", "title": "開いた子", "parent": a["id"]})["node"]
        st, msg = B.tree_from_session("aaaaaaaaaa01", {"cmd": "done", "id": a["id"]})
        self.assertEqual(st, "failed")
        self.assertIn("開いている子", msg)
        fake = [{"id": "n000000000001"}, {"id": "n000000000002", "parent": "n000000000001", "rest": True}]
        self.assertEqual(B.tree_unrest(fake, "n000000000002"), "n000000000001")
        self.assertEqual(B.tree_unrest(fake, "n000000000001"), "n000000000001")
        B.tree_call({"op": "update", "id": kid["id"], "ball": {"kind": "done"}})
        st, msg = B.tree_from_session("aaaaaaaaaa01", {"cmd": "find", "q": "開いた子"})
        self.assertNotIn(kid["id"], msg)

    def test_move_under_another_parent(self):
        # aiza-tree move <ID> --under <親ID> (2026-11-28, the user): what
        # a drag does, through the store's update (recorded), with its limits.
        dev = B.tree_call({"op": "add", "title": "aiza開発"})["node"]
        old = B.tree_call({"op": "add", "title": "古い項目"})["node"]
        br = B.tree_call({"op": "add", "title": "依頼の枝", "parent": old["id"]})["node"]
        kid = B.tree_call({"op": "add", "title": "枝の子", "parent": br["id"]})["node"]
        move = lambda i, u: B.tree_from_session("aaaaaaaaaa01", {"cmd": "move", "id": i, "under": u})
        st, msg = move(br["id"], dev["id"])
        self.assertEqual(st, "ok", msg)
        ns = {x["id"]: x for x in B.tree_call({"op": "list"})["nodes"]}
        self.assertEqual(ns[br["id"]]["parent"], dev["id"])
        self.assertEqual(ns[kid["id"]]["parent"], br["id"])          # its branches come along
        with open(self.S.HISTORY) as f:
            self.assertIn('"parent": "%s"' % dev["id"], f.read())     # recorded
        self.assertEqual(move(br["id"], dev["id"])[0], "ok")         # already there: nothing to do
        # not under itself or its own branches
        self.assertEqual(move(br["id"], kid["id"])[0], "failed")
        self.assertEqual(move(br["id"], br["id"])[0], "failed")
        # not someone else's, on either side
        other = self.S.handle("someoneelse", {"op": "add", "title": "人の木"})["node"]
        self.S.handle("someoneelse", {"op": "update", "id": other["id"], "visibility": "lab"})
        self.S.in_lab = lambda u: True
        self.assertEqual(move(br["id"], other["id"])[0], "failed")
        # never a GitHub item, on either side
        gh = B.tree_call({"op": "add", "title": "repo", "links": {"repo": "example-org/webapp"}})["node"]
        self.assertEqual(move(br["id"], gh["id"])[0], "failed")
        self.assertEqual(move(gh["id"], dev["id"])[0], "failed")
        # no such node
        self.assertEqual(move("n000000000000", dev["id"])[0], "failed")

    def test_split_under_another_parent(self):
        # A different job goes under the parent named with --under, not under
        # the item the session is on (2026-11-22); its その他 means its parent.
        B.tree_from_session("aaaaaaaaaa01", {"cmd": "link", "id": self.st4["id"]})
        st, msg = B.tree_from_session("aaaaaaaaaa01", {"cmd": "split", "desc": "試しの説明", "title": "別の仕事", "under": self.plan["id"]})
        self.assertEqual(st, "ok")
        ns = B.tree_call({"op": "list"})["nodes"]
        kid = next(x for x in ns if x["title"] == "別の仕事")
        self.assertEqual(kid["parent"], self.plan["id"])
        st, msg = B.tree_from_session("aaaaaaaaaa01", {"cmd": "split", "desc": "試しの説明", "title": "X", "under": "nnope"})
        self.assertEqual(st, "failed")
        # Moving a branch by hand takes its subtree along; not below itself.
        sub = B.tree_call({"op": "add", "title": "孫", "parent": kid["id"]})["node"]
        B.tree_call({"op": "update", "id": kid["id"], "parent": self.st4["id"]})
        ns = {x["id"]: x for x in B.tree_call({"op": "list"})["nodes"]}
        self.assertEqual((ns[kid["id"]]["parent"], ns[sub["id"]]["parent"]), (self.st4["id"], kid["id"]))
        with self.assertRaises(ValueError):
            self.S.handle(self.me, {"op": "update", "id": kid["id"], "parent": sub["id"]})
        B.tree_call({"op": "update", "id": kid["id"], "parent": None})
        self.assertIsNone({x["id"]: x for x in B.tree_call({"op": "list"})["nodes"]}[kid["id"]]["parent"])

    def test_reopen_a_node_closed_by_mistake(self):
        B.tree_from_session("aaaaaaaaaa01", {"cmd": "link", "id": self.st4["id"]})
        # Closed through its session's done ball, and by hand.
        B.tree_call({"op": "update", "id": self.st4["id"], "state": "done", "ball": {"kind": "done"}})
        st, msg = B.tree_from_session("aaaaaaaaaa01", {"cmd": "reopen"})
        self.assertEqual(st, "ok")
        n = {x["id"]: x for x in B.tree_call({"op": "list"})["nodes"]}[self.st4["id"]]
        self.assertEqual((n["state"], n["ball"]["kind"]), ("open", "ai"))
        # Someone else's node by id: opened, its done ball cleared.
        B.tree_call({"op": "update", "id": self.plan["id"], "state": "done", "ball": {"kind": "done"}})
        B.tree_from_session("aaaaaaaaaa01", {"cmd": "reopen", "id": self.plan["id"]})
        n = {x["id"]: x for x in B.tree_call({"op": "list"})["nodes"]}[self.plan["id"]]
        self.assertEqual((n["state"], n.get("ball")), ("open", None))
        self.assertEqual(B.tree_from_session("aaaaaaaaaa01", {"cmd": "reopen", "id": "nope"})[0], "failed")

    # aiza-tree helper (2026-11-28, the user via the aiza 担当)
    def helper_env(self, metas):
        from pathlib import Path
        saved = (B.iter_session_dirs, B.tree_help, B.spawn_parent_of)
        self.saved_help = saved[1]
        self.addCleanup(lambda: setattr(B, "iter_session_dirs", saved[0]) or setattr(B, "tree_help", saved[1])
                        or setattr(B, "spawn_parent_of", saved[2]))
        B.load_meta = lambda sid: metas.get(sid)
        B.iter_session_dirs = lambda: [Path("/x") / sid for sid in metas]
        B.spawn_parent_of = lambda sid: {"parent": "x"} if sid == "dddddddddd01" else None
        self.helped = []

        def fake_help(node_id, sid, keep_branch=False, lead=None):
            self.helped.append((node_id, sid, keep_branch) if lead is None else (None, sid, lead))
            if lead is not None:
                self.S.handle(self.me, {"op": "help", "lead": lead, "session": sid})
            else:
                self.S.handle(self.me, {"op": "help", "id": node_id, "session": sid, "keep_branch": keep_branch})
        B.tree_help = fake_help

    def test_helper_add_rm_list(self):
        lead, hel = "aaaaaaaaaa01", "bbbbbbbbbb01"
        self.helper_env({lead: {"label": "担当"}, hel: {"label": "root-shell"}, "cccccccccc01": {"label": "古い", "archived": True},
                         "eeeeeeeeee01": {"label": "人の", "owner": "bob"}, "dddddddddd01": {"label": "子"}})
        B.tree_from_session(lead, {"cmd": "link", "id": self.st4["id"]})
        # the helper took on a branch outside the lead's tree, and one inside
        out = B.tree_call({"op": "add", "title": "外の仕事", "links": {"session": hel}})["node"]
        inner = B.tree_call({"op": "add", "title": "中の枝", "parent": self.st4["id"]})["node"]
        B.tree_from_session(hel, {"cmd": "link", "id": inner["id"]})
        st, msg = B.tree_from_session(lead, {"cmd": "helper", "verb": "add", "session": "Root-Shell"})
        self.assertEqual(st, "ok", msg)
        self.assertEqual(self.helped, [(self.st4["id"], hel, True)])
        nodes = {n["id"]: n for n in B.tree_call({"op": "list"})["nodes"]}
        self.assertNotIn("session", nodes[out["id"]]["links"])               # let go, as the page's drag does
        self.assertEqual(nodes[inner["id"]]["links"].get("session"), hel)   # kept: in the tree
        self.assertIn("外の仕事", msg)
        st, msg = B.tree_from_session(lead, {"cmd": "helper", "verb": "list"})
        self.assertIn("root-shell", msg)
        for name in ("古い", "人の", "ないもの"):
            st, msg = B.tree_from_session(lead, {"cmd": "helper", "verb": "add", "session": name})
            self.assertEqual(st, "failed", name)
        self.assertEqual(B.tree_from_session(lead, {"cmd": "helper", "verb": "add", "session": "子"})[0], "failed")
        self.assertEqual(B.tree_from_session(lead, {"cmd": "helper", "verb": "add", "session": lead})[0], "failed")
        st, msg = B.tree_from_session(lead, {"cmd": "helper", "verb": "rm", "session": hel})
        self.assertEqual(st, "ok", msg)
        self.assertIn("いません", B.tree_from_session(lead, {"cmd": "helper", "verb": "list"})[1])
        self.assertEqual(B.tree_from_session(lead, {"cmd": "helper", "verb": "rm", "session": hel})[0], "failed")

    def test_who_may_be_in_a_team(self):
        # one's own and not archived; Email, the devbox and root may lead and help each other;
        # one aiza-spawn made only as its parent's helper (2026-12-01, the user)
        self.helper_env({"aaaaaaaaaa01": {"label": "a"}, "cccccccccc01": {"label": "古い", "archived": True},
                         "dddddddddd01": {"label": "子"}, "ffffffffff01": {"label": "箱", "preset": "mail-tui"}})
        self.assertEqual(B._team_session_ok("aaaaaaaaaa01", "lead")["label"], "a")
        self.assertEqual(B._team_session_ok("ffffffffff01", "lead")["label"], "箱")        # Email may lead
        self.assertEqual(B._team_session_ok("dddddddddd01", "helper", parent="x")["label"], "子")   # its parent's
        for sid, what, parent in (("cccccccccc01", "lead", None), ("0000000000ff", "lead", None), ("../x", "lead", None),
                                  ("dddddddddd01", "lead", None), ("dddddddddd01", "helper", "aaaaaaaaaa01")):
            with self.assertRaises(ValueError, msg=sid):
                B._team_session_ok(sid, what, parent=parent)

    def test_helper_add_without_an_item(self):
        # 2026-12-01: a 担当 holding no item gets a helper too (its team, no tree)
        lead, hel = "aaaaaaaaaa01", "bbbbbbbbbb01"
        self.helper_env({lead: {"label": "担当"}, hel: {"label": "h"}})
        st, msg = B.tree_from_session(lead, {"cmd": "helper", "verb": "add", "session": "h"})
        self.assertEqual(st, "ok", msg)
        self.assertEqual(self.helped, [(None, hel, lead)])
        st, msg = B.tree_from_session(lead, {"cmd": "helper", "verb": "list"})
        self.assertIn(hel, msg)
        st, msg = B.tree_from_session(lead, {"cmd": "helper", "verb": "rm", "session": "h"})
        self.assertEqual(st, "ok", msg)
        self.assertEqual(B.tree_call({"op": "list"})["teams"], [])
        # once it takes an item on, the same team is on that item
        B.tree_from_session(lead, {"cmd": "helper", "verb": "add", "session": "h"})
        B.tree_from_session(lead, {"cmd": "link", "id": self.st4["id"]})
        n = next(x for x in B.tree_call({"op": "list"})["nodes"] if x["id"] == self.st4["id"])
        self.assertEqual([h["session"] for h in n.get("helpers") or []], [hel])

    def test_left_team_notice_tells_both(self):
        lead, hel = "aaaaaaaaaa01", "bbbbbbbbbb01"
        self.helper_env({lead: {"label": "担当"}, hel: {"label": "root-shell"}})
        sent = []
        saved = B.send_message_waking
        self.addCleanup(lambda: setattr(B, "send_message_waking", saved))
        B.send_message_waking = lambda sid, text, **kw: sent.append((sid, text))
        n = B.tree_call({"op": "add", "title": "外の仕事"})["node"]
        B.tree_left_team_notice({"owner": self.me, "session": hel, "lead": {"owner": self.me, "session": lead}, "node": n["id"]})
        self.assertEqual([x[0] for x in sent], [hel, lead])
        self.assertTrue(all(f"aiza-tree helper add {hel}" in x[1] and "外の仕事" in x[1] for x in sent))
        sent.clear()
        B.tree_left_team_notice({"owner": "bob", "session": hel, "lead": {}, "node": n["id"]})
        self.assertEqual(sent, [])     # not this user's

    # 当時のセッション (2026-11-29, the user via the aiza 担当)
    def test_history_and_fix(self):
        A, H = "aaaaaaaaaa01", "bbbbbbbbbb01"
        metas = {A: {"label": "前の係"}, H: {"label": "今の係"}}
        B.load_meta = lambda sid: metas.get(sid)
        sent, archived = [], []
        saved = (B.send_message_waking, B.archive_session, B._wake_for_talkto)
        self.addCleanup(lambda: (setattr(B, "send_message_waking", saved[0]), setattr(B, "archive_session", saved[1]),
                                 setattr(B, "_wake_for_talkto", saved[2])))
        B.send_message_waking = lambda sid, text, **kw: sent.append((sid, text))
        B.archive_session = lambda sid, a: (archived.append((sid, a)), metas[sid].pop("archived", None))
        B._wake_for_talkto = lambda sid, meta, wake_text=None: None
        B.tree_from_session(A, {"cmd": "link", "id": self.st4["id"]})
        B.tree_call({"op": "ball", "session": A, "ball": {"kind": "person", "text": "決めてください"}})
        B.tree_from_session(H, {"cmd": "link", "id": self.st4["id"]})          # refused: A holds it
        B.tree_call({"op": "update", "id": self.st4["id"], "relink": True, "links": {"session": H}})
        st, msg = B.tree_from_session(A, {"cmd": "history", "id": self.st4["id"]})
        self.assertEqual(st, "ok", msg)
        self.assertIn("前の係", msg)
        self.assertIn("決めてください", msg)
        self.assertIn("今の係", msg)
        # A is archived and works on another item now: the page asks twice
        metas[A]["archived"] = True
        B.tree_call({"op": "add", "title": "別の仕事", "links": {"session": A}})
        self.assertEqual(B.tree_fix(self.st4["id"], A, "ここを直して")["need"], "archived")
        r = B.tree_fix(self.st4["id"], A, "ここを直して", unarchive=True)
        self.assertEqual((r["need"], r["items"]), ("busy", ["別の仕事"]))
        self.assertEqual(archived, [(A, False)])
        r = B.tree_fix(self.st4["id"], A, "ここを直して", unarchive=True, force=True)
        self.assertTrue(r["ok"])
        self.assertEqual(sent[0][0], A)
        self.assertIn("ここを直して", sent[0][1])
        self.assertIn(f"aiza-tree note {self.st4['id']}", sent[0][1])
        n = next(x for x in B.tree_call({"op": "list"})["nodes"] if x["id"] == self.st4["id"])
        self.assertEqual((n["links"]["session"], [e["session"] for e in n["joined"]]), (H, [A]))   # its 担当 stays (決まり 5)
        # one that never held it, or nothing to say: refused
        with self.assertRaises(ValueError):
            B.tree_fix(self.plan["id"], A, "x")
        with self.assertRaises(ValueError):
            B.tree_fix(self.st4["id"], A, " ")
        # stopped and cannot be resumed from here: said so, nothing sent
        metas[A]["stopped"] = True
        sent.clear()
        with self.assertRaises(ValueError):
            B.tree_fix(self.st4["id"], A, "もう一度", force=True)
        self.assertEqual(sent, [])

    def test_rule_only_for_tree_users(self):
        import os
        import aiza_status
        os.environ.pop("AIZA_TREE", None)
        self.assertNotIn("aiza-tree", aiza_status.rule())
        os.environ["AIZA_TREE"] = "1"
        try:
            self.assertIn("aiza-tree find", aiza_status.rule())
        finally:
            os.environ.pop("AIZA_TREE", None)


if __name__ == "__main__":
    unittest.main()
