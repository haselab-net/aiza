"""Every way to answer the question and permission cards, checked through to
what Claude is given (2026-12-06, the user).

Each combination goes through the real parts: the card is made by
aiza-ask-hook's main() from Claude Code's tool_input (as Claude Code runs it)
and the backend's ask_hook; the page (headless Chrome, 420px wide = phone
width) is given that card and answered; the backend's ask_answer takes exactly
what the page posted; the hook prints what Claude gets. The page's posts and
the hook's stdout are compared with a model of the rules (expect()).
"Claude に届く中身" is updatedInput: the questions as Claude sent them
(previews included) plus answers. There is no separate notes field: その他 is
in the answer's text, 「A, B — 注: …」.

The table (✓ = in this file, → = another file, ✗ = left out, with why)

| 軸 | 値 | 試験 |
|---|---|---|
| 問いの数 | 1・2・3・4 | ✓ GRID |
| 単一/複数選択 | 全部単一・全部複数・交互(2問以上) | ✓ GRID |
| preview | なし・あり(4択全部) | ✓ GRID(画面に出る数、hook の updatedInput に残る) |
| 答え方 | 選択だけ・選択+その他・その他だけ・何も選ばない・一部だけ(Q1 だけ、2問以上) | ✓ GRID |
| 送り方 | カードの送る・その他の欄で Enter・入力欄の実行(文あり)・入力欄の Enter(文あり)・入力欄の送信(文あり)・入力欄の実行(文なし) | ✓ GRID |
| hook の型 | PermissionRequest(perm)・PreToolUse(pre、bypassPermissions) | ✓ 届いた答えごとに両方 |
| 答えが揃わない | 送られない・欠けた問いに印・入力欄は空・/messages へは何も出ない | ✓ GRID |
| スマホ幅 | 420px で横にはみ出さない・送るが画面内 | ✓ GRID(全部の組み合わせで) |
| 許可のカード | 許可・このセッション中は許可・拒否(理由あり/なし)・答えずにチャットで書く・端末で答える | ✓ PermissionCards(画面→backend→hook) |
| 許可のカード+入力欄 | 文あり→/messages(typed)で「答えずにチャットで書く」= deny+interrupt。文なしの実行も同じ | ✓ PermissionCards(今の決まりとして固定。下の注) |
| 問いのカードの 答えずにチャットで書く・端末で答える | dismiss→deny+interrupt / terminal→何も出さない | ✓ PermissionCards |
| 場所 | devbox(container)・新着の箱(container・mail)・root・host | ✓ Places(問い・許可・拒否・dismiss、hook まで。container の許可は /ask-check の記録で) |
| 場所: ssh の機械 | aiza-ask-hook-remote の署名つきの答え | → test_ask_remote(許可・問い・その他+preview の2問・拒否の理由・dismiss・このセッション中は許可) |
| 別の端末/タブで同時に | 2つ目の答えは1つ目の文を返し、hook には1つ目だけ | ✓ Twice |
| 読み直し | 送った後に読み直して同じ答えを送り直す → 2度目は届かない / 届かなかった答えを送り直す | ✓ Twice / → test_page_chat「an answer that never arrived」 |
| 古いタブ(前の版の js) | カードの hash が無い・違う答えは断る(読み直しを促す)。前の形の答え(選択だけ・その他だけの文字列)はそのまま届く | ✓ OldTab |
| 古いタブ: 入力欄の文 | 前の版の js は入力欄の文を /messages に送る → 「答えずにチャットで書く」になる | ✗ 古い js は直せない。ページが新しい版を見つけると「読み直す」を出す(page.js checkVersion)。この試験の偽のサーバーは ETag を出さないので画面の試験は無し |
| カードの後でセッションが止まる | Stop でカードを閉じる → 後の答えは「もう答えられません」、hook へは何も書かない | ✓ Stopped / → test_page_chat「a card no longer open」(画面) |
| 再開・backend の再起動 | 前のカードを見つけ直して答えられる | → test_ask_hook test_found_again_after_a_restart・test_a_containers_card_still_answers_after_a_restart |
| 解錠 | root の窓が閉じていれば解錠を求め、断られたらカードを残す | → test_page_chat「locked, the passkey refused, then given」、test_ask_hook test_outside_the_sandbox_the_answer_needs_the_unlock_window |
| Codex | 許可・拒否だけ(問いは端末) | → test_ask_hook(codex の output) |
| 15分答えが無い | 質問のカードを文に替える(協力か子を持つチャットだけ)= 理由つきの deny、止めない。許可のカードは替えない | ✓ ToText(場所ごと、perm・pre)/ → test_ask_text(時刻・書きかけ・同時の答え・再起動・会話だけ・ssh)、test_page_ask_text(画面) |
| 共有の閲覧者 | ボタンは押せない | → test_page_chat(既存) |

12-05〜06 の不具合の回帰(名指し): test_regression_1205_send_could_not_be_pressed(複数選択だけ・何も選ばない
→ 送るが押せて「(選択なし)」が届く)、test_regression_1205_box_words_were_a_rejection(入力欄の文はカードの
その他になり /messages へ出ない)、test_regression_1206_other_only_then_empty_run(その他だけ+空の実行)、
test_regression_1205_previews_dropped(preview が画面に出て、Claude への updatedInput に残る)。

注: 許可のカードが開いているときの入力欄は、文があってもなくても「答えずにチャットで書く」(拒否して止める)。
端末の Enter のように選ばれている選択肢を押すことはない(安全側)。

    cd tests && python3 -m unittest test_card_matrix
"""
import contextlib
import io
import itertools
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import test_page_failures as F
from test_ask_hook import CONV, H
from test_page_flow import CHROME
from test_shared_search import B

