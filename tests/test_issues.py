"""論点 (the deployment notes, 2026-11-30): the issue node and its events in the
tree store, several opinions asked (balls besides the ball), the session's
`aiza-tree issue`, and what the research extraction takes (no text).

    python3 -m unittest discover -s tests -v
"""
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def load(name, path, env=None):
    for k, v in (env or {}).items():
        os.environ[k] = v
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(mod)
    if Path(path).name == "aiza-tree-store" and env and "AIZA_TREE_DIR" in env:
        mod.notice_initialize()  # this explicitly supplied fictional store only
    return mod


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        self.S = load("aiza_tree_store_i", ROOT / "bin" / "aiza-tree-store",
                      {"AIZA_TREE_DIR": d, "AIZA_TREE_NOTIFY_HELPER": "", "AIZA_DISCORD_TREE_LINKS": os.path.join(d, "dl.json")})
        self.S.in_lab = lambda u: u in ("alice", "bob", "carol")
        self.told = []
        self.S.notify_members = lambda user, nid, added: self.told.append(("tree", user, nid, list(added)))
        self.S.notify_issue = lambda user, nid, to, what: self.told.append((what, user, nid, list(to)))

    def do(self, user, via=None, **req):
        self.S._via.v = via
        try:
            return self.S.handle(user, dict({"op": "issue"}, **req))
        finally:
            self.S._via.v = None

    def hist(self, nid):
        return [e for e in self.S.handle("alice", {"op": "history", "id": nid})["history"]]

    def new(self, **kw):
        root = self.S.handle("alice", {"op": "add", "title": "研究室の仕事"})["node"]
        return self.do("alice", action="new", parent=root["id"], title="会議の曜日", **kw)["node"], root

    def test_the_answer_says_whom_to_tell(self):
        S = load("aiza_tree_store_n", ROOT / "bin" / "aiza-tree-store", {"AIZA_TREE_DIR": tempfile.mkdtemp(dir=self.tmp.name)})
        S.in_lab = lambda u: u in ("alice", "bob", "carol")
        ask = lambda **r: S.handle("alice", r)
        root = ask(op="add", title="r")["node"]["id"]
        self.assertEqual(ask(op="update", id=root, members=["bob"])["notify"], [{"what": f"tree:{root}", "to": "bob"}])
        self.assertNotIn("notify", ask(op="update", id=root, members=["bob"]))
        self.assertNotIn("notify", ask(op="update", id=root, title="r2"))
        gh = ask(op="add", title="g", links={"issue": "a/b#1"})["node"]["id"]
        self.assertNotIn("notify", ask(op="update", id=gh, members=["bob"]))        # one per GitHub issue: none
        r = ask(op="issue", action="new", parent=root, title="q", decider="bob")
        n = r["node"]["id"]
        self.assertEqual(r["notify"], [{"what": f"issue-decider:{n}", "to": "bob"}])
        self.assertEqual(ask(op="issue", action="ask", id=n, who=["bob", "carol"])["notify"],
                         [{"what": f"issue-ask:{n}", "to": w} for w in ("bob", "carol")])
        r = ask(op="issue", action="supersede", id=n, reason_kind="other")
        self.assertEqual(r["notify"], [{"what": f"issue-decider:{r['node']['id']}", "to": "bob"}])
        self.assertNotIn("notify", ask(op="issue", action="new", parent=root, title="mine"))
        S._via.v = "session:0123456789ab"
        try:
            r = ask(op="issue", action="decide", id=r["node"]["id"], text="火曜", sources=[{"kind": "session", "ref": "x"}])
        finally:
            S._via.v = None
        self.assertEqual([x["what"].split(":")[0] for x in r["notify"]], ["issue-decided"])

    def test_new_issue_and_who_sees_it(self):
        n, root = self.new(decider="alice", advisors=["bob"])
        self.assertEqual((n["kind"], n["issue"]["stage"], n["issue"]["decider"], n["state"]), ("issue", "raise", "alice", "open"))
        self.assertEqual(n["issue"]["origin"], {"by": "human"})
        # the advisor is a member of the tree (its root), and was told so
        self.assertIn("bob", self.S.load()[root["id"]]["members"])
        self.assertEqual(self.told, [])       # made: no one told yet (asking tells; a decider other than the maker is told)
        self.do("alice", action="new", parent=root["id"], title="別", decider="bob")
        self.assertEqual(self.told[-1][0], "decider")
        self.assertIn(n["id"], {x["id"] for x in self.S.handle("bob", {"op": "list"})["nodes"]})
        self.assertNotIn(n["id"], {x["id"] for x in self.S.handle("carol", {"op": "list"})["nodes"]})
        with self.assertRaises(LookupError):
            self.do("carol", action="opinion", id=n["id"], text="x")
        self.assertEqual(self.hist(n["id"])[-1]["op"], "raise")

    def test_several_asks_and_their_answers(self):
        n, root = self.new()
        r = self.do("alice", action="ask", id=n["id"], who=["bob", "carol"])
        self.assertEqual(sorted(r["tell"]), ["bob", "carol"])
        self.assertEqual(self.told[-1], ("ask", "alice", n["id"], ["bob", "carol"]))
        n = r["node"]
        self.assertEqual([(a["who"], a["state"]) for a in n["asks"]], [("bob", "waiting"), ("carol", "waiting")])
        self.assertEqual(n["issue"]["stage"], "gather")
        self.assertEqual(n["issue"]["advisors"], ["bob", "carol"])
        # the one ball stays as it was; the asks are beside it
        self.assertEqual(n["ball"], self.S.load()[n["id"]]["ball"])
        n = self.do("bob", action="opinion", id=n["id"], text="火曜がよい")["node"]
        self.assertEqual({a["who"]: a["state"] for a in n["asks"]}, {"bob": "answered", "carol": "waiting"})
        n = self.do("carol", action="decline", id=n["id"])["node"]
        self.assertEqual({a["who"]: a["state"] for a in n["asks"]}, {"bob": "answered", "carol": "declined"})
        # one opinion a person: the newer replaces theirs
        n = self.do("bob", action="opinion", id=n["id"], text="やはり水曜")["node"]
        self.assertEqual([o["text"] for o in n["issue"]["opinions"]], ["やはり水曜"])
        ops = [e["op"] for e in self.hist(n["id"])]
        self.assertEqual(ops.count("ask"), 1)
        self.assertEqual(ops.count("opinion"), 2)
        ask = [e for e in self.hist(n["id"]) if e["op"] == "ask"][0]
        self.assertEqual(ask["changes"]["who"], ["bob", "carol"])
        self.assertEqual(ask["changes"]["told"], 2)

    def test_what_an_ai_writes_needs_its_sources(self):
        n, _ = self.new()
        via = "session:0123456789ab"
        for action, extra in (("opinion", {"text": "x"}), ("option", {"title": "案"}), ("decide", {"text": "火曜にする"})):
            with self.assertRaises(ValueError):
                self.do("alice", via=via, action=action, id=n["id"], **extra)
        src = [{"kind": "session", "ref": "0123456789ab#12"}]
        o = self.do("alice", via=via, action="option", id=n["id"], title="火曜", pros="空いている", sources=src)["node"]
        self.assertEqual(o["issue"]["stage"], "options")
        with self.assertRaises(ValueError):
            self.do("alice", action="decide", id=n["id"], text="x", sources=[{"kind": "file", "ref": "/etc/x"}])  # not a place it was said

    def test_ai_decision_checked_by_the_decider(self):
        n, _ = self.new(decider="bob")
        src = [{"kind": "discord", "ref": "https://discord.com/channels/1/2/3"}]
        r = self.do("alice", via="session:0123456789ab", action="decide", id=n["id"], text="火曜にする", where="discord", sources=src)
        d = r["node"]["issue"]["decision"]
        self.assertEqual((d["check"], d["where"], r["node"]["issue"]["stage"], r["node"]["state"]), ("ai", "discord", "decided", "open"))
        self.assertEqual(r["tell"], ["bob"])            # the decider is told
        self.assertEqual(r["ask_why"], "bob")           # no reason: ask the decider why
        with self.assertRaises(ValueError):             # decided once: revise or supersede
            self.do("alice", action="decide", id=n["id"], text="水曜")
        self.do("alice", action="ask", id=n["id"], who=["carol"])      # carol: a member now, not the decider
        with self.assertRaises(PermissionError):        # only the decider (or the tree's owner) checks it
            self.do("carol", action="correct", id=n["id"], text="x")
        d = self.do("bob", action="correct", id=n["id"], reason="皆が空いている")["node"]["issue"]["decision"]
        self.assertEqual((d["check"], d["reason"], d["text"]), ("corrected", "皆が空いている", "火曜にする"))
        n2, _ = self.new(decider="bob")
        self.do("alice", via="session:0123456789ab", action="decide", id=n2["id"], text="仮", reason="r", sources=src)
        x = self.do("bob", action="withdraw", id=n2["id"])["node"]["issue"]
        self.assertEqual((x["decision"]["check"], x["stage"]), ("withdrawn", "options"))
        x = self.do("bob", action="decide", id=n2["id"], text="本決まり", reason="r")["node"]["issue"]
        self.assertEqual(x["decision"]["check"], "human")
        ops = [e["op"] for e in self.hist(n2["id"])]
        self.assertEqual([o for o in ops if o in ("decide", "withdraw")], ["decide", "withdraw", "decide"])

    def test_revise_and_supersede_keep_the_old(self):
        n, _ = self.new()
        self.do("alice", action="decide", id=n["id"], text="火曜", reason="r")
        with self.assertRaises(ValueError):
            self.do("alice", action="revise", id=n["id"], reason_kind="whim")
        self.assertEqual(self.do("alice", action="revise", id=n["id"], reason_kind="premise")["node"]["issue"]["stage"], "review")
        r = self.do("alice", action="supersede", id=n["id"], reason_kind="premise", title="会議の曜日(後期)")
        new, old = r["node"], self.S.load()[n["id"]]
        self.assertEqual((old["issue"]["superseded_by"], self.S.load()[new["id"]]["issue"]["supersedes"]), (new["id"], n["id"]))
        self.assertEqual(old["issue"]["decision"]["text"], "火曜")      # kept, marked
        self.assertEqual(self.hist(n["id"])[-1]["op"], "supersede")
        with self.assertRaises(ValueError):
            self.do("alice", action="supersede", id=n["id"], reason_kind="other")

    def test_a_candidate_issue(self):
        root = self.S.handle("alice", {"op": "add", "title": "仕事"})["node"]
        n = self.do("alice", action="new", parent=root["id"], title="t", origin={"by": "candidate", "candidate_ts": 123.0})["node"]
        self.assertEqual(n["issue"]["origin"], {"by": "candidate", "candidate_ts": 123.0})


