"""A spawned session that stopped 「済み」 is archived when its parent no longer
uses it (2026-12-01, the user via the aiza 担当, the deployment notes): at
once if the parent is stopped or archived; else after 4 hours with no --tell
from the parent and no trace of a person opening it. The parent's 「残す」
(at creation or later) keeps it; a stop that is not 済み keeps it. The
archive is the usual one (restorable), recorded in the research log.

    python3 -m unittest discover -s tests -v
"""
import json
import time
import unittest

from test_spawn import B, SpawnTest

H = 3600


class SpawnAutoArchiveTest(unittest.TestCase):
    setUp_base = SpawnTest.setUp
    tearDown_base = SpawnTest.tearDown
    session = SpawnTest.session
    new = SpawnTest.new

    def setUp(self):
        self.setUp_base()
        self.saved_rl = B.research_log
        self.research = []
        B.research_log = lambda kind, session=None, node=None, **f: self.research.append((kind, session, f))
        B._spawn_seen_at.clear()
        self.parent = self.session(self.host, "aaaaaaaab001", "root-shell")

    def tearDown(self):
        B.research_log = self.saved_rl
        self.tearDown_base()

    def child(self, keep=False):
        req = {"op": "new", "kind": "devbox", "label": "仕事", "task": "これを調べて", **({"keep": True} if keep else {})}
        self.assertEqual(B.spawn_from_session(self.parent, req)[0], "ok")
        return self.created[-1][0]

    def stop(self, sid, state="done", ago=0):
        self.running.discard(sid)
        m = B.load_meta(sid)
        m.update(stopped=True, alive=False, ended_ts=time.time() - ago)
        B.save_meta(sid, m)
        (B.session_dir(sid) / B.TASK_FILENAME).write_text(json.dumps({"state": state, "text": "", "ts": time.time() - ago}))

    def archived(self, sid):
        return bool(B.load_meta(sid).get("archived"))

    def test_parent_stopped_archives_at_once(self):
        c = self.child()
        self.stop(c)
        self.assertEqual(B.spawn_auto_archive_once(), [])          # the parent still runs: wait
        pm = B.load_meta(self.parent)
        pm["stopped"] = True
        B.save_meta(self.parent, pm)
        self.assertEqual(B.spawn_auto_archive_once(), [c])
        self.assertTrue(self.archived(c))
        self.assertEqual(self.research, [("spawn_auto_archive", c, {"why": "parent"})])
        B.archive_session(c, False)                                  # restorable as any archive
        self.assertFalse(self.archived(c))

    def test_back_from_the_archive_it_helps_its_parent_again(self):
        # 2026-12-10: archived 済み・放置, then resumed -- its parent's 🤝 helper again
        c = self.child()
        self.stop(c, ago=5 * H)
        self.assertEqual(B.spawn_auto_archive_once(), [c])
        calls = []
        B.tree_call = lambda req: {"ok": True, "teams": []} if req.get("op") == "list" else calls.append(req) or {"ok": True}
        B.archive_session(c, False)
        self.assertEqual(calls, [{"op": "help", "lead": self.parent, "session": c, "spawn": True, "keep_branch": True}])
        # already its helper, or the parent archived: nothing
        calls.clear()
        B.tree_call = lambda req: ({"ok": True, "teams": [{"lead": {"owner": B.getpass.getuser(), "session": self.parent}, "helpers": [{"owner": B.getpass.getuser(), "session": c}]}]}
                                   if req.get("op") == "list" else calls.append(req) or {"ok": True})
        self.assertFalse(B.spawn_rejoin_parent(c))
        pm = B.load_meta(self.parent)
        pm["archived"] = True
        B.save_meta(self.parent, pm)
        B.tree_call = lambda req: {"ok": True, "teams": []} if req.get("op") == "list" else calls.append(req) or {"ok": True}
        self.assertFalse(B.spawn_rejoin_parent(c))
        self.assertEqual(calls, [])

    def test_parent_running_archives_after_four_hours_unused(self):
        c = self.child()
        self.stop(c, ago=3 * H)
        self.assertEqual(B.spawn_auto_archive_once(), [])
        self.assertEqual(B.spawn_auto_archive_once(now=time.time() + 1.1 * H), [c])
        self.assertEqual(self.research[-1][2], {"why": "idle"})

    def test_a_tell_or_a_person_opening_it_counts_again(self):
        c = self.child()
        self.stop(c, ago=5 * H)
        B._spawn_mark(c, told=time.time() - 1 * H)                 # the parent wrote to it an hour ago
        self.assertEqual(B.spawn_auto_archive_once(), [])
        B._spawn_mark(c, told=time.time() - 5 * H)
        B.spawn_seen(c)                                              # a person opened it now
        self.assertEqual(B.spawn_auto_archive_once(), [])
        self.assertEqual(B.spawn_auto_archive_once(now=time.time() + 4.1 * H), [c])

    def test_keep_at_creation_and_later(self):
        a = self.child(keep=True)
        b = self.child()
        self.assertEqual(B.spawn_from_session(self.parent, {"op": "keep", "id": b, "on": True})[0], "ok")
        self.assertIn("残す", B.spawn_from_session(self.parent, {"op": "list"})[1])
        for c in (a, b):
            self.stop(c, ago=10 * H)
        pm = B.load_meta(self.parent)
        pm["archived"] = True
        B.save_meta(self.parent, pm)
        self.assertEqual(B.spawn_auto_archive_once(), [])
        self.assertEqual(B.spawn_from_session(self.parent, {"op": "keep", "id": b, "on": False})[0], "ok")
        self.assertEqual(B.spawn_auto_archive_once(), [b])

    def test_only_the_parent_marks_keep(self):
        c = self.child()
        other = self.session(self.mail, "aaaaaaaab002", "mail-tui")
        self.assertEqual(B.spawn_from_session(other, {"op": "keep", "id": c, "on": True})[0], "denied")

    def test_a_stop_that_is_not_done_stays(self):
        for state in ("you", "snooze", "ai"):
            c = self.child()
            self.stop(c, state=state, ago=10 * H)
        self.assertEqual(B.spawn_auto_archive_once(now=time.time() + 10 * H), [])

    def test_done_alone_decides_even_running(self):
        # 2026-12-04 (#14): an Email box child is never stopped by aiza; 済み alone decides
        c = self.child()
        self.stop(c, ago=10 * H)
        self.running.add(c)
        m = B.load_meta(c)
        m.update(stopped=False, alive=True)
        B.save_meta(c, m)
        self.assertEqual(B.spawn_auto_archive_once(), [c])

    def test_tell_marks_told(self):
        c = self.child()
        self.assertEqual(B.spawn_from_session(self.parent, {"op": "tell", "id": c, "text": "続けて"})[0], "ok")
        self.assertAlmostEqual(B._load_spawned()[c]["told"], time.time(), delta=5)


class SpawnCliKeepTest(unittest.TestCase):
    def test_parse(self):
        import importlib.machinery
        import importlib.util
        from pathlib import Path
        path = str(Path(__file__).resolve().parent.parent / "bin" / "aiza-spawn")
        spec = importlib.util.spec_from_loader("aiza_spawn_cli", importlib.machinery.SourceFileLoader("aiza_spawn_cli", path))
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        self.assertEqual(cli.parse(["--keep", "c1"]), {"op": "keep", "id": "c1", "on": True})
        self.assertEqual(cli.parse(["--unkeep", "c1"]), {"op": "keep", "id": "c1", "on": False})
        self.assertEqual(cli.parse(["--kind", "devbox", "--keep", "--label", "x", "--task", "y"]),
                         {"op": "new", "kind": "devbox", "keep": True, "label": "x", "task": "y"})
