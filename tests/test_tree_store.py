"""The work tree's store (aiza-tree-store): who sees and changes which node,
the history, and the ball that follows a session.

    python3 -m unittest discover -s tests -v
"""
import importlib.machinery
import importlib.util
import json
import time
import os
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(data_dir):
    os.environ["AIZA_TREE_DIR"] = data_dir
    os.environ["AIZA_TREE_NOTIFY_HELPER"] = ""   # never the real Discord helper
    os.environ["AIZA_DISCORD_TREE_LINKS"] = os.path.join(data_dir, "discord-links.json")   # never the real one
    loader = importlib.machinery.SourceFileLoader("aiza_tree_store", str(ROOT / "bin" / "aiza-tree-store"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("aiza_tree_store", loader))
    loader.exec_module(mod)
    mod.notice_initialize()  # explicit initialization of this synthetic fixture only
    return mod


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.S = load(self.tmp.name)
        self.lab = {"alice", "bob"}
        self.S.in_lab = lambda u: u in self.lab
        self.told = []
        self.S.notify_members = lambda user, nid, added: self.told.append((user, nid, list(added)))

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, user, **kw):
        return self.S.handle(user, dict({"op": "add"}, **kw))["node"]

    def test_list_hands_a_nodes_discord_link_to_who_sees_it(self):
        n = self.add("alice", title="shared", visibility="lab")
        m = self.add("alice", title="mine")
        good = "https://discord.com/channels/900000000000000001/800000000000000001"
        with open(self.S.DISCORD_LINKS, "w") as f:
            json.dump({n["id"]: good, m["id"]: "javascript:alert(1)"}, f)
        got = {x["id"]: x for x in self.S.handle("bob", {"op": "list"})["nodes"]}
        self.assertEqual(got[n["id"]]["discord"], good)
        self.assertNotIn(m["id"], got)
        mine = {x["id"]: x for x in self.S.handle("alice", {"op": "list"})["nodes"]}
        self.assertNotIn("discord", mine[m["id"]])   # not a Discord link: left out
        # handed, not stored
        self.assertNotIn("discord", self.S.load()[n["id"]])

    def test_home_of_a_session(self):
        h = self.add("alice", title="home")
        kid = self.add("alice", title="kid", parent=h["id"])
        out = self.add("alice", title="outside")
        S = "aaaaaaaaaa01"
        self.assertTrue(self.S.handle("alice", {"op": "home", "id": h["id"], "session": S})["ok"])
        nodes = self.S.load()
        self.assertEqual(nodes[h["id"]]["home_of"], S)
        self.assertEqual(nodes[h["id"]]["links"]["session"], S)
        # another session cannot take the same home; the same one may repeat
        with self.assertRaises(ValueError):
            self.S.handle("alice", {"op": "home", "id": h["id"], "session": "bbbbbbbbbb01"})
        self.assertTrue(self.S.handle("alice", {"op": "home", "id": h["id"], "session": S})["ok"])
        # a state that points under the home goes there
        b = lambda **kw: self.S.handle("alice", dict({"op": "ball", "session": S, "ball": {"kind": "ai"}}, **kw))   # noqa: E731
        self.assertEqual(b(node=kid["id"])["changed"], [kid["id"]])
        self.assertEqual(self.S.load()[kid["id"]]["ball"]["kind"], "ai")
        # outside the home, an unknown one, or none: the home
        self.assertEqual(b(node=out["id"], ball={"kind": "ai", "text": "x"})["changed"], [h["id"]])
        self.assertIsNone(self.S.load()[out["id"]]["ball"])
        self.assertEqual(b(node="nope", ball={"kind": "ai", "text": "y"})["changed"], [h["id"]])
        # a done one under it is not written to
        self.S.handle("alice", {"op": "update", "id": kid["id"], "state": "done"})
        self.assertEqual(b(node=kid["id"], ball={"kind": "ai", "text": "z"})["changed"], [h["id"]])
        # a session without a home ignores node
        r = self.S.handle("alice", {"op": "ball", "session": "cccccccccc01", "node": kid["id"], "ball": {"kind": "ai"}})
        self.assertEqual(r["changed"], [])

    def test_home_only_in_own_tree_and_not_into_others_sessions(self):
        top = self.add("alice", title="shared", visibility="lab")
        self.S.handle("alice", {"op": "update", "id": top["id"], "members": ["bob"]})
        with self.assertRaises(PermissionError):
            self.S.handle("bob", {"op": "home", "id": top["id"], "session": "bbbbbbbbbb01"})
        h = self.add("alice", title="home")
        mine = self.add("alice", title="theirs", parent=h["id"])
        self.S.handle("alice", {"op": "update", "id": mine["id"], "links": {"session": "dddddddddd01"}})
        S = "aaaaaaaaaa01"
        self.S.handle("alice", {"op": "home", "id": h["id"], "session": S})
        nodes = self.S.load()
        nodes[mine["id"]]["session_owner"] = "bob"       # another user's session sits on it
        self.S.save(nodes)
        r = self.S.handle("alice", {"op": "ball", "session": S, "node": mine["id"], "ball": {"kind": "ai", "text": "q"}})
        self.assertEqual(r["changed"], [h["id"]])
        nodes[mine["id"]]["session_owner"] = "alice"      # its own session: allowed
        self.S.save(nodes)
        r = self.S.handle("alice", {"op": "ball", "session": S, "node": mine["id"], "ball": {"kind": "ai", "text": "r"}})
        self.assertEqual(r["changed"], [mine["id"]])

    def test_a_home_with_children_keeps_its_own_ball_and_link(self):
        h = self.add("alice", title="home")
        self.add("alice", title="kid", parent=h["id"])
        S = "aaaaaaaaaa01"
        self.S.handle("alice", {"op": "home", "id": h["id"], "session": S})
        r = self.S.handle("alice", {"op": "ball", "session": S, "ball": {"kind": "person", "who": "alice", "text": "見て"}})
        self.assertEqual(r["changed"], [h["id"]])
        nodes = self.S.load()
        self.assertFalse([n for n in nodes.values() if n.get("rest")])      # no その他 for its own work
        self.assertEqual(nodes[h["id"]]["links"]["session"], S)

    def test_a_list_parses_the_file_only_when_it_changed(self):
        """The lists every backend polls take the parsed nodes again only after a change (2026-12-18)."""
        self.add("alice", title="a")
        reads = []
        real = self.S.load
        self.S.load = lambda: (reads.append(1), real())[1]
        ids = lambda: {n["title"] for n in self.S.handle("alice", {"op": "list"})["nodes"]}
        self.assertEqual(ids(), {"a"})
        self.assertEqual(ids(), {"a"})
        self.assertEqual(len(reads), 1)                       # the second list: from memory
        self.S.load = real
        self.add("alice", title="b")                          # a change: the next list reads the file again
        self.S.load = lambda: (reads.append(1), real())[1]
        self.assertEqual(ids(), {"a", "b"})
        self.assertEqual(len(reads), 2)

    def ask(self, req):
        import socket
        a, b = socket.socketpair()
        a.sendall((json.dumps(req) + "\n").encode())
        self.S.serve_one(b)
        a.settimeout(5)
        out = b""
        while not out.endswith(b"\n"):
            out += a.recv(1 << 20)
        a.close()
        return json.loads(out)

    def test_a_list_answer_is_kept_until_something_changes(self):
        import getpass
        me = getpass.getuser()
        self.S.in_lab = lambda u: True
        self.S.handle(me, {"op": "add", "title": "first"})
        seen = []
        real = self.S.handle
        self.S.handle = lambda user, req: (seen.append(req.get("op")), real(user, req))[1]
        titles = lambda r: sorted(n["title"] for n in r["nodes"])
        self.assertEqual(titles(self.ask({"op": "list"})), ["first"])
        self.assertEqual(titles(self.ask({"op": "list", "via": "page"})), ["first"])
        self.assertEqual(seen, ["list"])                        # the second: the kept answer
        real(me, {"op": "add", "title": "second"})              # a change
        self.assertEqual(titles(self.ask({"op": "list"})), ["first", "second"])
        self.assertEqual(seen, ["list", "list"])
        self.assertEqual(self.ask({"op": "list", "nonsense": 1})["ok"], True)    # any other form is asked, not kept
        self.assertEqual(seen, ["list", "list", "list"])

    def test_meeting_reads_do_not_parse_the_nodes_again(self):
        self.add("alice", title="a")
        reads = []
        real = self.S.load
        self.S.load = lambda: (reads.append(1), real())[1]
        self.S.handle("alice", {"op": "meet", "action": "list"})
        self.assertEqual(reads, [])                                # the meetings' list: no nodes at all
        self.S.handle("alice", {"op": "list"})
        self.S.handle("alice", {"op": "list"})
        self.assertEqual(len(reads), 1)

    def test_in_lab_is_asked_once_in_a_while(self):
        calls = []
        S = load(self.tmp.name)                               # setUp replaced in_lab in self.S
        S._in_lab_now = lambda u: (calls.append(u), True)[1]
        self.assertTrue(S.in_lab("alice") and S.in_lab("alice"))
        self.assertEqual(calls, ["alice"])

    def test_home_off_and_closed(self):
        h = self.add("alice", title="home")
        S = "aaaaaaaaaa01"
        self.S.handle("alice", {"op": "home", "id": h["id"], "session": S})
        self.assertEqual(self.S.handle("alice", {"op": "home", "session": S, "off": True})["changed"], [h["id"]])
        self.assertNotIn("home_of", self.S.load()[h["id"]])
        self.S.handle("alice", {"op": "home", "id": h["id"], "session": S})
        self.S.handle("alice", {"op": "update", "id": h["id"], "state": "done"})
        self.assertNotIn("home_of", self.S.load()[h["id"]])      # closed: no home any more
        with self.assertRaises(ValueError):
            self.S.handle("alice", {"op": "home", "id": h["id"], "session": S})
        with self.assertRaises(LookupError):
            self.S.handle("bob", {"op": "home", "id": h["id"], "session": "bbbbbbbbbb01"})

    def ids(self, user):
        return {n["title"] for n in self.S.handle(user, {"op": "list"})["nodes"]}

    def test_where_a_title_came_from(self):
        """title_via (2026-12-10): page / session:<id> only for the very words given there (title_typed),
        else "auto" (a session's name, a suggestion picked: 漏洩対策's review), "cli" with no via; and the
        nodes made before, from the history once (root only), on the safe side."""
        self.S._via.v = "page"
        n = self.add("alice", title="ページで打った", title_typed=True)
        self.assertEqual(self.S.load()[n["id"]]["title_via"], "page")
        picked = self.add("alice", title="セッションの名前", links={"session": "aaaaaaaaaa02"})
        self.assertEqual(self.S.load()[picked["id"]]["title_via"], "auto")            # a pick is no typing
        self.S._via.v = "session:aaaaaaaaaa01"
        self.S.handle("alice", {"op": "update", "id": n["id"], "title": "箱の外で直した", "title_typed": True})
        self.assertEqual(self.S.load()[n["id"]]["title_via"], "session:aaaaaaaaaa01")
        self.S._via.v = "auto"
        self.S.handle("alice", {"op": "update", "id": n["id"], "state": "open"})
        self.assertEqual(self.S.load()[n["id"]]["title_via"], "session:aaaaaaaaaa01")    # no title: kept
        self.S.handle("alice", {"op": "update", "id": n["id"], "title": "自動の題", "title_typed": True})
        self.assertEqual(self.S.load()[n["id"]]["title_via"], "auto")                     # aiza's own: never typed
        self.S._via.v = "page"
        typed = self.add("alice", title="打った題", title_typed=True)
        self.S._via.v = None
        m = self.add("alice", title="どこからか", title_typed=True)
        self.assertEqual(self.S.load()[m["id"]]["title_via"], "cli")
        nodes = self.S.load()
        for x in nodes.values():
            x.pop("title_via", None)
        self.S.save(nodes)
        with self.assertRaises(PermissionError):
            self.S.handle("alice", {"op": "backfill_title_via"})
        self.assertEqual(self.S.handle("root", {"op": "backfill_title_via"})["made"], 4)
        got = self.S.load()
        self.assertEqual([got[x["id"]]["title_via"] for x in (n, picked, typed, m)],
                         ["auto",       # its last title: a rename -- typed or not was not kept
                          "auto",       # an add tied to a session (its name)
                          "page",       # an add tied to none
                          "cli"])

    def test_self_and_lab(self):
        mine = self.add("alice", title="論文投稿")
        self.add("alice", title="共有", visibility="lab")
        self.assertEqual(self.ids("alice"), {"論文投稿", "共有"})
        self.assertEqual(self.ids("bob"), {"共有"})
        self.assertEqual(self.ids("carol"), set())          # not in the lab group
        with self.assertRaises(LookupError):
            self.S.handle("bob", {"op": "update", "id": mine["id"], "title": "x"})
        with self.assertRaises(LookupError):
            self.S.handle("bob", {"op": "history", "id": mine["id"]})

    def test_order_among_siblings(self):
        # ↕ drags set a node's place among its siblings (2026-11-23).
        p = self.S.handle("alice", {"op": "add", "title": "親"})["node"]
        a = self.S.handle("alice", {"op": "add", "title": "A", "parent": p["id"]})["node"]
        r = self.S.handle("alice", {"op": "update", "id": a["id"], "order": 12.5})
        self.assertEqual(r["node"]["order"], 12.5)
        for bad in ("x", True, float("nan"), 1e13):
            with self.assertRaises(ValueError):
                self.S.handle("alice", {"op": "update", "id": a["id"], "order": bad})
        with self.assertRaises((PermissionError, LookupError)):        # not bob's
            self.S.handle("bob", {"op": "update", "id": a["id"], "order": 1})

    def test_newly_named_members_are_told(self):
        n = self.add("alice", title="t")
        self.S.handle("alice", {"op": "update", "id": n["id"], "members": ["bob"]})
        self.S.handle("alice", {"op": "update", "id": n["id"], "members": ["bob", "carol"]})
        self.S.handle("alice", {"op": "update", "id": n["id"], "members": ["carol"]})
        self.S.handle("alice", {"op": "update", "id": n["id"], "visibility": "lab"})
        self.assertEqual(self.told, [("alice", n["id"], ["bob"]), ("alice", n["id"], ["carol"])])

    def test_members_write_owner_decides(self):
        n = self.add("alice", title="実験", visibility="lab")
        with self.assertRaises(PermissionError):
            self.S.handle("bob", {"op": "update", "id": n["id"], "state": "done"})
        self.S.handle("alice", {"op": "update", "id": n["id"], "members": ["bob"]})
        self.S.handle("bob", {"op": "update", "id": n["id"], "state": "done"})
        with self.assertRaises(PermissionError):
            self.S.handle("bob", {"op": "update", "id": n["id"], "visibility": "self"})
        with self.assertRaises(PermissionError):
            self.S.handle("bob", {"op": "remove", "id": n["id"]})

    def test_children_and_loops(self):
        a = self.add("alice", title="親")
        b = self.add("alice", title="子", parent=a["id"])
        with self.assertRaises(ValueError):
            self.S.handle("alice", {"op": "update", "id": a["id"], "parent": b["id"]})
        with self.assertRaises(ValueError):
            self.S.handle("alice", {"op": "remove", "id": a["id"]})
        with self.assertRaises(LookupError):
            self.add("bob", title="よその子", parent=a["id"])
        self.S.handle("alice", {"op": "remove", "id": b["id"]})
        self.S.handle("alice", {"op": "remove", "id": a["id"]})
        self.assertEqual(self.ids("alice"), set())

    def test_ball_follows_the_owners_session(self):
        n = self.add("alice", title="解析", links={"session": "aaaaaaaaaa01"})
        other = self.add("bob", title="別", links={"session": "aaaaaaaaaa01"})
        r = self.S.handle("alice", {"op": "ball", "session": "aaaaaaaaaa01", "ball": {"kind": "ai"}})
        self.assertEqual(r["changed"], [n["id"]])
        self.assertEqual(self.S.handle("alice", {"op": "ball", "session": "aaaaaaaaaa01", "ball": {"kind": "ai"}})["changed"], [])
        nodes = {x["id"]: x for x in self.S.load().values()}
        self.assertEqual(nodes[n["id"]]["ball"]["kind"], "ai")
        self.assertIsNone(nodes[other["id"]]["ball"])

    def test_a_persons_ball_says_which_kind(self):
        # 要確認・要判断・要手伝い (2026-12-03): kept on a person's ball, a change of kind alone is a change
        n = self.add("alice", title="解析", links={"session": "aaaaaaaaaa01"})
        ball = lambda **kw: self.S.handle("alice", {"op": "ball", "session": "aaaaaaaaaa01", "ball": dict({"kind": "person", "who": "alice"}, **kw)})   # noqa: E731
        self.assertEqual(ball(need="check")["changed"], [n["id"]])
        self.assertEqual(self.S.load()[n["id"]]["ball"]["need"], "check")
        self.assertEqual(ball(need="hand")["changed"], [n["id"]])
        ball(need="other")
        self.assertNotIn("need", self.S.load()[n["id"]]["ball"])            # only the three
        self.S.handle("alice", {"op": "ball", "session": "aaaaaaaaaa01", "ball": {"kind": "ai", "need": "hand"}})
        self.assertNotIn("need", self.S.load()[n["id"]]["ball"])            # a person's only

    def test_member_links_own_session(self):
        # bob (a member) links his own session into alice's node: the ball
        # follows bob's session, and the gateway learns to ask bob.
        n = self.add("alice", title="共同", visibility="lab")
        self.S.handle("alice", {"op": "update", "id": n["id"], "members": ["bob"]})
        self.S.handle("bob", {"op": "update", "id": n["id"], "links": {"session": "bbbbbbbbbb01"}})
        self.assertEqual(self.S.load()[n["id"]]["session_owner"], "bob")
        self.assertEqual(self.S.handle("alice", {"op": "ball", "session": "bbbbbbbbbb01", "ball": {"kind": "ai"}})["changed"], [])
        self.assertEqual(self.S.handle("bob", {"op": "ball", "session": "bbbbbbbbbb01", "ball": {"kind": "ai"}})["changed"], [n["id"]])
        self.lab.add("carol")
        self.assertEqual(self.S.handle("aiza", {"op": "owners_for", "user": "carol"})["owners"], ["bob"])
        with self.assertRaises(PermissionError):
            self.S.handle("carol", {"op": "owners_for", "user": "carol"})

    def test_take_and_undo(self):
        n = self.add("alice", title="解析", visibility="lab", links={"session": "aaaaaaaaaa01", "issue": "o/r#1"})
        self.lab.add("carol")
        r = self.S.handle("carol", {"op": "take", "id": n["id"], "session": "cccccccccc01"})["node"]
        self.assertEqual((r["links"]["session"], r["session_owner"], r["links"]["issue"]), ("cccccccccc01", "carol", "o/r#1"))
        self.assertIn("carol", r["members"])                          # may change it from now on
        self.S.handle("carol", {"op": "update", "id": n["id"], "title": "解析(続き)"})
        told = self.S.handle("alice", {"op": "taken_for"})["nodes"]
        self.assertEqual([(x["taken"]["from_session"], x["taken"]["by"]) for x in told], [("aaaaaaaaaa01", "carol")])
        self.S.handle("alice", {"op": "ack_taken", "id": n["id"]})
        self.assertEqual(self.S.handle("alice", {"op": "taken_for"})["nodes"], [])
        with self.assertRaises(LookupError):
            self.S.handle("bob", {"op": "untake", "id": n["id"]})      # only the taker
        back = self.S.handle("carol", {"op": "untake", "id": n["id"]})["node"]
        self.assertEqual((back["links"]["session"], back["members"]), ("aaaaaaaaaa01", []))
        self.assertEqual(self.S.handle("alice", {"op": "taken_for"})["nodes"][0]["taken"]["state"], "undone")
        with self.assertRaises(LookupError):
            self.S.handle("carol", {"op": "untake", "id": n["id"]})

    def test_take_needs_sight(self):
        n = self.add("alice", title="私的", links={"session": "aaaaaaaaaa01"})
        with self.assertRaises(LookupError):
            self.S.handle("bob", {"op": "take", "id": n["id"], "session": "bbbbbbbbbb01"})

    def test_history_and_files_are_private(self):
        n = self.add("alice", title="題")
        self.S.handle("alice", {"op": "update", "id": n["id"], "title": "新しい題"})
        h = self.S.handle("alice", {"op": "history", "id": n["id"]})["history"]
        self.assertEqual([(e["op"], e["user"]) for e in h], [("add", "alice"), ("update", "alice")])
        for f in (self.S.NODES, self.S.HISTORY):
            self.assertEqual(os.stat(f).st_mode & 0o777, 0o600)

    def test_recent_only_what_the_caller_sees(self):
        a = self.add("alice", title="私の")
        self.add("bob", title="ボブの")
        self.S.handle("alice", {"op": "update", "id": a["id"], "state": "done"})
        r = self.S.handle("alice", {"op": "recent", "since": 0})["history"]
        self.assertEqual({e["id"] for e in r}, {a["id"]})
        self.assertEqual(self.S.handle("alice", {"op": "recent", "since": 9e9})["history"], [])

    def test_bad_input(self):
        for kw in ({"title": ""}, {"title": "x", "visibility": "public"}, {"title": "x", "links": {"session": "../x"}},
                   {"title": "x", "ball": {"kind": "boss"}}, {"title": "x", "links": {"issue": "a b#1"}}):
            with self.assertRaises(ValueError, msg=kw):
                self.add("alice", **kw)
        self.assertEqual(len(self.add("alice", title="x" * 500)["title"]), self.S.TITLE_MAX)


