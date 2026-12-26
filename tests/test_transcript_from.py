"""Export (build_transcript): a talkto's or another person's message is written under whose it is (its "from"),
not as "あなた" (2026-12-09, the aiza 担当: the export said a talkto from 🔗 連携 was the owner's own).

    python3 -m unittest discover -s tests -v
"""
import json
import unittest

from test_shared_search import B


class TranscriptFromTest(unittest.TestCase):
    def test_from_names_the_speaker(self):
        evs = [{"type": "user_message", "ts": 1, "text": "mine"},
               {"type": "user_message", "ts": 2, "text": "body", "from": "🔗 連携「相手\n名」"},
               {"type": "user_message", "ts": 3, "text": "later", "from": "  "}]
        saved = (B.load_meta, B.sb_read_text, B.session_dir)
        B.load_meta = lambda sid: {"preset": "claude-tui", "label": "x"}
        B.sb_read_text = lambda p: "\n".join(json.dumps(e, ensure_ascii=False) for e in evs)
        B.session_dir = lambda sid: B.Path("/nonexistent")
        try:
            text = B.build_transcript("s0000000000a")
        finally:
            B.load_meta, B.sb_read_text, B.session_dir = saved
        heads = [l.split("] ", 1)[1] for l in text.splitlines() if l.startswith("[")]
        self.assertEqual(heads, ["あなた:", "🔗 連携「相手 名」:", "あなた:"])


if __name__ == "__main__":
    unittest.main()
