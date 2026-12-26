"""One branch per request: `talkto --node <ID>` (the deployment notes,
2026-11-28, the user's decision 案A via the aiza 担当). Why these tests:
(1) the talkto CLI sends --node only with --to, and only an ID's shape;
(2) the backend reads it off the talkto line;
(3) a relay with --node checks the branch first (someone else's tree, その他 are refused and nothing is sent; any
of one's own, whoever is its 担当, goes: 決まり 5), adds the 「依頼の枝」 line to what the receiver gets, records
the handoff as tracked on that branch, and joins the receiver to it; --hand-over changes its 担当 instead;
(4) the store: a helper that holds a branch stays a helper, and its ball goes to that branch, its 済み as a
report (決まり 6); tied without keep_team, it stays a helper inside the lead's tree and is a lead
outside it; a helper with no such branch still writes nothing;
(5) the store's note: one short line, the newest kept;
(6) the rules the sessions get name --node, note and the split parent check.

    python3 -m unittest discover -s tests -v
"""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_shared_search import B
from test_tree_store import load as load_store

ROOT = Path(__file__).resolve().parent.parent
SENDER, RECV, OTHER = "aaaaaaaaaa01", "aaaaaaaaaa02", "aaaaaaaaaa03"
NODE = "n0000000000a1"


