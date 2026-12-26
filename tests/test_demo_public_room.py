"""Anyone can make a room from the public demo's top page (the user,
2026-11-28: 誰でも作れる), within limits: PUBLIC_OPEN rooms at once,
PUBLIC_PER_DAY in 24 h, per client address one open at a time and
PUBLIC_PER_ADDR_ROOMS per PUBLIC_PER_ADDR -- closed ones still counted (the
user). Why this test: the limits are the only thing
between the open button and the room count (the money is capped apart, by the
relay), so it runs the door's real create path and its HTTP route with the VM
stubbed, and checks the route refuses a request without the page's header.

    python3 -m unittest discover -s tests -v
"""
import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path

from test_demo_relay_closed import HOST_DIR, _Writer, load


class PublicRoomTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        (t / "cred").mkdir()
        (t / "cred" / "relay.secret").write_text("s" * 64)
        (t / "log").mkdir()
        self.logdir = t / "log"
        env = {"DOOR_STATE": str(t / "state"), "DOOR_CLOSED": str(t / "closed.json"),
               "DOOR_HOST": "demo.example", "CREDENTIALS_DIRECTORY": str(t / "cred"), "LOGS_DIRECTORY": str(t / "log")}
        self.saved_env = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        self.door = load("aiza_demo_door_pub", HOST_DIR / "aiza-demo-door")
        self.door.vmctl = lambda *a, **kw: type("P", (), {"returncode": 0, "stderr": "", "stdout": ""})()

    def tearDown(self):
        for k, v in self.saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def make(self, addr):
        return self.door.create_room(0, 0, "", addr)

    def test_small_rooms_and_the_limits(self):
        rid, link = self.make("192.0.2.1")
        r = self.door.load()["rooms"][rid]
        self.assertEqual((r["max_seats"], r["public"]), (self.door.PUBLIC_SEATS, True))
        self.assertLessEqual(r["ends"] - r["created"], self.door.PUBLIC_HOURS * 3600)
        self.assertIn("/_door/join#", link)
        with self.assertRaisesRegex(ValueError, "まだ開いています"):
            self.make("192.0.2.1")                     # one open per address
        others = [self.make(f"192.0.2.{10 + i}")[0] for i in range(self.door.PUBLIC_OPEN - 1)]
        with self.assertRaisesRegex(ValueError, "いま開いている"):
            self.make("192.0.2.3")                     # PUBLIC_OPEN at once
        for o in others:
            self.door.close_room(o, "test")
        self.door.close_room(rid, "test")
        for _ in range(self.door.PUBLIC_PER_ADDR_ROOMS - 1):
            self.door.close_room(self.make("192.0.2.1")[0], "test")
        with self.assertRaisesRegex(ValueError, "同じ所"):
            self.make("192.0.2.1")                     # closed, still counted
        self.door.create_room(1, 1, "admin")           # the admin's rooms are apart

    def test_ten_at_once_no_end_and_a_day_unused(self):
        # the user, 2026-11-28
        self.assertEqual(self.door.PUBLIC_OPEN, 10)
        self.assertGreaterEqual(self.door.MAX_ROOMS, self.door.PUBLIC_OPEN + 1)
        rid, _ = self.make("192.0.2.1")
        r = self.door.load()["rooms"][rid]
        r["seats"][next(iter(r["seats"]))]["claimed"] = True
        t0 = r["last"]
        why = self.door.close_reason
        self.assertIsNone(why(r, t0 + 3 * 3600))              # the admin's 2 h rule is not this room's
        self.assertIsNone(why(r, t0 + 23 * 3600))
        self.assertEqual(why(r, t0 + 24 * 3600 + 60), "idle")
        r["last"] = t0 + 40 * 86400                           # used every day: no end of its own
        self.assertIsNone(why(r, t0 + 40 * 86400 + 3600))
        admin, _ = self.door.create_room(1, 24, "admin")
        a = self.door.load()["rooms"][admin]
        self.assertEqual(why(a, a["created"] + 2 * 3600 + 60), "never-used")

    def test_watch_shows_no_keys_accounts_or_addresses(self):
        import subprocess, sys
        rid, _ = self.make("192.0.2.1")
        p = subprocess.run([sys.executable, str(HOST_DIR / "aiza-demo-door"), "watch"],
                           capture_output=True, text=True, timeout=30, env=dict(os.environ))
        self.assertEqual(p.returncode, 0, p.stderr)
        rooms = json.loads(p.stdout)
        self.assertEqual([x["room"] for x in rooms], [rid])
        self.assertEqual(set(rooms[0]), {"room", "created", "last", "seats"})
        r = self.door.load()["rooms"][rid]
        for secret in [r["key"], r["addr"], *r["seats"]]:
            self.assertNotIn(secret, p.stdout)

    def test_an_ipv6_64_is_one_address_and_none_is_kept_in_the_clear(self):
        self.make("2001:db8:1:2::5")
        with self.assertRaisesRegex(ValueError, "まだ開いています"):
            self.make("2001:db8:1:2:ffff::9")          # same /64
        made = json.dumps(self.door.load()["made"])
        self.assertNotIn("2001:db8", made)
        self.assertNotIn(self.door.h("2001:db8:1:2::5"), made)

    def test_a_room_that_did_not_start_is_not_counted(self):
        self.door.vmctl = lambda *a, **kw: type("P", (), {"returncode": 1, "stderr": "x", "stdout": ""})()
        with self.assertRaises(RuntimeError):
            self.make("192.0.2.1")
        self.assertEqual(self.door.load()["made"], [])

    def test_the_relay_is_told_and_gives_it_the_smaller_budget(self):
        rid, _ = self.make("192.0.2.1")
        relay = load("aiza_demo_relay_pub", HOST_DIR / "aiza-demo-relay")
        relay.CONF = {"open_file": self.door.OPEN_LIST,
                      "usd_per_day": {"seat": 2.0, "room": 4.0, "total": 4.5},
                      "usd_per_day_public": {"seat": 0.5, "room": 1.5, "total": 2.5}}
        relay.STATE = self.tmp.name
        self.assertTrue(relay.room_public(rid))
        admin, _ = self.door.create_room(1, 24, "admin")
        self.assertFalse(relay.room_public(admin))
        self.assertTrue(relay.room_public("aaaaaaaaaaaa"))                    # not open: the smaller one, if ever asked
        u = relay.Usage()
        self.assertIsNone(u.take(rid, rid + ".demo1", 0.25, True))
        u.settle(rid, rid + ".demo1", 0.25, 0.4, True)
        self.assertIn("anyone", u.take(rid, rid + ".demo1", 0.25, True))         # seat 0.5
        u.d["public"] = 2.4
        self.assertIn("anyone", u.take(rid, rid + ".demo2", 0.25, True))         # all such rooms 2.5
        self.assertIsNone(u.take("aaaaaaaaaaaa", "aaaaaaaaaaaa.demo1", 0.25))    # the admin's rooms go on

    def test_who_came_from_where_is_written_down(self):
        # With the relay's tunnel record (room, seat), a complaint leads to the
        # room, its maker and their address; the link's token never.
        rid, link = self.make("192.0.2.1")
        self.door.close_room(rid, "test")
        recs = [json.loads(l) for f in self.logdir.iterdir() for l in f.read_text().splitlines()]
        self.assertEqual([(r["event"], r["room"]) for r in recs], [("create", rid), ("close", rid)])
        self.assertEqual((recs[0]["by"], recs[0]["addr"]), ("top-page", "192.0.2.1"))
        self.assertNotIn(link.split("#", 1)[1], "".join(f.read_text() for f in self.logdir.iterdir()))
        self.assertEqual(oct(next(self.logdir.iterdir()).stat().st_mode & 0o777), "0o640")

    def test_a_day_has_a_cap(self):
        with self.door.locked() as st:
            st["made"] = [[int(__import__("time").time()), f"x{i}"] for i in range(self.door.PUBLIC_PER_DAY)]
            self.door.save(st)
        with self.assertRaisesRegex(ValueError, "今日"):
            self.make("192.0.2.9")

    def call(self, req):
        async def go():
            r = asyncio.StreamReader()
            r.feed_data(req)
            r.feed_eof()
            w = _Writer()
            await self.door.handle(r, w)
            return w.out
        out = asyncio.run(go())
        return int(out.split(b" ", 2)[1]), out.split(b"\r\n\r\n", 1)[1]

    def test_the_route(self):
        code, body = self.call(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        self.assertEqual(code, 200)
        self.assertIn(b"id=new", body)
        code, _ = self.call(b"POST /_new HTTP/1.1\r\nHost: x\r\nContent-Length: 0\r\n\r\n")
        self.assertEqual(code, 403)                    # not from the page: no X-Door
        req = b"POST /_new HTTP/1.1\r\nHost: x\r\nX-Door: 1\r\nX-Forwarded-For: 198.51.100.7\r\nContent-Length: 0\r\n\r\n"
        code, body = self.call(req)
        self.assertEqual(code, 200)
        self.assertIn("/_door/join#", json.loads(body)["link"])
        code, body = self.call(req)
        self.assertEqual(code, 429)                    # the same address, its room still open
        self.assertIn("error", json.loads(body))


if __name__ == "__main__":
    unittest.main()
