"""A write share's partner (2026-12-11, the user; 漏洩対策):
- answers a question card (and 答えずに) anywhere; a tool's permission card or the terminal's keys only in the
  owner's devbox (Email and host: 403), a plan's approval the same; an outward action's card never. The card's kind is the
  host's record, not what the page sends. Who answered goes into ask_done (user and the name on the account).
- presses 確認した・済み・寝かせ (30 days at most); working, 要…, 元に戻す stay the owner's; recorded as theirs,
  in the chat and the research record; a partner's look does not mark the owner's 済み seen.
- the partner sees its task as state, until and by only.
- both allowlists (the backend's and the gateway's) take ask, task and checked.

    python3 -m unittest tests.test_share_partner -v
"""
import time
import unittest

from test_shared_search import B
from test_gateway_login import load_gateway

G = load_gateway()
SID = "a1b2c3d4e5f6"


class AskPartnerTest(unittest.TestCase):
    def setUp(self):
        self.saved = B.spawn_kind_of
        self.kind = "devbox"
        B.spawn_kind_of = lambda sid: self.kind

    def tearDown(self):
        B.spawn_kind_of = self.saved

    def check(self, ev, answer, meta=None):
        B._ask_partner_check(SID, ev, answer, meta or {"tmux_location": "container"})

    def test_a_question_anywhere(self):
        for self.kind in ("devbox", "mail", None):
            self.check({"kind": "question"}, {"answers": {"q": "A"}})
            self.check({"kind": "permission"}, {"dismiss": True})

    def test_a_tools_permission_only_in_the_devbox(self):
        self.check({"kind": "permission", "tool": "Bash"}, {"behavior": "allow"})
        self.check({"kind": "permission", "tool": "Bash"}, {"terminal": True})
        for self.kind in ("mail", None, "root", "ssh"):
            with self.assertRaises(PermissionError):
                self.check({"kind": "permission", "tool": "Bash"}, {"behavior": "allow"})
            with self.assertRaises(PermissionError):
                self.check({"kind": "question"}, {"terminal": True})       # the keys can answer a permission
        self.kind = "devbox"
        with self.assertRaises(PermissionError):                            # a devbox's pane on the host
            self.check({"kind": "permission"}, {"behavior": "allow"}, {"tmux_location": "host"})

    def test_outward_cards_are_the_owners_and_a_plan_is_a_permission(self):
        with self.assertRaises(PermissionError):
            self.check({"kind": "permission", "gate_out": "o1"}, {"behavior": "allow"})
        with self.assertRaises(PermissionError):
            self.check({"kind": "question", "gate_out": "o1"}, {"answers": {"q": "A"}})
        with self.assertRaises(PermissionError):
            self.check({"kind": "permission", "gate_out": "o1"}, {"dismiss": True})
        # a plan's approval: as a tool's permission -- the devbox, not the Email box nor a host session
        self.check({"kind": "permission", "tool": "ExitPlanMode"}, {"behavior": "allow"})
        for self.kind in ("mail", None):
            with self.assertRaises(PermissionError):
                self.check({"kind": "permission", "tool": "ExitPlanMode"}, {"behavior": "allow"})


