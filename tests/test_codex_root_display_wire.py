"""Nonroot synthetic TTY-pane to Unix report-wire arrival; no host services."""
import importlib.util
from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import pwd
import shlex
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
from codex_root_display import observe_process_rollout

_spec = importlib.util.spec_from_loader(
    "codex_root_observer_fixture",
    SourceFileLoader("codex_root_observer_fixture", str(ROOT / "bin/aiza-codex-root-observe")))
OBSERVER = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(OBSERVER)


@unittest.skipIf(os.geteuid() == 0, "test must run with ordinary uid")
@unittest.skipUnless(subprocess.run(["sh", "-c", "command -v tmux >/dev/null"], check=False).returncode == 0,
                     "tmux required for isolated pane fixture")
class CodexRootDisplayWireTest(unittest.TestCase):
    def test_real_temporary_pane_process_reaches_synthetic_unix_peer(self):
        with tempfile.TemporaryDirectory(prefix="codex-display-wire-") as tmp:
            root = Path(tmp)
            sock_path = str(root / "unlockd.sock")
            tmux_sock = str(root / "tmux.sock")
            codex_home = root / "codex-home"
            sessions = codex_home / "sessions" / "2026" / "12" / "13"
            sessions.mkdir(parents=True)
            thread_id = "019a0000-0000-7000-8000-000000000001"
            rollout = sessions / f"rollout-{thread_id}.jsonl"
            rollout.write_text("\n".join((
                json.dumps({"type": "session_meta", "payload": {"id": thread_id, "source": "cli"}}),
                json.dumps({"type": "turn_context", "payload": {"model": "gpt-6-luna"}}),
                "",
            )))
            pidfile = root / "codex.pid"
            child_code = ("import os,sys,time; f=open(sys.argv[1],'rb'); "
                          "open(sys.argv[2],'w').write(str(os.getpid())); time.sleep(60)")
            listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            listener.bind(sock_path)
            listener.listen(1)
            listener.settimeout(5)
            received = {}
            peer_uid = {}

            def serve():
                conn, _ = listener.accept()
                with conn:
                    raw_cred = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
                    peer_uid["uid"] = int.from_bytes(raw_cred[4:8], byteorder=sys.byteorder)
                    wire = conn.makefile("rb").readline(4097)
                    received.update(json.loads(wire))
                    conn.sendall(b'{"ok":true}\n')

            server = threading.Thread(target=serve, daemon=True)
            server.start()
            env = dict(os.environ, CODEX_HOME=str(codex_home))
            session = "fixture"
            subprocess.run(["tmux", "-S", tmux_sock, "new-session", "-d", "-s", session],
                           check=True, env=env, capture_output=True)
            try:
                command = "python3 -c " + shlex.quote(child_code) + " " + shlex.quote(str(rollout)) + " " + shlex.quote(str(pidfile))
                subprocess.run(["tmux", "-S", tmux_sock, "send-keys", "-t", session, command, "Enter"],
                               check=True, env=env, capture_output=True)
                deadline = time.monotonic() + 4
                while not pidfile.exists() and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(pidfile.exists(), "fixture process did not start in pane")
                pid = int(pidfile.read_text())
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    try:
                        pane, tty, pane_pid = subprocess.check_output(
                            ["tmux", "-S", tmux_sock, "display-message", "-p", "-t", session,
                             "#{pane_id}|#{pane_tty}|#{pane_pid}"], env=env, text=True).strip().split("|")
                        break
                    except (subprocess.CalledProcessError, ValueError):
                        time.sleep(0.02)
                stat_fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
                starttime = int(stat_fields[19])
                with patch_env("CODEX_HOME", str(codex_home)):
                    observation = observe_process_rollout(pid, starttime, baseline={})
                self.assertEqual(observation[:3], (thread_id, "gpt-6-luna", None))
                OBSERVER.UNLOCKD_SOCK = sock_path
                self.assertTrue(OBSERVER.report(pwd.getpwuid(os.geteuid()).pw_name, "aabb00112233",
                                                pane, pid, starttime, observation))
                server.join(3)
                self.assertFalse(server.is_alive())
                self.assertEqual(peer_uid["uid"], os.geteuid())
                self.assertEqual(received, {
                    "verb": "codex-display-report", "user": pwd.getpwuid(os.geteuid()).pw_name,
                    "session": "aabb00112233", "pane": pane, "pid": pid, "starttime": starttime,
                    "thread": thread_id, "model": "gpt-6-luna", "mode": None,
                })
            finally:
                subprocess.run(["tmux", "-S", tmux_sock, "kill-server"], check=False,
                               capture_output=True, env=env)
                listener.close()


class patch_env:
    def __init__(self, key, value):
        self.key, self.value, self.previous = key, value, os.environ.get(key)

    def __enter__(self):
        os.environ[self.key] = self.value

    def __exit__(self, *_):
        if self.previous is None:
            os.environ.pop(self.key, None)
        else:
            os.environ[self.key] = self.previous
