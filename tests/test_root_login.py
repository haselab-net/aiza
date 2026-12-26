"""root's login without a screen through the relay (2026-12-18): the backend says
login_start to the relay's in.sock, shows its login_output lines, writes the user's code as one
login_line, and ends the session at login_end; the code is never logged.

    python3 -m unittest discover -s tests -v
"""
import inspect
import io
import json
import unittest

from test_shared_search import B

SID = "a1b2c3d4e5f6"
CODE = "SECRETCODE123#state456"


class FakeSock:
    def __init__(self, owner, name):
        self.owner, self.name = owner, name

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def sendall(self, data):
        self.owner.sent.append((self.name, data))

    def settimeout(self, t):
        pass

    def makefile(self, mode):
        if self.name == "in.sock":
            return io.BytesIO(b'{"ok":true}\n')
        return io.BytesIO(b"".join(json.dumps(o).encode() + b"\n" for o in self.owner.out))


class RootLoginTest(unittest.TestCase):
    def setUp(self):
        self.sent, self.out, self.events, self.logs, self.deleted, self.killed = [], [], [], [], [], []
        self.meta = {"id": SID, "preset": "claude-login-root", "tmux_location": "root", "pty_login": True,
                     "root_login": "claude"}
        self.fail_in = 0
        self.pins = {"unlock_key": "test-browser", "generation": "1" * 48, "launch": "2" * 48}
        B._root_login_bindings[SID] = self.pins
        B._root_login_cancelled.clear()
        B._REQ.unlock_key = "test-browser"
        stubs = {
            "_unlock_window_snapshot": lambda tier: {"generation": self.pins["generation"]},
            "_chat_root_sock": self.sock,
            "append_event": lambda sid, ev: self.events.append(ev),
            "log": self.logs.append,
            "load_meta": lambda sid: dict(self.meta),
            "save_meta": lambda sid, m: self.meta.update(m),
            "delete_session": self.deleted.append,
            "tmux_exec": lambda loc, args: self.killed.append((loc, args)),
            "require_unlock_if_outside_sandbox": lambda loc: None,
        }
        self.saved = {n: getattr(B, n) for n in stubs}
        for n, v in stubs.items():
            setattr(B, n, v)
        self.saved_sleep = B.time.sleep
        B.time.sleep = lambda s: None
        with B._root_logins_lock:
            B._root_logins.clear()

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        B.time.sleep = self.saved_sleep

    def sock(self, sid, name, timeout=10):
        if name == "in.sock" and self.fail_in:
            self.fail_in -= 1
            raise B.ChatNotSent("root の窓が閉じています")
        return FakeSock(self, name)

    def sent_objs(self, name):
        return [{k: v for k, v in json.loads(d).items() if k not in self.pins} for n, d in self.sent if n == name]

    def test_runs_the_relays_login_to_its_end(self):
        self.fail_in = 2
        self.out = [{"type": "login_output", "text": "Visit: https://example.invalid/x"},
                    {"type": "login_output", "text": "Paste code here > ●●●●"},
                    {"type": "login_end", "ok": True},
                    {"type": "login_output", "text": "after the end"}]
        B.root_login_run(SID, "claude")
        self.assertEqual(self.sent_objs("in.sock"), [{"type": "login_start", "tool": "claude"}])
        self.assertEqual(self.sent, [("in.sock", self.sent[0][1]), ("out.sock", (json.dumps(self.pins) + "\n").encode())])
        self.assertEqual([e.get("text") for e in self.events if e["type"] == "agent_output"],
                         ["Visit: https://example.invalid/x", "Paste code here > ●●●●"])
        self.assertIn({"type": "session_ended"}, self.events)
        self.assertTrue(self.meta["stopped"])
        self.assertEqual(self.deleted, [SID])                       # a Claude login: single-use
        self.assertEqual(self.killed, [("root", ["kill-session", "-t", SID])])
        self.assertNotIn(SID, B._root_logins)

    def test_said_when_it_cannot_start(self):
        self.fail_in = 10 ** 6
        saved = B.ROOT_LOGIN_WAIT
        B.ROOT_LOGIN_WAIT = -1
        try:
            B.root_login_run(SID, "codex")
        finally:
            B.ROOT_LOGIN_WAIT = saved
        self.assertTrue(any("始められませんでした" in (e.get("text") or "") for e in self.events))
        self.assertNotIn({"type": "session_ended"}, self.events)

    def test_the_code_goes_as_one_line_only_while_it_runs(self):
        with self.assertRaises(RuntimeError):
            B.root_login_write(SID, CODE)                          # not running
        with B._root_logins_lock:
            B._root_logins.add(SID)
        B.login_pty_write(SID, "  " + CODE + "  ")                # through the login-pty path
        self.assertEqual(self.sent_objs("in.sock"), [{"type": "login_line", "text": CODE}])
        for bad in (CODE + "\nmore", "x" * (B.ROOT_LOGIN_LINE_MAX + 1)):
            with self.assertRaises(RuntimeError):
                B.root_login_write(SID, bad)
        B.root_login_write(SID, CODE, submit=False)               # no Enter: nothing sent
        B.root_login_write(SID, "   ")
        self.assertEqual(len(self.sent), 1)
        self.fail_in = 1
        with self.assertRaises(RuntimeError) as cm:
            B.root_login_write(SID, CODE)
        self.assertIn("root の窓", str(cm.exception))
        for line in self.logs:
            self.assertNotIn("SECRETCODE", line)

    def test_only_a_root_pane_is_one(self):
        self.assertTrue(B.is_root_login(self.meta))
        self.assertFalse(B.is_root_login(dict(self.meta, tmux_location="host")))
        self.assertFalse(B.is_root_login(dict(self.meta, root_login="bash")))
        self.assertFalse(B.is_root_login({"pty_login": True}))

    def test_stop_ends_its_pane_in_the_root_window(self):
        B.login_pty_stop(SID)
        self.assertEqual(self.sent_objs("in.sock"), [{"type": "login_stop"}])

    def test_the_pane_runs_the_relay(self):
        src = inspect.getsource(B.create_session_unlocked)
        self.assertIn("inner_command = [CHAT_RELAY, pwd.getpwuid(os.getuid()).pw_name, session_id, ROOT_LOGIN_ARG]", src)
        self.assertIn("target=root_login_run", src)
        self.assertEqual(B.ROOT_LOGIN_TOOLS, {"claude-login-root": "claude", "codex-login-root": "codex"})


if __name__ == "__main__":
    unittest.main()
