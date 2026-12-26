"""The warm ssh connection of the short commands is replaced now and then (a Windows machine's sshd keeps a
handle for every command one connection ever ran, 2026-12-25), and the every-10-seconds "is it there" asks a
running agent, which starts nothing on the machine.

The last test runs a real sshd when AIZA_TEST_SSHD names an ssh config with a Host "t".

    python3 -m unittest tests.test_ssh_renew -v
"""
import contextlib
import json
import os
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from test_shared_search import B

MACHINES = {"pc": {"tmux": "/usr/bin/tmux", "agent_python": "/c/py"},
            "pc-desktop": {"tmux": "/usr/bin/tmux", "ssh_host": "pc", "tmux_socket": "aiza-desktop", "agent_python": "/c/py"},
            "other": {"tmux": "/usr/bin/tmux"}}


class Base(unittest.TestCase):
    def setUp(self):
        for d in (B._ssh_used, B._ssh_agents, B._ssh_reachable_cache, B._ssh_down):
            p = mock.patch.dict(d, clear=True)
            p.start()
            self.addCleanup(p.stop)
        state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.patch(SSH_MACHINES=MACHINES, SSH_STOPPED_PATH=Path(state.name) / "ssh-stopped.json")

    def patch(self, **kw):
        for k, v in kw.items():
            p = mock.patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)


class RenewTest(Base):
    def setUp(self):
        super().setUp()
        self.runs, self.now, self.up, self.noted, self.note_ok = [], 1000.0, True, [], True
        self.takes_new = True

        def run(argv, timeout, **kw):
            self.runs.append(argv)
            if "check" in argv:
                return subprocess.CompletedProcess(argv, 0 if self.up else 255, "", "Master running (pid=77)\r\n" if self.up else "no")
            if "ControlPath=none" in argv:
                return subprocess.CompletedProcess(argv, 0 if self.takes_new else 255, "", "")
            return subprocess.CompletedProcess(argv, 0, "", "")

        class Now:
            def __init__(self, target, args=(), daemon=None):
                self.start = lambda: target(*args)
        self.patch(_ssh_subprocess_run=run, ssh_control_path=lambda live=False: "/mux/live-x" if live else "/mux/x",
                   _ssh_stopped_note=lambda m, pid: self.noted.append(pid) or self.note_ok)
        for name, v in (("Thread", Now),):
            p = mock.patch.object(B.threading, name, v)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(B.time, "monotonic", lambda: self.now)
        p.start()
        self.addCleanup(p.stop)

    def stops(self):
        return [a for a in self.runs if "stop" in a]

    def call(self, n=1, machine="pc"):
        for _ in range(n):
            B._ssh_invoke(machine, "true")

    def test_after_the_first_then_by_count_or_by_time(self):
        self.call()
        self.assertEqual(len(self.stops()), 1)              # how old the one found is, is not known
        self.call(B.SSH_RENEW_COMMANDS - 1)
        self.assertEqual(len(self.stops()), 1)
        self.call(machine="pc-desktop")                     # the same machine's connection
        self.assertEqual(len(self.stops()), 2)
        self.now += B.SSH_RENEW_AFTER
        self.call()
        self.assertEqual(len(self.stops()), 3)
        self.assertFalse([a for a in self.runs if "exit" in a or "ControlPath=/mux/live-x" in a])

    def test_nothing_to_replace(self):
        self.up = False
        self.call()
        self.assertEqual(self.stops(), [])
        self.assertFalse(B._ssh_used[B._ssh_mux_key("pc")]["busy"])

    def test_kept_while_no_new_connection_can_be_made(self):
        self.takes_new = False
        self.call(3)
        self.assertEqual((self.noted, self.stops()), ([], []))
        self.assertEqual(sum("ControlPath=none" in a for a in self.runs), 1)    # not at every command
        self.takes_new = True
        self.now += B.SSH_RENEW_AFTER
        self.call()
        self.assertEqual(len(self.stops()), 1)

    def test_a_home_pc_is_left_to_its_gate(self):
        self.patch(home_machine=lambda m: True, _home_gate=lambda *a: None, _ssh_config=lambda m: "/c",
                   HOME_MAX_BYTES=None)
        self.call()
        self.assertEqual((B._ssh_used, self.stops()), ({}, []))

    def test_one_that_cannot_be_noted_is_not_stopped(self):
        self.note_ok = False
        self.call()
        self.assertEqual((self.noted, self.stops()), ([77], []))

    def test_closing_asks_both_and_says_whether_all_ended(self):
        for ended in (True, False):
            self.runs.clear()
            self.patch(_ssh_end_masters=lambda m: ended)
            self.assertIs(B._ssh_close_master("pc"), ended)
            self.assertEqual([[x for x in a if x.startswith("ControlPath")] for a in self.runs if "exit" in a],
                             [["ControlPath=/mux/x"], ["ControlPath=/mux/live-x"]])

    def test_what_stays_open_is_not_on_it(self):
        self.assertIn("ControlPath=/mux/x", B._ssh_argv("pc", "true"))
        self.assertIn("ControlPath=/mux/live-x", B._ssh_argv("pc", "tail", live=True))
        with mock.patch.object(B.subprocess, "Popen") as popen:
            B.SshAgent("pc")._start()
        self.assertIn("ControlPath=/mux/live-x", popen.call_args.args[0])


