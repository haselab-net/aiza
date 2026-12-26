"""The weekly summary of the work tree (the plan's stage 3).

    python3 -m unittest discover -s tests -v
"""
import time
import unittest

from test_shared_search import B

NOW = 1_800_000_000


class WeekTest(unittest.TestCase):
    def setUp(self):
        self.nodes = [
            {"id": "n1", "parent": None, "title": "親", "state": "open", "ball": None},
            {"id": "n2", "parent": "n1", "title": "止まり", "state": "open", "ball": {"kind": "person", "who": "u", "since": NOW - 5 * 86400}},
            {"id": "n3", "parent": "n1", "title": "済み", "state": "done", "ball": None},
            {"id": "n4", "parent": "n1", "title": "往復", "state": "open", "ball": {"kind": "ai", "since": NOW - 3600}},
        ]
        flips = [{"kind": "ai"}, {"kind": "person", "who": "u"}, {"kind": "ai"}, {"kind": "person", "who": "u"}, {"kind": "ai"}]
        self.hist = ([{"ts": NOW - 86400, "id": "n3", "op": "update", "changes": {"state": "done"}}]
                     + [{"ts": NOW - 1000 + i, "id": "n4", "op": "ball", "changes": {"ball": b}} for i, b in enumerate(flips)])
        self.saved = B.tree_call
        B.tree_call = lambda req: {"nodes": self.nodes} if req["op"] == "list" else {"history": self.hist}

    def tearDown(self):
        B.tree_call = self.saved

    def test_week(self):
        w = B.tree_week(NOW)
        self.assertEqual([x["id"] for x in w["done"]], ["n3"])
        self.assertEqual([x["id"] for x in w["moving"]], ["n4"])
        self.assertEqual([(x["id"], x["days"]) for x in w["stuck"]], [("n2", 5)])   # the parent is not a leaf
        self.assertEqual([(x["id"], x["changes"]) for x in w["pingpong"]], [("n4", 4)])


