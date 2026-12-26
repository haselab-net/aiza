"""Claude on the ssh machines, per aiza user (the deployment notes):
every aiza user enters those machines as one shared account, so each one's
Claude runs with CLAUDE_CONFIG_DIR=~/.aiza-claude/<aiza user>. Checked here
with the "remote" machine played by a throwaway $HOME on this host (the
remote shell commands run in a local bash there; no ssh):
  - the panes (Claude, its login, a shell) are started with that directory,
    made on first use (private, seeded from the shared ~/.claude);
  - 設定's status and logout ask that directory only;
  - conversations are found in it; the shared ~/.claude's are listed too,
    marked, and resuming one copies its log over first, leaving the shared one;
  - a session from before keeps reading the shared directory;
  - the remote agent lists the directory it is asked for, and says so.

    python3 -m unittest discover -s tests -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_shared_search import B

ME = B.getpass.getuser()
OWN = f".aiza-claude/{ME}"
CONV = "11111111-2222-3333-4444-555555555555"
SHARED_CONV = "99999999-8888-7777-6666-555555555555"
AGENT = Path(__file__).resolve().parent.parent / "bin" / "aiza-agent"


class PerUserTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "remote-home"
        self.home.mkdir()
        (self.home / ".claude" / "projects" / "K").mkdir(parents=True)
        (self.home / ".claude" / "settings.json").write_text(json.dumps({"hooks": {"Stop": ["aiza"]}}))
        (self.home / ".claude" / "CLAUDE.md").write_text("shared rules\n")
        self.sessions = Path(self.tmp.name) / "sessions"
        self.execs, self.cmds = [], []

        def ssh_invoke(machine, cmd, timeout=15, text=True, connect_timeout=10, input=None):
            self.cmds.append(cmd)
            if len(cmd) > 8000:   # what cmd.exe on a Windows machine would cut
                raise AssertionError(f"remote command of {len(cmd)} characters")
            return subprocess.run(["bash", "-c", cmd], capture_output=True, text=text, timeout=30, input=input,
                                  env={"HOME": str(self.home), "PATH": "/usr/bin:/bin"})

        def tmux_exec(location, args, timeout=15):
            self.execs.append((location, args))
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

        machine = {"claude": "/c/x/claude.exe", "bash": "/usr/bin/bash", "drives": True}
        presets = {"claude-tui-m": {"command": ["/c/x/claude.exe"], "location": "ssh:m", "width": 100},
                   "claude-login-m": {"command": ["/c/x/claude.exe", "auth", "login"], "location": "ssh:m"},
                   "shell-m": {"command": ["/usr/bin/bash", "-l"], "location": "ssh:m"}}
        stubs = {
            "SSH_MACHINES": {"m": machine},
            "TMUX_PRESETS": {**B.TMUX_PRESETS, **presets},
            "PRESETS": {**B.PRESETS, **presets},
            "CLAUDE_TUI_PRESETS": B.CLAUDE_TUI_PRESETS | {"claude-tui-m"},
            "SSH_SHELL_PRESETS": B.SSH_SHELL_PRESETS | {"shell-m"},
            "HOST_SESSIONS_DIR": self.sessions,
            "session_roots": lambda: [self.sessions],
            "_ssh_invoke": ssh_invoke,
            "_ssh_agent": lambda machine: None,
            "_remote_claude_project_dir_key": lambda machine, cwd: "K",
            "resolve_ssh_workdir": lambda machine, path: "/c/w",
            "ssh_reachable": lambda machine, wait=True: True,
            "ssh_reachable_or_wake": lambda machine, *a, **k: True,
            "tmux_exec": tmux_exec,
            "tmux_query": lambda location, args, timeout=15: subprocess.CompletedProcess(
                args, 0, stdout="claude.exe|/c/w\n", stderr=""),
            "tag_tmux_owner": lambda *a: None,
            "_accept_workspace_trust_if_shown": lambda *a, **k: None,
            "_inject_claude_session_id_wrapper": lambda *a, **k: None,
            "ensure_watcher": lambda sid: None,
            "list_sessions": lambda on_behalf_of=None: [],
            "_ask_sign_pub": lambda: None,
        }
        self.saved = {n: getattr(B, n) for n in stubs}
        for n, v in stubs.items():
            setattr(B, n, v)

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        self.tmp.cleanup()

    def respawned(self):
        return [a for _, a in self.execs if a[:1] == ["respawn-pane"]][-1]

    def own(self):
        return self.home / OWN

    # -- the directory and the panes

    def test_made_on_first_use_private_and_seeded(self):
        path = B.ssh_prepare_claude_dir("m")
        self.assertEqual(path, str(self.own()))
        self.assertEqual(os.stat(self.own()).st_mode & 0o777, 0o700)
        self.assertEqual((self.own() / "CLAUDE.md").read_text(), "shared rules\n")
        settings = json.loads((self.own() / "settings.json").read_text())
        self.assertEqual(settings["hooks"], {"Stop": ["aiza"]})          # the aiza hooks come along
        self.assertTrue(settings["skipDangerousModePermissionPrompt"])
        self.assertFalse((self.own() / ".claude.json").exists())        # not logged in: no onboarding flag
        # logged in (its own credentials): the first start skips Claude's first-run screens
        # (a .claude.json longer than a Windows command line: written over stdin)
        (self.own() / ".claude.json").write_text(json.dumps({"projects": {f"p{i}": "x" * 100 for i in range(100)}}))
        (self.own() / ".credentials.json").write_text("{}")
        B.ssh_prepare_claude_dir("m")
        written = json.loads((self.own() / ".claude.json").read_text())
        self.assertTrue(written["hasCompletedOnboarding"])
        self.assertEqual(len(written["projects"]), 100)
        # what is there already is not seeded over
        (self.own() / "CLAUDE.md").write_text("mine\n")
        B.ssh_prepare_claude_dir("m")
        self.assertEqual((self.own() / "CLAUDE.md").read_text(), "mine\n")
        self.assertFalse((self.home / ".claude" / ".claude.json").exists())   # the shared one untouched

    def test_every_pane_starts_with_the_users_own_directory(self):
        for preset in ("claude-tui-m", "claude-login-m", "shell-m"):
            meta = B.create_session(preset, "x")
            args = self.respawned()
            self.assertIn(f"CLAUDE_CONFIG_DIR={self.own()}", args, preset)
            self.assertEqual(args[args.index(f"CLAUDE_CONFIG_DIR={self.own()}") - 1], "-e")
            self.assertEqual(meta["ssh_claude_dir"], OWN)
            self.assertTrue(self.own().is_dir())

    def test_a_session_from_before_keeps_the_shared_directory(self):
        self.assertEqual(B.ssh_session_claude_base({}), ".claude")               # from before: shared
        self.assertEqual(B.ssh_session_claude_base({"ssh_claude_dir": OWN}), OWN)
        self.assertEqual(B.ssh_session_claude_base({"ssh_claude_dir": "../x"}), ".claude")

    # -- 設定

    def test_logout_is_the_users_own(self):
        try:
            B.claude_auth_logout_ssh("m")
        except RuntimeError:
            pass   # no real claude here; the command is what is checked
        self.assertTrue(self.cmds[-1].startswith(f'CLAUDE_CONFIG_DIR="$HOME/{OWN}" '), self.cmds[-1])
        self.assertTrue(self.cmds[-1].endswith(" auth logout"))

    # -- conversations

    def put(self, base, conv, text="hello"):
        p = self.home / base / "projects" / "K" / f"{conv}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"type": "user", "message": {"content": text}}) + "\n")
        return p

    def test_list_has_own_and_shared_marked(self):
        self.put(OWN, CONV, "mine")
        self.put(".claude", SHARED_CONV, "from before")
        self.put(".claude", CONV, "an older copy")    # resumed before: the own one counts
        got = {c["id"]: c for c in B.list_ssh_claude_conversations("m", "/c/w")}
        self.assertEqual(set(got), {CONV, SHARED_CONV})
        self.assertEqual((got[CONV]["summary"], got[CONV].get("shared")), ("mine", None))
        self.assertEqual((got[SHARED_CONV]["summary"], got[SHARED_CONV]["shared"]), ("from before", True))
        # a session's own reads go to its own directory
        data, size = B._ssh_read_new("m", "K", f"{CONV}.jsonl", 0)
        self.assertIn(b"mine", data)
        data, size = B._ssh_read_new("m", "K", f"{CONV}.jsonl", 0, base=".claude")
        self.assertIn(b"an older copy", data)

    def test_resuming_a_shared_conversation_copies_it_first(self):
        shared = self.put(".claude", SHARED_CONV, "from before")
        B.create_session("claude-tui-m", "x", cwd="w", resume=SHARED_CONV)
        copied = self.own() / "projects" / "K" / f"{SHARED_CONV}.jsonl"
        self.assertEqual(copied.read_text(), shared.read_text())
        self.assertTrue(shared.exists())                               # the shared one stays
        args = self.respawned()
        self.assertIn(f"CLAUDE_CONFIG_DIR={self.own()}", args)         # and it runs on the own login
        self.assertEqual(args[-(2 + len(B.CHAT_FLAGS)):], ["--resume", SHARED_CONV, *B.CHAT_FLAGS])
        self.assertIn(B.SSH_CHAT_RUN, args)
        # the copy is not made again over the user's own (which goes on)
        copied.write_text("went on\n")
        self.assertEqual(B.resolve_ssh_resume_id("m", "/c/w", SHARED_CONV), SHARED_CONV)
        self.assertEqual(copied.read_text(), "went on\n")
        with self.assertRaises(ValueError):
            B.resolve_ssh_resume_id("m", "/c/w", "00000000-0000-0000-0000-000000000000")

    def test_conversation_of_a_session_uses_its_directory(self):
        self.put(OWN, CONV)
        sid = "abcdef012345"
        d = self.sessions / sid
        d.mkdir(parents=True)
        for meta, base in (({}, ".claude"), ({"ssh_claude_dir": OWN}, OWN)):
            (d / "meta.json").write_text(json.dumps({"id": sid, "preset": "claude-tui-m", "tmux_location": "ssh:m", "cwd": "/c/w",
                                                    "claude_session_id": CONV, **meta}))
            conv = B._resolve_claude_conversation(sid)
            self.assertEqual(conv["base"], base)
            B.list_subagents(sid)
            self.assertIn(f'B="$HOME/{base}"', self.cmds[-1])
            self.assertIn(f"$B/projects/K/{CONV}/subagents", self.cmds[-1])


class AgentListTest(unittest.TestCase):
    def test_lists_the_directory_asked_for_and_echoes_it(self):
        with tempfile.TemporaryDirectory() as home:
            for base, name in ((".claude", "a"), (f".aiza-claude/{ME}", "b")):
                d = Path(home, base, "projects", "K")
                d.mkdir(parents=True)
                (d / f"{name}.jsonl").write_text("{}\n")
            reqs = [{"op": "list_jsonl", "id": 1, "key": "K"},
                    {"op": "list_jsonl", "id": 2, "key": "K", "base": f".aiza-claude/{ME}"},
                    {"op": "list_jsonl", "id": 3, "key": "K", "base": "../etc"}]
            proc = subprocess.Popen([sys.executable, str(AGENT), "--tmux", "/bin/false"], text=True,
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    env={**os.environ, "HOME": home})
            try:
                proc.stdin.write("".join(json.dumps(q) + "\n" for q in reqs))
                proc.stdin.flush()
                got = {}
                while len(got) < len(reqs):
                    msg = json.loads(proc.stdout.readline())
                    got[msg.get("id")] = msg
            finally:
                proc.stdin.close()
                proc.kill()
                proc.wait(timeout=10)
            self.assertEqual(([f[0] for f in got[1]["files"]], got[1]["base"]), (["a.jsonl"], ".claude"))
            self.assertEqual(([f[0] for f in got[2]["files"]], got[2]["base"]), (["b.jsonl"], f".aiza-claude/{ME}"))
            self.assertEqual(got[3]["rc"], 1)


if __name__ == "__main__":
    unittest.main()
