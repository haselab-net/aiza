"""What to run x where (2026-11-14): Claude/Codex/Shell in each of Dev,
Email, the host and root. The combinations with no preset of their own are
that place's shell with the program typed in (LAUNCH_PRESETS, meta.launch);
the Email shell is the Email box with no claude (mail-shell). The page's
KIND_PLACE table may only name presets the backend takes.

    python3 -m unittest discover -s tests -v
"""
import http.client
from http.server import ThreadingHTTPServer
import json
import os
import re
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
import unittest
from pathlib import Path
from unittest.mock import patch

from test_shared_search import B

ROOT = Path(__file__).resolve().parent.parent


# A resumed claude on the host or as root gets the hooks as --settings, since no
# wrapper function is in that pane (2026-12-01, the deployment notes)
SETTINGS = f"--settings {B.HOST_MANAGED_SETTINGS} " if os.path.exists(B.HOST_MANAGED_SETTINGS) else ""

class KindPlaceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "sessions").mkdir()
        self.mail = self.root / "mailbox"
        (self.mail / ".aiza").mkdir(parents=True)
        self.calls = []
        mailbox = {"dir": self.mail, "container_name": "mail", "label": "Email"}
        mail_shell = {"command": ["sandbox", "box", "mail", str(self.mail)], "location": "host", "width": 100}
        stubs = {
            "STATE_DIR": self.root / "state",
            "SESSIONS_DIR": self.root / "sessions",
            "HOST_SESSIONS_DIR": self.root / "sessions",
            "MAIL_SESSIONS_DIR": self.mail / ".aiza",
            "session_roots": lambda: [self.root / "sessions", self.mail / ".aiza"],
            "MAILBOX": mailbox,
            "REDACT_PENDING_DIR": self.root / "redact" / "pending",
            "TMUX_PRESETS": {**B.TMUX_PRESETS, "mail-shell": mail_shell},
            "PRESETS": {**B.PRESETS, "mail-shell": mail_shell},
            "MAIL_TREE_PRESETS": {"mail-tui", "mail-shell"},
            "LAUNCH_PRESETS": dict(B.LAUNCH_PRESETS),
            "resolve_host_workdir": lambda cwd: None,
            "resolve_root_workdir": lambda cwd: None,
            "resolve_mail_workdir": lambda cwd: None,
            "root_shell_allowed": lambda: True,
            "tmux_exec": lambda loc, args, **kw: self.calls.append((loc, args)) or subprocess.CompletedProcess(args, 0, "", ""),
            "tag_tmux_owner": lambda loc, sid: None,
            "ensure_watcher": lambda sid: None,
            "_accept_workspace_trust_if_shown": lambda loc, sid, **kw: None,
            "mark_claude_onboarded": lambda home: None,
            "allow_claude_skip_prompt": lambda home: None,
            "_unlockd_call": lambda verb, **f: {"ok": True, "unlocked": True, "tier": "root", "generation": "a" * 48},
        }
        self.saved = {k: getattr(B, k) for k in stubs}
        for k, v in stubs.items():
            setattr(B, k, v)

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(B, k, v)
        self.tmp.cleanup()

    def typed(self):
        return [a[a.index("-t") + 2] for _, a in self.calls if a[0] == "send-keys" and "Enter" in a]

    def rule(self, meta):
        # a resumed claude typed with no wrapper function gets the rule as its system prompt (test_rule_flag)
        return f"--append-system-prompt-file '{B.session_dir(meta['id']) / 'aiza_rule.txt'}'"

    def respawned(self):
        loc, a = next((loc, a) for loc, a in self.calls if a[0] == "respawn-pane")
        return loc, a[a.index("--") + 1:]

    def test_claude_on_the_host_is_the_host_shell_with_claude_typed_in(self):
        meta = B.create_session("claude-host", "x")
        self.assertEqual((meta["preset"], meta["tmux_location"], meta["launch"]), ("host-shell", "host", "claude"))
        self.assertTrue(meta["claude_session_id"])           # pre-assigned, picked up by the wrapper
        typed = self.typed()
        self.assertTrue(typed[0].startswith("claude() {"))   # the wrapper first
        self.assertEqual(typed[-1], B.chat_shell_line("claude --dangerously-skip-permissions"))

    @patch.object(B, "_chat_folder", lambda *a: (True, None))     # test_chat_trust has the other case
    def test_permission_checkbox_off(self):
        B.create_session("claude-host", "x", skip_permissions=False)
        self.assertEqual(self.typed()[-1], B.chat_shell_line("claude"))
        self.calls.clear()
        B.create_session("codex-host", "x", skip_permissions=False)
        self.assertEqual(self.typed()[-1], B.chat_shell_line(B.CODEX_CHAT_BIN, flags=False))

    def test_claude_as_root_never_skips_permissions(self):
        # Claude refuses the flag as root: asked for or not, it is not typed.
        # It runs in Auto mode (2026-11-24, the user), what it asks as a card.
        meta = B.create_session("claude-root", "x", skip_permissions=True)
        self.assertEqual(self.typed()[-1], B.chat_root_line("claude --permission-mode auto", meta["id"], True))
        self.assertFalse(meta["skip_permissions"])
        # Resumed (the page asks with the old value or the default): still not.
        conv = meta["claude_session_id"]
        meta["stopped"] = True
        B.save_meta(meta["id"], meta)
        self.calls.clear()
        saved = (B.find_transcript_cwd, B.list_sessions)
        B.find_transcript_cwd = lambda loc, cid: str(self.root)
        B.list_sessions = lambda on_behalf_of=None: []
        try:
            B.create_session("root-shell", None, resume=conv, replace_session=meta["id"], skip_permissions=True)
        finally:
            B.find_transcript_cwd, B.list_sessions = saved
        self.assertEqual(self.typed()[-1], B.chat_root_line(f"AIZA_RULE_SYS=1 claude {SETTINGS}--resume '{conv}' {self.rule(meta)} --permission-mode auto", meta["id"], False))

    def attach_codex(self, preset):
        with patch.object(B, "_register_root_codex_tui_run", return_value=None):
            old = B.create_session(preset, "x")
        self.assertTrue(old["chat"])
        sid = old["id"]
        conv = "019a0000-0000-7000-8000-000000000000"
        (B.session_dir(sid) / "codex-active.json").write_text(json.dumps({"session_id": conv}))
        old["stopped"] = True
        B.save_meta(sid, old)
        self.calls.clear()
        with patch.object(B, "list_sessions", return_value=[]), patch.object(B, "spawn_kind_of", return_value="devbox" if preset == "codex-tui" else "root"):
            result = B.chat_switch(sid, "tui")
        self.assertFalse(result["chat"])
        return result

    def test_root_codex_observer_gets_the_same_sandbox_and_approval_flags(self):
        import runpy
        import shlex
        observer = ROOT / "bin/aiza-codex-root-observe"
        with patch.object(B, "_register_root_codex_tui_run", return_value={"generation": "a" * 48}):
            meta = self.attach_codex("codex-root")
        argv = shlex.split(self.typed()[-1])
        self.assertEqual(argv[0], B.CODEX_ROOT_OBSERVER)
        sid, _, command = runpy.run_path(str(observer))["parse_args"](argv[1:])
        self.assertEqual(sid, meta["id"])
        self.assertEqual(command, ["/usr/local/bin/codex", "resume", "019a0000-0000-7000-8000-000000000000", "--no-daemon", "--sandbox",
                                   "workspace-write", "--ask-for-approval", "on-request"])

    def test_codex_as_root_never_skips_approvals(self):
        # 2026-11-24, the user.
        meta = B.create_session("codex-root", "x", skip_permissions=True)
        self.assertEqual((meta["preset"], meta["tmux_location"], meta["launch"]), ("root-shell", "root", "codex"))
        self.assertEqual(self.typed()[-1], B.codex_chat_line(meta["id"], "root-shell", None, False))
        self.assertNotIn("--bypass", self.typed()[-1])
        self.assertFalse(meta["skip_permissions"])

    # Codex 0.171.0's TUI runs the conversation in a shared per-user
    # background server unless told otherwise. That server is started by the
    # first TUI and keeps *its* environment, so a second session's rollout
    # (and its hooks) carry the first session's AIZA_TALKTO, and the rollout
    # says source "vscode", which the relay hook refuses: the second
    # session's chat stayed empty. Every Codex aiza starts runs its own.
    def test_codex_tui_runs_without_the_shared_daemon(self):
        with patch.object(B, "HOST_SESSIONS_DIR", self.root / "separate-host"):
            meta = self.attach_codex("codex-tui")
        _, cmd = self.respawned()
        at = cmd.index("codex")
        self.assertIn("--no-daemon", cmd[at:])
        self.assertTrue(meta["id"])

    def test_codex_resume_runs_without_the_shared_daemon(self):
        old = B.create_session("codex-host", "x")
        conv = "019a0000-0000-7000-8000-000000000000"
        (B.session_dir(old["id"]) / "codex-active.json").write_text(json.dumps({"session_id": conv}))
        old["stopped"] = True
        B.save_meta(old["id"], old)
        self.calls.clear()
        saved = B.list_sessions
        B.list_sessions = lambda on_behalf_of=None: []
        try:
            meta = B.create_session("host-shell", None, resume=conv, replace_session=old["id"])
        finally:
            B.list_sessions = saved
        self.assertEqual(meta["launch"], "codex")
        self.assertEqual(self.typed()[-1],
                         B.codex_chat_line(meta["id"], "host-shell", conv, True))

    def test_email_shell_is_the_box_without_claude_in_the_email_tree(self):
        meta = B.create_session("mail-shell", "x")
        self.assertEqual((meta["preset"], meta["tmux_location"], meta["launch"]), ("mail-shell", "host", None))
        self.assertTrue((self.mail / ".aiza" / meta["id"] / "meta.json").is_file())
        loc, cmd = self.respawned()
        at = cmd.index("sandbox")
        self.assertEqual(cmd[at:], ["sandbox", "--aiza-session", meta["id"], "box", "mail", str(self.mail)])
        self.assertNotIn("--claude", cmd)
        # The Email box's shell: never co-working (it holds the mail
        # credentials; only the box's Claude may be co-worked), never everyone.
        self.assertNotEqual(B.share_mode({**meta, "shared_with": ["bob"]}, "bob"), "write")
        with self.assertRaises(ValueError):
            B.share_session(meta["id"], "bob", "write")

    def test_no_codex_in_the_email_box_until_ready(self):
        # Not ready (no codex-mail): refused, also by hand.
        with self.assertRaises(ValueError):
            B.create_session("codex-mail", "x")

    def test_codex_in_the_email_box_when_ready_goes_through_its_launcher(self):
        B.LAUNCH_PRESETS["codex-mail"] = ("mail-shell", "codex")
        try:
            meta = B.create_session("codex-mail", "x", skip_permissions=True)
        finally:
            del B.LAUNCH_PRESETS["codex-mail"]
        self.assertEqual((meta["preset"], meta["launch"]), ("mail-shell", "codex"))
        line = self.typed()[-1]
        self.assertTrue(line.startswith(B.CODEX_MAILBOX_LAUNCHER + " --cd "), line)
        self.assertNotIn("dangerously", line)

    def test_box_resume_cannot_carry_codex(self):
        # A stopped box shell whose meta says it ran Codex (an old codex-mail,
        # or written from inside the box): resuming it is refused.
        old = B.create_session("mail-shell", "x")
        old.update(stopped=True, launch="codex", codex_resume_id="019a0000-0000-7000-8000-000000000000")
        B.save_meta(old["id"], old)
        with self.assertRaises(ValueError):
            B.create_session("mail-shell", None, resume=old["codex_resume_id"], replace_session=old["id"])

    def make_ended_mail_codex(self):
        B.LAUNCH_PRESETS["codex-mail"] = ("mail-shell", "codex")
        old = B.create_session("codex-mail", "Existing Codex", skip_permissions=False)
        conv = "019a0000-0000-7000-8000-000000000000"
        sdir = B.session_dir(old["id"])
        (sdir / "codex-active.json").write_text(json.dumps({"session_id": conv}))
        old.update(stopped=True, ended_ts=1, shared_with=["test-collaborator"])
        B.save_meta(old["id"], old)
        rollout = self.mail / ".codex/sessions/2026/12/12" / f"rollout-synthetic-{conv}.jsonl"
        rollout.parent.mkdir(parents=True)
        rollout.write_text(json.dumps({"type": "session_meta", "payload": {"id": conv, "source": "cli"}}) + "\n")
        self.calls.clear()
        return old["id"], conv, sdir, rollout

    def test_mail_codex_new_link_after_stop_wakes_locked(self):
        sid, conv, sdir, _ = self.make_ended_mail_codex()
        old = B.load_meta(sid)
        old.pop("shared_with")
        B.save_meta(sid, old)
        origin = "aabbccddee00"
        B.session_dir(origin, preset="mail-shell").mkdir()
        B.save_meta(origin, {"id": origin, "preset": "mail-shell", "label": "Synthetic peer",
                             "tmux_location": "host", "stopped": True})
        with patch.multiple(B, _REQ=threading.local(), HOST_IS_SANDBOX=False,
                            LINKS_PATH=self.root / "direct-pairs.json",
                            _unlockd_call=lambda *a, **kw: {"ok": False},
                            list_host_tmux_sessions=lambda strict=False: set(),
                            _stopped_holder_of=lambda *a: None, list_sessions=lambda *a, **kw: []):
            self.assertIsNone(B._wake_for_talkto(sid, old, wake_origin=origin))
            self.assertFalse(self.calls)
            B.create_link(sid, origin)
            delivery = {}
            self.assertEqual(B._wake_for_talkto(sid, old, wake_origin=origin, delivery=delivery), sid)
            started = B.load_meta(sid)
            self.assertEqual(delivery["mail_run"], B._mail_run_token(sid, started, conv))
            self.assertEqual(B._mail_run_thread(sid, started), conv)
            line, = self.typed()
            self.assertTrue(line.startswith("exec " + B.CODEX_MAILBOX_LAUNCHER))
            self.assertTrue(line.endswith(" resume '" + conv + "'"))
            self.assertFalse(B.load_meta(sid)["stopped"])
            with self.assertRaises(B.UnlockRequired):
                B.send_message(sid, "locked draft")
            B._mail_codex_transition(sid, "stop")
            self.assertTrue(B.load_meta(sid)["stopped"])
            self.assertEqual(B._mail_codex_transition(sid, "resume"), sid)
            self.assertEqual(len(self.typed()), 2)

    def test_mail_codex_unlinked_during_wake_no_input(self):
        sid, conv, sdir, _ = self.make_ended_mail_codex()
        failed = []
        with patch.object(B, "_wait_prompt", return_value=True), patch.object(B, "_mail_codex_peer", return_value=False), \
                patch.object(B, "send_message") as send:
            B._send_when_ready_unlocked(sid, "test", "sender", origin="aabbccddee00", on_fail=failed.append)
            send.assert_not_called()
            self.assertEqual(len(failed), 1)

    def mail_running_fixture(self):
        sid, conv, sdir, _ = self.make_ended_mail_codex()
        meta = B.load_meta(sid)
        meta.pop("shared_with")
        meta.update(stopped=False, alive=True)
        B.save_meta(sid, meta)
        B._state_map_put(B._mail_runs_path(), sid, {"created_ts": meta["created_ts"], "thread": conv})
        self.mail_active(sdir, conv, 42, 101)
        return sid, conv, sdir, meta

    def mail_active(self, sdir, conv, pid, start):
        temp = sdir / "active-test.tmp"
        temp.write_text(json.dumps(dict(session_id=conv, active=True, pid=pid, starttime=start)))
        temp.replace(sdir / "codex-active.json")

    def test_mail_fresh_and_pre_upgrade_talkto_pin_live_process(self):
        B.LAUNCH_PRESETS["codex-mail"] = ("mail-shell", "codex")
        thread = "019a0000-0000-7000-8000-000000000001"
        origin = "aabbccddee00"
        with patch.multiple(B, _mail_codex_peer=lambda *a: True, _input_ready=lambda _: True,
                            _box_host_pid=lambda pid, _, starttime: pid+100,
                            _proc_starttime=lambda pid: {142: 101, 143: 102}.get(pid)), patch.object(B, "send_message") as send:
            for legacy in (False, True):
                meta = B.create_session("codex-mail", "fresh")
                sid = meta["id"]
                sdir = B.session_dir(sid)
                if legacy:
                    B._state_map_put(B._mail_runs_path(), sid, None)
                self.mail_active(sdir, thread, 42, 101)
                self.assertTrue(B.send_message_waking(sid, "one", talk_origin=origin))
                token = B._mail_run_for(sid, meta)
                self.mail_active(sdir, thread, 43, 102)
                self.assertFalse(B._mail_run_ready(sid, token, origin))
                with self.assertRaises(RuntimeError):
                    B.send_message_waking(sid, "two", talk_origin=origin)
            self.assertEqual(send.call_count, 2)

    def test_mail_talkto_unverified_run_reports_no_input(self):
        sid, conv, sdir, meta = self.mail_running_fixture()
        origin = "aabbccddee00"
        with patch.multiple(B, _mail_codex_peer=lambda *a: True, _wait_prompt=lambda *a: True,
                            _input_ready=lambda _: True, _box_host_pid=lambda *a, **kw: None), \
                patch.object(B, "send_message") as send:
            for first_input in (False, True):
                if first_input:
                    (sdir / "codex-active.json").unlink()
                failures = []
                self.assertFalse(B._send_when_ready_unlocked(
                    sid, "test", "peer", origin, on_fail=failures.append))
                self.assertEqual(len(failures), 1)
                self.assertIn("起動中の会話", failures[0])
                with self.assertRaisesRegex(RuntimeError, "起動中の会話"):
                    B.send_message_waking(sid, "test", talk_origin=origin)
            with patch.object(B, "_input_ready", return_value=False):
                with self.assertRaisesRegex(RuntimeError, "入力画面"):
                    B.send_message_waking(sid, "test", talk_origin=origin)
            send.assert_not_called()

    def test_retained_mail_child_stays_up_only_when_done(self):
        sid, _, _, meta = self.mail_running_fixture()
        child = {"kind": "mail", "keep": True}
        with patch.multiple(B, _load_spawned=lambda: {sid: child},
                            _has_pending_user=lambda *a: False, _resumable_later=lambda *a: True,
                            is_pty_login=lambda *a: False, _session_busy_in_background=lambda *a: False,
                            _mail_codex_marked=lambda *a: True, load_task=lambda *a: None), patch.object(B, "stop_session") as stop:
            def check(state):
                B._task_stop_idle(sid, {"ts": 1, "state": state}, meta, 1000, state, 10)
            check("done")
            stop.assert_not_called()
            check("snooze")
            stop.assert_called_once_with(sid)
            child["keep"] = False
            check("done")
            self.assertEqual(stop.call_count, 2)

    def test_mail_resume_retry_only_before_input(self):
        sid, conv, sdir, meta = self.mail_running_fixture()
        token = B._mail_run_token(sid, meta, conv)
        origin = "aabbccddee00"
        failures = []
        def deliver():
            return B._send_when_ready_unlocked(sid, "test", "peer", origin,
                                              mail_run=token, on_fail=failures.append)
        with patch.multiple(B, _mail_codex_peer=lambda *a: True, _wait_prompt=lambda *a: True,
                            _input_ready=lambda _: True, _proc_starttime=lambda _: 101), patch.object(
                            B.time, "sleep") as wait, patch.object(B, "send_message") as send, patch.object(
                            B, "_box_host_pid", side_effect=[None, 142, 142, None, 143]) as observe:
            self.assertTrue(deliver())
            wait.assert_called_once_with(1)
            send.assert_called_once()
            send.side_effect = RuntimeError("write status unknown")
            self.assertFalse(deliver())
            self.assertEqual(send.call_count, 2)
            self.assertEqual(observe.call_count, 3)
            self.assertFalse(deliver())
            self.assertEqual(send.call_count, 2)
            self.assertEqual(len(failures), 2)

    def test_mail_process_changed_before_first_send(self):
        sid, conv, sdir, meta = self.mail_running_fixture()
        with patch.multiple(B, _box_host_pid=lambda pid, _, starttime: pid+100,
                            _proc_starttime=lambda pid: {142: 101, 143: 102}.get(pid)):
            token = B._mail_run_for(sid, meta)
            self.mail_active(sdir, conv, 43, 102)
            self.assertFalse(B._mail_run_ready(sid, token))

    def test_mail_active_overwrite_even_with_equal_stat(self):
        sid, conv, sdir, meta = self.mail_running_fixture()
        def replace(pid, _, starttime):
            path = sdir / "codex-active.json"
            path.write_text(path.read_text().replace(conv, "019a0000-0000-7000-8000-000000000001"))
            return 142
        before = (sdir / "codex-active.json").stat()
        real_stat = os.stat
        def equal_stamp(path, *args, **kw):
            if path == "codex-active.json" and "dir_fd" in kw:
                return before
            return real_stat(path, *args, **kw)
        with patch.object(B, "_box_host_pid", side_effect=replace), patch.object(B, "_proc_starttime", return_value=101), patch.object(os, "stat", side_effect=equal_stamp):
            self.assertFalse(B._mail_run_ready(sid, B._mail_run_token(sid, meta, conv)))

    def test_mail_run_bound_until_final_input(self):
        sid, conv, sdir, meta = self.mail_running_fixture()
        token = B._mail_run_for(sid, meta)
        origin = "aabbccddee00"
        other = "019a0000-0000-7000-8000-000000000001"
        with patch.multiple(B, _mail_codex_peer=lambda *a: True, _input_ready=lambda _: True,
                            _box_host_pid=lambda pid, _, starttime: pid + 100,
                            _proc_starttime=lambda pid: {142: 101, 143: 102}.get(pid)), \
                patch.object(B, "send_message") as send:
            for changes in ({"created_ts": 1}, {"shared_read": ["viewer"]}, {"stopped": True}):
                B.save_meta(sid, meta)
                with patch.object(B, "_wait_prompt", side_effect=lambda _: B.save_meta(sid, dict(meta, **changes)) or True):
                    self.assertFalse(B._send_when_ready(sid, "test", "sender", origin, on_fail=lambda why: None, mail_run=token))
            B.save_meta(sid, meta)
            with patch.object(B, "load_folders", return_value={"assign": {sid: "x"}, "folders": [
                    {"id": "x", "parent": "y"}, {"id": "y", "shared_with": ["viewer"]}]}):
                self.assertFalse(B._mail_run_ready(sid, token, origin))

            def swap_during_process_check(pid, candidate, starttime):
                self.assertEqual((pid, candidate, starttime), (42, sid, 101))
                self.mail_active(sdir, other, 43, 102)
                return 142

            with patch.object(B, "_box_host_pid", side_effect=swap_during_process_check):
                self.assertFalse(B._mail_run_ready(sid, token, origin))
            with self.assertRaises(RuntimeError):
                B.send_message_waking(sid, "second", talk_origin=origin)
            self.assertFalse(B._mail_run_ready(sid, B._mail_run_token(sid, meta, other), origin))
            send.assert_not_called()
            self.mail_active(sdir, conv, 42, 101)
            self.assertTrue(B.send_message_waking(sid, "second", talk_origin=origin))
            send.assert_called_once()

    def test_mail_run_rechecks_direct_link_after_pre_send(self):
        sid, _, _, _ = self.mail_running_fixture()
        origin = "aabbccddee00"
        with patch.multiple(B, LINKS_PATH=self.root / "pairs.json", _input_ready=lambda _: True,
                            _box_host_pid=lambda *a, **kw: 142, _proc_starttime=lambda _: 101), \
                patch.object(B, "send_message") as send:
            def link():
                with B._links_lock:
                    B._save_raw({"version": B.LINKS_VERSION, "sessions": {}, "pairs": {
                        B._pkey(sid, origin): {"a": min(sid, origin), "b": max(sid, origin),
                                              "expires_ts": None, "created_ts": 1},
                    }})

            def pre_send():
                self.assertTrue(B.break_link(sid, peer=origin))
                return True

            link()
            with self.assertRaises(RuntimeError):
                B.send_message_waking(sid, "second", talk_origin=origin, pre_send=pre_send)
            send.assert_not_called()
            link()
            self.assertTrue(B.send_message_waking(sid, "second", talk_origin=origin))
            send.assert_called_once()

    def test_mail_run_final_send_serializes_folder_and_share_updates(self):
        sid, _, _, meta = self.mail_running_fixture()
        entered, release = threading.Event(), threading.Event()
        attempted = [threading.Event(), threading.Event()]
        target_folder = {"id": "f1", "name": "synthetic", "shared_read": ["viewer"]}

        def final_send(*args, **kwargs):
            entered.set()
            self.assertTrue(release.wait(3))
            self.assertFalse(B.load_meta(sid).get("shared_read"))
            self.assertNotIn(sid, B.load_folders()["assign"])

        def publish_folder():
            attempted[0].set()
            B.apply_folder_ops([{"op": "put", "folder": target_folder},
                                {"op": "assign", "session": sid, "folder": "f1"}])

        def publish_share():
            attempted[1].set()
            B.save_meta(sid, dict(meta, shared_read=["viewer"]))

        with patch.multiple(B, _input_ready=lambda _: True, _mail_codex_peer=lambda *a: True,
                            _box_host_pid=lambda *a, **kw: 142, _proc_starttime=lambda _: 101,
                            send_message=final_send), ThreadPoolExecutor(max_workers=3) as pool:
            sent = pool.submit(B.send_message_waking, sid, "test", talk_origin="aabbccddee00")
            try:
                self.assertTrue(entered.wait(3))
                writers = [pool.submit(publish_folder), pool.submit(publish_share)]
                for event in attempted:
                    self.assertTrue(event.wait(3))
                for writer in writers:
                    self.assertFalse(writer.done())
            finally:
                release.set()
            self.assertTrue(sent.result(timeout=3))
            for writer in writers:
                writer.result(timeout=3)
        self.assertEqual(B.load_meta(sid)["shared_read"], ["viewer"])
        self.assertEqual(B.load_folders()["assign"][sid], "f1")

    def test_locked_mail_state_has_no_text_or_output(self):
        sid, conv, sdir, _ = self.make_ended_mail_codex()
        old = B.load_meta(sid)
        old.pop("shared_with")
        B.save_meta(sid, old)
        unlocked = False

        def touch(*a, **kw):
            return {"ok": unlocked, "generation": "a" * 48}

        with patch.multiple(B, _REQ=threading.local(), _unlockd_call=touch, HOST_IS_SANDBOX=False,
                            _wait_prompt=lambda *a: True, _box_host_pid=lambda *a, **kw: 142,
                            _proc_starttime=lambda _: 101, list_host_tmux_sessions=lambda strict=False: set(),
                            _root_cli_ok=lambda value: value == "test-root-cli",
                            _stopped_holder_of=lambda *a: None, list_sessions=lambda *a, **kw: []), \
                ThreadingHTTPServer(("127.0.0.1", 0), B.Handler) as server:
            worker = threading.Thread(target=server.serve_forever,
                                      kwargs={"poll_interval": 0.05}, daemon=True)
            worker.start()

            def post(path, body, headers):
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                try:
                    conn.request("POST", path, json.dumps(body), {"Content-Type": "application/json", **headers})
                    response = conn.getresponse()
                    return response.status, json.loads(response.read())
                finally:
                    conn.close()

            route = f"/sessions/{sid}/mail-codex-state"
            headers = {"X-Aiza-Unlock-Key": "closed-browser"}
            try:
                self.assertEqual(post(route, {"action": "resume"}, {})[0], 403)
                self.assertEqual(post(route, {"action": "resume"}, {**headers, "X-Aiza-On-Behalf-Of": "other"})[0], 403)
                self.assertEqual(post(route, {"action": "resume", "text": "x"}, headers)[0], 400)
                status, result = post(route, {"action": "resume"}, headers)
                self.assertEqual(status, 200)
                self.assertEqual(set(result), {"ok", "mail_run"})
                self.assertEqual(len(result["mail_run"]), 64)
                messages = f"/sessions/{sid}/messages"
                payload = {"text": "draft", "wait_ready": True, "mail_run": result["mail_run"]}
                self.assertEqual(post(messages, payload, headers)[0], 403)
                self.mail_active(sdir, conv, 42, 101)
                unlocked = True
                with patch.object(B, "send_message") as send:
                    missing_token = {"text": "draft", "wait_ready": True}
                    self.assertEqual(post(messages, missing_token, headers)[0], 409)
                    send.assert_not_called()
                    self.assertEqual(post(messages, payload, headers)[0], 202)
                    self.assertEqual(post(messages, {"text": "manual"}, headers)[0], 202)
                    self.assertEqual([call.args[1] for call in send.call_args_list], ["draft", "manual"])
                unlocked = False
                self.assertEqual(post(route, {"action": "stop"}, headers), (200, {"ok": True}))
                self.assertEqual(len(self.typed()), 1)
                self.assertTrue(B.load_meta(sid)["stopped"])
            finally:
                server.shutdown()
                worker.join(timeout=3)

    def test_mail_codex_resume_requires_the_owners_browser_window_and_selected_pair(self):
        sid, conv, sdir, _ = self.make_ended_mail_codex()
        picked = B._mail_codex_selection(sid)[1]
        other = "019a0000-0000-7000-8000-000000000001"
        touches = []

        def touch(verb, **fields):
            self.assertEqual(verb, "touch")
            touches.append(fields)
            return {"ok": getattr(B._REQ, "unlock_key", None) == "test-browser-window",
                    "generation": "a" * 48}

        def unlocked_headers(**extra):
            return {"X-Aiza-Unlock-Key": "test-browser-window", **extra}

        with patch.multiple(B, _REQ=threading.local(), _unlockd_call=touch, HOST_IS_SANDBOX=False,
                            list_host_tmux_sessions=lambda strict=False: set(),
                            _root_cli_ok=lambda value: value == "test-root-cli",
                            _stopped_holder_of=lambda *a: None, list_sessions=lambda *a, **kw: []), \
                ThreadingHTTPServer(("127.0.0.1", 0), B.Handler) as server:
            worker = threading.Thread(target=server.serve_forever,
                                      kwargs={"poll_interval": 0.05}, daemon=True)
            worker.start()

            def post(path, body, headers):
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                try:
                    conn.request("POST", path, json.dumps(body), {"Content-Type": "application/json", **headers})
                    response = conn.getresponse()
                    return response.status, json.loads(response.read())
                finally:
                    conn.close()

            route = f"/sessions/{sid}/mail-codex-resume"
            try:
                for headers, status in (
                    ({}, 403),
                    ({"X-Aiza-Unlock-Key": "expired-test-window"}, 403),
                    (unlocked_headers(**{"X-Aiza-On-Behalf-Of": "test-collaborator"}), 403),
                    ({"X-Aiza-Root-Cli": "test-root-cli"}, 403),
                ):
                    with self.subTest(headers=headers):
                        self.assertEqual(post(route, picked, headers)[0], status)
                self.assertEqual(post(route, dict(picked, resume=other), unlocked_headers())[0], 400)
                self.assertEqual(post("/sessions/aaaaaaaaaaa0/mail-codex-resume", picked,
                                      unlocked_headers())[0], 400)
                self.assertEqual(post("/sessions", {"preset": "mail-shell", "replace_session": sid,
                                                   **picked, "mail_codex_generation": picked["generation"]},
                                      unlocked_headers())[0], 400)
                self.assertEqual(self.calls, [])
                payload = dict(picked, skip_permissions=True, initial_message="ignored")
                ready = threading.Barrier(2, timeout=3)

                def click():
                    ready.wait()
                    return post(route, payload, unlocked_headers())

                with ThreadPoolExecutor(max_workers=2) as pool:
                    requests = [pool.submit(click) for _ in range(2)]
                    results = sorted(p.result() for p in requests)
                self.assertEqual([status for status, _ in results], [201, 400])
                meta = results[0][1]
                self.assertEqual(sum(args[0] == "new-session" for _, args in self.calls), 1)
            finally:
                server.shutdown()
                worker.join(timeout=3)
        self.assertEqual((meta["id"], meta["preset"], meta["launch"]), (sid, "mail-shell", "codex"))
        self.assertFalse(meta["skip_permissions"])
        line, = self.typed()
        self.assertTrue(line.startswith(B.CODEX_MAILBOX_LAUNCHER + " --cd "))
        self.assertTrue(line.endswith(" resume '" + conv + "'"), line)
        self.assertTrue((sdir / "events.jsonl").is_file())
        self.assertTrue(touches and all(args.get("tier") == "host" for args in touches))
        self.assertIn({"tier": "host", "generation": "a" * 48}, touches)

    def test_mail_codex_resume_refuses_other_tree_rollout_links_or_liveness(self):
        sid, conv, sdir, rollout = self.make_ended_mail_codex()
        generation = B._mail_codex_selection(sid)[1]["generation"]
        with patch.multiple(B, _REQ=threading.local(), HOST_IS_SANDBOX=False):
            B._REQ.unlock_key = "test-browser-window"

            def open_existing():
                return B.create_session("mail-shell", None, resume=conv, replace_session=sid,
                                        mail_codex_generation=generation)

            with patch.object(B, "spawn_kind_of", return_value="devbox"), self.assertRaises(ValueError):
                open_existing()
            with patch.object(B, "_quiesce_session", return_value=False), self.assertRaises(ValueError):
                open_existing()
            for live in (None, {sid}):
                with patch.object(B, "list_host_tmux_sessions", return_value=live), self.assertRaises(ValueError):
                    open_existing()
            foreign = self.root / "foreign.jsonl"
            rollout.rename(foreign)
            rollout.symlink_to(foreign)
            with self.assertRaises(ValueError):
                open_existing()
            rollout.unlink()
            foreign.rename(rollout)
            renamed = sdir.with_name("other-session")
            sdir.rename(renamed)
            sdir.symlink_to(renamed, target_is_directory=True)
            with self.assertRaises(ValueError):
                open_existing()
            sdir.unlink()
            renamed.rename(sdir)
        self.assertEqual(self.calls, [])
        self.assertTrue(B.load_meta(sid)["stopped"])
        self.assertTrue((sdir / "events.jsonl").is_file())

    def test_mail_codex_failed_pane_start_keeps_original_state_and_can_retry(self):
        sid, conv, sdir, _ = self.make_ended_mail_codex()
        generation = B._mail_codex_selection(sid)[1]["generation"]
        before = {name: (sdir / name).read_bytes() for name in ("meta.json", "events.jsonl", "codex-active.json")}
        original_exec = B.tmux_exec

        def resume():
            return B.create_session("mail-shell", None, resume=conv, replace_session=sid,
                                    mail_codex_generation=generation)

        with patch.multiple(B, _REQ=threading.local(), HOST_IS_SANDBOX=False,
                            list_host_tmux_sessions=lambda strict=False: set()):
            B._REQ.unlock_key = "test-browser-window"
            for command in ("new-session", "respawn-pane", "send-keys"):
                def start_fails(location, args, **kw):
                    if args[0] == command:
                        return subprocess.CompletedProcess(args, 1, "", "synthetic failure")
                    return original_exec(location, args, **kw)

                with self.subTest(command=command), patch.object(B, "tmux_exec", start_fails):
                    self.calls.clear()
                    with self.assertRaises(RuntimeError):
                        resume()
                    self.assertEqual({name: (sdir / name).read_bytes() for name in before}, before)
                    self.assertEqual(any(args[0] == "kill-session" for _, args in self.calls),
                                     command != "new-session")
            self.assertEqual(resume()["id"], sid)

    def test_mail_codex_selection_checks_generation_at_start_and_before_launch(self):
        sid, conv, sdir, _ = self.make_ended_mail_codex()
        generation = B._mail_codex_selection(sid)[1]["generation"]
        original_exec = B.tmux_exec

        def replace_record():
            active = sdir / "codex-active.json"
            new = active.with_suffix(".new")
            new.write_bytes(active.read_bytes())
            new.replace(active)

        def change_after_pane(location, args, **kw):
            result = original_exec(location, args, **kw)
            if args[0] == "respawn-pane":
                replace_record()
            return result

        def resume(gen):
            return B.create_session("mail-shell", None, resume=conv, replace_session=sid,
                                    mail_codex_generation=gen)

        with patch.multiple(B, _REQ=threading.local(), HOST_IS_SANDBOX=False,
                            list_host_tmux_sessions=lambda strict=False: set()):
            B._REQ.unlock_key = "test-browser-window"
            replace_record()
            with self.assertRaises(ValueError):
                resume(generation)
            self.assertEqual(self.calls, [])
            new_generation = B._mail_codex_selection(sid)[1]["generation"]
            with patch.object(B, "tmux_exec", change_after_pane), self.assertRaises(ValueError):
                resume(new_generation)
            self.assertEqual(self.typed(), [])
            self.assertTrue(B.load_meta(sid)["stopped"])

    def test_mail_codex_resume_blocks_pending_redaction_for_both_conversation_ids(self):
        sid, conv, sdir, rollout = self.make_ended_mail_codex()
        prior = "019a0000-0000-7000-8000-000000000001"
        B.save_meta(sid, dict(B.load_meta(sid), claude_session_id=prior))
        generation = B._mail_codex_selection(sid)[1]["generation"]
        original = {name: (sdir / name).read_bytes() for name in ("meta.json", "events.jsonl", "codex-active.json")}
        original_rollout = rollout.read_bytes()

        def resume():
            return B.create_session("mail-shell", None, resume=conv, replace_session=sid,
                                    mail_codex_generation=generation)

        with patch.multiple(B, _REQ=threading.local(), HOST_IS_SANDBOX=False,
                            list_host_tmux_sessions=lambda strict=False: set()):
            B._REQ.unlock_key = "test-browser-window"
            for candidate in (conv, prior):
                with self.subTest(candidate=candidate):
                    pending = B._redact_pending_add(candidate, str(rollout), "host", {"whole": ["fixture"]})
                    with self.assertRaisesRegex(ValueError, "伏せる処理が保留中"):
                        resume()
                    self.assertTrue(pending.is_file())
                    pending.unlink()
            from aiza_session_io import open_directory

            def denied(path):
                if path == B.REDACT_PENDING_DIR:
                    raise PermissionError("synthetic denial")
                return open_directory(path)

            with patch("aiza_session_io.open_directory", side_effect=denied), \
                    self.assertRaisesRegex(ValueError, "保留状態を確認できない"):
                resume()

        self.assertEqual(self.calls, [])
        self.assertEqual({name: (sdir / name).read_bytes() for name in original}, original)
        self.assertEqual(rollout.read_bytes(), original_rollout)

    def test_mail_codex_resume_rechecks_late_redaction_before_sending_keys(self):
        sid, conv, sdir, rollout = self.make_ended_mail_codex()
        generation = B._mail_codex_selection(sid)[1]["generation"]
        original = {name: (sdir / name).read_bytes() for name in ("meta.json", "events.jsonl", "codex-active.json")}
        original_exec = B.tmux_exec

        def late_pending(location, args, **kw):
            result = original_exec(location, args, **kw)
            if args[0] == "respawn-pane":
                B._redact_pending_add(conv, str(rollout), "host", {"whole": ["fixture"]})
            return result

        with patch.multiple(B, _REQ=threading.local(), HOST_IS_SANDBOX=False, tmux_exec=late_pending,
                            list_host_tmux_sessions=lambda strict=False: set()):
            B._REQ.unlock_key = "test-browser-window"
            with self.assertRaisesRegex(ValueError, "伏せる処理が保留中"):
                B.create_session("mail-shell", None, resume=conv, replace_session=sid,
                                 mail_codex_generation=generation)
        self.assertEqual(self.typed(), [])
        self.assertEqual(self.calls[-1][1], ["kill-session", "-t", sid])
        self.assertTrue((B.REDACT_PENDING_DIR / f"{conv}.json").exists())
        self.assertEqual({name: (sdir / name).read_bytes() for name in original}, original)

    def test_mail_codex_resume_and_pending_publication_use_the_same_lock(self):
        sid, conv, _, rollout = self.make_ended_mail_codex()
        generation = B._mail_codex_selection(sid)[1]["generation"]
        original_exec = B.tmux_exec
        entered = threading.Event()
        lock_seen = []

        def enqueue():
            obtained = B._redact_lock.acquire(blocking=False)
            if obtained:
                B._redact_lock.release()
            lock_seen.append(not obtained)
            entered.set()
            B._redact_pending_add(conv, str(rollout), "host", {"whole": ["fixture"]})

        writer = threading.Thread(target=enqueue, daemon=True)

        def try_during_send(location, args, **kw):
            if args[0] == "send-keys":
                writer.start()
                self.assertTrue(entered.wait(3))
                self.assertFalse((B.REDACT_PENDING_DIR / f"{conv}.json").exists())
            return original_exec(location, args, **kw)

        with patch.multiple(B, _REQ=threading.local(), HOST_IS_SANDBOX=False, tmux_exec=try_during_send,
                            list_host_tmux_sessions=lambda strict=False: set()):
            B._REQ.unlock_key = "test-browser-window"
            resumed = B.create_session("mail-shell", None, resume=conv, replace_session=sid,
                                       mail_codex_generation=generation)
            writer.join(3)
        self.assertFalse(writer.is_alive())
        self.assertEqual(lock_seen, [True])
        self.assertEqual(resumed["id"], sid)
        self.assertTrue((B.REDACT_PENDING_DIR / f"{conv}.json").exists())

    def test_mail_codex_sharing_still_depends_on_the_session_store(self):
        sid, _, _, _ = self.make_ended_mail_codex()
        meta = B.load_meta(sid)
        self.assertTrue(B.share_waives_window(sid, meta, "write"))
        self.assertFalse(B._shared_post_path_allowed(["sessions", sid, "mail-codex-resume"]))
        with patch.object(B, "spawn_kind_of", return_value="devbox"):
            self.assertTrue(B.mail_cowork_ok(meta))
            self.assertFalse(B.share_waives_window(sid, meta, "write"))
            self.assertIsNone(B._mail_codex_selection(sid))

    def test_mail_codex_resume_hint_requires_an_unlocked_owner(self):
        sid, conv, _, _ = self.make_ended_mail_codex()
        with patch.multiple(B, _REQ=threading.local(), HOST_IS_SANDBOX=False):
            def rows():
                return [dict(B.load_meta(sid), mail_codex_resume={"resume": "fixture-forged"})]

            self.assertNotIn("mail_codex_resume", B.redact_locked_sessions(rows(), owner=True)[0])
            B._REQ.unlock_key = "test-browser-window"
            self.assertNotIn("mail_codex_resume", B.redact_locked_sessions(rows(), owner=False)[0])
            selected = B.redact_locked_sessions(rows(), owner=True)[0]["mail_codex_resume"]
            self.assertEqual(selected["resume"], conv)
            self.assertRegex(selected["generation"], r"^[0-9a-f]{64}$")
            with patch.object(B, "_unlockd_call", return_value={"unlocked": False}):
                self.assertNotIn("mail_codex_resume", B.redact_locked_sessions(rows(), owner=True)[0])

    def test_resume_of_an_ended_claude_on_the_host_types_resume_and_stays_claude(self):
        old = B.create_session("claude-host", "x")
        conv = old["claude_session_id"]
        old["stopped"] = True
        B.save_meta(old["id"], old)
        self.calls.clear()
        saved = (B.find_transcript_cwd, B.list_sessions)
        B.find_transcript_cwd = lambda loc, cid: str(self.root)
        B.list_sessions = lambda on_behalf_of=None: []
        try:
            meta = B.create_session("host-shell", None, resume=conv, replace_session=old["id"])
        finally:
            B.find_transcript_cwd, B.list_sessions = saved
        self.assertEqual(meta["launch"], "claude")
        # Started without permission prompts (the default): resumed the same way.
        self.assertEqual(self.typed()[-1], B.chat_shell_line(f"AIZA_RULE_SYS=1 claude {SETTINGS}--resume '{conv}' {self.rule(old)} --dangerously-skip-permissions"))

    def test_resume_from_a_locked_row_finds_its_own_folder_and_name(self):
        # the row shows "🔒" and no folder (redact_locked_sessions): ↻ sends just that
        old = B.create_session("claude-host", "x")
        work = self.root / "work"
        work.mkdir()
        old.update(stopped=True, claude_cwd=str(work))
        B.save_meta(old["id"], old)
        saved = (B.find_transcript_cwd, B.list_sessions)
        B.find_transcript_cwd = lambda loc, cid: str(work)
        B.resolve_host_workdir = lambda cwd: cwd             # (tearDown puts it back)
        B.list_sessions = lambda on_behalf_of=None: []
        try:
            meta = B.create_session("host-shell", B.LOCKED_NAME, cwd="", resume=old["claude_session_id"], replace_session=old["id"])
        finally:
            B.find_transcript_cwd, B.list_sessions = saved
        self.assertEqual((meta["label"], meta["cwd"]), ("x", str(work)))

    @patch.object(B, "_chat_folder", lambda *a: (True, None))     # test_chat_trust has the other case
    def test_resume_keeps_permission_prompts_when_it_started_with_them(self):
        old = B.create_session("claude-host", "x", skip_permissions=False)
        conv = old["claude_session_id"]
        old["stopped"] = True
        B.save_meta(old["id"], old)
        self.calls.clear()
        saved = (B.find_transcript_cwd, B.list_sessions)
        B.find_transcript_cwd = lambda loc, cid: str(self.root)
        B.list_sessions = lambda on_behalf_of=None: []
        try:
            B.create_session("host-shell", None, resume=conv, replace_session=old["id"], skip_permissions=False)
        finally:
            B.find_transcript_cwd, B.list_sessions = saved
        self.assertEqual(self.typed()[-1], B.chat_shell_line(f"AIZA_RULE_SYS=1 claude {SETTINGS}--resume '{conv}' {self.rule(old)}"))


class PageTableTest(unittest.TestCase):
    def test_every_combination_is_a_preset_the_backend_takes(self):
        from page_sources import sources
        js = "\n".join(sources().values())   # the page's scripts (KIND_PLACE is in form.js)
        table = re.search(r"const KIND_PLACE = \{(.*?)\n  \};", js, re.S).group(1)
        values = re.findall(r'(?:dev|mail|host|root): "([a-z-]+)"', table)
        self.assertEqual(len(values), 13)          # mailbox Codex is capability-gated; the agent (2026-11-29) only on devbox
        known = set(B.PRESETS) | set(B.LAUNCH_PRESETS) | {"mail-tui", "mail-shell", "codex-mail"}
        self.assertEqual([v for v in values if v not in known], [])
        self.assertIn("caps.mailbox.codex === true", js)


if __name__ == "__main__":
    unittest.main()