class TeamTest(unittest.TestCase):
    """🧭 担当 and 🤝 協力 (the deployment notes, 2026-11-27): a helper writes
    nothing into the tree and goes wherever its lead goes."""
    LEAD, HELP, OTHER = "aaaaaaaaaa01", "aaaaaaaaaa02", "aaaaaaaaaa03"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.S = load(self.tmp.name)
        self.S.in_lab = lambda u: u in {"alice", "bob"}
        self.S.notify_members = lambda *a: None
        self.n = self.S.handle("alice", {"op": "add", "title": "画面", "links": {"session": self.LEAD}})["node"]

    def tearDown(self):
        self.tmp.cleanup()

    def helpers(self, user="alice"):
        return {n["id"]: n.get("helpers") for n in self.S.handle(user, {"op": "list"})["nodes"]}

    def help(self, sid=None, user="alice", node=None):
        return self.S.handle(user, {"op": "help", "id": (node or self.n)["id"], "session": sid or self.HELP})

    def test_a_lead_with_no_item(self):
        # 2026-12-01: a session holding no item gets a helper: the same team (keyed
        # by the lead session), in the list's teams, on its item once it holds one
        lone, h2 = "eeeeeeeeee01", "eeeeeeeeee02"
        self.S.handle("alice", {"op": "help", "lead": lone, "session": h2})
        teams = self.S.handle("alice", {"op": "list"})["teams"]
        self.assertIn({"lead": {"owner": "alice", "session": lone}, "helpers": [dict(owner="alice", session=h2, ts=teams[0]["helpers"][0]["ts"])]}, teams)
        self.assertEqual(len(self.S.load()), 1)                   # nothing in the tree
        with self.assertRaises(ValueError):                       # a helper has no helpers
            self.S.handle("alice", {"op": "help", "lead": h2, "session": "eeeeeeeeee03"})
        with self.assertRaises(ValueError):
            self.S.handle("alice", {"op": "help", "lead": lone, "session": lone})
        with self.assertRaises(ValueError):
            self.S.handle("alice", {"op": "help", "lead": "../x", "session": h2})
        # it takes an item on: its helper is on that item
        n2 = self.S.handle("alice", {"op": "add", "title": "後で", "links": {"session": lone}})["node"]
        self.assertEqual(self.helpers()[n2["id"]], [{"owner": "alice", "session": h2}])
        # a lead that holds an item, named by its session: as by its item
        self.S.handle("alice", {"op": "help", "lead": self.LEAD, "session": "eeeeeeeeee04"})
        self.assertEqual(self.helpers()[self.n["id"]], [{"owner": "alice", "session": "eeeeeeeeee04"}])
        # someone else cannot hang a helper on alice's session this way: it is bob's own (bob's lead)
        self.S.handle("bob", {"op": "help", "lead": self.LEAD, "session": "eeeeeeeeee05"})
        self.assertEqual(self.helpers()[self.n["id"]], [{"owner": "alice", "session": "eeeeeeeeee04"}])

    def test_a_spawned_helper_outlives_its_parents_link(self):
        # aiza-spawn's child is in its parent's team with no link (2026-12-01): the
        # parent's link going keeps it; the parent archived (team_left without link) lets it go
        self.S.handle("alice", {"op": "help", "lead": self.LEAD, "session": "eeeeeeeeee06", "spawn": True})
        self.help()
        self.S.handle("alice", {"op": "team_left", "session": self.LEAD, "link": True})
        self.assertEqual(self.helpers()[self.n["id"]], [{"owner": "alice", "session": "eeeeeeeeee06"}])
        self.S.handle("alice", {"op": "team_left", "session": self.LEAD})
        self.assertIsNone(self.helpers()[self.n["id"]])

    def test_a_helper_shows_on_its_leads_item_and_writes_nothing(self):
        self.help()
        self.assertEqual(self.helpers()[self.n["id"]], [{"owner": "alice", "session": self.HELP}])
        r = self.S.handle("alice", {"op": "ball", "session": self.HELP, "ball": {"kind": "person"}})
        self.assertEqual(r["changed"], [])
        self.assertEqual(len(self.S.load()), 1)   # no node for the helper

    def test_a_helper_goes_where_its_lead_goes(self):
        self.help()
        m = self.S.handle("alice", {"op": "add", "title": "次", "links": {"session": self.LEAD}})["node"]
        got = self.helpers()
        self.assertEqual(got[m["id"]], [{"owner": "alice", "session": self.HELP}])
        self.assertIsNone(got[self.n["id"]])

    def test_a_lead_helps_no_one(self):
        self.S.handle("alice", {"op": "add", "title": "別", "links": {"session": self.OTHER}})
        with self.assertRaises(ValueError):
            self.help(self.OTHER)
        # and a helper that takes an item on is a lead from then on
        self.help()
        self.S.handle("alice", {"op": "add", "title": "自分の", "links": {"session": self.HELP}})
        self.assertIsNone(self.helpers()[self.n["id"]])

    def test_a_lead_lets_its_item_go_then_helps_a_split_items_lead(self):
        # The page's 「はい」 (2026-11-27, the user): the session lets its
        # item go (treeRelease), then helps. The 担当 there works on the
        # item's own part, its その他 child, once the item has branches.
        self.S.handle("alice", {"op": "add", "parent": self.n["id"], "title": "枝"})
        rest = make_rest(self.S, self.n["id"])
        self.assertEqual(rest["links"].get("session"), self.LEAD)
        m = self.S.handle("alice", {"op": "add", "title": "別", "links": {"session": self.OTHER}})["node"]
        with self.assertRaises(ValueError):   # a 担当 helps no one ...
            self.help(self.OTHER, node=rest)
        self.S.handle("alice", {"op": "update", "id": m["id"], "links": {}, "ball": None})
        self.help(self.OTHER, node=rest)       # ... once it has let its item go
        self.assertEqual(self.helpers()[rest["id"]], [{"owner": "alice", "session": self.OTHER}])

    def done(self, sid=None):
        return self.S.handle("alice", {"op": "ball", "session": sid or self.LEAD, "ball": {"kind": "done", "text": "済み — 引き継ぎ"}})

    def test_a_lead_with_helpers_is_not_closed_by_its_done(self):
        # 2026-11-27, the user. Its done
        # ball waits for its team: open, 🤖, the done text kept.
        self.help()
        self.done()
        n = self.S.load()[self.n["id"]]
        self.assertEqual((n["state"], n["ball"]["kind"], n["ball"]["text"], n["ball"]["wait"]), ("open", "ai", "済み — 引き継ぎ", "team"))
        self.assertEqual(self.helpers()[self.n["id"]], [{"owner": "alice", "session": self.HELP}])
        # Its last helper gone: it closes as its done said.
        self.S.handle("alice", {"op": "unhelp", "session": self.HELP})
        n = self.S.load()[self.n["id"]]
        self.assertEqual((n["state"], n.get("closed_by"), n["ball"]["kind"]), ("done", "ball", "done"))
        self.assertNotIn("wait", n["ball"])
        # Working again does not open it (2026-12-04): only ↺ does
        self.S.handle("alice", {"op": "ball", "session": self.LEAD, "ball": {"kind": "ai"}})
        self.assertEqual(self.S.load()[self.n["id"]]["state"], "done")

    def test_a_lead_with_an_open_handoff_branch_is_not_closed(self):
        # Its その他 (rest): the handoff branches are its parent's children.
        self.S.handle("alice", {"op": "add", "parent": self.n["id"], "title": "枝"})
        rest = make_rest(self.S, self.n["id"])
        h = self.S.handle("alice", {"op": "add", "parent": self.n["id"], "title": "Bへ",
                                    "links": {"session": self.OTHER, "handoff": "h0123456789ab"}})["node"]
        self.done()
        r = self.S.load()[rest["id"]]
        self.assertEqual((r["state"], r["ball"]["kind"]), ("open", "ai"))
        # The branch done: the 担当's その他 closes as its done said.
        self.S.handle("alice", {"op": "update", "id": h["id"], "state": "done"})
        nodes = self.S.load()
        self.assertEqual((nodes[rest["id"]]["state"], nodes[rest["id"]]["ball"]["kind"]), ("done", "done"))

    def test_a_lead_with_nothing_out_closes_as_before(self):
        self.done()
        self.assertEqual(self.S.load()[self.n["id"]]["state"], "done")

    def test_one_team_at_a_time(self):
        m = self.S.handle("alice", {"op": "add", "title": "別", "links": {"session": self.OTHER}})["node"]
        self.help()
        self.help(node=m)
        got = self.helpers()
        self.assertIsNone(got[self.n["id"]])
        self.assertEqual(got[m["id"]], [{"owner": "alice", "session": self.HELP}])

    def test_only_who_may_change_the_item(self):
        self.S.handle("alice", {"op": "update", "id": self.n["id"], "visibility": "lab"})
        with self.assertRaises(PermissionError):
            self.help("bbbbbbbbbb01", user="bob")
        self.S.handle("alice", {"op": "update", "id": self.n["id"], "members": ["bob"]})
        self.help("bbbbbbbbbb01", user="bob")
        self.assertEqual(self.helpers("bob")[self.n["id"]], [{"owner": "bob", "session": "bbbbbbbbbb01"}])

    def test_unhelp_and_team_left(self):
        self.help()
        with self.assertRaises(PermissionError):
            self.S.handle("bob", {"op": "unhelp", "session": self.HELP, "owner": "alice"})
        self.S.handle("alice", {"op": "unhelp", "session": self.HELP})
        self.assertIsNone(self.helpers()[self.n["id"]])
        self.help()
        self.S.handle("alice", {"op": "team_left", "session": self.LEAD})   # the lead's link is gone
        self.assertIsNone(self.helpers()[self.n["id"]])
        self.help()
        self.S.handle("alice", {"op": "team_left", "session": self.HELP})
        self.assertIsNone(self.helpers()[self.n["id"]])

    def test_no_helpers_on_a_finished_item(self):
        self.help()
        self.S.handle("alice", {"op": "update", "id": self.n["id"], "state": "done"})
        self.assertIsNone(self.helpers()[self.n["id"]])

    # 2026-11-28, the user via the aiza 担当
    def test_a_helper_taking_a_branch_deep_in_its_leads_tree_stays_a_helper(self):
        self.help()
        a = self.S.handle("alice", {"op": "add", "parent": self.n["id"], "title": "枝"})["node"]
        b = self.S.handle("alice", {"op": "add", "parent": a["id"], "title": "孫"})["node"]
        r = self.S.handle("alice", {"op": "update", "id": b["id"], "relink": True,
                                    "links": {"session": self.HELP}, "ball": {"kind": "ai"}})
        self.assertNotIn("left_team", r)
        self.assertTrue(r["node"].get("team_branch"))
        self.assertEqual(self.helpers()[self.n["id"]], [{"owner": "alice", "session": self.HELP}])
        got = self.S.handle("alice", {"op": "ball", "session": self.HELP, "ball": {"kind": "person"}})["changed"]
        self.assertTrue(got)   # its state goes to its branch
        # a child it adds under such a branch: the same
        r = self.S.handle("alice", {"op": "add", "parent": b["id"], "title": "曾孫", "links": {"session": self.HELP}})
        self.assertNotIn("left_team", r)
        self.assertEqual(self.helpers()[self.n["id"]], [{"owner": "alice", "session": self.HELP}])

    def test_the_leads_tree_is_its_whole_root(self):
        # 2026-12-05, the 担当's decision: the 担当 moved to a deeper branch; a helper's branch beside it,
        # under the same root, is still in its tree (before, only under the item it was tied to)
        root = self.S.handle("alice", {"op": "add", "title": "根"})["node"]
        kind_a = self.S.handle("alice", {"op": "add", "parent": root["id"], "title": "種類A"})["node"]
        kind_b = self.S.handle("alice", {"op": "add", "parent": root["id"], "title": "種類B"})["node"]
        self.S.handle("alice", {"op": "update", "id": self.n["id"], "parent": kind_a["id"]})
        self.help()
        r = self.S.handle("alice", {"op": "add", "parent": kind_b["id"], "title": "協力の枝",
                                    "links": {"session": self.HELP}})
        self.assertNotIn("left_team", r)
        self.assertTrue(r["node"].get("team_branch"))
        self.assertEqual(self.helpers()[self.n["id"]], [{"owner": "alice", "session": self.HELP}])
        r = self.S.handle("alice", {"op": "update", "id": root["id"], "relink": True, "links": {"session": self.HELP}})
        self.assertIn("left_team", r)       # the root itself is not in it

    def test_a_helper_taking_an_item_outside_leaves_and_says_so(self):
        self.help()
        r = self.S.handle("alice", {"op": "add", "title": "外", "links": {"session": self.HELP}})
        self.assertEqual(r["left_team"], {"owner": "alice", "session": self.HELP,
                                          "lead": {"owner": "alice", "session": self.LEAD}, "node": r["node"]["id"]})
        self.assertIsNone(self.helpers()[self.n["id"]])
        r = self.S.handle("alice", {"op": "add", "title": "また外", "links": {"session": self.HELP}})
        self.assertNotIn("left_team", r)   # told once: it helps no one now

    def test_help_again_keeping_a_branch_in_the_tree(self):
        a = self.S.handle("alice", {"op": "add", "parent": self.n["id"], "title": "枝"})["node"]
        self.S.handle("alice", {"op": "update", "id": a["id"], "relink": True, "links": {"session": self.HELP}})
        with self.assertRaises(ValueError):
            self.help()                     # a 担当 helps no one ...
        r = self.S.handle("alice", {"op": "help", "id": self.n["id"], "session": self.HELP, "keep_branch": True})
        self.assertTrue(r["ok"])            # ... but one whose item is in the tree may, keeping it
        self.assertTrue(self.S.load()[a["id"]].get("team_branch"))
        self.assertEqual(self.helpers()[self.n["id"]], [{"owner": "alice", "session": self.HELP}])

    def test_help_again_refused_while_it_holds_an_item_outside(self):
        self.S.handle("alice", {"op": "add", "title": "外", "links": {"session": self.HELP}})
        with self.assertRaises(ValueError):
            self.S.handle("alice", {"op": "help", "id": self.n["id"], "session": self.HELP, "keep_branch": True})