S0 = F.S0
FIRST = F.PAGE + "?limit=50"
SID = "cccccccccc01"   # each Chain its own (the backend keeps per-session caches)
_n = itertools.count(1)
NOTE = "注: "          # chat.ask_note_prefix
NONE = "(選択なし)"     # chat.ask_none_picked
BOX = "箱の文"

NQ = (1, 2, 3, 4)
KINDS = ("single", "multi", "mixed")
PREVIEWS = (False, True)
ANSWERS = ("pick", "pick+other", "other", "none", "partial")
SENDS = ("card", "card-enter", "run-text", "enter-text", "sendbtn-text", "run-empty")


def combos():
    for nq, kind, pv, ans, send in itertools.product(NQ, KINDS, PREVIEWS, ANSWERS, SENDS):
        if nq == 1 and kind == "mixed" or nq == 1 and ans == "partial":
            continue        # the same as single/multi, and as pick
        yield nq, kind, pv, ans, send


def multi_of(kind, i):
    return kind == "multi" or kind == "mixed" and i % 2 == 1


def tool_input(nq, kind, pv):
    """AskUserQuestion's input as Claude sends it."""
    return {"questions": [{"question": f"問{i}は?", "header": f"H{i}", "multiSelect": multi_of(kind, i),
                           "options": [dict({"label": f"q{i}o{k}", "description": f"説明{k}"},
                                            **({"preview": f"+----+\n|q{i}o{k}|\n+----+"} if pv else {}))
                                       for k in range(4)]} for i in range(nq)]}


def answered(ans, i):
    """(picked, その他) a question is given before the send."""
    if ans == "partial":
        ans = "pick" if i == 0 else "none"
    picks = {"pick": True, "pick+other": True}.get(ans, False)
    return picks, (f"メモ{i}" if ans in ("pick+other", "other") else "")


def expect(nq, kind, ans, send):
    """What the page posts as answers (None: nothing posted), and how many
    questions are marked missing when nothing is posted."""
    picks, other = [], []
    for i in range(nq):
        p, o = answered(ans, i)
        picks.append([f"q{i}o1", f"q{i}o2"] if p and multi_of(kind, i) else [f"q{i}o1"] if p else [])
        other.append(o)
    if send.endswith("-text"):
        # into the first question with nothing picked or written, else the last (chat.js takeText)
        j = next((i for i in range(nq) if not picks[i] and not other[i]), nq - 1)
        other[j] = f"{other[j]} {BOX}" if other[j] else BOX

    def value(i):
        p = ", ".join(picks[i])
        if p and other[i]:
            return f"{p} — {NOTE}{other[i]}"
        return p or other[i] or (NONE if multi_of(kind, i) else "")
    vals = [value(i) for i in range(nq)]
    if all(vals):
        return {f"問{i}は?": vals[i] for i in range(nq)}, 0
    return None, sum(1 for v in vals if not v)


def answer_js(nq, kind, ans):
    js = []
    for i in range(nq):
        p, o = answered(ans, i)
        if p:
            js.append(f"tap('.ask .ask-opt', 'q{i}o1');")
            if multi_of(kind, i):
                js.append(f"tap('.ask .ask-opt', 'q{i}o2');")
        if o:
            js.append(f"{{ const o = document.querySelectorAll('.ask .ask-other')[{i}]; o.value = '{o}'; o.dispatchEvent(new Event('input')); }}")
    return " ".join(js)


