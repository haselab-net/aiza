"""自宅の PC (the deployment notes): a kind of its own, reached only inside its owner's own browser request with
the passkey window open, or by the few reads that are named (HOME_OPS).

    python3 -m unittest discover -s tests -p 'test_home_gate.py' -v
"""
import base64
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from test_shared_search import B

HOME = {"home": True, "active": True, "drives": True, "tmux": "/usr/bin/tmux", "bash": "/usr/bin/bash",
        "claude": "/c/x/claude", "tmux_socket": "aiza-home"}
SHARED = {"drives": True, "tmux": "/usr/bin/tmux", "bash": "/usr/bin/bash", "claude": "/c/x/claude"}
OK = lambda argv, *a, **k: subprocess.CompletedProcess(argv, 0, "", "")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sent = []
        presets = dict(B.TMUX_PRESETS)
        for m in ("home1", "shared"):
            presets[f"claude-tui-{m}"] = {"command": ["/c/x/claude"], "location": f"ssh:{m}", "width": 100}
            presets[f"shell-{m}"] = {"command": ["/usr/bin/bash"], "location": f"ssh:{m}"}

        def run(argv, timeout, **kw):
            self.sent.append((argv, kw))
            return subprocess.CompletedProcess(argv, 0, "" if kw.get("text") else b"", "" if kw.get("text") else b"")

        self.metas = {}
        self.put("a" * 12, "ssh:home1")
        self.put("b" * 12, "ssh:shared")
        self.put("c" * 12, "container", "claude-tui")
        for name, value in {
            "SSH_MACHINES": {"home1": dict(HOME), "shared": dict(SHARED)},
            "TMUX_PRESETS": presets,
            "CLAUDE_TUI_PRESETS": B.CLAUDE_TUI_PRESETS | {"claude-tui-home1", "claude-tui-shared"},
            "PRESETS": {**B.PRESETS, **presets},
            "HOST_SESSIONS_DIR": self.root,
            "session_roots": lambda: [self.root],
            "load_meta": lambda sid: json.loads(json.dumps(self.metas[sid])) if sid in self.metas else None,
            "_ssh_subprocess_run": run,
            "ssh_control_path": lambda live=False: "none",
        }.items():
            p = mock.patch.object(B, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.request)

    def put(self, sid, loc, preset=None, **kw):
        self.metas[sid] = {"id": sid, "tmux_location": loc, "label": "ひみつの名前",
                           "preset": preset or f"claude-tui-{loc[4:]}", "cwd": "/x", **kw}
        (self.root / sid).mkdir(exist_ok=True)

    def request(self, key=None, proxy=False):
        for k in ("unlock_key", "root_cli", "win_proxy", "window_generation", "share_waived", "spawn_exempt",
                  "talkto_relay", "idle_stop", "ext_unlock_exempt"):
            if hasattr(B._REQ, k):
                delattr(B._REQ, k)
        if key:
            B._REQ.unlock_key, B._REQ.win_proxy = key, proxy

    def window(self, is_open=True):
        p = mock.patch.object(B, "_unlock_window_snapshot",
                              lambda tier: {"tier": tier, "generation": "g"} if is_open else None)
        p.start()
        self.addCleanup(p.stop)


