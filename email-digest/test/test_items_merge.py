"""items_lock.py の保存は、読んだ後に変えた項目だけを書く(2026-12-05 不具合: 本人がページで既決にした項目が、gate.py の check
〔読んでからローカルモデルで確かめ終えるまで数十秒〕の書き戻しで前の状態に戻り、出来事も残らなかった)。作り物のデータだけ。"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "digest"))
import items_lock  # noqa: E402


class ItemsMergeTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dir.name, "items.json")
        self.write({"items": [{"id": "a", "status": "未決"}, {"id": "b", "status": "未読"}], "runs": []})

    def tearDown(self):
        self.dir.cleanup()

    def write(self, d):
        with open(self.db, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)

    def read(self):
        with open(self.db, encoding="utf-8") as f:
            return {i["id"]: i for i in json.load(f)["items"]}

    def test_a_change_made_meanwhile_stays(self):
        d = items_lock.load_items(self.db)                 # the slow writer reads
        other = items_lock.load_items(self.db)             # the page sets a to 既決 meanwhile
        other["items"][0]["status"] = "既決"
        other["items"].append({"id": "c", "status": "未読"})
        items_lock.save_items(self.db, other)
        d["items"][1]["held"] = True                       # the slow writer changed only b
        items_lock.save_items(self.db, d)
        now = self.read()
        self.assertEqual(now["a"]["status"], "既決")      # not put back
        self.assertTrue(now["b"]["held"])
        self.assertIn("c", now)                            # added meanwhile, kept
        with open(os.path.join(self.dir.name, "events.jsonl"), encoding="utf-8") as f:
            rows = [json.loads(l) for l in f]
        self.assertTrue(any(r["ev"] == "status" and r["to"] == "既決" and r["by"] == "auto" for r in rows))
        self.assertTrue(all("a" != r.get("item") and set(r) <= {"ts", "kind", "ev", "by", "item", "from", "to", "status"} for r in rows))

    def test_without_load_items_it_writes_as_before(self):
        d = json.load(open(self.db, encoding="utf-8"))
        d["items"][0]["status"] = "既読"
        items_lock.save_items(self.db, d)
        self.assertEqual(self.read()["a"]["status"], "既読")


if __name__ == "__main__":
    unittest.main()
