"""⎇ 分岐 (the deployment notes, 2026-12-02): a new session with the same conversation,
`claude --resume <it> --fork-session --session-id <new>` -- the original's
conversation is only read (Claude Code writes the fork under the new id), a
running original is not stopped, the fork is in the same folder, kind, place
and working directory, and only one's own Claude of the devbox, the host or
root (not an extension's group, the Email box, an ssh machine, a shell or a
login) can be forked. tmux is a stand-in here; the commands are what is checked.

    python3 -m unittest tests.test_fork -v
"""
import heavy_lock; heavy_lock.take()  # noqa: E702 -- one heavy test run at a time (waits while another goes on)
import json
import os
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_shared_search import B

CONV = "9548bfee-988a-44c8-813e-99bf3a36b0d0"
SRC = "a1a1a1a1a1a1"
CONV2 = "1f2e3d4c-0000-4000-8000-00000000c0a2"


class ForkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.tmux = []
        self.folders = {"folders": [{"id": "f1", "name": "F"}], "assign": {SRC: "f1"}}
        self.src = {"id": SRC, "label": "調べもの", "preset": "claude-tui", "tmux_location": "container",
                    "claude_session_id": CONV, "cwd": None, "alive": True, "skip_permissions": True}

        def tmux(location, args, **kw):
            self.tmux.append((location, args))
            return subprocess.CompletedProcess(args, 0, "", "")

        def load_meta(sid):
            if sid == SRC:
                return dict(self.src)
            p = root / sid / "meta.json"
            return json.loads(p.read_text()) if p.exists() else None

        stubs = {
            "list_sessions": lambda on_behalf_of=None: [self.src],
            "load_meta": load_meta,
            "session_dir": lambda sid, *a, **kw: root / sid,
            "resolve_workdir": lambda rel, base=None: rel,
            "resolve_host_workdir": lambda rel: rel or "/home/u",
            "resolve_root_workdir": lambda rel: rel or "/root",
            "resolve_resume_id": lambda cwd, resume, home=None: resume,
            "find_transcript_cwd": lambda location, conv: "/home/u/proj",
            "require_unlock_if_outside_sandbox": lambda location: None,
            "root_shell_allowed": lambda: True,
            "tmux_exec": tmux,
            "ensure_watcher": lambda sid: None,
            "_accept_workspace_trust_if_shown": lambda *a, **kw: None,
            "_inject_claude_session_id_wrapper": lambda *a, **kw: None,
            "_redact_pending_apply": lambda conv: None,
            "load_folders": lambda: self.folders,
            "save_folders": lambda doc: None,
            "SESSIONS_DIR": root,
            "HOST_SESSIONS_DIR": root / "host-store",
            "FORKS_FILE": root / "state" / "forks.json",
        }
        self.saved = {n: getattr(B, n) for n in stubs}
        for n, v in stubs.items():
            setattr(B, n, v)
        self.root = root
        (root / SRC).mkdir()
        (root / SRC / "events.jsonl").write_text("".join(json.dumps({"seq": i, "ts": i, "type": "system", "text": f"e{i}"}) + "\n"
                                                         for i in (1, 2, 3)))

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        self.tmp.cleanup()

    def typed(self):
        """The claude command line: respawn-pane's command, or the line typed into a shell."""
        for _, args in self.tmux:
            if args[0] == "send-keys" and "--fork-session" in str(args[3]):
                return shlex.split(args[3])
            if args[0] == "send-keys" and str(args[3]).startswith("claude") and not args[3].startswith("claude()"):
                return shlex.split(args[3])
        for _, args in self.tmux:
            if args[0] == "respawn-pane":
                return args[args.index("--") + 1:]
        return None

    def test_a_chat_from_a_shared_record_alone_is_a_new_conversation(self):
        rec = {"owner": "alice", "session": SRC}
        modes, write = {}, B.sb_write_text      # (the mode itself holds in the box's tree only, not in this one)
        with patch.object(B, "sb_write_text", lambda p, t, perm=0o644: (modes.update({Path(p).name: perm}), write(p, t, perm))[1]):
            new = B.create_session("claude-chat", "x", cwd="w", shared_record="R", forked_shared=rec)
        cmd = self.typed()
        self.assertNotIn("--resume", cmd)
        self.assertNotIn("--fork-session", cmd)
        self.assertEqual(cmd[cmd.index("--session-id") + 1], new["claude_session_id"])
        self.assertNotIn("--dangerously-skip-permissions", cmd)     # it asks unless told otherwise
        self.assertEqual(cmd[cmd.index("--permission-mode") + 1], "default")
        self.assertEqual(new["forked_shared"], rec)
        inbox = self.root / new["id"] / "inbox" / B.SHARED_RECORD_NAME
        self.assertIn(f"--allowed-tools=Read(/{inbox})", cmd)       # that one file, no other
        self.assertEqual((inbox.read_text(), modes[B.SHARED_RECORD_NAME]), ("R", 0o600))

    def test_what_goes_on_from_a_shared_chat_asks_at_each_start(self):
        self.src.update(forked_shared={"owner": "alice", "session": CONV2}, skip_permissions=False)
        new = B.fork_session(SRC, "x")                                    # one's own fork of it
        cmd = self.typed()
        self.assertEqual(cmd[cmd.index("--permission-mode") + 1], "default")
        self.assertEqual(new["forked_shared"]["owner"], "alice")
        self.assertIn("forked_shared", B.RESUME_KEEP)
        for preset in ("claude-chat", "claude-tui"):                      # ↻ and 画面を着ける
            self.tmux.clear()
            self.src.update(alive=False, stopped=True, preset="claude-chat")
            with patch.object(B, "_quiesce_session", lambda s: False):    # (a new id; in place the same line runs)
                again = B.create_session(preset, "x", cwd="w", resume=CONV, replace_session=SRC)
            cmd = self.typed()
            self.assertEqual(cmd[cmd.index("--permission-mode") + 1], "default", preset)
            self.assertNotIn("--dangerously-skip-permissions", cmd)
            self.assertEqual(again["forked_shared"]["owner"], "alice")

    def test_picked_from_the_past_conversations_the_stricter_holds(self):
        """Resumed by its conversation alone (the start screen): whose chat it was is found with its ended session,
        and it goes without asking only when it did before and the page says so too."""
        for was, now, asks in ((False, True, True), (None, True, True), (True, True, False), (True, False, True), (False, False, True)):
            with self.subTest(was=was, now=now):
                self.tmux.clear()
                self.src.update(alive=False, stopped=True, preset="claude-chat", skip_permissions=was,
                                forked_shared={"owner": "alice", "session": CONV2})
                with patch.object(B, "_quiesce_session", lambda s: False), patch.object(B, "_stopped_holder_of", lambda p, c: SRC):
                    again = B.create_session("claude-chat", "x", cwd="w", resume=CONV, skip_permissions=now)
                cmd = self.typed()
                self.assertEqual("--permission-mode" in cmd, asks)
                self.assertEqual("--dangerously-skip-permissions" in cmd, not asks)
                self.assertEqual((again["forked_shared"]["owner"], again["skip_permissions"]), ("alice", not asks))

    def test_a_running_claude_is_forked_under_a_new_id(self):
        new = B.fork_session(SRC, "調べもの 分岐")
        cmd = self.typed()
        new_id = new["claude_session_id"]
        self.assertTrue(B.CLAUDE_CONV_ID_RE.match(new_id))
        self.assertNotEqual(new_id, CONV)
        i = cmd.index("--resume")
        self.assertEqual(cmd[i:i + 5], ["--resume", CONV, "--fork-session", "--session-id", new_id])
        self.assertEqual(cmd.count("--session-id"), 1)
        self.assertEqual(new["label"], "調べもの 分岐")
        self.assertEqual((new["preset"], new["tmux_location"]), ("claude-chat", "container"))
        self.assertEqual((new["forked_from"]["session"], new["forked_from"]["conversation"]), (SRC, CONV))
        self.assertIsNone(new["resumed_from"])
        self.assertEqual(self.folders["assign"][new["id"]], "f1")       # its folder
        # The original is not touched: no tmux call names it, its meta stays.
        self.assertFalse([a for _, a in self.tmux if SRC in a])
        self.assertEqual(B.load_meta(SRC)["claude_session_id"], CONV)

    def test_the_name_defaults_and_is_kept_short(self):
        self.assertEqual(B.fork_session(SRC, "")["label"], "調べもの 分岐")
        self.assertEqual(len(B.fork_session(SRC, "x" * 999)["label"]), B.FORK_LABEL_MAX)

    def move_src_to_host_store(self):
        B.HOST_SESSIONS_DIR = self.root
        B.SESSIONS_DIR = self.root / "sandhome-tree"

    def test_a_host_claude_types_the_fork_into_its_shell(self):
        self.src.update(preset="host-shell", launch="claude", tmux_location="host")
        self.move_src_to_host_store()
        new = B.fork_session(SRC, None)
        cmd = self.typed()
        self.assertEqual(new["preset"], "host-shell")
        self.assertEqual(new["launch"], "claude")
        i = cmd.index("--resume")
        self.assertEqual(cmd[i:i + 5], ["--resume", CONV, "--fork-session", "--session-id", new["claude_session_id"]])

    def test_the_headless_claude_forks_on_its_first_turn(self):
        self.src.update(preset="claude")
        new = B.fork_session(SRC, None)
        self.assertIsNone(new["claude_session_id"])                       # learnt from the first turn
        self.assertEqual(shlex.split(B._headless_program(new))[-3:], ["--resume", CONV, "--fork-session"])
        later = dict(new, claude_session_id="0f0f0f0f-0000-4000-8000-000000000000")
        self.assertEqual(shlex.split(B._headless_program(later))[-2:], ["--resume", "0f0f0f0f-0000-4000-8000-000000000000"])

    def test_only_ones_own_claude(self):
        no = [dict(preset="shell"), dict(preset="host-shell"), dict(preset="root-shell", launch="codex"),
              dict(preset="codex-tui"), dict(preset="mail-tui"), dict(preset="mail-shell", launch="claude"), dict(preset="claude-login"),
              dict(preset="claude-tui-winbox"), dict(owner="someone"), dict(read_only=True),
              dict(claude_session_id=None), dict(claude_session_id="../x")]
        for change in no:
            self.src = dict(self.src, **change)
            with self.subTest(change), self.assertRaises(ValueError):
                B.fork_session(SRC, None)
            self.src.update(preset="claude-tui", owner=None, read_only=None, launch=None, claude_session_id=CONV)
        self.assertEqual(self.tmux, [])
        with self.assertRaises(LookupError):
            B.fork_session("ffffffffffff", None)
        with self.assertRaises(LookupError):
            B.fork_session("../a1a1a1a1a1", None)

    def test_a_kind_the_devbox_wrote_into_its_meta_is_not_believed(self):
        # The leak review: a session in the devbox's tree whose meta says root (or host) Claude.
        for preset in ("root-shell", "host-shell"):
            self.src.update(preset=preset, launch="claude", tmux_location="root", cwd="/home/u/sandhome/x")
            with self.subTest(preset), self.assertRaises(ValueError):
                B.fork_session(SRC, None)
        self.assertEqual(self.tmux, [])
        # and a devbox Claude found in the host-only store is not one either
        self.src.update(preset="claude-tui", launch=None, tmux_location="container")
        self.move_src_to_host_store()
        with self.assertRaises(ValueError):
            B.fork_session(SRC, None)

    def test_the_chat_comes_along_and_the_point_is_recorded(self):
        new = B.fork_session(SRC, None)
        evs = [json.loads(l) for l in (self.root / new["id"] / "events.jsonl").read_text().splitlines()]
        self.assertEqual([e["seq"] for e in evs][:3], [1, 2, 3])            # the same numbers
        self.assertEqual(evs[3]["seq"], 4)                                   # its own go on
        self.assertEqual(B.load_meta(new["id"])["forked_from"],
                         {"session": SRC, "conversation": CONV, "seq": 3, "lineage": [{"session": SRC, "seq": 3}]})
        self.assertEqual((self.root / SRC / "events.jsonl").read_text().count("\n"), 3)   # the original's chat as it was

    def test_marks_back_to_the_root_and_a_gone_one(self):
        a = B.fork_session(SRC, "A")["id"]                    # S -> A at 3
        c = B.fork_session(SRC, "C")["id"]                    # S -> C at 3
        # A goes on (two events), then A -> B at 5
        with open(self.root / a / "events.jsonl", "a") as f:
            f.write(json.dumps({"seq": 5, "ts": 5, "type": "system", "text": "a5"}) + "\n")
        B._next_seq.pop(a, None)
        b = B.fork_session(a, "B")["id"]
        self.assertEqual(B.load_meta(b)["forked_from"]["lineage"], [{"session": a, "seq": 5}, {"session": SRC, "seq": 3}])
        name = lambda links: [l.get("label", "GONE") if not l.get("gone") else "GONE" for l in links]
        marks = lambda sid: [(m["seq"], name(m["links"])) for m in B.fork_marks(sid)]
        self.assertEqual(marks(b), [(3, ["調べもの", "C"]), (5, ["A"])])
        self.assertEqual(marks(SRC), [(3, ["A", "C"])])
        self.assertEqual(marks(a), [(3, ["調べもの", "C"]), (5, ["B"])])
        # A deleted: still a way back to the root from B, and A shows as gone
        import shutil
        shutil.rmtree(self.root / a)
        self.assertEqual(marks(b), [(3, ["調べもの", "C"]), (5, ["GONE"])])
        self.assertEqual(marks(SRC), [(3, ["GONE", "C"])])

    def email_box(self):
        saved = {n: getattr(B, n) for n in ("MAILBOX", "MAIL_PRESETS", "MAIL_TREE_PRESETS", "MAIL_SESSIONS_DIR", "TMUX_PRESETS",
                                            "resolve_mail_workdir", "mail_abs_cwd")}
        self.addCleanup(lambda: [setattr(B, n, v) for n, v in saved.items()])
        box = self.root / "mailbox"
        B.MAILBOX = {"container_name": "mailbox-u", "dir": box}
        B.MAIL_PRESETS, B.MAIL_TREE_PRESETS = {"mail-tui"}, {"mail-tui", "mail-shell"}
        B.MAIL_SESSIONS_DIR = self.root
        B.SESSIONS_DIR = self.root / "sandhome-tree"
        B.TMUX_PRESETS = {**B.TMUX_PRESETS, "mail-tui": {"command": ["sandbox", "--claude", "--fg", "box", "mailbox-u", str(box)],
                                                         "location": "host"}}
        B.resolve_mail_workdir = lambda rel: rel
        B.mail_abs_cwd = lambda d: d or str(box)
        self.src.update(preset="mail-tui", tmux_location="host", cwd=str(box / "work" / "x"))
        # the Email box's Claude starts as 会話だけ: the box's relay and filter, as installed
        chat = patch.multiple(B, BOX_CHAT=__file__, BOX_CHAT_FILTER=__file__, box_chat_filter_current=lambda: True,
                              MAIL_CHAT_DIR=self.root / "streams", CHAT_RECORD=self.root / "records", _chat_rec=set())
        chat.start()
        self.addCleanup(chat.stop)

    def test_devbox_chat_moves_through_email_chat_launcher(self):
        self.email_box()
        self.src.update(preset="claude-chat", tmux_location="container", stopped=True, alive=False)
        home = self.root / "dev"
        project = home / ".claude/projects/example"
        project.mkdir(parents=True)
        (project / (CONV + ".jsonl")).write_text("{}")
        box = B.MAILBOX["dir"]
        box.mkdir()
        with patch.multiple(B, SANDHOME=home, MAIL_CHAT_DIR=self.root / "streams",
                            CHAT_RECORD=self.root / "records", _chat_rec={SRC},
                            BOX_CHAT=__file__, BOX_CHAT_FILTER=__file__, box_chat_filter_current=lambda: True,
                            spawn_kind_of=lambda sid: "devbox" if sid == SRC else "mail",
                            list_tmux_sessions=lambda strict: set(), send_initial_message=lambda *a: None,
                            append_event=lambda *a: None, carry_over=lambda *a: None, after_carry_over=lambda *a: None,
                            archive_session=lambda *a: None):
            new = B.move_to_mailbox(SRC)
            self.assertTrue(new["chat"] and B.chat_is(new["id"]))
            self.assertEqual(new["preset"], "mail-tui")
            cmd = self.typed()
            self.assertIn("--chat", cmd)
            self.assertEqual(cmd[cmd.index("--resume")+1], CONV)
            self.assertIn(B.BOX_CHAT_FILTER, cmd)

    def test_an_email_box_claude_forks_through_the_boxs_launcher(self):
        self.email_box()
        new = B.fork_session(SRC, None)
        cmd = self.typed()
        self.assertEqual(new["preset"], "mail-tui")
        at = cmd.index("box")
        flags = cmd[cmd.index("--fg") + 1:at]
        i = flags.index("--resume")
        self.assertEqual(flags[i:i + 5], ["--resume", CONV, "--fork-session", "--session-id", new["claude_session_id"]])
        self.assertEqual(cmd[at:], ["box", "mailbox-u", str(self.root / "mailbox")])
        self.assertEqual(self.folders["assign"][new["id"]], "f1")

    def test_an_email_session_is_believed_only_in_the_boxs_tree(self):
        self.email_box()
        B.MAIL_SESSIONS_DIR = self.root / "elsewhere"      # this one is not where the box's sessions are
        with self.assertRaises(ValueError):
            B.fork_session(SRC, None)

    def test_the_tree_is_by_the_id_asked_not_the_metas_own(self):
        # The leak review: a meta whose id field names another session.
        self.src["id"] = "b2b2b2b2b2b2"
        with self.assertRaises(ValueError):
            B.fork_session(SRC, None)
        self.assertEqual(self.tmux, [])

    def test_someone_it_is_shared_with_does_not_see_where_it_came_from(self):
        # The leak review: the owner's other session ids stay the owner's.
        self.src.update(forked_from={"session": "b2b2b2b2b2b2", "conversation": CONV, "seq": 3, "lineage": []},
                        fork_conv=CONV)
        saved = (B.iter_session_dirs, B.share_mode)
        B.iter_session_dirs = lambda *a, **kw: [self.root / SRC]
        B.share_mode = lambda meta, who: "read"
        try:
            rows = self.saved["list_sessions"](on_behalf_of="v")
        finally:
            B.iter_session_dirs, B.share_mode = saved
        self.assertEqual([r["id"] for r in rows], [SRC])
        self.assertNotIn("forked_from", rows[0])
        self.assertNotIn("fork_conv", rows[0])

    def test_old_records_of_gone_sessions_are_dropped(self):
        old = 1.0
        forks = {"aaaaaaaaaab1": {"parent": "aaaaaaaaaab0", "seq": 1, "ts": old, "lineage": []},   # both gone, old: dropped
                 "aaaaaaaaaab2": {"parent": SRC, "seq": 1, "ts": old, "lineage": []},              # its parent is here: kept
                 "aaaaaaaaaab3": {"parent": "aaaaaaaaaab0", "seq": 1, "ts": B.time.time(), "lineage": []}}   # recent: kept
        self.assertEqual(sorted(B._prune_forks(forks)), ["aaaaaaaaaab2", "aaaaaaaaaab3"])

    def test_a_loop_in_the_records_ends(self):
        forks = {"aaaaaaaaaaa1": {"parent": "aaaaaaaaaaa2", "seq": 1, "lineage": [
                     {"session": "aaaaaaaaaaa2", "seq": 1}, {"session": "aaaaaaaaaaa1", "seq": 1}, {"session": "aaaaaaaaaaa2", "seq": 1}]},
                 "aaaaaaaaaaa2": {"parent": "aaaaaaaaaaa1", "seq": 1, "lineage": [{"session": "aaaaaaaaaaa1", "seq": 1}]}}
        B.save_forks(forks)
        self.assertEqual(B._fork_lineage("aaaaaaaaaaa1", forks["aaaaaaaaaaa1"]["lineage"]), [{"session": "aaaaaaaaaaa2", "seq": 1}])
        self.assertEqual([m["seq"] for m in B.fork_marks("aaaaaaaaaaa1")], [1])

    def test_not_an_extensions_group(self):
        saved = dict(B._EXT["groups"])
        B._EXT["groups"]["g"] = {"infer": None, "folder": None, "ext": "x"}
        try:
            self.src["group"] = "g"
            with self.assertRaises(ValueError):
                B.fork_session(SRC, None)
        finally:
            B._EXT["groups"].clear()
            B._EXT["groups"].update(saved)

    def test_a_marked_groups_session_is_refused_by_the_backends_record_too(self):
        # The leak review: the box wiped group and origin from the meta; origins.json still says.
        saved = (dict(B._EXT["groups"]), B._load_origins)
        B._EXT["groups"]["feedx"] = {"infer": None, "folder": None, "ext": "x",
                                     "mark": {"icon": "✉", "name": "feed", "hide_title": True}}
        B._load_origins = lambda: {SRC: "feedx"}
        try:
            with self.assertRaises(ValueError):
                B.fork_session(SRC, None)
        finally:
            B._EXT["groups"].clear()
            B._EXT["groups"].update(saved[0])
            B._load_origins = saved[1]
        self.assertEqual(self.tmux, [])

    def test_the_name_has_no_control_or_format_characters(self):
        # The leak review: the default comes from a title the box can write.
        self.src["label"] = "件\x1b[31m名\u202e\u200b"
        self.assertEqual(B.fork_session(SRC, None)["label"], "件[31m名 分岐")
        # the second fork of it: one name, one live session (2026-12-06) -- 「… 2」
        self.assertEqual(B.fork_session(SRC, "\x00\u200b")["label"], "件[31m名 分岐 2")

    def test_create_session_refuses_a_fork_it_cannot_make(self):
        for kw in ({"replace_session": SRC}, {"resume": None}):
            with self.subTest(kw), self.assertRaises(ValueError):
                B.create_session("claude-tui", "x", **{"resume": CONV, "fork": SRC, **kw})


    # ⎇ ここで分岐 (2026-12-08): one's own devbox Claude, from a message
    def mid_setup(self):
        sandhome = self.root / "sandhome"
        proj = sandhome / ".claude" / "projects" / "p"
        proj.mkdir(parents=True)
        user = lambda t: {"type": "user", "sessionId": CONV, "cwd": "/w", "message": {"role": "user", "content": t}}
        said = lambda t: {"type": "assistant", "sessionId": CONV, "cwd": "/w", "message": {"role": "assistant", "content": [{"type": "text", "text": t}]}}
        self.log = [user("one"), said("a1"), user("two"), said("a2"), user("three"), said("a3")]
        (proj / f"{CONV}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in self.log))
        evs = [("user_message", "one"), ("agent_output", "a1"), ("user_message", "two"), ("agent_output", "a2"),
               ("user_message", "three"), ("agent_output", "a3")]
        (self.root / SRC / "events.jsonl").write_text("".join(json.dumps({"seq": i + 1, "ts": i, "type": k, "text": t}) + "\n"
                                                             for i, (k, t) in enumerate(evs)))
        self.src.update(cwd="/w")
        for n, v in {"SANDHOME": sandhome, "claude_project_dir": lambda cwd: proj}.items():
            self.saved.setdefault(n, getattr(B, n))
            setattr(B, n, v)
        return proj

    def test_from_a_message_a_new_conversation_up_to_its_turn(self):
        proj = self.mid_setup()
        new = B.fork_session(SRC, None, at=3)
        conv = new["claude_session_id"]
        self.assertNotEqual(conv, CONV)
        rows = [json.loads(x) for x in (proj / f"{conv}.jsonl").read_text().splitlines()]
        self.assertEqual([r["message"]["content"] if r["type"] == "user" else r["message"]["content"][0]["text"] for r in rows],
                         ["one", "a1", "two", "a2"])
        self.assertTrue(all(r["sessionId"] == conv for r in rows))
        cmd = self.typed()
        i = cmd.index("--resume")
        self.assertEqual(cmd[i:i + 2], ["--resume", conv])
        self.assertNotIn("--fork-session", cmd)                          # its own copy: nothing to fork
        chat = [json.loads(x) for x in (self.root / new["id"] / "events.jsonl").read_text().splitlines()]
        self.assertEqual([e["text"] for e in chat if e["type"] != "system"], ["one", "a1", "two", "a2"])
        self.assertEqual(json.loads((proj / f"{CONV}.jsonl").read_text().splitlines()[-1])["message"]["content"][0]["text"], "a3")

    def test_from_the_last_message_is_the_whole_fork(self):
        self.mid_setup()
        new = B.fork_session(SRC, None, at=5)
        cmd = self.typed()
        i = cmd.index("--resume")
        self.assertEqual(cmd[i:i + 3], ["--resume", CONV, "--fork-session"])
        self.assertEqual(new["forked_from"]["conversation"], CONV)

    def test_from_a_message_only_in_the_devbox(self):
        self.mid_setup()
        self.src.update(preset="host-shell", launch="claude", tmux_location="host")
        self.move_src_to_host_store()
        with self.assertRaises(ValueError):
            B.fork_session(SRC, None, at=3)
        self.assertEqual(self.tmux, [])


if __name__ == "__main__":
    unittest.main()


class HostChatTest(unittest.TestCase):
    """会話だけ on the host (段4, claude-chat-host): the host's shell with `claude -p` typed in, kept so
    on a resume in place, switched to and from the screen in its place; never root's."""
    tearDown = ForkTest.tearDown
    typed = ForkTest.typed

    def setUp(self):
        ForkTest.setUp(self)
        state = self.root / "state"
        state.mkdir(exist_ok=True)
        more = {"CHAT_RECORD": state / "chat_sessions.json", "CHAT_STATE_DIR": state / "chat",
                "_chat_rec": None, "_chat_mem": {}}
        self.saved.update({n: getattr(B, n) for n in more if n not in self.saved})
        for n, v in more.items():
            setattr(B, n, v)
        B.HOST_SESSIONS_DIR = self.root
        B.SESSIONS_DIR = self.root / "sandhome-tree"

    def line(self):
        lines = [str(a[3]) for _, a in self.tmux if a[0] == "send-keys" and "mkfifo" in str(a[3])]
        return lines[-1] if lines else None

    def test_a_host_chat_types_claude_p_into_its_shell(self):
        new = B.create_session("claude-chat-host", "ホストの会話")
        self.assertEqual((new["preset"], new["launch"], new["tmux_location"], new["chat"]),
                         ("host-shell", "claude", "host", True))
        self.assertTrue(B.chat_is(new["id"]))
        line = self.line()
        self.assertIn('mkfifo -m 600 "$i"', line)
        self.assertIn("AIZA_CHAT=1 claude ", line)
        self.assertIn(" -p --input-format stream-json --output-format stream-json", line)
        self.assertIn("--permission-prompt-tool stdio", line)
        self.assertIn('"aiza-init"', line)

    def test_a_resume_in_place_stays_a_chat_and_the_screen_one_does_not(self):
        new = B.create_session("claude-chat-host", "ホストの会話")
        sid = new["id"]
        B.save_meta(sid, dict(new, stopped=True, alive=False, claude_session_id=CONV2))
        self.tmux.clear()
        again = B.create_session("host-shell", "ホストの会話", resume=CONV2, replace_session=sid)
        self.assertTrue(again["chat"] and B.chat_is(again["id"]))
        self.assertIn(f"--resume '{CONV2}'", self.line())
        # 「画面を着ける」: the same conversation as a screen one, in its place
        B.save_meta(again["id"], dict(again, stopped=True, alive=False, claude_session_id=CONV2))
        self.tmux.clear()
        tui = B.chat_switch(again["id"], "tui")
        self.assertFalse(B.chat_is(tui["id"]))
        self.assertIsNone(self.line())
        self.assertTrue([a for _, a in self.tmux if a[0] == "send-keys" and f"--resume '{CONV2}'" in str(a[3])
                         and " -p " not in str(a[3])])

    def test_roots_runs_under_the_relay_and_never_a_shell(self):
        # 段4: root's 会話だけ is claude under aiza-chat-relay, never `claude -p` straight in root's shell;
        # a devbox shell has none. A host's or root's Codex has one (aiza-codex-chat, tests/test_codex_headless).
        for preset in ("shell",):
            B._REQ.chat_shell = True
            try:
                with self.assertRaises(ValueError, msg=preset):
                    B.create_session(preset, "x")
            finally:
                B._REQ.chat_shell = None
        real = os.path.isfile
        with patch("os.path.isfile", lambda p: True if p == B.CODEX_CHAT_BIN else real(p)):
            B._REQ.chat_shell = True
            try:
                new = B.create_session("codex-host", "x")
            finally:
                B._REQ.chat_shell = None
        self.assertEqual((new["launch"], new["chat"]), ("codex", True))
        self.assertIn(f"AIZA_CHAT=1 {B.CODEX_CHAT_BIN}", self.line())
        self.assertNotIn("stream-json", self.line())
        line = B.chat_root_line("claude --permission-mode auto", "abcdef012345", True)
        self.assertIn(f"AIZA_VIA='{B.CHAT_RELAY} ", line)
        self.assertNotIn("mkfifo", line)
