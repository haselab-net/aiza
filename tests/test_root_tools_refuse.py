"""The shell tools that run as root, with every command they call a stand-in that only writes itself down, and their
folders a temporary one: aigw-root-tmux-grant (hands root's tmux to one user), aiza-set-email (ties a Google address
to an account) and aiza-proxy-handler (starts a user's backend). What each refuses, and that a refusal does nothing.

    python3 -m unittest discover -s tests -v
"""
import hashlib
import json
import os
import pty
import select
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / "bin"
LOG = 'printf "%s\\n" "$(basename "$0") $*" >> "$T_LOG"\n'
PASSWD = ("root:x:0:0:root:/root:/bin/bash\n"
          "alice:x:1001:1001:Alice A,r1,w1,h1,old@example.com:/home/alice:/bin/bash\n"
          "bob:x:1002:1002:Bob B,,,, Bob@Example.com :/home/bob:/bin/bash\n"
          "daemonx:x:999:999::/:/bin/false\n")
GETENT = """[ "$1" = passwd ] || exit 2
[ $# -gt 1 ] || { cat "$T_PASSWD"; exit 0; }
awk -F: -v k="$2" '$1 == k || $3 == k { print; n = 1 } END { exit n ? 0 : 2 }' "$T_PASSWD"
"""


class Tool(unittest.TestCase):
    tool, moved, stubs = None, (), {}

    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix="art-", dir="/tmp")         # short: a socket's path has a limit
        self.addCleanup(t.cleanup)
        self.top = Path(t.name)
        text = (BIN / self.tool).read_text()
        for old, new in self.moved:
            self.assertIn(old, text, "the tool changed: this test's stand-in no longer fits it")
            text = text.replace(old, new.replace("@", str(self.top)))
        self.copy = self.top / "tool"
        self.copy.write_text(text)
        self.bin = self.top / "bin"
        self.bin.mkdir()
        self.stub("getent", GETENT)
        for name, body in self.stubs.items():
            self.stub(name, body)
        (self.top / "passwd").write_text(PASSWD)
        self.log = self.top / "log"
        self.env = {"PATH": f"{self.bin}:/usr/bin:/bin", "T_LOG": str(self.log), "T_PASSWD": str(self.top / "passwd"),
                    "LC_ALL": "C.UTF-8"}

    def stub(self, name, body):
        f = self.bin / name
        f.write_text("#!/bin/bash\n" + body)
        f.chmod(0o755)

    def calls(self):
        got = self.log.read_text().splitlines() if self.log.exists() else []
        self.log.write_text("")
        return [x.replace(str(self.top), "@") for x in got]

    def run_tool(self, *args, **kw):
        return subprocess.run(["/bin/bash", str(self.copy), *args], env=self.env, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=30, **kw)


