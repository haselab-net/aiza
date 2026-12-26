"""Email の箱の Codex を寝かせの期限に起こす (2026-12-15, 漏洩対策 監査 可 with conditions).

Root (aiza-resume-after-boot) marks the running Codex before aiza stops it idle: in the box's container
only (its PID namespace and cgroup, never the user's tmux), exactly one process whose exe is the box's
codex and whose exec carried this session, and exactly one rollout it holds open whose first line names
the thread. Root's note "marked <thread> <generation>" is kept by the backend as its own record; root's
resume at the date is taken only with that generation and thread, and only while the exception's terms
hold. A synthetic /proc here; no real box.

    python3 -m unittest tests.test_mail_codex_wake -v
"""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from site_ext import load_rab, needs_site  # noqa: E402
from test_shared_search import load_backend  # noqa: E402

B = load_backend()
SID = "aaaaaaaaaa01"
THREAD = "0123abcd-0000-4000-8000-0123456789ab"
GEN = "ab" * 24


R = load_rab("aiza_rab_mail")


class FakeProc:
    """A /proc with the box's init (pid 100) and processes made by add()."""

    def __init__(self, base):
        self.base = Path(base)
        self.proc = self.base / "proc"
        self.home = str(self.base / "home" / "mailbox")
        self.codex = self.base / "bin" / "codex"
        self.codex.parent.mkdir(parents=True)
        self.codex.write_bytes(b"\x7fELF")
        self.other = self.base / "bin" / "other"
        self.other.write_bytes(b"\x7fELF")
        self.ns = self.base / "ns-box"
        self.ns.write_text("")
        self.ns_other = self.base / "ns-host"
        self.ns_other.write_text("")
        init = self.proc / "100"
        (init / "ns").mkdir(parents=True)
        os.symlink(self.ns, init / "ns" / "pid")
        (init / "cgroup").write_text("0::/machine.slice/libpod-box.scope\n")
        os.symlink("/", init / "root")
        self.sessions = Path(self.home) / ".codex" / "sessions" / "2026" / "12" / "15"
        self.sessions.mkdir(parents=True)

    def rollout(self, thread=THREAD, source="cli", first=None):
        p = self.sessions / f"rollout-2026-12-15T10-00-00-{thread}.jsonl"
        head = first if first is not None else json.dumps(
            {"timestamp": "t", "type": "session_meta", "payload": {"id": thread, "source": source}})
        p.write_text(head + "\n" + '{"type":"x"}\n')
        return p

    def add(self, pid, sid=SID, exe=None, ns=None, cgroup=None, fds=()):
        d = self.proc / str(pid)
        (d / "ns").mkdir(parents=True)
        (d / "fd").mkdir()
        os.symlink(ns or self.ns, d / "ns" / "pid")
        (d / "cgroup").write_text(cgroup or "0::/machine.slice/libpod-box.scope\n")
        os.symlink(exe or self.codex, d / "exe")
        env = [b"HOME=" + self.home.encode(), f"AIZA_TALKTO={self.home}/.aiza/{sid}/talkto_out.jsonl".encode()]
        (d / "environ").write_bytes(b"\0".join(env) + b"\0")
        for i, target in enumerate(fds):
            os.symlink(target, d / "fd" / str(i + 3))

    def find(self, sid=SID):
        with (patch.object(R, "_box_codex_real", lambda link=None: str(self.codex)),
              patch.object(R, "BOX_CODEX_UID", os.getuid())):
            return R.find_mail_codex("alice", sid, 100, self.home, proc=str(self.proc))


