"""static/localtime.js: "resets 9:30am (UTC)" in the reader's time zone (the deployment notes)."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

NODE = shutil.which("node")
JS = Path(__file__).resolve().parent.parent / "static" / "localtime.js"
REF = 1795921200000   # 2026-11-29 03:00 UTC = 12:00 JST


def run(cases):
    src = ("const L = require(process.argv[1]); const cs = JSON.parse(process.argv[2]);"
           "console.log(JSON.stringify(cs.map(([s, tz, ref]) => L.localize(s, {ref, tz}))));")
    p = subprocess.run([NODE, "-e", src, str(JS), json.dumps(cases)], capture_output=True, text=True, check=True)
    return json.loads(p.stdout)


@unittest.skipUnless(NODE, "node is needed")
class LocalizeTest(unittest.TestCase):
    def one(self, s, tz="Asia/Tokyo", ref=REF):
        return run([[s, tz, ref]])[0]

    def test_limit_line(self):
        # 9:30 UTC after 03:00 UTC is the same day: 18:30 JST, no date
        self.assertEqual(self.one("You've hit your 5-hour limit · resets 9:30am (UTC)"),
                         "You've hit your 5-hour limit · resets 18:30 (JST)")

    def test_hour_only_and_pm(self):
        self.assertEqual(self.one("resets 9am (UTC)"), "resets 18:00 (JST)")

    def test_crosses_the_day(self):
        # 2pm UTC = 23:00 JST same day; 3pm UTC = 0:00 next day -> with the date
        self.assertEqual(self.one("resets 2pm (UTC)"), "resets 23:00 (JST)")
        self.assertEqual(self.one("resets 3pm (UTC)"), "resets 11/30 0:00 (JST)")
        # 1am UTC is already past at 03:00 UTC: tomorrow's
        self.assertEqual(self.one("resets 1am (UTC)"), "resets 11/30 10:00 (JST)")

    def test_with_date(self):
        self.assertEqual(self.one("resets Dec 3, 5pm (UTC)"), "resets 12/4 2:00 (JST)")
        self.assertEqual(self.one("resets Dec 3 at 9am (UTC)"), "resets 12/3 18:00 (JST)")

    def test_24h_and_old_form(self):
        self.assertEqual(self.one("resets 13:05 (UTC)"), "resets 22:05 (JST)")
        self.assertEqual(self.one("Your limit will reset at 3pm (UTC)."), "Your limit will reset at 11/30 0:00 (JST).")

    def test_unread_forms_kept(self):
        for s in ("resets 13am (UTC)", "resets 9 (UTC)", "resets 9:75am (UTC)", "resets Feb 30, 9am (UTC)",
                  "no time here", "resets 9am (PST)"):
            self.assertEqual(self.one(s), s)

    def test_other_zone(self):
        out = self.one("resets 9:30am (UTC)", tz="America/Los_Angeles")
        self.assertEqual(out, "resets 11/29 1:30 (PST)")   # 11/28 19:00 PST -> next day

    def test_utc_reader_unchanged(self):
        self.assertEqual(self.one("resets 9am (UTC)", tz="UTC"), "resets 9am (UTC)")


if __name__ == "__main__":
    unittest.main()
