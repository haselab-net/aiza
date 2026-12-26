"""The setup's step names in the reader's language (the deployment notes): email-digest's
setup.mjs sends each step's key (label_key, with vars) and digest-setup.js
has the words. Every key setup.mjs can send is in that dictionary.

    python3 -m unittest discover -s ext/digest/tests -v
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SETUP = ROOT / "email-digest" / "digest" / "setup.mjs"
PAGE = ROOT / "ext" / "digest" / "static" / "digest-setup.js"


class SetupWords(unittest.TestCase):
    @unittest.skipUnless(SETUP.exists(), "no email-digest in this copy")
    def test_every_step_key_is_a_word_of_the_page(self):
        sent = set(re.findall(r"'(digest\.setup\.[a-z_.]+)'", SETUP.read_text()))
        self.assertGreater(len(sent), 6)
        defined = set(re.findall(r'^\s*"(digest\.setup\.[a-z_.]+)": \{$', PAGE.read_text(), re.M))
        self.assertEqual(sorted(sent - defined), [])
        # the one with a name in it fills it in every language
        block = PAGE.read_text().split('"digest.setup.step.box_login": {', 1)[1].split("},", 1)[0]
        self.assertEqual(block.count("{name}"), 3)


if __name__ == "__main__":
    unittest.main()
