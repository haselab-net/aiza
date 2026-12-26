"""Moving a devbox Claude session into the Email box (2026-11-15).

    python3 -m unittest discover -s tests -v
"""
import json
import os
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from test_shared_search import B

CONV = "11111111-2222-3333-4444-555555555555"


class MoveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.sandhome, self.box = root / "sandhome", root / "mailbox"
        self.box.mkdir()
        proj = self.sandhome / ".claude" / "projects" / "-home-x-sandhome-work"
        proj.mkdir(parents=True)
        (proj / f"{CONV}.jsonl").write_text('{"type":"user","message":{"content":"hi"}}\n')
        self.meta = {"id": "aaaaaaaaaa01", "preset": "claude-tui", "label": "解析/図", "claude_session_id": CONV}
        self.created, self.stopped, self.archived, self.events = [], [], [], []
        names = ("MAILBOX", "SANDHOME", "load_meta", "stop_session", "create_session", "archive_session",
                 "append_event", "require_unlock_if_outside_sandbox", "time", "send_initial_message", "save_meta")
        self.saved = {k: getattr(B, k) for k in names}
        launcher = mock.patch.multiple(B, MAIL_PRESETS={"mail-tui"}, BOX_CHAT=__file__, BOX_CHAT_FILTER=__file__)
        launcher.start()
        self.addCleanup(launcher.stop)
        B.MAILBOX = {"dir": self.box}
        B.SANDHOME = self.sandhome
        B.load_meta = lambda sid: dict(self.meta) if sid == "aaaaaaaaaa01" else None
        B.stop_session = lambda sid: self.stopped.append(sid)
        B.create_session = lambda preset, label, **kw: self.created.append((preset, label, kw)) or {"id": "bbbbbbbbbb01"}
        B.archive_session = lambda sid, flag: self.archived.append((sid, flag))
        B.append_event = lambda sid, ev: self.events.append(ev)
        self.notes = []
        B.send_initial_message = lambda sid, text, unlock_key=None: self.notes.append((sid, text))
        B.save_meta = lambda sid, meta: None
        self.unlock = []
        B.require_unlock_if_outside_sandbox = lambda loc: self.unlock.append(loc)

        class T:
            @staticmethod
            def sleep(_s):
                pass

            @staticmethod
            def time():
                return 1794708000.0
        B.time = T

    def tearDown(self):
        self.doCleanups()  # undo nested chat patches before restoring the original backend
        for k, v in self.saved.items():
            setattr(B, k, v)
        self.tmp.cleanup()

    def prepare_chat(self):
        self.meta.update(preset="claude-chat", tmux_location="container")
        self.sid = self.meta["id"]
        def stop(sid):
            self.stopped.append(sid)
            self.meta["stopped"] = True
        def create(preset, label, **kw):
            self.created.append((preset, B._REQ.chat_shell, kw["resume"]))
            return {"id": "bbbbbbbbbb01", "chat": B._REQ.chat_shell}
        patch = mock.patch.multiple(B, stop_session=stop, create_session=create,
                                    spawn_kind_of=lambda sid: "devbox", chat_is=lambda sid: True,
                                    MAIL_PRESETS={"mail-tui"}, BOX_CHAT=__file__, BOX_CHAT_FILTER=__file__,
                                    list_tmux_sessions=lambda strict: set() if strict else None)
        patch.start()
        self.addCleanup(patch.stop)

    def test_missing_relay_keeps_legacy_source_running(self):
        with mock.patch.object(B, "BOX_CHAT_FILTER", "/nonexistent/filter"):
            with self.assertRaises(ValueError):
                B.move_to_mailbox(self.meta["id"])
        self.assertEqual(self.stopped, [])
        self.assertEqual(self.created, [])

    def test_move_chat(self):
        self.prepare_chat()
        before = getattr(B._REQ, "chat_shell", None)
        self.assertTrue(B.can_move_to_mailbox(self.meta))
        self.assertTrue(B.move_to_mailbox(self.sid)["chat"])
        self.assertEqual(self.created, [("mail-tui", True, CONV)])
        self.assertEqual(self.stopped, [self.sid])
        self.assertEqual(self.archived, [(self.sid, True)])
        self.assertIs(getattr(B._REQ, "chat_shell", None), before)

    def test_chat_requires_devbox_and_box_relay_before_stop(self):
        self.prepare_chat()
        for changes in (dict(spawn_kind_of=lambda s: "mail"), dict(chat_is=lambda s: False),
                        dict(BOX_CHAT_FILTER="/nonexistent/filter"), dict(MAIL_PRESETS=set())):
            with mock.patch.multiple(B, **changes), self.assertRaises(ValueError):
                B.move_to_mailbox(self.sid)
        self.assertFalse(self.stopped)

    def test_chat_recheck_and_failed_launch(self):
        self.prepare_chat()
        for live in (None, {self.sid}):
            with mock.patch.object(B, "list_tmux_sessions", lambda strict: live), self.assertRaises(ValueError):
                B.move_to_mailbox(self.sid)
        self.assertFalse(self.created)
        before = getattr(B._REQ, "chat_shell", None)
        with mock.patch.object(B, "create_session", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            B.move_to_mailbox(self.sid)
        self.assertIs(getattr(B._REQ, "chat_shell", None), before)
        self.assertFalse(self.archived)
        self.assertFalse(list(self.box.rglob("*.jsonl")))

    def test_chat_changed_during_last_tmux_query(self):
        self.prepare_chat()
        queries = []
        def live(strict):
            queries.append(strict)
            if len(queries) == 2:
                self.meta["claude_session_id"] = "other-id"
            return set()
        with mock.patch.object(B, "list_tmux_sessions", live), self.assertRaises(ValueError):
            B.move_to_mailbox(self.sid)
        self.assertFalse(self.created)
        self.assertFalse(self.archived)
        self.assertFalse(list(self.box.rglob("*.jsonl")))

    def test_chat_changed_during_stop(self):
        self.prepare_chat()
        def stop(sid):
            self.meta.update(stopped=True, claude_session_id="other-id")
        with mock.patch.object(B, "stop_session", stop), self.assertRaises(ValueError):
            B.move_to_mailbox(self.sid)
        self.assertFalse(self.created)

    def test_moves_into_a_box_folder(self):
        new = B.move_to_mailbox("aaaaaaaaaa01")
        self.assertEqual(new["id"], "bbbbbbbbbb01")
        self.assertEqual(self.unlock, ["host"])
        self.assertEqual(self.stopped, ["aaaaaaaaaa01"])
        preset, label, kw = self.created[0]
        self.assertEqual((preset, kw["cwd"], kw["resume"]), ("mail-tui", "work/解析-図", CONV))
        work = self.box / "work" / "解析-図"
        self.assertTrue(work.is_dir())
        copied = B.claude_project_dir(str(work), home=self.box) / f"{CONV}.jsonl"
        self.assertEqual(copied.read_text(), '{"type":"user","message":{"content":"hi"}}\n')
        self.assertEqual(os.stat(copied).st_mode & 0o777, 0o600)
        self.assertEqual(self.archived, [("aaaaaaaaaa01", True)])

    def test_what_goes_with_it(self):
        # R6 / 29 of aiza-verbs B (2026-12-05): its folder, link, team and 寝かせ go on; not its sharing
        old, new = "aaaaaaaaaa01", "bbbbbbbbbb01"
        doc = {"folders": [], "assign": {old: "f1"}}
        tasks = {old: {"state": "snooze", "until": 1794800000.0, "text": "返事"}}
        calls = []
        me = B.getpass.getuser()
        teams = [{"lead": {"owner": me, "session": "cccccccccc01"}, "helpers": [{"owner": me, "session": old}]}]
        with mock.patch.multiple(B, load_folders=lambda: doc, save_folders=lambda d: calls.append(("folders", dict(d["assign"]))),
                                 link_replace_member=lambda a, b: calls.append(("link", a, b)),
                                 load_task=lambda sid: tasks.get(sid),
                                 save_task=lambda sid, t: calls.append(("task", sid, t and t["state"])),
                                 _teams_now=lambda: teams,
                                 tree_help=lambda node, sid, lead=None: calls.append(("help", sid, lead))):
            B.move_to_mailbox(old)
        self.assertIn(("link", old, new), calls)
        self.assertIn(("folders", {old: "f1", new: "f1"}), calls)
        self.assertIn(("task", new, "snooze"), calls)
        self.assertIn(("task", old, None), calls)             # the archived original is not woken by it
        self.assertEqual(calls[-1], ("help", new, "cccccccccc01"))   # after the archive let the old one go
        self.assertNotIn("shared_with", self.created[0][2])

    def test_the_items_it_holds_go_too(self):
        # the 担当's decision (2026-12-05): its open items are held by the new one (relink, the store's
        # held history then ends the old entry and opens the new); the one it took on last goes last
        old, new = "aaaaaaaaaa01", "bbbbbbbbbb01"
        me = B.getpass.getuser()
        nodes = [{"id": "n000000000002", "links": {"session": old}, "owner": me, "linked_ts": 20},
                 {"id": "n000000000001", "links": {"session": old, "issue": "x"}, "owner": me, "linked_ts": 10},
                 {"id": "n000000000003", "links": {"session": old}, "owner": me, "state": "done"},
                 {"id": "n000000000004", "links": {"session": old}, "owner": me, "left": True},
                 {"id": "n000000000005", "links": {"session": old}, "owner": "someone", "session_owner": "someone"}]
        ups = []

        def tree_call(req):
            if req["op"] == "list":
                return {"nodes": nodes, "teams": []}
            ups.append(req)
            return {"ok": True}
        with mock.patch.multiple(B, tree_call=tree_call, _teams_now=lambda: []):
            B.move_to_mailbox(old)
        self.assertEqual([(u["id"], u["links"], u["relink"]) for u in ups],
                         [("n000000000001", {"session": new, "issue": "x"}, True),
                          ("n000000000002", {"session": new}, True)])

    def test_a_resume_under_a_new_id_takes_them_too(self):
        self.assertIn("branch", B.CARRY_OVER["resume"])
        self.assertIn("branch", B.CARRY_OVER["mailbox"])

    def test_second_move_gets_its_own_folder(self):
        (self.box / "work" / "解析-図").mkdir(parents=True)
        B.move_to_mailbox("aaaaaaaaaa01")
        self.assertEqual(self.created[0][2]["cwd"], "work/解析-図-2")

    def test_failed_start_leaves_nothing_and_can_be_retried(self):
        def broken(preset, label, **kw):
            raise RuntimeError("the box did not start")
        B.create_session = broken
        with self.assertRaises(RuntimeError):
            B.move_to_mailbox("aaaaaaaaaa01")
        self.assertFalse((self.box / "work" / "解析-図").exists())
        self.assertEqual(list(self.box.glob(f".claude/projects/*/{CONV}.jsonl")), [])
        self.assertEqual(self.archived, [])
        B.create_session = lambda preset, label, **kw: self.created.append((preset, label, kw)) or {"id": "bbbbbbbbbb01"}
        B.move_to_mailbox("aaaaaaaaaa01")
        self.assertEqual(self.created[0][2]["cwd"], "work/解析-図")

    def test_moved_is_marked(self):
        B.move_to_mailbox("aaaaaaaaaa01")
        self.assertTrue(any("devbox から移した" in e.get("text", "") for e in self.events))

    def test_the_box_claude_is_told(self):
        import threading
        B.move_to_mailbox("aaaaaaaaaa01")
        for th in threading.enumerate():
            if th is not threading.current_thread() and th.daemon:
                th.join(timeout=1)
        self.assertTrue(any(sid == "bbbbbbbbbb01" and "確かめ直して" in t for sid, t in self.notes))

    def test_links_in_the_box_are_not_followed(self):
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        (self.box / "work").symlink_to(outside)
        with self.assertRaises(OSError):
            B.move_to_mailbox("aaaaaaaaaa01")
        self.assertEqual(list(outside.iterdir()), [])

    def test_invisible_characters_dropped_from_the_folder(self):
        self.meta["label"] = "a\u202eb\u200bc"
        B.move_to_mailbox("aaaaaaaaaa01")
        self.assertEqual(self.created[0][2]["cwd"], "work/abc")

    def test_too_large_is_not_moved(self):
        saved = B.MOVE_MAX_BYTES
        B.MOVE_MAX_BYTES = 10
        try:
            with self.assertRaises(ValueError):
                B.move_to_mailbox("aaaaaaaaaa01")
        finally:
            B.MOVE_MAX_BYTES = saved
        self.assertEqual(self.created, [])

    def test_only_devbox_claude(self):
        self.meta["preset"] = "mail-tui"
        with self.assertRaises(ValueError):
            B.move_to_mailbox("aaaaaaaaaa01")
        self.meta.update(preset="claude-tui", tmux_location="host")
        with self.assertRaises(ValueError):
            B.move_to_mailbox("aaaaaaaaaa01")
        self.assertEqual(self.created, [])

    def test_unlock_first(self):
        def locked(loc):
            raise B.UnlockRequired("host", "user")
        B.require_unlock_if_outside_sandbox = locked
        with self.assertRaises(B.UnlockRequired):
            B.move_to_mailbox("aaaaaaaaaa01")
        self.assertEqual(self.stopped, [])                 # nothing changed


if __name__ == "__main__":
    unittest.main()
