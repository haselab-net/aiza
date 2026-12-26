"""root's login without a screen (aiza-chat-relay --login, 2026-12-18): only the user's
backend, only while the root window is open, one login, a fixed command per tool; the code goes to the
pty as one line and is never printed back, shown or logged; escapes are taken out of what is shown.

    python3 -m unittest tests.test_relay_login -v
"""
import importlib.machinery
import importlib.util
import json
import os
import pwd
import signal
import tempfile
import threading
import time
import unittest
from pathlib import Path

_path = str(Path(__file__).resolve().parent.parent / "bin" / "aiza-chat-relay")
_spec = importlib.util.spec_from_loader("aiza_chat_relay_login", importlib.machinery.SourceFileLoader("aiza_chat_relay_login", _path))
R = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(R)

CODE = "AbC123-secret-code_xyz"


class LoginBase(unittest.TestCase):
    def setUp(self):
        self.open = True
        self.notes = []
        self.logs = []
        self.spawned = []
        self.saved_log = R.log
        R.log = self.logs.append
        self.rfd, self.wfd = os.pipe()          # what is written to "the pty"
        self.login = R.Login(lambda: self.open, self.notes.append, spawn=self.spawn,
                             kill=lambda pid, sig: self.killed.append(sig))
        self.killed = []

    def tearDown(self):
        R.log = self.saved_log
        for fd in (self.rfd, self.wfd):
            try:
                os.close(fd)
            except OSError:
                pass

    def spawn(self, argv):
        self.spawned.append(argv)
        return 99999999, self.wfd

    def no_secret_logged(self):
        for line in self.logs:
            self.assertNotIn(CODE, line)


class TakeTest(LoginBase):
    def setUp(self):
        super().setUp()
        self.login.watch = lambda pid, fd: None     # no watcher on the fake pty

    def test_fixed_command_per_tool_and_only_one(self):
        self.assertTrue(self.login.take({"type": "login_start", "tool": "claude"}, True))
        self.assertEqual(self.spawned, [("/root/.local/bin/claude", "auth", "login")])
        self.assertFalse(self.login.take({"type": "login_start", "tool": "codex"}, True))
        self.assertEqual(len(self.spawned), 1)
        self.assertEqual(R.LOGIN_TOOLS["codex"], ("/usr/local/bin/codex", "login", "--device-auth"))

    def test_refused_closed_window_other_peer_or_other_shapes(self):
        self.open = False
        self.assertFalse(self.login.take({"type": "login_start", "tool": "claude"}, True))
        self.open = True
        self.assertFalse(self.login.take({"type": "login_start", "tool": "claude"}, False))
        for bad in ({"type": "login_start", "tool": "bash"},
                    {"type": "login_start", "tool": "claude", "argv": ["sh"]},
                    {"type": "login_start", "tool": "claude", "env": {"HOME": "/tmp"}},
                    {"type": "user", "message": {"content": "x"}}, ["login_start"], None):
            self.assertFalse(self.login.take(bad, True))
        self.assertEqual(self.spawned, [])

    def test_code_one_line_to_the_pty_only(self):
        self.assertFalse(self.login.take({"type": "login_line", "text": CODE}, True))     # not started
        self.login.take({"type": "login_start", "tool": "claude"}, True)
        self.assertTrue(self.login.take({"type": "login_line", "text": CODE}, True))
        self.assertEqual(os.read(self.rfd, 4096), CODE.encode() + b"\r")
        for bad in (CODE + "\n", CODE + "\r", "a\x1b[2J", "a\x00b", "", "x" * (R.LOGIN_LINE_MAX + 1),
                    "a\u2028b", "a\x85b"):
            self.assertFalse(self.login.take({"type": "login_line", "text": bad}, True), repr(bad))
        self.assertFalse(self.login.take({"type": "login_line", "text": CODE, "more": 1}, True))
        self.open = False
        self.assertFalse(self.login.take({"type": "login_line", "text": CODE}, True))
        self.assertEqual(self.notes, [])
        self.no_secret_logged()

    def test_not_written_after_its_end(self):
        self.login.take({"type": "login_start", "tool": "codex"}, True)
        self.login.finish(0)
        self.assertFalse(self.login.take({"type": "login_line", "text": CODE}, True))
        self.assertEqual(self.notes, [{"type": "login_end", "ok": True}])


