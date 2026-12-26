"""Synthetic regressions for login isolation and cancellation; no real credentials."""
import io
import threading
import unittest
from unittest.mock import patch
from test_shared_search import B
from test_relay_login import R

class Isolation(unittest.TestCase):
    def test_unregistered_login_cannot_send_or_grow(self):
        for meta in ({"pty_login": True}, {"preset": "claude-login-keys"}, {"preset": "codex-login-root"}):
            with patch.object(B, "load_meta", return_value=meta), patch.object(B, "append_event") as write:
                with self.assertRaises(RuntimeError):
                    B.send_message("unregistered", "SECRET")
                write.assert_not_called()
                self.assertTrue(B.tree_grow_auth_only(meta))

    def test_unregistered_http_does_not_run_btw_or_tree(self):
        handler = object.__new__(B.Handler)
        handler._json = lambda code, obj: (code, obj)
        with patch.object(B, "btw_start") as btw, patch.object(B, "tree_grow_soon") as tree:
            status, body = handler._post_messages("unregistered", {"pty_login": True}, {"text": "/btw SECRET", "typed": True}, None)
            self.assertEqual(status, 409)
            self.assertTrue(body["not_sent"])
            btw.assert_not_called()
            tree.assert_not_called()

    def test_changed_root_browser_or_generation_never_sends(self):
        with patch.dict(B._root_login_bindings, {"synthetic": {"unlock_key": "browser-a", "generation": "old"}}), patch.object(B, "_unlock_window_snapshot", return_value={"generation": "new"}), patch.object(B, "_root_login_send") as send:
            with self.assertRaises(RuntimeError):
                B.root_login_write("synthetic", "secret")
            send.assert_not_called()

    def test_shared_view_hides_old_and_ephemeral_output(self):
        with patch.object(B, "load_meta", return_value={"preset": "codex-login"}):
            ev = B.event_for_viewer("unregistered", {"type": "agent_output", "text": "URL CODE", "seq": 2}, "reader")
            self.assertNotIn("URL", repr(ev))
            self.assertNotIn("CODE", repr(ev))

    def test_output_never_persists(self):
        with patch.object(B, "load_meta", return_value={"pty_login": True}), patch.object(B, "push_ephemeral") as push, patch.object(B, "_append_line") as disk:
            B.append_event("unregistered", {"type": "agent_output", "text": "URL CODE"})
            push.assert_called_once()
            disk.assert_not_called()

    def test_root_no_ack_is_failure(self):
        class Sock:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def settimeout(self, t): pass
            def sendall(self, data): pass
            def makefile(self, mode): return io.BytesIO(b"")
        with patch.dict(B._root_login_bindings, {"synthetic": {"launch": "x"}}), patch.object(B, "_chat_root_sock", return_value=Sock()):
            with self.assertRaises(RuntimeError):
                B._root_login_send("synthetic", {"type": "login_line", "text": "secret"})

class Races(unittest.TestCase):
    def test_stop_before_start(self):
        calls = []
        login = R.Login(lambda: True, lambda obj: None, spawn=lambda argv: calls.append(argv))
        login.stop("test")
        self.assertFalse(login.take({"type": "login_start", "tool": "claude"}, True))
        self.assertEqual(calls, [])

    def test_stop_during_spawn(self):
        entered, resume = threading.Event(), threading.Event()
        killed = []
        def spawn(argv):
            entered.set()
            self.assertTrue(resume.wait(2))
            return 987654321, 99
        login = R.Login(lambda: True, lambda obj: None, spawn=spawn, kill=lambda pid, sig: killed.append(sig))
        result = []
        with patch.object(login, "watch"), patch.object(R, "LOGIN_KILL_WAIT", 0):
            worker = threading.Thread(target=lambda: result.append(login.take({"type": "login_start", "tool": "claude"}, True)))
            worker.start()
            self.assertTrue(entered.wait(2))
            login.stop("cancel")
            resume.set()
            worker.join(2)
        self.assertEqual(result, [False])
        self.assertIn(R.signal.SIGKILL, killed)

    def test_every_cr_redraw_split_is_hidden(self):
        for split in range(1, 18):
            notes = []
            login = R.Login(lambda: True, notes.append)
            login.typed.add("SECRETCODE123456789")
            login.flush(b"SECRET"[:split] + b"\r")
            login.say(b"CODE123456789\r\n", final=True)
            self.assertEqual(notes, [])

class StopProcess(unittest.TestCase):
    def test_term_ignoring_child_is_reaped(self):
        import os, sys, tempfile, time
        sid = "synthetic-term-ignore"
        events = []
        with tempfile.TemporaryDirectory() as cwd, patch.object(B, "append_event", side_effect=lambda sid, ev: events.append(ev)), patch.object(B, "load_meta", return_value=None):
            worker = B.start_login_pty(sid, [sys.executable, "-c", "import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('READY',flush=True); time.sleep(60)"], {"PATH": "/usr/bin:/bin"}, cwd, quiet=0.02)
            try:
                deadline = time.monotonic() + 3
                while not events and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(events)
                B.login_pty_stop(sid)
                worker.join(2)
                self.assertFalse(worker.is_alive())
                self.assertNotIn(sid, B._login_ptys)
            finally:
                entry = B._login_ptys.get(sid)
                if entry:
                    os.killpg(entry["pid"], 9)
                    worker.join(2)
                B._login_pty_cancelled.discard(sid)
                B._login_pty_ids.discard(sid)
