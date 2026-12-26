"""aiza-demo-notify (docker/demo-host/): the operator hears once about a room
of the public demo that stays open a day more, or spends most of its day's
cap (the user, 2026-11-28)."""
import unittest

from test_demo_relay_closed import HOST_DIR, load

N = load("aiza_demo_notify", HOST_DIR / "aiza-demo-notify")
NOW = 1_800_000_000


def rooms(*rs, spent=None, cap=1.5):
    return {"rooms": list(rs), "spent": spent or {}, "cap": cap}


def room(rid, age_h, idle_h=0, seats=1):
    return {"room": rid, "created": NOW - age_h * 3600, "last": NOW - idle_h * 3600, "seats": seats}


class NotifyTest(unittest.TestCase):
    def test_once_a_day_open(self):
        d = rooms(room("aaaaaaaaaaaa", 23))
        lines, st = N.notices(d, {}, NOW, "D")
        self.assertEqual(lines, [])
        d = rooms(room("aaaaaaaaaaaa", 25, idle_h=2, seats=3))
        lines, st = N.notices(d, st, NOW, "D")
        self.assertEqual(len(lines), 1)
        self.assertIn("aaaaaa が 1 日", lines[0])
        self.assertNotIn("aaaaaaaaaaaa", lines[0])          # shortened
        self.assertEqual(N.notices(d, st, NOW + 900, "D")[0], [])
        lines, st = N.notices(d, st, NOW + 86400, "E")
        self.assertIn("2 日", lines[0])

    def test_most_of_the_day_cap_once_a_day(self):
        d = rooms(room("bbbbbbbbbbbb", 1), spent={"bbbbbbbbbbbb": 1.0})
        self.assertEqual(N.notices(d, {}, NOW, "D")[0], [])
        d["spent"]["bbbbbbbbbbbb"] = 1.25
        lines, st = N.notices(d, {}, NOW, "D")
        self.assertEqual(len(lines), 1)
        self.assertIn("83%", lines[0])
        self.assertEqual(N.notices(d, st, NOW + 900, "D")[0], [])
        self.assertEqual(len(N.notices(d, st, NOW + 900, "E")[0]), 1)

    def test_closed_rooms_are_forgotten(self):
        _, st = N.notices(rooms(room("cccccccccccc", 30)), {}, NOW, "D")
        self.assertIn("cccccccccccc", st)
        self.assertEqual(N.notices(rooms(), st, NOW, "D")[1], {})

    def test_the_remote_part_compiles_and_reads_no_secret_file(self):
        compile(N.REMOTE, "remote", "exec")
        self.assertNotIn("relay.secret", N.REMOTE)
        self.assertNotIn("google", N.REMOTE)


if __name__ == "__main__":
    unittest.main()
