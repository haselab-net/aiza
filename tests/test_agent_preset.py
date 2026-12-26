"""The headless turn (_run_claude_headless_turn) for both its programs: the
public demo's "agent" (the deployment notes: docker/box/agent-turn.py, the Claude
Agent SDK in the box) and the "claude" preset (Claude Code's -p), through the
same `sandbox --stdin exec`, the prompt on stdin. Here a stand-in `sandbox` runs the
command as is, and a stand-in agent-turn.py prints what the real one would.

    python3 -m unittest discover -s tests -v
"""
import heavy_lock; heavy_lock.take()  # noqa: E702 -- one heavy test run at a time (waits while another goes on)
import json
import os
import tempfile
import unittest
from pathlib import Path

from test_shared_search import B

FAKE_TURN = r'''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
prompt = sys.stdin.read()
open(sys.argv[0] + ".seen", "w").write(json.dumps({"args": args, "prompt": prompt, "tree": os.environ.get("AIZA_TREE")}))
mode = open(sys.argv[0] + ".mode").read().strip()
print(json.dumps({"type": "system", "subtype": "init", "session_id": "conv-1"}))
if mode == "ok":
    print(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Bash", "input": {"command": "ls", "description": "List files"}}]}}))
    print(json.dumps({"type": "result", "result": "できました", "session_id": "conv-1", "is_error": False,
                      "api_error_status": None, "total_cost_usd": 0.01}))
elif mode == "429":
    print(json.dumps({"type": "result", "result": "API Error: Request rejected (429)", "session_id": "conv-1",
                      "is_error": True, "api_error_status": 429, "total_cost_usd": 0}))
    print(json.dumps({"type": "error", "text": "ResultError: ..."}))
elif mode == "credit":
    print(json.dumps({"type": "result", "result": "API Error: 400 Your credit balance is too low", "session_id": "conv-1",
                      "is_error": True, "api_error_status": 400}))
'''

FAKE_SANDBOX = """#!/bin/sh
while [ $# -gt 0 ]; do case "$1" in --stdin|--claude|--fg) shift ;; *) break ;; esac; done
[ "$1" = exec ] && shift; [ "$1" = -- ] && shift
exec "$@"
"""


class AgentTurnTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.sid = "aaaaaaaaaa0a"
        self.sdir = t / self.sid
        (self.sdir / "outbox").mkdir(parents=True)
        (self.sdir / "meta.json").write_text(json.dumps({"id": self.sid, "preset": "agent"}))
        (t / "bin").mkdir()
        (t / "bin" / "sandbox").write_text(FAKE_SANDBOX)
        self.turn = t / "agent-turn.py"
        self.turn.write_text(FAKE_TURN)
        for p in (t / "bin" / "sandbox", self.turn):
            p.chmod(0o755)
        self.stops = []
        self.saved = {k: getattr(B, k) for k in ("session_dir", "AGENT_TURN", "AGENT_PYTHON", "task_hook")}
        self.path = os.environ["PATH"]
        os.environ["PATH"] = f"{t / 'bin'}:{self.path}"
        # run from inside an aiza session, its own AIZA_TREE=1 would reach the turn
        old_tree = os.environ.pop("AIZA_TREE", None)
        if old_tree is not None:
            self.addCleanup(os.environ.__setitem__, "AIZA_TREE", old_tree)
        B.session_dir = lambda sid, *a, **kw: t / sid
        B.AGENT_TURN = str(self.turn)
        B.AGENT_PYTHON = "python3"
        B.task_hook = lambda sid, ev: self.stops.append(ev.get("last_assistant_message"))
        B._next_seq.pop(self.sid, None)

    def tearDown(self):
        os.environ["PATH"] = self.path
        for k, v in self.saved.items():
            setattr(B, k, v)
        B._next_seq.pop(self.sid, None)
        self.tmp.cleanup()

    def run_turn(self, mode, text="こんにちは"):
        Path(str(self.turn) + ".mode").write_text(mode)
        B._run_claude_headless_turn(self.sid, text)
        ev = [json.loads(l) for l in (self.sdir / "events.jsonl").read_text().splitlines()]
        return [(e["type"], e.get("text")) for e in ev]

    def test_a_turn_shows_its_tools_and_its_reply_and_keeps_the_conversation(self):
        self.assertEqual(self.run_turn("ok"), [("tool", "Bash: List files"), ("agent_output", "できました")])
        seen = json.loads(Path(str(self.turn) + ".seen").read_text())
        self.assertEqual(seen["prompt"], "こんにちは")              # on stdin, not the command line
        self.assertEqual(B.load_meta(self.sid)["claude_session_id"], "conv-1")
        self.assertEqual(self.stops, ["できました"])
        self.run_turn("ok", "次")
        seen = json.loads(Path(str(self.turn) + ".seen").read_text())
        self.assertEqual(seen["args"][-2:], ["--resume", "conv-1"])
        self.assertFalse((self.sdir / "claude.pid").exists())

    def test_the_relays_refusals_are_said_in_words(self):
        self.assertEqual(self.run_turn("429")[-1][0], "system")
        said = self.run_turn("429")[-1][1]
        self.assertIn("上限", said)
        self.assertIn("Request rejected (429)", said)        # what the API said, too
        self.assertIn("無料枠", self.run_turn("credit")[-1][1])
        self.assertEqual(self.stops, [])

    def test_the_claude_preset_goes_the_same_way(self):
        # The same _run_claude_headless_turn, only the program differs
        # (_headless_program): Claude Code's own -p, the prompt on stdin.
        claude = Path(os.environ["PATH"].split(":")[0]) / "claude"
        claude.write_text(FAKE_TURN)
        claude.chmod(0o755)
        Path(str(claude) + ".mode").write_text("ok")
        (self.sdir / "meta.json").write_text(json.dumps({"id": self.sid, "preset": "claude", "claude_session_id": "c0"}))
        B._run_claude_headless_turn(self.sid, "いつもの版から")
        seen = json.loads(Path(str(claude) + ".seen").read_text())
        self.assertEqual(seen["prompt"], "いつもの版から")
        self.assertNotIn("いつもの版から", " ".join(seen["args"]))
        self.assertEqual(seen["args"][:2], ["--dangerously-skip-permissions", "-p"])
        self.assertEqual(seen["args"][-4:-2], ["--resume", "c0"])
        self.assertEqual(seen["args"][-2], "--append-system-prompt-file")   # aiza's rule
        ev = [json.loads(l) for l in (self.sdir / "events.jsonl").read_text().splitlines()]
        self.assertEqual([(e["type"], e.get("text")) for e in ev], [("tool", "Bash: List files"), ("agent_output", "できました")])
        self.assertEqual(B.load_meta(self.sid)["claude_session_id"], "conv-1")

    # 2026-11-29, the user
    def test_resume_opens_the_same_agent_session_again(self):
        self.run_turn("ok")
        B.stop_session(self.sid)
        self.assertTrue(B.load_meta(self.sid)["stopped"])
        saved = (B._creation_root, B.DEMO_ROOM)
        self.addCleanup(lambda: (setattr(B, "_creation_root", saved[0]), setattr(B, "DEMO_ROOM", saved[1])))
        B._creation_root = lambda preset: self.sdir.parent
        B.DEMO_ROOM = True
        meta = B.create_session("agent", "x", resume="conv-1", replace_session=self.sid)
        self.assertEqual(meta["id"], self.sid)                  # the same session, its conversation going on
        m = B.load_meta(self.sid)
        self.assertFalse(m["stopped"])
        self.assertEqual(m["claude_session_id"], "conv-1")
        self.run_turn("ok", "続き")
        self.assertEqual(json.loads(Path(str(self.turn) + ".seen").read_text())["args"][-2:], ["--resume", "conv-1"])
        # running again with that conversation (the new-mail page resumed it a moment before the chat, still
        # showing it stopped, sent; 2026-12-05): already running, that one takes it -- not a 400
        with self.assertRaises(B.ConversationRunning) as cm:
            B.create_session("agent", "x", resume="conv-1", replace_session=self.sid)
        self.assertEqual(cm.exception.session_id, self.sid)
        with self.assertRaises(ValueError):                     # not one holding that conversation
            B.stop_session(self.sid)
            B.create_session("agent", "x", resume="other", replace_session=self.sid)

    # 2026-11-29 (the user via the aiza 担当): a resume that does not name its ended session -- the mail page's
    # 「AIを開く」 for a stopped, not archived one -- resumes that session in place, not a second one beside it.
    def test_the_stopped_session_holding_a_conversation_is_found(self):
        root = self.sdir.parent
        saved = B._creation_root
        self.addCleanup(lambda: setattr(B, "_creation_root", saved))
        B._creation_root = lambda preset=None, location=None: root
        saved_fits = B._meta_fits_root
        self.addCleanup(lambda: setattr(B, "_meta_fits_root", saved_fits))
        B._meta_fits_root = lambda sdir, meta: True             # here every kind sits in one test folder
        def mk(sid, **m):
            (root / sid).mkdir()
            (root / sid / "meta.json").write_text(json.dumps({"id": sid, "preset": "mail-tui", "claude_session_id": "c-1", **m}))
        mk("bbbbbbbbbb01", stopped=True, ended_ts=100)
        mk("bbbbbbbbbb02", stopped=True, ended_ts=200)
        mk("bbbbbbbbbb03", stopped=True, ended_ts=300, archived=True)       # the latest to stop: archived counts too
        # (2026-12-04, the user, D1/D3: going on with its conversation brings it back, the deployment notes)
        mk("bbbbbbbbbb04", stopped=False, ended_ts=None)                    # running: the 409 of its own
        mk("bbbbbbbbbb05", stopped=True, ended_ts=400, preset="claude-tui") # another kind
        mk("bbbbbbbbbb06", stopped=True, ended_ts=500, claude_session_id="c-2")
        mk("bbbbbbbbbb07", stopped=True, ended_ts=600, owner="bob")         # someone else's, only watched
        self.assertEqual(B._stopped_holder_of("mail-tui", "c-1"), "bbbbbbbbbb03")
        self.assertIsNone(B._stopped_holder_of("mail-tui", "c-9"))

    def test_resume_without_replace_session_reopens_the_stopped_one(self):
        self.run_turn("ok")
        B.stop_session(self.sid)
        saved = (B._creation_root, B.DEMO_ROOM)
        self.addCleanup(lambda: (setattr(B, "_creation_root", saved[0]), setattr(B, "DEMO_ROOM", saved[1])))
        B._creation_root = lambda preset=None, location=None: self.sdir.parent
        B.DEMO_ROOM = True
        meta = B.create_session("agent", "x", resume="conv-1")                # no replace_session
        self.assertEqual(meta["id"], self.sid)
        self.assertFalse(B.load_meta(self.sid)["stopped"])
        self.assertEqual(B._REQ.auto_replaced, self.sid)

    def test_the_agent_gets_the_tree_rule_where_the_room_has_a_tree(self):
        saved = B.TREE_SOCK
        self.addCleanup(lambda: setattr(B, "TREE_SOCK", saved))
        B.TREE_SOCK = str(self.sdir / "outbox")                # exists
        self.run_turn("ok")
        self.assertEqual(json.loads(Path(str(self.turn) + ".seen").read_text())["tree"], "1")
        B.TREE_SOCK = str(self.sdir / "none")
        self.run_turn("ok")
        self.assertIsNone(json.loads(Path(str(self.turn) + ".seen").read_text())["tree"])

    def test_agent_turns_prompt_has_the_tree_rule_only_with_a_tree(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("agent_turn", Path(__file__).parent.parent / "docker/box/agent-turn.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        old = os.environ.pop("AIZA_TREE", None)
        try:
            self.assertNotIn("aiza-tree", mod.system_prompt())
            os.environ["AIZA_TREE"] = "1"
            self.assertIn("aiza-tree split", mod.system_prompt())
            self.assertIn("状態:", mod.system_prompt())
        finally:
            os.environ.pop("AIZA_TREE", None)
            if old is not None:
                os.environ["AIZA_TREE"] = old

    def test_the_first_message_goes_at_once(self):
        # 2026-11-29, the user.
        import time as _t
        sent = []
        saved = B.send_message
        self.addCleanup(setattr, B, "send_message", saved)
        B.send_message = lambda sid, text, submit=True, from_user=None: sent.append((sid, text))
        t0 = _t.time()
        B.send_initial_message(self.sid, "この枝の仕事です")
        self.assertLess(_t.time() - t0, 2)
        self.assertEqual(sent, [(self.sid, "この枝の仕事です")])

    def test_a_turn_with_no_result_says_so(self):
        kind, text = self.run_turn("nothing")[-1]
        self.assertEqual(kind, "system")
        self.assertIn("答えずに終わりました", text)


if __name__ == "__main__":
    unittest.main()
