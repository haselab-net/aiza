"""A co-worker's ↻ on an ended session (POST /sessions/<id>/resume, 2026-12-07, a member: 共同作業で共有された
セッションも点から再開): decided by where the session's directory is, not by its meta, which the box can write
(the leak review). Resumed by the ↻ or by sending, without asking the owner, who is told
(2026-12-25). And a drives-capable machine's Claude started with no folder: the folder its log
recorded (ssh_conversation_cwd's path form). Only made-up sessions.

    python3 -m unittest test_shared_resume -v
"""
import contextlib
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import test_share_read
from test_shared_search import B
import codex_devbox_consent

SID = "dddd00000001"
CONV = "cccccccc-0000-0000-0000-000000000000"


class SharedResumeTest(unittest.TestCase):
    setUp_share = test_share_read.ShareReadTest.setUp
    tearDown_share = test_share_read.ShareReadTest.tearDown
    make = test_share_read.ShareReadTest.make
    call = test_share_read.ShareReadTest.call
    meta = test_share_read.ShareReadTest.meta

    def setUp(self):
        self.setUp_share()
        self.made = []
        self.home = tempfile.TemporaryDirectory()
        self.other = tempfile.TemporaryDirectory()

        self.pushes, self.lines = [], []

        def create_session(preset, label, **kw):
            self.made.append(dict(kw, preset=preset, label=label))
            meta = self.meta(SID)
            meta.update(stopped=False, spawned_by="eeee00000001")
            (self.root / SID / "meta.json").write_text(json.dumps(meta))
            return dict(meta, alive=True)
        self.store = codex_devbox_consent.Store(Path(self.other.name) / "launches")
        stubs = {"create_session": create_session, "SESSIONS_DIR": self.root, "SANDHOME": Path(self.home.name),
                 "HOST_SESSIONS_DIR": Path(self.other.name), "MAIL_SESSIONS_DIR": None,
                 "_devbox_consent_store": self.store, "_revive_if_running": lambda sid, meta: False,
                 "append_event": lambda sid, ev, **kw: self.lines.append((sid, ev["text"])),
                 "send_push_notification": lambda sid, msg, **kw: self.pushes.append((sid, msg))}
        self.saved.update({n: getattr(B, n) for n in stubs if n not in self.saved})
        for n, v in stubs.items():
            setattr(B, n, v)

    def tearDown(self):
        self.tearDown_share()
        self.home.cleanup()
        self.other.cleanup()

    def conversation(self):
        d = Path(self.home.name) / ".claude" / "projects" / "-home-someone-sandhome-work"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{CONV}.jsonl").write_text("{}\n")

    def resume(self, who="bob", **more):
        return self.call("POST", f"/sessions/{SID}/resume", who,
                         {"cwd": "/etc", "resume": "x", "cols": 80, "skip_permissions": True, **more})

    def test_a_co_worker_resumes_a_devbox_claude_from_its_record(self):
        self.conversation()
        self.make(SID, "claude-tui", "container", shared_with=["bob"], claude_session_id=CONV,
                  cwd="/home/someone/sandhome/work", skip_permissions=True, shared_ts={"bob": 1, "carol": 2})
        status, body = self.resume()
        self.assertEqual(status, 201, body)
        made = self.made[-1]
        self.assertEqual((made["preset"], made["cwd"], made["resume"], made["replace_session"], made["cols"]),
                         ("claude-tui", "/home/someone/sandhome/work", CONV, SID, 80))
        self.assertFalse(made["skip_permissions"])                           # never the meta's flag
        self.assertLessEqual(set(body), B.VIEWER_ROW_WRITE)

    def test_the_owner_is_told_and_the_chat_says_who(self):
        self.conversation()
        self.make(SID, "claude-tui", "container", label="secret plan", shared_with=["bob"], claude_session_id=CONV)
        self.assertEqual(self.resume(for_send=True)[0], 201)
        self.assertEqual(self.lines, [(SID, "共有の相手の bob さんが再開しました。" + B.SHARED_RESUME_ASKS)])
        (sid, message), = self.pushes
        self.assertEqual(sid, SID)
        self.assertNotIn("bob", message)                                     # nothing of it on a lock screen
        self.assertNotIn("secret", message)

    def test_as_before_without_confirmations_only_by_the_hosts_own_record(self):
        self.conversation()
        self.make(SID, "claude-tui", "container", shared_with=["bob"], claude_session_id=CONV)
        self.store.record(SID, True, "claude")
        self.assertEqual(self.resume()[0], 201)
        self.assertTrue(self.made[-1]["skip_permissions"])
        self.assertNotIn(B.SHARED_RESUME_ASKS, self.lines[-1][1])

    def again(self, **more):
        meta = self.meta(SID)
        meta.update(stopped=True, **more)
        (self.root / SID / "meta.json").write_text(json.dumps(meta))

    def test_no_record_asks_to_confirm_and_the_chat_says_so(self):
        self.conversation()
        self.make(SID, "claude-tui", "container", shared_with=["bob"], claude_session_id=CONV, skip_permissions=True)
        self.assertEqual(self.resume()[0], 201)
        self.assertFalse(self.made[-1]["skip_permissions"])
        self.assertIn(B.SHARED_RESUME_ASKS, self.lines[-1][1])
        self.again(skip_permissions=False)                                   # its owner had it ask: nothing changed
        self.assertEqual(self.resume()[0], 201)
        self.assertNotIn(B.SHARED_RESUME_ASKS, self.lines[-1][1])
        self.again(skip_permissions=True)
        self.store.record(SID, False, "claude")                              # started so, by the record
        self.assertEqual(self.resume()[0], 201)
        self.assertFalse(self.made[-1]["skip_permissions"])
        self.assertNotIn(B.SHARED_RESUME_ASKS, self.lines[-1][1])

    def test_a_record_that_cannot_be_written_leaves_no_older_one(self):
        self.store.record(SID, True, "claude")
        full = mock.patch.object(codex_devbox_consent.os, "replace", side_effect=OSError(28, "full"))
        with full:
            B._record_claude_launch(SID, False)
        self.assertIsNone(B._shared_resume_record(SID, "claude"))
        self.store.record(SID, True, "claude")
        with full, mock.patch.object(self.store, "forget", side_effect=OSError(30, "read-only")):
            B._record_claude_launch(SID, True)                               # the one that stays says the same
            with self.assertRaises(RuntimeError):
                B._record_claude_launch(SID, False)

    def test_a_record_of_the_other_kind_is_none(self):
        self.store.record(SID, True, "claude")
        self.assertEqual([B._shared_resume_record(SID, k) for k in ("claude", "codex")], [True, None])
        (self.store.directory / f"{SID}.json").write_text('{"skip": true}')  # from before it named one: a Codex's
        self.assertEqual([B._shared_resume_record(SID, k) for k in ("claude", "codex")], [None, True])

    def test_made_read_only_while_it_waits(self):
        self.conversation()
        self.make(SID, "claude-tui", "container", shared_with=["bob"], claude_session_id=CONV)
        out, op = [], B._session_op_lock(SID)
        with op:                                                             # a stop under way
            t = threading.Thread(target=lambda: out.append(B.shared_resume(SID, "bob", {})), daemon=True)
            t.start()
            time.sleep(.2)
            self.assertTrue(B._wake_lock.acquire(timeout=5))                 # the owner's other chats go on meanwhile
            B._wake_lock.release()
            meta = self.meta(SID)
            meta.update(shared_with=[], shared_read=["bob"])
            (self.root / SID / "meta.json").write_text(json.dumps(meta))
        t.join(5)
        self.assertEqual((out[0][0], self.made), (403, []))

    def test_a_talktos_wake_at_the_same_time_does_not_lock_up(self):
        """The two take _wake_lock and the session's lock in one order; through create_session's own two wrappers."""
        self.conversation()
        made = B.create_session

        def inner(preset, label, cwd=None, resume=None, skip_permissions=None, cols=None, rows=None,
                  replace_session=None):
            return made(preset, label, replace_session=replace_session)
        plan, both = B.shared_resume_plan, threading.Barrier(2)

        def meet():                                                          # both inside at once, if they can be
            with contextlib.suppress(threading.BrokenBarrierError):
                both.wait(.5)

        def slow_plan(*a):
            meet()
            return plan(*a)

        @contextlib.contextmanager
        def migration(*a):                                                   # _resume_after_stop, the session's lock held
            meet()
            yield

        def as_chat(*a):
            meet()
            return False
        for starter in ("co-worker", "owner"):
            with self.subTest(starter=starter), contextlib.ExitStack() as patches:
                both.reset()
                self.made.clear()
                self.make(SID, "claude-tui", "container", tree=self.root, shared_with=["bob"], claude_session_id=CONV,
                          cwd="/x")
                for name, value in (("create_session_unlocked", B._with_notice_registration(inner)),
                                    ("create_session", B._resume_after_stop(inner)), ("shared_resume_plan", slow_plan),
                                    ("reopen_as_chat", as_chat), ("_notice_ledger", mock.Mock()),
                                    ("stability_count", lambda *a: None), ("_group_paused", lambda g: False),
                                    ("_chat_file_lock", migration),
                                    ("_wake_lock", threading.RLock()), ("_session_op_locks", {})):    # its own: none stuck after
                    patches.enter_context(mock.patch.object(B, name, value))
                meta = B.load_meta(SID)
                first = ((lambda: B.shared_resume(SID, "bob", {})) if starter == "co-worker" else
                         (lambda: B.create_session("claude-tui", None, resume=CONV, replace_session=SID)))
                threads = [threading.Thread(target=f, daemon=True)
                           for f in (first, lambda: B._wake_for_talkto(SID, meta))]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join(5)
                self.assertEqual([t.is_alive() for t in threads], [False, False])
                if starter == "co-worker":
                    self.assertEqual(len(self.made), 1)
            import shutil
            shutil.rmtree(self.root / SID)

    def test_a_second_resume_is_sent_to_the_running_one(self):
        self.conversation()
        self.make(SID, "claude-tui", "container", shared_with=["bob"], claude_session_id=CONV)
        self.assertEqual(self.resume()[0], 201)
        status, body = self.resume()
        self.assertEqual((status, body["running_session"]), (409, SID))
        self.assertEqual((len(self.made), len(self.pushes)), (1, 1))

    def test_archived_unshared_and_deleted_are_not_resumed(self):
        self.conversation()
        self.make(SID, "claude-tui", "container", shared_with=["bob"], claude_session_id=CONV, archived=True)
        self.assertEqual(self.resume()[0], 403)
        meta = self.meta(SID)
        meta.update(archived=False, shared_with=[])
        (self.root / SID / "meta.json").write_text(json.dumps(meta))
        self.assertIn(self.resume()[0], (403, 404))
        import shutil
        shutil.rmtree(self.root / SID)
        self.assertIn(self.resume()[0], (403, 404))
        self.assertEqual((self.made, self.pushes), ([], []))

    def test_a_devbox_codex_needs_the_record_of_a_start_without_confirmations(self):
        self.make(SID, "codex-tui", "container", shared_with=["bob"])
        (self.root / SID / "codex-active.json").write_text(json.dumps({"session_id": CONV}))
        d = Path(self.home.name) / ".codex" / "sessions" / "2026"
        d.mkdir(parents=True)
        (d / f"rollout-x-{CONV}.jsonl").write_text("{}\n")
        self.assertEqual(self.resume()[0], 403)
        self.store.record(SID, False, "codex")
        self.assertEqual(self.resume()[0], 403)
        self.store.record(SID, True, "claude")
        self.assertEqual(self.resume()[0], 403)
        self.store.record(SID, True, "codex")
        self.assertEqual(self.resume()[0], 201)
        self.assertEqual((self.made[-1]["resume"], self.made[-1]["skip_permissions"]), (CONV, True))

    def test_a_devbox_meta_saying_another_kind_is_refused(self):
        """M1: a devbox Claude rewrites its meta's preset to the Email box's or the host's, then ↻."""
        self.conversation()
        for preset, location in (("mail-tui", "host"), ("host-shell", "host"), ("root-shell", "root"),
                                 ("claude-tui-somebox", "ssh:somebox")):
            self.make(SID, preset, location, tree=self.root, shared_with=["bob"], claude_session_id=CONV, launch="claude")
            self.assertEqual(self.resume()[0], 403, preset)
            with self.assertRaises(PermissionError, msg=preset):                # the place decides, whatever else refuses first
                B.shared_resume_plan(SID, self.meta(SID))
            import shutil
            shutil.rmtree(self.root / SID)
        self.assertEqual(self.made, [])

    def test_a_conversation_not_in_the_box_is_refused(self):
        self.make(SID, "claude-tui", "container", shared_with=["bob"], claude_session_id=CONV)
        self.assertEqual(self.resume()[0], 403)                               # no such record in the devbox
        self.assertEqual(self.made, [])

    def test_a_host_place_is_refused_window_or_not(self):
        self.conversation()
        B.SESSIONS_DIR = Path(self.other.name)                                # its directory is not the devbox's
        B.HOST_SESSIONS_DIR = self.root
        self.make(SID, "claude-tui", "container", shared_with=["bob"], claude_session_id=CONV)
        self.assertEqual(self.resume()[0], 403)
        self.assertEqual(self.made, [])

    def test_read_only_running_and_the_owner_are_refused(self):
        self.conversation()
        self.make(SID, "claude-tui", "container", shared_read=["bob"], claude_session_id=CONV)
        self.assertEqual(self.resume()[0], 403)
        meta = self.meta(SID)
        meta.update(shared_read=[], shared_with=["bob"], stopped=False)
        (self.root / SID / "meta.json").write_text(json.dumps(meta))
        self.assertEqual(self.resume()[0], 409)
        self.assertEqual(self.resume(None)[0], 400)
        self.assertIn(self.resume("carol")[0], (403, 404))                  # as every write route
        self.assertEqual(self.made, [])

    def test_the_folder_a_windows_log_recorded(self):
        for win, posix in (("C:\\Users\\guest", "/c/Users/guest"), ("D:\\", "/d"), ("d:/Projects/x", "/d/Projects/x"),
                           ("/c/Users/a", "/c/Users/a"), ("relative", None)):
            self.assertEqual(B._msys_path(win), posix, win)


if __name__ == "__main__":
    unittest.main()
