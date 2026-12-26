"""A Linux machine entered as the user's own account (the deployment notes
accounts): "per_user" in ssh_machines.json and a Host block for it in the
user's ~/.aiza-ssh/config. Played as in test_ssh_claude_per_user (the
machine's $HOME is a throwaway directory, its commands run in a local bash).
Checked:
  - ssh uses the user's own config for that machine only, and only when the
    user has one (else the shared account, as before);
  - no CLAUDE_CONFIG_DIR: Claude's own ~/.claude and ~/.claude.json there
    are the user's; the first-start flags go into those;
  - the conversations are that ~/.claude's, not marked shared, and there is
    no shared list (another account's);
  - 設定's status and logout run without CLAUDE_CONFIG_DIR.

    python3 -m unittest discover -s tests -v
"""
import hashlib
import json
import os
import re
import shlex
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from test_shared_search import B
import test_ssh_claude_per_user as P

CONV = P.CONV


class OwnAccountTest(unittest.TestCase):
    def setUp(self):
        self.p = P.PerUserTest("test_a_session_from_before_keeps_the_shared_directory")
        self.p.setUp()
        self.cfg_tmp = tempfile.TemporaryDirectory()
        self.cfg = Path(self.cfg_tmp.name) / "config"
        self.cfg.write_text("Host m\n    User aiza-me\n    IdentityFile /x/id\n\nHost *\nInclude /opt/aiza-ssh/config\n")
        self.saved = {n: getattr(B, n) for n in ("SSH_MACHINES", "SSH_USER_CONFIG_PATH")}
        B.SSH_MACHINES = {"m": {**B.SSH_MACHINES["m"], "per_user": True}, "w": {"claude": "/c/x/claude.exe"}}
        B.SSH_USER_CONFIG_PATH = self.cfg

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        self.p.tearDown()
        self.cfg_tmp.cleanup()

    def test_own_config_for_that_machine_only(self):
        self.assertTrue(B.ssh_per_user("m"))
        self.assertEqual(B._ssh_config("m"), str(self.cfg))
        self.assertFalse(B.ssh_per_user("w"))                  # not marked per_user
        self.assertEqual(B._ssh_config("w"), B.SSH_CONFIG_PATH)
        self.cfg.unlink()                                      # no account yet: the shared one
        self.assertFalse(B.ssh_per_user("m"))
        self.assertEqual(B._ssh_config("m"), B.SSH_CONFIG_PATH)

    def test_the_login_enters_the_own_account(self):
        # 2026-12-25: it alone still named the shared config, and "Login failed" came with no address
        for machine, cfg in (("m", str(self.cfg)), ("w", B.SSH_CONFIG_PATH)):
            argv, _, _ = B.login_pty_argv({"location": f"ssh:{machine}", "command": ["claude", "auth", "login"]})
            self.assertEqual(argv[argv.index("-F") + 1], cfg)

    def test_panes_use_claudes_own_places(self):
        home = self.p.home
        (home / ".claude" / ".credentials.json").write_text("{}")
        for preset in ("claude-tui-m", "shell-m"):
            meta = B.create_session(preset, "x")
            args = self.p.respawned()
            self.assertFalse([a for a in args if a.startswith("CLAUDE_CONFIG_DIR=")], preset)
            self.assertNotIn("ssh_claude_dir", meta)
            self.assertEqual(B.ssh_session_claude_base(meta), ".claude")
        self.assertTrue(json.loads((home / ".claude" / "settings.json").read_text())["skipDangerousModePermissionPrompt"])
        self.assertTrue(json.loads((home / ".claude.json").read_text())["hasCompletedOnboarding"])
        self.assertFalse((home / P.OWN).exists())

    def test_conversations_are_the_accounts_own(self):
        self.p.put(".claude", CONV, "mine")
        got = B.list_ssh_claude_conversations("m", "/c/w")
        self.assertEqual([(c["id"], c["summary"], c.get("shared")) for c in got], [(CONV, "mine", None)])

    def test_status_and_logout_without_config_dir(self):
        try:
            B.claude_auth_logout_ssh("m")
        except RuntimeError:
            pass
        self.assertFalse(self.p.cmds[-1].startswith("CLAUDE_CONFIG_DIR"), self.p.cmds[-1])
        self.assertTrue(self.p.cmds[-1].endswith(" auth logout"))


