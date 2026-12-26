"""A co-worker's turn in the Email box reads nothing of the box (the deployment notes, 2026-12-06, the
user): a co-worker's text marks the session on the host, the box's gate asks aiza (POST /gate, op
"turn") and refuses Read, Bash, Grep and the rest; the owner's next text takes the mark off and they pass
again. Only made-up sessions and paths.

    python3 -m unittest test_box_guest_turn -v
"""
import importlib.machinery
import importlib.util
import json
import os
import tempfile
import time
import unittest
import unittest.mock
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path

import test_share_read
from test_shared_search import B

HOOK = Path(__file__).resolve().parent.parent / "bin" / "aiza-gate-hook"
SID = "bbbb000000000020"


def load_hook():
    """As test_out_gate's (not imported: it waits for the heavy tests)."""
    loader = importlib.machinery.SourceFileLoader("gate_hook_guest_turn", str(HOOK))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(m)
    return m
HOME = "/home/someone/mailbox"


class BoxGuestTurnTest(unittest.TestCase):
    setUp_share = test_share_read.ShareReadTest.setUp
    tearDown = test_share_read.ShareReadTest.tearDown
    make = test_share_read.ShareReadTest.make
    call = test_share_read.ShareReadTest.call

    def setUp(self):
        self.setUp_share()
        self.typed, self.keys, self.stopped, self.pushed = [], [], [], []
        stubs = {
            "_unlockd_call": lambda verb, **fields: {"ok": True, "unlocked": True, "generation": "a" * 48, "expires_at": time.time() + 60},   # the owner's window open
            "send_message": lambda sid, text, submit=True, from_user=None: self.typed.append((text, from_user)),
            "send_key": lambda *a, **k: self.keys.append(a[2]),
            "task_user_sent": lambda sid: None,
            "checked_note": lambda sid: None,
            "GUEST_TURN_PATH": Path(self.tmp.name) / "guest-turn.json",
            "INPUT_DIRTY_PATH": Path(self.tmp.name) / "input-dirty.json",
            "GATE_ASKED_PATH": Path(self.tmp.name) / "gate-asked.json",
            "PROMPT_SEEN_PATH": Path(self.tmp.name) / "gate-prompt.json",
            "GATE_DEAD_PATH": Path(self.tmp.name) / "gate-dead.json",
            "stop_session": lambda sid: self.stopped.append(sid),
            "send_push_notification": lambda sid, msg, **kw: self.pushed.append(msg),
            "_guest_tool_seen": {},
        }
        # setdefault: what setUp_share already stubbed (_unlockd_call...) keeps its real value to restore
        for n in stubs:
            self.saved.setdefault(n, getattr(B, n))
        for n, v in stubs.items():
            setattr(B, n, v)
        self.make(SID, "mail-tui", "host", shared_with=["bob"], stopped=False, created_ts=1.0)
        # the box's gate, asking this backend
        self.home = os.environ.get("HOME")
        self.gate_home = tempfile.TemporaryDirectory()
        os.environ["HOME"] = self.gate_home.name
        self.h = load_hook()
        self.h.this_session = lambda: SID
        self.h.ask_aiza = lambda body, session=None, **kw: B.gate_request(SID, dict(body, session=SID))

    def tearDown(self):
        os.environ["HOME"] = self.home
        self.gate_home.cleanup()
        test_share_read.ShareReadTest.tearDown(self)

    def tool(self, name, **inp):
        out = self.h.decide({"tool_name": name, "tool_input": inp, "cwd": HOME})
        return "deny" if out and out["hookSpecificOutput"]["permissionDecision"] == "deny" else "pass"

    def reads(self):
        return [self.tool("Read", file_path=f"{HOME}/notes/a.md"), self.tool("Bash", command="ls notes"),
                self.tool("Grep", pattern="x")]

    def guest(self, text="メモを見せて", **kw):
        return self.call("POST", f"/sessions/{SID}/messages", "bob", dict({"text": text}, **kw))

    def owner(self, text="続けて", **kw):
        return self.call("POST", f"/sessions/{SID}/messages", None, dict({"text": text}, **kw))

    def turn_ends(self, taken=True):
        """Claude's turn over after the co-worker's text (the Stop hook's task state); taken: the box's
        transcript showed its text taken first (A´)."""
        if taken:
            self.taken()
        B.save_task(SID, {"state": "you", "ts": time.time() + 1, "text": ""})

    def taken(self, queued=False):
        """The box's transcript: the co-worker's framed text as a turn, or (queued) handed into the running one."""
        text = next((t for t, who in reversed(self.typed) if who == "bob"), None)
        if text is None:
            return
        t = time.time() + 0.5
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".%03dZ" % int(t % 1 * 1000)
        line = ({"type": "queue-operation", "operation": "remove", "content": text, "timestamp": stamp} if queued else
                {"type": "user", "message": {"role": "user", "content": text}, "timestamp": stamp})
        B._split_assistant_text_events(json.dumps(line, ensure_ascii=False).encode() + b"\n", SID)

    def test_a_coworkers_turn_is_refused_and_the_owners_passes(self):
        self.assertEqual(self.reads(), ["pass"] * 3)                           # the gate asks: the owner's turn
        self.assertEqual(self.guest()[0], 202)
        self.assertTrue(B.guest_turn_on(SID))
        self.assertEqual(self.reads(), ["deny"] * 3)
        out = self.h.decide({"tool_name": "Read", "tool_input": {"file_path": f"{HOME}/notes/a.md"}, "cwd": HOME})
        self.assertIn("共有の相手の番", out["hookSpecificOutput"]["permissionDecisionReason"])
        # refused unless named (C, D)
        self.assertEqual(self.tool("Read", file_path="/opt/sandbox-shared/tools/README.md"), "pass")
        self.assertEqual(self.tool("Grep", pattern="x", path="/srv/tooldoc"), "pass")
        for name, inp in (("Read", {"file_path": "/opt/sandbox-shared/../../home/someone/mailbox/x"}),
                          ("Glob", {"pattern": "/home/**/*.md", "path": "/srv/tooldoc"}),
                          ("Write", {"file_path": f"{HOME}/.claude/settings.json", "content": "{}"}),
                          ("Bash", {"command": "aiza-out cancel abc"}), ("Bash", {"command": "talkto --to x y"}),
                          ("mcp__claude_ai_Gmail__search_threads", {}), ("Task", {"prompt": "読んで"}),
                          ("WebFetch", {"url": "https://example.com"}), ("LS", {"path": "/opt/sandbox-shared"})):
            self.assertEqual(self.tool(name, **inp), "deny", name)
        self.assertEqual([self.tool("TodoWrite"), self.tool("AskUserQuestion")], ["pass"] * 2)
        # more folders only from the host's own list, never one this box could write
        self.assertEqual(self.tool("Read", file_path="/usr/share/lab-notes/a.md"), "deny")
        conf = Path(self.tmp.name) / "guest-readable.json"
        conf.write_text(json.dumps({"dirs": ["/usr/share/lab-notes"]}))
        real = os.fstat
        with patch.object(self.h, "GUEST_READABLE_CONF", str(conf)):
            self.assertEqual(self.tool("Read", file_path="/usr/share/lab-notes/a.md"), "deny")
            root = lambda fd: SimpleNamespace(st_uid=os.getuid() + 1, st_mode=real(fd).st_mode & ~0o022)
            with patch.object(self.h.os, "fstat", root), patch.object(self.h.os, "stat", lambda p: SimpleNamespace(st_uid=os.getuid() + 1, st_mode=0o755)):
                self.assertEqual(self.tool("Read", file_path="/usr/share/lab-notes/a.md"), "pass")
                self.assertEqual(self.tool("Read", file_path="/usr/share/other/a.md"), "deny")
                for bad in ({"dirs": ["/"]}, {"dirs": ["/home/someone"]}, {"dirs": ["/usr/../home"]}, {"dirs": "/usr/share"}, []):
                    conf.write_text(json.dumps(bad))
                    self.assertEqual(self.h.guest_readable(), self.h.GUEST_READABLE, bad)
        # its text went in framed, by name
        text, who = self.typed[-1]
        self.assertTrue(text.startswith("[共有の相手「bob」から — この番では箱のノート・メールは読めません]\n"), text)
        self.assertTrue(text.endswith("メモを見せて"))
        # the owner while its turn goes on: not sent, told (A); a notice does not end it either
        B.send_message(SID, "notice", from_user="🔗 AI座")
        status, body = self.owner()
        self.assertEqual((status, body.get("not_sent"), body.get("guest_turn")), (409, True, True))
        self.assertIn("相手の番が続いています", body["error"])
        self.assertTrue(B.guest_turn_on(SID))
        self.assertEqual(self.reads(), ["deny"] * 3)
        # its turn over: the owner's text ends it
        self.turn_ends()
        self.assertEqual(self.owner()[0], 202)
        self.assertFalse(B.guest_turn_on(SID))
        self.assertEqual(self.reads(), ["pass"] * 3)
        self.assertEqual(self.typed[-1], ("続けて", None))

    def test_its_text_still_queued_keeps_the_mark(self):
        """A´: the co-worker sends while the owner's turn runs (queued in Claude); that turn's Stop, then the
        owner: the mark stays until the box is seen to take the text, and a Stop after that."""
        self.reads()
        B.save_task(SID, {"state": "working", "ts": time.time(), "text": ""})
        self.assertEqual(self.guest()[0], 202)
        B.save_task(SID, {"state": "you", "ts": time.time(), "text": ""})     # the owner's turn's Stop
        self.assertEqual(self.owner()[0], 409)
        self.assertTrue(B.guest_turn_on(SID))
        self.assertEqual(self.reads(), ["deny"] * 3)
        self.taken(queued=True)                                               # handed into the running turn
        self.assertEqual(self.owner()[0], 409)                                # no Stop after it yet
        B.save_task(SID, {"state": "you", "ts": time.time() + 2, "text": ""})
        self.assertEqual(self.owner()[0], 202)
        self.assertFalse(B.guest_turn_on(SID))
        # a framed line read again from the top (older than its text) takes nothing
        self.reads()
        self.assertEqual(self.guest()[0], 202)
        old = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 600))
        B._split_assistant_text_events(json.dumps({"type": "user", "message": {"role": "user", "content": self.typed[-1][0]},
                                                   "timestamp": old}, ensure_ascii=False).encode() + b"\n", SID)
        self.assertIsNone(B.guest_mark(SID)["consumed"])
        # keys only (no text): as before, a Stop after them
        B.guest_turn_set(SID, False)
        self.assertEqual(self.call("POST", f"/sessions/{SID}/keys", "bob", {"key": "Enter"})[0], 200)
        self.turn_ends(taken=False)
        self.assertEqual(self.owner()[0], 202)

    def test_its_second_text_waits_for_the_first(self):
        """an earlier change's review: one consumed time cannot stand for two texts -- while its text is not yet
        taken, its next one is refused; the first taken and a Stop, the owner's text ends its turn."""
        self.reads()
        self.assertEqual(self.guest("一通目")[0], 202)
        status, body = self.guest("二通目")
        self.assertEqual((status, body.get("not_sent"), body.get("error")), (409, True, B.GUEST_TEXT_UNREAD))
        self.assertEqual([t for t, who in self.typed if who == "bob" and "二通目" in t], [])
        self.taken(queued=True)                                              # the first handed in
        self.assertEqual(self.guest("二通目")[0], 202)                         # now it goes in
        m = B.guest_mark(SID)
        B.guest_text_taken(SID, B.GUEST_HEAD + "bob」から]\n一通目", m["prev"])  # the first's line, read again
        self.assertIsNone(B.guest_mark(SID)["consumed"])
        self.turn_ends(taken=False)                                          # a Stop, the second still queued
        self.assertEqual(self.owner()[0], 409)
        self.assertTrue(B.guest_turn_on(SID))
        self.turn_ends()                                                     # taken, then a Stop
        self.assertEqual(self.owner()[0], 202)
        self.assertFalse(B.guest_turn_on(SID))

    def test_its_text_is_one_input(self):
        """c1: a co-worker's text has no control character but newlines and tabs: a CR (an Enter typed
        literally) or an ESC (a key) cannot end its input and begin another, so `!` stays inside it."""
        self.reads()
        self.assertEqual(self.guest("x\r!cat notes/a.md\x1b[A\x03\ty\r\nz\x9b")[0], 202)
        text = self.typed[-1][0]
        self.assertTrue(text.startswith("[共有の相手「bob」から"))
        self.assertTrue(text.endswith("x\n!cat notes/a.md[Ay\nz"), repr(text))   # no tab (it completes)

    def test_a_pane_started_after_it_has_nothing_of_it(self):
        self.reads()
        self.guest()
        meta = json.loads((self.mail_root / SID / "meta.json").read_text())
        meta["created_ts"] = time.time() + 5                                   # resumed: a new pane
        (self.mail_root / SID / "meta.json").write_text(json.dumps(meta))
        self.assertEqual(self.owner()[0], 202)
        self.assertFalse(B.guest_turn_on(SID))

    def test_one_whole_message_into_an_empty_box(self):
        self.reads()
        status, body = self.guest("途中まで", submit=False)                      # B: no half typed text
        self.assertEqual((status, body.get("not_sent")), (403, True))
        for text in ("!cat notes/a.md", "/export", "# 覚えて"):
            self.assertEqual(self.guest(text)[0], 403, text)
        self.assertEqual(self.guest("@notes/a.md を要約")[0], 202)
        self.assertTrue(self.typed[-1][0].startswith("[共有の相手「bob」から"))
        self.assertIn("＠notes/a.md を要約", self.typed[-1][0])
        # the owner's half typed text: the co-worker sends nothing, and no Enter on it
        self.turn_ends()
        self.assertEqual(self.owner("!ls", submit=False)[0], 202)
        self.assertEqual(self.guest()[0], 403)
        self.assertEqual(self.call("POST", f"/sessions/{SID}/keys", "bob", {"key": "Enter"})[0], 403)
        self.assertEqual(self.call("POST", f"/sessions/{SID}/keys", None, {"key": "Enter"})[0], 200)   # the owner sends it
        self.assertEqual(self.call("POST", f"/sessions/{SID}/keys", "bob", {"key": "Enter"})[0], 200)
        for key in ({"key": "Up"}, {"key": "Home"}, {"key": "BSpace"}, {"key": "DC"}, {"key": "1", "shift": True},
                    {"key": "r", "ctrl": True}):
            self.assertEqual(self.call("POST", f"/sessions/{SID}/keys", "bob", key)[0], 403, key)
        self.assertEqual(self.call("POST", f"/sessions/{SID}/keys", None, {"key": "Up"})[0], 200)     # the owner's own

    def test_a_box_whose_gate_is_not_seen_takes_nothing(self):
        status, body = self.guest()                                            # E: never asked since it started
        self.assertEqual(status, 403)
        self.assertIn("関所が無い", body["error"])
        self.assertFalse(B.guest_turn_on(SID))
        self.reads()                                                           # now it has asked
        self.assertEqual(self.guest()[0], 202)
        # a tool used in its turn with no word from the gate: from then on, refused
        B._guest_tool_seen[SID] = time.time() + 1
        self.turn_ends()
        status, body = self.guest()
        self.assertEqual(status, 403)
        self.assertIn("関所が無い", body["error"])

    def test_the_mark_is_the_hosts_and_unknown_is_refused(self):
        B.guest_turn_set(SID)
        self.assertEqual(json.loads(B.GUEST_TURN_PATH.read_text()).keys(), {SID})
        self.assertEqual(oct(B.GUEST_TURN_PATH.stat().st_mode & 0o777), "0o600")
        self.assertEqual(B.gate_request("../x", {"op": "turn"}), {"ok": True, "guest": True})   # the box's whole
        self.h.ask_aiza = lambda body, session=None, **kw: {"ok": False, "why": "AI座 に届かない"}
        self.assertEqual(self.reads(), ["deny"] * 3)                            # fail closed
        self.assertEqual(self.tool("TodoWrite"), "pass")
        self.h.this_session = lambda: None
        self.assertEqual(self.reads(), ["pass"] * 3)                            # outside AI座: as before

    def test_a_session_named_wrong_or_not_at_all_is_still_in_the_turn(self):
        """$AIZA_TALKTO can be changed by the box's own settings (env): emptied, or another session's."""
        other = "0123456789ab"
        self.make(other, "mail-tui", "host", stopped=False, created_ts=1.0)
        B.guest_turn_set(SID)
        self.h.this_session = lambda: other
        self.h.ask_aiza = lambda body, session=None, **kw: B.gate_request(other, dict(body, session=other))
        self.assertEqual(self.reads(), ["deny"] * 3)
        self.h.this_session = lambda: None
        self.h.ask_aiza = lambda body, session=None, **kw: (B.gate_request(None, dict(body, session=None))
                                                            if kw.get("bare") else {"ok": False, "why": "外"})
        self.assertEqual(self.reads(), ["deny"] * 3)
        B.guest_turn_set(SID, False)
        self.assertEqual(self.reads(), ["pass"] * 3)                            # no one's turn: as before

    def test_aiza_restarting_is_asked_again(self):
        """P2: aiza unreached (its restart): asked again for a few seconds, each time anew; then refused."""
        B.guest_turn_set(SID)
        answers = [{"ok": False, "why": "AI座 に届かない(URLError)", "unreached": True}] * 2
        asked, slept = [], []
        def ask(body, session=None, **kw):
            asked.append(body["op"])
            return answers.pop(0) if answers else B.gate_request(SID, dict(body, session=SID))
        self.h.ask_aiza = ask
        self.h.time.sleep, saved = slept.append, self.h.time.sleep
        try:
            self.assertEqual(self.tool("Read", file_path=f"{HOME}/notes/a.md"), "deny")     # aiza answered: its turn
            self.assertEqual((asked, slept), (["turn"] * 3, [1, 2]))
            B.guest_turn_set(SID, False)
            self.assertEqual(self.tool("Read", file_path=f"{HOME}/notes/a.md"), "pass")     # asked anew: the owner's
            asked.clear(), slept.clear()
            self.h.ask_aiza = lambda body, session=None, **kw: asked.append(1) or {"ok": False, "why": "x", "unreached": True}
            self.assertEqual(self.tool("Read", file_path=f"{HOME}/notes/a.md"), "deny")     # never answered: refused
            self.assertEqual((len(asked), slept), (4, [1, 2, 3]))
            asked.clear(), slept.clear()
            self.h.ask_aiza = lambda body, session=None, **kw: asked.append(1) or {"ok": False, "why": "セッションが分からない"}
            self.assertEqual(self.tool("Read", file_path=f"{HOME}/notes/a.md"), "deny")     # a real no: not asked again
            self.assertEqual((len(asked), slept), (1, []))
        finally:
            self.h.time.sleep = saved

    def sync_watch(self):
        """The watchers at once (their waits 0, their threads run in place)."""
        real = B.threading.Thread

        def Now(*a, target=None, **kw):
            """The watcher's own thread (its function "check") run in place; any other as it is."""
            if getattr(target, "__name__", "") != "check":
                return real(*a, target=target, **kw)
            return type("Now", (), {"start": lambda self: target()})()
        for name, value in (("GUEST_PROMPT_WAIT", 0), ("GUEST_ASK_WAIT", 0)):
            self.saved.setdefault(name, getattr(B, name))
            setattr(B, name, value)
        patch = unittest.mock.patch.object(B.threading, "Thread", Now)
        patch.start()
        self.addCleanup(patch.stop)
        p2 = unittest.mock.patch.object(B.time, "sleep", lambda s: None)
        p2.start()
        self.addCleanup(p2.stop)

    def run_hook(self, payload):
        """The hook's main() on this payload: what it prints."""
        import contextlib, io, sys
        out = io.StringIO()
        with unittest.mock.patch.object(sys, "stdin", io.StringIO(json.dumps(payload))), contextlib.redirect_stdout(out):
            self.h.main()
        return out.getvalue()

    def test_the_turn_beginning_says_its_hooks_are_alive(self):
        """R1: the box's UserPromptSubmit hook tells aiza a turn began (the time only); a co-worker's text
        taken as a turn with no such word: its hooks are dead -- the turn stopped, no more of its input,
        the owner told."""
        self.sync_watch()
        self.reads()
        self.assertEqual(self.guest()[0], 202)
        self.assertEqual(self.run_hook({"hook_event_name": "UserPromptSubmit", "prompt": "秘密の文"}), "")
        rec = json.loads(B.PROMPT_SEEN_PATH.read_text())
        self.assertEqual(list(rec), [SID])
        self.assertNotIn("秘密", B.PROMPT_SEEN_PATH.read_text())
        self.taken()                                                         # alive: nothing happens
        self.assertEqual((self.stopped, self.pushed), ([], []))
        # the next text: no word from the hooks (disableAllHooks, a box's own claude ...)
        self.turn_ends()
        self.assertEqual(self.owner()[0], 202)
        self.assertEqual(self.guest()[0], 202)
        B.PROMPT_SEEN_PATH.write_text("{}")
        B.GATE_ASKED_PATH.write_text(json.dumps({SID: time.time() - 30}))
        self.keys.clear()
        self.taken()
        self.assertIn("Escape", self.keys)
        self.assertEqual(len(self.pushed), 1)
        self.assertIn("関所(フック)が動いていませんでした", B.read_events(SID)[-1]["text"] if hasattr(B, "read_events") else self.pushed[0])
        status, body = self.guest()
        self.assertEqual((status, body["error"]), (403, B.GUEST_NO_GATE))
        # a new pane takes it again (once its gate asks)
        meta = json.loads((self.mail_root / SID / "meta.json").read_text())
        meta["created_ts"] = time.time() + 1
        (self.mail_root / SID / "meta.json").write_text(json.dumps(meta))
        B.GATE_ASKED_PATH.write_text(json.dumps({SID: time.time() + 2}))
        self.assertEqual(self.guest()[0], 202)

    def assistant(self):
        t = time.time() + 1
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".%03dZ" % int(t % 1 * 1000)
        line = {"type": "assistant", "timestamp": stamp,
                "message": {"role": "assistant", "content": [{"type": "text", "text": "はい"}]}}
        B._split_assistant_text_events(json.dumps(line, ensure_ascii=False).encode() + b"\n", SID)

    def test_its_first_reply_line_with_no_prompt_word(self):
        """W1: UserPromptSubmit's hook ends before the model starts -- the box's first assistant line after
        a co-worker's text taken as a turn, with no op "prompt" before it: dead at once, no 20 s wait."""
        self.sync_watch()
        self.saved.setdefault("_guest_watch", B._guest_watch)
        B._guest_watch = lambda *a, **kw: None                               # the spare watch out of the way
        self.reads()
        self.assertEqual(self.guest()[0], 202)
        self.run_hook({"hook_event_name": "UserPromptSubmit", "prompt": "x"})
        self.taken()
        self.assistant()                                                     # alive: nothing happens
        self.assertEqual((self.stopped, self.pushed, "Escape" in self.keys), ([], [], False))
        self.turn_ends()
        self.assertEqual(self.owner()[0], 202)
        self.assertEqual(self.guest()[0], 202)
        B.PROMPT_SEEN_PATH.write_text("{}")
        B.GATE_ASKED_PATH.write_text(json.dumps({SID: time.time() - 30}))
        self.taken()
        self.assertEqual((self.pushed, "Escape" in self.keys), ([], False))  # not yet: no line of its turn
        self.assistant()
        self.assertIn("Escape", self.keys)
        self.assertEqual(len(self.pushed), 1)
        self.assistant()                                                     # once only
        self.assertEqual(len(self.pushed), 1)
        self.assertEqual(self.guest()[1]["error"], B.GUEST_NO_GATE)

    def test_a_tool_in_its_turn_with_no_gate_word(self):
        """R1: handed into a running turn (no turn of its own, no prompt hook): a tool used in it with no
        ask from the gate stops it."""
        self.sync_watch()
        self.reads()
        self.assertEqual(self.guest()[0], 202)
        self.taken(queued=True)
        self.assertEqual(self.stopped + self.pushed, [])                     # no prompt expected for it
        B.GATE_ASKED_PATH.write_text(json.dumps({SID: time.time() - 30}))
        B.guest_tool_seen(SID)
        self.assertEqual(len(self.pushed), 1)
        self.assertIn("道具を使ったのに関所が聞きに来ない", self.pushed[0])

    def test_codex_every_tool_in_a_coworkers_turn(self):
        B.guest_turn_set(SID)
        out = self.h.guest_check({"tool_name": "apply_patch", "tool_input": {}}, codex=True)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        B.guest_turn_set(SID, False)
        self.assertIsNone(self.h.guest_check({"tool_name": "Bash", "tool_input": {"command": "ls"}}, codex=True))


if __name__ == "__main__":
    unittest.main()
