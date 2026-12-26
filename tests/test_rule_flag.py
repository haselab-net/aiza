"""The rule aiza gives Claude (status line, work tree, watch tool) as its system
prompt (2026-12-07): every launch path passes --append-system-prompt(-file) and
AIZA_RULE_SYS=1, and then the SessionStart hook no longer prints it. A launch
that does not (an older box launcher, an ssh machine whose hook is not
reinstalled, a `claude` typed by hand) still gets it from the hook.

    python3 -m unittest discover -s tests -v
"""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_kind_place as K
from test_kind_place import B

ROOT = Path(__file__).resolve().parent.parent
FLAG = "--append-system-prompt-file"


class RuleFlagTest(unittest.TestCase):
    # test_kind_place's stubbed create_session (not its tests)
    setUp, tearDown = K.KindPlaceTest.setUp, K.KindPlaceTest.tearDown
    typed, respawned = K.KindPlaceTest.typed, K.KindPlaceTest.respawned

    def sdir(self, meta):
        return B.session_dir(meta["id"])

    def env_of(self, cmd):
        return [x for x in cmd[1:cmd.index("claude")] if "=" in x] if cmd[0] == "env" else []

    def test_rule_devbox_claude_tui(self):
        meta = B.create_session("claude-tui", "x")
        _, cmd = self.respawned()
        path = str(self.sdir(meta) / "aiza_rule.txt")
        self.assertEqual(cmd[cmd.index(FLAG) + 1], path)
        self.assertIn("AIZA_RULE_SYS=1", self.env_of(cmd))
        self.assertTrue(Path(path).read_text().startswith(B._AIZA_RULE))

    def test_rule_devbox_resume(self):
        conv = "0b7e6c1e-1111-4222-8333-444455556666"
        with mock.patch.object(B, "find_transcript_cwd", lambda loc, cid: None), \
             mock.patch.object(B, "list_sessions", lambda on_behalf_of=None: []), \
             mock.patch.object(B, "resolve_resume_id", lambda cwd, r: r):
            B.create_session("claude-tui", "x", resume=conv)
        _, cmd = self.respawned()
        self.assertEqual(cmd[cmd.index("--resume") + 1], conv)
        self.assertIn(FLAG, cmd)
        self.assertIn("AIZA_RULE_SYS=1", self.env_of(cmd))

    def test_rule_first_prompt_stays_last(self):
        # a desk's/issue's prompt is the CLI's positional argument: after the flags
        B.create_session("claude-tui", "x")
        _, cmd = self.respawned()
        self.assertGreater(cmd.index(FLAG), cmd.index("claude"))

    def test_temp_cleanup_only_devbox(self):
        meta = B.create_session("claude-chat", "tmp guide")
        prompt = (self.sdir(meta) / "aiza_rule.txt").read_text()
        for word in ("/tmp", "~/sandhome/tmp", "tmp/", ".work/", "rm を単独の Bash", "cd・サブシェル"):
            self.assertIn(word, prompt)
        for loc, mail in (("root", False), ("host", False), ("container", True), ("host", True), ("ssh:test", False)):
            self.assertNotIn("rm を単独の Bash", B.aiza_rule_text(loc, mail=mail))

    def test_rule_parts(self):
        with mock.patch.object(B, "tree_in_use", lambda: True):
            self.assertIn(B._AIZA_TREE_RULE, B.aiza_rule_text("container"))
            self.assertNotIn(B._AIZA_TREE_RULE, B.aiza_rule_text("host", mail=True))   # the Email box has no AIZA_TREE
        with mock.patch.object(B, "tree_in_use", lambda: False):
            self.assertTrue(B.aiza_rule_text("container").startswith(B._AIZA_RULE + B._AIZA_DESK_RULE))   # the desk's line is for every chat
        tool = self.mail / B._AIZA_WATCH_TOOL.removeprefix("~/")
        tool.parent.mkdir(parents=True)
        tool.write_text("")
        self.assertIn(B._AIZA_WATCH_RULE, B.aiza_rule_text("host", mail=True))

    def test_rule_host_and_root_shells(self):
        for preset in ("claude-host", "claude-root"):
            self.calls.clear()
            meta = B.create_session(preset, "x")
            _, cmd = self.respawned()
            path = str(self.sdir(meta) / "aiza_rule.txt")
            self.assertIn(f"AIZA_RULE_FILE={path}", cmd)
            self.assertNotIn("AIZA_RULE_SYS=1", cmd)        # only the call that passes it (the function)
            self.assertTrue(os.path.isfile(path))
            self.assertIn('--append-system-prompt-file "$AIZA_RULE_FILE"', self.typed()[0])

    def test_rule_root_resume_without_wrapper(self):
        meta = B.create_session("claude-root", "x")
        meta["stopped"] = True
        B.save_meta(meta["id"], meta)
        self.calls.clear()
        with mock.patch.object(B, "find_transcript_cwd", lambda loc, cid: str(self.root)), \
             mock.patch.object(B, "list_sessions", lambda on_behalf_of=None: []):
            B.create_session("root-shell", None, resume=meta["claude_session_id"], replace_session=meta["id"])
        line = self.typed()[-1]
        self.assertTrue(line.startswith("AIZA_RULE_SYS=1 " + B.CHAT_RELAY + " "))
        self.assertIn(f"--resume '{meta['claude_session_id']}' {FLAG} ", line)

    def test_rule_mail_tui_writes_the_file_for_the_box_launcher(self):
        preset = {"command": ["sandbox", "--claude", "--fg", "box", "mail", str(self.mail)],
                  "location": "host", "width": 100}
        with mock.patch.object(B, "MAIL_PRESETS", {"mail-tui"}), \
             mock.patch.object(B, "TMUX_PRESETS", {**B.TMUX_PRESETS, "mail-tui": preset}), \
             mock.patch.object(B, "PRESETS", {**B.PRESETS, "mail-tui": preset}), \
             mock.patch.multiple(B, BOX_CHAT=__file__, BOX_CHAT_FILTER=__file__, box_chat_filter_current=lambda: True,
                                 MAIL_CHAT_DIR=self.mail / "streams", CHAT_RECORD=self.mail / "records", _chat_rec=set()):
            meta = B.create_session("mail-tui", "x")
        _, cmd = self.respawned()
        self.assertTrue((self.sdir(meta) / "aiza_rule.txt").is_file())
        # the box's launcher passes it on (with AIZA_RULE_SYS) when it is there; until then the hook prints it
        self.assertNotIn(FLAG, cmd)
        self.assertNotIn("AIZA_RULE_SYS=1", cmd)

    def test_rule_ssh_only_with_rule_flag(self):
        for flag in (False, True):
            self.calls.clear()
            machines = {"m": {"bash": "/bin/bash", "claude": "/x/claude", "rule_flag": flag}}
            preset = {"command": ["/x/claude"], "location": "ssh:m", "width": 100}
            with mock.patch.object(B, "SSH_MACHINES", machines), \
                 mock.patch.object(B, "CLAUDE_TUI_PRESETS", {"claude-tui", "claude-tui-m"}), \
                 mock.patch.object(B, "TMUX_PRESETS", {**B.TMUX_PRESETS, "claude-tui-m": preset}), \
                 mock.patch.object(B, "PRESETS", {**B.PRESETS, "claude-tui-m": preset}), \
                 mock.patch.object(B, "_ask_sign_pub", lambda: None), \
                 mock.patch.object(B, "ssh_reachable_or_wake", lambda m: True), \
                 mock.patch.object(B, "ssh_prepare_claude_dir", lambda m, skip=True: None):
                B.create_session("claude-tui-m", "x")
            loc, a = next((loc, a) for loc, a in self.calls if a[0] == "respawn-pane")
            cmd = a[a.index("--") + 1:]
            self.assertEqual(loc, "ssh:m")
            if flag:
                self.assertEqual(cmd[cmd.index("--append-system-prompt") + 1], B._AIZA_RULE)
                self.assertIn("AIZA_RULE_SYS=1", a[:a.index("--")])
            else:
                self.assertNotIn("--append-system-prompt", cmd)
                self.assertNotIn("AIZA_RULE_SYS=1", a)