SEND_JS = {
    "card": "tap('.ask .ask-send', '送る')",
    "card-enter": "{ const os = document.querySelectorAll('.ask .ask-other'); os[os.length - 1].dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })); }",
    "run-text": f"document.getElementById('text').value = '{BOX}'; document.getElementById('run-btn').click()",
    "enter-text": f"{{ const b = document.getElementById('text'); b.value = '{BOX}'; b.dispatchEvent(new KeyboardEvent('keydown', {{ key: 'Enter', bubbles: true }})); }}",
    "sendbtn-text": f"document.getElementById('text').value = '{BOX}'; document.getElementById('send-btn').click()",
    "run-empty": "document.getElementById('text').value = ''; document.getElementById('run-btn').click()",
}
LAYOUT = ("out.previews = document.querySelectorAll('.ask .ask-preview').length;"
          " out.wide = document.documentElement.scrollWidth - document.documentElement.clientWidth;"
          " out.goRight = Math.round(document.querySelector('.ask .ask-send').getBoundingClientRect().right - document.documentElement.clientWidth);")
STATE = ("out.lacking = document.querySelectorAll('.ask .ask-q.missing').length;"
         " out.closed = !!document.querySelector('.ask.done, .ask.sent'); out.box = document.getElementById('text').value")
OK_POSTS = {f"POST /sessions/{S0}/ask": [{"every": True, "body": {"text": "答えた"}}],
            f"POST /sessions/{S0}/messages": [{"every": True, "body": {"ok": True}}]}


def page_faults(page_ev):
    return {FIRST: [{"body": {"events": [dict(page_ev, seq=1)], "has_more": False}}], **OK_POSTS}


def posts(out, path):
    return [b for m, p, b in out["log"] if m == "POST" and p == path]