class HeldTest(unittest.TestCase):
    """当時のセッション (2026-11-29, the user via the aiza 担当): who held a
    branch stays in n["held"] after it moved on."""
    A, B, H = "aaaaaaaaaa01", "aaaaaaaaaa02", "aaaaaaaaaa03"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.S = load(self.tmp.name)
        self.S.in_lab = lambda u: u in {"alice", "bob"}
        self.S.notify_members = lambda *a: None
        self.S._held_hint.clear()
        self.n = self.S.handle("alice", {"op": "add", "title": "画面", "links": {"session": self.A}})["node"]

    def tearDown(self):
        self.tmp.cleanup()

    def held(self, nid=None, user="alice"):
        return next(n for n in self.S.handle(user, {"op": "list"})["nodes"] if n["id"] == (nid or self.n["id"])).get("held") or []

    def test_a_lead_stays_after_it_moves_on_with_its_last_state(self):
        self.S.handle("alice", {"op": "ball", "session": self.A, "ball": {"kind": "person", "text": "見てください"},
                                "session_label": "画面の係", "session_kind": "claude"})
        other = self.S.handle("alice", {"op": "add", "title": "別", "links": {"session": self.A}})["node"]
        self.assertIsNone(self.held()[0]["to"])     # a 要判断 it left stays tied to it
        self.S.handle("alice", {"op": "update", "id": self.n["id"], "links": {}, "ball": None})   # 担当を外す
        h = self.held()
        self.assertEqual(len(h), 1)
        self.assertEqual((h[0]["session"], h[0]["role"], h[0]["label"], h[0]["kind"]), (self.A, "lead", "画面の係", "claude"))
        self.assertEqual(h[0]["ball"], {"kind": "person", "text": "見てください"})
        self.assertIsNotNone(h[0]["to"])
        self.assertIsNone(self.held(other["id"])[0]["to"])
        ops = [json.loads(l)["op"] for l in open(self.S.HISTORY)]
        self.assertIn("held", ops)
        self.assertIn("held_end", ops)

    def test_relinked_to_another_session_keeps_both(self):
        self.S.handle("alice", {"op": "update", "id": self.n["id"], "relink": True,
                                "links": {"session": self.B, "handoff": "h0123456789ab"}})
        h = self.held()
        self.assertEqual([(e["session"], e["role"], e["to"] is None) for e in h],
                         [(self.A, "lead", False), (self.B, "handoff", True)])

    def test_a_done_request_is_no_longer_held_but_the_lead_is(self):
        # 2026-12-03, the user's decision
        req = self.S.handle("alice", {"op": "add", "title": "依頼", "links": {"session": self.B, "handoff": "h0123456789ab"}})["node"]
        lead = self.S.handle("alice", {"op": "add", "title": "自分の仕事", "links": {"session": self.B}})["node"]
        self.assertIsNone(self.held(req["id"])[0]["to"])
        self.S.handle("alice", {"op": "update", "id": req["id"], "state": "done"})
        h = self.held(req["id"])[0]
        self.assertEqual((h["session"], h["role"]), (self.B, "handoff"))
        self.assertIsNotNone(h["to"])
        self.assertIsNone(self.held(lead["id"])[0]["to"])                       # the lead's stays
        # one left open by the store before: closed at the time it was done, not now
        nodes = self.S.load()
        nodes[req["id"]]["held"][0]["to"] = None
        done_ts = [json.loads(l)["ts"] for l in open(self.S.HISTORY) if json.loads(l).get("id") == req["id"] and (json.loads(l).get("changes") or {}).get("state") == "done"][-1]
        with open(self.S.NODES, "w") as f:
            json.dump(nodes, f)
        self.S._done_at = None
        time.sleep(0.05)
        self.S.handle("alice", {"op": "ball", "session": self.A, "ball": {"kind": "ai"}})   # any save
        self.assertEqual(self.held(req["id"])[0]["to"], done_ts)

    def test_a_helper_is_on_its_leads_item_while_it_helps(self):
        self.S.handle("alice", {"op": "help", "id": self.n["id"], "session": self.H})
        self.assertEqual([(e["session"], e["role"], e["to"] is None) for e in self.held()],
                         [(self.A, "lead", True), (self.H, "helper", True)])
        self.S.handle("alice", {"op": "unhelp", "session": self.H})
        self.assertIsNotNone([e for e in self.held() if e["session"] == self.H][0]["to"])

    def test_others_see_whose_not_the_name(self):
        self.S.handle("alice", {"op": "update", "id": self.n["id"], "visibility": "lab"})
        self.S.handle("alice", {"op": "ball", "session": self.A, "ball": {"kind": "ai"}, "session_label": "秘密の名前"})
        self.assertEqual(self.held()[0]["label"], "秘密の名前")
        self.assertNotIn("label", self.held(user="bob")[0])

    def test_backfill_from_history(self):
        self.S.handle("alice", {"op": "ball", "session": self.A, "ball": {"kind": "person", "text": "判断を"}})
        self.S.handle("alice", {"op": "update", "id": self.n["id"], "relink": True, "links": {"session": self.B}})
        nodes = self.S.load()
        for n in nodes.values():
            n.pop("held", None)
        with open(self.S.NODES, "w") as f:
            json.dump(nodes, f)
        with self.assertRaises(PermissionError):
            self.S.handle("alice", {"op": "backfill_held"})
        self.assertEqual(self.S.handle("root", {"op": "backfill_held"})["made"], 1)
        h = self.held()
        self.assertEqual([(e["session"], e["to"] is None) for e in h], [(self.A, False), (self.B, True)])
        self.assertEqual(h[0]["ball"], {"kind": "person", "text": "判断を"})
        self.assertEqual(self.S.handle("root", {"op": "backfill_held"})["made"], 0)   # once


