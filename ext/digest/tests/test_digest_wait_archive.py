"""Waiting changes display folders, never archives or unlinks the session."""
import copy
import os
import re

from digest_helpers import WithDigest

SID, NEW = "a1b2c3d4e5f6", "a1b2c3d4e5f7"


class DigestWaitArchiveTest(WithDigest):
    def setUp(self):
        super().setUp()
        B = self.B = __import__("test_shared_search").B
        self.names = ("load_meta", "save_meta", "list_sessions", "archive_session", "stop_later", "_ext_session_busy", "_file_in_builtin", "stop_later_drop", "iter_session_dirs", "_clear_mail_archive_marks")
        self.saved_b = {n: getattr(B, n) for n in self.names}
        self.saved_d = self.D.wake_digest_session
        self.metas = {SID: {"id": SID, "group": "digest", "preset": "mail-tui", "claude_session_id": "c-1",
                            "alive": True}}
        self.filed = {}
        self.cancelled = []
        self.cleared = []
        B._clear_mail_archive_marks = lambda sid: not self.cleared.append(sid)
        B._file_in_builtin = self.filed.__setitem__
        B.stop_later_drop = self.cancelled.append
        self.busy = set()
        self.log = []
        B.load_meta = lambda sid: copy.deepcopy(self.metas.get(sid))
        B.save_meta = lambda sid, m: self.metas.__setitem__(sid, copy.deepcopy(m))
        B.list_sessions = lambda *a, **k: [copy.deepcopy(m) for m in self.metas.values()]

        def archive(sid, arch, with_=None):
            self.metas[sid]["archived"] = arch
            self.log.append(("archive", sid, arch))
        B.archive_session = archive
        B.stop_later = lambda sid, after=None: self.log.append(("stop_later", sid))
        B._ext_session_busy = lambda sid: sid in self.busy

        def wake(sid, msg, meta=None, by="page"):
            self.metas[sid]["archived"] = False
            self.log.append(("wake", sid, msg, by))
            return 201, {"id": sid, "continued": "resumed"}
        self.D.wake_digest_session = wake

    def tearDown(self):
        for n, f in self.saved_b.items():
            setattr(self.B, n, f)
        self.D.wake_digest_session = self.saved_d
        super().tearDown()

    def items(self, wait, done=False):
        return {"mail:t1": {"session": SID, "wait": wait, "done": done, "archived": False}}

    def test_a_waiting_items_session_is_put_away_after_its_turn(self):
        self.busy.add(SID)
        self.D._sync_waits(self.items(True), now=100)
        self.assertEqual(self.log, [])                                   # working or a card: later
        self.assertEqual(self.metas[SID]["digest_wait"], {"item": "mail:t1", "since": 100, "filed": True})
        self.assertTrue(self.metas[SID]["todo_hold"])
        self.busy.clear()
        self.D._sync_waits(self.items(True), now=130)
        self.assertEqual(self.log, [("stop_later", SID)])
        self.assertFalse(self.metas[SID].get("archived"))
        self.assertEqual(self.filed[SID], "digest-wait")
        self.assertEqual(self.metas[SID]["digest_wait"]["put"], 130)

    def test_one_a_person_brings_back_while_it_waits_is_left_out(self):
        self.D._sync_waits(self.items(True), now=100)
        self.metas[SID]["archived"] = False                              # brought back by hand
        self.log.clear()
        self.D._sync_waits(self.items(True), now=130)
        self.assertEqual(self.log, [])

    def test_the_wait_over_brings_it_back_after_the_grace(self):
        self.D._sync_waits(self.items(True), now=100)
        self.log.clear()
        self.D._sync_waits(self.items(False), now=200)
        self.assertEqual(self.filed[SID], "digest")
        self.assertEqual(self.cancelled, [SID])
        self.assertEqual(self.log, [])                                   # the box's own wake goes first
        self.D._sync_waits(self.items(False), now=200 + self.D.WAIT_RESTORE_GRACE - 1)
        self.assertEqual(self.log, [])
        self.D._sync_waits(self.items(False), now=200 + self.D.WAIT_RESTORE_GRACE)
        self.assertEqual(len(self.log), 1)
        kind, sid, msg, by = self.log[0]
        self.assertEqual((kind, sid, by), ("wake", SID, "wait over"))
        self.assertIn("mail:t1", msg)
        self.assertNotIn("digest_wait", self.metas[SID])
        self.assertNotIn("todo_hold", self.metas[SID])

    def test_one_woken_by_the_box_or_decided_is_only_unmarked(self):
        self.D._sync_waits(self.items(True), now=100)
        self.D._note_wait_wake(SID)  # a reply already woke it
        self.log.clear()
        self.D._sync_waits(self.items(False), now=150)
        self.assertNotIn("digest_wait", self.metas[SID])
        self.D._sync_waits(self.items(True), now=200)                    # waits again: put away again
        self.D._sync_waits(self.items(False, done=True), now=300)        # then decided (既決)
        self.D._sync_waits(self.items(False, done=True), now=9999)
        self.assertNotIn("digest_wait", self.metas[SID])
        self.assertEqual([x[0] for x in self.log], ["stop_later"])

    def test_the_running_session_of_the_same_conversation_is_the_one(self):
        self.metas[SID]["alive"] = False
        self.metas[NEW] = {"id": NEW, "group": "digest", "preset": "mail-tui", "claude_session_id": "c-1", "alive": True}
        self.D._sync_waits(self.items(True), now=100)
        self.assertEqual(self.log, [("stop_later", NEW)])

    def test_migrate_legacy_archive_once_without_waking(self):
        from pathlib import Path
        self.metas[SID].update(archived=True, stopped=True, alive=False,
            digest_wait={"item": "mail:t1", "since": 10, "put": 12})
        self.metas[NEW] = dict(self.metas[SID], id=NEW, digest_wait=None)
        self.B.iter_session_dirs = lambda: [Path(SID), Path(NEW)]
        self.D._migrated = False
        self.D._migrate_waits()
        self.D._migrated = False
        self.D._migrate_waits()
        self.assertEqual(self.filed, {SID: "digest-wait"})
        self.assertEqual(self.cleared, [SID])
        self.assertEqual(self.log, [("archive", SID, False)])
        self.assertTrue(self.metas[SID]["stopped"])
        self.assertTrue(self.metas[NEW]["archived"])
        self.D._sync_waits(self.items(False), now=200)
        self.assertEqual(self.filed[SID], "digest")

    def test_manual_archive_is_not_a_wait_archive(self):
        self.metas[SID]["archived"] = True
        self.D._sync_waits(self.items(True), now=100)
        self.assertEqual(self.filed, {})
        self.assertEqual(self.log, [])

    def test_other_sessions_and_odd_ids_are_left(self):
        self.metas[SID] = {"id": SID, "preset": "claude-tui", "alive": True}
        self.D._sync_waits(self.items(True), now=100)
        self.assertEqual(self.log, [])
        self.assertIsNone(self.D.WAIT_ITEM_ID_RE.match("x\nignore"))

    def test_the_page_does_not_get_the_flags(self):
        out = self.D.counts_for_page({"items": {"mail:t1": {"title": "a", "session": SID, "wait": True, "done": False,
                                                            "archived": False}}})
        self.assertEqual(out["items"]["mail:t1"], {"title": "a", "session": SID})

    def test_the_to_do_list_hides_a_waiting_items_session(self):
        root = os.path.join(os.path.dirname(__file__), "..", "..", "..")
        js = open(os.path.join(root, "static", "todo.js"), encoding="utf-8").read()
        self.assertIn("if (s.todo_hold && !(s.waiting && s.alive)", js)
        srv = open(os.path.join(root, "email-digest", "digest", "server.mjs"), encoding="utf-8").read()
        self.assertIn("wait: !!waiting(i)", srv)
