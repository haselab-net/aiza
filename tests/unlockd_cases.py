"""aiza-unlockd's window and token rules (the deployment notes), its verbs
called directly with a peer uid as SO_PEERCRED would give it: who may ask
about whom, that status never extends a window, that touch extends it only
for a tier the window has and never past its absolute end, that another
browser's key does not see the window, that lock ends it, and who may mint
a registration token. The passkey ceremony itself (fido2) is not run here.
Needs fido2 (the daemon's own venv): tests/test_unlockd.py runs this file
there.

    /opt/aiza/venv/bin/python3 -m unittest unlockd_cases -v    (in tests/)
"""
import getpass
import importlib.machinery
import importlib.util
import json
import os
import pwd
import shlex
import subprocess
import tempfile
import threading
import time as real_time
import unittest
from unittest.mock import patch
from unittest import mock
from pathlib import Path

ROOT = Path(os.environ["AIZA_ROOT"]) if os.environ.get("AIZA_ROOT") else Path(__file__).resolve().parents[1]
DAEMON = ROOT / "bin" / "aiza-unlockd"
ME = getpass.getuser()
MY_UID = pwd.getpwnam(ME).pw_uid
OTHER_UID = pwd.getpwnam("nobody").pw_uid


def load_daemon():
    tmp = Path(tempfile.mkdtemp(prefix="aiza-test-unlockd-"))
    (tmp / "webauthn.json").write_text(json.dumps({"rp_id": "example.org", "rp_name": "t", "origin": "https://example.org"}))
    src = DAEMON.read_text()
    line = 'WEBAUTHN_CONFIG_PATH = Path("/etc/aiza/webauthn.json")\n'
    assert src.count(line) == 1, "aiza-unlockd: WEBAUTHN_CONFIG_PATH moved"
    src = src.replace(line, f"WEBAUTHN_CONFIG_PATH = Path({str(tmp / 'webauthn.json')!r})\n")
    loader = importlib.machinery.SourceFileLoader("aiza_unlockd_under_test", str(DAEMON))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    mod.__file__ = str(DAEMON)
    exec(compile(src, str(DAEMON), "exec"), mod.__dict__)
    mod.CRED_DIR = tmp / "passkeys"
    mod.CRED_DIR.mkdir()
    return mod


D = load_daemon()


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def time(self):
        return self.now

    def __getattr__(self, name):
        return getattr(real_time, name)


class WindowTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.saved = {k: getattr(D, k) for k in ("time", "_audit", "_revoke_access", "_grant_access", "_peer_sudo_user")}
        D.time = self.clock
        self.audit = []
        D._audit = lambda event, user, outcome, **f: self.audit.append((event, user, outcome, f.get("reason")))
        self.revoked = []
        D._revoke_access = lambda user: self.revoked.append(user) or True
        D._grant_access = lambda user: None
        D._peer_sudo_user = lambda pid: None
        D._unlocks.clear()
        D._assert_states.clear()
        D._reg_tokens.clear()
        D._codex_root_display_store.clear_all()

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(D, k, v)
        D._unlocks.clear()
        D._assert_states.clear()
        D._reg_tokens.clear()
        D._codex_root_display_store.clear_all()

    def open(self, tier="host", key=None, ago=0):
        at = self.clock.now - ago
        D._unlocks.setdefault(ME, {})[key] = D.UnlockWindow(
            at, at + D.UNLOCK_TTL, tier, "a" * 48)

    def status(self, uid=None, **extra):
        return D.verb_status(MY_UID if uid is None else uid, 1, {"user": ME, **extra})

    def touch(self, tier, uid=None, **extra):
        return D.verb_touch(MY_UID if uid is None else uid, 1, {"user": ME, "tier": tier, **extra})

    def test_same_tier_and_expiry_reopen_has_a_new_browser_generation(self):
        key = "browser-one"
        for tier in ("host", "root"):
            with self.subTest(tier=tier):
                self.open(tier, key=key)
                before = D.verb_window_snapshot(MY_UID, 1, {"user": ME, "tier": tier, "unlock_key": key})
                self.assertEqual((before["tier"], before["expires_at"]),
                                 (tier, int(self.clock.now + D.UNLOCK_TTL)))
                old_generation = before["generation"]
                self.assertTrue(D.verb_authz(MY_UID, 1, {"user": ME, "unlock_key": key,
                                                       "tier": tier, "generation": old_generation})["authorized"])
                D.verb_lock(MY_UID, 1, {"user": ME})
                # Reopen with the identical observable tier/expiry. A generation makes
                # the old in-flight read distinguishable without extending the window.
                self.open(tier, key=key)
                D._unlocks[ME][key] = D._unlocks[ME][key]._replace(generation="b" * 48)
                after = D.verb_window_snapshot(MY_UID, 1, {"user": ME, "tier": tier, "unlock_key": key})
                self.assertEqual((after["tier"], after["expires_at"]),
                                 (before["tier"], before["expires_at"]))
                self.assertNotEqual(after["generation"], old_generation)
                self.assertFalse(D.verb_authz(MY_UID, 1, {"user": ME, "unlock_key": key,
                                                        "tier": tier, "generation": old_generation})["authorized"])
                self.assertTrue(D.verb_authz(MY_UID, 1, {"user": ME, "unlock_key": key,
                                                       "tier": tier, "generation": after["generation"]})["authorized"])
                D.verb_lock(MY_UID, 1, {"user": ME})

    def test_touch_extends_a_window_of_that_tier(self):
        self.open("host", ago=600)
        r = self.touch("host")
        self.assertEqual((r["ok"], r["expires_at"]), (True, int(self.clock.now + D.UNLOCK_TTL)))
        self.assertEqual(D._unlocks[ME][None][2], "host")

    def test_a_host_window_does_not_serve_root_and_is_left_alone(self):
        self.open("host", ago=600)
        before = D._unlocks[ME][None]
        r = self.touch("root")
        self.assertFalse(r["ok"])
        self.assertEqual(D._unlocks[ME][None], before)                    # neither extended nor ended
        self.assertEqual(self.audit[-1][3], "insufficient-tier")

    def test_a_root_window_serves_host_and_keeps_its_tier(self):
        self.open("root")
        self.assertTrue(self.touch("host")["ok"])
        self.assertEqual(D._unlocks[ME][None][2], "root")

    def test_only_keyed_touch_returns_the_window_generation(self):
        self.open("host", key="browser-a")
        keyless = self.touch("host")
        self.assertTrue(keyless["ok"])
        self.assertNotIn("generation", keyless)
        self.assertNotIn("generation", self.touch("host", unlock_key="wrong"))
        keyed = self.touch("host", unlock_key="browser-a")
        self.assertEqual(keyed["generation"], D._unlocks[ME]["browser-a"].generation)

    def test_authz_has_open_insufficient_tier_and_closed_results(self):
        self.open("host", key="browser-a")
        opened = self.touch("host", unlock_key="browser-a")
        valid = D.verb_authz(MY_UID, 1, {"user": ME, "tier": "host", "generation": opened["generation"],
                                          "unlock_key": "browser-a"})
        self.assertTrue(valid["ok"])
        insufficient = D.verb_authz(MY_UID, 1, {"user": ME, "tier": "root", "generation": opened["generation"],
                                                 "unlock_key": "browser-a"})
        self.assertFalse(insufficient["ok"])
        self.assertIn("root", insufficient["error"])
        closed = D.verb_authz(MY_UID, 1, {"user": ME, "tier": "host", "generation": "old-generation",
                                           "unlock_key": "browser-a"})
        self.assertFalse(closed["ok"])
        self.assertIn("not unlocked", closed["error"])

    def test_registration_and_counter_updates_serialize_with_revoke(self):
        for verb, internal, request in (
            (D.verb_finish_registration, "_finish_registration",
             {"user": ME, "token": "synthetic", "credential": {}}),
            (D.verb_finish_assertion, "_finish_assertion",
             {"user": ME, "credential": {}, "unlock_key": "browser-a"}),
        ):
            entered, release, revoked = threading.Event(), threading.Event(), threading.Event()
            failures = []

            def transaction(*_args):
                entered.set()
                if not release.wait(2):
                    raise AssertionError("transaction was not released")
                return {"ok": True}

            def revoke(*_args):
                revoked.set()
                return {"ok": True}

            def run(call):
                try:
                    call()
                except Exception as e:
                    failures.append(e)

            with mock.patch.object(D, internal, side_effect=transaction), \
                 mock.patch.object(D, "_revoke_credential", side_effect=revoke):
                first = threading.Thread(target=run, args=(lambda: verb(MY_UID, 1, request),))
                first.start()
                self.assertTrue(entered.wait(2))
                second = threading.Thread(target=run, args=(lambda: D.verb_revoke_credential(
                    MY_UID, 1, {"user": ME, "credential_id": "synthetic"}),))
                second.start()
                self.assertFalse(revoked.wait(0.05))
                release.set()
                first.join(2)
                second.join(2)
                self.assertFalse(first.is_alive() or second.is_alive())
                self.assertTrue(revoked.is_set())
                self.assertEqual(failures, [])

    def test_touch_never_goes_past_the_absolute_end(self):
        self.open("host")
        start = D._unlocks[ME][None][0]
        while True:
            self.clock.now += D.UNLOCK_TTL - 1
            r = self.touch("host")
            if not r["ok"]:
                break
            self.assertLessEqual(r["expires_at"], start + D.UNLOCK_ABSOLUTE_MAX)
        self.assertGreaterEqual(self.clock.now, start + D.UNLOCK_ABSOLUTE_MAX - D.UNLOCK_TTL)
        self.assertFalse(self.status()["unlocked"])

    def test_unknown_tiers_are_refused(self):
        self.open("root")
        for tier in ("admin", "", "ROOT", None):
            with self.assertRaises(D.BadRequest):
                self.touch(tier)

    def test_another_browsers_key_does_not_see_the_window(self):
        self.open("host", key="k-mine")
        mine = self.status(unlock_key="k-mine")
        self.assertTrue(mine["unlocked"])
        self.assertNotIn("generation", mine)
        other = self.status(unlock_key="k-other")
        self.assertFalse(other["unlocked"])
        self.assertNotIn("generation", other)
        self.assertFalse(self.status(unlock_key="")["unlocked"])
        self.assertFalse(self.touch("host", unlock_key="k-other")["ok"])
        keyless = self.status()
        self.assertTrue(keyless["unlocked"])  # preserve CLI status, but never expose the browser pin
        self.assertNotIn("generation", keyless)

    def test_internal_window_snapshot_requires_the_owners_browser_key_and_does_not_extend(self):
        self.open("root", key="browser-a", ago=60)
        self.open("host", key="host-browser")
        before = D._unlocks[ME]["browser-a"]
        for request in ({"user": ME, "tier": "root"},
                        {"user": ME, "tier": "root", "unlock_key": "browser-b"},
                        {"user": ME, "unlock_key": "host-browser", "tier": "root"}):
            with self.subTest(request=request):
                result = D.verb_window_snapshot(MY_UID, 1, request)
                self.assertFalse(result["ok"])
                self.assertNotIn("generation", result)
        with self.assertRaises(PermissionError):
            D.verb_window_snapshot(OTHER_UID, 1, {"user": ME, "unlock_key": "browser-a", "tier": "root"})
        self.clock.now += 10
        result = D.verb_window_snapshot(MY_UID, 1, {
            "user": ME, "unlock_key": "browser-a", "tier": "root"})
        self.assertEqual(result, {"ok": True, "unlocked": True, "expires_at": int(before.expires_at),
                                  "generation": before.generation, "tier": "root"})
        self.assertEqual(D._unlocks[ME]["browser-a"], before)

    def test_a_root_window_and_a_request_without_the_browsers_key(self):
        """A request straight to the backend (no key header) comes with an empty key: refused even for
        host under an open root window; the browser that unlocked, and no key at all, pass."""
        self.open("root", key="k-mine")
        r = self.touch("host", unlock_key="")
        self.assertFalse(r["ok"])
        self.assertEqual(self.audit[-1][3], "not-unlocked")
        self.assertTrue(self.touch("host", unlock_key="k-mine")["ok"])
        self.assertTrue(self.touch("host")["ok"])
        self.assertFalse(self.touch("root", unlock_key="")["ok"])

    def test_lock_ends_the_window(self):
        self.open("root")
        self.assertEqual(D.verb_lock(MY_UID, 1, {"user": ME}), {"ok": True})
        self.assertNotIn(ME, D._unlocks)
        self.assertEqual(self.revoked, [ME])
        self.assertFalse(self.status()["unlocked"])

    def test_root_codex_display_protected_registration_report_and_read(self):
        self.open("root", key="display-key")
        pane = {"pane": "%42", "tty": "/dev/pts/42", "tty_nr": 1234,
                "pane_pid": 77, "pane_starttime": 111}
        with patch.object(D, "_codex_display_pane") as pane_lookup:
            with self.assertRaises(PermissionError):
                D.verb_codex_display_register(0, 1, {
                    "user": ME, "session": "aabb00112233", "generation": "a" * 48,
                    "unlock_key": "display-key"})
            denied = D.verb_codex_display_register(MY_UID, 1, {
                "user": ME, "session": "aabb00112233", "generation": "a" * 48,
                "unlock_key": "another-browser"})
            self.assertFalse(denied["ok"])
            pane_lookup.assert_not_called()
        with patch.object(D, "_codex_display_pane", return_value=pane):
            registered = D.verb_codex_display_register(MY_UID, 1, {
                "user": ME, "session": "aabb00112233", "generation": "a" * 48,
                "unlock_key": "display-key"})
        self.assertEqual(registered, {"ok": True})
        early = D.verb_codex_display_read(MY_UID, 1, {
            "user": ME, "session": "aabb00112233", "generation": "a" * 48,
            "unlock_key": "display-key"})
        self.assertEqual(early, {"ok": True, "known": False})
        self.assertIsNotNone(D._codex_root_display_store.binding(MY_UID, "aabb00112233"))

        with patch.object(D, "_codex_display_window_current", return_value=True), \
             patch.object(D, "_codex_display_pane", return_value=pane), \
             patch.object(D, "_codex_display_child_is_pane", return_value=True):
            with self.assertRaises(PermissionError):
                D.verb_codex_display_report(MY_UID, 2, {"user": ME})
            reported = D.verb_codex_display_report(0, 2, {
                "user": ME, "session": "aabb00112233", "pane": "%42", "pid": 4242,
                "starttime": 456, "thread": "019a0000-0000-7000-8000-000000000001",
                "model": "gpt-6-luna", "mode": None})
            self.assertEqual(reported, {"ok": True})
            result = D.verb_codex_display_read(MY_UID, 1, {
                "user": ME, "session": "aabb00112233", "generation": "a" * 48,
                "unlock_key": "display-key"})
        self.assertEqual(result, {"ok": True, "known": True, "model": "gpt-6-luna", "mode": None})
        stale = D.verb_codex_display_read(MY_UID, 1, {
            "user": ME, "session": "aabb00112233", "generation": "b" * 48,
            "unlock_key": "display-key"})
        self.assertEqual(stale, {"ok": False, "error": "window authorization expired"})
        replacement = {**pane, "pane": "%43", "pane_pid": 78, "pane_starttime": 112}
        with patch.object(D, "_codex_display_window_current", return_value=True), \
             patch.object(D, "_codex_display_pane", return_value=replacement):
            unknown = D.verb_codex_display_read(MY_UID, 1, {
                "user": ME, "session": "aabb00112233", "generation": "a" * 48,
                "unlock_key": "display-key"})
        self.assertEqual(unknown, {"ok": True, "known": False})
        self.assertIsNone(D._codex_root_display_store.binding(MY_UID, "aabb00112233"))
        D.verb_lock(MY_UID, 1, {"user": ME})
        self.assertIsNone(D._codex_root_display_store.binding(MY_UID, "aabb00112233"))

    @unittest.skipIf(os.geteuid() == 0, "requires ordinary uid and isolated tmux")
    def test_root_codex_display_matches_live_pane_pid_tty_and_starttime(self):
        if subprocess.run(["sh", "-c", "command -v tmux >/dev/null"], check=False).returncode:
            self.skipTest("tmux unavailable")
        with tempfile.TemporaryDirectory(prefix="unlockd-codex-pane-") as tmp:
            root = Path(tmp)
            tmux_sock = str(root / "tmux.sock")
            home = root / "codex-home"
            rollout_dir = home / "sessions" / "2026" / "12" / "13"
            rollout_dir.mkdir(parents=True)
            thread = "019a0000-0000-7000-8000-000000000001"
            rollout = rollout_dir / f"rollout-{thread}.jsonl"
            rollout.write_text(json.dumps({"type": "session_meta", "payload": {"id": thread}}) + "\n")
            pidfile = root / "pid"
            child_script = root / "hold_rollout.py"
            child_script.write_text("import os,sys,time; f=open(sys.argv[1],'rb'); "
                                    "open(sys.argv[2],'w').write(str(os.getpid())); time.sleep(60)\n")
            env = dict(os.environ, CODEX_HOME=str(home))
            session = "fixture"
            subprocess.run(["tmux", "-S", tmux_sock, "new-session", "-d", "-s", session],
                           check=True, env=env, capture_output=True)
            try:
                command = "python3 " + shlex.quote(str(child_script)) + " " + shlex.quote(str(rollout)) + " " + shlex.quote(str(pidfile))
                subprocess.run(["tmux", "-S", tmux_sock, "send-keys", "-t", session, command, "Enter"],
                               check=True, env=env, capture_output=True)
                deadline = real_time.monotonic() + 4
                while not pidfile.exists() and real_time.monotonic() < deadline:
                    real_time.sleep(0.02)
                self.assertTrue(pidfile.exists(), "synthetic pane process did not start")
                pid = int(pidfile.read_text())
                pane_id, tty, pane_pid = subprocess.check_output(
                    ["tmux", "-S", tmux_sock, "display-message", "-p", "-t", session,
                     "#{pane_id}|#{pane_tty}|#{pane_pid}"], env=env, text=True).strip().split("|")
                pane_proc = D._codex_display_proc(int(pane_pid))
                pane_stat = os.stat(tty)
                pane = {"pane": pane_id, "tty": tty, "tty_nr": D._codex_display_dev(pane_stat.st_rdev),
                        "pane_pid": int(pane_pid), "pane_starttime": pane_proc["starttime"]}
                binding = {**pane, "generation": "a" * 48}
                process = D._codex_display_proc(pid)
                with patch.object(D, "_codex_display_pane", return_value=pane):
                    self.assertTrue(D._codex_display_child_is_pane(ME, "aabb00112233", binding, process))
                    self.assertFalse(D._codex_display_child_is_pane(
                        ME, "aabb00112233", binding, {**process, "starttime": process["starttime"] + 1}))
                    self.assertFalse(D._codex_display_child_is_pane(
                        ME, "aabb00112233", {**binding, "pane": "%999"}, process))
            finally:
                subprocess.run(["tmux", "-S", tmux_sock, "kill-server"], check=False, capture_output=True, env=env)

    def test_who_may_mint_a_registration_token(self):
        with self.assertRaises(PermissionError):
            D.verb_mint_registration_token(MY_UID, 1, {"user": ME, "tier": "root"})     # root only
        with self.assertRaises(PermissionError):
            D.verb_mint_registration_token(OTHER_UID, 1, {"user": ME, "tier": "host"})  # not someone else's
        self.assertEqual(D._reg_tokens, {})
        mine = D.verb_mint_registration_token(MY_UID, 1, {"user": ME, "tier": "host"})
        rooted = D.verb_mint_registration_token(0, 1, {"user": ME, "tier": "root"})
        self.assertEqual(D._reg_tokens[mine["token"]]["tier"], "host")
        self.assertEqual(D._reg_tokens[rooted["token"]]["tier"], "root")
        self.assertEqual(mine["expires_at"], int(self.clock.now + D.REG_TOKEN_TTL))
        self.assertNotEqual(mine["token"], rooted["token"])
        self.assertGreaterEqual(len(mine["token"]), 40)


if __name__ == "__main__":
    unittest.main()