class Gate2(Base):
    def test_an_unnamed_ssh_is_refused(self):
        r = B._ssh_run("home1", ["rm", "-rf", "x"])
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.sent, [])
        B._ssh_run("shared", ["true"])
        self.assertEqual(len(self.sent), 1)

    def test_the_owners_window_lets_it_through_and_only_while_open(self):
        self.request("key")
        self.window(False)
        self.assertNotEqual(B._ssh_run("home1", ["true"]).returncode, 0)
        self.window(True)
        self.assertEqual(B._ssh_run("home1", ["true"]).returncode, 0)
        self.request("key", proxy=True)             # on someone's behalf, or by a tool
        self.assertNotEqual(B._ssh_run("home1", ["true"]).returncode, 0)
        self.assertEqual(len(self.sent), 1)

    def test_a_thread_of_the_request_does_not_inherit_it(self):
        self.request("key")
        self.window(True)
        got = []
        t = threading.Thread(target=lambda: got.append(B._ssh_run("home1", ["true"]).returncode))
        t.start()
        t.join()
        self.assertNotEqual(got, [0])

    def test_a_question_about_the_screen_goes_over_ssh_not_the_agent(self):
        """The agent there has no resident client: MSYS2 would take the braces out of its "#{...}" (2026-12-25)."""
        asked = []
        agent = mock.Mock()
        agent.request.side_effect = lambda op, **kw: asked.append(op) or {"rc": 0, "stdout": "x\n"}
        q = ["display-message", "-p", "#{pane_current_command}|#{pane_current_path}"]
        with mock.patch.object(B, "_ssh_agent", lambda m: agent):
            B.tmux_query("ssh:home1", q)
            self.assertEqual(asked, [])
            self.assertIn("'#{pane_current_command}|#{pane_current_path}'", self.sent[-1][0][-1])
            B.tmux_query("ssh:shared", q)
            self.assertEqual(asked, ["tmux"])
            B.SSH_MACHINES["home1"]["agent_script"] = "/usr/bin/script"
            B.tmux_query("ssh:home1", q)
            self.assertEqual(asked, ["tmux", "tmux"])

    def test_named_reads_go_without_a_window(self):
        self.assertTrue(B._ssh_reachable_probe("home1"))
        B.tmux_query("ssh:home1", ["capture-pane", "-p", "-t", "x", ";", "display-message", "-p", "#{pane_dead}"])
        B._ssh_list_jsonl("home1", "key")
        B._ssh_take_talkto("home1", "a" * 12)
        self.assertEqual(len(self.sent), 4)
        with B._ssh_reachable_cache_lock:
            B._ssh_reachable_cache.pop("home1", None)

    def test_a_write_in_tmux_is_no_read(self):
        for args in (["kill-session", "-t", "x"], ["send-keys", "-t", "x", "ls"],
                     ["capture-pane", "-p", ";", "kill-server"], ["capture-pane", "-p;", "kill-server"],
                     ["display-message", "-p", "#(id)"], ["run-shell", "id"], [], [";"]):
            with self.subTest(args):
                self.assertFalse(B._home_tmux_read(args))
                self.assertNotEqual(B.tmux_query("ssh:home1", args).returncode, 0)
                self.assertNotEqual(B.tmux_exec("ssh:home1", args).returncode, 0)
        self.assertEqual(self.sent, [])

    def test_not_active_is_never_reached(self):
        self.request("key")
        self.window(True)
        for active in (False, None, "active"):
            B.SSH_MACHINES["home1"]["active"] = active
            self.assertNotEqual(B._ssh_run("home1", ["true"]).returncode, 0)
            self.assertFalse(B.ssh_reachable("home1"))
        self.assertEqual(self.sent, [])

    def test_the_agent_and_a_copy(self):
        B.SSH_MACHINES["home1"]["agent_python"] = "/usr/bin/python3"
        agent = B.SshAgent("home1")
        with mock.patch.object(agent, "_start", side_effect=OSError("started")) as start:
            for op, f in (("tmux", {"args": ["kill-server"]}), ("run", {}), ("tmux", {})):
                with self.assertRaises(B.SshAgentUnavailable):
                    agent.request(op, **f)
            start.assert_not_called()
            with self.assertRaises(B.SshAgentUnavailable):
                agent.request("tmux", args=["list-sessions"])
            start.assert_called_once()
        with self.assertRaises(RuntimeError):
            with mock.patch.object(B, "_ssh_run", OK):
                B.save_inbox_attachment("a" * 12, self.metas["a" * 12], "f.txt", b"x")
        with self.assertRaises(B.HomeRefused):
            B.login_pty_argv({"location": "ssh:home1", "command": ["claude", "auth", "login"]})
        self.assertEqual(self.sent, [])


