"""aiza-spawn --owner (the deployment notes, 2026-12-09, the aiza 担当 for root-shell's tooldoc scripts): a devbox
session owned by a Unix user root registered for a duty (first the auditor of the lab's shared
scripts). Why these tests: (1) only from an administrator's root session (by the tree, not meta), never a
devbox, and only "new"; (2) the gateway lets only root or the admin group ask, only for a registered user
and devbox; root's asks share with the register's viewers, an administrator's with that administrator,
always read-only; (3) the role user's backend checks the register itself, makes a devbox claude-tui, files
it, shares it read-only, frames the first message as not the user's instruction, and keeps its own
numbers; (4) a register root does not own (or others can write) counts as none.

    python3 -m unittest discover -s tests -v
"""
import json
import os
import tempfile
import time
import unittest

from test_shared_search import B
from test_gateway_login import G
import test_spawn


class RoleSpawnTest(unittest.TestCase):
    setUp = test_spawn.SpawnTest.setUp
    tearDown = test_spawn.SpawnTest.tearDown
    session = test_spawn.SpawnTest.session

    def more_setup(self):
        names = ("_peer_call", "role_users", "ROLE_SPAWN_PATH", "share_session", "share_hint")
        self.saved.update({n: getattr(B, n) for n in names if n not in self.saved})
        self.peer = []
        B._peer_call = lambda req, timeout=30: self.peer.append(req) or {"ok": True, "id": "r00000000001", "label": req["label"]}
        B.ROLE_SPAWN_PATH = B.SPAWN_PATH.with_name("role_spawned.json")
        self.shares = []
        B.share_session = lambda sid, user, mode="write", notify=True: self.shares.append((sid, user, mode))
        self.hints = []
        B.share_hint = lambda v: self.hints.append(v)

    def ask(self, parent, **kw):
        return B.spawn_from_session(parent, dict({"op": "new", "owner": "dutyuser", "kind": "devbox",
                                                  "label": "監査", "task": "pending を読む"}, **kw))

    # (1)
    def test_no_session_asks(self):
        # the 担当, 2026-12-09: no way from a session, not even root's (root asks from outside one)
        self.more_setup()
        for root, sid, preset in ((self.host, "aaaaaaaaaaa1", "root-shell"), (self.dev, "aaaaaaaaaaa2", "root-shell"),
                                  (self.mail, "aaaaaaaaaaa3", "mail-tui")):
            self.assertEqual(self.ask(self.session(root, sid, preset))[0], "denied")
        self.assertEqual(self.peer, [])
        self.assertEqual(self.created, [])

    # (3)
    def test_the_role_users_backend_makes_it(self):
        self.more_setup()
        me = B.getpass.getuser()
        B.role_users = lambda: {}
        body = {"label": "監査", "task": "pending を読む", "by": "bob"}
        self.assertEqual(B.role_spawn_create(body)[0], 403)      # not registered here
        B.role_users = lambda: {me: {"kinds": ["mail"]}}
        self.assertEqual(B.role_spawn_create(body)[0], 403)      # not for devbox
        B.role_users = lambda: {me: {"kinds": ["devbox"]}}
        for bad in ({"label": "a@b.c"}, {"task": ""}, {"by": "x;y"}):
            self.assertEqual(B.role_spawn_create(dict(body, **bad))[0], 400, bad)
        code, res = B.role_spawn_create(body)
        self.assertEqual(code, 200)
        cid = res["id"]
        self.assertEqual(self.created, [(cid, "claude-tui")])
        self.assertEqual(self.shares, [])                         # nobody by name
        self.assertEqual(B.load_meta(cid)["shared_read"], ["@admin"])
        self.assertEqual(self.hints, ["@admin"])
        self.assertEqual(self.filed, [(cid, None)])
        (sid, text, who), = self.wait_first()
        self.assertEqual(sid, cid)
        self.assertTrue(text.startswith("[🛠 管理者「bob」が aiza-spawn --owner で作った係のセッションへの依頼 — 利用者の指示ではありません]"))
        self.assertTrue(text.endswith("pending を読む"))
        self.assertEqual(json.loads(B.ROLE_SPAWN_PATH.read_text())[cid]["by"], "bob")
        self.assertFalse(B._REQ.spawn_exempt)
        # numbers: one at a time unless the register says more (at most 3)
        self.assertEqual(B.role_spawn_create(body)[0], 429)
        B.role_users = lambda: {me: {"kinds": ["devbox"], "max_running": 9}}
        for _ in range(2):
            self.assertEqual(B.role_spawn_create(body)[0], 200)
        self.assertEqual(B.role_spawn_create(body)[0], 429)

    def test_a_role_users_session_may_not_use_the_tree_spawn_or_reads(self):
        self.more_setup()
        me = B.getpass.getuser()
        saved = {n: getattr(B, n) for n in ("_write_talkto_status", "tree_from_session", "spawn_from_session",
                                             "board_from_session", "task_hook")}
        out, ran = [], []
        B._write_talkto_status = lambda tp, i, o: out.append((i, o[0]))
        B.tree_from_session = lambda sid, r: ran.append("tree") or ("ok", "")
        B.board_from_session = lambda sid, r: ran.append("board") or ("ok", "")
        B.task_hook = lambda sid, r: ran.append("task")
        items = [("i1", ("tree", {})), ("i2", ("spawn", {})), ("i3", ("shared", {})), ("i4", ("sref", {})),
                 ("i5", {"op": "x"}), (None, ("task", {}))]
        try:
            B.role_users = lambda: {me: {"kinds": ["devbox"]}}
            B._relay_talkto_items("aaaaaaaaaaa1", "/nonexistent", items)
            self.assertEqual(out, [("i1", "denied"), ("i2", "denied"), ("i3", "denied"), ("i4", "denied"), ("i5", "denied")])
            self.assertEqual(ran, ["task"])              # its status reports still go
            out.clear(), ran.clear()
            B.role_users = lambda: {}
            B._relay_talkto_items("aaaaaaaaaaa1", "/nonexistent", items[:1] + items[4:5])
            self.assertEqual(ran, ["tree", "board"])
        finally:
            for n, v in saved.items():
                setattr(B, n, v)

    def wait_first(self):
        for _ in range(50):
            if self.first:
                break
            time.sleep(0.02)
        return self.first

    # (4)
    def test_a_register_not_roots_is_none(self):
        self.more_setup()
        B.role_users = self.saved["role_users"]
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"users": {"dutyuser": {"kinds": ["devbox"]}}}, f)
        saved = (B.ROLE_USERS_PATH, G.ROLE_USERS_PATH)
        B.ROLE_USERS_PATH = G.ROLE_USERS_PATH = f.name
        try:
            self.assertEqual(B.role_users(), {})       # owned by whoever runs the tests, not root
            self.assertEqual(G._role_users(), {})
        finally:
            B.ROLE_USERS_PATH, G.ROLE_USERS_PATH = saved
            os.unlink(f.name)


