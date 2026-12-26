"""Speech to text is a deployment's own service (STT_CONF): where it is comes only from root's file. Without
the file, or with one of another form, there is no such feature here: nothing is asked anywhere, and its
routes and test page are 404. Why this test: the address must never be a value in the code again.

    python3 -m unittest discover -s tests -p test_gateway_stt.py -v
"""
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_gateway_login import G

WAV = (b"RIFF" + struct.pack("<I", 36 + 6400) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 16000, 32000, 2, 16)
       + b"data" + struct.pack("<I", 6400) + b"\0" * 6400)
CONF = {"base": "https://speech.example.com", "asr": "/v1/asr", "health": "/v1/health", "wake": "/wake"}


class SttConf(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.conf = Path(tmp.name) / "stt.json"
        key = Path(tmp.name) / "key"
        key.write_text("k\n")
        self.asked = []

        def call(method, url, key, data=None, ctype=None, timeout=30):
            self.asked.append((method, url))
            return 200, b'{"text": "ok", "lang": "ja"}'
        p = patch.multiple(G, STT_CONF=self.conf, STT_KEY_FILE=key, _stt_call=call, _stt_times={}, _stt_status_times={},
                           _stt_wake_times={}, _stt_woke_at=0.0, log=lambda *a: None)
        p.start()
        self.addCleanup(p.stop)

    def answers(self):
        return [G.stt_status("u")[0], G.stt_wake("u")[0], G.stt_transcribe("u", WAV, "ja")[0]]

    def test_no_setting_no_feature(self):
        self.assertEqual(self.answers(), [404] * 3)
        for bad in ("x", "[]", json.dumps({**CONF, "base": "http://speech.example.com"}), json.dumps({**CONF, "asr": "v1"}),
                    json.dumps({**CONF, "base": "https://a@b/"}), json.dumps({**CONF, "wake": 1}), json.dumps({"base": CONF["base"]})):
            self.conf.write_text(bad)
            self.assertEqual(self.answers(), [404] * 3, bad)
        self.assertEqual(self.asked, [])

    def test_the_settings_are_what_is_asked(self):
        self.conf.write_text(json.dumps(CONF))
        self.assertEqual(self.answers(), [200] * 3)
        self.assertEqual(self.asked, [("GET", "https://speech.example.com/v1/health"), ("GET", "https://speech.example.com/wake"),
                                      ("POST", "https://speech.example.com/v1/asr?lang=ja")])

    def test_without_a_wake_up_the_rest_works(self):
        self.conf.write_text(json.dumps({k: v for k, v in CONF.items() if k != "wake"}))
        self.assertEqual(self.answers(), [200, 503, 200])

    def test_the_test_page_is_there_only_with_the_setting(self):
        sent = []

        class H(G.Handler):
            def __init__(self):
                self.headers = {}

            def _send_json(self, code, *a, **k):
                sent.append(code)

            def _send_file(self, path, *a, **k):
                sent.append(path.name)
        for there in (False, True):
            if there:
                self.conf.write_text(json.dumps(CONF))
            for name in ("aec-stt.html", "aec-stt.js"):
                h = H()
                h.path = f"{G.BASE_PATH}/{name}"
                h.do_GET()
        self.assertEqual(sent, [404, 404, "aec-stt.html", "aec-stt.js"])


if __name__ == "__main__":
    unittest.main()
