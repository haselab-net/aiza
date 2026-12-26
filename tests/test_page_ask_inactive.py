"""Archived and late question-card events, through the actual page in Chrome."""
import json
import unittest

import test_page_chat as C
import test_page_failures as F
from page_run import budget, run_page, steps_js
from test_page_flow import CHROME


S0 = C.S0
OLD_NOTE = "応答を会話本文として送ります"
INSPECT = r"""
  window.inspectCard = seq => {
    const card = document.querySelector(`.ask[data-seq="${seq}"]`);
    const visible = e => !!e.getClientRects().length;
    const buttons = [...card.querySelectorAll("button")].filter(visible);
    return {
      done: card.classList.contains("done"),
      inactive: card.classList.contains("ask-inactive"),
      sent: card.classList.contains("sent"),
      height: card.getBoundingClientRect().height,
      reason: card.querySelector(".ask-note")?.textContent.trim(),
      choices: buttons.map(b => [b.textContent.trim(), b.disabled]),
      editing: [...card.querySelectorAll("input, textarea, .ask-send, .ask-dismiss, .ask-term, .ask-resend")]
        .some(visible),
    };
  };
  window.tryInactive = seq => {
    const card = document.querySelector(`.ask[data-seq="${seq}"]`);
    for (const button of card.querySelectorAll("button")) button.click();
    for (const input of card.querySelectorAll("input, textarea")) {
      input.value = "expired fixture answer";
      input.dispatchEvent(new Event("input", {bubbles: true}));
      input.dispatchEvent(new KeyboardEvent("keydown", {key:"Enter", bubbles:true}));
    }
  };
"""


def question(seq, ask_id, **fields):
    return C.ev(seq, "ask", ask_id=ask_id, kind="question", tool="AskUserQuestion", chat=True,
                questions=[{"header": "Fixture", "question": f"Pick {ask_id}", "multiSelect": False,
                            "options": [{"label": "A"}, {"label": "B"}]}], **fields)


def permission(seq, ask_id, *, plan=False):
    return C.ev(seq, "ask", ask_id=ask_id, kind="permission", chat=True,
                tool="ExitPlanMode" if plan else "Bash", summary="Synthetic approval")


def snapshot(steps):
    return F.PROBE.replace("__STEPS__", steps_js([(INSPECT, 0), *steps]))


def history(events, more=False):
    return [{"body": {"events": events, "has_more": more}}]