class Gate1(Base):
    def test_every_exemption_is_off(self):
        calls = []
        with mock.patch.object(B, "_require_unlock_touch", lambda loc: calls.append(loc) or "g"):
            for flag in ("share_waived", "spawn_exempt", "talkto_relay", "idle_stop", "ext_unlock_exempt", "root_cli"):
                self.request()
                setattr(B._REQ, flag, True)
                with self.assertRaises(B.UnlockRequired) as e:
                    B.require_unlock_if_outside_sandbox("ssh:home1")
                self.assertEqual(e.exception.tier, "host")
            self.request("key", proxy=True)
            with self.assertRaises(B.UnlockRequired):
                B.require_unlock_if_outside_sandbox("ssh:home1")
            self.request("key")
            B.require_unlock_if_outside_sandbox("ssh:home1")
            self.request()
            B.require_unlock_if_outside_sandbox("ssh:shared")
        self.assertEqual(calls, ["ssh:home1"])

    def test_reading_the_session_needs_the_window(self):
        self.assertEqual(B.session_unlock_location(self.metas["a" * 12], "a" * 12), "ssh:home1")
        self.assertIsNone(B.session_unlock_location(self.metas["b" * 12], "b" * 12))
        del B.SSH_MACHINES["home1"]           # no longer set up: still nobody else's machine
        self.assertTrue(B._location_requires_unlock("ssh:home1"))
        self.assertEqual(B.session_kind(self.metas["a" * 12]), "home")

    def test_an_answer_to_a_card_needs_the_window_at_the_last_moment(self):
        sent = []
        with mock.patch.object(B, "ask_remote_answer", lambda *a: sent.append(a)), \
                mock.patch.object(B, "_ask_find", lambda *a: {}), \
                mock.patch.object(B, "_ask_host_card", lambda *a: {"kind": "permission", "tool": "Bash"}), \
                mock.patch.object(B, "_ask_run_gone", lambda *a: False), \
                mock.patch.object(B, "_ask_store_load", lambda *a, **k: {}), \
                mock.patch.object(B, "_ask_store_put", lambda *a, **k: None), \
                mock.patch.object(B, "_ask_sent_text", lambda *a: None), \
                mock.patch.object(B, "ask_close", lambda *a, **k: None), \
                mock.patch.object(B, "set_task", lambda *a, **k: None), \
                mock.patch.object(B, "_require_unlock_touch", lambda loc: "g"):
            self.request("key")
            for still, is_open in ((False, True), (True, False), (True, True)):
                self.window(is_open)
                with mock.patch.object(B, "_window_still_authorized", lambda tier, g: still):
                    go = lambda: B._ask_answer_locked("a" * 12, "i" * 12, {"behavior": "allow"}, {}, False, None)
                    if still and is_open:
                        go()
                    else:
                        with self.assertRaises(LookupError):
                            go()
        self.assertEqual(len(sent), 1)

    def test_stop_later_stops_now(self):
        stopped = []
        with mock.patch.object(B, "stop_session", stopped.append):
            B.stop_later("a" * 12)
        self.assertEqual(stopped, ["a" * 12])
        self.assertNotIn("a" * 12, B._stop_later)


