"""モード・モデルの切り替え (cc_state / cc_set, 2026-12-11): what the screen and the logs say, and the
answers the page gets. The switching itself (Shift+Tab, the AI's set_*) is exercised by its parts."""
import datetime
import http.client
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from test_shared_search import load_backend

B = load_backend()


class CcTest(unittest.TestCase):
    def test_the_screen_footer_names_the_mode(self):
        self.assertEqual(B.cc_screen_mode("x\n> \n  ⏵⏵ bypass permissions on (shift+tab to cycle)"), "bypassPermissions")
        self.assertEqual(B.cc_screen_mode("x\n> \n  ⏵⏵ accept edits on (shift+tab to cycle)"), "acceptEdits")
        self.assertEqual(B.cc_screen_mode("x\n> \n  ⏸ plan mode on (shift+tab to cycle)"), "plan")
        self.assertEqual(B.cc_screen_mode("x\n> \n  ⏵⏵ auto mode on"), "auto")
        self.assertEqual(B.cc_screen_mode("x\n> \n  ? for shortcuts"), "default")
        self.assertIsNone(B.cc_screen_mode("Do you want to proceed?\n❯ 1. Yes\n  2. No"))
        self.assertIsNone(B.cc_screen_mode(""))

    def test_what_the_logs_say_is_kept(self):
        B.cc_note("s1", mode="plan", model="claude-opus-5-5")
        B.cc_note("s1", model="<synthetic>")          # a built-in command's answer is not the model
        B.cc_note("s1", mode="nonsense", model="bad model name!")
        self.assertEqual(B._cc_seen["s1"], {"mode": "plan", "model": "claude-opus-5-5"})

    def test_the_transcript_reader_notes_mode_and_model(self):
        lines = [{"type": "user", "permissionMode": "acceptEdits", "message": {"role": "user", "content": "hi"}},
                 {"type": "assistant", "message": {"model": "claude-sonnet-5-5", "content": [{"type": "text", "text": "ok"}]}}]
        buf = "".join(json.dumps(x) + "\n" for x in lines).encode()
        B._split_assistant_text_events(buf, "s2")
        self.assertEqual(B._cc_seen.get("s2"), {"mode": "acceptEdits", "model": "claude-sonnet-5-5"})

    def test_models_names_are_checked(self):
        for ok in ("opus", "sonnet", "default", "claude-opus-5-5", "opus[1m]"):
            self.assertTrue(B.CC_MODEL_RE.fullmatch(ok), ok)
        for bad in ("Opus; rm -rf", "a b", "", "../x"):
            self.assertFalse(B.CC_MODEL_RE.fullmatch(bad), bad)