class KeyshareSshTest(unittest.TestCase):
    def setUp(self):
        # the backend refuses a group-writable SSH config: the fixtures must not depend on the runner's umask
        # (a umask of 002 made every file here "unsafe" and no connection was ever tried)
        self.addCleanup(os.umask, os.umask(0o022))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "host-home"
        self.home.mkdir(mode=0o700)
        self.state = self.home / ".aiza-state"
        self.config = self.root / "config"
        self.key = self.root / "id_ed25519"
        self.key.touch()
        self.admin_config = self.root / "admin-config"
        self.admin_config.write_text("Host gpubox\n")
        self.admin_known_hosts = self.root / "admin-known-hosts"
        self.admin_known_hosts.write_text("synthetic admin trust root\n")
        self.personal_known_hosts = self.root / "personal-known-hosts"
        self.personal_known_hosts.write_text("synthetic personal trust root\n")
        self.shared = self.root / "shared"
        self.shared.write_text("Host *\nUser shared\nIdentityFile /fixture/shared-key\n")
        self.personal = f"aiza-{B.getpass.getuser()}"
        self.user = self.personal
        self.uid = "1234"
        self.account_uid = self.uid
        self.connections = []
        self.real_cutover_receipt = B._keys_ssh_cutover_receipt
        self.real_cutover_state = B._keys_ssh_cutover_state
        self.write_config()
        self.id = self.root / "id"
        self.id.write_text(
            '#!/bin/sh\ncase "$1:$#" in\n'
            '  -un:1) printf "%s\\n" "$FIXTURE_USER";;\n'
            '  -u:1) printf "%s\\n" "$FIXTURE_UID";;\n'
            '  -u:2) printf "%s\\n" "$FIXTURE_ACCOUNT_UID";;\n'
            '  *) exit 1;;\nesac\n')
        self.id.chmod(0o700)
        real_ssh = B._ssh_subprocess_run

        def ssh(argv, timeout, **kw):
            if "-G" in argv:
                return real_ssh(argv, timeout, **kw)  # local config expansion only
            self.connections.append(argv)
            command = argv[-1].replace("/usr/bin/id", shlex.quote(str(self.id)))
            env = {**os.environ, "FIXTURE_USER": self.user, "FIXTURE_UID": self.uid,
                   "FIXTURE_ACCOUNT_UID": self.account_uid}
            return subprocess.run(["sh", "-c", command], capture_output=True, timeout=timeout,
                                  text=kw.get("text", False), env=env, input=kw.get("input"), cwd=self.root)

        stubs = patch.multiple(B, SSH_USER_CONFIG_PATH=self.config, _KEYS_PROCESS_GROUP_WAIT=0.05, SSH_CONFIG_PATH=self.admin_config,
                               _keys_ssh_identities={}, _keys_ssh_target_mismatches=set(),
                               _keys_ssh_blocked_machines=set(), _keys_mounts={}, HOME=self.home,
                               STATE_DIR=self.state,
                               _keys_ssh_cutover_state=lambda *args: "attested",
                               _keys_ssh_cutover_receipt=lambda machine, fingerprint=None: {
                                   "version": 2, "protocol_generation": B.KEYSHARE_CUTOVER_GENERATION,
                                   "machine": machine, "local_uid": os.getuid(),
                                   "remote_uid": int(self.account_uid),
                                   "trust_generation": fingerprint or B._keys_ssh_options(machine)[-1],
                                   "legacy_processes_absent": True,
                                   "retired_muxes": [],
                               },
                               SSH_MACHINES={"m": {"per_user": True, "keyshare": True},
                                             "alias": {"ssh_host": "m", "tmux_socket": "other"}},
                               _ssh_subprocess_run=ssh, ssh_control_path=lambda live=False: "none",
                               _keys_admin_names=lambda host=None: ("gpubox", "opsuser", ("opsuser", "jumpuser")),
                               _keys_admin_ssh_config=lambda host=None: {
                                   "user": "opsuser", "hostname": "fixture.invalid", "port": "22",
                                   "hostkeyalias": "admin-target", "userknownhostsfile": str(self.admin_known_hosts),
                                   "target_known_hosts": str(self.admin_known_hosts),
                                   "globalknownhostsfile": "none", "proxyjump": "jump",
                                   "trust_generation": "admin-trust-generation-1",
                                   "jump": {"user": "opsuser", "hostname": "jump.fixture.invalid", "port": "22",
                                            "identityfile": "/fixture/admin-key", "hostkeyalias": "admin-jump",
                                            "knownhosts_snapshot": str(self.admin_known_hosts)},
                               })
        stubs.start()
        self.addCleanup(stubs.stop)
        B._keys_initialize_private_state()

    def write_config(self, user=None, hostname="fixture.invalid"):
        self.config.write_text(
            f"Host m\nUser {user or self.personal}\nHostName {hostname}\nIdentityFile {self.key}\n"
            f"HostKeyAlias personal-target\nUserKnownHostsFile {self.personal_known_hosts}\n"
            f"ProxyJump jump\nHost *\nInclude {self.shared}\n")

    def test_admin_host_key_checking_accepts_only_strict_yes_spellings(self):
        for value in ("yes", "true"):
            with self.subTest(value=value):
                self.assertTrue(B._keys_ssh_strict_host_checking(value))
        for value in ("accept-new", "no", "ask", "false", ""):
            with self.subTest(value=value):
                self.assertFalse(B._keys_ssh_strict_host_checking(value))

    def test_personal_endpoint_and_key_are_pinned_before_any_payload(self):
        r = B._ssh_invoke("m", "printf marker")
        self.assertEqual((r.returncode, r.stdout), (0, "marker"))
        self.assertEqual(len(self.connections), 1)
        self.assertIn("ControlPath=none", self.connections[0])
        self.assertIn("ControlMaster=no", self.connections[0])  # first UID verification is never muxed
        for argv in self.connections:
            self.assertEqual(argv[argv.index("-l") + 1], self.personal)
            self.assertEqual([argv[i + 1] for i, arg in enumerate(argv) if arg == "-i"], [str(self.key)])
            self.assertIn("HostName=fixture.invalid", argv)
            self.assertIn("StrictHostKeyChecking=yes", argv)
            self.assertIn("HostKeyAlias=admin-target", argv)
            self.assertIn(f"UserKnownHostsFile={self.admin_known_hosts}", argv)
            self.assertNotIn(f"UserKnownHostsFile={self.personal_known_hosts}", argv)
            jump = next(arg for arg in argv if "ProxyCommand=ssh -F /dev/null" in arg)
            self.assertIn("HostKeyAlias=admin-jump", jump)
            self.assertIn(f"UserKnownHostsFile={self.admin_known_hosts}", jump)
            self.assertIn("ControlPath=none", jump)
            self.assertNotIn(str(self.admin_config), jump)
        mount = B._keys_ssh_argv("m", "exec sshfs", 10, mount=True)
        self.assertIn("ControlPath=none", mount)
        self.assertIn('[ "$aiza_uid" = 1234 ]', mount[-1])
        self.assertTrue(mount[-1].endswith("exec sshfs"))

    def test_configuration_loss_and_retargeting_do_not_make_a_connection(self):
        self.assertEqual(B._ssh_invoke("m", "true").returncode, 0)
        count = len(self.connections)
        self.write_config(hostname="changed.invalid")
        self.assertNotEqual(B._ssh_invoke("m", "true").returncode, 0)
        self.write_config(user="shared")
        self.assertNotEqual(B._ssh_invoke("m", "true").returncode, 0)
        self.config.unlink()
        self.assertTrue(B.keyshare_machine("m"))
        self.assertNotEqual(B._ssh_invoke("m", "true").returncode, 0)
        self.assertNotEqual(B._ssh_invoke("alias", "true").returncode, 0)
        self.assertEqual(len(self.connections), count)

    def test_personal_known_hosts_replacement_cannot_change_admin_trust(self):
        before = B._keys_ssh_argv("m", "true", 10)
        self.personal_known_hosts.write_text("replacement key for the same personal alias\n")
        after = B._keys_ssh_argv("m", "true", 10)
        for argv in (before, after):
            self.assertIn("HostKeyAlias=admin-target", argv)
            self.assertIn(f"UserKnownHostsFile={self.admin_known_hosts}", argv)
            self.assertNotIn(f"UserKnownHostsFile={self.personal_known_hosts}", argv)
            self.assertTrue(any("ProxyCommand=ssh -F /dev/null" in arg and "ControlPath=none" in arg for arg in argv))

    def test_replacing_the_personal_config_stops_new_commands_even_with_identical_contents(self):
        self.assertEqual(B._ssh_invoke("m", "true").returncode, 0)
        replacement_config = self.config.with_suffix(".replacement")
        replacement_config.write_bytes(self.config.read_bytes())
        replacement_config.replace(self.config)
        self.assertNotEqual(B._ssh_invoke("m", "true").returncode, 0)
        with patch.object(B, "_keys_ssh_identities", {}):
            self.assertNotEqual(B._ssh_invoke("m", "true").returncode, 0)
        self.assertEqual(len(self.connections), 1)

    def test_shared_login_and_changed_remote_uid_never_run_payload(self):
        self.user = "shared"
        self.assertNotEqual(B._ssh_invoke("m", "printf marker").returncode, 0)
        self.assertEqual(len(self.connections), 1)  # remote identity guard rejects the changed account
        self.user = self.personal
        self.assertEqual(B._ssh_invoke("m", "true").returncode, 0)
        for index, (uid, account_uid) in enumerate((("1235", "1234"), ("1235", "1235"))):
            self.uid, self.account_uid = uid, account_uid
            r = B._ssh_invoke("m", "printf marker")
            self.assertEqual(r.stdout, "")
            self.assertNotEqual(r.returncode, 0)
            if index == 0:
                self.assertEqual(r.returncode, 126)
                self.assertIn("AIZA_KEYSHARE_TARGET_MISMATCH", r.stderr)
        with patch.object(B, "_keys_ssh_identities", {}):
            count = len(self.connections)
            r = B._ssh_invoke("m", "printf marker")
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(r.stdout, "")
            self.assertEqual(len(self.connections), count)  # latched mismatch blocks before another connection

    def test_mount_is_disconnected_locally_if_the_personal_config_disappears(self):
        self.config.unlink()
        with (patch.object(B, "_keys_mounts", {"m": {}}),
              patch.object(B, "_keys_linux_close_locked") as close,
              patch.object(B, "_keys_linux_live") as live):
            B.keys_linux_check("m")
        close.assert_called_once_with("m", detach=False)
        live.assert_not_called()
        self.assertEqual(self.connections, [])

    def test_command_uid_mismatch_latches_and_closes_sftp_without_session_metadata(self):
        self.assertEqual(B._ssh_invoke("m", "true").returncode, 0)
        self.uid = "1235"
        mismatch = B._ssh_invoke("m", "printf SHOULD_NOT_RUN")
        self.assertEqual((mismatch.returncode, mismatch.stdout), (126, ""))
        self.assertIn("AIZA_KEYSHARE_TARGET_MISMATCH", mismatch.stderr)
        with (patch.object(B, "_keys_mounts", {"m": {}}),
              patch.object(B, "_keys_idle_since", {"m": 1}),
              patch.object(B, "_keys_ssh_target") as target,
              patch.object(B, "_keys_linux_live") as live,
              patch.object(B, "_keys_linux_close_locked") as close):
            B.keys_linux_check("m")
        close.assert_called_once_with("m", detach=False)
        target.assert_not_called()
        live.assert_not_called()
        self.assertNotIn("m", B._keys_ssh_target_mismatches)

    def test_sftp_mount_is_bound_to_its_verification_generation(self):
        target = ([], "m", "user", ((1, 2, 3), "new-generation"), "1234")
        with (patch.object(B, "_keys_mounts", {"m": {"trust_generation": "old-generation"}}),
              patch.object(B, "_keys_ssh_target", return_value=target),
              patch.object(B, "_keys_linux_close_locked") as close,
              patch.object(B, "_keys_linux_live") as live):
            B.keys_linux_check("m")
        close.assert_called_once_with("m", detach=False)
        live.assert_not_called()

    def test_uid_mismatch_arriving_during_no_session_scan_closes_sftp(self):
        def scan(_machine):
            B._keys_ssh_target_mismatches.add("m")
            return False

        with (patch.object(B, "_keys_mounts", {"m": {}}),
              patch.object(B, "_keys_ssh_target"),
              patch.object(B, "_keys_linux_live", side_effect=scan),
              patch.object(B, "_keys_linux_close_locked") as close):
            B.keys_linux_check("m")
        close.assert_called_once_with("m", detach=False)
        self.assertNotIn("m", B._keys_ssh_target_mismatches)

    def test_uid_mismatch_is_not_an_unknown_tmux_query_and_closes_sftp(self):
        mismatch = subprocess.CompletedProcess([], 126, "", "AIZA_KEYSHARE_TARGET_MISMATCH\n")
        with (patch.object(B, "SSH_MACHINES", {"m": {"tmux": "tmux"}}),
              patch.object(B, "_ssh_run", return_value=mismatch)):
            with self.assertRaises(B.KeyshareTargetMismatch):
                B._keys_linux_live("m", old=True)
        with (patch.object(B, "_keys_mounts", {"m": {}}),
              patch.object(B, "_keys_ssh_target"),
              patch.object(B, "_keys_linux_live", side_effect=B.KeyshareTargetMismatch("changed")),
              patch.object(B, "_keys_linux_close_locked") as close):
            B.keys_linux_check("m")
        close.assert_called_once_with("m", detach=False)

    def test_admin_trust_generation_changes_identity_and_mux_namespace(self):
        first = B._keys_ssh_options("m")[4]
        admin = B._keys_admin_ssh_config()
        with (patch.object(B, "_keys_admin_ssh_config", return_value={
                    **admin, "trust_generation": "admin-trust-generation-2"}),
              patch.object(B, "ssh_control_path", return_value=str(self.root / "mux" / "base"))):
            second = B._keys_ssh_options("m")[4]
            first_path = B._keys_ssh_mux_path("m", first)
            second_path = B._keys_ssh_mux_path("m", second)
        self.assertNotEqual(first, second)
        self.assertNotEqual(first_path, second_path)
        argv = B._keys_ssh_argv("m", "true", 10)
        self.assertTrue(any("ProxyCommand=ssh -F /dev/null" in arg for arg in argv))
        self.assertIn("ControlPath=none", argv)

    def test_admin_trust_change_refuses_old_identity_and_closes_its_mux(self):
        self.assertEqual(B._ssh_invoke("m", "true").returncode, 0)
        admin = B._keys_admin_ssh_config()
        with (patch.object(B, "_keys_admin_ssh_config", return_value={
                    **admin, "trust_generation": "changed-known-hosts-generation"}),
              patch.object(B, "_keys_ssh_close_muxes", return_value=True) as close):
            with self.assertRaisesRegex(OSError, "trust generation changed"):
                B._keys_ssh_target("m")
        close.assert_called_once_with("m")
        self.assertIn("m", B._keys_ssh_target_mismatches)

    def test_admin_trust_change_closes_a_live_sftp_before_returning(self):
        self.assertEqual(B._ssh_invoke("m", "true").returncode, 0)
        admin = B._keys_admin_ssh_config()
        with (patch.object(B, "_keys_admin_ssh_config", return_value={
                    **admin, "trust_generation": "rotated-admin-known-hosts"}),
              patch.object(B, "_keys_mounts", {"m": {}}),
              patch.object(B, "_keys_ssh_close_muxes", return_value=True),
              patch.object(B, "_keys_linux_close_locked") as close,
              patch.object(B, "_keys_linux_live") as live):
            B.keys_linux_check("m")
        close.assert_called_once_with("m", detach=False)
        live.assert_not_called()

    def test_trust_resolution_failure_closes_mux_and_latches_sftp_cleanup(self):
        self.assertEqual(B._ssh_invoke("m", "true").returncode, 0)
        with (patch.object(B, "_keys_admin_ssh_config", side_effect=OSError("trust resolution timed out")),
              patch.object(B, "_keys_ssh_close_muxes", return_value=True) as close):
            with self.assertRaisesRegex(OSError, "trust resolution timed out"):
                B._keys_ssh_target("m")
        close.assert_called_once_with("m")
        self.assertIn("m", B._keys_ssh_target_mismatches)

    def test_admin_parse_exception_invalidates_only_target_sftp_mux_and_latch(self):
        class Proc:
            def __init__(self):
                self.stopped = False
            def poll(self): return None if not self.stopped else 0
            def terminate(self): self.stopped = True
            def wait(self, timeout=None): return 0
            def kill(self): self.stopped = True

        target = {"ssh": Proc(), "sftp": Proc(), "path": "/run/user/1234/m", "source": "target:/k"}
        other = {"ssh": Proc(), "sftp": Proc(), "path": "/run/user/1235/m", "source": "other:/k"}
        plain = {"ssh": Proc(), "sftp": Proc(), "path": "/run/user/1236/m", "source": "plain:/k"}
        mounts = {"m": target, "other": other, "plain": plain}
        machines = {"m": {"keyshare": True, "per_user": True},
                    "other": {"keyshare": True, "per_user": True}, "plain": {"per_user": True}}
        def close_target(machine, *, detach=True):
            if machine == "m":
                target["ssh"].terminate()
                target["sftp"].terminate()
                mounts.pop(machine, None)
                return True
            return True
        with (patch.object(B, "SSH_MACHINES", machines), patch.object(B, "_keys_mounts", mounts),
              patch.object(B, "_keys_idle_since", {"m": 1, "other": 2, "plain": 3}),
              patch.object(B, "_keys_admin_ssh_config", side_effect=ValueError("malformed admin stanza")),
              patch.object(B, "_keys_ssh_close_muxes", return_value=True) as close_mux,
              patch.object(B, "_keys_linux_close_locked", side_effect=close_target)):
            with self.assertRaisesRegex(OSError, "trust could not be resolved"):
                B._keys_ssh_target("m")
            self.assertIn("m", B._keys_ssh_target_mismatches)
            self.assertNotIn("m", mounts)
            self.assertIs(mounts["other"], other)
            self.assertIs(mounts["plain"], plain)
            self.assertTrue(target["ssh"].stopped)
            self.assertFalse(other["ssh"].stopped)
            self.assertFalse(plain["ssh"].stopped)
            close_mux.assert_called_once_with("m")

    def test_remote_uid_mismatch_revokes_only_target_sftp_and_mux(self):
        class Proc:
            def __init__(self): self.stopped = False
            def poll(self): return None if not self.stopped else 0
            def terminate(self): self.stopped = True
            def wait(self, timeout=None): return 0
            def kill(self): self.stopped = True

        target = {"ssh": Proc(), "sftp": Proc(), "path": "/run/user/1234/m", "source": "target:/k"}
        other = {"ssh": Proc(), "sftp": Proc(), "path": "/run/user/1235/m", "source": "other:/k"}
        mounts = {"m": target, "other": other}
        machines = {"m": {"keyshare": True, "per_user": True},
                    "other": {"keyshare": True, "per_user": True}}
        def close_target(machine, *, detach=True):
            if machine == "m":
                target["ssh"].terminate()
                target["sftp"].terminate()
                mounts.pop(machine, None)
                return True
            return True
        mismatch = subprocess.CompletedProcess([], 126, "", "AIZA_KEYSHARE_TARGET_MISMATCH\n")
        with (patch.object(B, "SSH_MACHINES", machines), patch.object(B, "_keys_mounts", mounts),
              patch.object(B, "_keys_idle_since", {"m": 1, "other": 2}),
              patch.object(B, "_keys_ssh_close_muxes", return_value=True) as close_mux,
              patch.object(B, "_keys_linux_close_locked", side_effect=close_target)):
            B._keys_ssh_note_target_mismatch("m", mismatch)
            self.assertNotIn("m", mounts)
            self.assertIs(mounts["other"], other)
            self.assertTrue(target["ssh"].stopped)
            self.assertFalse(other["ssh"].stopped)
            close_mux.assert_called_once_with("m")

    def test_admin_trust_validation_failure_uses_target_only_invalidation(self):
        class Proc:
            def __init__(self): self.stopped = False
            def poll(self): return None if not self.stopped else 0
            def terminate(self): self.stopped = True
            def wait(self, timeout=None): return 0
            def kill(self): self.stopped = True

        target = {"ssh": Proc(), "sftp": Proc(), "path": "/run/user/1234/m", "source": "target:/k"}
        other = {"ssh": Proc(), "sftp": Proc(), "path": "/run/user/1235/m", "source": "other:/k"}
        mounts = {"m": target, "other": other}
        def close_target(machine, *, detach=True):
            if machine == "m":
                target["ssh"].terminate()
                target["sftp"].terminate()
                mounts.pop(machine, None)
                return True
            return True
        with (patch.object(B, "_keys_mounts", mounts),
              patch.object(B, "_keys_idle_since", {"m": 1, "other": 2}),
              patch.object(B, "_keys_ssh_options", side_effect=OSError("unpinned trust root")),
              patch.object(B, "_keys_ssh_close_muxes", return_value=True) as close_mux,
              patch.object(B, "_keys_linux_close_locked", side_effect=close_target)):
            with self.assertRaisesRegex(OSError, "unpinned trust root"):
                B._keys_ssh_target("m")
            self.assertNotIn("m", mounts)
            self.assertIs(mounts["other"], other)
            self.assertTrue(target["sftp"].stopped)
            self.assertFalse(other["sftp"].stopped)
            close_mux.assert_called_once_with("m")

    def test_mux_cleanup_records_only_this_machine_and_never_sends_exit(self):
        directory = self.root / "mux"
        directory.mkdir(mode=0o700)
        base = directory / "base"
        matching = directory / ("keys-" + __import__("hashlib").sha256(b"m").hexdigest()[:12] + "-" + "a" * 24)
        other = directory / ("keys-" + __import__("hashlib").sha256(b"other").hexdigest()[:12] + "-" + "b" * 24)
        sockets = []
        for path in (matching, other):
            sock = socket.socket(socket.AF_UNIX)
            sock.bind(str(path))
            sockets.append(sock)
        calls = []
        try:
            with (patch.object(B, "ssh_control_path", return_value=str(base)),
                  patch.object(B, "_ssh_subprocess_run", side_effect=lambda *a, **k: calls.append(a))):
                self.assertFalse(B._keys_ssh_close_muxes("m"))
            self.assertEqual(calls, [])
            self.assertTrue(matching.exists())
            self.assertTrue(other.exists())
            _, pending_file, pending = B._keys_mux_pending_load(
                "m", re.compile(r"keys-" + __import__("hashlib").sha256(b"m").hexdigest()[:12] + r"-[0-9a-f]{24}\Z"))
            self.assertEqual(set(pending), {matching.name})
            self.assertEqual(pending[matching.name]["ctime_ns"], B._keys_mux_path_identity(matching)[2])
            self.assertTrue(pending_file.exists())
        finally:
            for sock in sockets:
                sock.close()
            for path in (matching, other):
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass

    def test_mux_requires_exact_admin_retirement_receipt(self):
        import hashlib
        directory = self.root / "mux-pending"
        directory.mkdir(mode=0o700)
        base = directory / "base"
        matching = directory / ("keys-" + hashlib.sha256(b"m").hexdigest()[:12] + "-" + "c" * 24)
        other = directory / ("keys-" + hashlib.sha256(b"other").hexdigest()[:12] + "-" + "d" * 24)
        sockets = []
        for path in (matching, other):
            sock = socket.socket(socket.AF_UNIX)
            sock.bind(str(path))
            sockets.append(sock)
        calls = []
        try:
            with (patch.object(B, "ssh_control_path", return_value=str(base)),
                  patch.object(B, "_ssh_subprocess_run", side_effect=lambda *a, **k: calls.append(a))):
                self.assertFalse(B._keys_ssh_close_muxes("m"))
                _, pending_file, pending = B._keys_mux_pending_load(
                    "m", re.compile(r"keys-" + hashlib.sha256(b"m").hexdigest()[:12] + r"-[0-9a-f]{24}\Z"))
                self.assertIn(matching.name, pending)
                old_identity = B._keys_mux_path_identity(matching)
                self.assertFalse(B._keys_ssh_close_muxes("m"))  # same socket remains pending
                self.assertEqual(calls, [])
                matching.unlink()
                receipt = {"version": 2, "protocol_generation": B.KEYSHARE_CUTOVER_GENERATION,
                           "machine": "m", "local_uid": os.getuid(), "remote_uid": 1234,
                           "trust_generation": "same-trust-generation", "legacy_processes_absent": True,
                           "retired_muxes": [{"name": matching.name, "dev": old_identity[0],
                                              "ino": old_identity[1], "ctime_ns": old_identity[2]}]}
                wrong_receipt = {**receipt, "retired_muxes": [{**receipt["retired_muxes"][0],
                                                                  "ctime_ns": old_identity[2] + 1}]}
                with patch.object(B, "_keys_ssh_cutover_receipt", return_value=wrong_receipt):
                    self.assertFalse(B._keys_ssh_close_muxes("m"))
                with patch.object(B, "_keys_ssh_cutover_receipt", return_value=receipt):
                    self.assertTrue(B._keys_ssh_close_muxes("m"))
                self.assertEqual(calls, [])
                _, pending_file, pending = B._keys_mux_pending_load(
                    "m", re.compile(r"keys-" + hashlib.sha256(b"m").hexdigest()[:12] + r"-[0-9a-f]{24}\Z"))
                self.assertEqual(pending, {})
                self.assertFalse(pending_file.exists())
                self.assertTrue(other.exists())
                self.assertEqual(calls, [])
        finally:
            for sock in sockets:
                sock.close()
            for path in (matching, other):
                path.unlink(missing_ok=True)

    def test_mux_replacement_stays_unconfirmed_without_exact_admin_receipt(self):
        import hashlib
        directory = self.root / "mux-replaced"
        directory.mkdir(mode=0o700)
        base = directory / "base"
        matching = directory / ("keys-" + hashlib.sha256(b"m").hexdigest()[:12] + "-" + "9" * 24)
        other = directory / ("keys-" + hashlib.sha256(b"other").hexdigest()[:12] + "-" + "8" * 24)
        original = socket.socket(socket.AF_UNIX)
        original.bind(str(matching))
        other_sock = socket.socket(socket.AF_UNIX)
        other_sock.bind(str(other))
        calls = []
        replacement = socket.socket(socket.AF_UNIX)
        try:
            with (patch.object(B, "ssh_control_path", return_value=str(base)),
                  patch.object(B, "_ssh_subprocess_run", side_effect=lambda *a, **k: calls.append(a)),
                  patch.object(B, "_keys_ssh_cutover_receipt", return_value={"retired_muxes": []})):
                self.assertFalse(B._keys_ssh_close_muxes("m"))
                original_identity = B._keys_mux_path_identity(matching)
                matching.unlink()
                replacement.bind(str(matching))
                self.assertFalse(B._keys_ssh_close_muxes("m"))
            _, pending_file, pending = B._keys_mux_pending_load(
                "m", re.compile(r"keys-" + hashlib.sha256(b"m").hexdigest()[:12] + r"-[0-9a-f]{24}\Z"))
            self.assertIn(matching.name, pending)
            self.assertEqual((pending[matching.name]["dev"], pending[matching.name]["ino"],
                              pending[matching.name]["ctime_ns"]), original_identity)
            self.assertEqual(calls, [])
            self.assertTrue(pending_file.exists())
            self.assertTrue(other.exists())
        finally:
            original.close()
            other_sock.close()
            replacement.close()
            matching.unlink(missing_ok=True)
            other.unlink(missing_ok=True)

    def test_mux_first_observation_never_contacts_control_socket(self):
        import hashlib
        directory = self.root / "mux-replaced-before"
        directory.mkdir(mode=0o700)
        base = directory / "base"
        matching = directory / ("keys-" + hashlib.sha256(b"m").hexdigest()[:12] + "-" + "7" * 24)
        original = socket.socket(socket.AF_UNIX)
        original.bind(str(matching))
        calls = []
        try:
            with (patch.object(B, "ssh_control_path", return_value=str(base)),
                  patch.object(B, "_ssh_subprocess_run", side_effect=lambda *a, **k: calls.append(a) or None),
                  patch.object(B, "_keys_mux_path_identity", wraps=B._keys_mux_path_identity)):
                self.assertFalse(B._keys_ssh_close_muxes("m"))
            self.assertEqual(calls, [])
            _, pending_file, pending = B._keys_mux_pending_load(
                "m", re.compile(r"keys-" + hashlib.sha256(b"m").hexdigest()[:12] + r"-[0-9a-f]{24}\Z"))
            self.assertIn(matching.name, pending)
            self.assertTrue(pending_file.exists())
        finally:
            original.close()
            matching.unlink(missing_ok=True)

    def test_mux_retry_needs_exact_retirement_attestation_and_leaves_other_machine(self):
        import hashlib
        directory = self.root / "mux-retry"
        directory.mkdir(mode=0o700)
        base = directory / "base"
        matching = directory / ("keys-" + hashlib.sha256(b"m").hexdigest()[:12] + "-" + "e" * 24)
        other = directory / ("keys-" + hashlib.sha256(b"other").hexdigest()[:12] + "-" + "f" * 24)
        sockets = []
        for path in (matching, other):
            sock = socket.socket(socket.AF_UNIX)
            sock.bind(str(path))
            sockets.append(sock)
        calls = []

        identity = B._keys_mux_path_identity(matching)
        receipt = {"version": 2, "protocol_generation": B.KEYSHARE_CUTOVER_GENERATION,
                   "machine": "m", "local_uid": os.getuid(), "remote_uid": 1234,
                   "trust_generation": "fixture-trust-generation", "legacy_processes_absent": True,
                   "retired_muxes": [{"name": matching.name, "dev": identity[0],
                                      "ino": identity[1], "ctime_ns": identity[2]}]}
        try:
            with (patch.object(B, "ssh_control_path", return_value=str(base)),
                  patch.object(B, "_ssh_subprocess_run", side_effect=lambda *a, **k: calls.append(a)),
                  patch.object(B, "_keys_ssh_cutover_receipt", return_value=receipt)):
                self.assertFalse(B._keys_ssh_close_muxes("m"))
                self.assertFalse(B._keys_ssh_close_muxes("m"))  # exact socket still exists
                matching.unlink()
                self.assertTrue(B._keys_ssh_close_muxes("m"))
                _, pending_file, pending = B._keys_mux_pending_load(
                    "m", re.compile(r"keys-" + hashlib.sha256(b"m").hexdigest()[:12] + r"-[0-9a-f]{24}\Z"))
                self.assertEqual(pending, {})
                self.assertFalse(pending_file.exists())
                self.assertEqual(calls, [])
                self.assertTrue(other.exists())
        finally:
            for sock in sockets:
                sock.close()
            for path in (matching, other):
                path.unlink(missing_ok=True)

    def test_unconfirmed_sftp_process_stays_tracked_and_blocks_remount(self):
        class StuckProc:
            def __init__(self, pid): self.pid, self.stopped = pid, False
            def poll(self): return 0 if self.stopped else None
            def wait(self, timeout=None):
                if not self.stopped:
                    raise subprocess.TimeoutExpired("fixture", timeout)
                return 0

        ssh, sftp = StuckProc(20001), StuckProc(20002)
        other_ssh, other_sftp = StuckProc(20003), StuckProc(20004)
        mounts = {"m": {"ssh": ssh, "sftp": sftp, "path": f"/run/user/1234/{B.KEYS_MOUNT}",
                        "source": "aiza-keys-" + "1" * 24 + ":/k"},
                  "other": {"ssh": other_ssh, "sftp": other_sftp,
                            "path": "/run/user/1235/other", "source": "other:/k"}}
        identity = lambda pid: {"pid": pid, "boot_id": "00000000-0000-0000-0000-000000000000",
                                "start_ticks": pid, "uid": os.getuid()}
        with (patch.object(B, "_keys_mounts", mounts),
              patch.object(B, "_keys_process_identity", side_effect=identity),
              patch.object(B, "_keys_stop_recorded_process",
                           side_effect=[False, False, False, False, True, True]) as stop):
            self.assertFalse(B._keys_linux_close_locked("m", detach=False))
            self.assertIn("m", mounts)
            self.assertTrue(mounts["m"]["closing"])
            self.assertEqual(stop.call_count, 2)  # SSH and SFTP are both attempted
            self.assertIn("other", mounts)
            with self.assertRaisesRegex(RuntimeError, "previous SFTP connection is still closing"):
                B.keys_linux_mount("m")
            self.assertEqual(stop.call_count, 4)
            self.assertTrue(B._keys_linux_close_locked("m", detach=False))
            self.assertNotIn("m", mounts)
            self.assertIn("other", mounts)
            self.assertFalse(other_ssh.stopped)

    def test_sftp_close_passes_each_named_process_its_own_handle(self):
        from types import SimpleNamespace

        ssh, sftp = SimpleNamespace(pid=31001), SimpleNamespace(pid=31002)
        mounts = {"m": {"ssh": ssh, "sftp": sftp,
                        "path": f"/run/user/{self.uid}/{B.KEYS_MOUNT}",
                        "source": "aiza-keys-" + "a" * 24 + ":/k"}}
        identities = {ssh.pid: {"pid": ssh.pid, "boot_id": "fixture-boot", "start_ticks": 1, "uid": os.getuid()},
                      sftp.pid: {"pid": sftp.pid, "boot_id": "fixture-boot", "start_ticks": 2, "uid": os.getuid()}}
        stopped = []
        def confirm(identity, proc=None):
            stopped.append((identity["pid"], None if proc is None else proc.pid))
            return True
        with (patch.object(B, "_keys_mounts", mounts),
              patch.object(B, "_keys_process_identity", side_effect=lambda pid: identities[pid]),
              patch.object(B, "_keys_stop_recorded_process", side_effect=confirm)):
            self.assertTrue(B._keys_linux_close_locked("m", detach=False))
        self.assertEqual(stopped, [(ssh.pid, ssh.pid), (sftp.pid, sftp.pid)])

    def test_sftp_close_rejects_swapped_process_handles(self):
        from types import SimpleNamespace

        ssh, sftp = SimpleNamespace(pid=31101), SimpleNamespace(pid=31102)
        directory, path, _ = B._keys_sftp_record_load("m")
        record = {"version": 1, "machine": "m", "path": f"/run/user/{self.uid}/{B.KEYS_MOUNT}",
                  "source": "aiza-keys-" + "b" * 24 + ":/k",
                  "processes": {"ssh": {"phase": "spawned", "identity": {
                      "pid": ssh.pid, "boot_id": "00000000-0000-0000-0000-000000000000", "start_ticks": 1, "uid": os.getuid()}},
                                "sftp": {"phase": "spawned", "identity": {
                      "pid": sftp.pid, "boot_id": "00000000-0000-0000-0000-000000000000", "start_ticks": 2, "uid": os.getuid()}}}}
        B._keys_sftp_record_save("m", directory, path, record)
        mounts = {"m": {"ssh": sftp, "sftp": ssh, "path": record["path"], "source": record["source"]}}
        with (patch.object(B, "_keys_mounts", mounts),
              patch.object(B, "_keys_stop_recorded_process") as stop):
            self.assertFalse(B._keys_linux_close_locked("m", detach=False))
        stop.assert_not_called()
        self.assertIn("m", mounts)
        self.assertIsNotNone(B._keys_sftp_record_load("m")[2])

    def test_mux_replacement_does_not_reuse_an_old_protocol_receipt(self):
        record = {"version": 1, "machine": "m", "local_uid": os.getuid(), "remote_uid": 1234,
                  "trust_generation": "synthetic", "legacy_processes_absent": True}
        self.assertFalse(B._keys_ssh_cutover_record_matches(record, "m", "synthetic"))
        current = {"version": 2, "protocol_generation": B.KEYSHARE_CUTOVER_GENERATION,
                   "machine": "m", "local_uid": os.getuid(), "remote_uid": 1234,
                   "trust_generation": "synthetic", "legacy_processes_absent": True,
                   "retired_muxes": []}
        self.assertTrue(B._keys_ssh_cutover_record_matches(current, "m", "synthetic"))
        current["protocol_generation"] = "older-generation"
        self.assertFalse(B._keys_ssh_cutover_record_matches(current, "m", "synthetic"))

    def test_prepared_sftp_start_rechecks_target_immediately_before_ssh_exec(self):
        B._keys_ssh_argv("m", "true", 10)
        identity = B._keys_ssh_identities["m"]
        path = f"/run/user/{self.uid}/{B.KEYS_MOUNT}"

        class Child:
            pid = 700001
            stdin, stdout, stderr = object(), object(), object()
            def poll(self): return None

        launched = []
        def change_target(*args, **kwargs):
            B._keys_ssh_identities["m"] = (("changed-endpoint", "changed-generation"), self.uid)
            return ["ssh", "new-target"]
        with (patch.object(B, "_keys_mounts", {}),
              patch.object(B, "_keys_linux_mount_path", return_value=path),
              patch.object(B, "keys_sandbox", return_value=["sftp-server"]),
              patch.object(B, "_keys_ssh_argv", side_effect=change_target) as fresh,
              patch.object(B.subprocess, "Popen", side_effect=lambda *a, **k: launched.append(a) or Child()),
              patch.object(B, "_keys_process_identity", return_value={
                  "pid": Child.pid, "boot_id": "00000000-0000-0000-0000-000000000000",
                  "start_ticks": 7, "uid": os.getuid()}),
              patch.object(B, "_keys_stop_recorded_process", return_value=True)):
            with self.assertRaisesRegex(RuntimeError, "target changed while SFTP was being prepared"):
                B.keys_linux_mount("m")
        self.assertEqual(fresh.call_count, 1)
        self.assertEqual(len(launched), 1)  # local SFTP only; target SSH never starts
        self.assertEqual(B._keys_ssh_identities["m"], (("changed-endpoint", "changed-generation"), self.uid))
        _, _, record = B._keys_sftp_record_load("m")
        self.assertIsNone(record)

    def _save_process_record(self, machine, ssh, sftp):
        directory, path, current = B._keys_sftp_record_load(machine)
        self.assertIsNone(current)
        record = {"version": 1, "machine": machine, "path": f"/run/user/{self.uid}/{B.KEYS_MOUNT}",
                  "source": "aiza-keys-" + "a" * 24 + ":/k",
                  "processes": {
                      "ssh": {"phase": "spawned", "identity": B._keys_process_identity(ssh.pid)},
                      "sftp": {"phase": "spawned", "identity": B._keys_process_identity(sftp.pid)},
                  }}
        B._keys_sftp_record_save(machine, directory, path, record)
        return directory, path

    def test_backend_restart_recovers_and_stops_both_recorded_processes(self):
        ssh = subprocess.Popen(["sleep", "60"], start_new_session=True)
        sftp = subprocess.Popen(["sleep", "60"], start_new_session=True)
        unrelated = subprocess.Popen(["sleep", "60"], start_new_session=True)
        def cleanup(proc):
            if proc.poll() is None:
                proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)
        for proc in (ssh, sftp, unrelated):
            self.addCleanup(cleanup, proc)
        directory, path = self._save_process_record("m", ssh, sftp)
        with (patch.object(B, "_keys_mounts", {}),
              patch.object(B, "SSH_MACHINES", {"m": {"keyshare": True, "per_user": True}})):
            B._keys_recover_transports_after_restart()  # only disk identities survive backend restart
            self.assertIsNone(B._keys_mounts.get("m"))
            self.assertIn("m", B._keys_ssh_blocked_machines)
            # This test process still owns and must reap its synthetic children.
            ssh.poll()
            sftp.poll()
            B._keys_recover_transports_after_restart()
            self.assertNotIn("m", B._keys_ssh_blocked_machines)
        self.assertIsNotNone(ssh.poll())
        self.assertIsNotNone(sftp.poll())
        self.assertIsNone(unrelated.poll())
        _, _, record = B._keys_sftp_record_load("m")
        self.assertIsNone(record)
        self.assertFalse(path.exists())

    def test_same_boot_pid_start_with_uid_change_is_unknown(self):
        expected = B._keys_process_identity(os.getpid())
        changed = {**expected, "uid": expected["uid"] + 1}
        with (patch.object(B, "_keys_process_identity", return_value=changed),
              patch.object(B, "_keys_process_run_state", return_value="S")):
            self.assertEqual(B._keys_process_identity_state(expected), "unknown")

    def test_restart_keeps_unresolved_starting_record_and_target_hold(self):
        directory, path, record = B._keys_ssh_process_record_load("m")
        token = "a" * 32
        record["processes"][token] = {"phase": "starting"}
        B._keys_ssh_process_record_save("m", directory, path, record)
        with (patch.object(B, "SSH_MACHINES", {"m": {"keyshare": True, "per_user": True}}),
              patch.object(B, "_keys_ssh_close_muxes", return_value=True),
              patch.object(B, "_keys_linux_close_locked", return_value=True)):
            B._keys_recover_transports_after_restart()
        self.assertTrue(B._keys_revocation_pending("m"))
        self.assertIn("m", B._keys_ssh_blocked_machines)
        _, _, retained = B._keys_ssh_process_record_load("m")
        self.assertEqual(retained["processes"], {token: {"phase": "starting"}})

    def test_recordless_legacy_cutover_without_root_receipt_stays_blocked(self):
        with (patch.object(B, "SSH_MACHINES", {"m": {"keyshare": True, "per_user": True}}),
              patch.object(B, "_keys_ssh_cutover_state", return_value="required"),
              patch.object(B, "_keys_ssh_close_muxes", return_value=True),
              patch.object(B, "_keys_linux_close_locked", return_value=True)):
            B._keys_recover_transports_after_restart()
        self.assertIn("m", B._keys_ssh_blocked_machines)
        self.assertTrue(B._keys_revocation_pending("m"))
        process_dir, _ = B._keys_ssh_process_record_path("m")
        self.assertFalse((process_dir / (hashlib.sha256(b"m").hexdigest() + ".ready")).exists())

    def test_user_owned_ready_marker_cannot_attest_cutover(self):
        process_dir, _ = B._keys_ssh_process_record_path("m")
        marker = process_dir / (hashlib.sha256(b"m").hexdigest() + ".ready")
        marker.write_text(json.dumps({"version": 1, "machine": "m", "ready": True}))
        marker.chmod(0o600)
        with (patch.object(B, "_keys_ssh_cutover_state", self.real_cutover_state),
              patch.object(B, "_keys_ssh_cutover_receipt", return_value=None)):
            self.assertEqual(B._keys_ssh_cutover_state("m", "synthetic-generation"), "required")

    def test_public_root_receipt_is_readable_and_binds_uid_machine_and_generation(self):
        import hashlib
        from types import SimpleNamespace

        directory = self.root / "admin-cutover"
        directory.mkdir(mode=0o755)
        machine, fingerprint = "m", "fixture-trust-generation"
        receipt_sha = hashlib.sha256(f"{os.getuid()}\0{machine}".encode()).hexdigest()
        receipt = directory / (receipt_sha + ".json")
        value = {"version": 2, "protocol_generation": B.KEYSHARE_CUTOVER_GENERATION,
                 "machine": machine, "local_uid": os.getuid(), "remote_uid": 1234,
                 "trust_generation": fingerprint, "legacy_processes_absent": True, "retired_muxes": []}
        receipt.write_text(json.dumps(value))
        receipt.chmod(0o444)
        real_open, real_fstat = os.open, os.fstat
        opened = {}

        def open_fixture(path, flags, *args, **kwargs):
            fd = real_open(path, flags, *args, **kwargs)
            if Path(path) == directory:
                opened["directory"] = fd
            elif kwargs.get("dir_fd") == opened.get("directory"):
                opened["receipt"] = fd
            return fd

        def fstat_fixture(fd):
            st = real_fstat(fd)
            if fd == opened.get("directory"):
                return SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_uid=0)
            if fd == opened.get("receipt"):
                return SimpleNamespace(st_mode=stat.S_IFREG | 0o444, st_uid=0)
            return st

        with (patch.object(B, "_keys_ssh_cutover_receipt", self.real_cutover_receipt),
              patch.object(B, "KEYSHARE_CUTOVER_DIR", directory),
              patch.object(B.os, "open", side_effect=open_fixture),
              patch.object(B.os, "fstat", side_effect=fstat_fixture)):
            self.assertEqual(B._keys_ssh_cutover_receipt(machine, fingerprint), value)
            self.assertIsNone(B._keys_ssh_cutover_receipt("other", fingerprint))
            with self.assertRaisesRegex(OSError, "does not match"):
                B._keys_ssh_cutover_receipt(machine, "changed-generation")

    def test_verified_recordless_cutover_does_not_create_a_user_authority_marker(self):
        with (patch.object(B, "SSH_MACHINES", {"m": {"keyshare": True, "per_user": True}}),
              patch.object(B, "_keys_ssh_cutover_state", return_value="attested"),
              patch.object(B, "_keys_ssh_close_muxes", return_value=True),
              patch.object(B, "_keys_linux_close_locked", return_value=True)):
            B._keys_recover_transports_after_restart()
        self.assertNotIn("m", B._keys_ssh_blocked_machines)
        self.assertFalse(B._keys_revocation_pending("m"))
        process_dir, _ = B._keys_ssh_process_record_path("m")
        marker = process_dir / (hashlib.sha256(b"m").hexdigest() + ".ready")
        self.assertFalse(marker.exists())

    def test_tracked_ssh_process_is_stopped_without_touching_other_host(self):
        def reap_fixture(child):
            if child.poll() is None:
                child.kill()
            child.wait(timeout=10)

        token, proc = B._keys_ssh_spawn_argv_locked("m", ["sleep", "60"])
        self.addCleanup(reap_fixture, proc)
        unrelated = subprocess.Popen(["sleep", "60"], start_new_session=True)
        self.addCleanup(reap_fixture, unrelated)
        _, path, record = B._keys_ssh_process_record_load("m")
        self.assertEqual(record["processes"][token]["phase"], "spawned")

        drained = B._keys_ssh_process_drain("m")
        # A child can exit between poll() and the /proc state check. Reap it
        # before checking that a retry can confirm the process group is gone.
        proc.wait(timeout=10)
        if not drained:
            self.assertTrue(B._keys_ssh_process_drain("m"), "SSH drain still pending after child was reaped")
        self.assertIsNone(unrelated.poll())
        _, _, retained = B._keys_ssh_process_record_load("m")
        self.assertFalse(retained["processes"])
        self.assertFalse(path.exists())

    def test_gone_pid_with_reused_numeric_pgid_is_never_signalled(self):
        expected = {"pid": 765432, "boot_id": "00000000-0000-0000-0000-000000000000",
                    "start_ticks": 10, "uid": os.getuid()}
        with (patch.object(B, "_keys_process_identity_state", return_value="gone"),
              patch.object(B, "_keys_process_group_exists", return_value=True),
              patch.object(B.os, "killpg") as killpg):
            self.assertFalse(B._keys_stop_recorded_process(expected))
        killpg.assert_not_called()

    def test_term_reaped_leader_with_reused_pgid_never_gets_kill_escalation(self):
        from types import SimpleNamespace
        from unittest.mock import call

        expected = {"pid": 765432, "boot_id": "00000000-0000-0000-0000-000000000000",
                    "start_ticks": 10, "uid": os.getuid()}
        proc = SimpleNamespace(poll=lambda: -B.signal.SIGTERM,
                               wait=lambda timeout=0: -B.signal.SIGTERM)
        with (patch.object(B, "_keys_process_identity_state", return_value="same"),
              patch.object(B, "_keys_process_group_exists", return_value=True),
              patch.object(B.os, "pidfd_open", return_value=99),
              patch.object(B.os, "close"),
              patch.object(B.signal, "pidfd_send_signal") as send,
              patch.object(B.os, "killpg") as killpg):
            self.assertFalse(B._keys_stop_recorded_process(expected, proc))
        self.assertEqual(send.call_args_list, [call(99, B.signal.SIGTERM)])
        killpg.assert_not_called()

    def test_empty_group_probe_requires_leader_exit_confirmation(self):
        from types import SimpleNamespace
        from unittest.mock import call

        expected = {"pid": 765432, "boot_id": "00000000-0000-0000-0000-000000000000",
                    "start_ticks": 10, "uid": os.getuid()}
        proc = SimpleNamespace(poll=lambda: None)
        with (patch.object(B, "_keys_process_identity_state", return_value="same"),
              patch.object(B, "_keys_process_group_exists", return_value=False),
              patch.object(B.os, "pidfd_open", return_value=99),
              patch.object(B.os, "close"),
              patch.object(B.signal, "pidfd_send_signal") as send,
              patch.object(B.os, "killpg") as killpg):
            self.assertFalse(B._keys_stop_recorded_process(expected, proc))
        self.assertEqual(send.call_args_list, [call(99, B.signal.SIGTERM)])
        killpg.assert_not_called()

    def test_recorded_process_from_an_old_boot_is_gone_without_signalling(self):
        expected = {"pid": 765432, "boot_id": "00000000-0000-0000-0000-000000000000",
                    "start_ticks": 10, "uid": os.getuid()}
        with (patch.object(B, "_keys_process_identity_state", return_value="old_boot"),
              patch.object(B.os, "killpg") as killpg):
            self.assertTrue(B._keys_stop_recorded_process(expected))
        killpg.assert_not_called()

    def test_normal_keyshare_ssh_runner_uses_and_clears_the_durable_ledger(self):
        result = B._ssh_subprocess_run(["sh", "-c", "printf tracked"], 3,
                                       text=True, tracking_machine="m")
        self.assertEqual((result.returncode, result.stdout), (0, "tracked"))
        _, path, record = B._keys_ssh_process_record_load("m")
        self.assertFalse(record["processes"])
        self.assertFalse(path.exists())

    def test_a_proxy_helper_outliving_its_ssh_for_a_moment_is_not_a_failure(self):
        # ssh hangs up its ProxyCommand and exits without waiting for it.
        with patch.object(B, "_KEYS_PROCESS_GROUP_WAIT", 2.0):
            result = B._keys_ssh_subprocess_run(
                "m", ["sh", "-c", "sleep 0.4 >/dev/null 2>&1 & sleep 0.1; printf ran"], 5, text=True)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "ran", ""))
        self.assertNotIn("m", B._keys_ssh_blocked_machines)
        _, path, _ = B._keys_ssh_process_record_load("m")
        self.assertFalse(path.exists())

    def test_a_helper_that_stays_blocks_and_the_failure_has_words(self):
        for text in (True, False):
            with self.subTest(text=text), patch.object(B, "log") as log:
                result = B._keys_ssh_subprocess_run(
                    "m", ["sh", "-c", "sleep 1 >/dev/null 2>&1 & sleep 0.1; printf ran"], 5, text=text)
                self.assertEqual(result.returncode, 1)
                self.assertIn("may have run", result.stderr if text else result.stderr.decode())
                self.assertIn("m", B._keys_ssh_blocked_machines)
                self.assertIn("process=gone group=present", " ".join(str(c.args[0]) for c in log.call_args_list))
            # once it has ended, the next look confirms it by itself
            with patch.object(B, "_KEYS_PROCESS_GROUP_WAIT", 5.0):
                self.assertTrue(B._keys_ssh_process_drain("m"))
            B._keys_ssh_blocked_machines.discard("m")

    def test_an_sftp_that_ended_by_itself_and_was_not_reaped_is_closed(self):
        # Stopping the ssh half ends the sftp half: an unreaped child by the time it is looked at.
        ssh = subprocess.Popen(["sleep", "60"], start_new_session=True)
        sftp = subprocess.Popen(["sleep", "0.1"], start_new_session=True)
        for proc in (ssh, sftp):
            self.addCleanup(lambda p=proc: (p.kill(), p.wait(timeout=5)))
        directory, path = self._save_process_record("m", ssh, sftp)
        _, _, record = B._keys_sftp_record_load("m")
        deadline = time.monotonic() + 5
        while B._keys_process_run_state(sftp.pid) != "Z" and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(B._keys_process_run_state(sftp.pid), "Z")
        mount = {"ssh": ssh, "sftp": sftp, "path": record["path"], "source": record["source"]}
        with patch.object(B, "_keys_mounts", {"m": mount}):
            self.assertTrue(B._keys_linux_close_locked("m", detach=False))
            self.assertNotIn("m", B._keys_mounts)
        self.assertFalse(path.exists())

    def test_a_process_reaped_while_its_stat_is_read_is_gone(self):
        expected = B._keys_process_identity(os.getpid())
        with patch.object(B, "_keys_process_identity", side_effect=ProcessLookupError):
            self.assertEqual(B._keys_process_identity_state(expected), "gone")
        with patch.object(B, "_keys_process_identity", side_effect=PermissionError):
            self.assertEqual(B._keys_process_identity_state(expected), "unknown")

    def test_a_revocation_logs_which_check_failed_without_the_error_text(self):
        secret = OSError(B.errno.EACCES, "refused", "/private/place/id_key")
        with (patch.object(B, "_keys_mounts", {}), patch.object(B, "_keys_linux_close_locked", return_value=True),
              patch.object(B, "_keys_ssh_close_muxes", return_value=True),
              patch.object(B, "_keys_ssh_options", side_effect=secret), patch.object(B, "log") as log):
            with self.assertRaises(OSError):
                B._keys_ssh_target("m")
        said = "\n".join(str(c.args[0]) for c in log.call_args_list)
        self.assertIn("reason: ssh-config: PermissionError(EACCES)", said)
        self.assertNotIn("private/place", said)

    def test_ssh_target_lock_covers_remote_argv_and_process_start(self):
        lock = B._keys_machine_lock("m")
        argv = ["ssh", "fixture"]
        child = Mock()
        child.poll.return_value = 0

        def competitor_can_acquire():
            if not lock.acquire(blocking=False):
                return False
            lock.release()
            return True

        def build_argv(*args, live=False):
            self.assertFalse(competitor.submit(competitor_can_acquire).result(timeout=10),
                             "target lock was available during SSH argv construction")
            return argv

        def popen(actual_argv, **kwargs):
            self.assertEqual(actual_argv, argv)
            self.assertFalse(competitor.submit(competitor_can_acquire).result(timeout=10),
                             "target lock was available during SSH process start")
            return child

        with (ThreadPoolExecutor(max_workers=1) as competitor,
              patch.object(B, "_ssh_argv", side_effect=build_argv) as build,
              patch.object(B.subprocess, "Popen", side_effect=popen) as start):
            _, proc = B._keys_ssh_spawn_remote("m", "true", 10)
            self.assertTrue(competitor.submit(competitor_can_acquire).result(timeout=10),
                            "target lock was held after SSH process start")
        build.assert_called_once_with("m", "true", 10, live=True)
        start.assert_called_once()
        self.assertIs(proc, child)

    def test_unknown_ssh_still_stops_sftp_and_blocks_same_machine_until_retry(self):
        ssh = subprocess.Popen(["sleep", "60"], start_new_session=True)
        sftp = subprocess.Popen(["sleep", "60"], start_new_session=True)
        for proc in (ssh, sftp):
            self.addCleanup(lambda p=proc: (p.terminate() if p.poll() is None else None,
                                            p.wait(timeout=2) if p.poll() is None else None))
        directory, path = self._save_process_record("m", ssh, sftp)
        stop_calls = []
        real_stop = B._keys_stop_recorded_process
        def stop_with_unknown(identity, proc=None):
            stop_calls.append(identity["pid"])
            if identity["pid"] == ssh.pid:
                return False
            return real_stop(identity, proc)
        with (patch.object(B, "_keys_mounts", {}),
              patch.object(B, "_keys_stop_recorded_process", side_effect=stop_with_unknown),
              patch.object(B, "_keys_linux_mount_path") as remote_path):
            with self.assertRaisesRegex(RuntimeError, "previous SSH/SFTP process"):
                B.keys_linux_mount("m")
            self.assertEqual(set(stop_calls), {ssh.pid, sftp.pid})
            self.assertIsNotNone(sftp.poll())
            _, _, record = B._keys_sftp_record_load("m")
            self.assertIsNotNone(record)
            remote_path.assert_not_called()
        self.assertIsNone(ssh.poll())
        self.assertFalse(B._keys_linux_close_locked("m", detach=False))
        ssh.poll()
        self.assertTrue(B._keys_linux_close_locked("m", detach=False))
        self.assertIsNotNone(ssh.poll())
        _, _, record = B._keys_sftp_record_load("m")
        self.assertIsNone(record)

    def test_invalidation_sets_hold_before_both_transport_closures_and_retries(self):
        events = []
        def close_mux(machine):
            events.append(("mux", machine, B._keys_revocation_pending(machine)))
            return False
        def close_sftp(machine, *, detach=True):
            events.append(("sftp", machine, B._keys_revocation_pending(machine)))
            return False
        with (patch.object(B, "_keys_ssh_close_muxes", side_effect=close_mux),
              patch.object(B, "_keys_linux_close_locked", side_effect=close_sftp)):
            B._keys_ssh_invalidate_machine("m")
        self.assertEqual(events, [("mux", "m", True), ("sftp", "m", True)])
        self.assertTrue(B._keys_revocation_pending("m"))
        self.assertIn("m", B._keys_ssh_blocked_machines)
        with (patch.object(B, "_keys_ssh_close_muxes", return_value=True),
              patch.object(B, "_keys_linux_close_locked", return_value=True)):
            self.assertTrue(B._keys_ssh_finish_revocation("m"))
        self.assertFalse(B._keys_revocation_pending("m"))
        self.assertNotIn("m", B._keys_ssh_blocked_machines)

    def test_authorized_ssh_invocation_serializes_with_revocation(self):
        entered, release = threading.Event(), threading.Event()
        events = []
        real_set = B._keys_revocation_set
        def run(argv, timeout, **kwargs):
            events.append("command-start")
            entered.set()
            release.wait(2)
            events.append("command-end")
            return subprocess.CompletedProcess(argv, 0, "", "")
        def mark(machine):
            events.append("revocation-start")
            real_set(machine)
        with (patch.object(B, "_ssh_argv", return_value=["ssh", "fixture"]),
              patch.object(B, "_ssh_subprocess_run", side_effect=run),
              patch.object(B, "_keys_ssh_note_target_mismatch"),
              patch.object(B, "_keys_revocation_set", side_effect=mark),
              patch.object(B, "_keys_ssh_close_muxes", return_value=True),
              patch.object(B, "_keys_linux_close_locked", return_value=True)):
            command = threading.Thread(target=lambda: B._ssh_invoke("m", "true"))
            revoke = threading.Thread(target=lambda: B._keys_ssh_invalidate_machine("m"))
            command.start()
            self.assertTrue(entered.wait(1))
            revoke.start()
            time.sleep(0.05)
            self.assertNotIn("revocation-start", events)
            release.set()
            command.join(2)
            revoke.join(2)
        self.assertEqual(events[:3], ["command-start", "command-end", "revocation-start"])

    def test_one_machine_revocation_does_not_serialize_another_machine(self):
        entered, release, other_done = threading.Event(), threading.Event(), threading.Event()
        def run(argv, timeout, **kwargs):
            if argv[-1] == "m":
                entered.set()
                release.wait(2)
            else:
                other_done.set()
            return subprocess.CompletedProcess(argv, 0, "", "")
        with (patch.object(B, "SSH_MACHINES", {"m": {"keyshare": True, "per_user": True},
                                               "other": {"keyshare": True, "per_user": True}}),
              patch.object(B, "_ssh_argv", side_effect=lambda machine, *a, **k: ["ssh", machine]),
              patch.object(B, "_ssh_subprocess_run", side_effect=run),
              patch.object(B, "_keys_ssh_note_target_mismatch")):
            first = threading.Thread(target=lambda: B._ssh_invoke("m", "true"))
            second = threading.Thread(target=lambda: B._ssh_invoke("other", "true"))
            first.start()
            self.assertTrue(entered.wait(1))
            second.start()
            self.assertTrue(other_done.wait(1))
            release.set()
            first.join(2)
            second.join(2)

    def test_unconfirmed_sftp_close_blocks_same_trust_generation_before_target_options(self):
        with (patch.object(B, "_keys_mounts", {"m": {"closing": True}}),
              patch.object(B, "_keys_linux_close_locked", return_value=False) as close_sftp,
              patch.object(B, "_keys_ssh_close_muxes", return_value=True),
              patch.object(B, "_keys_ssh_options") as options):
            with self.assertRaisesRegex(OSError, "previous SFTP connection is still closing"):
                B._keys_ssh_target("m")
        options.assert_not_called()
        self.assertEqual(close_sftp.call_count, 2)  # initial retry plus invalidation retry

    def test_upload_uses_the_same_account_guard_as_shell_commands(self):
        meta = {"tmux_location": "ssh:m"}
        path = B.save_inbox_attachment("session", meta, "fixture.txt", b"synthetic")
        self.assertEqual(Path(path).read_bytes(), b"synthetic")
        self.uid = "1235"
        with self.assertRaises(B.InboxUnavailable):
            B.save_inbox_attachment("session", meta, "rejected.txt", b"synthetic")
        self.assertEqual(list(Path(path).parent.iterdir()), [Path(path)])


class AdminTrustGenerationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.home = self.root / "host-home"
        self.home.mkdir(mode=0o700)
        self.state = self.home / ".aiza-state"
        self.admin_config = self.root / "admin-config"
        self.direct_config = "Host gpubox\n User opsuser\n HostName gpu.fixture.invalid\n"
        self.target_known = "/root/pins/gpu"
        self.jump_known = "/root/pins/jump"
        self.target_content = b"gpu pinned key\n"
        self.jump_content = b"jump pinned key\n"
        self.jump_hostname = "jump.fixture.invalid"
        self.jump_edit = {}
        self.saved = {name: getattr(B, name) for name in ("HOME", "STATE_DIR", "SSH_CONFIG_PATH")}
        B.HOME = self.home
        B.STATE_DIR = self.state
        B._keys_initialize_private_state()
        B.SSH_CONFIG_PATH = self.admin_config

        def ssh(argv, timeout, **kwargs):
            host = argv[-1]
            if host == "gpubox":
                output = self._resolved("gpu.fixture.invalid", self.target_known, "jump")
            elif host == "jump":
                output = self._resolved(self.jump_hostname, self.jump_known, "none", alias="admin-jump")
                lines = [l for l in output.splitlines() if l.split(" ")[0] not in self.jump_edit]
                lines += [f"{k} {v}" for k, v in self.jump_edit.items() if v is not None]
                output = "\n".join(lines) + "\n"
            else:
                return subprocess.CompletedProcess(argv, 255, "", "unknown synthetic host")
            return subprocess.CompletedProcess(argv, 0, output, "")

        def snapshots(_path, *, require_root=False):
            return (7, 8, 9, "admin-config-generation"), self.direct_config

        def known_hosts(paths):
            filename = paths[0]
            content = self.target_content if filename == self.target_known else self.jump_content
            material = [(filename, hashlib.sha256(content).hexdigest())]
            return material, content

        self.names = {"host": "gpubox", "user": "opsuser", "jump_users": ["opsuser", "jumpuser"]}
        self.patches = patch.multiple(B, _ssh_subprocess_run=ssh,
                                      _keys_admin_names=lambda host=None: B._keys_admin_names_ok(self.names, host), _keys_ssh_config_snapshot=snapshots,
                                      _keys_admin_known_hosts=known_hosts)
        self.patches.start()
        self.addCleanup(self.patches.stop)
        self.addCleanup(self._restore)

    def _restore(self):
        for name, value in self.saved.items():
            setattr(B, name, value)

    @staticmethod
    def _resolved(hostname, known, jump, alias="admin-target"):
        return "\n".join((
            "user opsuser", f"hostname {hostname}", "port 22", "identityfile /opt/aiza-ssh/id_ed25519",
            f"hostkeyalias {alias}", f"userknownhostsfile {known}", "globalknownhostsfile none",
            "knownhostscommand none", "verifyhostkeydns no", "stricthostkeychecking true",
            f"proxyjump {jump}", "proxycommand none", ""))

    def test_admin_resolver_snapshots_target_and_jump_keys_and_tracks_both_generations(self):
        first = B._keys_admin_ssh_config()
        self.assertEqual(Path(first["target_known_hosts"]).read_bytes(), self.target_content)
        self.assertEqual(Path(first["jump"]["knownhosts_snapshot"]).read_bytes(), self.jump_content)
        self.assertEqual(first["proxyjump"], "jump")
        self.assertEqual(Path(first["target_known_hosts"]).stat().st_mode & 0o777, 0o400)
        with patch.object(B, "BWRAP", "/synthetic/bwrap"), patch.object(B.os.path, "exists", return_value=True):
            sandbox = B.keys_sandbox(["true"], inside="/k/claude")
        self.assertNotIn(str(self.state), sandbox)

        self.target_content = b"rotated GPU pin\n"
        second = B._keys_admin_ssh_config()
        self.assertNotEqual(first["trust_generation"], second["trust_generation"])
        self.assertNotEqual(first["target_known_hosts"], second["target_known_hosts"])

        self.jump_hostname = "jump2.fixture.invalid"
        third = B._keys_admin_ssh_config()
        self.assertNotEqual(second["trust_generation"], third["trust_generation"])

    def test_jump_may_use_a_listed_account_but_still_must_pin_its_host_key(self):
        self.jump_edit = {"user": "jumpuser"}
        self.assertEqual(B._keys_admin_ssh_config()["jump"]["user"], "jumpuser")
        for edit in ({"user": "root"}, {"user": "jumpuser", "stricthostkeychecking": "accept-new"},
                     {"user": "jumpuser", "hostkeyalias": "bad alias!"},
                     {"user": "jumpuser", "userknownhostsfile": "none"},
                     {"user": "jumpuser", "globalknownhostsfile": "/etc/ssh/ssh_known_hosts"},
                     {"user": "jumpuser", "proxycommand": "nc x 22"},
                     {"user": "jumpuser", "proxyjump": "other"},
                     {"user": "jumpuser", "identityfile": "/tmp/other"}):
            self.jump_edit = edit
            with self.subTest(edit=edit), self.assertRaises(OSError):
                B._keys_admin_ssh_config()

    def test_the_machine_and_its_accounts_are_the_settings_ones(self):
        self.assertEqual(B._keys_admin_ssh_config()["user"], "opsuser")
        for edit in ({"host": "other"}, {"user": "someone"}, {"jump_users": []}, {"jump_users": ["jumpuser"]},
                     {"user": "root"}, {"jump_users": "opsuser"}, {"host": "-F"}, {"extra": 1}):
            names, self.names = self.names, {**self.names, **edit}
            with self.subTest(edit=edit), self.assertRaises(OSError):
                B._keys_admin_ssh_config()
            self.names = names

    def test_target_user_must_be_the_configured_one(self):
        self.direct_config = "Host gpubox\n User jumpuser\n HostName gpu.fixture.invalid\n"
        with self.assertRaises(OSError):
            B._keys_admin_ssh_config()

    def test_tampered_private_snapshot_and_resolution_timeout_fail_closed(self):
        admin = B._keys_admin_ssh_config()
        snapshot = Path(admin["target_known_hosts"])
        snapshot.chmod(0o600)
        snapshot.write_bytes(b"replacement key\n")
        with self.assertRaises(OSError):
            B._keys_admin_ssh_config()

        with patch.object(B, "_ssh_subprocess_run", side_effect=subprocess.TimeoutExpired("ssh -G", 5)):
            with self.assertRaisesRegex(OSError, "timed out"):
                B._keys_admin_ssh_config()


