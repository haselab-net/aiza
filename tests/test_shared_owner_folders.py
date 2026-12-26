"""「共有されたもの」の 📁 <owner> in the owner's folders' shape (2026-12-08, the user via the aiza 担当):
the owner's backend gives a viewer, for each session it shares with them, the names of the folders it is in
(top first) -- never a folder's id, never a folder holding nothing shared with them, never for an Email box's,
the host's or root's session; for the work tree, only for the owner's own roots the viewer may see.
aiza-gateway passes the trees' to the page and keeps the names out of what a session reads (peer list).

    python3 -m unittest discover -s tests -v
"""
import json
import tempfile
import unittest
from pathlib import Path

from test_shared_search import B
from test_gateway_login import load_gateway

G = load_gateway()

DOC = {"folders": [{"id": "fa", "name": "研究"}, {"id": "fb", "name": "下書き", "parent": "fa"},
                   {"id": "fc", "name": "秘密の計画"}, {"id": "fl", "name": "輪", "parent": "fl"}],
       "assign": {"s0000000000a": "fb", "s0000000000b": "fa", "s0000000000c": "fb", "s0000000000d": "fb"}}


class OwnerFoldersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.dirs = []
        metas = {
            "s0000000000a": {"preset": "claude-tui", "shared_with": ["bob"]},                       # devbox, in 研究/下書き
            "s0000000000b": {"preset": "claude-tui", "shared_read": ["*"]},                         # devbox, in 研究
            "s0000000000c": {"preset": "mail-tui", "shared_with": ["bob"]},                         # an Email box's
            "s0000000000d": {"preset": "claude-tui"},                                               # not shared
            "s0000000000e": {"preset": "claude-tui", "shared_with": ["bob"]},                       # in no folder
        }
        self.metas = {}
        for sid, m in metas.items():
            (root / sid).mkdir()
            self.dirs.append(root / sid)
            self.metas[sid] = dict(m, id=sid, label=sid, stopped=True, created_ts=1, share_folder=["forged"])
        places = {"s0000000000c": "mail"}
        stubs = {
            "iter_session_dirs": lambda: list(self.dirs),
            "load_meta": lambda sid: dict(self.metas[sid]) if sid in self.metas else None,
            "apply_archive_on_exit": lambda sid: None,
            "load_folders": lambda: json.loads(json.dumps(DOC)),
            "_place_checked_folder": lambda doc, sid, fid: fid,
            "spawn_kind_of": lambda sid: places.get(sid, "devbox"),
            "ensure_watcher": lambda sid: None,
            "folder_shared_at": lambda meta, u: None,
            "usage_summary": lambda sid: None,
        }
        self.saved = {k: getattr(B, k) for k in stubs}
        for k, v in stubs.items():
            setattr(B, k, v)
        B._shared_tree_folders_cache.clear()

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(B, k, v)
        self.tmp.cleanup()

    def test_names_top_first_and_a_loop_gives_none(self):
        self.assertEqual(B.shared_folder_names(DOC, "fb"), ["研究", "下書き"])
        self.assertEqual(B.shared_folder_names(DOC, None), [])
        self.assertEqual(B.shared_folder_names(DOC, "nope"), [])
        self.assertEqual(B.shared_folder_names(DOC, "fl"), ["輪"])          # its own parent: once, no hang

    def test_a_viewers_list_has_the_folders_of_what_is_shared_with_them(self):
        got = {m["id"]: m.get("share_folder") for m in B.list_sessions(on_behalf_of="bob")}
        self.assertEqual(got, {"s0000000000a": ["研究", "下書き"], "s0000000000b": ["研究"],
                               "s0000000000c": None,               # an Email box's: no names (その他)
                               "s0000000000e": None})              # in no folder (and the meta's own forged value dropped)
        blob = json.dumps(B.list_sessions(on_behalf_of="bob"), ensure_ascii=False)
        for x in ("秘密の計画", "fa", "fb", "fc"):                 # a folder with nothing shared, and no ids
            self.assertNotIn(f'"{x}"', blob)
        self.assertNotIn("s0000000000d", blob)

    def test_the_owners_own_list_is_unchanged(self):
        self.assertTrue(all("share_folder" not in m or m["share_folder"] == ["forged"] for m in B.list_sessions()))

    def test_tree_roots_the_viewer_may_see(self):
        nodes = [
            {"id": "r1", "owner": "u", "visibility": "lab", "members": []},
            {"id": "r2", "owner": "u", "visibility": "self", "members": ["bob"]},
            {"id": "r3", "owner": "u", "visibility": "self", "members": []},          # not shared
            {"id": "r4", "owner": "v", "visibility": "lab", "members": []},           # someone else's
            {"id": "k1", "owner": "u", "parent": "r1", "visibility": "lab", "members": []},
        ]
        saved = (B.tree_call, B.tree_lab_users, B.tree_folders)

        def place(ns, me, doc=None):
            for n in ns:            # r2's place is guessed from its sessions: no name (漏洩対策 2026-12-09)
                n["folder"] = {"id": "fb", "how": "guess" if n["id"] == "r2" else "set"}
        B.tree_call = lambda req: {"user": "u", "nodes": [dict(n) for n in nodes]}
        B.tree_lab_users = lambda: [{"user": "u"}, {"user": "bob"}]
        B.tree_folders = place
        try:
            self.assertEqual(B.shared_tree_folders("bob"), {"r1": ["研究", "下書き"]})
            B._shared_tree_folders_cache.clear()
            self.assertEqual(B.shared_tree_folders("guest"), {})                       # not in the lab, no member
        finally:
            B.tree_call, B.tree_lab_users, B.tree_folders = saved


class GatewayTest(unittest.TestCase):
    def test_the_page_gets_the_trees_and_a_session_reads_no_names(self):
        calls = []

        class Resp:
            status, will_close = 200, True

            def __init__(self, body):
                self.body = json.dumps(body).encode()

            def getheader(self, k):
                return str(len(self.body))

            def read(self, n=None):
                return self.body

        class Conn:
            def close(self):
                pass
        body = {"sessions": [{"id": "s0000000000a", "share_folder": ["研究"]}], "tree_folders": {"r1": ["研究", 3]}}

        def req(sock, method, path, headers=None):
            calls.append(path)
            return Conn(), Resp(body)
        saved = (G.backend_request, G.backend_socket_path_for, G._load_shares_index, G._tree_owners_for)
        G.backend_request, G.backend_socket_path_for = req, lambda o: "/x"
        G._load_shares_index, G._tree_owners_for = (lambda: {"bob": ["u"]}), (lambda u: [])
        try:
            tf = {}
            s = G.shared_sessions_for("bob", tree_folders=tf)
            self.assertEqual((calls[-1], s[0]["share_folder"], tf), ("/sessions?tree_folders=1", ["研究"], {"u": {"r1": ["研究"]}}))
            r = G.peer_handle("bob", {"op": "list"})
            self.assertEqual(calls[-1], "/sessions")
            self.assertNotIn("share_folder", r["sessions"][0])
        finally:
            G.backend_request, G.backend_socket_path_for, G._load_shares_index, G._tree_owners_for = saved


if __name__ == "__main__":
    unittest.main()
