"""Tests never reach the host's real work tree (2026-12-03: a spawn in a test made 🤝 teams for
made-up sessions in the real store, and a later run found the child still helping). The shared
loaders point the backend's and the gateway's TREE_SOCK at nothing; a test that wants a store
sets its own.

    python3 -m unittest discover -s tests -v
"""
import unittest

from test_gateway_login import G
from test_host_settings import B as HB
from test_shared_search import B


class NoRealTreeTest(unittest.TestCase):
    def test_the_loaders_point_nowhere(self):
        for mod in (B, HB, G):
            self.assertEqual(mod.TREE_SOCK, "/nonexistent/aiza-tree.sock")

    def test_an_unpatched_call_is_refused(self):
        with self.assertRaises(B.TreeUnavailable):
            B.tree_call({"op": "help", "session": "c00000000001", "lead": "aaaaaaaaa7a1"})


if __name__ == "__main__":
    unittest.main()