class ProtectedClaudeModeTest(unittest.TestCase):
    root_sid, mail_sid = "aaaaaaaaaa01", "aaaaaaaaaa02"
    thread = "019a0000-0000-7000-8000-000000000001"
    now = 1700000100

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        root = dict(preset="root-shell", launch="claude", tmux_location="root",
                    claude_session_id=self.thread, created_ts=self.now - 50)
        mail = dict(preset="mail-tui", tmux_location="host",
                    claude_session_id=self.thread, created_ts=self.now - 50)
        self.metas = {self.root_sid: root, self.mail_sid: mail}
        self.enterContext(patch.multiple(
            B, load_meta=lambda sid: self.metas.get(sid), chat_is=lambda sid: sid in self.metas,
            chat_root=lambda sid: self.tmp if sid == self.root_sid else None,
            chat_mail=lambda sid: self.tmp if sid == self.mail_sid else None,
            _claude_home_for_location=lambda _: self.tmp, _mail_model_available=lambda *a, **kw: False,
            _cc_seen={}, _chat_mem={}, CHAT_STATE_DIR=self.tmp,
            _REQ=threading.local(), cc_default_model=lambda *a: None,
        ))
        self.st = B._chat_state(self.root_sid)
        self.st["gen"] = 2
        B._chat_state(self.mail_sid)["gen"] = 2
        B._chat_state(self.mail_sid)["mode_since"] = self.now - 20
        self.transcript = self.tmp / ".claude" / "projects" / "local" / (self.thread + ".jsonl")
        self.enterContext(patch.object(B.time, "time", return_value=self.now))

    def test_email_mode_is_unverified_display_only_and_bound_to_startup(self):
        when = datetime.datetime.fromtimestamp(self.now - 2, tz=datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        row = dict(type="user", permissionMode="plan", sessionId=self.thread, timestamp=when, message={})
        B._split_assistant_text_events((json.dumps(row) + "\n").encode(), self.mail_sid)
        state = B.cc_state(self.mail_sid)
        self.assertEqual(state["mode"], "plan")
        self.assertTrue(state["mode_unverified"])
        self.assertTrue(state["mode_read_only"])
        self.assertEqual(state["modes"], [])
        prior = datetime.datetime.fromtimestamp(self.now - 4, tz=datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        B.cc_note(self.mail_sid, mode="auto", mode_timestamp=prior, mode_thread=self.thread)
        self.assertEqual(B.cc_state(self.mail_sid)["mode"], "plan")
        stale = datetime.datetime.fromtimestamp(self.now - 30, tz=datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        B.cc_note(self.mail_sid, mode="auto", mode_timestamp=stale, mode_thread=self.thread)
        B.cc_note(self.mail_sid, mode="auto", mode_timestamp=when, mode_thread="another-thread")
        self.assertEqual(B.cc_state(self.mail_sid)["mode"], "plan")
        with self.assertRaises(RuntimeError):
            B.cc_set(self.mail_sid, mode="default")
        B._chat_state(self.mail_sid)["gen"] = 3
        state = B.cc_state(self.mail_sid)
        self.assertIsNone(state["mode"])
        self.assertNotIn("mode_unverified", state)

    def test_reads_require_the_owners_browser_window_and_modes_remain_read_only(self):
        touched = []

        def unlock(verb, **fields):
            if verb == "window-snapshot":
                # No generation for the optional last-model cache in this fixture.
                self.assertEqual(fields["tier"], "host")
                self.assertEqual(B._REQ.unlock_key, "host-window")
                return {"ok": False}
            self.assertEqual(verb, "status")
            tier = "host"
            touched.append(tier)
            return {"ok": True, "tier": tier, "unlocked": getattr(B._REQ, "unlock_key", "") == tier + "-window"}

        def get(sid, headers):
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            try:
                conn.request("GET", f"/sessions/{sid}/cc", headers=headers)
                resp = conn.getresponse()
                return resp.status, json.loads(resp.read())
            finally:
                conn.close()

        with patch.multiple(B, _unlockd_call=unlock, _root_cli_ok=lambda key: key == "synthetic-root-cli"), \
                ThreadingHTTPServer(("127.0.0.1", 0), B.Handler) as server:
            worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
            worker.start()
            try:
                for sid, place, wanted in ((self.mail_sid, "host", None),):
                    window = {"X-Aiza-Unlock-Key": place + "-window"}
                    for denied in ({}, {"X-Aiza-Unlock-Key": "wrong"},
                                   dict(window, **{"X-Aiza-On-Behalf-Of": "synthetic-collaborator"}),
                                   dict(window, **{"X-Aiza-Root-Cli": "synthetic-root-cli"})):
                        status, body = get(sid, denied)
                        self.assertEqual(status, 403)
                        self.assertNotIn("mode", body)
                    status, body = get(sid, window)
                    self.assertEqual(status, 200)
                    self.assertEqual(body["mode"], wanted)
                    self.assertTrue(body["mode_read_only"])
                    self.assertEqual(body["modes"], [])
            finally:
                server.shutdown()
                worker.join(3)
        self.assertEqual(touched, ["host", "host"])
        with patch.multiple(B, _mail_model_available=lambda *a, **kw: True,
                            chat_control=lambda *_: self.fail("must not request a permission change")):
            for sid in (self.root_sid, self.mail_sid):
                with self.assertRaisesRegex(RuntimeError, "モードを切り替えられません"):
                    B.cc_set(sid, mode="plan")


class CcVersionTest(unittest.TestCase):
    """The version picked is the one used, or the page says so (devbox, root, a chat with a screen)."""
    sid = "aaaaaaaaaa03"

    def setUp(self):
        self.now = time.time()
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.meta = {"preset": "claude-chat", "created_ts": self.now - 60}
        self.root = None
        self.enterContext(patch.multiple(
            B, load_meta=lambda sid: dict(self.meta), chat_is=lambda sid: True, chat_mail=lambda sid: None,
            chat_root=lambda sid: self.root, chat_write=lambda sid, obj: self.sent.append(obj),
            require_unlock_if_outside_sandbox=lambda loc: None, append_event=lambda *a: None,
            _limit_place=lambda sid, meta: "root" if self.root else "devbox",
            _redact_transcripts_of=lambda sid, meta: {"c": str(self.tmp / "c.jsonl")}, SANDHOME=self.tmp,
            _cc_seen={}, _cc_want={}, _cc_ack={}, _cc_default_cache={}, _cc_old_cache={}, _chat_mem={}, CHAT_STATE_DIR=self.tmp))
        self.sent = []

    def answer(self, subtype="success", **body):
        B._cc_want_answer(self.sid, {"request_id": self.sent[-1]["request_id"], "subtype": subtype, **body})

    def line(self, model, ts, version="2.1.357"):
        when = datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        return json.dumps({"type": "assistant", "timestamp": when, "version": version,
                           "message": {"model": model, "content": []}}) + "\n"

    def reply(self, model, ts):
        B._split_assistant_text_events(self.line(model, ts).encode(), self.sid)

    def test_the_picker_offers_full_names_from_one_table(self):
        self.assertEqual(B.CC_DEFAULT_MODEL, B.CC_MODELS["opus"])
        self.assertEqual(B.cc_state(self.sid)["models"], ["default", *B.CC_MODELS.values()])
        B._chat_state(self.sid).update(models=["default", "opus", "haiku", "claude-opus-5-5"],
                                       model_resolved={"opus": "claude-opus-5-6"})
        self.assertEqual(B.cc_state(self.sid)["models"],
                         ["default", "claude-opus-5-6", "claude-haiku-5-5", "claude-opus-5-5"])

    def test_devbox_switches_and_another_version_can_be_asked_for_again(self):
        state = B.cc_set(self.sid, model="claude-opus-5-6")
        self.assertNotIn("model_mismatch", state)
        self.answer(response={"model": "claude-opus-5-5"})
        state = B.cc_state(self.sid)
        self.assertEqual(state["model"], "claude-opus-5-5")
        self.assertEqual(state["model_mismatch"], {"asked": "claude-opus-5-6", "got": "claude-opus-5-5"})
        B.cc_set(self.sid, model="claude-opus-5-6")
        self.assertEqual(self.sent[-1]["request"], {"subtype": "set_model", "model": "claude-opus-5-6"})
        self.answer(response={"model": "claude-opus-5-6"})
        state = B.cc_state(self.sid)
        self.assertEqual(state["model"], "claude-opus-5-6")
        self.assertNotIn("model_mismatch", state)

    def test_an_answer_before_cc_set_returns_is_what_is_shown(self):
        def write(sid, obj):
            self.sent.append(obj)
            self.answer(response={"model": "claude-opus-5-5"})
        with patch.object(B, "chat_write", write):
            state = B.cc_set(self.sid, model="claude-opus-5-6")
        self.assertEqual((state["model"], state["model_mismatch"]["asked"]), ("claude-opus-5-5", "claude-opus-5-6"))

    def test_a_refusal_shows_the_model_in_use(self):
        B.cc_note(self.sid, model="claude-sonnet-5-6")
        B.cc_set(self.sid, model="claude-opus-5-6")
        self.answer("error", error="not found")
        state = B.cc_state(self.sid)
        self.assertEqual(state["model"], "claude-sonnet-5-6")
        self.assertNotIn("model_mismatch", state)

    def test_root_is_told_by_the_next_reply(self):
        self.root = self.tmp
        self.meta.update(preset="root-shell", launch="claude", tmux_location="root")
        B.cc_set(self.sid, model="claude-opus-5-6")
        self.answer()                                       # root's relay passes no name
        self.assertNotIn("model_mismatch", B.cc_state(self.sid))
        self.reply("claude-opus-5-5", self.now - 5)         # from before the request
        self.assertNotIn("model_mismatch", B.cc_state(self.sid))
        self.reply("claude-opus-5-5", time.time() + 1)
        self.assertEqual(B.cc_state(self.sid)["model_mismatch"]["got"], "claude-opus-5-5")
        self.reply("claude-opus-5-6", time.time() + 2)
        self.assertNotIn("model_mismatch", B.cc_state(self.sid))
        self.reply("claude-sonnet-5-6", time.time() + 3)    # changed elsewhere after it was seen in use
        self.assertNotIn("model_mismatch", B.cc_state(self.sid))

    def test_a_mismatch_of_an_earlier_run_is_not_shown(self):
        B.cc_set(self.sid, model="claude-opus-5-6")
        self.answer(response={"model": "claude-opus-5-5"})
        self.assertIn("model_mismatch", B.cc_state(self.sid))
        self.meta["created_ts"] = self.now
        self.assertNotIn("model_mismatch", B.cc_state(self.sid))

    def test_names_compared(self):
        self.assertIsNone(B._cc_mismatch("default", "claude-sonnet-5-5"))
        self.assertIsNone(B._cc_mismatch("claude-haiku-4-5", "claude-haiku-4-5-20251001"))
        self.assertIsNone(B._cc_mismatch("claude-opus-5-6[1m]", "claude-opus-5-6"))
        self.assertIsNone(B._cc_mismatch("opus", "claude-opus-5-7"))        # newer than the table
        self.assertEqual(B._cc_mismatch("opus", "claude-opus-5-5"), {"asked": "claude-opus-5-6", "got": "claude-opus-5-5"})
        self.assertIsNotNone(B._cc_mismatch("claude-opus-5-5", "claude-opus-5-6"))

    def test_an_old_claude_code_is_said_only_of_this_run(self):
        log = self.tmp / "c.jsonl"
        for version, ts, old in (("2.1.349", self.now - 5, True), ("2.1.357", self.now - 5, False),
                                 ("2.1.349", self.now - 90, False), (None, self.now - 5, False)):
            log.write_text(self.line("claude-opus-5-5", ts, version))
            B._cc_old_cache.clear()
            self.assertEqual(B.cc_state(self.sid).get("claude_old", False), old, (version, ts))
        B._chat_state(self.sid)["model_resolved"] = {"opus": "claude-opus-5-5"}     # before any reply
        self.assertTrue(B.cc_state(self.sid)["claude_old"])


class CcModesTest(unittest.TestCase):
    """Only the modes this run of Claude has are offered; a refusal is not a bug report."""
    sid = "aaaaaaaaaa04"
    foot = {"default": "? for shortcuts", "acceptEdits": "accept edits on", "plan": "plan mode on",
            "auto": "auto mode on", "bypassPermissions": "bypass permissions on"}

    def setUp(self):
        self.meta = {"preset": "claude-tui", "created_ts": 1, "skip_permissions": False}
        self.chat, self.keys, self.sent = False, 0, []
        self.cycle = ["default", "acceptEdits", "plan"]
        self.enterContext(patch.multiple(
            B, load_meta=lambda sid: dict(self.meta), chat_is=lambda sid: self.chat, chat_mail=lambda sid: None,
            chat_root=lambda sid: None, chat_control=lambda sid, req, **k: self.sent.append(req), send_key=self.key,
            cc_default_model=lambda *a: None, _cc_claude_old=lambda *a: False, _cc_want_mismatch=lambda *a: None,
            _remember_display_model=lambda *a: None, _last_model_key=lambda *a: None,
            spawn_kind_of=lambda sid: "devbox", _cc_seen={}, _chat_mem={}, _latest_screen={}))
        self.show()

    def show(self):
        B._latest_screen[self.sid] = self.foot[self.cycle[self.keys % len(self.cycle)]]

    def key(self, *_a):
        self.keys += 1
        self.show()

    def modes(self):
        return B.cc_state(self.sid)["modes"]

    def test_bypass_is_offered_only_where_it_was_started_with(self):
        for place in ("container", "host", "ssh:win1", "ssh:home1"):
            for self.chat in (False, True):
                self.meta.update(tmux_location=place, skip_permissions=False)
                self.assertEqual(self.modes(), ["default", "acceptEdits", "plan", "auto"], (place, self.chat))
                self.meta["skip_permissions"] = True
                self.assertEqual(self.modes(), list(B.CC_MODES), (place, self.chat))

    def test_the_mode_it_is_in_is_always_listed(self):
        self.cycle = ["bypassPermissions", "default"]
        self.show()
        self.assertIn("bypassPermissions", self.modes())

    def test_the_email_boxs_screen_lists_it_only_while_in_it(self):
        self.meta.update(preset="mail-tui", skip_permissions=True)
        self.assertNotIn("bypassPermissions", self.modes())

    def test_a_mode_not_offered_is_refused_before_anything_is_sent(self):
        for self.chat in (False, True):
            with self.assertRaises(B.CcRefused):
                B.cc_set(self.sid, mode="bypassPermissions")
        self.assertEqual((self.keys, self.sent), (0, []))

    def test_all_the_way_round_leaves_the_mode_and_drops_the_one_missing(self):
        with self.assertRaises(B.CcRefused):
            B.cc_set(self.sid, mode="auto")
        self.assertEqual(self.keys, 3)
        state = B.cc_state(self.sid)
        self.assertEqual((state["mode"], state["modes"]), ("default", ["default", "acceptEdits", "plan"]))
        self.assertEqual(B.cc_set(self.sid, mode="plan")["mode"], "plan")
        self.meta["created_ts"] = 2          # another run: not known yet
        self.assertIn("auto", self.modes())

    def test_a_press_the_screen_shows_late_is_not_taken_for_a_round(self):
        late = [True]
        def key(*_a):
            self.keys += 1
            if late:
                late.pop()      # this one is not drawn before the wait is over
            else:
                self.show()
        clock = [0.0]
        with patch.object(B, "send_key", key), patch.object(B.time, "time", lambda: clock[0]), \
                patch.object(B.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s)):
            self.assertEqual(B.cc_set(self.sid, mode="plan")["mode"], "plan")
            late.append(True)
            with self.assertRaises(B.CcRefused):
                B.cc_set(self.sid, mode="auto")
        self.assertIn("auto", self.modes())

    def test_a_refusal_is_not_reported(self):
        got = []
        with patch.object(B, "desk_auto", got.append), \
                patch.object(B.threading, "Thread", lambda target, args, daemon: type("T", (), {"start": lambda _s: target(*args)})()):
            for e in (B.CcRefused("x"), RuntimeError("x")):
                try:
                    raise e
                except RuntimeError:
                    B.desk_auto_backend("POST", f"/sessions/{self.sid}/cc", 409)
        self.assertEqual([r["type"] for r in got], ["RuntimeError"])


class CcDefaultTest(unittest.TestCase):
    """「既定(Opus 5.5)」: what the default is now."""
    def setUp(self):
        import tempfile
        from pathlib import Path
        self.tmp = Path(tempfile.mkdtemp())
        self.log = self.tmp / "c.jsonl"
        self.home = self.tmp / "home"
        (self.home / ".claude").mkdir(parents=True)
        B._cc_default_cache.clear()
        self._o = (B._redact_transcripts_of, B._limit_place, B.SANDHOME)
        B._redact_transcripts_of = lambda sid, meta: {"c": str(self.log)}
        B._limit_place = lambda sid, meta: "devbox"
        B.SANDHOME = self.home

    def tearDown(self):
        B._redact_transcripts_of, B._limit_place, B.SANDHOME = self._o

    def test_seen_then_the_logs_last_reply_then_settings_then_claudes(self):
        self.assertEqual(B.cc_default_model("d1", {}, "claude-sonnet-5-5"), "claude-sonnet-5-5")
        self.assertEqual(B.cc_default_model("d1", {}), B.CC_DEFAULT_MODEL)
        B._cc_default_cache.clear()
        (self.home / ".claude" / "settings.json").write_text(json.dumps({"model": "sonnet", "env": {"X": "y"}}))
        self.assertEqual(B.cc_default_model("d1", {}), "sonnet")
        B._cc_default_cache.clear()
        rows = [{"type": "assistant", "message": {"model": "claude-haiku-5-5"}},
                {"type": "assistant", "isSidechain": True, "message": {"model": "claude-sonnet-5-5"}},
                {"type": "assistant", "message": {"model": "<synthetic>"}},
                {"type": "user", "message": {"content": "x"}}]
        self.log.write_text("".join(json.dumps(r) + "\n" for r in rows))
        self.assertEqual(B.cc_default_model("d1", {}), "claude-haiku-5-5")

    def test_a_picked_model_is_not_the_default(self):
        B.cc_note("d2", model="claude-sonnet-5-5")
        B._cc_chosen("d2", "claude-sonnet-5-5")
        self.assertTrue(B._cc_seen["d2"].get("chosen"))
        B._cc_chosen("d2", "default")
        self.assertNotIn("model", B._cc_seen["d2"])
        self.assertNotIn("chosen", B._cc_seen["d2"])


class CcKindTest(unittest.TestCase):
    def test_which_chats_get_the_switch(self):
        old = (B.chat_is, B.spawn_kind_of)
        B.chat_is = lambda sid: False
        B.spawn_kind_of = lambda sid: "devbox"
        try:
            k = lambda **m: B.cc_kind("aaaaaaaaaa01", m)
            self.assertEqual(k(preset="claude-tui"), "tui")
            self.assertEqual(k(preset="mail-tui"), "tui")
            self.assertEqual(k(preset="host-shell", launch="claude"), "tui")     # the host's Claude
            self.assertEqual(k(preset="root-shell", launch="claude"), "tui")     # root's
            self.assertIsNone(k(preset="host-shell"))                            # a plain shell
            self.assertIsNone(k(preset="root-shell", launch="codex"))
            self.assertEqual(k(preset="codex-tui"), "codex-tui")
        finally:
            B.chat_is, B.spawn_kind_of = old

    def test_email_chat_requires_a_filter_ready_for_this_run(self):
        saved = (B.chat_is, B.chat_mail, B._mail_model_available)
        try:
            B.chat_is = lambda sid: True
            B.chat_mail = lambda sid: True
            B._mail_model_available = lambda mail: False
            self.assertIsNone(B.cc_kind("aaaaaaaaaa01", {"preset": "claude-chat"}))
            B._mail_model_available = lambda mail: True
            self.assertEqual(B.cc_kind("aaaaaaaaaa01", {"preset": "claude-chat"}), "chat")
            B.chat_mail = lambda sid: False
            self.assertEqual(B.cc_kind("aaaaaaaaaa01", {"preset": "claude-chat"}), "chat")
        finally:
            B.chat_is, B.chat_mail, B._mail_model_available = saved

    def test_codex_chat_controls_are_devbox_only(self):
        saved = (B.chat_is, B.chat_mail, B.chat_root, B.spawn_kind_of)
        try:
            B.chat_is = lambda sid: True
            B.chat_mail = lambda sid: False
            B.chat_root = lambda sid: False
            B.spawn_kind_of = lambda sid: "devbox"
            self.assertEqual(B.cc_kind("s", {"preset": "codex-chat", "tmux_location": "container"}), "codex-chat")
            B.spawn_kind_of = lambda sid: "mail"
            self.assertIsNone(B.cc_kind("s", {"preset": "codex-chat", "tmux_location": "container", "launch": "codex"}))
            B.spawn_kind_of = lambda sid: "devbox"
            self.assertIsNone(B.cc_kind("s", {"preset": "codex-chat", "tmux_location": "root"}))
            B.chat_mail = lambda sid: True
            self.assertIsNone(B.cc_kind("s", {"preset": "codex-chat", "tmux_location": "container"}))
            B.chat_mail = lambda sid: False
            B.chat_root = lambda sid: True
            self.assertIsNone(B.cc_kind("s", {"preset": "codex-chat", "tmux_location": "container"}))
        finally:
            B.chat_is, B.chat_mail, B.chat_root, B.spawn_kind_of = saved

    def test_codex_model_is_committed_only_after_relay_acknowledges(self):
        from unittest.mock import patch
        sid = "aaaaaaaaaa01"
        saved = (B.chat_is, B.chat_mail, B.chat_root, B._chat_mem.copy())
        B._chat_mem.clear()
        B._chat_mem[sid] = {"codex": {"model": "m1", "default_model": "m1", "mode": "plan",
                                       "models": {"m1": "One", "m2": "Two"}, "model_change": "available"}}
        sent = []
        try:
            with patch.multiple(B, load_meta=lambda _: {"preset": "codex-chat", "tmux_location": "container"},
                                chat_is=lambda _: True, chat_mail=lambda _: False, chat_root=lambda _: False,
                                spawn_kind_of=lambda _: "devbox",
                                chat_control=lambda _sid, req, before_send=None: (
                                    sent.append(req), before_send("aiza-7", B._chat_mem[sid]), "aiza-7")[2],
                                _chat_state_save=lambda _: None):
                pending = B.cc_set(sid, model="m2")
                self.assertEqual(pending["model"], "m1")
                self.assertEqual(pending["model_change"], "pending")
                self.assertEqual(sent, [{"subtype": "set_model", "model": "m2"}])
                B._chat_line(sid, {"type": "control_response", "response": {
                    "subtype": "success", "request_id": "aiza-7",
                    "response": {"model": "m2", "default_model": "m1", "mode": "plan", "turn_id": "turn-2"}}}, B._chat_state(sid))
                self.assertEqual(B.cc_state(sid)["model"], "m2")
                self.assertEqual(B.cc_state(sid)["model_change"], "available")
                B.cc_set(sid, model="m1")
                B._chat_line(sid, {"type": "control_response", "response": {
                    "subtype": "error", "request_id": "aiza-7", "error": "unsupported"}}, B._chat_state(sid))
                self.assertEqual(B.cc_state(sid)["model"], "m2")
                self.assertEqual(B.cc_state(sid)["model_change"], "failed")
        finally:
            B.chat_is, B.chat_mail, B.chat_root = saved[:3]
            B._chat_mem.clear()
            B._chat_mem.update(saved[3])

    def test_fast_codex_ack_is_seen_and_failed_send_rolls_back_its_pending_id(self):
        from unittest.mock import patch
        sid = "aaaaaaaaaa02"
        saved = B._chat_mem.copy()
        B._chat_mem.clear()
        B._chat_mem[sid] = {"codex": {"model": "m1", "default_model": "m1", "models": {"m1": "One", "m2": "Two"},
                                       "model_change": "available"}}
        def immediate_write(_sid, obj):
            B._chat_line(_sid, {"type": "control_response", "response": {"subtype": "success",
                "request_id": obj["request_id"], "response": {"model": "m2", "turn_id": "turn-fast"}}}, B._chat_state(_sid))
            return True
        try:
            with patch.multiple(B, load_meta=lambda _: {"preset": "codex-chat", "tmux_location": "container"},
                                chat_is=lambda _: True, chat_mail=lambda _: False, chat_root=lambda _: False,
                                spawn_kind_of=lambda _: "devbox",
                                chat_write=immediate_write, _chat_state_save=lambda _: None):
                state = B.cc_set(sid, model="m2")
                self.assertEqual(state["model"], "m2")
                self.assertEqual(state["model_change"], "available")
                B.chat_write = lambda _sid, _obj: (_ for _ in ()).throw(OSError("closed"))
                with self.assertRaisesRegex(RuntimeError, "送れませんでした"):
                    B.cc_set(sid, model="m1")
                self.assertNotIn("pending_request_id", B._chat_mem[sid]["codex"])
                self.assertEqual(B._chat_mem[sid]["codex"]["model_change"], "available")
        finally:
            B._chat_mem.clear()
            B._chat_mem.update(saved)

    def test_codex_relay_restart_clears_stale_model_pending(self):
        from unittest.mock import patch
        sid = "aaaaaaaaaa03"
        saved = B._chat_mem.copy()
        B._chat_mem.clear()
        B._chat_mem[sid] = {"codex": {"model": "m1", "model_change": "pending", "pending_model": "m2",
                                       "pending_request_id": "aiza-8", "pending_old_change": "available"}}
        try:
            with patch.multiple(B, load_meta=lambda _: {"preset": "codex-chat", "tmux_location": "container"},
                                chat_is=lambda _: True, chat_mail=lambda _: False, chat_root=lambda _: False,
                                spawn_kind_of=lambda _: "devbox",
                                _chat_state_save=lambda _: None):
                B._chat_line(sid, {"type": "system", "subtype": "init", "model": "m1", "permissionMode": "plan"},
                             B._chat_state(sid))
            opts = B._chat_mem[sid]["codex"]
            self.assertNotIn("pending_request_id", opts)
            self.assertNotIn("pending_model", opts)
            self.assertEqual(opts["model"], "m1")
            self.assertEqual(opts["model_change"], "loading")
            self.assertEqual(opts["mode_change"], "available")
        finally:
            B._chat_mem.clear()
            B._chat_mem.update(saved)

    def test_screen_codex_reads_only_reported_turn_context_model_and_mode(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "rollout.jsonl"
            p.write_text(json.dumps({"type": "turn_context", "payload": {
                "model": "gpt-5.2-codex", "collaboration_mode": {"mode": "plan"}}}) + "\n")
            with patch.multiple(B, _codex_rollout_of=lambda *_: str(p), _codex_conv_of=lambda _: None):
                self.assertEqual(B._codex_reported_controls("s", {"preset": "codex-tui"}),
                                 ("gpt-5.2-codex", "plan"))
            p.write_text(json.dumps({"type": "turn_context", "payload": {"model": "<unknown>"}}) + "\n")
            with patch.multiple(B, _codex_rollout_of=lambda *_: str(p), _codex_conv_of=lambda _: None):
                self.assertEqual(B._codex_reported_controls("s", {"preset": "codex-tui"}), (None, None))

    def test_codex_controls_read_is_bounded_to_the_current_rollout(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        meta = {"preset": "codex-tui"}
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "rollout-old.jsonl"
            q = Path(td) / "rollout-new.jsonl"
            context = b'{"type":"turn_context","payload":{"model":"gpt-5.2-codex"}}\n'
            tool = b'{"type":"response_item","payload":{"output":"' + b"x" * (1024 * 1024) + b'"}}\n'
            p.write_bytes(context + tool)
            q.write_bytes(tool)
            with patch.object(B, "_codex_rollout_of", side_effect=[str(p), str(q), str(p), str(p)]), \
                    patch.object(B, "_codex_conv_of", return_value=None):
                self.assertEqual(B._codex_reported_controls("s", meta), ("gpt-5.2-codex", None))
                self.assertEqual(B._codex_reported_controls("s", meta), (None, None))
                with p.open("ab") as f:
                    f.write(tool + context.rstrip(b"\n"))
                # The original context is beyond the cap, and the newest row is still being written.
                self.assertEqual(B._codex_reported_controls("s", meta), (None, None))
                with p.open("ab") as f:
                    f.write(b"\n")
                self.assertEqual(B._codex_reported_controls("s", meta), ("gpt-5.2-codex", None))


    def test_known_thread_rejects_a_cached_rollout_from_the_previous_thread(self):
        from unittest.mock import patch
        meta = {"preset": "codex-tui"}
        with patch.multiple(B, _codex_conv_of=lambda _: "thread-new",
                            _codex_rollout_of=lambda *_: "/tmp/rollout-date-thread-old.jsonl"), \
                patch.object(B, "sb_open") as opened:
            self.assertEqual(B._codex_reported_controls("s", meta), (None, None))
            opened.assert_not_called()


class AtFilesTest(unittest.TestCase):
    def test_the_walk_lists_names_and_follows_no_link(self):
        import os, tempfile
        top = tempfile.mkdtemp()
        outside = tempfile.mkdtemp()
        os.makedirs(os.path.join(top, "src", "lib"))
        os.makedirs(os.path.join(top, "node_modules", "x"))
        os.makedirs(os.path.join(top, ".git"))
        for f in ("README.md", "src/main.py", "src/lib/util.py", "node_modules/x/i.js", ".git/config"):
            open(os.path.join(top, f), "w").close()
        open(os.path.join(outside, "secret.txt"), "w").close()
        os.symlink(outside, os.path.join(top, "out"))
        os.symlink(os.path.join(outside, "secret.txt"), os.path.join(top, "s.txt"))
        got = B._at_files_walk(top)
        self.assertEqual(sorted(got), ["README.md", "src/", "src/lib/", "src/lib/util.py", "src/main.py"])

    def test_a_host_chat_lists_its_folder_under_home_with_the_unlock(self):
        """2026-12-11, the user. Its folder now, inside the host unlock."""
        import os, tempfile
        from pathlib import Path
        home = Path(tempfile.mkdtemp())
        (home / "proj").mkdir()
        (home / "proj" / "a.txt").write_text("")
        meta = {"preset": "host-shell", "launch": "claude", "cwd": str(home / "proj")}
        saved = (B.load_meta, B.spawn_kind_of, B.HOME, B.require_unlock_if_outside_sandbox)
        asked = []
        try:
            B.load_meta = lambda sid: meta
            B.spawn_kind_of = lambda sid: None
            B.HOME = home
            B.require_unlock_if_outside_sandbox = lambda tier: asked.append(tier)
            B._at_files_cache.clear()
            self.assertEqual(B.at_files("hhhhhhhhhh01", ""), ["a.txt"])
            self.assertEqual(asked, ["host"])
            meta["cwd"] = tempfile.mkdtemp()            # outside the home: nothing
            B._at_files_cache.clear()
            self.assertEqual(B.at_files("hhhhhhhhhh01", ""), [])
            meta["preset"] = "root-shell"               # root's: not here (its own way, after the audit)
            self.assertEqual(B.at_files("hhhhhhhhhh01", ""), [])
        finally:
            B.load_meta, B.spawn_kind_of, B.HOME, B.require_unlock_if_outside_sandbox = saved
            B._at_files_cache.clear()


class ToolDiffTest(unittest.TestCase):
    TU = "toolu_01ABCDEFGHIJ"

    def lines(self):
        a = {"type": "assistant", "message": {"model": "m", "content": [
            {"type": "tool_use", "id": self.TU, "name": "Edit", "input": {"file_path": "/home/u/p/app.py", "old_string": "a", "new_string": "b"}}]}}
        u = {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": self.TU, "content": "ok"}]},
             "toolUseResult": {"filePath": "/home/u/p/app.py", "structuredPatch": [
                 {"oldStart": 3, "oldLines": 2, "newStart": 3, "newLines": 3, "lines": [" x", "-a", "+b", "+c"]}]}}
        return [a, u]

    def test_an_edit_gives_one_folded_line_with_counts_only(self):
        buf = "".join(json.dumps(x) + "\n" for x in self.lines()).encode()
        _, evs = B._split_assistant_text_events(buf, "sd1")
        diffs = [e for e in evs if e["type"] == "tool_diff"]
        self.assertEqual(diffs, [{"type": "tool_diff", "tu": self.TU, "file": "app.py", "add": 2, "del": 1}])
        self.assertNotIn("+b", json.dumps(evs))           # what changed is not in the chat's log

    def test_a_failed_or_empty_edit_gives_none(self):
        a, u = self.lines()
        u["message"]["content"][0]["is_error"] = True
        self.assertEqual(B._tool_diff_events(u), [])
        a, u = self.lines()
        u["toolUseResult"]["structuredPatch"] = []
        self.assertEqual(B._tool_diff_events(u), [])

    def test_a_new_file_counts_its_lines(self):
        u = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": self.TU}]},
             "toolUseResult": {"type": "create", "filePath": "/x/new.md", "content": "a\nb\nc", "structuredPatch": []}}
        self.assertEqual(B._tool_diff_events(u)[0]["add"], 3)

    def test_the_owner_reads_it_from_the_log(self):
        import tempfile, os
        d = tempfile.mkdtemp()
        log = os.path.join(d, "conv.jsonl")
        with open(log, "w") as f:
            for x in self.lines():
                f.write(json.dumps(x) + "\n")
        old_meta, old_paths = B.load_meta, B._redact_transcripts_of
        B.load_meta = lambda sid: {"preset": "claude-tui"}
        B._redact_transcripts_of = lambda sid, meta: {"c": log}
        try:
            got = B.tool_diff("sd2", self.TU)
            self.assertEqual(got["file"], "app.py")
            self.assertEqual(got["hunks"], [{"head": "@@ -3,2 +3,3 @@", "lines": [" x", "-a", "+b", "+c"]}])
            self.assertIsNone(B.tool_diff("sd2", "toolu_01NOTTHERE00"))
            self.assertIsNone(B.tool_diff("sd2", "../etc"))
        finally:
            B.load_meta, B._redact_transcripts_of = old_meta, old_paths


if __name__ == "__main__":
    unittest.main()
