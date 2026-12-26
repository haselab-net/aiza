"""自宅の PC (the deployment notes): the registration text, the store, the ssh config, registering and ending one.

    python3 -m unittest discover -s tests -p 'test_home_pc.py' -v
"""
import base64
import contextlib
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import types
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from test_shared_search import B

hp = B.hp


def key(c):
    return "ssh-ed25519 " + base64.b64encode(b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20" + c.encode() * 32).decode()


FIELDS = {"v": 1, "reg": "0" * 32, "slot": 1, "os": "windows", "account": "山田 太郎", "admin": False,
          "tunnel_key": key("t"), "host_key": key("h"), "sshd_port": 22022,
          "paths": dict(hp.WINDOWS_PATHS)}


def text(d=None, raw=None, **kw):
    body = raw if raw is not None else json.dumps(dict(FIELDS if d is None else d, **kw), ensure_ascii=False).encode()
    b = base64.urlsafe_b64encode(body).decode().rstrip("=")
    return f"AIZAHOME1.{b}.{hashlib.sha256(b.encode()).hexdigest()[:8]}"


def slot(state="active", **kw):
    s = {"state": state, "reg": "0" * 32, "label": "家の PC", "os": "windows", "port": 41001, "created": 1, "changed": 1}
    if state != "pending":
        s.update({k: FIELDS[k] for k in ("account", "admin", "sshd_port", "host_key", "paths")})
    if state == "revoking":
        s["revoke"] = {"stop": None, "mux": False, "key": False, "root": False}
    if state == "revoked":
        s = {k: s[k] for k in ("state", "reg", "port", "created", "changed")}
    return dict(s, **kw)


class Text(unittest.TestCase):
    """B9."""

    def test_read(self):
        t = text()
        self.assertEqual(hp.parse_text(t), FIELDS)
        self.assertEqual(hp.parse_text("\r\n " + "\r\n".join(t[i:i + 60] for i in range(0, len(t), 60)) + " \n"), FIELDS)

    def test_refused(self):
        t = text()
        bad = {"cut": t[:-20], "tail": t + "0", "other head": t.replace("HOME1", "HOME2"), "none": None, "empty": "",
               "long": text(account="x" * 5000), "not json": text(raw=b"\xff\xfe"), "list": text(raw=b"[]"),
               "deep": text(raw=b"[" * 2900), "twice": text(raw=json.dumps(FIELDS)[:-1].encode() + b', "slot": 2}'),
               "more": text(extra=1), "v2": text(v=2), "v true": text(v=True)}
        less = dict(FIELDS)
        del less["admin"]
        bad["less"] = text(less)
        for k, values in {
            "reg": ["", "0" * 31, "G" * 32, 1], "slot": [0, 4, "1", True, 1.0], "os": ["linux", None],
            "account": ["", "a" * 105, "-oProxyCommand=x", "!a", " a", "a ", 'a"b', "a'b", "a\nb", "a\\b", "a%b", "$(id)", "a;b",
                        "a|b", "a`b", "a\u202eb", "a\x00b", "a:b", 5],
            "admin": [0, "true", None],
            "tunnel_key": ["ssh-rsa AAAA", key("t") + " me", 'command="x" ' + key("t"), key("t")[:-4], key("h"), "", None],
            "host_key": [key("h") + "\n" + key("x"), "x"], "sshd_port": [22, 1023, 65536, "22022", True],
            "paths": [{}, {**FIELDS["paths"], "claude": "/c/a/claude"}, {**FIELDS["paths"], "x": "/a"}, *({**FIELDS["paths"], "bash": p} for p in (
                "bash", "/a b", "/a/../b", "/a;id", "/" + "a" * 201, "C:/x", "/a\n", 3))],
        }.items():
            for v in values:
                bad[f"{k}={str(v)[:30]!r}"] = text(**{k: v})
        for name, t in bad.items():
            with self.subTest(name), self.assertRaises(hp.Refused):
                hp.parse_text(t)


class Tmp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = hp.Store(self.root / ".aiza-home")


class Store(Tmp):
    def test_modes_and_ways(self):
        s = self.store
        self.assertEqual(s.slots(), {})
        s.put(1, slot("pending"))
        pub = s.make_key(1)
        s.put(1, slot())
        s.pin_host(1, FIELDS["host_key"])
        self.assertEqual(s.public_key(1), pub)
        self.assertEqual(stat.S_IMODE(os.stat(s.dir).st_mode), 0o700)
        for f in os.listdir(s.dir):
            self.assertEqual(stat.S_IMODE(os.stat(s.path(f)).st_mode), 0o600, f)
        for back in (slot("pending"), slot("pending", reg="1" * 32), slot("revoked")):
            with self.assertRaises(ValueError):
                s.put(1, back)
        s.put(1, slot("revoking"))
        for back in (slot(), slot("pending"), slot("pending", reg="1" * 32)):
            with self.assertRaises(ValueError):
                s.put(1, back)
        s.put(1, slot("revoked"))
        self.assertTrue(s.drop_key(1))
        self.assertNotIn("Host home1", Path(s.path("ssh_config")).read_text())
        for back in (slot(), slot("revoking"), slot("pending")):
            with self.assertRaises(ValueError):
                s.put(1, back)
        s.put(1, slot("pending", reg="1" * 32))       # another registration takes the slot

    def test_what_is_not_in_form_is_not_used(self):
        s = self.store
        s.put(1, slot("pending"))
        f = Path(s.path("machines.json"))
        for change in ({"state": "ok"}, {"extra": 1}, {"port": "41001"}, {"account": "a;b"}, {"label": "x" * 41},
                       {"revoke": {}}, {"admin": 1}, {"reg": "x"}):
            f.write_text(json.dumps({"v": 1, "slots": {"1": slot(**change), "2": slot(), "9": slot()}}))
            self.assertEqual(set(s.slots()), {"2"}, change)
        for whole in ("", "[]", '{"v": 2, "slots": {}}', '{"v": 1, "slots": {}, "slots": {}}'):
            f.write_text(whole)
            with self.assertRaises(ValueError):
                s.slots()

    def test_links_and_open_modes_are_refused(self):
        s = self.store
        s.put(1, slot("pending"))
        f = Path(s.path("machines.json"))
        os.chmod(f, 0o644)
        with self.assertRaises(OSError):
            s.slots()
        os.chmod(f, 0o600)
        f.rename(self.root / "elsewhere")
        f.symlink_to(self.root / "elsewhere")
        with self.assertRaises(OSError):
            s.slots()
        os.chmod(s.dir, 0o755)
        with self.assertRaises(OSError):
            s.put(2, slot("pending"))


class SshConfig(Tmp):
    """B8: the narrow settings hold for each of the three ways out, whatever is on their command line."""
    WANT = {"batchmode": "yes", "identitiesonly": "yes", "identityagent": "none", "forwardagent": "no", "forwardx11": "no",
            "clearallforwardings": "yes", "stricthostkeychecking": "true", "globalknownhostsfile": "none",
            "updatehostkeys": "false", "permitlocalcommand": "no", "passwordauthentication": "no",
            "kbdinteractiveauthentication": "no", "preferredauthentications": "publickey", "tunnel": "false",
            "hostname": "127.0.0.1", "port": "41001", "user": "山田 太郎", "hostkeyalias": "home1"}

    def resolved(self, options):
        r = subprocess.run(["ssh", "-G", *options, "home1"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = {}
        for line in r.stdout.splitlines():
            k, _, v = line.partition(" ")
            out.setdefault(k, []).append(v)
        return out

    def test_ssh_agent_scp(self):
        self.store.put(1, slot("pending"))
        self.store.put(1, slot())
        entry = {"home": True, "active": True, "tmux": "/usr/bin/tmux", "agent_python": "/usr/bin/python3"}
        seen = {}

        def popen(argv, **kw):
            seen["agent"] = argv
            raise OSError("not here")

        def run(argv, timeout, **kw):
            seen["scp"] = argv
            return subprocess.CompletedProcess(argv, 1, b"", b"")
        with mock.patch.object(B, "HOME_STORE", self.store), mock.patch.object(B, "SSH_MACHINES", {"home1": entry}), \
                mock.patch.object(B, "_home_gate", lambda *a: None), mock.patch.object(B, "ssh_control_path", lambda live=False: "none"), \
                mock.patch.object(B, "_ssh_run", lambda *a, **k: subprocess.CompletedProcess([], 0, "", "")), \
                mock.patch.object(B, "_ssh_subprocess_run", run):
            seen["ssh"] = B._ssh_argv("home1", "true")
            with mock.patch.object(B.subprocess, "Popen", popen), contextlib.suppress(OSError):
                B.SshAgent("home1")._start()
            with contextlib.suppress(RuntimeError):
                B.save_inbox_attachment("a" * 12, {"tmux_location": "ssh:home1"}, "a.txt", b"x")
            seen["stop"] = B._home_ssh_plain("1", "-o", "ControlPath=none") + ["x"]
        self.assertEqual(set(seen), {"ssh", "agent", "scp", "stop"})
        for way, argv in seen.items():
            options = []
            for i, a in enumerate(argv):
                if a in ("-F", "-o"):
                    options += [a, argv[i + 1]]
            self.assertEqual(options[:2], ["-F", self.store.path("ssh_config")], way)
            got = self.resolved(options)
            for k, v in self.WANT.items():
                self.assertEqual(got[k], [v], (way, k))
            self.assertEqual(got["identityfile"], [self.store.path("key-1")], way)
            self.assertEqual(got["userknownhostsfile"], [self.store.path("known_hosts-1")], way)
            for k in ("proxycommand", "proxyjump", "remoteforward", "localforward", "dynamicforward"):
                self.assertNotIn(k, got, way)

    def test_only_a_usable_one_is_there(self):
        self.store.put(2, slot("pending"))
        self.assertNotIn("Host", Path(self.store.path("ssh_config")).read_text())


class Rig(Tmp):
    """A stand-in for root's tool and for ssh."""

    def setUp(self):
        super().setUp()
        self.calls, self.runs, self.root_fails, self.stop_rc = [], [], set(), 0
        self.open_window = True
        self.template = self.root / "home-join.cmd"
        self.template.write_bytes(b"@echo off\r\nset P=@@AIZA_HOME_PARAMS@@\r\n")
        names = {f"home{n}": {"home": True, "active": False, "tmux": "/nonexistent/tmux", "bash": "/nonexistent/bash",
                              "claude": "/nonexistent/claude"} for n in hp.SLOTS}
        presets = dict(B.TMUX_PRESETS)
        for m in names:
            for p in ("shell", "claude-tui", "claude-login"):
                presets[f"{p}-{m}"] = {"command": ["/nonexistent/x"], "location": f"ssh:{m}"}
        self.metas = {}

        self.root_has, self.master, self.timers = [], False, []

        def tool(cmd, n=None, stdin=None):
            self.calls.append((cmd, n and str(n), stdin))
            if cmd in self.root_fails:
                raise hp.ToolError("partial" if cmd == "remove" else "full")
            if cmd in ("reserve", "remove"):
                self.root_has = [{"slot": 1, "listener": "tunnel"}] if cmd == "reserve" else []
            return {"reserve": {"slot": 1, "port": 41001, "tunnel_user": "aizahome", "ssh_host": "gate.example",
                                "ssh_port": 22, "ssh_hostkeys": [key("s")], "expires": 0},
                    "add": {"slot": 1, "port": 41001}, "remove": {}, "status": {"slots": self.root_has}}[cmd]

        def run(argv, timeout, *a, **kw):
            self.runs.append(argv)
            if "exit" in argv:
                self.master = False
            rc = self.stop_rc if "aiza-home stop-all" in argv[-1] else (0 if self.master else 1) if "check" in argv else 0
            return subprocess.CompletedProcess(argv, rc, "", "")
        for name, v in {
            "HOME_STORE": self.store, "HOME_TEMPLATE": self.template, "SSH_MACHINES": names, "TMUX_PRESETS": presets,
            "home_pc_possible": lambda: True, "_home_window_open": lambda: self.open_window,
            "_ssh_subprocess_run": run, "_ssh_subprocess_run_capped": run, "ssh_control_path": lambda live=False: "none",
            "_home_status_cache": [0.0, None], "_home_retry": {}, "_home_lock": threading.RLock(),
            "threading": types.SimpleNamespace(**{**vars(threading), "Timer": self.timer}), "ssh_reachable": lambda m, wait=True: True,
            "home_session_dirs": lambda: [Path(s) for s in self.metas], "load_meta": lambda s: self.metas.get(s),
            "save_meta": lambda s, m: self.metas.__setitem__(s, m), "append_event": lambda *a, **k: {},
            "_cards_orphan": lambda s: None, "_record_session_end": lambda s, m: m.update(stopped=True),
        }.items():
            p = mock.patch.object(B, name, v)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(hp, "tool", tool)
        p.start()
        self.addCleanup(p.stop)

    def timer(self, wait, fn, args=()):
        t = mock.Mock(start=lambda: self.timers.append((wait, lambda: fn(*args))))
        return t

    def registered(self):
        B.home_start("家の PC")
        d = dict(FIELDS, reg=self.store.slots()["1"]["reg"])
        B.home_register(text(d), True)
        return d


class Life(Rig):
    """Start, register, check, end."""

    def test_the_script(self):
        got = B.home_start("家の PC")
        data = base64.b64decode(got["script"])
        self.assertNotIn(hp.MARK, data)
        p = json.loads(base64.b64decode(data.split(b"set P=")[1].split(b"\r\n")[0]))
        s = self.store.slots()["1"]
        self.assertEqual((p["reg"], p["slot"], p["port"], p["backend_key"]), (s["reg"], 1, 41001, self.store.public_key(1)))
        self.assertEqual(set(p["files"]), set(hp.FILES))
        self.assertNotIn(b"@RULE@", base64.b64decode(p["files"]["aiza-task-hook"]))
        self.assertIn("PermissionRequest", json.loads(base64.b64decode(p["files"]["settings.json"]))["hooks"])
        hooks = json.loads(base64.b64decode(p["files"]["settings.json"]))["hooks"]
        commands = [h["command"] for groups in hooks.values() for g in groups for h in g["hooks"]]
        self.assertTrue(commands and all(c.startswith("/c/ProgramData/aiza-home/bin/aiza-") for c in commands), commands)
        self.assertNotIn(b"PRIVATE", data + base64.b64decode(json.dumps(p).encode() and base64.b64encode(json.dumps(p).encode())))
        again = B.home_start("家の PC")
        self.assertEqual(self.store.slots()["1"]["reg"], s["reg"])          # goes on, the same registration
        self.assertEqual(again["script"], got["script"])

    def test_register_asks_first_then_opens(self):
        B.home_start("家の PC")
        reg = self.store.slots()["1"]["reg"]
        for wrong in ({}, {"reg": reg, "slot": 2}, {"reg": reg, "os": "mac"}):
            with self.assertRaises(hp.Refused):
                B.home_register(text(**wrong), True)
        for understood in (None, False, "yes", 1):
            got = B.home_register(text(reg=reg, admin=True), understood)
            self.assertEqual(got["confirm"]["admin"], True)
        self.assertNotIn("add", [c[0] for c in self.calls])
        self.assertFalse(B.home_active("home1"))
        B.home_register(text(reg=reg), True)
        self.assertIn(("add", "1", FIELDS["tunnel_key"] + "\n"), self.calls)
        self.assertTrue(B.home_active("home1"))
        self.assertEqual(B.TMUX_PRESETS["claude-tui-home1"]["command"], ["/c/ProgramData/aiza-home/bin/claude"])
        self.assertIn("/c/ProgramData/aiza-home/python/python.exe -u C:/ProgramData/aiza-home/bin/aiza-agent ",
                      B.SshAgent("home1")._remote_command())
        self.assertEqual(Path(self.store.path("known_hosts-1")).read_text(), f"home1 {FIELDS['host_key']}\n")
        with self.assertRaises(hp.Refused):
            B.home_register(text(reg=reg), True)                # once
        with self.assertRaises(hp.Refused):
            B.home_start("もう1台")                              # the slot's own registration first ends

    def test_check(self):
        d = self.registered()
        good = {"v": 1, "reg": d["reg"], "account": d["account"], "admin": False, "elevated": False, "tmux": True}
        with mock.patch.object(B, "require_unlock_if_outside_sandbox", lambda *a, **k: "g"), \
                mock.patch.object(B, "_claude_auth_status_ssh", lambda m: {"loggedIn": True, "email": "a@example"}):
            for out, same in ((good, True), ({**good, "reg": "f" * 32}, False), ({**good, "account": "x"}, False),
                              ({**good, "elevated": True}, False), ({**good, "more": 1}, False), ([], False)):
                with mock.patch.object(B, "_ssh_invoke", lambda *a, **k: subprocess.CompletedProcess([], 0, json.dumps(out), "")):
                    got = B.home_check(1)
                self.assertEqual((got["connected"], got["same"]), (True, same))
                self.assertNotIn("example", json.dumps(got))
            # an administrator's: its ssh is elevated
            slots = B._home_slots()
            slots["1"] = {**slots["1"], "admin": True}
            for more, same in (({"admin": True, "elevated": True}, True), ({"admin": True}, True),
                               ({"elevated": True}, False), ({"admin": True, "elevated": "x"}, False)):
                with mock.patch.object(B, "_home_slots", lambda: slots), mock.patch.object(
                        B, "_ssh_invoke", lambda *a, **k: subprocess.CompletedProcess([], 0, json.dumps({**good, **more}), "")):
                    self.assertEqual(B.home_check(1)["same"], same, more)
            with mock.patch.object(B, "_ssh_invoke", lambda *a, **k: subprocess.CompletedProcess([], 255, "", "")):
                self.assertEqual(B.home_check(1), {"connected": False})

    def test_check_asks_the_login_of_one_that_just_answered(self):
        # 2026-12-25: its reach was forgotten and probed anew behind, and a slow PC's login read as "not known"
        d = self.registered()
        good = {"v": 1, "reg": d["reg"], "account": d["account"], "admin": False, "elevated": False, "tmux": True}
        for status, want in (('{"loggedIn": true}', True), ('{"loggedIn": false}', False), ("?", None)):
            def invoke(m, cmd, **k):
                return subprocess.CompletedProcess([], 0, json.dumps(good) if cmd.endswith("probe") else status, "")
            with mock.patch.object(B, "require_unlock_if_outside_sandbox", lambda *a, **k: "g"), \
                    mock.patch.object(B, "_ssh_invoke", invoke), \
                    mock.patch.object(B, "_ssh_reachable_probe", side_effect=AssertionError("asked again")):
                self.assertIs(B.home_check(1)["logged_in"], want)

    def test_the_page_names_the_command_by_its_path(self):
        # it is on no PATH: by its name alone neither PowerShell nor cmd finds it
        js = (Path(B.__file__).resolve().parent.parent / "static" / "i18n.js").read_text(encoding="utf-8")
        said = re.findall(r"(\S*)aiza-home (?:remove|on)\b", js)
        self.assertEqual(len(said), 9)
        for before in said:
            self.assertTrue(before.endswith(r"C:\\ProgramData\\aiza-home" + "\\\\"), before)

    def test_the_list_without_the_window(self):
        self.registered()
        full = B.home_pc_list()
        self.assertEqual(full["slots"][0]["label"], "家の PC")
        self.open_window = False
        got = B.home_pc_list()
        self.assertEqual(got["slots"], [{"slot": 1, "state": "active"}])
        self.assertTrue(got["locked"])
        self.assertIsNone(B.home_machines_for_form()[0]["label"])

    # ---- A4 ----

    def test_revoke(self):
        d = self.registered()
        self.metas = {"a" * 12: {"id": "a" * 12, "tmux_location": "ssh:home1", "home_reg": d["reg"], "skip_permissions": True},
                      "b" * 12: {"id": "b" * 12, "tmux_location": "container"}}
        self.runs.clear()
        self.assertEqual(B.home_revoke(1), {"state": "revoked", "left": [], "stopped": True})
        far = [r for r in self.runs if r[-1] not in ("home1",)]
        self.assertEqual([r[-2:] for r in far], [["home1", f"/c/ProgramData/aiza-home/bin/aiza-home stop-all; r=$?; {B.HOME_CHAT_CLEAR}; exit $r"]])
        self.assertFalse(B.home_active("home1"))
        self.assertFalse(self.store.has_key(1))
        self.assertTrue(self.metas["a" * 12]["stopped"])
        self.assertNotIn("stopped", self.metas["b" * 12])
        self.assertEqual(B._ssh_run("home1", ["true"]).returncode, 1)      # the window is open: still no
        self.assertEqual(set(self.store.slots()["1"]), {"state", "reg", "port", "created", "changed"})
        kept = b"".join(p.read_bytes() for p in Path(self.store.dir).iterdir())     # nowhere in the folder
        for gone in ("家の PC", d["account"], d["host_key"], "aiza-home/bin"):
            self.assertNotIn(gone.encode(), kept)
        self.assertEqual(B.home_pc_list()["slots"], [{"slot": 1, "state": "revoked"}])      # with the window open
        n = len(self.runs)
        self.assertEqual(B.home_revoke(1)["state"], "revoked")
        self.assertEqual(len(self.runs), n)
        self.registered()                                                  # another PC in the same slot
        with mock.patch.object(B, "CLAUDE_TUI_PRESETS", B.CLAUDE_TUI_PRESETS | {"claude-tui-home1"}), \
                mock.patch.object(B, "list_sessions", lambda *a: []), self.assertRaises(ValueError) as e:
            B.create_session("claude-tui-home1", "x", replace_session="a" * 12, resume="c" * 36)
        self.assertIn("登録をやめた", str(e.exception))

    def test_revoke_goes_on_when_a_step_fails(self):
        self.registered()
        self.stop_rc, self.root_fails = 1, {"remove"}
        self.assertEqual(B.home_revoke(1), {"state": "revoking", "left": ["root"], "stopped": False})
        self.assertFalse(self.store.has_key(1))
        self.assertFalse(B.home_active("home1"))
        B._home_apply()
        self.assertFalse(B.home_active("home1"))
        self.assertEqual(B.home_pc_list()["slots"][0]["left"], ["root"])
        self.root_fails = set()
        self.runs.clear()
        B.home_startup()                                                   # as this backend starts again
        self.assertEqual(self.store.slots()["1"]["state"], "revoked")
        self.assertFalse([r for r in self.runs if "stop-all" in r[-1]])

    def test_revoke_when_nothing_can_be_written(self):
        self.registered()
        with mock.patch.object(self.store, "_write", side_effect=OSError("disk")):
            got = B.home_revoke(1)
        self.assertIn("record", got["left"])
        self.assertFalse(B.home_active("home1"))
        self.assertFalse(self.store.has_key(1))
        self.assertIn(("remove", "1", None), self.calls)

    def test_a_full_disk_does_not_keep_the_connection(self):
        """The audit: nothing can be written, and root's tool fails too."""
        self.registered()
        self.master, self.root_fails = True, {"remove"}
        agent = mock.Mock(lock=contextlib.nullcontext())
        with mock.patch.object(B, "_ssh_agents", {"home1": agent}), \
                mock.patch.object(self.store, "_write", side_effect=OSError(28, "full")):
            got = B.home_revoke(1)
        self.assertEqual((got["state"], got["left"]), ("revoking", ["root", "record"]))
        self.assertFalse(self.master)
        agent._stop_locked.assert_called()
        self.assertFalse(self.store.has_key(1))
        self.assertEqual(self.store.slots()["1"]["state"], "active")       # the disk still says so
        B._home_apply()
        self.assertFalse(B.home_active("home1"))                           # with no key it is not
        self.root_fails = set()
        B.home_startup()
        self.assertEqual(self.store.slots()["1"]["state"], "revoked")

    def test_what_is_left_goes_on_by_itself(self):
        """Root's partial (a full /etc): again after 1, 2, 4 ... minutes, to an hour, until it is done."""
        self.registered()
        self.root_fails = {"remove"}
        self.open_window = False
        self.assertEqual(B.home_revoke(1)["left"], ["root"])
        self.assertEqual(B.home_revoke(1)["left"], ["root"])        # もう一度: no second timer
        waits = []
        for _ in range(8):
            (wait, fire), = self.timers
            self.timers.clear()
            waits.append(wait)
            fire()
        self.assertEqual(waits, [60, 120, 240, 480, 960, 1920, 3600, 3600])
        self.root_fails = set()
        (_, fire), = self.timers
        self.timers.clear()
        fire()
        self.assertEqual(self.store.slots()["1"]["state"], "revoked")
        self.assertEqual((self.timers, B._home_retry), ([], {}))

    def test_going_on_leaves_a_new_registration_alone(self):
        self.registered()
        self.root_fails = {"remove"}
        B.home_revoke(1)
        (_, fire), = self.timers
        self.root_fails = set()
        B.home_revoke(1)                                            # done from the page
        self.registered()
        fire()
        self.assertTrue(B.home_active("home1"))
        B._home_retry["1"] = 60                                     # even if the timer still thought it was its turn
        fire()
        self.assertTrue(B.home_active("home1"))
        self.assertEqual(B._home_retry, {})

    def test_a_connection_that_stays_is_said(self):
        self.registered()
        self.master = True
        with mock.patch.object(B, "_ssh_close_master", lambda m: True):
            self.assertEqual(B.home_revoke(1)["left"], ["mux"])
        self.assertEqual(B.home_revoke(1)["state"], "revoked")

    def test_a_broken_record_is_shown_and_can_be_ended(self):
        """The audit."""
        for broken in ("{", '{"v": 1, "slots": {"1": {"state": "active", "label": "家の PC"}}}'):
            with self.subTest(broken):
                self.registered()
                Path(self.store.path("machines.json")).write_text(broken)
                B._home_status_cache[:] = [0.0, None]
                for self.open_window in (False, True):
                    self.assertEqual(B.home_pc_list()["slots"], [{"slot": 1, "state": "unreadable"}])
                self.master = True
                self.assertEqual(B.home_revoke(1)["left"], [])
                self.assertFalse(self.master)
                self.assertFalse(self.store.has_key(1))
                self.assertEqual(B.home_pc_list()["slots"], [])
                for p in Path(self.store.dir).iterdir():
                    self.assertNotIn("家の PC", p.read_text())
                self.registered()                                          # and registered anew
                B.home_revoke(1)

    def test_a_half_made_one_can_be_dropped(self):
        B.home_start("家の PC")
        self.runs.clear()
        self.assertEqual(B.home_revoke(1)["state"], "revoked")
        self.assertEqual(self.runs, [])

    def test_only_active_is_stopped_all(self):
        self.registered()
        self.runs.clear()
        self.assertFalse(B._home_stop_all("1"))
        self.assertEqual(self.runs, [])


class Routes(Rig):
    def setUp(self):
        super().setUp()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), B.Handler)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, path, body=None, **headers):
        req = urllib.request.Request(f"http://127.0.0.1:{self.server.server_port}{path}",
                                     data=None if body is None else json.dumps(body).encode(), headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_who_may(self):
        me = {"X-Aiza-Unlock-Key": "k"}
        touched = []
        with mock.patch.object(B, "_require_unlock_touch", lambda loc: touched.append(loc) or "g"):
            for path, body in (("/home-pc", None), ("/home-pc/start", {"label": "x"}), ("/home-pc/revoke", {"slot": 1}),
                               ("/home-pc/tie", {"home": "a" * 12, "peer": "b" * 12, "understood": True}), ("/home-pc/untie", {})):
                for h in ({"X-Aiza-On-Behalf-Of": "bob"}, {"X-Aiza-Via": "email-box"}, {"X-Aiza-Root-Cli": "x"}):
                    self.assertEqual(self.call(path, body, **{**me, **h})[0], 403, (path, h))
            for path, body in (("start", {"label": "x"}), ("register", {"text": "x"}), ("check", {"slot": 1}),
                               ("tie", {"home": "a" * 12, "peer": "b" * 12, "understood": True})):
                code, got = self.call(f"/home-pc/{path}", body)
                self.assertEqual((code, got.get("unlock_required")), (403, True), path)
            self.assertEqual(self.calls, [])
            self.assertEqual(self.call("/home-pc/start", {"label": "家"}, **me)[0], 200)
            self.assertEqual(touched, ["host"])
            code, got = self.call("/home-pc/register", {"text": "x"}, **me)
            self.assertEqual(code, 409)            # a refusal said to the person: the desk is not told (400 was)
            for bad in (None, 0, 4, "1", True):
                self.assertEqual(self.call("/home-pc/revoke", {"slot": bad}, **me)[0], 400)
            code, got = self.call("/home-pc/revoke", {"slot": 1})          # its owner's login alone is enough
            self.assertEqual((code, got["state"]), (200, "revoked"))
            self.assertEqual(self.call("/home-pc/nothing", {}, **me)[0], 404)


class Possible(unittest.TestCase):
    """B5."""

    def test_where_it_is_offered(self):
        with tempfile.NamedTemporaryFile() as f, mock.patch.object(hp, "TOOL", f.name), \
                mock.patch.object(B, "MAILBOX", {"dir": "x"}), mock.patch.object(B, "SESSION_STORE_ENABLED", True):
            self.assertTrue(B.home_pc_possible())
            for name, v in (("MAILBOX", None), ("SESSION_STORE_ENABLED", False)):
                with mock.patch.object(B, name, v):
                    self.assertFalse(B.home_pc_possible())
            with mock.patch.dict(os.environ, {"AIZA_DEMO_ROOM": "1"}):
                self.assertFalse(B.home_pc_possible())
        with mock.patch.object(hp, "TOOL", "/nonexistent"):
            self.assertFalse(B.home_pc_possible())
            self.assertEqual(B.home_pc_list(), {"available": False})


class Tool(unittest.TestCase):
    def ask(self, out, rc=0, cmd="remove", n=1):
        return hp.tool(cmd, n, run=lambda argv, **k: self.argv.append(argv) or subprocess.CompletedProcess(argv, rc, out, ""))

    def test_its_words(self):
        self.argv = []
        ok = {"v": 1, "ok": True, "slot": 1, "key": True, "nft": True, "closed": 0}
        self.assertEqual(self.ask(json.dumps(ok))["closed"], 0)
        self.assertEqual(self.argv, [["sudo", "-n", hp.TOOL, "remove", "1"]])
        for out, rc, code in ((json.dumps({"v": 1, "ok": False, "code": "partial", "msg": "x"}), 2, "partial"),
                              (json.dumps({**ok, "more": 1}), 0, "internal"), (json.dumps({**ok, "slot": 2}), 0, "internal"),
                              (json.dumps(ok), 1, "internal"), ("", 1, "internal"), (json.dumps({**ok, "v": 2}), 0, "internal"),
                              (json.dumps({"v": 1, "ok": False, "code": "<b>"}), 1, "internal")):
            with self.assertRaises(hp.ToolError) as e:
                self.ask(out, rc)
            self.assertEqual(e.exception.code, code)
        for msg, said in (("登録し直した回数が多すぎます", "登録し直した回数が多すぎます"), (None, "使える枠がありません"), ("a\nb", "使える枠がありません")):
            self.assertEqual(str(hp.ToolError("full", {"msg": msg})), said)


if __name__ == "__main__":
    unittest.main()
