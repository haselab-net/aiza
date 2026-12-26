"""The page's side of a question card that becomes words after 15 minutes (test_ask_text has the
backend's): what it says of being touched, and where a half-made or a late answer goes.

    cd tests && testlock python3 -m unittest test_page_ask_text
"""
import json
import unittest

import test_page_chat as C
import test_page_failures as F
from page_run import budget, run_page, steps_js
from test_page_flow import CHROME

S0, S1 = F.S0, F.S1
WATCH, ASK, SEND = (f"/sessions/{S0}/{x}" for x in ("watching", "ask", "messages"))
DONE = C.ev(5, "ask_done", ask_id="q", how="to_text")
OVER = f"renderEvent('{S0}', {json.dumps(DONE)});"
NOTE = "15分答えが無かったので文に替えました"
OTHER = "{ const o = document.querySelector('.ask .ask-other'); o.value = 'ひみつ'; o.dispatchEvent(new Event('input', {bubbles: true})); }"
SEE = "out.box = box().value; out.note = document.querySelector('.ask .ask-note')?.textContent;"


def question(**fields):
    return C.ev(1, "ask", ask_id="q", kind="question", tool="AskUserQuestion", to_text=True, card_hash="h",
                questions=[{"header": "", "question": "どちら?", "multiSelect": False,
                            "options": [{"label": "A"}, {"label": "B"}]}], **fields)


def page_of(*events):
    return {"body": {"events": list(events), "has_more": False}}