class LastingStartTest(unittest.TestCase):
    """What dies with the thread that started it (bwrap's --die-with-parent) outlives the request."""
    DIES = ("import ctypes, signal, sys, time; ctypes.CDLL(None).prctl(1, signal.SIGKILL); "
            "print('up', flush=True); time.sleep(30)")

    def started_by_a_request(self, popen):
        got = []

        def request():
            proc = popen([sys.executable, "-c", self.DIES], stdout=subprocess.PIPE)
            proc.stdout.readline()
            got.append(proc)
        t = threading.Thread(target=request)
        t.start()
        t.join()
        proc = got[0]
        self.addCleanup(lambda: (proc.kill(), proc.wait(), proc.stdout.close()))
        try:
            proc.wait(timeout=0.5)
            return False
        except subprocess.TimeoutExpired:
            return True

    def test_it_lives_on_after_the_request(self):
        self.assertFalse(self.started_by_a_request(subprocess.Popen))      # the fault itself
        self.assertTrue(self.started_by_a_request(B._popen_lasting))
        self.assertTrue(self.started_by_a_request(B._popen_lasting))       # the same thread again

    def test_a_start_that_fails_raises_and_the_thread_goes_on(self):
        with self.assertRaises(FileNotFoundError):
            B._popen_lasting(["/nonexistent/program"])
        self.assertTrue(self.started_by_a_request(B._popen_lasting))