class Takes(Base):
    """A1, through the watcher's own branch."""

    def watch(self, sid, machine, items):
        class Stop(Exception):
            pass
        did, polls = [], iter([items])

        def take(m, s):
            try:
                return next(polls)
            except StopIteration:
                raise Stop
        note = lambda name: (lambda *a, **k: did.append((name, a)))
        with contextlib.ExitStack() as st:
            for name, v in {"_ssh_take_talkto": take, "conv_report": note("conv"), "ask_remote_hook": note("ask"),
                            "ask_close": note("ask_done"), "task_hook": note("task"),
                            "link_list_from_session": note("list"), "_relay_to_partner": note("talkto"),
                            "_ssh_put_talkto_status": note("status"), "SSH_TALKTO_POLL_INTERVAL": -1,
                            "TMUX_POLL_INTERVAL": 0, "append_event": lambda *a, **k: {},
                            "_scan_outbox_for_attachments": lambda *a, **k: None,
                            "_poll_talkto_file": lambda s, p, o: o,
                            "tmux_query": lambda *a, **k: (_ for _ in ()).throw(Stop())}.items():
                st.enter_context(mock.patch.object(B, name, v))
            try:
                B._watch_tmux_session(sid)
            except Stop:
                pass
        return did

    ITEMS = [("i1", ("conv", {})), ("i2", ("ask_remote", {})), ("i3", ("ask_done", {"ask_id": "x", "how": "y"})),
             ("i4", ("task", {})), ("i5", ("list", None)), ("i6", "ほかのチャットへ"), ("i7", ("spawn", {})),
             ("i8", {"board": 1}), (None, "番号なし")]

    def test_only_the_hooks_words_are_taken(self):
        did = self.watch("a" * 12, "home1", self.ITEMS)
        self.assertEqual([d[0] for d in did if d[0] != "status"], ["conv", "ask", "ask_done", "task"])
        said = [d[1] for d in did if d[0] == "status"]
        self.assertEqual([a[2] for a in said], ["i5", "i6", "i7", "i8"])
        self.assertEqual({a[3] for a in said}, {B.HOME_TALKTO_REFUSED})

    def test_a_shared_machine_as_before(self):
        did = [d[0] for d in self.watch("b" * 12, "shared", self.ITEMS)]
        self.assertIn("talkto", did)
        self.assertIn("list", did)

    def test_the_fixed_words_need_no_window_an_answer_does(self):
        B.home_take("home1", "a" * 12, "i6", "x")
        B._ssh_put_ask_status("home1", "a" * 12, {"id": "i", "status": "skip"})
        self.assertEqual(len(self.sent), 2)
        B._ssh_put_ask_status("home1", "a" * 12, {"id": "i", "status": "answer", "out": "", "sig": ""})
        self.assertEqual(len(self.sent), 2)


class Kinds(Base):
    """A2 / A3: what a home PC's chat is left out of."""
    H, S = "a" * 12, "b" * 12

    def test_kind(self):
        self.assertEqual(B.session_kind(self.metas[self.H]), "home")
        self.assertEqual(B.spawn_kind_of(self.H), "home")
        self.assertEqual(B.spawn_kind_of(self.S), "ssh")
        self.assertNotIn("home", B.tree_grow_kinds())
        self.assertNotIn("home", B.SHARED_FOLDER_PLACES)

    def test_nothing_is_written_there_by_itself(self):
        m = self.metas[self.H]
        B._nudge_write(m, self.H, "x")
        B._nudge_take_back(m, self.H)
        with mock.patch.object(B, "tree_worker", side_effect=AssertionError):
            B.tree_closed_note(self.H, m, {"closed": "n" + "0" * 12, "parent": "n" + "1" * 12})
        self.assertEqual(self.sent, [])

    def test_read_by_no_other_chat(self):
        with self.assertRaises(LookupError):
            B._sref_target("root", self.H, "tail")
        self.assertEqual(B.btw_place(self.H, self.metas[self.H])[0], "refuse")
        self.assertTrue(B.in_the_box(self.H, self.metas[self.H]))
        self.assertFalse(B.in_the_box(self.S, self.metas[self.S]))
        n = {"id": "n1", "links": {"session": self.H}, "session_owner": "me", "owner": "me"}
        self.assertEqual(B._issue_my_sessions(n, [n], "me"), [])

    def test_no_ties(self):
        for a, b in ((self.H, "c" * 12), ("c" * 12, self.H)):
            with self.assertRaises(ValueError):
                B.create_link(a, b)
        with self.assertRaises(ValueError):
            B._team_session_ok(self.H, "lead")
        B._no_ask_tie(self.metas[self.H], tree=True)       # its owner may put it on a branch
        self.assertEqual(B.spawn_from_session(self.H, {"op": "new"})[0], "denied")
        with self.assertRaises(ValueError) as e:
            B._spawn_target("ssh:home1")
        self.assertNotIn("home1", str(e.exception))
        self.assertEqual(B.desk_from_session(self.H, {"kind": "bug", "title": "t", "body": "b"})[0], "failed")

    def test_never_shared(self):
        m = dict(self.metas[self.H], shared_with=["bob", B.SHARE_EVERYONE], shared_read=["bob"])
        self.metas[self.H] = m
        for who in ("bob", "carol", B.SHARE_EVERYONE):
            self.assertIsNone(B.share_mode(m, who))
            self.assertIsNone(B.folder_share_mode(m, who))
        with self.assertRaises(ValueError):
            B._share_session(self.H, "bob")

    def test_not_in_the_lists_of_machines(self):
        self.assertEqual(B.board_machines(), ["shared"])
        with mock.patch.object(B, "ssh_reachable", lambda m, wait=True: True):
            self.assertEqual(B.reachable_ssh_machines(), ["shared"])
        self.assertNotIn("ssh:home1", B._claude_auth_scopes())
        with self.assertRaises(ValueError):
            B.adopt_session("work", "ssh:home1", "x")

    def test_the_tree_gets_the_ball_only(self):
        ball = {"kind": "person", "who": "me", "need": "check", "text": "ひみつ"}
        for req in ({"op": "ball", "session": self.H}, {"op": "update", "id": "n", "links": {"session": self.H}}):
            got = B._tree_home_bare(dict(req, ball=ball, session_label="ひみつ", session_kind="claude-tui-home1"))
            self.assertNotIn("ひみつ", json.dumps(got, ensure_ascii=False))
            self.assertNotIn("home1", json.dumps(got))
            self.assertEqual(got["ball"], {"kind": "person", "who": "me", "need": "check"})
        for op in ("join", "decide"):
            got = B._tree_home_bare({"op": op, "id": "n", "session": self.H, "how": "keep", "text": "ひみつ",
                                     "session_label": "ひみつ", "session_kind": "claude-tui-home1"})
            self.assertEqual(got, dict({"op": op, "id": "n", "session": self.H, "how": "keep"},
                                       **({"text": "ひみつ"} if op == "join" else {})))      # (the store takes no text at a join)
        same = {"op": "ball", "session": self.S, "ball": ball, "session_label": "x"}
        self.assertIs(B._tree_home_bare(same), same)

    def test_the_research_record_has_no_session(self):
        with mock.patch.object(B, "STATE_DIR", self.root), mock.patch.object(B, "RESEARCH_LOG", self.root / "r.jsonl"):
            B.research_log("x", self.H, node="n1", tool="Bash")
        self.assertEqual(set(json.loads((self.root / "r.jsonl").read_text())), {"ts", "kind"})


