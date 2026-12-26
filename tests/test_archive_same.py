"""The same archive whichever way it comes (2026-12-04, the deployment notes; the
user's D2): what aiza-spawn made goes with its parent -- archived by hand, by
archive-on-exit, or deleted -- and comes back when the parent is restored (not
one archived on its own); a folder archived archives what is in it and
restoring it restores those; a resume under a new id keeps the spawn rows.

    cd tests && python3 -m unittest test_archive_same
"""
import json
import time
import unittest

from test_spawn import B, SpawnTest


class ArchiveSameTest(unittest.TestCase):
    setUp_base = SpawnTest.setUp
    tearDown_base = SpawnTest.tearDown
    session = SpawnTest.session
    new = SpawnTest.new

    def setUp(self):
        self.setUp_base()
        self.parent = self.session(self.host, "aaaaaaaab001", "root-shell")

    def tearDown(self):
        self.tearDown_base()

    def child(self):
        req = {"op": "new", "kind": "devbox", "label": "仕事", "task": "これを調べて"}
        self.assertEqual(B.spawn_from_session(self.parent, req)[0], "ok")
        return self.created[-1][0]

    def archived(self, sid):
        return bool(B.load_meta(sid).get("archived"))

    def test_restoring_the_parent_restores_what_went_with_it(self):
        a, b = self.child(), self.child()
        B.archive_session(b, True)                       # on its own, before
        B.archive_session(self.parent, True)
        self.assertTrue(self.archived(a))
        self.assertEqual(B.load_meta(a).get("archived_with"), self.parent)
        self.assertIsNone(B.load_meta(b).get("archived_with"))
        B.archive_session(self.parent, False)
        self.assertFalse(self.archived(a))
        self.assertNotIn("archived_with", B.load_meta(a))
        self.assertTrue(self.archived(b))                # stays where it was put

    def test_archive_on_exit_takes_the_children(self):
        a = self.child()
        (B.session_dir(self.parent) / B.ARCHIVE_ON_EXIT).write_text("")
        m = B.load_meta(self.parent)
        m.update(stopped=True, alive=False)
        self.saved["save_meta"](self.parent, m)         # the real one (SpawnTest stubs it)
        self.assertTrue(self.archived(self.parent))
        for _ in range(50):                              # off save_meta's thread
            if self.archived(a):
                break
            time.sleep(0.05)
        self.assertTrue(self.archived(a))

    def test_deleting_the_parent_archives_the_children(self):
        a = self.child()
        m = B.load_meta(self.parent)
        m.update(stopped=True, alive=False)
        B.save_meta(self.parent, m)
        B.delete_session(self.parent)
        self.assertTrue(self.archived(a))

    def test_deleting_takes_what_it_left_outside(self):
        # 28 of aiza-verbs B (2026-12-05): its folder, its spawn record, its open cards
        a = self.child()
        B.apply_folder_ops([{"op": "put", "folder": {"id": "f9", "name": "F"}, "before": "end"},
                            {"op": "assign", "session": a, "folder": "f9"}])
        B._gate_path(a).write_text("{}")
        B.ASK_ANSWERS_DIR.mkdir(parents=True, exist_ok=True)
        (B.ASK_ANSWERS_DIR / f"{a}.json").write_text("{}")
        m = B.load_meta(a)
        m.update(stopped=True, alive=False)
        B.save_meta(a, m)
        B.delete_session(a)
        self.assertNotIn(a, B.load_folders()["assign"])
        self.assertNotIn(a, B._load_spawned())
        self.assertFalse(B._gate_path(a).exists())
        self.assertFalse((B.ASK_ANSWERS_DIR / f"{a}.json").exists())

    def test_a_new_id_keeps_the_spawn_rows(self):
        a = self.child()
        new = self.session(self.host, "aaaaaaaab002", "root-shell")
        B.spawn_replace_member(self.parent, new)
        self.assertEqual(B._load_spawned()[a]["parent"], new)

    def test_a_folder_takes_its_sessions_and_gives_them_back(self):
        a, b = self.child(), self.child()
        B.apply_folder_ops([{"op": "put", "folder": {"id": "f1", "name": "F"}, "before": "end"},
                            {"op": "put", "folder": {"id": "f2", "name": "G", "parent": "f1"}, "before": "end"},
                            {"op": "assign", "session": a, "folder": "f2"},
                            {"op": "assign", "session": b, "folder": "f1"}])
        B.archive_session(b, True)
        B.apply_folder_ops([{"op": "put", "folder": {"id": "f1", "archived": True}}])
        self.assertTrue(self.archived(a))
        self.assertEqual(B.load_meta(a).get("archived_with"), "folder:f1")
        B.apply_folder_ops([{"op": "put", "folder": {"id": "f1", "archived": False}}])
        self.assertFalse(self.archived(a))
        self.assertTrue(self.archived(b))

    def test_a_folder_share_is_recorded_with_its_time(self):
        rows, dms = [], []
        saved = B.research_log, B.notify_share_discord
        B.research_log = lambda kind, session=None, node=None, **f: rows.append((kind, f))
        B.notify_share_discord = lambda target, user: dms.append((target, user))
        try:
            B.apply_folder_ops([{"op": "put", "folder": {"id": "f1", "name": "F"}, "before": "end"},
                                {"op": "share", "id": "f1", "username": "*", "mode": "read"}])
            B.apply_folder_ops([{"op": "share", "id": "f1", "username": "root", "mode": "write"}])
            B.apply_folder_ops([{"op": "share", "id": "f1", "username": "root", "mode": "read"}])   # a change: no DM
        finally:
            B.research_log, B.notify_share_discord = saved
        self.assertEqual(rows, [("share", {"folder": "f1", "action": "add", "to": "*", "mode": "read"}),
                                ("share", {"folder": "f1", "action": "add", "to": "root", "mode": "write"}),
                                ("share", {"folder": "f1", "action": "change", "to": "root", "mode": "read"})])
        self.assertEqual(dms, [("folder:f1", "root")])  # a new one by name only, as for a session
        f = next(x for x in B.load_folders()["folders"] if x["id"] == "f1")
        self.assertIn("*", f["shared_ts"])


if __name__ == "__main__":
    unittest.main()
