"""木だけ読めば仕事を続けられる (2026-12-15, the user's decision).

A branch's 説明 (what lasts) and its notes (what happens on the way) up to 10 000 characters, lines
allowed, both checked for names / mail addresses / keys; what an Email box's session writes is marked
private: its writer sees it, anyone else gets 「(本人だけ)」 -- in every answer of the store (nodes,
the history). A (続き) branch goes on with its 説明; a user's question becomes a branch's 説明 by itself.

    python3 -m unittest discover -s tests -p test_tree_by_tree.py -v
"""
import json
import tempfile
import unittest

from test_tree_store import load as load_store


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.S = load_store(self.tmp.name)
        self.S.in_lab = lambda u: u in {"alice", "bob", "carol"}
        self.S.notify_members = lambda *a: None
        self.S.lab_names = lambda: {"taro yamada", "taro", "yamada", "山田"}
        self.top = self.S.handle("alice", {"op": "add", "title": "研究", "visibility": "lab"})["node"]

    def call(self, user, **req):
        return self.S.redact_for(self.S.handle(user, req), user)

    def add(self, user, **kw):
        return self.call(user, op="add", parent=self.top["id"], **kw)["node"]

    def seen(self, user, nid):
        return next(n for n in self.call(user, op="list")["nodes"] if n["id"] == nid)

    # ---- 作る物4: 1万字、ノートも行を持てる、ノートにも同じ検査 ----
    def test_ten_thousand_characters_and_lines(self):
        long = "あ" * 10000
        n = self.add("alice", title="長い", desc=long)
        self.assertEqual(len(n["desc"]["text"]), 10000)
        with self.assertRaises(ValueError):
            self.add("alice", title="長すぎ", desc=long + "あ")
        self.call("alice", op="note", id=n["id"], text="手順:\n1. 作業場\n2. 試験")
        self.assertEqual(self.seen("alice", n["id"])["notes"][-1]["text"], "手順:\n1. 作業場\n2. 試験")
        self.call("alice", op="note", id=n["id"], text="い" * 10000)
        with self.assertRaises(ValueError):
            self.call("alice", op="note", id=n["id"], text="い" * 10001)

    def test_notes_are_checked_as_the_desc(self):
        n = self.add("alice", title="枝")
        for bad in ("送り先 someone@example.com", "鍵 ghp_" + "a" * 30, "山田さんに聞く"):
            with self.subTest(bad=bad[:6]), self.assertRaises(ValueError) as cm:
                self.call("alice", op="note", id=n["id"], text=bad)
            self.assertNotIn("example", str(cm.exception))
            self.assertNotIn("山田", str(cm.exception))
        self.assertNotIn("notes", self.seen("alice", n["id"]))

    def test_notes_say_who_and_more_are_kept(self):
        n = self.add("alice", title="枝")
        for i in range(self.S.NOTE_MAX + 5):
            self.call("alice", op="note", id=n["id"], text=f"n{i}")
        notes = self.seen("alice", n["id"])["notes"]
        self.assertEqual(len(notes), self.S.NOTE_MAX)
        self.assertEqual((notes[-1]["by"], notes[0]["text"]), ("alice", "n5"))

    # ---- 作る物5: Email の箱が書いた説明・ノートは本人だけ ----
    def test_what_an_email_box_writes_only_its_writer_sees(self):
        self.call("alice", op="update", id=self.top["id"], members=["bob"])
        n = self.add("alice", title="共有の枝", desc="メールの中身に触れる説明", private=True)
        self.call("alice", op="note", id=n["id"], text="メールの返事の下書きの場所", private=True)
        self.call("alice", op="note", id=n["id"], text="ふつうのノート")
        mine, bobs = self.seen("alice", n["id"]), self.seen("bob", n["id"])
        self.assertEqual(mine["desc"]["text"], "メールの中身に触れる説明")
        self.assertEqual([x["text"] for x in mine["notes"]], ["メールの返事の下書きの場所", "ふつうのノート"])
        self.assertEqual(bobs["desc"]["text"], "(本人だけ)")
        self.assertEqual([x["text"] for x in bobs["notes"]], ["(本人だけ)", "ふつうのノート"])
        # the history too: rows of add / desc / note
        rows = self.call("bob", op="history", id=n["id"])["history"]
        text = json.dumps(rows, ensure_ascii=False)
        self.assertNotIn("メールの中身", text)
        self.assertNotIn("下書き", text)
        self.assertIn("ふつうのノート", text)
        self.assertIn("メールの中身", json.dumps(self.call("alice", op="history", id=n["id"]), ensure_ascii=False))
        # rewritten without the mark: the old private one stays hidden in the history
        self.call("alice", op="desc", id=n["id"], text="ふつうの説明")
        self.assertEqual(self.seen("bob", n["id"])["desc"]["text"], "ふつうの説明")
        rows = self.call("bob", op="history", id=n["id"])["history"]
        self.assertEqual(rows[-1]["changes"]["old"], "(本人だけ)")
        # the answer of a write is the writer's own; recent rows as history
        recent = self.call("bob", op="recent", since=0)["history"]
        self.assertNotIn("メールの中身", json.dumps(recent, ensure_ascii=False))

    def test_the_page_never_marks(self):
        # private is the backend's word only when it says so; nothing else hides anything
        n = self.add("alice", title="枝", desc="ふつう", private="yes")
        self.assertNotIn("private", n["desc"])

    # ---- 作る物6 の土台: 自動の説明・(続き) ----
    def test_auto_desc_is_cut_and_dropped_when_it_fails(self):
        n = self.add("alice", title="問い", desc_auto="あ" * 10050)
        self.assertEqual(len(n["desc"]["text"]), 10000)
        self.assertTrue(n["desc"]["text"].endswith("…"))
        self.assertTrue(n["desc"]["auto"])
        n = self.add("alice", title="問い", desc_auto="山田さんに送って")
        self.assertNotIn("desc", n)

    def test_an_auto_desc_is_anyones_to_write(self):
        self.call("alice", op="update", id=self.top["id"], members=["bob", "carol"])
        n = self.add("bob", title="問い", desc_auto="何かを調べる")
        self.call("carol", op="desc", id=n["id"], text="carol が書いた")   # may write the node
        self.assertEqual(self.seen("alice", n["id"])["desc"]["by"], "carol")
        self.assertNotIn("auto", self.seen("alice", n["id"])["desc"])

    def test_a_continuation_goes_on_with_its_desc(self):
        a = self.add("alice", title="仕事", desc="何を・なぜ・済み", private=True)
        self.call("alice", op="update", id=a["id"], state="done")
        c = self.call("alice", op="add", parent=self.top["id"], title="仕事(続き)", continues=a["id"])["node"]
        self.assertEqual(c["desc"]["text"], "何を・なぜ・済み")
        self.assertTrue(c["desc"]["private"])                     # its writer's mark goes with it
        self.assertTrue(c["desc"]["auto"])
        self.call("alice", op="update", id=self.top["id"], members=["bob"])
        self.assertEqual(self.seen("bob", c["id"])["desc"]["text"], "(本人だけ)")


    # ---- 監査 ----
    def test_a_nodes_notes_have_a_total(self):
        # the oldest go once all of one node's notes pass NOTE_TOTAL_MAX characters
        n = self.add("alice", title="枝")
        for i in range(12):
            self.call("alice", op="note", id=n["id"], text=f"{i}" + "あ" * 9990)
        notes = self.seen("alice", n["id"])["notes"]
        self.assertLessEqual(sum(len(x["text"]) for x in notes), self.S.NOTE_TOTAL_MAX)
        self.assertEqual(notes[-1]["text"][:2], "11")
        self.assertEqual(len(notes), 10)

    def test_the_old_box_notes_are_marked_once(self):
        # what an Email box's session wrote before the mark, marked by the history's via
        self.call("alice", op="update", id=self.top["id"], members=["bob"])
        self.S._via.v = "session:aaaaaaaaaa09"                             # the box's session
        n = self.add("alice", title="枝", desc="箱が前に書いた説明")
        self.S.handle("alice", {"op": "note", "id": n["id"], "text": "箱が前に書いたノート"})
        self.S._via.v = "session:aaaaaaaaaa01"                             # a devbox session
        self.S.handle("alice", {"op": "note", "id": n["id"], "text": "devbox のノート"})
        self.S._via.v = None
        self.assertEqual(self.seen("bob", n["id"])["desc"]["text"], "箱が前に書いた説明")
        with self.assertRaises(ValueError):
            self.call("alice", op="private_by_via", sessions=["../x"])
        r = self.call("bob", op="private_by_via", sessions=["aaaaaaaaaa09"])     # only one's own rows
        self.assertEqual(r["marked"], 0)
        r = self.call("alice", op="private_by_via", sessions=["aaaaaaaaaa09"])
        self.assertEqual(r["marked"], 2)
        bobs = self.seen("bob", n["id"])
        self.assertEqual(bobs["desc"]["text"], "(本人だけ)")
        self.assertEqual([x["text"] for x in bobs["notes"]], ["(本人だけ)", "devbox のノート"])
        rows = json.dumps(self.call("bob", op="history", id=n["id"])["history"], ensure_ascii=False)
        self.assertNotIn("箱が前に書いた", rows)                             # the old rows too
        self.assertIn("devbox のノート", rows)
        self.assertNotIn("箱が前に書いた", json.dumps(self.call("bob", op="recent", since=0), ensure_ascii=False))
        self.assertIn("箱が前に書いたノート", json.dumps(self.call("alice", op="history", id=n["id"]), ensure_ascii=False))
        self.assertEqual(self.call("alice", op="private_by_via", sessions=["aaaaaaaaaa09"])["marked"], 0)

    def test_rows_by_the_box_sessions_are_its(self):
        # by the via in the kept set, not by the text a node still has -- a 説明 replaced since,
        # a note gone out of the window
        self.call("alice", op="update", id=self.top["id"], members=["bob"])
        n = self.add("alice", title="枝")
        self.S._via.v = "session:aaaaaaaaaa09"
        self.S.handle("alice", {"op": "desc", "id": n["id"], "text": "箱の古い説明"})
        self.S.handle("alice", {"op": "note", "id": n["id"], "text": "箱の落ちたノート"})
        self.S._via.v = "session:aaaaaaaaaa01"
        self.S.handle("alice", {"op": "desc", "id": n["id"], "text": "devbox の説明"})
        self.S._via.v = None
        nodes = self.S.load(); nodes[n["id"]]["notes"] = []; self.S.save(nodes)       # gone out of the window
        self.call("alice", op="private_by_via", sessions=["aaaaaaaaaa09"])
        for op in ({"op": "history", "id": n["id"]}, {"op": "recent", "since": 0}):
            rows = json.dumps(self.call("bob", **op), ensure_ascii=False)
            self.assertNotIn("箱の", rows, op)
            self.assertIn("devbox の説明", rows)
        self.assertIn("箱の古い説明", json.dumps(self.call("alice", op="history", id=n["id"]), ensure_ascii=False))
        self.assertEqual(json.load(open(self.S.PRIVATE_VIAS)), {"alice": ["aaaaaaaaaa09"]})
        # read on from where it stopped: a row written after (not through a private note) still the box's
        self.S._via.v = "session:aaaaaaaaaa09"
        self.S.handle("alice", {"op": "desc", "id": n["id"], "text": "箱の後の説明"})
        self.S._via.v = None
        nodes = self.S.load(); nodes[n["id"]]["desc"].pop("private", None); self.S.save(nodes)
        self.assertNotIn("箱の後の説明", json.dumps(self.call("bob", op="history", id=n["id"]), ensure_ascii=False))
        self.assertGreater(self.S._box_cache["pos"], 0)

    # ---- whose words they are ----
    BOX = "aaaaaaaaaa09"

    def share(self, *who):
        self.call("alice", op="update", id=self.top["id"], members=sorted({"bob", *who}))

    def out(self, user, nid=None):
        """All `user` gets of the tree: the list, the history of nid, the recent rows."""
        got = [self.call(user, op="list"), self.call(user, op="recent", since=0)]
        return json.dumps(got + ([self.call(user, op="history", id=nid)] if nid else []), ensure_ascii=False)

    def closed_with(self, text, **more):
        n = self.add("alice", title="箱の枝")
        self.call("alice", op="desc", id=n["id"], text=text, **more)
        self.call("alice", op="update", id=n["id"], state="done")
        return n

    def test_a_copied_desc_stays_its_writers(self):
        self.share("carol")
        n = self.closed_with("ひみつの説明", private=True)
        c = self.add("bob", title="続き", continues=n["id"])
        self.assertTrue(self.S.load()[c["id"]]["desc"]["private"])
        for who in ("bob", "carol"):
            self.assertNotIn("ひみつ", self.out(who, c["id"]), who)
        self.assertIn("ひみつ", self.out("alice", c["id"]))

    def test_a_replaced_desc_stays_its_writers(self):
        self.share("carol")
        n = self.closed_with("ひみつの説明", private=True)
        c = self.add("bob", title="続き", continues=n["id"])
        r = self.call("bob", op="desc", id=c["id"], text="ボブの説明")
        self.assertNotIn("ひみつ", json.dumps(r, ensure_ascii=False))
        for who in ("bob", "carol"):
            got = self.out(who, c["id"])
            self.assertNotIn("ひみつ", got, who)
            self.assertIn("ボブの説明", got)
        self.assertIn("ひみつ", self.out("alice", c["id"]))

    def test_the_rows_from_before_say_no_writer(self):
        # rows as an older store wrote them: marked private, but not whose; and one with no mark at all
        self.share("carol")
        n = self.closed_with("ひみつの説明", private=True)
        c = self.add("bob", title="続き", continues=n["id"])
        self.call("bob", op="desc", id=c["id"], text="ボブの説明")
        with open(self.S.HISTORY) as f:
            rows = [json.loads(x) for x in f]
        for r in rows:
            for k in ("text_by", "old_by"):
                r["changes"].pop(k, None)
        with open(self.S.HISTORY, "w") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)
        self.S._box_cache.clear()
        for who in ("bob", "carol"):
            self.assertNotIn("ひみつ", self.out(who, c["id"]), who)
        self.assertIn("ひみつ", self.out("alice", c["id"]))

    def test_a_box_sessions_state_line_is_its_owners(self):
        self.share("carol")
        n = self.add("alice", title="枝", links={"session": self.BOX}, ball={"kind": "ai", "text": "ひみつ1", "private": True})
        ball = lambda i, **kw: self.call("alice", op="ball", session=self.BOX, ball=dict({"kind": "ai", "text": f"ひみつ{i}"}, **kw), private=True)
        r = ball(2)
        self.assertEqual(r["changed"], [n["id"]])
        ball(3, kind="person", who="alice")
        ball(4)                                                             # before_turn keeps the one before
        self.call("alice", op="decide", id=n["id"], session=self.BOX, how="keep", text="ひみつ5", private=True)
        self.call("alice", op="decide", id=n["id"], session=self.BOX, how="check")      # the text goes on
        self.assertIn("ひみつ5", self.S.load()[n["id"]]["ball"]["text"])
        self.assertNotIn("ひみつ", self.out("bob", n["id"]))
        got = self.seen("bob", n["id"])
        self.assertEqual((got["ball"]["kind"], got["ball"]["need"], got["ball"]["text"]), ("person", "check", "(本人だけ)"))
        self.assertIn("ひみつ5", json.dumps(self.seen("alice", n["id"]), ensure_ascii=False))
        # another takes it, and gives it back
        self.assertNotIn("ひみつ", json.dumps(self.call("bob", op="take", id=n["id"], session="aaaaaaaaaa02"), ensure_ascii=False))
        self.assertNotIn("ひみつ", self.out("carol", n["id"]))
        self.assertNotIn("ひみつ", json.dumps(self.call("bob", op="untake", id=n["id"]), ensure_ascii=False))
        self.assertNotIn("ひみつ", self.out("carol", n["id"]))
        self.assertEqual(self.seen("alice", n["id"])["ball"]["text"], "ひみつ5")

    def test_a_state_line_goes_to_the_rest_and_back_marked(self):
        self.share()
        n = self.add("alice", title="枝", links={"session": self.BOX}, ball={"kind": "ai", "text": "ひみつ", "private": True})
        nodes = self.S.load()
        self.S.ensure_rest(nodes, nodes[n["id"]], "alice")
        self.S.save(nodes)
        self.assertNotIn("ひみつ", self.out("bob", n["id"]))
        nodes = self.S.load()
        self.S.fold_rest(nodes, n["id"], "alice")
        self.S.save(nodes)
        self.assertEqual(nodes[n["id"]]["ball"]["text"], "ひみつ")
        self.assertNotIn("ひみつ", self.out("bob", n["id"]))

    def test_the_state_lines_from_before(self):
        # sent with no mark: once the backend has named its box sessions, they are their owner's all the same
        self.share("carol")
        n = self.add("alice", title="枝", links={"session": self.BOX}, ball={"kind": "ai", "text": "ひみつ1"})
        self.call("alice", op="ball", session=self.BOX, ball={"kind": "person", "who": "alice", "text": "ひみつ2"})
        self.call("alice", op="ball", session=self.BOX, ball={"kind": "ai", "text": "ひみつ3"})
        nodes = self.S.load()
        self.S.ensure_rest(nodes, nodes[n["id"]], "alice")
        self.S.save(nodes)
        self.assertIn("ひみつ", self.out("bob", n["id"]))
        self.call("bob", op="private_by_via", sessions=[self.BOX])           # not another's to name
        self.assertIn("ひみつ", self.out("carol", n["id"]))
        self.call("alice", op="private_by_via", sessions=[self.BOX])
        self.assertNotIn("ひみつ", self.out("bob", n["id"]))
        self.assertIn("ひみつ3", self.out("alice", n["id"]))
        nodes = self.S.load()
        self.S.fold_rest(nodes, n["id"], "alice")
        self.S.save(nodes)
        self.call("alice", op="update", id=n["id"], links={"session": "aaaaaaaaaa01"}, ball={"kind": "ai", "text": "ふつう"})
        got = self.out("bob", n["id"])                                       # gone on to a devbox session
        self.assertNotIn("ひみつ", got)
        self.assertIn("ふつう", got)

    # ---- a move does not widen who sees another's branch ----
    def two_trees(self, **wide):
        """alice's tree shared with bob: alice's branch under bob's; and bob's own other tree, `wide`."""
        self.share()
        top = self.add("bob", title="ボブの枝")
        kid = self.call("alice", op="add", parent=top["id"], title="アリスの枝")["node"]
        other = self.call("bob", op="add", title="別の木")["node"]
        if wide:
            self.call("bob", op="update", id=other["id"], **wide)
        return top["id"], kid["id"], other["id"]

    def test_a_move_that_shows_anothers_branch_to_more(self):
        for wide in ({"members": ["carol"]}, {"members": ["alice", "carol"]}, {"visibility": "lab"}):
            with self.subTest(wide=wide):
                self.setUp()
                nodes = self.S.load(); nodes[self.top["id"]]["visibility"] = "self"; self.S.save(nodes)
                top, kid, other = self.two_trees(**wide)
                before = self.S.load()
                for nid in (top, kid):
                    with self.assertRaises(PermissionError):
                        self.call("bob", op="update", id=nid, parent=other)
                self.assertEqual(self.S.load(), before)
                self.assertNotIn("アリスの枝", self.out("carol"))
                # once the other's branch is not under it, one's own goes where one likes
                self.call("alice", op="update", id=kid, parent=self.top["id"])
                self.call("bob", op="update", id=top, parent=other)
                self.assertIn("ボブの枝", self.out("carol"))
                self.assertNotIn("アリスの枝", self.out("carol"))

    def private_top(self):
        nodes = self.S.load(); nodes[self.top["id"]]["visibility"] = "self"; self.S.save(nodes)

    def test_a_move_to_another_root_owner(self):
        # no wider at the time, but who sees it would be another's to say from then on
        self.private_top()
        top, kid, other = self.two_trees(members=["alice"])
        before = self.S.load()
        for nid, parent in ((top, other), (kid, other), (top, None)):
            with self.subTest(nid=nid, parent=parent), self.assertRaisesRegex(PermissionError, "移せません"):
                self.call("bob", op="update", id=nid, parent=parent)
        self.assertEqual(self.S.load(), before)
        self.call("alice", op="update", id=kid, parent=self.top["id"])      # taken out by its owner
        self.call("bob", op="update", id=top, parent=None)
        self.assertIsNone(self.seen("bob", top)["parent"])

    def test_a_move_within_one_owners_tree(self):
        self.private_top()
        top, kid, _ = self.two_trees()
        a = self.add("alice", title="棚")
        self.call("bob", op="update", id=top, parent=a["id"])               # with alice's branch in it
        self.assertEqual(self.seen("alice", top)["parent"], a["id"])
        self.call("bob", op="update", id=kid, parent=self.top["id"])
        self.call("alice", op="update", id=top, parent=self.top["id"])      # bob's, by the tree's owner
        # to another tree of the same owner's: as far as nobody more sees it
        own = self.call("alice", op="add", title="アリスの別の木")["node"]
        self.call("alice", op="update", id=own["id"], members=["bob"])
        self.call("alice", op="update", id=top, parent=own["id"])
        self.call("alice", op="update", id=self.top["id"], members=["bob", "carol"])
        with self.assertRaises(PermissionError):
            self.call("alice", op="update", id=top, parent=self.top["id"])

    def test_a_move_with_anothers_chat_on_ones_branch(self):
        self.setUp()
        nodes = self.S.load(); nodes[self.top["id"]]["visibility"] = "self"; self.S.save(nodes)
        top, kid, other = self.two_trees(members=["carol"])
        self.call("alice", op="update", id=kid, parent=self.top["id"])
        self.call("alice", op="update", id=top, links={"session": "aaaaaaaaaa01"})
        with self.assertRaises(PermissionError):
            self.call("bob", op="update", id=top, parent=other)


