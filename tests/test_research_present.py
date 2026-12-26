"""The study's parts are the lab's own and are not in the published copy (the deployment notes): where none is
installed, the backend records nothing for it, counts nothing, and says so to 設定.

    python3 -m unittest discover -s tests -p test_research_present.py -v
"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_shared_search import B


class ResearchPresent(unittest.TestCase):
    def test_nothing_is_recorded_or_counted_without_its_parts(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            part, state = d / "part", d / "state"
            with patch.multiple(B, STATE_DIR=state, RESEARCH_LOG=state / "research.jsonl",
                                STABILITY_FILE=state / "stability.json", RESEARCH_PARTS=(str(part),)):
                self.assertFalse(B.research_present())
                B.research_log("report", "s1", state="working")
                B.stability_count("session_stop", "user")
                B.stability_count_5xx("/sessions", 500)
                self.assertFalse(state.exists())
                part.write_text("")
                self.assertTrue(B.research_present())
                B.research_log("notify", None, action="sent")
                self.assertTrue(B.RESEARCH_LOG.is_file())

    def test_the_settings_card_goes_away(self):
        form = (Path(__file__).resolve().parent.parent / "static" / "form.js").read_text()
        self.assertIn('''if (caps.research === false) document.querySelector('[data-fold="research"]').hidden = true;''', form)


if __name__ == "__main__":
    unittest.main()