class RootTmuxGrantTest(Tool):
    tool = "aigw-root-tmux-grant"
    moved = (("/run/aigw-root-tmux", "@/run"), ("/root", "@/root"))
    stubs = {**{n: LOG for n in ("chown", "setfacl", "install")},
             "tmux": LOG, "sleep": "exit 0\n",
             "systemctl": LOG + '[ "${T_ACTIVE:-0}" = 1 ]\n',
             # the folder's owner said to be T_UID, its mode the real one
             "stat": 'echo "${T_UID:-0} $(/usr/bin/stat -c %a "$3")"\n'}

    def setUp(self):
        super().setUp()
        self.dir = self.top / "run" / "alice"
        self.dir.mkdir(parents=True)
        self.dir.chmod(0o711)
        (self.top / "root" / ".claude" / "projects").mkdir(parents=True)
        (self.top / "root" / ".claude" / "sessions").mkdir()
        self.sock = self.dir / "sock"
        self.bind(self.sock)

    def bind(self, path):
        s = socket.socket(socket.AF_UNIX)
        self.addCleanup(s.close)
        s.bind(str(path))
        path.chmod(0o666)

    def test_the_named_user_only_and_reading_only(self):
        r = self.run_tool("alice")
        self.assertEqual(r.returncode, 0, r.stderr)
        got = self.calls()
        self.assertEqual([c for c in got if c.startswith(("chown", "tmux"))],
                         ["chown -h alice @/run/alice/sock", "tmux -S @/run/alice/sock server-access -aw alice"])
        self.assertEqual(self.sock.stat().st_mode & 0o777, 0o600)
        acl = [c.split() for c in got if c.startswith("setfacl")]
        self.assertTrue(acl)
        for c in acl:
            entry = c[c.index("-m") + 1]
            self.assertRegex(entry, r"^u:alice:(--x|rX|r-x|r--)$")
            if c[-1] in ("@/root", "@/root/.claude"):
                self.assertEqual((entry, len(c)), ("u:alice:--x", 4))      # passed through, never listed

    def refused(self, *args):
        r = self.run_tool(*args)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.calls(), [])

    def test_no_such_user(self):
        self.refused()
        self.refused("")
        self.refused("nobody-here")
        self.refused("nobody-here", "--revoke")

    def test_a_folder_that_is_not_roots_own(self):
        self.env["T_UID"] = "1001"
        self.refused("alice")
        self.env["T_UID"] = "0"
        for mode in (0o777, 0o755, 0o1711):
            self.dir.chmod(mode)
            self.refused("alice")
        self.dir.chmod(0o711)
        self.dir.rename(self.top / "real")
        self.dir.symlink_to(self.top / "real")
        self.refused("alice")
        self.assertEqual((self.top / "real" / "sock").stat().st_mode & 0o777, 0o666)

    def test_a_link_or_a_file_where_the_socket_is(self):
        self.sock.rename(self.top / "other")
        self.sock.symlink_to(self.top / "other")
        self.refused("alice")
        self.assertEqual((self.top / "other").stat().st_mode & 0o777, 0o666)
        self.sock.unlink()
        self.refused("alice")                                              # none came
        self.sock.write_text("")
        self.refused("alice")

    def test_roots_own_resume_grants_no_one(self):
        mark = self.top / "run-nogrant" / "alice"
        mark.parent.mkdir()
        mark.write_text("")
        self.assertEqual(self.run_tool("alice").returncode, 0)
        self.assertEqual(self.calls(), ["chown -h root:root @/run/alice/sock"])
        self.assertEqual(self.sock.stat().st_mode & 0o777, 0o600)
        self.assertFalse(mark.exists())                                    # for the one start only

    def test_revoke_takes_all_of_it_back(self):
        self.run_tool("alice")
        given = {c.split()[-1] for c in self.calls() if c.startswith("setfacl")}
        for active in ("1", "0"):
            self.env["T_ACTIVE"] = active
            self.assertEqual(self.run_tool("alice", "--revoke").returncode, 0)
            got = self.calls()
            self.assertEqual({c.split()[-1] for c in got if c.startswith("setfacl")}, given)
            self.assertTrue(all("-x u:alice" in c for c in got if c.startswith("setfacl")), got)
            if active == "1":                                              # kept, for a later grant: root's again
                self.assertIn("chown -h root:root @/run/alice/sock", got)
                self.assertIn("tmux -S @/run/alice/sock server-access -d alice", got)
                self.assertTrue(self.sock.is_socket())
            else:
                self.assertFalse(self.sock.exists())

    def test_revoke_follows_no_link(self):
        self.dir.rename(self.top / "real")
        self.dir.symlink_to(self.top / "real")
        for self.env["T_ACTIVE"] in ("1", "0"):
            self.run_tool("alice", "--revoke")
            self.assertFalse([c for c in self.calls() if c.startswith("chown")])
            self.assertEqual((self.top / "real" / "sock").stat().st_mode & 0o777, 0o666)