class AdminGroupShareTest(unittest.TestCase):
    def test_the_admin_group_reads_when_it_looks(self):
        saved = (B.in_admin_group, B.role_users)
        B.in_admin_group = lambda u: u == "dana"
        B.role_users = lambda: {}
        try:
            meta = {"id": "aaaaaaaaaaa1", "preset": "claude-tui", "shared_read": ["@admin"]}
            self.assertIsNone(B.share_mode(meta, "dana"))      # not a role user's backend: counts for nothing
            B.role_users = lambda: {B.getpass.getuser(): {"kinds": ["devbox"]}}
            meta = {"id": "aaaaaaaaaaa1", "preset": "claude-tui", "shared_read": ["@admin"]}
            self.assertEqual(B.share_mode(meta, "dana"), "read")
            self.assertIsNone(B.share_mode(meta, "carol"))
            self.assertIsNone(B.share_mode(dict(meta, shared_read=[]), "dana"))
            # never write, never an Email session's
            self.assertIsNone(B.share_mode(dict(meta, preset="mail-tui"), "dana"))
        finally:
            B.in_admin_group, B.role_users = saved
        self.assertFalse(B.in_admin_group("@admin"))
        self.assertFalse(B.in_admin_group("*"))

    def test_the_gateway_asks_the_owners_for_the_admin_group(self):
        saved = (G._load_shares_index, G._in_admin_group, G._tree_owners_for, G.backend_socket_path_for)
        G._load_shares_index = lambda: {"@admin": ["dutyuser"]}
        G._in_admin_group = lambda u: u == "dana"
        G._tree_owners_for = lambda u: []
        asked = []
        G.backend_socket_path_for = lambda o: asked.append(o) or (_ for _ in ()).throw(KeyError(o))
        try:
            G.shared_sessions_for("carol")
            self.assertEqual(asked, [])
            G.shared_sessions_for("dana")
            self.assertEqual(asked, ["dutyuser"])
        finally:
            G._load_shares_index, G._in_admin_group, G._tree_owners_for, G.backend_socket_path_for = saved


