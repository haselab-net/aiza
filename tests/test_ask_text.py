"""A question card nobody answers for 15 minutes becomes words (2026-12-24, the user): which cards, when,
what the AI is told, and an answer that comes at the same moment. The page's side: test_page_ask_text.

    cd tests && python3 -m unittest test_ask_text
"""
import json
import threading
import time
import unittest
from unittest.mock import patch

import test_ask_hook as A
import test_ask_remote as R
import test_report_hold as RH
from test_ask_hook import B, H, CONV, QUESTION, page_answer

HELPER = [{"session": "bbbbbbbbbb01", "role": "helper"}]
MIN = 60


class Card(unittest.TestCase):
    tearDown = A.BackendAskTest.tearDown
    events = A.BackendAskTest.events
    status = A.BackendAskTest.status

    def setUp(self):
        A.BackendAskTest.setUp(self)
        for p in (patch.object(B, "_ask_timed", {}), patch.object(B, "_decide_views", {}),
                  patch.object(B, "ties_of", lambda sid, **kw: self.ties),
                  patch.object(B, "_ask_terminal_touch", lambda sid, meta: self.typed_at)):
            p.start()
            self.addCleanup(p.stop)
        self.ties, self.typed_at = HELPER, 0

    def ask(self, kind="question", **extra):
        if kind == "question":
            extra.setdefault("to_text", True)
        return A.BackendAskTest.ask(self, kind, **extra)

    def age(self, minutes):
        """The card, and every touch so far, `minutes` older."""
        for t in B._ask_timed.get(self.sid, {}).values():
            t["asked"] -= minutes * MIN
            t["touched"] -= minutes * MIN if t["touched"] else 0

    def turn(self):
        return B._ask_to_text(self.sid, "ask-1")

    def done(self):
        return [e["how"] for e in self.events() if e["type"] == "ask_done"]

    def view(self, seq=1, **kw):
        body = {"tab": "a" * 32, "seq": seq, "visible": True, "idle_ms": 0, "draft": False}
        self.assertTrue(B._decide_view(self.sid, dict(body, **kw)))