class Chain:
    """One card through the real parts in this process: aiza-ask-hook's main()
    (as Claude Code runs it), the backend's ask_hook and ask_answer, and the
    hook's stdout. place: the session's tmux_location; mail: an Email box's."""

    def __init__(self, place="container", mail=False, *, legacy_touch=False):
        global SID
        SID = f"cc{next(_n):010d}"
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name) / "home" / ".aiza-state" / "sessions"
        self.dir = base / SID
        self.dir.mkdir(parents=True, mode=0o700)
        for p in (self.dir, base, base.parent, base.parent.parent):
            p.chmod(0o700)
        meta = {"id": SID, "claude_session_id": CONV, "tmux_location": place}
        if mail:
            meta["preset"] = "mail-tui"
        (self.dir / "meta.json").write_text(json.dumps(meta))
        self.place, self.mail = place, mail
        self.legacy_touch = legacy_touch
        self.talkto = self.dir / B.TALKTO_FILENAME
        self.unlocks = []
        self.window_generation = "a" * 48

    def __enter__(self):
        self.saved = {k: getattr(B, k) for k in (
            "session_dir", "send_push_notification", "set_task", "_ask_open", "ASK_ORDER_WAIT", "_task_push_later",
            "ASK_ANSWERS_DIR", "_ask_seen", "_ask_sent", "ASK_TAKE_WAIT", "require_unlock_if_outside_sandbox",
            "_unlockd_call",
            "MAIL_PRESETS", "MAIL_TREE_PRESETS", "_meta_fits_root")}
        self.req_saved = {k: getattr(B._REQ, k, None) for k in ("unlock_key", "window_generation")}
        # a root/host/Email session's meta lives in its own tree (_meta_fits_root, test_backend_access); here, one folder
        B._meta_fits_root = lambda sdir, meta: True
        B.session_dir = lambda sid: self.dir.parent / sid
        B.send_push_notification = lambda *a, **k: None
        B._task_push_later = lambda *a, **k: None
        B.set_task = lambda *a, **k: True
        B._ask_open, B._ask_seen, B._ask_sent = {}, {}, {}
        B.ASK_ORDER_WAIT = 0.05
        B.ASK_TAKE_WAIT = 30
        B.ASK_ANSWERS_DIR = Path(self.tmp.name) / "ask-answers"
        # Exercise the real browser-only touch/authz path in ask_answer. A
        # generationless legacy daemon success must fail closed for root/host.
        B._REQ.unlock_key = "fixture-browser-key"
        B._REQ.window_generation = self.window_generation
        B._unlockd_call = self.unlockd_call
        B.MAIL_PRESETS = B.MAIL_TREE_PRESETS = {"mail-tui"}
        B._next_seq.pop(SID, None)
        self.hsaved = (H._th.read_payload, H._th.nested, H.signal.signal, H.root_window_open, H.in_container,
                       H.backend_answer, os.environ.get("AIZA_TALKTO"), sys.argv)
        H._th.nested = lambda: False
        H.signal.signal = lambda *a: None
        H.root_window_open = lambda _t, tiers=("root",), **_kw: True
        H.in_container = lambda: self.place == "container"
        peer = "mail" if self.mail else "devbox"
        H.backend_answer = lambda _t, ask_id, h=None: B.ask_check(peer, {"session": SID, "id": ask_id, "ask_hash": h}).get("answer")
        os.environ["AIZA_TALKTO"] = str(self.talkto)
        return self

    def unlockd_call(self, verb, **fields):
        if verb == "touch":
            self.unlocks.append(fields.get("tier"))
            result = {"ok": True, "unlocked": True, "tier": fields.get("tier")}
            if fields.get("generation") not in (None, self.window_generation):
                return {"ok": False, "error": "generation mismatch"}
            if not self.legacy_touch:
                result["generation"] = self.window_generation
            return result
        if verb == "authz":
            generation = fields.get("generation")
            return {"ok": generation == self.window_generation,
                    "generation": self.window_generation,
                    "expires_at": time.time() + 60}
        return {"ok": False, "error": "unexpected fixture verb"}

    def __exit__(self, *exc):
        for k, v in self.saved.items():
            setattr(B, k, v)
        for k, v in self.req_saved.items():
            if v is None:
                if hasattr(B._REQ, k):
                    delattr(B._REQ, k)
            else:
                setattr(B._REQ, k, v)
        (H._th.read_payload, H._th.nested, H.signal.signal, H.root_window_open, H.in_container,
         H.backend_answer, env, sys.argv) = self.hsaved
        if env is None:
            os.environ.pop("AIZA_TALKTO", None)
        else:
            os.environ["AIZA_TALKTO"] = env
        B._next_seq.pop(SID, None)
        self.tmp.cleanup()

    def events(self):
        p = self.dir / "events.jsonl"
        return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []

    def card(self, mode, payload, answer_of, after_card=None):
        """Runs the hook for `payload`; answer_of(page_ev) gives the page's
        POST /ask bodies (each one posted in turn; ask_answer's replies kept).
        Returns (the hook's stdout as JSON or None, the replies, page_ev)."""
        for f in (self.talkto, self.dir / B.TALKTO_STATUS_FILENAME):
            f.unlink(missing_ok=True)
        H._th.read_payload = lambda: payload
        sys.argv = ["aiza-ask-hook", mode]
        buf = io.StringIO()

        def go():
            with contextlib.redirect_stdout(buf):
                H.main()
        t = threading.Thread(target=go)
        t.start()
        req = None
        deadline = time.time() + 10
        while req is None and t.is_alive() and time.time() < deadline:
            if self.talkto.exists():
                req = next((json.loads(l) for l in self.talkto.read_text().splitlines() if '"ask"' in l), None)
            if req is None:
                time.sleep(0.02)
        if req is None:
            t.join(1)
            raise AssertionError("the hook asked nothing")
        try:
            return self._answer(t, buf, req, answer_of, after_card)
        except BaseException:
            B._ask_write_status(str(self.talkto), req["id"], "answer", {"terminal": True})   # never leave the hook running
            t.join(10)
            raise

    def _answer(self, t, buf, req, answer_of, after_card):
        B.ask_hook(SID, str(self.talkto), req["id"], req["ask"])
        ev = [e for e in self.events() if e.get("type") == "ask" and e.get("ask_id") == req["id"]][-1]
        page_ev = dict(ev, card_hash=B._ask_hash(B._ask_host_card(SID, req["id"])))
        if after_card:
            after_card(req["id"])
        replies = []
        for body in answer_of(page_ev):
            try:
                body = dict(body, ask_id=req["id"])
                body.setdefault("card_hash", page_ev["card_hash"])
                replies.append(B.ask_answer(SID, body))
            except (LookupError, ValueError, B.UnlockRequired) as e:
                replies.append(e)
        if not any(isinstance(r, str) for r in replies):
            B._ask_write_status(str(self.talkto), req["id"], "answer", {"terminal": True})   # let the hook go
        t.join(10)
        assert not t.is_alive(), "the hook did not end"
        text = buf.getvalue().strip()
        return (json.loads(text) if text else None), replies, page_ev


def question_payload(mode, inp):
    return {"tool_name": "AskUserQuestion", "tool_input": inp, "session_id": CONV,
            "permission_mode": "bypassPermissions" if mode == "pre" else "default",
            "hook_event_name": "PreToolUse" if mode == "pre" else "PermissionRequest"}


PERM_PAYLOAD = {"tool_name": "Bash", "tool_input": {"command": "make test"}, "session_id": CONV, "permission_mode": "default",
                "hook_event_name": "PermissionRequest",
                "permission_suggestions": [{"type": "addRules", "rules": [{"toolName": "Bash"}], "behavior": "allow",
                                            "destination": "localSettings"}]}


