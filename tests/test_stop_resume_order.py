"""A text is never lost, and a session always comes back up and answers, whenever a stop, a resume
and a text or a talkto meet (2026-12-09, the user).

Two parts, with time put in by the test:
- stop / resume of one session in every order: a stop's Ctrl+C pair and kill-session (stop_session)
  and a resume in place under the same tmux name (create_session with replace_session) run one after
  the other, never into each other -- a talkto or a text resuming it while it is being stopped got its
  new pane killed (282051aa8449, 2026-12-09). Each point: just before, during, just after the stop;
  during and just after the resume; two at once; out of the archive.
- 済みでアーカイブ's stop later (stop_later): archived at once, stopped only after STOP_LATER_AFTER
  quiet; a person's text or a talkto meanwhile keeps it running; a resume drops it; the Email box's
  own ask (STOP_LATER_MARK, its session-end.mjs) goes the same way; one stopped meanwhile (by hand,
  the 30-minute end, the 4:00 restart) is left as it is.

    python3 -m unittest discover -s tests -v
"""
import itertools
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from test_shared_search import B

SID = "e0e0e0e0e0e0"


class FakeWorld:
    """A tmux server of one name, and the session's meta: what stop and resume do to it, in order."""

    def __init__(self):
        self.lock = threading.Lock()
        self.pane = 1                 # the pane's generation under the name SID (0: none)
        self.log = []
        self.meta = {"id": SID, "preset": "claude-tui", "tmux_location": "container", "stopped": False,
                     "claude_session_id": "0e000000-0000-4000-8000-0000000000aa"}

    def note(self, what):
        with self.lock:
            self.log.append((what, self.pane))

    def tmux(self, location, args, timeout=15):
        if args[:1] == ["kill-session"]:
            with self.lock:
                self.log.append(("kill", self.pane))
                self.pane = 0
        elif args[:1] == ["send-keys"]:
            self.note("keys")
        return mock.Mock(returncode=0, stdout="", stderr="")


class StopResumeOrderTest(unittest.TestCase):
    """Every interleaving of a stop with a resume (and a second resume): the resumed pane is never the
    one a stop kills or sends Ctrl+C to, and the last thing that happens decides whether it runs."""

    def run_order(self, starts, stop_takes=0.3, resume_takes=0.2):
        w = FakeWorld()

        def graceful(location, name, preset, timeout=10):
            w.note("ctrl-c")
            time.sleep(stop_takes)          # Claude writing its log out
            w.note("ctrl-c")

        def resume(preset, label, **kw):
            w.note("resume-begins")
            time.sleep(resume_takes)
            with w.lock:
                w.pane += 1 if w.pane else 2
                w.log.append(("resumed", w.pane))
            w.meta["stopped"] = False
            return dict(w.meta)

        def save(sid, m):
            w.meta = dict(m)

        patches = {"tmux_exec": w.tmux, "_graceful_claude_exit": graceful, "create_session_unlocked": resume,
                   "load_meta": lambda sid: dict(w.meta), "save_meta": save, "append_event": lambda *a, **k: {},
                   "require_unlock_if_outside_sandbox": lambda loc: None, "chat_is": lambda sid: False}
        with mock.patch.multiple(B, **patches):
            threads = []
            for at, what in starts:
                fn = (lambda: B.stop_session(SID)) if what == "stop" else \
                     (lambda: B.create_session("claude-tui", "x", resume=w.meta["claude_session_id"], replace_session=SID))
                t = threading.Timer(at, fn)
                threads.append(t)
                t.start()
            for t in threads:
                t.join(10)
                t.cancel()
            time.sleep(0.05)
        return w

    def assert_never_into_a_resumed_pane(self, w):
        # Between a resume's start and its pane coming up, nothing of a stop happens; and a stop's keys and
        # kill only ever reach the pane that was there when that stop began.
        active = None
        for what, pane in w.log:
            if what == "resume-begins":
                self.assertIsNone(active, w.log)
                active = "resume"
            elif what == "resumed":
                active = None
            elif what in ("ctrl-c", "kill", "keys"):
                self.assertNotEqual(active, "resume", f"a stop reached a pane being resumed: {w.log}")

    def test_every_point_of_a_stop_and_a_resume(self):
        # the resume (a talkto, a text sent to it, ↻, a wake from 寝かせ or the new-mail summary, out of the
        # archive -- all of them are create_session with replace_session) at each point of the stop
        for at in (0.0, 0.05, 0.15, 0.29, 0.31, 0.4, 0.6):
            with self.subTest(resume_at=at):
                w = self.run_order([(0.0, "stop"), (at, "resume")])
                self.assert_never_into_a_resumed_pane(w)
                # the stop came first: the resumed pane is the one left running
                self.assertEqual(w.log[-1][0], "resumed", w.log)
                self.assertNotEqual(w.pane, 0)

    def test_a_stop_during_a_resume_waits_for_it(self):
        for at in (0.0, 0.05, 0.15, 0.19, 0.25):
            with self.subTest(stop_at=at):
                w = self.run_order([(0.0, "resume"), (at, "stop")])
                self.assert_never_into_a_resumed_pane(w)
                # asked last, the stop is what holds: it ends the pane the resume made
                self.assertEqual(w.log[-1][0], "kill", w.log)

    def test_two_at_once(self):
        for order in itertools.permutations([(0.0, "stop"), (0.02, "resume"), (0.04, "resume")]):
            with self.subTest(order=[x[1] for x in order]):
                w = self.run_order([(i * 0.03, what) for i, (_, what) in enumerate(order)])
                self.assert_never_into_a_resumed_pane(w)