class Starts(Base):
    """B3 / B4: confirmations are the first value, and its own ~/.claude is not taken over."""

    def test_skip_only_when_chosen(self):
        s = B._start_skips
        self.assertFalse(s("claude-tui-home1", None))
        for v in ("true", 1, {}, False):
            self.assertFalse(s("claude-tui-home1", v))
        self.assertTrue(s("claude-tui-home1", True))
        self.assertTrue(s("claude-tui-shared", None))
        self.assertFalse(s("claude-tui-shared", False))
        self.assertFalse(s("claude-tui-home1", True, "a" * 12))         # its record does not say so
        self.metas["a" * 12]["skip_permissions"] = True
        self.assertTrue(s("claude-tui-home1", True, "a" * 12))
        self.assertFalse(s("claude-tui-home1", True, "f" * 12))         # nor one that is not there

    def start(self, **kw):
        ran = []

        def tmux(location, args, timeout=15):
            ran.append(args)
            return subprocess.CompletedProcess(args, 0, "", "")
        with contextlib.ExitStack() as st:
            for name, v in {"tmux_exec": tmux, "ssh_reachable_or_wake": lambda m: True, "list_sessions": lambda *a: [],
                            "require_unlock_if_outside_sandbox": lambda *a, **k: "g", "ensure_watcher": lambda s: None,
                            "ssh_prepare_claude_dir": lambda m, skip=True: ran.append(["prepare", skip]) or "/c/d",
                            "append_event": lambda *a, **k: {}, "save_meta": lambda sid, m: self.metas.__setitem__(sid, m),
                            "_accept_workspace_trust_if_shown": lambda *a, **k: ran.append(["trust"])}.items():
                st.enter_context(mock.patch.object(B, name, v))
            meta = B.create_session("claude-tui-home1", "x", **kw)
        return meta, ran

    def test_the_command_that_starts(self):
        meta, ran = self.start()
        pane = next(a for a in ran if a[0] == "respawn-pane")
        self.assertEqual(pane[pane.index("--permission-mode") + 1], "default")
        self.assertNotIn("--dangerously-skip-permissions", pane)
        self.assertIs(meta["skip_permissions"], False)
        self.assertIn(["prepare", False], ran)
        self.assertNotIn(["trust"], ran)
        meta, ran = self.start(skip_permissions=True)
        pane = next(a for a in ran if a[0] == "respawn-pane")
        self.assertIn("--dangerously-skip-permissions", pane)
        self.assertNotIn(["trust"], ran)

    def test_not_for_others_work(self):
        for kw in ({"issue": "o/r#1"}, {"desk": {}, "auto": True}, {"auto": True}, {"fork": "c" * 12}):
            with self.assertRaises(ValueError):
                self.start(**kw)

    def test_its_settings_are_its_own(self):
        cmds = []

        def invoke(machine, cmd, **kw):
            cmds.append((cmd, kw.get("input")))
            return subprocess.CompletedProcess([], 0, "/c/d\n@@aiza@@\n{}\n@@aiza@@\n@@aiza@@\n", "")
        with mock.patch.object(B, "_ssh_invoke", invoke):
            B.ssh_prepare_claude_dir("home1", skip=False)
            self.assertEqual(len(cmds), 1)
            self.assertNotIn("/.claude/", cmds[0][0])
            B.ssh_prepare_claude_dir("home1", skip=True)
            self.assertIn("skipDangerousModePermissionPrompt", cmds[-1][1])
            B.ssh_prepare_claude_dir("shared", skip=False)
            self.assertIn("/.claude/settings.json", cmds[-2][0])


