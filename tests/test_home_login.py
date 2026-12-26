"""A home PC's Claude login: a script goes over ssh and runs it in a pane of that PC's own tmux.
Here a real tmux of its own and a made-up `claude` stand in for the PC (Windows itself is not tried).

    python3 -m unittest discover -s tests -v
"""
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from test_shared_search import B

URL = "https://example.test/oauth/authorize?" + "&".join(f"p{i}={'x' * 40}" for i in range(12)) + "&end=1"
CODE = "SYNTHETIC-code_part#SYNTHETIC-state_part"
FAKE = f'''
import os, sys
print("Opening browser to sign in\\u2026 " + os.environ.get("CLAUDE_CONFIG_DIR", "-"))
print("visit: {URL}")
sys.stdout.write("Paste code here if prompted > "); sys.stdout.flush()
code = sys.stdin.readline().strip()
print("got " + code)
sys.exit(0 if code == "{CODE}" else 1)
'''


@unittest.skipUnless(shutil.which("tmux"), "needs tmux")
class HomeLogin(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.sock = f"aiza-test-login-{os.getpid()}"
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith("TMUX")},
                    "HOME": str(self.tmp), "TMUX_TMPDIR": str(self.tmp), "LANG": "C.UTF-8"}
        self.tmux("-f", "/dev/null", "start-server", ";", "set-option", "-g", "exit-empty", "off")
        self.addCleanup(self.tmux, "kill-server")
        self.shim, self.calls = self.tmp / "tmux", self.tmp / "calls"      # what stands on its command lines
        self.shim.write_text(f'#!/bin/bash\nprintf "%s\\n" "$*" >> {self.calls}\nexec {shutil.which("tmux")} "$@"\n')
        self.shim.chmod(0o700)
        self.events = []
        self.meta = {"id": "h1", "preset": "claude-login-home1", "pty_login": True, "created_ts": time.time() - 60}
        for p in (mock.patch.multiple(B, append_event=lambda sid, ev: self.events.append(ev),
                                      load_meta=lambda sid: self.meta, save_meta=lambda sid, m: None,
                                      delete_session=lambda sid: self.events.append({"type": "deleted"})),
                  mock.patch.dict(B.SSH_MACHINES, {"home1": {
                      "home": True, "active": True, "bash": shutil.which("bash"), "tmux": str(self.shim),
                      "tmux_socket": self.sock}}),
                  mock.patch.multiple(B, _home_gate=mock.DEFAULT, _ssh_config=lambda m: "cfg",
                                      ssh_control_path=lambda live=False: "none")):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(B._login_pty_ids.discard, "h1")
        self.addCleanup(B._login_pty_cancelled.discard, "h1")

    def tmux(self, *a):
        return subprocess.run(["tmux", "-L", self.sock, *a], env=self.env, capture_output=True, text=True, timeout=20)

    def argv(self, script=FAKE):
        fake = self.tmp / "claude.py"
        fake.write_text(script)
        return B.login_pty_argv({"command": [sys.executable, str(fake)], "location": "ssh:home1"})[0]

    def start(self, script=FAKE):
        """The remote command, run by a shell here as the PC's sshd would, its output a pipe (ssh -T)
        and no signal from this side reaching it: a stop here is only the end of its input."""
        far = self.argv(script)[-1]
        near = ["bash", "-c", "setsid -w bash -c \"$1\" | cat; exit ${PIPESTATUS[0]}", "x", far]
        return B.start_login_pty("h1", near, self.env, str(self.tmp), quiet=0.1)

    def said(self):
        return "\n".join(e.get("text", "") for e in self.events)

    def wait(self, what, seconds=20):
        end = time.time() + seconds
        while time.time() < end and not what():
            time.sleep(0.05)
        self.assertTrue(what(), self.said())

    def panes(self):
        return self.tmux("list-sessions", "-F", "#{session_name}").stdout.split()

    def test_no_terminal_over_ssh_and_the_line_is_short(self):
        argv = self.argv()
        self.assertIn("-T", argv)
        self.assertNotIn("-tt", argv)
        self.assertLess(len(argv[-1].encode()), 8000)      # a Windows command line's end
        self.assertEqual(shlex.split(argv[-1])[1], "-c")

    def test_the_url_is_whole_and_the_code_goes_in_unsaid(self):
        t = self.start()
        self.wait(lambda: "Paste code" in self.said())
        self.assertEqual(self.said().count(URL), 1)
        self.assertIn(str(self.tmp / B.ssh_claude_own()), self.said())
        self.assertIn("\u2026", self.said())
        B.login_pty_write("h1", CODE)
        t.join(20)
        self.assertFalse(t.is_alive())
        self.assertIn("Login successful", self.said())
        self.assertNotIn("SYNTHETIC", repr(self.events) + self.calls.read_text())
        self.assertEqual(self.panes(), [])
        self.assertEqual(self.tmux("list-buffers").stdout, "")

    def test_a_wrong_code(self):
        t = self.start()
        self.wait(lambda: "Paste code" in self.said())
        B.login_pty_write("h1", "SYNTHETIC-wrong")
        t.join(20)
        self.assertIn("Login failed", self.said())
        self.assertNotIn("SYNTHETIC", repr(self.events))

    def test_the_script_itself_says_nothing_after_the_code(self):
        # not only the mask here: what the pane shows with the code on it never leaves the PC
        p = subprocess.Popen(["bash", "-c", self.argv()[-1]], env=self.env, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        for line in p.stdout:
            if "Paste code" in line:
                break
        out, _ = p.communicate(CODE + "\n", timeout=20)
        self.assertEqual((out, p.returncode), ("", 0))

    def test_a_code_that_comes_in_pieces(self):
        p = subprocess.Popen(["bash", "-c", self.argv()[-1]], env=self.env, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        for line in p.stdout:
            if "Paste code" in line:
                break
        for piece in (CODE[:9], CODE[9:20]):
            p.stdin.write(piece)
            p.stdin.flush()
            time.sleep(1.5)
        self.assertEqual((p.communicate(CODE[20:] + "\n", timeout=20)[0], p.returncode), ("", 0))

    def test_only_what_the_script_says_itself_is_kept(self):
        t = self.start()
        self.wait(lambda: "Paste code" in self.said())
        self.assertFalse([e for e in self.events if e["type"] == "system"])
        B.login_pty_stop("h1")
        t.join(10)

    def test_no_code_needed_when_the_browser_there_finishes_it(self):
        t = self.start(f"import time; print('visit: {URL}', flush=True); time.sleep(3)")
        t.join(20)
        self.assertIn("Login successful", self.said())

    def test_one_that_says_nothing_is_a_failure_with_what_to_do(self):
        t = self.start("pass")
        t.join(20)
        self.assertIn({"type": "system", "text": B.HOME_LOGIN_SAYS["NOTHING"]}, self.events)    # kept, page or no page
        self.assertIn("Login failed", self.said())

    def test_a_lost_connection_takes_the_pane(self):
        p = subprocess.Popen(["bash", "-c", self.argv()[-1]], env=self.env, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        self.wait(lambda: self.panes())
        p.stdin.close()
        self.assertEqual(p.wait(20), 1)
        self.assertEqual(self.panes(), [])

    def test_a_stop_takes_the_pane(self):
        t = self.start()
        self.wait(lambda: "Paste code" in self.said())
        self.assertEqual(len(self.panes()), 1)
        B.login_pty_stop("h1")
        t.join(10)
        self.wait(lambda: not self.panes())

    def test_a_new_one_ends_what_an_old_one_left_and_nothing_else(self):
        self.tmux("new-session", "-d", "-s", "aiza-login-old", "cat")
        self.tmux("new-session", "-d", "-s", "0123456789ab", "cat")
        self.start()
        self.wait(lambda: "Paste code" in self.said())
        names = self.panes()
        self.assertNotIn("aiza-login-old", names)
        self.assertIn("0123456789ab", names)
        self.assertEqual(len(names), 2)
        B.login_pty_stop("h1")

    def test_the_timer_there_ends_it_without_the_script(self):
        with mock.patch.object(B, "HOME_LOGIN_SECONDS", 3):
            t = self.start()
        self.wait(lambda: self.panes())
        t.join(20)
        self.assertFalse(t.is_alive())
        self.assertEqual(self.panes(), [])

    def test_no_server_is_never_started_from_ssh(self):
        self.tmux("kill-server")
        t = self.start()
        t.join(20)
        self.assertIn({"type": "system", "text": B.HOME_LOGIN_SAYS["OPEN"]}, self.events)
        self.assertNotEqual(self.tmux("-N", "list-sessions").returncode, 0)


if __name__ == "__main__":
    unittest.main()