def make_rest(S, pid):
    """An その他 as the trees from before 2026-12-24 have (a session's state no longer makes one)."""
    nodes = S.load()
    rest = S.ensure_rest(nodes, nodes[pid], "alice")
    S.save(nodes)
    return rest


class RestTest(unittest.TestCase):
    """その他: made only when a parent's session goes on working on it after it has children."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.S = load(self.tmp.name)
        self.S.in_lab = lambda u: u in {"alice", "bob"}

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, user, **kw):
        return self.S.handle(user, dict({"op": "add"}, **kw))["node"]

    def nodes(self, user="alice"):
        return {n["id"]: n for n in self.S.handle(user, {"op": "list"})["nodes"]}

    def kids(self, pid):
        return [n for n in self.nodes().values() if n.get("parent") == pid]

    def test_a_state_makes_no_child_of_its_own(self):
        """決まり 1・2 (2026-12-24): what a session says makes no branch; its state stays on the item it is on."""
        p = self.add("alice", title="親", links={"session": "aaaaaaaaaa01"}, ball={"kind": "ai"})
        self.add("alice", title="子", parent=p["id"])
        self.add("alice", title="子2", parent=p["id"])
        for ball in ({"kind": "ai"}, {"kind": "person", "who": "alice", "text": "鍵穴プーリーの試験結果"},
                     {"kind": "sleep", "text": "x"}):
            self.S.handle("alice", {"op": "ball", "session": "aaaaaaaaaa01", "ball": ball})
            n = self.nodes()[p["id"]]
            self.assertEqual((n["links"], n["ball"]["kind"], n["ball"].get("text")),
                             ({"session": "aaaaaaaaaa01"}, ball["kind"], ball.get("text")))
            self.assertEqual(sorted(k["title"] for k in self.kids(p["id"])), ["子", "子2"])

    def test_parent_settles_from_children(self):
        p = self.add("alice", title="親", links={"session": "aaaaaaaaaa01"})
        a = self.add("alice", title="A", parent=p["id"])
        self.S.handle("alice", {"op": "update", "id": a["id"], "state": "done"})
        # A done, but its own work (the rest) is still open.
        self.assertEqual(self.nodes()[p["id"]]["state"], "open")
        self.S.handle("alice", {"op": "ball", "session": "aaaaaaaaaa01", "ball": {"kind": "done"}})
        self.assertEqual(self.nodes()[p["id"]]["state"], "done")
        # A new child opens it again.
        self.add("alice", title="B", parent=p["id"])
        self.assertEqual(self.nodes()[p["id"]]["state"], "open")

    def test_nested_settle(self):
        top = self.add("alice", title="上")
        mid = self.add("alice", title="中", parent=top["id"])
        leaf = self.add("alice", title="葉", parent=mid["id"])
        for n in self.nodes().values():
            if n.get("rest"):
                self.S.handle("alice", {"op": "update", "id": n["id"], "state": "done"})
        self.assertEqual(self.nodes()[top["id"]]["state"], "open")
        self.S.handle("alice", {"op": "update", "id": leaf["id"], "state": "done"})
        self.assertEqual(self.nodes()[mid["id"]]["state"], "done")
        self.assertEqual(self.nodes()[top["id"]]["state"], "done")

    def test_by_hand_on_a_split_node(self):
        p = self.add("alice", title="親")
        a = self.add("alice", title="A", parent=p["id"])
        self.S.handle("alice", {"op": "update", "id": p["id"], "state": "done"})
        ns = self.nodes()
        self.assertEqual(ns[a["id"]]["state"], "done")
        self.assertEqual(ns[p["id"]]["state"], "done")
        self.S.handle("alice", {"op": "update", "id": p["id"], "state": "open"})
        ns = self.nodes()
        rest = next(k for k in self.kids(p["id"]) if k.get("rest"))
        self.assertEqual(rest["state"], "open")
        self.assertEqual(ns[a["id"]]["state"], "done")
        self.assertEqual(ns[p["id"]]["state"], "open")

    def test_by_hand_on_a_split_node_with_a_sleeping_session(self):
        # Its session is asleep on it and its children are all done: done by
        # hand stays done (2026-11-23, settle opened it again).
        p = self.add("alice", title="親", links={"session": "aaaaaaaaaa05"})
        self.S.handle("alice", {"op": "ball", "session": "aaaaaaaaaa05",
                                "ball": {"kind": "sleep", "until": 1e10, "text": "待ち"}})
        a = self.add("alice", title="A", parent=p["id"])
        self.S.handle("alice", {"op": "update", "id": a["id"], "state": "done"})
        ns = self.nodes()
        self.assertEqual(ns[p["id"]]["state"], "open")
        self.assertFalse(any(k.get("rest") for k in self.kids(p["id"])))
        self.S.handle("alice", {"op": "update", "id": p["id"], "state": "done"})
        self.assertEqual(self.nodes()[p["id"]]["state"], "done")

    def test_short_title(self):
        st = self.S.short_title
        self.assertEqual(st("鍵穴プーリーの試験結果"), "鍵穴プーリーの試験結果")
        self.assertEqual(st("了解です。フォルダの件は作り直していません(6dd35bd を確かめ、利用者が想定した形)"), "了解です")
        long = st("フォルダの件は作り直していません、6dd35bd を確かめて利用者が想定した形にしました")
        self.assertTrue(long.endswith("…") and len(long) <= 21, long)

    def test_linking_a_split_node_links_its_rest(self):
        p = self.add("alice", title="親")
        self.add("alice", title="A", parent=p["id"])
        self.S.handle("alice", {"op": "update", "id": p["id"], "links": {"session": "aaaaaaaaaa02"}})
        self.assertEqual(self.nodes()[p["id"]]["links"], {"session": "aaaaaaaaaa02"})   # no rest yet
        rest = make_rest(self.S, p["id"])
        self.assertEqual(rest["title"], "その他")                                       # no text
        self.S.handle("alice", {"op": "update", "id": p["id"], "links": {"session": "aaaaaaaaaa04"}})
        self.assertEqual(self.nodes()[rest["id"]]["links"], {"session": "aaaaaaaaaa04"})
        t = self.S.handle("alice", {"op": "take", "id": p["id"], "session": "aaaaaaaaaa03"})["node"]
        self.assertEqual(t["id"], rest["id"])

    def test_rest_stays_and_folds_back(self):
        p = self.add("alice", title="親", links={"session": "aaaaaaaaaa01"})
        a = self.add("alice", title="A", parent=p["id"])
        rest = make_rest(self.S, p["id"])
        with self.assertRaises(ValueError):
            self.S.handle("alice", {"op": "remove", "id": rest["id"]})
        other = self.add("alice", title="別")
        with self.assertRaises(ValueError):
            self.S.handle("alice", {"op": "update", "id": rest["id"], "parent": other["id"]})
        self.S.handle("alice", {"op": "remove", "id": a["id"]})
        self.assertEqual(self.kids(p["id"]), [])
        self.assertEqual(self.nodes()[p["id"]]["links"], {"session": "aaaaaaaaaa01"})

    def test_moving_a_node_in_makes_no_rest(self):
        p = self.add("alice", title="親", links={"session": "aaaaaaaaaa01"})
        x = self.add("alice", title="X")
        self.S.handle("alice", {"op": "update", "id": x["id"], "parent": p["id"]})
        self.assertEqual(sum(1 for k in self.kids(p["id"]) if k.get("rest")), 0)

    def test_moving_down_takes_the_work_along(self):
        # The parent's session splits and takes the child on: the parent is
        # neither left nor given a rest; it is done when the child is.
        p = self.add("alice", title="親", links={"session": "aaaaaaaaaa01"}, ball={"kind": "ai"})
        c = self.add("alice", title="子", parent=p["id"])
        self.S.handle("alice", {"op": "update", "id": c["id"], "links": {"session": "aaaaaaaaaa01"}})
        ns = self.nodes()
        self.assertNotIn("session", ns[p["id"]]["links"])
        self.assertIsNone(ns[p["id"]].get("left"))
        self.assertFalse(any(k.get("rest") for k in self.kids(p["id"])))
        self.assertEqual(ns[p["id"]]["state"], "open")
        self.S.handle("alice", {"op": "ball", "session": "aaaaaaaaaa01", "ball": {"kind": "done"}})
        ns = self.nodes()
        self.assertEqual((ns[c["id"]]["state"], ns[p["id"]]["state"]), ("done", "done"))

    def test_github_nodes_get_no_rest(self):
        root = self.add("alice", title="repo", links={"repo": "o/r"})
        self.add("alice", title="#1", parent=root["id"], links={"issue": "o/r#1"})
        self.assertFalse(any(k.get("rest") for k in self.kids(root["id"])))

    def test_migrate(self):
        S = self.S
        nodes = {}
        now = 1.0
        def mk(i, parent, **kw):
            nodes[i] = dict({"id": i, "parent": parent, "title": i, "owner": "alice", "members": [],
                             "visibility": "self", "state": "open", "ball": None, "links": {},
                             "created_ts": now, "updated_ts": now}, **kw)
        mk("n000000000001", None, links={"session": "aaaaaaaaaa01"}, ball={"kind": "person", "who": "alice"})
        mk("n000000000002", "n000000000001", state="done")
        mk("n000000000003", None)
        mk("n000000000004", "n000000000003", state="done")
        mk("n000000000005", None)
        self.assertEqual(S.migrate(nodes), 0)
        self.assertFalse(any(n.get("rest") for n in nodes.values()))     # no rest for every parent any more
        # Its session still on it, waiting for a person: open.
        self.assertEqual(nodes["n000000000001"]["state"], "open")
        # No session: its children were its whole work.
        self.assertEqual(nodes["n000000000003"]["state"], "done")

class OnePlaceTest(unittest.TestCase):
    """A session may hold several nodes; its state goes to the one it took on last."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.S = load(self.tmp.name)
        self.S.in_lab = lambda u: u in {"alice", "bob"}
        import types
        self.t = 1000.0

        def clock():
            self.t += 1
            return self.t
        self.S.time = types.SimpleNamespace(time=clock)   # this module's own copy only

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, user, **kw):
        return self.S.handle(user, dict({"op": "add"}, **kw))["node"]

    def nodes(self):
        return {n["id"]: n for n in self.S.handle("alice", {"op": "list"})["nodes"]}

    def ball(self, kind):
        return self.S.handle("alice", {"op": "ball", "session": "aaaaaaaaaa01", "ball": {"kind": kind}})["changed"]

    def test_state_goes_to_the_last_one(self):
        a = self.add("alice", title="A", links={"session": "aaaaaaaaaa01"})
        self.assertEqual(self.ball("ai"), [a["id"]])
        b = self.add("alice", title="B", links={"session": "aaaaaaaaaa01", "handoff": "h000000000001"})
        self.assertEqual(self.ball("sleep"), [b["id"]])
        ns = self.nodes()
        self.assertEqual(ns[a["id"]]["ball"]["kind"], "ai")        # A keeps what it had,
        self.assertTrue(ns[a["id"]]["left"])                       # marked left behind
        self.assertNotIn("left", ns[b["id"]])
        # Linked again by hand: A is where it goes now.
        self.S.handle("alice", {"op": "update", "id": a["id"], "relink": True, "links": {"session": "aaaaaaaaaa01"}})
        self.assertEqual(self.ball("person"), [a["id"]])
        # A plain change of A's links (no relink, same session) does not move it.
        self.S.handle("alice", {"op": "update", "id": b["id"], "links": {"session": "aaaaaaaaaa01", "repo": "o/r"}})
        self.assertEqual(self.ball("ai"), [a["id"]])
        # One closed by hand: the state goes nowhere (not back to B, which A left).
        self.S.handle("alice", {"op": "update", "id": a["id"], "state": "done"})
        self.assertEqual(self.ball("person"), [])
        ns = self.nodes()
        self.assertEqual((ns[a["id"]]["state"], ns[a["id"]]["closed_by"]), ("done", "hand"))
        # B was waiting (💤) when A was taken on again: still waiting, not left.
        self.assertEqual((ns[b["id"]]["ball"]["kind"], ns[b["id"]].get("left")), ("sleep", None))

    def test_split_keeps_it_on_the_parent(self):
        a = self.add("alice", title="A", links={"session": "aaaaaaaaaa01"})
        b = self.add("alice", title="B", links={"session": "aaaaaaaaaa01"})
        self.add("alice", title="B1", parent=b["id"])
        self.assertEqual(self.ball("ai"), [b["id"]])
        self.assertNotEqual(b["id"], a["id"])

    def test_back_to_before_the_turn(self):
        # 🙋 asked, then a new message (🤖) and another node taken on elsewhere:
        # the first goes back to 🙋, not left.
        a = self.add("alice", title="A", links={"session": "aaaaaaaaaa01"})
        self.S.handle("alice", {"op": "ball", "session": "aaaaaaaaaa01",
                                "ball": {"kind": "person", "who": "alice", "text": "数を教えて"}})
        self.ball("ai")
        self.add("alice", title="B", links={"session": "aaaaaaaaaa01"})
        n = self.nodes()[a["id"]]
        self.assertEqual((n["ball"]["kind"], n["ball"]["text"], n.get("left"), n["state"]), ("person", "数を教えて", None, "open"))
        # ✓, then a new message and another node: closed again.
        self.ball("done")
        ns = self.nodes()
        b = next(x for x in ns.values() if x["title"] == "B")
        self.assertEqual(ns[b["id"]]["state"], "done")
        self.ball("ai")
        self.assertEqual(self.nodes()[b["id"]]["state"], "done")   # closed stays closed (2026-12-04)
        self.add("alice", title="C", links={"session": "aaaaaaaaaa01"})
        self.assertEqual(self.nodes()[b["id"]]["state"], "done")
        # Waiting for a person when taken off: stays so.
        self.ball("person")
        self.add("alice", title="C2", links={"session": "aaaaaaaaaa01"})
        c2 = next(x for x in self.nodes().values() if x["title"] == "C")
        self.assertEqual((c2["ball"]["kind"], c2.get("left")), ("person", None))
        self.S.handle("alice", {"op": "update", "id": c2["id"], "links": {"session": "aaaaaaaaaa01"}, "relink": True})
        # Worked on for real (a status after the message): left, as before.
        self.ball("sleep"); self.ball("ai"); self.ball("person")
        self.ball("ai")
        self.t += self.S.BEFORE_TURN_KEEP + 10                  # ...and long ago
        c = next(x for x in self.nodes().values() if x["title"] == "C")
        self.add("alice", title="D", links={"session": "aaaaaaaaaa01"})
        self.assertIsNotNone(self.nodes()[c["id"]].get("left"))

    def test_taking_another_closes_a_done_one(self):
        a = self.add("alice", title="A", links={"session": "aaaaaaaaaa01"})
        self.ball("done")
        ns = self.nodes()
        self.assertEqual((ns[a["id"]]["state"], ns[a["id"]]["closed_by"]), ("done", "ball"))
        # Working again does not open it (2026-12-04, the user): only ↺ does;
        # the store says so, for the AI's note
        r = self.S.handle("alice", {"op": "ball", "session": "aaaaaaaaaa01", "ball": {"kind": "ai"}})
        self.assertEqual((r["changed"], r["closed"], r["title"]), ([], a["id"], "A"))
        self.assertEqual(self.nodes()[a["id"]]["state"], "done")
        r = self.S.handle("alice", {"op": "ball", "session": "aaaaaaaaaa01", "ball": {"kind": "done"}})
        self.assertNotIn("closed", r)                               # a 済み again: nothing to tell
        self.S.handle("alice", {"op": "update", "id": a["id"], "state": "open"})   # ↺
        self.assertEqual(self.nodes()[a["id"]]["state"], "open")
        # A done ball left open (from before): taking another closes it, not leaves it.
        nodes = self.S.load()
        nodes[a["id"]]["ball"] = {"kind": "done", "since": 1.0}
        self.S.save(nodes)
        b = self.add("alice", title="B", links={"session": "aaaaaaaaaa01"})
        ns = self.nodes()
        self.assertEqual((ns[a["id"]]["state"], ns[a["id"]].get("left")), ("done", None))
        self.assertEqual(self.ball("sleep"), [b["id"]])

    def test_relinked_is_no_longer_left(self):
        a = self.add("alice", title="A", links={"session": "aaaaaaaaaa01"})
        b = self.add("alice", title="B", links={"session": "aaaaaaaaaa01"})
        self.S.handle("alice", {"op": "update", "id": a["id"], "relink": True, "links": {"session": "aaaaaaaaaa01"}})
        ns = self.nodes()
        self.assertNotIn("left", ns[a["id"]])
        self.assertTrue(ns[b["id"]]["left"])
        # Linking a closed one again opens it only when a person does it in the page (2026-12-05,
        # the user); a session's or the backend's link leaves it closed.
        self.S.handle("alice", {"op": "update", "id": a["id"], "state": "done"})
        self.S.handle("alice", {"op": "update", "id": a["id"], "relink": True, "links": {"session": "aaaaaaaaaa01"}})
        self.assertEqual(self.nodes()[a["id"]]["state"], "done")
        self.S._via.v = "page"
        try:
            self.S.handle("alice", {"op": "update", "id": a["id"], "relink": True, "links": {"session": "aaaaaaaaaa01"}})
        finally:
            self.S._via.v = None
        self.assertEqual(self.nodes()[a["id"]]["state"], "open")
        self.assertEqual(self.ball("sleep"), [a["id"]])
        # Another session's nodes are not touched.
        c = self.add("alice", title="C", links={"session": "aaaaaaaaaa02"})
        self.assertNotIn("left", self.nodes()[a["id"]])
        self.assertNotIn("left", self.nodes()[c["id"]])

    def test_a_closed_one_says_when(self):
        # the page's ⋯ (2026-12-05, the user): done_ts from the history, kept fresh
        a = self.add("alice", title="A")
        self.S.done_at("x")                                       # the history read once, before it closes
        self.S.handle("alice", {"op": "update", "id": a["id"], "state": "done"})
        got = {n["id"]: n for n in self.S.handle("alice", {"op": "list"})["nodes"]}
        self.assertIsInstance(got[a["id"]].get("done_ts"), float)
        self.S.handle("alice", {"op": "update", "id": a["id"], "state": "open"})
        got = {n["id"]: n for n in self.S.handle("alice", {"op": "list"})["nodes"]}
        self.assertNotIn("done_ts", got[a["id"]])

    def test_split_parent_closes_when_the_rest_is_done(self):
        p = self.add("alice", title="P", links={"session": "aaaaaaaaaa01"})
        k = self.add("alice", title="K", parent=p["id"])
        self.S.handle("alice", {"op": "update", "id": k["id"], "state": "done"})
        self.assertEqual(self.nodes()[p["id"]]["state"], "open")
        self.ball("done")
        self.assertEqual(self.nodes()[p["id"]]["state"], "done")
        self.ball("ai")
        self.assertEqual(self.nodes()[p["id"]]["state"], "done")   # stays closed (2026-12-04)

    def test_migrate_closes_and_leaves_old_nodes(self):
        S = self.S
        mk = lambda i, sid, ts, ball, state="open": {
            "id": i, "parent": None, "title": i, "owner": "alice", "members": [], "visibility": "self",
            "state": state, "ball": ball and {"kind": ball, "since": 1.0}, "links": {"session": sid} if sid else {},
            "session_owner": "alice", "linked_ts": ts, "created_ts": ts, "updated_ts": ts}
        nodes = {n["id"]: n for n in (
            mk("n000000000001", "aaaaaaaaaa01", 1.0, "ai"),            # held before: left
            mk("n000000000002", "aaaaaaaaaa01", 2.0, "done"),          # done ball, open: closed
            mk("n000000000003", "aaaaaaaaaa01", 3.0, "ai"),            # the last one: kept
            mk("n000000000004", "aaaaaaaaaa01", 0.5, "ai", "done"),   # closed by hand before
            mk("n000000000005", None, 1.0, None))}
        S.migrate(nodes)
        self.assertTrue(nodes["n000000000001"]["left"])
        self.assertEqual((nodes["n000000000002"]["state"], nodes["n000000000002"]["closed_by"]), ("done", "ball"))
        self.assertNotIn("left", nodes["n000000000003"])
        self.assertEqual(nodes["n000000000004"]["closed_by"], "hand")
        self.assertNotIn("left", nodes["n000000000005"])
        once = json.dumps(nodes, sort_keys=True)
        S.migrate(nodes)
        self.assertEqual(json.dumps(nodes, sort_keys=True), once)

    def test_old_nodes_take_their_time_from_the_history(self):
        S = self.S
        nodes = {}
        for i, created in (("n000000000001", 1.0), ("n000000000002", 2.0)):
            nodes[i] = {"id": i, "parent": None, "title": i, "owner": "alice", "members": [], "visibility": "self",
                        "state": "open", "ball": None, "links": {"session": "aaaaaaaaaa01"},
                        "created_ts": created, "updated_ts": created}
        S.record("alice", "update", "n000000000001", {"links": {"session": "aaaaaaaaaa01"}})
        self.assertEqual(S.fill_linked_ts(nodes), 2)
        self.assertGreater(nodes["n000000000001"]["linked_ts"], nodes["n000000000002"]["linked_ts"])
        self.assertEqual(S.current_of(nodes, "alice", "aaaaaaaaaa01")["id"], "n000000000001")