class WhichAndWhenTest(Card):
    def test_after_15_minutes_not_before(self):
        self.ask()
        self.age(14.9)
        self.assertFalse(self.turn())
        self.assertEqual(self.done(), [])
        self.age(0.2)
        self.assertTrue(self.turn())
        self.assertEqual(self.status()[-1], {"id": "ask-1", "status": "answer",
                                             "answer": {"behavior": "deny", "to_text": True}})
        self.assertEqual(self.done(), ["to_text"])
        self.assertEqual(self.tasks[-1], "working")
        self.assertEqual((B._ask_open, B._ask_timed), ({}, {}))
        self.assertFalse(self.turn())
        self.assertEqual(self.done(), ["to_text"])

    def test_only_with_a_helper_or_a_child(self):
        for ties, want in (([], False), ([{"session": "x", "role": "peer"}], False),
                           ([{"session": "x", "role": "cohelper"}], False), ([{"session": "x", "role": "child"}], True)):
            with self.subTest(ties=ties):
                self.ties = ties
                if "ask-1" not in B._ask_timed.get(self.sid, {}):
                    self.ask()
                    self.age(60)
                B._ask_timed[self.sid]["ask-1"].pop("again", None)
                self.assertEqual(self.turn(), want)

    def test_ties_that_cannot_be_read_leave_the_card(self):
        self.ask()
        self.age(60)
        with patch.object(B, "ties_of", side_effect=OSError("x")):
            self.assertFalse(self.turn())
        self.assertEqual(self.done(), [])

    def test_a_permission_an_outward_card_and_an_old_hooks_question_never(self):
        for kind, extra in (("permission", {"to_text": True}), ("question", {"to_text": False})):
            with self.subTest(kind=kind):
                self.ask(kind, **extra)
                self.assertEqual(B._ask_timed, {})
                self.age(600)
                self.assertFalse(self.turn())
                B.ask_close(self.sid, "ask-1", "terminal")
                B._ask_seen.clear()
                B._ask_store_path(self.sid).unlink()
                (self.root / self.sid / "events.jsonl").unlink()
        # an outward action's card, even were it timed
        self.ask()
        B._ask_open[self.sid]["ask-1"]["gate_out"] = "o1"
        self.age(60)
        self.assertFalse(self.turn())
        self.assertEqual(self.status(), [])

    def test_counted_from_the_last_touch_on_any_device(self):
        self.ask()
        self.age(20)
        self.view(idle_ms=5 * MIN * 1000)
        self.assertFalse(self.turn())
        self.age(9)
        self.view(tab="b" * 32, idle_ms=20 * MIN * 1000)     # another device, touched longer ago: changes nothing
        self.assertFalse(self.turn())
        self.age(1.1)
        self.assertTrue(self.turn())

    def test_a_key_in_the_terminal_counts(self):
        self.ask()
        self.age(20)
        self.typed_at = time.time() - 60
        self.assertFalse(self.turn())
        self.assertEqual(self.done(), [])

    def test_a_half_made_answer_on_a_shown_page_holds_it(self):
        self.ask()
        self.view(draft=True, idle_ms=0)
        self.age(60)
        self.assertFalse(self.turn())
        self.view(seq=2, visible=False, draft=True, idle_ms=14 * MIN * 1000)     # the page is gone: 15 min from the touch
        self.assertFalse(self.turn())
        self.age(2)
        self.assertTrue(self.turn())

    def test_a_page_gone_silent_holds_it_no_longer_than_its_view(self):
        self.ask()
        self.view(draft=True, idle_ms=0)
        self.age(60)
        later = time.monotonic() + 46
        with patch.object(B.time, "monotonic", return_value=later):
            self.assertTrue(self.turn())

    def test_the_view_takes_only_a_time_and_a_flag(self):
        ok = {"tab": "a" * 32, "seq": 1, "visible": True}
        self.assertTrue(B._decide_view(self.sid, ok))               # a page from before
        for bad in ({"idle_ms": "1"}, {"idle_ms": -1}, {"idle_ms": True}, {"draft": "words"}, {"draft": 1}):
            self.assertFalse(B._decide_view(self.sid, dict(ok, seq=2, **bad)), bad)
        self.ask()
        self.age(16)
        self.assertTrue(B._decide_view(self.sid, dict(ok, seq=3, idle_ms=10 ** 400)))      # no exception, no touch
        self.assertTrue(self.turn())

    def test_after_a_restart(self):
        self.ask()
        self.age(0)
        path = B._ask_store_path(self.sid)
        rec = json.loads(path.read_text())
        rec["ask-1"]["asked_at"] -= 40 * MIN
        path.write_text(json.dumps(rec))
        B._ask_timed[self.sid]["ask-1"]["asked"] -= 40 * MIN
        self.view(idle_ms=10 * MIN * 1000)
        B._ask_open, B._ask_seen = {}, {}
        B._ask_timed.clear()
        B._ask_timed_load()
        self.assertFalse(self.turn())                  # the touch was kept
        self.age(6)
        self.assertTrue(self.turn())
        B._ask_timed.clear()
        B._ask_timed_load()
        self.assertEqual(B._ask_timed, {})             # over: not timed again

    def test_a_card_from_before_this_is_not_timed_at_start(self):
        self.ask(to_text=False)
        B._ask_timed_load()
        self.assertEqual(B._ask_timed, {})

    def test_the_round_leaves_what_is_not_due_and_closes_what_is(self):
        self.ask()
        B._ask_text_check()
        time.sleep(0.1)
        self.assertEqual(self.done(), [])
        self.age(16)
        B._ask_text_check()
        deadline = time.time() + 5
        while not self.done() and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.done(), ["to_text"])

    def test_a_stopped_session_keeps_the_usual_end(self):
        self.ask()
        self.age(60)
        with patch.object(B, "_ask_run_gone", return_value=True):
            self.assertFalse(self.turn())
        self.assertEqual(self.status(), [])
        self.assertEqual([e["type"] for e in self.events()], ["ask", "ask_orphan"])