class EndTest(Base):
    """The masters are found by their title and seen to be gone (real processes, a title of their own)."""

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d, self.rc = self.tmp.name, 0
        self.patch(ssh_control_path=lambda live=False: f"{self.d}/{'live-' if live else ''}%r@%h:%p", SSH_MUX_END_WAIT=0.5,
                   _ssh_subprocess_run=lambda argv, t, **kw: subprocess.CompletedProcess(
                       argv, self.rc, "host pc\nuser me\nhostname 10.0.0.1\nport 22\n", ""))

    def master(self, name, stubborn=False, title=None):
        code = ("import signal,sys,time\n" + ("signal.signal(15, signal.SIG_IGN)\n" if stubborn else "")
                + "print(1, flush=True); time.sleep(60)")
        # bash's exec -a: argv[0] is the title; the rest must be empty, so the code comes on stdin's fd
        p = subprocess.Popen(["bash", "-c", 'exec -a "$0" python3', title or f"ssh: {self.d}/{name} [mux]"],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        p.stdin.write(code.encode())
        p.stdin.close()
        p.stdout.readline()
        threading.Thread(target=p.wait, daemon=True).start()        # reaped, as an orphan is
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.kill)
        return p

    def test_all_of_this_machine_and_only_those(self):
        mine = [self.master("me@10.0.0.1:22"), self.master("me@10.0.0.1:22"), self.master("live-me@10.0.0.1:22", True)]
        other = self.master("me@10.0.0.2:22")
        self.assertEqual(sorted(B._ssh_mux_pids("pc")[0]), sorted(p.pid for p in mine))
        self.assertTrue(B._ssh_end_masters("pc"))           # the one that ignores TERM too
        self.assertEqual(B._ssh_mux_pids("pc"), ([], True))
        self.assertIsNone(other.poll())

    def test_a_stopped_one_is_known_by_the_note(self):
        a, b = self.master("me@10.0.0.1:22", title="ssh: [stopped mux]"), self.master("x", title="ssh: [stopped mux]")
        self.assertTrue(B._ssh_stopped_note("pc", a.pid))
        self.assertTrue(B._ssh_stopped_note("other", b.pid))
        self.assertEqual(B._ssh_mux_pids("pc"), ([a.pid], True))
        self.assertTrue(B._ssh_end_masters("pc"))
        self.assertIsNone(b.poll())
        rows = json.loads(B.SSH_STOPPED_PATH.read_text())
        B.SSH_STOPPED_PATH.write_text(json.dumps([[*x[:3], x[3] + 1] for x in rows]))      # the pid is another's by now
        self.assertEqual(B._ssh_mux_pids("other"), ([], False))     # b is then nobody's: not said to be all
        self.assertEqual(B.SSH_STOPPED_PATH.stat().st_mode & 0o777, 0o600)

    def test_a_broken_note_is_begun_anew(self):
        a, b = (self.master("x", title="ssh: [stopped mux]") for _ in range(2))
        B.SSH_STOPPED_PATH.write_text("{")
        self.assertFalse(B._ssh_end_masters("pc"))
        self.assertTrue(B._ssh_stopped_note("pc", a.pid))           # replacing goes on
        self.assertEqual(B._ssh_mux_pids("pc"), ([a.pid], False))
        b.kill()
        b.wait()
        self.assertTrue(B._ssh_end_masters("pc"))

    def test_a_note_naming_another_process_ends_nothing(self):
        p = self.master("x", title="something else")
        self.assertTrue(B._ssh_stopped_note("pc", p.pid))
        self.assertTrue(B._ssh_end_masters("pc"))
        self.assertIsNone(p.poll())

    def test_one_left_or_not_told_is_not_ended(self):
        p = self.master("me@10.0.0.1:22")
        with mock.patch.object(B.os, "kill", lambda *a: None):
            self.assertFalse(B._ssh_end_masters("pc"))
        self.assertIsNone(p.poll())
        self.rc = 255
        self.assertFalse(B._ssh_end_masters("pc"))

    def test_a_home_pc_is_cut_only_when_they_ended(self):
        no = subprocess.CompletedProcess([], 255, "", "")
        self.patch(_ssh_subprocess_run=lambda *a, **k: no, _home_ssh_plain=lambda n, *a: ["ssh", *a])
        for ended in (True, False):
            self.patch(_ssh_close_master=lambda m: ended)
            self.assertIs(B._home_cut("1"), ended)


