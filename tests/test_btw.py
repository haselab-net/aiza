"""/btw ついでの質問 (the deployment notes, 2026-12-14). Synthetic sessions only, no Claude run (the command is
captured). Shows: where each kind is answered (root/host -> the host's Claude, devbox/ssh -> the devbox's,
Email -> not yet), a Claude with its conversation forked and not kept, no tools; the fork falling back to
the record; the answer kept apart from events.jsonl; the page's route takes /btw before any pane.

    python3 -m unittest test_btw -v
"""
import json
import tempfile
import unittest
from pathlib import Path

from test_shared_search import B


class Inline:
    def __init__(self, target=None, args=(), daemon=None, kwargs=None):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


class BtwTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        names = ("BTW_DIR", "push_ephemeral", "spawn_kind_of", "chat_is", "chat_mail", "_btw_claude", "events_page")
        self.saved = {n: getattr(B, n) for n in names}
        self.saved_thread = B.threading.Thread
        B.BTW_DIR = self.root / "btw"
        self.pushed = []
        B.push_ephemeral = lambda sid, ev: self.pushed.append((sid, ev))
        self.kind = {}
        B.spawn_kind_of = lambda sid: self.kind.get(sid)
        B.chat_is = lambda sid: False
        B.chat_mail = lambda sid: False
        self.cmds = []
        self.fork_ok = True

        def claude(cmd, text, cwd=None):
            self.cmds.append((cmd, text, cwd))
            if "--fork-session" in cmd and not self.fork_ok:
                return None
            return "答え"
        B._btw_claude = claude
        B.events_page = lambda sid, limit=50: ([{"type": "user_message", "text": "本筋の依頼"},
                                                {"type": "agent_output", "text": "本筋の返事"}], None)
        B.threading.Thread = Inline

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        B.threading.Thread = self.saved_thread
        self.tmp.cleanup()

    def test_where_each_kind_is_answered(self):
        conv = {"claude_session_id": "abcdef0123456789", "cwd": "/work"}
        cases = [
            ("aaaaaaaaaa01", "devbox", {"preset": "claude-tui", **conv}, ("devbox", "fork")),
            ("aaaaaaaaaa02", "devbox", {"preset": "claude-tui"}, ("devbox", "record")),
            ("aaaaaaaaaa03", "devbox", {"preset": "codex-tui", **conv}, ("devbox", "record")),
            ("aaaaaaaaaa04", "root", {"preset": "root-shell", "tmux_location": "root", **conv}, ("host", "record")),
            ("aaaaaaaaaa05", None, {"preset": "claude-tui-host", "tmux_location": "host", **conv}, ("host", "fork")),
            ("aaaaaaaaaa06", "ssh", {"preset": "claude-tui-x", "tmux_location": "ssh:x", **conv}, ("devbox", "record")),
            ("aaaaaaaaaa07", "mail", {"preset": "mail-tui", "tmux_location": "host"}, ("mail", "record")),
            ("aaaaaaaaaa08", "mail", {"preset": "mail-tui", "tmux_location": "host", **conv}, ("mail", "fork")),
        ]
        for sid, kind, meta, want in cases:
            self.kind[sid] = kind
            self.assertEqual(B.btw_place(sid, meta), want, sid)

    def test_codex_answers_in_its_own_forked_thread(self):
        saved = {n: getattr(B, n) for n in ("_codex_conv_of", "_btw_run")}
        thread = "01a27430-1378-70e0-82ad-9f4040214e71"
        runs = []
        out = ('{"type":"thread.started"}\n{"type":"item.completed","item":{"type":"agent_message","text":"途中"}}\n'
               '{"type":"item.completed","item":{"type":"agent_message","text":"Codex の答え"}}\n')
        B._codex_conv_of = lambda sid: thread if sid == "aaaaaaaaaa03" else None
        B._btw_run = lambda cmd, text, cwd=None: (runs.append((cmd, text, cwd)), out)[1]
        try:
            self.kind.update({"aaaaaaaaaa03": "devbox", "aaaaaaaaaa0a": "devbox", "aaaaaaaaaa0b": "root"})
            pane = {"preset": "codex-tui", "cwd": "/work"}
            self.assertEqual(B.btw_place("aaaaaaaaaa03", pane), ("devbox", "codex"))
            self.assertEqual(B.btw_place("aaaaaaaaaa0a", pane), ("devbox", "record"))     # no thread known
            self.assertEqual(B.btw_place("aaaaaaaaaa0b", dict(pane, tmux_location="root")), ("host", "rootcodex"))
            item = B.btw_start("aaaaaaaaaa03", pane, "問い")
            cmd, text, _ = runs[0]
            self.assertEqual(cmd[:4], ["sandbox", "--stdin", "exec", "--"])
            i = cmd.index("codex")
            self.assertEqual(cmd[i:], ["codex", "exec", "--skip-git-repo-check", "-s", "read-only", "fork", "--ephemeral",
                                       "--json", *B.BTW_CODEX_LOCKDOWN, thread, "-"])
            self.assertIn("問い", text)
            got = B.btw_items("aaaaaaaaaa03")[-1]
            self.assertEqual((got["id"], got["a"], got["how"]), (item["id"], "Codex の答え", "codex"))
            # nothing from Codex: back to the record, by the devbox's Claude
            B._btw_run = lambda cmd, text, cwd=None: (runs.append((cmd, text, cwd)), "")[1]
            B.btw_start("aaaaaaaaaa03", pane, "問い2")
            self.assertEqual(B.btw_items("aaaaaaaaaa03")[-1]["how"], "record")
        finally:
            for n, v in saved.items():
                setattr(B, n, v)

    def test_root_codex_asks_through_roots_relay(self):
        names = ("btw_root_codex_binding", "_root_runtime_exchange")
        saved = {n: getattr(B, n) for n in names}
        asked = []
        B.btw_root_codex_binding = lambda sid, meta: ({"sid": sid, "thread": "t"}, "key")
        B._root_runtime_exchange = lambda sid, kind, binding, action, value: (
            asked.append((kind, action, value, B._REQ.unlock_key)), {"action": "side", "answer": "root の答え"})[1]
        try:
            sid = "aaaaaaaaaa0c"
            self.kind[sid] = "root"
            meta = {"preset": "root-shell", "tmux_location": "root", "launch": "codex"}
            self.assertEqual(B.btw_place(sid, meta), ("host", "rootcodex"))
            B.btw_start(sid, meta, "問い")
            self.assertEqual(asked, [("codex", "side", "問い", "key")])
            self.assertEqual(B.btw_items(sid)[-1]["how"], "codex")
            self.assertIsNone(getattr(B._REQ, "unlock_key", None))    # not left on the thread
            B.btw_root_codex_binding = lambda sid, meta: None            # no window/thread: the record
            saved_access = B.os.access
            B.os.access = lambda p_, m: True
            try:
                B.btw_start(sid, meta, "問い2")
            finally:
                B.os.access = saved_access
            self.assertEqual(B.btw_items(sid)[-1]["how"], "record")
            self.assertEqual(self.cmds[-1][0][0], B.HOST_CLAUDE_BIN)
        finally:
            for n, v in saved.items():
                setattr(B, n, v)

    def test_every_tool_is_off_in_the_side_conversation(self):
        lock = B.BTW_CODEX_LOCKDOWN
        for flag in ("--ignore-user-config", "--ignore-rules"):
            self.assertIn(flag, lock)
        for kv in ("mcp_servers={}", 'web_search="disabled"'):
            self.assertEqual(lock[lock.index(kv) - 1], "-c")
        off = {lock[i + 1] for i, x in enumerate(lock) if x == "--disable"}
        for f in ("shell_tool", "unified_exec", "apps", "browser_use", "computer_use", "hooks", "plugins", "multi_agent"):
            self.assertIn(f, off)
        # root's relay side runs the same list
        import ast
        src = (Path(B.__file__).resolve().parent / "aiza-codex-chat").read_text()
        cls = next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.ClassDef)
                   and any(isinstance(b, ast.Assign) and getattr(b.targets[0], "id", "") == "SIDE_CODEX_OFF" for b in n.body))
        vals = {b.targets[0].id: ast.literal_eval(b.value) for b in cls.body if isinstance(b, ast.Assign)
                and getattr(b.targets[0], "id", "") in ("SIDE_CODEX_OFF", "SIDE_CODEX_ENV")}
        self.assertIn("external_agent_memory_import", B.BTW_CODEX_OFF)
        self.assertIn("daemon_auto_start", B.BTW_CODEX_OFF)
        self.assertEqual(vals["SIDE_CODEX_OFF"], B.BTW_CODEX_OFF)
        self.assertEqual(vals["SIDE_CODEX_ENV"], B.BTW_CODEX_ENV)
        self.assertIn("*self.SIDE_CODEX_LOCKDOWN", src)
        self.assertIn("env=env", src)

    def test_codex_features_are_all_known(self):
        """漏洩対策: after codex is upgraded, a feature it has on that is neither allowed nor turned off
        fails here (skipped where there is no codex)."""
        import shutil
        import subprocess
        self.assertFalse(set(B.BTW_CODEX_ALLOWED) & set(B.BTW_CODEX_OFF))
        codex = shutil.which("codex")
        if codex is None:
            self.skipTest("no codex here")
        try:
            r = subprocess.run([codex, "features", "list"], capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as e:
            self.skipTest(f"codex features list did not run: {e}")
        if r.returncode != 0:
            self.skipTest("codex features list failed")
        on = [line.split()[0] for line in r.stdout.splitlines() if line.split() and line.split()[-1] == "true"]
        self.assertTrue(on, "no feature read from codex features list: its shape changed")
        unknown = sorted(f for f in on if f not in B.BTW_CODEX_ALLOWED and f not in B.BTW_CODEX_OFF)
        self.assertEqual(unknown, [], "codex has these on: put each in BTW_CODEX_OFF (and aiza-codex-chat's "
                                      "SIDE_CODEX_OFF) or, when it is no tool, in BTW_CODEX_ALLOWED")

    def test_roots_codex_answers_stay_in_memory(self):
        sid = "aaaaaaaaaa0d"
        self.kind[sid] = "root"
        saved = B.load_meta
        B.load_meta = lambda s_: {"preset": "codex-tui", "tmux_location": "root"}
        try:
            self.assertTrue(B._btw_is_mail(sid))
            B._btw_put(sid, {"id": "1" * 12, "state": "done", "a": "x"})
            self.assertEqual(len(B.btw_items(sid)), 1)
            self.assertFalse(B.BTW_DIR.exists())
            B.load_meta = lambda s_: {"preset": "root-shell", "tmux_location": "root", "launch": "claude"}
            self.assertFalse(B._btw_is_mail(sid))
        finally:
            B.load_meta = saved
            B._btw_mem.pop(sid, None)

    def test_roots_receiver_takes_one_bounded_side_question(self):
        import runpy
        h = runpy.run_path(str(Path(B.__file__).resolve().parent.parent / "lib/codex_root_control_input.py"))
        import json as j

        def frame(action, value, rid="aiza-root-runtime-" + "a" * 32):
            return (j.dumps({"type": "control_request", "request_id": rid, "request": {
                "subtype": "root_codex_runtime", "thread": "01a27430-1378-70e0-82ad-9f4040214e71",
                "control_generation": "b" * 48, "action": action, "value": value}}) + "\n").encode()
        self.assertIsNotNone(h["_control_frame"](frame("side", "あ" * 1000)))
        self.assertIsNone(h["_control_frame"](frame("side", "あ" * 1001)))
        self.assertIsNone(h["_control_frame"](frame("side", "")))
        self.assertIsNone(h["_control_frame"](frame("side", None)))
        big = frame("effort", "high")[:-1] + b" " * 1100 + b"\n"        # only side may pass 1024 (低 a)
        self.assertIsNone(h["_control_frame"](big))
        self.assertIsNotNone(h["_control_frame"](frame("effort", "high")))

    def test_fork_has_no_tools_and_keeps_nothing(self):
        sid = "aaaaaaaaaa01"
        self.kind[sid] = "devbox"
        item = B.btw_start(sid, {"preset": "claude-tui", "claude_session_id": "abcdef0123456789", "cwd": "/work"}, "これは何?")
        cmd, text, _ = self.cmds[0]
        self.assertEqual(cmd[:4], ["sandbox", "--stdin", "exec", "--"])
        for flag in ("--fork-session", "--no-session-persistence", "--strict-mcp-config"):
            self.assertIn(flag, cmd)
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertEqual(cmd[cmd.index("--resume") + 1], "abcdef0123456789")
        self.assertIn("これは何?", text)
        got = B.btw_items(sid)
        self.assertEqual([(x["id"], x["state"], x["a"], x["how"]) for x in got], [(item["id"], "done", "答え", "fork")])
        self.assertFalse((self.root / "events.jsonl").exists())
        self.assertTrue(all(ev["type"] == "btw" for _, ev in self.pushed))

    def test_fork_failing_falls_back_to_the_record(self):
        sid = "aaaaaaaaaa01"
        self.kind[sid] = "devbox"
        self.fork_ok = False
        B.btw_start(sid, {"preset": "claude-tui", "claude_session_id": "abcdef0123456789", "cwd": "/work"}, "問い")
        self.assertEqual(len(self.cmds), 2)
        cmd, text, _ = self.cmds[1]
        self.assertNotIn("--resume", cmd)
        self.assertIn("本筋の返事", text)
        self.assertEqual(B.btw_items(sid)[-1]["how"], "record")

    def test_root_record_goes_to_the_host_claude_only(self):
        sid = "aaaaaaaaaa04"
        self.kind[sid] = "root"
        saved = B.os.access
        B.os.access = lambda p, m: True
        try:
            B.btw_start(sid, {"preset": "root-shell", "tmux_location": "root"}, "問い")
        finally:
            B.os.access = saved
        cmd, _, _ = self.cmds[0]
        self.assertEqual(cmd[0], B.HOST_CLAUDE_BIN)          # never the box
        self.assertNotIn("sandbox", cmd)

    def test_mail_and_empty_are_answered_without_any_run(self):
        self.kind["aaaaaaaaaa07"] = "mail"
        saved = B.BTW_MAIL_ON
        B.BTW_MAIL_ON = False        # while it is off: 「準備中」, no run
        try:
            a = B.btw_start("aaaaaaaaaa07", {"preset": "mail-tui"}, "問い")
        finally:
            B.BTW_MAIL_ON = saved
            B._btw_mem.pop("aaaaaaaaaa07", None)
        b = B.btw_start("aaaaaaaaaa02", {"preset": "claude-tui"}, "  ")
        self.assertEqual((a["state"], b["state"]), ("failed", "failed"))
        self.assertIn("準備中", a["a"])
        self.assertEqual(self.cmds, [])

    def test_mail_runs_in_the_box_and_keeps_nothing_outside(self):
        sid = "aaaaaaaaaa07"
        self.kind[sid] = "mail"
        runs = []

        saved = {n: getattr(B, n) for n in ("BTW_MAIL_ON", "MAILBOX", "_btw_run")}
        B.BTW_MAIL_ON = True
        B.MAILBOX = {"container_name": "mail", "dir": Path("/mailhome")}
        B._btw_run = lambda cmd, text, cwd=None: (runs.append((cmd, text)),
                                                  'box says hi\n{"type": "result", "result": "箱の答え"}\n')[1]
        try:
            B.btw_start(sid, {"preset": "mail-tui", "claude_session_id": "abcdef0123456789", "cwd": "/mailhome/w"},
                        "問い; rm -rf ~ $(x)")
        finally:
            for n, v in saved.items():
                setattr(B, n, v)
        self.assertEqual(self.cmds, [])                          # never the devbox or the host
        cmd, script = runs[0]
        self.assertEqual(cmd, ["sandbox", "box", "mail", "/mailhome"])
        self.assertNotIn("問い", script)                          # only as base64, never a word of the shell
        self.assertIn("--fork-session", script)
        self.assertIn("timeout -k 5", script)                     # the box's own clock ends its claude
        self.assertIn("head -c", script)
        self.assertEqual(B.btw_items(sid)[-1]["a"], "箱の答え")
        self.assertFalse(B.BTW_DIR.exists())                      # memory only
        saved_ae = {n: getattr(B, n) for n in ("session_dir", "_load_next_seq")}
        B.session_dir = lambda s_, *a, **k: self.root / s_
        B._load_next_seq = lambda s_: 1
        (self.root / sid).mkdir()
        try:
            B.append_event(sid, {"type": "session_ended"})        # gone with the session
        finally:
            for n, v in saved_ae.items():
                setattr(B, n, v)
        self.assertEqual(B.btw_items(sid), [])
        B._btw_put(sid, {"id": "0" * 12, "state": "done", "a": "遅れた答え"}, fresh=False)
        self.assertEqual(B.btw_items(sid), [])                  # a late answer does not make it again

    def test_a_mail_preset_outside_the_box_is_refused(self):
        sid = "aaaaaaaaaa09"
        self.kind[sid] = "devbox"
        self.assertEqual(B.btw_place(sid, {"preset": "x", "tmux_location": "container"})[0], "devbox")
        saved = B.MAIL_TREE_PRESETS
        B.MAIL_TREE_PRESETS = {"mail-tui"}
        try:
            self.assertEqual(B.btw_place(sid, {"preset": "mail-tui"}), ("refuse", None))
            item = B.btw_start(sid, {"preset": "mail-tui"}, "問い")
        finally:
            B.MAIL_TREE_PRESETS = saved
        self.assertEqual(item["state"], "failed")
        self.assertEqual(self.cmds, [])

    def test_old_mail_files_are_removed_unread(self):
        B.BTW_DIR.mkdir()
        for sid in ("aaaaaaaaaa07", "aaaaaaaaaa02"):
            (B.BTW_DIR / f"{sid}.json").write_text("[]")
        self.kind.update({"aaaaaaaaaa07": "mail", "aaaaaaaaaa02": "devbox"})
        (B.BTW_DIR / "aaaaaaaaaa0f.json").write_text("[]")      # no session of this user's any more
        saved = B.load_meta
        B.load_meta = lambda s_: None if s_ in ("aaaaaaaaaa0f", "aaaaaaaaaa07") else {"preset": "claude-tui"}
        try:
            self.assertEqual(B.btw_purge_mail_files(), 2)
        finally:
            B.load_meta = saved
        self.assertEqual(sorted(f.name for f in B.BTW_DIR.iterdir()), ["aaaaaaaaaa02.json"])

    def test_the_runner_caps_what_it_reads(self):
        saved = B.BTW_OUT_MAX
        B.BTW_OUT_MAX = 100
        B.threading.Thread = self.saved_thread
        try:
            self.assertIsNone(B._btw_run(["sh", "-c", "head -c 1000 /dev/zero"], ""))
            self.assertEqual(B._btw_run(["cat"], "abc"), "abc")
        finally:
            B.BTW_OUT_MAX = saved

    def test_close_and_keep(self):
        sid = "aaaaaaaaaa02"
        self.kind[sid] = "devbox"
        ids = [B.btw_start(sid, {"preset": "claude-tui"}, f"q{i}")["id"] for i in range(B.BTW_KEEP + 3)]
        self.assertEqual(len(B.btw_items(sid)), B.BTW_KEEP)
        self.assertTrue(B.btw_close(sid, ids[-1]))
        self.assertFalse(B.btw_close(sid, ids[-1]))
        self.assertEqual(len(B.btw_items(sid)), B.BTW_KEEP - 1)

    def test_only_the_owners_page_gets_them(self):
        self.assertTrue(B.btw_viewer_ok(None))
        self.assertFalse(B.btw_viewer_ok("someone"))
        B._REQ.read_via = "email-box"
        try:
            self.assertFalse(B.btw_viewer_ok(None))
        finally:
            B._REQ.read_via = "open"
        src = (Path(B.__file__)).read_text()
        self.assertIn('if ev.get("type") == "btw" and not btw_viewer_ok(self._on_behalf_of()):', src)

    def test_the_pattern(self):
        for text, q in (("/btw 何?", "何?"), ("/btw\n複数\n行", "複数\n行"), ("/btw", None)):
            self.assertEqual(B.BTW_RE.match(text).group(1), q)
        for text in ("/btwx 何", "x /btw 何", "/model opus"):
            self.assertIsNone(B.BTW_RE.match(text))


if __name__ == "__main__":
    unittest.main()
