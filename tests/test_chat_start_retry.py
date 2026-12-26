"""An Email box chat that ends at its start (the deployment notes, 2026-12-18):
(a) its chat.err's size and only the names of the known fixed messages in it, into the journal;
(b) started again once, if it ended by itself within CHAT_START_WINDOW and its conversation was never
written, and what this backend sent to it meanwhile (memory only) sent again.

    python3 -m unittest discover -s tests -v
"""
import os
import pathlib
import tempfile
import threading
import unittest

from test_shared_search import B

SID = "a1b2c3d4e5f6"
CONV = "2bcddf00-0000-4000-8000-000000000001"


class Stubbed(unittest.TestCase):
    def stub(self, **kw):
        for n, v in kw.items():
            if n not in self._saved:
                self._saved[n] = getattr(B, n)
            setattr(B, n, v)

    def setUp(self):
        self._saved = {}
        self.tmp = tempfile.TemporaryDirectory()
        self.logs = []
        self.stub(log=self.logs.append)
        with B._chat_start_lock:
            B._chat_start.clear()
            B._chat_start_sent.clear()
            B._chat_start_retried.clear()

    def tearDown(self):
        for n, v in self._saved.items():
            setattr(B, n, v)
        self.tmp.cleanup()


class ChatErrHeadsTest(Stubbed):
    def setUp(self):
        super().setUp()
        self.dir = pathlib.Path(self.tmp.name) / "chat"
        self.dir.mkdir()
        self.stub(chat_mail=lambda sid: self.dir)

    def test_only_the_names_of_known_messages(self):
        (self.dir / "chat.err").write_text(
            "エラー: --workdir がディレクトリではありません: /home/u/mailbox/secret-folder\n"
            "some other line with words\n"
            "aiza-box-chat: another process holds this input; not started\n"
            "エラー: a line written from inside the box, secret words\n"
            "Error: something from podman\n"
            "Error: open database: database is locked\n"
            "\n")
        B.chat_err_heads(SID)
        self.assertEqual(len(self.logs), 1)
        line = self.logs[0]
        self.assertIn("chat.err <1KB, 2〜9 行", line)
        self.assertIn("; rs:workdir-not-dir×1, relay:held-not-started×1, podman:db-locked×1;", line)
        self.assertIn("型の分からない行 2〜9 行", line)
        for gone in ("secret", "--workdir", "mailbox", "some other", "something", "inside", "Error:", "エラー:"):
            self.assertNotIn(gone, line)

    def test_every_restricted_sandbox_error_has_a_kind(self):
        samples = [
            "エラー: box-u-mail はあなたの箱ではありません",
            "エラー: 係の利用者の箱のネットが決められません(role-users.json を root で確かめる)",
            "エラー: /opt/x がありません(root の 755 の普通のファイルであること)",
            "エラー: DIR が自分のホームそのものです。ホーム全体を渡すと…",
            "エラー: DIR は自分のホームディレクトリ(/home/u)配下のみ指定できます: /tmp/x",
            "エラー: --workdir は DIR(/home/u/mailbox)配下のみ指定できます: /tmp",
            "エラー: この箱に分岐する会話がありません",
            "エラー: この箱に分岐する会話がありません(または新しい id が使われています)",
            "エラー: /usr/x.json がありません(root の 644 の普通のファイルであること)",
            "エラー: box-u-mail を作れませんでした",
            "エラー: box-u-mail は別のディレクトリ用に作られています。作り直すには: sandbox stop --box mail",
            "エラー: aiza のセッションディレクトリがありません: /home/u/mailbox/.aiza/x",
            "aiza-box-chat: dropped a 'x' line", "aiza-box-chat: dropped an answer to nothing asked",
            "aiza-box-chat: usage: aiza-box-chat -- claude … -p …", "aiza-box-chat: stdin is not the pipe from outside",
            "aiza-box-chat: another process holds this input; stopping",
            "aiza-box-chat: dropped an invalid runtime control response",
            "aiza-box-chat: could not pass Claude's output on; stopping",
            "aiza-box-door: this file can be read by its caller; not started", "aiza-box-door: could not start",
        ]
        for line in samples:
            kinds, unknown = B.chat_err_kinds([line])
            self.assertEqual((len(kinds), unknown), (1, 0), line)
        kinds, unknown = B.chat_err_kinds(samples)       # at most CHAT_ERR_KIND_MAX names, the rest counted
        self.assertEqual(len(kinds), B.CHAT_ERR_KIND_MAX)
        self.assertEqual(sum(n for _, n in kinds) + unknown, len(samples))

    def test_names_in_the_tables_order_and_numbers_by_size(self):
        (self.dir / "chat.err").write_text(
            "Error: open database: database is locked\n" * 12
            + "aiza-box-chat: dropped an answer to nothing asked\n" * 3
            + "エラー: box-u-mail を作れませんでした\n" + "x" * 11000 + "\n")
        B.chat_err_heads(SID)
        line = self.logs[0]
        self.assertIn("chat.err 10KB以上, 10以上 行; rs:cannot-create×1, relay:answer-to-nothing×2〜9, "
                      "podman:db-locked×10以上; 型の分からない行 1 行", line)
        for exact in ("12", "17", "3 行", "×3", "11"):
            self.assertNotIn(exact, line.split(" ended: ")[1].replace("10KB", "").replace("10以上", ""))

    def test_a_long_or_many_kinded_err_still_only_counts(self):
        kinds, unknown = B.chat_err_kinds(["エラー: " + "x" * 5000 + " を作れませんでした"])
        self.assertEqual((kinds, unknown), ([], 1))

    def test_nothing_for_none_empty_or_a_link(self):
        B.chat_err_heads(SID)
        (self.dir / "chat.err").write_text("")
        B.chat_err_heads(SID)
        (self.dir / "chat.err").unlink()
        target = pathlib.Path(self.tmp.name) / "elsewhere"
        target.write_text("エラー: x\n")
        os.symlink(target, self.dir / "chat.err")
        B.chat_err_heads(SID)
        self.assertEqual(self.logs, [])


