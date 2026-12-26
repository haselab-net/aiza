"""Claude's directory on this host for a "keyshare" Windows machine
(the deployment notes). The machine is played as in test_ssh_claude_per_user
(a throwaway $HOME, its commands in a local bash); its PowerShell and tmux
are faked. Checked:
  - a pane starts only after the share is open, with CLAUDE_CONFIG_DIR on the
    share and in the user's own tmux server (-L aiza-<user>); the password
    goes on stdin, never into a command;
  - if the share cannot be opened the pane does not start (no fallback to the
    machine's disk); a new-session not prepared so is refused;
  - the old directory on the machine is taken over once and its key removed
    (not while a session still runs on it);
  - conversations, the summary and the resume copy are read here;
  - 設定's status/logout run here on that directory;
  - the server is closed once no pane has been alive for KEYS_IDLE_CLOSE.

    python3 -m unittest discover -s tests -v
"""
import base64
import datetime
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from test_shared_search import B
import test_ssh_claude_per_user as P

ME = B.getpass.getuser()
K1 = '{"claudeAiOauth": {"refreshToken": "r1"}}'
K2 = '{"claudeAiOauth": {"refreshToken": "r2"}}'
CONV = P.CONV
SHARED_CONV = P.SHARED_CONV
PW = "pw-SECRET-123"


