"""The demo's AI budget is a month's (2026-11-28: spent in full,
and no more): today's total is what is left of the month over the days left, so a
day not used carries on and the month ends spent; capped per day; the rooms
anyone made get a share. Why this test: the relay is what stops the money, so
this pins the arithmetic on made-up usage files, with the clock fixed.

    python3 -m unittest discover -s tests -v
"""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from test_demo_relay_closed import HOST_DIR, load


class MonthBudgetTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        (t / "relay.secret").write_text("s" * 64)
        (t / "anthropic.key").write_text("x")
        (t / "relay.json").write_text(json.dumps({"usd_per_month": 120, "usd_per_day_cap": 20, "public_share": 0.5,
                                                  "usd_per_day": {"seat": 2, "room": 4, "total": 4.5}}))
        (t / "st").mkdir()
        self.saved = {k: os.environ.get(k) for k in ("CREDENTIALS_DIRECTORY", "STATE_DIRECTORY")}
        os.environ.update(CREDENTIALS_DIRECTORY=str(t), STATE_DIRECTORY=str(t / "st"))
        self.r = load("relay_budget", HOST_DIR / "aiza-demo-relay")
        self.r.STATE = str(t / "st")
        self.r.configure()
        self.st = t / "st"
        self.real = time.localtime

    def tearDown(self):
        time.localtime = self.real
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def on(self, day):
        t = time.strptime(day + " 12:00", "%Y-%m-%d %H:%M")
        time.localtime = lambda *a: t
        u = self.r.Usage()
        u._month_day = None
        return u

    def test_the_month_is_spread_over_the_days_left(self):
        self.assertEqual(self.on("2026-12-01").day_totals(), (120 / 31, 120 / 31 / 2))   # 3.87 a day at first
        (self.st / "usage-2026-12-01.json").write_text(json.dumps({"total": 0.0}))
        (self.st / "usage-2026-11-30.json").write_text(json.dumps({"total": 50.0}))       # last month: not counted
        u = self.on("2026-12-21")                                                          # 20 days unused
        self.assertAlmostEqual(u.day_totals()[0], 120 / 11)                                 # carried on: 10.9
        (self.st / "usage-2026-12-10.json").write_text(json.dumps({"total": 110.0}))
        self.assertAlmostEqual(self.on("2026-12-21").day_totals()[0], 10 / 11)
        self.assertEqual(self.on("2026-12-31").day_totals()[0], 10.0)                      # the rest on the last day
        (self.st / "usage-2026-12-11.json").write_text(json.dumps({"total": 20.0}))
        self.assertEqual(self.on("2026-12-31").day_totals()[0], 0.0)                       # spent: nothing more

    def test_a_day_is_capped(self):
        self.assertEqual(self.on("2026-12-30").day_totals()[0], 20)


if __name__ == "__main__":
    unittest.main()
