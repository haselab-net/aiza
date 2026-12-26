"""Loads aiza-backend the way the core's tests do (tests/test_shared_search),
with the extensions in this checkout's ext/ -- the digest among them.

    python3 -m unittest discover -s tests -v      (runs these too, see
                                                   tests/test_ext_suites.py)
    python3 -m unittest discover -s ext/digest/tests -v
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

from test_shared_search import B  # noqa: E402


class WithDigest(unittest.TestCase):
    """setUp loads ROOT/ext into the backend; tearDown puts back what the
    core's tests expect (no extension)."""

    def setUp(self):
        loaded = B.load_extensions(ROOT / "ext")
        assert "digest" in loaded, loaded
        self.D = B.ext_module("digest")
        super().setUp()

    def tearDown(self):
        super().tearDown()
        B.load_extensions(B.EXT_DIR)
