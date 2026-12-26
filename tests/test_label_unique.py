"""One name, one live session (2026-12-06, the user): checked in save_meta, the one way a meta is written.

    python3 -m unittest test_label_unique -v
"""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from test_shared_search import B


class LabelUniqueTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.events = {}
        for k, v in {"session_dir": lambda sid, *a, **kw: self.d / sid,
                     "iter_session_dirs": lambda: (p for p in sorted(self.d.iterdir()) if p.is_dir()),
                     "append_event": lambda sid, e: self.events.setdefault(sid, []).append(e) or e,
                     "_meta_fits_root": lambda sdir, meta: True}.items():
            p = mock.patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)

    def put(self, sid, label, **kw):
        (self.d / sid).mkdir(exist_ok=True)
        meta = dict({"id": sid, "label": label, "created_ts": time.time()}, **kw)
        B.save_meta(sid, meta)
        return meta

    def label(self, sid):
        return json.loads((self.d / sid / "meta.json").read_text())["label"]

    def test_a_live_one_has_the_name_the_new_one_is_2_3(self):
        self.put("aaaaaaaaaa01", "実験")
        self.assertEqual(self.put("aaaaaaaaaa02", "実験")["label"], "実験 2")
        self.assertEqual(self.put("aaaaaaaaaa03", "実験")["label"], "実験 3")
        self.assertEqual(self.label("aaaaaaaaaa01"), "実験")                 # the older one keeps its name
        self.assertIn("「実験 2」にしました", self.events["aaaaaaaaaa02"][0]["text"])
        self.assertNotIn("aaaaaaaaaa01", self.events)

    def test_an_archived_one_gives_way(self):
        self.put("aaaaaaaaaa01", "解析", archived=True, archived_ts=time.mktime((2026, 12, 3, 10, 0, 0, 0, 0, -1)))
        self.assertEqual(self.put("aaaaaaaaaa02", "解析")["label"], "解析")    # the new one keeps the name
        self.assertEqual(self.label("aaaaaaaaaa01"), "解析(12/3)")
        self.assertNotIn("aaaaaaaaaa02", self.events)
        # two archived the same day
        self.put("aaaaaaaaaa03", "図", archived=True, archived_ts=time.mktime((2026, 12, 3, 10, 0, 0, 0, 0, -1)))
        self.put("aaaaaaaaaa04", "図(12/3)", archived=True)
        self.put("aaaaaaaaaa05", "図")
        self.assertEqual(self.label("aaaaaaaaaa03"), "図(12/3) 2")

    def test_brought_back_from_the_archive_it_is_the_new_one(self):
        self.put("aaaaaaaaaa01", "装置")
        a = self.put("aaaaaaaaaa02", "装置2", archived=True)
        a["label"] = "装置"                                                    # (as it was when archived)
        (self.d / "aaaaaaaaaa02" / "meta.json").write_text(json.dumps(a))
        m = B.load_meta("aaaaaaaaaa02")
        m["archived"] = False
        B.save_meta("aaaaaaaaaa02", m)
        self.assertEqual(self.label("aaaaaaaaaa02"), "装置 2")
        self.assertEqual(self.label("aaaaaaaaaa01"), "装置")

    def test_renaming_by_hand_is_changed_and_said(self):
        self.put("aaaaaaaaaa01", "論文")
        self.put("aaaaaaaaaa02", "下書き")
        m = B.rename_session("aaaaaaaaaa02", "論文")
        self.assertEqual((m["label"], m["label_asked"]), ("論文 2", "論文"))
        self.assertNotIn("label_asked", B.load_meta("aaaaaaaaaa02"))
        m = B.rename_session("aaaaaaaaaa02", "論文 2")                       # its own name again: nothing
        self.assertNotIn("label_asked", m)

    def test_other_saves_do_not_rename(self):
        self.put("aaaaaaaaaa01", "同じ")
        (self.d / "aaaaaaaaaa02").mkdir()
        (self.d / "aaaaaaaaaa02" / "meta.json").write_text(json.dumps({"id": "aaaaaaaaaa02", "label": "同じ"}))   # from before
        m = B.load_meta("aaaaaaaaaa02")
        m["stopped"] = True
        B.save_meta("aaaaaaaaaa02", m)                                        # not a new name: as it is
        self.assertEqual(self.label("aaaaaaaaaa02"), "同じ")

    def test_the_one_it_takes_the_place_of(self):
        self.put("aaaaaaaaaa01", "続き", stopped=True)
        self.assertEqual(self.put("aaaaaaaaaa02", "続き", record_prev="aaaaaaaaaa01")["label"], "続き")

    def test_archiving_records_when(self):
        m = self.put("aaaaaaaaaa01", "x")
        m["archived"] = True
        B.save_meta("aaaaaaaaaa01", m)
        self.assertIsInstance(B.load_meta("aaaaaaaaaa01").get("archived_ts"), float)


class LabelsOnceTest(LabelUniqueTest):
    def test_those_from_before(self):
        for sid, label, ts in (("aaaaaaaaaa01", "同じ", 1), ("aaaaaaaaaa02", "同じ", 3), ("aaaaaaaaaa03", "同じ", 2),
                               ("aaaaaaaaaa04", "別", 1)):
            (self.d / sid).mkdir()
            (self.d / sid / "meta.json").write_text(json.dumps({"id": sid, "label": label, "created_ts": ts}))
        with mock.patch.object(B, "LABELS_UNIQUE_DONE", self.d / "done"):
            self.assertEqual(B.labels_unique_once(), 2)
            self.assertEqual(B.labels_unique_once(), 0)                         # once
        self.assertEqual([self.label(f"aaaaaaaaaa0{i}") for i in (1, 3, 2, 4)], ["同じ", "同じ 2", "同じ 3", "別"])


if __name__ == "__main__":
    unittest.main()