def given_input(out):
    """(behavior, updatedInput) from the hook's stdout, either event."""
    h = out["hookSpecificOutput"]
    if "decision" in h:
        return h["decision"]["behavior"], h["decision"].get("updatedInput")
    return h["permissionDecision"], h.get("updatedInput")


def shape_event(nq, kind, pv):
    """The card the page is given for this shape, made by the real hook and backend."""
    with Chain() as c:
        got = {}
        c.card("perm", question_payload("perm", tool_input(nq, kind, pv)), lambda ev: got.setdefault("ev", ev) and [])
        return got["ev"]


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class CardMatrixTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        shapes = {(nq, kind, pv) for nq, kind, pv, _a, _s in combos()}
        cls.events = {s: shape_event(*s) for s in sorted(shapes)}
        grid = list(combos())
        cases = []
        for nq, kind, pv, ans, send in grid:
            steps = [(LAYOUT + " " + answer_js(nq, kind, ans), 100), (SEND_JS[send], 800), (STATE, 100)]
            cases.append((page_faults(cls.events[(nq, kind, pv)]), steps))
        with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as pool:
            cls.pages = dict(zip(grid, pool.map(lambda v: F.PageFailureTest.run_case(*v), cases)))
        # What Claude is given for every distinct answer the page posted: both hook events.
        cls.claude = {}
        for (nq, kind, pv, ans, send), out in cls.pages.items():
            sent = posts(out, f"/sessions/{S0}/ask")
            if len(sent) != 1:
                continue
            key = (nq, kind, pv, json.dumps(sent[0]["answer"], ensure_ascii=False, sort_keys=True))
            if key in cls.claude:
                continue
            inp = tool_input(nq, kind, pv)
            res = {}
            for mode in ("perm", "pre"):
                with Chain() as c:
                    out_h, replies, _ = c.card(mode, question_payload(mode, inp), lambda ev, a=sent[0]["answer"]: [{"answer": a}])
                res[mode] = (out_h, replies)
            cls.claude[key] = res

    def test_every_combination_through_to_claude(self):
        n = 0
        for combo, out in self.pages.items():
            nq, kind, pv, ans, send = combo
            with self.subTest(combo=combo):
                self.assertNotIn("unfinished", out)
                self.assertNotIn("thrown", out)
                self.assertNotIn("missing", out)
                self.assertEqual(out["errors"], [])
                want, lacking = expect(nq, kind, ans, send)
                sent = posts(out, f"/sessions/{S0}/ask")
                self.assertEqual(posts(out, f"/sessions/{S0}/messages"), [])     # never a typed message: no rejection
                self.assertEqual(out["previews"], 4 * nq if pv else 0)
                self.assertLessEqual(out["wide"], 0)                              # phone width
                self.assertLessEqual(out["goRight"], 0)
                if send.endswith("-text"):
                    self.assertEqual(out["box"], "")                              # the words went to the card
                if want is None:
                    self.assertEqual(sent, [])
                    self.assertEqual((out["lacking"], out["closed"]), (lacking, False))
                    continue
                self.assertEqual([b["answer"] for b in sent], [{"answers": want}])
                self.assertEqual(sent[0]["card_hash"], self.events[(nq, kind, pv)]["card_hash"])
                key = (nq, kind, pv, json.dumps(sent[0]["answer"], ensure_ascii=False, sort_keys=True))
                inp = tool_input(nq, kind, pv)
                for mode, (out_h, replies) in self.claude[key].items():
                    self.assertEqual(replies, [" / ".join(want.values())])
                    self.assertEqual(given_input(out_h), ("allow", dict(inp, answers=want)), mode)
                n += 1
        self.assertGreater(n, 300)

    def got(self, nq, kind, pv, ans, send):
        return self.pages[(nq, kind, pv, ans, send)]

    def claude_for(self, nq, kind, pv, answers):
        res = self.claude[(nq, kind, pv, json.dumps({"answers": answers}, ensure_ascii=False, sort_keys=True))]
        return {mode: given_input(o)[1]["answers"] for mode, (o, _r) in res.items()}

    def test_regression_1205_send_could_not_be_pressed(self):
        # 12-05: multi-select questions only, nothing picked: 送る did nothing
        for nq in NQ:
            out = self.got(nq, "multi", False, "none", "card")
            want = {f"問{i}は?": NONE for i in range(nq)}
            self.assertEqual([b["answer"] for b in posts(out, f"/sessions/{S0}/ask")], [{"answers": want}])
            self.assertEqual(self.claude_for(nq, "multi", False, want), {"perm": want, "pre": want})

    def test_regression_1205_box_words_were_a_rejection(self):
        # 12-05: words in the chat's box closed the card as 「答えずにチャットで書く」 (a rejection)
        for send in ("run-text", "enter-text", "sendbtn-text"):
            out = self.got(1, "single", False, "pick", send)
            self.assertEqual(posts(out, f"/sessions/{S0}/messages"), [])
            want = {"問0は?": f"q0o1 — {NOTE}{BOX}"}
            self.assertEqual([b["answer"] for b in posts(out, f"/sessions/{S0}/ask")], [{"answers": want}])
            self.assertEqual(self.claude_for(1, "single", False, want), {"perm": want, "pre": want})

    def test_regression_1206_other_only_then_empty_run(self):
        # 12-06: only その他 written, then the box's 実行 with the box empty: rejected
        for kind in ("single", "multi"):
            out = self.got(1, kind, False, "other", "run-empty")
            self.assertEqual(posts(out, f"/sessions/{S0}/messages"), [])
            want = {"問0は?": "メモ0"}
            self.assertEqual([b["answer"] for b in posts(out, f"/sessions/{S0}/ask")], [{"answers": want}])
            self.assertEqual(self.claude_for(1, kind, False, want), {"perm": want, "pre": want})

    def test_regression_1205_previews_dropped(self):
        # 12-05: options' previews were not on the card, nor left in what Claude got back
        out = self.got(2, "single", True, "pick", "card")
        self.assertEqual(out["previews"], 8)
        self.assertEqual([o.get("preview") for o in self.events[(2, "single", True)]["questions"][0]["options"]],
                         [f"+----+\n|q0o{k}|\n+----+" for k in range(4)])
        want = {"問0は?": "q0o1", "問1は?": "q1o1"}
        res = self.claude[(2, "single", True, json.dumps({"answers": want}, ensure_ascii=False, sort_keys=True))]
        for mode, (o, _r) in res.items():
            self.assertEqual(given_input(o)[1]["questions"], tool_input(2, "single", True)["questions"], mode)


