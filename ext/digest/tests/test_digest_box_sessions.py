"""Sessions the Email box starts by itself (the deployment notes, 2026-11-07):
only the digest page's own shape, bounded, and the passkey exemption is set
only while the route runs (the create and the first message), only for the
Email box as the caller.

    python3 -m unittest discover -s ext/digest/tests -v
"""
import json
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

from digest_helpers import B, WithDigest

OK = {"preset": "mail-tui", "cwd": "digest", "group": "digest", "label": "digest: 件名",
      "initial_message": "新着まとめの項目 x「件名」に対応したいです。"}


class BoxSessionTest(WithDigest):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.saved = {n: getattr(B, n) for n in ("MAILBOX", "MAIL_PRESETS", "TMUX_PRESETS", "create_session", "session_dir",
                                                 "iter_session_dirs", "file_new_session", "send_initial_message",
                                                 "list_sessions", "delete_session")}
        B.MAILBOX = {"container_name": "mail", "dir": self.root}
        B.MAIL_PRESETS = {"mail-tui"}
        # mail-tui exists only where a mailbox is configured (a meta's preset must be known to run where it says)
        B.TMUX_PRESETS = {**B.TMUX_PRESETS, "mail-tui": {"command": ["true"], "location": "host"}}
        B.session_dir = lambda sid: self.root / sid
        B.iter_session_dirs = lambda: sorted(p for p in self.root.iterdir() if p.is_dir())
        B.file_new_session = lambda *a, **k: None
        self.sent = []
        B.send_initial_message = lambda sid, text, **kw: self.sent.append((sid, text, getattr(B._REQ, "ext_unlock_exempt", False)))
        self.created = []
        self.n = 0

        self.live = []
        B.list_sessions = lambda *a, **k: self.live
        self.deleted = []
        B.delete_session = self.deleted.append

        self.chat = []          # 会話だけ asked for each create (_REQ.chat_shell, read and cleared as create_session does)
        self.no_chat_here = False

        def create(preset, label, **kw):
            chat = getattr(B._REQ, "chat_shell", None)
            B._REQ.chat_shell = None
            if chat and self.no_chat_here:
                raise ValueError("Email の箱の会話だけは、まだこのホストに入っていません")
            self.chat.append(bool(chat))
            self.n += 1
            sid = kw.get("replace_session") or f"bbbbbbbbbb{self.n:02d}"
            self.created.append((preset, label, kw, getattr(B._REQ, "ext_unlock_exempt", False)))
            (self.root / sid).mkdir(exist_ok=True)
            meta = {"id": sid, "label": label, "claude_session_id": kw.get("resume") or "c" + sid}
            (self.root / sid / "meta.json").write_text(json.dumps(meta))
            return meta
        B.create_session = create
        self.D._box_session_times.clear()

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        B._REQ.ext_unlock_exempt = False
        B._REQ.chat_shell = None
        self.tmp.cleanup()
        super().tearDown()

    def box(self, body, peer="mail"):
        route = B.ext_peer_route("POST", ("sessions",), peer)
        return route(None, ("sessions",), {}, body)

    def test_new_ones_without_a_screen(self):
        # 2026-12-11, the user
        code, r = self.box(dict(OK))
        self.assertEqual(code, 201)
        self.assertEqual(self.chat, [True])
        self.assertIsNone(getattr(B._REQ, "chat_shell", None))

    def test_with_a_screen_where_the_box_has_no_chat(self):
        self.no_chat_here = True
        code, r = self.box(dict(OK))
        self.assertEqual(code, 201)
        self.assertEqual(self.chat, [False])

    def test_only_the_email_box(self):
        self.assertIsNone(B.ext_peer_route("POST", ("sessions",), "devbox"))
        self.assertIsNone(B.ext_peer_route("POST", ("sessions",), None))

    def test_creates_with_exemption_only_inside(self):
        code, r = self.box(dict(OK, cols=100, rows=40))
        self.assertEqual(code, 201)
        self.assertEqual(r, {"id": "bbbbbbbbbb01", "claude_session_id": "cbbbbbbbbbb01"})
        self.assertEqual(self.created, [("mail-tui", "digest: 件名", {"cwd": "digest", "group": "digest", "cols": 100, "rows": 40}, True)])
        self.assertFalse(getattr(B._REQ, "ext_unlock_exempt", False))
        self.assertTrue(B.load_meta("bbbbbbbbbb01")["box_created"])
        time.sleep(0.1)
        self.assertEqual(self.sent, [("bbbbbbbbbb01", OK["initial_message"], True)])

    def test_refuses_other_shapes(self):
        for bad in (dict(OK, preset="claude-tui"), dict(OK, cwd="/"), dict(OK, group="x"), dict(OK, resume="abc"),
                    dict(OK, replace_session="abc"), dict(OK, label=""), dict(OK, label="あ" * 41),
                    dict(OK, initial_message="あ" * 501), dict(OK, cols=True), dict(OK, rows=5), [], "x"):
            self.assertEqual(self.box(bad)[0], 400, bad)
        self.assertEqual(self.created, [])

    def test_limits(self):
        for _ in range(self.D.BOX_SESSION_MAX_ALIVE):
            self.assertEqual(self.box(dict(OK))[0], 201)
        self.assertEqual(self.box(dict(OK))[0], 429)  # 8 running
        for d in self.root.iterdir():
            m = json.loads((d / "meta.json").read_text())
            m["stopped"] = True
            (d / "meta.json").write_text(json.dumps(m))
        self.assertEqual(self.box(dict(OK))[0], 201)
        self.assertEqual(self.box(dict(OK))[0], 201)
        self.assertEqual(self.box(dict(OK))[0], 429)  # 10 an hour

    def _old(self, sid="aaaaaaaaaa01", **kw):
        (self.root / sid).mkdir()
        meta = dict({"id": sid, "preset": "mail-tui", "tmux_location": "host", "group": "digest", "label": "digest: 前",
                     "claude_session_id": "conv-1", "stopped": True, "archived": True}, **kw)
        (self.root / sid / "meta.json").write_text(json.dumps(meta))
        return sid

    def test_continue_ended_resumes_in_place(self):
        sid = self._old()
        code, r = self.box(dict(OK, **{"continue": sid}))
        self.assertEqual((code, r), (201, {"id": sid, "claude_session_id": "conv-1", "continued": "resumed"}))
        # the one way to wake it (2026-12-04): api.wake_session, the talkto's -- its own conversation, in place (the group is the replaced one's)
        self.assertEqual({k: self.created[0][2].get(k) for k in ("resume", "replace_session")}, {"resume": "conv-1", "replace_session": sid})
        self.assertTrue(self.created[0][3])
        self.assertEqual(self.deleted, [])
        time.sleep(0.1)
        self.assertEqual(self.sent, [(sid, OK["initial_message"], True)])

    def test_a_resume_that_fails_says_why_and_whether_to_try_again(self):
        # 2026-12-26, the desk: only "could not resume the session", the reason on the host's log alone
        sid = self._old(archived=False)
        def fail(e):
            def create(*a, **k):
                raise e
            with mock.patch.object(B, "create_session", create):
                return self.box(dict(OK, **{"continue": sid}))
        code, r = fail(ValueError("no such conversation"))
        self.assertEqual((code, r["error"], r["why"], r["retry"]), (409, "could not resume the session", "no such conversation", True))
        code, r = fail(B.UnlockRequired("x", tier="host"))
        self.assertEqual((code, r["why"], r["retry"]), (409, "UnlockRequired", False))
        # no words of others: the box would learn a value or a place on the host
        class Other(ValueError):
            pass
        for e, kind in ((RuntimeError("failed at /home/someone/secret"), "RuntimeError"),
                        (ValueError("'/home/someone/a' is not in the subpath of '/home/someone/b'"), "ValueError"),
                        (ValueError("invalid literal for int() with base 10: 'secret'"), "ValueError"),
                        (ValueError("no such conversation: secret"), "ValueError"), (Other("no such conversation"), "Other"),
                        (json.JSONDecodeError("secret", "secret", 0), "JSONDecodeError"),
                        (UnicodeDecodeError("utf-8", b"secret", 0, 1, "secret"), "UnicodeDecodeError")):
            code, r = fail(e)
            self.assertEqual((code, r["why"], r["retry"]), (409, kind, True), repr(e))
        src = Path(B.__file__).read_text(encoding="utf-8")
        for words in B.WAKE_REFUSALS:
            self.assertIn(f'raise ValueError("{words}")', src)
            self.assertNotIn("/", words)
        self._old("aaaaaaaaaa02", owner="someone")
        with mock.patch.object(B, "create_session", side_effect=AssertionError):
            code, r = self.box(dict(OK, **{"continue": "aaaaaaaaaa02"}))
        self.assertEqual((code, r["retry"]), (409, False))                               # not the last one's reason
        self.assertIn("自動で再開できません", r["why"])
        self.assertEqual(self.sent, [])

    def test_continue_running_sends_only(self):
        sid = self._old(stopped=False, archived=False)
        self.live = [{"id": sid, "alive": True, "claude_session_id": "conv-1"}]
        code, r = self.box(dict(OK, **{"continue": sid}))
        self.assertEqual((code, r), (200, {"id": sid, "claude_session_id": "conv-1", "continued": "running"}))
        self.assertEqual(self.created, [])
        time.sleep(0.1)
        self.assertEqual(self.sent, [(sid, OK["initial_message"], True)])

    def test_continue_only_digest_sessions(self):
        self.assertEqual(self.box(dict(OK, **{"continue": "../x"}))[0], 400)
        self.assertEqual(self.box(dict(OK, **{"continue": "ffffffffffff"}))[0], 404)
        sid = self._old(preset="claude-tui")
        self.assertEqual(self.box(dict(OK, **{"continue": sid}))[0], 404)
        sid = self._old("aaaaaaaaaa02", group=None, label="mail")
        self.assertEqual(self.box(dict(OK, **{"continue": sid}))[0], 404)
        self.assertEqual(self.created, [])

    # ---- a watch a box session left (digest/watch.mjs), 2026-11-20 ----
    def wake(self, body, peer="mail"):
        route = B.ext_peer_route("POST", ("digest", "watch", "wake"), peer)
        return route(None, ("digest", "watch", "wake"), {}, body)

    def test_wake_only_the_email_box(self):
        self.assertIsNone(B.ext_peer_route("POST", ("digest", "watch", "wake"), "devbox"))

    def test_wake_running_sends(self):
        sid = self._old(stopped=False, archived=False, group=None, label="基板")
        self.live = [{"id": sid, "alive": True, "claude_session_id": "conv-1"}]
        self.assertEqual(self.wake({"session": sid, "message": "見張りに当たりました"}), (200, {"id": sid, "how": "running"}))
        self.assertEqual(self.created, [])
        time.sleep(0.1)
        self.assertEqual(self.sent, [(sid, "見張りに当たりました", True)])

    def test_wake_stopped_resumes_then_sends(self):
        sid = self._old(archived=False, group=None, label="基板", cwd="/m/work/基板")
        woke = []
        saved = B._wake_for_talkto
        B._wake_for_talkto = lambda s, m: woke.append((s, m["label"], getattr(B._REQ, "ext_unlock_exempt", False))) or s
        try:
            self.assertEqual(self.wake({"session": sid, "message": "m"}), (200, {"id": sid, "how": "resumed"}))
        finally:
            B._wake_for_talkto = saved
        self.assertEqual(woke, [(sid, "基板", True)])
        time.sleep(0.1)
        self.assertEqual(self.sent, [(sid, "m", True)])

    def test_wake_refuses(self):
        self.assertEqual(self.wake({"session": "ffffffffffff", "message": "m"})[0], 410)  # gone
        sid = self._old()  # archived: brought back and resumed (D1, 2026-12-04; till then 410)
        saved = B._wake_for_talkto
        B._wake_for_talkto = lambda s, m: s
        try:
            self.assertEqual(self.wake({"session": sid, "message": "m"}), (200, {"id": sid, "how": "resumed"}))
        finally:
            B._wake_for_talkto = saved
        time.sleep(0.1)
        self.sent.clear()
        sid = self._old("aaaaaaaaaa02", preset="claude-tui", archived=False)
        self.assertIn(self.wake({"session": sid, "message": "m"})[0], (404, 410))  # not a box session
        sid = self._old("aaaaaaaaaa03", archived=False, read_only=True)
        self.assertEqual(self.wake({"session": sid, "message": "m"})[0], 404)
        for bad in ({"session": "../x", "message": "m"}, {"session": sid, "message": ""},
                    {"session": sid, "message": "あ" * 501}, {"session": sid, "message": "m", "x": 1}, []):
            self.assertEqual(self.wake(bad)[0], 400, bad)
        self.assertEqual(self.sent, [])

    def test_wake_cannot_resume(self):
        sid = self._old(archived=False)
        saved = B._wake_for_talkto
        B._wake_for_talkto = lambda s, m: None
        try:
            self.assertEqual(self.wake({"session": sid, "message": "m"})[0], 409)
        finally:
            B._wake_for_talkto = saved

    def test_wake_shares_the_hourly_limit(self):
        sid = self._old(stopped=False, archived=False)
        for _ in range(self.D.BOX_SESSION_RATE[0]):
            self.assertEqual(self.wake({"session": sid, "message": "m"})[0], 200)
        self.assertEqual(self.wake({"session": sid, "message": "m"})[0], 429)
        self.assertEqual(self.box(dict(OK))[0], 429)

    def test_watches_for_the_todo_list(self):
        self.assertEqual(self.D.box_watches(), {})  # no file
        (self.root / "digest").mkdir()
        today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9 * 3600))
        ws = [{"session": "aaaaaaaaaa01", "short": "from:jlcpcb.example W2026", "until": today},
              {"session": "aaaaaaaaaa01", "short": "あ" * 40, "until": "2999-01-01"},
              {"session": "aaaaaaaaaa02", "short": "old", "until": "2000-01-01"},
              {"session": "../x", "short": "bad"}, {"session": "aaaaaaaaaa03"}, "x"]
        (self.root / "digest" / "watches.json").write_text(json.dumps({"watches": ws}))
        self.assertEqual(self.D.box_watches(), {"aaaaaaaaaa01": ["from:jlcpcb.example W2026", "あ" * 30]})
        (self.root / "digest" / "watches.json").unlink()
        (self.root / "digest" / "watches.json").symlink_to(self.root / "elsewhere.json")
        (self.root / "elsewhere.json").write_text(json.dumps({"watches": ws}))
        self.assertEqual(self.D.box_watches(), {})  # not through a link

    def test_no_box_here(self):
        B.MAILBOX = None
        self.assertEqual(self.box(dict(OK))[0], 404)


if __name__ == "__main__":
    unittest.main()