class SetEmailTest(Tool):
    tool = "aiza-set-email"
    moved = (("/var/lib/aiza-email-proof", "@/proof"), ('pwd.getpwnam("aiza").pw_uid', 'int(os.environ["T_GW"])'))
    stubs = {"id": 'echo "${T_ID:-0}"\n', "usermod": LOG, "sudo": LOG}
    CODE = "0123456789ab"

    def setUp(self):
        super().setUp()
        self.proof = self.top / "proof"
        self.proof.mkdir()
        self.env.update(SUDO_USER="alice", T_GW=str(os.getuid()))

    def put(self, email="new@example.com", exp=600, code=CODE):
        f = self.proof / hashlib.sha256(code.encode()).hexdigest()
        f.write_text(json.dumps({"email": email, "exp": time.time() + exp}))
        return f

    def at_terminal(self, answer, *args):
        """-> (exit code, what was shown): run at a terminal, `answer` typed at the question"""
        main, side = pty.openpty()
        p = subprocess.Popen(["/bin/bash", str(self.copy), *args], env=self.env, stdin=side, stdout=side, stderr=side,
                             start_new_session=True)
        os.close(side)
        shown, end, typed = b"", time.time() + 20, False
        try:
            while time.time() < end:
                if select.select([main], [], [], 0.2)[0]:
                    try:
                        b = os.read(main, 4096)
                    except OSError:
                        break
                    if not b:
                        break
                    shown += b
                    if b"[y/N]" in shown and not typed:
                        typed = True
                        os.write(main, answer.encode() + b"\n")
                elif p.poll() is not None:
                    break
            return p.wait(timeout=10), shown.decode(errors="replace")
        finally:
            if p.poll() is None:
                p.kill()
                p.wait(timeout=10)
            os.close(main)

    def refused(self, code=CODE, answer="y"):
        rc, shown = self.at_terminal(answer, "--code", code)
        self.assertEqual((rc, self.calls()), (1, []), shown)
        return shown

    def test_a_code_asked_at_a_terminal_ties_the_address_to_the_caller(self):
        f = self.put("New@Example.com")
        rc, shown = self.at_terminal("y", "--code", self.CODE)
        self.assertEqual(rc, 0, shown)
        self.assertEqual(self.calls(), ["usermod -c Alice A,r1,w1,h1,new@example.com alice"])
        self.assertIn("old@example.com", shown)                            # says what it replaces
        self.assertFalse(f.exists())
        self.refused()                                                     # one use

    def test_not_from_a_script_and_the_code_stays(self):
        f = self.put()
        r = self.run_tool("--code", self.CODE)
        self.assertEqual((r.returncode, self.calls()), (1, []))
        self.assertTrue(f.exists())

    def test_no_address_by_itself_and_no_odd_arguments(self):
        self.put()
        for args in ((), ("me@example.com",), ("--email", "me@example.com"), ("--code",), ("--code", self.CODE, "bob"),
                     ("--code", self.CODE.upper()), ("--code", self.CODE + "0"), ("--code", "../" + self.CODE[:9]),
                     ("--clear", "bob")):
            rc, shown = self.at_terminal("y", *args)
            self.assertEqual((rc, self.calls()), (1, []), (args, shown))

    def test_only_a_real_callers(self):
        del self.env["SUDO_USER"]
        r = self.run_tool("--clear")
        self.assertEqual((r.returncode, self.calls()), (1, []))
        self.env["SUDO_USER"] = ""
        r = self.run_tool("--clear")
        self.assertEqual((r.returncode, self.calls()), (1, []))
        self.env["T_ID"] = "1001"                                          # not root: through sudo, by its fixed path
        self.run_tool("--clear")
        self.assertEqual(self.calls(), ["sudo /usr/local/bin/aiza-set-email --clear"])

    def test_a_code_that_is_not_good(self):
        self.refused()                                                     # none
        self.put(exp=-1)
        self.refused()
        self.put()
        self.refused("ba9876543210")
        self.env["T_GW"] = str(os.getuid() + 1)                            # a file the gateway did not write
        self.refused()

    def test_a_code_file_that_is_a_link(self):
        f = self.put()
        real = self.top / "elsewhere"
        f.rename(real)
        f.symlink_to(real)
        self.refused()
        f.unlink()
        os.link(real, f)
        self.refused()

    def test_an_address_that_is_not_one(self):
        for bad in ("a@example.com:0:0", "a@example.com,x", "a@example.com\nroot", "a b@example.com", "a@example", "$(id)@example.com", ""):
            self.put(bad)
            self.refused()

    def test_an_address_of_another_account(self):
        self.put("BOB@example.com")
        self.assertIn("already registered", self.refused())

    def test_anything_but_yes_is_no(self):
        for answer in ("", "n", "はい", "yy"):
            self.put()
            self.refused(answer=answer)


class ProxyHandlerTest(Tool):
    tool = "aiza-proxy-handler"
    moved = (("/run/aiza-backend/", "@/run/"), ("/var/lib/aiza/", "@/var/"), ("/usr/bin/socat", "socat"))
    stubs = {"systemctl": LOG, "socat": LOG, "sleep": "exit 0\n"}

    def handle(self, name):
        """Run with a connection made to <name>.sock as its fd 3, as systemd does."""
        path = str(self.top / f"{name}.sock")
        srv, cli = socket.socket(socket.AF_UNIX), socket.socket(socket.AF_UNIX)
        try:
            srv.bind(path)
            srv.listen(1)
            cli.connect(path)
            srv.settimeout(5)
            conn, _ = srv.accept()
            with conn:
                return subprocess.run(["/bin/bash", "-c", f'exec 3<&{conn.fileno()}; exec /bin/bash "$0"', str(self.copy)],
                                      env=self.env, pass_fds=(conn.fileno(),), stdin=subprocess.DEVNULL,
                                      capture_output=True, text=True, timeout=30)
        finally:
            srv.close()
            cli.close()

    def test_the_ports_own_user(self):
        r = self.handle("21002")
        self.assertEqual(r.returncode, 0, r.stderr)
        got = self.calls()
        self.assertEqual(got[0], "systemctl start aiza-backend@bob.service")
        self.assertEqual(got[-1], "socat FD:3 UNIX-CONNECT:@/run/bob-backend.sock")
        self.assertEqual([p.name for p in (self.top / "var" / "last-used").iterdir()], ["bob"])

    def test_root_a_system_account_no_one_or_no_port(self):
        for name in ("20000", "20999", "21050", "0", "x"):                 # uid 0, 999, none there, below, not a number
            r = self.handle(name)
            self.assertNotEqual(r.returncode, 0, name)
            if name != "x":
                self.assertEqual(r.returncode, 2, name)                    # 1 is success to the unit
            self.assertEqual(self.calls(), [], name)
            self.assertFalse((self.top / "var").exists(), name)


del Tool    # the fixture: nothing of its own to run

if __name__ == "__main__":
    unittest.main()
