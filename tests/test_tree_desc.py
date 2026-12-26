"""A branch's 説明 (2026-12-15, the user via the aiza 担当): one per
node, up to 600 characters, rewritten by who wrote it or the tree's owner, the
old text kept in the history, seen as the node is; a leak check (mail address,
key shape, a member's name -- said without the words); aiza-tree split --desc
(required from a session), aiza-tree desc, find --no-desc, and the tree shown
with it.

    python3 -m unittest discover -s tests -p test_tree_desc.py -v
"""
import importlib.machinery
import importlib.util
import json
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from test_shared_search import B
from test_tree_store import load as load_store

ROOT = Path(__file__).resolve().parent.parent
S1 = "aaaaaaaaaa01"


class StoreDescTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.S = load_store(self.tmp.name)
        self.S.in_lab = lambda u: u in {"alice", "bob", "carol"}
        self.S.notify_members = lambda *a: None
        self.S.lab_names = lambda: {"taro yamada", "taro", "yamada", "山田"}
        self.top = self.S.handle("alice", {"op": "add", "title": "研究", "visibility": "lab"})["node"]

    def add(self, user, **kw):
        return self.S.handle(user, dict({"op": "add", "parent": self.top["id"]}, **kw))["node"]

    def history(self, nid):
        with open(self.S.HISTORY) as f:
            return [r for r in map(json.loads, f) if r["id"] == nid]

    def test_add_with_a_desc_and_rewrite_it(self):
        n = self.add("alice", title="枝", desc="何を: 説明の欄。\nなぜ: 続きのため。\n済み: 配備")
        self.assertEqual(n["desc"]["text"], "何を: 説明の欄。\nなぜ: 続きのため。\n済み: 配備")
        self.assertEqual(n["desc"]["by"], "alice")
        self.S.handle("alice", {"op": "desc", "id": n["id"], "text": "書き直した"})
        self.assertEqual(self.S.load()[n["id"]]["desc"]["text"], "書き直した")
        rows = self.history(n["id"])
        self.assertEqual(next(r for r in rows if r["op"] == "add")["changes"]["desc"], "何を: 説明の欄。\nなぜ: 続きのため。\n済み: 配備")
        self.assertEqual(rows[-1]["op"], "desc")
        self.assertEqual(rows[-1]["changes"]["text"], "書き直した")
        self.assertEqual(rows[-1]["changes"]["old"], "何を: 説明の欄。\nなぜ: 続きのため。\n済み: 配備")
        # the same text again: nothing written
        self.S.handle("alice", {"op": "desc", "id": n["id"], "text": "書き直した"})
        self.assertEqual(len(self.history(n["id"])), len(rows))

    def test_without_a_desc_on_the_page(self):
        n = self.add("alice", title="枝")
        self.assertNotIn("desc", n)

    def test_who_rewrites_it(self):
        # bob, a member of the tree, writes it first; then only bob or the tree's owner (alice)
        self.S.handle("alice", {"op": "update", "id": self.top["id"], "members": ["bob", "carol"]})
        n = self.add("bob", title="bob の枝")
        self.S.handle("bob", {"op": "desc", "id": n["id"], "text": "bob が書いた"})
        with self.assertRaises(PermissionError):
            self.S.handle("carol", {"op": "desc", "id": n["id"], "text": "carol が書く"})
        self.S.handle("alice", {"op": "desc", "id": n["id"], "text": "木の持ち主が直した"})
        self.assertEqual(self.S.load()[n["id"]]["desc"]["by"], "alice")
        # now alice wrote it last: bob is no longer who wrote it, alice still the owner
        with self.assertRaises(PermissionError):
            self.S.handle("bob", {"op": "desc", "id": n["id"], "text": "また"})

    def test_seen_as_the_node_is(self):
        mine = self.S.handle("alice", {"op": "add", "title": "自分だけ"})["node"]
        self.S.handle("alice", {"op": "desc", "id": mine["id"], "text": "見えない説明"})
        seen = {n["id"]: n for n in self.S.handle("bob", {"op": "list"})["nodes"]}
        self.assertNotIn(mine["id"], seen)
        with self.assertRaises(LookupError):
            self.S.handle("bob", {"op": "desc", "id": mine["id"], "text": "x"})
        shared = self.add("alice", title="座の中", desc="見える説明")
        seen = {n["id"]: n for n in self.S.handle("bob", {"op": "list"})["nodes"]}
        self.assertEqual(seen[shared["id"]]["desc"]["text"], "見える説明")

    def test_length_and_characters(self):
        n = self.add("alice", title="枝")
        long = "あ" * self.S.DESC_MAX              # 10 000 since 2026-12-15 (600 before)
        self.S.handle("alice", {"op": "desc", "id": n["id"], "text": long})
        for bad in ("", "   ", long + "あ", "a\x00b", "a\tb", None, 5):
            with self.assertRaises(ValueError, msg=repr(bad)):
                self.S.handle("alice", {"op": "desc", "id": n["id"], "text": bad})
        with self.assertRaises(ValueError):
            self.add("alice", title="長い", desc=long + "あ")

    def test_leak_check_never_says_the_words(self):
        n = self.add("alice", title="枝")
        cases = {
            "連絡は someone@example.ac.jp へ": "メールアドレス",
            "鍵 sk-ant-abcdefghijklmnop0123 を使う": "鍵",
            "ghp_abcdefghijklmnopqrstuvwxyz0123 で": "鍵",
            "-----BEGIN OPENSSH PRIVATE KEY-----": "鍵",
            "値 QWxhZGRpbjpvcGVuIHNlc2FtZQ0123456789abcdefXYZ": "鍵",
            "Yamada さんに聞く": "名前に見える語があります(人の名前は書かない)",
            "山田さんの件": "名前に見える語があります(人の名前は書かない)",
        }
        for text, why in cases.items():
            with self.assertRaises(ValueError, msg=text) as cm:
                self.S.handle("alice", {"op": "desc", "id": n["id"], "text": text})
            self.assertIn(why, str(cm.exception))
            for word in ("someone", "sk-ant", "ghp_", "Yamada", "山田", "QWxh"):
                self.assertNotIn(word, str(cm.exception))
        with self.assertRaises(ValueError):
            self.add("alice", title="枝2", desc="someone@example.ac.jp")
        self.assertFalse(any(x["title"] == "枝2" for x in self.S.load().values()))
        # ordinary words pass: a commit's 40 hex, a sha256's 64 hex, a path, a dated name, a word that
        # only contains a name's letters
        ok = ("コミット 0123456789abcdef0123456789abcdef01234567 を配備。sha256 " + "ab12" * 16 + "。"
              "md5 0123456789abcdef0123456789abcdef。"
              "/opt/aiza/static の tree.js、aiza-limit-resume-20261214。"
              "taroimo の件、yamadaya でなく。https://example.com/a は可。abc123def456ghi789jkl01 は 23 字")
        self.S.handle("alice", {"op": "desc", "id": n["id"], "text": ok})
        # 24 or more letters and digits mixed: key-like (低b); 32/40/64 hex only allowed (md5 too: deploys)
        for bad in ("abc123def456ghi789jkl012", "0123456789abcdef0123456789abcdef0", "ab12" * 16 + "c"):
            with self.assertRaises(ValueError, msg=bad) as cm:
                self.S.handle("alice", {"op": "desc", "id": n["id"], "text": "値 " + bad})
            self.assertIn("鍵", str(cm.exception))
            self.assertNotIn(bad, str(cm.exception))
        # a note too since 2026-12-15 (the user)
        with self.assertRaises(ValueError) as cm:
            self.S.handle("alice", {"op": "note", "id": n["id"], "text": "someone@example.ac.jp"})
        self.assertNotIn("example", str(cm.exception))

    def test_lab_names_from_gecos(self):
        S = load_store(self.tmp.name)
        import grp
        import pwd
        g = grp.struct_group(("sandboxusers", "x", 900, ["u1", "u2"]))
        users = {"u1": "Hanako Mihon,,,", "u2": "", "u3": "Not In Lab"}

        def getpwnam(u):
            return pwd.struct_passwd((u, "x", 1000, 1000, users[u], "/", "/bin/sh"))
        with unittest.mock.patch.object(S.grp, "getgrnam", lambda n: g), \
                unittest.mock.patch.object(S.pwd, "getpwnam", getpwnam), \
                unittest.mock.patch.object(S.pwd, "getpwall", lambda: []):
            self.assertEqual(S.lab_names(), {"hanako mihon", "hanako", "mihon"})