class OutputTest(LoginBase):
    def test_escapes_out_typed_lines_and_repeats_left_out(self):
        self.login.typed.add(CODE)
        raw = (b"\x1b[1mVisit\x1b[0m: \x1b]8;;https://example.invalid/x\x07https://example.invalid/x\x1b]8;;\x07\r\n"
               + CODE.encode() + b"\r\nPaste code here: \r\nVisit: https://example.invalid/x\r\n")
        self.login.say(raw)
        self.assertEqual(self.notes, [])

    def test_an_input_field_drawn_by_the_tool_is_masked(self):
        typed = "SECRETCODE123#state456"
        self.login.typed.add(typed)
        self.login.say(b"\rPaste code here > SECRETCODE123#state456\r\n"
                       b"\x1b[2K\rPaste code here > SECRETCODE123\r\n"
                       b"state456 was sent\r\nLogin successful.\r\n")
        shown = "\n".join(n.get("text", "") for n in self.notes)
        for secret in ("SECRETCODE123", "state456"):
            self.assertNotIn(secret, shown)
        self.assertEqual(shown, "")

    def test_a_redraw_split_at_a_quiet_moment_stays_masked(self):
        typed = "SECRETCODE123#state456"
        self.login.typed.add(typed)
        buf = self.login.flush(b"Paste code here: \r\n\rPaste code here > SECRETCO")
        self.assertEqual(buf, b"Paste code here > SECRETCO")         # the head of the code: kept, not shown
        buf = self.login.flush(buf + b"DE123#state456")
        buf = self.login.flush(buf + b"\r\nLogin successful.\r\n")
        self.assertEqual(buf, b"")
        shown = "\n".join(n["text"] for n in self.notes)
        for secret in ("SECR", "SECRETCO", "DE123", "state456", "stat"):
            self.assertNotIn(secret, shown)
        self.assertEqual(shown, "")

    def test_a_prompt_waiting_for_input_is_shown(self):
        buf = self.login.flush(b"Paste code here > ")
        self.assertEqual(self.notes, [{"type": "login_output", "text": "Paste code here >"}])
        self.assertEqual(buf, b"Paste code here > ")         # kept: it may go on

    def test_an_unfinished_line_with_the_head_of_the_code_at_the_end(self):
        self.login.typed.add("SECRETCODE123")
        self.login.say(b"Login failed\r\nPaste code here > SECRE", final=True)
        self.assertEqual(self.notes, [])

    def test_watch_ends_with_its_status(self):
        pid = os.fork()
        if pid == 0:
            os._exit(0)
        r, w = os.pipe()
        os.write(w, b"hello\r\n")
        os.close(w)
        self.login.watch(pid, r, quiet=0.05)
        self.assertEqual(self.notes, [{"type": "login_output", "text": "hello"}, {"type": "login_end", "ok": True}])
        self.assertTrue(self.login.ended.is_set())

    def test_stop_kills_its_group_until_it_ends(self):
        self.login.watch = lambda pid, fd: None
        self.login.take({"type": "login_start", "tool": "claude"}, True)
        saved = R.LOGIN_KILL_WAIT
        R.LOGIN_KILL_WAIT = 0.01
        try:
            self.login.stop("the root window closed")
        finally:
            R.LOGIN_KILL_WAIT = saved
        self.assertEqual(self.killed, [signal.SIGTERM, signal.SIGKILL])

    def test_stop_before_start_ends_it(self):
        self.login.stop("not started")
        self.assertEqual(self.notes, [{"type": "login_end", "ok": False}])


class RealPtyTest(LoginBase):
    """On a real pty: echo off, the line goes in with CR, what comes back is shown."""

    def test_the_code_is_not_printed_back(self):
        tmp = tempfile.mkdtemp()
        saved = (R.LOGIN_CWD, R.LOGIN_TOOLS)
        R.LOGIN_CWD = tmp
        R.LOGIN_TOOLS = {"claude": ("/bin/sh", "-c", "echo 'Paste code here:'; read x; echo \"got ${#x}\"")}
        login = R.Login(lambda: True, self.notes.append)
        try:
            self.assertTrue(login.take({"type": "login_start", "tool": "claude"}, True))
            time.sleep(0.5)
            self.assertTrue(login.take({"type": "login_line", "text": CODE}, True))
            self.assertTrue(login.ended.wait(10))
        finally:
            R.LOGIN_CWD, R.LOGIN_TOOLS = saved
            os.rmdir(tmp)
        shown = "\n".join(n.get("text", "") for n in self.notes if n["type"] == "login_output")
        self.assertIn("Paste code here:", shown)
        self.assertNotIn(f"got {len(CODE)}", shown)
        self.assertNotIn(CODE, shown)
        self.assertEqual(self.notes[-1], {"type": "login_end", "ok": True})
        self.no_secret_logged()


class ArgsTest(unittest.TestCase):
    def test_login_args(self):
        me = pwd.getpwuid(os.getuid())
        if me.pw_uid == 0:
            self.skipTest("as a user")
        self.assertEqual(R.login_args_ok([me.pw_name, "0123456789ab", "--login"]), (me.pw_name, "0123456789ab", me.pw_uid))
        for bad in ([me.pw_name, "0123456789ab"], [me.pw_name, "0123456789ab", "--login", "x"],
                    [me.pw_name, "xyz", "--login"], ["root", "0123456789ab", "--login"],
                    [me.pw_name, "0123456789ab", "--", "claude"]):
            self.assertIsNone(R.login_args_ok(bad))


if __name__ == "__main__":
    unittest.main()
