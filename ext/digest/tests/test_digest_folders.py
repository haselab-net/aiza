"""The built-in "📨 新着まとめ" folder (the deployment notes): always at the top,
fixed, keeps only its last_stopped; a digest session with no folder of its
own sits in it; it is not shared by folder; it has no 作業フォルダ.

    python3 -m unittest discover -s ext/digest/tests -v
"""
import getpass
import pwd
import tempfile
from pathlib import Path

from digest_helpers import B, WithDigest

OTHER = next(u for u in ["nobody", "root"] + [p.pw_name for p in pwd.getpwall()]
             if u != getpass.getuser() and u in {p.pw_name for p in pwd.getpwall()})


class DigestFolderTest(WithDigest):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (B.STATE_DIR, B.MAIL_PRESETS, B.SANDHOME, B.HOME)
        B.STATE_DIR = Path(self.tmp.name) / "state"
        B.HOME = Path(self.tmp.name) / "home"
        B.SANDHOME = B.HOME / "sandhome"
        B.SANDHOME.mkdir(parents=True)
        B.MAIL_PRESETS = {"mail-tui"}
        B._folders_cache.update(key=None, doc=None)

    def tearDown(self):
        B.STATE_DIR, B.MAIL_PRESETS, B.SANDHOME, B.HOME = self.saved
        B._folders_cache.update(key=None, doc=None)
        self.tmp.cleanup()
        super().tearDown()

    def test_default_has_digest(self):
        doc = B.load_folders()
        self.assertEqual(doc["folders"], [{"id": "digest", "name": "📨 新着まとめ", "parent": None,
                                           "archived": False, "last_stopped": []},
            {"id": "digest-wait", "name": "待ち", "parent": "digest", "archived": False, "last_stopped": []}])

    def test_wait_folder_is_fixed_and_round_trips(self):
        sid = "aaaa00000001"
        B._file_in_builtin(sid, "digest-wait")
        self.assertEqual(B.load_folders()["assign"][sid], "digest-wait")
        B._file_in_builtin(sid, "digest")
        self.assertEqual(B.load_folders()["assign"][sid], "digest")
        with self.assertRaises(ValueError):
            B.apply_folder_ops([{"op": "delete", "id": "digest-wait"}])
        with self.assertRaises(ValueError):
            B.apply_folder_ops([{"op": "share", "id": "digest-wait", "username": OTHER}])

    def test_digest_is_fixed(self):
        doc = B.validate_folders({"folders": [
            {"id": "digest", "name": "x", "parent": "a", "archived": True, "last_stopped": ["s9"]},
            {"id": "a", "name": "a"}]})
        d = doc["folders"][0]
        self.assertEqual((d["name"], d["parent"], d["archived"], d["last_stopped"]), ("📨 新着まとめ", None, False, ["s9"]))

    def test_nesting_under_digest(self):
        chain = [{"id": f"f{i}", "name": f"n{i}", "parent": f"f{i-1}" if i else "digest"} for i in range(12)]
        doc = B.save_folders({"folders": chain, "assign": {"s1": "f11", "s2": "", "s3": "gone"}})
        self.assertEqual(len(doc["folders"]), 14)
        self.assertEqual(doc["assign"], {"s1": "f11", "s2": ""})
        self.assertEqual(B.load_folders(), doc)

    def test_ops_keep_digest_first_and_undeletable(self):
        B.apply_folder_ops([{"op": "put", "folder": {"id": x, "name": x}} for x in "abc"])
        B.apply_folder_ops([{"op": "put", "folder": {"id": "c"}, "before": "a"}])
        self.assertEqual([f["id"] for f in B.load_folders()["folders"]], ["digest", "digest-wait", "c", "a", "b"])
        with self.assertRaises(ValueError):
            B.apply_folder_ops([{"op": "delete", "id": "digest"}])
        self.assertEqual([f["id"] for f in B.load_folders()["folders"]], ["digest", "digest-wait", "c", "a", "b"])

    def test_not_shared_by_folder(self):
        with self.assertRaises(ValueError):
            B.apply_folder_ops([{"op": "share", "id": "digest", "username": OTHER}])

    def test_group_sits_in_digest_for_sharing(self):
        # A sub-folder of Digest shared with someone: a non-Email session of
        # group digest with no folder of its own is in Digest, not under it.
        B.apply_folder_ops([{"op": "put", "folder": {"id": "fa", "name": "A"}},
                            {"op": "share", "id": "fa", "username": OTHER, "mode": "read"},
                            {"op": "assign", "session": "s1", "folder": "fa"}])
        self.assertEqual(B.folder_share_mode({"id": "s1", "preset": "claude-tui"}, OTHER), "read")
        self.assertIsNone(B.folder_share_mode({"id": "s2", "preset": "claude-tui", "group": "digest"}, OTHER))

    def test_no_workdir(self):
        self.assertIsNone(B.folder_cwd_for_new_session("claude-tui", "digest"))


if __name__ == "__main__":
    import unittest
    unittest.main()
