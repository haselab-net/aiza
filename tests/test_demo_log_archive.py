"""The door's record of who came from where (addresses, a maker's Google
account) is moved, every day before today, out of the door's reach into a
root-only folder and kept half a year (the leak review; the user).
Why this test: the door faces outside, so the past must not stay where it
could read it; this runs docker/demo-host/aiza-demo-log-archive on a made-up
folder and pins what moves, what stays (today), and what is removed.

    python3 -m unittest discover -s tests -v
"""
import importlib.machinery
import importlib.util
import os
import tempfile
import time
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent.parent / "docker" / "demo-host" / "aiza-demo-log-archive"


class LogArchiveTest(unittest.TestCase):
    def test_past_days_move_out_of_the_doors_reach_and_old_ones_go(self):
        with tempfile.TemporaryDirectory() as t:
            src, arc = Path(t, "door"), Path(t, "archive")
            src.mkdir()
            os.environ.update(DOOR_LOG=str(src), DOOR_LOG_ARCHIVE=str(arc), DOOR_LOG_DAYS="180")
            loader = importlib.machinery.SourceFileLoader("log_archive", str(TOOL))
            spec = importlib.util.spec_from_loader("log_archive", loader)
            mod = importlib.util.module_from_spec(spec)
            loader.exec_module(mod)
            now = time.mktime(time.strptime("2026-11-28 12:00", "%Y-%m-%d %H:%M"))
            (src / "rooms-2026-11-28.jsonl").write_text("today\n")
            (src / "rooms-2026-11-27.jsonl").write_text("yesterday\n")
            (arc).mkdir()
            (arc / "rooms-2026-05-01.jsonl").write_text("old\n")
            (arc / "rooms-2026-06-30.jsonl").write_text("kept\n")
            mod.main(now)
            self.assertEqual(sorted(p.name for p in src.iterdir()), ["rooms-2026-11-28.jsonl"])
            self.assertEqual(sorted(p.name for p in arc.iterdir()), ["rooms-2026-06-30.jsonl", "rooms-2026-11-27.jsonl"])
            self.assertEqual((arc / "rooms-2026-11-27.jsonl").read_text(), "yesterday\n")
            self.assertEqual(oct(arc.stat().st_mode & 0o777), "0o700")
            self.assertEqual(oct((arc / "rooms-2026-11-27.jsonl").stat().st_mode & 0o777), "0o600")
            for k in ("DOOR_LOG", "DOOR_LOG_ARCHIVE", "DOOR_LOG_DAYS"):
                os.environ.pop(k, None)


if __name__ == "__main__":
    unittest.main()