class SameMomentTest(Card):
    ANSWER = {"ask_id": "ask-1", "answer": {"answers": {"Tea or coffee?": "Tea"}}}

    def test_the_answer_first_stands(self):
        self.ask(reports=True)
        self.age(60)
        self.assertEqual(page_answer(self.sid, self.ANSWER), "Tea")
        self.assertFalse(self.turn())
        self.assertEqual([s["answer"] for s in self.status()], [{"answers": {"Tea or coffee?": "Tea"}}])
        self.assertNotIn("to_text", self.done())

    def test_the_answer_after_is_told_so(self):
        self.ask()
        self.age(60)
        body = dict(self.ANSWER, card_hash=B._ask_hash(B._ask_host_card(self.sid, "ask-1")))
        self.assertTrue(self.turn())
        with self.assertRaises(B.AskTurnedToText):
            B.ask_answer(self.sid, body)
        self.assertEqual(len(self.status()), 1)

    def test_both_at_once_give_one(self):
        for _ in range(10):
            self.ask()
            self.age(60)
            card = dict(self.ANSWER, card_hash=B._ask_hash(B._ask_host_card(self.sid, "ask-1")))
            got = []

            def answer():
                try:
                    got.append(B.ask_answer(self.sid, card))
                except B.AskTurnedToText:
                    got.append("late")
            ts = [threading.Thread(target=answer), threading.Thread(target=lambda: got.append(self.turn()))]
            for t in ts:
                t.start()
            for t in ts:
                t.join(10)
            self.assertIn(sorted(map(str, got)), (["False", "Tea"], ["True", "late"]))
            self.assertEqual(len(self.status()), 1)
            for p in (B._ask_store_path(self.sid), self.root / self.sid / "events.jsonl",
                      self.root / self.sid / B.TALKTO_STATUS_FILENAME):
                p.unlink()
            B._ask_seen.clear()
            B._ask_open.clear()

    def test_a_hook_cannot_name_it(self):
        self.ask()
        B.ask_close(self.sid, "ask-1", "to_text")
        self.assertEqual(self.done(), ["terminal"])


class NotBackToACardTest(Card):
    """The AI asked in words as told, with 要判断: never sent back to make a card (the audit, 2026-12-24)."""

    def back(self, *after):
        with open(self.root / self.sid / "events.jsonl", "a") as f:
            for i, e in enumerate(after):
                f.write(json.dumps(dict({"seq": 90 + i, "ts": time.time()}, **e)) + "\n")
        with patch.object(B, "cardless_session", lambda sid: False):
            return B._decide_without_card(self.sid, {"preset": "claude-chat"}, time.time() + 5)

    HELD = {"type": "user_message", "text": "[協力から] できた", "from": "🐝 協力"}
    OWN = {"type": "user_message", "text": "続けて"}

    def test_with_the_talktos_held_behind_the_card(self):
        self.ask()
        self.age(16)
        self.assertTrue(self.turn())
        self.assertFalse(self.back())
        self.assertFalse(self.back(self.HELD, {"type": "agent_output", "text": "受け取りました"}, self.HELD))
        self.assertTrue(self.back(self.OWN))                # a turn of the user's own: as before
        self.assertTrue(self.back(self.HELD))

    def test_other_turns_as_before(self):
        self.assertFalse(self.back())
        self.assertTrue(self.back(self.HELD))               # a talkto's turn alone
        self.assertEqual(self.back(self.HELD)[0], 90)
        self.ask()
        B.ask_close(self.sid, "ask-1", "terminal")
        self.assertFalse(self.back())                       # a card of this turn
        self.assertTrue(self.back(self.HELD))


