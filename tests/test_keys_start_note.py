"""A start on a Windows machine that did not come up leaves which part did not work in the owner's own record
(the deployment notes, 2026-12-25), from what this host knows alone: nothing more is asked of the machine, what is
sent to it is the same, and nothing of the password or of the answers' text is kept. The machine is faked.

    python3 -m unittest tests.test_keys_start_note -v
"""
import json
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from test_shared_search import B

PW = "s3cret-pw-77"
KEYS = {"ts", "machine", "try", "secs", "stage"}


class NoteTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        self.answers, self.sent, self.log, self.desk = [], [], [], False

        def run(argv, timeout, **kw):       # only ssh's own process is faked: _ssh_invoke turns its failures into results
            self.sent.append((argv, kw.get("input")))
            a = self.answers.pop(0)
            if isinstance(a, Exception):
                raise a
            return subprocess.CompletedProcess(argv, *a)
        self.patch(KEYS_START_LOG=self.d / "keys-start.jsonl", _ssh_host=lambda m: m, _ssh_subprocess_run=run,
                   _ssh_argv=lambda m, cmd, t, **k: ["ssh", m, cmd], _ssh_count=lambda m: None, log=self.log.append,
                   SSH_MACHINES={"pc": {"bash": "/c/Git/bin/bash.exe", "tmux": "/usr/bin/tmux", "tmux_socket": "s"}},
                   keyshare_desktop=lambda m: self.desk, keys_tmux_socket=lambda m: "s", keys_port=lambda: 4455,
                   _keys_forward=lambda m: None, _ssh_reachable_probe=lambda m: True)
        for p in (mock.patch.dict(B._keys_forwards, {"pc": mock.Mock(poll=lambda: None)}, clear=True),
                  mock.patch.object(B.time, "sleep", lambda s: None)):
            p.start()
            self.addCleanup(p.stop)

    def patch(self, **kw):
        p = mock.patch.multiple(B, **kw)
        p.start()
        self.addCleanup(p.stop)

    def rows(self):
        return [json.loads(x) for x in B.KEYS_START_LOG.read_text().splitlines()]

    def test_the_stage_of_each_try_and_the_one_that_came_up(self):
        for self.desk in (False, True):
            B.KEYS_START_LOG.unlink(missing_ok=True)
            self.answers = [(0, "rc=41\r\n", ""), (0, "rc=1\r\n", ""), (255, "", "ssh: connect to host"),
                            subprocess.TimeoutExpired("ssh", 15), (0, "rc=0\r\n", "")]
            B._keys_start_until("pc", PW, time.time() + 40)
            rows = self.rows()
            self.assertEqual([(r["try"], r["stage"]) for r in rows],
                             [(1, "share"), (2, "server"), (3, "no_answer"), (4, "no_answer"), (5, "up")])
            self.assertTrue(all(set(r) == KEYS and r["machine"] == "pc" for r in rows))
            self.assertEqual(stat.S_IMODE(B.KEYS_START_LOG.stat().st_mode), 0o600)

    def test_the_forward_when_its_ssh_is_not_running(self):
        for p in (None, mock.Mock(poll=lambda: 255)):
            B._keys_forwards.clear()
            if p:
                B._keys_forwards["pc"] = p
            B._keys_start_note("pc", 1, time.time(), "share")
        self.assertEqual([r["stage"] for r in self.rows()], ["forward", "forward"])

    def test_a_start_that_works_at_once_leaves_nothing(self):
        self.answers = [(0, "rc=0", "")]
        B._keys_start_until("pc", PW, time.time() + 40)
        self.assertFalse(B.KEYS_START_LOG.exists())

    def test_nothing_of_the_password_or_the_text(self):
        for a in ((0, f"rc=41 {PW}", f"near {PW}"), (0, f"broken {PW}", f"C:\\Users\\x {PW}"), (1, "", PW)):
            self.answers = [a]
            with self.assertRaises(RuntimeError):
                B._keys_start_until("pc", PW, time.time())
        text = B.KEYS_START_LOG.read_text()
        for word in (PW, "near", "Users", "broken"):
            self.assertNotIn(word, text)
        self.assertTrue(all(set(r) == KEYS for r in self.rows()))

    def test_the_machine_is_sent_the_same_with_and_without_the_record(self):
        for self.desk in (False, True):
            got = []
            for note in (B._keys_start_note, lambda *a: None):
                self.sent.clear()
                self.answers = [(0, "rc=41", ""), subprocess.TimeoutExpired("ssh", 15), (0, "rc=0", "")]
                with mock.patch.object(B, "_keys_start_note", note):
                    B._keys_start_until("pc", PW, time.time() + 40)
                got.append(list(self.sent))
            self.assertEqual(got[0], got[1])
            self.assertEqual(len(got[0]), 3)
            script = B.KEYS_DESK_SSH_PS1 if self.desk else B.KEYS_LAUNCH_PS1
            self.assertTrue(all(sent.endswith("\n" + script) for _, sent in got[0]))
            self.assertNotIn("keys-start", script)

    def test_a_machine_that_does_not_answer_is_said_so(self):
        for answer in ((255, "", "ssh: connect to host"), subprocess.TimeoutExpired("ssh", 15), OSError("no ssh")):
            self.answers = [answer]
            with mock.patch.object(B, "_ssh_reachable_probe", lambda m: False), self.assertRaises(B.SshUnreachable) as c:
                B._keys_start_until("pc", PW, time.time())
            self.assertIn("pc が返事をしません", str(c.exception))
            self.answers = [answer]     # it answers now: the start's own reason
            with self.assertRaises(RuntimeError):
                B._keys_start_until("pc", PW, time.time())
        self.answers = [(0, "rc=41", "")]    # it did answer: not asked again
        with mock.patch.object(B, "_ssh_reachable_probe", side_effect=AssertionError), self.assertRaises(RuntimeError):
            B._keys_start_until("pc", PW, time.time())

    def test_why_there_was_no_answer_is_a_fixed_word_in_the_log(self):
        near = f"C:\\Users\\x /home/x/.ssh/id_x {PW} "
        for answer, word in (
                ((255, "", near + "u@h: Permission denied (publickey,password)."), "key refused (exit 255)"),
                ((255, "", near + "Received disconnect: Too many authentication failures"), "key refused (exit 255)"),
                ((255, "", near + "REMOTE HOST IDENTIFICATION HAS CHANGED! x\nu@h: Permission denied (publickey)."),
                 "host key differs (exit 255)"),
                ((255, "", near + "Host key verification failed."), "host key differs (exit 255)"),
                ((255, "", near + "ssh: connect to host h port 22: Connection timed out"), "not connected (exit 255)"),
                ((255, "", near + "ssh: connect to host h port 22: No route to host"), "not connected (exit 255)"),
                ((255, "", near + "something else"), "other (exit 255)"), ((255, "", ""), "other (exit 255)"),
                (subprocess.TimeoutExpired("ssh", 15), "timed out"), (OSError(near), "ssh not run")):
            self.answers = [answer]
            self.log.clear()
            with mock.patch.object(B, "_ssh_reachable_probe", lambda m: False), self.assertRaises(B.SshUnreachable):
                B._keys_start_until("pc", PW, time.time())
            self.assertEqual(self.log, [f"keys: pc: no answer: {word}"])

    def test_a_record_with_a_broken_letter_goes_on(self):
        B.KEYS_START_LOG.write_bytes(b"\xff\n")
        B._keys_start_note("pc", 1, time.time(), "server")
        self.assertEqual(json.loads(B.KEYS_START_LOG.read_text().splitlines()[-1])["stage"], "server")

    def test_only_the_last_lines_and_a_record_that_fails_stops_nothing(self):
        self.patch(KEYS_START_LOG_MAX=3)
        for i in range(5):
            B._keys_start_note("pc", i, time.time(), "no_answer")
        self.assertEqual([r["try"] for r in self.rows()], [2, 3, 4])
        self.patch(KEYS_START_LOG=self.d / "none" / "x.jsonl")
        self.answers = [(0, "rc=41", ""), (0, "rc=0", "")]
        B._keys_start_until("pc", PW, time.time() + 40)


if __name__ == "__main__":
    unittest.main()
