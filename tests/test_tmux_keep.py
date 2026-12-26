"""`tmux kill-server` typed in a chat does not stop the box's own tmux, with every chat in it (2026-12-26: a chat
clearing up its own trial tmux; $TMUX won over TMUX_TMPDIR). Real tmux, on sockets in a directory of the test's own:
every call here names its socket and drops $TMUX, as this test itself may run in a chat.

    python3 -m unittest discover -s tests -v
"""
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from test_shared_search import B

ENV = {k: v for k, v in os.environ.items() if not k.startswith("TMUX")}
CHAT = "e1e1e1e1e1e1"


@unittest.skipUnless(shutil.which("tmux"), "needs tmux")
class TmuxKeepTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="aiza-keep-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.box, self.own = self.dir / "box", self.dir / "own"
        for s in (self.box, self.own):
            self.addCleanup(self.end, s)
        self.tmux("new-session", "-d", "-s", CHAT, "--", "cat")
        self.tmux("new-session", "-d", "-s", "other", "--", "cat")

    def tmux(self, *args, sock=None):
        return subprocess.run(["tmux", "-f", "/dev/null", "-S", str(sock or self.box), *args], env=ENV,
                              capture_output=True, text=True, timeout=20)

    def end(self, sock):
        if sock.exists():
            self.tmux("set-option", "-su", "command-alias", sock=sock)
            self.tmux("kill-server", sock=sock)

    def alive(self):
        return set(self.tmux("list-sessions", "-F", "#S").stdout.split())

    def in_chat(self, script):
        """What a command typed in the chat's pane says and its exit code; $TMUX is the box's, set by tmux."""
        out = self.dir / "out"
        out.unlink(missing_ok=True)
        self.tmux("respawn-pane", "-k", "-t", CHAT, "--", "sh", "-c",
                  f"({script}) >{out}.part 2>&1; echo rc=$? >>{out}.part; mv {out}.part {out}; exec cat")
        end = time.time() + 10
        while not out.exists() and time.time() < end and self.alive():
            time.sleep(0.05)
        return out.read_text() if out.exists() else ""

    def control(self, location):
        """The backend's resident client, on the test's socket."""
        c = B.TmuxControl(location)
        argv = ["tmux", "-f", "/dev/null", "-S", str(self.box), "-C", "new-session", "-A", "-s", B.CTL_SESSION, "cat"]
        self.addCleanup(lambda: c.proc and c._stop())
        with mock.patch.object(c, "_argv", lambda: argv), mock.patch.dict(os.environ, ENV, clear=True):
            r = c.query(["list-sessions", "-F", "#S"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertLessEqual({CHAT, "other"}, set(r.stdout.split()))      # its answers are not mixed up
        return c

    def test_as_it_happened(self):
        self.control("container")
        out = self.in_chat(f"TMUX_TMPDIR={self.dir} tmux kill-server")
        self.assertLessEqual({CHAT, "other"}, self.alive())
        self.assertIn("kill-server is off", out)
        self.assertIn("rc=1", out)

    def test_every_way_of_writing_it(self):
        self.control("container")
        (self.dir / "f").write_text("kill-server\n")
        for how in ("tmux kill-server", f"{shutil.which('tmux')} kill-server", "tmux kill-serv", "tmux kill-ser",
                    r"tmux list-sessions \; kill-server", f"tmux source-file {self.dir}/f", "tmux if-shell true kill-server",
                    f"tmux -S {self.box} kill-server"):
            with self.subTest(how):
                self.in_chat(how)
                self.assertLessEqual({CHAT, "other"}, self.alive())

    def test_a_new_session_turns_it_off_before_its_program_runs(self):
        r = self.tmux(*B._new_session_options("container", CHAT))
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertIn("on", self.tmux("show-options", "-t", CHAT, "-w", "remain-on-exit").stdout)
        self.in_chat("tmux kill-server")
        self.assertEqual(self.alive(), {CHAT, "other"})

    def test_ones_own_and_ordinary_use_go_on(self):
        self.control("container")
        out = self.in_chat(f"env -u TMUX tmux -f /dev/null -S {self.own} new-session -d -s mine -- cat &&"
                           f" env -u TMUX tmux -S {self.own} kill-server")
        self.assertIn("rc=0", out)
        self.assertNotEqual(self.tmux("list-sessions", sock=self.own).returncode, 0)
        self.assertEqual(self.tmux("kill-session", "-t", "other").returncode, 0)       # how the backend stops one
        self.assertNotIn("other", self.alive())
        self.assertIn("command-alias[0]", self.tmux("show-options", "-s", "command-alias").stdout)   # tmux's own stay

    def test_only_the_box(self):
        for location in ("host", "root", "ssh:m"):
            with self.subTest(location):
                self.assertEqual(B._new_session_options(location, CHAT), ["set-option", "-t", CHAT, "remain-on-exit", "on"])
        self.control("host")
        self.assertNotIn("kill-server", self.tmux("show-options", "-s", "command-alias").stdout)


if __name__ == "__main__":
    unittest.main()