class AskAnswerByTest(unittest.TestCase):
    """ask_answer(by=) on an Email session: the host's card says permission, so the partner gets 403
    whatever the page claims, and nothing is answered."""

    def setUp(self):
        names = ("_ask_find", "load_meta", "_ask_sent_text", "_ask_host_card", "spawn_kind_of",
                 "_ask_write_status", "chat_is")
        self.saved = {n: getattr(B, n) for n in names}
        B._ask_find = lambda sid, aid: {"ask_id": aid}
        B.load_meta = lambda sid: {"tmux_location": "container"}
        B._ask_sent_text = lambda sid, aid: None
        self.card = {"kind": "permission", "tool": "Bash"}
        B._ask_host_card = lambda sid, aid: dict(self.card)
        B.chat_is = lambda sid: False
        self.wrote = []
        B._ask_write_status = lambda *a: self.wrote.append(a)

    def tearDown(self):
        for n, f in self.saved.items():
            setattr(B, n, f)

    def body(self, answer):
        return {"ask_id": "a" * 16, "answer": answer, "card_hash": B._ask_hash(self.card)}

    def test_email_and_host_permission_is_403(self):
        for kind in ("mail", None):
            B.spawn_kind_of = lambda sid, k=kind: k
            with self.assertRaises(PermissionError):
                B.ask_answer(SID, self.body({"behavior": "allow"}), by="partner1")
            # the page saying "question" changes nothing: the host's card is a permission
            with self.assertRaises(PermissionError):
                B.ask_answer(SID, dict(self.body({"behavior": "allow"}), kind="question"), by="partner1")
        self.assertEqual(self.wrote, [])

    def test_no_host_card_is_gone_even_for_a_write_share(self):
        B._ask_host_card = lambda sid, aid: None
        B.spawn_kind_of = lambda sid: "mail"
        with self.assertRaises(LookupError):
            B.ask_answer(SID, self.body({"answers": {"q": "A"}}), by="partner1")
        self.assertEqual(self.wrote, [])


class AskDoneByTest(unittest.TestCase):
    def test_who_answered_goes_into_ask_done(self):
        saved = {n: getattr(B, n) for n in ("append_event", "_ask_find", "_ask_store_load", "_xl_person")}
        evs = []
        try:
            B.append_event = lambda sid, ev: evs.append(ev)
            B._ask_find = lambda sid, aid: {"ask_id": aid}
            B._ask_store_load = lambda sid: {}
            with B._ask_lock:
                B._ask_by[(SID, "x1")] = ("partner1", "Partner One")
            B.ask_close(SID, "x1", "phone", "A")
        finally:
            for n, f in saved.items():
                setattr(B, n, f)
        self.assertEqual(evs[-1]["by"], "partner1")
        self.assertEqual(evs[-1]["by_name"], "Partner One")
        self.assertNotIn((SID, "x1"), B._ask_by)

    def test_the_name_has_no_control_characters_and_is_cut(self):
        import pwd
        saved = pwd.getpwnam

        class P:
            pw_gecos = "Evil‮\x1bName" + "x" * 100 + ",room"
        try:
            pwd.getpwnam = lambda u: P
            name = B._xl_person("partner1")
        finally:
            pwd.getpwnam = saved
        self.assertTrue(name.startswith("EvilName"))
        self.assertLessEqual(len(name), 30)


