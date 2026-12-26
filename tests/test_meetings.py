"""発表の形 (the deployment notes, 2026-11-30): the meeting in the tree store
(who presents, which roots, the node shown, the changes since the last one,
questions and their answers, what was decided), 「会議で見せる」 and the
presenter's summary on a node. Only nodes shared with the lab are shown.

    python3 -m unittest discover -s tests -v
"""
import base64
import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from test_issues import ROOT, load


class MeetStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        self.S = load("aiza_tree_store_m", ROOT / "bin" / "aiza-tree-store",
                      {"AIZA_TREE_DIR": d, "AIZA_TREE_NOTIFY_HELPER": "", "AIZA_DISCORD_TREE_LINKS": os.path.join(d, "dl.json")})
        self.S.in_lab = lambda u: u in ("alice", "bob", "carol")
        self.S.notify_members = lambda *a: None
        self.S.notify_issue = lambda *a: None
        h = self.S.handle
        self.root = h("alice", {"op": "add", "title": "研究", "visibility": "lab"})["node"]["id"]
        self.a = h("alice", {"op": "add", "title": "実験A", "parent": self.root})["node"]["id"]
        self.b = h("alice", {"op": "add", "title": "実験B", "parent": self.a})["node"]["id"]
        self.mine = h("alice", {"op": "add", "title": "本人だけ"})["node"]["id"]

    def m(self, user, **req):
        return self.S.handle(user, dict({"op": "meet"}, **req))

    def test_new_and_who_sees_it(self):
        with self.assertRaises(LookupError):       # a node seen by its owner alone is never in a meeting
            self.m("alice", action="new", title="週の会議", roots=[self.mine])
        mt = self.m("alice", action="new", title="週の会議", roots=[self.root])["meeting"]
        self.assertEqual((mt["state"], mt["moderator"], mt["presenter"], mt["roots"]), ("planned", "alice", "alice", [self.root]))
        self.assertEqual([(e["who"], e["nodes"], e["state"]) for e in mt["agenda"]], [("alice", [self.root], "waiting")])
        self.assertIn(mt["id"], [x["id"] for x in self.m("bob", action="list")["meetings"]])
        self.assertEqual(self.m("dave", action="list")["meetings"], [])      # not of the lab
        with self.assertRaises(PermissionError):
            self.m("bob", action="start", meeting=mt["id"])
        v = self.m("bob", action="view", meeting=mt["id"])
        self.assertEqual([n["id"] for n in v["nodes"]], [self.root, self.a, self.b])
        self.assertNotIn(self.mine, [n["id"] for n in v["nodes"]])

    def test_leaving_keeps_the_preparation(self):
        mid = self.m("alice", action="new", title="会", roots=[self.root])["meeting"]["id"]
        self.m("alice", action="entry", meeting=mid, nodes=[self.b, self.root], minutes=7,
               links=[{"title": "デモ", "url": "https://example.org/d"}], share="PC から")
        self.m("alice", action="leave", meeting=mid)
        self.assertEqual(self.m("alice", action="view", meeting=mid)["meeting"]["agenda"], [])
        self.assertNotIn("kept", self.m("bob", action="view", meeting=mid)["meeting"])       # not shown to anyone
        e = self.m("alice", action="join", meeting=mid)["meeting"]["agenda"][0]
        self.assertEqual((e["nodes"], e["minutes"], [l["url"] for l in e["links"]], e["share"]),
                         ([self.b, self.root], 7, ["https://example.org/d"], "PC から"))
        # again, joining with an item: the kept ones first, then it
        self.m("alice", action="leave", meeting=mid)
        e = self.m("alice", action="join", meeting=mid, nodes=[self.a])["meeting"]["agenda"][0]
        self.assertEqual(e["nodes"], [self.b, self.root, self.a])
        # the kept place is used once
        self.m("alice", action="entry", meeting=mid, nodes=[])
        self.m("alice", action="leave", meeting=mid)
        self.assertEqual(self.m("alice", action="join", meeting=mid)["meeting"]["agenda"][0]["nodes"], [])

    def test_ones_preparation_outlives_the_meeting(self):
        # 2026-12-02 (the user): the last entry is one's own
        # preparation; a later meeting's join starts from it, presenting and the end do not remove it
        m1 = self.m("alice", action="new", title="会1", roots=[self.root])["meeting"]["id"]
        self.m("alice", action="entry", meeting=m1, nodes=[self.b, self.a], minutes=9,
               links=[{"title": "動画", "url": "https://example.org/v"}], share="最後にデモ")
        self.m("alice", action="start", meeting=m1)
        self.m("alice", action="end", meeting=m1)
        m2 = self.m("bob", action="new", title="会2", roots=[self.root])["meeting"]["id"]
        e = self.m("alice", action="join", meeting=m2)["meeting"]["agenda"][-1]
        self.assertEqual((e["who"], e["nodes"], e["minutes"], [l["url"] for l in e["links"]], e["share"]),
                         ("alice", [self.b, self.a], 9, ["https://example.org/v"], "最後にデモ"))
        # someone else's is their own
        e = self.m("carol", action="join", meeting=m2)["meeting"]["agenda"][-1]
        self.assertEqual((e["who"], e["nodes"]), ("carol", []))

    def test_practice_on_the_room_screen(self):
        # ▶ 練習する on the room's screen (2026-12-03): one's items as a live meeting shows them,
        # with no meeting; only nodes shared with the lab; nothing kept or recorded
        self.S.handle("alice", {"op": "show", "id": self.b, "session": "abcdefabcdef", "file": "fig1.png"})
        before = self.S.load_meetings()
        v = self.m("alice", action="practice_view", nodes=[self.a], cur=self.a)
        self.assertTrue(v["meeting"]["practice"])
        self.assertEqual((v["meeting"]["state"], v["meeting"]["mode"], v["meeting"]["cur"]), ("live", "tree", self.a))
        self.assertEqual([n["id"] for n in v["nodes"]], [self.a, self.b])
        self.assertEqual(v["meeting"]["agenda"][0]["who"], "alice")
        with self.assertRaises(LookupError):                     # cur must be one of them
            self.m("alice", action="practice_view", nodes=[self.a], cur=self.root)
        with self.assertRaises(LookupError):                     # not shared with the lab
            self.m("alice", action="practice_view", nodes=[self.mine], cur=self.mine)
        with self.assertRaises(LookupError):                     # not of the lab
            self.m("dave", action="practice_view", nodes=[self.a], cur=self.a)
        ref = self.m("alice", action="practice_fileref", nodes=[self.a], node=self.b, i=0)
        self.assertEqual((ref["by"], ref["session"], ref["file"]), ("alice", "abcdefabcdef", "fig1.png"))
        with self.assertRaises(LookupError):
            self.m("alice", action="practice_fileref", nodes=[self.a], node=self.b, i=1)
        self.assertEqual(self.S.load_meetings(), before)          # no meeting, nothing kept

    def test_a_trial_tree(self):
        # 試しの木 (2026-12-04, ある研究の作り直し): a private root of one's own marked trial; its owner may
        # put past spans of their own sessions on it, use it in ▶ 練習 and keep it in 発表内容; never in a meeting
        h = self.S.handle
        with self.assertRaises(ValueError):
            h("alice", {"op": "add", "title": "試し", "visibility": "lab", "trial": True})       # private only
        with self.assertRaises(ValueError):
            h("alice", {"op": "add", "title": "試し", "parent": self.root, "trial": True})        # a root only
        t = h("alice", {"op": "add", "title": "研究(作り直し)", "trial": True})["node"]["id"]
        k = h("alice", {"op": "add", "title": "回路", "parent": t})["node"]["id"]
        n0 = len(open(self.S.HISTORY).read().splitlines())
        r = h("alice", {"op": "held_import", "id": k, "session": "abcdefabcdef", "from": 1000.0, "to": 2000.0})
        self.assertEqual(r["node"]["held"], [{"session": "abcdefabcdef", "owner": "alice", "role": "lead", "from": 1000.0, "to": 2000.0, "imported": True}])
        self.assertEqual(len(open(self.S.HISTORY).read().splitlines()), n0)                       # not in the history
        with self.assertRaises(LookupError):
            h("alice", {"op": "held_import", "id": self.a, "session": "abcdefabcdef", "from": 1.0, "to": 2.0})   # not a trial tree
        with self.assertRaises(LookupError):
            h("bob", {"op": "held_import", "id": k, "session": "abcdefabcdef", "from": 1.0, "to": 2.0})      # not one's own
        with self.assertRaises(ValueError):
            h("alice", {"op": "held_import", "id": k, "session": "abcdefabcdef", "from": 3.0, "to": 2.0})
        v = self.m("alice", action="practice_view", nodes=[t], cur=k)
        self.assertEqual([n["id"] for n in v["nodes"]], [t, k])
        with self.assertRaises(LookupError):
            self.m("bob", action="practice_view", nodes=[t], cur=t)
        # 発表内容: kept for its owner, never shown in the meeting
        mid = self.m("alice", action="new", title="週", roots=[self.root])["meeting"]["id"]
        self.m("alice", action="entry", meeting=mid, nodes=[self.a, t])
        e = [x for x in self.S.load_meetings()[mid]["agenda"] if x["who"] == "alice"][0]
        self.assertEqual(e["nodes"], [self.a, t])
        shown = [n["id"] for n in self.m("alice", action="view", meeting=mid)["nodes"]]
        self.assertNotIn(t, shown)
        self.assertNotIn(k, shown)

    def test_points_and_breaks(self):
        # 要点 and 画面分け (2026-12-03): the points under the title, kept when the summary is
        # published again without them; where a new screen starts among the figures
        h = self.S.handle
        n = h("alice", {"op": "summary", "id": self.a, "did": "測った", "points": ["指令値 0.5 で回った", " ", "電圧 3V では回らない"],
                        "points_edited": True})["node"]
        self.assertEqual(n["summary"]["points"], ["指令値 0.5 で回った", "電圧 3V では回らない"])
        self.assertTrue(n["summary"]["points_edited"])
        n = h("alice", {"op": "summary", "id": self.a, "did": "測り直した"})["node"]
        self.assertEqual(n["summary"]["points"], ["指令値 0.5 で回った", "電圧 3V では回らない"])    # kept
        n = h("alice", {"op": "summary", "id": self.a, "points": ["要点だけ"]})["node"]
        self.assertEqual((n["summary"]["text"], n["summary"].get("points_edited")), ("要点だけ", False))
        with self.assertRaises(ValueError):
            h("alice", {"op": "summary", "id": self.a, "points": ["x"] * 9})
        with self.assertRaises(ValueError):
            h("alice", {"op": "summary", "id": self.a, "points": ["長" * 121]})
        rows = lambda: [json.loads(x) for x in open(self.S.HISTORY)]  # noqa: E731
        self.assertTrue(all("points" not in json.dumps(r["changes"]) for r in rows() if r["op"] == "summary"))   # nothing new in the record
        n0 = len(rows())
        self.assertEqual(h("alice", {"op": "show", "id": self.a, "breaks": [3, 0, 3]})["node"]["breaks"], [0, 3])
        self.assertEqual(len(rows()), n0)                                               # breaks are not recorded
        with self.assertRaises(ValueError):
            h("alice", {"op": "show", "id": self.a, "breaks": [-1]})
        with self.assertRaises(PermissionError):
            h("carol", {"op": "show", "id": self.a, "breaks": [1]})
        mid = self.m("alice", action="new", title="会", roots=[self.root])["meeting"]["id"]
        v = {x["id"]: x for x in self.m("bob", action="view", meeting=mid)["nodes"]}
        self.assertEqual(v[self.a]["breaks"], [0, 3])
        self.assertNotIn("breaks", h("alice", {"op": "show", "id": self.a, "breaks": None})["node"])

    def test_go_to_another_screen(self):
        mid = self.m("alice", action="new", title="会", roots=[self.root])["meeting"]["id"]
        self.m("alice", action="start", meeting=mid)
        self.m("alice", action="begin", meeting=mid)
        rows = lambda: [json.loads(x) for x in open(self.S.HISTORY)]  # noqa: E731
        m = self.m("alice", action="go", meeting=mid, node=self.a)["meeting"]
        self.assertEqual((m["cur"], m["page"]), (self.a, 0))
        n0 = len(rows())
        m = self.m("alice", action="go", meeting=mid, node=self.a, page=1)["meeting"]
        self.assertEqual(len(rows()), n0)                    # another screen of the same node: no new 'go' in the record
        self.assertEqual((m["cur"], m["page"]), (self.a, 1))
        self.assertEqual(self.m("bob", action="view", meeting=mid)["meeting"]["page"], 1)
        with self.assertRaises(ValueError):
            self.m("alice", action="go", meeting=mid, node=self.a, page=-1)
        m = self.m("alice", action="go", meeting=mid, node=self.b)["meeting"]
        self.assertEqual(m["page"], 0)

    def test_go_open_and_the_end(self):
        mid = self.m("alice", action="new", title="会", roots=[self.root])["meeting"]["id"]
        self.m("alice", action="start", meeting=mid)
        r = self.m("alice", action="go", meeting=mid, node=self.b)["meeting"]
        self.assertEqual(r["cur"], self.b)
        self.assertIn(self.a, r["open"])                # its way is opened
        r = self.m("alice", action="close", meeting=mid, node=self.a)["meeting"]
        self.assertNotIn(self.a, r["open"])
        with self.assertRaises(LookupError):
            self.m("alice", action="go", meeting=mid, node=self.mine)
        self.m("alice", action="end", meeting=mid)
        self.assertEqual(self.m("alice", action="view", meeting=mid)["meeting"]["state"], "ended")
        with self.assertRaises(LookupError):            # ended: the presenter's (and askers') only
            self.m("bob", action="view", meeting=mid)
        with open(self.S.HISTORY) as f:
            rows = [e for e in map(json.loads, f) if e["op"] == "meet"]
        end = [e for e in rows if e["changes"].get("action") == "end"][0]["changes"]
        self.assertEqual(set(end), {"action", "secs", "questions", "outcomes", "shown", "screens", "agenda", "done"})

    def test_changes_since(self):
        since = time.time()
        time.sleep(0.01)
        c = self.S.handle("alice", {"op": "add", "title": "新しい枝", "parent": self.a})["node"]["id"]
        self.S.handle("alice", {"op": "update", "id": self.b, "state": "done"})
        nodes = self.S.load()
        nodes[self.a]["ball"] = {"kind": "person", "who": "alice", "text": "見て", "since": time.time() - 5 * 86400}
        self.S.save(nodes)
        mid = self.m("alice", action="new", title="会", roots=[self.root], since=since)["meeting"]["id"]
        v = {n["id"]: n for n in self.m("alice", action="view", meeting=mid)["nodes"]}
        self.assertIn("new", v[c]["changes"])
        self.assertIn("done", v[self.b]["changes"])
        self.assertIn("stalled", v[self.a]["changes"])

    def test_people_filter(self):
        bobs = self.S.handle("alice", {"op": "add", "title": "bob の枝", "parent": self.root, "ball": {"kind": "person", "who": "bob"}})
        mid = self.m("alice", action="new", title="会", roots=[self.root], people=["bob"])["meeting"]["id"]
        ids = [n["id"] for n in self.m("alice", action="view", meeting=mid)["nodes"]]
        self.assertEqual(ids, [self.root, bobs["node"]["id"]])

    def test_questions_and_answers(self):
        mid = self.m("alice", action="new", title="会", roots=[self.root])["meeting"]["id"]
        self.m("alice", action="start", meeting=mid)
        q = self.m("bob", action="question", meeting=mid, node=self.a, text="なぜこの条件?")["question"]
        self.assertEqual((q["during"], q["to_presenter"]), (True, False))
        with self.assertRaises(PermissionError):
            self.m("carol", action="forward", meeting=mid, question=q["id"])
        self.m("bob", action="forward", meeting=mid, question=q["id"])
        with self.assertRaises(ValueError):             # the reader's AI answers with a source
            self.m("bob", action="answer", meeting=mid, question=q["id"], text="x", ai=True)
        with self.assertRaises(PermissionError):        # and only for its own reader
            self.m("carol", action="answer", meeting=mid, question=q["id"], text="x", ai=True,
                   sources=[{"kind": "session", "ref": "aaaaaaaaaaaa"}])
        self.m("bob", action="answer", meeting=mid, question=q["id"], text="記録では…", ai=True,
               sources=[{"kind": "session", "ref": "aaaaaaaaaaaa"}])
        self.m("alice", action="answer", meeting=mid, question=q["id"], text="条件はこうです")
        self.m("alice", action="end", meeting=mid)
        got = self.m("bob", action="view", meeting=mid)["meeting"]["questions"]     # an asker sees their own after the end
        self.assertEqual([a["ai"] for a in got[0]["answers"]], [True, False])
        self.assertTrue(got[0]["to_presenter"])
        self.assertEqual(self.m("carol", action="list")["meetings"], [])
        hist = [e["changes"] for e in self.S.handle("alice", {"op": "history", "id": self.a})["history"] if e["op"] == "meet"]
        # the content is kept (the user): a question and an answer those who see the node may see
        self.assertIn("なぜこの条件?", str(hist))
        self.assertIn("条件はこうです", str(hist))

    def test_outcomes_and_files(self):
        mid = self.m("alice", action="new", title="会", roots=[self.root])["meeting"]["id"]
        self.m("alice", action="start", meeting=mid)
        r = self.S.handle("alice", {"op": "show", "id": self.a, "session": "abcdefabcdef", "file": "fig1.png"})
        self.assertEqual(r["node"]["shows"][0]["by"], "alice")
        with self.assertRaises(ValueError):
            self.S.handle("alice", {"op": "show", "id": self.a, "session": "abcdefabcdef", "file": "../x"})
        with self.assertRaises(PermissionError):         # not a member of the node
            self.S.handle("carol", {"op": "show", "id": self.a, "session": "abcdefabcdef", "file": "y.png"})
        ref = self.m("alice", action="fileref", meeting=mid, node=self.a, i=0)
        self.assertEqual((ref["by"], ref["session"], ref["file"]), ("alice", "abcdefabcdef", "fig1.png"))
        self.assertEqual(self.m("bob", action="fileref", meeting=mid, node=self.a, i=0)["file"], "fig1.png")   # any backend serving a screen
        with self.assertRaises(PermissionError):            # only the presenter now (or the moderator) records outcomes
            self.m("bob", action="outcome", meeting=mid, kind="homework", ref=self.b, node=self.a)
        v = {n["id"]: n for n in self.m("bob", action="view", meeting=mid)["nodes"]}
        self.assertEqual(v[self.a]["shows"], [{"i": 0, "file": "fig1.png", "by": "alice", "owner": "alice"}])
        self.m("alice", action="outcome", meeting=mid, kind="homework", ref=self.b, node=self.a)
        self.assertEqual(len(self.m("alice", action="view", meeting=mid)["meeting"]["outcomes"]), 1)
        self.S.handle("alice", {"op": "summary", "id": self.a, "text": "要点はこう", "drafted_by_ai": True, "edited": True})
        v = {n["id"]: n for n in self.m("bob", action="view", meeting=mid)["nodes"]}
        self.assertEqual(v[self.a]["summary"]["text"], "要点はこう")
        self.S.handle("alice", {"op": "show", "id": self.a, "session": "abcdefabcdef", "file": "fig1.png", "on": False})
        self.assertNotIn("shows", self.S.load()[self.a])

    def test_figures_chosen_in_order_and_counted(self):
        # 図の候補 (2026-12-01): the presenter's chosen figures in order, also
        # from another person's session (owner); the counts for the research
        mid = self.m("alice", action="new", title="会", roots=[self.root])["meeting"]["id"]
        h = self.S.handle
        h("alice", {"op": "show", "id": self.a, "candidates": 5, "others": 2})
        h("alice", {"op": "show", "id": self.a, "set": [{"session": "abcdefabcdef", "file": "b.png"},
                                                       {"session": "bbbbbbbbbbbb", "file": "a.png", "owner": "bob"}]})
        shows = self.S.load()[self.a]["shows"]
        self.assertEqual([(x["file"], x.get("owner", x["by"])) for x in shows], [("b.png", "alice"), ("a.png", "bob")])
        h("alice", {"op": "show", "id": self.a, "set": [{"session": "bbbbbbbbbbbb", "file": "a.png", "owner": "bob"}]})
        self.assertEqual([x["file"] for x in self.S.load()[self.a]["shows"]], ["a.png"])     # the order and the choice are the presenter's
        for bad in ([{"session": "x", "file": "a.png"}], [{"session": "abcdefabcdef", "file": "../a"}],
                    [{"session": "abcdefabcdef", "file": "a.png", "owner": "Bad Name"}], "x"):
            with self.assertRaises(ValueError):
                h("alice", {"op": "show", "id": self.a, "set": bad})
        with self.assertRaises(ValueError):
            h("alice", {"op": "show", "id": self.a, "candidates": 1, "others": 2})
        self.m("alice", action="start", meeting=mid)
        ref = self.m("bob", action="fileref", meeting=mid, node=self.a, i=0)
        self.assertEqual((ref["by"], ref["owner"]), ("alice", "bob"))            # read from bob's backend, as alice
        hist = [e["changes"] for e in h("alice", {"op": "history", "id": self.a})["history"] if e["op"] == "show"]
        self.assertIn({"candidates": 5, "others": 2}, hist)
        self.assertIn({"set": 2, "others": 1}, hist)
        # 図を選ぶ (2026-12-06): only how many the AI picked and the presenter changed
        h("alice", {"op": "show", "id": self.a, "ai_picked": 2, "ai_changed": 1})
        hist = [e["changes"] for e in h("alice", {"op": "history", "id": self.a})["history"] if e["op"] == "show"]
        self.assertIn({"ai_picked": 2, "ai_changed": 1}, hist)
        for bad in ({"ai_picked": -1, "ai_changed": 0}, {"ai_picked": True, "ai_changed": 0}, {"ai_picked": 2}):
            with self.assertRaises(ValueError):
                h("alice", dict(bad, op="show", id=self.a))
        # the one-page summary: four parts and the session lines it rests on
        h("alice", {"op": "summary", "id": self.a, "did": "測った", "why": "比べるため", "found": "速い", "open": "",
                    "sources": [{"kind": "session", "ref": "bbbbbbbbbbbb#12", "owner": "bob"}, {"kind": "session", "ref": "bad"}],
                    "drafted_by_ai": True, "edited": False})
        sm = {n["id"]: n for n in self.m("bob", action="view", meeting=mid)["nodes"]}[self.a]["summary"]
        self.assertEqual((sm["did"], sm["found"]), ("測った", "速い"))
        self.assertNotIn("open", sm)
        self.assertIn("何をした: 測った", sm["text"])
        self.assertEqual(sm["sources"], [{"kind": "session", "ref": "bbbbbbbbbbbb#12", "owner": "bob"}])
        last = [e["changes"] for e in h("alice", {"op": "history", "id": self.a})["history"] if e["op"] == "summary"][-1]
        self.assertEqual((last["sources"], last["others"], last["edited"]), (1, 1, False))

    def test_agenda_turns_and_the_moderator(self):
        h = self.S.handle
        c = h("alice", {"op": "add", "title": "bob の枝", "parent": self.root})["node"]["id"]
        mid = self.m("alice", action="new", title="12/3 のラボミーティング")["meeting"]["id"]      # a meeting with no one yet
        self.m("alice", action="join", meeting=mid, minutes=10, nodes=[self.a])
        self.m("bob", action="join", meeting=mid, minutes=5, nodes=[c])
        with self.assertRaises(PermissionError):                 # one's own place only
            self.m("bob", action="entry", meeting=mid, who="alice", minutes=1)
        self.m("bob", action="entry", meeting=mid, links=[{"title": "デモ", "url": "https://example.org/demo", "embed": False}], share="最後にデモ")
        with self.assertRaises(ValueError):
            self.m("bob", action="entry", meeting=mid, links=[{"url": "javascript:alert(1)"}])
        self.m("alice", action="order", meeting=mid, order=["bob", "alice"])
        mt = self.m("alice", action="start", meeting=mid)["meeting"]
        self.assertEqual((mt["turn"], mt["holder"], mt["presenter"], mt["mode"]), (0, "bob", "bob", "wait"))
        with self.assertRaises(PermissionError):                 # only the presenter now
            self.m("carol", action="begin", meeting=mid)
        mt = self.m("bob", action="begin", meeting=mid)["meeting"]
        self.assertEqual((mt["mode"], mt["cur"], mt["agenda"][0]["state"]), ("tree", c, "now"))
        mt = self.m("bob", action="mode", meeting=mid, mode="material", material={"kind": "link", "i": 0})["meeting"]
        self.assertEqual(mt["material"], {"kind": "link", "i": 0})
        with self.assertRaises(PermissionError):                 # alice is next, not now
            self.m("carol", action="go", meeting=mid, node=self.a)
        mt = self.m("alice", action="take", meeting=mid)["meeting"]          # the moderator takes it back
        self.assertEqual(mt["holder"], "alice")
        with self.assertRaises(PermissionError):
            self.m("bob", action="go", meeting=mid, node=c)
        self.m("alice", action="give", meeting=mid)
        self.m("alice", action="extend", meeting=mid, minutes=3)
        mt = self.m("bob", action="next", meeting=mid)["meeting"]           # 終わる → 次の人
        self.assertEqual((mt["turn"], mt["holder"], mt["mode"], mt["cur"]), (1, "alice", "wait", None))
        self.assertEqual((mt["agenda"][0]["state"], mt["agenda"][0]["extra"]), ("done", 3))
        mt = self.m("alice", action="back", meeting=mid)["meeting"]         # back to bob
        self.assertEqual((mt["turn"], mt["holder"], mt["agenda"][0]["state"]), (0, "bob", "waiting"))
        mt = self.m("alice", action="skip", meeting=mid)["meeting"]         # bob skipped: alice
        self.assertEqual((mt["agenda"][0]["state"], mt["holder"]), ("skipped", "alice"))
        self.m("alice", action="begin", meeting=mid)
        mt = self.m("alice", action="next", meeting=mid)["meeting"]         # no one left
        self.assertEqual((mt["turn"], mt["holder"], mt["mode"]), (None, "alice", "wait"))
        with open(self.S.HISTORY) as f:
            rows = [json.loads(x)["changes"] for x in f if '"meet"' in x]
        nxt = [r for r in rows if r.get("action") == "next" and "secs" in r]
        self.assertEqual(nxt[0]["minutes"], 5)
        self.assertIn("example.org", json.dumps(rows))          # the content is kept in the log (the research takes no text)

    def test_bm_view_key(self):
        mid = self.m("alice", action="new", title="会", roots=[self.root])["meeting"]["id"]
        with self.assertRaises(PermissionError):
            self.m("bob", action="view_key", meeting=mid)
        key = self.m("alice", action="view_key", meeting=mid)["view_key"]
        self.assertEqual(len(key), 43)
        self.assertNotIn(key, json.dumps(self.m("bob", action="view", meeting=mid)))   # never handed with the meeting
        with self.assertRaises(PermissionError):               # the gateway's lookup
            self.m("alice", action="by_key", key=key)
        self.assertEqual(self.m(self.S.GATEWAY_USER, action="by_key", key=key)["meeting"], mid)
        self.m("alice", action="start", meeting=mid)
        self.m("alice", action="end", meeting=mid)
        with self.assertRaises(LookupError):                   # ended: the address is gone
            self.m(self.S.GATEWAY_USER, action="by_key", key=key)

    def test_proxy_answers_are_seen_by_few(self):
        h = self.S.handle
        mid = self.m("alice", action="new", title="会", roots=[self.root])["meeting"]["id"]
        q = self.m("bob", action="question", meeting=mid, node=self.a, text="どう測った?", to_maker=True)["question"]
        self.assertEqual(q["maker"], "alice")
        with self.assertRaises(PermissionError):
            self.m("carol", action="answer", meeting=mid, question=q["id"], text="x", ai=True, proxy=True,
                   sources=[{"kind": "session", "ref": "aaaaaaaaaaaa#1"}])
        self.m("alice", action="answer", meeting=mid, question=q["id"], text="記録ではこう測った", ai=True, proxy=True,
               sources=[{"kind": "session", "ref": "aaaaaaaaaaaa#1"}])
        see = lambda u: [a["text"] for x in self.m(u, action="view", meeting=mid)["meeting"]["questions"] for a in x["answers"]]
        self.assertEqual(see("bob"), ["記録ではこう測った"])          # who asked
        self.assertEqual(see("carol"), [])                          # not the rest of the lab
        self.m("alice", action="withdraw", meeting=mid, question=q["id"])
        self.assertEqual(see("bob"), [""])                          # taken back: the words are gone from the meeting
        hist = str(h("carol", {"op": "history", "id": self.a})["history"])
        self.assertNotIn("記録ではこう測った", hist)               # a proxy answer is not in the history the lab reads
        with open(self.S.MEET_LOG) as f:                            # but kept in the root-only meeting log
            log = [json.loads(x) for x in f]
        self.assertEqual([(r["action"], r["content"]["text"]) for r in log],
                         [("answer", "記録ではこう測った"), ("withdraw", "記録ではこう測った")])
        self.assertEqual(oct(os.stat(self.S.MEET_LOG).st_mode & 0o777), "0o600")
        del h