class LoginPtyTest(Base):
    def test_a_login_goes_over_this_users_own_folder(self):
        self.patch(ssh_control_path=lambda live=False: f"/mux/me/{'live-' if live else ''}x")
        argv, _, _ = B.login_pty_argv({"location": "ssh:pc", "command": ["claude", "auth", "login"]})
        self.assertEqual([a for a in argv if a.startswith("ControlPath=")], ["ControlPath=/mux/me/live-x"])


class FakeAgentProc:
    def __init__(self, agent, silent=False):
        self.agent, self.silent, self.stdin, self.sent = agent, silent, self, []

    def poll(self):
        return None

    def write(self, data):
        req = json.loads(data)
        self.sent.append(req["op"])
        if not self.silent:
            slot = self.agent.pending[req["id"]]
            slot[1] = {"id": req["id"], "rc": 0}
            slot[0].set()

    def flush(self):
        pass


class ReachableTest(Base):
    def setUp(self):
        super().setUp()
        self.ssh = []
        self.patch(SSH_AGENT_ANSWER_WAIT=0.05,
                   _ssh_run=lambda m, argv, **kw: self.ssh.append(m) or subprocess.CompletedProcess(argv, 0, "", ""))

    def agent(self, machine, **kw):
        a = B._ssh_agents[machine] = B.SshAgent(machine)
        a.proc = FakeAgentProc(a, **kw)
        return a

    def test_a_running_agent_says_it_without_a_command(self):
        self.agent("pc")
        self.assertTrue(B.ssh_reachable("pc"))
        self.assertTrue(B.ssh_reachable("pc-desktop"))      # the same machine
        self.assertEqual(self.ssh, [])

    def test_else_ssh_decides_and_the_agent_is_left_running(self):
        a = self.agent("pc", silent=True)
        self.assertTrue(B.ssh_reachable("pc"))
        self.assertEqual(self.ssh, ["pc"])
        self.assertIsNotNone(a.proc)
        self.assertEqual(a.pending, {})
        self.assertTrue(B.ssh_reachable("other"))           # none runs: not started for it
        self.assertEqual((self.ssh, list(B._ssh_agents)), (["pc", "other"], ["pc"]))

    def test_a_home_pc_is_asked_by_ssh(self):
        self.agent("pc")
        self.patch(home_machine=lambda m: True)
        self.assertFalse(B._ssh_agent_answers("pc"))