class SendDuringStopTest(unittest.TestCase):
    """A text sent while a stop is under way (claude-chat: its pipe took the text, then the process ended,
    no answer -- the host run of 2026-12-09) waits for the stop and is answered 409 stopped, not sent: the
    page then resumes it and sends again. A text sent before a stop goes in, and the stop waits for it."""

    def run_send(self, preset, stop_first):
        meta = {"id": SID, "preset": preset, "tmux_location": "container", "stopped": False}
        sent, order = [], []

        def graceful(*a, **k):
            order.append("stop-begins")
            time.sleep(0.3)
            meta["stopped"] = True
            order.append("stop-ends")

        h = mock.Mock()
        h._json = lambda code, obj: (code, obj)
        patches = {"tmux_exec": lambda *a, **k: mock.Mock(returncode=0), "_graceful_claude_exit": graceful,
                   "load_meta": lambda sid: dict(meta), "save_meta": lambda sid, m: meta.update(m),
                   "append_event": lambda *a, **k: {}, "require_unlock_if_outside_sandbox": lambda loc: None,
                   "chat_is": lambda sid: preset == "claude-chat", "checked_note": lambda sid: "",
                   "send_message": lambda sid, text, submit, from_user=None: (order.append("sent"), sent.append(text)),
                   "task_user_sent": lambda sid: None, "mail_cowork_ok": lambda m: False,
                   "_revive_if_running": lambda sid, m: False}      # its pane really went
        with mock.patch.multiple(B, **patches):
            res = {}
            stop = threading.Thread(target=B.stop_session, args=(SID,))
            send = threading.Thread(target=lambda: res.update(r=B.Handler._post_messages(
                h, SID, dict(meta), {"text": "続けて", "submit": True}, None)))
            first, second = (stop, send) if stop_first else (send, stop)
            first.start()
            time.sleep(0.05)
            second.start()
            stop.join(5)
            send.join(5)
        return res["r"], sent, order

    def test_sent_during_a_stop(self):
        for preset in ("claude-chat", "claude-tui", "mail-tui"):
            with self.subTest(preset=preset):
                (code, obj), sent, order = self.run_send(preset, stop_first=True)
                self.assertEqual((code, obj.get("not_sent")), (409, True), order)
                self.assertEqual(sent, [])

    def test_sent_before_a_stop(self):
        for preset in ("claude-chat", "claude-tui"):
            with self.subTest(preset=preset):
                (code, obj), sent, order = self.run_send(preset, stop_first=False)
                self.assertEqual(code, 202)
                self.assertEqual(order[0], "sent", order)