class CommandTest(unittest.TestCase):
    def test_issue_args(self):
        T = load("aiza_tree_cli_i", ROOT / "bin" / "aiza-tree")
        r = T.issue_req(["new", "会議の曜日", "--ask", "bob,carol", "--due", "2026-12-05"])
        self.assertEqual((r["action"], r["title"], r["ask"], r["due"]), ("new", "会議の曜日", "bob,carol", "2026-12-05"))
        r = T.issue_req(["decide", "n0123456789ab", "火曜にする", "--where", "discord", "--source", "here", "--source", "discord:https://x"])
        self.assertEqual((r["id"], r["text"], r["where"], r["sources"]), ("n0123456789ab", "火曜にする", "discord", ["here", "discord:https://x"]))
        r = T.issue_req(["ask", "n0123456789ab", "bob", "carol"])
        self.assertEqual(r["who"], ["bob", "carol"])
        with mock.patch("sys.stderr"):
            self.assertIsNone(T.issue_req(["decide", "bad", "x"]))
            self.assertIsNone(T.issue_req(["new", "t", "--nope", "1"]))


class BackendTest(unittest.TestCase):
    """The session's `aiza-tree issue` through the backend, to a real store."""
    def setUp(self):
        from test_shared_search import B
        self.B = B
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        self.S = load("aiza_tree_store_ib", ROOT / "bin" / "aiza-tree-store",
                      {"AIZA_TREE_DIR": d, "AIZA_TREE_NOTIFY_HELPER": "", "AIZA_DISCORD_TREE_LINKS": os.path.join(d, "dl.json")})
        self.S.in_lab = lambda u: True
        self.S.notify_members = lambda *a: None
        me = B.getpass.getuser()
        self.me = me

        def call(req):
            self.S._via.v = getattr(B._TREE_VIA, "v", None) or "auto"   # what the real tree_call sends
            try:
                return dict(self.S.handle(me, req), ok=True)
            finally:
                self.S._via.v = None
        for k, v in {"tree_call": call, "ISSUE_DRAFTS": Path(d) / "drafts.json", "send_push_payload": lambda p: None}.items():
            x = mock.patch.object(B, k, v)
            x.start()
            self.addCleanup(x.stop)
        self.sid = "0123456789ab"
        self.home = self.S.handle(me, {"op": "add", "title": "このセッションの仕事", "links": {"session": self.sid}})["node"]

    def run_cmd(self, req):
        with mock.patch.object(self.B, "load_meta", lambda sid: {"label": "s"}):
            return self.B.tree_from_session(self.sid, dict({"cmd": "issue"}, **req))

    def test_new_ask_draft_option_decide_show(self):
        st, msg = self.run_cmd({"action": "new", "title": "会議の曜日", "ask": "bob", "sources": []})
        self.assertEqual(st, "ok", msg)
        nid = msg.split("(")[1].split(")")[0]
        n = self.S.load()[nid]
        self.assertEqual((n["parent"], n["issue"]["decider"], [a["who"] for a in n["asks"]]), (self.home["id"], self.me, ["bob"]))
        self.assertEqual(self.S.handle(self.me, {"op": "history", "id": nid})["history"][0]["via"], f"session:{self.sid}")
        # an opinion from the session's AI is a draft for its person, not in the tree
        st, msg = self.run_cmd({"action": "opinion", "id": nid, "text": "火曜がよいと思う", "sources": ["here"]})
        self.assertEqual(st, "ok", msg)
        self.assertEqual(self.S.load()[nid]["issue"]["opinions"], [])
        self.assertEqual(self.B.issue_drafts()[nid][0]["sources"], [{"kind": "session", "ref": self.sid}])
        st, msg = self.run_cmd({"action": "option", "id": nid, "text": "火曜", "sources": []})
        self.assertEqual(st, "failed")                                     # no source
        st, _ = self.run_cmd({"action": "option", "id": nid, "text": "火曜", "pros": "空き", "sources": ["here"]})
        self.assertEqual(st, "ok")
        st, msg = self.run_cmd({"action": "decide", "id": nid, "text": "火曜にする", "sources": ["here"]})
        self.assertEqual(st, "ok", msg)
        self.assertIn("なぜ", msg)                                          # no reason: ask the decider
        st, msg = self.run_cmd({"action": "show", "id": nid, "sources": []})
        self.assertIn("段階: 決定", msg)
        self.assertIn("意見待ち 1/1", msg)
        self.assertIn("AI が記録", msg)
        # a draft published: it leaves the drafts
        d = self.B.issue_drafts()[nid][0]
        self.assertEqual(self.B.issue_draft_take(nid, d["id"])["text"], "火曜がよいと思う")
        self.assertEqual(self.B.issue_drafts(), {})