PERM_STEPS = {
    "allow": ("tap('.ask .ask-go', '許可')", {"behavior": "allow"}),
    "allow-session": ("tap('.ask .ask-opt', 'このチャット中は許可')", {"behavior": "allow", "session": True}),
    "deny-reason": ("{ const w = document.querySelector('.ask .ask-other'); w.value = 'やめて'; tap('.ask .ask-no', '拒否'); }",
                    {"behavior": "deny", "message": "やめて"}),
    "deny": ("tap('.ask .ask-no', '拒否')", {"behavior": "deny", "message": ""}),
    "dismiss": ("document.querySelector('.ask .ask-dismiss').click()", {"dismiss": True}),
    "box-text": (f"document.getElementById('text').value = '{BOX}'; document.getElementById('run-btn').click()", None),
    "box-empty": ("document.getElementById('text').value = ''; document.getElementById('run-btn').click()", None),
}


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PermissionCardsTest(unittest.TestCase):
    """The permission card and the question card's two other ways out: the
    page's post, and what the hook prints for it."""

    @classmethod
    def setUpClass(cls):
        with Chain() as c:
            got = {}
            c.card("perm", PERM_PAYLOAD, lambda ev: got.setdefault("ev", ev) and [])
        cls.ev = got["ev"]
        cls.qev = shape_event(1, "single", False)
        cases = {k: (page_faults(cls.ev), [(js, 800)]) for k, (js, _w) in PERM_STEPS.items()}
        cases["q-dismiss"] = (page_faults(cls.qev), [("document.querySelector('.ask .ask-dismiss').click()", 800)])
        cases["q-terminal"] = (page_faults(dict(cls.qev, terminal=False)), [("tap('.ask .ask-term', '端末で答える')", 800)])
        with ThreadPoolExecutor(max_workers=4) as pool:
            cls.pages = dict(zip(cases, pool.map(lambda v: F.PageFailureTest.run_case(*v), cases.values())))

    def hook_for(self, payload, body, mode="perm"):
        with Chain() as c:
            out, replies, _ = c.card(mode, payload, lambda ev: [body])
        return out, replies

    def test_each_answer_through_to_claude(self):
        for name, (_js, want) in PERM_STEPS.items():
            with self.subTest(name=name):
                out = self.pages[name]
                self.assertEqual(out["errors"], [])
                sent = posts(out, f"/sessions/{S0}/ask")
                if want is None:
                    # the box while a permission card is open: a typed message, which the
                    # backend turns into 「答えずにチャットで書く」 (ask_dismiss_for_chat)
                    self.assertEqual(sent, [])
                    self.assertEqual([b.get("typed") for b in posts(out, f"/sessions/{S0}/messages")], [True])
                    want = {"dismiss": True}
                else:
                    self.assertEqual([b["answer"] for b in sent], [want])
                o, replies = self.hook_for(PERM_PAYLOAD, {"answer": want})
                h = o["hookSpecificOutput"]["decision"]
                if want.get("dismiss"):
                    self.assertEqual((h["behavior"], h["interrupt"]), ("deny", True))
                elif want["behavior"] == "allow":
                    self.assertEqual(h["behavior"], "allow")
                    self.assertEqual([(u["type"], u["destination"]) for u in h.get("updatedPermissions", [])],
                                     [("addRules", "session")] if want.get("session") else [])
                else:
                    self.assertEqual(h, {"behavior": "deny", "message": want["message"] or "スマホから拒否されました"})

    def test_question_dismiss_and_terminal(self):
        self.assertEqual([b["answer"] for b in posts(self.pages["q-dismiss"], f"/sessions/{S0}/ask")], [{"dismiss": True}])
        self.assertEqual([b["answer"] for b in posts(self.pages["q-terminal"], f"/sessions/{S0}/ask")], [{"terminal": True}])
        inp = tool_input(1, "single", False)
        o, _ = self.hook_for(question_payload("perm", inp), {"answer": {"dismiss": True}})
        self.assertEqual(o["hookSpecificOutput"]["decision"], {"behavior": "deny", "message": H.DISMISS_MESSAGE, "interrupt": True})
        o, _ = self.hook_for(question_payload("pre", inp), {"answer": {"dismiss": True}}, mode="pre")
        self.assertIs(o["continue"], False)
        o, replies = self.hook_for(question_payload("perm", inp), {"answer": {"terminal": True}})
        self.assertIsNone(o)                         # the terminal's own prompt answers
        self.assertEqual(replies, ["端末で答える"])