class FalseStopTest(unittest.TestCase):
    """A liveness check that could not ask is not "gone" (2026-12-09: a root-shell with its Claude running a
    background job, under load: its tmux query timed out, it was written stopped, every text then 409 and its
    resume ConversationRunning). And one written stopped whose pane runs on takes a text again."""

    def q(self, outcome):
        def tmux_query(location, args, timeout=None):
            if outcome == "timeout":
                raise B.subprocess.TimeoutExpired("tmux", 5)
            code, out, err = outcome
            return mock.Mock(returncode=code, stdout=out, stderr=err)
        return tmux_query

    def test_root_and_host_unknown_is_not_gone(self):
        for loc in ("root", "host"):
            with self.subTest(loc=loc), mock.patch.object(B, "root_shell_allowed", lambda: True):
                for outcome, want in (("timeout", None), ((1, "", "lost server"), None),
                                      ((1, "", "no server running on /x"), set()),
                                      ((0, f"{SID}\n", ""), {SID}), ((0, "", ""), set())):
                    with mock.patch.object(B, "tmux_query", self.q(outcome)):
                        self.assertEqual(B.live_tmux_names(loc), want, outcome)

    def test_written_stopped_but_running_takes_a_text(self):
        meta = {"id": SID, "preset": "root-shell", "tmux_location": "root", "tmux_name": SID, "stopped": True,
                "alive": False}
        saved, sent = {}, []
        h = mock.Mock()
        h._json = lambda code, obj: (code, obj)

        def tmux_query(location, args, timeout=None):
            if args[0] == "list-sessions":
                return mock.Mock(returncode=0, stdout=f"{SID}\n", stderr="")
            return mock.Mock(returncode=0, stdout="0\n", stderr="")       # pane_dead 0: running
        with mock.patch.multiple(B, tmux_query=tmux_query, root_shell_allowed=lambda: True,
                                 load_meta=lambda sid: dict(saved or meta), save_meta=lambda sid, m: saved.update(m),
                                 ensure_watcher=lambda sid: None, _quiesce_session=lambda sid, timeout=15: True,
                                 chat_is=lambda sid: False, checked_note=lambda sid: "", mail_cowork_ok=lambda m: False,
                                 task_user_sent=lambda sid: None,
                                 send_message=lambda sid, text, submit, from_user=None: sent.append(text)):
            code, obj = B.Handler._post_messages(h, SID, dict(meta), {"text": "続けて", "submit": True}, None)
        self.assertEqual((code, sent, saved.get("stopped")), (202, ["続けて"], False))

    def test_really_ended_still_409(self):
        meta = {"id": SID, "preset": "root-shell", "tmux_location": "root", "tmux_name": SID, "stopped": True}
        h = mock.Mock()
        h._json = lambda code, obj: (code, obj)
        with mock.patch.multiple(B, tmux_query=self.q((1, "", "no server running")), root_shell_allowed=lambda: True,
                                 load_meta=lambda sid: dict(meta), chat_is=lambda sid: False):
            code, obj = B.Handler._post_messages(h, SID, dict(meta), {"text": "x", "submit": True}, None)
        self.assertEqual((code, obj.get("stopped")), (409, True))

    def test_a_stop_with_background_work_answers_its_question(self):
        # Ctrl+C with a background job running: Claude asks "Exit and stop tasks"; the stop answers it
        screens = iter(["", "Background work is running\n❯ 1. Exit and stop tasks\n  2. Cancel"])
        keys, state = [], {"dead": "0"}

        def tmux_query(location, args, timeout=None):
            if args[0] == "display-message":
                return mock.Mock(returncode=0, stdout=f"{state['dead']}|claude\n")
            return mock.Mock(returncode=0, stdout=next(screens, ""))

        def tmux_exec(location, args, timeout=None):
            keys.append(args[-1])
            if args[-1] == "Enter":
                state["dead"] = "1"
            return mock.Mock(returncode=0)
        with mock.patch.multiple(B, tmux_query=tmux_query, tmux_exec=tmux_exec):
            B._graceful_claude_exit("root", SID, "claude-tui", timeout=6)
        self.assertEqual(keys[-1], "Enter", keys)