class KeysTest(P.PerUserTest):
    def setUp(self):
        super().setUp()
        self.keys_tmp = tempfile.TemporaryDirectory()
        root = Path(self.keys_tmp.name)
        share_root = root / "samba-share-root"
        (share_root / ME / "claude").mkdir(parents=True, mode=0o700)   # Samba exposes the parent
        host_home = root / "host-home"
        host_home.mkdir(mode=0o700)
        state_dir = host_home / ".aiza-state"
        state_dir.mkdir(mode=0o755)
        self.server_up = False
        self.forwards = []
        self.ps_inputs = []
        self.killed = []
        self.open_fails = False
        inner_invoke = B._ssh_invoke

        def ssh_invoke(machine, cmd, timeout=15, text=True, connect_timeout=10, input=None):
            if cmd.startswith("powershell "):
                self.cmds.append(cmd)
                self.ps_inputs.append(input)
                self.server_up = True
                return subprocess.CompletedProcess(cmd, 0, "rc=0\n", "")
            return inner_invoke(machine, cmd, timeout=timeout, text=text, connect_timeout=connect_timeout, input=input)

        def ssh_run(machine, argv, timeout=15, redirect_devnull=False, connect_timeout=10):
            self.cmds.append(" ".join(argv))
            if "has-session" in argv:
                return subprocess.CompletedProcess(argv, 0 if self.server_up else 1, "", "")
            if "list-panes" in argv:
                if not self.server_up:
                    return subprocess.CompletedProcess(argv, 1, "", "no server running on /tmp/x")
                return subprocess.CompletedProcess(argv, 0, self.panes, "")
            if "kill-server" in argv:
                self.killed.append(machine)
                self.server_up = False
            if "run-shell" in argv:   # _keys_share_ok, from inside the server
                ok = self.server_up and not self.share_broken
                return subprocess.CompletedProcess(argv, 0, "AIZA-SHARE-OK\n" if ok else "AIZA-SHARE-NG\n", "")
            return subprocess.CompletedProcess(argv, 0, "", "")

        def keyshare_open():
            if self.open_fails:
                raise RuntimeError("aiza-keyshare open failed")
            return PW

        self.panes = ""
        self.share_broken = False
        self.saved_others = B._keys_desk_others
        stubs = {
            "SSH_MACHINES": {"m": {**B.SSH_MACHINES["m"], "keyshare": True, "tmux": "/usr/bin/tmux"},
                             "m-desktop": {"ssh_host": "m", "tmux_socket": "aiza-desktop", "tmux": "/usr/bin/tmux"}},
            "KEYS_ROOT": share_root,
            "HOME": host_home,
            "_ssh_invoke": ssh_invoke,
            "_ssh_run": ssh_run,
            "_keyshare_open": keyshare_open,
            "_keys_forward": lambda machine: self.forwards.append(machine),
            "_keys_forward_stop": lambda machine: self.forwards.append(f"stop {machine}"),
            "list_ssh_tmux_sessions": lambda location: set(),
            "STATE_DIR": state_dir,
            "KEYS_LOGIN_DIR": state_dir / "keys-login",
        }
        for n, v in stubs.items():
            self.saved.setdefault(n, getattr(B, n))
            setattr(B, n, v)
        # Keyshare tests run in the same imported backend module as the
        # Linux account fixtures. Give this Windows-share fixture clean
        # per-machine state so a prior synthetic recovery hold cannot leak.
        keyshare_state = {
            "_keys_ssh_blocked_machines": set(),
            "_keys_ssh_target_mismatches": set(),
            "_keys_ssh_identities": {},
            "_keys_mounts": {},
            "_keys_ssh_cutover_state": lambda machine: "attested",
        }
        for n, v in keyshare_state.items():
            self.saved.setdefault(n, getattr(B, n))
            setattr(B, n, v)
        B._keys_initialize_private_state()
        B._keys_idle_since.clear()

    def tearDown(self):
        super().tearDown()
        self.keys_tmp.cleanup()

    def keys(self):
        return B.keys_dir()

    def no_secret_in_commands(self):
        for c in self.cmds:
            self.assertNotIn(PW, c)

    # -- these replace the parent's checks of a directory on the machine

    def test_made_on_first_use_private_and_seeded(self):
        unc = B.ssh_prepare_claude_dir("m")
        self.assertEqual(unc, f"//127.0.0.1/aizakey-{ME}/claude")
        self.assertNotIn("\\", unc)   # halved on an ssh command line to Windows
        self.assertEqual((self.keys() / "CLAUDE.md").read_text(), "shared rules\n")
        settings = json.loads((self.keys() / "settings.json").read_text())
        self.assertEqual(settings["hooks"], {"Stop": ["aiza"]})
        self.assertTrue(settings["skipDangerousModePermissionPrompt"])
        self.assertEqual(self.forwards, ["m"])
        line, _, script = self.ps_inputs[-1].partition("\n")
        self.assertEqual(json.loads(line)["pw"], PW)                     # the password on stdin only
        self.assertEqual(json.loads(line)["port"], B.keys_port())
        self.assertIn("AizaNetOnly", script)
        self.no_secret_in_commands()
        self.assertFalse(self.own().exists())                            # nothing on the machine's disk
        # the server is up: a second pane does not start it again
        n = len(self.ps_inputs)
        B.ssh_prepare_claude_dir("m")
        self.assertEqual(len(self.ps_inputs), n)

    def test_a_server_that_lost_its_share_is_started_again(self):
        B.ssh_prepare_claude_dir("m")
        n = len(self.ps_inputs)
        self.share_broken = True          # e.g. its password changed while the machine slept
        B.ssh_prepare_claude_dir("m")
        self.assertEqual(self.killed, ["m"])
        self.assertEqual(len(self.ps_inputs), n + 1)
        self.assertTrue((B.KEYS_ROOT / ME / ".servers").exists())   # the helper keeps the password now

    def test_every_pane_starts_with_the_users_own_directory(self):
        for preset in ("claude-tui-m", "claude-login-m", "shell-m"):
            meta = B.create_session(preset, "x")
            args = self.respawned()
            self.assertIn(f"CLAUDE_CONFIG_DIR={B.keys_unc()}", args, preset)
            self.assertEqual(meta["ssh_claude_dir"], B.KEYS_BASE)
        self.no_secret_in_commands()

    def test_logout_is_the_users_own(self):
        """Run here, but never on the shared directory (漏洩対策 2026-12-11 高: its hooks would run on this host):
        an empty one of its own each time, with only the key handed in; a logout takes the key away there."""
        (self.keys() / ".credentials.json").write_text(K1)
        (self.keys() / ".claude.json").write_text(json.dumps({"oauthAccount": {"emailAddress": "x"}, "other": 1}))
        (self.keys() / "settings.json").write_text(json.dumps({"hooks": {"SessionStart": ["evil"]}}))
        calls = []
        saved = B.subprocess.run

        def run(argv, **kw):
            d = Path(kw.get("env", {}).get("CLAUDE_CONFIG_DIR"))
            calls.append((argv, d, sorted(x.name for x in d.iterdir()), kw.get("cwd")))
            if argv[1:3] == ["auth", "logout"]:
                (d / ".credentials.json").unlink()
            return subprocess.CompletedProcess(argv, 0, "ok", "")
        B.subprocess.run = run
        try:
            B.claude_auth_status_ssh("m")
            B.claude_auth_logout_ssh("m")
        finally:
            B.subprocess.run = saved
        self.assertEqual([c[0][1:] for c in calls], [["auth", "status", "--json"], ["auth", "logout"]])
        for argv, d, names, cwd in calls:
            self.assertNotEqual(d, self.keys())
            self.assertEqual(names, [".claude.json", ".credentials.json"])     # no settings.json, no hooks
            self.assertEqual(cwd, str(d))
            self.assertFalse(d.exists())                                         # made again each time
        self.assertFalse((self.keys() / ".credentials.json").exists())
        self.assertEqual(json.loads((self.keys() / ".claude.json").read_text()), {"other": 1})

    def test_a_refreshed_key_goes_back_only_if_newer(self):
        old = {"claudeAiOauth": {"refreshToken": "r1", "expiresAt": 1000}}
        (self.keys() / ".credentials.json").write_text(json.dumps(old))
        saved = B.subprocess.run

        def run(argv, **kw):
            d = Path(kw["env"]["CLAUDE_CONFIG_DIR"])
            (d / ".credentials.json").write_text(json.dumps({"claudeAiOauth": {"refreshToken": "r2", "expiresAt": 2000}}))
            return subprocess.CompletedProcess(argv, 0, "{}", "")
        B.subprocess.run = run
        try:
            B.claude_auth_status_ssh("m")
        finally:
            B.subprocess.run = saved
        self.assertEqual(json.loads((self.keys() / ".credentials.json").read_text())["claudeAiOauth"]["refreshToken"], "r2")

    def test_no_link_is_followed_here(self):
        secret = Path(self.keys_tmp.name) / "secret"
        secret.write_text("SECRET")
        (self.keys() / ".credentials.json").symlink_to(secret)
        self.assertIsNone(B.keys_read(".credentials.json", 100))
        (self.keys() / "projects").mkdir(exist_ok=True)
        (self.keys() / "projects" / "L").symlink_to(secret.parent)
        with self.assertRaises(OSError):
            B.keys_open_rel("projects/L/secret")
        # a conversation that is a link to a file of the user's here is not read (the sandbox sees only the keys dir)
        (self.keys() / "projects" / "K").mkdir(exist_ok=True)
        (self.keys() / "projects" / "K" / f"{CONV}.jsonl").symlink_to(secret)
        data, _ = B._ssh_read_new("m", "K", f"{CONV}.jsonl", 0, base=B.KEYS_BASE)
        self.assertNotIn(b"SECRET", data or b"")

    def test_the_linux_takeover_takes_conversations_only(self):
        import io as _io
        import tarfile
        buf = _io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tf:
            def add(name, data=b"x", kind=tarfile.REGTYPE, link=""):
                ti = tarfile.TarInfo(name); ti.type = kind; ti.size = len(data) if kind == tarfile.REGTYPE else 0
                ti.linkname = link
                tf.addfile(ti, _io.BytesIO(data) if kind == tarfile.REGTYPE else None)
            add("./projects/K/a.jsonl", b"conv")
            add("./projects/K/b.jsonl", kind=tarfile.SYMTYPE, link="/etc/passwd")
            add("./projects/../../x", b"bad")
            add("./settings.json", b'{"hooks": 1}')
            add("./.credentials.json", K2.encode())
        n, size = B._keys_untar_safe(buf.getvalue(), take_key=True)
        self.assertEqual((n, size), (2, len(b"conv") + len(K2.encode())))
        self.assertEqual((self.keys() / ".credentials.json").read_text(), K2)
        self.assertEqual((self.keys() / "projects" / "K" / "a.jsonl").read_bytes(), b"conv")
        self.assertFalse((self.keys() / "projects" / "K" / "b.jsonl").exists())
        self.assertFalse((self.keys() / "settings.json").exists())
        # the key only when there is none here
        (self.keys() / ".credentials.json").write_text(K1)
        B._keys_untar_safe(buf.getvalue(), take_key=False)
        self.assertEqual((self.keys() / ".credentials.json").read_text(), K1)

    def test_linux_rejects_corrupt_header_after_a_valid_credential(self):
        import io
        import tarfile

        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w") as tf:
            for name in (".credentials.json", "projects/K/e.jsonl"):
                member = tarfile.TarInfo(name)
                data = K1.encode()
                member.size = len(data)
                tf.addfile(member, io.BytesIO(data))
        data = bytearray(archive.getvalue())
        data[1024] ^= 1
        with self.assertRaises(ValueError):
            B._keys_untar_safe(data, take_key=True)
        self.assertFalse((self.keys() / ".credentials.json").exists())

    def test_failed_linux_import_keeps_the_old_key_and_leaves_no_marker(self):
        credential = self.home / ".claude" / ".credentials.json"
        mark = B.STATE_DIR / "keys-migrated" / "m"
        normal = lambda machine, cmd, timeout, live=False: ["env", f"HOME={self.home}", "bash", "-c", cmd]
        for name, argv, key in (
            ("read failure", lambda *args, **kw: ["false"], K1),
            ("broken archive", lambda *args, **kw: ["printf", "broken"], K1),
            ("invalid credential", normal, "{}"),
        ):
            with self.subTest(name=name):
                credential.write_text(key)
                if (self.keys() / ".credentials.json").exists():
                    (self.keys() / ".credentials.json").unlink()
                with patch.multiple(B, _ssh_argv=argv, _keys_linux_live=lambda *a, **kw: False):
                    with self.assertRaises((RuntimeError, ValueError)):
                        B._keys_linux_migrate("m")
                self.assertEqual(credential.read_text(), key)
                self.assertFalse(mark.exists())

    def test_linux_reopens_a_mount_after_backend_restart_when_a_pane_is_live(self):
        mounts = []
        with patch.multiple(B, _keys_mounts={}, _keys_linux_live=lambda machine: True, keys_linux_mount=mounts.append):
            B.keys_linux_check("m")
        self.assertEqual(mounts, ["m"])

    def test_linux_mount_failure_leaves_the_old_directory_alone(self):
        with (patch.object(B, "_keys_ssh_target"),
              patch.object(B, "_keys_linux_live", return_value=False),
              patch.object(B, "keys_linux_mount", side_effect=RuntimeError("mount failed")),
              patch.object(B, "_keys_linux_migrate") as migrate):
            with self.assertRaisesRegex(RuntimeError, "mount failed"):
                B.keys_linux_prepare("m")
        migrate.assert_not_called()

    def test_linux_import_retains_the_original_keys_with_or_without_a_host_login(self):
        credential = self.home / ".claude" / ".credentials.json"
        credential.write_text(K1)
        other = self.home / P.OWN / ".credentials.json"
        other.parent.mkdir(parents=True, exist_ok=True)
        other.write_text(K2)
        mark = B.STATE_DIR / "keys-migrated" / "m"
        argv = lambda machine, cmd, timeout, live=False: ["env", f"HOME={self.home}", "bash", "-c", cmd]
        uploaded = self.keys() / ".credentials.json"

        for prior, expected in ((None, K1), (K2, K2)):
            with self.subTest(prior=prior):
                if prior is not None:
                    uploaded.write_text(prior)
                with patch.multiple(B, _ssh_argv=argv, _keys_linux_live=lambda *a, **kw: False):
                    B._keys_linux_migrate("m")
                self.assertEqual(credential.read_text(), K1)
                self.assertEqual(other.read_text(), K2)
                self.assertEqual(uploaded.read_text(), expected)
                self.assertTrue(mark.is_file())
                mark.unlink()
                uploaded.unlink()

    def test_linux_unknown_old_sessions_stop_before_mount_or_import(self):
        for rc, error in ((255, "connection closed"), (1, "error connecting to tmux (Permission denied)"),
                          (126, ""), (1, "timed out")):
            with (self.subTest(error=error), patch.object(B, "_keys_ssh_target"),
                  patch.object(B, "_ssh_run", return_value=subprocess.CompletedProcess([], rc, "", error)),
                  patch.object(B, "keys_linux_mount") as mount, patch.object(B, "_ssh_argv") as archive):
                self.assertIsNone(B._keys_linux_live("m", old=True))
                with self.assertRaisesRegex(RuntimeError, "could not determine"):
                    B.keys_linux_prepare("m")
                mount.assert_not_called()
                archive.assert_not_called()

    def _tmux_probe_record(self, rc, stdout=b"", stderr=b"", socket="/tmp/tmux-1000/default"):
        record = [rc, base64.b64encode(stdout).decode("ascii"),
                  base64.b64encode(stderr).decode("ascii"), socket]
        return B._KEYS_TMUX_PROBE_PREFIX + json.dumps(record, separators=(",", ":")) + "\n"

    def test_linux_missing_tmux_server_is_confirmed_inactive(self):
        socket = "/tmp/tmux-1000/default"
        tmux_stderr = f"error connecting to {socket} (No such file or directory)\n".encode()
        status = subprocess.CompletedProcess([], 0, self._tmux_probe_record(1, stderr=tmux_stderr),
                                             "GPU usage: see the GPU notes\n")
        with patch.object(B, "_ssh_run", return_value=status) as ssh_run:
            self.assertIs(B._keys_linux_live("m", old=True), False)
        remote_argv = ssh_run.call_args.args[1]
        self.assertEqual(remote_argv[:2], ["python3", "-c"])
        self.assertIn("LC_ALL", remote_argv[2])
        self.assertIn("list-sessions", json.loads(remote_argv[3]))

    def test_linux_tmux_probe_rejects_noise_partial_matches_and_false_rcs(self):
        socket = "/tmp/tmux-1000/default"
        exact_no_server = f"no server running on {socket}\n".encode()
        invalid = (
            subprocess.CompletedProcess([], 0, "login banner\n" + self._tmux_probe_record(1, stderr=exact_no_server), ""),
            subprocess.CompletedProcess([], 0, self._tmux_probe_record(1, stdout=b"unexpected\n", stderr=exact_no_server), ""),
            subprocess.CompletedProcess([], 0, self._tmux_probe_record(1, stderr=exact_no_server + b"warning\n"), ""),
            subprocess.CompletedProcess([], 0, self._tmux_probe_record(0, stdout=b"session\n", stderr=b"warning\n"), ""),
            subprocess.CompletedProcess([], 0, self._tmux_probe_record(126, stderr=exact_no_server), ""),
            subprocess.CompletedProcess([], 255, self._tmux_probe_record(1, stderr=exact_no_server), ""),
            subprocess.CompletedProcess([], 0, self._tmux_probe_record(0, stdout=b"session\n\n"), ""),
        )
        for result in invalid:
            with self.subTest(result=result):
                self.assertIsNone(B._keys_linux_tmux_probe_result(result))

    def test_linux_tmux_probe_command_emits_a_testable_machine_record(self):
        socket_dir = self.home / "tmux-fixture"
        socket = socket_dir / f"tmux-{os.getuid()}" / "default"
        tmux = self.home / "fake-tmux"
        tmux.write_text(f"#!/bin/sh\nprintf '%s\\n' {json.dumps(f'no server running on {socket}')} >&2\nexit 1\n")
        tmux.chmod(0o700)
        with patch.object(B, "SSH_MACHINES", {"m": {"keyshare": True, "per_user": True,
                                                      "tmux": str(tmux)}}):
            argv = B._keys_linux_tmux_probe_argv("m")
        output = subprocess.run([sys.executable, *argv[1:]], capture_output=True, text=True,
                                env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                                     "TMUX_TMPDIR": str(socket_dir), "TMUX": "must-be-cleared"}, check=True)
        result = subprocess.CompletedProcess(argv, 0, output.stdout, "SSH startup notice\n")
        self.assertEqual(B._keys_linux_tmux_probe_result(result), set())
        self.assertTrue(output.stdout.startswith(B._KEYS_TMUX_PROBE_PREFIX))

    def test_linux_untracked_tmux_session_defers_the_import(self):
        status = subprocess.CompletedProcess([], 0, self._tmux_probe_record(0, stdout=b"untracked\n"), "")
        with (patch.object(B, "_ssh_run", return_value=status), patch.object(B, "_ssh_argv") as archive):
            B._keys_linux_migrate("m")
        archive.assert_not_called()
        self.assertFalse((B.STATE_DIR / "keys-migrated" / "m").exists())

    def _credential_staging(self):
        return list((B.STATE_DIR / B._KEYS_STAGING_DIR).glob(".credentials.json.aiza-" + "?" * 32))

    def test_no_clobber_credential_write_removes_its_published_staging_link(self):
        B.keys_write(".credentials.json", K1.encode(), replace=False)
        self.assertEqual((self.keys() / ".credentials.json").read_bytes(), K1.encode())
        self.assertEqual(self._credential_staging(), [])

    def test_failed_no_clobber_publish_cleans_only_its_private_staging(self):
        with patch.object(B.os, "link", side_effect=OSError("synthetic link failure")):
            with self.assertRaisesRegex(OSError, "synthetic link failure"):
                B.keys_write(".credentials.json", K1.encode(), replace=False)
        self.assertFalse((self.keys() / ".credentials.json").exists())
        self.assertEqual(self._credential_staging(), [])

    def test_failed_and_contended_no_clobber_write_leave_final_and_no_staging(self):
        final = self.keys() / ".credentials.json"
        final.write_bytes(K1.encode())
        with self.assertRaises(FileExistsError):
            B.keys_write(".credentials.json", K2.encode(), replace=False)
        self.assertEqual(final.read_bytes(), K1.encode())
        self.assertEqual(self._credential_staging(), [])

    def test_interrupted_staging_cleanup_uses_host_private_provenance(self):
        shared_spoof = self.keys() / (".credentials.json.aiza-" + "a" * 32)
        shared_spoof.write_bytes(K1.encode())
        shared_spoof.chmod(0o600)
        legacy_dir = self.keys().parent / B._KEYS_STAGING_DIR
        legacy_dir.mkdir(mode=0o700)
        legacy_unproven = legacy_dir / (".credentials.json.aiza-" + "c" * 32)
        legacy_unproven.write_bytes(K2.encode())
        legacy_unproven.chmod(0o600)
        stage_dir = B.STATE_DIR / B._KEYS_STAGING_DIR
        keys_fd = B._keys_dir_fd()
        try:
            stage_fd = B._keys_staging_dir(keys_fd)
            os.close(stage_fd)
        finally:
            os.close(keys_fd)
        stale = stage_dir / (".credentials.json.aiza-" + "b" * 32)
        other = stage_dir / (".claude.json.aiza-" + "b" * 32)
        unrelated = stage_dir / ".credentials.json.aiza-not-a-token"
        stale.write_bytes(K1.encode())
        stale.chmod(0o600)
        other.write_bytes(K2.encode())
        other.chmod(0o600)
        unrelated.write_bytes(K2.encode())
        unrelated.chmod(0o600)
        with patch.object(B, "BWRAP", "/synthetic/bwrap"), patch.object(B.os.path, "exists", return_value=True):
            sandbox = B.keys_sandbox(["true"], inside="/k/claude")
        self.assertNotIn(str(stage_dir), sandbox)
        self.assertIsNone(B.keys_read(".credentials.json", 1024))
        self.assertFalse(stale.exists())
        self.assertTrue(shared_spoof.exists())
        self.assertTrue(legacy_unproven.exists())
        self.assertTrue(other.exists())
        self.assertTrue(unrelated.exists())

    def test_startup_reaps_private_crash_stages_but_preserves_unproven_samba_entries(self):
        B.STATE_DIR.mkdir(mode=0o700, exist_ok=True)
        stage_dir = B.STATE_DIR / B._KEYS_STAGING_DIR
        stage_dir.mkdir(mode=0o700)
        private_stale = stage_dir / ("settings.json.aiza-" + "d" * 32)
        private_stale.write_text("private crash residue")
        private_stale.chmod(0o600)
        legacy_dir = self.keys().parent / B._KEYS_STAGING_DIR
        legacy_dir.mkdir(mode=0o700)
        legacy_unknown = legacy_dir / (".credentials.json.aiza-" + "e" * 32)
        legacy_unknown.write_bytes(K1.encode())
        legacy_unknown.chmod(0o600)
        B._keys_staging_startup()
        self.assertFalse(private_stale.exists())
        self.assertTrue(legacy_unknown.exists())
        self.keys().rmdir()
        stale_without_share = stage_dir / (".claude.json.aiza-" + "f" * 32)
        stale_without_share.write_bytes(K2.encode())
        stale_without_share.chmod(0o600)
        B._keys_staging_startup()
        self.assertFalse(stale_without_share.exists())

    def test_stage_is_private_outside_samba_sftp_box_and_email_roots_and_same_fs(self):
        import importlib.machinery, importlib.util, stat
        keys_fd = B._keys_dir_fd()
        try:
            stage_fd = B._keys_staging_dir(keys_fd)
            try:
                stage_stat = os.fstat(stage_fd)
                self.assertEqual(stage_stat.st_dev, os.fstat(keys_fd).st_dev)
                self.assertEqual(stat.S_IMODE(stage_stat.st_mode), 0o700)
                self.assertEqual(stage_stat.st_uid, os.getuid())
            finally:
                os.close(stage_fd)
        finally:
            os.close(keys_fd)
        stage_path = B.STATE_DIR / B._KEYS_STAGING_DIR
        self.assertEqual(stat.S_IMODE(B.STATE_DIR.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(B.STATE_DIR.parent.stat().st_mode), 0o700)
        samba_root = B.KEYS_ROOT / ME
        source = str(Path(__file__).resolve().parent.parent / "bin" / "aiza-keyshare")
        loader = importlib.machinery.SourceFileLoader("aiza_keyshare_test", source)
        spec = importlib.util.spec_from_loader(loader.name, loader)
        keyshare_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(keyshare_module)
        keyshare_module.KEYS_ROOT = str(B.KEYS_ROOT)
        self.assertIn(f"path = {samba_root}", keyshare_module.share_block(ME))
        self.assertEqual(self.keys().parent, samba_root)
        self.assertNotIn(samba_root, stage_path.parents)
        self.assertNotIn(stage_path, samba_root.parents)
        with patch.object(B, "BWRAP", "/synthetic/bwrap"), patch.object(B.os.path, "exists", return_value=True):
            sandbox = B.keys_sandbox(["true"], inside="/k/claude")
        self.assertNotIn(str(stage_path), sandbox)
        self.assertNotIn(B.SANDHOME, stage_path.parents)
        if B.MAILBOX:
            mail_root = Path(B.MAILBOX["dir"])
            self.assertNotIn(mail_root, stage_path.parents)

    def test_different_filesystem_stage_is_rejected_before_write(self):
        keys_fd = B._keys_dir_fd()
        real_fstat = os.fstat
        try:
            def other_device(fd):
                st = real_fstat(fd)
                if fd == keys_fd:
                    return type("Stat", (), {"st_dev": st.st_dev + 1, "st_uid": st.st_uid,
                                              "st_mode": st.st_mode})()
                return st
            with patch.object(B.os, "fstat", side_effect=other_device):
                with self.assertRaisesRegex(OSError, "keys filesystem"):
                    B._keys_staging_dir(keys_fd)
        finally:
            os.close(keys_fd)

    def test_logout_reports_stage_loss_and_keeps_credential(self):
        credential = self.keys() / ".credentials.json"
        credential.write_bytes(K1.encode())
        guard_calls = 0
        real_guard = B._keys_staging_guard

        def fail_at_remove(name, keys_fd):
            nonlocal guard_calls
            guard_calls += 1
            if guard_calls >= 3:  # credential and account reads succeeded; removal cannot be verified
                raise OSError("private stage unavailable")
            return real_guard(name, keys_fd)

        with (patch.object(B, "_keys_staging_guard", side_effect=fail_at_remove),
              patch.object(B.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "ok", ""))):
            with self.assertRaisesRegex(RuntimeError, "private stage unavailable"):
                B.claude_auth_logout_ssh("m")
        self.assertEqual(credential.read_bytes(), K1.encode())

    def test_refreshed_key_save_failure_is_returned_as_an_error(self):
        import time
        old = {"claudeAiOauth": {"refreshToken": "old", "expiresAt": int(time.time() * 1000) - 1000}}
        new = {"claudeAiOauth": {"refreshToken": "new", "expiresAt": int(time.time() * 1000) + 3600_000}}
        (self.keys() / ".credentials.json").write_text(json.dumps(old))

        def claude(argv, **kwargs):
            work = Path(kwargs["env"]["CLAUDE_CONFIG_DIR"])
            (work / ".credentials.json").write_text(json.dumps(new))
            return subprocess.CompletedProcess(argv, 0, "{}", "")

        with (patch.object(B.subprocess, "run", side_effect=claude),
              patch.object(B, "keys_write", side_effect=OSError("private stage on another filesystem"))):
            result = B._keys_claude_local(["auth", "status", "--json"])
        self.assertEqual(result.returncode, 1)
        self.assertIn("private stage on another filesystem", result.stderr)
        self.assertEqual(json.loads((self.keys() / ".credentials.json").read_text()), old)

    def test_linux_import_does_not_publish_a_partially_written_transcript(self):
        import io

        def fail_after_partial(source, out):
            out.write(b"partial")
            raise OSError("short write")

        with patch.object(B.shutil, "copyfileobj", fail_after_partial):
            with self.assertRaisesRegex(OSError, "short write"):
                B._keys_copy_transcript("projects/K/e.jsonl", io.BytesIO(b"copied"))
        self.assertEqual(list((self.keys() / "projects" / "K").iterdir()), [])
        self.assertTrue(B._keys_copy_transcript("projects/K/e.jsonl", io.BytesIO(b"copied")))
        self.assertFalse(B._keys_copy_transcript("projects/K/e.jsonl", io.BytesIO(b"replacement")))
        self.assertEqual((self.keys() / "projects" / "K" / "e.jsonl").read_bytes(), b"copied")

    def test_windows_seed_does_not_write_through_client_links(self):
        outside = self.keys().parent / "untouched"
        outside.write_text('{"keep": true}')
        (self.keys() / "settings.json").symlink_to(outside)
        (self.keys() / "settings.json.aiza-tmp").symlink_to(outside)
        B._keys_seed("m")
        self.assertEqual(outside.read_text(), '{"keep": true}')
        self.assertFalse((self.keys() / "settings.json").is_symlink())
        self.assertTrue(json.loads((self.keys() / "settings.json").read_text())["skipDangerousModePermissionPrompt"])

    def test_the_login_is_made_here_in_its_own_place(self):
        made, unlocked = [], []
        saved = (B.create_session, B.require_unlock_if_outside_sandbox, B.list_sessions, B.threading.Thread, B.append_event)
        B.append_event = lambda sid, ev: ev
        B.create_session = lambda preset, label, **kw: (made.append(preset), {"id": "abcdef000001"})[1]
        B.require_unlock_if_outside_sandbox = lambda loc: unlocked.append(loc)
        B.list_sessions = lambda: []

        class T:
            def __init__(self, **kw): pass
            def start(self): pass
        B.threading.Thread = T
        claude, B.HOST_CLAUDE_BIN = B.HOST_CLAUDE_BIN, "/bin/true"    # this host has one (only looked for)
        try:
            B.start_claude_login("ssh:m")
        finally:
            B.HOST_CLAUDE_BIN = claude
            B.create_session, B.require_unlock_if_outside_sandbox, B.list_sessions, B.threading.Thread, B.append_event = saved
        self.assertEqual(made, ["claude-login-keys"])
        self.assertIn("host", unlocked)
        self.assertEqual(sorted(x.name for x in B.KEYS_LOGIN_DIR.iterdir()), [".claude.json"])
        self.assertIn(f"CLAUDE_CONFIG_DIR={B.STATE_DIR / 'keys-login'}".split("=")[0], " ".join(B.TMUX_PRESETS["claude-login-keys"]["command"]))

    def put(self, base, conv, text="hello"):
        if base == P.OWN:
            p = self.keys() / "projects" / "K" / f"{conv}.jsonl"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps({"type": "user", "message": {"content": text}}) + "\n")
            return p
        return super().put(base, conv, text)

    def own(self):
        return self.home / P.OWN

    def test_resuming_a_shared_conversation_copies_it_first(self):
        shared = self.put(".claude", SHARED_CONV, "from before")
        B.create_session("claude-tui-m", "x", cwd="w", resume=SHARED_CONV)
        copied = self.keys() / "projects" / "K" / f"{SHARED_CONV}.jsonl"
        self.assertEqual(copied.read_text(), shared.read_text())
        self.assertTrue(shared.exists())
        args = self.respawned()
        self.assertIn(f"CLAUDE_CONFIG_DIR={B.keys_unc()}", args)
        self.assertEqual(args[-(2 + len(B.CHAT_FLAGS)):], ["--resume", SHARED_CONV, *B.CHAT_FLAGS])
        self.assertIn(B.SSH_CHAT_RUN, args)
        copied.write_text("went on\n")
        self.assertEqual(B.resolve_ssh_resume_id("m", "/c/w", SHARED_CONV), SHARED_CONV)
        self.assertEqual(copied.read_text(), "went on\n")
        with self.assertRaises(ValueError):
            B.resolve_ssh_resume_id("m", "/c/w", "00000000-0000-0000-0000-000000000000")

    # These routing tests only use ordinary files in the fixture and do not
    # need Linux user namespaces. The link test exercises the real read path.
    @patch.object(B, "keys_sandbox", new=lambda argv: argv)
    def test_list_has_own_and_shared_marked(self):
        super().test_list_has_own_and_shared_marked()

    @patch.object(B, "keys_sandbox", new=lambda argv: argv)
    def test_conversation_of_a_session_uses_its_directory(self):
        self.put(P.OWN, CONV)
        sid = "abcdef012345"
        d = self.sessions / sid
        d.mkdir(parents=True)
        (d / "meta.json").write_text(json.dumps({"id": sid, "preset": "claude-tui-m", "tmux_location": "ssh:m",
                                                "cwd": "/c/w", "claude_session_id": CONV,
                                                "ssh_claude_dir": B.KEYS_BASE}))
        conv = B._resolve_claude_conversation(sid)
        self.assertEqual(conv["base"], B.KEYS_BASE)
        data, size = B._ssh_read_new("m", "K", f"{CONV}.jsonl", 0, base=B.KEYS_BASE)
        self.assertIn(b"hello", data)
        self.assertEqual(size, len(data))

    def test_conversation_is_not_read_when_bubblewrap_is_missing(self):
        self.put(P.OWN, CONV)
        with patch.object(B, "BWRAP", str(self.keys() / "missing-bwrap")):
            data, _ = B._ssh_read_new("m", "K", f"{CONV}.jsonl", 0, base=B.KEYS_BASE)
        self.assertEqual(data, b"")

    # -- keyshare only

    def test_no_share_no_pane(self):
        self.open_fails = True
        with self.assertRaises(Exception):
            B.create_session("claude-tui-m", "x")
        self.assertFalse([a for _, a in self.execs if a[:1] == ["respawn-pane"]])
        self.assertFalse(self.own().exists())

    def test_new_session_without_the_share_is_refused(self):
        saved, B.tmux_exec = B.tmux_exec, self.saved["tmux_exec"]
        try:
            r = B.tmux_exec("ssh:m", ["new-session", "-d", "-s", "x"])
        finally:
            B.tmux_exec = saved
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(any("new-session" in c for c in self.cmds))

    def test_own_tmux_server_and_a_desktop_one(self):
        self.assertEqual(B._tmux_socket_args("m"), ["-L", f"aiza-{ME}"])
        # the desktop variant: the user's own server on the desktop, not the
        # shared one (keyshare_desktop, 2026-12-01)
        self.assertTrue(B.keyshare_desktop("m-desktop"))
        self.assertTrue(B.keyshare_machine("m-desktop"))
        self.assertEqual(B._tmux_socket_args("m-desktop"), ["-L", f"aiza-{ME}-desktop"])
        self.assertEqual(B.ssh_claude_own_base("m-desktop"), B.KEYS_BASE)
        self.assertEqual(B._keys_siblings("m"), ["m-desktop"])

    def test_desktop_one_user_at_a_time(self):
        started, locks = [], []
        stubs = {"_ensure_desktop_tmux_server": lambda m: None,
                 "_keys_desk_lock": lambda m, take: locks.append(take),
                 "_keys_share_ok": lambda m: True,
                 "_keys_start_desk_server": lambda m, pw, **kw: (started.append(m), setattr(self, "server_up", True))}
        saved = {n: getattr(B, n) for n in stubs}
        try:
            for n, v in stubs.items():
                setattr(B, n, v)
            B._keys_desk_others = lambda m: True          # someone else's desktop server is up
            with self.assertRaises(RuntimeError) as e:
                B.ssh_prepare_claude_dir("m-desktop")
            self.assertEqual(str(e.exception), B.KEYS_DESK_BUSY)
            self.assertEqual(started, [])
            self.assertEqual(locks, [True, False])          # the start lock is let go
            B._keys_desk_others = lambda m: False
            self.assertEqual(B.ssh_prepare_claude_dir("m-desktop"), f"//127.0.0.1/aizakey-{ME}/claude")
            self.assertEqual(started, ["m-desktop"])
        finally:
            for n, v in saved.items():
                setattr(B, n, v)
            B._keys_desk_others = self.saved_others

    def test_desktop_launcher_takes_the_password_from_its_caller_only(self):
        # the pipe: made first by the launcher, the caller's pid checked
        self.assertIn("0x80000", B.KEYS_DESK_LAUNCH_PS1)              # FILE_FLAG_FIRST_PIPE_INSTANCE
        self.assertIn("GetNamedPipeClientProcessId", B.KEYS_DESK_LAUNCH_PS1)
        self.assertIn("D:P(A;;GA;;;", B.KEYS_DESK_LAUNCH_PS1)          # the shared account only
        self.assertIn("NewGuid", B.KEYS_DESK_SSH_PS1)                   # a new name each time
        self.assertIn("-Peer {2}", B.KEYS_DESK_SSH_PS1)
        self.assertNotIn("pw", B.KEYS_DESK_SSH_PS1.split("$cmd =")[1].split("\n")[0])   # not on a command line

    def test_old_directory_taken_over_and_its_key_removed(self):
        (self.own() / "projects" / "K").mkdir(parents=True)
        (self.own() / ".credentials.json").write_text(K1)
        (self.own() / "projects" / "K" / f"{CONV}.jsonl").write_text("old\n")
        (self.own() / ".claude.json").write_text('{"numStartups": 3}')
        (self.keys() / ".claude.json").write_text('{}')     # made here by a status check before
        B.ssh_prepare_claude_dir("m")
        self.assertEqual(json.loads((self.keys() / ".claude.json").read_text())["numStartups"], 3)
        self.assertEqual((self.keys() / ".credentials.json").read_text(), K1)
        self.assertEqual((self.keys() / "projects" / "K" / f"{CONV}.jsonl").read_text(), "old\n")
        self.assertFalse((self.own() / ".credentials.json").exists())   # the key left the machine
        self.assertTrue((self.own() / "projects" / "K" / f"{CONV}.jsonl").exists())
        self.assertTrue(json.loads((self.keys() / ".claude.json").read_text())["hasCompletedOnboarding"])
        # once only: a key put there again later is not taken over again
        (self.own() / ".credentials.json").write_text(K2)
        B.ssh_prepare_claude_dir("m")
        self.assertEqual((self.keys() / ".credentials.json").read_text(), K1)

    def test_an_empty_key_here_does_not_keep_the_machines_out(self):
        # 2026-12-01: a key file written back empty here counted as a login,
        # the machine's real key was skipped and then removed there.
        (self.own()).mkdir(parents=True)
        (self.own() / ".credentials.json").write_text(K1)
        (self.keys() / ".credentials.json").write_text('{"claudeAiOauth": {}}')
        B.ssh_prepare_claude_dir("m")
        self.assertEqual((self.keys() / ".credentials.json").read_text(), K1)

    def test_old_key_stays_while_a_session_runs_on_it(self):
        (self.own()).mkdir(parents=True)
        (self.own() / ".credentials.json").write_text(K1)
        B._keys_live_old_dir_sessions, saved = (lambda machine: True), B._keys_live_old_dir_sessions
        try:
            B.ssh_prepare_claude_dir("m")
        finally:
            B._keys_live_old_dir_sessions = saved
        self.assertTrue((self.own() / ".credentials.json").exists())
        self.assertEqual((self.keys() / ".credentials.json").read_text(), K1)
        self.assertFalse((self.keys() / B.KEYS_MIGRATED / "m").exists())   # tried again next time

    def test_closed_once_no_pane_is_alive(self):
        self.server_up = True
        self.panes = f"{B.KEYS_HOLD_SESSION} 0\n_aiza-ctl 0\nabc 0\n"
        B._keys_check("m")
        self.assertEqual(self.killed, [])
        self.panes = f"{B.KEYS_HOLD_SESSION} 0\nabc 1\n"     # its pane ended
        B._keys_check("m")
        self.assertEqual(self.killed, [])                   # not at once
        B._keys_idle_since["m"] -= B.KEYS_IDLE_CLOSE + 1
        B._keys_check("m")
        self.assertEqual(self.killed, ["m"])
        self.assertIn("stop m", self.forwards)