class SessionDescTest(unittest.TestCase):
    def setUp(self):
        self.me = B.getpass.getuser()
        self.nodes = [
            {"id": "n0000000000a1", "title": "研究", "owner": self.me, "links": {"session": S1}, "linked_ts": 1,
             "desc": {"text": "上の説明。" * 30, "by": self.me}},
            {"id": "n0000000000a2", "title": "説明なし", "owner": self.me, "parent": "n0000000000a1", "state": "open"},
            {"id": "n0000000000a3", "title": "説明あり", "owner": self.me, "parent": "n0000000000a1", "state": "open",
             "desc": {"text": "下の説明。" * 30, "by": self.me}},
            {"id": "n0000000000a4", "title": "済んだ", "owner": self.me, "parent": "n0000000000a1", "state": "done"},
            {"id": "n0000000000a5", "title": "人の", "owner": "someone-else", "parent": "n0000000000a1", "state": "open"},
        ]
        self.calls = []

        def tree(req):
            self.calls.append(req)
            if req["op"] == "list":
                return {"ok": True, "nodes": self.nodes, "teams": []}
            return {"ok": True, "node": {"id": "n0000000000b1", "title": req.get("title"), "links": req.get("links") or {}}}
        for k, v in {"tree_call": tree, "load_meta": lambda sid: {"id": sid, "label": "x"},
                     "load_task": lambda sid: None}.items():
            p = unittest.mock.patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)

    def test_split_needs_a_desc_and_passes_it(self):
        st, msg = B._tree_from_session(S1, {"cmd": "split", "title": "枝"})
        self.assertEqual(st, "failed")
        self.assertIn("--desc", msg)
        self.assertFalse([c for c in self.calls if c["op"] == "add"])
        st, msg = B._tree_from_session(S1, {"cmd": "split", "title": "枝", "desc": "何を・なぜ・済み"})
        self.assertEqual(st, "ok", msg)
        add = [c for c in self.calls if c["op"] == "add"][-1]
        self.assertEqual(add["desc"], "何を・なぜ・済み")

    def test_from_the_email_box(self):
        """漏洩対策's review: from the Email box a 説明 is not needed; one written there is marked
        private (案B, 2026-12-15: it replaced "only on a branch nobody else sees") -- the store shows it
        to its writer only, on any branch."""
        with unittest.mock.patch.object(B, "spawn_kind_of", lambda sid: "mail"):
            st, msg = B._tree_from_session(S1, {"cmd": "split", "title": "枝"})
            self.assertEqual(st, "ok", msg)
            self.assertNotIn("desc", [c for c in self.calls if c["op"] == "add"][-1])
            st, msg = B._tree_from_session(S1, {"cmd": "split", "title": "枝", "desc": "件の種類"})
            self.assertEqual(st, "ok", msg)
            self.assertEqual([c for c in self.calls if c["op"] == "add"][-1]["desc"], "件の種類")
            self.assertIs([c for c in self.calls if c["op"] == "add"][-1]["private"], True)
            st, msg = B._tree_from_session(S1, {"cmd": "desc", "id": "n0000000000a2", "text": "件の種類"})
            self.assertEqual(st, "ok", msg)
            self.assertIs(self.calls[-1]["private"], True)
            st, msg = B._tree_from_session(S1, {"cmd": "note", "id": "n0000000000a2", "text": "件の種類"})
            self.assertEqual(st, "ok", msg)
            self.assertIs(self.calls[-1]["private"], True)
            # shared: the root seen in the lab, or a member on a branch -- written, marked private
            for change in ({"visibility": "lab"}, {"members": ["bob"]}):
                self.calls.clear()
                saved = dict(self.nodes[0])
                self.nodes[0].update(change)
                try:
                    st, msg = B._tree_from_session(S1, {"cmd": "split", "title": "枝", "desc": "件の種類"})
                    self.assertEqual(st, "ok", msg)
                    self.assertIs([c for c in self.calls if c["op"] == "add"][-1]["private"], True)
                    st, msg = B._tree_from_session(S1, {"cmd": "desc", "id": "n0000000000a2", "text": "件の種類"})
                    self.assertEqual(st, "ok", msg)
                    self.assertIs(self.calls[-1]["private"], True)
                finally:
                    self.nodes[0].clear(); self.nodes[0].update(saved)
        # not from the Email box: nothing marked
        st, msg = B._tree_from_session(S1, {"cmd": "note", "id": "n0000000000a2", "text": "x"})
        self.assertNotIn("private", self.calls[-1])
        # elsewhere a 説明 is needed whatever the tree
        with unittest.mock.patch.object(B, "spawn_kind_of", lambda sid: "devbox"):
            st, msg = B._tree_from_session(S1, {"cmd": "split", "title": "枝"})
            self.assertEqual(st, "failed")

    def test_desc_command(self):
        st, msg = B._tree_from_session(S1, {"cmd": "desc", "id": "n0000000000a2", "text": "書いた"})
        self.assertEqual(st, "ok", msg)
        self.assertEqual(self.calls[-1], {"op": "desc", "id": "n0000000000a2", "text": "書いた"})
        st, msg = B._tree_from_session(S1, {"cmd": "desc", "id": "n0000000000ff", "text": "x"})
        self.assertEqual(st, "failed")

    def test_find_no_desc(self):
        st, msg = B._tree_from_session(S1, {"cmd": "find", "q": "", "no_desc": True})
        self.assertEqual(st, "ok")
        self.assertIn("n0000000000a2", msg)
        for other in ("n0000000000a1", "n0000000000a3", "n0000000000a4", "n0000000000a5"):
            self.assertNotIn(other, msg)

    def test_show_has_the_descs(self):
        st, msg = B._tree_from_session(S1, {"cmd": "show"})
        self.assertEqual(st, "ok")
        self.assertIn("📄 " + "上の説明。" * 30, msg)              # its own branch in full
        self.assertIn("📄 " + ("下の説明。" * 30)[:80] + "…", msg)  # the others cut

    def test_own_branch_whole_others_their_first_line(self):
        # 作る物2: the session's own branch, its 説明 and every note in full, lines kept; below it, the
        # first line of the 説明 and of the last 3 notes
        own = next(n for n in self.nodes if n["id"] == "n0000000000a1")
        kid = next(n for n in self.nodes if n.get("parent") == own["id"])
        own["desc"] = {"text": "一行目\n二行目", "by": "u"}
        own["notes"] = [{"ts": i, "text": f"ノート{i}\n手順{i}"} for i in range(8)]
        kid["notes"] = [{"ts": i, "text": f"子のノート{i}\n続き"} for i in range(5)]
        st, msg = B._tree_from_session(S1, {"cmd": "show"})
        self.assertIn("📄 一行目\n", msg)
        self.assertIn("二行目", msg)
        for i in range(8):
            self.assertIn(f"📝 ノート{i}\n", msg)
            self.assertIn(f"手順{i}", msg)
        self.assertNotIn("子のノート1", msg)
        self.assertIn("📝 子のノート4…", msg)
        self.assertIn("ほか 2 件", msg)

    def test_desc_versions(self):
        # 作る物3: aiza-tree history --desc
        rows = [{"ts": 1, "user": "u", "op": "add", "id": "n0000000000a2", "changes": {"desc": "最初の説明"}},
                {"ts": 2, "user": "u", "op": "note", "id": "n0000000000a2", "changes": {"text": "ノート"}},
                {"ts": 3, "user": "v", "op": "desc", "id": "n0000000000a2", "changes": {"text": "(本人だけ)"}},
                {"ts": 4, "user": "u", "op": "desc", "id": "n0000000000a2", "changes": {"text": "今の説明\n二行目"}}]
        real = B.tree_call
        with unittest.mock.patch.object(B, "tree_call", lambda req: {"history": rows} if req["op"] == "history" else real(req)):
            st, msg = B._tree_from_session(S1, {"cmd": "history", "id": "n0000000000a2", "desc": True})
        self.assertEqual(st, "ok", msg)
        self.assertLess(msg.index("最初の説明"), msg.index("(本人だけ)"))
        self.assertLess(msg.index("(本人だけ)"), msg.index("今の説明\n二行目"))
        self.assertNotIn("ノート", msg)                     # 説明 only


