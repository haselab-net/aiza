"""A closed branch stays closed (2026-12-04, the user); work going on in its session is told
to the AI alone, once, the way 枝分けの促し is: open that branch again, or make one (決まり 7, 2026-12-24).

    python3 -m unittest discover -s tests -v
"""
import tempfile
import unittest
from pathlib import Path

from test_shared_search import B


class ClosedNoteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (B.CLOSED_TOLD, B._nudge_write)
        B.CLOSED_TOLD = Path(self.tmp.name) / "told.json"
        self.notes = []
        B._nudge_write = lambda meta, sid, text: self.notes.append((sid, text))

    def tearDown(self):
        B.CLOSED_TOLD, B._nudge_write = self.saved
        self.tmp.cleanup()

    def test_told_once_with_the_parent(self):
        r = {"closed": "n000000000002", "parent": "n000000000001", "title": "直し"}
        B.tree_closed_note("aaaaaaaaaa01", {}, r)
        B.tree_closed_note("aaaaaaaaaa01", {}, r)                    # once per branch
        self.assertEqual(len(self.notes), 1)
        sid, text = self.notes[0]
        self.assertTrue(text.startswith(B.NUDGE_HEAD))
        self.assertIn("aiza-tree split --under n000000000001", text)
        self.assertIn("aiza-tree link", text)
        self.assertIn("aiza-tree reopen n000000000002", text)
        B.tree_closed_note("aaaaaaaaaa01", {}, dict(r, closed="n000000000003"))   # another closed branch: told
        self.assertEqual(len(self.notes), 2)

    def test_a_root_goes_under_itself_and_odd_ids_are_ignored(self):
        B.tree_closed_note("aaaaaaaaaa02", {}, {"closed": "n000000000009", "parent": None, "title": "根"})
        self.assertIn("--under n000000000009", self.notes[-1][1])
        B.tree_closed_note("aaaaaaaaaa03", {}, {"closed": "../x", "parent": None})
        self.assertEqual(len(self.notes), 1)

    def test_a_helper_asks_its_lead(self):
        """決まり 3・6: a helper neither opens a branch nor makes one."""
        me = B.getpass.getuser()
        teams = [{"lead": {"owner": me, "session": "aaaaaaaaaa10"}, "helpers": [{"owner": me, "session": "aaaaaaaaaa11"}]}]
        saved = B.tree_call
        B.tree_call = lambda req: {"nodes": [], "teams": teams}
        try:
            B.tree_closed_note("aaaaaaaaaa11", {}, {"closed": "n000000000030", "parent": "n000000000012", "title": "x"})
            self.assertIn("担当", self.notes[-1][1])
            self.assertNotIn("split", self.notes[-1][1])
            B.tree_closed_note("aaaaaaaaaa12", {}, {"closed": "n000000000032", "parent": "n000000000020", "title": "z"})
            self.assertIn("--under n000000000020", self.notes[-1][1])          # no helper: as it was
        finally:
            B.tree_call = saved


if __name__ == "__main__":
    unittest.main()
