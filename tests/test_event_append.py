"""An event goes onto events.jsonl whole or not at all (2026-12-01: the disk
filled at 10:55, half a line was written, the next event followed on the same
line, and neither could be read). A write that fails part way is cut back.

    python3 -m unittest discover -s tests -v
"""
import errno
import json
import os
import tempfile
import unittest
from pathlib import Path

from test_send_stopped import B


class EventAppendTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "events.jsonl"
        self.path.write_text(json.dumps({"seq": 1}) + "\n")
        self.real_write = os.write

    def tearDown(self):
        B.os.write = self.real_write
        self.tmp.cleanup()

    def lines(self):
        return [json.loads(l) for l in self.path.read_text().splitlines()]   # every line reads

    def test_a_line_is_written_whole(self):
        B._append_line(self.path, json.dumps({"seq": 2, "text": "あ" * 5000}))
        self.assertEqual([e["seq"] for e in self.lines()], [1, 2])

    def test_a_write_that_stops_part_way_is_cut_back(self):
        def half(fd, data):
            self.real_write(fd, data[: len(data) // 2])
            raise OSError(errno.ENOSPC, "No space left on device")
        B.os.write = half
        with self.assertRaises(OSError):
            B._append_line(self.path, json.dumps({"seq": 2, "text": "x" * 3000}))
        B.os.write = self.real_write
        B._append_line(self.path, json.dumps({"seq": 3}))
        self.assertEqual([e["seq"] for e in self.lines()], [1, 3])

    def test_a_short_write_is_cut_back_too(self):
        B.os.write = lambda fd, data: self.real_write(fd, data[:10])
        with self.assertRaises(OSError):
            B._append_line(self.path, json.dumps({"seq": 2, "text": "x" * 100}))
        B.os.write = self.real_write
        self.assertEqual([e["seq"] for e in self.lines()], [1])