class PlacesTest(unittest.TestCase):
    """Where the session runs: what reaches the hook, and the unlock asked for."""
    PLACES = {"devbox": ("container", False), "新着の箱": ("container", True), "root": ("root", False), "host": ("host", False)}
    INP = tool_input(2, "mixed", True)
    QWANT = {"問0は?": f"q0o1 — {NOTE}メモ0", "問1は?": "q1o1, q1o2"}

    def test_every_place(self):
        for name, (place, mail) in self.PLACES.items():
            with self.subTest(place=name):
                with Chain(place, mail) as c:
                    o, _r, _ = c.card("perm", question_payload("perm", self.INP), lambda ev: [{"answer": {"answers": self.QWANT}}])
                    self.assertEqual(given_input(o), ("allow", dict(self.INP, answers=self.QWANT)))
                    o, _r, _ = c.card("perm", PERM_PAYLOAD, lambda ev: [{"answer": {"behavior": "allow"}}])
                    self.assertEqual(o["hookSpecificOutput"]["decision"]["behavior"], "allow")   # container: by /ask-check's record
                    o, _r, _ = c.card("perm", PERM_PAYLOAD, lambda ev: [{"answer": {"behavior": "deny", "message": "否"}}])
                    self.assertEqual(o["hookSpecificOutput"]["decision"], {"behavior": "deny", "message": "否"})
                    o, _r, _ = c.card("perm", PERM_PAYLOAD, lambda ev: [{"answer": {"dismiss": True}}])
                    self.assertTrue(o["hookSpecificOutput"]["decision"]["interrupt"])
                    asked = list(c.unlocks)
                # the unlock window is asked for outside the sandbox only
                self.assertEqual(bool(asked), place != "container")
                if place in ("root", "host"):
                    self.assertTrue(asked)
                    self.assertTrue(all(tier == place for tier in asked))

    def test_root_and_host_cards_reject_generationless_touch_success(self):
        for place in ("root", "host"):
            with self.subTest(place=place):
                with Chain(place, legacy_touch=True) as c:
                    o, replies, _ = c.card(
                        "perm", PERM_PAYLOAD,
                        lambda ev: [{"answer": {"behavior": "allow"}}],
                    )
                self.assertEqual(c.unlocks, [place])
                self.assertIsInstance(replies[0], B.UnlockRequired)
                self.assertIsNone(o)  # denied answer is never written to the hook

    def test_a_container_allow_not_recorded_by_aiza_is_not_given(self):
        # The answer file is the container's to write: an allow written there but not recorded on the host does nothing.
        with Chain("container") as c:
            o, _r, _ = c.card("perm", PERM_PAYLOAD, lambda ev: [],
                              after_card=lambda ask_id: B._ask_write_status(str(c.talkto), ask_id, "answer", {"behavior": "allow"}))
        self.assertIsNone(o)


