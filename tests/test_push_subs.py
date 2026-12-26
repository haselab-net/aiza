"""Push subscriptions survive a file a full disk left empty (2026-12-01):
reading it gives [] instead of an error, and writing replaces it whole.

    python3 -m unittest discover -s tests -v
"""
import json
import tempfile
import unittest
from pathlib import Path

from test_shared_search import B


class PushSubsTest(unittest.TestCase):
    def test_empty_or_broken_file_is_no_subscription(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "push_subscriptions.json"
            self.assertEqual(B._push_subs_read(p), [])          # missing
            p.write_text("")
            self.assertEqual(B._push_subs_read(p), [])          # emptied
            p.write_text('{"not": "a list"}')
            self.assertEqual(B._push_subs_read(p), [])
            B._push_subs_write(p, [{"endpoint": "e"}])
            self.assertEqual(json.loads(p.read_text()), [{"endpoint": "e"}])
            self.assertFalse(p.with_suffix(".tmp").exists())


if __name__ == "__main__":
    unittest.main()