class HeadlessRuleTest(unittest.TestCase):
    def test_rule_headless_claude(self):
        with tempfile.TemporaryDirectory() as d:
            sdir = Path(d)
            seen = []

            def popen(args, **kw):
                seen.append(args)
                raise OSError("stop here")
            with mock.patch.object(B, "session_dir", lambda sid: sdir), \
                 mock.patch.object(B, "load_meta", lambda sid: {"preset": "claude", "id": sid}), \
                 mock.patch.object(B, "append_event", lambda *a, **k: None), \
                 mock.patch.object(B.subprocess, "Popen", popen):
                B._run_claude_headless_turn("s1", "hi")
            inner = seen[0][-1]
            self.assertIn("AIZA_RULE_SYS=1 claude ", inner)
            self.assertIn(f"{FLAG} '{sdir}/aiza_rule.txt'", inner)
            self.assertTrue((sdir / "aiza_rule.txt").is_file())


class ShellFunctionRuleTest(unittest.TestCase):
    def run_func(self, rule_file, *calls):
        sent = []
        with mock.patch.object(B, "tmux_exec", lambda loc, args: sent.append(args)):
            B._inject_claude_session_id_wrapper("container", "t")
        with tempfile.TemporaryDirectory() as d:
            fake = os.path.join(d, "claude")
            with open(fake, "w") as f:
                f.write('#!/bin/sh\necho "${AIZA_RULE_SYS-unset}|$*"\n')
            os.chmod(fake, 0o755)
            env = dict(os.environ, PATH=d + ":" + os.environ["PATH"], AIZA_SESSION_ID="abc")
            env.pop("AIZA_RULE_SYS", None)
            if rule_file is not None:
                env["AIZA_RULE_FILE"] = rule_file
            script = sent[0][3] + "\n" + "\n".join(calls)
            return subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True).stdout.splitlines()

    def test_rule_with_file(self):
        with tempfile.NamedTemporaryFile() as f:
            out = self.run_func(f.name, "claude", "claude --resume x", "claude auth login")
        self.assertEqual(out, [f"1|--session-id abc {FLAG} {f.name}", f"1|{FLAG} {f.name} --resume x", "unset|auth login"])

    def test_rule_ssh_or_no_file(self):
        # an ssh shell has no AIZA_RULE_FILE: the hook keeps printing the rule (AIZA_RULE_SYS empty)
        self.assertEqual(self.run_func(None, "claude"), ["|--session-id abc"])
        self.assertEqual(self.run_func("/nonexistent/aiza_rule.txt", "claude"), ["|--session-id abc"])


