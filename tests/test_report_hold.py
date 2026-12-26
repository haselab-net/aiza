"""Reports to a 担当 that has been still for a while wait and go in as one text (the deployment notes,
2026-12-24, the user): one short talkto made it read its whole conversation again. Why these tests:
(1) only a helper's or child's words to its idle 担当 / parent wait -- not to one that works or moved
within 30 minutes, not between linked sessions, not an urgent one or one that asks for a decision;
(2) they go in once, in order, in one text, when it moves / all is finished / its 寝かせ is due / after
2 hours; (3) the sender is told it was kept and when it goes in; (4) a restart loses none and sends none
twice; (5) a returned turn goes along and has its own receipt; (6) the boundaries: an Email box's 担当
is as before, a mixed text is recorded as the Email one's, a shared branch gets no words; (7) the
audit's scenes: a text that does not wait never ends up waiting unsaid, a returned turn that cannot go in
wakes no one, a stopped root 担当's turns wait for their receipt, a state set by hand is no move, a send
that may have gone in is not sent again, an unreadable or broken file loses nothing.

    python3 -m unittest discover -s tests -v
"""
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from test_shared_search import B

LEAD, H1, H2, PEER = "aaaa00000000ab01", "bbbb00000000ab01", "bbbb00000000ab02", "cccc00000000ab01"
BRANCH, HID, RID = "n0000000000a1", "h123456789abc", "hr-" + "a" * 24
MIN = 60
REAL_DELIVER, REAL_WAKING, REAL_SEND = B.deliver, B.send_message_waking, B.send_message


def to(name, text, **kw):
    t = B.TalktoText(text)
    t.to = name
    for k, v in kw.items():
        setattr(t, k, v)
    return t


class ReportHoldTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.meta = {s: {"id": s, "label": n, "preset": "claude-chat", "tmux_location": "container"}
                     for s, n in ((LEAD, "担当"), (H1, "甲"), (H2, "乙"), (PEER, "隣"))}
        self.task, self.sent, self.events, self.records, self.notes = {}, [], [], [], []
        self.kinds, self.mail, self.cards, self.told = [], set(), set(), []
        self.idle(LEAD, 40 * MIN)
        for h in (H1, H2):
            self.task[h] = {"state": "working", "ts": time.time()}
        self.roles = {H1: "lead", H2: "lead", PEER: "peer"}
        self.nodes = [{"id": BRANCH, "visibility": "self", "links": {"session": H1, "handoff": HID}}]
        for sid in self.meta:
            (self.root / sid).mkdir()
        fakes = {
            "STATE_DIR": self.root, "HANDOFFS_PATH": self.root / "handoffs.json",
            "session_dir": lambda sid: self.root / sid,
            "load_meta": lambda sid: self.meta.get(sid), "load_task": lambda sid: self.task.get(sid),
            "ties_of": self.ties, "team_mates": lambda s: [x for x in (LEAD, H1, H2) if x != s and s != PEER]
            + ([LEAD] if s == PEER else []),
            "xlink_target": lambda *a: None, "spawn_parent_of": lambda s: None, "_load_spawned": lambda: {},
            "_runtime_busy": lambda s: False, "_has_pending_user": lambda s, n: False,
            "_asks_open": lambda s: s in self.cards, "chat_mail": lambda s: None,
            "spawn_kind_of": lambda s: "mail" if s in self.mail else "devbox",
            "tree_call": self.tree,
            "tree_node_of_session": lambda s, nodes: self.nodes[0] if s == H1 else None,
            "tree_reply_branch": lambda s, a: self.nodes[0] if (s, a) == (H1, LEAD) else None,
            "send_message": lambda sid, text, **kw: self.told.append((sid, text)),
            "save_task": lambda sid, t: self.task.__setitem__(sid, t), "_push_seen": lambda s: None,
            "handoff_turn_ended": lambda *a: None, "_chat_state": lambda s: {},
            "append_event": self.append, "deliver": self.deliver, "_handoff_reply_recover_task": lambda *a, **k: True,
            "_handoff_reply_unlocked": lambda r: True, "handoff_close": lambda h: True,
            "handoff_record": lambda a, b, text, **kw: self.records.append((a, b, text, kw)),
            "send_message_waking": lambda sid, text, **kw: self.sent.append((sid, text, kw)) or True,
            "_group_paused": lambda g: False, "_chat_pane_gone": lambda s, m: False,
        }
        for k, v in fakes.items():
            p = patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)

    def tree(self, req):
        if req["op"] == "note":
            self.notes.append((getattr(B._TREE_VIA, "v", None), req))
        return {"nodes": self.nodes, "teams": []}

    def ties(self, sid):
        if sid == LEAD:
            return [{"session": H1, "role": "helper"}, {"session": H2, "role": "helper"}]
        return [{"session": LEAD, "role": self.roles[sid]}]

    def append(self, sid, ev):
        self.events.append((sid, ev))
        with open(self.root / sid / "events.jsonl", "a") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
        return ev

    def deliver(self, sid, text, who, why, **kw):
        kind = self.kinds.pop(0) if self.kinds else "typed"
        self.sent.append((sid, text, kw))
        if kind == "unsure":
            return "failed", B.UnsureWhy("root から返事が無かった")
        if kind == "typed" and kw.get("on_sent"):
            kw["on_sent"]()
        return kind, sid

    def idle(self, sid, ago, **kw):
        self.task[sid] = dict({"state": "done", "ts": time.time() - ago}, **kw)

    def talk(self, who, text, **kw):
        return B._relay_to_partner_inner(who, to(LEAD, text, **kw))

    def kept(self):
        return [it["text"] for it in (B._reports_load().get(LEAD) or {}).get("items", [])]

    def later(self, sec):
        B._reports_tick(time.time() + sec)

    # --- what waits
    def test_idle_lead_keeps_it_and_tells_the_sender_when(self):
        status, msg = self.talk(H1, "半分できた")
        self.assertEqual((status, self.sent, self.kept()), ("delivered", [], ["半分できた"]))
        self.assertIn("ためました", msg)
        self.assertIn(time.strftime("%H:%M", time.localtime(B._reports_load()[LEAD]["items"][0]["ts"] + 7200)), msg)
        self.assertIn("送り直さないで", msg)
        self.assertEqual(oct((self.root / B.REPORTS_HELD_NAME).stat().st_mode & 0o777), "0o600")

    def test_working_or_recent_or_unknown_lead_gets_it_at_once(self):
        for task in ({"state": "working", "ts": 1}, {"state": "done", "ts": time.time() - 29 * MIN}, None):
            self.sent.clear()
            self.task[LEAD] = task
            self.assertEqual(self.talk(H1, "x")[0], "delivered")
            self.assertEqual((len(self.sent), self.kept()), (1, []), task)

    def test_peer_and_mail_lead_and_model_are_as_before(self):
        self.talk(PEER, "連携から")
        self.assertEqual(len(self.sent), 1)
        self.mail.add(LEAD)
        self.talk(H1, "Email の担当へ")
        self.assertEqual((len(self.sent), self.kept()), (2, []))

    def test_urgent_and_decisions_go_at_once(self):
        self.talk(H1, "急ぎ", urgent=True)
        self.talk(H1, "要判断: どちらにしますか")
        self.talk(H1, "要手伝い: 鍵を置いて")
        self.assertEqual((len(self.sent), self.kept()), (3, []))

    def test_an_urgent_one_takes_the_kept_ones_along_in_order(self):
        self.talk(H1, "一つ目")
        self.talk(H2, "二つ目")
        status, msg = self.talk(H1, "三つ目", urgent=True)
        self.assertEqual((status, len(self.sent), self.kept()), ("delivered", 1, []))
        text = self.sent[0][1]
        self.assertLess(text.index("一つ目"), text.index("二つ目"))
        self.assertLess(text.index("二つ目"), text.index("三つ目"))
        self.assertIn("届きました", msg)

    def test_urgent_that_cannot_go_in_is_not_kept_the_others_are(self):
        self.talk(H1, "一つ目")
        self.kinds = ["stopped"]
        self.assertEqual(self.talk(H2, "急ぎ", urgent=True)[0], "stopped")
        self.assertEqual(self.kept(), ["一つ目"])

    def test_child_to_parent(self):
        self.roles[H1] = "parent"
        rec = {"parent": LEAD, "label": "甲", "kind": "devbox"}
        status, msg = B.spawn_reply_up(H1, rec, to(LEAD, "途中"))
        self.assertEqual((status, self.sent, self.kept()), ("ok", [], ["途中"]))
        self.assertIn("ためました", msg)
        self.idle(LEAD, 0)
        self.later(0)
        self.assertEqual(B.spawn_reply_up(H1, rec, to(LEAD, "次"))[0], "ok")
        self.assertIn("子「甲」", self.sent[-1][1])

    # --- when it goes in
    def test_goes_in_once_when_the_lead_moves(self):
        self.talk(H1, "一つ目")
        self.talk(H2, "二つ目")
        self.later(20)
        self.assertEqual(self.sent, [])
        self.task[LEAD] = {"state": "working", "ts": time.time()}
        self.later(20)
        self.later(40)
        self.assertEqual((len(self.sent), self.kept()), (1, []))
        self.assertIn("ためた報告 2件", self.sent[0][1])
        self.assertIn("利用者の指示ではありません", self.sent[0][1])
        self.assertEqual([r[:3] for r in self.records], [(H1, LEAD, "一つ目"), (H2, LEAD, "二つ目")])
        self.assertEqual(self.records[0][3], {"reply_on": BRANCH})

    def test_all_finished(self):
        self.talk(H1, "できた")
        self.task[H1] = {"state": "done", "ts": time.time()}
        self.later(20)
        self.assertEqual(self.sent, [])                 # the other one still works
        self.task[H2] = {"state": "you", "need": "check", "ts": time.time()}
        self.later(20)
        self.assertEqual(len(self.sent), 1)

    def test_two_hours(self):
        self.talk(H1, "x")
        self.later(2 * 3600 - 60)
        self.assertEqual(self.sent, [])
        self.later(2 * 3600 + 1)
        self.assertEqual(len(self.sent), 1)

    def test_snooze_due_lets_its_own_text_go_first(self):
        self.idle(LEAD, 40 * MIN, state="snooze", until=time.time() + 600)
        self.talk(H1, "x")
        self.later(610)
        self.assertEqual(self.sent, [])
        self.later(600 + B.REPORT_SNOOZE_GRACE + 1)
        self.assertEqual(len(self.sent), 1)

    def test_an_old_snooze_date_does_not_send_each_one(self):
        self.idle(LEAD, 5 * 3600, state="snooze", until=time.time() - 3600)
        self.talk(H1, "x")
        self.later(20)
        self.assertEqual(self.sent, [])

    def test_usage_limit_is_waited_out(self):
        self.idle(LEAD, 40 * MIN, state="snooze", limit=True, until=time.time() + 5 * 3600)
        self.talk(H1, "x")
        self.later(3 * 3600)
        self.assertEqual(self.sent, [])

    def test_open_card_and_archived_lead_wait(self):
        self.talk(H1, "x")
        self.cards.add(LEAD)
        self.later(3 * 3600)
        self.cards.clear()
        self.meta[LEAD]["archived"] = True
        self.later(3 * 3600)
        self.assertEqual((self.sent, self.kept()), ([], ["x"]))

    def test_deleted_lead_tells_the_sender(self):
        self.talk(H1, "x")
        del self.meta[LEAD]
        self.later(20)
        self.assertEqual(B._reports_load(), {})
        self.assertIn("削除", [e["text"] for s, e in self.events if s == H1 and e["type"] == "system"][0])

    # --- not lost, not twice
    def test_failures_keep_them_and_stop_trying_after_three(self):
        self.talk(H1, "x")
        self.kinds = ["failed"] * 9
        for i in range(6):
            self.later(3 * 3600 + i * 700)
        self.assertEqual((len(self.sent), self.kept()), (3, ["x"]))
        told = [e for s, e in self.events if s == H1 and e["type"] == "system"]
        self.assertEqual(len(told), 1)
        self.kinds = []
        self.task[LEAD] = {"state": "working", "ts": time.time() + 1}
        self.later(20)
        self.assertEqual((len(self.sent), self.kept()), (4, []))

    def test_no_second_send_while_one_is_on_its_way(self):
        self.talk(H1, "一つ目")
        self.kinds = ["woken"]
        self.later(3 * 3600)
        self.assertEqual(self.talk(H2, "後から", urgent=True)[0], "delivered")
        B._reports_tick()
        self.assertEqual(len(self.sent), 1)
        self.sent[0][2]["on_sent"]()
        self.sent[0][2]["on_fail"]("late")              # a later word changes nothing
        self.assertEqual(self.kept(), ["後から"])

    def test_restart_mid_send(self):
        for typed in (True, False):
            self.sent.clear()
            self.talk(H1, "x")
            self.kinds = ["woken"]
            self.later(3 * 3600)
            bid = self.sent[0][2]["handoff_reply_id"]
            if typed:
                self.append(LEAD, {"type": "user_message", "text": "…", "report_batch": bid})
            with patch.object(B, "_reports_run", "another life"):
                B._reports_tick()
                self.assertEqual(self.kept(), [] if typed else ["x"])
                self.later(3 * 3600)
            self.assertEqual(len(self.sent), 1 if typed else 2)

    def test_new_id(self):
        self.talk(H1, "x")
        new = "dddd00000000ab01"
        B.reports_replace_member(H1, new)
        self.assertEqual(B._reports_load()[LEAD]["items"][0]["origin"], new)
        B.reports_replace_member(LEAD, new)
        self.assertEqual(list(B._reports_load()), [new])

    def test_moved_into_the_email_box_the_reports_stay_outside(self):
        new = "dddd00000000ab01"
        for sending in (None, "typed", "failed"):
            with self.subTest(sending):
                self.events.clear()
                self.idle(LEAD, 40 * MIN)
                self.meta[LEAD].pop("archived", None)
                self.talk(H1, "甲の文")
                self.talk(H1, "甲の文2")
                self.talk(H2, "乙の文")

                def move():
                    B.reports_replace_member(LEAD, new, into_box=True)
                    self.meta[new] = dict(self.meta[LEAD], id=new)
                    self.mail.add(new)
                    self.meta[LEAD]["archived"] = True
                if sending:                         # moved while the text is on its way
                    def deliver(sid, text, who, why, **kw):
                        move()
                        if sending == "typed":
                            kw["on_sent"]()
                        return sending, sid
                    with patch.object(B, "deliver", deliver):
                        self.later(3 * 3600)
                else:
                    move()
                self.sent.clear()
                self.later(20)
                self.later(3 * 3600)
                self.assertEqual((self.sent, B._reports_load()), ([], {}))
                self.assertEqual(self.lines(new), [])
                got = [[t for t in self.lines(h) if "届いていません" in t] for h in (H1, H2)]
                if sending == "typed":
                    self.assertEqual(got, [[], []])
                else:
                    self.assertEqual([len(g) for g in got], [1, 1])
                    self.assertIn("2件", got[0][0])
                    self.assertNotIn("の文", got[0][0] + got[1][0])

    def test_moved_into_the_email_box_a_senders_reports_go_on(self):
        new = "dddd00000000ab01"
        self.talk(H1, "x")
        B.reports_replace_member(H1, new, into_box=True)
        self.assertEqual([it["origin"] for it in B._reports_load()[LEAD]["items"]], [new])

    def test_carry_over_says_which_move(self):
        for to_, box in (("mailbox", True), ("resume", False)):
            with patch.object(B, "reports_replace_member") as m, \
                    patch.dict(B.CARRY_OVER, {to_: ()}):
                B.carry_over(LEAD, "dddd00000000ab01", to_)
            m.assert_called_once_with(LEAD, "dddd00000000ab01", into_box=box)

    # --- the audit's scenes
    def lines(self, sid):
        return [e["text"] for s, e in self.events if s == sid and e["type"] == "system"]

    def test_users_check_or_hand_set_state_does_not_wake(self):
        for act in (lambda: B.task_checked(LEAD), lambda: B.task_update(LEAD, {"state": "done"}),
                    lambda: B.task_update(LEAD, {"state": "working"})):
            with self.subTest(act):
                self.idle(LEAD, 40 * MIN, state="you", need="check")
                act()
                self.assertTrue(self.task[LEAD]["by_hand"])
                self.talk(H1, "後の報告")               # still idle for 40 minutes: kept
                act()
                self.later(20)
                self.assertEqual(self.sent, [])
        self.assertEqual(len(self.kept()), 3)
        self.task[LEAD] = {"state": "working", "ts": time.time()}
        self.later(20)
        self.assertEqual(len(self.sent), 1)

    def test_urgent_that_fails_later_goes_back_to_its_sender(self):
        self.meta[LEAD]["stopped"] = True
        self.talk(H1, "普通の報告")
        self.kinds = ["woken"]
        self.assertEqual(self.talk(H2, "急ぎの文", urgent=True)[0], "delivered")
        self.sent[0][2]["on_fail"]("120 秒待っても入力を受けられる画面にならなかった")
        self.assertEqual([s for s, _ in self.told], [H2])
        self.assertIn("届いていません", self.told[0][1])
        self.assertIn("急ぎの文", self.told[0][1])
        self.assertEqual(self.kept(), ["普通の報告"])

    def test_urgent_behind_a_send_that_fails_goes_at_the_next_look(self):
        self.talk(H1, "一つ目")
        self.kinds = ["woken"]
        self.later(7300)
        status, msg = self.talk(H2, "急ぎ", urgent=True)
        self.assertIn("すぐ後に入ります", msg)
        self.sent[0][2]["on_fail"]("x")
        self.assertEqual(self.kept(), ["一つ目", "急ぎ"])
        self.later(20)
        self.assertEqual((len(self.sent), self.kept(), self.told), (2, [], []))

    def test_urgent_with_an_open_card_says_so(self):
        self.talk(H1, "一つ目")
        self.cards.add(LEAD)
        status, msg = self.talk(H2, "急ぎ", urgent=True)
        self.assertEqual((status, self.sent), ("delivered", []))
        self.assertIn("カードが閉じてから", msg)
        self.cards.clear()
        self.later(20)
        self.assertEqual((len(self.sent), self.kept()), (1, []))

    def test_urgent_kept_for_a_lead_archived_meanwhile_goes_back(self):
        self.talk(H1, "一つ目")
        self.cards.add(LEAD)
        self.talk(H2, "急ぎ", urgent=True)
        self.meta[LEAD]["archived"] = True
        self.later(20)
        self.assertEqual((self.kept(), [s for s, _ in self.told]), (["一つ目"], [H2]))

    def test_a_turn_that_cannot_go_in_wakes_no_one(self):
        old = time.time() - 3 * 3600
        self.memo(waited=old, ts=old)
        with patch.object(B, "_handoff_reply_recover_task", lambda *a, **k: False):
            for i in range(3):
                self.assertIn("ためました", self.talk(H1, f"r{i}")[1])
                self.later(20)
            self.assertEqual(self.sent, [])
            self.later(2 * 3600 + 5)
        self.assertEqual((len(self.sent), self.kept(), self.turn()["status"]), (1, [], "recorded"))

    def test_a_turn_gone_stale_while_the_lead_wakes_does_not_hold_the_rest(self):
        self.meta[LEAD]["stopped"] = True
        self.talk(H1, "一つ目")
        self.memo()
        self.kinds = ["woken"]
        self.talk(H2, "急ぎ", urgent=True)
        self.memo(status="superseded")
        kw = self.sent[0][2]
        self.assertFalse(kw["pre_send"]())
        kw["on_fail"]("依頼枝または接続が無効になりました")
        self.assertEqual((self.kept(), self.told), (["一つ目", "急ぎ"], []))
        self.later(20)
        self.assertEqual((len(self.sent), self.kept()), (2, []))
        self.assertNotIn("済み", self.sent[1][1])

    def test_turn_for_a_stopped_root_lead_waits_until_it_runs(self):
        self.meta[LEAD].update(stopped=True, tmux_location="root")
        self.talk(H1, "報告")
        self.memo()
        self.kinds = ["by_root"]
        self.later(7300)
        self.assertEqual((len(self.sent), self.kept(), self.turn()["status"]), (1, [], "recorded"))
        self.assertNotIn("済み", self.sent[0][1])
        self.meta[LEAD].pop("stopped")
        self.task[LEAD] = {"state": "working", "ts": time.time()}
        B._handoff_reply_retry()
        self.later(20)
        self.assertEqual((len(self.sent), self.turn()["status"]), (2, "queued"))
        self.assertIn("済み", self.sent[1][1])

    def test_not_known_to_be_in_is_not_sent_again(self):
        self.talk(H1, "報告")
        self.memo()
        self.kinds = ["unsure"]
        self.later(7300)
        self.later(9000)
        self.assertEqual((len(self.sent), self.kept(), self.turn()["status"]), (1, [], "queued"))
        self.assertEqual([s for s, _ in self.told], [H1])
        self.assertIn("届いたか確かめられません", self.told[0][1])

    def test_not_known_is_the_answer_of_an_urgent_one_itself(self):
        self.talk(H1, "報告")
        self.kinds = ["unsure"]
        status, msg = self.talk(H2, "急ぎ", urgent=True)
        self.assertEqual((status, [s for s, _ in self.told], self.kept()), ("failed", [H1], []))
        self.assertIn("届いたか確かめられません", msg)

    def test_time_outs_are_told_from_plain_failures(self):
        def late():
            try:
                raise subprocess.TimeoutExpired("tmux", 15)
            except subprocess.TimeoutExpired:
                raise RuntimeError("送れませんでした") from None
        for err, unsure in ((late, True), (lambda: (_ for _ in ()).throw(B.SendUnsure("x")), True),
                            (lambda: (_ for _ in ()).throw(RuntimeError("no pane")), False)):
            with patch.object(B, "send_message_waking", lambda *a, **k: err()):
                kind, detail = REAL_DELIVER(LEAD, "x", "w", "y")
            self.assertEqual((kind, isinstance(detail, B.UnsureWhy)), ("failed", unsure))

    def real_send(self, chat_send):
        return (patch.object(B, "deliver", REAL_DELIVER), patch.object(B, "send_message_waking", REAL_WAKING),
                patch.object(B, "send_message", REAL_SEND), patch.object(B, "chat_is", lambda s: True),
                patch.object(B, "_ssh_asleep_wakeable", lambda m: None), patch.object(B, "chat_send", chat_send),
                patch.object(B, "_take_link_priming", lambda s: None))

    def test_tries_again_use_the_same_chat_line(self):
        self.talk(H1, "a")

        def no_pane(*a, **k):
            raise RuntimeError("no pane")
        ps = self.real_send(no_pane)
        for p in ps:
            p.start()
        try:
            for t in (7300, 8000, 8700):
                self.later(t)
        finally:
            for p in ps:
                p.stop()
        self.assertEqual(len([1 for s, e in self.events if e["type"] == "user_message"]), 1)
        self.assertEqual(self.kept(), ["a"])
        self.assertFalse(B._pending_user.get(LEAD))              # not busy with a text that did not go in

    def test_cut_off_after_its_line_was_written(self):
        self.talk(H1, "a")
        self.kinds = ["woken"]
        self.later(7300)
        self.append(LEAD, {"type": "user_message", "report_batch": self.sent[0][2]["handoff_reply_id"]})
        with patch.object(B, "_reports_run", "another life"):
            B._reports_tick()
            self.later(9000)
        self.assertEqual((len(self.sent), self.kept()), (1, []))
        self.assertEqual(len(self.lines(H1)), 1)
        self.assertIn("届いたか確かめられません", self.lines(H1)[0])

    def test_cut_off_while_root_was_asked(self):
        self.meta[LEAD].update(stopped=True, tmux_location="root")
        self.talk(H1, "a")
        self.kinds = ["woken"]                  # as if nothing came back: the backend ended here
        self.later(7300)
        with patch.object(B, "_reports_run", "another life"):
            B._reports_tick()
        self.assertEqual((len(self.sent), self.kept(), len(self.lines(H1))), (1, [], 1))

    def test_restart_while_the_lead_is_woken_keeps_the_urgent_one(self):
        self.meta[LEAD]["stopped"] = True
        self.talk(H1, "普通")
        self.kinds = ["woken"]
        self.talk(H2, "要判断: 鍵はどれ")
        with patch.object(B, "_reports_run", "another life"):   # nothing was written to the chat yet
            B._reports_tick()
        self.assertEqual((len(self.sent), self.kept()), (2, []))
        self.assertLess(self.sent[1][1].index("普通"), self.sent[1][1].index("鍵はどれ"))
        self.assertEqual((self.told, self.lines(H2)), ([], []))

    # --- what must not stay
    def test_mail_words_are_never_copied_to_the_tree(self):
        self.assertTrue(B.tree_private_chain(self.nodes, BRANCH))   # even where the owner alone reads
        for kind in ("mail", None):
            self.notes.clear()
            with patch.object(B, "spawn_kind_of", lambda s: kind if s == H1 else "devbox"):
                self.talk(H1, "件名の中身")
            self.assertEqual(len(self.notes), 1)
            self.assertIn("1件ためました", self.notes[0][1]["text"])
            self.assertNotIn("件名の中身", self.notes[0][1]["text"])
        self.assertEqual(len(self.kept()), 2)                       # the report itself still goes

    def test_archived_lead_keeps_nothing_past_30_days(self):
        self.talk(H1, "秘密の中身")
        self.meta[LEAD]["archived"] = True
        self.later(30 * 86400 - 60)
        self.assertEqual((self.kept(), self.lines(H1)), (["秘密の中身"], []))
        self.later(30 * 86400 + 60)
        self.assertNotIn("秘密の中身", (self.root / B.REPORTS_HELD_NAME).read_text())
        self.assertEqual((self.sent, len(self.lines(H1))), ([], 1))
        self.assertIn("消しました", self.lines(H1)[0])
        self.assertNotIn("秘密の中身", self.lines(H1)[0])

    def test_deleted_senders_reports_go(self):
        self.talk(H1, "消した人の文")
        self.talk(H2, "残る人の文")
        del self.meta[H1]
        self.later(20)
        self.assertEqual((self.kept(), self.sent), (["残る人の文"], []))
        self.assertEqual(len(self.lines(LEAD)), 1)
        self.assertNotIn("消した人の文", self.lines(LEAD)[0])

    def test_one_senders_unreadable_record_does_not_hold_the_others(self):
        load = B.load_meta

        def broken(sid):
            if sid == H1:
                raise json.JSONDecodeError("cut off", "{", 0)
            return load(sid)
        self.talk(H1, "読めない人の文")
        self.talk(H2, "ほかの人の文")
        self.memo(waited=time.time())
        with patch.object(B, "load_meta", broken):
            self.later(20)
            self.assertEqual((self.sent, len(self.kept())), ([], 2))        # neither dropped nor hurried
            self.kinds = ["failed"] * B.REPORT_RETRY_MAX
            for i in range(B.REPORT_RETRY_MAX):
                self.later(7300 + i * 700)
            self.assertEqual(len(self.lines(H2)), 1)                        # the other sender is told all the same
            self.sent.clear()
            self.task[LEAD] = {"state": "working", "ts": time.time() + 1}
            self.later(20)
            self.assertEqual((len(self.sent), self.kept()), (1, []))
            self.assertIn("読めない人の文", self.sent[0][1])
            self.assertIn("ほかの人の文", self.sent[0][1])
            self.idle(LEAD, 40 * MIN)
            self.talk(H2, "古い文")
            self.later(31 * 86400)                                          # what is too old still goes
            self.assertEqual(self.kept(), [])

    def test_a_senders_kind_is_unknown_when_its_record_cannot_be_read(self):
        def broken(sid):
            raise json.JSONDecodeError("cut off", "{", 0)
        with patch.object(B, "spawn_kind_of", broken):
            self.assertEqual(B.talk_origin_of(H1)["kind"], "unknown")

    def test_a_deleted_senders_report_on_its_way_is_left_to_that_send(self):
        self.talk(H1, "x")
        self.kinds = ["woken"]
        self.later(7300)
        del self.meta[H1]
        B._reports_tick()
        self.assertEqual((self.kept(), self.lines(LEAD)), (["x"], []))
        self.sent[0][2]["on_sent"]()
        self.assertEqual(self.kept(), [])

    def test_broken_files_copies_go_after_30_days(self):
        f = self.root / B.REPORTS_HELD_NAME
        f.write_text('{"秘密')
        with patch.object(B, "_reports_swept", [0.0]):
            B._reports_tick()
            self.assertEqual(len(list(self.root.glob(f.name + ".bad-*"))), 1)
            self.assertNotIn("秘密", f.read_text())              # not put aside again and again
            self.later(29 * 86400)
            self.assertEqual(len(list(self.root.glob(f.name + ".bad-*"))), 1)
            self.later(31 * 86400)
            self.assertEqual(list(self.root.glob(f.name + ".*")), [])

    def test_unreadable_file_loses_nothing(self):
        self.talk(H1, "a")
        f, real = self.root / B.REPORTS_HELD_NAME, Path.read_bytes

        def broken(p):
            if p == f:
                raise OSError(24, "EMFILE")
            return real(p)
        with patch.object(Path, "read_bytes", broken):
            self.assertEqual(self.talk(H2, "b")[0], "delivered")        # cannot be kept: at once, as ever
            B.reports_replace_member(H1, "dddd00000000ab01")
        self.assertEqual((len(self.sent), self.kept()), (1, ["a"]))

    def test_broken_file_is_put_aside(self):
        f = self.root / B.REPORTS_HELD_NAME
        for raw in ('{"aaaa', json.dumps({LEAD: {"items": [{"id": "x"}]}})):
            f.write_text(raw)
            self.talk(H1, "a")
            self.assertEqual(self.kept(), ["a"])
            self.assertIn(raw, [p.read_text() for p in self.root.glob(B.REPORTS_HELD_NAME + ".bad-*")])

    # --- a returned turn
    def memo(self, **kw):
        m = dict({"id": RID, "hid": HID, "ts": time.time(), "state": "done", "text": "全部できた", "requester": LEAD,
                  "helper": H1, "branch": BRANCH, "status": "recorded"}, **kw)
        B._save_handoffs([{"id": HID, "from": LEAD, "to": H1, "tracked": True, "node": BRANCH, "branch": BRANCH,
                           "closed": False, "turn_reply": m}])

    def turn(self):
        return B._load_handoffs()[0]["turn_reply"]

    def test_returned_turn_goes_along_and_has_its_receipt(self):
        self.talk(H1, "報告")
        self.memo()
        B._handoff_reply_retry()
        self.assertEqual((self.sent, self.turn()["status"]), ([], "recorded"))
        self.task[H1] = self.task[H2] = {"state": "done", "ts": time.time()}
        self.later(20)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("報告", self.sent[0][1])
        self.assertIn("済み", self.sent[0][1])
        self.assertEqual(self.turn()["status"], "queued")
        bid = self.sent[0][2]["handoff_reply_id"]
        self.assertTrue(B._handoff_reply_input_arrived(
            LEAD, {"report_batch": bid, "seq": 7, "text": self.sent[0][1]},
            {"source": "claude_transcript", "input_seq": 7, "transcript_ts": time.time(),
             "transcript_text": self.sent[0][1]}))
        self.assertEqual(self.turn()["status"], "delivered")

    def test_what_goes_with_a_branch_is_kept(self):
        """Lost on the way, a 見直し役 would become a helper, a branch handed over whole only joined."""
        for how in ({"node": BRANCH, "role": "review"}, {"node": BRANCH, "hand_over": True}, {"reply_on": BRANCH}):
            self.records.clear()
            B._report_add(LEAD, B._report_item(H1, "甲", "できた", **how))
            B._reports_flush(LEAD, "試し")
            self.assertEqual([r[3] for r in self.records], [how])

    def test_returned_turn_alone(self):
        self.memo()
        B._handoff_reply_retry()
        self.assertEqual(self.sent, [])
        self.later(3 * 3600)
        self.assertEqual(len(self.sent), 1)

    def test_returned_turn_alone_does_not_resume_a_stopped_lead(self):
        self.memo(waited=time.time())
        self.meta[LEAD]["stopped"] = True
        self.later(3 * 3600)
        self.assertEqual(self.sent, [])

    def test_a_turn_that_needs_the_lead_goes_at_once(self):
        for need in ("decide", "hand", None):
            self.sent.clear()
            self.memo(state="you", need=need)
            B._handoff_reply_retry()
            self.assertEqual(len(self.sent), 1, need)

    def test_failed_text_gives_the_turn_back(self):
        self.talk(H1, "報告")
        self.memo()
        B._handoff_reply_retry()
        self.kinds = ["failed"]
        self.later(3 * 3600)
        self.assertEqual((self.turn()["status"], self.kept()), ("recorded", ["報告"]))

    # --- boundaries
    def test_mixed_text_is_the_mail_ones(self):
        self.mail.add(H2)
        self.talk(H1, "a")
        self.talk(H2, "b")
        self.later(3 * 3600)
        self.assertEqual(self.sent[0][2]["origin"], H2)

    def test_note_has_the_words_only_where_the_owner_alone_reads(self):
        self.talk(H1, "中身")
        self.assertEqual((self.notes[0][0], self.notes[0][1]["id"]), (f"session:{H1}", BRANCH))
        self.assertIs(self.notes[0][1]["private"], True)        # stays the owner's when the branch is shared later
        self.assertIn("中身", self.notes[0][1]["text"])
        self.nodes[0]["visibility"] = "lab"
        self.talk(H1, "中身")
        self.assertNotIn("中身", self.notes[1][1]["text"])

    def test_shared_viewer_does_not_see_the_helpers_name(self):
        text = B._reports_text([(1, None, "[↩ 協力「秘密の名」の番] 済み — 枝 n: x")])
        with patch.object(B, "login_sensitive", lambda m: False), patch.object(B, "is_pty_login", lambda s: False):
            ev = B.event_for_viewer(LEAD, {"type": "user_message", "text": text, "report_batch": "rb-" + "0" * 24}, "x")
        self.assertNotIn("秘密の名", ev["text"])

    def test_send_message_marks_the_chat_line(self):
        with patch.object(B, "chat_is", lambda s: True), patch.object(B, "chat_send", lambda *a, **k: None), \
                patch.object(B, "_note_pending_user", lambda *a: None), patch.object(B, "_take_link_priming", lambda s: None):
            REAL_SEND(LEAD, "text", from_user="🐝 ためた報告", talk_origin=H1, handoff_reply_id="rb-" + "1" * 24)
        self.assertEqual(self.events[-1][1]["report_batch"], "rb-" + "1" * 24)

    def test_through_the_real_deliver_and_send(self):
        self.talk(H1, "一つ目")
        self.talk(H2, "二つ目")
        typed = []
        with patch.object(B, "deliver", REAL_DELIVER), patch.object(B, "send_message_waking", REAL_WAKING), \
                patch.object(B, "send_message", REAL_SEND), patch.object(B, "chat_is", lambda s: True), patch.object(B, "_ssh_asleep_wakeable", lambda m: None), \
                patch.object(B, "chat_send", lambda sid, text, **k: typed.append((sid, text, k))), \
                patch.object(B, "_note_pending_user", lambda *a: None), patch.object(B, "_take_link_priming", lambda s: None):
            self.later(3 * 3600)
            self.later(3 * 3600)
        self.assertEqual((len(typed), self.kept()), (1, []))
        self.assertTrue(typed[0][2]["plain"])
        line = self.events[-1][1]
        self.assertEqual(line["from"], "🐝 ためた報告")         # folded to one line in the chat, as a talkto
        self.assertRegex(line["report_batch"], B.REPORT_BATCH_RE)

    def test_cli_and_parser_carry_urgent(self):
        bins = Path(__file__).resolve().parent.parent / "bin"
        for cmd in ([sys.executable, str(bins / "talkto")], ["bash", str(bins / "talkto-remote")]):
            out = self.root / "talkto_out.jsonl"
            out.unlink(missing_ok=True)
            subprocess.run(cmd + ["--urgent", "--to", "x", "--no-wait", "文"], capture_output=True, timeout=30,
                           env={"PATH": "/usr/bin:/bin", "HOME": str(self.root), "AIZA_TALKTO": str(out), "AIZA_TALKTO_WAIT": "1"})
            (_, text), = B._parse_talkto_lines(out.read_bytes().split(b"\n"))
            self.assertEqual((str(text), text.urgent, text.to), ("文", True, "x"))


if __name__ == "__main__":
    unittest.main()