class ToTextTest(unittest.TestCase):
    """15 minutes with no answer, in a chat with a 協力: the hook gives Claude the reason, and it goes on."""
    INP = tool_input(2, "mixed", False)

    def run_one(self, place, mail, mode, payload):
        def turn(ask_id):
            for t in B._ask_timed.get(SID, {}).values():
                t["asked"] -= B.ASK_TEXT_AFTER
            self.turned = B._ask_to_text(SID, ask_id)
        with patch.object(B, "_ask_timed", {}), patch.object(B, "ties_of", lambda sid, **kw: [{"role": "helper"}]), \
                patch.object(B, "_ask_terminal_touch", lambda sid, meta: 0), Chain(place, mail) as c:
            # with the window closed too: a deny only refuses
            H.root_window_open = lambda *a, **kw: False
            o, replies, _ = c.card(mode, payload, lambda ev: [{"answer": {"answers": {"問0は?": "q0o1", "問1は?": "q1o1"}}}]
                                   if payload["tool_name"] == "AskUserQuestion" else [], after_card=turn)
            return o, replies, c.unlocks

    def test_every_place(self):
        for name, (place, mail) in PlacesTest.PLACES.items():
            for mode in ("perm", "pre"):
                with self.subTest(place=name, mode=mode):
                    o, replies, unlocks = self.run_one(place, mail, mode, question_payload(mode, self.INP))
                    self.assertTrue(self.turned)
                    h = o["hookSpecificOutput"]
                    got = h["decision"] if mode == "perm" else {"behavior": h["permissionDecision"],
                                                                "message": h["permissionDecisionReason"]}
                    self.assertEqual(got, {"behavior": "deny", "message": H.TO_TEXT_DENY})
                    self.assertNotIn("continue", o)
                    self.assertIsInstance(replies[0], B.AskTurnedToText)      # the page then sends it as a message
                    self.assertEqual(unlocks, [])

    def test_a_permission_stays(self):
        o, _r, _u = self.run_one("container", False, "perm", PERM_PAYLOAD)
        self.assertFalse(self.turned)
        self.assertIsNone(o)


class TwiceTest(unittest.TestCase):
    """Two tabs or devices answering one card, and a page sending again after a reload."""
    INP = tool_input(1, "single", False)

    def test_the_second_answer_is_refused(self):
        with Chain() as c:
            o, replies, _ = c.card("perm", question_payload("perm", self.INP),
                                   lambda ev: [{"answer": {"answers": {"問0は?": "q0o1"}}, "card_hash": ev["card_hash"]},
                                               {"answer": {"answers": {"問0は?": "q0o3"}}, "card_hash": ev["card_hash"]}])
        self.assertEqual(replies[0], "q0o1")
        self.assertIsInstance(replies[1], LookupError)
        self.assertEqual(given_input(o)[1]["answers"], {"問0は?": "q0o1"})


class OldTabTest(unittest.TestCase):
    """A tab with an older page: the card it shows must be the card aiza holds."""
    INP = tool_input(1, "single", True)

    def test_no_or_another_hash_is_refused_and_nothing_reaches_claude(self):
        for body in ({"answer": {"answers": {"問0は?": "q0o1"}}, "card_hash": None},
                     {"answer": {"answers": {"問0は?": "q0o1"}}, "card_hash": "0" * 64}):
            with self.subTest(body=body["card_hash"]):
                with Chain() as c:
                    o, replies, _ = c.card("perm", question_payload("perm", self.INP), lambda ev, b=body: [b])
                self.assertIsInstance(replies[0], ValueError)
                self.assertIn("読み込み直して", str(replies[0]))
                self.assertIsNone(o)

    def test_older_answer_shapes_still_go_as_given(self):
        # what pages before 12-04 sent: a label alone, or the words alone
        for a in ("q0o2", "自由な答え"):
            with Chain() as c:
                o, _r, _ = c.card("perm", question_payload("perm", self.INP), lambda ev: [{"answer": {"answers": {"問0は?": a}}}])
            self.assertEqual(given_input(o)[1]["answers"], {"問0は?": a})


class StoppedTest(unittest.TestCase):
    """The session stops (its Stop hook) after the card opened."""

    def test_an_answer_after_the_stop_reaches_nothing(self):
        with Chain() as c:
            def stop(ask_id):
                for i in B._ask_open_closable(SID):
                    B.ask_close(SID, i, "terminal")
            o, replies, _ = c.card("perm", question_payload("perm", tool_input(1, "single", False)),
                                   lambda ev: [{"answer": {"answers": {"問0は?": "q0o1"}}}], after_card=stop)
            statuses = (c.dir / B.TALKTO_STATUS_FILENAME).read_text()
        self.assertIsInstance(replies[0], LookupError)
        self.assertIsNone(o)
        self.assertNotIn("q0o1", statuses)


if __name__ == "__main__":
    unittest.main()
