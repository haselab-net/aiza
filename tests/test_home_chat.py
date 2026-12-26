"""画面なし(会話だけ)on one's own PC at home (the deployment notes): how it starts, what is read from it and when, what is
written there, and its scripts, run by bash with stand-ins for Windows' icacls, whoami and cygpath.

    python3 -m unittest discover -s tests -p 'test_home_chat.py' -v
"""
import contextlib
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import test_home_gate as G
from test_shared_search import B

SID, OTHER = "a" * 12, "b" * 12
CARD = {"type": "control_request", "request_id": "r1", "request": {"subtype": "can_use_tool", "tool_name": "Bash",
                                                                   "input": {"command": "x"}}}


class Base(G.Base):
    def setUp(self):
        super().setUp()
        self.chats = {SID, OTHER}
        self.events, self.lines = [], []
        for name, value in {"_home_chat_window": {}, "_chat_mem": {}, "CHAT_STATE_DIR": self.root / "state",
                            "chat_is": lambda sid: sid in self.chats, "_chat_state_save": lambda sid: None,
                            "append_event": lambda sid, ev, **k: self.events.append(ev) or ev}.items():
            p = mock.patch.object(B, name, value)
            p.start()
            self.addCleanup(p.stop)


class Starts(Base):
    def start(self, screen=False, chat=None, trusted=False, **kw):
        ran = []
        with contextlib.ExitStack() as st:
            for name, v in {"tmux_exec": lambda loc, args, timeout=15: ran.append(args) or subprocess.CompletedProcess(args, 0, "", ""),
                            "ssh_reachable_or_wake": lambda m: True, "list_sessions": lambda *a, **k: [],
                            "require_unlock_if_outside_sandbox": lambda *a, **k: "g", "ensure_watcher": lambda s: None,
                            "ssh_prepare_claude_dir": lambda m, skip=True: "/c/d", "chat_record_add": self.chats.add,
                            "_chat_folder": lambda *a: (trusted, None), "_home_chat_sweep": lambda *a: ran.append(["sweep", *a]),
                            "save_meta": lambda sid, m: self.metas.__setitem__(sid, m)}.items():
                st.enter_context(mock.patch.object(B, name, v))
            B._REQ.home_screen, B._REQ.chat_shell, B._REQ.window_generation = screen, chat, "g1"
            meta = B.create_session("claude-tui-home1", "x", **kw)
        return meta, next(a for a in ran if a[0] == "respawn-pane"), ran

    def test_without_a_screen_unless_asked(self):
        meta, pane, ran = self.start()
        self.assertTrue(meta["chat"])
        self.assertIn(B.HOME_CHAT_RUN, pane)
        self.assertIn("stdio", pane)
        self.assertEqual(pane[pane.index("--permission-mode") + 1], "default")
        self.assertNotIn("--dangerously-skip-permissions", pane)
        self.assertFalse([a for a in pane if a.startswith("AIZA_ASK_PUB=")])
        self.assertIn(["sweep", "home1", meta["id"]], ran)
        self.assertEqual(B._home_chat_window, {meta["id"]: "g1"})
        self.assertEqual(B._chat_state(meta["id"])["home_mode"], "default")
        self.assertEqual(B._chat_state(self.start(skip_permissions=True)[0]["id"])["home_mode"], "bypassPermissions")
        meta, pane, _ = self.start(screen=True)
        self.assertFalse(meta["chat"])
        self.assertNotIn("-p", pane)
        self.assertFalse(B._REQ.home_screen)       # one start's word only

    HELP = '  --permission-mode <mode>   Permission mode\n  (choices: "acceptEdits",\n  %s"default", "plan")\n  --other <x>  "auto"\n'

    def begin(self, asked=None, has='"auto", ', rc=0, **kw):
        """-> (meta, the flags about confirmations, the lines in the chat); has: what its claude --help lists."""
        self.events.clear()
        B._REQ.home_mode = asked

        def invoke(machine, cmd, **k):
            self.asked_pc.append(cmd)
            if has is None:
                raise subprocess.TimeoutExpired(cmd, 20)
            return subprocess.CompletedProcess([], rc, self.HELP % has, "")
        with mock.patch.object(B, "_ssh_invoke", invoke):
            meta, pane, _ = self.start(**kw)
        self.assertIsNone(B._REQ.home_mode)         # one start's word only
        flags = [a for i, a in enumerate(pane) if "permission" in a and a != "--permission-prompt-tool" or pane[i - 1] == "--permission-mode"]
        return meta, flags, [e.get("text") for e in self.events]

    def setUp(self):
        super().setUp()
        self.asked_pc = []
        B._home_auto_known.clear()
        for name, v in {"_cc_seen": {}, "_latest_screen": {}}.items():
            p = mock.patch.object(B, name, v)
            p.start()
            self.addCleanup(p.stop)

    def test_the_mode_it_starts_in(self):
        for asked, want in (("auto", "auto"), ("default", "default"), (None, "default"), ("bypassPermissions", "default"), ("dontAsk", "default"),
                            (["auto"], "default"), ("x --y", "default")):
            for screen in (False, True):
                meta, flags, said = self.begin(asked, screen=screen)
                self.assertEqual(flags, ["--permission-mode", want], (asked, screen))
                self.assertEqual((B._chat_state(meta["id"])["home_mode"], B._cc_seen[meta["id"]]["mode"]), (want, want))
                self.assertIs(meta["skip_permissions"], False)
                self.assertNotIn(B.HOME_NO_AUTO_NOTE, said)
                self.assertIn(B.UNTRUSTED_ASK_NOTE, said) if not screen else None       # not loosened
        self.assertEqual(len(self.asked_pc), 1)             # asked of the PC once
        meta, flags, _ = self.begin("auto", skip_permissions=True)
        self.assertEqual((flags, B._chat_state(meta["id"])["home_mode"]), (["--dangerously-skip-permissions"], "bypassPermissions"))

    def test_one_that_does_not_know_auto_starts_asking(self):
        for kw in ({"has": ""}, {"has": None}, {"rc": 1}):
            meta, flags, said = self.begin("auto", **kw)
            self.assertEqual((flags, B._chat_state(meta["id"])["home_mode"]), (["--permission-mode", "default"], "default"), kw)
            self.assertIn(B.HOME_NO_AUTO_NOTE, said)
        self.assertEqual(self.begin("auto")[1], ["--permission-mode", "auto"])      # asked again

    def test_auto_that_claude_takes_back(self):
        """A model or an account without it: "init" says auto, "status" default (measured, 2.1.358)."""
        sid = self.begin("auto")[0]["id"]
        for sub, mode in (("init", "auto"), ("status", "default")):
            B._home_mode_line(sid, {"type": "system", "subtype": sub, "permissionMode": mode}, B._chat_state(sid))
        self.assertEqual((B._chat_state(sid)["home_mode"], B._cc_seen[sid]["mode"], B._home_mode_was(sid)), ("default",) * 3)

    AUTO, ASKS, EDITS, PLAN = (f"❯ \n────\n  {x}" for x in ("⏵⏵ auto mode on (shift+tab to cycle) · ← for agents", "⏸ manual mode on · ? for shortcuts",
                                                            "⏵⏵ accept edits on (shift+tab to cycle)", "⏸ plan mode on (shift+tab to cycle)"))

    def again(self, skip=False, sid=SID):
        """-> the flags about confirmations it is started again with, never the form's"""
        with mock.patch.object(B, "_ssh_invoke", lambda *a, **k: subprocess.CompletedProcess([], 0, self.HELP % '"auto", ', "")):
            return B._home_start_mode("home1", "auto", skip, sid)[1]

    def test_started_again_in_the_mode_it_was_in(self):
        skips, allow = ["--dangerously-skip-permissions"], ["--allow-dangerously-skip-permissions"]
        for skip in (False, True):
            for mode in ("default", "plan", "acceptEdits", "auto", "bypassPermissions", "manual", "dontAsk", "newMode", None):
                for sure in (True, None):       # None: kept by a version that wrote the log's too
                    B._chat_state(SID).update(home_mode=mode, home_mode_sure=sure, home_mode_wait=None)
                    B._cc_seen[SID] = {"mode": "auto"}
                    to = mode if mode in ("default", "plan") or sure and mode in B.HOME_START_MODES else "default"
                    want = skips if skip and (mode == "bypassPermissions" or mode is None and not sure) else [*(allow if skip else []), "--permission-mode", to]
                    self.assertEqual(self.again(skip), want, (skip, mode, sure))
        B._chat_state(SID).update(home_mode=None, home_mode_wait=["aiza-1", "plan", "default"])     # switched, not answered yet
        self.assertEqual(self.again(), ["--permission-mode", "plan"])

    def test_the_log_read_again_does_not_bring_auto_back(self):
        """監査: auto, then default; the log is read from its top after a restart."""
        st = B._chat_state(SID)
        for mode in ("auto", "default"):
            B._home_mode_line(SID, {"type": "system", "subtype": "status", "permissionMode": mode}, st)
        B._cc_seen.clear()
        for mode in ("auto", "default", "default"):
            B.cc_note(SID, mode=mode)
            self.assertEqual(self.again(), ["--permission-mode", "default"], mode)
        self.assertFalse(B._home_tie_asks(SID, dict(self.metas[SID], skip_permissions=False)))     # a tie from before the notice: held back

    def test_a_screen_goes_by_the_one_that_asks_more(self):
        self.chats.discard(OTHER)
        self.metas[OTHER].update(tmux_location="ssh:home1")
        st = B._chat_state(OTHER)
        for log, screen, want in (("auto", self.AUTO, "auto"), ("auto", self.ASKS, "default"), ("default", self.AUTO, "default"), ("auto", self.EDITS, "acceptEdits"),
                                  ("auto", self.PLAN, "plan"), ("acceptEdits", self.AUTO, "acceptEdits"), ("plan", self.ASKS, "default"),
                                  ("auto", "x", "default"), ("default", "x", "default")):
            st.clear()
            st.update(pending={}, commands=[], home_mode_sure=True)
            B.cc_note(OTHER, mode="default")
            B.cc_note(OTHER, mode=log)
            B._home_footer_seen(OTHER, screen)
            B._cc_seen.clear()
            self.assertEqual(B._home_mode_was(OTHER), want, (log, screen))

    def test_only_the_last_line_says_the_mode(self):
        for screen, want in ((self.AUTO, "auto"), (self.ASKS, "default"), (self.AUTO + "\n\n  \n", "auto"), ("  ? for shortcuts", "default"),
                             ("  ⏵⏵ strange mode on", "default"), (self.AUTO + "\n  more", None), ("auto mode on\n" + self.ASKS, "default"),
                             ("⏵⏵ auto mode on\n❯ \n───", None), ("the auto mode on", None), ("", None), (None, None)):
            self.assertEqual(B._home_footer_mode(screen), want, screen)

    def test_a_switch_that_did_not_go(self):
        """監査の残り A: started without confirmations, switched to asking, and the next switch is not sent."""
        maybe = B.ChatNotSent("x")
        maybe.unsure = True
        asks = dict(self.metas[SID], skip_permissions=False)
        for was, sure in (("default", True), ("auto", True), ("bypassPermissions", True), ("default", None), (None, None)):
            for why in (B.ChatNotSent("x"), B.ChatGone("x"), B.SshUnreachable("x"), maybe, subprocess.TimeoutExpired("x", 1), OSError("x")):
                st = B._chat_state(SID)
                st.update(home_mode=was, home_mode_sure=sure, home_mode_wait=None, home_mode_back=None)
                gone = why is not maybe and isinstance(why, (B.ChatNotSent, B.SshUnreachable))
                with mock.patch.object(B, "chat_write", mock.Mock(side_effect=why)), self.assertRaises(type(why)), \
                        mock.patch.object(B, "require_unlock_if_outside_sandbox", lambda *a, **k: "g"):
                    B.chat_control(SID, {"subtype": "set_permission_mode", "mode": "auto"}, before_send=B._home_mode_reserve("auto"))
                self.assertEqual((st["home_mode"], st["home_mode_back"], st["home_mode_wait"]), (None, was if gone else None, None), (was, why))
                skips = self.again(True) == ["--dangerously-skip-permissions"]
                self.assertEqual(skips, gone and was in ("bypassPermissions", None), (was, sure, why))
                self.assertIsNone(B._home_tie_asks(SID, asks), (was, why))         # a tie waits for the stream's word
                self.assertEqual(B._home_mode_shown(SID, asks, "seen"), was if gone and sure else "seen")

    def test_a_switch_on_top_of_one_not_answered(self):
        st = B._chat_state(SID)
        for end in ("not sent", "refused"):
            st.update(home_mode=None, home_mode_sure=None, home_mode_wait=None, home_mode_back=None)
            note = B._home_mode_reserve("default")
            note("aiza-1", st)
            later = B._home_mode_reserve("auto")
            later("aiza-2", st)
            note("aiza-1", st, rollback=B.ChatNotSent("x"))         # not the one waited for any more
            self.assertEqual(st["home_mode_wait"][0], "aiza-2")
            if end == "not sent":
                later("aiza-2", st, rollback=B.ChatNotSent("x"))
            else:
                B._home_mode_line(SID, {"type": "control_response", "response": {"request_id": "aiza-2", "subtype": "error"}}, st)
            self.assertEqual(self.again(True), ["--allow-dangerously-skip-permissions", "--permission-mode", "default"], end)

    def test_the_page_shows_the_mode_on_record(self):
        """監査の残り B: the log read again says auto, until the next message."""
        def shown(sid=SID):
            return B.cc_state(sid)["mode"]
        with mock.patch.object(B, "cc_kind", lambda s, m: "chat" if B.chat_is(s) else "tui"), \
                mock.patch.object(B, "cc_default_model", lambda *a: None), mock.patch.object(B, "_cc_claude_old", lambda *a: False):
            st = B._chat_state(SID)
            st.update(home_mode="default", home_mode_sure=True, home_mode_wait=None)
            B.cc_note(SID, mode="auto")
            self.assertEqual(shown(), "default")
            st.update(home_mode=None, home_mode_wait=["aiza-1", "plan", "default"])
            self.assertEqual(shown(), "plan")
            for mode, sure in ((None, True), ("default", None), ("newMode", True)):       # nothing sure: as seen
                st.update(home_mode=mode, home_mode_sure=sure, home_mode_wait=None)
                self.assertEqual(shown(), "auto")

    def stop(self, screen):
        """-> what was done to stop OTHER, whose screen says this at the end (an exception: not read)"""
        self.metas[OTHER].update(tmux_location="ssh:home1", stopped=False)
        did = []

        def query(loc, args, timeout=15):
            did.append(args[0])
            if isinstance(screen, Exception):
                raise screen
            return subprocess.CompletedProcess(args, 0, screen + "\n", "")
        with contextlib.ExitStack() as st:
            for name, v in {"tmux_query": query, "require_unlock_if_outside_sandbox": lambda *a, **k: "g", "_cards_orphan": lambda s: None,
                            "tmux_exec": lambda loc, args, timeout=15: did.append(args[0]), "_record_session_end": lambda *a: None,
                            "_graceful_claude_exit": lambda *a: did.append("exit")}.items():
                st.enter_context(mock.patch.object(B, name, v))
            B._stop_session_locked(OTHER)
        return did

    def test_the_screen_is_read_once_more_before_it_ends(self):
        self.chats.discard(OTHER)
        B._chat_state(OTHER).update(home_mode="auto", home_mode_sure=True, home_screen_mode="auto")
        self.assertEqual(self.stop(self.ASKS), ["capture-pane", "exit", "kill-session"])
        self.assertEqual(B._home_mode_was(OTHER), "default")

    def test_a_screen_not_to_be_read_at_the_end(self):
        """監査の残り C: asks when its mode was switched in this run; auto all along stays auto."""
        self.chats.discard(OTHER)
        self.metas[OTHER].update(tmux_location="ssh:home1")
        for end in ("Esc to cancel", "", subprocess.TimeoutExpired("x", 1)):
            for screens, logs, want in (((), (), "auto"), ((self.AUTO, "x", self.AUTO), ("auto", "auto"), "auto"), ((self.ASKS,), (), "default"),
                                        ((self.ASKS, self.AUTO), (), "default"), ((), ("default", "auto"), "default")):
                st = B._chat_state(OTHER)
                st.update(home_mode="auto", home_mode_sure=True, home_screen_mode="auto", home_moved=None)
                B._cc_seen[OTHER] = {"mode": "auto"}
                for x in screens:
                    B._home_footer_seen(OTHER, x)
                for x in logs:
                    B.cc_note(OTHER, mode=x)
                self.stop(end)
                self.assertEqual(B._home_mode_was(OTHER), want, (end, len(screens), logs))

    def test_a_folder_not_trusted_gives_nothing_of_its_own(self):
        _, pane, _ = self.start()
        self.assertEqual(pane[pane.index("--setting-sources") + 1], "user")
        self.assertIn(B.UNTRUSTED_ASK_NOTE, [e.get("text") for e in self.events])
        self.events.clear()
        _, pane, _ = self.start(trusted=True)
        self.assertNotIn("--setting-sources", pane)
        self.assertEqual(self.events, [])

    def test_trust_is_that_pcs_own_yes(self):
        def trusted(folder, projects, rc=0):
            """The PC says its home folder, the chat's (as it is there), and its .claude.json."""
            out = projects if isinstance(projects, str) else json.dumps({"projects": projects})
            with mock.patch.object(B, "_ssh_invoke", lambda *a, **k: subprocess.CompletedProcess(
                    [], rc, f"C:/Users/x\n{folder}\n/c/real\n{out}", "")):
                got = B._chat_folder("ssh:home1", "/c/w", "/c/d")
                self.assertEqual(got[1], "/c/real" if got[0] else None)
                return got[0]
        yes = {"hasTrustDialogAccepted": True}
        self.assertTrue(trusted("C:/Users/x/P", {"C:/Users/X/p": yes}))
        self.assertTrue(trusted("C:/Users/x/P/q", {"C:\\Users\\x\\p": yes}))
        for folder, projects in (("C:/w/pp", {"C:/w/p": yes}), ("C:/w", {"C:/w/p": yes}), ("C:/w/p/../q", {"C:/w/p": yes}),
                                 ("C:/w", {"C:/w": {"hasTrustDialogAccepted": "yes"}}), ("C:/w", {"C:/w": 1}),
                                 ("C:/Users/x", {"C:/w": yes}),      # its home folder too
                                 ("", {"C:/": yes}), ("C:/w", "[]"), ("C:/w", "nonsense"), ("C:/w", {"": yes})):
            self.assertFalse(trusted(folder, projects), (folder, projects))
        self.assertFalse(trusted("C:/w", {"C:/w": yes}, rc=1))
        with mock.patch.object(B, "_ssh_invoke", side_effect=OSError):
            self.assertFalse(B._chat_folder("ssh:home1", "/c/w", "/c/d")[0])

    def test_asked_even_without_confirmations(self):
        for trusted in (True, False):
            _, pane, _ = self.start(trusted=trusted, skip_permissions=True)
            self.assertIn("--dangerously-skip-permissions", pane)
            self.assertEqual("--setting-sources" in pane, not trusted)

    def test_a_resumed_one_stays_the_kind_it_was_and_can_be_switched(self):
        conv = "0f0e0d0c-0000-4000-8000-000000000000"
        for was, asked, want in ((True, None, True), (False, None, False), (False, True, True)):
            self.metas[SID].update(stopped=True, claude_session_id=conv, cwd="/c/w", home_reg="r", skip_permissions=False)
            B.SSH_MACHINES["home1"]["reg"] = "r"
            self.chats = {SID} if was else set()
            with mock.patch.object(B, "resolve_ssh_resume_id", lambda *a, **k: conv), \
                    mock.patch.object(B, "resolve_ssh_workdir", lambda m, c: c), mock.patch.object(B, "_redact_pending_apply", lambda *a: None), \
                    mock.patch.object(B, "_quiesce_session", lambda s: True), mock.patch.object(B, "_reset_for_resume", lambda *a: None), \
                    mock.patch.object(B, "chat_record_remove", self.chats.discard), \
                    mock.patch.object(B, "_ssh_invoke", lambda *a, **k: subprocess.CompletedProcess([], 0, "", "")):
                meta, _, _ = self.start(chat=asked, replace_session=SID, resume=conv, cwd="/c/w")
            self.assertEqual(meta["chat"], want, (was, asked))