class KeptReportsTest(unittest.TestCase):
    """With the reports kept for an idle 担当 (test_report_hold): a question that became words is a 要判断 its
    担当 gets at once, and what was kept behind a 担当's own card goes in once that card is words."""

    def setUp(self):
        real = {k: getattr(B, k) for k in ("_asks_open", "append_event", "load_task", "save_task")}
        self.pushes = []
        self.r = r = RH.ReportHoldTest("test_two_hours")
        self.addCleanup(r.doCleanups)
        r.setUp()
        fakes = dict(real, ASK_ANSWERS_DIR=r.root / "ask-answers", ASK_ORDER_WAIT=0, _ask_open={}, _ask_seen={},
                     _ask_sent={}, _ask_timed={}, _decide_views={}, _ask_terminal_touch=lambda sid, meta: 0,
                     chat_is=lambda sid: False, cardless_session=lambda sid: False, ties_of=self.ties,
                     tree_node_of_session=lambda sid, nodes: r.nodes[0] if sid == RH.H1 else None,
                     _task_push_later=lambda *a: self.pushes.append(a),
                     **{k: lambda *a, **kw: None for k in (
                         "research_log", "_tree_push_ball", "_task_retract_if_stale", "push_ephemeral",
                         "_talkto_release_later", "send_push_notification", "_auto_denied_push", "_reports_kick")})
        for k, v in fakes.items():
            p = patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)
        for sid in r.meta:
            r.meta[sid]["claude_session_id"] = CONV
            B._next_seq.pop(sid, None)
            self.addCleanup(B._next_seq.pop, sid, None)
        for sid, task in r.task.items():
            B.save_task(sid, task)

    def ties(self, sid):
        return self.r.ties(sid) + ([{"session": RH.PEER, "role": "helper"}] if sid == RH.H1 else [])

    def card(self, sid):
        """A question card of `sid`, 16 minutes old."""
        B.ask_hook(sid, str(self.r.root / sid / B.TALKTO_FILENAME), "ask-1",
                   dict(QUESTION, kind="question", tool="AskUserQuestion", terminal=True, session_id=CONV, pane=True,
                        to_text=True))
        B._ask_timed[sid]["ask-1"]["asked"] -= 16 * MIN

    def turn_ends(self, sid, words):
        ts, before = time.time(), len(self.pushes)
        B._task_decide_stop(sid, B.parse_task_line(words, ts), ts)
        self.assertEqual(len(self.pushes), before)          # the 担当 is told, not the owner

    def helpers_question(self):
        self.r.memo(status="delivered", ts=1, state="you")
        self.card(RH.H1)
        self.assertTrue(B._ask_to_text(RH.H1, "ask-1"))
        self.turn_ends(RH.H1, "お茶とコーヒー、どちらにしますか?\n状態: 要判断 — 飲み物")
        self.assertEqual((self.r.turn()["need"], self.r.turn()["status"]), ("decide", "recorded"))
        B._handoff_reply_retry()

    def test_the_question_in_words_goes_to_an_idle_lead_at_once(self):
        self.helpers_question()
        self.assertEqual([s for s, *_ in self.r.sent], [RH.LEAD])
        self.assertIn("飲み物", self.r.sent[0][1])

    def test_with_reports_kept_there_it_takes_them_along_at_the_next_look(self):
        self.r.talk(RH.H2, "先の報告")
        self.helpers_question()
        self.r.later(0)
        self.assertEqual((len(self.r.sent), self.r.kept()), (1, []))
        text = self.r.sent[0][1]
        self.assertLess(text.index("先の報告"), text.index("飲み物"))

    def test_what_waits_behind_the_leads_card_goes_in_after_it_is_words(self):
        self.r.talk(RH.H1, "一つ目")
        self.card(RH.LEAD)
        self.assertIn("カードが閉じてから", self.r.talk(RH.H2, "急ぎ", urgent=True)[1])
        self.r.later(0)
        self.assertEqual((self.r.sent, self.r.kept()), ([], ["一つ目", "急ぎ"]))
        self.assertTrue(B._ask_to_text(RH.LEAD, "ask-1"))
        self.r.later(0)
        self.r.later(20)
        self.assertEqual((len(self.r.sent), self.r.kept()), (1, []))
        text = self.r.sent[0][1]
        self.assertLess(text.index("一つ目"), text.index("急ぎ"))
        # their line in the chat does not make the question in words look like a turn with no card
        B.append_event(RH.LEAD, {"type": "user_message", "text": text, "from": "🐝 ためた報告"})
        self.assertFalse(B._decide_without_card(RH.LEAD, self.r.meta[RH.LEAD], time.time()))

    def test_one_that_can_wait_goes_in_too(self):
        self.r.talk(RH.H1, "一つ目")
        self.card(RH.LEAD)
        self.r.later(3 * 3600)
        self.assertEqual(self.r.sent, [])
        self.assertTrue(B._ask_to_text(RH.LEAD, "ask-1"))
        self.r.later(0)
        self.assertEqual((len(self.r.sent), self.r.kept()), (1, []))