class Limits(Base):
    """B7."""

    def test_a_command_is_cut(self):
        run = B._ssh_subprocess_run_capped
        t = time.time()
        with self.assertRaises(B.HomeRefused):
            run(["sh", "-c", "yes"], 20, 1 << 20)
        self.assertLess(time.time() - t, 10)
        r = run(["sh", "-c", "cat; printf 'e\\r\\n' >&2; exit 3"], 10, 1000, input="あ", text=True)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (3, "あ", "e\n"))
        with self.assertRaises(subprocess.TimeoutExpired):
            run(["sleep", "30"], 0.5, 1000)

    def test_it_is_used_for_a_home_pc_only(self):
        with B._home_op("probe"):
            B._ssh_run("home1", ["true"])
        B._ssh_run("shared", ["true"])
        self.assertEqual([k["max_bytes"] for _, k in self.sent], [B.HOME_MAX_BYTES, None])

    def test_the_agents_line(self):
        for flood in (True, False):
            agent = B.SshAgent("home1")
            code = ("import sys\nwhile 1: sys.stdout.write('x'*65536)" if flood else
                    "import json\nfor s in ('mine','other'): print(json.dumps({'ev':'changed','session':s}))")
            agent.last_signal["mine"] = 0
            proc = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
            with mock.patch.object(B, "HOME_MAX_BYTES", 1 << 20):
                agent._reader(proc)
            proc.wait(10)
            proc.stdout.close()
            self.assertEqual(set(agent.last_signal), {"mine"})
            self.assertEqual(agent.last_signal["mine"] > 0, not flood)

    def test_a_long_log_comes_in_parts_and_loses_nothing(self):
        text = bytes(range(256)) * 40
        log = self.root / "log"
        log.write_bytes(text)

        def invoke(machine, base, cmd, timeout=10, text=True):
            cmd = cmd.replace("$B/projects/k/" + "d" * 12 + ".jsonl", str(log))
            return subprocess.run(["sh", "-c", cmd], capture_output=True)
        with mock.patch.object(B, "_claude_dir_invoke", invoke), mock.patch.object(B, "HOME_READ_BYTES", 3000):
            f, got, offset = "d" * 12 + ".jsonl", b"", 0
            self.assertEqual(B._ssh_read_new("home1", "k", f, 0, peek=True), (b"", len(text)))
            for _ in range(10):
                chunk, size = B._ssh_read_new("home1", "k", f, offset)
                if size <= offset:
                    break
                got, offset = got + chunk, size
            self.assertEqual(got, text)
            self.assertEqual(B._ssh_read_new("shared", "k", f, 0), (text, len(text)))


if __name__ == "__main__":
    unittest.main()
