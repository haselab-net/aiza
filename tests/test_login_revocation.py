import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_relay_login import R


class RevocationAudit(unittest.TestCase):
    def replay(self, *, before_read, recovered, split_frame=False, accepted=True):
        """Exercise the relay with fake peers, authorization and child cleanup."""
        handlers, captured, actions = {}, [], []
        pins = {"unlock_key": "synthetic", "generation": "1" * 48, "launch": "2" * 48}
        allowed = [True]
        ident = os.getuid()
        class Socket:
            def bind(self, path):
                self.name = Path(path).name
            def listen(self, count):
                pass
            def close(self):
                pass
        class Wire:
            def __init__(self, payload, output=False):
                self.payload = payload
                self.output = output
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def settimeout(self, timeout):
                pass
            def sendall(self, data):
                if self.output:
                    captured.append(data)
                    if not before_read:
                        allowed[0] = False
        class Job:
            def __init__(self, target, args=(), daemon=False):
                if args:
                    handlers[args[0].name] = args[1]
            def start(self):
                pass
        class End:
            closed = False
            def wait(self):
                handlers["in.sock"](Wire(dict(pins, type="login_start", tool="claude")))
                out = pins if accepted else dict(pins, launch="3" * 48)
                handlers["out.sock"](Wire(out, output=True))
            def is_set(self):
                return self.closed
        class Login:
            def __init__(self, authorize, note):
                self.note = note
                self.ended = End()
            def take(self, payload, from_user):
                self.note({"type": "login_output", "text": "synthetic-prompt"})
                if split_frame:
                    for _ in range(9):
                        self.note({"type": "login_output", "text": "x" * 7900})
                return True
            def stop(self, why):
                actions.append(why)
                self.ended.closed = recovered
        read = os.pread
        def pread(fd, size, offset):
            if before_read:
                allowed[0] = False
            return read(fd, size, offset)
        with tempfile.TemporaryDirectory() as scratch:
            dir_fd = os.open(scratch, os.O_RDONLY | os.O_DIRECTORY)
            try:
                with patch.object(R, "in_users_window", return_value=True), \
                     patch.object(R, "session_dir", return_value=(dir_fd, scratch)), \
                     patch.object(R.socket, "socket", side_effect=lambda *args: Socket()), \
                     patch.object(R.os, "chmod"), patch.object(R.os, "pread", side_effect=pread), \
                     patch.object(R, "peer_ok", return_value=True), patch.object(R, "peer_uid", return_value=ident), \
                     patch.object(R, "window_authz", side_effect=lambda *args: allowed[0]), \
                     patch.object(R, "read_lines", side_effect=lambda conn, n: iter([json.dumps(conn.payload)])), \
                     patch.object(R, "Login", Login), patch.object(R.threading, "Thread", Job), \
                     patch.object(R.signal, "signal"), patch.object(R.time, "sleep"):
                    self.assertEqual(R.main_login("synthetic-user", "aabb00000001", ident), 0)
            finally:
                os.close(dir_fd)
        return b"".join(captured), actions

    def test_revoked_authenticated_reader_only_receives_fixed_terminal(self):
        data, actions = self.replay(before_read=True, recovered=True)
        self.assertEqual(data, b'{"type":"login_end","ok":false}\n')
        self.assertEqual(actions, ["login window closed"])

    def test_revoked_without_confirmed_recovery_receives_nothing(self):
        data, actions = self.replay(before_read=True, recovered=False)
        self.assertEqual(data, b"")
        self.assertEqual(actions, ["login window closed"])

    def test_reader_without_matching_pin_receives_no_terminal(self):
        data, actions = self.replay(before_read=True, recovered=True, accepted=False)
        self.assertEqual(data, b"")
        self.assertEqual(actions, [])

    def test_fixed_terminal_remains_a_separate_frame_after_revocation(self):
        data, actions = self.replay(before_read=False, recovered=True, split_frame=True)
        frames = []
        for frame in data.splitlines():
            try:
                frames.append(json.loads(frame))
            except ValueError:
                continue
        self.assertEqual(actions, ["login window closed"])
        self.assertGreater(len(data), 65536)
        self.assertEqual([f for f in frames if f.get("type") == "login_end"], [{"type": "login_end", "ok": False}],
                         "fixed terminal notification was joined to a partial JSON record")


class BackendRecoveryAudit(unittest.TestCase):
    def test_terminal_after_partial_frame_is_recognized_for_cleanup(self):
        import io
        from contextlib import contextmanager
        from test_shared_search import B

        data, _ = RevocationAudit().replay(before_read=False, recovered=True, split_frame=True)
        sid = "aabb00000001"
        pins = {"unlock_key": "synthetic", "generation": "1" * 48, "launch": "2" * 48}
        meta = {"root_login": "codex", "tmux_location": "root", "preset": "codex-login-root"}
        class Stream:
            def sendall(self, data):
                pass
            def settimeout(self, timeout):
                pass
            def makefile(self, mode):
                return io.BytesIO(data)
        @contextmanager
        def root_socket(session_id, name):
            self.assertEqual(name, "out.sock")
            yield Stream()
        def send(session_id, payload):
            if payload.get("type") == "login_stop":
                raise B.ChatNotSent("synthetic window revocation")
        with patch.dict(B._root_login_bindings, {sid: pins}), \
             patch.object(B, "_root_login_send", side_effect=send), \
             patch.object(B, "_chat_root_sock", side_effect=root_socket), \
             patch.object(B, "load_meta", return_value=meta), \
             patch.object(B, "save_meta") as save, patch.object(B, "append_event") as publish, \
             patch.object(B, "tmux_exec"):
            B.root_login_run(sid, "codex")
            self.assertTrue(meta.get("stopped"), "backend did not recognize the terminal frame")
            self.assertNotIn(sid, B._root_login_bindings)
            save.assert_called_once()
            publish.assert_any_call(sid, {"type": "session_ended"})