class TalktoCliNodeTest(unittest.TestCase):
    def run_cli(self, *args):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "talkto_out.jsonl"
            env = dict(os.environ, AIZA_TALKTO=str(path))
            env.pop("AIZA_TALKTO_ID", None)
            r = subprocess.run([sys.executable, str(ROOT / "bin" / "talkto"), "--no-wait", *args],
                               capture_output=True, text=True, env=env, timeout=30, stdin=subprocess.DEVNULL)
            lines = [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []
            return r, lines

    def test_node_goes_with_to(self):
        r, lines = self.run_cli("--to", "相手", "--node", NODE, "頼みます")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((lines[-1]["to"], lines[-1]["node"], lines[-1]["text"]), ("相手", NODE, "頼みます"))

    def test_node_needs_to_and_a_good_id(self):
        r, lines = self.run_cli("--all", "--node", NODE, "x")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(lines, [])
        r, lines = self.run_cli("--to", "相手", "--node", "../x", "x")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(lines, [])


    def test_node_may_leave_out_its_text(self):
        # 木だけ読めば (2026-12-15): the branch's 説明 and notes go; the text is only a sign
        r, lines = self.run_cli("--to", "相手", "--node", NODE)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((lines[-1]["node"], lines[-1]["text"]), (NODE, ""))
        r, lines = self.run_cli("--to", "相手")
        self.assertEqual(r.returncode, 2)
        self.assertIn("--node", r.stderr)
        self.assertEqual(lines, [])


class BackendNodeHandoffTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = Path(self.tmp.name)
        names = ("LINKS_PATH", "STATE_DIR", "session_dir", "load_meta", "send_message_waking", "tree_call",
                 "append_event", "_load_handoffs", "_save_handoffs", "load_task", "handoff_to_node")
        self.saved = {n: getattr(B, n) for n in names}
        B.STATE_DIR = r
        B.LINKS_PATH = r / "links.json"
        B.session_dir = lambda sid, *a, **kw: r / sid
        self.metas = {SENDER: {"id": SENDER, "label": "担当"}, RECV: {"id": RECV, "label": "協力"},
                      OTHER: {"id": OTHER, "label": "ほか"}}
        B.load_meta = lambda sid: self.metas.get(sid)
        self.sent = []
        def send(sid, text, submit=True, from_user=None, on_sent=None, **kw):
            self.sent.append((sid, text))
            if on_sent:
                on_sent()
            return True
        B.send_message_waking = send
        self.me = B.getpass.getuser()
        self.nodes = [{"id": NODE, "title": "依頼", "owner": self.me, "links": {}},
                      {"id": "n0000000000a2", "title": "自分の", "owner": self.me, "links": {"session": SENDER}},
                      {"id": "n0000000000a3", "title": "ほかの", "owner": self.me, "links": {"session": OTHER}},
                      {"id": "n0000000000a4", "title": "人の", "owner": "someone-else", "links": {}},
                      {"id": "n0000000000a5", "title": "その他", "owner": self.me, "rest": True, "links": {}}]
        self.calls = []

        def tree(req):
            self.calls.append(req)
            if req["op"] == "list":
                return {"ok": True, "nodes": self.nodes, "teams": []}
            return {"ok": True, "node": {}}
        B.tree_call = tree
        B.append_event = lambda *a, **kw: None
        self.handoffs = []
        B._load_handoffs = lambda: [dict(h) for h in self.handoffs]
        B._save_handoffs = lambda items: self.handoffs.__setitem__(slice(None), items)
        B.load_task = lambda sid: None
        self.tied = []
        B.handoff_to_node = lambda h: self.tied.append(h)
        B.create_link(SENDER, RECV, forever=True)
        B.create_link(SENDER, OTHER, forever=True)
        self.sent.clear()

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        self.tmp.cleanup()

    def talk(self, text, to="協力", node=NODE, all_=False, **kw):
        t = B.TalktoText(text)
        for k, v in kw.items():
            setattr(t, k, v)
        t.to = to
        t.all = all_
        t.node = node
        return B._relay_to_partner(SENDER, t)

    # (2)
    def test_parser_reads_node(self):
        line = json.dumps({"ts": 1, "id": "abc", "text": "x", "to": "協力", "node": NODE}).encode()
        bad = json.dumps({"ts": 1, "id": "abd", "text": "x", "to": "協力", "node": "../etc"}).encode()
        (_, t), (_, u) = B._parse_talkto_lines([line, bad])
        self.assertEqual(t.node, NODE)
        self.assertIsNone(u.node)

    # (3)
    def test_refused_branches_send_nothing(self):
        for nid in ("n0000000000a4", "n0000000000a5", "n0000000000ff"):
            status, msg = self.talk("頼みます", node=nid)
            self.assertEqual(status, "bad_node", (nid, msg))
        self.assertEqual(self.sent, [])
        self.assertEqual(self.handoffs, [])
        status, _ = self.talk("頼みます", to=None, all_=True)
        self.assertEqual(status, "need_to")
        self.assertEqual(self.sent, [])

    def test_a_good_branch_takes_the_handoff(self):
        status, msg = self.talk("この直しを頼みます")
        self.assertEqual(status, "delivered", msg)
        (sid, body), = self.sent
        self.assertEqual(sid, RECV)
        self.assertIn(f"依頼の枝 {NODE}", body)
        self.assertIn(f"aiza-tree note {NODE}", body)
        self.assertIn("加わりました", body)
        self.assertNotIn(B.CONTACT_NOTE, body)
        (h,) = self.handoffs
        self.assertEqual((h["to"], h["node"], h["branch"], h["tracked"]), (RECV, NODE, NODE, True))
        self.assertEqual([x["id"] for x in self.tied], [h["id"]])

    def test_the_senders_own_and_anothers_branch_go_too(self):
        """決まり 5: whoever is its 担当."""
        for nid in ("n0000000000a2", "n0000000000a3"):
            status, msg = self.talk("頼みます", node=nid)
            self.assertEqual(status, "delivered", msg)
        self.assertEqual([h["branch"] for h in self.handoffs], ["n0000000000a2", "n0000000000a3"])

    def test_review_and_hand_over(self):
        self.talk("見てください", review=True)
        self.assertEqual(self.handoffs[-1]["role"], "review")
        status, msg = self.talk("任せます", node="n0000000000a3", hand_over=True)     # another live session's
        self.assertEqual(status, "bad_node", msg)
        status, msg = self.talk("任せます", node="n0000000000a2", hand_over=True)     # its own
        self.assertEqual(status, "delivered", msg)
        self.assertTrue(self.handoffs[-1]["hand_over"])
        self.assertIn("このチャットが担当です", self.sent[-1][1])

    def test_without_a_branch_it_is_word_passed_on(self):
        """決まり 4: the line is added, but not to an answer."""
        self.assertEqual(self.talk("配備しました", node=None)[0], "delivered")
        self.assertIn(B.CONTACT_NOTE, self.sent[-1][1])
        t = B.TalktoText("了解")
        t.to, t.all, t.node = "担当", False, None
        self.assertEqual(B._relay_to_partner(RECV, t)[0], "delivered")
        self.assertNotIn(B.CONTACT_NOTE, self.sent[-1][1])

    def test_the_branchs_desc_and_new_notes_go_with_it(self):
        # 作る物1: the 説明 in full, the notes since the last one to that session, the text as 補足
        self.nodes[0]["desc"] = {"text": "何を: 直す\nなぜ: 壊れた\n済み: 配備", "by": self.me}
        self.nodes[0]["notes"] = [{"ts": 100, "text": "作業場 ~/w", "by": self.me},
                                  {"ts": 200, "text": "手順:\n1. 試験", "by": self.me}]
        status, msg = self.talk("")
        self.assertEqual(status, "delivered", msg)
        body = self.sent[-1][1]
        self.assertIn("「依頼」の説明:\n何を: 直す\nなぜ: 壊れた\n済み: 配備", body)
        self.assertIn("作業場 ~/w", body)
        self.assertIn("手順:\n1. 試験", body)
        self.assertNotIn("補足", body)
        self.assertIn(f"aiza-tree note {NODE}", body)
        # next time: only the notes added since, the 説明 again, the text as 補足
        self.nodes[0]["notes"].append({"ts": 300, "text": "途中の結果 OK", "by": self.me})
        self.nodes[0]["links"] = {"session": RECV, "handoff": self.handoffs[0]["id"]}
        status, msg = self.talk("急ぎで")
        self.assertEqual(status, "delivered", msg)
        body = self.sent[-1][1]
        self.assertIn("前回より後", body)
        self.assertIn("途中の結果 OK", body)
        self.assertNotIn("作業場 ~/w", body)
        self.assertIn("何を: 直す", body)
        self.assertIn("補足:\n急ぎで", body)
        self.assertLess(body.index("途中の結果"), body.index("補足"))

    def test_nothing_to_send_is_refused(self):
        status, msg = self.talk("")
        self.assertEqual(status, "empty", msg)
        self.assertIn("aiza-tree desc", msg)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.handoffs, [])
        # without --node an empty text never goes
        status, msg = self.talk("", node=None)
        self.assertEqual(status, "empty", msg)
        self.assertEqual(self.sent, [])

    def test_the_parser_takes_an_empty_text_only_with_node(self):
        a = json.dumps({"ts": 1, "id": "abe", "text": "", "to": "協力", "node": NODE}).encode()
        b = json.dumps({"ts": 1, "id": "abf", "text": "", "to": "協力"}).encode()
        got = B._parse_talkto_lines([a, b])
        self.assertEqual([(i, t.node) for i, t in got], [("abe", NODE)])

    def test_more_of_the_same_request_goes_to_the_same_branch(self):
        self.talk("頼みます")
        self.nodes[0]["links"] = {"session": RECV, "handoff": self.handoffs[0]["id"]}
        status, _ = self.talk("追加でこれも")
        self.assertEqual(status, "delivered")
        self.assertEqual([h["branch"] for h in self.handoffs], [NODE, NODE])

    def to_node(self, **h):
        """What handoff_to_node asks the store for."""
        class Now:
            def __init__(self, target, daemon=None, **kw):
                self.start = target
        with mock.patch.object(B.threading, "Thread", Now):
            self.saved["handoff_to_node"](dict({"id": "h000000000001", "from": SENDER, "to": RECV, "node": NODE}, **h))
        return [c for c in self.calls if c["op"] != "list"]

    def test_the_receiver_joins(self):
        self.nodes[0]["state"] = "done"         # a closed one too: the store opens it (決まり 7), no 「(続き)」 one
        (c,) = self.to_node(role="review")
        self.assertEqual({k: c[k] for k in ("op", "id", "session", "by", "handoff", "role")},
                         {"op": "join", "id": NODE, "session": RECV, "by": SENDER, "handoff": "h000000000001", "role": "review"})

    def test_handed_over_whole(self):
        self.nodes[0]["state"] = "done"
        (up,) = self.to_node(hand_over=True)
        self.assertEqual((up["op"], up["id"], up["links"], up["state"]),
                         ("update", NODE, {"session": RECV, "handoff": "h000000000001"}, "open"))
        self.assertTrue(up["keep_team"] and up["relink"] and up["handed"])

    def test_a_closed_branch_is_named_to_the_sender(self):
        self.nodes[0].update(state="done")
        status, msg = self.talk("追加でこれも")
        self.assertEqual(status, "delivered", msg)
        self.assertIn("開き直します", msg)
        self.assertIn(f"依頼の枝 {NODE}", self.sent[0][1])
        self.assertFalse([c for c in self.calls if c["op"] == "add"])

    def test_an_undelivered_one_opens_nothing(self):
        self.nodes[0]["state"] = "done"
        self.metas[RECV]["stopped"] = True
        with mock.patch.object(B, "_wake_for_talkto", lambda *a, **kw: None):
            status, _ = self.talk("頼みます")
        self.assertEqual(status, "stopped")
        self.assertEqual([c for c in self.calls if c["op"] != "list"], [])
        self.assertEqual(self.tied, [])


