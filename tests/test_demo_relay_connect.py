"""The demo's relay tunnels (CONNECT) only to the hosts packages and code
come from (PyPI, npm, GitHub; the leak review). Why this test: the
tunnel itself cannot be read, so the host's name is the only thing checked,
and this pins which names pass: those reach the connect step, everything
else (any other host or port) is 403 before any connection. And each tunnel names its seat (the seat's key as the proxy
password) and is written down -- time, room, seat, host, address, bytes,
seconds, and never the key (the user, 2026-11-28):
a complaint about a host at a time leads back to the room.

    python3 -m unittest discover -s tests -v
"""
import asyncio
import base64
import json
import os
import time
import tempfile
import unittest
from pathlib import Path

from test_demo_relay_closed import HOST_DIR, _Writer, load


class ConnectTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        cred = Path(self.tmp.name)
        (cred / "relay.secret").write_text("s" * 64)
        (cred / "open.json").write_text(json.dumps({"aaaaaaaaaaaa": {"public": False}}))   # the door's list of open rooms
        (cred / "relay.json").write_text(json.dumps({"open_file": str(cred / "open.json")}))
        (cred / "anthropic.key").write_text("not-a-key")
        self.saved = {k: os.environ.get(k) for k in ("CREDENTIALS_DIRECTORY", "LOGS_DIRECTORY")}
        os.environ["CREDENTIALS_DIRECTORY"] = str(cred)
        (cred / "log").mkdir()
        os.environ["LOGS_DIRECTORY"] = str(cred / "log")
        self.logdir = cred / "log"
        self.relay = load("aiza_demo_relay_connect", HOST_DIR / "aiza-demo-relay")
        self.relay.configure()
        self.dialed = []
        self.real_open = asyncio.open_connection

        async def dial(host, port, **kw):
            self.dialed.append((host, port))
            raise OSError("no network in the test")
        self.relay.asyncio.open_connection = dial

    def tearDown(self):
        asyncio.open_connection = self.real_open    # the relay's asyncio is this same module
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def key(self):
        until = str(int(time.time()) + 3600)
        return self.relay.seat_key("aaaaaaaaaaaa", "demo2", until)

    def connect(self, target, key=True):
        auth = ""
        if key:
            k = self.key() if key is True else key
            auth = "Proxy-Authorization: Basic " + base64.b64encode(f"seat:{k}".encode()).decode() + "\r\n"

        async def go():
            r = asyncio.StreamReader()
            r.feed_data(f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n{auth}\r\n".encode())
            r.feed_eof()
            w = _Writer()
            await self.relay.handle(r, w)
            return w.out
        return int(asyncio.run(go()).split(b" ", 2)[1])

    def test_hosts_to_read_from_go_on(self):
        for host in ("pypi.org", "files.pythonhosted.org", "registry.npmjs.org", "github.com", "api.github.com", "codeload.github.com",
                     "objects.githubusercontent.com", "raw.githubusercontent.com", "PyPI.org"):
            self.assertEqual(self.connect(f"{host}:443"), 502, host)      # past the check, to the (stubbed) dial
        self.assertEqual(len(self.dialed), 9)

    def test_everything_else_is_403_before_any_connection(self):
        for target in ("uploads.github.com:443", "gist.github.com:443",
                       "upload.pypi.org:443", "example.com:443", "pypi.org:80", "pypi.org.example.com:443",
                       "registry.npmjs.org:22", "10.77.0.1:443"):
            self.assertEqual(self.connect(target), 403, target)
        self.assertEqual(self.dialed, [])


    def records(self):
        return [json.loads(l) for f in sorted(self.logdir.iterdir()) for l in f.read_text().splitlines()]

    def test_a_tunnel_names_its_seat_and_is_written_down_without_the_key(self):
        self.assertEqual(self.connect("pypi.org:443", key=False), 407)
        self.assertEqual(self.connect("pypi.org:443", key="demo.aaaaaaaaaaaa.demo2.9999999999." + "0" * 32), 407)
        self.assertEqual(self.connect("github.com:443"), 502)
        self.assertEqual(self.connect("example.com:443"), 403)
        self.assertEqual(self.dialed, [("github.com", 443)])        # no seat: no connection
        recs = self.records()
        # "open" is written before a tunnel opens (cannot write: it does not open)
        self.assertEqual([x["result"] for x in recs], ["407", "407", "open", "502", "403"])
        self.assertEqual({(x["room"], x["seat"]) for x in recs[2:]}, {("aaaaaaaaaaaa", "demo2")})
        self.assertEqual((recs[2]["host"], recs[2]["port"]), ("github.com", "443"))
        text = "".join(f.read_text() for f in self.logdir.iterdir())
        self.assertNotIn(self.key().rsplit(".", 1)[1], text)
        self.assertNotIn("Basic", text)
        self.assertEqual(oct(next(self.logdir.iterdir()).stat().st_mode & 0o777), "0o600")

    def test_a_box_cannot_grow_the_record_without_bound(self):
        # The leak review: refused tunnels are written at most REFUSED_PER_MIN a
        # minute (the rest summed in one line), a seat opens at most TUNNELS_PER_MIN a
        # minute, and nothing opens once a day's file is full.
        self.relay.REFUSED_PER_MIN, self.relay.TUNNELS_PER_MIN = 5, 3
        for _ in range(20):
            self.connect("pypi.org:443", key=False)
        self.assertEqual(len(self.records()), 5)
        self.assertEqual([self.connect("pypi.org:443") for _ in range(4)][-1], 429)
        self.relay._minute["at"] = 0                        # the next minute
        self.relay._tick(time.time())
        self.assertTrue(any(r.get("result") == "suppressed" and r.get("n", 0) >= 15 for r in self.records()))
        self.relay.DAY_BYTES = 1
        self.assertEqual(self.connect("pypi.org:443"), 503)
        self.relay.DAY_BYTES = 10 ** 9
        self.relay.LOG_DIR = str(self.logdir / "gone")          # the record cannot be written
        self.relay._minute["at"] = 0
        self.dialed.clear()
        self.assertEqual(self.connect("pypi.org:443"), 503)
        self.assertEqual(self.dialed, [])

    def test_old_days_are_pruned(self):
        old = self.logdir / "connect-2000-01-01.jsonl"
        old.write_text("{}\n")
        self.connect("pypi.org:443")
        self.assertFalse(old.exists())


if __name__ == "__main__":
    unittest.main()