@needs_site
class FindMailCodexTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.p = FakeProc(self.tmp.name)

    def test_the_one_codex_and_the_one_rollout_name_the_thread(self):
        self.p.add(200, fds=[self.p.rollout(), "/dev/null"])
        self.assertEqual(self.p.find(), (200, THREAD))

    def test_the_boxs_own_words_do_not_decide(self):
        # a second Codex with this session's env (the box can start one): two, not marked
        self.p.add(200, fds=[self.p.rollout()])
        self.p.add(201, fds=[self.p.rollout()])
        self.assertEqual(self.p.find(), (None, "many-codex"))

    def test_only_the_boxs_codex_in_the_boxs_namespace(self):
        r = self.p.rollout()
        self.p.add(200, exe=self.p.other, fds=[r])                       # not the box's codex
        self.p.add(201, ns=self.p.ns_other, fds=[r])                     # another namespace
        self.p.add(202, cgroup="0::/user.slice\n", fds=[r])              # another cgroup
        self.p.add(203, sid="bbbbbbbbbb02", fds=[r])                     # another session's
        self.assertEqual(self.p.find(), (None, "no-codex"))

    def test_exactly_one_rollout_held(self):
        other = "1111aaaa-0000-4000-8000-0123456789ab"
        self.p.add(200, fds=[self.p.rollout(), self.p.rollout(other)])
        self.assertEqual(self.p.find(), (None, "many-rollouts"))

    def test_no_rollout_or_one_outside_its_sessions(self):
        elsewhere = Path(self.tmp.name) / f"rollout-2026-12-15T10-00-00-{THREAD}.jsonl"
        elsewhere.write_text("{}\n")
        self.p.add(200, fds=[elsewhere])
        self.assertEqual(self.p.find(), (None, "no-rollout"))

    def test_the_first_line_must_name_that_thread(self):
        for first in (json.dumps({"type": "session_meta", "payload": {"id": "ffffffff-0000-4000-8000-0123456789ab",
                                                                      "source": "cli"}}),
                      json.dumps({"type": "session_meta", "payload": {"id": THREAD, "source": "exec"}}),
                      json.dumps({"type": "response_item"}), "not json", "x" * (R.HEADER_MAX + 10)):
            with self.subTest(first=first[:30]):
                sub = FakeProc(tempfile.mkdtemp(dir=self.tmp.name))
                sub.add(200, fds=[sub.rollout(first=first)])
                self.assertEqual(sub.find(), (None, "bad-rollout"))

    def test_a_fifo_is_not_read(self):
        f = self.p.sessions / f"rollout-2026-12-15T10-00-00-{THREAD}.jsonl"
        os.mkfifo(f)
        self.p.add(200, fds=[f])
        self.assertEqual(self.p.find(), (None, "no-rollout"))      # S_ISREG first: never opened

    def test_a_codex_binary_reached_through_a_link_in_the_box_is_not_it(self):
        with (patch.object(R, "_box_codex_real", lambda link=None: str(self.p.base / "bin" / "link")),
              patch.object(R, "BOX_CODEX_UID", os.getuid())):
            os.symlink(self.p.codex, self.p.base / "bin" / "link")
            got = R.find_mail_codex("alice", SID, 100, self.p.home, proc=str(self.p.proc))
        self.assertIn(got, ((None, "no-box"), (None, "odd-codex")))   # O_NOFOLLOW: the link itself, refused