class WeekFlowTest(unittest.TestCase):
    """週の流れ: one calendar week per tree, day by day, small automatic branches folded."""

    def setUp(self):
        # NOW is a Friday 2027-01-15 08:00 UTC; the week starts on Monday 0:00 local
        self.since, _ = B._week_bounds(0, NOW)
        s = self.since
        self.nodes = [
            {"id": "r1", "parent": None, "title": "木A", "state": "open", "owner": "u", "links": {"session": "aaaaaaaaaaaa"}},
            {"id": "a1", "parent": "r1", "title": "枝1", "state": "done", "ball": {"kind": "done"}, "created_ts": s + 3600},
            {"id": "a2", "parent": "r1", "title": "止まり", "state": "open", "ball": {"kind": "person", "who": "u", "since": s - 9 * 86400},
             "created_ts": s - 10 * 86400},
            {"id": "h1", "parent": "r1", "title": "引き継ぎ1", "state": "done", "links": {"handoff": True}},
            {"id": "h2", "parent": "r1", "title": "引き継ぎ2", "state": "open", "links": {"handoff": True}},
            {"id": "r2", "parent": None, "title": "木B", "state": "open"},
            {"id": "b1", "parent": "r2", "title": "前の週", "state": "open", "ball": {"kind": "ai", "since": s - 3 * 86400},
             "created_ts": s - 3 * 86400},
        ]
        self.hist = [
            {"ts": s - 2 * 86400, "id": "b1", "op": "add", "changes": {"title": "前の週"}, "user": "u"},
            {"ts": s + 3600, "id": "a1", "op": "add", "changes": {"title": "枝1"}, "user": "u", "via": "session:bbbbbbbbbbbb"},
            {"ts": s + 7200, "id": "a1", "op": "note", "changes": {"text": "途中の結果"}, "user": "u"},
            {"ts": s + 86400 + 10, "id": "h1", "op": "add", "changes": {"title": "引き継ぎ1"}, "user": "u", "via": "auto"},
            {"ts": s + 86400 + 20, "id": "h2", "op": "add", "changes": {"title": "引き継ぎ2"}, "user": "u", "via": "auto"},
            {"ts": s + 86400 + 30, "id": "h1", "op": "update", "changes": {"state": "done"}, "user": "u"},
            {"ts": s + 86400 + 100, "id": "a1", "op": "ball", "changes": {"ball": {"kind": "done"}}, "user": "u"},
            {"ts": s + 86400 + 101, "id": "a1", "op": "update", "changes": {"state": "done"}, "user": "u"},
            {"ts": s + 86400 + 200, "id": "a1", "op": "desc", "changes": {"text": "x" * 1000, "private": True}, "user": "u"},
            {"ts": s + 86400 + 300, "id": "a1", "op": "update", "changes": {"links": {}}, "user": "u"},
        ]
        self.asked = []
        self.saved = B.tree_call

        def call(req):
            self.asked.append(req)
            if req["op"] == "list":
                return {"nodes": self.nodes, "user": "u"}
            return {"history": [e for e in self.hist if e["ts"] >= req["since"]]}
        B.tree_call = call

    def tearDown(self):
        B.tree_call = self.saved

    def test_bounds(self):
        since, until = B._week_bounds(0, NOW)
        lt = time.localtime(since)
        self.assertEqual((lt.tm_wday, lt.tm_hour, lt.tm_min), (0, 0, 0))
        self.assertEqual(until, NOW)
        s1, u1 = B._week_bounds(1, NOW)
        self.assertEqual(u1, since)
        self.assertAlmostEqual(since - s1, 7 * 86400, delta=3600)

    def test_flow(self):
        w = B.tree_week_flow(0, now=NOW)
        self.assertEqual(w["since"], self.since)
        self.assertEqual([t["id"] for t in w["trees"]], ["r1", "r2"])
        a = w["trees"][0]
        self.assertEqual((a["done"], a["new"], a["stuck"]), (2, 3, 2))   # a1, h1 done; a1, h1, h2 made; a2, h2 unmoved 3 days
        self.assertEqual(sorted(x["id"] for x in a["stuck_ids"]), ["a2", "h2"])
        self.assertEqual(len(a["days"]), 2)
        d0, d1 = a["days"]
        self.assertEqual([(e["kind"], e["id"]) for e in d0["events"]], [("new", "a1"), ("note", "a1")])
        self.assertEqual(d0["events"][0]["session"], "bbbbbbbbbbbb")
        kinds = [e["kind"] for e in d1["events"]]
        self.assertEqual(kinds, ["fold", "done", "desc"])          # the done written twice is one; links not shown
        fold = d1["events"][0]
        self.assertEqual((fold["parent"], fold["title"], fold["n"]), ("r1", "木A", 2))
        self.assertEqual([e["kind"] for e in fold["events"]], ["new", "new", "done"])
        self.assertEqual(len(d1["events"][2]["text"]), B.WEEK_FLOW_TEXT)
        b = w["trees"][1]
        self.assertEqual((b["done"], b["new"], b["stuck"], b["days"]), (0, 0, 1, []))   # stuck only

    def test_snoozed_not_stuck_before_deadline(self):
        s = self.since
        self.nodes.append({"id": "z1", "parent": "r2", "title": "寝かせ", "state": "open", "created_ts": s - 20 * 86400,
                           "ball": {"kind": "sleep", "since": s - 20 * 86400, "until": NOW + 86400}})
        self.nodes.append({"id": "z2", "parent": "r2", "title": "期限切れ", "state": "open", "created_ts": s - 20 * 86400,
                           "ball": {"kind": "sleep", "since": s - 20 * 86400, "until": NOW - 5 * 86400}})
        b = [t for t in B.tree_week_flow(0, now=NOW)["trees"] if t["id"] == "r2"][0]
        self.assertEqual(sorted(x["id"] for x in b["stuck_ids"]), ["b1", "z2"])
        self.assertEqual([x["id"] for x in B.tree_week(NOW)["stuck"] if x["id"].startswith("z")], ["z2"])

    def test_one_tree_and_back(self):
        w = B.tree_week_flow(0, tree="r2", now=NOW)
        self.assertEqual([t["id"] for t in w["trees"]], ["r2"])
        w = B.tree_week_flow(1, now=NOW)
        self.assertEqual(w["until"], self.since)
        r2 = [t for t in w["trees"] if t["id"] == "r2"][0]
        self.assertEqual([e["kind"] for d in r2["days"] for e in d["events"]], ["new"])
        self.assertEqual(r2["stuck"], 0)                       # made then, still moving at that week's end
        self.assertNotIn("r1", [t["id"] for t in w["trees"] if t["days"]])
        self.assertEqual(B.tree_week_flow(999, now=NOW)["back"], B.WEEK_FLOW_MAX_BACK)


if __name__ == "__main__":
    unittest.main()
