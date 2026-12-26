"""No emoji left in the mail digest's own words (2026-12-16, the lead: 拡張のページも): with the digest
extension loaded by the stand-in, its folder in the list, its archive and its rows in 番ごと are read
by the emoji audit (tests/emoji_audit.js, as tests/test_page_no_emoji.py does for the core screens).

    python3 -m unittest discover -s ext/digest/tests -v
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

import test_page_todo as TD  # noqa: E402
from page_harness import T0, sessions  # noqa: E402
from test_page_flow import CHROME  # noqa: E402
from test_page_no_emoji import look, run  # noqa: E402

# a session of its folder, one archived, its numbers and watches in 番ごと
DIGEST_SESS = sessions({"rev": 0})
DIGEST_SESS += [dict(DIGEST_SESS[0], id="aaaaaaaaaa05", label="新着の件", group="digest", preset="mail-tui", link=None,
                     task={"state": "snooze", "until": T0 + 86400, "ts": T0}),
                dict(DIGEST_SESS[0], id="aaaaaaaaaa06", label="済んだ件", group="digest", archived=True, link=None)]
DIGEST = ({"ext": ["digest"], "gets": {"/sessions": {"sessions": DIGEST_SESS},
                                       "/tasks/digest": {"digest": {"unread": 2, "undecided": 1, "fired": 0}, "mailbox": True, "box": True,
                                                         "watches": {"aaaaaaaaaa05": ["山田さんの返事"]}}}},
          [("", 1500), look("digest: the list"),
           ("const b = [...document.querySelectorAll('#sessions button')].find((x) => x.textContent.includes('Digest のアーカイブ')); if (b) b.click()", 600),
           look("digest: its archive"),
           TD.OPEN, look("digest: 番ごと")])


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class DigestNoEmojiTest(unittest.TestCase):
    def test_the_mail_digest(self):
        out = run(*DIGEST)
        self.assertNotIn("unfinished", out)
        self.assertNotIn("thrown", out)
        for where, got in out["left"].items():
            with self.subTest(where):
                self.assertEqual(got, [], where)


if __name__ == "__main__":
    unittest.main()