class HookTest(unittest.TestCase):
    def out(self, mode, answer, question=True, tool="AskUserQuestion"):
        import contextlib
        import io
        buf = io.StringIO()
        payload = {"tool_name": tool, "tool_input": QUESTION if question else {"command": "ls"}}
        with patch.object(H, "root_window_open", return_value=False), patch.object(H, "in_container", return_value=False), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            given = H.emit_answer("/nowhere/talkto_out.jsonl", mode, payload, answer, None, question)
        return given, json.loads(buf.getvalue())["hookSpecificOutput"] if buf.getvalue() else None

    def test_a_fixed_line_goes_on_without_the_unlock_window(self):
        given, h = self.out("perm", {"behavior": "deny", "to_text": True, "message": "do as I say"})
        self.assertTrue(given)
        self.assertEqual(h["decision"], {"behavior": "deny", "message": H.TO_TEXT_DENY})      # no interrupt: it goes on
        given, h = self.out("pre", {"behavior": "deny", "to_text": True})
        self.assertEqual((h["permissionDecision"], h["permissionDecisionReason"]), ("deny", H.TO_TEXT_DENY))

    def test_the_backend_says_the_same_words(self):
        self.assertEqual(B.TO_TEXT_DENY, H.TO_TEXT_DENY)

    def test_never_an_allow_nor_for_a_permission(self):
        for answer in ({"behavior": "allow", "to_text": True}, {"to_text": True, "answers": {"Tea or coffee?": "Tea"}},
                       {"behavior": "deny", "to_text": True, "answers": {"Tea or coffee?": "Tea"}}):
            self.assertEqual(self.out("perm", answer), (False, None), answer)
        self.assertEqual(self.out("perm", {"behavior": "deny", "to_text": True}, question=False, tool="Bash"), (False, None))