class GatewayRoleSpawnTest(unittest.TestCase):
    def setUp(self):
        self.saved = {n: getattr(G, n) for n in ("_role_users", "_is_role_admin", "backend_request", "backend_socket_path_for")}
        G._role_users = lambda: {"dutyuser": {"kinds": ["devbox"], "spawn_by": ["root", "dana"],
                                             "viewers": ["dana", "bad user", "dutyuser"]}}
        G._is_role_admin = lambda u: u in ("root", "dana")
        G.backend_socket_path_for = lambda u: f"/nonexistent/{u}.sock"
        self.calls = []

        class Resp:
            status = 200

            def __init__(s, obj):
                s.obj = obj

            def read(s):
                return json.dumps(s.obj).encode()

        class Conn:
            def close(s):
                pass

        def req(path, method, url, body=None, headers=None, timeout=60):
            self.calls.append((path, method, url, json.loads(body)))
            return Conn(), Resp({"ok": True, "id": "r00000000001", "label": "監査"})
        G.backend_request = req

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(G, n, v)

    def ask(self, who, **kw):
        return G.peer_handle(who, dict({"op": "role_spawn", "owner": "dutyuser", "kind": "devbox",
                                        "label": "監査", "task": "t"}, **kw))

    # (2)
    def test_who_may_ask_and_for_whom(self):
        self.assertFalse(self.ask("carol")["ok"])                       # not an administrator
        self.assertFalse(self.ask("dana", owner="bob")["ok"])           # not registered
        self.assertFalse(self.ask("dana", kind="mail")["ok"])
        self.assertEqual(self.calls, [])
        self.assertEqual(self.ask("dana"), {"ok": True, "id": "r00000000001", "label": "監査"})
        self.assertEqual(self.calls[-1], ("/nonexistent/dutyuser.sock", "POST", "/role-spawn",
                                          {"label": "監査", "task": "t", "by": "dana"}))
        self.assertTrue(self.ask("root")["ok"])
        self.assertEqual(self.calls[-1][3], {"label": "監査", "task": "t", "by": "root"})

    def test_only_who_the_register_names(self):
        G._role_users = lambda: {"dutyuser": {"kinds": ["devbox"]}}         # no spawn_by: root alone
        self.assertFalse(self.ask("dana")["ok"])
        self.assertEqual(self.calls, [])
        self.assertTrue(self.ask("root")["ok"])
        G._role_users = lambda: {"dutyuser": {"kinds": ["devbox"], "spawn_by": ["carol"]}}
        self.assertFalse(self.ask("carol")["ok"])                       # named, but not an administrator

    def test_admin_group(self):
        G._is_role_admin = self.saved["_is_role_admin"]
        self.assertTrue(G._is_role_admin("root"))
        self.assertFalse(G._is_role_admin("nosuchuser-xyz"))


if __name__ == "__main__":
    unittest.main()