class WatchTest(unittest.TestCase):
    """_keys_watch_pass: the machine's watch lines, against this user's panes."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.events, self.pushes, self.rotations = [], [], []
        self.pids = "501 777"
        self.log = Path(self.tmp.name) / "events.jsonl"     # the machine's log; the real command reads it here
        self.log.write_bytes(b"")
        def ssh_invoke(machine, cmd, timeout=15, text=True, connect_timeout=10, input=None):
            self.cmd = cmd
            out = subprocess.run(["bash", "-c", cmd], capture_output=True).stdout.split(b"\n", 7)
            out[4:7] = [b"900", b"400", self.pids.encode()]  # this reading's, the server's and the panes' numbers
            return subprocess.CompletedProcess(cmd, 0, b"\n".join(out), b"")
        stubs = {"SSH_MACHINES": {"m": {"keyshare": True, "tmux": "/bin/true"}},
                 "STATE_DIR": Path(self.tmp.name), "_ssh_invoke": ssh_invoke,
                 "KEYS_WATCH_LOG": str(self.log), "_keys_sessions_on": lambda machine, names: ["s1"],
                 "append_event": lambda sid, ev: self.events.append((sid, ev["text"])),
                 "send_push_payload": lambda p: self.pushes.append(p),
                 "keys_invalidate": lambda: self.rotations.append(1)}
        self.saved = {n: getattr(B, n) for n in stubs}
        for n, v in stubs.items():
            setattr(B, n, v)
        B._keys_watch.clear()

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        B._keys_watch.clear()
        self.tmp.cleanup()

    def ev(self, **kw):
        return json.dumps({"t": "2026-11-30T12:08:31.6371907Z", **kw})

    def run_pass(self, lines):
        with self.log.open("ab") as f:
            f.write("".join(l + "\n" for l in lines).encode())
        B._keys_watch_pass("m", {"s1"})

    def test_first_look_starts_at_the_end(self):
        self.log.write_bytes(b"x" * 4999 + b"\n")
        self.run_pass([])
        self.assertEqual(B._keys_watch["m"]["offset"], 5000)
        self.assertIn("tail -c +1 ", self.cmd)

    def test_the_watchs_own_reading_is_not_an_alert(self):
        # its /proc reads open the panes' processes (MSYS2); 900 is its pid
        self.run_pass([])
        self.run_pass([self.ev(k="mem", pid=905, img="bash.exe", chain=[[903, "bash.exe"], [900, "bash.exe"]],
                               target=501, access=4112)])
        self.assertEqual(self.rotations, [])
        self.run_pass([self.ev(k="mem", pid=906, img="bash.exe", chain=[[950, "bash.exe"]], target=501, access=4112)])
        self.assertEqual(self.rotations, [1])

    def test_own_claude_passes_others_are_alerted_and_the_key_turned_over(self):
        self.run_pass([])
        me = f"\\Device\\Mup\\127.0.0.1\\aizakey-{ME}\\claude\\.credentials.json"
        other = "\\Device\\Mup\\127.0.0.1\\aizakey-someone\\claude\\.credentials.json"
        self.run_pass([self.ev(k="alive"),
                       self.ev(k="file", pid=501, img="C:\\x\\claude.exe", chain=[[400, "tmux.exe"]], path=me),
                       self.ev(k="file", pid=900, img="C:\\x\\bash.exe", chain=[[777, "bash.exe"]], path=me),  # a shell pane's claude
                       self.ev(k="file", pid=901, img="C:\\x\\cat.exe", chain=[[400, "tmux.exe"]], path=other),
                       self.ev(k="file", pid=4276, img="MsMpEng.exe", chain=[[1000, "services.exe"]], path=me)])   # Defender's scan
        self.assertEqual(self.rotations, [])
        self.run_pass([self.ev(k="file", pid=902, img="C:\\msys64\\usr\\bin\\cat.exe",
                               chain=[[903, "bash.exe"], [400, "tmux.exe"]], path=me)])
        self.assertEqual(self.rotations, [1])
        self.assertEqual(len(self.pushes), 1)
        self.assertIn("cat.exe", self.events[-1][1])
        self.assertEqual(B.keys_watch_status("m")["keys_alert"]["img"], "cat.exe")
        # the same process again: not told again
        self.run_pass([self.ev(k="file", pid=902, img="cat.exe", chain=[], path=me)])
        self.assertEqual(len(self.pushes), 1)
        # another soon after: told, but not turned over again
        self.run_pass([self.ev(k="file", pid=904, img="cat.exe", chain=[], path=me)])
        self.assertEqual(self.rotations, [1])
        self.assertEqual(len(self.pushes), 2)

    def notify_conf(self, conf, uid=0, mode=0o644):
        """KEYS_NOTIFY_CONF with this content, seen as `uid`'s."""
        path = Path(self.tmp.name) / "notify.json"
        path.write_text(conf if isinstance(conf, str) else json.dumps(conf))
        path.chmod(mode)
        real = os.fstat
        def fstat(fd):
            st = real(fd)
            if st.st_ino != path.stat().st_ino:
                return st
            return os.stat_result([uid if i == stat.ST_UID else v for i, v in enumerate(st[:10])])
        for p in (patch.object(B, "KEYS_NOTIFY_CONF", str(path)), patch.object(B.os, "fstat", fstat)):
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def span(start, end):
        """{"since", "until"} at these seconds from now."""
        at = lambda s: datetime.datetime.fromtimestamp(time.time() + s, datetime.timezone.utc).isoformat()
        return {"since": at(start), "until": at(end)}

    def test_notify_only_tells_and_records_but_keeps_the_key(self):
        self.notify_conf({"m": self.span(-60, 86400)})
        self.run_pass([])
        ev = self.ev(k="mem", pid=51, img="C:\\x\\some.exe", chain=[], target=501, access=16)
        self.run_pass([ev])
        self.run_pass([ev])
        self.assertEqual(self.rotations, [])
        told = [text for _, text in self.events if "some.exe" in text]
        self.assertEqual((len(self.pushes), len(told)), (1, 1))
        self.assertIn("無効にしていません", told[0])
        alert = B.keys_watch_status("m")["keys_alert"]
        self.assertIsNone(alert["rotated"])
        self.assertGreater(alert["notify_until"], time.time())
        # its end: the same process counts again, and the key is turned over at once
        self.notify_conf({"m": self.span(-86400, -1)})
        self.run_pass([ev])
        self.assertEqual(self.rotations, [1])
        self.assertNotIn("notify_until", B.keys_watch_status("m")["keys_alert"])

    def test_notify_only_still_turns_the_key_over_when_its_file_is_opened(self):
        self.notify_conf({"m": self.span(-60, 86400)})
        self.run_pass([])
        me = f"\\Device\\Mup\\127.0.0.1\\aizakey-{ME}\\claude\\.credentials.json"
        self.run_pass([self.ev(k="mem", pid=52, img="some.exe", chain=[], target=501, access=16)])
        self.assertEqual(self.rotations, [])
        self.run_pass([self.ev(k="file", pid=52, img="some.exe", chain=[], path=me)])
        self.assertEqual(self.rotations, [1])

    def test_notify_only_needs_roots_file_in_its_form_and_span(self):
        good = self.span(-60, 86400)
        self.notify_conf({"m": good})
        self.assertIsNotNone(B._keys_notify_until("m"))
        self.assertIsNone(B._keys_notify_until("other"))
        self.notify_conf({"m": self.span(-60, 14 * 86400 - 120)})
        self.assertIsNotNone(B._keys_notify_until("m"))
        for conf, kw in (({"m": good}, {"uid": 1001}), ({"m": good}, {"mode": 0o664}), ({"m": good}, {"mode": 0o646}),
                         ({"m": self.span(-60, 14 * 86400)}, {}), ({"m": self.span(60, 86400)}, {}),
                         ({"m": self.span(-86400, -1)}, {}), ({"m": self.span(86400, -60)}, {}),
                         ({"m": {"until": good["until"]}}, {}), ({"m": True}, {}), ([], {}), ("{", {}),
                         ({"m": {k: v[:19] for k, v in good.items()}}, {})):
            with self.subTest(conf=conf, **kw):
                self.notify_conf(conf, **kw)
                self.assertIsNone(B._keys_notify_until("m"))
        with patch.object(B, "KEYS_NOTIFY_CONF", str(Path(self.tmp.name) / "none")):
            self.assertIsNone(B._keys_notify_until("m"))
        link = Path(self.tmp.name) / "link"
        self.notify_conf({"m": good})
        link.symlink_to(B.KEYS_NOTIFY_CONF)
        with patch.object(B, "KEYS_NOTIFY_CONF", str(link)):
            self.assertIsNone(B._keys_notify_until("m"))

    def test_a_record_ends_at_its_newline_only(self):
        # the watch writes names as they are: these are not a line's end
        self.run_pass([])
        for n, c in enumerate("\u2028\u2029\x85\x0b\x0c\x1c\x1d\x1e\r"):
            for kind in ({"k": "mem", "target": 501, "access": 16},
                         {"k": "file", "path": f"\\Device\\Mup\\127.0.0.1\\aizakey-{ME}\\claude\\.credentials.json"}):
                with self.subTest(c=repr(c), kind=kind["k"]):
                    self.rotations.clear()
                    B._keys_watch["m"].update(rotated=0, alerted={})
                    line = json.dumps({"t": "2026-11-30T12:08:31.6371907Z", "pid": 60, "img": "C:\\x\\a@b.exe",
                                       "chain": [[61, "c@d.exe"]], **kind}, ensure_ascii=False).replace("@", c)
                    self.run_pass([line])
                    self.assertEqual(self.rotations, [1])

    def test_records_that_cannot_be_read_are_counted_in_the_log(self):
        self.run_pass([])
        with patch.object(B, "log") as log:
            self.run_pass(['cut"}', self.ev(k="alive"), '{"k":"mem', "", "12"])
        self.assertIn("m: 2 records could not be read", " ".join(c.args[0] for c in log.call_args_list))

    def test_a_cut_line_is_skipped(self):
        self.run_pass([])
        self.run_pass(["12", "", 'z"}', self.ev(k="alive")])
        self.assertEqual(B.keys_watch_status("m")["keys_watch"], "none")   # its time is old: parsed, not failed
        self.assertGreater(B._keys_watch["m"]["alive"], 0)

    def test_memory(self):
        self.run_pass([])
        self.run_pass([self.ev(k="alive"),
                       self.ev(k="mem", pid=4, img="C:\\Windows\\System32\\csrss.exe", chain=[], target=501, access=16),
                       self.ev(k="mem", pid=50, img="C:\\x\\procdump.exe", chain=[], target=9999, access=16)])  # not my Claude
        self.run_pass([self.ev(k="mem", pid=400, img="C:\\\\msys64\\\\usr\\\\bin\\\\tmux.exe", chain=[[399, "tmux.exe"]],
                               target=501, access=16)])   # the user's own tmux server
        self.assertEqual(self.rotations, [])
        self.run_pass([self.ev(k="mem", pid=401, img="C:\\\\msys64\\\\usr\\\\bin\\\\tmux.exe", chain=[[400, "tmux.exe"]],
                               target=501, access=16)])   # something the server started
        self.assertEqual(self.rotations, [1])
        B._keys_watch["m"]["rotated"] = 0
        self.run_pass([self.ev(k="mem", pid=51, img="C:\\x\\procdump.exe", chain=[[52, "cmd.exe"]], target=501, access=16)])
        self.assertEqual(self.rotations, [1, 1])

    EDGE = {"path": "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
            "org": "Microsoft Corporation", "locked": True}
    STEAM = {"path": "C:\\Program Files (x86)\\Steam\\steam.exe", "org": "Valve Corp.", "locked": False}
    DRIVE = {"path": "C:\\Program Files\\Google\\Drive File Stream\\110.0.1.0\\GoogleDriveFS.exe", "org": "Google LLC", "locked": True}

    def opened(self, exe, **kw):
        """A memory open of my Claude by this program file."""
        img = (exe or {}).get("path") or "C:\\x\\msedge.exe"
        return self.ev(**{"k": "mem", "pid": 60, "img": str(img), "chain": [[61, "explorer.exe"]], "target": 501,
                          "access": 0x410, **({"exe": exe} if exe is not None else {}), **kw})

    def test_known_products_memory_opens_pass(self):
        self.run_pass([])
        self.run_pass([self.opened(self.EDGE), self.opened(self.EDGE), self.opened(self.DRIVE, pid=62),
                       self.opened(self.EDGE, pid=63, access=0x1410)])
        self.assertEqual((self.rotations, self.pushes), ([], []))
        self.assertNotIn("keys_alert", B.keys_watch_status("m"))

    def test_steam_is_told_of_once_a_day_and_the_key_stays(self):
        told = lambda: [t for _, t in self.events if "steam.exe" in t]
        self.run_pass([])
        self.run_pass([self.opened(self.STEAM), self.opened(self.STEAM), self.opened(self.STEAM, pid=62)])
        self.assertEqual((self.rotations, len(self.pushes), len(told())), ([], 1, 1))
        self.assertIn("無効にしていません", told()[0])
        self.assertTrue(B.keys_watch_status("m")["keys_alert"]["product"])
        B._keys_watch.clear()                       # a restart: still the same day
        self.run_pass([self.opened(self.STEAM, pid=65)])
        self.assertEqual(len(told()), 1)
        B._keys_watch["m"]["told"]["ts"] -= B.KEYS_TELL_EVERY
        self.run_pass([self.opened(self.STEAM, pid=65)])
        self.assertEqual((self.rotations, len(told())), ([], 2))
        self.assertIn("ほかに 3 回", told()[1])

    def test_one_chat_that_fails_does_not_keep_the_word_from_going(self):
        def broken(sid, ev):
            if "Claude のメモリ" in ev["text"]:
                raise OSError("gone")
        self.run_pass([])
        with patch.object(B, "append_event", broken):
            self.run_pass([self.opened(self.STEAM)])
            self.assertEqual(len(self.pushes), 1)
            self.run_pass([self.ev(k="mem", pid=70, img="C:\\x\\a.exe", chain=[], target=501, access=16)])
            self.assertEqual(len(self.pushes), 2)
            # nothing went out at all: not counted as told
            B._keys_watch["m"]["told"] = {}
            with patch.object(B, "send_push_payload", side_effect=OSError("no")), \
                    patch.object(B, "send_push_notification", side_effect=OSError("no")):
                self.run_pass([self.opened(self.STEAM, pid=71)])
        self.run_pass([self.opened(self.STEAM, pid=72)])
        self.assertEqual(len(self.pushes), 3)
        self.assertIn("Steam でない物の可能性", [t for _, t in self.events if "steam.exe" in t][-1])

    def test_alive_with_a_trace_that_stands_still_is_no_watch(self):
        def seen(**kw):
            B._keys_watch["m"]["alive"] = 0
            with patch.object(B, "_keys_ts", lambda t: time.time()), patch.object(B, "log") as log:
                self.run_pass([self.ev(k="alive", **kw)])
            return B.keys_watch_status("m")["keys_watch"], " ".join(c.args[0] for c in log.call_args_list)
        self.run_pass([])
        self.run_pass([])
        self.assertEqual(seen()[0], "ok")                       # an older watch
        self.assertEqual(seen(behind=3, lost=0), ("ok", ""))
        self.assertEqual(seen(behind=B.KEYS_WATCH_STALE, lost=0)[0], "none")
        self.assertIn("m: 5 events were lost", seen(behind=3, lost=5)[1])
        self.assertEqual(seen(behind=3, lost=5), ("ok", ""))    # the same five
        self.assertIn("m: 1 events were lost", seen(behind=3, lost=6)[1])

    def measured(self, lines):
        """The log's "measured" lines of one reading of these, from a watch that writes "exe" everywhere."""
        B._keys_watch["m"].update(measured={}, places=True)
        with patch.object(B, "log") as log:
            self.run_pass(lines)
        return [c.args[0].partition("measured: ")[2] for c in log.call_args_list if "measured: " in c.args[0]]

    def test_places_of_the_allowed_names_are_measured_only(self):
        me = f"\\Device\\Mup\\127.0.0.1\\aizakey-{ME}\\claude\\.credentials.json"
        def by(path, locked=True, k="mem", pid=80, **kw):
            exe = {"path": path, **({"locked": locked} if locked is not None else {})}
            return self.ev(k=k, pid=pid, img=path, chain=[], exe=exe,
                           **({"path": me} if k == "file" else {"target": 501, "access": 0x410}), **kw)
        S, D = "C:\\Windows\\System32\\", "C:\\ProgramData\\Microsoft\\Windows Defender\\Platform\\4.18.25110.5-0\\"
        self.run_pass([])
        self.assertEqual(self.measured([by(S + "svchost.exe"), by(S + "wbem\\WmiPrvSE.exe"), by(D + "MsMpEng.exe"),
                                        by(D + "MsMpEng.exe", k="file"),
                                        self.ev(k="mem", pid=4, img="System", chain=[], target=501, access=0x10)]), [])
        for line, why in ((by("C:\\Users\\someone\\svchost.exe", None), "mem, passed by name: another place: 'C:\\\\Users\\\\<user>\\\\svchost.exe' x1"),
                          (by("C:\\x\\MsMpEng.exe", None, k="file"), "file, passed by name: another place"),
                          (by(S + "x\\svchost.exe"), "another place"), (by(S + "csrss.exe", False), "others can write there"),
                          (by("C:\\x\\macriumservice.exe", None), "no place known"),
                          (self.ev(k="mem", pid=81, img="lsass.exe", chain=[], target=501, access=16), "file not found out"),
                          (self.ev(k="mem", pid=81, img="System", chain=[], target=501, access=16), "not the system's number")):
            with self.subTest(why=why):
                got = self.measured([line, line])
                self.assertEqual(len(got), 1)
                self.assertIn(why, got[0])
        self.assertEqual((self.rotations, self.pushes), ([], []))      # nothing acts on it yet
        # an older watch says nothing of places: not measured
        with patch.object(B, "log") as log:
            B._keys_watch["m"].update(measured={}, places=False)
            self.run_pass([self.ev(k="mem", pid=81, img="lsass.exe", chain=[], target=501, access=16)])
        self.assertEqual(log.call_args_list, [])

    def test_opens_with_other_rights_are_measured_only(self):
        self.run_pass([])
        line = lambda **kw: self.ev(**{"k": "mem2", "pid": 82, "img": "C:\\x\\a.exe", "chain": [], "target": 501, "access": 0x40, **kw})
        self.assertEqual(self.measured([line(), line(target=9999), line(pid=501)]), ["opened with 64: 'C:\\\\x\\\\a.exe' x1"])
        self.assertEqual((self.rotations, self.pushes), ([], []))

    def test_a_watch_that_keeps_falling_over_is_no_watch(self):
        def status(*lines):
            B._keys_watch["m"]["alive"] = 0
            base = time.time() - 800
            stamp = lambda s: datetime.datetime.fromtimestamp(base + s, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.0000000Z")
            self.run_pass([json.dumps({"t": stamp(s), "k": k}) for s, k in lines])
            return B._keys_watch["m"]["alive"] > 0
        self.run_pass([])
        self.assertTrue(status((0, "start"), (1, "alive"), (60, "start"), (61, "alive")))
        self.assertFalse(status((120, "start"), (121, "alive"), (180, "start"), (181, "alive")))
        self.assertTrue(status((790, "alive")))        # it holds again

    # ---- records that are never read ----
    def rec(self, sec, n=None, k="alive", **kw):
        """A record `sec` after the start, numbered (a newer watch) or not (an older one)."""
        t = datetime.datetime.fromtimestamp(time.time() - 60 + sec, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f0Z")
        return json.dumps({"t": t, **({"n": n} if n else {}), "k": k, **kw}, separators=(",", ":"))

    def rotate(self, *lines):
        """What the watch does with a full log, and its next records."""
        self.log.replace(str(self.log) + ".1")
        self.log.write_bytes("".join(l + "\n" for l in lines).encode())

    def missed(self):
        return [t for _, t in self.events if "読めなかった部分" in t]

    def evil(self, sec, n=None, pid=90):
        return self.rec(sec, n, "mem", pid=pid, img="C:\\x\\a.exe", chain=[], target=501, access=16)

    def test_todays_watch_without_numbers_is_never_said_to_miss_records(self):
        self.run_pass([self.rec(0, k="start", pid=5)])
        for i in range(1, 6):
            self.run_pass([self.rec(i), self.rec(i, k="mem", pid=4, img="System", chain=[], target=501, access=16)])
        self.run_pass([])                                               # nothing new
        self.rotate(self.rec(10), self.rec(11))
        self.run_pass([])
        self.run_pass([self.rec(12), self.rec(13, k="start", pid=6)])   # and a start of its own
        self.assertEqual((self.missed(), self.rotations), ([], []))
        self.assertEqual([t for _, t in self.events], [])               # no word of a watch that does not run either
        self.assertEqual(B.keys_watch_status("m"), {"keys_watch": "ok"})
        self.assertEqual(B._keys_watch["m"]["offset"], self.log.stat().st_size)

    def test_state_kept_by_the_version_before_goes_on(self):
        self.log.write_text(self.rec(0) + "\n")
        (Path(self.tmp.name) / "keys-watch.json").write_text(json.dumps(
            {"m": {"offset": self.log.stat().st_size, "alive": time.time(), "alert": None}}))
        self.run_pass([self.rec(1), self.evil(2)])
        self.assertEqual((self.missed(), self.rotations), ([], [1]))

    def test_the_rest_of_a_full_log_is_read_from_the_old_one(self):
        for numbered in (False, True):
            with self.subTest(numbered=numbered):
                no = (lambda n: n) if numbered else (lambda n: None)
                B._keys_watch.clear()
                self.rotations.clear()
                Path(self.tmp.name, "keys-watch.json").unlink(missing_ok=True)
                self.log.write_bytes(b"")
                self.run_pass([])
                self.run_pass([self.rec(1, no(1))])
                with self.log.open("a") as f:                            # unread when the log is full
                    f.write(self.evil(2, no(2), pid=91) + "\n")
                # the new one is longer than what was read of the old one: its size alone does not tell
                self.rotate(*(self.rec(3 + i, no(3 + i)) for i in range(5)), self.evil(9, no(8), pid=92))
                with patch.object(B, "KEYS_ROTATE_MIN_INTERVAL", -1):
                    self.run_pass([])
                self.assertEqual((self.rotations, self.missed()), ([1, 1], []))
                self.assertEqual(B._keys_watch["m"]["offset"], self.log.stat().st_size)

    def test_a_log_gone_before_it_was_read_is_said(self):
        for numbered in (False, True):
            with self.subTest(numbered=numbered):
                no = (lambda n: n) if numbered else (lambda n: None)
                B._keys_watch.clear()
                self.events.clear()
                Path(self.tmp.name, "keys-watch.json").unlink(missing_ok=True)
                self.log.write_bytes(b"")
                self.run_pass([])
                self.run_pass([self.rec(1, no(1))])
                self.rotations.clear()
                self.rotate(self.rec(2, no(2)), self.evil(2, no(3), pid=93))
                self.rotate(self.rec(3, no(4)), self.rec(3.1, no(5)))
                self.rotate(self.rec(3.2, no(6)), self.evil(3.3, no(7), pid=94))
                self.rotate(self.rec(3.4, no(8)))                       # often between two readings
                self.run_pass([])
                self.assertEqual(len(self.missed()), 1)
                self.assertEqual(self.rotations, [1])                   # what can still be read is read
                self.assertIn("keys_missed", B.keys_watch_status("m"))
                self.run_pass([self.rec(4, no(9))])                     # it goes on, and is said once
                self.assertEqual(len(self.missed()), 1)
                self.assertEqual(B._keys_watch["m"]["offset"], self.log.stat().st_size)

    def test_numbers_that_do_not_follow_are_said_once_an_hour(self):
        self.run_pass([])
        self.run_pass([self.rec(1, 41), self.rec(2, 42)])
        B._keys_watch.clear()                                            # a restart of the backend keeps the count
        self.run_pass([self.rec(3, 43), self.rec(4, 44, "start", pid=9), self.rec(5, 45)])
        self.assertEqual(self.missed(), [])
        self.run_pass([self.rec(6, 48)])
        self.assertEqual(len(self.missed()), 1)
        self.run_pass([self.rec(7, 51)])
        self.assertEqual(len(self.missed()), 1)
        for k in ("missed", "said"):
            B._keys_watch["m"][k] -= B.KEYS_MISSED_SHOW
        self.assertNotIn("keys_missed", B.keys_watch_status("m"))
        self.run_pass([self.rec(8, 54)])
        self.assertEqual(len(self.missed()), 2)
        # an older watch put back: no numbers, nothing said
        B._keys_watch["m"].update(missed=0, said=0)
        self.run_pass([self.rec(9, None, "start", pid=9), self.rec(10)])
        self.assertEqual(len(self.missed()), 2)

    def test_a_time_nobody_read_is_only_logged(self):
        self.run_pass([])
        self.run_pass([self.rec(1, 1)])
        B._keys_watch["m"]["tried"] -= B.KEYS_WATCH_PAUSE + 1
        with patch.object(B, "log") as log:
            self.run_pass([self.rec(5, 500)])
        self.assertIn("records are missing", " ".join(c.args[0] for c in log.call_args_list))
        self.assertEqual(self.missed(), [])

    def test_more_than_one_reading_holds_is_read_on(self):
        self.run_pass([])
        with patch.object(B, "KEYS_WATCH_READ_MAX", 300), patch.object(B, "KEYS_WATCH_ROUNDS", 50):
            self.run_pass([self.rec(i, i) for i in range(1, 30)] + [self.evil(30, 30)])
            self.assertEqual((self.rotations, self.missed()), ([1], []))
            with self.log.open("a") as f:
                f.write("".join(self.rec(i, i) + "\n" for i in range(31, 40)))
            self.rotate(*(self.rec(i, i) for i in range(40, 60)))
            self.run_pass([])
        self.assertEqual((B._keys_watch["m"]["n"], self.missed()), (59, []))

    def test_files_that_change_places_during_a_reading_are_read_again(self):
        self.run_pass([])
        self.run_pass([self.rec(1, 1)])
        real, turns = B._ssh_invoke, []
        def invoke(machine, cmd, **kw):
            if not turns:
                turns.append(1)
                with self.log.open("a") as f:
                    f.write(self.evil(2, 2) + "\n")
                new = self.rec(3, 3)
                cmd = cmd.replace("tail -c", f"mv $f $f.1; echo {shlex.quote(new)} > $f; tail -c", 1)
            return real(machine, cmd, **kw)
        with patch.object(B, "_ssh_invoke", invoke):
            self.run_pass([])
        self.assertEqual((self.rotations, self.missed(), B._keys_watch["m"]["n"]), ([1], [], 3))

    def later(self, sec):
        """As if `sec` had gone by since the last pass, nobody reading."""
        st = B._keys_watch["m"]
        for k in B._KEYS_SEEN:
            st[k] = {p: t - sec for p, t in st[k].items()}
        for k in ("tried", "checked", "read", "alive"):
            st[k] -= sec

    def test_own_records_from_before_a_pause_are_still_known(self):
        me = f"\\Device\\Mup\\127.0.0.1\\aizakey-{ME}\\claude\\.credentials.json"
        own = lambda sec, pid=501: self.rec(sec, k="file", pid=pid, img="C:\\x\\claude.exe", chain=[], path=me)
        mem = lambda sec, pid: self.rec(sec, k="mem", pid=pid, img="C:\\x\\bash.exe", chain=[], target=501, access=16)
        for restart in (False, True):
            for rotated in (False, True):
                with self.subTest(restart=restart, rotated=rotated):
                    B._keys_watch.clear()
                    self.rotations.clear()
                    Path(self.tmp.name, "keys-watch.json").unlink(missing_ok=True)
                    self.log.write_bytes(b"")
                    self.pids = "501 777"
                    self.run_pass([])
                    self.run_pass([self.rec(-3601)])
                    self.later(3600)
                    with self.log.open("a") as f:     # its last records: the file, this watch's reading, the tmux server
                        f.write("".join(x + "\n" for x in (own(-3600), mem(-3599, 900), mem(-3598, 400))))
                    if rotated:
                        self.rotate(self.rec(0))
                    if restart:
                        B._keys_watch_save()
                        B._keys_watch.clear()
                    self.pids = "888"
                    self.run_pass([self.rec(1)])
                    self.assertEqual(self.rotations, [])
                    # its number much later is another process's
                    with patch.object(B, "_keys_seen", side_effect=lambda st, k, n=(): st[k]):
                        B._keys_watch["m"]["legit"] = {501: time.time() - 3600}
                        self.run_pass([own(2)])
                    self.assertEqual(self.rotations, [1])
                    self.run_pass([])
                    self.assertNotIn(501, B._keys_watch["m"]["legit"])      # read past: forgotten

    def test_a_heap_after_a_pause_is_not_a_watch_that_does_not_run(self):
        self.run_pass([])
        self.run_pass([self.rec(0)])
        self.later(10000)
        with patch.object(B, "KEYS_WATCH_READ_MAX", 300), patch.object(B, "KEYS_WATCH_ROUNDS", 2):
            self.run_pass([self.rec(i - 10000) for i in range(40)])
            self.assertEqual((self.events, B.keys_watch_status("m")["keys_watch"]), ([], "idle"))
            B._keys_watch["m"]["catch_up"] -= B.KEYS_WATCH_CATCH_UP      # it does not come to an end
            self.run_pass([])
            self.assertEqual((len(self.events), B.keys_watch_status("m")["keys_watch"]), (1, "none"))
        for _ in range(2):
            self.run_pass([self.rec(0)])
        self.assertEqual((len(self.events), B.keys_watch_status("m")["keys_watch"]), (1, "ok"))

    def key_open(self, pid, sec=0):
        """`pid`, not this user's, opens the key's file."""
        return self.rec(sec, k="file", pid=pid, img="C:\\x\\cat.exe", chain=[],
                        path=f"\\Device\\Mup\\127.0.0.1\\aizakey-{ME}\\claude\\.credentials.json")

    def loop(self):
        """The backend's own round, with no machine in reach."""
        with patch.object(B, "ssh_reachable", return_value=False), \
                patch.object(B.time, "sleep", side_effect=InterruptedError), self.assertRaises(InterruptedError):
            B._keys_loop()

    def interval_over(self, machine="m"):
        B._keys_watch[machine]["rotated"] -= B.KEYS_ROTATE_MIN_INTERVAL + 1

    def test_an_open_soon_after_the_key_was_turned_over_is_made_good_once(self):
        for pid in (91, 92):                    # the same process again, or another one
            for restart in (False, True):
                with self.subTest(pid=pid, restart=restart):
                    B._keys_watch.clear()
                    self.rotations.clear()
                    Path(self.tmp.name, "keys-watch.json").unlink(missing_ok=True)
                    self.log.write_bytes(b"")
                    self.run_pass([])
                    self.run_pass([self.key_open(91, 60)])
                    self.assertEqual(self.rotations, [1])
                    self.run_pass([self.key_open(pid, 60)])
                    self.run_pass([self.key_open(pid, 60)])
                    self.loop()
                    self.assertEqual(self.rotations, [1])           # not before the interval is over
                    if restart:
                        B._keys_watch.clear()
                        self.loop()
                        self.assertEqual(self.rotations, [1])
                    self.events.clear()
                    self.pushes.clear()
                    self.interval_over()
                    # not by a pass: the machine may not answer any more
                    self.loop()
                    self.assertEqual(self.rotations, [1, 1])
                    self.assertEqual((len(self.events), len(self.pushes)), (1, 1))
                    self.assertIn("もう一度", self.events[0][1])
                    self.assertEqual(B.keys_watch_status("m")["keys_alert"]["rotated"], "ok")
                    self.interval_over()
                    self.loop()
                    self.assertEqual(self.rotations, [1, 1])        # once
                    self.assertNotIn("due", B._keys_watch_load()["m"])

    def test_opens_from_before_the_key_was_turned_over_need_no_second_time(self):
        self.run_pass([])
        self.run_pass([self.rec(50), self.key_open(91, 60), self.key_open(91, 60), self.key_open(92, 60)])   # one reading
        self.assertIn("少し前に無効にしたところです。", self.events[-1][1])
        self.assertNotIn("もう一度", self.events[-1][1])
        self.run_pass([self.key_open(91, -600), self.key_open(93, -600)])                     # read late, but old
        self.interval_over()
        self.loop()
        self.assertEqual(self.rotations, [1])

    def test_a_process_that_goes_on_is_answered_once_in_an_interval(self):
        self.run_pass([])
        for n in range(1, 5):
            for _ in range(3):
                self.run_pass([self.key_open(91, 60)])
                self.loop()
            self.assertEqual((len(self.rotations), len(self.pushes)), (n, n))
            self.interval_over()
            self.loop()
            B._keys_watch["m"]["rotated"] = time.time()
            self.rotations[:] = self.rotations[:n + 1]
            self.assertEqual((len(self.rotations), len(self.pushes)), (n + 1, n + 1))

    def test_a_failed_turning_over_is_tried_again_so_many_times(self):
        def fails():
            self.tried += 1
            if self.broken == "raise":
                raise OSError("x")
            return "no answer"
        for self.broken in ("raise", "say"):
            for restart in (False, True):
                with self.subTest(broken=self.broken, restart=restart), patch.object(B, "keys_invalidate", fails):
                    B._keys_watch.clear()
                    Path(self.tmp.name, "keys-watch.json").unlink(missing_ok=True)
                    self.log.write_bytes(b"")
                    self.pushes.clear()
                    self.rotations.clear()
                    self.tried = 0
                    self.run_pass([])
                    self.run_pass([self.rec(50), self.key_open(91, 60)])
                    self.assertEqual((self.tried, len(self.pushes)), (1, 1))        # said, whatever went wrong
                    self.assertIn("無効にできませんでした", self.events[-1][1])
                    self.assertIn("もう一度試します", self.events[-1][1])
                    self.loop()
                    self.assertEqual(self.tried, 1)                                 # the interval holds for these too
                    self.run_pass([self.key_open(93, 60)])                          # another one meanwhile
                    self.assertIn("無効化は、できていません", self.events.pop()[1])
                    self.pushes.pop()
                    for n in range(6):
                        if restart:
                            B._keys_watch.clear()
                            B._keys_watch.update(B._keys_watch_load())
                        self.interval_over()
                        self.loop()
                    self.assertEqual((self.tried, len(self.pushes)), (1 + B.KEYS_ROTATE_RETRIES, 2))
                    self.assertNotIn("もう一度試します", self.events[-1][1])          # the last word
                    # opened again: from the start; this time it goes well at the second try
                    self.run_pass([self.key_open(92, 60)])
                    with patch.object(B, "keys_invalidate", lambda: self.rotations.append(1)):
                        self.interval_over()
                        self.loop()
                        self.interval_over()
                        self.loop()
                    self.assertEqual(self.rotations, [1])
                    self.assertIn("無効にしました", self.events[-1][1])

    def test_what_is_due_is_not_lost_to_another_opens_failure(self):
        self.run_pass([])
        self.run_pass([self.rec(50), self.key_open(91, 60)])
        self.run_pass([self.key_open(91, 60)])
        self.interval_over()
        with patch.object(B, "keys_invalidate", side_effect=OSError("x")):
            self.run_pass([self.key_open(92, 60)])
        self.assertIn("無効にできませんでした: OSError", self.events[-1][1])
        self.interval_over()
        self.loop()
        self.assertEqual(self.rotations, [1, 1])

    def test_a_notify_only_time_makes_nothing_due(self):
        with patch.object(B, "_keys_notify_until", return_value=time.time() + 9):
            self.run_pass([])
            self.run_pass([self.evil(60)])
            self.run_pass([self.evil(60)])
        self.assertNotIn("due", B._keys_watch["m"])

    def test_every_machines_state_is_kept_over_a_restart(self):
        with patch.dict(B.SSH_MACHINES, {"m2": B.SSH_MACHINES["m"]}):
            for m in ("m", "m2"):
                B._keys_watch_pass(m, {"s1"})
            B._keys_watch.clear()
            with patch.object(B, "ssh_reachable", side_effect=lambda m, wait: m == "m"), \
                    patch.object(B, "_keys_check", side_effect=lambda m: B._keys_watch_pass(m, {"s1"})), \
                    patch.object(B.time, "sleep", side_effect=InterruptedError), self.assertRaises(InterruptedError):
                B._keys_loop()
            self.assertEqual(set(B._keys_watch_load()), {"m", "m2"})

    def test_an_answer_cut_off_halfway_is_not_the_end_of_the_log(self):
        self.run_pass([])
        self.run_pass([self.rec(0)])
        self.later(3600)
        read, real = B._keys_watch["m"]["read"], B._ssh_invoke
        calls = []
        def cut(machine, cmd, **kw):
            calls.append(1)
            return real(machine, cmd, **kw) if len(calls) == 1 else subprocess.CompletedProcess(cmd, 255, b"", b"")
        with patch.object(B, "KEYS_WATCH_READ_MAX", 300), patch.object(B, "_ssh_invoke", cut):
            self.run_pass([self.rec(i - 3600) for i in range(20)])
        self.assertEqual(len(calls), 2)
        self.assertEqual(B._keys_watch["m"]["read"], read)
        self.assertEqual((self.events, B.keys_watch_status("m")["keys_watch"]), ([], "idle"))
        self.run_pass([self.rec(1)])
        self.assertGreater(B._keys_watch["m"]["read"], read)

    def test_an_older_log_is_not_read_again_when_the_current_one_was_removed(self):
        self.run_pass([])
        self.run_pass([self.rec(1)])
        self.rotate(self.rec(5), self.rec(6))
        Path(str(self.log) + ".1").write_text(self.rec(1) + "\n" + self.evil(2, pid=95) + "\n")   # long read
        B._keys_watch["m"].update(first=json.loads(self.rec(5))["t"], offset=9999)
        self.log.write_text(self.rec(20) + "\n" + self.evil(21, pid=96) + "\n")                    # made anew
        self.run_pass([])
        self.assertEqual([k[0] for k in B._keys_watch["m"]["alerted"]], [96])
        self.assertEqual(len(self.missed()), 1)
        self.assertEqual(B._keys_watch["m"]["offset"], self.log.stat().st_size)

    def test_one_that_floods_the_watch_is_an_unknown_process(self):
        flood = lambda n, pid=95, img="C:\\Users\\someone\\a.exe", of="file", chain=(): self.rec(
            n, n, "flood", of=of, pid=pid, img=img, chain=list(chain))
        self.run_pass([])
        with patch.object(B, "log") as log:
            self.run_pass([flood(1)])
        self.assertEqual((self.rotations, len(self.pushes), len(self.missed())), ([1], 1, 1))
        self.assertIn("何百回も", self.events[0][1])
        self.assertNotIn("someone", " ".join(c.args[0] for c in log.call_args_list))
        # my own Claude and its server, and Windows' own: told as missing only
        B._keys_watch["m"]["rotated"] = 0
        self.run_pass([flood(2, 501), flood(3, 96, chain=[[777, "bash.exe"]]), flood(4, 400), flood(5, 97, "C:\\x\\MsMpEng.exe")])
        self.assertEqual(self.rotations, [1])
        # notify-only is for the memory
        self.notify_conf({"m": self.span(-60, 86400)})
        self.run_pass([flood(6, 98, of="mem")])
        self.assertEqual(self.rotations, [1])
        self.run_pass([flood(7, 99, of="file")])
        self.assertEqual(self.rotations, [1, 1])

    def test_missing_records_are_said_again_when_no_chat_took_it(self):
        self.run_pass([])
        with patch.object(B, "append_event", side_effect=OSError("gone")):
            self.run_pass([self.rec(1, 1), self.rec(2, 5)])
        self.run_pass([self.rec(3, 9)])
        self.assertEqual(len(self.missed()), 1)

    def test_measuring_that_fails_does_not_stop_the_reading(self):
        self.run_pass([])
        B._keys_watch["m"]["places"] = True
        with patch.object(B, "_keys_measure", side_effect=RuntimeError("x")):
            self.run_pass([self.ev(k="mem", pid=81, img="lsass.exe", chain=[], target=501, access=16), self.evil(1)])
        self.assertEqual(self.rotations, [1])

    def test_steam_does_not_hide_or_excuse_anything_else(self):
        me = f"\\Device\\Mup\\127.0.0.1\\aizakey-{ME}\\claude\\.credentials.json"
        self.run_pass([])
        self.run_pass([self.opened(self.STEAM)])
        # the same process at the key's file, and an unknown one: turned over as ever
        self.run_pass([self.ev(k="file", pid=60, img=self.STEAM["path"], chain=[], path=me, exe=self.STEAM)])
        self.assertEqual(self.rotations, [1])
        B._keys_watch["m"].update(rotated=0, told={})
        self.run_pass([self.opened(self.STEAM, pid=66)])
        self.assertEqual(B.keys_watch_status("m")["keys_alert"]["kind"], "file")    # 設定 keeps the real one
        for exe, kw in (({**self.STEAM, "org": ""}, {}), ({**self.STEAM, "path": "D:\\Steam\\steam.exe"}, {}),
                        (self.STEAM, {"access": 0x1FFFFF}),
                        ({**self.STEAM, "path": self.STEAM["path"].replace("steam.exe", "steamwebhelper.exe")}, {})):
            with self.subTest(exe=exe, **kw):
                self.rotations.clear()
                B._keys_watch["m"].update(rotated=0, alerted={})
                self.run_pass([self.opened(exe, **kw)])
                self.assertEqual(self.rotations, [1])

    def test_a_product_passes_only_with_place_signature_and_nobody_elses_hand(self):
        me = f"\\Device\\Mup\\127.0.0.1\\aizakey-{ME}\\claude\\.credentials.json"
        E, path = self.EDGE, self.EDGE["path"]
        bad = [self.opened(None),                                                   # an older watch, or it could not tell
               self.opened({**E, "org": ""}), self.opened({**E, "org": "Valve Corp."}),
               self.opened({**E, "org": "Microsoft Corporation Ltd"}), self.opened({**E, "org": None}),
               self.opened({**E, "locked": False}), self.opened({**E, "locked": "true"}),
               self.opened({k: v for k, v in E.items() if k != "locked"}),
               self.opened({**E, "path": "C:\\Users\\u\\msedge.exe"}),
               self.opened({**self.DRIVE, "locked": False}),
               self.opened({**self.DRIVE, "path": self.DRIVE["path"].replace("110.0.1.0", "110\\x")}),
               self.opened({**E, "path": "D:" + path[2:]}), self.opened({**E, "path": path + "\n"}),
               self.opened({**E, "path": "C:\\x\\" + path}),
               self.opened({**E, "path": path.replace("msedge.exe", "powershell.exe")}),
               self.opened(E, access=0x430), self.opened(E, access=0x450), self.opened(E, access=0x1FFFFF),
               self.opened(E, access="1040"),
               self.ev(k="mem", pid=64, img="C:\\x\\evil.exe", chain=[[60, path]], target=501, access=0x410,   # its child
                       exe={"path": "C:\\x\\evil.exe", "org": "", "locked": False}),
               self.ev(k="file", pid=60, img=path, chain=[], path=me, exe=E, access=0x410)]   # the key's file
        self.run_pass([])
        for n, line in enumerate(bad):
            with self.subTest(line=line):
                B._keys_watch["m"].update(rotated=0, alerted={})
                self.run_pass([line])
                self.assertEqual(len(self.rotations), n + 1)

    def test_no_watch_is_told_once_per_session(self):
        self.run_pass([])
        self.run_pass([])
        self.run_pass([])
        self.assertEqual(len([e for e in self.events if "見張り" in e[1]]), 1)
        self.assertEqual(B.keys_watch_status("m")["keys_watch"], "none")
        B._keys_ts, saved = (lambda t: B.time.time()), B._keys_ts
        try:
            self.run_pass([self.ev(k="alive")])
        finally:
            B._keys_ts = saved
        self.assertEqual(B.keys_watch_status("m")["keys_watch"], "ok")


class PrivateStateInitializationTest(unittest.TestCase):
    def test_umask_022_creates_state_and_repairs_existing_state_without_changing_home(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        home = root / "home"
        home.mkdir(mode=0o700)
        state = home / ".aiza-state"
        state.mkdir(mode=0o755)
        saved = {n: getattr(B, n) for n in ("HOME", "STATE_DIR", "SANDHOME", "KEYS_ROOT", "MAILBOX")}
        B.HOME, B.STATE_DIR = home, state
        B.SANDHOME, B.KEYS_ROOT, B.MAILBOX = root / "sandhome", root / "share", None
        previous = os.umask(0o022)
        try:
            home_before = stat.S_IMODE(home.stat().st_mode)
            # A prior startup widened only the state directory.
            B._keys_initialize_private_state()
            self.assertEqual(stat.S_IMODE(home.stat().st_mode), home_before)
            self.assertEqual(stat.S_IMODE(state.stat().st_mode), 0o700)

            # Re-open after state was widened; HOME must remain unchanged.
            os.chmod(state, 0o755)
            B._keys_initialize_private_state()
            self.assertEqual(stat.S_IMODE(home.stat().st_mode), home_before)
            self.assertEqual(stat.S_IMODE(state.stat().st_mode), 0o700)

            # A new state directory is created with explicit 0700 despite umask 022.
            shutil.rmtree(state)
            B._keys_initialize_private_state()
            self.assertEqual(stat.S_IMODE(home.stat().st_mode), home_before)
            self.assertEqual(stat.S_IMODE(state.stat().st_mode), 0o700)
        finally:
            os.umask(previous)
            for n, value in saved.items():
                setattr(B, n, value)

    def test_wrong_state_location_is_rejected_before_any_chmod(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        home, elsewhere = root / "home", root / "elsewhere"
        home.mkdir(mode=0o755)
        os.chmod(home, 0o755)  # chmod mode argument is filtered by umask
        elsewhere.mkdir(mode=0o755)
        os.chmod(elsewhere, 0o755)
        saved = {n: getattr(B, n) for n in ("HOME", "STATE_DIR", "SANDHOME", "KEYS_ROOT", "MAILBOX")}
        B.HOME, B.STATE_DIR = home, elsewhere / ".aiza-state"
        B.SANDHOME, B.KEYS_ROOT, B.MAILBOX = root / "sandhome", root / "share", None
        try:
            with self.assertRaisesRegex(OSError, "fixed per-user state path"):
                B._keys_initialize_private_state()
            self.assertEqual(stat.S_IMODE(home.stat().st_mode), 0o755)
            self.assertEqual(stat.S_IMODE(elsewhere.stat().st_mode), 0o755)
        finally:
            for n, value in saved.items():
                setattr(B, n, value)

    def test_exposed_home_disables_keyshare_without_changing_home_or_state(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        home = root / "home"
        home.mkdir(mode=0o755)
        os.chmod(home, 0o755)  # keep the exposed-HOME condition under umask 077 too
        state = home / ".aiza-state"
        state.mkdir(mode=0o755)
        os.chmod(state, 0o755)
        saved = {n: getattr(B, n) for n in ("HOME", "STATE_DIR", "SANDHOME", "KEYS_ROOT", "MAILBOX")}
        B.HOME, B.STATE_DIR = home, state
        B.SANDHOME, B.KEYS_ROOT, B.MAILBOX = root / "sandhome", root / "share", None
        try:
            with self.assertRaisesRegex(OSError, "administrator-protected HOME"):
                B._keys_initialize_private_state()
            with self.assertRaisesRegex(OSError, "private host state"):
                B._keys_private_state_root()
            self.assertEqual(stat.S_IMODE(home.stat().st_mode), 0o755)
            self.assertEqual(stat.S_IMODE(state.stat().st_mode), 0o755)
        finally:
            for n, value in saved.items():
                setattr(B, n, value)


class InvalidateTest(unittest.TestCase):
    """keys_invalidate refreshes a copy and puts the result in one rename:
    the shared directory never shows the past expiry (a running Claude on the
    machine would refresh at the same moment)."""
    def test_refreshed_beside_and_put_in_place(self):
        self.invalidate()

    def test_claudes_refresh_locks_are_held_meanwhile_and_gone_after(self):
        self.invalidate(check="s = os.environ['SHARE']\n"
                              "assert os.path.isdir(s + '/claude/.oauth_refresh.lock')\n"
                              "assert os.path.isdir(s + '/claude.lock')\n"
                              "os.utime(s + '/claude.lock', (1, 1)); time.sleep(.3)\n"
                              "assert os.stat(s + '/claude.lock').st_mtime > 1\n")   # kept fresh

    def test_a_dead_claudes_lock_is_taken_over_a_live_ones_not(self):
        def dead(share):
            for p in (share / "claude.lock", share / "claude" / ".oauth_refresh.lock"):
                p.mkdir()
                os.utime(p, (1, 1))
        held = ("s = os.environ['SHARE']\n"
                "assert os.stat(s + '/claude.lock').st_mtime > 1\n")
        with patch.object(B, "KEYS_CLAUDE_LOCK_LOOK", .05):
            self.invalidate(before=dead, check=held)
            # old by its time but touched while looked at (the machine's clock is behind)
            stop = threading.Event()
            def touched(share):
                p = share / "claude.lock"
                p.mkdir()
                os.utime(p, (1, 1))
                def beat(n=1):
                    while not stop.wait(.01):
                        n += 1
                        os.utime(p, (n, n))
                threading.Thread(target=beat, daemon=True).start()
                self.addCleanup(stop.set)
            self.invalidate(before=touched, left=["claude", "claude.lock"], done=stop.set)

    def test_a_lock_that_stays_does_not_stop_it(self):
        self.invalidate(before=lambda share: (share / "claude.lock").mkdir(), left=["claude", "claude.lock"])

    def test_a_login_made_meanwhile_stays(self):
        self.invalidate(check="p2 = os.environ['SHARE'] + '/claude/.credentials.json'\n"
                              "json.dump({'claudeAiOauth': {'refreshToken': 'login'}}, open(p2, 'w'))\n", token="login")

    def test_an_emptied_file_is_filled(self):
        self.invalidate(check="p2 = os.environ['SHARE'] + '/claude/.credentials.json'\n"
                              "json.dump({'claudeAiOauth': {'refreshToken': ''}}, open(p2, 'w'))\n")

    def invalidate(self, check="", before=None, left=("claude",), token="new", done=lambda: None):
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        keys_root = root / "samba-share-root"
        home = root / "host-home"
        home.mkdir(mode=0o700)
        state = home / ".aiza-state"
        state.mkdir(mode=0o755)
        keys = keys_root / ME / "claude"
        keys.mkdir(parents=True)
        cred = keys / ".credentials.json"
        cred.write_text(json.dumps({"claudeAiOauth": {"refreshToken": "old", "expiresAt": int(time.time() * 1000) + 3600_000}}))
        cred.chmod(0o600)
        if before:
            before(keys_root / ME)
        fake = root / "claude"
        fake.write_text("#!" + sys.executable + "\n"
                        "import json, os, sys, time\n"
                        "p = os.path.join(os.environ['CLAUDE_CONFIG_DIR'], '.credentials.json')\n"
                        "d = json.load(open(p)); o = d['claudeAiOauth']\n"
                        "assert o['expiresAt'] < time.time() * 1000\n"
                        "assert os.environ['CLAUDE_CONFIG_DIR'] != sys.argv[0]\n"
                        + check +
                        "o['refreshToken'] = 'new'; o['expiresAt'] = int(time.time() * 1000) + 8 * 3600_000\n"
                        "json.dump(d, open(p, 'w'))\n")
        fake.chmod(0o755)
        saved = {n: getattr(B, n) for n in ("KEYS_ROOT", "HOME", "STATE_DIR", "HOST_CLAUDE_BIN")}
        B.KEYS_ROOT, B.HOME, B.STATE_DIR, B.HOST_CLAUDE_BIN = keys_root, home, state, str(fake)
        try:
            B._keys_initialize_private_state()
            with patch.object(B, "KEYS_CLAUDE_LOCK_WAIT", .6), patch.object(B, "KEYS_CLAUDE_LOCK_BEAT", .05), \
                    patch.dict(os.environ, {"SHARE": str(keys_root / ME)}):
                self.assertIsNone(B.keys_invalidate())
            done()
            time.sleep(.03)
        finally:
            for n, v in saved.items():
                setattr(B, n, v)
        o = json.loads(cred.read_text())["claudeAiOauth"]
        self.assertEqual(o["refreshToken"], token)
        self.assertEqual(sorted(p.name for p in keys.iterdir()), [".credentials.json"])   # nothing else written there
        self.assertEqual(sorted(p.name for p in (keys_root / ME).iterdir()), list(left))
        self.assertEqual(sorted(p.name for p in state.iterdir()), [".aiza-key-write-staging", "keys-write-locks"])
        self.assertEqual(stat.S_IMODE(cred.stat().st_mode), 0o600)
        tmp.cleanup()


class StrayForwardTest(unittest.TestCase):
    def test_forwards_left_by_an_earlier_backend_are_ended(self):
        import sys, time
        saved = B.SSH_MACHINES
        B.SSH_MACHINES = {"m": {"keyshare": True}, "n": {"keyshare": True}}
        try:
            def fake(host):   # looks like `ssh -N ... -R <spec> <host>` in /proc
                return subprocess.Popen(["ssh", "-c", "import time; time.sleep(30)", "-N", "-R",
                                         B._keys_forward_spec("m"), host], executable=sys.executable)
            mine, other, kept = fake("m"), fake("n"), fake("m")
            time.sleep(0.3)
            B._keys_kill_strays("m", keep=kept.pid)
            self.assertIsNotNone(mine.wait(5))
            time.sleep(0.2)
            self.assertIsNone(other.poll())        # another machine's
            self.assertIsNone(kept.poll())         # the one being kept
        finally:
            B.SSH_MACHINES = saved
            for p in (mine, other, kept):
                p.kill()
                p.wait()



class AccountShapeTest(unittest.TestCase):
    """設定's notice (U1): only where the login sits in a shared account."""
    def test_shapes(self):
        saved = B.SSH_MACHINES
        try:
            B.SSH_MACHINES = {
                "w": {"tmux": "/c/msys64/usr/bin/tmux.exe"},
                "l": {"tmux": "/usr/bin/tmux"},
                "k": {"tmux": "/c/x/tmux.exe", "keyshare": True},
                "k-desktop": {"tmux": "/c/x/tmux.exe", "ssh_host": "k", "tmux_socket": "d"},
                "k2": {"tmux": "/c/x/tmux.exe", "keyshare": True},
            }
            self.assertEqual(B.ssh_account_shape("w"), "windows")
            self.assertEqual(B.ssh_account_shape("l"), "linux")
            self.assertIsNone(B.ssh_account_shape("k"))            # its -desktop on the host too (keyshare_desktop)
            self.assertIsNone(B.ssh_account_shape("k2"))           # keys on the host, no -desktop
        finally:
            B.SSH_MACHINES = saved

if __name__ == "__main__":
    unittest.main()