class ChatStartFailedTest(Stubbed):
    def setUp(self):
        super().setUp()
        self.home = pathlib.Path(self.tmp.name)
        self.retried = []
        self.ran = threading.Event()

        def retry(sid, sent):
            self.retried.append((sid, sent))
            self.ran.set()
        self.stub(chat_mail=lambda sid: self.home / "chat", MAILBOX={"dir": self.home}, _chat_start_retry=retry)
        self.meta = {"claude_session_id": CONV, "cwd": str(self.home)}

    def failed(self, ended_itself=True):
        self.ran.clear()
        B.chat_start_failed(SID, self.meta, ended_itself)
        self.ran.wait(0.5)
        return self.retried

    def test_started_again_once_with_what_was_sent(self):
        B.chat_start_mark(SID)
        B.chat_start_note_sent(SID, "typed", {"seq": 3}, False)
        self.assertEqual(self.failed(), [(SID, [("typed", {"seq": 3}, False)])])
        B.chat_start_mark(SID)                  # its start again, ending again at once: not again
        self.retried.clear()
        self.assertEqual(self.failed(), [])

    def test_not_when_stopped_late_or_written(self):
        B.chat_start_mark(SID)
        self.assertEqual(self.failed(ended_itself=False), [])
        self.assertEqual(self.failed(), [])     # not marked any more
        B.chat_start_mark(SID)
        with B._chat_start_lock:
            B._chat_start[SID] -= B.CHAT_START_WINDOW + 1
        self.assertEqual(self.failed(), [])
        proj = B.claude_project_dir(str(self.home), home=self.home)
        proj.mkdir(parents=True)
        (proj / f"{CONV}.jsonl").write_text("")
        B.chat_start_mark(SID)
        self.assertEqual(self.failed(), [])

    def test_projects_looked_at_only_as_real_folders(self):
        elsewhere = self.home / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / f"{CONV}.jsonl").write_text("")
        projects = self.home / ".claude" / "projects"
        projects.mkdir(parents=True)
        os.symlink(elsewhere, projects / "linked")           # a linked project folder: not looked into
        B.chat_start_mark(SID)
        self.assertEqual(len(self.failed()), 1)
        self.retried.clear()
        with B._chat_start_lock:
            B._chat_start_retried.clear()
        (projects / "linked").unlink()
        projects.rmdir()
        os.symlink(elsewhere, projects)                       # projects itself a link: not known, not again
        B.chat_start_mark(SID)
        self.assertEqual(self.failed(), [])

    def test_too_many_project_folders_is_not_known(self):
        projects = self.home / ".claude" / "projects"
        projects.mkdir(parents=True)
        self.stub(CHAT_START_SCAN_MAX=3)
        for i in range(4):
            (projects / f"p{i}").mkdir()
        B.chat_start_mark(SID)
        self.assertEqual(self.failed(), [])
        (projects / "p3").rmdir()
        with B._chat_start_lock:
            B._chat_start_retried.clear()
        B.chat_start_mark(SID)
        self.assertEqual(len(self.failed()), 1)

    def test_kept_only_within_the_window_and_at_most_a_few(self):
        B.chat_start_mark(SID)
        for i in range(B.CHAT_START_KEEP + 3):
            B.chat_start_note_sent(SID, f"t{i}", None, False)
        self.assertEqual(len(B._chat_start_sent[SID]), B.CHAT_START_KEEP)
        with B._chat_start_lock:
            B._chat_start[SID] -= B.CHAT_START_WINDOW + 1
        B.chat_start_note_sent(SID, "late", None, False)
        self.assertNotIn(SID, B._chat_start_sent)
        B.chat_start_note_sent("ffffffffffff", "never started here", None, False)
        self.assertNotIn("ffffffffffff", B._chat_start_sent)