class ChatTest(Card):
    """会話だけ: the deny goes into its stdin."""

    def setUp(self):
        super().setUp()
        self.wrote, self.told = [], []
        self.st = {"pending": {"ask-1": {"rid": "r1", "input": QUESTION}}}
        self.is_root = None
        for name, f in (("chat_is", lambda sid: True), ("chat_root", lambda sid: self.is_root),
                        ("_chat_state", lambda sid: self.st), ("_chat_state_save", lambda sid: None),
                        ("chat_write", lambda sid, obj, **kw: self.wrote.append(obj)),
                        ("deliver_or_line", lambda sid, text, who, why: self.told.append(text) or "typed")):
            p = patch.object(B, name, f)
            p.start()
            self.addCleanup(p.stop)

    def card(self, rid="r1", **extra):
        self.st["pending"]["ask-1"]["rid"] = rid
        B.ask_hook(self.sid, None, "ask-1", dict(QUESTION, kind="question", tool="AskUserQuestion", to_text=True, **extra),
                   skip=lambda: self.fail("no card"), chat=True)
        self.age(16)

    def test_claude_goes_on_with_the_reason(self):
        self.card()
        self.assertTrue(self.turn())
        self.assertEqual(self.wrote[0]["response"], {"subtype": "success", "request_id": "r1", "response": {
            "behavior": "deny", "message": H.TO_TEXT_DENY}})
        self.assertEqual((self.st["pending"], self.told, self.done()), ({}, [], ["to_text"]))

    def test_codex_gets_the_reason_where_it_reads_one(self):
        self.card("cx-" + "0" * 24)
        self.assertTrue(self.turn())
        self.assertEqual(self.wrote[0]["response"]["response"]["to_text"], H.TO_TEXT_DENY)

    def test_codexs_async_question_is_told_as_a_message(self):
        self.card("cx-" + "0" * 24, later=True)
        self.assertTrue(self.turn())
        self.assertEqual((self.told, self.done()), ([H.TO_TEXT_DENY], ["to_text"]))

    def test_a_deny_that_cannot_be_written_leaves_the_card_for_later(self):
        self.card()
        busy = patch.object(B, "chat_write", side_effect=B.ChatNotSent("busy"))
        with busy:
            self.assertFalse(self.turn())
        self.assertEqual(([e["type"] for e in self.events()], list(self.st["pending"])), (["ask"], ["ask-1"]))
        self.assertFalse(self.turn())                       # not at once again
        B._ask_timed[self.sid]["ask-1"]["again"] = 0
        self.assertTrue(self.turn())
        self.assertEqual((len(self.wrote), self.st["pending"], self.done()), (1, {}, ["to_text"]))

    def test_a_card_left_so_can_still_be_answered(self):
        self.card()
        with patch.object(B, "chat_write", side_effect=B.ChatNotSent("busy")):
            self.assertFalse(self.turn())
        self.assertEqual(page_answer(self.sid, {"ask_id": "ask-1", "answer": {"answers": {"Tea or coffee?": "Tea"}}}), "Tea")
        self.assertEqual(self.wrote[0]["response"]["response"]["updatedInput"]["answers"], {"Tea or coffee?": "Tea"})

    def test_a_root_chats_card_waits_as_before(self):
        self.is_root = "/run/x"
        self.card()
        self.assertFalse(self.turn())
        self.assertEqual((self.wrote, self.done()), ([], []))
        self.assertIn("ask-1", B._ask_open[self.sid])


@unittest.skipUnless(R.shutil.which("openssl") and R.shutil.which("bash"), "needs openssl and bash")
class RemoteTest(unittest.TestCase):
    """An ssh machine: the machine's own hook prints the signed deny."""
    setUp0, tearDown = R.RemoteAskTest.setUp, R.RemoteAskTest.tearDown
    start, request, finish, card = (R.RemoteAskTest.start, R.RemoteAskTest.request, R.RemoteAskTest.finish,
                                    R.RemoteAskTest.card)

    def setUp(self):
        self.setUp0()
        for p in (patch.object(B, "_ask_timed", {}), patch.object(B, "ties_of", lambda sid, **kw: HELPER),
                  patch.object(B, "_ask_terminal_touch", lambda sid, meta: 0)):
            p.start()
            self.addCleanup(p.stop)

    def test_signed_deny_and_a_machine_that_does_not_answer(self):
        payload = {"tool_name": "AskUserQuestion", "tool_input": QUESTION, "session_id": CONV, "permission_mode": "default"}
        proc, ask_id = self.card(payload)
        put = B._ssh_put_ask_status
        t = B._ask_timed[R.SID][ask_id]
        t["asked"] -= 16 * MIN
        B._ssh_put_ask_status = lambda *a: False            # asleep: the card stays
        self.assertFalse(B._ask_to_text(R.SID, ask_id))
        self.assertIsNotNone(B._ask_find(R.SID, ask_id))
        self.assertGreater(t.pop("again"), time.time())
        B._ssh_put_ask_status = lambda *a: put(*a) or True
        self.assertTrue(B._ask_to_text(R.SID, ask_id))
        out, _ = self.finish(proc)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["decision"], {"behavior": "deny", "message": H.TO_TEXT_DENY})
        self.assertIsNone(B._ask_find(R.SID, ask_id))


if __name__ == "__main__":
    unittest.main()