class CliDescTest(unittest.TestCase):
    def setUp(self):
        loader = importlib.machinery.SourceFileLoader("aiza_tree_cli_desc", str(ROOT / "bin" / "aiza-tree"))
        self.T = importlib.util.module_from_spec(importlib.util.spec_from_loader("aiza_tree_cli_desc", loader))
        loader.exec_module(self.T)

    def test_desc_and_find_no_desc(self):
        sent = []

        def fake_send(req):
            sent.append(req)
            return 0
        with unittest.mock.patch.dict("os.environ", {"AIZA_TALKTO": ""}), unittest.mock.patch("sys.stderr"):
            self.assertEqual(self.T.main(["desc", "n0000000000a1"]), 2)
            self.assertEqual(self.T.main(["desc", "bad", "文"]), 2)
        self.assertIn("aiza-tree desc", self.T.HELP)
        self.assertIn("--no-desc", self.T.HELP)
        self.assertIn("--desc", self.T.HELP)

    def test_the_email_boxs_rule(self):
        """(b): the Email box's rule says what a 説明 from there may hold; the others' do not."""
        self.assertIn("メールの中身", B.aiza_rule_text("host", mail=True))
        self.assertIn("件の種類だけ", B.aiza_rule_text("host", mail=True))
        self.assertNotIn("件の種類だけ", B.aiza_rule_text("container"))
        import sys
        sys.path.insert(0, str(ROOT / "lib"))
        import aiza_status
        self.assertIn(aiza_status.MAIL_TREE_RULE, aiza_status.rule_for(watch=True))
        self.assertNotIn(aiza_status.MAIL_TREE_RULE, aiza_status.rule_for(tree=True))

    def test_rule_says_split_with_desc(self):
        import sys
        sys.path.insert(0, str(ROOT / "lib"))
        import aiza_status
        self.assertIn("--desc", aiza_status.TREE_RULE)
        self.assertIn("済みの条件", aiza_status.TREE_RULE)


if __name__ == "__main__":
    unittest.main()