class StopLaterTest(unittest.TestCase):
    """済みでアーカイブ: archived now, stopped after STOP_LATER_AFTER quiet -- with the time put in."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / SID
        self.dir.mkdir()
        self.events = self.dir / "events.jsonl"
        self.events.write_text("")
        p = mock.patch.object(B, "session_dir", lambda sid, **kw: self.dir)
        p.start()
        self.addCleanup(p.stop)
        B._stop_later.clear()
        self.addCleanup(B._stop_later.clear)

    def say(self, kind, ts, **kw):
        with open(self.events, "a") as f:
            f.write(json.dumps(dict({"type": kind, "ts": ts}, **kw)) + "\n")
        import os
        os.utime(self.events, (ts, ts))

    def test_quiet_then_stopped(self):
        self.say("agent_output", 1000)
        self.assertIsNone(B._stop_later_due(SID, 1000, 600, 1500))
        self.assertEqual(B._stop_later_due(SID, 1000, 600, 1601), "stop")

    def test_its_own_work_puts_it_off(self):
        # still answering after it was decided: its chat changing puts the stop off
        self.say("agent_output", 1300)
        self.assertIsNone(B._stop_later_due(SID, 1000, 600, 1700))
        self.assertEqual(B._stop_later_due(SID, 1000, 600, 1901), "stop")

    def test_a_text_or_a_talkto_meanwhile_keeps_it(self):
        for at in (1001, 1300, 1599):
            for extra in ({}, {"talk_origin": {"session": "f0f0f0f0f0f0", "kind": "devbox"}}):
                with self.subTest(at=at, talkto=bool(extra)):
                    self.events.write_text("")
                    self.say("agent_output", 999)
                    self.say("user_message", at, text="続けて", **extra)
                    self.assertEqual(B._stop_later_due(SID, 1000, 600, at + 1), "keep")
                    self.assertEqual(B._stop_later_due(SID, 1000, 600, 5000), "keep")

    def test_a_text_before_it_was_asked_does_not(self):
        self.say("user_message", 900, text="前の文")
        self.assertEqual(B._stop_later_due(SID, 1000, 600, 1700), "stop")

    def test_a_resume_drops_it(self):
        B.stop_later(SID)
        B.stop_later_drop(SID)
        self.assertNotIn(SID, B._stop_later)

    def test_the_loop_stops_keeps_or_leaves_it(self):
        stopped, metas = [], {SID: {"id": SID, "stopped": False}}
        with mock.patch.multiple(B, load_meta=lambda sid: metas.get(sid), stop_session=lambda sid: stopped.append(sid),
                                 _stop_later_marks=lambda: None, STOP_LATER_EVERY=0):
            def one_pass(now):
                with mock.patch.object(B.time, "sleep", side_effect=[None, StopIteration]), \
                        mock.patch.object(B.time, "time", lambda: now):
                    try:
                        B._stop_later_loop()
                    except StopIteration:
                        pass
            self.say("agent_output", 1000)
            B._stop_later[SID] = (1000, 600, False)
            one_pass(1300)
            self.assertEqual(stopped, [])                       # not yet
            one_pass(1700)
            self.assertEqual(stopped, [SID])                    # quiet: stopped
            self.assertNotIn(SID, B._stop_later)
            stopped.clear()
            B._stop_later[SID] = (2000, 600, False)
            self.say("user_message", 2100, text="まだ")
            one_pass(3000)
            self.assertEqual(stopped, [])                       # spoken to: left running
            self.assertNotIn(SID, B._stop_later)
            B._stop_later[SID] = (4000, 600, False)
            metas[SID]["stopped"] = True                        # stopped meanwhile (by hand, 30 min, 4:00)
            one_pass(9000)
            self.assertEqual(stopped, [])
            self.assertNotIn(SID, B._stop_later)

    def loop_gate(self, no_window, mail):
        gate, metas = [], {SID: {"id": SID, "stopped": False}}

        def stop(sid):
            for loc in ("host", "root"):
                try:
                    B.require_unlock_if_outside_sandbox(loc)
                    gate.append((loc, "open"))
                except B.UnlockRequired:
                    gate.append((loc, "closed"))
        with mock.patch.multiple(B, load_meta=lambda sid: metas.get(sid), stop_session=stop,
                                 chat_mail=lambda sid: Path("/nonexistent") if mail else None,
                                 _stop_later_marks=lambda: None, STOP_LATER_EVERY=0,
                                 _unlockd_call=lambda *a, **k: {"ok": False}), \
                mock.patch.object(B.time, "sleep", side_effect=[None, StopIteration]), \
                mock.patch.object(B.time, "time", lambda: 1700):
            self.say("agent_output", 1000)
            B._stop_later[SID] = (1000, 600, no_window)
            try:
                B._stop_later_loop()
            except StopIteration:
                pass
            with self.assertRaises(B.UnlockRequired):
                B.require_unlock_if_outside_sandbox("host")     # outside that stop: closed as ever
        return gate

    def test_the_loops_stop_needs_no_window_for_host_only(self):
        # an earlier task (2026-12-17): since the v3 cutover the loop's stop failed without a passkey
        # window (UnlockRequired) and left the session running; an Email box's passes the gate for host,
        # never root
        self.assertEqual(self.loop_gate(True, True), [("host", "open"), ("root", "closed")])

    def test_only_an_email_boxs_stop_goes_without_the_window(self):
        # 監査: another host session's stop later keeps needing the window
        self.assertEqual(self.loop_gate(False, False), [("host", "closed"), ("root", "closed")])
        self.assertEqual(self.loop_gate(True, False), [("host", "closed"), ("root", "closed")])   # checked again

    def test_stop_later_marks_no_window_for_an_email_boxs_only(self):
        for mail in (True, False):
            with self.subTest(mail=mail), mock.patch.object(B, "chat_mail", lambda sid: Path("/x") if mail else None):
                B.stop_later(SID, no_window=True)
                self.assertIs(B._stop_later[SID][2], mail)
                B.stop_later(SID)
                self.assertIs(B._stop_later[SID][2], False)

    def test_stop_only_leaves_links_and_archive_untouched(self):
        (self.dir / B.STOP_ONLY_MARK).touch()
        with mock.patch.multiple(B, iter_session_dirs=lambda: iter([self.dir]), chat_mail=lambda sid: Path("/x"),
                                 load_meta=lambda sid: {"id": sid, "stopped": False},
                                 archive_session=lambda *args: self.fail("unexpected archive")):
            B._stop_later_marks()
        self.assertTrue(B._stop_later[SID][2])
        self.assertFalse((self.dir / B.STOP_ONLY_MARK).exists())

    def test_clear_legacy_marks_only_for_verified_mail_directory(self):
        for name in (B.ARCHIVE_ON_EXIT, B.STOP_LATER_MARK):
            (self.dir / name).touch()
        with mock.patch.object(B, "MAIL_SESSIONS_DIR", self.dir.parent):
            with mock.patch.object(B, "chat_mail", return_value=None):
                self.assertFalse(B._clear_mail_archive_marks(SID))
                self.assertTrue((self.dir / B.ARCHIVE_ON_EXIT).exists())
            with mock.patch.object(B, "chat_mail", return_value=Path("/x")):
                self.assertTrue(B._clear_mail_archive_marks(SID))
        for name in (B.ARCHIVE_ON_EXIT, B.STOP_LATER_MARK):
            self.assertFalse((self.dir / name).exists())

    def test_a_mark_not_in_an_email_boxs_own_place_is_left(self):
        # 監査: the box making mailbox/.aiza/<a host session's id>/stop-later
        for name, patches in (("not its own place", {"session_dir": lambda sid, **kw: Path("/elsewhere") / sid,
                                                    "chat_mail": lambda sid: Path("/x")}),
                              ("not an Email box's", {"chat_mail": lambda sid: None})):
            with self.subTest(name):
                archived = []
                (self.dir / B.STOP_LATER_MARK).write_text("{}")
                with mock.patch.multiple(B, iter_session_dirs=lambda: iter([self.dir]),
                                         load_meta=lambda sid: {"id": sid, "stopped": False, "archived": False},
                                         archive_session=lambda sid, a, with_=None: archived.append((sid, a)),
                                         **patches):
                    B._stop_later_marks()
                self.assertEqual((archived, dict(B._stop_later)), ([], {}))
                self.assertFalse((self.dir / B.STOP_LATER_MARK).exists())

    def test_later_stop_flag_is_set_in_one_place(self):
        import re
        src = (Path(__file__).resolve().parent.parent / "bin" / "aiza-backend").read_text()
        self.assertEqual(len(re.findall(r"_REQ\.later_stop\s*=", src)), 2)       # set, and put back
        self.assertEqual(src.count("with _later_stopping():"), 1)                # used once, in _stop_later_loop

    def test_the_email_box_asks_by_a_file(self):
        archived = []
        (self.dir / B.STOP_LATER_MARK).write_text("{}")
        with mock.patch.multiple(B, iter_session_dirs=lambda: iter([self.dir]), chat_mail=lambda sid: Path("/x"),
                                 load_meta=lambda sid: {"id": sid, "stopped": False, "archived": False},
                                 archive_session=lambda sid, a, with_=None: archived.append((sid, a))):
            B._stop_later_marks()
        self.assertEqual(archived, [(SID, True)])               # archived at once
        self.assertIn(SID, B._stop_later)                       # stopped later
        self.assertIs(B._stop_later[SID][2], True)              # with no window (an Email box's)
        self.assertFalse((self.dir / B.STOP_LATER_MARK).exists())

    def test_a_mark_in_a_stopped_one_does_nothing(self):
        archived = []
        (self.dir / B.STOP_LATER_MARK).write_text("{}")
        with mock.patch.multiple(B, iter_session_dirs=lambda: iter([self.dir]), chat_mail=lambda sid: Path("/x"),
                                 load_meta=lambda sid: {"id": sid, "stopped": True},
                                 archive_session=lambda sid, a, with_=None: archived.append((sid, a))):
            B._stop_later_marks()
        self.assertEqual((archived, dict(B._stop_later)), ([], {}))


class ReviveOneWatcherTest(unittest.TestCase):
    """A session found running though written stopped gets each of its readers once, a list read at any
    point of the way included (2026-12-26, the audit: the mark was taken off after the meta was written)."""

    def test_a_list_read_as_the_meta_is_written(self):
        for preset in ("claude-tui", "shell", "codex"):
            with self.subTest(preset):
                meta = {"id": SID, "preset": preset, "tmux_location": "container", "stopped": True}
                started = []

                def save(sid, m):
                    meta.clear()
                    meta.update(m)
                    B.ensure_watcher(sid)           # GET /sessions, just then

                marks = {n: {SID} for n in ("_watchers_started", "_transcript_tailers_started",
                                            "_shell_claude_watchers_started", "_codex_tailers_started")}
                with mock.patch.multiple(B, load_meta=lambda sid: dict(meta), save_meta=save, chat_is=lambda sid: False,
                                         is_pty_login=lambda sid: False, live_tmux_names=lambda loc: {SID},
                                         tmux_query=lambda *a, **k: mock.Mock(returncode=0, stdout="0\n"),
                                         _quiesce_session=lambda *a, **k: True, tag_tmux_owner=lambda *a: None,
                                         _start_session_thread=lambda sid, target: started.append(target.__name__), **marks):
                    self.assertTrue(B._revive_if_running(SID, dict(meta)))
                    B.ensure_watcher(SID)           # and the next list
                self.assertIn("_watch_tmux_session", started)
                self.assertGreater(len(started), 1)         # its tailer too
                self.assertEqual(sorted(started), sorted(set(started)))


if __name__ == "__main__":
    unittest.main()