def J(index, title, why, confidence, a=True, b=True, c=True, is_issue=True, reason="理由"):
    """One judgment of a material, as the AI answers (2026-12-06: (a)(b)(c), a reason, how sure)."""
    return {"index": index, "a": a, "b": b, "c": c, "is_issue": is_issue, "confidence": confidence, "reason": reason, "title": title, "why": why}


class AssistTest(unittest.TestCase):
    """段1 (c): one's own AI's draft when asked, and a few candidates a day."""
    def setUp(self):
        from test_shared_search import B
        self.B = B
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = Path(self.tmp.name)
        self.me = "me"
        self.calls = []
        self.answer = None
        self.pushed = []
        self.made = []
        self.task_ts = B.time.time() - 30
        metas = {"aaaaaaaaaa01": {"id": "aaaaaaaaaa01", "preset": "claude-tui", "label": "調べもの", "sort_ts": 2},
                 "aaaaaaaaaa02": {"id": "aaaaaaaaaa02", "preset": "mail-tui", "label": "メール", "sort_ts": 3},
                 "aaaaaaaaaa03": {"id": "aaaaaaaaaa03", "preset": "claude-tui", "label": "別の木", "sort_ts": 4}}
        events = {"aaaaaaaaaa01": [{"seq": 5, "type": "user_message", "text": "火曜は先生が出張"}, {"seq": 6, "type": "agent_output", "text": "了解"}]}

        def claude(system, text, schema):
            self.calls.append((system, text))
            return self.answer
        stubs = {"ISSUE_DRAFTS": d / "drafts.json", "ISSUE_ASSIST": d / "assist.json", "ISSUE_CANDIDATES": d / "cands.json",
                 "_issue_claude": claude, "load_meta": lambda sid: metas.get(sid),
                 "events_page": lambda sid, before=None, limit=50: (events.get(sid, []), False),
                 "send_push_payload": lambda p: self.pushed.append(p),
                 "list_sessions": lambda *a, **k: [dict(metas["aaaaaaaaaa01"], task={"state": "you", "ts": self.task_ts, "text": "方針を決めて"})],
                 "tree_call": lambda req: self.made.append(req) or {"ok": True, "node": {"id": "n0000000000f1"}, "nodes": self.nodes},
                 "tree_node_of_session": lambda sid, nodes=None: {"id": "n00000000000a"} if sid == "aaaaaaaaaa01" else None}
        for k, v in stubs.items():
            x = mock.patch.object(B, k, v)
            x.start()
            self.addCleanup(x.stop)
        now = B.time.time()
        self.nodes = [
            {"id": "n00000000000a", "parent": None, "title": "研究", "owner": "me", "links": {"session": "aaaaaaaaaa01"}, "session_owner": "me",
             "held": [{"session": "aaaaaaaaaa02", "owner": "me"}, {"session": "cccccccccc01", "owner": "v"}]},
            {"id": "n0000000000i1", "parent": "n00000000000a", "title": "会議の曜日", "owner": "v", "kind": "issue",
             "issue": {"stage": "gather", "text": "いつにするか"}, "asks": [{"who": "me", "state": "waiting", "since": now - 60}]},
            {"id": "n00000000000z", "parent": None, "title": "別", "owner": "me", "links": {"session": "aaaaaaaaaa03"}, "session_owner": "me"}]

    def test_a_draft_from_ones_own_sessions_in_that_tree_once(self):
        self.answer = {"useful": True, "text": "火曜は先生が出張なので避けたい", "sources": [{"session": "aaaaaaaaaa01", "seq": 5}, {"session": "cccccccccc01", "seq": 1}]}
        st = {}
        self.assertEqual(self.B.issue_drafts_tick(self.nodes, "me", st), 1)
        text = self.calls[0][1]
        self.assertIn("火曜は先生が出張", text)            # own session in that tree
        self.assertNotIn("メール", text)                  # not the Email box's
        self.assertNotIn("別の木", text)                  # not another tree's
        d = self.B.issue_drafts()["n0000000000i1"][0]
        self.assertEqual(d["sources"], [{"kind": "session", "ref": "aaaaaaaaaa01#5"}])   # only one's own sessions as sources
        self.assertIn("下書き", self.pushed[0]["message"])
        self.assertEqual(self.B.issue_drafts_tick(self.nodes, "me", st), 0)   # once per ask
        self.assertEqual(len(self.calls), 1)

    def test_no_draft_without_anything_to_say(self):
        self.answer = {"useful": False, "text": "", "sources": []}
        self.assertEqual(self.B.issue_drafts_tick(self.nodes, "me", {}), 0)
        self.assertEqual(self.B.issue_drafts(), {})

    def waiting(self, sid, text):
        return {"id": sid, "label": sid, "preset": "claude-tui", "task": {"state": "you", "ts": self.task_ts, "text": text}}

    def test_candidates_a_few_a_day_then_chosen(self):
        rows = self.B.list_sessions() + [self.waiting("aaaaaaaaaa03", "研究会の会場")]
        with mock.patch.object(self.B, "list_sessions", lambda *a, **k: rows):
            self.answer = {"judgments": [J(0, "研究の方針をどうするか", "方針が決まらないと進まない", 0.9),
                                         J(1, "研究会の会場をどうするか", "予約が要る", 0.8),
                                         J(9, "x", "y", 1.0)]}
            st = {}
            self.assertEqual(self.B.issue_candidates_tick("me", st), 2)
            self.assertIn("方針を決めて", self.calls[0][1])
            self.assertIn("研究会の会場", self.calls[0][1])
            self.assertEqual(self.B.issue_candidates_tick("me", st), 0)          # not again within hours
            st["candidates_at"] = 0
            self.assertEqual(self.B.issue_candidates_tick("me", st), 0)          # the same material: seen
        items = self.B.issue_candidates()["items"]
        self.assertEqual([c["source"]["kind"] for c in items], ["session", "session"])
        node = self.B.issue_candidate_answer(items[0]["id"], "adopt")
        self.assertEqual(node["id"], "n0000000000f1")
        new = [r for r in self.made if r.get("action") == "new"][0]
        self.assertEqual((new["parent"], new["origin"]["by"], new["origin"]["candidate_ts"]), ("n00000000000a", "candidate", items[0]["ts"]))
        self.B.issue_candidate_answer(items[1]["id"], "dismiss")
        self.assertEqual([c["state"] for c in self.B.issue_candidates()["items"]], ["adopted", "dismissed"])
        with self.assertRaises(LookupError):
            self.B.issue_candidate_answer(items[1]["id"], "adopt")

    def test_only_real_issues_and_sure_ones(self):
        """Stricter (2026-12-06, the user): (a)(b)(c) all met and sure (0.7) are offered; asks to send, to log in, and
        an 'I checked' are not; the surest first, up to the day's limit."""
        mat = ["簡易版のモータドライバ", "この文で送ってよいか", "ログインしてほしい", "確認しました", "迷うもの"]
        rows = self.B.list_sessions() + [self.waiting("aaaaaaaaaa1%d" % i, t) for i, t in enumerate(mat)]
        with mock.patch.object(self.B, "list_sessions", lambda *a, **k: rows):
            self.answer = {"judgments": [
                J(1, "モータドライバの設計をどうするか", "共同で使う基板の方針", 0.85),
                J(2, "この文で送ってよいか", "", 0.9, b=False, is_issue=False),        # one's own OK: not (b)
                J(3, "ログインしてほしい", "", 0.8, a=False, is_issue=False),           # a request: not (a)
                J(4, "確認しました", "", 0.95, c=False, is_issue=False),                # done: not (c)
                J(5, "迷うものをどうするか", "わからない", 0.6),                        # not sure enough
                J(2, "送るか", "w", 0.9, b=False),                                      # says is_issue but (b) not met
                J(1, "重複", "w", 0.75)]}                                               # the same material again
            self.assertEqual(self.B.issue_candidates_tick("me", {}), 1)
        items = self.B.issue_candidates()["items"]
        self.assertEqual([c["title"] for c in items], ["モータドライバの設計をどうするか"])
        self.assertEqual(items[0]["judge"], {"confidence": 0.85, "reason": "理由"})
        system, text = self.calls[0]
        for words in ("(a)", "(b)", "(c)", "上限で目標ではありません", "0件でよい", "ログイン"):
            self.assertIn(words, system)

    def test_none_is_fine(self):
        self.answer = {"judgments": [J(0, "方針の確認", "", 0.9, is_issue=False)]}
        self.assertEqual(self.B.issue_candidates_tick("me", {}), 0)
        self.assertEqual(self.B.issue_candidates()["items"], [])
        self.answer = None                    # no answer at all: nothing, no error
        self.assertEqual(self.B.issue_candidates_tick("me", {}), 0)
        self.answer = {"judgments": [dict(J(0, "t", "w", "とても"))]}   # not a number: not offered
        self.assertEqual(self.B.issue_candidates_tick("me", {}), 0)

    def test_material_is_decide_only_with_more_and_the_users_examples(self):
        """要判断 only (not 要確認・要手伝い); with its branch, its open card's question and options and its last
        words; the titles the user made issues of / dismissed go along as examples."""
        sessions = [dict(id="aaaaaaaaaa01", label="調べもの", task={"state": "you", "need": "decide", "ts": self.task_ts, "text": "方針を決めて"}),
                    dict(id="aaaaaaaaaa04", label="見て", task={"state": "you", "need": "check", "ts": self.task_ts, "text": "見てください"}),
                    dict(id="aaaaaaaaaa05", label="手", task={"state": "you", "need": "hand", "ts": self.task_ts, "text": "ログインして"})]
        card = {"q1": {"card": {"kind": "question", "questions": [{"question": "どちらの基板にするか", "options": [{"label": "簡易版"}, {"label": "フル版"}]}]}}}
        now = self.B.time.time()
        self.B._issue_write(self.B.ISSUE_CANDIDATES, {"items": [
            {"id": "1", "ts": now - 3 * 86400, "title": "共同実験の分担をどうするか", "state": "adopted", "place": "devbox", "source": {"kind": "session", "ref": "aaaaaaaaaa01"}},
            {"id": "2", "ts": now - 3 * 86400, "title": "メールの返事をどうするか", "state": "dismissed", "place": "devbox", "source": {"kind": "session", "ref": "aaaaaaaaaa01"}}]})
        nodes = [{"id": "n00000000000a", "title": "モータの研究"}]
        with mock.patch.object(self.B, "list_sessions", lambda *a, **k: sessions), \
             mock.patch.object(self.B, "_ask_store_load", lambda sid, strict=False: card if sid == "aaaaaaaaaa01" else {}), \
             mock.patch.object(self.B, "tree_node_of_session", lambda sid, nodes=None: nodes[0] if sid == "aaaaaaaaaa01" and nodes else None):
            self.answer = {"judgments": []}
            self.assertEqual(self.B.issue_candidates_tick("me", {}, nodes), 0)
        text = self.calls[0][1]
        self.assertIn("方針を決めて", text)
        self.assertNotIn("見てください", text)            # 要確認: not material
        self.assertNotIn("ログインして", text)            # 要手伝い: not material
        self.assertIn("枝: モータの研究", text)
        self.assertIn("どちらの基板にするか", text)
        self.assertIn("簡易版 / フル版", text)
        self.assertIn("火曜は先生が出張", text)          # its last words
        self.assertIn("本人が論点にした例\n- 共同実験の分担をどうするか", text)
        self.assertIn("本人がいらないとした例\n- メールの返事をどうするか", text)

    def test_the_old_open_ones_judged_again(self):
        """The open ones offered before the stricter line (2026-12-06, the user): the
        user's own AI judges them again; those that fail are retired (not dismissed: no example, not shown),
        those that pass keep a judge; the answered and the already judged are left; once."""
        now = self.B.time.time()
        self.B._issue_write(self.B.ISSUE_CANDIDATES, {"items": [
            {"id": "o1", "ts": now, "title": "基板の方針をどうするか", "why": "共同", "state": "open", "place": "devbox", "source": {"kind": "session", "ref": "aaaaaaaaaa01"}},
            {"id": "o2", "ts": now, "title": "この文で送るか", "state": "open", "place": "devbox", "source": {"kind": "session", "ref": "aaaaaaaaaa01"}},
            {"id": "o3", "ts": now, "title": "答えの無いもの", "state": "open", "place": "devbox", "source": {"kind": "session", "ref": "aaaaaaaaaa03"}},
            {"id": "d1", "ts": now - 86400, "title": "メールの返事をどうするか", "state": "dismissed", "place": "devbox", "source": {"kind": "session", "ref": "aaaaaaaaaa01"}},
            {"id": "n1", "ts": now, "title": "新しい基準のもの", "state": "open", "judge": {"confidence": 0.8, "reason": "r"}, "source": {"kind": "session", "ref": "x"}}]})
        self.answer = {"judgments": [J(0, "", "", 0.8), J(1, "", "", 0.9, b=False, is_issue=False)]}
        self.assertEqual(self.B.issue_candidates_rejudge("me", self.nodes), (1, 1))
        system, text = self.calls[0]
        self.assertIn("判定し直し", system)
        self.assertIn("0. 基板の方針をどうするか(共同)", text)
        self.assertIn("火曜は先生が出張", text)                 # the session's last words
        self.assertIn("本人がいらないとした例\n- メールの返事をどうするか", text)
        self.assertNotIn("新しい基準のもの", text)
        st = {c["id"]: c for c in self.B.issue_candidates()["items"]}
        self.assertEqual({k: c["state"] for k, c in st.items()}, {"o1": "open", "o2": "retired", "o3": "open", "d1": "dismissed", "n1": "open"})
        self.assertEqual(st["o1"]["judge"]["confidence"], 0.8)
        self.assertNotIn("judge", st["o3"])                     # no answer for it: tried again
        self.answer = {"judgments": [J(0, "", "", 0.5)]}
        self.assertEqual(self.B.issue_candidates_rejudge("me", self.nodes), (0, 1))
        self.assertIn("0. 答えの無いもの", self.calls[1][1])
        self.assertIsNone(self.B.issue_candidates_rejudge("me", self.nodes))   # once
        self.assertEqual(len(self.calls), 2)
        d = self.B.issue_candidates()
        self.assertNotIn("答えの無いもの", self.B._issue_examples(d))           # retired: not the user's いらない
        self.assertNotIn("この文で送るか", self.B._issue_examples(d))
        # retired ones do not use up the day's few
        self.answer = {"judgments": [J(0, "研究の方針をどうするか", "w", 0.9)]}
        self.assertEqual(self.B.issue_candidates_tick("me", {}), 1)

    def test_nothing_old_nothing_asked(self):
        self.assertEqual(self.B.issue_candidates_rejudge("me", self.nodes), (0, 0))
        self.assertEqual(self.calls, [])
        self.assertEqual(self.B.issue_candidates()["criteria"], 2)

    def test_at_most_a_few_a_day(self):
        now = self.B.time.time()
        self.B._issue_write(self.B.ISSUE_CANDIDATES, {"items": [{"id": str(i), "ts": now, "state": "open", "source": {"kind": "session", "ref": "x"}} for i in range(3)]})
        self.answer = {"judgments": [J(0, "t", "w", 0.9)]}
        self.assertEqual(self.B.issue_candidates_tick("me", {}), 0)
        self.assertEqual(self.calls, [])


