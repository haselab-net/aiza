"""/api/tree reads each session once per listing, not once per branch that names it
(2026-12-16, the user).

    python3 -m unittest test_tree_list_once -v
"""
import json
import unittest
import unittest.mock

from test_shared_search import B

S1, S2 = "aaaaaaaaaa01", "aaaaaaaaaa02"


class TreeListOnceTest(unittest.TestCase):
    def test_a_session_is_read_once(self):
        me = B.getpass.getuser()
        nodes = [{"id": "n%012d" % i, "parent": None, "title": "t", "owner": me, "state": "open",
                  "links": {"session": S1 if i % 2 else S2},
                  "held": [{"owner": me, "session": S1, "role": "lead"}, {"owner": me, "session": S2, "role": "lead"}]}
                 for i in range(40)]
        reads, usage = [], []

        def load(sid):
            reads.append(sid)
            return {"id": sid, "label": "名前" + sid[-2:]}

        def used(sid):
            usage.append(sid)
            return {"tokens": 5, "output": 1, "cost": 0}
        for k, v in {"tree_call": lambda req: {"ok": True, "user": me, "nodes": nodes, "teams": []},
                     "load_meta": load, "usage_summary": used, "shown_label": lambda m: m["label"],
                     "tree_later": lambda *a: None, "tree_folders": lambda *a: None}.items():
            p = unittest.mock.patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)
        res = B.tree_list()
        self.assertEqual(sorted(set(reads)), [S1, S2])
        self.assertEqual(len(reads), 2)
        self.assertEqual(len(usage), 2)
        n = res["nodes"][1]
        self.assertEqual((n["session_label"], n["held"][0]["label"], n["usage"]["tokens"]), ("名前01", "名前01", 5))