class HookRuleTest(unittest.TestCase):
    def run_hook(self, script, env_extra, args=("start",), payload="{}"):
        with tempfile.TemporaryDirectory() as d:
            talkto = os.path.join(d, "talkto_out.jsonl")
            env = {k: v for k, v in os.environ.items() if not k.startswith(("AIZA_", "AIGW_"))}
            env.update(AIZA_TALKTO=talkto, HOME=d, **env_extra)
            r = subprocess.run([script, *args], input=payload, env=env, capture_output=True, text=True, timeout=30)
            lines = Path(talkto).read_text().splitlines() if os.path.exists(talkto) else []
            return r.stdout, lines

    def test_rule_local_hook(self):
        hook = str(ROOT / "bin" / "aiza-task-hook")
        payload = json.dumps({"session_id": "c1", "transcript_path": "/nonexistent/c1.jsonl", "cwd": "/"})
        out, lines = self.run_hook(hook, {}, payload=payload)
        self.assertIn(B._AIZA_RULE, out)
        out, lines2 = self.run_hook(hook, {"AIZA_RULE_SYS": "1"}, payload=payload)
        self.assertEqual(out, "")
        self.assertEqual(len(lines2), len(lines))   # the conv report stays
        self.assertTrue(lines2)

    def test_rule_remote_hook(self):
        with tempfile.TemporaryDirectory() as d:
            src = (ROOT / "bin" / "aiza-task-hook-remote").read_text().replace("@RULE@", "THE-RULE")
            hook = os.path.join(d, "hook")
            Path(hook).write_text(src)
            os.chmod(hook, 0o755)
            out, _ = self.run_hook(hook, {"AIZA_TALKTO_ID": "s1"})
            self.assertIn("THE-RULE", out)
            out, _ = self.run_hook(hook, {"AIZA_TALKTO_ID": "s1", "AIZA_RULE_SYS": "1"})
            self.assertNotIn("THE-RULE", out)


if __name__ == "__main__":
    unittest.main()
