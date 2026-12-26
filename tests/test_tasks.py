"""The to-do list (the deployment notes, 2026-11-07): Claude's 「状態:」 line read from
the Stop hook's input; only what needs the user pushes; a session archived
right after its Stop stays quiet; 寝かせ comes back when its date comes.

    python3 -m unittest discover -s tests -v
"""
import datetime
import json
import tempfile
import time
import unittest
from pathlib import Path

from test_shared_search import B


def ts(y, mo, d, h=0, mi=0):
    return datetime.datetime(y, mo, d, h, mi).timestamp()


class ParseTest(unittest.TestCase):
    NOW = ts(2026, 11, 7, 15, 0)

    def p(self, text):
        return B.parse_task_line(text, self.NOW)

    def test_states(self):
        self.assertEqual(self.p("本文\n\n状態: 要判断 — 返信案AかBか"), {"state": "you", "need": "decide", "text": "返信案AかBか"})
        self.assertEqual(self.p("状態：済み：図を直した"), {"state": "done", "text": "図を直した"})
        self.assertEqual(self.p("**状態:** 済み — 太字でも"), {"state": "done", "text": "太字でも"})

    def test_none(self):
        self.assertIsNone(self.p("ただの返事です"))
        self.assertIsNone(self.p("状態: 要判断 — 古い\nあ\nい\nう"))  # only the last lines count
        # 要判断 in three (2026-12-03): all the user's turn, the kind in `need`
        self.assertEqual(self.p("状態: 要確認 — 画面を見る"), {"state": "you", "need": "check", "text": "画面を見る"})
        self.assertEqual(self.p("状態: 要手伝い — ログインしてほしい"), {"state": "you", "need": "hand", "text": "ログインしてほしい"})
        self.assertEqual(self.p("**状態: 要確認**"), {"state": "you", "need": "check", "text": ""})
        self.assertIsNone(self.p(""))

    def test_snooze_dates(self):
        r = self.p("状態: 寝かせ 11/12 15:30 — Bさんの返事待ち")
        self.assertEqual(r, {"state": "snooze", "until": ts(2026, 11, 12, 15, 30), "text": "Bさんの返事待ち"})
        self.assertEqual(self.p("状態: 寝かせ 11/12 — x")["until"], ts(2026, 11, 12, 9, 0))
        self.assertEqual(self.p("状態: 寝かせ 1/5 — 年明け")["until"], ts(2027, 1, 5, 9, 0))
        self.assertEqual(self.p("状態: 寝かせ — 日付なし")["until"], ts(2026, 11, 8, 9, 0))
        self.assertEqual(self.p("状態: 寝かせ 13/40 — 変な日付")["until"], ts(2026, 11, 8, 9, 0))

    def test_text_capped(self):
        self.assertEqual(len(self.p("状態: 要判断 — " + "あ" * 200)["text"]), B.TASK_TEXT_MAX)


class TaskTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.pushes = []
        self.timers = []
        self.saved = {n: getattr(B, n) for n in ("session_dir", "iter_session_dirs", "send_push_notification",
                                                 "stop_session", "TASK_DECIDE_DELAY",
                                                 "_session_busy_in_background", "TASK_PUSH_DELAY",
                                                 "send_push_payload")}
        self.busy = set()
        B._session_busy_in_background = lambda sid, meta, now: sid in self.busy
        B.session_dir = lambda sid: self.root / sid
        B.iter_session_dirs = lambda: sorted(p for p in self.root.iterdir() if p.is_dir())
        B.send_push_notification = lambda sid, msg: self.pushes.append((sid, msg))
        self.stopped = []
        B.stop_session = lambda sid: self.stopped.append(sid)
        B.TASK_DECIDE_DELAY = 0.01
        B.TASK_PUSH_DELAY = 0.01
        self.payloads = []
        B.send_push_payload = lambda payload: self.payloads.append(payload)
        B._task_pushed.clear()
        B._task_recent.clear()

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        self.tmp.cleanup()

    def sess(self, sid, **kw):
        d = self.root / sid
        d.mkdir()
        (d / "meta.json").write_text(json.dumps({"id": sid, "label": "L-" + sid, **kw}))
        return d

    def stop(self, sid, text):
        B.task_hook(sid, {"hook_event_name": "Stop", "last_assistant_message": text})
        time.sleep(0.15)

    def test_decision_pushes_done_does_not(self):
        self.sess("a1")
        self.stop("a1", "結果です\n状態: 要判断 — どちらで送るか")
        self.assertEqual(self.pushes, [("a1", "🙋 要判断: どちらで送るか")])
        self.sess("a1b"), self.sess("a1c")
        self.stop("a1b", "見てください\n状態: 要確認 — 画面")
        self.stop("a1c", "止まった\n状態: 要手伝い — 鍵を置く")
        self.assertEqual(self.pushes[1:], [("a1b", "👀 要確認: 画面"), ("a1c", "✋ 要手伝い: 鍵を置く")])   # the kind in the words
        self.assertEqual((B.load_task("a1c")["state"], B.load_task("a1c")["need"]), ("you", "hand"))
        self.assertEqual(B.load_task("a1")["state"], "you")
        self.stop("a1", "直しました\n状態: 済み — 図の修正")
        self.assertEqual(len(self.pushes), 3)               # 済み pushes nothing
        t = B.load_task("a1")
        self.assertEqual((t["state"], t["text"], t["seen"]), ("done", "図の修正", False))

    # 要判断 with no card, sent back once (2026-12-09, the user's decision via the aiza 担当)
    def turn(self, sid, *events, **meta):
        d = self.sess(sid, **meta)
        now = time.time() - 5
        (d / "events.jsonl").write_text("".join(json.dumps({"seq": i, "ts": now + i * 0.1, **e}) + "\n"
                                                for i, e in enumerate(events)))
        return d

    def sent_back(self):
        sent = []
        saved = B.send_message_waking
        B.send_message_waking = lambda sid, text, **kw: (sent.append((sid, text, kw.get("from_user"))),
                                                         kw["on_sent"]() if kw.get("on_sent") else None, True)[-1]
        self.addCleanup(setattr, B, "send_message_waking", saved)
        return sent

    def test_question_or_choice_without_card(self):
        sent = self.sent_back()
        for i, text in enumerate(("来週の月曜に公開してよいですか？", "Use A or B?", "AかBを選んでください。",
                                  "公開する日を指定してください。", "続けてもよいですか。")):
            sid = "question" + str(i)
            self.turn(sid, {"type": "user_message", "text": "案を出して"})
            self.stop(sid, text + "\n状態: 要判断 — 日程")
            self.assertEqual(B.load_task(sid)["need"], "decide")
        self.assertFalse(sent)
        self.assertFalse(B._decision_question("AかB？\n" + "説明\n" * 7 + "状態: 要判断 — 案？"))
        self.assertFalse(B._decision_question("> 引用？\n状態: 要判断 — x"))
        self.assertIn("具体的な問い", B.DECIDE_RETURN_TEXT)
        import aiza_status
        self.assertIn("具体的な問い", aiza_status.RULE)
        self.assertIn("選択や返答は不要", aiza_status.RULE)

    def test_viewed_decision_waits_for_reply_or_returns_once(self):
        from unittest.mock import patch
        sent = self.sent_back()
        with patch.object(B, "_decide_views", {}):
            for i, action in enumerate(("reply", "card", "new", "stop", "return")):
                sid = "view" + str(i)
                d = self.turn(sid, {"type": "user_message", "text": "案を出して"})
                B._decide_view(sid, {"tab": "a"*32, "seq": i, "visible": True})
                ts = time.time()
                with patch.object(B.threading, "Timer") as timer:
                    B._task_decide_stop(sid, {"state": "you", "need": "decide", "text": "案"}, ts)
                    delay, callback, args = timer.call_args.args
                    self.assertEqual(delay, 300)
                    timer.return_value.start.assert_called_once()
                self.assertFalse(sent)
                if action == "reply":
                    B.task_user_sent(sid)
                elif action in ("card", "new"):
                    with (d / "events.jsonl").open("a") as f:
                        f.write(json.dumps({"type": "ask" if action == "card" else "user_message",
                                            "seq": 2, "ts": ts + .1}) + "\n")
                elif action == "stop":
                    (d / "meta.json").write_text('{"stopped":true}')
                callback(*args)
                callback(*args)
            self.assertEqual([r[0] for r in sent], ["view4"])

    def test_decision_presence_expires_and_tracks_each_tab(self):
        from unittest.mock import patch
        with patch.object(B, "_decide_views", {}), patch.object(B.time, "monotonic", return_value=100) as clock:
            def show(tab, sid, n, visible=True):
                B._decide_view(sid, {"tab": tab*32, "seq": n, "visible": visible})
            show("a", "s", 1)
            show("b", "s", 1)
            show("a", "s2", 2)
            self.assertTrue(B._decide_viewed("s"))
            show("b", "s", 2, False)
            show("b", "s", 1)
            self.assertFalse(B._decide_viewed("s"))
            self.assertTrue(B._decide_viewed("s2"))
            clock.return_value = 146
            self.assertFalse(B._decide_viewed("s2"))

    def test_decision_with_no_card_is_sent_back_once(self):
        sent = self.sent_back()
        self.turn("r1", {"type": "user_message", "text": "直して"}, {"type": "agent_output", "text": "x"})
        self.stop("r1", "どうしますか\n状態: 要判断 — どちらにするか")
        self.assertEqual(sent, [("r1", B.DECIDE_RETURN_TEXT, B.DECIDE_RETURN_FROM)])
        self.assertEqual(self.pushes, [])                         # the user hears of its next stop instead
        self.assertEqual(B.load_task("r1")["state"], "working")
        self.assertIn("AskUserQuestion", B.DECIDE_RETURN_TEXT)
        # its next stop, in the turn the send-back began: never twice, the user is pushed
        with open(self.root / "r1" / "events.jsonl", "a") as f:
            f.write(json.dumps({"seq": 9, "ts": time.time(), "type": "user_message", "text": B.DECIDE_RETURN_TEXT}) + "\n")
        self.stop("r1", "やはり決めてほしい\n状態: 要判断 — どちらにするか(再)")
        self.assertEqual(len(sent), 1)
        self.assertEqual(self.pushes, [("r1", "🙋 要判断: どちらにするか(再)")])

    def test_decision_with_a_card_in_the_turn_is_not_sent_back(self):
        sent = self.sent_back()
        self.turn("r2", {"type": "user_message", "text": "直して"},
                  {"type": "ask", "ask_id": "q1", "kind": "question", "tool": "AskUserQuestion"},
                  {"type": "ask_done", "ask_id": "q1"})
        self.stop("r2", "状態: 要判断 — 選んだ案で進めるか")
        self.turn("r3", {"type": "user_message", "text": "消して"},
                  {"type": "ask", "ask_id": "p1", "kind": "permission", "tool": "Bash"})
        self.stop("r3", "状態: 要判断 — 消してよいか")
        self.assertEqual(sent, [])
        self.assertEqual(len(self.pushes), 2)

    def test_only_a_decision_and_only_a_claude_pane_is_sent_back(self):
        sent = self.sent_back()
        for sid, kind in (("r4", "要確認"), ("r5", "要手伝い"), ("r6", "済み")):
            self.turn(sid, {"type": "user_message", "text": "直して"})
            self.stop(sid, f"状態: {kind} — x")
        self.turn("r7", {"type": "user_message", "text": "直して"}, launch="codex")
        self.turn("r8", {"type": "user_message", "text": "直して"}, preset="codex-tui")
        self.turn("r9", {"type": "user_message", "text": "直して"}, stopped=True)
        self.turn("r9b", {"type": "user_message", "text": "聞きたい"}, preset="ask")   # 💬 聞く: no rule
        self.turn("r9c", {"type": "user_message", "text": "直して"}, preset="agent")   # the demo: no card
        self.sess("r10")                                            # no turn to tell from
        for sid in ("r7", "r8", "r9", "r9b", "r9c", "r10"):
            self.stop(sid, "状態: 要判断 — x")
        self.assertEqual(sent, [])

    def test_chat_only_and_headless_are_sent_back(self):
        # 2026-12-09, the 担当: most sessions are 会話だけ (claude-chat) now; the headless "claude" as well
        sent = self.sent_back()
        self.turn("h1", {"type": "user_message", "text": "直して"}, preset="claude-chat")          # devbox
        self.turn("h1b", {"type": "user_message", "text": "直して"}, preset="host-shell", launch="claude-chat-host",
                  tmux_location="host")
        self.turn("h2", {"type": "user_message", "text": "直して"}, preset="root-shell", launch="claude-chat-root",
                  tmux_location="root")
        self.turn("h3", {"type": "user_message", "text": "直して"}, preset="claude")
        for sid in ("h1", "h1b", "h2", "h3"):
            self.assertIsNotNone(B.load_meta(sid), sid)
            self.stop(sid, "状態: 要判断 — x")
        self.assertEqual(sorted(s for s, _, _ in sent), ["h1", "h1b", "h2", "h3"])
        self.assertEqual(self.pushes, [])

    def test_decision_not_sent_back_once_the_user_went_on(self):
        sent = self.sent_back()
        d = self.turn("r11", {"type": "user_message", "text": "直して"})
        with open(d / "events.jsonl", "a") as f:
            f.write(json.dumps({"seq": 5, "ts": time.time() + 30, "type": "user_message", "text": "Aで"}) + "\n")
        self.stop("r11", "状態: 要判断 — x")
        self.assertEqual(sent, [])

    def test_a_failed_send_back_pushes_as_before(self):
        saved = B.send_message_waking
        self.addCleanup(setattr, B, "send_message_waking", saved)

        def fail(*a, **kw):
            raise RuntimeError("no pane")
        B.send_message_waking = fail
        self.turn("r12", {"type": "user_message", "text": "直して"})
        self.stop("r12", "状態: 要判断 — x")
        self.assertEqual(self.pushes, [("r12", "🙋 要判断: x")])

    def test_rule_says_to_go_on_without_asking(self):
        import aiza_status
        line = [ln for ln in aiza_status.RULE.splitlines() if "問う前に" in ln]
        self.assertEqual(len(line), 1)
        self.assertIn("自分で確かめられること", line[0])
        self.assertLess(len(line[0]), 80)                         # short: the rule is read every turn

    def test_undeclared_stop_pushes_without_content(self):
        self.sess("a2")
        self.stop("a2", "秘密の本文")
        self.assertEqual(self.pushes, [("a2", "止まりました(状態の申告なし)")])
        self.assertEqual(B.load_task("a2")["declared"], False)

    def test_same_stop_from_both_routes_once(self):
        self.sess("a3")
        B.task_hook("a3", {"hook_event_name": "Stop", "last_assistant_message": "状態: 要判断 — x"})
        self.stop("a3", "状態: 要判断 — x")
        self.assertEqual(len(self.pushes), 1)

    def test_archived_right_after_stop_is_quiet(self):
        d = self.sess("a4")
        (d / B.ARCHIVE_ON_EXIT).write_text("")
        self.stop("a4", "状態: 済み — 既決にした")
        self.stop("a4", "状態: 要判断 — 送信の確認")
        self.assertEqual(self.pushes, [])
        self.assertEqual(B.load_task("a4")["seen"], True)

    def test_user_reply_wins_over_late_decision(self):
        self.sess("a5")
        B.task_hook("a5", {"hook_event_name": "Stop", "last_assistant_message": "状態: 要判断 — x"})
        B.task_user_sent("a5")
        time.sleep(0.15)
        self.assertEqual(B.load_task("a5")["state"], "working")
        self.assertEqual(self.pushes, [])

    def test_notifications(self):
        self.sess("a6")
        B.task_hook("a6", {"hook_event_name": "Notification", "notification_type": "idle_prompt",
                           "message": "Claude is waiting for your input"})
        self.assertEqual(self.pushes, [])
        B.task_hook("a6", {"hook_event_name": "Notification", "notification_type": "permission_prompt",
                           "message": "Claude needs your permission to use Bash"})
        time.sleep(0.1)
        self.assertEqual(self.pushes, [("a6", "Claude needs your permission to use Bash")])
        self.assertEqual(B.load_task("a6")["state"], "you")

    def test_push_waits_and_skips_a_turn_already_looked_at(self):
        # the deployment notes: nothing at once; seen within the wait, nothing at all.
        B.TASK_PUSH_DELAY = 0.3
        self.sess("p1")
        self.sess("p2")
        B.task_hook("p1", {"hook_event_name": "Stop", "last_assistant_message": "状態: 要判断 — x"})
        B.task_hook("p2", {"hook_event_name": "Stop", "last_assistant_message": "状態: 要判断 — y"})
        time.sleep(0.1)
        self.assertEqual(self.pushes, [])
        B.task_update("p1", {"seen": True})
        time.sleep(0.4)
        self.assertEqual(self.pushes, [("p2", "🙋 要判断: y")])
        self.assertEqual(self.payloads, [])

    def test_push_taken_back_once_the_turn_moves_or_is_seen(self):
        B.send_push_notification = lambda sid, msg: (self.pushes.append((sid, msg)), True)[1]
        for sid in ("r1", "r2", "r3"):
            self.sess(sid)
            B.task_hook(sid, {"hook_event_name": "Stop", "last_assistant_message": f"状態: 要判断 — {sid}"})
        time.sleep(0.15)
        self.assertEqual(len(self.pushes), 3)
        B.task_update("r1", {"seen": True})     # looked at on another device
        B.task_user_sent("r2")                  # answered
        time.sleep(0.05)
        self.assertEqual(sorted(p["close"] for p in self.payloads), ["r1", "r2"])
        B.task_user_sent("r1")                  # taken back once only
        time.sleep(0.05)
        self.assertEqual(len(self.payloads), 2)

    def test_snooze_fires_once_and_stops_devbox_session(self):
        self.sess("b1", tmux_location="container", preset="claude-tui")
        self.sess("b2", tmux_location="host", preset="claude-tui")
        self.sess("b3", tmux_location="container", preset="claude-tui")
        now = time.time()
        B.save_task("b1", {"state": "snooze", "until": now - 5, "ts": now - 7200, "text": "期限"})
        B.save_task("b2", {"state": "snooze", "until": now + 86400, "ts": now - 7200, "text": "ホスト"})
        B.save_task("b3", {"state": "snooze", "until": now + 86400, "ts": now - 7200, "text": "devbox"})
        B._task_check_once()
        B._task_check_once()
        self.assertEqual(self.pushes, [("b1", "寝かせの期限: 期限")])
        self.assertEqual(self.stopped, ["b3"])  # not the host one (passkey), not the due one
        self.assertTrue(B.load_task("b3")["auto_stopped"])

    def test_snooze_date_wakes_the_session_itself(self):
        # 2026-11-22, the user. A 寝かせ the agent wrote: aiza resumes it if stopped and
        # tells it; no push (its reply's state line decides). Set by hand, a
        # root shell, or one that cannot be told: the old push.
        names = ("_wake_for_talkto", "send_message", "_wait_prompt", "task_user_sent")
        saved = {n: getattr(B, n) for n in names}
        self.addCleanup(lambda: [setattr(B, n, v) for n, v in saved.items()])
        sent, woke = [], []
        B._wake_for_talkto = lambda sid, meta, wake_text=None: woke.append(sid) or "n" + sid
        B._wait_prompt = lambda sid: True
        B.task_user_sent = lambda sid: None
        def send(sid, text, submit=True, from_user=None, **kw):
            if sid == "w5":
                raise B.UnlockRequired("closed", tier="host")
            sent.append((sid, from_user, text))
        B.send_message = send
        self.sess("w1", tmux_location="container", preset="claude-tui")
        self.sess("w2", tmux_location="container", preset="claude-tui", stopped=True)
        self.sess("w3", tmux_location="container", preset="claude-tui")
        self.sess("w4", tmux_location="root", preset="root-shell")
        self.sess("w5", tmux_location="container", preset="claude-tui")  # sending fails
        now = time.time()
        for sid in ("w1", "w2", "w4", "w5"):
            B.save_task(sid, {"state": "snooze", "until": now - 5, "ts": now - 7200, "text": "返事", "declared": True})
        B.save_task("w3", {"state": "snooze", "until": now - 5, "ts": now - 7200, "text": "手で", "by_hand": True})
        B._task_check_once()
        time.sleep(0.3)
        B._task_check_once()
        time.sleep(0.3)
        self.assertEqual(woke, ["w2"])
        # a root shell is told too, as a talkto (2026-12-04, #3 of the consistency list)
        self.assertEqual(sorted(s for s, _, _ in sent), ["nw2", "w1", "w4"])
        self.assertTrue(all(f == "⏰ AI座" and "「返事」" in t for _, f, t in sent))
        self.assertEqual(sorted(self.pushes), [("w3", "寝かせの期限: 手で"), ("w5", "寝かせの期限: 返事(チャットを起こせませんでした)")])   # not as if it went on by itself

    def test_due_snooze_brings_an_archived_session_back(self):
        # 2026-12-04, the user
        names = ("_wake_for_talkto", "send_message", "_wait_prompt", "task_user_sent")
        saved = {n: getattr(B, n) for n in names}
        self.addCleanup(lambda: [setattr(B, n, v) for n, v in saved.items()])
        sent, woke = [], []
        B._wake_for_talkto = lambda sid, meta, wake_text=None: woke.append((sid, meta.get("archived"))) or sid
        B._wait_prompt = lambda sid: True
        B.task_user_sent = lambda sid: None
        B.send_message = lambda sid, text, submit=True, from_user=None: sent.append(sid)
        self.sess("a1", tmux_location="container", preset="claude-tui", stopped=True, archived=True)
        self.sess("a2", tmux_location="container", preset="claude-tui", archived=True)
        self.sess("a3", tmux_location="container", preset="claude-tui", archived=True)
        now = time.time()
        B.save_task("a1", {"state": "snooze", "until": now - 5, "ts": now - 7200, "text": "返事", "declared": True})
        B.save_task("a2", {"state": "snooze", "until": now + 86400, "ts": now - 7200, "text": "まだ", "declared": True})
        B.save_task("a3", {"state": "done", "ts": now - 7200, "text": "済んだ"})
        B._task_check_once()
        time.sleep(0.3)
        B._task_check_once()
        time.sleep(0.3)
        self.assertFalse(B.load_meta("a1").get("archived"))
        self.assertEqual(woke, [("a1", False)])
        self.assertEqual(sent, ["a1"])
        self.assertTrue(B.load_meta("a2").get("archived"))   # not due: left archived
        self.assertTrue(B.load_meta("a3").get("archived"))
        self.assertEqual(self.stopped, ["a3"])                 # a 済み one is stopped, archived or not (#13)

    def test_snooze_stops_email_and_host_claude_with_no_window(self):
        # 2026-12-04, the user
        gate = []
        def stop(sid):
            self.stopped.append(sid)
            for loc in ("host", "root"):
                try:
                    B.require_unlock_if_outside_sandbox(loc)
                    gate.append((sid, loc, "open"))
                except B.UnlockRequired:
                    gate.append((sid, loc, "closed"))
        B.stop_session = stop
        saved = B._unlockd_call
        self.addCleanup(lambda: setattr(B, "_unlockd_call", saved))
        B._unlockd_call = lambda *a, **k: {"ok": False}
        self.sess("e1", tmux_location="host", preset="mail-tui", claude_session_id="c1")
        self.sess("e2", tmux_location="host", preset="host-shell")                  # a plain shell: not resumable
        self.sess("e3", tmux_location="root", preset="root-shell", launch="claude", claude_session_id="c3")
        self.sess("e4", tmux_location="ssh:m", preset="claude-tui-m", claude_session_id="c4")
        # no conversation to resume (root resumes `claude --resume <id>` only): not stopped
        self.sess("e5", tmux_location="root", preset="root-shell", launch="claude")
        now = time.time()
        for sid in ("e1", "e2", "e3", "e4", "e5"):
            B.save_task(sid, {"state": "snooze", "until": now + 86400, "ts": now - 7200, "text": "待つ"})
        if "mail-tui" not in B.MAIL_PRESETS:
            B.MAIL_PRESETS.add("mail-tui")
            self.addCleanup(B.MAIL_PRESETS.discard, "mail-tui")
        asked = []
        saved_ask = B._ask_root_to_stop
        self.addCleanup(lambda: setattr(B, "_ask_root_to_stop", saved_ask))
        B._ask_root_to_stop = lambda sid, now: asked.append(sid)
        B._task_check_once()
        self.assertEqual(self.stopped, ["e1"])
        self.assertEqual(asked, ["e3"])          # a root shell's is asked of root, which checks and stops it
        self.assertEqual(gate, [("e1", "host", "open"), ("e1", "root", "closed")])
        with self.assertRaises(B.UnlockRequired):
            B.require_unlock_if_outside_sandbox("host")    # outside that stop: closed as ever

    def test_idle_stop_flag_is_set_in_one_place(self):
        # the leak review (2026-12-04): the window-free stop is set only by _idle_stopping
        import re
        from pathlib import Path
        src = (Path(__file__).resolve().parent.parent / "bin" / "aiza-backend").read_text()
        self.assertEqual(len(re.findall(r"_REQ\.idle_stop\s*=", src)), 2)        # set, and put back
        self.assertEqual(src.count("with _idle_stopping():"), 1)                 # used once, in _task_stop_idle

    def test_by_hand_snooze_is_not_stopped(self):
        # #12: a 💤 set by hand only pushes at its date, so it is not stopped meanwhile
        self.sess("h1", tmux_location="container", preset="claude-tui")
        now = time.time()
        B.save_task("h1", {"state": "snooze", "until": now + 86400, "ts": now - 7200, "text": "手で", "by_hand": True})
        B._task_check_once()
        self.assertEqual(self.stopped, [])

    def test_deliver_brings_back_and_resumes(self):
        # one way for aiza's own notices (2026-12-04, #2-#9, D1)
        names = ("_wake_for_talkto", "send_message", "_send_when_ready")
        saved = {n: getattr(B, n) for n in names}
        self.addCleanup(lambda: [setattr(B, n, v) for n, v in saved.items()])
        sent, woke, later = [], [], []
        B.send_message = lambda sid, text, submit=True, from_user=None: sent.append(sid)
        def wake(sid, meta, wake_text=None, wake_origin=None, *, delivery):
            self.assertEqual(delivery, {})
            woke.append(wake_text)
            if sid == "r1":
                return "<root>"
            delivery["mail_run"] = "synthetic-run"
            return "n" + sid

        B._send_when_ready = lambda sid, text, from_user, origin=None, orig_text=None, mail_run=None: later.append((sid, mail_run))
        B._wake_for_talkto = wake
        self.sess("t1", tmux_location="container", preset="claude-tui", archived=True)
        self.sess("t2", tmux_location="container", preset="claude-tui", stopped=True, archived=True)
        self.sess("r1", tmux_location="root", preset="root-shell", stopped=True)
        self.assertEqual(B.deliver("t1", "知らせ", "🌳 AI座", "試験"), ("typed", "t1"))
        self.assertFalse(B.load_meta("t1").get("archived"))
        self.assertEqual(B.deliver("t2", "知らせ", "🌳 AI座", "試験"), ("woken", "nt2"))
        self.assertFalse(B.load_meta("t2").get("archived"))
        self.assertEqual(B.deliver("r1", "知らせ", "🌳 AI座", "試験"), ("by_root", "r1"))
        time.sleep(0.2)
        self.assertEqual((sent, later, woke), (["t1"], [("nt2", "synthetic-run")], ["知らせ", "知らせ"]))

    def test_a_sent_line_not_yet_taken_keeps_it_running(self):
        # 2026-12-08, Ex5: a 連携's reply typed in at 19:18, Claude had not taken it, and the 寝かせ's stop
        # at 19:22 went over it: while something sent into it waits for Claude, it is not idle
        self.sess("p1", tmux_location="container", preset="claude-tui")
        self.sess("p2", tmux_location="container", preset="claude-tui")
        now = time.time()
        for sid in ("p1", "p2"):
            B.save_task(sid, {"state": "snooze", "until": now + 86400, "ts": now - 7200, "text": "待ち"})
        B._note_pending_user("p1", {"type": "user_message", "text": "連携からの返事です", "ts": now - 240, "queued": True})
        try:
            B._task_check_once()
            self.assertEqual(self.stopped, ["p2"])
        finally:
            B._pending_user.pop("p1", None)

    def test_wake_resumes_a_devbox_session_with_no_folder(self):
        # 2026-12-08: a child made by aiza-spawn has no cwd; its talkto and --tell said 「再開できません」.
        # As the list's ↻: none is the devbox's work root.
        made = []
        saved = B.create_session
        B.create_session = lambda preset, label, **kw: made.append((preset, kw.get("cwd"), kw.get("resume"))) or {"id": "w1"}
        try:
            self.sess("w1", tmux_location="container", preset="claude-tui", stopped=True, claude_session_id="c-1")
            self.assertEqual(B._wake_for_talkto("w1", B.load_meta("w1")), "w1")
            self.assertEqual(made, [("claude-tui", "", "c-1")])
            self.sess("w2", tmux_location="container", preset="claude-tui", stopped=True)       # nothing to resume
            self.assertIsNone(B._wake_for_talkto("w2", B.load_meta("w2")))
            self.sess("w3", tmux_location="ssh:x", preset="claude-tui-x", stopped=True, claude_session_id="c-3")
            self.assertIsNone(B._wake_for_talkto("w3", B.load_meta("w3")))                       # an ssh machine's: not
        finally:
            B.create_session = saved

    def test_done_stops_devbox_session_soon(self):
        # 2026-11-18, the user -- at the next check once 5 minutes have passed
        # (2026-12-05: 済みになってから寝るまで少し時間があると良い),
        # but not while something still runs under it ("２は見るように").
        self.sess("d1", tmux_location="container", preset="claude-tui")
        self.sess("d2", tmux_location="container", preset="claude-tui")
        self.sess("d3", tmux_location="host", preset="claude-tui")
        self.sess("d4", tmux_location="container", preset="claude-tui")
        self.sess("d5", tmux_location="container", preset="claude-tui")
        now = time.time()
        B.save_task("d1", {"state": "done", "ts": now - 400, "text": "済んだ"})
        B.save_task("d2", {"state": "done", "ts": now - 200, "text": "済んだばかり"})
        B.save_task("d3", {"state": "done", "ts": now - 7200, "text": "ホスト"})
        B.save_task("d4", {"state": "done", "ts": now - 7200, "text": "裏で動いている"})
        B.save_task("d5", {"state": "snooze", "until": now + 86400, "ts": now - 90, "text": "寝かせは30分"})
        self.busy.add("d4")
        B._task_check_once()
        B._task_check_once()
        self.assertEqual(self.stopped, ["d1"])
        self.busy.clear()
        B._task_check_once()
        self.assertEqual(self.stopped, ["d1", "d4"])
        self.assertEqual(self.pushes, [])
        self.assertTrue(B.load_task("d1")["auto_stopped"])

    def test_a_teams_done_waits_30_minutes(self):
        # 2026-12-14, the 担当 with the user
        for sid in ("t1", "t2", "t3", "t4"):
            self.sess(sid, tmux_location="container", preset="claude-tui")
        now = time.time()
        for sid in ("t1", "t2", "t3"):
            B.save_task(sid, {"state": "done", "ts": now - 600, "text": "済んだ"})
        B.save_task("t4", {"state": "done", "ts": now - 2000, "text": "済んで久しい"})
        saved = B._teams_now, B.spawn_parent_of
        me = B.getpass.getuser()
        B._teams_now = lambda: [{"lead": {"owner": me, "session": "t1"}, "helpers": [{"owner": me, "session": "t4"}]}]
        B.spawn_parent_of = lambda sid: {"parent": "t1"} if sid == "t2" else None
        try:
            B._task_check_once()
        finally:
            B._teams_now, B.spawn_parent_of = saved
        self.assertEqual(sorted(self.stopped), ["t3", "t4"])

    def test_update_by_hand(self):
        self.sess("c1")
        now = time.time()
        self.assertEqual(B.task_update("c1", {"state": "snooze", "until": now + 3600})["until"], now + 3600)
        with self.assertRaises(ValueError):
            B.task_update("c1", {"state": "snooze", "until": now - 10})
        with self.assertRaises(ValueError):
            B.task_update("c1", {"state": "bogus"})
        self.assertEqual(B.task_update("c1", {"state": "done"})["state"], "done")
        B.save_task("c1", dict(B.load_task("c1"), seen=False))
        self.assertTrue(B.task_update("c1", {"seen": True})["seen"])
        self.assertIsNone(B.task_update("c1", {"state": None}))
        self.assertIsNone(B.load_task("c1"))

    def test_a_push_about_what_others_did_waits_and_a_look_stops_it(self):
        # B9: 引き取り・加わった・自動確認で止められた wait like the "your turn" ones,
        # and go only if the session was not looked at (the page's seen ping).
        got = []
        B.send_push_notification = lambda sid, msg, **kw: got.append((sid, msg, kw.get("kind")))
        self.sess("w1"), self.sess("w2")
        B.push_later("w1", "共同作業で加わった人がいます(仕事の木から)", kind="joined")
        B.push_later("w2", "見られた", kind="taken")
        B.task_update("w2", {"seen": True})
        time.sleep(0.15)
        self.assertEqual(got, [("w1", "共同作業で加わった人がいます(仕事の木から)", "joined")])

    def test_a_due_snooze_without_words_does_not_name_the_session(self):
        # the deployment notes (2026-12-05): no title on the lock screen; the 状態 line's words only
        self.sess("b9", tmux_location="host", preset="claude-tui")
        B._task_push_due("b9", {"label": "秘密の題"}, {"state": "snooze", "text": ""})
        self.assertEqual(self.pushes, [("b9", "寝かせの期限が来ました")])

    def test_one_way_for_pushes(self):
        # B7: everything through send_push_notification, recorded; the key watch
        # goes even right after a quiet_reply message.
        logged = []
        saved = B.research_log
        B.research_log = lambda kind, session=None, node=None, **f: logged.append((kind, session, f.get("action"), f.get("why")))
        B.send_push_notification = self.saved["send_push_notification"]
        try:
            d = self.sess("k1")
            (d / "quiet-next-notify").write_text("")
            self.assertFalse(B.send_push_notification("k1", "静か"))
            self.assertTrue(B.send_push_notification("k1", "⚠ 鍵", kind="keys", always=True))
            B.send_push_notification(None, "📅 週", extra={"url": "/todo#week"}, kind="week")
            B.push_payload({"session_id": "../x", "message": "拡張", "title": "T"})
        finally:
            B.research_log = saved
        self.assertEqual(self.payloads, [{"message": "⚠ 鍵", "session_id": "k1"}, {"url": "/todo#week", "message": "📅 週"},
                                         {"title": "T", "message": "拡張"}])
        self.assertEqual(logged, [("notify", "k1", "quiet", None), ("notify", "k1", "sent", "keys"),
                                  ("notify", None, "sent", "week"), ("notify", None, "sent", "ext")])

    def test_need_kept_and_chosen_by_hand(self):
        # B6: a change by hand keeps 要確認/要判断/要手伝い, and the ⏰ can choose one.
        self.sess("c4")
        now = time.time()
        B.save_task("c4", {"state": "you", "text": "見て", "ts": now, "declared": True, "need": "check"})
        self.assertEqual(B.task_update("c4", {"state": "snooze", "until": now + 3600})["need"], "check")
        self.assertEqual(B.task_update("c4", {"state": "you"})["need"], "check")
        self.assertEqual(B.task_update("c4", {"state": "you", "need": "hand"})["need"], "hand")
        with self.assertRaises(ValueError):
            B.task_update("c4", {"state": "you", "need": "要判断"})

    def test_composer_response_changes_without_waiting_for_task_decision(self):
        self.sess("k2")
        B.task_user_sent("k2")
        ts = B.load_task("k2")["ts"]
        self.assertTrue(B._response_state("k2"))
        B._response_finished("k2", ts - 1)
        self.assertTrue(B._response_state("k2"))
        B._chat_line("k2", {"type": "result"}, {})
        self.assertFalse(B._response_state("k2"))
        self.assertEqual(B.load_task("k2")["state"], "working")
        B.task_user_sent("k2")
        self.assertTrue(B._response_state("k2"))

    def test_blank_enter_preserves_response_state(self):
        from unittest.mock import Mock, patch
        self.sess("k2")
        h = Mock()
        with patch.object(B, "send_message") as send, patch.object(B, "tree_grow_soon") as grow, \
             patch.object(B, "ask_dismiss_for_chat"), patch.object(B, "checked_note", return_value="note"):
            for working in (False, True):
                if working:
                    B.task_user_sent("k2")
                before = B.load_task("k2")
                for text in ("", "\n", " \t\n"):
                    B.Handler._post_messages(h, "k2", {"id":"k2"}, {"text":text, "typed":True}, None)
                    send.assert_called_with("k2", text, True, from_user=None)
                    self.assertEqual(B.load_task("k2"), before)
                    self.assertEqual(B._response_state("k2"), working)
            grow.assert_not_called()

    def test_checked_settles_without_sending_and_the_next_message_says_so(self):
        # ✓ 確認した of a 要確認 (2026-12-06): 済み by aiza, nothing sent, one line in the chat;
        # the next message from the box starts with a line saying when it was checked.
        self.sess("k2")
        now = time.time()
        B.save_task("k2", {"state": "you", "text": "画面", "ts": now - 60, "declared": True, "need": "check"})
        B._task_pushed["k2"] = ("you", now - 60)
        sent, grown, events, settled = [], [], [], []
        names = ("send_message", "tree_grow_soon", "ask_dismiss_for_chat", "append_event", "handoff_turn_ended")
        saved = {n: getattr(B, n) for n in names}
        B.send_message = lambda sid, text, submit, from_user=None: sent.append(text)
        B.tree_grow_soon = lambda sid, text: grown.append(text)
        B.ask_dismiss_for_chat = lambda sid, meta: None
        B.append_event = lambda sid, ev: events.append((sid, ev))
        B.handoff_turn_ended = lambda sid, decl, start, ts: settled.append((sid, decl["state"]))

        class H:
            def _json(self, code, obj):
                self.code = code
                return obj
        try:
            task = B.task_checked("k2")
            self.assertEqual((task["state"], task["by_hand"], task["seen"]), ("done", True, True))
            self.assertEqual(B.load_task("k2")["checked_ts"], task["checked_ts"])
            self.assertEqual(settled, [("k2", "done")])            # what was handed to it, as a declared 済み
            hm = time.strftime("%H:%M", time.localtime(task["checked_ts"]))
            self.assertEqual(events, [("k2", {"type": "system", "checked": task["checked_ts"], "text": f"✓ 確認済み({hm})"})])
            time.sleep(0.1)
            self.assertIn({"close": "k2"}, self.payloads)          # the notice taken back
            self.assertEqual(sent, [])                             # nothing went to the session
            h = H()
            B.Handler._post_messages(h, "k2", {"id": "k2"}, {"text": "次の頼み", "typed": True}, None)
            self.assertEqual(h.code, 202)
            self.assertEqual(sent, [f"(前の要確認は {hm} に確認済み)\n次の頼み"])
            self.assertEqual(grown, ["次の頼み"])                   # G2 sees the user's words alone
            B.Handler._post_messages(h, "k2", {"id": "k2"}, {"text": "もう一つ", "typed": True}, None)
            self.assertEqual(sent[-1], "もう一つ")                  # once: the turn replaced that 済み
            with self.assertRaises(ValueError):                    # working: not made 済み under it
                B.task_checked("k2")
            B.save_task("k2", {"state": "you", "text": "画面", "ts": time.time(), "need": "check"})
            B.task_checked("k2")
            B.Handler._post_messages(h, "k2", {"id": "k2"}, {"text": "/compact", "typed": True}, None)
            self.assertEqual(sent[-1], "/compact")                 # a command goes as it is
        finally:
            for n, v in saved.items():
                setattr(B, n, v)

    def test_restore_after_check(self):
        # The list's 8-second "元に戻す" after ✓ puts the task back as it was.
        self.sess("c2")
        old = {"state": "you", "text": "見て", "ts": 123.0, "declared": True, "seen": False, "prompt": True}
        B.save_task("c2", dict(old))
        B.task_update("c2", {"state": "done"})
        self.assertEqual(B.task_update("c2", {"restore": dict(old, junk="x")}), old)
        self.assertEqual(B.load_task("c2"), old)
        self.assertIsNone(B.task_update("c2", {"restore": None}))
        with self.assertRaises(ValueError):
            B.task_update("c2", {"restore": {"state": "bogus"}})

    def test_new_turn_in_log_means_working(self):
        # 済み, then a turn typed anywhere (terminal, talkto, the box): working.
        self.sess("c3")
        B.save_task("c3", {"state": "done", "text": "直した", "ts": 1000.0, "declared": True, "seen": True})
        def line(content, t="2026-11-10T12:00:00.000Z", **kw):
            return json.dumps(dict({"type": "user", "timestamp": t, "message": {"role": "user", "content": content}}, **kw)).encode() + b"\n"
        for skip in (line([{"type": "tool_result", "content": "x"}]), line("<command-name>/clear</command-name>"),
                     line("要約", isCompactSummary=True), line("x", isMeta=True)):
            B._split_assistant_text_events(skip, "c3")
            self.assertEqual(B.load_task("c3")["state"], "done")
        B._split_assistant_text_events(line("続きをお願い"), "c3")
        self.assertEqual(B.load_task("c3")["state"], "working")
        # An older turn (a log read from the start) changes nothing.
        B.save_task("c3", {"state": "done", "text": "", "ts": 2e9, "seen": True})
        B._split_assistant_text_events(line([{"type": "text", "text": "昔の"}]), "c3")
        self.assertEqual(B.load_task("c3")["state"], "done")

    def test_queued_message_moves_after_the_reply(self):
        # Sent while Claude was still answering: written again after that answer.
        self.sess("c4")
        B._pending_user.pop("c4", None)
        B._last_agent_seq.pop("c4", None)
        def line(kind, content, t="2026-11-11T06:05:38.000Z"):
            return json.dumps({"type": kind, "timestamp": t, "message": {"role": kind, "content": content}}).encode() + b"\n"
        sent = {"seq": 10, "ts": 1.0, "type": "user_message", "text": "#9 から:\n  GPU を起こして", "from": "🔗 x"}
        B._note_pending_user("c4", sent)
        buf = (line("assistant", [{"type": "text", "text": "つながりました"}])
               + line("user", '<pasted_content id="1">\n#9 から:\nGPU を起こして\n</pasted_content>'))
        _, events = B._split_assistant_text_events(buf, "c4")
        self.assertEqual([e["type"] for e in events], ["agent_output", "user_message"])
        self.assertEqual(events[1]["moved_from"], 10)
        self.assertEqual(events[1]["from"], "🔗 x")
        self.assertNotIn("seq", events[1])
        # Taken at once (nothing from Claude in between): left where it is.
        B._note_pending_user("c4", dict(sent, seq=20))
        _, events = B._split_assistant_text_events(line("user", "#9 から: GPU を起こして"), "c4")
        self.assertEqual(events, [])
        self.assertEqual(B._pending_user["c4"], [])

    def test_queued_message_taken_mid_turn(self):
        # Handed into the running turn: only the queue line's "remove" shows it.
        self.sess("c5")
        B._pending_user.pop("c5", None)
        B._last_agent_seq["c5"] = 30
        B._note_pending_user("c5", {"seq": 25, "ts": 1.0, "type": "user_message", "text": "人が判断する段階を入れられますか？"})
        q = json.dumps({"type": "queue-operation", "operation": "remove", "timestamp": "2026-11-11T07:59:59.799Z",
                        "content": "人が判断する段階を入れられますか？"}).encode() + b"\n"
        _, events = B._split_assistant_text_events(q, "c5")
        self.assertEqual([(e["type"], e.get("moved_from")) for e in events], [("user_message", 25)])
        self.assertEqual(B._pending_user["c5"], [])
        # "enqueue" is not taking it.
        B._note_pending_user("c5", {"seq": 40, "ts": 1.0, "type": "user_message", "text": "次"})
        B._split_assistant_text_events(json.dumps({"type": "queue-operation", "operation": "enqueue", "content": "次"}).encode() + b"\n", "c5")
        self.assertEqual(len(B._pending_user["c5"]), 1)

    def test_taken_upto(self):
        # Told to a page whose stream (re)opens: up to just before the oldest still waiting.
        self.sess("c6")
        B._pending_user.pop("c6", None)
        with B._seq_lock:
            B._next_seq["c6"] = 51
        self.assertEqual(B._taken_upto("c6"), 50)
        B._note_pending_user("c6", {"seq": 42, "ts": time.time(), "type": "user_message", "text": "a"})
        B._note_pending_user("c6", {"seq": 45, "ts": time.time(), "type": "user_message", "text": "b"})
        self.assertEqual(B._taken_upto("c6"), 41)
        # Taken in place: pushed with "taken", never "seq" (a seq is dropped as a duplicate).
        got = []
        orig = B.push_ephemeral
        B.push_ephemeral = lambda sid, ev: got.append(ev)
        try:
            B._split_assistant_text_events(json.dumps({"type": "user", "timestamp": "2026-11-12T00:00:00.000Z",
                                                       "message": {"role": "user", "content": "a"}}).encode() + b"\n", "c6")
        finally:
            B.push_ephemeral = orig
        self.assertEqual(got, [{"type": "user_taken", "taken": 42}])
        self.assertEqual(B._taken_upto("c6"), 44)

    def test_talkto_line(self):
        line = json.dumps({"task": {"hook_event_name": "Stop", "last_assistant_message": "x"}}).encode()
        self.assertEqual(B._parse_talkto_lines([line]),
                         [(None, ("task", {"hook_event_name": "Stop", "last_assistant_message": "x"}))])


if __name__ == "__main__":
    unittest.main()
