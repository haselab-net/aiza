"""A new session goes in the folder of where it was made from (R4 of
aiza-verbs B, 2026-12-05): 🤛 引き取り -- the folder picked on the start
screen, else its tree's (the branch's root's), else its cwd's. (aiza-spawn's
child -> its parent's folder: test_spawn.)

    python3 -m unittest discover -s tests -v
"""
import threading
import unittest
from unittest import mock

from test_shared_search import B

ROOT, ITEM, NEW = "n000000000001", "n000000000002", "0123456789ab"


class TakeFolderTest(unittest.TestCase):
    def setUp(self):
        nodes = [{"id": ROOT, "title": "木", "owner": "alice"},
                 {"id": ITEM, "title": "仕事", "owner": "alice", "parent": ROOT}]
        self.filed = []

        def tree_call(req):
            if req["op"] == "list":
                return {"nodes": [dict(n) for n in nodes]}
            return {"ok": True, "node": {"id": req.get("id")}}
        doc = {"folders": [{"id": "fT", "name": "T", "tree_roots": [ROOT]}, {"id": "fX", "name": "X"}], "assign": {}}
        for k, v in {"tree_call": tree_call, "load_folders": lambda: doc, "ext_builtin_folders": lambda: [],
                     "create_session": lambda preset, label, **kw: {"id": NEW, "preset": preset, "label": label},
                     "file_new_session": lambda meta, preset, fid=None: self.filed.append(fid),
                     "send_initial_message": lambda *a, **kw: None}.items():
            p = mock.patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(threading, "Thread", lambda target, args=(), daemon=None: mock.Mock(start=lambda: None))
        p.start()
        self.addCleanup(p.stop)

    def test_its_trees_folder(self):
        B.tree_take(ITEM)
        self.assertEqual(self.filed, ["fT"])

    def test_the_one_picked(self):
        B.tree_take(ITEM, folder="fX")
        self.assertEqual(self.filed, ["fX"])

    def test_the_top_picked(self):
        B.tree_take(ITEM, folder="")
        self.assertEqual(self.filed, [])


if __name__ == "__main__":
    unittest.main()