class TaskPartnerTest(unittest.TestCase):
    def setUp(self):
        names = ("load_task", "save_task", "append_event", "handoff_turn_ended", "_push_seen", "research_log")
        self.saved = {n: getattr(B, n) for n in names}
        self.task = {"state": "you", "text": "見て", "need": "check", "ts": 1.0, "seen": False}
        B.load_task = lambda sid: dict(self.task) if self.task else None
        B.save_task = lambda sid, t: setattr(self, "task", t)
        self.evs, self.pushed, self.logged = [], [], []
        B.append_event = lambda sid, ev: self.evs.append(ev)
        B.handoff_turn_ended = lambda *a: None
        B._push_seen = lambda sid: self.pushed.append(sid)
        B.research_log = lambda kind, sid=None, **f: self.logged.append((kind, f))

    def tearDown(self):
        for n, f in self.saved.items():
            setattr(B, n, f)

    def test_done_and_snooze_recorded_as_theirs(self):
        t = B.task_update(SID, {"state": "done"}, by="partner1")
        self.assertEqual((t["state"], t["by"]), ("done", "partner1"))
        self.assertIn("さんが済みにしました", self.evs[-1]["text"])
        self.assertEqual(self.evs[-1]["by"], "partner1")
        until = time.time() + 86400
        t = B.task_update(SID, {"state": "snooze", "until": until}, by="partner1")
        self.assertEqual(t["until"], until)
        self.assertIn("寝かせ", self.evs[-1]["text"])
        self.assertEqual([k for k, _ in self.logged].count("task_by"), 2)

    def test_what_stays_the_owners(self):
        now = time.time()
        for body in ({"state": "working"}, {"state": "you"}, {"state": None}, {"restore": None},
                     {"state": "done", "need": "hand"}, {"state": "snooze", "until": now + 31 * 86400},
                     {"state": "snooze", "until": now - 10}, {"state": "snooze", "until": True}, {"state": "snooze"}):
            with self.assertRaises(ValueError, msg=body):
                B.task_update(SID, body, by="partner1")
        self.assertEqual(self.task["state"], "you")

    def test_a_partners_look_leaves_the_owners_unseen(self):
        B.task_update(SID, {"seen": True}, by="partner1")
        self.assertFalse(self.task["seen"])
        self.assertEqual(self.pushed, [])

    def test_checked_owner_root_window_only(self):
        import http.client
        import threading
        from http.server import ThreadingHTTPServer
        from unittest.mock import patch

        meta = dict(id=SID, preset="root-shell", tmux_location="root", shared_with=["partner1"])
        def unlock(verb, **fields):
            self.assertEqual((verb, fields.get("tier")), ("touch", "root"))
            if getattr(B._REQ, "unlock_key", "") != "live":
                return {"ok": False}
            return {"ok": True, "generation": "a" * 48}
        with patch.multiple(B, load_meta=lambda sid: meta, spawn_kind_of=lambda sid: "root",
                            _unlockd_call=unlock, _REQ=threading.local()), ThreadingHTTPServer(("127.0.0.1", 0), B.Handler) as server:
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
            thread.start()
            try:
                for headers, expected in (({"X-Aiza-Unlock-Key": "locked"}, 403),
                                          ({"X-Aiza-On-Behalf-Of": "partner1", "X-Aiza-Unlock-Key": "live"}, 403),
                                          ({"X-Aiza-Unlock-Key": "live"}, 200)):
                    conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                    try:
                        conn.request("POST", f"/sessions/{SID}/checked", headers=headers)
                        resp = conn.getresponse()
                        self.assertEqual(resp.status, expected, resp.read())
                        if expected == 403:
                            self.assertEqual(self.task["state"], "you")
                            self.assertFalse(self.evs)
                    finally:
                        conn.close()
            finally:
                server.shutdown()
                thread.join(3)
        self.assertEqual(self.task["state"], "done")
        self.assertEqual([e["type"] for e in self.evs], ["system"])
        self.assertNotIn("by", self.task)

    def test_checked_by_a_partner(self):
        t = B.task_checked(SID, by="partner1")
        self.assertEqual((t["state"], t["by"]), ("done", "partner1"))
        self.assertIn("さんが確認しました", self.evs[-1]["text"])


class PartnerKeysWaitTest(unittest.TestCase):
    """/keys and /messages from a partner wait while a non-devbox session shows a permission prompt
    (a key or a line could answer it)."""

    def setUp(self):
        names = ("spawn_kind_of", "chat_is", "_ask_store_load", "load_task")
        self.saved = {n: getattr(B, n) for n in names}
        self.kind = "mail"
        B.spawn_kind_of = lambda sid: self.kind
        B.chat_is = lambda sid: False
        self.store = {}
        B._ask_store_load = lambda sid: self.store
        self.task = None
        B.load_task = lambda sid: self.task
        B._screen_waiting.pop(SID, None)

    def tearDown(self):
        for n, f in self.saved.items():
            setattr(B, n, f)
        B._screen_waiting.pop(SID, None)
        with B._ask_lock:
            B._ask_open.pop(SID, None)

    def open_(self):
        return B.partner_prompt_open(SID, {"tmux_location": "container"})

    def test_a_permission_card_in_the_email_box_waits(self):
        self.assertFalse(self.open_())
        self.store = {"x": {"card": {"kind": "permission", "tool": "Bash"}}}
        self.assertTrue(self.open_())
        self.kind = "devbox"
        self.assertFalse(self.open_())                  # the devbox: the partner may answer it

    def test_a_question_card_does_not(self):
        self.store = {"x": {"card": {"kind": "question"}}}
        B._screen_waiting[SID] = True
        self.assertFalse(self.open_())

    def test_a_prompt_with_no_card_waits(self):
        B._screen_waiting[SID] = True
        self.assertTrue(self.open_())
        B._screen_waiting.pop(SID)
        self.task = {"state": "you", "prompt": True}
        self.kind = None                                # host
        self.assertTrue(self.open_())

    def test_a_chat_has_no_screen(self):
        self.store = {"x": {"card": {"kind": "permission"}}}
        B.chat_is = lambda sid: True
        self.assertFalse(self.open_())

    def test_the_routes_ask_it(self):
        import inspect
        src = inspect.getsource(B)
        self.assertEqual(src.count("if on_behalf_of is not None and partner_prompt_open(session_id, meta):"), 2)