if __name__ == "__main__":
    unittest.main()


class DeskTest(unittest.TestCase):
    """The desk (the deployment notes): reports from anyone in the lab, seen by
    the lab, each session a link only."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.S = load(self.tmp.name)
        self.S.in_lab = lambda u: u in {"alice", "bob", "root"}
        self.desk = self.S.handle("root", {"op": "add", "title": "aiza の窓口"})["node"]
        self.S.handle("root", {"op": "desk", "id": self.desk["id"]})

    def tearDown(self):
        self.tmp.cleanup()

    def report(self, user, **kw):
        return self.S.handle(user, dict({"op": "report", "desk": self.desk["id"], "title": "x"}, **kw))["node"]

    def test_only_root_makes_a_desk(self):
        n = self.S.handle("alice", {"op": "add", "title": "mine"})["node"]
        with self.assertRaises(LookupError):
            self.S.handle("alice", {"op": "desk", "id": n["id"]})
        with self.assertRaises(LookupError):
            self.S.handle("root", {"op": "desk", "id": n["id"]})   # not root's own

    def test_a_report_is_the_reporters_and_seen_by_the_lab(self):
        r = self.report("alice", title="画面が崩れる", ref="host1/alice/devbox/0123456789ab")
        self.assertEqual((r["owner"], r["parent"], r["visibility"]), ("alice", self.desk["id"], "lab"))
        self.assertEqual(r["links"], {"ref": "host1/alice/devbox/0123456789ab"})
        self.assertNotIn("session", r["links"])                  # never shared like a node's session
        seen = {n["id"] for n in self.S.handle("bob", {"op": "list"})["nodes"]}
        self.assertIn(r["id"], seen)
        with self.assertRaises(PermissionError):
            self.S.handle("bob", {"op": "update", "id": r["id"], "title": "y"})
        self.S.handle("alice", {"op": "update", "id": r["id"], "title": "画面が崩れる(スマホ)"})

    def test_no_rest_child_and_the_desk_stays_open(self):
        r = self.report("alice")
        kids = [n for n in self.S.handle("root", {"op": "list"})["nodes"] if n.get("parent") == self.desk["id"]]
        self.assertEqual([n["id"] for n in kids], [r["id"]])
        self.S.handle("root", {"op": "update", "id": r["id"], "state": "done"})
        desk = next(n for n in self.S.handle("root", {"op": "list"})["nodes"] if n["id"] == self.desk["id"])
        self.assertEqual(desk["state"], "open")

    def test_the_reports_time_and_log_position_are_kept(self):
        r = self.report("alice", ref="host1/alice/email/0123456789ab",
                        pos={"at": 1700000000, "events": 12, "seq": 15, "conv": "abcdefgh-1234", "conv_line": 80})
        self.assertEqual(r["report_pos"]["conv_line"], 80)
        for bad in ({"text": "x"}, {"events": "12"}, {"events": True}, {"conv": "../x"}, [1]):
            with self.assertRaises(ValueError):
                self.report("alice", ref="host1/alice/email/0123456789ab", pos=bad)
        self.assertNotIn("report_pos", self.report("alice", pos={"events": 1}))   # no session, no position

    def test_a_deploy_request_keeps_the_commit_and_the_bot_does_not_take_it(self):
        d = {"repo": "/home/alice/sandhome/aiza", "sha": "a" * 40}
        r = self.report("alice", ref="host2/alice/devbox/0123456789ab", deploy=d)
        self.assertEqual(r["deploy"], d)
        self.assertEqual(r["ball"]["text"], self.S.DEPLOY_WAITING)
        self.assertNotIn("deploy", self.report("alice", ref="host2/alice/devbox/0123456789ab"))
        with self.assertRaises(ValueError):   # someone else's session
            self.report("alice", ref="host2/bob/devbox/0123456789ab", deploy=d)
        with self.assertRaises(ValueError):   # no session
            self.report("alice", deploy=d)
        for bad in ({"repo": "x", "sha": "a" * 40}, {"repo": "/a/../b", "sha": "a" * 40},
                    {"repo": "/a b", "sha": "a" * 40}, {"repo": "/a", "sha": "abc"},
                    {"repo": "/a", "sha": "a" * 40, "x": 1}, "x"):
            with self.assertRaises(ValueError):
                self.report("alice", ref="host2/alice/devbox/0123456789ab", deploy=bad)

    def test_a_session_under_a_report_leaves_no_rest_child(self):
        self.S.in_lab = lambda u: u in {"alice", "bob", "root", "bot"}
        self.S.handle("root", {"op": "update", "id": self.desk["id"], "members": ["bot"]})
        r = self.report("alice")
        self.S.handle("bot", {"op": "update", "id": r["id"], "ball": {"kind": "ai", "text": "ボットが調べている"}})
        c = self.S.handle("bot", {"op": "add", "parent": r["id"], "title": "窓口: x",
                                  "links": {"session": "0123456789ab"}})["node"]
        kids = [n["id"] for n in self.S.handle("root", {"op": "list"})["nodes"] if n.get("parent") == r["id"]]
        self.assertEqual(kids, [c["id"]])

    def test_a_report_goes_back_to_its_sender_when_the_work_under_it_ends(self):
        self.S.in_lab = lambda u: u in {"alice", "bob", "root", "bot"}
        self.S.handle("root", {"op": "update", "id": self.desk["id"], "members": ["bot"]})
        r = self.report("alice")
        self.S.handle("bot", {"op": "update", "id": r["id"], "ball": {"kind": "ai", "text": "ボットが調べている"}})
        self.S.handle("bot", {"op": "add", "parent": r["id"], "title": "窓口: x",
                              "links": {"session": "0123456789ab"}})
        get = lambda: next(n for n in self.S.handle("root", {"op": "list"})["nodes"] if n["id"] == r["id"])
        self.S.handle("bot", {"op": "ball", "session": "0123456789ab", "ball": {"kind": "ai", "text": "調べている"}})
        self.assertEqual(get()["ball"]["kind"], "ai")              # still at work under it
        self.S.handle("bot", {"op": "ball", "session": "0123456789ab", "ball": {"kind": "done", "text": "直った"}})
        b = get()["ball"]
        self.assertEqual((b["kind"], b["who"], b["text"]), ("person", "alice", "直ったか確かめて済みに"))
        self.assertEqual(get()["state"], "open")                    # the sender closes it

    def test_bad_ref_and_outsiders(self):
        with self.assertRaises(ValueError):
            self.report("alice", ref="host1/alice/devbox/../../x")
        with self.assertRaises(LookupError):
            self.report("carol")                                 # not in the lab
        n = self.S.handle("alice", {"op": "add", "title": "mine", "visibility": "lab"})["node"]
        with self.assertRaises(LookupError):
            self.S.handle("bob", {"op": "report", "desk": n["id"], "title": "x"})