class ChatStartRetryTest(Stubbed):
    def setUp(self):
        super().setUp()
        self.calls = []
        self.fail_first = 0
        self.flags = []

        def wake(sid, meta):
            self.flags.append(getattr(B._REQ, "chat_start_retry", False))
            return "b2b2b2b2b2b2"

        def send(sid, text, plain=False):
            if self.fail_first:
                self.fail_first -= 1
                raise RuntimeError("not up yet")
            self.calls.append(("send", sid, text, plain))
        self.stub(load_meta=lambda sid: {"stopped": True}, _wake_for_talkto=wake, chat_send=send,
                  _note_pending_user=lambda sid, ev: self.calls.append(("pending", sid, ev.get("seq"))),
                  append_event=lambda sid, ev: self.calls.append(("event", sid, ev.get("text"))))
        self.saved_sleep = B.time.sleep
        B.time.sleep = lambda s: None

    def tearDown(self):
        B.time.sleep = self.saved_sleep
        super().tearDown()

    def test_sent_again_then_said(self):
        self.fail_first = 2
        B._chat_start_retry(SID, [("a", {"seq": 2}, False), ("b", None, True)])
        new = "b2b2b2b2b2b2"
        self.assertEqual(self.calls, [("send", new, "a", False), ("pending", new, 2), ("send", new, "b", True),
                                      ("event", new, B.CHAT_START_RESENT_NOTE)])
        self.assertEqual(self.flags, [True])
        self.assertFalse(getattr(B._REQ, "chat_start_retry", False))

    def test_nothing_sent_said_so(self):
        B._chat_start_retry(SID, [])
        self.assertEqual(self.calls, [("event", "b2b2b2b2b2b2", B.CHAT_START_RETRY_NOTE)])

    def test_not_started_again_nothing_sent(self):
        self.stub(_wake_for_talkto=lambda sid, meta: None)
        B._chat_start_retry(SID, [("a", None, False)])
        self.assertEqual(self.calls, [])

    def test_left_alone_when_resumed_meanwhile(self):
        self.stub(load_meta=lambda sid: {"stopped": False})
        B._chat_start_retry(SID, [("a", None, False)])
        self.assertEqual((self.calls, self.flags), ([], []))

    def test_a_fresh_start_by_it_does_not_ask_twice(self):
        import inspect
        src = inspect.getsource(B.create_session_unlocked)
        self.assertIn('if unwritten_id and not getattr(_REQ, "chat_start_retry", False):', src)
        self.assertIn("chat_start_mark(session_id)", src)


if __name__ == "__main__":
    unittest.main()