@unittest.skipUnless(os.environ.get("AIZA_TEST_SSHD"), "no test sshd")
class RealTest(Base):
    def test_commands_go_on_over_many_replacements(self):
        with tempfile.TemporaryDirectory() as d:
            self.patch(SSH_MACHINES={"t": {"tmux": "tmux"}}, SSH_CONFIG_PATH=os.environ["AIZA_TEST_SSHD"],
                       ssh_control_path=lambda live=False: f"{d}/{'live-' if live else ''}%r@%h:%p", SSH_RENEW_COMMANDS=5)
            masters, renew = set(), B._ssh_renew
            self.patch(_ssh_renew=lambda m: (masters.update(B._ssh_mux_pids("t")[0]), renew(m)))
            live = subprocess.Popen(B._ssh_argv("t", "while read x; do echo got-$x; done", live=True),
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
            slow, bad = [], []
            first = threading.Thread(target=lambda: slow.append(B._ssh_invoke("t", "sleep 4; echo slow", timeout=20)))
            first.start()

            def many(k):
                for i in range(60):
                    r = B._ssh_invoke("t", f"echo {k}-{i}")
                    if r.stdout != f"{k}-{i}\n":
                        bad.append(r)
            jobs = [threading.Thread(target=many, args=(k,)) for k in range(6)]
            for t in jobs:
                t.start()
            for t in [*jobs, first]:
                t.join()
            self.assertEqual(bad, [])
            self.assertEqual(slow[0].stdout, "slow\n")
            live.stdin.write("1\n")
            self.assertEqual(live.stdout.readline(), "got-1\n")
            live.stdin.close()
            live.wait(10)
            live.stdout.close()
            time.sleep(1)
            self.assertGreater(len(masters), 2)
            self.assertLessEqual(len(B._ssh_mux_pids("t")[0]), 2)      # the replaced ones ended by themselves
            # closed for good: also one replaced while something still ran on it
            last = threading.Thread(target=lambda: slow.append(B._ssh_invoke("t", "sleep 30", timeout=40)))
            last.start()
            time.sleep(1)
            B._ssh_renew("t")
            self.assertIn("ssh: [stopped mux]", [B._ssh_title(p) for p in B._ssh_mux_pids("t")[0]])
            self.assertTrue(B._ssh_close_master("t"))
            self.assertEqual(B._ssh_mux_pids("t"), ([], True))
            last.join(10)
            self.assertFalse(last.is_alive())

    def test_a_machine_that_takes_no_new_connection_is_still_reached(self):
        """The audit's: its listener gone, the open connection alive."""
        with tempfile.TemporaryDirectory() as d:
            text = Path(os.environ["AIZA_TEST_SSHD"]).read_text()
            port = int(next(x.split()[1] for x in text.splitlines() if x.split()[:1] == ["Port"]))
            srv = socket.create_server(("127.0.0.1", 0))        # in front of the sshd: closed later
            conf = Path(d) / "conf"
            conf.write_text(text.replace(str(port), str(srv.getsockname()[1])))

            def carry(a, b):
                with contextlib.suppress(OSError):
                    while data := a.recv(65536):
                        b.sendall(data)
                    b.shutdown(socket.SHUT_WR)

            def serve():
                while True:
                    try:
                        a = srv.accept()[0]
                    except OSError:
                        return
                    b = socket.create_connection(("127.0.0.1", port))
                    for x, y in ((a, b), (b, a)):
                        threading.Thread(target=carry, args=(x, y), daemon=True).start()
            threading.Thread(target=serve, daemon=True).start()
            self.patch(SSH_MACHINES={"t": {"tmux": "tmux"}}, SSH_CONFIG_PATH=str(conf), _ssh_count=lambda m: None,
                       ssh_control_path=lambda live=False: f"{d}/{'live-' if live else ''}%r@%h:%p")
            self.assertEqual(B._ssh_invoke("t", "echo a").stdout, "a\n")
            pids = B._ssh_mux_pids("t")
            self.assertEqual(len(pids[0]), 1)
            srv.shutdown(socket.SHUT_RDWR)
            srv.close()
            self.assertFalse(B._ssh_can_connect("t"))
            B._ssh_renew("t")
            self.assertEqual(B._ssh_invoke("t", "echo b").stdout, "b\n")
            self.assertEqual(B._ssh_mux_pids("t"), pids)
            self.assertTrue(B._ssh_close_master("t"))


if __name__ == "__main__":
    unittest.main()