class Reads(Base):
    """chat.out: only once the owner's window was seen open and is open still; only these lines; at a pace."""

    def tail(self, data, seconds=1.0, may=True):
        took, spawned, procs = [], [], []

        def spawn(machine, cmd, timeout, **kw):
            spawned.append(getattr(B._HOME_OP, "name", None))
            p = subprocess.Popen(["cat"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            threading.Thread(target=lambda: (p.stdin.write(data), p.stdin.close()), daemon=True).start()
            procs.append(p)
            return "t", p

        def line(sid, obj, st):
            took.append((obj, getattr(B._HOME_OP, "name", None)))
            if obj.get("boom"):
                raise KeyError("x")
        if may:
            B._home_chat_window[SID] = "g1"
        with mock.patch.object(B, "_keys_ssh_spawn_remote", spawn), mock.patch.object(B, "_chat_line", line), \
                mock.patch.object(B, "_keys_ssh_process_finish", lambda *a: True), \
                mock.patch.object(B, "_window_still_authorized", lambda tier, g: may and (tier, g) == ("host", "g1")):
            t = threading.Thread(target=B._tail_chat_ssh, args=(SID,), daemon=True)
            t.start()
            time.sleep(seconds)
            self.metas[SID]["stopped"] = True
            t.join(10)
            self.assertFalse(t.is_alive())
        for p in procs:
            p.stdout.close()
        return took, spawned

    def test_not_started_while_the_window_is_closed(self):
        B._home_chat_window[SID] = "g1"
        self.assertEqual(self.tail(b'{"type":"result"}\n', may=False), ([], []))
        self.assertEqual(B._home_chat_window, {})
        self.metas[SID]["stopped"] = False
        took, spawned = self.tail(b'{"type":"result"}\n')
        self.assertEqual(([o["type"] for o, _ in took], spawned), (["result"], ["log"]))

    def test_the_owners_request_with_the_window_lets_it_start(self):
        B._REQ.window_generation = "g2"
        with mock.patch.object(B, "require_unlock_if_outside_sandbox", lambda *a, **k: "g2"):
            for sid in (SID, OTHER):
                self.assertIsNone(B.resolve_session_access(sid, None)[1])
            self.assertEqual(B._home_chat_window, {SID: "g2"})
        B._home_chat_window.clear()
        with mock.patch.object(B, "require_unlock_if_outside_sandbox", mock.Mock(side_effect=B.UnlockRequired("x", tier="host"))):
            self.assertIsNotNone(B.resolve_session_access(SID, None)[1])
        self.assertEqual(B._home_chat_window, {})

    def test_only_the_lines_on_the_list(self):
        good = [CARD, {"type": "control_cancel_request", "request_id": "r1"}, {"type": "assistant", "message": {}},
                {"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "x"}}},
                {"type": "control_response", "response": {"request_id": "aiza-init"}}, {"type": "result"},
                {"type": "control_response", "response": {"request_id": "aiza-12"}}, {"type": "system", "subtype": "init"}]
        bad = [{"type": t} for t in ("win_message", "aiza_runtime_ready", "aiza_codex_usage", "aiza_relay_denied", "aiza_peer_notice",
                                     "aiza_filter_stop", "user", "talkto", None)]
        bad += [{"type": "stream_event", "event": "x"}, {"type": "control_request", "request": 1}, {"type": "system", "subtype": "hook"},
                *({"type": "control_response", "response": {"request_id": r}} for r in
                  ("aiza-runtime-1", "aiza-root-control-1", "aiza-display-1", "aiza-usage-1", "aiza-model-1", 1))]
        data = b"".join(json.dumps(x).encode() + b"\n" for x in [*bad, {"type": "result", "boom": 1}, *good])
        took, _ = self.tail(data)
        self.assertEqual([o for o, _ in took], [{"type": "result", "boom": 1}, *good])
        self.assertEqual({op for _, op in took}, {None})        # what a line does has no pass of the reader's

    def test_a_long_line_and_a_long_answer_are_cut(self):
        took, _ = self.tail(b'{"type":"result","x":"' + b"y" * (B.CHAT_LINE_MAX + 10) + b'"}\n{"type":"result"}\n')
        self.assertEqual([o for o, _ in took], [{"type": "result"}])
        delta = {"type": "stream_event", "event": {"type": "content_block_delta", "delta": {}}}
        self.assertTrue(B._home_chat_line(delta, {}))
        self.assertFalse(B._home_chat_line(delta, {"live": "x" * B.HOME_LIVE_MAX}))

    def test_a_flood_is_read_at_a_pace(self):
        with mock.patch.object(B, "HOME_READ_BYTES", 1000):
            took, _ = self.tail(b'{"type":"result"}\n' * 2000, seconds=1.5)
        self.assertTrue(50 < len(took) < 250, len(took))


class Writes(Base):
    def test_words_and_answers_need_the_window(self):
        with mock.patch.object(B, "ssh_reachable_or_wake", lambda m: True):
            with self.assertRaises(B.ChatNotSent):
                B.chat_write(SID, {"type": "user"})
            self.assertFalse(B._chat_reply(SID, "r1", {"behavior": "allow", "updatedInput": {}}))
            self.assertFalse(B._chat_reply(SID, "r1", {"behavior": "deny", "message": "x"}))
            self.assertEqual(self.sent, [])
            self.assertTrue(B._chat_refuse(SID, "r1", "no"))
        (argv, kw), = self.sent
        self.assertEqual(json.loads(kw["input"])["response"]["response"], {"behavior": "deny", "message": "no"})

    def test_a_request_that_gets_no_card_is_refused(self):
        with mock.patch.object(B, "ssh_reachable_or_wake", lambda m: True):
            B.chat_card(SID, dict(CARD, request=dict(CARD["request"], input="x")))
            B._chat_line(SID, {"type": "control_request", "request_id": "r2", "request": {"subtype": "hook_callback"}}, {})
        said = [json.loads(kw["input"])["response"] for _, kw in self.sent]
        self.assertEqual(said[0]["response"]["behavior"], "deny")
        self.assertEqual(said[1]["subtype"], "error")

    def test_a_card_waits_and_nothing_goes_back(self):
        cards = []
        with mock.patch.object(B, "ask_hook", lambda *a, **k: cards.append((a, k))):
            B.chat_card(SID, CARD)
        self.assertEqual((len(cards), self.sent), (1, []))
        ask_id = cards[0][0][2]
        with mock.patch.object(B, "ssh_reachable_or_wake", lambda m: True):
            with self.assertRaises(LookupError):
                B.chat_answer(SID, ask_id, {"behavior": "allow"})       # not from the owner's page
        self.assertEqual(self.sent, [])

    def test_this_hosts_pass_is_not_sent_out(self):
        got = []
        B._REQ.window_generation = "secret"
        with mock.patch.object(B, "_chat_write_ssh", lambda sid, ssh, data: got.append(data)):
            B.chat_write(SID, {"type": "user", "unlock_generation": "secret", "unlock_generation_source": "secret"})
        self.assertEqual(json.loads(got[0]), {"type": "user"})


class Scripts(unittest.TestCase):
    ME = "S-1-5-21-1-2-3-1001"

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home, bin_ = self.tmp / "home", self.tmp / "bin"
        self.home.mkdir()
        sys32 = self.tmp / "Windows" / "System32"
        for d in (bin_, sys32):
            d.mkdir(parents=True)
        for path, text in {bin_ / "uname": "echo MSYS_NT-10.0", bin_ / "cygpath": 'echo "$2"', bin_ / "icacls": 'cat "$ACL_TEXT"',
                           sys32 / "whoami.exe": f'printf \'"pc\\\\x","{self.ME}"\\r\\n\'',
                           sys32 / "icacls.exe": '[ "$2" = /save ] && printf ".aiza-chat\\r\\n%s\\r\\n" "$SDDL" | iconv -t UTF-16LE > "$3"'}.items():
            path.write_text("#!/bin/bash\n" + text + "\n")
            path.chmod(0o755)
        self.text = self.tmp / "acl"
        self.text.write_text("")
        self.env = {**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home), "PATH": f"{bin_}:{os.environ['PATH']}",
                    "SYSTEMROOT": str(self.tmp / "Windows"), "ACL_TEXT": str(self.text), "USERNAME": "x",
                    "SDDL": f"D:AI(A;OICIID;FA;;;SY)(A;OICIID;FA;;;BA)(A;OICIID;FA;;;{self.ME})"}

    def run_it(self, *cmd, **env):
        return subprocess.run(["bash", "-c", B.HOME_CHAT_RUN, "aiza-chat", SID, *cmd], env={**self.env, **env},
                              capture_output=True, text=True, timeout=30)

    def test_it_ends_with_claude_and_says_why(self):
        r = self.run_it("bash", "-c", "read -r l; echo \"$l\"; echo WHY >&2; exit 7")
        self.assertEqual((r.returncode, r.stdout.strip()), (7, "WHY"))
        d = self.home / ".aiza-chat" / SID
        self.assertIn("aiza-init", (d / "chat.out").read_text())
        self.assertFalse((d / "run").exists())
        self.assertEqual(self.run_it("true").stdout, "")

    def test_only_a_place_no_one_else_reaches(self):
        ok = self.env["SDDL"]
        for bad in ("", "D:NO_ACCESS_CONTROL", ok + "(A;;FA;;;BU)", ok + "(A;;FR;;;S-1-5-21-1-2-3-1002)", ok + "(A;;FA;;;WD)",
                    "D:(A;;FA;;;SY)(A;;FA;;;BA)", ok + "(A;;FA", ok + "(A;;FA;;;LA)"):
            r = self.run_it("true", SDDL=bad)
            self.assertEqual(r.returncode, 3, bad)
            self.assertIn("始めませんでした", r.stdout)
            self.assertFalse((self.home / ".aiza-chat" / SID).exists())
        self.assertEqual(list((self.home / ".aiza-chat").iterdir()), [])
        # what icacls prints is enough by itself, as on the lab's machines
        self.text.write_text(f"{self.home}/.aiza-chat NT AUTHORITY\\SYSTEM:(F)\n   BUILTIN\\Administrators:(F)\n   PC\\x:(F)\n")
        self.assertEqual(self.run_it("true", SDDL="").returncode, 0)

    def test_what_is_over_goes_and_what_runs_stays(self):
        b = self.home / ".aiza-chat"
        for n in (SID, OTHER, "c" * 12, "not-one"):
            (b / n).mkdir(parents=True)
            (b / n / "chat.out").write_text("x")
        (self.tmp / "far").mkdir()
        (b / ("d" * 12)).symlink_to(self.tmp / "far")
        r = subprocess.run(["bash", "-c", B.HOME_CHAT_SWEEP, "aiza-chat", SID, OTHER], env=self.env, timeout=20)
        self.assertEqual(r.returncode, 0)
        self.assertEqual({p.name for p in b.iterdir()}, {SID, OTHER, "not-one", "d" * 12})
        self.assertTrue((self.tmp / "far").exists())
        subprocess.run(["bash", "-c", B.HOME_CHAT_CLEAR], env=self.env, timeout=20)
        self.assertFalse(b.exists())
        self.assertTrue((self.tmp / "far").exists())


if __name__ == "__main__":
    unittest.main()
