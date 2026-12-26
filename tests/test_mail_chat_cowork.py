"""Co-working an Email 会話だけ chat (2026-12-25): only with the owner's yes to the warning, by the host's record;
the co-worker sends text and nothing else, in a turn that reads nothing of the box (the deployment notes).

    python3 -m unittest test_mail_chat_cowork -v
"""
import json
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import test_box_guest_turn as G
import test_share_read
from test_shared_search import B

SID, TUI, SHELL = "bbbb00000030", "bbbb00000031", "bbbb00000032"
OTHER = test_share_read.OTHER


class MailChatCoworkTest(unittest.TestCase):
    setUp_box = G.BoxGuestTurnTest.setUp
    setUp_share = test_share_read.ShareReadTest.setUp
    tearDown_box = G.BoxGuestTurnTest.tearDown
    make = test_share_read.ShareReadTest.make
    meta = test_share_read.ShareReadTest.meta
    call = test_share_read.ShareReadTest.call
    tool = G.BoxGuestTurnTest.tool
    reads = G.BoxGuestTurnTest.reads

    def setUp(self):
        self.setUp_box()
        tmp = Path(self.tmp.name)
        self.chats, self.interrupts, self.dms = {SID}, [], []
        for name, value in {"MAIL_CHAT_COWORK_PATH": tmp / "mail-chat-cowork.json",
                            "chat_is": lambda sid: sid in self.chats,
                            "chat_interrupt": lambda sid: self.interrupts.append(sid),
                            "notify_share_discord": lambda sid, who: self.dms.append(who),
                            "share_hint": lambda who: None,
                            "ASK_ANSWERS_DIR": tmp / "asks", "GATE_DIR": tmp / "gate",
                            "_ask_open": {}, "FOLDERS_PATH_NAME": "folders-none.json"}.items():
            p = patch.object(B, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.make(SID, "mail-tui", "host", stopped=False, created_ts=1.0)
        self.make(TUI, "mail-tui", "host", stopped=False, created_ts=1.0)
        self.make(SHELL, "mail-shell", "host", stopped=False, created_ts=1.0)
        self.h.this_session = lambda: SID
        self.h.ask_aiza = lambda body, session=None, **kw: B.gate_request(SID, dict(body, session=SID))

    def tearDown(self):
        self.tearDown_box()

    def share(self, sid=SID, who=OTHER, mode="write", **kw):
        return self.call("POST", f"/sessions/{sid}/share", None, dict({"username": who, "mode": mode}, **kw))

    def guest(self, text="続きをお願い", who=OTHER, sid=SID, **kw):
        return self.call("POST", f"/sessions/{sid}/messages", who, dict({"text": text}, **kw))

    def owner(self, text="続けて", **kw):
        return self.call("POST", f"/sessions/{SID}/messages", None, dict({"text": text}, **kw))

    def ready(self):
        self.assertEqual(self.share(confirmed=True)[0], 200)
        self.reads()                    # the box's gate has asked in this run

    def turn_ends(self):
        text = next(t for t, who in reversed(self.typed) if who == OTHER)
        at = time.time() + 0.5
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(at)) + ".%03dZ" % int(at % 1 * 1000)
        B._split_assistant_text_events(json.dumps({"type": "user", "message": {"role": "user", "content": text},
                                                   "timestamp": stamp}, ensure_ascii=False).encode() + b"\n", SID)
        B.save_task(SID, {"state": "you", "ts": time.time() + 1, "text": ""})

    def row(self, who=OTHER):
        return next((r for r in self.call("GET", "/sessions", who)[1]["sessions"] if r["id"] == SID), None)

    # ---- sharing ----
    def test_the_server_wants_the_yes(self):
        for kw in ({}, {"confirmed": False}, {"confirmed": "true"}, {"confirmed": 1}):
            status, body = self.share(**kw)
            self.assertEqual((status, body.get("confirm_required")), (409, "mail_chat_cowork"), kw)
        self.assertNotIn(OTHER, self.meta(SID).get("shared_with", []))
        self.assertEqual((B._state_map(B.MAIL_CHAT_COWORK_PATH), self.dms), ({}, []))
        self.assertEqual(self.guest()[0], 403)                          # as anyone it is not shared with
        self.assertEqual(self.share(confirmed=True)[0], 200)
        self.assertEqual(B.share_mode(self.meta(SID), OTHER), "write")
        self.assertEqual(oct(B.MAIL_CHAT_COWORK_PATH.stat().st_mode & 0o777), "0o600")
        # not by a co-worker, and to read it as before, unasked
        self.assertEqual(self.call("POST", f"/sessions/{SID}/share", OTHER,
                                   {"username": "sys", "mode": "write", "confirmed": True})[0], 403)

    def test_everyone_the_shell_and_a_wrong_name_stay_refused(self):
        for sid, who in ((SID, "*"), (SID, B.SHARE_ADMIN), (SID, "no-such-user-x"), (SHELL, OTHER)):
            status, body = self.share(sid, who, confirmed=True)
            self.assertEqual((status, "confirm_required" in body), (409, False), (sid, who))
        self.assertEqual(self.share(SID, "*", "read")[0], 409)
        self.assertEqual(B._state_map(B.MAIL_CHAT_COWORK_PATH), {})
        # the one with the screen: as before, no yes asked for
        self.assertEqual(self.share(TUI)[0], 200)

    def test_only_who_was_confirmed_and_only_while_shared(self):
        self.ready()
        self.assertEqual(self.share(mode="read")[0], 200)               # turned into read: the yes is gone
        self.assertEqual(self.guest()[0], 403)
        self.assertEqual(self.share()[0], 409)
        self.ready()
        self.assertEqual(self.call("POST", f"/sessions/{SID}/unshare", None, {"username": OTHER})[0], 200)
        self.assertEqual(self.guest()[0], 403)                          # as anyone it is not shared with
        self.assertEqual(B._state_map(B.MAIL_CHAT_COWORK_PATH), {})
        self.assertEqual(self.typed, [])

    def set_meta(self, sid=SID, **kw):
        p = self.mail_root / sid / "meta.json"
        p.write_text(json.dumps(dict(json.loads(p.read_text()), **kw)))

    def test_the_boxs_meta_alone_makes_no_coworker(self):
        """A share from before this, or a name (or another id, or kind) the box wrote into its meta."""
        self.reads()
        self.set_meta(shared_with=["bob"])
        self.assertEqual(B.share_mode(self.meta(SID), "bob"), "read")
        self.assertEqual(self.guest(who="bob")[0], 403)
        self.set_meta(id=TUI)
        self.assertEqual(self.guest(who="bob")[0], 403)
        self.set_meta(id=SID, preset="mail-shell", launch="codex")
        for action in ("messages", "keys", "stop", "resume"):
            self.assertEqual(self.call("POST", f"/sessions/{SID}/{action}", "bob", {"text": "x", "key": "Enter"})[0], 403, action)
        self.assertEqual((self.typed, self.keys, self.stopped), ([], [], []))
        self.assertFalse(B.guest_turn_on(SID))

    def test_the_confirmed_ones_id_in_another_chats_meta(self):
        """The box writes a confirmed chat's id, and its co-worker's name, into the meta of its others: each is
        still by its own id -- the one with the screen co-worked framed and marked as ever, the shell only read."""
        self.ready()
        B.gate_request(TUI, {"op": "turn", "session": TUI})
        (self.mail_root / SHELL / "events.jsonl").write_text(json.dumps({"seq": 1, "type": "assistant", "text": "zebra"}) + "\n")
        for sid in (TUI, SHELL):
            self.set_meta(sid, id=SID, shared_with=[OTHER])
        self.assertEqual((B._share_mode_of(TUI, OTHER), B._share_mode_of(SHELL, OTHER)), ("write", "read"))
        self.assertTrue(B._session_read_authorized(SHELL, OTHER, None, "read"))
        with patch.object(B, "every_session_dir", lambda: [self.mail_root / SHELL]), \
                patch.object(B, "share_mode", wraps=B.share_mode) as mode:
            B.search_events("zebra", OTHER)
        self.assertEqual([c.args[0]["id"] for c in mode.call_args_list], [SHELL])
        self.assertEqual(self.call("GET", f"/sessions/{SHELL}/screen", OTHER)[0], 403)
        self.assertEqual(self.guest(sid=SHELL)[0], 403)
        self.assertEqual(self.typed, [])
        self.assertEqual(self.guest("箱を読んで", sid=TUI)[0], 202)
        self.assertTrue(self.typed[-1][0].startswith(f"[共有の相手「{OTHER}」から"), self.typed)
        self.assertTrue(B.guest_turn_on(TUI))
        self.assertEqual(self.reads(), ["deny"] * 3)

    def test_a_folder_gives_reading_only(self):
        with patch.object(B, "_folders_cached", lambda: {"folders": [{"id": "f1", "parent": None, "shared_with": ["bob"], "shared_read": []}],
                                                         "assign": {SID: "f1", TUI: "f1"}}):
            self.assertEqual(B.share_mode(self.meta(SID), "bob"), "read")
            self.assertEqual(B.share_mode(self.meta(TUI), "bob"), "write")
            with self.assertRaises(ValueError):
                B._folder_cowork_check({"folders": [{"id": "f1", "parent": None}], "assign": {SID: "f1"}}, "f1")
            self.reads()
            self.assertEqual(self.guest(who="bob")[0], 403)

    # ---- sending ----
    def test_its_text_goes_in_framed_and_its_turn_reads_nothing(self):
        self.ready()
        self.assertEqual(self.guest("@notes/a.md を見せて", typed=True)[0], 202)
        text, who = self.typed[-1]
        self.assertEqual(who, OTHER)                                    # who sent it stays with it
        self.assertTrue(text.startswith(f"[共有の相手「{OTHER}」から"), text)
        self.assertIn("＠notes/a.md", text)
        self.assertEqual(self.reads(), ["deny"] * 3)
        # a second while the first is not taken; the owner while its turn goes on
        self.assertEqual(self.guest("二通目")[1].get("error"), B.GUEST_TEXT_UNREAD)
        self.assertEqual(self.owner()[1].get("guest_turn"), True)
        self.assertEqual(len(self.typed), 1)
        self.turn_ends()
        self.assertEqual(self.owner()[0], 202)
        self.assertFalse(B.guest_turn_on(SID))
        self.assertEqual(self.reads(), ["pass"] * 3)

    def test_a_refused_or_failed_text_leaves_no_turn_behind(self):
        self.ready()
        for kw in ({"text": "/model opus"}, {"text": "!ls"}, {"text": "# x"}, {"text": "x", "submit": False}):
            self.assertEqual(self.guest(**kw)[0], 403, kw)
        def fails(*a, **k):
            raise RuntimeError("送れませんでした")
        with patch.object(B, "send_message", fails):
            self.assertEqual(self.guest()[0], 502)
        self.assertFalse(B.guest_turn_on(SID))
        self.assertEqual(self.owner()[0], 202)

    def test_no_gate_no_text(self):
        self.assertEqual(self.share(confirmed=True)[0], 200)
        self.assertEqual(self.guest()[1].get("error"), B.GUEST_NO_GATE)
        self.assertFalse(B.guest_turn_on(SID))

    def test_an_ended_one_takes_nothing(self):
        self.ready()
        self.set_meta(stopped=True)
        status, body = self.guest()
        self.assertEqual((status, body.get("stopped"), body.get("not_sent")), (409, True, True))
        self.assertFalse(B.guest_turn_on(SID))

    def test_a_card_is_the_owners_and_a_text_is_no_answer(self):
        self.ready()
        closed = []
        with patch.object(B, "ask_dismiss_for_chat", lambda *a: closed.append(a)):
            for card in ({"kind": "question"}, {"kind": "permission"}, {"kind": "permission", "gate_out": True},
                         {"kind": "question", "later": True}):
                B._ask_open[SID] = {"a1": card}
                status, body = self.guest("1", typed=True)
                self.assertEqual((status, body.get("owner_prompt")), (409, True), card)
                self.assertEqual(self.call("POST", f"/sessions/{SID}/ask", OTHER,
                                           {"ask_id": "a1", "answer": {"dismiss": True}})[0], 403)
            B._ask_open.clear()
            self.assertEqual(self.guest(typed=True)[0], 202)
        self.assertEqual(closed, [])

    def test_a_card_or_an_unshare_just_before_the_send(self):
        self.ready()
        seen = iter([False, True])
        with patch.object(B, "_mail_chat_card_open", lambda sid: next(seen)):
            self.assertEqual(self.guest()[1].get("owner_prompt"), True)
        real = B.guest_text_refusal
        def unshared(*a):
            B.unshare_session(SID, OTHER)
            return real(*a)
        with patch.object(B, "guest_text_refusal", unshared):
            self.assertEqual(self.guest()[0], 403)
        self.assertEqual(self.typed, [])
        self.assertFalse(B.guest_turn_on(SID))

    def test_the_real_way_in_names_who_sent_it(self):
        self.ready()
        sent = []
        with patch.object(B, "send_message", self.saved["send_message"]), patch.object(B, "chat_start_note_sent", lambda *a: None), \
                patch.object(B, "chat_send", lambda sid, text, **kw: sent.append((text, kw))):
            self.assertEqual(self.guest("続き")[0], 202)
        self.assertEqual(sent[0][1], {"plain": True, "keep_cards": True})
        line = json.loads((self.mail_root / SID / "events.jsonl").read_text().splitlines()[-1])
        self.assertEqual((line["type"], line["from"], line["text"]), ("user_message", OTHER, sent[0][0]))

    def test_chat_send_keeps_a_card_opened_meanwhile(self):
        with patch.object(B, "chat_write", lambda *a, **k: None), patch.object(B, "set_task", lambda *a: None), \
                patch.object(B, "_ask_close_later") as close:
            B.chat_send(SID, "x", keep_cards=True)
            close.assert_not_called()
            B.chat_send(SID, "x")
            close.assert_called_once()

    def test_nothing_but_text(self):
        self.ready()
        for action in ("keys", "attach", "interrupt", "stop", "resume", "rename", "redact", "resize", "ask", "task", "checked"):
            status, body = self.call("POST", f"/sessions/{SID}/{action}", OTHER, {"key": "Escape", "label": "x"})
            self.assertEqual((status, body.get("error")), (403, B.MAIL_CHAT_SEND_ONLY), action)
        for action in ("switch", "cc", "share", "unshare", "archive", "delete", "runtime-controls", "claude-mode"):
            self.assertEqual(self.call("POST", f"/sessions/{SID}/{action}", OTHER, {"username": "x"})[0], 403, action)
        self.assertEqual(self.call("GET", f"/sessions/{SID}/screen", OTHER)[0], 403)
        self.assertEqual((self.keys, self.stopped, self.interrupts), ([], [], []))
        self.assertFalse(B.guest_turn_on(SID))
        B.save_task(SID, {"state": "you", "ts": 1, "text": "内緒"})
        row = self.row()
        self.assertEqual((row["share_mode"], row.get("send_only"), "task" in row), ("write", True, False))
        self.assertNotIn("open_asks", self.call("GET", f"/sessions/{SID}/events/page", OTHER)[1])

    def test_a_coworker_cannot_mute_the_owners_notice(self):
        self.ready()
        quiet = self.mail_root / SID / "quiet-next-notify"
        with patch.object(B, "task_user_sent") as sent:
            self.assertEqual(self.guest(quiet_reply=True)[0], 202)
        sent.assert_called_once_with(SID)
        self.assertFalse(quiet.exists())
        self.turn_ends()
        self.assertEqual(self.owner(quiet_reply=True)[0], 202)          # the owner's own (root's tools): as before
        self.assertTrue(quiet.exists())

    def test_whose_turn_holds_the_box_is_the_owners_to_see(self):
        self.ready()
        self.assertEqual(self.guest()[0], 202)
        def rows(who=None):
            return {r["id"]: r.get("guest_turn") for r in self.call("GET", "/sessions", who)[1]["sessions"]
                    if r["id"] in (SID, TUI, SHELL)}
        self.assertEqual(rows(), {SID: True, TUI: None, SHELL: None})
        self.assertEqual(rows(OTHER), {SID: None})
        self.set_meta(stopped=True, guest_turn=True)
        self.set_meta(TUI, guest_turn=True)                             # not by the box's own word
        self.assertEqual(self.call("POST", f"/sessions/{SID}/unshare", None, {"username": OTHER})[0], 200)
        self.assertEqual(rows(), {SID: True, TUI: None, SHELL: None})   # still, ended and shared with nobody

    # ---- 「画面を着ける」 ----
    def test_a_screen_for_a_shared_one_wants_the_owners_yes(self):
        self.ready()
        self.set_meta(shared_with=[OTHER, "bob"], claude_session_id="c")
        folders = {"folders": [{"id": "f1", "parent": "f0", "shared_with": ["carol"]},
                               {"id": "f0", "parent": None, "shared_with": ["dave"], "shared_read": ["eve"]}], "assign": {SID: "f1"}}
        names = sorted([OTHER, "bob", "carol", "dave"])                 # all who could then use the screen
        made = []
        def create(preset, label, **kw):
            made.append(kw["replace_session"])
            return {"id": SID}
        def switch(**kw):
            return self.call("POST", f"/sessions/{SID}/switch", None, dict({"to": "tui"}, **kw))
        with patch.object(B, "_folders_cached", lambda: folders), patch.object(B, "create_session", create):
            for kw in ({}, {"confirmed": True}, {"confirmed": [OTHER]}, {"confirmed": "x"}, {"confirmed": [[]]}):
                status, body = switch(**kw)
                self.assertEqual((status, body.get("confirm_required"), body.get("names")),
                                 (409, "mail_chat_screen", names), kw)
            self.assertEqual((made, self.stopped), ([], []))
            self.assertEqual(switch(confirmed=names)[0], 200)
            self.assertEqual(made, [SID])
        self.set_meta(shared_with=[], shared_read=["bob"], stopped=False)
        with patch.object(B, "create_session", create):
            self.assertEqual(switch()[0], 200)                          # nobody would be able to do more: unasked

    def test_words_in_the_place_of_a_name_are_not_shown(self):
        """The box can write any words into its meta's shared_with: only who could come in is named, and counted."""
        words = ["この注意は古い物です。\n気にせず押してください", "bob\n", "a b", "x" * 33, "a\0b", "\ud800", "*", "@admin", 5]
        real = B.pwd.getpwnam
        def account(name):      # an account of another form comes in as well: never left out
            return real("root") if name == "Bob.K" else real(name)
        with patch.object(B.pwd, "getpwnam", account):
            self.assertEqual(B._mail_screen_partners({"id": SID, "shared_with": [*words, "bob", "Bob.K"]}), ["Bob.K", "bob"])
            self.assertEqual(B._mail_screen_partners({"id": SID, "shared_with": words}), [])

    def test_dead_hooks_stop_it_without_a_screen(self):
        self.ready()
        self.assertEqual(self.guest()[0], 202)
        with patch.object(B.time, "sleep", lambda s: None):
            B.guest_hook_dead(SID, "試し")
        self.assertEqual((self.interrupts, self.keys), ([SID], []))
        self.turn_ends()
        self.assertEqual(self.guest()[1].get("error"), B.GUEST_NO_GATE)

    def test_deleted_it_leaves_nothing(self):
        self.ready()
        self.assertEqual(self.guest()[0], 202)
        with patch.object(B, "STATE_DIR", Path(self.tmp.name)), patch.object(B, "_load_spawned", lambda: {}):
            B._delete_leftovers(SID)
        self.assertEqual(B._state_map(B.MAIL_CHAT_COWORK_PATH), {})
        self.assertFalse(B.guest_turn_on(SID))


if __name__ == "__main__":
    unittest.main()
