"""aiza-login-list, run as root through sudo, reads every user's logins: who gets nothing from it, what it never
follows (a link, a file of someone else's), root's logins only with a root window, no secret in what it prints;
and the backend's GET /logins on top of it.

    python3 -m unittest discover -s tests -v
"""
import base64
import contextlib
import http.client
import importlib.machinery
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import threading
import types
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from test_shared_search import B

PATH = Path(__file__).resolve().parent.parent / "bin" / "aiza-login-list"
_loader = importlib.machinery.SourceFileLoader("aiza_login_list", str(PATH))
L = importlib.util.module_from_spec(importlib.util.spec_from_loader(_loader.name, _loader))
_loader.exec_module(L)
UID = os.getuid()
CLAUDE = {"claudeAiOauth": {"accessToken": "SECRET-a", "refreshToken": "SECRET-r", "subscriptionType": "max"}}


def jwt(claims):
    return "h." + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=") + ".SECRET-s"


class ReadTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.top = Path(t.name)
        self.home = self.top / "home"
        (self.home / "d").mkdir(parents=True)
        (self.home / "d" / "a.json").write_text('{"x": 1}')

    def test_a_file_of_ones_own(self):
        self.assertEqual(L.read_json(str(self.home), UID, "d/a.json"), {"x": 1})

    def test_no_link_is_followed(self):
        out = self.top / "out"
        out.mkdir()
        (out / "a.json").write_text('{"x": "theirs"}')
        (self.home / "l.json").symlink_to(out / "a.json")          # the file
        (self.home / "ld").symlink_to(out)                         # a folder on the way
        (self.top / "lhome").symlink_to(self.home)                 # the home itself
        for home, rel in ((self.home, "l.json"), (self.home, "ld/a.json"), (self.top / "lhome", "d/a.json")):
            self.assertIsNone(L.read_json(str(home), UID, rel), rel)

    def test_someone_elses_file_or_folder(self):
        self.assertIsNone(L.read_json(str(self.home), UID + 1, "d/a.json"))
        real, ino = os.fstat, (self.home / "d" / "a.json").stat().st_ino

        def theirs(fd):                                            # the folder one's own, the file not
            st = real(fd)
            return types.SimpleNamespace(st_uid=UID + 1, st_mode=st.st_mode, st_size=st.st_size) if st.st_ino == ino else st
        with mock.patch.object(L.os, "fstat", theirs):
            self.assertIsNone(L.read_json(str(self.home), UID, "d/a.json"))

    def test_not_a_file_or_too_large(self):
        self.assertIsNone(L.read_json(str(self.home), UID, "d"))
        with mock.patch.object(L, "MAX_BYTES", 4):
            self.assertIsNone(L.read_json(str(self.home), UID, "d/a.json"))
        (self.home / "bad.json").write_text("{")
        self.assertIsNone(L.read_json(str(self.home), UID, "bad.json"))


class MainTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.top = Path(t.name)
        for u in ("alice", "bob", "sys"):
            h = self.top / u / "sandhome"
            (h / ".claude").mkdir(parents=True)
            (h / ".codex").mkdir()
            (h / ".claude" / ".credentials.json").write_text(json.dumps(CLAUDE))
            (h / ".claude.json").write_text(json.dumps({"oauthAccount": {"emailAddress": u + "@example.com"}}))
            (h / ".codex" / "auth.json").write_text(json.dumps({"tokens": {
                "refresh_token": "SECRET-c", "id_token": jwt({"email": u + "@example.org"})}}))
        self.members = ["alice", "bob", "sys", "gone"]
        uids = {"alice": 1001, "bob": 1002, "sys": 999}
        self.asked = []

        def getpwnam(n):
            return types.SimpleNamespace(pw_uid=uids[n], pw_dir=str(self.top / n))
        real = L.read_json
        self.read = []

        def read_json(home, uid, rel, *a):
            self.read.append((home, uid))
            return real(home, UID, rel, *a) if home != "/root" else None
        for obj, name, v in ((L.os, "geteuid", lambda: 0), (L.pwd, "getpwnam", getpwnam), (L, "read_json", read_json),
                             (L.grp, "getgrnam", lambda n: types.SimpleNamespace(gr_mem=self.members)),
                             (L, "root_window_open", lambda u: self.asked.append(u) or self.window),
                             (L.sys, "argv", ["aiza-login-list"])):
            p = mock.patch.object(obj, name, v)
            p.start()
            self.addCleanup(p.stop)
        self.window = False

    def run_as(self, sudo_user):
        out, err = io.StringIO(), io.StringIO()
        env = {k: v for k, v in os.environ.items() if k != "SUDO_USER"}
        if sudo_user is not None:
            env["SUDO_USER"] = sudo_user
        with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            return L.main(), out.getvalue()

    def test_who_gets_nothing(self):
        for who, code in ((None, 2), ("", 2), ("mallory", 3), ("root", 3)):
            self.assertEqual(self.run_as(who), (code, ""), who)
        with mock.patch.object(L.os, "geteuid", lambda: 1001):
            self.assertEqual(self.run_as("alice"), (2, ""))
        with mock.patch.object(L.sys, "argv", ["aiza-login-list", "root"]):
            self.assertEqual(self.run_as("alice"), (2, ""))
        with mock.patch.object(L.grp, "getgrnam", side_effect=KeyError):
            self.assertEqual(self.run_as("alice"), (3, ""))
        self.assertEqual((self.read, self.asked), ([], []))        # refused before anything is read

    def test_the_members_only_and_no_secret(self):
        code, out = self.run_as("alice")
        got = json.loads(out)
        self.assertEqual((code, [u["user"] for u in got["users"]]), (0, ["alice", "bob"]))   # no system account, no one gone
        self.assertEqual(got["users"][1]["scopes"]["sandbox"]["claude"]["email"], "bob@example.com")
        self.assertEqual(got["users"][1]["scopes"]["sandbox"]["codex"]["email"], "bob@example.org")
        self.assertNotIn("SECRET", out)
        self.assertEqual({h for h, u in self.read if u == 1002}, {str(self.top / "bob")})    # each as its owner

    def test_roots_only_with_the_callers_root_window(self):
        self.assertIsNone(json.loads(self.run_as("alice")[1])["root"])
        self.assertNotIn("/root", [h for h, _ in self.read])
        self.window = True
        self.assertEqual(json.loads(self.run_as("bob")[1])["root"]["user"], "root")
        self.assertEqual(self.asked, ["alice", "bob"])             # the caller's window, no one else's