class TreeListSlimTest(unittest.TestCase):
    """The tree's list brings what its rows need; the past 当時のセッション come with /tree/held
    (2026-12-16, 木のデータを軽く)."""

    def setUp(self):
        self.me = B.getpass.getuser()
        held = [{"owner": self.me, "session": S1, "role": "lead", "from": 1.0, "to": 5.0, "ball": {"kind": "done", "text": "x" * 50}},
                {"owner": self.me, "session": S2, "role": "lead", "from": 6.0, "to": 9.0},
                {"owner": self.me, "session": S1, "role": "helper", "from": 10.0, "to": 11.0},
                {"owner": self.me, "session": S2, "role": "helper", "from": 12.0, "to": None}]
        self.nodes = [
            {"id": "n000000000001", "parent": None, "title": "要判断", "owner": self.me, "state": "open", "links": {},
             "ball": {"kind": "person", "who": self.me, "since": 1797000000.123456}, "held": [dict(e) for e in held],
             "notes": [{"ts": 1, "text": "古い"}, {"ts": 2, "text": "あ" * 200}], "title_via": "cli", "updated_ts": 5.5,
             "folder_marker": 1, "created_ts": 1797000000.987654321},
            {"id": "n000000000002", "parent": None, "title": "ふつう", "owner": self.me, "state": "open", "links": {},
             "held": [dict(e) for e in held]}]
        for k, v in {"tree_call": lambda req: {"ok": True, "user": self.me, "nodes": self.nodes, "teams": []},
                     "load_meta": lambda sid: {"id": sid, "label": sid[-2:]}, "usage_summary": lambda sid: None,
                     "shown_label": lambda m: m["label"], "tree_later": lambda *a: None,
                     "tree_folders": lambda nodes, me: [n.update(folder={"id": "f1", "how": "set", "path": "A / B"}) for n in nodes]}.items():
            p = unittest.mock.patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)

    def test_slim_list(self):
        a, b = B.tree_list(slim=True)["nodes"]
        # a 要判断 keeps its newest non-helper; the others nothing (who holds now: links, helpers)
        self.assertEqual([(e["session"], e["role"]) for e in a["held"]], [(S2, "lead")])
        self.assertNotIn("held", b)
        self.assertEqual((a["held_n"], b["held_n"]), (4, 4))
        self.assertNotIn("ball", a["held"][0])
        self.assertNotIn("gone", a["held"][0])                                    # an off flag is not sent
        for k in ("title_via", "updated_ts", "notes"):
            self.assertNotIn(k, a)
        self.assertEqual((a["created_ts"], a["ball"]["since"]), (1797000000.988, 1797000000.123))
        self.assertEqual(a["folder"], {"id": "f1"})

    def test_slim_desc_and_done_ball(self):
        self.nodes[0]["desc"] = {"text": "長" * 500, "by": self.me}
        self.nodes[1].update(state="done", desc={"text": "短い", "by": self.me}, ball={"kind": "done", "text": "終わり"})
        a, b = B.tree_list(slim=True)["nodes"]
        self.assertEqual((len(a["desc"]["text"]), a["desc"]["more"]), (200, True))
        self.assertEqual((b["desc"]["text"], b["desc"]["more"], b["desc"]["by"]), ("", True, self.me))
        self.assertEqual(b["ball"], {"kind": "done"})
        self.nodes[0]["desc"] = {"text": "長" * 500, "by": self.me}
        self.assertEqual(B.tree_desc_full({"n000000000001"}), {"n000000000001": {"text": "長" * 500, "by": self.me}})

    def test_usage_is_once_per_session(self):
        B._tree_sent.clear()
        for n in self.nodes:
            n["links"] = {"session": S1}
        cost = {"tokens": 9, "output": 1, "cost": 1.5}
        with unittest.mock.patch.object(B, "usage_summary", lambda sid: dict(cost)):
            read = lambda have: json.loads(B.tree_list_body(B.tree_list(slim=True), have))
            a = read("")
            self.assertEqual(a["usage"], {S1: 1.5})
            self.assertTrue(all("usage" not in n for n in a["nodes"]))
            self.nodes = self.nodes      # the same branches; only the session's use goes up
            b = read(a["v"])
            cost["cost"] = 2.0
            c = read(b["v"])
        self.assertEqual((c["changed"], c["usage"], c["usage_gone"]), ([], {S1: 2.0}, []))

    def test_delta(self):
        B._tree_sent.clear()
        nodes = lambda *ids: [{"id": i, "title": t} for i, t in ids]
        read = lambda have, *ids: json.loads(B.tree_list_body({"user": "u", "nodes": nodes(*ids)}, have))
        first = read("", ("a", "1"), ("b", "2"), ("c", "3"))
        self.assertEqual([n["id"] for n in first["nodes"]], ["a", "b", "c"])
        same = read(first["v"], ("a", "1"), ("b", "2"), ("c", "3"))
        self.assertEqual((same["base"], same["v"], same["changed"], same["gone"]), (first["v"], first["v"], [], []))
        d = read(first["v"], ("a", "1"), ("c", "x"), ("d", "4"))
        self.assertEqual(([n["id"] for n in d["changed"]], d["gone"], "order" in d), (["c", "d"], ["b"], False))
        moved = read(d["v"], ("c", "x"), ("a", "1"), ("d", "4"))
        self.assertEqual((moved["changed"], moved["order"]), ([], ["c", "a", "d"]))
        self.assertIn("nodes", read("unknown", ("a", "1")))
        held = lambda have, h: json.loads(B.tree_held_body({"user": "u", "held": h}, have))
        h1 = held("", {"a": [1], "b": [2]})
        h2 = held(h1["v"], {"a": [1, 3]})
        self.assertEqual((h2["changed"], h2["gone"]), ({"a": [1, 3]}, ["b"]))

    def test_whole_list_stays(self):
        a = B.tree_list()["nodes"][0]
        self.assertEqual((len(a["held"]), len(a["notes"]), a["folder"]["path"], a["title_via"]), (4, 2, "A / B", "cli"))
        held = B.tree_held_all()["held"]
        self.assertEqual(len(held["n000000000001"]), 4)
        self.assertEqual(held["n000000000001"][0]["ball"]["kind"], "done")