class BackendShownTest(unittest.TestCase):
    """監査: this user's backend gets its box's private words whole (it is their writer); it shows
    them as 「(本人だけ)」 outside the box -- a devbox's aiza-tree, a --node to one."""

    def test_shown_outside_the_box(self):
        from test_shared_search import B
        n = {"desc": {"text": "箱の説明", "private": True}, "notes": [{"ts": 1, "text": "箱のノート", "private": True},
                                                                      {"ts": 2, "text": "ふつう"}]}
        self.assertEqual(B.tree_shown_desc(n, False), "(本人だけ)")
        self.assertEqual(B.tree_shown_desc(n, True), "箱の説明")
        self.assertEqual([x["text"] for x in B.tree_shown_notes(n, False)], ["(本人だけ)", "ふつう"])
        self.assertEqual([x["text"] for x in B.tree_shown_notes(n, True)], ["箱のノート", "ふつう"])

    def test_a_state_line_outside_the_box(self):
        import unittest.mock as m
        from test_shared_search import B
        b = {"kind": "ai", "text": "箱の状態", "private": True}
        self.assertEqual((B.tree_shown_ball(b), B.tree_shown_ball(b, True), B.tree_shown_ball({"kind": "ai"}), B.tree_shown_ball(None)),
                         ("(本人だけ)", "箱の状態", "", ""))
        n = {"id": "n1", "title": "枝", "ball": b, "state": "open", "owner": "alice"}
        with m.patch.object(B, "tree_call", lambda req: {"history": [{"ts": 1, "user": "alice", "op": "ball", "id": "n1", "changes": {"ball": b}}]}):
            text = B._meet_material("n1", [n], "alice")[0]
        self.assertNotIn("箱の状態", text)
        self.assertIn("(本人だけ)", text)

    def test_the_backend_marks_a_box_sessions_state(self):
        import unittest.mock as m
        from test_shared_search import B
        with m.patch.object(B, "load_task", lambda sid: {"state": "working", "text": "状態"}), \
                m.patch.object(B, "spawn_kind_of", lambda sid: "mail" if sid == "box" else "devbox"):
            self.assertEqual(B.tree_session_ball("box"), {"kind": "ai", "text": "状態", "private": True})
            self.assertEqual(B.tree_session_ball("dev"), {"kind": "ai", "text": "状態"})

    def test_no_issue_from_the_box(self):
        import unittest.mock as m
        from test_shared_search import B
        n, calls = {"id": "n1", "kind": "issue", "title": "論点"}, []
        with m.patch.object(B, "spawn_kind_of", lambda sid: "mail" if sid == "box" else "devbox"), \
                m.patch.object(B, "_issue_sources_of", lambda sid, v: []), \
                m.patch.object(B, "issue_tell", lambda *a: None), \
                m.patch.object(B, "tree_call", lambda req: calls.append(req) or {"node": dict(n, issue={"advisors": [], "decider": "a"})}):
            for action in ("new", "option", "decide", "supersede"):
                req = {"action": action, "id": "n1", "title": "x", "text": "y", "reason_kind": "new"}
                self.assertEqual(B.tree_issue_from_session("box", req, None, [n])[0], "failed", action)
                self.assertEqual(calls, [])
            self.assertEqual(B.tree_issue_from_session("dev", {"action": "new", "title": "x"}, None, [n])[0], "ok")
            self.assertEqual(len(calls), 1)

    def test_migrate_once(self):
        import unittest.mock as m
        from test_shared_search import B
        calls = []
        with tempfile.TemporaryDirectory() as d, \
                m.patch.object(B, "STATE_DIR", __import__("pathlib").Path(d)), \
                m.patch.object(B, "iter_session_dirs", lambda: [__import__("pathlib").Path(d) / s for s in ("aaaaaaaaaa09", "aaaaaaaaaa01")]), \
                m.patch.object(B, "spawn_kind_of", lambda sid: "mail" if sid.endswith("09") else "devbox"), \
                m.patch.object(B, "MAIL_PRESETS", {"mail-tui"}), \
                m.patch.object(B, "tree_call", lambda req: calls.append(req) or (
                    {"nodes": nodes} if req["op"] == "list" else {"ok": True, "marked": 1})):
            nodes = [{"id": "n1", "held": [{"session": "aaaaaaaaaa07", "kind": "mail-tui"},     # a removed box session
                                           {"session": "aaaaaaaaaa05", "kind": "tui"}]}]
            B.tree_private_migrate_once()
            B.tree_private_migrate_once()                                      # nothing new: not again
            nodes[0]["held"].append({"session": "aaaaaaaaaa06", "kind": "mail-tui"})
            B.tree_private_migrate_once()
        self.assertEqual([c["sessions"] for c in calls if c["op"] == "private_by_via"],
                         [["aaaaaaaaaa07", "aaaaaaaaaa09"], ["aaaaaaaaaa06", "aaaaaaaaaa07", "aaaaaaaaaa09"]])

    def test_desc_versions_outside_the_box(self):
        # history --desc gives this user's own box's 説明 as 「(本人だけ)」 outside the box
        import unittest.mock as m
        from test_shared_search import B
        rows = [{"ts": 1, "user": "alice", "op": "add", "id": "n1", "changes": {"desc": "箱の説明", "private": True}},
                {"ts": 2, "user": "alice", "op": "desc", "id": "n1", "changes": {"text": "ふつうの説明"}}]
        with m.patch.object(B, "tree_call", lambda req: {"history": rows}):
            out = B.tree_desc_versions({"id": "n1", "title": "枝"})
            self.assertNotIn("箱の説明", out)
            self.assertIn("(本人だけ)", out)
            self.assertIn("ふつうの説明", out)
            self.assertIn("箱の説明", B.tree_desc_versions({"id": "n1", "title": "枝"}, True))


if __name__ == "__main__":
    unittest.main()