@unittest.skipUnless(CHROME, "headless Chrome is needed")
class InactiveAskPageTest(unittest.TestCase):
    def page(self, steps, routes):
        out = run_page(snapshot(steps), {"faults": routes}, budget(steps, base=4500),
                       start=f"/agents/#{S0}")
        self.assertNotIn("unfinished", out, out)
        self.assertNotIn("thrown", out, out)
        self.assertNotIn("missing", out, out)
        self.assertEqual(out["errors"], [], out)
        return out

    def assert_inactive(self, state, choices):
        self.assertTrue(state["done"], state)
        self.assertTrue(state["inactive"], state)
        self.assertFalse(state["sent"], state)
        self.assertEqual(state["choices"], [[label, True] for label in choices], state)
        self.assertFalse(state["editing"], state)
        self.assertTrue(state["reason"], state)

    def assert_no_send(self, out, prior_asks=0):
        writes = [(path, body) for method, path, body in out["log"]
                  if method == "POST" and path.endswith(("/ask", "/messages", "/resume", "/keys"))]
        self.assertEqual([path for path, _ in writes], [f"/sessions/{S0}/ask"] * prior_asks, writes)

    def test_orphan_and_done_received_before_older_cards_keep_disabled_choices(self):
        routes = {
            C.FIRST: history([C.ev(100, "ask_orphan", ask_id="detached", text=OLD_NOTE),
                              C.ev(101, "ask_done", ask_id="expired", how="timeout"),
                              C.ev(102, "ask_done", ask_id="answered", how="phone", by_name="別の人"),
                              C.ev(103, "agent_output", text="Latest")], more=True),
            C.OLDER: history([question(10, "detached"), permission(11, "expired"),
                              permission(12, "answered", plan=True),
                              question(13, "old-copy", unverified=True)]),
        }
        out = self.page([
            ("scrollTop()", 0, "document.querySelectorAll('.ask[data-seq]').length === 4"),
            ("out.cards = [10, 11, 12, 13].map(inspectCard); [10, 11, 12, 13].forEach(tryInactive)", 200),
        ], routes)
        detached, expired, answered, unverified = out["cards"]
        self.assert_inactive(detached, ["A", "B"])
        self.assertEqual(detached["reason"], "このカードにはもう回答できません")
        self.assert_inactive(expired, ["許可", "拒否"])
        self.assertEqual(expired["reason"], "時間切れのため回答できません")
        self.assert_inactive(answered, ["許可", "拒否"])
        self.assertIn("別の人", answered["reason"])
        self.assert_inactive(unverified, ["A", "B"])
        self.assert_no_send(out)

    def test_previous_stop_closes_only_earlier_cards_in_a_resumed_session(self):
        routes = {
            C.FIRST: history([C.ev(100, "session_ended", exit_status=0),
                              question(101, "after-resume")], more=True),
            C.OLDER: history([permission(10, "before-stop", plan=True),
                              C.ev(20, "session_ended", exit_status=0)]),
        }
        out = self.page([
            ("scrollTop()", 0, "document.querySelectorAll('.ask[data-seq]').length === 2"),
            ("out.old = inspectCard(10); out.resumed = inspectCard(101); tryInactive(10);"
             f"renderEvent('{S0}', {json.dumps(C.ev(110, 'session_ended', exit_status=0))});"
             "out.stopped = inspectCard(101); tryInactive(101);", 200),
        ], routes)
        self.assert_inactive(out["old"], ["許可", "拒否"])
        self.assertEqual(out["old"]["reason"], "チャット終了のため回答できません")
        self.assertFalse(out["resumed"]["done"])
        self.assertTrue(any(not disabled for _, disabled in out["resumed"]["choices"]))
        self.assert_inactive(out["stopped"], ["A", "B"])
        self.assertEqual(out["stopped"]["reason"], "チャット終了のため回答できません")
        self.assert_no_send(out)

    def test_orphan_flag_in_old_ask_record_does_not_offer_a_new_answer(self):
        out = self.page([
            ("", 0, "document.querySelector('.ask[data-seq]')"),
            ("out.card = inspectCard(1); tryInactive(1)", 200),
        ], {C.FIRST: history([question(1, "flagged", orphan=OLD_NOTE)])})
        self.assert_inactive(out["card"], ["A", "B"])
        self.assertEqual(out["card"]["reason"], "このカードにはもう回答できません")
        self.assert_no_send(out)

    def test_live_orphan_and_timeout_keep_choices_quiet_after_late_sent_event(self):
        out = self.page([
            ("", 0, "document.querySelectorAll('.ask[data-seq]').length === 2"),
            ("out.before = [inspectCard(1), inspectCard(2)];"
             f"renderEvent('{S0}', {json.dumps(C.ev(3, 'ask_orphan', ask_id='a', text=OLD_NOTE))});"
             f"renderEvent('{S0}', {json.dumps(C.ev(4, 'ask_done', ask_id='b', how='timeout'))});"
             f"renderEvent('{S0}', {json.dumps(C.ev(5, 'ask_sent', ask_id='a', text='late A'))});"
             f"renderEvent('{S0}', {json.dumps(C.ev(6, 'ask_sent', ask_id='b', text='late B'))});"
             "out.after = [inspectCard(1), inspectCard(2)]; tryInactive(1); tryInactive(2);", 250),
        ], {C.FIRST: history([question(1, "a"), permission(2, "b", plan=True)])})
        for state in out["before"]:
            self.assertFalse(state["done"])
            self.assertFalse(state["inactive"])
            self.assertTrue(any(not disabled for _, disabled in state["choices"]))
        self.assert_inactive(out["after"][0], ["A", "B"])
        self.assert_inactive(out["after"][1], ["許可", "拒否"])
        self.assertLess(out["after"][0]["height"], out["before"][0]["height"])
        self.assertEqual([state["reason"] for state in out["after"]],
                         ["このカードにはもう回答できません", "時間切れのため回答できません"])
        self.assert_no_send(out)

    def test_late_answer_http_result_cannot_reopen_an_orphan_or_offer_resend(self):
        for status in (200, 503):
            with self.subTest(status=status):
                out = self.page([
                    ("", 0, "document.querySelector('.ask .ask-send')"),
                    (f"const upstream = window.fetch;"
                     f"window.fetch = (url, init) => !String(url).endsWith('/sessions/{S0}/ask')"
                     f" ? upstream(url, init)"
                     " : upstream(url, init).then(response => new Promise(resolve =>"
                     "window.deliverAnswer = () => resolve(response)));"
                     "tap('.ask .ask-opt', 'A'); tap('.ask .ask-send', '送る')", 0, "!!window.deliverAnswer"),
                    (f"renderEvent('{S0}', {json.dumps(C.ev(2, 'ask_orphan', ask_id='a', text=OLD_NOTE))});"
                     "window.deliverAnswer();", 300),
                    ("out.card = inspectCard(1); tryInactive(1);"
                     "out.pending = [...Object.keys(sessionStorage)].some(k => k.endsWith(':a'));", 200),
                ], {C.FIRST: history([question(1, "a")]),
                    C.ASK: [{"status": status, "body": {"text": "Late answer", "waiting": True} if status == 200 else {}}]})
                self.assert_inactive(out["card"], ["A", "B"])
                self.assertEqual(out["card"]["reason"], "このカードにはもう回答できません")
                self.assertFalse(out["pending"])
                self.assert_no_send(out, prior_asks=1)

    def test_timeout_and_orphan_reasons_follow_japanese_english_and_chinese(self):
        for lang, timeout, orphan in (
                ("ja", "時間切れのため回答できません", "このカードにはもう回答できません"),
                ("en", "The time to answer has expired.", "This card no longer accepts answers."),
                ("zh-CN", "已超时，无法作答。", "此卡片已无法作答。")):
            with self.subTest(lang=lang):
                out = self.page([
                    ("", 0, "document.querySelectorAll('.ask[data-seq]').length === 2"),
                    ("out.lang = window.aizaI18n.lang(); out.cards = [inspectCard(1), inspectCard(2)];"
                     "tryInactive(1); tryInactive(2);", 200),
                ], {"GET /prefs": [{"body": {"lang": lang}, "every": True}],
                    C.FIRST: [{"every": True, "body": {"has_more": False, "events": [
                        question(1, "expired"), question(2, "detached"),
                        C.ev(3, "ask_done", ask_id="expired", how="timeout"),
                        C.ev(4, "ask_orphan", ask_id="detached", text=OLD_NOTE),
                    ]}}]})
                self.assertEqual(out["lang"], lang)
                for state in out["cards"]:
                    self.assert_inactive(state, ["A", "B"])
                self.assertEqual(out["cards"][0]["reason"], timeout)
                self.assertEqual(out["cards"][1]["reason"], orphan)
                self.assertNotIn(OLD_NOTE, out["cards"][1]["reason"])
                self.assert_no_send(out)
