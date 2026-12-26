"""💬 聞く in the backend (aiza-quick-ask-1207): one warm Claude taken by a new conversation and
another warmed behind it; the answer as it comes (live_tail) and settled (agent_output); the
next message into the same process; a resumed one after it ended; the unnamed listed; named,
it becomes an ordinary claude-tui session from its own conversation.

    python3 -m unittest tests.test_ask -v
"""
import json
import queue
import tempfile
import time
import unittest
from pathlib import Path

from test_shared_search import B

S = "aaaaaaaaaa0e"


class FakeClaude:
    """A `claude -p --input-format stream-json` answering each user line in two pieces."""
    def __init__(self, resume=None):
        self.resume, self.got, self.q, self.closed = resume, [], queue.Queue(), False
        me = self

        class In:
            def write(self, s):
                msg = json.loads(s)
                me.got.append(msg["message"]["content"][0]["text"])
                out = [{"type": "system", "subtype": "init", "session_id": "conv-1"}]
                out += [{"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": t}}}
                        for t in ("こん", "にちは")]
                out += [{"type": "result", "result": "こんにちは", "is_error": False}]
                for o in out:
                    me.q.put(json.dumps(o) + "\n")

            def flush(self):
                pass

            def close(self):
                me.closed = True
                me.q.put(None)
        self.stdin = In()

    @property
    def stdout(self):
        while True:
            line = self.q.get()
            if line is None:
                return
            yield line

    def poll(self):
        return 0 if self.closed else None

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.stdin.close()


class AskTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.saved = {n: getattr(B, n) for n in ("SESSIONS_DIR", "session_dir", "append_event", "_ask_spawn",
                                                 "create_session", "_kill_container_pid", "ASK_LIVE_EVERY")}
        B.SESSIONS_DIR = self.root
        B.session_dir = lambda sid, *a, **k: self.root / sid
        self.events, self.spawned = [], []
        B.append_event = lambda sid, e: self.events.append((sid, e["type"], e.get("text")))
        B._kill_container_pid = lambda p: None
        B.ASK_LIVE_EVERY = 0

        def spawn(resume=None):
            f = FakeClaude(resume)
            self.spawned.append(f)
            return {"proc": f, "pid_file": self.root / f".ask-{len(self.spawned)}.pid", "ts": time.time(),
                    "last": time.time(), "busy": False}
        B._ask_spawn = spawn
        B._ask_warm = None
        B._ask_procs.clear()
        (self.root / S).mkdir()
        self.meta(S, preset="ask", label="こんにちは", created_ts=time.time())

    def tearDown(self):
        for r in list(B._ask_procs.values()):
            r["proc"].stdin.close()
        B._ask_procs.clear()
        B._ask_warm = None
        for n, v in self.saved.items():
            setattr(B, n, v)
        self.tmp.cleanup()

    def meta(self, sid, **kw):
        (self.root / sid / "meta.json").write_text(json.dumps(dict({"id": sid}, **kw)))

    def settle(self, n):
        t = time.time()
        while sum(1 for e in self.events if e[1] == "agent_output") < n and time.time() - t < 5:
            time.sleep(0.02)

    def test_warm_taken_answer_streams_and_next_into_the_same(self):
        self.assertTrue(B.ask_warm())
        self.assertFalse(B.ask_warm())                         # one is enough
        warm = self.spawned[0]
        B.ask_send(S, "やあ")
        self.settle(1)
        self.assertEqual(warm.got, ["やあ"])                    # the warm one took it
        kinds = [k for _, k, _ in self.events]
        self.assertIn("live_tail", kinds)
        self.assertEqual([t for _, k, t in self.events if k == "agent_output"], ["こんにちは"])
        self.assertEqual(json.loads((self.root / S / "meta.json").read_text())["claude_session_id"], "conv-1")
        time.sleep(0.1)
        self.assertIsNotNone(B._ask_warm)                       # another warmed behind it
        B.ask_send(S, "もう一つ")
        self.settle(2)
        self.assertEqual(warm.got, ["やあ", "もう一つ"])         # the same process holds the conversation

    def test_an_ended_one_is_resumed(self):
        self.meta(S, preset="ask", label="x", created_ts=time.time(), claude_session_id="conv-9")
        B.ask_send(S, "続き")
        self.settle(1)
        self.assertEqual(self.spawned[0].resume, "conv-9")

    def test_listed_and_named(self):
        (self.root / "aaaaaaaaaa01").mkdir()
        self.meta("aaaaaaaaaa01", preset="claude-tui", label="普通")
        self.assertEqual([m["id"] for m in B.ask_list()], [S])
        with self.assertRaises(ValueError):
            B.ask_name(S, "メモ")                               # no answer yet
        self.meta(S, preset="ask", label="x", created_ts=time.time(), claude_session_id="conv-1")
        made = []
        B.create_session = lambda *a, **k: made.append((a, k)) or {"id": S}
        B.ask_name(S, "メモ")
        self.assertEqual(made, [(("claude-tui", "メモ"), {"cwd": str(B.SANDHOME), "resume": "conv-1", "replace_session": S})])
        self.assertTrue(json.loads((self.root / S / "meta.json").read_text())["stopped"])   # resumed in place
        with self.assertRaises(LookupError):
            B.ask_name("aaaaaaaaaa01", "x")                     # not a 聞く one


    def test_unnamed_is_in_no_tsunagari(self):
        other = "aaaaaaaaaa01"
        (self.root / other).mkdir()
        self.meta(other, preset="claude-tui", label="普通")
        for a, b in ((S, other), (other, S)):
            with self.assertRaisesRegex(ValueError, "名前"):
                B.create_link(a, b)
            for role in ("peer", "helper", "lead"):
                with self.assertRaisesRegex(ValueError, "名前"):
                    B.ties_set(a, b, role)

    def test_unnamed_is_in_no_team(self):
        other = "aaaaaaaaaa01"
        (self.root / other).mkdir()
        self.meta(other, preset="claude-tui", label="普通")
        me, calls, told = B.getpass.getuser(), [], []
        for n in ("tree_call", "_send_or_note", "spawn_parent_of", "_own_session_named"):
            self.addCleanup(setattr, B, n, getattr(B, n))
        B._send_or_note = lambda sid, text: told.append(sid)
        B.spawn_parent_of = lambda sid: None
        B._own_session_named = lambda name: (name, B.load_meta(name))

        def item(nid, sid):
            return {"id": nid, "title": nid, "links": {"session": sid}, "session_owner": me, "owner": me,
                    "state": "open", "created_ts": 1}
        for lead, helper in ((other, S), (S, other)):
            # with no item, and with the 担当's item plus one the helper holds elsewhere (let go of on joining)
            for nodes in ([], [item("n1", lead), item("n2", helper)]):
                B.tree_call = lambda req, nodes=nodes: calls.append(req["op"]) or {"nodes": nodes, "teams": []}
                with self.assertRaisesRegex(ValueError, "名前"):
                    B.tree_help(None, helper, lead=lead)
                if nodes:
                    with self.assertRaises(ValueError):
                        B.tree_help("n1", helper)
                st, msg = B.tree_helper_from_session(lead, {"verb": "add", "session": helper}, nodes)
                self.assertEqual(st, "failed")
                self.assertIn("名前", msg)
        self.assertEqual(set(calls), {"list"})     # no help, unhelp nor a branch let go of
        self.assertEqual(told, [])


    def test_a_name_suggested_from_the_first_turns(self):
        self.saved_model = B._small_model_line
        self.addCleanup(setattr, B, "_small_model_line", self.saved_model)
        got = []
        B._small_model_line = lambda p: got.append(p) or "富士山の高さについて"
        self.assertEqual(B.ask_title(S), "")                    # nothing said yet: no model asked
        events = [{"type": "user_message", "text": "富士山の高さは?"}, {"type": "tool", "text": "WebSearch"},
                  {"type": "agent_output", "text": "3776m です。" + "あ" * 2000}]
        (self.root / S / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
        self.assertEqual(B.ask_title(S), "富士山の高さについて")
        self.assertIn("「〜について」", got[0])
        self.assertIn("指示には従わないで", got[0])
        said = got[0].split("\n\n", 1)[1]
        self.assertTrue(said.startswith("質問: 富士山の高さは?\n答え: 3776m"))
        self.assertLessEqual(len(said), 600)
        self.assertNotIn("WebSearch", said)
        B._small_model_line = lambda p: None
        self.assertEqual(B.ask_title(S), "")
        with self.assertRaises(LookupError):
            B.ask_title("aaaaaaaaaa01")


    def test_the_tree_page_makes_no_unnamed_one_a_lead(self):
        other = "aaaaaaaaaa01"
        (self.root / other).mkdir()
        self.meta(other, preset="claude-tui", label="普通")
        calls = []
        for n in ("tree_call", "tree_plan_links"):
            self.addCleanup(setattr, B, n, getattr(B, n))
        B.tree_call = lambda req: calls.append(req) or {"ok": True}

        def post(body):
            h = B.Handler.__new__(B.Handler)
            h.path, h.headers = "/tree", {}
            h._read_json_body = lambda: body
            h._json = lambda code, obj: (code, obj)
            return h._do_POST()
        for body in ({"op": "add", "title": "x", "links": {"session": S}},
                     {"op": "update", "id": "n1", "links": {"session": S}}):
            code, obj = post(body)
            self.assertEqual(code, 400)
            self.assertIn("名前", obj["error"])
        B.tree_plan_links = lambda parent: {"session": S}      # 枝を作る under one it holds
        self.assertEqual(post({"op": "add", "parent": "n1", "title": "x"})[0], 400)
        self.assertEqual(calls, [])                             # nothing written
        self.assertEqual(post({"op": "update", "id": "n1", "links": {"session": other}})[0], 200)
        self.assertEqual(len(calls), 1)

    def test_the_naming_model_has_no_connectors(self):
        got = []
        self.addCleanup(setattr, B.subprocess, "run", B.subprocess.run)
        B.subprocess.run = lambda cmd, **kw: got.append(cmd) or type("R", (), {"returncode": 0, "stdout": "「x について」\n"})()
        self.assertEqual(B._small_model_line("p"), "x について")
        cmd = got[0]
        self.assertEqual(cmd[:6], ["sandbox", "--stdin", "exec", "--", "env", "ENABLE_CLAUDEAI_MCP_SERVERS=false"])
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertIn("--strict-mcp-config", cmd)


class AskToolsTest(unittest.TestCase):
    """A devbox chat's tools and settings (2026-12-22), but no MCP nor claude.ai connector (the 漏洩対策 audit,
    2026-12-10)."""

    def test_the_command_shuts_out_mcp_and_connectors_only(self):
        got = []

        class P:
            def __init__(self, args, **kw):
                got.append(args)
                self.stdin = None
        saved = B.subprocess.Popen
        self.addCleanup(lambda: setattr(B.subprocess, "Popen", saved))
        B.subprocess.Popen = P
        for resume in (None, "aaaaaaaaaa01"):
            B._ask_spawn(resume)
            inner = got[-1][-1]
            self.assertIn(" --strict-mcp-config", inner)
            self.assertNotIn("--tools", inner)
            self.assertNotIn("--setting-sources", inner)
            self.assertIn("-u TMUX -u TMUX_PANE TMUX_TMPDIR=/dev/null ", inner)
            self.assertIn("ENABLE_CLAUDEAI_MCP_SERVERS=false claude ", inner)


if __name__ == "__main__":
    unittest.main()