@needs_site
class MarkRequestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        (self.dir / "wake").mkdir()
        self.key = self.dir / "key"
        self.key.write_text("k\n")
        for p in (patch.object(R, "WAKE_DIR", str(self.dir / "wake")), patch.object(R, "ROOT_CLI_KEY", str(self.key)),
                  patch.object(R, "MARK_DONE", str(self.dir / "mark")), patch.object(R, "WAKE_DONE", str(self.dir / "done")),
                  patch.object(R, "WAKE_DONE_UID", os.getuid()), patch.object(R, "log", lambda m: None)):
            p.start()
            self.addCleanup(p.stop)

    def test_a_mark_request_is_checked_before_anything(self):
        marked = []
        (self.dir / "wake" / f"{SID}.mark").write_text("")
        os.symlink(self.dir / "key", self.dir / "wake" / "bbbbbbbbbb02.mark")      # a link: refused
        (self.dir / "wake" / "zz.mark").write_text("")                              # not a session's
        with patch.object(R, "mark_mail_codex", lambda user, sid: marked.append(sid)):
            R.wake()
        self.assertEqual(marked, [SID])
        self.assertEqual(os.listdir(self.dir / "wake"), [])

    def test_marked_leaves_roots_note_and_ng_says_why(self):
        import pwd
        user = pwd.getpwuid(os.getuid()).pw_name
        cfg = self.dir / "mailbox.json"
        cfg.write_text(json.dumps({"container_name": "mail", "dir": "~/mailbox"}))
        with (patch.object(R, "MAILBOX_CONFIG", str(cfg)), patch.object(R, "_box_init_pid", lambda c: 100),
              patch.object(R, "find_mail_codex", lambda *a, **k: (200, THREAD))):
            R.mark_mail_codex(user, SID)
        words = (self.dir / "mark" / user / SID).read_text().split()
        self.assertEqual(words[:2], ["marked", THREAD])
        self.assertRegex(words[2], r"^[0-9a-f]{48}$")
        with (patch.object(R, "MAILBOX_CONFIG", str(cfg)), patch.object(R, "_box_init_pid", lambda c: 100),
              patch.object(R, "find_mail_codex", lambda *a, **k: (None, "many-codex"))):
            R.mark_mail_codex(user, SID)
        self.assertEqual((self.dir / "mark" / user / SID).read_text(), "ng many-codex\n")

    def test_the_wake_of_an_email_codex_goes_to_the_backend_without_roots_note(self):
        # 監査: /run is gone after a reboot and root's notes go after a day; the backend's record decides
        import pwd
        user = pwd.getpwuid(os.getuid()).pw_name
        (self.dir / "wake" / SID).write_text('{"mail_codex": true}\n')
        calls, said = [], []
        with (patch.object(R, "backend", lambda *a, **k: calls.append((a, k)) or (201, {"id": SID})),
              patch.object(R, "wake_report", lambda u, s, r: said.append(r)),
              patch.object(R, "root_deferred", lambda *a, **k: self.fail("not a root shell's"))):
            R.wake()
        (args, kw), = calls
        self.assertEqual(args[:4], (user, "POST", f"/sessions/{SID}/mail-codex-root-resume", {}))
        self.assertEqual(kw["headers"], {"X-Aiza-Root-Cli": "k"})
        self.assertEqual(said, ["ok"])
        (self.dir / "wake" / SID).write_text('{"text": "x"}\n{"mail_codex": true}\n')
        with (patch.object(R, "backend", lambda *a, **k: (400, {"error": "refused"})),
              patch.object(R, "wake_report", lambda u, s, r: said.append(r))):
            R.wake()
        self.assertEqual(said, ["ok", "ng mail-codex-refused"])

    def test_a_wake_without_the_mail_codex_line_is_a_root_shells_as_before(self):
        (self.dir / "wake" / SID).write_text('{"text": "x"}\n{"mail_codex": 1}\n')
        calls = []
        with (patch.object(R, "backend", lambda *a, **k: calls.append(a) or (201, {})),
              patch.object(R, "wake_report", lambda u, s, r: None),
              patch.object(R, "meta_path", lambda *a: None)):
            R.wake()
        self.assertEqual(calls, [])


class BackendTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        (self.dir / "wake").mkdir()
        (self.dir / "mark" / B.getpass.getuser()).mkdir(parents=True)
        self.meta = {"id": SID, "preset": "mail-shell", "launch": "codex", "tmux_location": "host",
                     "tmux_name": SID, "stopped": True}
        self.task = {"state": "snooze", "until": time.time() - 5, "auto_stopped": time.time() - 3600, "text": "待つ"}
        for p in (patch.object(B, "MAIL_CODEX_MARKS", self.dir / "marks.json"),
                  patch.object(B, "MAIL_CODEX_MARK_DONE", str(self.dir / "mark")),
                  patch.object(B, "MAIL_CODEX_MARK_UID", os.getuid()),
                  patch.object(B, "WAKE_DIR", str(self.dir / "wake")),
                  patch.object(B, "MAILBOX", B.MAILBOX or {"dir": self.dir, "container_name": "mail"}),
                  patch.object(B, "LAUNCH_PRESETS", dict(B.LAUNCH_PRESETS, **{"codex-mail": ("mail-shell", "codex")})),
                  patch.object(B, "spawn_kind_of", lambda sid: "mail"),
                  patch.object(B, "load_meta", lambda sid: self.meta),
                  patch.object(B, "load_task", lambda sid: self.task)):
            p.start()
            self.addCleanup(p.stop)
        B._mail_codex_mark_asked.clear()
        self.addCleanup(lambda: [delattr(B._REQ, "root_cli")] if hasattr(B._REQ, "root_cli") else None)

    def note(self, text):
        (self.dir / "mark" / B.getpass.getuser() / SID).write_text(text + "\n")

    def record(self):
        B._state_map_put(B.MAIL_CODEX_MARKS, SID, {"thread": THREAD, "gen": GEN, "ts": time.time()})

    def test_stopped_only_once_root_marked_it(self):
        meta = dict(self.meta, stopped=False)
        now = time.time()
        self.assertFalse(B._mail_codex_marked(SID, meta, now))          # asks root
        self.assertTrue((self.dir / "wake" / f"{SID}.mark").exists())
        self.assertFalse(B._mail_codex_marked(SID, meta, now + 1))      # no answer yet: not stopped
        self.note(f"marked {THREAD} {GEN}")
        self.assertTrue(B._mail_codex_marked(SID, meta, now + 2))
        rec = B._state_map(B.MAIL_CODEX_MARKS)[SID]
        self.assertEqual((rec["thread"], rec["gen"]), (THREAD, GEN))

    def test_root_could_not_mark_it_stays_running(self):
        now = time.time()
        B._mail_codex_marked(SID, self.meta, now)
        self.note("ng many-codex")
        self.assertFalse(B._mail_codex_marked(SID, self.meta, now + 1))
        self.assertNotIn(SID, B._state_map(B.MAIL_CODEX_MARKS))

    def test_a_note_not_roots_or_older_than_the_ask_does_not_count(self):
        now = time.time()
        self.note(f"marked {THREAD} {GEN}")
        os.utime(self.dir / "mark" / B.getpass.getuser() / SID, (now - 3600, now - 3600))
        self.assertFalse(B._mail_codex_marked(SID, self.meta, now))
        self.assertFalse(B._mail_codex_marked(SID, self.meta, now + 1))
        with patch.object(B, "MAIL_CODEX_MARK_UID", os.getuid() + 1):
            self.note(f"marked {THREAD} {GEN}")
            self.assertFalse(B._mail_codex_marked(SID, self.meta, now + 2))

    def test_roots_resume_needs_its_key_the_record_and_the_terms(self):
        self.record()
        B._REQ.root_cli = True
        self.assertIs(B._require_mail_codex_root(SID, THREAD, GEN), self.meta)
        for thread, gen in ((THREAD, "cd" * 24), ("ffffffff-0000-4000-8000-0123456789ab", GEN), (THREAD, None)):
            with self.assertRaises(ValueError):
                B._require_mail_codex_root(SID, thread, gen)
        B._REQ.root_cli = False
        with self.assertRaises(ValueError):
            B._require_mail_codex_root(SID, THREAD, GEN)
        B._REQ.root_cli = True
        for change in ({"archived": True}, {"shared_with": ["bob"]}, {"share_mode": "read"}, {"owner": "bob"},
                       {"launch": "claude"}, {"stopped": False}):
            with self.subTest(change=change):
                saved = self.meta
                self.meta = dict(saved, **change)
                with self.assertRaises(ValueError):
                    B._require_mail_codex_root(SID, THREAD, GEN)
                self.meta = saved
        for change in ({"auto_stopped": None}, {"until": time.time() + 3600}, {"state": "done"}):
            with self.subTest(change=change):
                saved = self.task
                self.task = dict(saved, **change)
                with self.assertRaises(ValueError):
                    B._require_mail_codex_root(SID, THREAD, GEN)
                self.task = saved

    def test_the_owners_resume_redaction_archive_delete_share_drop_it(self):
        for drop in (lambda: B._mail_codex_mark_drop(SID, why="resumed by its owner"),
                     lambda: B._mail_codex_mark_drop(thread=THREAD, why="a redaction")):
            self.record()
            drop()
            self.assertNotIn(SID, B._state_map(B.MAIL_CODEX_MARKS))
        for name, call in (("_archive_session", lambda: B.archive_session(SID, True)),
                           ("_delete_session", lambda: B.delete_session(SID)),
                           ("_share_session", lambda: B.share_session(SID, "bob"))):
            with self.subTest(name=name), patch.object(B, name, lambda *a, **k: None):
                self.record()
                call()
                self.assertNotIn(SID, B._state_map(B.MAIL_CODEX_MARKS))
        self.record()
        with patch.object(B, "REDACT_PENDING_DIR", self.dir / "redact"):
            B._redact_pending_add(THREAD, "p", "host", {})
        self.assertNotIn(SID, B._state_map(B.MAIL_CODEX_MARKS))

    def test_roots_resume_takes_the_thread_from_the_record_only(self):
        self.record()
        seen = []
        with patch.object(B, "create_session", lambda *a, **k: seen.append(k) or {"id": SID}):
            st, body = self.route({})
        self.assertEqual(st, 201)
        self.assertEqual((seen[0]["resume"], seen[0]["mail_codex_root"], seen[0]["replace_session"]),
                         (THREAD, GEN, SID))
        for bad in ({"resume": "ffffffff-0000-4000-8000-0123456789ab"}, {"generation": GEN}):
            with patch.object(B, "create_session", lambda *a, **k: self.fail("not with a named thread")):
                self.assertEqual(self.route(bad)[0], 400)
        B._mail_codex_mark_drop(SID, why="test")
        with patch.object(B, "create_session", lambda *a, **k: self.fail("no record")):
            self.assertEqual(self.route({})[0], 400)
        with patch.object(B, "create_session", lambda *a, **k: self.fail("not root's")):
            self.record()
            self.assertEqual(self.route({}, root=False)[0], 403)

    def route(self, body, root=True):
        """The mail-codex-root-resume branch of the handler, driven as its own function."""
        out = []

        class H:
            def _json(self, status, obj):
                out.append((status, obj))
                return status, obj

            def _read_json_body(self):
                return body
        B._REQ.root_cli = root
        B._mail_codex_root_route(H(), SID, None)
        return out[-1]

    def test_the_wake_request_says_mail_codex(self):
        self.assertTrue(B._ask_root_to_wake_mail_codex(SID))
        self.assertEqual((self.dir / "wake" / SID).read_text(), '{"mail_codex": true}\n')

    def test_the_date_asks_root_and_waits_for_its_word(self):
        self.record()
        started = []

        class T:
            def __init__(self, target, args, daemon):
                started.append(target)

            def start(self):
                pass
        pushed = []
        with (patch.object(B.threading, "Thread", T),
              patch.object(B, "_task_push_due", lambda *a: pushed.append(a))):
            B._task_wake_at_until(SID, self.meta, self.task)
        self.assertEqual(started, [B._root_wake_watch])
        self.assertTrue((self.dir / "wake" / SID).exists())
        self.assertEqual(pushed, [])
        self.assertIn("text", B._state_map(B.MAIL_CODEX_MARKS)[SID])

    def test_without_a_mark_the_date_is_pushed_as_before(self):
        pushed = []
        with patch.object(B, "_task_push_due", lambda *a: pushed.append(a[0])):
            B._task_wake_at_until(SID, self.meta, self.task)
        self.assertEqual(pushed, [SID])
        self.assertFalse((self.dir / "wake" / SID).exists())

    def test_create_session_takes_roots_kind_only_with_roots_key(self):
        B._REQ.root_cli = False
        with self.assertRaises(ValueError):
            B.create_session("mail-shell", None, resume=THREAD, replace_session=SID, mail_codex_root=GEN)
        B._REQ.root_cli = True
        with self.assertRaises(ValueError):            # both kinds at once
            B.create_session("mail-shell", None, resume=THREAD, replace_session=SID, mail_codex_root=GEN,
                             mail_codex_generation="0" * 64)
        with self.assertRaises(ValueError):            # a thread not a UUID
            B.create_session("mail-shell", None, resume="x" * 20, replace_session=SID, mail_codex_root=GEN)


if __name__ == "__main__":
    unittest.main()