class ExtractTest(unittest.TestCase):
    @unittest.skipUnless((ROOT / "bin" / "aiza-research-extract").exists(), "the study's parts are not in this copy")
    def test_issue_events_carry_no_text(self):
        E = load("aiza_research_extract_i", ROOT / "bin" / "aiza-research-extract")
        nodes = {"n1": {"issue": {"decider": "alice", "advisors": ["bob"]}}}
        P = lambda kind, v: f"{kind}:{v}" if v else None
        h = {"op": "ask", "id": "n1", "changes": {"who": ["bob", "dave"], "members": 3}}
        out = E.issue_keep(h, h["changes"], nodes, "alice", {"alice", "bob"}, P)
        self.assertEqual(out, {"issue": True, "role": "decider", "asked": ["u:bob", "not_participant"], "members": 3})
        h = {"op": "decide", "id": "n1", "changes": {"text": "火曜にする", "where": "discord", "check": "ai", "reason": False, "ai": True}}
        out = E.issue_keep(h, h["changes"], nodes, "bob", {"alice", "bob"}, P)
        self.assertEqual(out, {"issue": True, "role": "advisor", "ai": True, "reason": False, "where": "discord", "check": "ai"})
        self.assertNotIn("火曜", json.dumps(out, ensure_ascii=False))
        h = {"op": "opinion", "id": "n1", "changes": {"text": "意見の中身", "drafted_by_ai": True, "edited": False, "ai": False}}
        out = E.issue_keep(h, h["changes"], nodes, "carol", set(), P)
        self.assertEqual(out, {"issue": True, "role": "member", "ai": False, "drafted_by_ai": True, "edited": False})


if __name__ == "__main__":
    unittest.main()