@unittest.skipUnless(CHROME, "headless Chrome is needed")
class ToTextPageTest(unittest.TestCase):
    def page(self, steps, routes=None, events=None, first=""):
        """`first`: JS run as each page is read, before anything has been answered."""
        steps = [("", 0, "document.querySelector('.ask') || sessionStorage.getItem('probe-again')")] + steps
        faults = {C.FIRST: events or [dict(page_of(question()), every=True)], **(routes or {})}
        out = run_page(first + F.PROBE.replace("__STEPS__", steps_js(steps)), {"faults": faults}, budget(steps, base=4500),
                       start=f"/agents/#{S0}")
        for bad in ("unfinished", "thrown", "missing"):
            self.assertNotIn(bad, out, out)
        self.assertEqual(out["errors"], [], out)
        return out

    @staticmethod
    def posts(out, path):
        return [b for m, p, b in out["log"] if m == "POST" and p == path]

    def test_the_half_made_answer_goes_to_the_box_and_only_a_flag_is_told(self):
        out = self.page([
            ("tap('.ask .ask-opt', 'B')", 300),
            (OTHER, 300),
            ("type('前からの文')", 200),
            (OVER + SEE, 200),
        ])
        self.assertEqual(out["box"], "前からの文\nどちら?: B — 注: ひみつ")
        self.assertEqual(out["note"], NOTE)
        self.assertEqual((self.posts(out, ASK), self.posts(out, SEND)), ([], []))
        views = self.posts(out, WATCH)
        self.assertTrue(any(v["draft"] is True for v in views), views)
        for v in views:
            self.assertEqual(set(v), {"tab", "seq", "visible", "idle_ms", "draft"})
            self.assertGreaterEqual(v["idle_ms"], 0)
        self.assertNotIn("ひみつ", json.dumps(views, ensure_ascii=False))

    def test_a_touch_is_told_while_a_question_is_open(self):
        out = self.page([
            ("", 7000),
            ("window.dispatchEvent(new WheelEvent('wheel'))", 500),
        ])
        shown = [v for v in self.posts(out, WATCH) if v["visible"]]      # (the last is the page's leaving)
        self.assertEqual([(v["idle_ms"] < 1000, v["draft"]) for v in shown], [(True, False)] * 2)

    def test_the_report_never_takes_the_next_press(self):
        out = self.page([
            ("tap('.ask .ask-opt', 'B'); tap('.ask .ask-opt', 'B'); tap('.ask .ask-opt', 'A')", 300),
            ("out.on = [...document.querySelectorAll('.ask .ask-opt.on')].map((b) => b.textContent);"
             " out.busy = document.querySelectorAll('.ask [aria-busy]').length", 100),
        ])
        self.assertEqual((out["on"], out["busy"]), (["A"], 0))

    def test_nothing_picked_leaves_the_box(self):
        out = self.page([("type('文')", 100), (OVER + SEE, 200)])
        self.assertEqual((out["box"], out["note"]), ("文", NOTE))

    def test_drawn_again_the_half_made_answer_is_there_and_moves_once(self):
        # The chat left and opened again: the card has its picks; closed meanwhile: they are in the box, once.
        out = self.page([
            ("tap('.ask .ask-opt', 'B'); " + OTHER, 300),
            (f"openSession({{id: '{S1}', label: 'x'}})", 1500),
            (f"openSession({{id: '{S0}', label: 'y'}})", 0, "document.querySelector('.ask')"),
            ("out.on = [...document.querySelectorAll('.ask .ask-opt.on')].map((b) => b.textContent);"
             " out.words = document.querySelector('.ask .ask-other').value", 600),
            (f"openSession({{id: '{S1}', label: 'x'}})", 1500),
            (f"openSession({{id: '{S0}', label: 'y'}})", 0, "document.querySelector('.ask.done')"),
            (SEE, 100),
        ], events=[page_of(question()), page_of(question()), page_of(question(unverified=True), DONE)])
        self.assertEqual((out["on"], out["words"]), (["B"], "ひみつ"))
        self.assertEqual((out["box"], out["note"]), ("どちら?: B — 注: ひみつ", NOTE))

    AWAY = [("tap('.ask .ask-opt', 'B'); " + OTHER, 300),
            (f"openSession({{id: '{S1}', label: 'x'}})", 1500),
            (f"openSession({{id: '{S0}', label: 'y'}})", 1500)]
    READ = ("out.box = box().value; out.cards = document.querySelectorAll('.ask').length;"
            " out.kept = Object.entries(sessionStorage).filter(([k]) => /^aiza-(ask|box)-/.test(k))", 100)
    WORDS = "どちら?: B — 注: ひみつ"
    KEPT = [[f"aiza-box-draft::{S0}", WORDS]]

    def test_the_card_past_the_first_page_of_history(self):
        # The audit, 2026-12-24: became words while another chat was open, and 50 events and more since.
        for tail in ([DONE, C.ev(60, "agent_output", text="x")], [C.ev(160, "agent_output", text="x")]):
            with self.subTest(n=len(tail)):
                out = self.page(self.AWAY + [self.READ], events=[
                    page_of(question()), {"body": {"events": tail, "has_more": True}}])
                self.assertEqual((out["cards"], out["box"], out["kept"]), (0, self.WORDS, self.KEPT))

    def test_answered_elsewhere_past_the_first_page_moves_nothing(self):
        out = self.page(self.AWAY + [self.READ], events=[page_of(question()), {"body": {"events": [
            C.ev(5, "ask_done", ask_id="q", how="phone"), C.ev(60, "agent_output", text="x")], "has_more": True}}])
        self.assertEqual((out["box"], out["kept"]), ("", []))

    def test_a_card_still_open_past_the_first_page_keeps_its_draft(self):
        # Codex's async question: its card stays open while the chat goes on for 50 events and more.
        out = self.page(self.AWAY + [self.READ, (f"renderEvent('{S0}', {json.dumps(question())})", 200),
                        ("out.on = [...document.querySelectorAll('.ask .ask-opt.on')].map((b) => b.textContent);"
                         " out.words = document.querySelector('.ask .ask-other').value", 0)], events=[
            page_of(question()), {"body": {"events": [C.ev(160, "agent_output", text="x")], "has_more": True, "open_asks": ["q"]}}])
        self.assertEqual((out["cards"], out["box"], [k for k, _ in out["kept"]]), (0, "", [f"aiza-ask-draft::{S0}:q"]))
        self.assertEqual((out["on"], out["words"]), (["B"], "ひみつ"))

    def test_moved_words_stay_until_sent(self):
        # Another chat and back: there again, once, as edited since; sent: gone.
        out = self.page([
            ("tap('.ask .ask-opt', 'B')", 200), (OVER, 200),
            ("type('どちら?: B です')", 200),
            (f"openSession({{id: '{S1}', label: 'x'}})", 1500),
            ("out.other = box().value", 50),
            (f"openSession({{id: '{S0}', label: 'y'}})", 1500),
            ("out.back = box().value; sendBtn().click()", 1500), self.READ,
        ], events=[page_of(question()), page_of(question(), DONE)])
        self.assertEqual((out["other"], out["back"]), ("", "どちら?: B です"))
        self.assertEqual([b["text"] for b in self.posts(out, SEND)], ["どちら?: B です"])
        self.assertEqual((out["box"], out["kept"]), ("", []))

    def test_a_reloaded_page_has_them(self):
        out = self.page([
            (f"sessionStorage.setItem('aiza-box-draft::{S0}', '前の文'); openSession({{id: '{S1}', label: 'x'}})", 1500),
            (f"openSession({{id: '{S0}', label: 'y'}})", 1500), self.READ,
        ])
        self.assertEqual(out["box"], "前の文")

    def test_moved_words_not_sent_stay_and_emptied_ones_go(self):
        out = self.page([
            ("tap('.ask .ask-opt', 'B')", 200), (OVER, 200),
            ("sendBtn().click()", 1500), self.READ,
            ("out.failed = [out.box, out.kept.length]; type('')", 200), self.READ,
        ], {"POST " + SEND: [{"status": 502, "body": {"error": "x"}}]})
        self.assertEqual((out["failed"], out["box"], out["kept"]), (["どちら?: B", 1], "", []))

    # The leak review: nothing of a card that is over, and nothing of a protected chat once its window closed.
    ALL = ("out.kept = Object.entries(sessionStorage).filter(([k]) => /^aiza-(ask|box|copy)-/.test(k) && k !== 'aiza-copy-tiers').map(([k]) => k);"
           " out.tiers = Object.keys(ui.copies.tiers())", 50)

    def test_a_card_over_that_is_not_drawn_leaves_nothing(self):
        put = "".join(f"sessionStorage.setItem('aiza-ask-{k}::{S0}:z', '[[\"問\",[\"A\"],\"\"]]');" for k in ("draft", "pending"))
        for how, box in (("phone", ""), ("terminal", ""), ("timeout", ""), ("to_text", "問: A")):
            with self.subTest(how=how):
                over = C.ev(9, "ask_done", ask_id="z", how=how)
                out = self.page([(put + f"renderEvent('{S0}', {json.dumps(over)});", 200), ("out.box = box().value", 0), self.ALL])
                self.assertEqual((out["box"], out["kept"]), (box, [f"aiza-box-draft::{S0}"] if box else []))

    def test_a_protected_chats_copies_go_with_its_window(self):
        kinds = {"root": ({"preset": "root-shell", "tmux_location": "root"}, ("root",)),
                 "mail": ({"preset": "mail-shell", "tmux_location": "container"}, ("root", "host")),
                 "host": ({"preset": "host-shell", "tmux_location": "host"}, ("root", "host")),
                 "dev": ({"preset": "shell", "tmux_location": "container"}, ("root", "host", None)),
                 "home": ({"preset": "claude-tui-home1", "tmux_location": "ssh:home1"}, ("root", "host"))}
        for name, (meta, opens) in kinds.items():
            for tier in ("root", "host", None):
                with self.subTest(place=name, tier=tier):
                    badge = lambda t: ("updateUnlockBadge(" + ("{unlocked: false}" if t is None else
                                       f"{{unlocked: true, tier: '{t}', expires_at: Date.now() / 1000 + 600}}") + ");")
                    out = self.page([
                        # (the page asks for the passkey by itself when a window closes, and the harness's works)
                        ("pollUnlockStatus = () => {}; autoAskPasskey = () => {}; " + badge("root")
                         + f"openSession({{id: '{S0}', label: 'y', alive: true, ...{json.dumps(meta)}}})", 1500),
                        (badge("root") + "tap('.ask .ask-opt', 'B'); " + OTHER
                         + f"ui.copies.keep('aiza-box-draft::{S0}', '文')", 100),
                        self.ALL, ("out.before = out.kept.length; " + badge(tier), 50), self.ALL,
                        ("tap('.ask .ask-opt', 'A')", 50), ("out.first = out.kept.length", 0), self.ALL,
                    ])
                    want = 2 if tier in opens else 0
                    self.assertEqual((out["before"], out["first"], len(out["kept"])), (2, want, want), out)
                    self.assertEqual(len(out["tiers"]), 0 if name == "dev" else want)

    @staticmethod
    def reloaded(before, go="location.reload()"):
        """A step that does `before` and leaves the page, once: the page read again runs all the steps anew."""
        return ("if (!sessionStorage.getItem('probe-again')) { sessionStorage.setItem('probe-again', '1'); " + before + go + "; }", 3000)

    def test_a_page_read_again_shows_a_protected_chats_copies_only_once_its_window_is_known_open(self):
        # The leak check, 2026-12-24: the page slept with the copies, the window closed, the page was read again.
        box, ask, gone = f"aiza-box-draft::{S0}", f"aiza-ask-draft::{S0}:q", f"aiza-ask-draft::{S0}:z"
        kept = {box: "前の文", ask: json.dumps([["どちら?", ["B"], ""]]), gone: json.dumps([["問", ["A"], ""]])}
        look = lambda n: (f"out.{n} = [box().value, [...document.querySelectorAll('.ask .ask-opt.on')].map((b) => b.textContent),"
                          " Object.keys(sessionStorage).filter((k) => /^aiza-(ask|box)-/.test(k)).sort()]", 50)
        for tier in ("root", None):
            with self.subTest(tier=tier):
                status = {"ok": True, "unlocked": bool(tier), "tier": tier, "expires_at": 4102444800 if tier else None}
                faults = {"GET /unlock/status": [{"status": 502, "body": {}}, {"every": True, "body": status}]}
                put = "".join(f"sessionStorage.setItem({json.dumps(k)}, {json.dumps(v)});" for k, v in
                              {**kept, "aiza-copy-tiers": json.dumps(dict.fromkeys(kept, "root"))}.items())
                out = self.page([
                    look("early"),
                    self.reloaded(put, "fetch('/agents/api/__faults', {method: 'POST', body: "
                                  + json.dumps(json.dumps(faults)) + "}).then(() => location.reload())"),
                    ("", 3000), look("late"),
                ], first="autoAskPasskey = () => {};")       # (the list's own asking would open the window here)
                self.assertEqual(out["early"], ["", [], sorted(kept)])          # not known yet: not shown, not lost
                self.assertEqual(out["late"], ["前の文\n問: A", ["B"], [ask, box]] if tier else ["", [], []])

    def test_words_from_a_card_go_after_the_ones_kept_before(self):
        # The history can come before the box has its kept words back.
        out = self.page([
            (f"sessionStorage.setItem('aiza-box-draft::{S0}', '前の文'); ui.resetDraft(); ui.toBox('{S0}', null, '後の文')", 100),
            self.READ,
        ])
        self.assertEqual((out["box"], out["kept"]), ("前の文\n後の文", [[f"aiza-box-draft::{S0}", "前の文\n後の文"]]))

    def test_logging_out_leaves_none(self):
        put = "".join(f"sessionStorage.setItem('{k}', 'x');" for k in (
            f"aiza-box-draft::{S1}", f"aiza-ask-draft::{S1}:z", f"aiza-ask-pending::{S1}:z", "aiza-copy-tiers"))
        out = self.page([
            self.reloaded("tap('.ask .ask-opt', 'B'); " + put + "ui.confirm = async () => true; const real = window.fetch;"
                          " window.fetch = (u, ...a) => { if (String(u).endsWith('/agents/logout')) sessionStorage.setItem('probe-out', '1');"
                          " return real(u, ...a); };", "document.getElementById('logout-btn').click()"),
            ("out.asked = sessionStorage.getItem('probe-out');"
             " out.left = Object.keys(sessionStorage).filter((k) => /^aiza-(ask|box|copy)-/.test(k))", 0),
        ])
        self.assertEqual((out["asked"], out["left"]), ("1", []))

    LATE = {"status": 410, "body": {"error": "もう答えられません", "to_text": True}}

    def test_an_answer_too_late_goes_as_a_message(self):
        out = self.page([
            ("tap('.ask .ask-opt', 'B'); tap('.ask .ask-send', '送る')", 1500),
            (SEE, 100),
        ], {"POST " + ASK: [self.LATE]})
        sent = self.posts(out, SEND)
        self.assertEqual([(b["text"], b["submit"], b["wait_ready"]) for b in sent], [("どちら?: B", True, True)])
        self.assertNotIn("typed", sent[0])
        self.assertEqual((out["box"], out["note"]), ("", NOTE))

    def test_a_late_answer_that_cannot_go_is_in_the_box(self):
        out = self.page([
            ("tap('.ask .ask-opt', 'B'); tap('.ask .ask-send', '送る')", 1500),
            (SEE, 100),
            self.READ,
        ], {"POST " + ASK: [self.LATE], "POST " + SEND: [{"status": 503, "body": {"error": "x", "not_ready": True}}]})
        self.assertEqual((len(self.posts(out, SEND)), out["box"]), (1, "どちら?: B"))
        self.assertEqual(out["kept"], [[f"aiza-box-draft::{S0}", "どちら?: B"]])

    def test_the_card_over_while_the_answer_is_on_its_way(self):
        # ask_done came by the stream first, then the 410: one message, nothing in the box.
        out = self.page([
            ("tap('.ask .ask-opt', 'B'); tap('.ask .ask-send', '送る'); " + OVER, 1500),
            (SEE, 100),
        ], {"POST " + ASK: [self.LATE]})
        self.assertEqual([b["text"] for b in self.posts(out, SEND)], ["どちら?: B"])
        self.assertEqual((out["box"], out["note"]), ("", NOTE))

    def test_an_answer_that_was_taken_leaves_nothing(self):
        out = self.page([
            ("tap('.ask .ask-opt', 'B'); tap('.ask .ask-send', '送る')", 800),
            (SEE + "out.kept = Object.keys(sessionStorage).filter((k) => k.startsWith('aiza-ask-'))", 100),
        ], {"POST " + ASK: [{"body": {"text": "B"}}]})
        self.assertEqual((out["box"], out["kept"], self.posts(out, SEND)), ("", [], []))


if __name__ == "__main__":
    unittest.main()
