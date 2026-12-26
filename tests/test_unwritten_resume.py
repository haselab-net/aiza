"""↻ on an ended session whose Claude never wrote its conversation (2026-12-18): two
Email box chats ended within a second, before the box's Claude ever started, and their ↻ was refused
(400, "no such conversation in that directory"). Now it starts that conversation anew under the same
id (--session-id), saying so in its chat (what was sent before is not handed over again: the Email
box can write its events); a conversation that is there is resumed as before, and anything else of
that name (a link) is still refused.

    python3 -m unittest discover -s tests -v
"""
import os
import tempfile
import unittest

from test_shared_search import B

CONV = "4c39362e-0000-4000-8000-000000000001"
ENDED = "a1b2c3d4e5f6"


class Past(Exception):
    pass


class UnwrittenResumeHelperTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.proj = os.path.join(self.tmp.name, "proj")
        os.mkdir(self.proj)
        self.saved = B.claude_project_dir
        B.claude_project_dir = lambda cwd, home=None: __import__("pathlib").Path(self.proj)

    def tearDown(self):
        B.claude_project_dir = self.saved
        self.tmp.cleanup()

    def meta(self, **kw):
        m = {"stopped": True, "claude_session_id": CONV}
        m.update(kw)
        return m

    def test_never_written_gives_its_id(self):
        self.assertEqual(B.unwritten_resume("/x", CONV, self.meta()), CONV)

    def test_written_or_link_is_not_taken(self):
        path = os.path.join(self.proj, CONV + ".jsonl")
        open(path, "w").close()
        self.assertIsNone(B.unwritten_resume("/x", CONV, self.meta()))
        os.unlink(path)
        os.symlink("/nonexistent", path)       # a dangling link: still something of that name
        self.assertIsNone(B.unwritten_resume("/x", CONV, self.meta()))

    def test_only_the_ended_sessions_own_conversation(self):
        for meta in (None, self.meta(stopped=False), self.meta(claude_session_id="other-conv-id")):
            self.assertIsNone(B.unwritten_resume("/x", CONV, meta))
        for bad in (None, "", "../../etc/passwd", "a" * 80):
            self.assertIsNone(B.unwritten_resume("/x", bad, self.meta(claude_session_id=bad)))