class LinkKeepsHelperTest(unittest.TestCase):
    """The 担当's addition (2026-11-28): a helper that links a request's
    branch -- under its 担当's item, or one named for it with --node --
    stays a helper; linking anything else makes it a lead as before."""
    LEAD, HELP = "cccccccccc01", "cccccccccc02"

    def setUp(self):
        self.saved = {n: getattr(B, n) for n in ("tree_call", "_load_handoffs", "load_meta", "load_task")}
        me = B.getpass.getuser()
        self.nodes = [{"id": "n0000000000b1", "title": "担当の", "owner": me, "links": {"session": self.LEAD}},
                      {"id": "n0000000000b2", "title": "依頼", "owner": me, "parent": "n0000000000b1", "links": {}},
                      {"id": "n0000000000b3", "title": "別", "owner": me, "links": {}}]
        self.teams = [{"lead": {"owner": me, "session": self.LEAD}, "helpers": [{"owner": me, "session": self.HELP}]}]
        self.calls = []

        def tree(req):
            self.calls.append(req)
            if req["op"] == "list":
                return {"ok": True, "nodes": self.nodes, "teams": self.teams}
            return {"ok": True, "node": {"id": "n0000000000ff", "title": "x"}}
        B.tree_call = tree
        self.handoffs = []
        B._load_handoffs = lambda: list(self.handoffs)
        B.load_meta = lambda sid: {"id": sid, "label": sid}
        B.load_task = lambda sid: None

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)

    def link(self, nid, sid=None):
        self.calls.clear()
        B.tree_from_session(sid or self.HELP, {"cmd": "link", "id": nid})
        return [c for c in self.calls if c["op"] in ("update", "add")][-1]

    def test_under_the_leads_item_keeps_the_helper(self):
        self.assertTrue(self.link("n0000000000b2")["keep_team"])

    def test_a_branch_named_by_node_keeps_the_helper(self):
        self.handoffs.append({"id": "h000000000002", "to": self.HELP, "node": "n0000000000b3"})
        self.assertTrue(self.link("n0000000000b3")["keep_team"])

    def test_anything_else_makes_a_lead(self):
        self.assertFalse(self.link("n0000000000b3")["keep_team"])
        self.teams = []
        self.assertFalse(self.link("n0000000000b2")["keep_team"])

    def test_a_branch_beside_the_leads_under_the_same_root_keeps_the_helper(self):
        # 2026-12-05, the 担当's decision: the 担当's tree is its whole root
        me = B.getpass.getuser()
        self.nodes[0]["links"] = {}
        self.nodes += [{"id": "n0000000000b4", "title": "種類A", "owner": me, "parent": "n0000000000b1",
                        "links": {"session": self.LEAD}},
                       {"id": "n0000000000b5", "title": "種類B", "owner": me, "parent": "n0000000000b1", "links": {}}]
        self.assertTrue(self.link("n0000000000b5")["keep_team"])
        self.assertFalse(self.link("n0000000000b3")["keep_team"])      # another tree: a lead

    def test_a_closed_branch_is_opened_by_a_lead_only(self):
        """決まり 7: the same branch, not a 「(続き)」 one; a helper asks its 担当."""
        self.nodes[1]["state"] = "done"
        self.calls.clear()
        st, msg = B.tree_from_session(self.HELP, {"cmd": "link", "id": "n0000000000b2"})
        self.assertEqual(st, "failed", msg)
        self.assertEqual([c for c in self.calls if c["op"] != "list"], [])
        up = self.link("n0000000000b2", sid=self.LEAD)
        self.assertEqual((up["op"], up["id"], up["state"], up["links"]), ("update", "n0000000000b2", "open", {"session": self.LEAD}))