class RootWindowTest(unittest.TestCase):
    def ask(self, answer):
        class Sock:
            def __enter__(s):
                return s

            def __exit__(s, *a):
                pass

            def settimeout(s, n):
                pass

            def connect(s, path):
                if answer is None:
                    raise FileNotFoundError(path)

            def sendall(s, b):
                self.sent = json.loads(b)

            def recv(s, n):
                nonlocal answer
                got, answer = answer, b""
                return got
        with mock.patch.object(L.socket, "socket", lambda *a: Sock()):
            return L.root_window_open("alice")

    def test_only_an_open_root_window(self):
        ok = {"ok": True, "unlocked": True, "tier": "root"}
        self.assertTrue(self.ask(json.dumps(ok).encode() + b"\n"))
        self.assertEqual((self.sent["user"], self.sent["tier"]), ("alice", "root"))
        for d in ({"tier": "host"}, {"unlocked": False}, {"ok": False}, {"tier": None}):
            self.assertFalse(self.ask(json.dumps({**ok, **d}).encode() + b"\n"), d)
        for raw in (None, b"", b"not json\n", json.dumps(ok).encode()[:-4]):      # no daemon, no answer, a cut one
            self.assertFalse(self.ask(raw), raw)


class BackendTest(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), B.Handler)
        th = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        th.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.run = subprocess.CompletedProcess([], 0, json.dumps({"users": [], "root": {"user": "root"}}), "")
        self.calls = []
        self.window, self.still = "g1", True

        def unlock(tier, *a, **k):
            if self.window is None:
                raise B.UnlockRequired("locked", tier)
            return self.window
        for p in (mock.patch.object(B.subprocess, "run", lambda a, **k: self.calls.append(a) or self.run),
                  mock.patch.object(B, "require_unlock_if_outside_sandbox", unlock),
                  mock.patch.object(B, "_window_still_authorized", lambda t, g: self.still and (t, g) == ("root", "g1"))):
            p.start()
            self.addCleanup(p.stop)

    def get(self, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        try:
            c.request("GET", "/logins", headers=headers)
            r = c.getresponse()
            return r.status, json.loads(r.read())
        finally:
            c.close()

    def test_roots_part_goes_without_a_live_root_window(self):
        self.assertEqual(self.get(), (200, {"users": [], "root": {"user": "root"}}))
        self.window = None
        self.assertEqual(self.get(), (200, {"users": [], "root": None}))
        self.window, self.still = "g1", False                      # closed while the helper ran
        self.assertEqual(self.get(), (200, {"users": [], "root": None}))

    def test_someone_else_and_a_refusal(self):
        self.assertEqual(self.get(**{"X-Aiza-On-Behalf-Of": "someone"})[0], 403)
        self.assertEqual(self.calls, [])
        self.run = subprocess.CompletedProcess([], 3, "", "")
        code, got = self.get()
        self.assertEqual((code, "users" in got), (403, False))
        for bad in (subprocess.CompletedProcess([], 1, '{"users": []}', "x"), subprocess.CompletedProcess([], 0, "", "")):
            self.run = bad
            code, got = self.get()
            self.assertEqual((code, "users" in got), (502, False))


if __name__ == "__main__":
    unittest.main()