class UnwrittenResumeCreateTest(unittest.TestCase):
    """create_session for the Email box's chat, stopped just after the conversation id is chosen."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        self.ended = {"id": ENDED, "preset": "mail-tui", "stopped": True, "claude_session_id": CONV,
                      "chat": True, "tmux_location": "host"}
        root = B._creation_root("mail-tui")
        stubs = {
            "MAILBOX": {"dir": __import__("pathlib").Path(self.home)},
            "list_sessions": lambda on_behalf_of=None: [],
            "load_meta": lambda sid: dict(self.ended) if sid == ENDED else None,
            "resolve_mail_workdir": lambda rel: None,
            "session_dir": lambda sid, preset=None: root / sid,
            "_redact_pending_apply": lambda *a, **k: None,
            "_unlockd_call": lambda verb, **fields: {"ok": True, "unlocked": True, "tier": "root"},
            "require_unlock_if_outside_sandbox": lambda location: None,
            "stop_later_drop": self._past,
            # the Email box's chat needs the box's relay and filter installed
            "BOX_CHAT": __file__,
            "BOX_CHAT_FILTER": __file__,
        }
        self.saved = {n: getattr(B, n) for n in stubs}
        for n, v in stubs.items():
            setattr(B, n, v)

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        self.tmp.cleanup()

    @staticmethod
    def _past(*a, **k):
        raise Past()

    def chosen(self):
        # (not assertRaises: it clears the frames looked at here)
        try:
            B.create_session("mail-tui", None, resume=CONV, replace_session=ENDED)
        except Past as e:
            tb = e.__traceback__
        else:
            self.fail("create_session did not get to the conversation id")
        while tb is not None:
            if tb.tb_frame.f_code.co_name == "create_session" and "assigned_claude_session_id" in tb.tb_frame.f_locals:
                loc = tb.tb_frame.f_locals
                return loc["resume_id"], loc["assigned_claude_session_id"]
            tb = tb.tb_next
        self.fail("create_session's frame not found")

    def test_never_written_starts_anew_under_the_same_id(self):
        self.assertEqual(self.chosen(), (None, CONV))

    def test_written_is_resumed_as_before(self):
        proj = B.claude_project_dir(str(B.MAILBOX["dir"]), home=B.MAILBOX["dir"])
        proj.mkdir(parents=True)
        (proj / f"{CONV}.jsonl").write_text("")
        self.assertEqual(self.chosen(), (CONV, None))

    def test_a_link_of_that_name_is_still_refused(self):
        proj = B.claude_project_dir(str(B.MAILBOX["dir"]), home=B.MAILBOX["dir"])
        proj.mkdir(parents=True)
        os.symlink("/nonexistent", proj / f"{CONV}.jsonl")
        with self.assertRaises(ValueError):
            B.create_session("mail-tui", None, resume=CONV, replace_session=ENDED)

    def test_another_sessions_conversation_is_still_refused(self):
        self.ended["claude_session_id"] = "other-conv-0001"
        with self.assertRaises(ValueError):
            B.create_session("mail-tui", None, resume=CONV, replace_session=ENDED)


class SshUnwrittenTest(unittest.TestCase):
    """The same on an ssh machine: only when every place its log could be in answered that it is not there."""

    def setUp(self):
        from pathlib import Path
        from unittest import mock
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home, self.rc = Path(tmp.name), None
        self.own = ".aiza-claude/me"
        self.ended = {"stopped": True, "claude_session_id": CONV, "ssh_claude_dir": ".aiza-claude/old"}

        def invoke(machine, cmd, **kw):
            if self.rc is not None:
                return B.subprocess.CompletedProcess([], self.rc, "", "")
            return B.subprocess.run(["bash", "-c", cmd], env={"HOME": str(self.home), "PATH": "/usr/bin:/bin"}, capture_output=True, text=True)

        def keys(rel, flags=os.O_RDONLY, **kw):
            return os.open(self.home / "keys" / rel, flags)
        p = mock.patch.multiple(B, _ssh_invoke_again=invoke, keys_open_rel=keys, ssh_claude_own_base=lambda m: self.own,
                                ssh_conversation_cwd=lambda m, c: None)
        p.start()
        self.addCleanup(p.stop)

    def put(self, base, name=CONV):
        d = self.home / base / "projects" / "C--x"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{name}.jsonl").write_text("{}")
        return d / f"{name}.jsonl"

    def place(self, **kw):
        return B.resolve_ssh_place("m", kw.get("cwd"), CONV, kw.get("ended", self.ended))

    def test_never_written_starts_under_its_id(self):
        self.put(".claude", "0c39362e-0000-4000-8000-000000000002")       # another's log
        self.assertEqual(self.place(), (None, None, CONV))
        with self.subTest("a folder"), __import__("unittest.mock").mock.patch.object(
                B, "resolve_ssh_resume_id", side_effect=ValueError("no such conversation in that directory")):
            self.assertEqual(self.place(cwd="/c/work"), ("/c/work", None, CONV))
            self.put(".claude")                                             # it is there, in another folder
            with self.assertRaises(ValueError):
                self.place(cwd="/c/work")

    def test_a_log_anywhere_or_no_answer_is_refused_as_before(self):
        for base in (".claude", ".aiza-claude/me", ".aiza-claude/old"):
            f = self.put(base)
            with self.assertRaises(ValueError):
                self.place()
            f.unlink()
        for rc in (255, 1, 124):
            self.rc = rc
            with self.assertRaises(ValueError):
                self.place()

    def test_the_users_own_directory_on_this_host(self):
        self.own = B.KEYS_BASE
        self.assertEqual(self.place(), (None, None, CONV))                 # no projects yet
        f = self.put("keys")
        with self.assertRaises(ValueError):
            self.place()
        f.unlink()
        f.symlink_to("/nonexistent")
        with self.assertRaises(ValueError):
            self.place()
        f.unlink()
        self.assertEqual(self.place(), (None, None, CONV))

    def test_only_the_ended_sessions_own(self):
        for ended in (None, dict(self.ended, stopped=False), dict(self.ended, claude_session_id="x")):
            with self.assertRaises(ValueError):
                self.place(ended=ended)


class FreshNoteTest(unittest.TestCase):
    def test_said_in_the_chat_and_nothing_handed_over_again(self):
        import inspect
        src = inspect.getsource(B.create_session_unlocked if hasattr(B, "create_session_unlocked") else B.create_session)
        self.assertIn("UNWRITTEN_FRESH_NOTE", src)
        self.assertIn("もう一度送ってください", B.UNWRITTEN_FRESH_NOTE)
        self.assertFalse(hasattr(B, "resend_never_taken"))


if __name__ == "__main__":
    unittest.main()
