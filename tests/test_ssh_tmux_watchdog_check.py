"""Timeout handling with simulated SSH only. No remote processes or pushes."""
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from test_ssh_tmux_watchdog_push import load

W = load()
OK = SimpleNamespace(returncode=0, stdout="")


def process(pid, kind, interactive=False, socket="default"):
    return dict(pid=str(pid), winpid="", kind=kind, interactive=interactive,
                cmd=f"tmux: {kind} (/tmp/tmux-1000/{socket})")


class WatchdogCheckTest(unittest.TestCase):
    def setUp(self):
        for name in ("notify", "kill_procs", "log"):
            mock = patch.object(W, name)
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)

    def check(self, procs, state=None, hung=True):
        with patch.object(W, "ssh", side_effect=[OK, None if hung else OK]), \
                patch.object(W, "list_tmux_procs", return_value=procs):
            return W.check("winbox", {"tmux": "tmux"}, state or {}, ["aigw-desktop"])

    def test_only_time_between_remote_markers_counts(self):
        user = SimpleNamespace(pw_uid=1000, pw_gid=1000, pw_dir="/home/test")
        begin = W.LIST_BEGIN.encode() + b"\r\n"
        end = W.LIST_END.encode() + b"\n"
        for partial, expected in ((None, {}), (b"banner\n", {}), (begin + end, {}),
                                  (begin, {"wedge": 1, "seen": {}})):
            with self.subTest(partial=partial), patch.object(W.pwd, "getpwnam", return_value=user), \
                    patch.object(W.subprocess, "run", side_effect=[
                        OK, subprocess.TimeoutExpired("ssh", 20, output=partial)]) as run, \
                    patch.object(W, "list_tmux_procs", return_value=[process(1, "server")]) as listing:
                state = W.check("winbox", {"tmux": "/c/msys64/usr/bin/tmux.exe"}, {})
                self.assertEqual(state, expected or {"skipped": 1})
                self.assertEqual(listing.called, bool(expected))
                cmd = run.call_args.args[0][-1]
                self.assertLess(cmd.index(W.LIST_BEGIN), cmd.index("list-sessions"))
                self.assertLess(cmd.index("list-sessions"), cmd.index(W.LIST_END))
        self.kill_procs.assert_not_called()
        self.notify.assert_not_called()

    def test_hung_ssh_delay_hung_still_recovers(self):
        targets = [process(1, "server")]
        state = self.check(targets)
        with patch.object(W, "ssh", side_effect=[OK, SimpleNamespace(returncode=255)]), \
                patch.object(W, "list_tmux_procs") as listing:
            state = W.check("winbox", {"tmux": "tmux"}, state)
            listing.assert_not_called()
        self.assertEqual(state, {"wedge": 1, "seen": {}, "skipped": 1})
        self.notify.assert_not_called()
        self.assertEqual(self.check(targets, state), {})
        self.kill_procs.assert_called_once_with("winbox", targets)
        self.notify.assert_called_once()

    def test_unreachable_forgets_strikes_before_reconnect(self):
        targets = [process(1, "server"), process(42, "client")]
        for failure in (None, SimpleNamespace(returncode=255)):
            state = {"wedge": 1, "seen": {"42": 2}, "skipped": 3}
            with self.subTest(failure=failure), patch.object(W, "ssh", return_value=failure):
                state = W.check("winbox", {"tmux": "tmux"}, state)
                self.assertEqual(state, {"skipped": 4})
            self.assertEqual(self.check(targets, state), {"wedge": 1, "seen": {"42": 1}})
        self.kill_procs.assert_not_called()
        self.notify.assert_not_called()

    def test_consecutive_skips_log_only_and_reset_on_success(self):
        state = {"wedge": 1, "seen": {"42": 1}}
        for count in range(1, 14):
            with patch.object(W, "ssh", side_effect=[OK, SimpleNamespace(returncode=255)]):
                state = W.check("winbox", {"tmux": "tmux"}, state)
            self.assertEqual(state["skipped"], count)
            message = self.log.call_args.args[0]
            self.assertIn(f"連続{count}回", message)
            self.assertEqual("確かめられない" in message, count >= 12)
        state = self.check(None, state)
        self.assertEqual(state, {"wedge": 1, "seen": {"42": 1}, "skipped": 14})
        state = self.check([], state, hung=False)
        self.assertEqual(state, {"wedge": 0, "seen": {}})
        self.kill_procs.assert_not_called()
        self.notify.assert_not_called()

    def test_no_target_never_announces_a_restart_or_carries_strikes(self):
        for procs in ([], [process(1, "server", socket="aigw-desktop")],
                      [process(2, "client", interactive=True)]):
            with self.subTest(procs=procs):
                state = self.check(procs, {"wedge": 1, "seen": {"42": 2}})
                self.kill_procs.assert_not_called()
                self.notify.assert_not_called()
                self.assertEqual(state, {})
                self.assertIn("HUNG", self.log.call_args.args[0])
                self.assertNotIn("killing", self.log.call_args.args[0])
                self.assertEqual(self.check([process(3, "server")], state)["wedge"], 1)

    def test_hung_server_still_notifies_once_and_excludes_desktop_and_tty(self):
        targets = [process(1, "server"), process(2, "client"), process(3, "new-session")]
        procs = targets + [process(4, "client", True), process(5, "server", socket="aigw-desktop")]
        state = self.check(procs)
        self.notify.assert_not_called()
        self.assertEqual(self.check(procs, state), {})
        self.kill_procs.assert_called_once_with("winbox", targets)
        self.notify.assert_called_once()
        self.assertIn("再起動", self.notify.call_args.args[0])

    def test_only_clients_does_not_claim_a_server_restart(self):
        clients = [process(5, "client")]
        self.check(clients, self.check(clients))
        self.kill_procs.assert_called_once_with("winbox", clients)
        self.notify.assert_called_once()
        self.assertNotIn("再起動", self.notify.call_args.args[0])

    def test_answering_server_keeps_stuck_client_cleanup(self):
        client = process(7, "client")
        state = {}
        for _ in range(W.STUCK_STRIKES):
            state = self.check([process(1, "server"), client], state, hung=False)
        self.kill_procs.assert_called_once_with("winbox", [client])
        self.notify.assert_called_once()
        self.assertNotIn("再起動", self.notify.call_args.args[0])
