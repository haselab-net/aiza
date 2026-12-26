"""aiza-login-list reads everyone's files as root: whatever one user keeps in theirs, the others' rows come, that
login alone is "unreadable", and nothing of the file or its place is said.

    python3 -m unittest discover -s tests -v
"""
import base64
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import signal
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

PATH = Path(__file__).resolve().parent.parent / "bin" / "aiza-login-list"
_loader = importlib.machinery.SourceFileLoader("aiza_login_list_unreadable", str(PATH))
L = importlib.util.module_from_spec(importlib.util.spec_from_loader(_loader.name, _loader))
_loader.exec_module(L)
UID = os.getuid()
CRED = {"claudeAiOauth": {"refreshToken": "SECRET-r", "subscriptionType": "max"}}
BAD = {"logged_in": False, "unreadable": True}


class Waited(BaseException):
    """not an OSError, as TimeoutError is: the tool would take that for an answer"""


def waited(*a):
    raise Waited


class UnreadableTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.top = Path(t.name)
        for u in ("alice", "bob"):
            self.put(u, ".claude/.credentials.json", CRED)
            self.put(u, ".claude.json", {"oauthAccount": {"emailAddress": u + "@example.com", "organizationName": "研究室　A"}})
            self.put(u, ".codex/auth.json", self.codex({"email": u + "@example.org"}))
        for obj, name, v in (
                (L.os, "geteuid", lambda: 0), (L.sys, "argv", ["aiza-login-list"]), (L, "root_window_open", lambda u: False),
                (L.grp, "getgrnam", lambda n: types.SimpleNamespace(gr_mem=["alice", "bob"])),
                (L.pwd, "getpwnam", lambda n: types.SimpleNamespace(pw_uid=UID, pw_dir=str(self.top / n)))):
            p = mock.patch.object(obj, name, v)
            p.start()
            self.addCleanup(p.stop)
        if UID < 1000:
            self.skipTest("an ordinary user's files are needed")
        self.addCleanup(signal.signal, signal.SIGALRM, signal.signal(signal.SIGALRM, waited))
        self.addCleanup(signal.alarm, 0)

    def codex(self, claims):
        body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode()
        return {"tokens": {"refresh_token": "SECRET-c", "id_token": f"h.{body}.s"}}

    def put(self, user, rel, data):
        f = self.top / user / "sandhome" / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(data if isinstance(data, str) else json.dumps(data))
        return f

    def rows(self):
        """-> (alice's sandbox, bob's sandbox); it must answer at once, whole, with nothing on stderr"""
        out, err = io.StringIO(), io.StringIO()
        signal.alarm(10)
        with mock.patch.dict(os.environ, {"SUDO_USER": "bob"}), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = L.main()
        signal.alarm(0)
        out.getvalue().encode()
        self.assertEqual((code, err.getvalue()), (0, ""))
        self.assertNotIn("SECRET", out.getvalue())
        self.assertNotIn(str(self.top), out.getvalue())
        got = json.loads(out.getvalue())
        a, b = (u["scopes"]["sandbox"] for u in got["users"])
        self.assertEqual((b["claude"]["email"], b["claude"]["org"], b["codex"]["email"]), ("bob@example.com", "研究室　A", "bob@example.org"))
        return a, b

    def test_as_before_when_all_is_well_or_not_there(self):
        a, _ = self.rows()
        self.assertEqual(a["claude"], {"logged_in": True, "method": "Claude account", "plan": "max", "email": "alice@example.com", "org": "研究室　A"})
        for rel in (".claude.json", ".claude/.credentials.json", ".codex/auth.json"):
            (self.top / "alice" / "sandhome" / rel).unlink()
        a, _ = self.rows()
        self.assertEqual((a["claude"], a["codex"]), ({"logged_in": False}, {"logged_in": False}))

    def test_what_a_file_holds(self):
        deep = "[" * 200000
        for what in (deep, '{"a":' * 100000, "[]", '"SECRET"', "3", "null", "SECRET not json", "", "\x00", '{"n": ' + "9" * 5000 + "}"):
            self.put("alice", ".claude/.credentials.json", what)
            self.put("alice", ".codex/auth.json", what)
            a, _ = self.rows()
            self.assertEqual((a["claude"], a["codex"]), (BAD, BAD), what[:20])

    def test_a_login_that_can_be_read_stays_one(self):
        self.put("alice", ".claude.json", "[" * 200000)            # the account's name only
        self.assertEqual(self.rows()[0]["claude"], {"logged_in": True, "method": "Claude account", "plan": "max"})

    def test_a_token_that_is_not_one(self):
        deep = base64.urlsafe_b64encode(b"[" * 200000).decode()
        for tok in ("h." + base64.urlsafe_b64encode(b"[]").decode() + ".s", "h." + deep + ".s", "h.!.s", "x", 3, ["h", "b"], {"a": 1}):
            self.put("alice", ".codex/auth.json", {"tokens": {"refresh_token": "SECRET", "id_token": tok}})
            self.assertEqual(self.rows()[0]["codex"], {"logged_in": True, "method": "ChatGPT", "email": None, "plan": None})

    def test_what_is_shown_is_short_plain_text(self):
        for bad in ({"a": 1}, ["x"], 3, True, "\ud800", "\n\x1b\u202e", ""):
            self.put("alice", ".claude.json", {"oauthAccount": {"emailAddress": bad, "organizationName": bad}})
            self.put("alice", ".claude/.credentials.json", {"claudeAiOauth": {"accessToken": "x", "subscriptionType": bad}})
            self.put("alice", ".codex/auth.json", self.codex({"email": bad, "https://api.openai.com/auth": {"chatgpt_plan_type": bad}}))
            a, _ = self.rows()
            self.assertEqual([a["claude"][k] for k in ("email", "org", "plan")] + [a["codex"]["email"], a["codex"]["plan"]], [None] * 5, bad)
        self.put("alice", ".codex/auth.json", self.codex({"email": "a" * 100000}))
        self.assertEqual(len(self.rows()[0]["codex"]["email"]), L.MAX_TEXT)

    def test_a_file_that_would_hold_the_open(self):
        f = self.top / "alice" / "sandhome" / ".codex" / "auth.json"
        f.unlink()
        os.mkfifo(f)
        self.assertEqual(self.rows()[0]["codex"], BAD)

    def test_a_link_a_folder_or_too_large(self):
        home = self.top / "alice" / "sandhome"
        f, theirs = home / ".codex" / "auth.json", self.top / "bob" / "sandhome" / ".codex"
        f.unlink()
        for to in (theirs / "auth.json", self.top / "nowhere"):    # there or not: it looks the same
            f.symlink_to(to)
            self.assertEqual(self.rows()[0]["codex"], BAD)
            f.unlink()
        f.mkdir()
        self.assertEqual(self.rows()[0]["codex"], BAD)
        f.rmdir()
        f.parent.rmdir()
        for to in (theirs, self.top / "nowhere"):
            f.parent.symlink_to(to)
            self.assertEqual(self.rows()[0]["codex"], BAD)
            f.parent.unlink()
        self.put("alice", ".codex/auth.json", json.dumps(self.codex({"email": "x"})) + " " * L.MAX_BYTES)
        self.assertEqual(self.rows()[0]["codex"], BAD)

    def test_the_email_boxs_folder_is_not_a_link(self):
        box = self.top / "alice" / "mailbox"
        for make, shown in ((lambda: box.symlink_to(self.top), False), (box.mkdir, True)):
            make()
            with mock.patch.object(L, "json", types.SimpleNamespace(loads=json.loads, dump=lambda d, *a, **k: self.assertEqual(
                    "email" in d["users"][0]["scopes"], shown))), mock.patch.dict(os.environ, {"SUDO_USER": "bob"}):
                self.assertEqual(L.main(), 0)
            if box.is_symlink():
                box.unlink()

    def test_a_file_that_grows_while_it_is_read(self):
        self.put("alice", ".codex/auth.json", json.dumps(self.codex({"email": "x"})) + " " * L.MAX_BYTES)
        real = os.fstat

        def small(fd):
            st = real(fd)
            return types.SimpleNamespace(st_uid=st.st_uid, st_mode=st.st_mode, st_size=min(st.st_size, 10))
        with mock.patch.object(L.os, "fstat", small):
            self.assertEqual(self.rows()[0]["codex"], BAD)

    def test_anything_unforeseen_is_that_persons_own(self):
        real = L.claude_login

        def odd(home, uid, base):
            if home.endswith("alice"):
                raise KeyError("SECRET")
            return real(home, uid, base)
        with mock.patch.object(L, "claude_login", odd):
            a, _ = self.rows()
        self.assertEqual((a["claude"], a["codex"]["email"]), (BAD, "alice@example.org"))


if __name__ == "__main__":
    unittest.main()