class MeetBackendTest(unittest.TestCase):
    """The backend's part: 「会議で見せる」 (own sessions, not the Email box,
    in the outbox), the room's screen (live only, no question text), the
    file ref, and `aiza-tree show` from a session."""
    def setUp(self):
        from test_shared_search import B
        self.B = B
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        self.S = load("aiza_tree_store_mb", ROOT / "bin" / "aiza-tree-store",
                      {"AIZA_TREE_DIR": d, "AIZA_TREE_NOTIFY_HELPER": "", "AIZA_DISCORD_TREE_LINKS": os.path.join(d, "dl.json")})
        self.S.in_lab = lambda u: True
        self.S.notify_members = lambda *a: None
        me = self.me = B.getpass.getuser()

        def call(req):          # as the real one: the store's refusal comes back as a ValueError
            try:
                return dict(self.S.handle(me, req), ok=True)
            except (LookupError, PermissionError) as e:
                raise ValueError(str(e))
        self.sid, self.mail = "0123456789ab", "0123456789ac"
        metas = {self.sid: {"id": self.sid, "label": "s", "tmux_location": "container"},
                 self.mail: {"id": self.mail, "label": "m", "preset": next(iter(B.MAIL_PRESETS))}}
        out = Path(d) / "outbox"
        out.mkdir()
        (out / "fig1.png").write_bytes(b"png")

        def open_in_outbox(sid, name):
            if "/" in name or not (out / name).exists():
                raise FileNotFoundError(name)
            return os.open(out / name, os.O_RDONLY)
        self.metas = metas
        for k, v in {"tree_call": call, "load_meta": metas.get, "open_in_outbox": open_in_outbox,
                     "_meet_shown_seen": set(), "MEET_EXPLAIN": Path(d) / "meet-explain.json", "STATE_DIR": Path(d),
                     "viewer_lang": lambda: "ja",
                     # a devbox session unless the Email box's (the words of root/host ones never go to the box)
                     "spawn_kind_of": lambda sid: "mail" if sid == self.mail else "devbox"}.items():
            x = mock.patch.object(B, k, v)
            x.start()
            self.addCleanup(x.stop)
        self.root = self.S.handle(me, {"op": "add", "title": "研究", "visibility": "lab", "links": {"session": self.sid}})["node"]["id"]

    def test_show_own_files_only(self):
        n = self.B.meet_show(self.root, self.sid, "fig1.png", True)
        self.assertEqual(n["shows"][0]["file"], "fig1.png")
        with self.assertRaises(PermissionError):
            self.B.meet_show(self.root, self.mail, "fig1.png", True)
        with self.assertRaises(OSError):
            self.B.meet_show(self.root, self.sid, "nothere.png", True)
        with self.assertRaises(LookupError):
            self.B.meet_show(self.root, "ffffffffffff", "fig1.png", True)

    def test_the_box_is_told_by_its_directory(self):
        # a box session whose meta says it is a devbox one (the box writes its meta): still refused
        # (R2 of aiza-verbs B, 2026-12-05)
        boxed = "0123456789ad"
        self.metas[boxed] = {"id": boxed, "label": "b", "tmux_location": "container"}
        with mock.patch.object(self.B, "spawn_kind_of", lambda sid: "mail" if sid == boxed else "devbox"):
            with self.assertRaises(PermissionError):
                self.B.meet_show(self.root, boxed, "fig1.png", True)
            with self.assertRaises(PermissionError):
                self.B.meet_deck(self.root, [{"session": boxed, "file": "fig1.png"}])
            with self.assertRaises(PermissionError):
                self.B.meet_files(boxed)
            self.assertEqual(self.B.meet_show(self.root, self.sid, "fig1.png", True)["shows"][0]["file"], "fig1.png")

    def test_deck_checks_own_sessions_only_here(self):
        n = self.B.meet_deck(self.root, [{"session": self.sid, "file": "fig1.png"},
                                         {"session": "bbbbbbbbbbbb", "file": "x.png", "owner": "someone"}])
        self.assertEqual([(x["file"], x.get("owner")) for x in n["shows"]], [("fig1.png", None), ("x.png", "someone")])
        with self.assertRaises(PermissionError):                       # never the Email box
            self.B.meet_deck(self.root, [{"session": self.mail, "file": "fig1.png"}])
        with self.assertRaises(OSError):
            self.B.meet_deck(self.root, [{"session": self.sid, "file": "nothere.png"}])

    def test_summary_from_other_peoples_shared_sessions(self):
        # the page hands in what it read of a shared session linked under the node
        other = "bbbbbbbbbbbb"
        self.S.handle(self.me, {"op": "add", "title": "下", "parent": self.root, "visibility": "lab", "links": {"session": other}})
        got = {}

        def claude(system, text, schema):
            got["text"] = text
            return {"did": "測った", "why": "", "found": "", "open": "", "sources": [{"session": other, "seq": 3}]}
        with mock.patch.object(self.B, "_issue_claude", claude), mock.patch.object(self.B, "_meet_live_nodes", lambda: set()):
            self.B.meet_explain_request(self.root, "summary", others=[
                {"session": other, "owner": "bob", "label": "bob の", "events": [{"seq": 3, "type": "agent_output", "text": "結果は 3 倍"}]},
                {"session": "cccccccccccc", "owner": "bob", "events": [{"seq": 1, "type": "agent_output", "text": "関係ない枝"}]}])
            st = self.B.meet_state()
            self.assertTrue(self.B.meet_make(st["queue"][0], self.S.handle(self.me, {"op": "list"})["nodes"], self.me))
        self.assertIn("結果は 3 倍", got["text"])
        self.assertNotIn("関係ない枝", got["text"])                       # only a session linked under this node
        it = self.B.meet_state()["items"][self.root]["summary"]
        self.assertEqual(it["sources"], [{"kind": "session", "ref": f"{other}#3", "owner": "bob"}])
        self.assertEqual(it["others"], 1)

    def test_the_ai_picks_the_points(self):
        # 要点 (2026-12-03): asked for with the summary, kept with its draft
        got = {}

        def claude(system, text, schema):
            got["system"], got["schema"] = system, schema
            return {"did": "測った", "why": "", "found": "", "open": "", "sources": [], "points": ["指令値と電圧で回った", " ", "x" * 300]}
        with mock.patch.object(self.B, "_issue_claude", claude), mock.patch.object(self.B, "_meet_live_nodes", lambda: set()):
            self.B.meet_explain_request(self.root, "summary")
            self.assertTrue(self.B.meet_make(self.B.meet_state()["queue"][0], self.S.handle(self.me, {"op": "list"})["nodes"], self.me))
        self.assertIn("points", got["schema"]["required"])
        self.assertIn("実測", got["system"])
        self.assertEqual(self.B.meet_state()["items"][self.root]["summary"]["points"], ["指令値と電圧で回った", "x" * 120])

    def test_only_what_is_missing_is_added(self):
        # 追加分だけ (2026-12-03, the user)
        evs = [{"type": "user_message", "seq": 3, "ts": 100.0, "text": "条件Aで回した"}]
        asked = []

        def claude(system, text, schema):
            asked.append((system, text))
            return replies.pop(0)
        live = mock.patch.object(self.B, "_meet_live_nodes", lambda: set())
        ev = mock.patch.object(self.B, "events_page", lambda sid, limit=50: (list(evs), None))
        cl = mock.patch.object(self.B, "_issue_claude", claude)
        live.start(), ev.start(), cl.start()
        self.addCleanup(live.stop), self.addCleanup(ev.stop), self.addCleanup(cl.stop)
        nodes = lambda: self.S.handle(self.me, {"op": "list"})["nodes"]   # noqa: E731
        made = lambda: self.B.meet_state()["items"][self.root]["summary"]   # noqa: E731

        def make():
            q = self.B.meet_state()["queue"]
            self.assertEqual(len(q), 1)
            self.assertTrue(self.B.meet_make(q[0], nodes(), self.me))
            st = self.B.meet_state()
            st["queue"] = []
            self.B._issue_write(self.B.MEET_EXPLAIN, st)
        # one made before 要点 (no points, nothing of what it was made from): only 要点 is asked for
        st = self.B.meet_state()
        st["items"][self.root] = {"summary": {"ts": 200.0, "did": "回した", "why": "比べる", "found": "差", "open": "条件B",
                                              "sources": [{"kind": "session", "ref": f"{self.sid}#3"}]}}
        self.B._issue_write(self.B.MEET_EXPLAIN, st)
        replies = [{"did": "", "why": "", "found": "", "open": "", "sources": [], "points": ["条件Aで回った"]}]
        self.assertEqual(self.B.meet_explain_request(self.root, "summary"), {"queued": True, "after_meeting": False})
        make()
        self.assertIn("欠けている欄 points", asked[-1][0])
        self.assertIn("# 前の版\ndid: 回した", asked[-1][1])
        self.assertIn("条件Aで回した", asked[-1][1])              # the whole, for a part missing
        it = made()
        self.assertEqual((it["did"], it["found"], it["points"], it["added"]), ("回した", "差", ["条件Aで回った"], ["points"]))
        self.assertEqual(it["sources"], [{"kind": "session", "ref": f"{self.sid}#3"}])
        self.assertNotIn("seen", self.B.meet_explained(self.root)["items"]["summary"])
        # nothing new, nothing missing: the AI is not asked
        n = len(asked)
        self.assertEqual(self.B.meet_explain_request(self.root, "summary"), {"queued": False, "same": True, "after_meeting": False})
        self.assertEqual(len(asked), n)
        self.assertEqual(self.B.meet_state()["queue"], [])
        self.assertIn("summary", self.B.meet_explained(self.root)["same"])
        # something new in the session: only that goes in, added after the words before
        evs.append({"type": "agent_output", "seq": 5, "ts": 300.0, "text": "条件Cでは3倍"})
        replies = [{"did": "", "why": "", "found": "条件Cでは3倍になった", "open": "", "points": ["条件Aで回った", "条件Cで3倍"],
                    "sources": [{"session": self.sid, "seq": 5}]}]
        self.assertTrue(self.B.meet_explain_request(self.root, "summary")["queued"])
        make()
        self.assertIn("条件Cでは3倍", asked[-1][1])
        self.assertNotIn("条件Aで回した", asked[-1][1])           # only what is new
        it = made()
        self.assertEqual(it["found"], "差\n条件Cでは3倍になった")
        self.assertEqual(it["did"], "回した")
        self.assertEqual(it["points"], ["条件Aで回った", "条件Cで3倍"])
        self.assertEqual(it["added"], ["found", "points"])
        self.assertEqual(len(it["sources"]), 2)
        # published with the 要点 changed by the presenter: those stay; the published words are the base
        self.S.handle(self.me, {"op": "summary", "id": self.root, "did": "回した(直した)", "why": "比べる", "found": it["found"],
                                "open": "条件B", "edited": True, "points": ["直した要点"], "points_edited": True})
        evs.append({"type": "agent_output", "seq": 7, "ts": 400.0, "text": "条件Dは止まった"})
        replies = [{"did": "", "why": "", "found": "", "open": "条件Dで止まる", "points": ["別の要点"], "sources": []}]
        self.B.meet_explain_request(self.root, "summary")
        make()
        self.assertIn("points は空", asked[-1][0])
        it = made()
        self.assertEqual((it["did"], it["open"], it["points"], it["from"]), ("回した(直した)", "条件B\n条件Dで止まる", ["直した要点"], "published"))
        # 最初から作り直す: the whole, nothing of before
        replies = [{"did": "新しく", "why": "", "found": "", "open": "", "points": ["新"], "sources": []}]
        self.B.meet_explain_request(self.root, "summary", fresh=True)
        self.assertTrue(self.B.meet_state()["queue"][0]["fresh"])
        make()
        self.assertNotIn("# 前の版", asked[-1][1])
        self.assertEqual((made()["did"], made()["points"]), ("新しく", ["新"]))
        self.assertNotIn("added", made())

    def test_figures_go_to_the_node_they_fit(self):
        # 図と枝 (2026-12-03): one session on the root made the figures of the nodes under it
        h = self.S.handle
        circ = h(self.me, {"op": "add", "title": "回路", "parent": self.root, "visibility": "lab"})["node"]["id"]
        motor = h(self.me, {"op": "add", "title": "モータ", "parent": self.root, "visibility": "lab"})["node"]["id"]
        fig = lambda f, t=100000.0: {"owner": self.me, "session": self.sid, "file": f, "mtime": t, "node": self.root}   # noqa: E731
        figs = [fig("circuit.png"), fig("torque.csv"), fig("x.txt")]
        evs = [{"type": "agent_output", "seq": 3, "ts": 99990.0, "text": "回路図を circuit.png に描いた"},
               {"type": "agent_output", "seq": 4, "ts": 1.0, "text": "ずっと前の話"}]
        got = {}

        def claude(system, text, schema):
            if "places" in schema["properties"]:
                got["fig"] = text
                return {"places": [{"fig": 0, "node": circ}, {"fig": 1, "node": "n0000000000ff"}]}
            return {"did": "回した", "why": "比べる", "found": "差", "open": "なし", "sources": [], "points": ["a"]}
        with mock.patch.object(self.B, "_issue_claude", claude), mock.patch.object(self.B, "_meet_live_nodes", lambda: set()), \
                mock.patch.object(self.B, "events_page", lambda sid, limit=50: (list(evs), None)):
            w = self.B.meet_fig_where(self.root, figs)["places"]
            self.assertEqual({k.split("/")[-1]: v["by"] for k, v in w.items()}, {"circuit.png": "linked", "torque.csv": "linked"})  # not a figure: left out
            self.B.meet_explain_request(self.root, "summary", figs=figs)
            q = self.B.meet_state()["queue"][0]
            self.assertEqual(len(q["figs"]), 2)
            self.assertTrue(self.B.meet_make(q, h(self.me, {"op": "list"})["nodes"], self.me))
            self.assertIn("回路(ID", got["fig"])
            self.assertIn("回路図を circuit.png に描いた", got["fig"])       # what the session said about it
            self.assertNotIn("ずっと前の話", got["fig"])
            w = self.B.meet_fig_where(self.root, figs)["places"]
            at = {k.split("/")[-1]: (v["node"], v["by"]) for k, v in w.items()}
            self.assertEqual(at["circuit.png"], (circ, "ai"))
            self.assertEqual(at["torque.csv"], (self.root, "ai"))             # a node not under it: stays
            # made again: only new figures are placed; the summary itself is the same
            st = self.B.meet_state()
            st["queue"] = []
            self.B._issue_write(self.B.MEET_EXPLAIN, st)
            got.clear()
            self.assertTrue(self.B.meet_explain_request(self.root, "summary", figs=figs)["same"])
            self.assertNotIn("fig", got)
            self.assertTrue(self.B.meet_explain_request(self.root, "summary", figs=figs + [fig("rpm.png")])["queued"])
            # the presenter's own choice comes first and stays
            self.B.meet_fig_move(fig("circuit.png"), motor)
            self.assertEqual(self.B.meet_fig_where(self.root, figs)["places"][f"{self.me}/{self.sid}/circuit.png"], {"node": motor, "by": "me"})
            self.B.meet_fig_move(fig("circuit.png"), None)
            self.assertEqual(self.B.meet_fig_where(self.root, figs)["places"][f"{self.me}/{self.sid}/circuit.png"]["by"], "ai")
            with self.assertRaises(ValueError):
                self.B.meet_fig_move({"owner": self.me, "session": "../x", "file": "a.png"}, motor)

    def test_the_ai_picks_two_figures_of_a_node(self):
        # 図を選ぶ (2026-12-06): with the summary, for a node with 3 or more candidates the
        # presenter has not chosen from; small images of their own figures only
        # the figures by their first bytes alone (all the backend checks here; no PIL: the box has none)
        out = Path(self.tmp.name) / "outbox"
        for i, name in enumerate(("a.png", "b.png", "c.jpg")):
            head = b"\xff\xd8\xff\xe0" if name.endswith(".jpg") else b"\x89PNG\r\n\x1a\n"
            (out / name).write_bytes(head + bytes([i]) * 4000)
        made_small = []

        def box_thumb(raw):              # the box's ffmpeg (the real one runs in the box): a small JPEG
            made_small.append(raw[:8])
            return b"\xff\xd8\xff\xe0small" + raw[:8]
        for k, v in {"_figpick_path": lambda: Path(self.tmp.name) / "meet-figpick.json", "_box_thumb": box_thumb}.items():
            x = mock.patch.object(self.B, k, v)
            x.start()
            self.addCleanup(x.stop)
        fig = lambda f, t, **k: dict({"owner": self.me, "session": self.sid, "file": f, "mtime": t, "node": self.root}, **k)   # noqa: E731
        figs = [fig("a.png", 100.0), fig("b.png", 300.0), fig("c.jpg", 200.0), fig("log.txt", 400.0),
                fig("m.png", 500.0, session=self.mail),                                    # the Email box's: never
                fig("o.png", 50.0, owner="bob", session="bbbbbbbbbbbb")]                  # another's: by name only
        asked = []

        hosts = []

        def claude(system, text, schema, images=None, host=False):
            if "picks" not in schema["properties"]:
                return {"did": "回した", "why": "", "found": "", "open": "", "sources": [], "points": ["速い"]}
            asked.append((system, text, images))
            hosts.append(host)
            return {"picks": [{"fig": 0, "why": "新しい版"}, {"fig": 0, "why": "同じ"}, {"fig": 9, "why": "無い"},
                              {"fig": 3, "why": "他の人の"}, {"fig": 1, "why": "三つ目"}]}
        nodes = lambda: self.S.handle(self.me, {"op": "list"})["nodes"]   # noqa: E731

        def make(fs):
            self.B.meet_explain_request(self.root, "summary", figs=fs, fresh=True)
            q = self.B.meet_state()["queue"]
            self.assertTrue(self.B.meet_make(q[0], nodes(), self.me))
            st = self.B.meet_state()
            st["queue"] = []
            self.B._issue_write(self.B.MEET_EXPLAIN, st)
        live = set()
        host = "0123456789ae"                                             # a host (root) session of one's own
        self.metas[host] = {"id": host, "label": "h"}
        (out / "h.png").write_bytes((out / "a.png").read_bytes())
        figs.append(fig("h.png", 40.0, session=host))
        kinds = {self.mail: "mail", host: "root"}
        with mock.patch.object(self.B, "_issue_claude", claude), mock.patch.object(self.B, "_meet_live_nodes", lambda: live), \
                mock.patch.object(self.B, "spawn_kind_of", lambda sid: kinds.get(sid, "devbox")), \
                mock.patch.object(self.B, "events_page", lambda sid, limit=50: ([{"type": "agent_output", "seq": 1, "ts": 40.0,
                                                                                   "text": "ホストで h.png を描いた" if sid == host else "a.png を描いた"}], None)):
            make(figs)
            self.assertEqual(len(asked), 1)
            system, text, images = asked[0]
            self.assertIn("2 枚", system)
            self.assertNotIn("m.png", text)
            self.assertNotIn("log.txt", text)
            self.assertIn("o.png", text)
            self.assertIn("h.png(作った時刻", text)                       # a root/host session's figure: no image
            self.assertIn("ホストで", text)                                # its words: in, as the host's Claude makes it (12-06)
            self.assertEqual(hosts, [True])
            self.assertIn("a.png を描いた", text)
            self.assertEqual(len(made_small), 3)                           # never decoded out here (F2)
            self.assertEqual(len(images), 3)                               # a, b, c -- not bob's, not the host one's
            for kind, b64 in images:
                self.assertEqual(kind, "image/jpeg")
                small = base64.b64decode(b64)
                self.assertTrue(small.startswith(b"\xff\xd8\xff\xe0small"), small)   # what the box made, as it made it
            got = self.B.meet_explained(self.root)["figpick"]
            self.assertEqual([(p["file"], p["why"]) for p in got["picks"]], [("b.png", "新しい版"), ("o.png", "他の人の")])
            self.assertFalse(got["touched"])
            # nothing new: not asked again; a new figure: asked again
            make(figs)
            self.assertEqual(len(asked), 1)
            make(figs + [fig("d.png", 600.0)])
            self.assertEqual(len(asked), 2)
            # during the meeting: never
            live.add(self.root)
            make(figs + [fig("e.png", 700.0)])
            self.assertEqual(len(asked), 2)
            live.clear()
            # touched by the presenter: never again
            self.B.meet_figpick_touch(self.root)
            make(figs + [fig("e.png", 700.0)])
            self.assertEqual(len(asked), 2)
            self.assertTrue(self.B.meet_explained(self.root)["figpick"]["touched"])
            with self.assertRaises(ValueError):
                self.B.meet_figpick_touch("../x")
            # another node: 3 candidates -> 1; 2 -> not asked; the presenter's own shows -> not asked
            k = self.S.handle(self.me, {"op": "add", "title": "下", "parent": self.root, "visibility": "lab"})["node"]["id"]
            three = [fig(n, t, node=k) for n, t in (("k1.png", 1.0), ("k2.png", 2.0), ("k3.png", 3.0))]   # placed nowhere yet
            st = self.B.meet_state()                                       # H1 b: its summary draft made on the host
            st["items"][k] = {"summary": {"ts": 1.0, "did": "ホストで作った下書き", "host": True}}
            self.B._issue_write(self.B.MEET_EXPLAIN, st)
            n = self.B.meet_pick_figs(k, three, nodes(), self.me)
            self.assertEqual(n, 1)
            self.assertIn("ホストで作った下書き", asked[-1][1])
            self.assertTrue(hosts[-1])                                     # devbox figures only, still the host's Claude
            self.assertIn("1 枚", asked[-1][0])
            self.assertIsNone(self.B.meet_pick_figs(k, three[:2], nodes(), self.me))
            j = self.S.handle(self.me, {"op": "add", "title": "下2", "parent": self.root, "visibility": "lab"})["node"]["id"]
            self.B.meet_deck(j, [{"session": self.sid, "file": "fig1.png"}])
            self.assertIsNone(self.B.meet_pick_figs(j, [fig(n, t, node=j) for n, t in (("j1.png", 1.0), ("j2.png", 2.0), ("j3.png", 3.0))],
                                                    nodes(), self.me))
            self.assertEqual(len(asked), 3)

    def test_a_boxs_private_words_stay_out_of_the_material(self):
        # 監査: the lab's meeting screen never gets what an Email box's session wrote (its notes, its
        # 説明, their history rows) -- the presenter's own store answer has them whole
        k = self.S.handle(self.me, {"op": "add", "title": "メールの件", "parent": self.root, "visibility": "lab",
                                    "desc": "箱の説明の文", "private": True})["node"]["id"]
        self.S.handle(self.me, {"op": "note", "id": k, "text": "箱のノートの文", "private": True})
        self.S.handle(self.me, {"op": "note", "id": k, "text": "ふつうのノート"})
        nodes = self.S.handle(self.me, {"op": "list"})["nodes"]
        self.assertIn("箱のノートの文", str(nodes))                           # the presenter's own answer
        text = self.B._meet_material(self.root, nodes, self.me)[0]
        self.assertNotIn("箱のノートの文", text)
        self.assertNotIn("箱の説明の文", text)
        self.assertIn("ふつうのノート", text)
        self.assertIn("(本人だけ)", text)
        text = self.B._meet_material(k, nodes, self.me)[0]                  # its own history rows too
        self.assertNotIn("箱のノートの文", text)
        self.assertIn("ふつうのノート", text)

    def test_root_and_host_words_stay_out_of_the_box(self):
        # F1 of 図を選ぶ (漏洩対策 12-06): the summary's material has one's devbox sessions' words only
        host = "0123456789ae"
        self.metas[host] = {"id": host, "label": "h"}
        self.S.handle(self.me, {"op": "add", "title": "ホストの枝", "parent": self.root, "visibility": "lab", "links": {"session": host}})
        evs = lambda sid, limit=50: ([{"type": "user_message", "seq": 1, "ts": 1.0, "text": f"{sid} で言ったこと"}], None)   # noqa: E731
        with mock.patch.object(self.B, "spawn_kind_of", lambda sid: "root" if sid == host else "devbox"), \
                mock.patch.object(self.B, "events_page", evs):
            text = self.B._meet_material(self.root, self.S.handle(self.me, {"op": "list"})["nodes"], self.me)[0]
            self.assertIn(f"{self.sid} で言ったこと", text)
            self.assertNotIn(f"{host} で言ったこと", text)
            self.assertEqual(self.B._fig_context({"owner": self.me, "session": host, "file": "x.png", "mtime": 1.0}, self.me, None, {}), "")
            self.assertIn("言ったこと", self.B._fig_context({"owner": self.me, "session": self.sid, "file": "x.png", "mtime": 1.0}, self.me, None, {}))

    def test_root_and_host_words_go_to_the_hosts_claude(self):
        # the user 12-06: a summary with a root/host session's words is made whole by
        # the host's own Claude; without its login it is said (host_login), never made without them
        host = "0123456789ae"
        self.metas[host] = {"id": host, "label": "h"}
        self.S.handle(self.me, {"op": "add", "title": "ホストの枝", "parent": self.root, "visibility": "lab", "links": {"session": host}})
        evs = lambda sid, limit=50: ([{"type": "user_message", "seq": 1, "ts": 1.0, "text": f"{sid} で言ったこと"}], None)   # noqa: E731
        calls = []
        answer = {"v": {"did": "回した", "why": "", "found": "", "open": "", "sources": [], "points": ["a"]}}

        def claude(system, text, schema, host=False):
            calls.append((host, text))
            return answer["v"]
        nodes = lambda: self.S.handle(self.me, {"op": "list"})["nodes"]   # noqa: E731
        with mock.patch.object(self.B, "spawn_kind_of", lambda sid: "root" if sid == host else "devbox"), \
                mock.patch.object(self.B, "events_page", evs), mock.patch.object(self.B, "_issue_claude", claude), \
                mock.patch.object(self.B, "_meet_live_nodes", lambda: set()):
            # devbox words alone: the devbox's Claude (no host=)
            child = next(x for x in nodes() if x.get("title") == "ホストの枝")["id"]
            self.assertFalse(self.B._meet_material(self.root, [x for x in nodes() if x["id"] != child], self.me, with_host=True)[3]["host"])
            self.B.meet_explain_request(self.root, "summary")
            self.assertTrue(self.B.meet_make(self.B.meet_state()["queue"][0], nodes(), self.me))
            self.assertEqual(len(calls), 1)
            host_used, text = calls[0]
            self.assertTrue(host_used)
            self.assertIn(f"{host} で言ったこと", text)
            self.assertIn(f"{self.sid} で言ったこと", text)                # the devbox's words go up with it
            self.assertTrue(self.B.meet_state()["items"][self.root]["summary"]["host"])
            # H1 a: the host session gone (archived: no meta), more devbox words -- what is added to a draft
            # made by the host's Claude is made there too (its 「前の版」 never goes down)
            calls.clear()
            st = self.B.meet_state()
            st["queue"] = []
            self.B._issue_write(self.B.MEET_EXPLAIN, st)
            del self.metas[host]
            evs2 = lambda sid, limit=50: ([{"type": "user_message", "seq": 1, "ts": 1.0, "text": f"{sid} で言ったこと"},   # noqa: E731
                                          {"type": "user_message", "seq": 2, "ts": 2.0, "text": "増えた"}], None)
            with mock.patch.object(self.B, "events_page", evs2):
                self.B.meet_explain_request(self.root, "summary")
                self.assertTrue(self.B.meet_make(self.B.meet_state()["queue"][0], nodes(), self.me))
            self.assertEqual([h for h, _ in calls], [True])
            self.assertNotIn(f"{host} で言ったこと", calls[0][1])          # its words are not read again; the draft is
            self.assertTrue(self.B.meet_state()["items"][self.root]["summary"]["host"])
            self.metas[host] = {"id": host, "label": "h"}
            # H3: the host's Claude logged in but no answer: "ai", and nothing asked of the devbox
            calls.clear()
            answer["v"] = None
            st = self.B.meet_state()
            st["queue"], st["items"] = [], {}
            self.B._issue_write(self.B.MEET_EXPLAIN, st)
            self.B.meet_explain_request(self.root, "summary")
            with mock.patch.object(self.B, "claude_auth_status_host", lambda: {"loggedIn": True}), \
                    mock.patch.object(self.B.os, "access", lambda p, m: True):
                self.assertFalse(self.B.meet_make(self.B.meet_state()["queue"][0], nodes(), self.me))
            self.assertEqual([h for h, _ in calls], [True])
            self.assertEqual(self.B.meet_explained(self.root)["failed"]["summary"]["why"], "ai")
            # the host's Claude not there / logged out: said as host_login, nothing made on the devbox
            calls.clear()
            st = self.B.meet_state()
            st["queue"], st["items"], st["failed"] = [], {}, {}
            self.B._issue_write(self.B.MEET_EXPLAIN, st)
            self.B.meet_explain_request(self.root, "summary")
            with mock.patch.object(self.B, "claude_auth_status_host", lambda: {"loggedIn": False}), \
                    mock.patch.object(self.B.os, "access", lambda p, m: True):
                self.assertFalse(self.B.meet_make(self.B.meet_state()["queue"][0], nodes(), self.me))
            self.assertEqual([h for h, _ in calls], [True])
            self.assertEqual(self.B.meet_explained(self.root)["failed"]["summary"]["why"], "host_login")
        # the answers to questions stay the devbox's own words only
        with mock.patch.object(self.B, "spawn_kind_of", lambda sid: "root" if sid == host else "devbox"), mock.patch.object(self.B, "events_page", evs):
            self.assertNotIn(f"{host} で言ったこと", self.B._meet_material(self.root, nodes(), self.me)[0])

    def test_a_thumbnail_is_made_in_the_box(self):
        # F2: the bytes go to the box's ffmpeg on stdin; only JPEG of a bounded size comes back
        ran = {}

        def run(cmd, input=None, **k):
            ran["cmd"], ran["input"] = cmd, input
            return mock.Mock(returncode=0, stdout=ran["out"])
        with mock.patch.object(self.B.subprocess, "run", run):
            ran["out"] = b"\xff\xd8\xff" + b"x" * 10
            self.assertEqual(self.B._box_thumb(b"\x89PNG..."), ran["out"])
            self.assertEqual(ran["cmd"][:5], ["sandbox", "--stdin", "exec", "--", "ffmpeg"])
            self.assertEqual(ran["input"], b"\x89PNG...")
            ran["out"] = b"<html>"
            self.assertIsNone(self.B._box_thumb(b"\x89PNG..."))
            ran["out"] = b"\xff\xd8\xff" + b"x" * (self.B.MEET_PICK_OUT_MAX + 1)
            self.assertIsNone(self.B._box_thumb(b"\x89PNG..."))
            # not a PNG/JPEG/GIF by its first bytes: not even sent to the box
            ran.clear()
            self.assertIsNone(self.B._fig_thumb({"owner": self.me, "session": self.sid, "file": "fig1.png"}, self.me))
            self.assertEqual(ran, {})

    def test_images_go_on_stdin_not_in_the_arguments(self):
        # F3: with images, the arguments hold the system prompt and the schema only; text and images on stdin
        ran = {}

        def run(cmd, input=None, **k):
            ran["cmd"], ran["input"] = cmd, input
            return mock.Mock(returncode=0, stdout='{"type":"system"}\n{"type":"result","structured_output":{"picks":[]}}\n', stderr="")
        with mock.patch.object(self.B.subprocess, "run", run):
            got = self.B._issue_claude("SYS", "本文ひみつ", {"type": "object"}, images=[("image/jpeg", "QUJD")])
        self.assertEqual(got, {"picks": []})
        self.assertNotIn("本文ひみつ", " ".join(ran["cmd"]))
        self.assertNotIn("QUJD", " ".join(ran["cmd"]))
        self.assertIn("--input-format", ran["cmd"])
        msg = json.loads(ran["input"])
        self.assertEqual(msg["message"]["content"][0], {"type": "text", "text": "本文ひみつ"})
        self.assertEqual(msg["message"]["content"][1]["source"], {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"})

    def test_figures_by_the_nodes_a_session_held(self):
        # the session held 回路 then モータ: a file goes where it was when the file came in (no AI)
        h = self.S.handle
        circ = h(self.me, {"op": "add", "title": "回路", "parent": self.root, "visibility": "lab"})["node"]["id"]
        motor = h(self.me, {"op": "add", "title": "モータ", "parent": self.root, "visibility": "lab"})["node"]["id"]
        nodes = h(self.me, {"op": "list"})["nodes"]
        for x in nodes:
            if x["id"] == circ:
                x["held"] = [{"session": "0123456789ad", "owner": self.me, "role": "lead", "from": 100.0, "to": 200.0}]
            if x["id"] == motor:
                x["held"] = [{"session": "0123456789ad", "owner": self.me, "role": "lead", "from": 200.0, "to": None}]
        f = lambda name, t: {"owner": self.me, "session": "0123456789ad", "file": name, "mtime": t, "node": motor}   # noqa: E731
        w = self.B.meet_fig_where(self.root, [f("a.png", 150.0), f("b.png", 250.0), f("c.png", 50.0)], nodes=nodes)["places"]
        at = {k.split("/")[-1]: (v["node"], v["by"]) for k, v in w.items()}
        self.assertEqual(at, {"a.png": (circ, "link"), "b.png": (motor, "link"), "c.png": (motor, "linked")})
        self.assertEqual(self.B._figs_unplaced(self.root, self.B._meet_figs_clean([f("a.png", 150.0)]), nodes), [])

    def test_explanations_made_before_are_kept(self):
        # 解説の作り置き: one made before and nothing new is not made again
        replies = [{"did": "回した", "why": "比べる", "found": "差", "open": "条件B", "sources": []}]
        with mock.patch.object(self.B, "_issue_claude", lambda *a: replies.pop(0)), \
                mock.patch.object(self.B, "_meet_live_nodes", lambda: set()), \
                mock.patch.object(self.B, "events_page", lambda sid, limit=50: ([{"type": "user_message", "seq": 3, "ts": 1.0, "text": "a"}], None)):
            self.B.meet_explain_request(self.root, "explain")
            self.assertTrue(self.B.meet_make(self.B.meet_state()["queue"][0], self.S.handle(self.me, {"op": "list"})["nodes"], self.me))
            self.assertTrue(self.B.meet_explain_request(self.root, "explain")["same"])
            # a new branch under it is new
            self.S.handle(self.me, {"op": "add", "title": "新しい枝", "parent": self.root, "visibility": "lab"})
            self.assertTrue(self.B.meet_explain_request(self.root, "explain")["queued"])

    def test_a_trial_trees_summary_is_its_spans_conversation(self):
        # 試しの木 (2026-12-04): a node's material is its imported span of one's own session, nothing outside it
        t = self.S.handle(self.me, {"op": "add", "title": "作り直し", "trial": True})["node"]["id"]
        k = self.S.handle(self.me, {"op": "add", "title": "回路", "parent": t})["node"]["id"]
        self.S.handle(self.me, {"op": "held_import", "id": k, "session": self.sid, "from": 100.0, "to": 200.0})
        evs = [{"type": "user_message", "seq": 1, "ts": 50.0, "text": "前の話"}, {"type": "user_message", "seq": 2, "ts": 150.0, "text": "回路の話"},
               {"type": "agent_output", "seq": 3, "ts": 160.0, "text": "回路を直した"}, {"type": "user_message", "seq": 4, "ts": 250.0, "text": "後の話"}]
        got = {}

        def claude(system, text, schema):
            got["text"] = text
            return {"did": "回路を直した", "why": "", "found": "", "open": "", "sources": [{"session": self.sid, "seq": 2}], "points": ["回路"]}
        with mock.patch.object(self.B, "_issue_claude", claude), mock.patch.object(self.B, "events_page", lambda sid, limit=50: (evs, None)):
            self.assertTrue(self.B.meet_make({"node": k, "kind": "summary"}, self.S.handle(self.me, {"op": "list"})["nodes"], self.me))
        self.assertIn("回路の話", got["text"])
        self.assertIn("回路を直した", got["text"])
        self.assertNotIn("前の話", got["text"])
        self.assertNotIn("後の話", got["text"])
        self.assertEqual(self.B.meet_state()["items"][k]["summary"]["sources"], [{"kind": "session", "ref": f"{self.sid}#2"}])

    def test_screen_is_live_only_without_question_text(self):
        mid = self.S.handle(self.me, {"op": "meet", "action": "new", "title": "会", "roots": [self.root]})["meeting"]["id"]
        self.assertEqual(self.B.meet_screen(mid)["nodes"], [])           # not started: nothing on the screen
        self.S.handle(self.me, {"op": "meet", "action": "start", "meeting": mid})
        self.S.handle(self.me, {"op": "meet", "action": "question", "meeting": mid, "node": self.root, "text": "ひみつの問い"})
        self.B.meet_show(self.root, self.sid, "fig1.png", True)
        v = self.B.meet_screen(mid, "ja")
        self.assertEqual(v["meeting"]["questions"], 1)
        self.assertNotIn("ひみつの問い", json.dumps(v, ensure_ascii=False))
        self.assertEqual([n["id"] for n in v["nodes"]], [self.root])
        self.assertEqual(self.B.meet_screen_file(mid, self.root, 0), {"by": self.me, "owner": self.me, "session": self.sid, "file": "fig1.png"})
        self.B.meet_screen_file(mid, self.root, 0)
        self.assertEqual(self.S.load_meetings()[mid]["shown"], 1)       # counted once
        with self.assertRaises(ValueError):
            self.B.meet_screen_file(mid, self.root, 5)

    def test_aiza_tree_show(self):
        with mock.patch.object(self.B, "tree_call", lambda req: dict(self.S.handle(self.me, req), ok=True)):
            st, msg = self.B.tree_from_session(self.sid, {"cmd": "show", "file": "fig1.png"})
            self.assertEqual(st, "ok", msg)
            st, msg = self.B.tree_from_session(self.sid, {"cmd": "show", "file": "x.png"})
            self.assertEqual(st, "failed")
            st, msg = self.B.tree_from_session(self.sid, {"cmd": "show", "file": "fig1.png", "off": True})
        self.assertNotIn("shows", self.S.load()[self.root])
        # #31 (2026-12-04): the tree's own "show" (no file) is the tree, not 会議で見せる
        with mock.patch.object(self.B, "tree_call", lambda req: dict(self.S.handle(self.me, req), ok=True)):
            st, msg = self.B.tree_from_session(self.sid, {"cmd": "meet_show", "file": "fig1.png"})
            self.assertEqual(st, "ok", msg)
            st, msg = self.B.tree_from_session(self.sid, {"cmd": "show"})
            self.assertNotIn("会議で見せる", msg)
            self.assertNotIn("outbox", msg)

    def test_aiza_tree_cli_show_and_meet_show(self):
        # #31: `aiza-tree` / `aiza-tree show` ask for the tree; meet-show for the mark.
        # B#24 (2026-12-05): `show <file>` is no longer meet-show -- refused, sends nothing
        import importlib.machinery, importlib.util
        root = Path(__file__).resolve().parent.parent
        loader = importlib.machinery.SourceFileLoader("aiza_tree_cli31", str(root / "bin" / "aiza-tree"))
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(mod)
        mod.WAIT_SECONDS = 0
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "talkto_out.jsonl"
            with mock.patch.dict(os.environ, {"AIZA_TALKTO": str(out)}):
                for argv in ([], ["show"], ["list"], ["meet-show", "fig1.png"], ["meet-show", "fig1.png", "--off"]):
                    mod.main(argv)
                with mock.patch("sys.stderr", new=io.StringIO()) as err:
                    self.assertEqual(mod.main(["show", "fig1.png"]), 2)
                self.assertIn("meet-show", err.getvalue())
            got = [json.loads(l)["tree"] for l in out.read_text().splitlines()]
        self.assertEqual([g["cmd"] for g in got], ["show", "show", "show", "meet_show", "meet_show"])
        self.assertEqual((got[3]["file"], got[4]["off"]), ("fig1.png", True))
        self.assertIn("meet-show", mod.HELP)

    def meeting(self, start=False):
        mid = self.S.handle(self.me, {"op": "meet", "action": "new", "title": "会", "roots": [self.root]})["meeting"]["id"]
        if start:
            self.S.handle(self.me, {"op": "meet", "action": "start", "meeting": mid})
        return mid

    def test_prepare_says_why_nothing(self):
        mid = self.meeting()
        self.assertEqual(self.B.meet_prepare(mid, "explain"), {"queued": 1, "after_meeting": False})
        # no items in the agenda: 0, and why
        self.S.handle(self.me, {"op": "meet", "action": "entry", "meeting": mid, "nodes": []})
        self.assertEqual(self.B.meet_prepare(mid, "explain"), {"queued": 0, "after_meeting": False, "why": "no_nodes"})
        self.S.handle(self.me, {"op": "meet", "action": "entry", "meeting": mid, "nodes": [self.root]})
        self.assertEqual(self.B.meet_prepare(mid, "explain")["queued"], 1)
        # 🎧 聞く (2026-12-02): only other people's items -- one's own and those under it are left out
        self.S.handle(self.me, {"op": "add", "title": "下の枝", "parent": self.root, "visibility": "lab"})
        self.assertEqual(self.B.meet_prepare(mid, "explain", others_only=True), {"queued": 0, "after_meeting": False, "why": "no_others"})
        self.S.handle(self.me, {"op": "meet", "action": "start", "meeting": mid})
        self.assertEqual(self.B.meet_prepare(mid, "explain"), {"queued": 0, "after_meeting": True, "why": "live"})

    def test_a_summary_not_made_says_why_and_can_be_taken_off(self):
        # 要約を全部 (2026-12-02): the page sees why one was not made, and 止める takes the rest off the queue
        nodes = self.S.handle(self.me, {"op": "list"})["nodes"]
        with mock.patch.object(self.B, "_meet_live_nodes", lambda: set()):
            self.B.meet_explain_request(self.root, "summary")
            with mock.patch.object(self.B, "_issue_claude", lambda *a: None):
                self.assertFalse(self.B.meet_make({"node": self.root, "kind": "summary"}, nodes, self.me))
            self.assertEqual(self.B.meet_explained(self.root)["failed"]["summary"]["why"], "ai")
            with mock.patch.object(self.B, "_issue_claude", lambda *a: {"did": "", "why": "", "found": "", "open": "", "sources": []}):
                self.assertFalse(self.B.meet_make({"node": self.root, "kind": "summary"}, nodes, self.me))
            self.assertEqual(self.B.meet_explained(self.root)["failed"]["summary"]["why"], "empty")
            self.assertFalse(self.B.meet_make({"node": "n0000000000ff", "kind": "summary"}, nodes, self.me))
            self.assertEqual(self.B.meet_explained("n0000000000ff")["failed"]["summary"]["why"], "not_visible")
            # asked again: the old failure goes; taken off the queue before it is made
            self.B.meet_explain_request(self.root, "summary")
            self.assertEqual(self.B.meet_explained(self.root), {"items": {}, "queued": ["summary"], "failed": {}, "same": {},
                                                                    "figpick": {"picks": [], "touched": False}})
            self.assertEqual(self.B.meet_explain_request(self.root, "summary", cancel=True), {"cancelled": True})
            self.assertEqual(self.B.meet_explained(self.root)["queued"], [])
            self.assertEqual(self.B.meet_explain_request(self.root, "summary", cancel=True), {"cancelled": False})
            # made: no failure left
            with mock.patch.object(self.B, "_issue_claude", lambda *a: {"did": "測った", "why": "", "found": "", "open": "", "sources": []}):
                self.assertTrue(self.B.meet_make({"node": self.root, "kind": "summary"}, nodes, self.me))
            self.assertEqual(self.B.meet_explained(self.root)["failed"], {})

    def test_nothing_is_made_while_live(self):
        r = self.B.meet_explain_request(self.root, "explain")
        self.assertEqual(r, {"queued": True, "after_meeting": False})
        self.meeting(start=True)
        self.assertTrue(self.B.meet_explain_request(self.root, "detail")["after_meeting"])
        q = self.B.meet_state()["queue"]
        self.assertEqual([(x["kind"], x["phase"]) for x in q], [("explain", "before"), ("detail", "after")])
        with self.assertRaises(ValueError):
            self.B.meet_explain_request(self.root, "anything")

    def test_the_material_is_what_the_reader_may_see(self):
        other = self.S.handle(self.me, {"op": "add", "title": "メールの枝", "parent": self.root, "links": {"session": self.mail}})["node"]["id"]
        seen = {}

        def events(sid, limit=50):
            seen.setdefault("sids", []).append(sid)
            return [{"type": "user_message", "seq": 3, "text": "条件Aで回した"}], None

        def claude(system, text, schema):
            seen["text"] = text
            return {"did": "回した", "why": "比べるため", "found": "差があった", "open": "条件B",
                    "sources": [{"session": self.sid, "seq": 3}, {"session": "ffffffffffff", "seq": 1}, {"node": self.root}, {"node": "nzzz"}]}
        nodes = self.S.handle(self.me, {"op": "list"})["nodes"]
        with mock.patch.object(self.B, "events_page", events), mock.patch.object(self.B, "_issue_claude", claude):
            self.assertTrue(self.B.meet_make({"node": self.root, "kind": "explain", "phase": "before"}, nodes, self.me))
        self.assertEqual(seen["sids"], [self.sid])                  # one's own devbox session; not the Email box's
        self.assertIn("条件Aで回した", seen["text"])
        self.assertIn("メールの枝", seen["text"])                    # the tree under it, titles only
        it = self.B.meet_explained(self.root)["items"]["explain"]
        self.assertEqual(it["sources"], [{"kind": "session", "ref": f"{self.sid}#3"}, {"kind": "node", "ref": self.root}])
        with open(self.S.HISTORY) as f:
            rows = [json.loads(x) for x in f]
        ex = [e["changes"] for e in rows if e["op"] == "meet" and e["changes"].get("action") == "explained"]
        self.assertEqual(ex, [{"action": "explained", "kind": "explain", "phase": "before"}])
        self.assertNotIn("回した", json.dumps(rows, ensure_ascii=False))      # one's own explanation: not in the history
        with open(self.S.MEET_LOG) as f:
            log = [json.loads(x) for x in f]
        self.assertEqual((log[0]["action"], log[0]["content"]["did"]), ("explained", "回した"))   # but in the root-only log
        del other

    def test_questions_answered_after_the_meeting(self):
        mid = self.meeting(start=True)
        q1 = self.S.handle(self.me, {"op": "meet", "action": "question", "meeting": mid, "node": self.root, "text": "なぜ?"})["question"]
        q2 = self.S.handle(self.me, {"op": "meet", "action": "question", "meeting": mid, "node": self.root, "text": "いつ?"})["question"]
        answers = iter([{"answerable": True, "answer": "比べるためです", "sources": [{"node": self.root}]},
                        {"answerable": False, "answer": "", "sources": []}])
        nodes = self.S.handle(self.me, {"op": "list"})["nodes"]
        with mock.patch.object(self.B, "events_page", lambda sid, limit=50: ([], None)), \
                mock.patch.object(self.B, "_issue_claude", lambda *a: next(answers)):
            self.assertEqual(self.B.meet_answer_questions(nodes, self.me, self.B.meet_state()), 0)    # live: not yet
            self.S.handle(self.me, {"op": "meet", "action": "end", "meeting": mid})
            self.assertEqual(self.B.meet_answer_questions(nodes, self.me, self.B.meet_state()), 2)
            self.assertEqual(self.B.meet_answer_questions(nodes, self.me, self.B.meet_state()), 0)    # once
        qs = {q["id"]: q for q in self.S.load_meetings()[mid]["questions"]}
        a1 = qs[q1["id"]]["answers"][0]
        self.assertEqual((a1["ai"], a1["text"], a1["sources"]), (True, "比べるためです", [{"kind": "meeting", "ref": f"{mid}#{self.root}"}]))
        self.assertTrue(qs[q2["id"]]["to_presenter"])               # the records do not say: to the presenter

    def test_link_check(self):
        with self.assertRaises(ValueError):
            self.B.meet_link_check("javascript:alert(1)")
        with mock.patch.object(self.B.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("10.0.0.5", 443))]):
            self.assertEqual(self.B.meet_link_check("https://inside.example/"), {"embed": False, "reason": "not public"})

        for headers, embed in (({}, True), ({"X-Frame-Options": "DENY"}, False),
                               ({"Content-Security-Policy": "default-src 'self'; frame-ancestors 'self'"}, False),
                               ({"Content-Security-Policy": "frame-ancestors *"}, True)):
            with mock.patch.object(self.B, "_public_head", lambda url, h=headers: (200, h)):
                self.assertEqual(self.B.meet_link_check("https://example.org/")["embed"], embed, headers)

    def test_the_makers_ai_answers_for_them(self):
        nodes = self.S.handle(self.me, {"op": "list"})["nodes"]
        mid = self.meeting(start=False)
        self.S.in_lab = lambda u: True
        q = self.S.handle("bob", {"op": "meet", "action": "question", "meeting": mid, "node": self.root, "text": "どう測った?",
                                  "to_maker": True})["question"]
        self.assertEqual(q["maker"], self.me)
        got, pushed = [], []
        answers = iter([{"answerable": True, "answer": "記録ではこう", "sources": [{"session": self.sid, "seq": 3}]}])

        def claude(system, text, schema):
            got.append((system, text))
            return next(answers)
        with mock.patch.object(self.B, "events_page", lambda sid, limit=50: ([{"type": "user_message", "seq": 3, "text": "測り方"}], None)), \
                mock.patch.object(self.B, "_issue_claude", claude), mock.patch.object(self.B, "send_push_payload", pushed.append):
            self.assertEqual(self.B.meet_answer_questions(nodes, self.me, self.B.meet_state()), 1)
            self.assertEqual(self.B.meet_answer_questions(nodes, self.me, self.B.meet_state()), 0)      # once
        self.assertIn("bob さん", got[0][0])
        self.assertIn("測り方", got[0][1])                    # the maker's own session on that node
        a = self.S.load_meetings()[mid]["questions"][0]["answers"][0]
        self.assertEqual((a["proxy"], a["by"], a["sources"]), (True, self.me, [{"kind": "session", "ref": f"{self.sid}#3"}]))
        self.assertEqual(pushed[0]["message"], "会議の質問に、あなたの AI が代わりに答えました(会議の画面で見て、取り消せます)")   # the maker is told, the kind only (B8)


if __name__ == "__main__":
    unittest.main()
