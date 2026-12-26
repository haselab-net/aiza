"""Durable, branch-bound returns of an AI-declared helper turn."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_shared_search import B


ASKER, HELPER = "aaaaaaaaaa01", "bbbbbbbbbb01"
BRANCH, HID = "n0000000000a1", "h123456789abc"


class HandoffTaskReturnTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.saved = {k: getattr(B, k) for k in ("HANDOFFS_PATH", "session_dir", "tree_call",
                      "tree_node_of_session", "append_event", "load_meta", "_tree_push_ball",
                      "tree_reply_branch", "deliver", "handoff_close", "ties_of",
                      "require_unlock_if_outside_sandbox", "_codex_conv_of")}
        B.HANDOFFS_PATH = self.root / "handoffs.json"
        B.session_dir = lambda sid: self.root / sid
        for sid in (ASKER, HELPER):
            (self.root / sid).mkdir()
            (self.root / sid / "meta.json").write_text(json.dumps({"id": sid, "label": sid[-2:]}))
        self.node = {"id": BRANCH, "state": "open", "links": {"session": HELPER, "handoff": HID}}
        def tree(req):
            if req["op"] == "list":
                return {"nodes": [self.node]}
            self.node.update({k: v for k, v in req.items() if k not in ("op", "id")})
            return {"node": self.node}
        B.tree_call = tree
        B.tree_node_of_session = lambda sid, nodes: self.node if sid == HELPER else None
        self.events = []
        B.append_event = lambda sid, ev: self.events.append((sid, dict(ev)))
        B.load_meta = lambda sid: {"id": sid, "label": sid[-2:]}
        B.ties_of = lambda sid: [{"session": ASKER if sid == HELPER else HELPER,
                                  "role": "helper" if sid == HELPER else "lead"}]
        B._tree_push_ball = lambda *a: None
        self.h = {"id": HID, "from": ASKER, "to": HELPER, "tracked": True,
                  "node": BRANCH, "branch": BRANCH, "closed": False}
        B._save_handoffs([self.h])

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(B, k, v)
        self.tmp.cleanup()

    def test_memo_is_bound_and_replay_deduplicates(self):
        B.tree_node_of_session = lambda sid, nodes: self.node if sid == HELPER else None
        memo = B._handoff_reply_for(HELPER, {"state": "you", "need": "check", "text": "確認"}, 123.0)
        self.assertEqual((memo["requester"], memo["helper"], memo["branch"], memo["status"]),
                         (ASKER, HELPER, BRANCH, "recorded"))
        self.assertEqual(self.events[0][0], ASKER)
        self.assertEqual(self.events[0][1]["handoff_reply_id"], memo["id"])
        again = B._handoff_reply_for(HELPER, {"state": "you", "text": "確認"}, 123.0)
        self.assertEqual(again["id"], memo["id"])
        self.assertEqual(len(self.events), 1)
        self.assertIsNone(B._handoff_reply_for("cccccccccc01", {"state": "done"}, 124.0))

    def test_unknown_talkto_route_saves_no_memo_or_recipient_event(self):
        B.ties_of = lambda sid: []
        self.assertIsNone(B._handoff_reply_context(HELPER, {"state": "you", "text": "secret"}, 125.0))
        self.assertIsNone(B._handoff_reply_for(HELPER, {"state": "you", "text": "secret"}, 125.0))
        self.assertNotIn("secret", B.HANDOFFS_PATH.read_text())
        self.assertEqual(self.events, [])

    def test_locked_recipient_keeps_host_pending_but_writes_no_recipient_text(self):
        def locked(_location):
            raise B.UnlockRequired("locked", tier="host")
        B.require_unlock_if_outside_sandbox = locked
        memo = B._handoff_reply_for(HELPER, {"state": "you", "need": "check", "text": "private"}, 126.0)
        self.assertEqual(memo["status"], "recorded")
        self.assertIn("private", B.HANDOFFS_PATH.read_text())
        self.assertEqual(self.events, [])

    def test_new_declaration_cannot_overwrite_undelivered_memo_without_new_input(self):
        old = {"id": "hr-" + "2" * 24, "hid": HID, "state": "you", "requester": ASKER,
               "helper": HELPER, "branch": BRANCH, "ts": 124.0, "status": "recorded"}
        self.h["turn_reply"] = old
        B._save_handoffs([self.h])
        context = B._handoff_reply_context(HELPER, {"state": "done", "text": "new"}, 125.0)
        self.assertTrue(context["blocked"])
        self.assertEqual(B._load_handoffs()[0]["turn_reply"]["id"], old["id"])

    def test_new_input_supersedes_old_memo_and_allows_a_new_declaration(self):
        rid = self._retry_setup({"state": "snooze"})
        B.task_user_turn(HELPER, 789.0)
        self.assertEqual(B._load_handoffs()[0]["turn_reply"]["status"], "recorded")
        B.task_user_turn(HELPER, 790.0)
        memo = B._load_handoffs()[0]["turn_reply"]
        self.assertEqual((memo["status"], memo["superseded_ts"]), ("superseded", 790.0))
        B.deliver = lambda *a, **kw: self.fail("stale memo delivered")
        B._handoff_reply_retry()
        self.assertEqual(self.events, [])
        self.assertFalse(B._handoff_reply_pre_send(HID, rid, HELPER, ASKER, BRANCH))
        decl = {"state": "you", "need": "decide", "text": "new"}
        self.assertIsNone(B._handoff_reply_for(HELPER, decl, 789.0))
        self.assertNotEqual(B._handoff_reply_for(HELPER, decl, 791.0)["id"], rid)

    def test_unrelated_input_allows_next_stop_on_the_same_handoff(self):
        old_rid = self._retry_setup({"state": "snooze"})
        B.handoff_record("cccccccccc01", HELPER, "unrelated", ts=790.0)
        entry = {"type": "user", "timestamp": "1970-01-01T00:13:10.000Z",
                 "message": {"content": "unrelated"}}
        B._split_assistant_text_events(json.dumps(entry).encode() + b"\n", HELPER)
        self.assertEqual(B._load_handoffs()[0]["turn_reply"]["status"], "superseded")

        B._task_decide_stop(HELPER, {"state": "you", "need": "decide", "text": "next"}, 791.0, push=False)
        handoffs = B._load_handoffs()
        memo = handoffs[0]["turn_reply"]
        self.assertEqual((memo["hid"], memo["branch"], memo["requester"], memo["ts"]),
                         (HID, BRANCH, ASKER, 791.0))
        self.assertEqual(memo["status"], "recorded")
        self.assertNotEqual(memo["id"], old_rid)
        self.assertEqual(B.load_task(HELPER)["handoff_reply"], memo["id"])
        self.assertNotIn("turn_reply", handoffs[1])

    def test_retry_respects_failed_task_recovery_without_new_input(self):
        self._retry_setup()
        B.save_task(HELPER, {"state": "you", "ts": 790.0, "by_hand": True})
        B.deliver = lambda *a, **kw: self.fail("memo delivered without task recovery")
        B._handoff_reply_retry()
        self.assertEqual(self.events, [])
        self.assertEqual(B._load_handoffs()[0]["turn_reply"]["status"], "recorded")

    def test_input_during_prompt_wait_cancels_delivery_without_notification(self):
        rid = self._retry_setup({"attempted_ts": 789.5}, status="sending")
        sent = []
        def wait(_sid):
            B.task_user_turn(HELPER, 790.0)
            return True
        old_wait, old_send = B._wait_prompt, B.send_message
        self.addCleanup(lambda: (setattr(B, "_wait_prompt", old_wait), setattr(B, "send_message", old_send)))
        B._wait_prompt = wait
        B.send_message = lambda *a, **kw: sent.append(a)
        with patch.object(B, "log") as log:
            ok = B._send_when_ready_unlocked(
                ASKER, "state", "who", handoff_reply_id=rid,
                pre_send=lambda: B._handoff_reply_pre_send(HID, rid, HELPER, ASKER, BRANCH),
                on_fail=lambda why: B._handoff_reply_mark(HID, rid, why))
        log.assert_any_call(f"handoff reply {rid}: superseded_ts=790.0 attempted_ts=789.5 queued_ts=None")
        self.assertFalse(ok)
        self.assertEqual((sent, self.events), ([], []))
        self.assertEqual(B._load_handoffs()[0]["turn_reply"]["status"], "superseded")
        self.assertFalse(B._handoff_reply_mark(HID, rid, "delivered", receipt={"input_seq": 1}))

    def test_delivery_ack_closes_done_once(self):
        memo = {"id": "hr-" + "a" * 24, "state": "done", "branch": BRANCH}
        self.h["turn_reply"] = memo
        B._save_handoffs([self.h])
        closed = []
        B.handoff_close = lambda hid: closed.append(hid) or True
        self.assertTrue(B._handoff_reply_mark(HID, memo["id"], "delivered"))
        self.assertTrue(B._handoff_reply_mark(HID, memo["id"], "delivered"))
        self.assertEqual(closed, [HID])
        self.assertEqual(self.node["state"], "done")

    def test_a_joined_ones_done_is_returned_and_closes_no_branch(self):
        """決まり 5・6 (2026-12-24): on a branch its 担当 (the asker) holds, the helper's 済み goes back as a report."""
        self.node["links"] = {"session": ASKER}
        self.node["joined"] = [{"owner": B.getpass.getuser(), "session": HELPER, "role": "helper", "ts": 1.0, "handoff": HID}]
        B.tree_node_of_session = lambda sid, nodes: self.node if sid == ASKER else None
        B.tree_reply_branch = self.saved["tree_reply_branch"]
        B.handoff_close = self.saved["handoff_close"]
        memo = B._handoff_reply_for(HELPER, {"state": "done", "text": "できた"}, 125.0)
        self.assertEqual((memo["requester"], memo["branch"], memo["report"]), (ASKER, BRANCH, True))
        self.node["joined"][0]["done_ts"] = 126.0           # its state came to the tree first: still sent
        self.assertTrue(B._handoff_reply_pre_send(HID, memo["id"], HELPER, ASKER, BRANCH))
        self.assertTrue(B._handoff_reply_mark(HID, memo["id"], "delivered"))
        self.assertEqual(self.node["state"], "open")
        h = B._load_handoffs()[0]
        self.assertTrue(h["closed"] and h["turn_reply"]["branch_closed"])

    def test_a_talkto_before_the_end_never_takes_the_turn_away(self):
        """A 済み after a talkto of the last minutes (「始めます」 as well as the report itself) is told in one fixed
        line; anything else as ever, whatever the words of that talkto."""
        def sent(ts, text, node=BRANCH, to=ASKER):
            return {"type": "talkto_sent", "to_ids": [to], "node": node, "text": text, "ts": ts}
        done, words = {"state": "done", "text": "直した"}, "済み — 枝 " + BRANCH + ": "
        short = words + "本文は先の talkto のとおり"
        for decl, ev, want in (
                (done, sent(609.0, "了解、始めます"), short), (done, sent(780.0, "全部終わりました"), short),
                (done, sent(780.0, "x", to="cccccccccc01"), words + "直した"),
                (done, sent(780.0, "x", node="n0000000000b2"), words + "直した"),
                (done, sent(789.0 - B.HANDOFF_SAID_WITHIN - 1, "x"), words + "直した"),
                ({"state": "you", "need": "decide", "text": "どちらの色"}, sent(780.0, "要判断はありません。続けます"),
                 "要判断 — 枝 " + BRANCH + ": どちらの色"),
                ({"state": "you", "need": "hand", "text": "鍵を"}, sent(780.0, "要手伝い: 鍵を"), "要手伝い — 枝 " + BRANCH + ": 鍵を"),
                ({"state": "snooze", "text": "待つ"}, sent(780.0, "待ちます"), "寝かせ — 枝 " + BRANCH + ": 待つ")):
            with self.subTest(decl=decl, ev=ev), patch.object(B, "events_page", lambda sid, **kw: ([ev], False)):
                self.events.clear()
                self.h.pop("turn_reply", None)
                self.h["closed"], self.node["state"] = False, "open"
                B._save_handoffs([self.h])
                (self.root / HELPER / "task.json").unlink(missing_ok=True)
                got = []
                B.deliver = lambda sid, text, *a, **kw: got.append(text) or ("typed", sid)
                B._task_decide_stop(HELPER, decl, 789.0, push=False)
                self.assertEqual(B._load_handoffs()[0]["turn_reply"]["status"], "recorded")
                B._handoff_reply_retry()
                self.assertEqual(len(got), 1)
                self.assertTrue(got[0].endswith("] " + want), got[0])
                self.assertEqual(B.load_task(HELPER)["text"], decl["text"])         # its own line stays its own
                if want == short:
                    self.assertNotIn("直した", json.dumps(self.events, ensure_ascii=False))

    def test_a_turn_naming_its_branch_is_returned_from_there(self):
        """「枝 <ID>」 of a branch it holds while it is on another: that one's asker is told."""
        other = {"id": "n0000000000b2", "state": "open", "links": {"session": HELPER}, "linked_ts": 5}
        self.node["owner"] = other["owner"] = B.getpass.getuser()
        nodes = [self.node, other]
        B.tree_call = lambda req: {"nodes": nodes, "teams": []}
        B.tree_node_of_session = lambda sid, nodes: other if sid == HELPER else None
        B.tree_reply_branch = lambda *a: None
        got = []
        B.deliver = lambda sid, text, *a, **kw: got.append(text) or ("typed", sid)
        with patch.object(B, "events_page", lambda sid, **kw: ([], False)):
            B._task_decide_stop(HELPER, {"state": "done", "text": "直した", "node": BRANCH}, 789.0, push=False)
            B._handoff_reply_retry()
        self.assertEqual(len(got), 1)
        self.assertIn("直した", got[0])

    def test_queued_is_not_delivery_or_close(self):
        memo = {"id": "hr-" + "c" * 24, "state": "done", "branch": BRANCH}
        self.h["turn_reply"] = memo
        B._save_handoffs([self.h])
        closed = []
        B.handoff_close = lambda hid: closed.append(hid) or True
        B._handoff_reply_mark(HID, memo["id"], "queued")
        self.assertEqual(B._load_handoffs()[0]["turn_reply"]["status"], "queued")
        self.assertEqual(closed, [])
        self.assertEqual(self.node["state"], "open")

    def test_retry_uses_current_safe_origin_and_talkto_sender(self):
        memo = {"id": "hr-" + "f" * 24, "hid": HID, "state": "you", "need": "hand",
                "requester": ASKER, "helper": HELPER, "branch": BRANCH, "ts": 789.0,
                "text": "鍵を確認", "status": "recorded"}
        B._save_handoffs([dict(self.h, turn_reply=memo)])
        B.tree_reply_branch = lambda sid, asker: self.node if (sid, asker) == (HELPER, ASKER) else None
        sent = []
        def deliver(sid, text, from_user, why, **kw):
            sent.append((sid, text, from_user, why, kw))
            kw["on_sent"]()
            return "typed", sid
        B.deliver = deliver
        B._handoff_reply_retry()
        self.assertEqual(len(sent), 1)
        sid, text, who, _, kw = sent[0]
        self.assertEqual(sid, ASKER)
        self.assertIn("要手伝い", text)
        self.assertIn(B._label_for(ASKER, HELPER), text)
        self.assertEqual(kw["origin"], HELPER)
        self.assertEqual(kw["handoff_reply_id"], memo["id"])
        self.assertIn("担当", who)
        self.assertEqual((B.load_task(HELPER) or {}).get("handoff_reply"), memo["id"])

    def test_async_retry_is_not_started_twice_before_ack(self):
        rid = "hr-" + "6" * 24
        memo = {"id": rid, "hid": HID, "state": "you", "requester": ASKER, "helper": HELPER,
                "branch": BRANCH, "ts": 789.0, "text": "確認", "status": "recorded"}
        B._save_handoffs([dict(self.h, turn_reply=memo)])
        B.tree_reply_branch = lambda sid, asker: self.node if (sid, asker) == (HELPER, ASKER) else None
        sent = []
        B.deliver = lambda *a, **kw: sent.append(kw) or ("woken", ASKER)
        B._handoff_reply_retry()
        B._handoff_reply_retry()
        self.assertEqual(len(sent), 1)
        self.assertEqual(B._load_handoffs()[0]["turn_reply"]["status"], "sending")

    def test_async_callbacks_are_bound_to_their_own_handoff(self):
        asker2, helper2, branch2, hid2 = "cccccccccc01", "dddddddddd01", "n0000000000b2", "h223456789abc"
        (self.root / asker2).mkdir()
        (self.root / helper2).mkdir()
        node2 = {"id": branch2, "state": "open", "links": {"session": helper2, "handoff": hid2}}
        memo1 = {"id": "hr-" + "7" * 24, "hid": HID, "state": "you", "requester": ASKER,
                 "helper": HELPER, "branch": BRANCH, "ts": 800.0, "status": "recorded"}
        memo2 = {"id": "hr-" + "8" * 24, "hid": hid2, "state": "you", "requester": asker2,
                 "helper": helper2, "branch": branch2, "ts": 801.0, "status": "recorded"}
        B._save_handoffs([dict(self.h, turn_reply=memo1),
                          {"id": hid2, "from": asker2, "to": helper2, "tracked": True,
                           "node": branch2, "branch": branch2, "closed": False, "turn_reply": memo2}])
        nodes = {HELPER: self.node, helper2: node2}
        B.tree_reply_branch = lambda sid, asker: nodes.get(sid) if nodes.get(sid, {}).get("links", {}).get("handoff") in (HID, hid2) else None
        B.ties_of = lambda sid: [{"session": (ASKER if sid == HELPER else HELPER) if sid in (ASKER, HELPER)
                                  else (asker2 if sid == helper2 else helper2), "role": "helper"}]
        callbacks = []
        B.deliver = lambda *a, **kw: callbacks.append(kw["on_fail"]) or ("woken", a[0])
        B._handoff_reply_retry()
        self.assertEqual(len(callbacks), 2)
        callbacks[1]("test failure")
        rows = {h["id"]: h["turn_reply"] for h in B._load_handoffs()}
        self.assertEqual(rows[hid2]["status"], "recorded")
        self.assertEqual(rows[HID]["status"], "sending")

    def test_pre_send_rechecks_branch_and_tie_and_stops_cancelled_delivery(self):
        rid = "hr-" + "4" * 24
        self.h["turn_reply"] = {"id": rid, "hid": HID, "state": "you", "requester": ASKER,
                                "helper": HELPER, "branch": BRANCH, "ts": 1, "status": "sending"}
        B._save_handoffs([self.h])
        B.tree_reply_branch = lambda sid, asker: self.node if (sid, asker) == (HELPER, ASKER) else None
        self.assertTrue(B._handoff_reply_pre_send(HID, rid, HELPER, ASKER, BRANCH))
        B.ties_of = lambda sid: []
        self.assertFalse(B._handoff_reply_pre_send(HID, rid, HELPER, ASKER, BRANCH))
        B.ties_of = lambda sid: [{"session": ASKER if sid == HELPER else HELPER, "role": "helper"}]
        sent, failed = [], []
        old_wait, old_send = B._wait_prompt, B.send_message
        B._wait_prompt = lambda sid: True
        B.send_message = lambda *a, **kw: sent.append(a)
        self.addCleanup(lambda: (setattr(B, "_wait_prompt", old_wait), setattr(B, "send_message", old_send)))
        ok = B._send_when_ready_unlocked(ASKER, "state", "who", on_fail=failed.append,
                                         pre_send=lambda: False)
        self.assertFalse(ok)
        self.assertEqual(sent, [])
        self.assertTrue(failed)

    def test_message_uses_declared_need_and_state(self):
        common = {"from_label": "協力", "requester": ASKER, "helper": HELPER,
                  "branch": BRANCH, "text": "内容"}
        for need, word in (("check", "要確認"), ("decide", "要判断"), ("hand", "要手伝い")):
            self.assertIn(f"] {word} —", B._handoff_reply_text(dict(common, state="you", need=need)))
        self.assertIn("] 済み —", B._handoff_reply_text(dict(common, state="done")))
        self.assertIn("] 寝かせ ", B._handoff_reply_text(dict(common, state="snooze", until=2000000000)))

    def test_shared_view_redacts_sender_label_and_talk_origin(self):
        event = {"type": "handoff_reply", "handoff_reply_id": "hr-" + "1" * 24,
                 "from_label": "private title", "talk_origin": {"session": HELPER}}
        view = B.event_for_viewer(ASKER, event, "shared-viewer")
        self.assertNotIn("from_label", view)
        self.assertNotIn("talk_origin", view)
        message = {"type": "user_message", "handoff_reply_id": event["handoff_reply_id"],
                   "text": "[↩ 協力「private title」の番] 要確認 — task"}
        view = B.event_for_viewer(ASKER, message, "shared-viewer")
        self.assertNotIn("private title", view["text"])

    def test_receipt_requires_current_codex_thread_and_trusted_input_match(self):
        rid = "hr-" + "5" * 24
        memo = {"id": rid, "hid": HID, "state": "done", "requester": ASKER, "helper": HELPER,
                "branch": BRANCH, "ts": 1, "status": "queued"}
        self.h["turn_reply"] = memo
        B._save_handoffs([self.h])
        event = {"handoff_reply_id": rid, "seq": 42, "text": "state"}
        B._codex_conv_of = lambda sid: "thread-current"
        self.assertFalse(B._handoff_reply_input_arrived(
            ASKER, event, {"source": "codex_rollout", "thread": "thread-old", "event_id": "thread-old:1",
                          "rollout_text": "state"}))
        self.assertEqual(B._load_handoffs()[0]["turn_reply"]["status"], "queued")
        self.assertFalse(B._handoff_reply_input_arrived(
            ASKER, event, {"source": "recipient_event_log", "thread": "thread-current",
                          "event_id": "thread-current:1", "rollout_text": "state"}))
        self.assertEqual(B._load_handoffs()[0]["turn_reply"]["status"], "queued")
        self.assertTrue(B._handoff_reply_input_arrived(
            ASKER, event, {"source": "codex_rollout", "thread": "thread-current", "event_id": "thread-current:1",
                          "rollout_text": "state"}))
        receipt = B._load_handoffs()[0]["turn_reply"]["input_receipt"]
        self.assertEqual((receipt["source"], receipt["event_id"], receipt["input_seq"]),
                         ("codex_rollout", "thread-current:1", 42))

    def test_codex_pending_fallback_is_not_a_receipt_candidate(self):
        pending = {"type": "user_message", "seq": 90, "text": "exact request",
                   "handoff_reply_id": "hr-" + "9" * 24}
        self.assertIsNone(B._codex_handoff_receipt_candidate(None, "different rollout text"))
        self.assertIsNone(B._codex_handoff_receipt_candidate(pending, "different rollout text"))
        self.assertIs(B._codex_handoff_receipt_candidate(pending, "exact request"), pending)

    def test_helper_completion_ball_waits_for_receipt(self):
        rid = "hr-" + "b" * 24
        self.h["turn_reply"] = {"id": rid, "state": "done", "requester": ASKER, "helper": HELPER,
                                "branch": BRANCH, "hid": HID, "ts": 1, "text": "完了"}
        B._save_handoffs([self.h])
        ball = B.tree_ball_of({"state": "done", "text": "完了", "handoff_reply": rid})
        self.assertEqual(ball["kind"], "ai")

    def test_helper_you_ball_is_the_requesters_person_turn(self):
        rid = "hr-" + "3" * 24
        self.h["turn_reply"] = {"id": rid, "state": "you", "requester": ASKER, "helper": HELPER,
                                "branch": BRANCH, "hid": HID, "ts": 1, "need": "hand"}
        B._save_handoffs([self.h])
        ball = B.tree_ball_of({"state": "you", "text": "鍵", "handoff_reply": rid})
        self.assertEqual((ball["kind"], ball["who"], ball["need"]), ("person", B.getpass.getuser(), "hand"))

    def test_recovery_restores_marker_from_pending_memo(self):
        rid = "hr-" + "e" * 24
        memo = {"id": rid, "state": "you", "requester": ASKER, "helper": HELPER,
                "branch": BRANCH, "hid": HID, "ts": 789.0, "text": "確認", "need": "check"}
        B._save_handoffs([dict(self.h, turn_reply=memo)])
        self.assertTrue(B._handoff_reply_recover_task(dict(self.h, turn_reply=memo), memo))
        task = B.load_task(HELPER)
        self.assertEqual((task["handoff_reply"], task["state"], task["need"]), (rid, "you", "check"))

    def test_declared_helper_turn_is_saved_but_not_pushed_to_user(self):
        names = ("_auto_denied_push", "_task_quietly_gone", "_handoff_reply_context",
                 "_handoff_reply_for", "handoff_turn_ended", "_task_push_later", "_decide_without_card")
        saved = {name: getattr(B, name) for name in names}
        self.addCleanup(lambda: [setattr(B, name, value) for name, value in saved.items()])
        pushes = []
        B._auto_denied_push = lambda *a: None
        B._task_quietly_gone = lambda *a: False
        context = {"id": "hr-" + "d" * 24, "hid": HID, "branch": BRANCH,
                   "requester": ASKER, "helper": HELPER, "ts": 456.0}
        B._handoff_reply_context = lambda *a: context
        B._handoff_reply_for = lambda *a: {"id": context["id"]}
        B.handoff_turn_ended = lambda *a: None
        B._task_push_later = lambda *a: pushes.append(a)
        B._decide_without_card = lambda *a: self.fail("helper turn must not get the user's card correction")
        B._task_decide_stop(HELPER, {"state": "you", "need": "check", "text": "確認"}, 456.0)
        self.assertEqual((B.load_task(HELPER) or {}).get("handoff_reply"), context["id"])
        self.assertEqual(pushes, [])

    def test_tree_and_memo_are_touched_outside_the_task_lock(self):
        names = ("_auto_denied_push", "_task_quietly_gone", "_handoff_reply_context",
                 "_handoff_reply_for", "handoff_turn_ended", "_task_push_later")
        saved = {name: getattr(B, name) for name in names}
        self.addCleanup(lambda: [setattr(B, name, value) for name, value in saved.items()])
        held = []
        B._auto_denied_push = lambda *a: None
        B._task_quietly_gone = lambda *a: False
        B._task_push_later = lambda *a: None
        B.handoff_turn_ended = lambda *a: None
        context = {"id": "hr-" + "d" * 24, "hid": HID, "branch": BRANCH, "requester": ASKER, "helper": HELPER, "ts": 457.0}
        B._handoff_reply_context = lambda *a: held.append(("context", B._task_lock.locked())) or context
        B._handoff_reply_for = lambda *a: held.append(("memo", B._task_lock.locked())) or {"id": context["id"]}
        B._task_decide_stop(HELPER, {"state": "you", "need": "check", "text": "確認"}, 457.0)
        self.assertEqual(held, [("context", False), ("memo", False)])
        self.assertEqual((B.load_task(HELPER) or {}).get("handoff_reply"), context["id"])

    def test_a_newer_state_is_not_overwritten_but_the_memo_stays(self):
        names = ("_auto_denied_push", "_task_quietly_gone", "_handoff_reply_context", "_handoff_reply_for",
                 "handoff_turn_ended", "_task_push_later")
        saved = {name: getattr(B, name) for name in names}
        self.addCleanup(lambda: [setattr(B, name, value) for name, value in saved.items()])
        B._auto_denied_push = lambda *a: None
        B._task_quietly_gone = lambda *a: False
        B._task_push_later = lambda *a: None
        B.handoff_turn_ended = lambda *a: None
        context = {"id": "hr-" + "e" * 24, "hid": HID, "branch": BRANCH, "requester": ASKER, "helper": HELPER, "ts": 500.0}
        B._handoff_reply_context = lambda *a: context

        def memo_then_newer(*a):
            B.save_task(HELPER, {"state": "working", "ts": 600.0, "text": ""})     # a newer turn began meanwhile
            return {"id": context["id"]}
        B._handoff_reply_for = memo_then_newer
        B._task_decide_stop(HELPER, {"state": "you", "text": "x"}, 500.0)
        self.assertEqual(B.load_task(HELPER)["state"], "working")

    def _retry_setup(self, memo_extra=None, status="recorded"):
        rid = "hr-" + "1" * 23 + "a"
        memo = {"id": rid, "hid": HID, "state": "you", "requester": ASKER, "helper": HELPER,
                "branch": BRANCH, "ts": 789.0, "text": "秘密の中身", "status": status}
        memo.update(memo_extra or {})
        B._save_handoffs([dict(self.h, turn_reply=memo)])
        B.tree_reply_branch = lambda sid, asker: self.node if (sid, asker) == (HELPER, ASKER) else None
        return rid

    def test_snooze_queued_once_even_when_receipt_is_missing(self):
        self._retry_setup({"state": "snooze", "until": 9999.0})
        calls = []
        def deliver(*args, **kw):
            calls.append(kw)
            kw["on_sent"]()
            return "typed", ASKER
        B.deliver = deliver
        for t in (1000, 1091, 1182, 1273, 1301, 1600):
            with patch.object(B.time, "time", return_value=t):
                B._handoff_reply_retry()
        self.assertEqual(len(calls), 1)
        memo = B._load_handoffs()[0]["turn_reply"]
        self.assertEqual((memo["status"], memo["attempts"]), ("gave_up", 1))
        self.assertEqual(self.node["state"], "open")
        notes = [e["text"] for sid,e in self.events if sid == ASKER and e["type"] == "system"]
        self.assertEqual(len(notes), 1)
        self.assertNotIn("秘密の中身", notes[0])
        self.assertIn("受領", notes[0])

    def test_late_failure_cannot_rearm_queued_return(self):
        rid = self._retry_setup()
        calls = []
        B.deliver = lambda *a, **kw: calls.append(kw) or ("woken", ASKER)
        B._handoff_reply_retry()
        calls[0]["on_sent"]()
        calls[0]["on_fail"]("late")
        B._handoff_reply_retry()
        self.assertEqual(len(calls), 1)
        self.assertEqual(B._load_handoffs()[0]["turn_reply"]["status"], "queued")
        self.assertTrue(B._handoff_reply_input_arrived(ASKER,
            {"handoff_reply_id": rid, "seq": 7, "text": "test"},
            {"source": "claude_transcript", "input_seq": 7, "transcript_ts": 1234,
             "transcript_text": "test"}))
        B._handoff_reply_retry()
        self.assertEqual(len(calls), 1)

    def test_interrupted_send_does_not_replay_after_restart(self):
        self._retry_setup({"attempted_ts": 1, "attempts": 1}, status="sending")
        B.deliver = lambda *a, **kw: self.fail("ambiguous attempt was replayed")
        B._handoff_reply_retry()
        self.assertEqual(B._load_handoffs()[0]["turn_reply"]["status"], "gave_up")

    def test_failed_before_input_still_retries(self):
        self._retry_setup()
        calls = []
        def deliver(*args, **kw):
            calls.append(kw)
            if len(calls) == 1:
                return "stopped", ASKER
            kw["on_sent"]()
            return "typed", ASKER
        B.deliver = deliver
        for _ in range(4):
            B._handoff_reply_retry()
        self.assertEqual(len(calls), 2)
        self.assertEqual(B._load_handoffs()[0]["turn_reply"]["status"], "queued")

    def test_a_memo_is_sent_at_most_three_times_then_given_up_once(self):
        rid = self._retry_setup()
        calls = []
        B.deliver = lambda *a, **kw: calls.append(kw) or ("woken", ASKER)
        for _ in range(6):
            memo = B._load_handoffs()[0]["turn_reply"]
            if memo["status"] == "sending":                       # the lease / ack has not come: as time passes
                memo["status"], memo["attempted_ts"] = "recorded", 0
                B._save_handoffs([dict(self.h, turn_reply=memo)])
            B._handoff_reply_retry()
        memo = B._load_handoffs()[0]["turn_reply"]
        self.assertEqual((len(calls), memo["attempts"], memo["status"]), (3, 3, "gave_up"))
        notes = [e for sid, e in self.events if e.get("type") == "system" and sid == ASKER]
        self.assertEqual(len(notes), 1)
        self.assertNotIn("秘密の中身", notes[0]["text"])
        self.assertIn(BRANCH, notes[0]["text"])
        # a given-up memo stays so, and does not block the helper's next declaration
        B._handoff_reply_mark(HID, rid, "later failure")
        self.assertEqual(B._load_handoffs()[0]["turn_reply"]["status"], "gave_up")
        ctx = B._handoff_reply_context(HELPER, {"state": "you", "text": "next"}, 900.0)
        self.assertFalse(ctx.get("blocked"))

    def test_by_root_waits_for_the_receipt_like_queued(self):
        rid = self._retry_setup()
        B.deliver = lambda *a, **kw: ("by_root", ASKER)
        B._handoff_reply_retry()
        memo = B._load_handoffs()[0]["turn_reply"]
        self.assertEqual(memo["status"], "queued")
        self.assertNotIn("last_error", memo)

    def test_a_stopped_asker_is_not_tried_and_costs_no_attempt(self):
        self._retry_setup()
        B.load_meta = lambda sid: {"id": sid, "label": sid[-2:], **({"stopped": True} if sid == ASKER else {})}
        calls = []
        B.deliver = lambda *a, **kw: calls.append(kw) or ("typed", ASKER)
        B._handoff_reply_retry()
        self.assertEqual(calls, [])
        self.assertEqual(B._load_handoffs()[0]["turn_reply"].get("attempts"), None)

    def test_a_day_of_a_stopped_asker_gets_one_contentless_line(self):
        self._retry_setup(memo_extra={"recorded_ts": B.time.time() - 25 * 3600})
        B.load_meta = lambda sid: {"id": sid, "label": sid[-2:], **({"stopped": True} if sid == ASKER else {})}
        calls = []
        B.deliver = lambda *a, **kw: calls.append(kw) or ("typed", ASKER)
        B._handoff_reply_retry()
        B._handoff_reply_retry()
        notes = [e for sid, e in self.events if sid == ASKER and e.get("type") == "system"]
        self.assertEqual((calls, len(notes)), ([], 1))
        self.assertIn(BRANCH, notes[0]["text"])
        self.assertNotIn("秘密の中身", notes[0]["text"])

    def test_a_stopped_asker_under_a_day_gets_no_line(self):
        self._retry_setup(memo_extra={"recorded_ts": B.time.time() - 3600})
        B.load_meta = lambda sid: {"id": sid, "label": sid[-2:], **({"stopped": True} if sid == ASKER else {})}
        B._handoff_reply_retry()
        self.assertEqual([e for sid, e in self.events if e.get("type") == "system"], [])


if __name__ == "__main__":
    unittest.main()