class PartnerCommandsTest(unittest.TestCase):
    """Outside the devbox, a partner's ! / commands and Shift+Tab are refused: the Email box by its own rules
    (the deployment notes), a host session by the same (partner_host_screen)."""

    def setUp(self):
        self.saved = {n: getattr(B, n) for n in ("spawn_kind_of", "chat_is", "input_dirty")}
        B.chat_is = lambda sid: False
        B.input_dirty = lambda sid: False

    def tearDown(self):
        for n, f in self.saved.items():
            setattr(B, n, f)

    def test_the_email_box(self):
        for t in ("!ls", "  /permissions", "/config", "# remember"):
            self.assertIsNotNone(B.guest_text_refusal(t, True, SID), t)
        self.assertIsNone(B.guest_text_refusal("ふつうの文", True, SID))
        self.assertNotIn("BTab", B.GUEST_KEYS)
        self.assertNotIn("Up", B.GUEST_KEYS)

    def test_which_sessions_are_held(self):
        host = {"id": SID, "preset": "claude-host", "tmux_location": "host"}
        B.spawn_kind_of = lambda sid: None
        self.assertTrue(B.partner_host_screen(SID, host))
        B.spawn_kind_of = lambda sid: "devbox"
        self.assertFalse(B.partner_host_screen(SID, {"id": SID, "tmux_location": "container"}))
        B.chat_is = lambda sid: True
        B.spawn_kind_of = lambda sid: None
        self.assertFalse(B.partner_host_screen(SID, host))

    def test_the_routes_hold_them(self):
        import inspect
        src = inspect.getsource(B)
        self.assertIn('elif on_behalf_of is not None and partner_host_screen(session_id, meta):', src)
        self.assertIn('if str(text or "").lstrip().startswith(("!", "/", "#")):\n                return self._json(403, {"error": PARTNER_NO_COMMAND', src)
        self.assertIn('if on_behalf_of is not None and partner_host_screen(session_id, meta) and (\n'
                      '                    body.get("key") not in GUEST_KEYS or body.get("ctrl")', src)
        self.assertEqual(B.guest_text("a@b\x1b[A"), "a＠b[A")
        self.assertIn("why = guest_text_refusal(text, submit, session_id)\n            if why:\n                return self._json(403, {\"error\": why, \"not_sent\": True})\n            text = guest_text(text)", src)
        self.assertIn("if mail_cowork_ok(meta) or partner_host_screen(session_id, meta):\n            input_dirty_set", src)

    def test_half_typed_and_unsent_are_refused(self):
        self.assertIsNotNone(B.guest_text_refusal("ふつう", False, SID))     # no Enter
        B.input_dirty = lambda sid: True
        self.assertIsNotNone(B.guest_text_refusal("ふつう", True, SID))      # the owner's half typed input


class AllowlistTest(unittest.TestCase):
    def test_both_allowlists(self):
        for p in ("ask", "task", "checked", "resume"):
            self.assertTrue(B._shared_post_path_allowed(["sessions", SID, p]))
            self.assertTrue(G.SHARED_ALLOWED_POST_RE.match(f"/sessions/{SID}/{p}"))
        for p in ("out", "delete", "share", "archive", "stop-later", "fork", "notify"):
            self.assertFalse(B._shared_post_path_allowed(["sessions", SID, p]), p)
            self.assertFalse(G.SHARED_ALLOWED_POST_RE.match(f"/sessions/{SID}/{p}"), p)


if __name__ == "__main__":
    unittest.main()
