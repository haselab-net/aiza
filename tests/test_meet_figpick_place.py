"""図を選ぶ, the candidates (2026-12-06, the aiza 担当 after a rebuilt tree trial): a node's
candidates are placed in the one order the page shows them (_fig_place: one's own choice, the node
the session held when the file came in, the AI's, else the session's node), not the session's
newest figures whatever node they belong to; a node with nodes under it (作業の節) gets up to two
of the figures chosen below; the same summary asked again still picks the figures again.

    python3 -m unittest test_meet_figpick_place -v
"""
import unittest
from pathlib import Path
from unittest import mock

import test_meetings


class FigpickPlaceTest(unittest.TestCase):
    setUp = test_meetings.MeetBackendTest.setUp

    def more(self):
        h = self.S.handle
        self.a = h(self.me, {"op": "add", "title": "回路", "parent": self.root, "visibility": "lab"})["node"]["id"]
        self.b = h(self.me, {"op": "add", "title": "機構", "parent": self.root, "visibility": "lab"})["node"]["id"]
        x = mock.patch.object(self.B, "_figpick_path", lambda: Path(self.tmp.name) / "meet-figpick.json")
        x.start()
        self.addCleanup(x.stop)
        self.asked = []
        self.answer = lambda n: {"picks": [{"fig": i, "why": f"{i}番"} for i in range(n)]}

    def nodes(self):
        """The tree, the one session having held 回路 (time 0-100) then 機構 (100-200)."""
        ns = self.S.handle(self.me, {"op": "list"})["nodes"]
        for n in ns:
            if n["id"] == self.a:
                n["held"] = [{"session": self.sid, "owner": self.me, "role": "lead", "from": 0.0, "to": 100.0}]
            if n["id"] == self.b:
                n["held"] = [{"session": self.sid, "owner": self.me, "role": "lead", "from": 100.0, "to": 200.0}]
        return ns

    def fig(self, f, t, node=None):
        return {"owner": self.me, "session": self.sid, "file": f, "mtime": t, "node": node or self.a}

    def claude(self, system, text, schema, images=None):
        self.asked.append((system, text))
        return self.answer(2)

    def test_a_node_has_the_figures_its_session_made_while_on_it(self):
        self.more()
        figs = [self.fig(f"a{i}.png", 10.0 + i) for i in range(3)] + [self.fig(f"b{i}.png", 150.0 + i) for i in range(5)]
        with mock.patch.object(self.B, "_issue_claude", self.claude), mock.patch.object(self.B, "_meet_live_nodes", lambda: set()):
            self.assertEqual(self.B.meet_pick_figs(self.a, figs, self.nodes(), self.me), 1)   # 3 candidates: one
            text = self.asked[-1][1]
            self.assertIn("a0.png", text)
            self.assertNotIn("b0.png", text)                 # 機構's, though the page found the session on 回路
            self.assertEqual(self.B.meet_pick_figs(self.b, [dict(f, node=self.b) for f in figs], self.nodes(), self.me), 2)
            self.assertNotIn("a0.png", self.asked[-1][1])
            self.assertEqual(self.B.meet_fig_where(self.root, figs, self.nodes())["places"][f"{self.me}/{self.sid}/b0.png"],
                             {"node": self.b, "by": "link"})  # the same order as the page's

    def test_a_node_with_nodes_under_it_takes_from_theirs(self):
        self.more()
        figs = [self.fig(f"a{i}.png", 10.0 + i) for i in range(4)] + [self.fig(f"b{i}.png", 150.0 + i) for i in range(4)]
        with mock.patch.object(self.B, "_issue_claude", self.claude), mock.patch.object(self.B, "_meet_live_nodes", lambda: set()):
            # one under it still to be made: not yet
            st = self.B.meet_state()
            st["queue"] = [{"node": self.b, "kind": "summary", "ts": 1.0}]
            self.B._issue_write(self.B.MEET_EXPLAIN, st)
            self.assertIsNone(self.B.meet_pick_figs(self.root, figs, self.nodes(), self.me))
            st["queue"] = []
            self.B._issue_write(self.B.MEET_EXPLAIN, st)
            # nothing chosen below: nothing to take
            self.assertIsNone(self.B.meet_pick_figs(self.root, figs, self.nodes(), self.me))
            self.B.meet_pick_figs(self.a, figs, self.nodes(), self.me)
            # two chosen below: both, no AI
            n0 = len(self.asked)
            self.assertEqual(self.B.meet_pick_figs(self.root, figs, self.nodes(), self.me), 2)
            self.assertEqual(len(self.asked), n0)
            got = self.B.meet_figpick(self.root)["picks"]
            self.assertEqual(sorted(p["file"] for p in got), sorted(p["file"] for p in self.B.meet_figpick(self.a)["picks"]))
            # the presenter's saved ones of 機構 count as chosen there: four, the AI picks two of them
            self.S.handle(self.me, {"op": "show", "id": self.b, "set": [{"session": self.sid, "file": f"b{i}.png", "owner": self.me}
                                                                        for i in range(2)]})
            self.assertEqual(self.B.meet_pick_figs(self.root, figs, self.nodes(), self.me), 2)
            system, text = self.asked[-1]
            self.assertIn("作業の節", system)
            self.assertIn("枝「機構」で選んだ図", text)
            self.assertIn("b1.png", text)
            # the summary of 回路 made again: the root's picks follow when it was asked for
            self.B.meet_figpick_touch(self.a)

    def test_the_same_summary_still_picks_the_figures(self):
        self.more()
        figs = [self.fig(f"a{i}.png", 10.0 + i) for i in range(4)]
        with mock.patch.object(self.B, "_meet_plan", lambda *a, **k: {"same": True}), \
                mock.patch.object(self.B, "_figs_unplaced", lambda *a: []), mock.patch.object(self.B, "_meet_live_nodes", lambda: set()), \
                mock.patch.object(self.B, "tree_call", lambda req: {"nodes": self.nodes()}):
            self.assertTrue(self.B.meet_explain_request(self.a, "summary", figs=figs)["same"])
        q = self.B.meet_state()["queue"]
        self.assertEqual([(x["node"], x.get("pick_only")) for x in q], [(self.a, True)])
        with mock.patch.object(self.B, "_issue_claude", self.claude), mock.patch.object(self.B, "_meet_live_nodes", lambda: set()):
            self.assertTrue(self.B.meet_make(q[0], self.nodes(), self.me))
        self.assertEqual(len(self.B.meet_figpick(self.a)["picks"]), 2)
        self.assertEqual(len(self.asked), 1)                 # the pictures only, no summary asked
        # touched by the presenter: not queued again
        self.B.meet_figpick_touch(self.a)
        st = self.B.meet_state()
        st["queue"] = []
        self.B._issue_write(self.B.MEET_EXPLAIN, st)
        with mock.patch.object(self.B, "_meet_plan", lambda *a, **k: {"same": True}), \
                mock.patch.object(self.B, "_figs_unplaced", lambda *a: []), mock.patch.object(self.B, "_meet_live_nodes", lambda: set()), \
                mock.patch.object(self.B, "tree_call", lambda req: {"nodes": self.nodes()}):
            self.B.meet_explain_request(self.a, "summary", figs=figs)
        self.assertEqual(self.B.meet_state()["queue"], [])


if __name__ == "__main__":
    unittest.main()
