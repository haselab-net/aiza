"""A resume that fails, wherever it does, leaves the ended session as it was -- its conversation, its row, its
shares, the host's records of it -- and it can be resumed again (2026-12-25: its directory was removed).

    python3 -m unittest test_resume_undo -v
"""
import json
import os
import subprocess
import unittest
from unittest import mock

import test_chat_trust as T
import test_kind_place as K
from test_kind_place import B

THREAD = "019a0000-0000-7000-8000-000000000000"
KINDS = ("claude-chat", "codex-chat", "claude-host", "claude-root", "codex-host", "codex-root", "mail-tui", "claude-tui-m", "home")


class Broken(Exception):
    pass


class ResumeUndoTest(unittest.TestCase):
    ssh = T.StartTest.ssh

    def setUp(self):
        T.StartTest.setUp(self)
        state = self.root / "state"
        state.mkdir()
        mail = {"command": ["sandbox", "--claude", "--fg", "box", "mail", str(self.mail)], "location": "host", "width": 100}
        self.restored = []
        self.breaks = None            # (tmux command, "rc" or "raise"): how the next start fails
        plain, tui = B.tmux_exec, set(B.CLAUDE_TUI_PRESETS)

        def tmux(loc, args, **kw):
            r = plain(loc, args, **kw)
            if self.breaks and args[0] == self.breaks[0]:
                if self.breaks[1] == "raise":
                    raise subprocess.TimeoutExpired(args, 15)
                return subprocess.CompletedProcess(args, 1, "", "no")
            return r
        host = self.root / "host"
        host.mkdir()
        for p in (self.ssh(own=True),
                  mock.patch.multiple(
                      B, CLAUDE_TUI_PRESETS=tui | {"claude-tui-m"}, HOST_SESSIONS_DIR=host, session_roots=lambda: [B.SESSIONS_DIR, host, self.mail / ".aiza"],
                      MAIL_PRESETS={"mail-tui"}, BOX_CHAT=__file__, BOX_CHAT_FILTER=__file__, CODEX_CHAT_BIN=__file__,
                      box_chat_filter_current=lambda: True, MAIL_CHAT_DIR=state / "streams", CHAT_RECORD=state / "records",
                      _chat_rec=None, _chat_mem={}, CHAT_STATE_DIR=state / "chat", MAIL_CHAT_COWORK_PATH=state / "cowork.json",
                      GUEST_TURN_PATH=state / "guest.json", GATE_ASKED_PATH=state / "asked.json", GATE_DEAD_PATH=state / "dead.json",
                      GATE_CARRIED_PATH=state / "carried.json", PROMPT_SEEN_PATH=state / "prompt.json", _devbox_consent_store=None, tmux_exec=tmux,
                      list_sessions=lambda *a, **k: [], find_transcript_cwd=lambda loc, cid: str(self.folder),
                      resolve_root_workdir=lambda cwd: cwd, _chat_folder=lambda *a: (True, None),
                      resolve_resume_id=lambda cwd, resume, home=None: resume, unwritten_resume=lambda *a, **k: None,
                      resolve_ssh_place=lambda m, cwd, resume, old: (cwd, resume, None), ssh_resumes=lambda m: True,
                      require_unlock_if_outside_sandbox=lambda *a, **k: "g", _wait_for_ssh_session=lambda *a: False,
                      spawn_restore_children=self.restored.append)):
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.multiple(B, TMUX_PRESETS={**B.TMUX_PRESETS, "mail-tui": mail}, PRESETS={**B.PRESETS, "mail-tui": mail})
        p.start()
        self.addCleanup(p.stop)
        for name, value in (("unlock_key", "k" * 40), ("root_cli", False), ("win_proxy", False), ("talkto_wake", False),
                            ("window_generation", "g")):
            had = mock.patch.object(B._REQ, name, value, create=True)
            had.start()
            self.addCleanup(had.stop)

    def home_pc(self):
        """The ssh machine m as one's own PC at home."""
        B.SSH_MACHINES["m"].update(home=True, active=True, reg="r1")
        return mock.patch.multiple(B, home_location=lambda loc: str(loc).startswith("ssh:"),
                                   is_home=lambda m: bool(m) and m.get("tmux_location") == "ssh:m", _home_chat_window={},
                                   _home_chat_sweep=lambda *a: None, _home_op=lambda *a: B.contextlib.nullcontext())

    def ended(self, kind, **more):
        """(id, what ↻ sends) of an ended session of this kind, shared, archived, with a conversation."""
        meta = B.create_session("claude-tui-m" if kind == "home" else kind, "名前", cwd=str(self.folder), skip_permissions=True)
        sid = meta["id"]
        conv = meta["claude_session_id"]
        if "codex" in kind:
            conv = THREAD
            (B.session_dir(sid) / "codex-active.json").write_text(json.dumps({"session_id": conv}))
        B.append_event(sid, {"type": "user_message", "text": "大事な話"})
        B.append_event(sid, {"type": "session_ended"})
        meta = B.load_meta(sid)
        meta.update(stopped=True, alive=False, ended_ts=5, claude_session_id=None if "codex" in kind else conv,
                    **{"shared_read": ["carol"], "archived": True, "archived_with": "f" * 12, **more})
        (B.session_dir(sid) / "meta.json").write_text(json.dumps(meta))
        return sid, dict(preset=meta["preset"], label=None, cwd=str(self.folder), resume=conv, replace_session=sid,
                         skip_permissions=True)

    def held(self, sid):
        raw = B._devbox_store().raw(sid)
        return ((B.session_dir(sid) / "meta.json").read_text(), B.chat_is(sid), raw, B._state_map(B.MAIL_CHAT_COWORK_PATH),
                B._state_map(B.GUEST_TURN_PATH), sorted(d.name for r in B.session_roots() for d in r.iterdir() if d.name[0] != "."),
                sorted(B._chat_rec_load(fresh=True)))

    def events(self, sid):
        return [json.loads(x) for x in (B.session_dir(sid) / "events.jsonl").read_text().splitlines()]

    def failures(self):
        """Each way to fail: (name, a context in which the start fails)."""
        def at(command, how):
            return mock.patch.object(self, "breaks", (command, how))

        def raising(name, nth=1):
            real, n = getattr(B, name), []

            def f(*a, **k):
                n.append(1)
                if len(n) == nth:
                    raise Broken(name)
                return real(*a, **k)
            return mock.patch.object(B, name, f)
        return [("new-session rc", at("new-session", "rc")), ("new-session raise", at("new-session", "raise")),
                ("respawn rc", at("respawn-pane", "rc")), ("respawn raise", at("respawn-pane", "raise")),
                ("set-option raise", at("set-option", "raise")),
                ("reset", raising("_reset_for_resume")), ("first event", raising("append_event")), ("meta", raising("save_meta")),
                ("origin", raising("note_origin")), ("watcher", raising("ensure_watcher"))]

    def each(self, kinds, new_id=False, **more):
        for kind in kinds:
            with self.home_pc() if kind == "home" else B.contextlib.nullcontext():
                sid, body = self.ended(kind, **more)
                was = self.held(sid)
                for name, failing in self.failures():
                    if new_id and name == "reset":
                        continue
                    with self.subTest(kind=kind, fails=name), \
                            mock.patch.object(B, "_quiesce_session", lambda *a, **k: not new_id):
                        self.calls.clear()
                        self.restored.clear()
                        with failing, self.assertRaises((RuntimeError, Broken, subprocess.TimeoutExpired)):
                            B.create_session(**body)
                        self.assertEqual(self.held(sid), was)
                        events = self.events(sid)
                        self.assertEqual([e["text"] for e in events if e["type"] == "user_message"], ["大事な話"])
                        self.assertEqual(events[-1]["type"], "session_ended")
                        self.assertEqual(self.restored, [])         # what was archived with it stays so
                        self.assertEqual(self.calls[-1][1][0], "kill-session")
                self.restored.clear()
                with mock.patch.object(B, "_quiesce_session", lambda *a, **k: not new_id):
                    made = B.create_session(**body)
                self.assertEqual(made["id"] != sid, new_id)
                self.assertEqual((B.load_meta(made["id"])["stopped"], B.load_meta(made["id"])["archived"]), (False, False))
                self.assertEqual(B.load_meta(made["id"])["shared_read"], ["carol"])
                self.assertIn("大事な話", [e.get("text") for e in self.events(made["id"])])
                self.assertEqual(self.restored, [sid])

    def test_every_kind_in_place(self):
        self.each(KINDS)

    def test_every_kind_under_a_new_id(self):
        self.each(KINDS, new_id=True)

    def test_the_line_typed_into_a_shell(self):
        for kind in ("claude-host", "claude-root", "codex-host"):
            with self.subTest(kind):
                sid, body = self.ended(kind)
                was = self.held(sid)
                with mock.patch.object(self, "breaks", ("send-keys", "raise")), self.assertRaises(subprocess.TimeoutExpired):
                    B.create_session(**body)
                self.assertEqual(self.held(sid), was)

    def test_a_switch_that_fails(self):
        """「画面を着ける」 and back: the chat is ended, of the kind it was, and resumable."""
        for kind, to in (("claude-chat", "tui"), ("codex-chat", "tui"), ("claude-host", "tui"), ("mail-tui", "tui"),
                         ("claude-tui", "chat")):
            with self.subTest(kind=kind, to=to):
                sid, body = self.ended("claude-chat" if kind == "claude-tui" else kind, archived=False, shared_read=[])
                if kind == "claude-tui":        # one from when it had its screen
                    B.chat_record_remove(sid)
                    meta = dict(B.load_meta(sid), preset="claude-tui", chat=False)
                    (B.session_dir(sid) / "meta.json").write_text(json.dumps(meta))
                place = {"claude-host": "host", "mail-tui": "mail"}.get(kind, "devbox")
                was_chat, was = B.chat_is(sid), B.load_meta(sid)
                launch = B._devbox_store().raw(sid)
                with mock.patch.object(B, "spawn_kind_of", lambda s: place):
                    for how in ("rc", "raise"):
                        with mock.patch.object(self, "breaks", ("respawn-pane", how)), \
                                self.assertRaises((RuntimeError, subprocess.TimeoutExpired)):
                            B.chat_switch(sid, to)
                        now = B.load_meta(sid)
                        self.assertTrue(now.pop("stopped") and now.pop("ended_ts"))
                        self.assertEqual({k: v for k, v in was.items() if k not in ("stopped", "ended_ts")}, now)
                        self.assertEqual((B.chat_is(sid), B._devbox_store().raw(sid)), (was_chat, launch))
                    new = B.chat_switch(sid, to)
                self.assertEqual((new["id"], B.chat_is(sid)), (sid, to == "chat"))

    def test_a_chats_state_and_its_shares(self):
        sid, body = self.ended("mail-tui", archived=False, shared_with=["bob"], shared_read=[])
        B._mail_chat_cowork_put(sid, "bob", True)
        B.guest_turn_set(sid)
        st = B._chat_state(sid)
        with B._chat_mem_lock:
            st.update(ino=7, off=123, commands=[{"name": "x"}], mode_since=9)
        was = self.held(sid)
        for new_id in (False, True):
            with self.subTest(new_id=new_id), mock.patch.object(B, "_quiesce_session", lambda *a, **k: not new_id):
                for name in ("rc", "raise"):
                    with mock.patch.object(self, "breaks", ("respawn-pane", name)), \
                            self.assertRaises((RuntimeError, subprocess.TimeoutExpired)):
                        B.create_session(**body)
                # a guest's turn moved already comes back too
                with mock.patch.object(B, "ensure_watcher", side_effect=Broken), self.assertRaises(Broken):
                    B.create_session(**body)
                self.assertEqual(self.held(sid), was)
                st = B._chat_state(sid)
                self.assertEqual([st[k] for k in ("ino", "off", "commands", "mode_since", "pending")],
                                 [7, 123, [{"name": "x"}], 9, {}])
                self.assertEqual(B.share_mode(B.load_meta(sid), "bob"), "write")
                self.assertEqual(json.loads(B._chat_state_path(sid).read_text())["off"], 123)

    def test_one_with_the_screen_is_not_a_chat_afterwards(self):
        sid, body = self.ended("mail-tui", archived=False, shared_with=["bob"], shared_read=["carol"])
        B.chat_record_remove(sid)
        was = self.held(sid)
        with mock.patch.object(self, "breaks", ("respawn-pane", "rc")), self.assertRaises(RuntimeError):
            B.create_session(**body)
        self.assertEqual(self.held(sid), was)
        self.assertFalse(B._chat_state_path(sid).exists())

    def test_what_cannot_be_put_back_keeps_nothing_else(self):
        """The machine does not answer, the records cannot be written: the meta and the conversation are still there,
        and the start's own error is the one raised."""
        sid, body = self.ended("claude-chat")
        meta = (B.session_dir(sid) / "meta.json").read_text()

        def tmux(loc, args, **kw):
            if args[0] in ("respawn-pane", "kill-session") and "-k" not in args and args[-1] == "=" + sid:
                raise OSError("away")
            return subprocess.CompletedProcess(args, 1 if args[0] == "respawn-pane" else 0, "", "own error")
        with mock.patch.object(B, "tmux_exec", tmux), mock.patch.object(B, "_chat_state_save", side_effect=OSError), \
                self.assertRaisesRegex(RuntimeError, "own error"):
            B.create_session(**body)
        self.assertEqual((B.session_dir(sid) / "meta.json").read_text(), meta)
        self.assertIn("大事な話", [e.get("text") for e in self.events(sid)])

    def test_an_ssh_machines_claude_goes_with_its_pane(self):
        for kind in ("claude-tui-m", "home"):
            for new_id in (False, True):
                with self.subTest(kind=kind, new_id=new_id), \
                        self.home_pc() if kind == "home" else B.contextlib.nullcontext(), \
                        mock.patch.object(B, "_quiesce_session", lambda *a, **k: not new_id):
                    sid, body = self.ended(kind)
                    stops, real = [], B._ssh_invoke

                    def invoke(machine, cmd, **kw):
                        if "tail.pid" in cmd and "sleep 1; rm" in cmd:
                            stops.append((cmd.split()[-1], self.calls[-1][1][0]))
                            return subprocess.CompletedProcess(cmd, self.stop_rc, "", "")
                        return real(machine, cmd, **kw)
                    for self.stop_rc, note in ((0, B.RESUME_FAILED_NOTE), (1, B.RESUME_PARTLY_NOTE)):
                        stops.clear()
                        with mock.patch.object(B, "_ssh_invoke", invoke), \
                                mock.patch.object(B, "ensure_watcher", side_effect=Broken), self.assertRaises(Broken):
                            B.create_session(**body)
                        self.assertEqual([x[1] for x in stops], ["kill-session"])        # once, after the pane
                        self.assertEqual(stops[0][0] == sid, not new_id)
                        if not new_id:
                            said = [e["text"] for e in self.events(sid)[-3:-1]]
                            self.assertEqual(said[-1:] if not self.stop_rc else said,
                                             [note] if not self.stop_rc else [note, B.RESUME_PANE_NOTE])

    def test_renamed_or_archived_meanwhile_stays(self):
        for was_archived in (False, True):
            for op, want in ((lambda s, name=f"新しい名{was_archived}": B.rename_session(s, name), {"label": f"新しい名{was_archived}"}),
                             (lambda s: B.save_meta(s, dict(B.load_meta(s), archived=True, archived_with="folder:x")),
                              {"archived": True, "archived_with": "folder:x"})):
                with self.subTest(want=want, was_archived=was_archived):
                    sid, body = self.ended("claude-chat", archived=was_archived, shared_with=["bob"])
                    was = B.load_meta(sid)

                    def busy(s):
                        op(s)
                        raise Broken
                    with mock.patch.object(B, "ensure_watcher", busy), self.assertRaises(Broken):
                        B.create_session(**body)
                    now = B.load_meta(sid)
                    now.pop("archived_ts", None)
                    self.assertEqual(now, {**was, **want})

    def test_the_launch_record_not_put_back_is_none(self):
        sid, body = self.ended("claude-chat")
        store = B._devbox_store()
        store.record(sid, False, "claude")
        with mock.patch.object(store, "put_raw", side_effect=OSError), \
                mock.patch.object(self, "breaks", ("respawn-pane", "rc")), self.assertRaises(RuntimeError):
            B.create_session(**body)
        self.assertIsNone(B._shared_resume_record(sid, "claude"))
        self.assertEqual(self.events(sid)[-2]["text"], B.RESUME_PARTLY_NOTE)

    def test_a_mail_chat_not_written_so_again_has_no_screens_coworkers(self):
        sid, body = self.ended("mail-tui", archived=False, shared_with=["bob", "dave"], shared_read=["carol"])
        B._mail_chat_cowork_put(sid, "bob", True)
        with mock.patch.object(B, "chat_record_add", side_effect=OSError), \
                mock.patch.object(self, "breaks", ("respawn-pane", "rc")), \
                mock.patch.object(B, "spawn_kind_of", lambda s: "mail"), self.assertRaises(RuntimeError):
            B.chat_switch(sid, "tui", confirmed=["bob", "dave"])
        meta = B.load_meta(sid)
        self.assertTrue(B.chat_is(sid))         # by this process, whatever the box writes in the meta
        folders = {"folders": [{"id": "f1", "parent": None, "shared_with": ["erin"], "shared_read": []}], "assign": {sid: "f1"}}
        with mock.patch.object(B, "_folders_cached", lambda: folders):
            self.assertEqual(B.share_mode(dict(meta, chat=False), "erin"), "read")      # the folder's too
            B._chat_unrecorded.clear()          # over a restart
            self.assertFalse(B.chat_is(sid))
            self.assertEqual(B.share_mode(meta, "erin"), "read")
            self.assertEqual(B.share_mode(dict(meta, chat=False), "erin"), "write")     # one with the screen: as ever
        self.assertEqual((meta["stopped"], meta["shared_with"], meta["shared_read"]), (True, [], ["carol", "bob", "dave"]))
        self.assertEqual([B.share_mode(meta, u) for u in ("bob", "dave", "carol")], ["read"] * 3)

    def test_a_meta_not_put_back_leaves_the_chat_record(self):
        sid, body = self.ended("mail-tui", archived=False, shared_with=["bob"], shared_read=[])
        B.chat_record_remove(sid)
        with mock.patch.object(B._ResumeUndo, "_meta_back", mock.Mock(side_effect=OSError, __name__="_meta_back")), \
                mock.patch.object(self, "breaks", ("respawn-pane", "rc")), self.assertRaises(RuntimeError):
            B.create_session(**body)
        self.assertTrue(B.chat_is(sid))
        self.assertEqual(B.share_mode(B.load_meta(sid), "bob"), "read")

    def test_a_pane_not_known_to_be_ended(self):
        """The chat says so, and an Email chat's co-workers of a screen stay readers, its folder's too."""
        plain = B.tmux_exec
        for kind in ("mail-tui", "claude-chat"):
            for new_id in (False, True):
                for how, left in (("can't find session: x", False), ("no server running on /tmp/x", False),
                                  ("error connecting to /tmp/x (No such file or directory)", False),
                                  ("error connecting to /tmp/x (Permission denied)", True), ("", True), (None, True)):
                    with self.subTest(kind=kind, new_id=new_id, how=how):
                        sid, body = self.ended(kind, archived=False, shared_with=["bob"], shared_read=["carol"])
                        if kind == "mail-tui":
                            B.chat_record_remove(sid)       # it had the screen
                            B.save_meta(sid, dict(B.load_meta(sid), chat=False))
                        was = self.held(sid)
                        folders = {"folders": [{"id": "f1", "parent": None, "shared_with": ["dave"], "shared_read": []}],
                                   "assign": {sid: "f1"}}

                        def tmux(loc, args, **kw):
                            if args[0] == "kill-session" and args[-1][0] == "=":
                                if how is None:
                                    raise subprocess.TimeoutExpired(args, 15)
                                return subprocess.CompletedProcess(args, 1, "", how)
                            if args[0] == "respawn-pane":
                                return subprocess.CompletedProcess(args, 1, "", "no")
                            return plain(loc, args, **kw)
                        with mock.patch.multiple(B, tmux_exec=tmux, _folders_cached=lambda: folders,
                                                 _quiesce_session=lambda *a, **k: not new_id):
                            with self.assertRaises(RuntimeError):
                                B.create_session(**body)
                            meta = B.load_meta(sid)
                            modes = [B.share_mode(meta, u) for u in ("bob", "carol", "dave")]
                        said = [e.get("text") for e in self.events(sid)]
                        self.assertEqual(B.RESUME_PANE_NOTE in said, left)
                        self.assertTrue(meta["stopped"])
                        if kind == "mail-tui" and left and not new_id:
                            self.assertEqual((modes, meta["shared_with"], B.chat_is(sid)), (["read"] * 3, [], True))
                        else:
                            self.assertEqual((self.held(sid), modes), (was, ["write", "read", "write"]))
                        B.create_session(**body)            # and ↻ goes through
                        __import__("shutil").rmtree(B.session_dir(sid))
                        B.chat_record_remove(sid)

    def test_a_talktos_wake_of_an_archived_one(self):
        sid, _ = self.ended("claude-chat")
        was = self.held(sid)
        with mock.patch.object(self, "breaks", ("respawn-pane", "rc")):
            self.assertIsNone(B._wake_for_talkto(sid, B.load_meta(sid)))
        self.assertEqual((self.held(sid), self.restored), (was, []))
        self.assertEqual(B._wake_for_talkto(sid, B.load_meta(sid)), sid)
        self.assertEqual((B.load_meta(sid)["archived"], self.restored), (False, [sid]))

    def test_root_is_asked_once_it_is_out_of_the_archive(self):
        """Root reads the meta as soon as the request is there, and drops the wake of an archived one."""
        def locked(*a, **k):
            raise B.UnlockRequired("closed", "root")
        for asked in (True, False, OSError):
            with self.subTest(asked=asked):
                self.restored.clear()
                sid, _ = self.ended("claude-root", claude_cwd=str(self.folder))
                was, seen = B.load_meta(sid), []

                def ask(s, *a, **k):
                    seen.append(B.load_meta(s)["archived"])
                    if asked is OSError:
                        raise OSError
                    return asked
                with mock.patch.multiple(B, require_unlock_if_outside_sandbox=locked, _ask_root_to_wake=ask):
                    if asked is OSError:
                        self.assertRaises(OSError, B._wake_for_talkto, sid, was)
                    else:
                        self.assertEqual(B._wake_for_talkto(sid, was), B.WAKE_BY_ROOT if asked else None)
                now = B.load_meta(sid)
                self.assertEqual(seen, [False])
                if asked is True:
                    self.assertEqual((now["archived"], "archived_with" in now, self.restored), (False, False, [sid]))
                else:
                    now.pop("archived_ts", None)
                    self.assertEqual((now, self.restored), (was, []))

    def test_a_line_that_cannot_be_written_keeps_nothing_of_the_new_one(self):
        sid, body = self.ended("mail-tui", shared_with=["bob"])
        B._mail_chat_cowork_put(sid, "bob", True)
        was, real, plain = self.held(sid), B.append_event, B.tmux_exec

        def say(s, ev, **k):
            if ev.get("text") == B.RESUME_PANE_NOTE:
                raise OSError
            return real(s, ev, **k)

        def tmux(loc, args, **kw):
            return (subprocess.CompletedProcess(args, 1, "", "?") if args[0] in ("respawn-pane", "kill-session")
                    else plain(loc, args, **kw))
        with mock.patch.multiple(B, append_event=say, tmux_exec=tmux, _quiesce_session=lambda *a, **k: False), \
                self.assertRaises(RuntimeError):
            B.create_session(**body)
        self.assertEqual(self.held(sid), was)

    def test_a_new_ones_failed_start_leaves_nothing(self):
        with mock.patch.object(self, "breaks", ("respawn-pane", "rc")), self.assertRaises(RuntimeError):
            B.create_session("claude-chat", "x")
        self.assertEqual(os.listdir(B.SESSIONS_DIR), [])


if __name__ == "__main__":
    unittest.main()
