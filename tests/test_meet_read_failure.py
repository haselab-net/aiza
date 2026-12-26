"""ui.load failing (a flaky network) must not escape as an unhandled rejection from the
meeting bar's refresh: api.js would report it as a page error."""
import re
import unittest
from pathlib import Path

TREE = (Path(__file__).resolve().parents[1] / "static" / "tree.js").read_text(encoding="utf-8")


class MeetReadFailure(unittest.TestCase):
    def test_refresh_catches_the_page_script_read(self):
        m = re.search(r"async refresh\(\) \{.*?\n    \},", TREE, re.S)
        self.assertIsNotNone(m)
        body = m.group(0)
        self.assertNotRegex(body, r"^\s*await meetRead\(\);", "bare await meetRead() rejects unhandled")
        self.assertRegex(body, r"try \{ await meetRead\(\); \} catch")


if __name__ == "__main__":
    unittest.main()
