"""Runs tests/test_tree_doc_refs_ui.cjs (the tree's document links, on a stand-in DOM): discover does not collect it.

    python3 -m unittest discover -s tests -v
"""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TreeDocRefsUiTest(unittest.TestCase):
    def test_the_document_links(self):
        r = subprocess.run(["node", "tests/test_tree_doc_refs_ui.cjs"], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])


if __name__ == "__main__":
    unittest.main()
