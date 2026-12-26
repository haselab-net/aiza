"""aiza-board-sync (root's timer): what another host sends is taken only as a board's entries, under that host's own
name, and what cannot be read leaves the last one as it was.

    python3 -m unittest discover -s tests -v
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

PATH = Path(__file__).resolve().parent.parent / "bin" / "aiza-board-sync"
_loader = importlib.machinery.SourceFileLoader("aiza_board_sync", str(PATH))
S = importlib.util.module_from_spec(importlib.util.spec_from_loader(_loader.name, _loader))
_loader.exec_module(S)


class BoardSyncTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.top = Path(t.name)
        (self.top / "board.json").write_text(json.dumps({"entries": [{"machine": "own"}]}))
        self.replies, self.ran, self.owned = {}, [], []

        def run(argv, **kw):
            self.assertIn("timeout", kw)
            host, cmd = argv[-2:]
            self.ran.append((host, cmd, kw.get("input")))
            got = self.replies.get(host, (0, '{"entries": []}')) if "sudo -n cat " in cmd else (0, "")
            if isinstance(got, Exception):
                raise got
            return subprocess.CompletedProcess(argv, got[0], got[1], "x")
        for obj, name, v in ((S, "BOARD_DIR", str(self.top)), (S, "BOARD_PATH", str(self.top / "board.json")),
                             (S, "SSH_MACHINES", str(self.top / "none")), (S.subprocess, "run", run),
                             (S.os, "chown", lambda p, u, g: self.owned.append((u, g))),
                             (S.grp, "getgrnam", lambda n: types.SimpleNamespace(gr_gid=4242)),
                             (S.socket, "gethostname", lambda: "main.example.com")):
            p = mock.patch.object(obj, name, v)
            p.start()
            self.addCleanup(p.stop)

    def sync(self, *hosts):
        """-> (exit code, the board sent to the first host)"""
        self.ran.clear()
        with contextlib.redirect_stderr(io.StringIO()):
            rc = S.main(list(hosts))
        return rc, json.loads([i for h, _, i in self.ran if h == hosts[0] and i][0])

    def feed(self, host):
        return self.top / f"feed-{host}.json"

    def test_an_entry_goes_under_its_senders_name(self):
        self.replies["a"] = (0, json.dumps({"entries": [{"machine": "w", "host": "main"}, "x", None, ["y"]], "machines": ["z"]}))
        rc, sent = self.sync("a")
        self.assertEqual((rc, sent["entries"]), (0, [{"machine": "own", "host": "main"}, {"machine": "w", "host": "a"}]))
        self.assertEqual((sent["machines"], sent["main"]), ([], "main"))
        self.assertEqual(set(json.loads(self.feed("a").read_text())), {"entries", "at"})
        self.assertEqual((self.feed("a").stat().st_mode & 0o777, self.owned), (0o640, [(0, 4242)]))

    def test_what_is_not_a_board_leaves_the_last_one(self):
        self.replies["a"] = (0, json.dumps({"entries": [{"machine": "w"}]}))
        self.sync("a", "b")
        kept = self.feed("a").read_text()
        for bad in ((0, "[]"), (0, "{}"), (0, '{"entries": {"0": {}}}'), (0, "not json"), (0, ""),
                    (255, '{"entries": []}'), subprocess.TimeoutExpired("ssh", 40), OSError("no ssh")):
            self.replies["a"] = bad
            rc, sent = self.sync("a", "b")
            self.assertEqual((rc, self.feed("a").read_text()), (1, kept), bad)
            self.assertIn("b", [h for h, c, _ in self.ran if "sudo -n cat " in c])      # the others still go
            self.assertEqual(len(sent["entries"]), 2)
        self.assertEqual([p.name for p in self.top.iterdir() if p.name.startswith(".sync")], [])

    def test_an_old_one_is_said_to_be_and_left_out(self):
        self.replies["a"] = (0, json.dumps({"entries": [{"machine": "w"}]}))
        self.sync("a")
        old = time.time() - S.FEED_STALE - 5
        os.utime(self.feed("a"), (old, old))
        self.replies["a"] = (255, "")
        rc, sent = self.sync("a")
        self.assertEqual((rc, len(sent["entries"]), sent["feeds"]["a"]["stale"]), (1, 1, True))


if __name__ == "__main__":
    unittest.main()