class StoreTeamBranchTest(unittest.TestCase):
    LEAD, HELP = "bbbbbbbbbb01", "bbbbbbbbbb02"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.S = load_store(self.tmp.name)
        self.S.in_lab = lambda u: u in {"alice"}
        self.S.notify_members = lambda *a: None
        self.lead = self.S.handle("alice", {"op": "add", "title": "担当の", "links": {"session": self.LEAD}})["node"]
        self.S.handle("alice", {"op": "help", "id": self.lead["id"], "session": self.HELP})
        self.branch = self.S.handle("alice", {"op": "add", "parent": self.lead["id"], "title": "依頼"})["node"]

    def tearDown(self):
        self.tmp.cleanup()

    def tie(self, keep):
        return self.S.handle("alice", {"op": "update", "id": self.branch["id"], "relink": True, "keep_team": keep,
                                       "links": {"session": self.HELP}, "ball": {"kind": "ai"}})

    def is_helper(self):
        return self.S.team_of_helper(self.S.load_teams(), "alice", self.HELP) is not None

    def test_a_closed_branch_is_opened_only_by_a_person(self):
        # 2026-12-05, the user。開くのは人の ↺ だけ
        self.S.handle("alice", {"op": "update", "id": self.branch["id"], "state": "done"})
        self.S._via.v = "auto"
        try:
            self.tie(False)
            self.assertEqual(self.S.load()[self.branch["id"]]["state"], "done")
            self.S._via.v = "session:bbbbbbbbbb03"
            self.tie(False)
            self.assertEqual(self.S.load()[self.branch["id"]]["state"], "done")
            self.S._via.v = "page"
            self.tie(False)
            self.assertEqual(self.S.load()[self.branch["id"]]["state"], "open")
        finally:
            self.S._via.v = None

    def test_a_continuation_names_the_closed_one(self):
        with self.assertRaises(ValueError):           # an open one has no continuation
            self.S.handle("alice", {"op": "add", "parent": self.lead["id"], "title": "x", "continues": self.branch["id"]})
        self.S.handle("alice", {"op": "update", "id": self.branch["id"], "state": "done"})
        c = self.S.handle("alice", {"op": "add", "parent": self.lead["id"], "title": "依頼(続き)",
                                    "continues": self.branch["id"]})["node"]
        self.assertEqual(c["continues"], self.branch["id"])
        rows = [json.loads(x) for x in open(self.S.HISTORY)]
        self.assertEqual([r["changes"].get("continues") for r in rows if r["op"] == "add" and r["id"] == c["id"]],
                         [self.branch["id"]])

    # (4)
    def test_a_helper_writes_nothing_without_its_branch(self):
        r = self.S.handle("alice", {"op": "ball", "session": self.HELP, "ball": {"kind": "done"}})
        self.assertEqual(r["changed"], [])

    def test_tied_with_keep_team_stays_a_helper_and_its_done_is_a_report(self):
        self.tie(True)
        self.assertTrue(self.is_helper())
        self.S.handle("alice", {"op": "ball", "session": self.HELP, "ball": {"kind": "done", "text": "済み"}})
        b = self.S.load()[self.branch["id"]]
        self.assertFalse(self.S.node_done(b))                       # 決まり 6: its 担当 closes it
        self.assertEqual((b["ball"]["kind"], b["ball"]["wait"], b["ball"]["text"]), ("ai", "lead", "済み"))
        self.assertTrue(b["reported"])

    def test_a_helpers_own_node_added_with_keep_team(self):
        n = self.S.handle("alice", {"op": "add", "parent": self.branch["id"], "title": "協力の",
                                    "links": {"session": self.HELP}, "keep_team": True})["node"]
        self.assertTrue(self.is_helper())
        self.assertTrue(self.S.load()[n["id"]]["team_branch"])

    def test_tied_without_inside_the_tree_stays_a_helper(self):
        # an earlier change: a branch anywhere under the lead's item keeps the helper
        self.tie(False)
        self.assertTrue(self.is_helper())

    def test_tied_without_outside_the_tree_is_a_lead(self):
        out = self.S.handle("alice", {"op": "add", "title": "木の外"})["node"]
        self.S.handle("alice", {"op": "update", "id": out["id"], "relink": True,
                                "links": {"session": self.HELP}, "ball": {"kind": "ai"}})
        self.assertFalse(self.is_helper())

    # (5)
    def test_note(self):
        nid = self.branch["id"]
        for i in range(self.S.NOTE_MAX + 5):
            self.S.handle("alice", {"op": "note", "id": nid, "text": f"配備 {i}"})
        notes = self.S.load()[nid]["notes"]
        self.assertEqual(len(notes), self.S.NOTE_MAX)
        self.assertEqual(notes[-1]["text"], f"配備 {self.S.NOTE_MAX + 4}")
        # lines allowed since 2026-12-15 (木だけ読めば: 手順をノートに)
        self.S.handle("alice", {"op": "note", "id": nid, "text": "a\nb"})
        for bad in ("", "x" * (self.S.NOTE_LEN + 1), "a\x00b", None):
            with self.assertRaises(ValueError):
                self.S.handle("alice", {"op": "note", "id": nid, "text": bad})
        with self.assertRaises((LookupError, PermissionError)):
            self.S.handle("bob", {"op": "note", "id": nid, "text": "x"})


class RulesTest(unittest.TestCase):
    # (6)
    def test_rules_name_node_note_and_the_split_parent(self):
        sys.path.insert(0, str(ROOT / "lib"))
        import aiza_status
        rule = aiza_status.TREE_RULE
        for want in ("--node", "依頼の枝", "aiza-tree note", "--under"):
            self.assertIn(want, rule)
        loader = importlib.machinery.SourceFileLoader("aiza_tree_cli", str(ROOT / "bin" / "aiza-tree"))
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("aiza_tree_cli", loader))
        loader.exec_module(mod)
        self.assertIn("--node", mod.HELP)
        self.assertIn("aiza-tree note", mod.HELP)


if __name__ == "__main__":
    unittest.main()