class AdminNamesFileTest(unittest.TestCase):
    """KEYSHARE_ADMIN_CONF: without it, or when it is not root's alone, there is no shared-key machine."""
    def test_no_file_or_an_unsafe_one_sets_up_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "keyshare-admin.json"
            with patch.object(B, "KEYSHARE_ADMIN_CONF", str(conf)):
                with self.assertRaisesRegex(OSError, "no shared-key machine"):
                    B._keys_admin_ssh_config()
                conf.write_text('{"host": "gpubox", "user": "opsuser"}')
                if os.getuid() != 0:                     # this file is the test's own, not root's
                    with self.assertRaisesRegex(OSError, "root's alone"):
                        B._keys_admin_names()
                conf.unlink()
                conf.symlink_to("/etc/hostname")
                with self.assertRaises(OSError):
                    B._keys_admin_names()
        self.assertEqual(B._keys_admin_names_ok({"host": "gpubox", "user": "opsuser"}), ("gpubox", "opsuser", ()))
        two = {"host": ["gpubox", "gpubox2"], "user": "opsuser"}
        self.assertEqual(B._keys_admin_names_ok(two, "gpubox2"), ("gpubox2", "opsuser", ()))
        for conf, want in ((two, "other"), ({"host": "gpubox", "user": "opsuser"}, "gpubox2"),
                           ({"host": [], "user": "opsuser"}, None), ({"host": ["gpubox", "-x"], "user": "opsuser"}, "gpubox")):
            with self.assertRaises(OSError):
                B._keys_admin_names_ok(conf, want)


if __name__ == "__main__":
    unittest.main()
