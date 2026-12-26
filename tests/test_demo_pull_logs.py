"""The demo host keeps only today's records (the user, 2026-11-28): aiza-demo-pull-logs copies each past day of the
relay's and the door's records to the lab's server, checks it, and only then
removes it there; it never takes today's, and removes days past half a year.
Why this test: removing on the demo host before the copy is checked would
lose the record that complaints are traced with. The ssh is stubbed by
running the same commands on made-up folders.

    python3 -m unittest discover -s tests -v
"""
import importlib.machinery
import importlib.util
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent.parent / "docker" / "demo-host" / "aiza-demo-pull-logs"


class PullLogsTest(unittest.TestCase):
    def test_past_days_move_checked_and_today_stays(self):
        with tempfile.TemporaryDirectory() as t:
            os.environ["RECORDS_OUT"] = f"{t}/out"
            loader = importlib.machinery.SourceFileLoader("pull_logs", str(TOOL))
            spec = importlib.util.spec_from_loader("pull_logs", loader)
            mod = importlib.util.module_from_spec(spec)
            loader.exec_module(mod)
            relay, door = Path(t, "relay"), Path(t, "door")
            relay.mkdir()
            door.mkdir()
            mod.SOURCES = {"relay": (str(relay), mod.SOURCES["relay"][1]), "door": (str(door), mod.SOURCES["door"][1])}
            mod.remote = lambda cmd, **kw: subprocess.run(cmd.replace("sudo -n ", ""), shell=True, timeout=60, **kw)
            now = time.mktime(time.strptime("2026-11-28 12:00", "%Y-%m-%d %H:%M"))
            (relay / "connect-2026-11-28.jsonl").write_text("today\n")
            (relay / "connect-2026-11-27.jsonl").write_text("yesterday\n")
            (door / "rooms-2026-11-26.jsonl").write_text("door\n")
            mod.pull(now)
            self.assertEqual(sorted(p.name for p in relay.iterdir()), ["connect-2026-11-28.jsonl"])
            self.assertEqual(list(door.iterdir()), [])
            self.assertEqual(Path(t, "out", "relay", "connect-2026-11-27.jsonl").read_text(), "yesterday\n")
            self.assertEqual(Path(t, "out", "door", "rooms-2026-11-26.jsonl").read_text(), "door\n")
            self.assertEqual(oct(Path(t, "out", "door").stat().st_mode & 0o777), "0o700")
            self.assertEqual(oct(Path(t, "out", "door", "rooms-2026-11-26.jsonl").stat().st_mode & 0o777), "0o600")
            Path(t, "out", "door", "rooms-2026-05-01.jsonl").write_text("old\n")
            mod.prune(now)
            self.assertFalse(Path(t, "out", "door", "rooms-2026-05-01.jsonl").exists())
            os.environ.pop("RECORDS_OUT", None)


if __name__ == "__main__":
    unittest.main()
