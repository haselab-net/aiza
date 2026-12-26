"""aiza-passkey, the command: an ordinary user acts on their own account and the host tier only, and is told no
before aiza-unlockd is asked; what aiza-unlockd refuses is a failure with no address to open.

    python3 -m unittest discover -s tests -v
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

PATH = Path(__file__).resolve().parent.parent / "bin" / "aiza-passkey"
_loader = importlib.machinery.SourceFileLoader("aiza_passkey_cli", str(PATH))
P = importlib.util.module_from_spec(importlib.util.spec_from_loader(_loader.name, _loader))
_loader.exec_module(P)


class PasskeyCliTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.top = Path(t.name)
        (self.top / "webauthn.json").write_text('{"origin": "https://aiza.example.com"}')
        self.asked, self.answer, self.uid = [], {"ok": True, "token": "TOKEN"}, 1001
        self.srv = socket.socket(socket.AF_UNIX)
        self.srv.bind(str(self.top / "s"))
        self.srv.listen(8)
        self.srv.settimeout(20)
        self.addCleanup(self.srv.close)
        threading.Thread(target=self.serve, daemon=True).start()
        for obj, name, v in ((P, "SOCK_PATH", str(self.top / "s")), (P, "WEBAUTHN_CONFIG_PATH", str(self.top / "webauthn.json")),
                             (P.os, "geteuid", lambda: self.uid), (P.getpass, "getuser", lambda: "alice")):
            p = mock.patch.object(obj, name, v)
            p.start()
            self.addCleanup(p.stop)

    def serve(self):
        with contextlib.suppress(OSError):
            while True:
                c, _ = self.srv.accept()
                with c:
                    c.settimeout(5)
                    self.asked.append(json.loads(c.makefile("rb").readline()))
                    a = self.answer
                    c.sendall(a if isinstance(a, bytes) else json.dumps(a).encode() + b"\n")

    def cli(self, *args):
        """-> (exit code, stdout, what aiza-unlockd was asked)"""
        self.asked.clear()
        out, code = io.StringIO(), 0
        with mock.patch.object(P.sys, "argv", ["aiza-passkey", *args]), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            try:
                P.main()
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), list(self.asked)

    def test_not_for_someone_else_nor_the_root_tier(self):
        for args in (("register", "bob"), ("register", "root"), ("register", "alice", "--tier", "root"),
                     ("register", "bob", "--tier", "root"), ("revoke", "bob", "c1"), ("revoke", "bob", "c1", "--stop"),
                     ("lock", "bob"), ("list", "bob"), ("status", "bob"), ("first-key-window", "alice"),
                     ("first-key-window", "bob", "--hours", "1")):
            self.assertEqual(self.cli(*args), (1, "", []), args)

    def test_ones_own(self):
        code, out, asked = self.cli("register", "alice")
        self.assertEqual((code, asked), (0, [{"verb": "mint-registration-token", "user": "alice", "tier": "host"}]))
        self.assertIn("https://aiza.example.com/agents/passkey/register?user=alice#token=TOKEN", out)   # in the fragment
        self.answer = {"ok": True, "credentials": {}, "unlocked": False}
        for cmd, verb in (("list", "list-credentials"), ("status", "status")):
            self.assertEqual(self.cli(cmd)[2], [{"verb": verb, "user": "alice"}])       # no name: oneself, not everyone

    def test_root_may(self):
        self.uid = 0
        self.assertEqual(self.cli("register", "bob", "--tier", "root")[2],
                         [{"verb": "mint-registration-token", "user": "bob", "tier": "root"}])
        self.answer = {"ok": True, "until": 0}
        self.assertEqual(self.cli("first-key-window", "bob", "--hours", "1")[2],
                         [{"verb": "open-first-key-window", "user": "bob", "hours": 1.0}])

    def test_what_the_daemon_refuses(self):
        self.answer = {"ok": False, "error": "no", "token": "TOKEN"}
        for args in (("register", "alice"), ("revoke", "alice", "c1"), ("lock", "alice"), ("list",)):
            code, out, asked = self.cli(*args)
            self.assertEqual((code, out, len(asked)), (1, "", 1), args)
        self.assertNotIn("unlocked", self.cli("status")[1])

    def test_no_daemon_or_no_answer(self):
        for self.answer in (b"", b"{\n"):
            self.assertEqual(self.cli("lock", "alice")[:2], (1, ""))
        with mock.patch.object(P, "SOCK_PATH", str(self.top / "none")):
            self.assertEqual(self.cli("lock", "alice")[:2], (1, ""))


if __name__ == "__main__":
    unittest.main()
