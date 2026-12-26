"""The chat's own drawing, in headless Chrome against the stand-in backend
(the deployment notes): what the flows (test_page_flow.py) and the failure
cases (test_page_failures.py) never reach --
- an older page of history draws every kind of event as the first page does
  (two builders once; one now);
- the question and permission cards (the deployment notes): what each answer posts;
- an outward action's full page (the deployment notes): every value as text, the
  attachments as links, allow / deny, and no buttons once it is answered;
- the live stream: a queued message stays below what Claude still writes
  until Claude takes it, a message written again where Claude took it
  replaces the first copy, a live tail is replaced by what settles;
- the attachments: what a tap opens; the copy button of a code block;
- the screen panel (the pane's text, its older lines, back to live) and
  the subagents' panel, and that neither shows an answer about a session
  the user has since left.

    python3 -m unittest discover -s tests -v
"""
import json
import unittest
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import test_page_failures as F   # (not its class itself: unittest would run it here again)
from page_harness import EVERY, T0
from test_page_flow import CHROME

S0 = F.S0
FIRST = F.PAGE + "?limit=50"
OLDER = F.PAGE + "?before=100&limit=50"


def ev(seq, type_, **kw):
    return {"seq": seq, "ts": T0 + seq, "type": type_, **kw}


# Every kind the chat draws (EVERY, s2's history) and a few more.
HIST = [dict(e) for e in EVERY] + [
    ev(20, "user_message", text="未送信", submit=False),
    ev(21, "attachment", filename="m.obj", kind="model3d", source_filename="m.obj", mtl="m.mtl"),
    ev(22, "attachment", filename="b.zip", source_filename="b.zip"),
    ev(23, "session_ended", exit_status=2),
    ev(24, "system", text="お知らせ2"),
    # a long input handed to the AI as a file (the deployment notes): the whole text, and a small mark
    ev(25, "user_message", text="長い依頼", as_file={"path": "/x/1_aiza-input.md", "chars": 2400}, sent_as="長い依頼\n…"),
]
# talkto, folded to one line (the deployment notes): one that came and one this session sent
TALK_IN = ("[🔗「担当」から(あなただけに)] 置き場のヒントの直しをお願いします。1. 一覧の上に一行のヒント 2. 覚えたら消す"
           "\n(依頼の枝 n0000000000a1: このセッションはこの枝に結ばれます。済みで返すと枝は畳まれます)")
TALK = [ev(30, "user_message", text=TALK_IN, **{"from": "🔗 担当"}),
        ev(31, "talkto_sent", text="配備しました(abc1234)。試験は係が後追いします。", to=["担当"], node="n0000000000a1"),
        # with its role (2026-12-06, the user)
        ev(32, "user_message", text="[🐝 協力「調べ係」から] 見つけました", **{"from": "🐝 協力「調べ係」"}),
        ev(33, "talkto_sent", text="ありがとう", to=["調べ係", "親"], to_roles=["helper", "parent"])]
LAST = ev(100, "agent_output", text="最後")
# The backend's つながり notices (tie_note): their mark at the head is an icon; a person's own 🐝 stays.
TIES = [ev(50, "user_message", text="[AI座 つながり] 🐝 協力: aaaaaaaaaa01(「調べ係」)があなたの協力になりました。"),
        ev(51, "system", text="[AI座 つながり] 🧭 担当: aaaaaaaaaa02(「親」)があなたの担当です。"),
        ev(52, "user_message", text="[AI座 つながり] 🔗 連携: ほかのAIと`talkto`で話せます。"),
        ev(53, "user_message", text="🐝 を飼っています <b>x</b>")]

# In the page: the chat's bubbles as (class, text), and what window.open opened.
HELP = r"""
  window.__shape = () => [...document.querySelectorAll("#messages > *")].filter((e) => !e.classList.contains("history-top"))
    .map((e) => [e.className, e.textContent.replace(/\s+/g, " ").trim(), e.dataset.seq || ""]);
  window.__opened = []; window.open = (u) => { window.__opened.push(String(u)); return null; };
"""


def card(**kw):
    return {"body": {"events": [ev(1, "ask", ask_id="a1", terminal=False, **kw)], "has_more": False}}


PERMISSION = dict(kind="permission", tool="aiza-out slack", summary="投稿先: #x", gate_out="o1")
SLACK_OUT = {"tool": "aiza-out slack", "id": "o1", "kind": "slack", "hash": "h" * 64,
             "action": {"kind": "slack", "channel": "#x", "channel_url": "https://example.slack.com/archives/C1",
                        "text": "<b>本文</b>", "attachments": [{"name": "a b.pdf", "size": 3}, {"name": "c.png", "size": 5}]}}
MAIL_OUT = {"tool": "aiza-out mail", "id": "o1", "kind": "mail", "hash": "h" * 64, "action": {"kind": "mail"},
            "mail": {"to": ["x@example.com"], "cc": ["y@example.com"], "bcc": [], "from": "", "subject": "件名",
                     "reply": True, "text": "本文", "attachments": []}}
OUT = f"GET /sessions/{S0}/out/o1"
ANSWER = {f"POST /sessions/{S0}/out/o1": [{"body": {"ok": True}}]}
ASK = f"POST /sessions/{S0}/ask"
UNLOCK_403 = {"status": 403, "body": {"error": "unlock", "unlock_required": True, "tier": "root"}}
STREAM = F.STREAM
QUESTIONS = [q for q in EVERY if q.get("ask_id") == "q2"][0]["questions"]
ONE = [q for q in EVERY if q.get("ask_id") == "q1"][0]["questions"]
OUT_TEXT = "out.page = [...document.querySelectorAll('.out-page .out-k, .out-page .out-v, .out-page h3')].map((e) => e.textContent);" \
           " out.links = [...document.querySelectorAll('.out-page a')].map((e) => [e.getAttribute('href'), e.getAttribute('download')]);" \
           " out.buttons = [...document.querySelectorAll('.out-page button')].map((e) => e.textContent)"

S1 = F.S1
LONG = "\n\n".join(f"説明{i}: " + "カードの前に Claude が書く説明の文です。" * 5 for i in range(10))
# Where the explanation's head and the card are in #messages (px from its top), and the ↓ button.
EXPLAINED = ("window.where = () => { const m = document.getElementById('messages'), box = m.getBoundingClientRect();"
             " const head = [...m.querySelectorAll('.bubble.agent')].pop(), card = m.querySelector('.bubble.ask');"
             " const b = document.getElementById('new-msg-btn');"
             " return {head: Math.round(head.getBoundingClientRect().top - box.top), card: Math.round(card.getBoundingClientRect().top - box.top),"
             " height: m.clientHeight, atBottom: m.scrollHeight - m.scrollTop - m.clientHeight < 80,"
             " button: b.classList.contains('visible') ? b.textContent : ''}; };")
SCREEN = {f"GET /sessions/{S0}/screen": [{"every": True, "body": {"text": "画面S0"}}],
          f"GET /sessions/{S0}/screen?before=0": [{"body": {"text": "古い1\n古い2", "has_more": True}}],
          f"GET /sessions/{S0}/screen?before=2": [{"body": {"text": "", "has_more": False}}]}
AGENTS = {f"GET /sessions/{S0}/subagents": [{"every": True, "body": {"subagents": [
              {"agent_id": "g1", "agent_type": "Explore", "description": "探す"}, {"agent_id": "g2"}]}}],
          f"GET /sessions/{S0}/subagents/g1": [{"every": True, "body": {"text": "見つけた https://example.com/x"}}]}
RESIZE = {f"POST /sessions/{s}/resize": [{"every": True, "body": {"ok": True}}] for s in (S0, S1)}
PANE = "document.getElementById('screen-pane')"
AGENTS_PANE = "document.getElementById('agents-pane')"
OPEN_S1 = f"window.aizaExt.app.openSessionById('{S1}')"
# Taps the given buttons the moment s1's chat is open (no timer: a held
# answer stops the page's clock until it is let go).
ON_S1 = ("const mo = new MutationObserver(() => { if (window.__aizaSession() !== '" + S1 + "') return; mo.disconnect();"
         " for (const id of __IDS__) document.getElementById(id).click(); });"
         " mo.observe(document.getElementById('messages'), { childList: true, subtree: true });")

EVIL = '<img src=x onerror="window.__pwned=1"><script>window.__pwned=2</script>[a](javascript:window.__pwned=3) <svg onload="window.__pwned=4"> javascript:window.__pwned=5'
# name: (faults, [(js, wait ms)])
CASES = {
    # 「要判断」 to look at: a small card under the latest reply (the deployment notes).
    "status card: ✓ 確認した": ({FIRST: [{"body": {"events": [ev(1, "user_message", text="直して"), ev(2, "agent_output", text="できました。\n\n状態: 要判断 — 画面を見る")], "has_more": False}}],
                                 f"POST /sessions/{S0}/messages": [{"every": True, "body": {"ok": True}}]}, [
        ("const c = document.querySelector('.status-card'); out.what = c && c.querySelector('.status-card-what').textContent;"
         " out.after = c && c.previousElementSibling.dataset.seq; c.querySelector('.status-card-ok').click()", 800),
        ("out.focused = document.activeElement && document.activeElement.id;"
         " out.folded = document.querySelector('.status-card').classList.contains('folded')", 100),
    ]),
    # ✓ of a 要手伝い still sends 「確認しました」 (2026-12-09: only a 要判断 opens the box instead)
    "status card: ✓ of a 要手伝い sends": ({FIRST: [{"body": {"events": [ev(2, "agent_output", text="止まりました。\n\n状態: 要手伝い — ログインしてほしい")], "has_more": False}}],
                                       f"POST /sessions/{S0}/messages": [{"every": True, "body": {"ok": True}}]}, [
        ("document.querySelector('.status-card-ok').click()", 800),
    ]),
    # 要確認・要手伝い (2026-12-03, 要判断 in three): the same card, its mark says which
    "status card: 要確認 and 要手伝い": ({FIRST: [{"body": {"events": [ev(2, "agent_output", text="できました。\n\n状態: 要確認 — 画面を見る")], "has_more": False}}]}, [
        ("out.check = document.querySelector('.status-card .status-card-what').textContent", 100),
    ]),
    # ✓ of a 要確認 sends nothing (2026-12-06): /checked makes it 済み; its line takes the card away
    "status card: ✓ of a 要確認": ({FIRST: [{"body": {"events": [ev(2, "agent_output", text="できました。\n\n状態: 要確認 — 画面を見る")], "has_more": False}}],
                                  f"POST /sessions/{S0}/checked": [{"every": True, "body": {"task": {"state": "done"}}}],
                                  f"POST /sessions/{S0}/messages": [{"every": True, "body": {"ok": True}}]}, [
        ("document.querySelector('.status-card-ok').click()", 800),
    ]),
    "status card: gone after ✓ 確認済み": ({FIRST: [{"body": {"events": [ev(2, "agent_output", text="できました。\n\n状態: 要確認 — 画面を見る"),
                                                                     ev(3, "system", text="✓ 確認済み(15:10)", checked=1.0)], "has_more": False}}]}, [
        ("out.n = document.querySelectorAll('.status-card').length", 100),
    ]),
    "status card: 要手伝い": ({FIRST: [{"body": {"events": [ev(2, "agent_output", text="止まりました。\n\n状態: 要手伝い — ログインしてほしい")], "has_more": False}}]}, [
        ("out.hand = document.querySelector('.status-card .status-card-what').textContent", 100),
    ]),
    "status card: 後で folds it": ({FIRST: [{"body": {"events": [ev(2, "agent_output", text="できました。\n\n状態: 要判断 — 画面を見る")], "has_more": False}}]}, [
        ("document.querySelector('.status-card-later').click()", 300),
        ("out.folded = document.querySelector('.status-card').classList.contains('folded')", 100),
    ]),
    "status card: not while a question is open, nor after a newer message": ({FIRST: [{"body": {"events": [
            ev(2, "agent_output", text="できました。\n\n状態: 要判断 — 画面を見る"), ev(3, "ask", ask_id="a1", terminal=False, kind="question", tool="AskUserQuestion", questions=ONE)],
            "has_more": False}}]}, [
        ("out.withAsk = document.querySelectorAll('.status-card').length", 100),
    ]),
    "status card: a reply that does not need you": ({FIRST: [{"body": {"events": [
            ev(2, "agent_output", text="終わりました。\n\n状態: 済み — 直した")], "has_more": False}}]}, [
        ("out.n = document.querySelectorAll('.status-card').length", 100),
    ]),
    # Injection (the deployment notes C): what a visitor or an AI writes is text, never markup.
    "injection: text stays text": ({FIRST: [{"body": {"events": [
            ev(1, "user_message", text=EVIL), ev(2, "agent_output", text=EVIL + "\n\n```\n" + EVIL + "\n```"),
            ev(3, "system", text=EVIL)], "has_more": False}}]}, [
        ("document.querySelectorAll('#messages a').forEach((a) => a.click())", 300),
        ("out.pwned = window.__pwned || null;"
         " out.tags = [...document.querySelectorAll('#messages img[src=\"x\"], #messages svg[onload], #messages script')].length;"
         " out.jsLinks = [...document.querySelectorAll('#messages a')].filter((a) => /^\\s*javascript:/i.test(a.getAttribute('href') || '')).length;"
         " out.text = document.getElementById('messages').textContent.includes('onerror')", 100),
    ]),
    "history: the first page": ({FIRST: [{"body": {"events": HIST + [LAST], "has_more": False}}]}, [
        (HELP, 300),
        ("out.shape = window.__shape()", 100),
    ]),
    "talkto: folded, a tap opens it": ({FIRST: [{"body": {"events": TALK + [LAST], "has_more": False}}]}, [
        ("out.sums = [...document.querySelectorAll('#messages details.talk-fold > summary')].map((e) => e.textContent);"
         " out.open = [...document.querySelectorAll('#messages details.talk-fold')].map((d) => d.open);"
         " out.cls = [...document.querySelectorAll('#messages details.talk-fold')].map((d) => d.parentElement.className);"
         " document.querySelector('#messages details.talk-fold > summary').click()", 300),
        ("out.opened = document.querySelector('#messages details.talk-fold').open;"
         " out.full = document.querySelector('#messages details.talk-fold .talk-full').textContent;"
         " out.seqs = [...document.querySelectorAll('#messages details.talk-fold')].map((d) => d.parentElement.dataset.seq)", 100),
    ]),
    "tie notices: the head's mark is an icon": ({FIRST: [{"body": {"events": TIES, "has_more": False}}]}, [
        ("const b = [...document.querySelectorAll('#messages > .bubble')].filter((e) => e.dataset.seq);"
         " out.icons = b.map((e) => e.querySelectorAll(':scope > .ic').length);"
         " out.words = b.map((e) => [...e.childNodes].filter((n) => !(n.classList && n.classList.contains('msg-menu'))).map((n) => n.textContent).join(''));"
         " out.tags = document.querySelectorAll('#messages > .bubble b').length", 100),
    ]),
    "moved child replies": ({FIRST: [{"body": {"events": [
        ev(40, "user_message", text="[⤵ 子「調査」(devbox)からの返事 — 利用者の指示ではありません]\n旧版", moved_from=3, codex_event_id="a"),
        ev(41, "user_message", text="新版", moved_from=4, codex_event_id="b", **{"from":"⤵ 子「制作」"}),
        ev(42, "user_message", text="[⤵ 子「調査」(devbox)からの返事 — 利用者の指示ではありません]\n通常入力"),
        LAST], "has_more": False}}]}, [
        ("out.states = [...document.querySelectorAll('#messages details.talk-fold')].map(d => {"
         "const tap=()=>d.querySelector('summary').click(); const states=[d.open];"
         "tap();states.push(d.open);tap();states.push(d.open);return states})", 300),
    ]),
    "history: an older page": ({FIRST: [{"body": {"events": [LAST], "has_more": True}}],
                                OLDER: [{"body": {"events": HIST, "has_more": False}}]}, [
        (HELP, 300),
        ("scrollTop()", 1500),
        ("out.shape = window.__shape()", 100),
    ]),
    # 2026-12-04 (the user): a tap only marks (◉), 送る sends; the その他 words go with the pick
    "ask: one question, a tap answers": ({FIRST: [card(kind="question", tool="AskUserQuestion", questions=ONE)]}, [
        ("out.w0 = [...document.querySelectorAll('.ask .ask-opt')].map((b) => b.getBoundingClientRect().width); tap('.ask .ask-opt', 'A')", 300),
        ("out.w1 = [...document.querySelectorAll('.ask .ask-opt')].map((b) => b.getBoundingClientRect().width);"
         " out.on = [...document.querySelectorAll('.ask .ask-opt.on')].map((b) => b.textContent);"
         " out.radio = !!document.querySelector('.ask .ask-radio .ask-opt'); out.how = document.querySelector('.ask .ask-how');"
         " out.mark = getComputedStyle(document.querySelector('.ask .ask-opt.on'), '::before').maskImage;"
         " tap('.ask .ask-send', '送る')", 800),
        ("out.note = document.querySelector('.ask .ask-note').textContent;"
         " out.disabled = [...document.querySelectorAll('.ask button')].every((b) => b.disabled)", 100),
    ]),
    # 2026-12-05 (the user): three multi-select questions, as a real card
    # (terminal, reports), nothing picked: 送る is ready and sends 「(選択なし)」 for each
    "ask: multi-select only, none picked": ({FIRST: [{"body": {"events": [ev(1, "ask", ask_id="a1", kind="question", tool="AskUserQuestion",
            terminal=True, reports=True, questions=[{"question": f"問{i}", "header": f"H{i}", "multiSelect": True,
            "options": [{"label": f"o{i}{k}", "description": "d"} for k in range(4)]} for i in range(3)])], "has_more": False}}]}, [
        ("out.ready = document.querySelector('.ask .ask-send').classList.contains('ready');"
         " out.disabled = document.querySelector('.ask .ask-send').disabled; tap('.ask .ask-send', '送る')", 800),
        ("out.lacking = document.querySelectorAll('.ask .ask-q.missing').length", 100),
    ]),
    # 2026-12-05 (the user): words written in the chat's
    # own box while a question card is open are its その他 -- the card's answer, never a typed message
    # (which closed the card as 「答えずにチャットで書く」). A real card: terminal, reports.
    "ask: the box's words answer the card": ({FIRST: [{"body": {"events": [ev(1, "ask", ask_id="a1", kind="question",
            tool="AskUserQuestion", terminal=True, reports=True, questions=ONE)], "has_more": False}}]}, [
        ("tap('.ask .ask-opt', 'A'); const b = document.getElementById('text'); b.value = '急ぎで'; document.getElementById('run-btn').click()", 1000),
        ("out.box = document.getElementById('text').value", 100),
    ]),
    "ask: the box's words alone, by 送信": ({FIRST: [{"body": {"events": [ev(1, "ask", ask_id="a1", kind="question",
            tool="AskUserQuestion", terminal=True, reports=True, questions=ONE)], "has_more": False}}]}, [
        ("const b = document.getElementById('text'); b.value = 'どちらでもない'; document.getElementById('send-btn').click()", 1000),
    ]),
    "ask: options with previews": ({FIRST: [{"body": {"events": [ev(1, "ask", ask_id="a1", kind="question",
            tool="AskUserQuestion", terminal=True, reports=True, questions=[{"question": "形は", "header": "形", "multiSelect": False,
            "options": [{"label": f"案{k}", "description": f"説明{k}", "preview": f"+--+\n|案{k}|\n+--+"} for k in range(4)]}])], "has_more": False}}]}, [
        ("out.previews = [...document.querySelectorAll('.ask .ask-preview')].map((e) => e.textContent); tap('.ask .ask-opt', '案2');"
         " tap('.ask .ask-send', '送る')", 800),
    ]),
    "ask: the box's words with two questions": ({FIRST: [card(kind="question", tool="AskUserQuestion", questions=[
            {"question": "一つ目", "header": "", "multiSelect": False, "options": [{"label": "P", "description": ""}]},
            {"question": "二つ目", "header": "", "multiSelect": False, "options": [{"label": "Q", "description": ""}]}])]}, [
        ("const b = document.getElementById('text'); b.value = '別の案'; document.getElementById('run-btn').click()", 500),
        ("out.other = [...document.querySelectorAll('.ask .ask-other')].map((e) => e.value);"
         " out.lacking = document.querySelectorAll('.ask .ask-q.missing').length; tap('.ask .ask-opt', 'Q'); tap('.ask .ask-send', '送る')", 1000),
    ]),
    # 2026-12-06 (the user): a multi-select card, only その他 written in the card,
    # then the box's 実行 with the box empty -- its bare Enter closed the card; now it is the card's 送る
    "ask: その他 only, then the empty box's 実行": ({FIRST: [{"body": {"events": [ev(1, "ask", ask_id="a1", kind="question",
            tool="AskUserQuestion", terminal=True, reports=True, questions=[{"question": "どれを", "header": "H", "multiSelect": True,
            "options": [{"label": f"o{k}", "description": "d"} for k in range(4)]}])], "has_more": False}}]}, [
        ("const o = document.querySelector('.ask .ask-other'); o.value = '別のやり方で'; o.dispatchEvent(new Event('input'));"
         " document.getElementById('text').value = ''; document.getElementById('run-btn').click()", 1000),
    ]),
    "ask: the empty box's 実行 with a question unanswered": ({FIRST: [card(kind="question", tool="AskUserQuestion", questions=ONE)]}, [
        ("document.getElementById('text').value = ''; document.getElementById('run-btn').click()", 600),
        ("out.lacking = document.querySelectorAll('.ask .ask-q.missing').length; out.open = !document.querySelector('.ask.done')", 100),
    ]),
    "ask: questions, 送る waits for every one": ({FIRST: [card(kind="question", tool="AskUserQuestion", questions=QUESTIONS)]}, [
        ("tap('.ask .ask-send', '送る')", 300),
        ("out.lacking = document.querySelectorAll('.ask .ask-q.missing').length; tap('.ask .ask-opt', 'X'); tap('.ask .ask-opt', 'Y');"
         " tap('.ask .ask-opt', 'X'); tap('.ask .ask-opt', 'Y')", 300),
        ("out.ready0 = document.querySelector('.ask .ask-send').classList.contains('ready');"
         " const o = document.querySelectorAll('.ask .ask-other')[1]; o.value = '自由に'; o.dispatchEvent(new Event('input'))", 300),
        ("out.ready1 = document.querySelector('.ask .ask-send').classList.contains('ready');"
         " out.lacking1 = document.querySelectorAll('.ask .ask-q.missing').length;"
         " document.querySelectorAll('.ask .ask-other')[1].dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))", 800),
        ("out.lacking2 = document.querySelectorAll('.ask .ask-q.missing').length; tap('.ask .ask-opt', 'Y')", 300),
        ("tap('.ask .ask-send', '送る')", 800),
    ]),
    "ask: locked, the passkey refused, then given": ({FIRST: [card(kind="question", tool="AskUserQuestion", questions=QUESTIONS)],
        ASK: [UNLOCK_403, UNLOCK_403],
        # the first is the page's own notice at load; the second is the card's, refused
        "POST /unlock/begin-assertion": [{"body": {"ok": True, "options": {"challenge": "AAAA", "allowCredentials": []}}},
                                         {"body": {"ok": False, "error": "やめました"}}]}, [
        ("tap('.ask .ask-opt', 'X'); const o = document.querySelectorAll('.ask .ask-other')[1]; o.value = '自由に';"
         " o.dispatchEvent(new Event('input'))", 300),
        ("tap('.ask .ask-send', '送る')", 1500),
        ("const n = document.querySelector('.ask .ask-locked'); out.note1 = n ? n.textContent : null;"
         " out.on1 = [...document.querySelectorAll('.ask .ask-opt.on')].map((b) => b.textContent);"
         " out.other1 = document.querySelectorAll('.ask .ask-other')[1].value;"
         " out.done1 = document.querySelector('.ask').classList.contains('done');"
         " out.enabled1 = !document.querySelector('.ask .ask-send').disabled;"
         " tap('.ask .ask-send', '送る')", 1000),
        ("out.done2 = document.querySelector('.ask').classList.contains('done');"
         " out.note2 = !!document.querySelector('.ask .ask-locked')", 100),
    ]),
    # the deployment notes: the first POST hangs (a phone page woken from
    # sleep): given up, said on the card, kept; the card drawn again (as after
    # reading the page again) offers 送り直す, which sends the same answer once.
    "ask: an answer that never arrived": ({FIRST: [card(kind="question", tool="AskUserQuestion", questions=QUESTIONS)] * 2}, [
        ("const real = window.fetch; let hung = false;"
         " window.fetch = (u, o) => { if (!hung && String(u).endsWith('/ask')) { hung = true;"
         "   return new Promise((_, no) => o.signal.addEventListener('abort', () => no(new DOMException('aborted', 'AbortError')))); }"
         "   return real(u, o); };"
         " tap('.ask .ask-opt', 'X'); const o = document.querySelectorAll('.ask .ask-other')[1]; o.value = '自由に';"
         " o.dispatchEvent(new Event('input')); tap('.ask .ask-send', '送る')", 1000),
        ("const s = document.querySelector('.ask .ask-sending'); out.sending = s ? s.textContent : null", 21000),
        ("const n = document.querySelector('.ask .ask-locked'); out.note1 = n ? n.textContent : null;"
         " out.done1 = document.querySelector('.ask').classList.contains('done');"
         " out.enabled1 = !document.querySelector('.ask .ask-send').disabled;"
         " out.kept1 = Object.keys(sessionStorage).filter((k) => k.startsWith('aiza-ask-pending:')).length;"
         " " + OPEN_S1, 1500),
        (f"window.aizaExt.app.openSessionById('{S0}')", 2000),
        ("const n = document.querySelector('.ask .ask-locked'); out.note2 = n ? n.textContent : null;"
         " tap('.ask .ask-resend', '送り直す')", 1000),
        ("out.done3 = document.querySelector('.ask').classList.contains('done');"
         " out.note3 = !!document.querySelector('.ask .ask-locked');"
         " out.kept3 = Object.keys(sessionStorage).filter((k) => k.startsWith('aiza-ask-pending:')).length", 100),
    ]),
    # the deployment notes: 答えました only once the hook handed it to Claude.
    "ask: a pick and a note go together": ({FIRST: [card(kind="question", tool="AskUserQuestion", questions=ONE)]}, [
        ("tap('.ask .ask-opt', 'A'); const o = document.querySelector('.ask .ask-other'); o.value = '急ぎで';"
         " o.dispatchEvent(new Event('input')); tap('.ask .ask-send', '送る')", 800),
    ]),
    "ask: delivered, waiting for Claude": ({FIRST: [card(kind="question", tool="AskUserQuestion", questions=ONE)],
        ASK: [{"body": {"text": "A", "waiting": True}}]}, [
        ("tap('.ask .ask-opt', 'A'); tap('.ask .ask-send', '送る')", 800),
        ("const c = document.querySelector('.ask'); out.note = c.querySelector('.ask-note').textContent;"
         " out.sent = c.classList.contains('sent'); out.done = c.classList.contains('done');"
         " out.disabled = [...c.querySelectorAll('button')].every((b) => b.disabled)", 100),
    ]),
    "ask: the log says waiting": ({FIRST: [{"body": {"events": [ev(1, "ask", ask_id="a1", terminal=True, kind="question", tool="AskUserQuestion", questions=ONE),
                                                                ev(2, "ask_sent", ask_id="a1", text="A")], "has_more": False}}]}, [
        ("const c = document.querySelector('.ask'); out.note = c.querySelector('.ask-note').textContent;"
         " out.sent = c.classList.contains('sent'); out.disabled = [...c.querySelectorAll('button')].every((b) => b.disabled)", 100),
    ]),
    "ask: an answer Claude did not use": ({FIRST: [{"body": {"events": [ev(1, "ask", ask_id="a1", terminal=True, kind="question", tool="AskUserQuestion", questions=ONE),
                                                                         ev(2, "ask_sent", ask_id="a1", text="A"),
                                                                         ev(3, "ask_done", ask_id="a1", how="unused", text="A")], "has_more": False}}]}, [
        ("const c = document.querySelector('.ask'); out.note = c.querySelector('.ask-note').textContent;"
         " out.cls = c.className", 100),
    ]),
    # The screen panel follows the pushes only: fetched again when the stream
    # opens again, the page wakes, or a card is answered (2026-11-29: an
    # answered question still showed in a page that had slept).
    "screen: drawn again after the card is answered": ({**RESIZE, FIRST: [card(kind="question", tool="AskUserQuestion", questions=ONE)],
        f"GET /sessions/{S0}/screen": [{"body": {"text": "質問の画面"}}, {"every": True, "body": {"text": "答えた後"}}],
        STREAM: [{"sse": []}] * 12 + [{"sse": [ev(2, "ask_done", ask_id="a1", how="phone", text="A")]}]}, [
        ("document.getElementById('screen-btn').click()", 4500),
        (f"out.after = {PANE}.textContent; out.done = document.querySelector('.ask').classList.contains('done')", 100),
    ]),
    "screen: drawn again when the page wakes": ({**RESIZE,
        f"GET /sessions/{S0}/screen": [{"body": {"text": "質問の画面"}}, {"every": True, "body": {"text": "答えた後"}}]}, [
        ("document.getElementById('screen-btn').click()", 800),
        (f"out.before = {PANE}.textContent; document.dispatchEvent(new Event('visibilitychange'))", 800),
        (f"out.after = {PANE}.textContent", 100),
    ]),
    # A card's explanation first (the deployment notes, 2026-11-30): opened, or
    # come while following, the chat shows Claude's words before an open
    # card from their head when the two do not fit, and 「↓ カードへ」 goes to it.
    "ask: a long explanation is shown from its head": ({FIRST: [{"body": {"events": [
            ev(1, "user_message", text="直して"), ev(2, "agent_output", text=LONG), ev(3, "tool", text="AskUserQuestion"),
            ev(4, "ask", ask_id="a1", terminal=False, kind="question", tool="AskUserQuestion", questions=ONE)], "has_more": False}}]}, [
        ("", 300),
        (EXPLAINED + " out.before = where(); document.getElementById('new-msg-btn').click()", 300),
        (EXPLAINED + " out.after = where()", 100),
    ]),
    "ask: a short explanation stays at the bottom": ({FIRST: [{"body": {"events": [
            ev(1, "user_message", text="直して"), ev(2, "agent_output", text="短い説明"),
            ev(4, "ask", ask_id="a1", terminal=False, kind="question", tool="AskUserQuestion", questions=ONE)], "has_more": False}}]}, [
        (EXPLAINED + " out.before = where()", 300),
    ]),
    "ask: a card that comes live is shown with its explanation": ({FIRST: [{"body": {"events": [
            ev(1, "user_message", text="直して")], "has_more": False}}],
        STREAM: [{"sse": [ev(2, "agent_output", text=LONG),
                          ev(3, "ask", ask_id="a1", terminal=False, kind="question", tool="AskUserQuestion", questions=ONE)]}]}, [
        (EXPLAINED + " out.before = where()", 1500),
    ]),
    # 回答待ちのカードはいつも一番下 (2026-12-03, the user):
    # what comes after goes in above the waiting cards (in the order they came); one answered stays where it is then.
    "ask: waiting cards stay at the bottom": ({FIRST: [{"body": {"events": [
            ev(1, "agent_output", text="前"),
            ev(2, "ask", ask_id="a1", terminal=False, kind="question", tool="AskUserQuestion", questions=ONE),
            ev(3, "agent_output", text="後1")], "has_more": False}}],
        STREAM: [{"sse": [ev(4, "user_message", text="わたし"), ev(5, "system", text="お知らせ"),
                          ev(6, "ask", ask_id="a2", terminal=False, kind="question", tool="AskUserQuestion", questions=ONE),
                          ev(7, "agent_output", text="後2")]},
                 {"sse": [ev(8, "ask_done", ask_id="a1", how="phone", text="A"), ev(9, "agent_output", text="後3")]}]}, [
        (HELP, 1200),
        ("out.end = window.__shape().map((x) => x[2]);"
         " const m = document.getElementById('messages'), last = m.querySelector('.bubble.ask[data-seq=\"6\"]');"
         " m.scrollTop = m.scrollHeight;"
         " out.visible = last.getBoundingClientRect().bottom <= document.getElementById('composer').getBoundingClientRect().top + 1", 2500),
    ]),
    # Each option's description in sight, and 送る in blue (2026-11-30, the
    # user).
    "ask: the options' descriptions shown": ({FIRST: [card(kind="question", tool="AskUserQuestion", questions=[
            {"question": "どの案?", "header": "案", "multiSelect": False,
             "options": [{"label": "A案", "description": "返信を短くする"}, {"label": "B案", "description": "添付を付けて送る"}]},
            {"question": "いつ?", "header": "時", "multiSelect": False,
             "options": [{"label": "今"}, {"label": "後で"}]}])]}, [
        ("const c = document.querySelector('.ask');"
         " out.descs = [...c.querySelectorAll('.ask-descs')].map((l) => [...l.children].map((e) => e.textContent));"
         " out.opts = [...c.querySelectorAll('.ask-opt')].map((b) => b.textContent);"
         " const go = c.querySelector('.ask-send'), cs = getComputedStyle(go);"
         " out.send = [cs.backgroundColor, getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()]", 300),
    ]),
    # A long choice's name does not leave its description a narrow column (2026-12-03, the user)
    "ask: a long choice name": ({FIRST: [card(kind="question", tool="AskUserQuestion", questions=[
            {"question": "どれ?", "header": "案", "multiSelect": False,
             "options": [{"label": "会議室の画面の要点と画面分けをそのまま配備する案", "description": "説明 " * 40},
                         {"label": "B", "description": "短い"}]}])]}, [
        ("const l = document.querySelector('.ask .ask-descs'), d = l.querySelector('dd');"
         " out.ratio = d.getBoundingClientRect().width / l.getBoundingClientRect().width", 300),
    ]),
    "ask: a permission denied with a reason": ({FIRST: [card(kind="permission", tool="Bash", summary="rm a", can_session=True)]}, [
        ("document.querySelector('.ask input.ask-other').value = '危ない'; tap('.ask .ask-no', '拒否')", 800),
    ]),
    "ask: a card no longer open": ({FIRST: [card(kind="permission", tool="Bash", summary="rm a")],
                                    ASK: [{"status": 410, "body": {"error": "回答の受付は終了しました"}}]}, [
        ("tap('.ask .ask-go', '許可')", 800),
        ("const c = document.querySelector('.ask'); out.note = c.querySelector('.ask-note').textContent;"
         " out.inactive = c.classList.contains('done') && c.classList.contains('ask-inactive');"
         " out.choices = [...c.querySelectorAll('button')].filter(b => b.getClientRects().length)"
         " .map(b => [b.textContent.trim(), b.disabled]);", 100),
    ]),
    "out: a post's page, allowed": ({FIRST: [card(**PERMISSION)], OUT: [{"body": SLACK_OUT}], **ANSWER}, [
        ("out.term = !!document.querySelector('.ask .ask-term'); tap('.ask .ask-opt', '📄 全文を見る')", 800),
        (OUT_TEXT, 100),
        ("tap('.out-page button', '許可')", 800),
        ("out.closed = !document.querySelector('.out-page')", 100),
    ]),
    "out: a mail's page, not allowed": ({FIRST: [card(**PERMISSION)], OUT: [{"body": MAIL_OUT}], **ANSWER}, [
        ("tap('.ask .ask-opt', '📄 全文を見る')", 800),
        (OUT_TEXT, 100),
        ("tap('.out-page button', '許可しない')", 800),
        ("out.closed = !document.querySelector('.out-page')", 100),
    ]),
    "out: done, no answer to give": ({FIRST: [card(**PERMISSION)],
                                      OUT: [{"body": dict(SLACK_OUT, answer="allow", used=True, done={"ok": True})}]}, [
        ("tap('.ask .ask-opt', '📄 全文を見る')", 800),
        (OUT_TEXT, 100),
        ("tap('.out-page button', '閉じる')", 300),
        ("out.closed = !document.querySelector('.out-page')", 100),
    ]),
    "live: a queued message stays below until taken": ({STREAM: [{"sse": [
        ev(2, "user_message", text="待ち", queued=True),
        ev(3, "agent_output", text="前の続き"),
        ev(4, "user_taken", taken=2),
        ev(5, "agent_output", text="返事"),
    ]}]}, [
        (HELP, 1500),
        ("out.shape = window.__shape()", 100),
    ]),
    "live: a message written again where Claude took it": ({STREAM: [{"sse": [
        ev(2, "user_message", text="待ち", queued=True),
        ev(3, "agent_output", text="前の続き"),
        ev(4, "user_message", text="待ち", moved_from=2),
        ev(5, "agent_output", text="返事"),
    ]}]}, [
        (HELP, 1500),
        ("out.shape = window.__shape()", 100),
    ]),
    "live: a live tail, then what settles": ({STREAM: [{"sse": [
        {"type": "live_tail", "text": "途中"},
        {"type": "live_tail", "text": "途中まで"},
    ]}]}, [
        # the stream ended; the page opens it again every 3 s: that one brings what settled
        (HELP, 300),
        ("out.live = window.__shape(); fetch('/agents/api/__faults', { method: 'POST', body: JSON.stringify("
         + json.dumps({STREAM: [{"sse": [ev(2, "agent_output", text="できた")]}]}, ensure_ascii=False) + ") })", 4000),
        ("out.shape = window.__shape()", 100),
    ]),
    "attachments: what a tap opens": ({FIRST: [{"body": {"events": HIST, "has_more": False}}]}, [
        (HELP, 300),
        # the folder's page and the image are links now (the deployment notes): their address and their tab, not clicked
        ("for (const e of document.querySelectorAll('#messages button.attachment-card')) e.click();"
         " out.opened = window.__opened; out.links = [...document.querySelectorAll('#messages a.attachment-card')].map((a) => a.getAttribute('href'));"
         " out.imgs = [...document.querySelectorAll('#messages a.img-link')].map((a) => a.target + ' ' + a.getAttribute('href'))", 300),
    ]),
    "code: the copy button": ({FIRST: [{"body": {"events": [ev(1, "agent_output", text="```\nls -l 日本\n```")], "has_more": False}}]}, [
        ("window.__copied = []; Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async (t) => { window.__copied.push(t); } } });"
         " document.querySelector('#messages .md-copy').click()", 100),
        ("out.copied = window.__copied; out.mark = document.querySelector('#messages .md-copy').textContent", 2000),
        ("out.after = document.querySelector('#messages .md-copy').textContent;"
         " Object.defineProperty(navigator, 'clipboard', { value: { writeText: async () => { throw new Error('no'); } } });"
         " document.execCommand = () => true; document.querySelector('#messages .md-copy').click()", 100),
        ("out.fallback = document.querySelector('#messages .md-copy').textContent", 100),
    ]),
    "screen: the pane, its older lines, back to live": ({**SCREEN, **RESIZE, STREAM: [{"sse": [{"type": "screen", "text": "流れS0"}]}]}, [
        ("document.getElementById('screen-btn').click()", 800),
        (f"out.shown = {PANE}.textContent; out.live0 = document.getElementById('screen-live-btn').classList.contains('visible');"
         f" {PANE}.dispatchEvent(new WheelEvent('wheel', {{ deltaY: -50 }}))", 800),
        (f"out.older = {PANE}.textContent; out.live1 = document.getElementById('screen-live-btn').classList.contains('visible');"
         f" {PANE}.scrollTop = 0; {PANE}.dispatchEvent(new Event('scroll'))", 800),
        (f"out.older2 = {PANE}.textContent; document.getElementById('screen-live-btn').click()", 300),
        (f"out.back = {PANE}.textContent; document.getElementById('screen-btn').click()", 300),
        ("out.closed = !document.getElementById('screen-wrap').classList.contains('visible')", 100),
    ]),
    "screen: an answer about the session left": ({
        f"GET /sessions/{S0}/screen": [{"after": f"GET /sessions/{S1}/screen", "body": {"text": "画面S0"}}],
        f"GET /sessions/{S1}/screen": [{"body": {"text": ""}}], **RESIZE}, [
        (ON_S1.replace("__IDS__", "['screen-btn']") + f" document.getElementById('screen-btn').click(); {OPEN_S1}", 1500),
        (f"out.shown = {PANE}.textContent; out.at = window.__aizaSession()", 100),
    ]),
    "agents: the list, one's log, back": ({**AGENTS, **SCREEN, **RESIZE}, [
        ("document.getElementById('screen-btn').click(); document.getElementById('agents-btn').click()", 800),
        (f"out.rows = [...{AGENTS_PANE}.querySelectorAll('.agent-row')].map((e) => e.textContent); {AGENTS_PANE}.querySelector('.agent-row').click()", 800),
        (f"out.detail = {AGENTS_PANE}.textContent; out.link = ({AGENTS_PANE}.querySelector('a') || {{}}).href || '';"
         f" {AGENTS_PANE}.querySelector('.agent-detail-header button').click()", 800),
        (f"out.again = {AGENTS_PANE}.querySelectorAll('.agent-row').length; document.getElementById('screen-btn').click()", 300),
        (f"out.closed = !{AGENTS_PANE}.classList.contains('visible')", 100),
    ]),
    "agents: an answer about the session left": ({
        f"GET /sessions/{S0}/subagents": [{"after": f"GET /sessions/{S1}/subagents", "body": {"subagents": [{"agent_id": "g0", "description": "S0の"}]}}],
        f"GET /sessions/{S1}/subagents": [{"status": 500, "body": {"error": "x"}}],
        f"GET /sessions/{S0}/screen": [{"every": True, "body": {"text": ""}}],
        f"GET /sessions/{S1}/screen": [{"every": True, "body": {"text": ""}}], **RESIZE}, [
        (ON_S1.replace("__IDS__", "['screen-btn', 'agents-btn']")
         + f" document.getElementById('screen-btn').click(); document.getElementById('agents-btn').click(); {OPEN_S1}", 1500),
        (f"out.shown = {AGENTS_PANE}.textContent", 100),
    ]),
}


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class OwnerCheckedTest(unittest.TestCase):
    def test_owner_checked_never_sends_or_wakes(self):
        for mode in ("owner", "read", "write"):
            with self.subTest(mode=mode):
                path = f"/shared/tester/sessions/{S0}"
                meta = dict(id=S0, owner="tester", preset="root-shell", tmux_location="root",
                            label="fixture", alive=False, share_mode=mode)
                page = {"events": [ev(2, "agent_output", text="状態: 要確認 — 画面を見る")], "has_more": False}
                out = F.PageFailureTest.run_case({
                    "GET /shared/tester" + FIRST[4:]: [{"every": True, "body": page}],
                    "POST " + path + "/checked": [{"every": True, "body": {"task": {"state": "done"}}}],
                }, [("window.aizaExt.app.openSession(" + json.dumps(meta) + ")", 1000),
                    ("const b=document.querySelector('.status-card-ok'); out.visible=!!b; if (b) b.click()", 900)])
                self.assertEqual(out.get("visible"), mode != "read", out)
                posts = [url for method, url, _ in out["log"] if method=="POST" and
                         url.endswith(("/messages", "/resume", "/checked", "/keys"))]
                self.assertEqual(posts, [] if mode == "read" else [path+"/checked"], out)


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageChatTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(max_workers=4) as pool:
            cls.results = dict(zip(CASES, pool.map(lambda v: F.PageFailureTest.run_case(*v), CASES.values())))

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out)
        self.assertNotIn("missing", out)
        self.assertEqual(out["errors"], [])
        return out

    @staticmethod
    def posted(out, path):
        return [b for m, p, b in out["log"] if m == "POST" and p == path]

    def test_a_decision_with_no_card_opens_the_box_instead_of_sending(self):
        # 2026-12-09, the user via the aiza 担当 answers no 要判断
        out = self.got("status card: ✓ 確認した")
        self.assertEqual(out["what"], "🙋 画面を見る")
        self.assertEqual(out["after"], "2")          # right under that reply
        self.assertEqual(self.posted(out, f"/sessions/{S0}/messages"), [])
        self.assertEqual(out["focused"], "text")
        self.assertTrue(out["folded"])

    def test_checked_of_a_hand_still_sends(self):
        sent = self.posted(self.got("status card: ✓ of a 要手伝い sends"), f"/sessions/{S0}/messages")
        self.assertEqual([b["text"] for b in sent], ["確認しました"])

    def test_checked_of_a_check_sends_nothing(self):
        out = self.got("status card: ✓ of a 要確認")
        self.assertEqual(len(self.posted(out, f"/sessions/{S0}/checked")), 1)
        self.assertEqual(self.posted(out, f"/sessions/{S0}/messages"), [])
        self.assertEqual(self.got("status card: gone after ✓ 確認済み")["n"], 0)

    def test_the_card_says_which_kind(self):
        self.assertEqual(self.got("status card: 要確認 and 要手伝い")["check"], "👀 画面を見る")
        self.assertEqual(self.got("status card: 要手伝い")["hand"], "✋ ログインしてほしい")

    def test_later_only_folds_the_card(self):
        out = self.got("status card: 後で folds it")
        self.assertTrue(out["folded"])
        self.assertEqual(self.posted(out, f"/sessions/{S0}/messages"), [])

    def test_no_card_while_a_question_is_open(self):
        self.assertEqual(self.got("status card: not while a question is open, nor after a newer message")["withAsk"], 0)

    def test_no_card_for_a_reply_that_does_not_need_you(self):
        self.assertEqual(self.got("status card: a reply that does not need you")["n"], 0)

    def test_what_a_visitor_or_an_ai_writes_is_never_markup(self):
        out = self.got("injection: text stays text")
        self.assertIsNone(out["pwned"])
        self.assertEqual(out["tags"], 0)
        self.assertEqual(out["jsLinks"], 0)
        self.assertTrue(out["text"])           # shown, as text

    def test_an_older_page_draws_as_the_first_page_does(self):
        first = self.got("history: the first page")["shape"]
        older = self.got("history: an older page")["shape"]
        self.assertEqual(older, first)
        kinds = {c for c, _, _ in first}
        for k in ("bubble user", "bubble agent", "bubble agent thought", "bubble system", "toolgroup"):
            self.assertIn(k, kinds)
        self.assertIn(["bubble system", "終了しました (終了コード 2)", "23"], first)
        self.assertIn(["bubble user", "未送信⏎なし", "20"], first)
        self.assertIn(["bubble user", "長い依頼📄 ファイルにして渡した", "25"], first)

    def test_a_tie_notices_mark_is_an_icon(self):
        out = self.got("tie notices: the head's mark is an icon")
        self.assertEqual(out["icons"], [1, 1, 1, 0])
        for got, e in zip(out["words"], TIES):
            self.assertIn(e["text"], got)   # the same text (copying), and nothing read as HTML
        self.assertEqual(out["tags"], 0)

    def test_talkto_is_one_line_and_a_tap_opens_it(self):
        out = self.got("talkto: folded, a tap opens it")
        self.assertEqual(out["sums"], [
            "🔗 担当から · 枝 n0000000000a1 · 置き場のヒントの直しをお願いします。1. 一覧の上に一行のヒント 2. 覚えたら消す",
            "↗ 🔗 「担当」へ · 枝 n0000000000a1 · 配備しました(abc1234)。試験は係が後追いします。",
            "🐝 協力「調べ係」から · 見つけました",
            "↗ 🐝 協力「調べ係」⤴ 親「親」へ · ありがとう"])
        self.assertEqual(out["open"], [False] * 4)
        self.assertEqual(out["cls"], ["bubble user talk", "bubble agent talk talk-sent"] * 2)
        self.assertTrue(out["opened"])
        self.assertEqual(out["full"], TALK_IN)
        self.assertEqual(out["seqs"], ["30", "31", "32", "33"])   # kept by seq: what Claude took is matched as before

    def test_moved_child_replies_can_be_closed(self):
        self.assertEqual(self.got("moved child replies")["states"], [[False, True, False]] * 2)

    def test_one_question_is_answered_by_a_tap(self):
        out = self.got("ask: one question, a tap answers")
        self.assertEqual(self.posted(out, f"/sessions/{S0}/ask"), [{"ask_id": "a1", "answer": {"answers": {"どれにしますか": "A"}}}])
        self.assertEqual(out["note"], "答えました: A")
        self.assertTrue(out["disabled"])
        self.assertEqual(out["on"], ["A"])          # marked before 送る
        self.assertTrue(out["radio"])
        self.assertIsNone(out["how"])   # no word by the question (the user)
        self.assertIn("circle cx='12' cy='12' r='1'", urllib.parse.unquote(out["mark"]))   # circle-dot
        self.assertEqual(out["w1"], out["w0"])   # a tap does not move the buttons (the user, 2026-12-04)

    def test_a_pick_and_a_note_go_together(self):
        out = self.got("ask: a pick and a note go together")
        self.assertEqual(self.posted(out, f"/sessions/{S0}/ask"),
                         [{"ask_id": "a1", "answer": {"answers": {"どれにしますか": "A — 注: 急ぎで"}}}])

    def test_multi_select_only_none_picked_sends(self):
        out = self.got("ask: multi-select only, none picked")
        self.assertTrue(out["ready"]); self.assertFalse(out["disabled"]); self.assertEqual(out["lacking"], 0)
        self.assertEqual(self.posted(out, f"/sessions/{S0}/ask"),
                         [{"ask_id": "a1", "answer": {"answers": {"問0": "(選択なし)", "問1": "(選択なし)", "問2": "(選択なし)"}}}])

    def test_the_boxs_words_answer_the_open_card(self):
        out = self.got("ask: the box's words answer the card")
        self.assertEqual(self.posted(out, f"/sessions/{S0}/ask"), [{"ask_id": "a1", "answer": {"answers": {"どれにしますか": "A — 注: 急ぎで"}}}])
        self.assertEqual(self.posted(out, f"/sessions/{S0}/messages"), [])   # not a typed message (it dismissed the card)
        self.assertEqual(out["box"], "")
        out = self.got("ask: the box's words alone, by 送信")
        self.assertEqual(self.posted(out, f"/sessions/{S0}/ask"), [{"ask_id": "a1", "answer": {"answers": {"どれにしますか": "どちらでもない"}}}])
        self.assertEqual(self.posted(out, f"/sessions/{S0}/messages"), [])

    def test_previews_are_shown_and_the_pick_goes(self):
        out = self.got("ask: options with previews")
        self.assertEqual(out["previews"], [f"+--+\n|案{k}|\n+--+" for k in range(4)])
        self.assertEqual(self.posted(out, f"/sessions/{S0}/ask"), [{"ask_id": "a1", "answer": {"answers": {"形は": "案2"}}}])

    def test_the_boxs_words_fill_the_first_open_question(self):
        out = self.got("ask: the box's words with two questions")
        self.assertEqual(out["other"], ["別の案", ""])
        self.assertEqual(out["lacking"], 1)          # the second still to answer: not sent yet
        self.assertEqual(self.posted(out, f"/sessions/{S0}/messages"), [])
        self.assertEqual(self.posted(out, f"/sessions/{S0}/ask"), [{"ask_id": "a1", "answer": {"answers": {"一つ目": "別の案", "二つ目": "Q"}}}])

    def test_other_only_and_the_empty_boxs_run_sends_the_card(self):
        out = self.got("ask: その他 only, then the empty box's 実行")
        self.assertEqual(self.posted(out, f"/sessions/{S0}/ask"), [{"ask_id": "a1", "answer": {"answers": {"どれを": "別のやり方で"}}}])
        self.assertEqual(self.posted(out, f"/sessions/{S0}/messages"), [])   # no bare Enter past the card
        out = self.got("ask: the empty box's 実行 with a question unanswered")
        self.assertEqual((out["lacking"], out["open"]), (1, True))
        self.assertEqual(self.posted(out, f"/sessions/{S0}/ask"), [])
        self.assertEqual(self.posted(out, f"/sessions/{S0}/messages"), [])

    def test_questions_go_together_once_each_has_an_answer(self):
        out = self.got("ask: questions, 送る waits for every one")
        # A multi-select question picked none is an answer too (2026-12-05, the user): 「(選択なし)」. The one-pick question still needs one.
        self.assertEqual(out["lacking"], 1)   # only 二つ目 (one pick) is marked
        self.assertFalse(out["ready0"])       # X and Y tapped twice: 複数 has none (an answer), 二つ目 nothing
        self.assertTrue(out["ready1"])        # 二つ目 has words: every question has an answer
        self.assertEqual(out["lacking1"], 0)
        self.assertEqual(out["lacking2"], 0)  # Enter sent, nothing marked
        self.assertEqual(self.posted(out, f"/sessions/{S0}/ask"),
                         [{"ask_id": "a1", "answer": {"answers": {"複数": "(選択なし)", "二つ目": "自由に"}}}])

    def test_a_locked_answer_stays_on_the_card_and_asks_again(self):
        # the deployment notes (2026-11-29, the user): refused -> nothing sent, the card keeps
        # the choices and says so; the next tap unlocks and sends the same answer.
        out = self.got("ask: locked, the passkey refused, then given")
        self.assertIn("届けていません", out["note1"])
        self.assertEqual(out["on1"], ["X"])
        self.assertEqual(out["other1"], "自由に")
        self.assertFalse(out["done1"])
        self.assertTrue(out["enabled1"])
        self.assertTrue(out["done2"])
        self.assertFalse(out["note2"])
        sent = {"ask_id": "a1", "answer": {"answers": {"複数": "X", "二つ目": "自由に"}}}
        self.assertEqual(self.posted(out, f"/sessions/{S0}/ask"), [sent, sent, sent])
        self.assertEqual(sum(1 for _, p, _ in out["log"] if p == "/unlock/begin-assertion"), 3)   # load, refused, given

    def test_an_answer_that_never_arrived_is_said_kept_and_sent_again(self):
        # the deployment notes (2026-11-29, the user): a POST that hangs is given up, the card says so
        # and stays open, and after the card is drawn again 送り直す sends it.
        out = self.got("ask: an answer that never arrived")
        self.assertEqual(out["sending"], "送っています…")
        self.assertIn("届いていません", out["note1"])
        self.assertIn("送り直す", out["note1"])
        self.assertFalse(out["done1"])
        self.assertTrue(out["enabled1"])
        self.assertEqual(out["kept1"], 1)
        self.assertIn("前に押した答えがまだ届いていません", out["note2"])
        self.assertTrue(out["done3"])
        self.assertFalse(out["note3"])
        self.assertEqual(out["kept3"], 0)
        sent = {"ask_id": "a1", "answer": {"answers": {"複数": "X", "二つ目": "自由に"}}}
        self.assertEqual(self.posted(out, f"/sessions/{S0}/ask"), [sent])   # the hung one never left the page

    def test_delivered_is_not_answered_until_claude_has_it(self):
        out = self.got("ask: delivered, waiting for Claude")
        self.assertEqual(out["note"], "📨 届きました・Claude が受け取るのを待っています: A")
        self.assertTrue(out["sent"])
        self.assertFalse(out["done"])
        self.assertTrue(out["disabled"])
        out = self.got("ask: the log says waiting")
        self.assertTrue(out["note"].startswith("📨 届きました"))
        self.assertTrue(out["sent"])
        self.assertTrue(out["disabled"])

    def test_an_answer_claude_did_not_use_says_so(self):
        out = self.got("ask: an answer Claude did not use")
        self.assertEqual(out["note"], "回答は受け取られませんでした: A")
        self.assertTrue({"unused", "done", "ask-inactive"}.issubset(out["cls"].split()))
        self.assertNotIn("sent", out["cls"].split())

    def test_the_screen_panel_is_drawn_again(self):
        out = self.got("screen: drawn again after the card is answered")
        self.assertEqual(out["after"], "答えた後")
        self.assertTrue(out["done"])
        out = self.got("screen: drawn again when the page wakes")
        self.assertEqual((out["before"], out["after"]), ("質問の画面", "答えた後"))

    def test_a_cards_explanation_is_shown_from_its_head(self):
        out = self.got("ask: a long explanation is shown from its head")
        b, a = out["before"], out["after"]
        self.assertTrue(0 <= b["head"] <= 20, b)          # the explanation's head at the top
        self.assertGreater(b["card"], b["height"], b)      # the card below, out of sight
        self.assertEqual(b["button"], "↓ カードへ")
        self.assertTrue(0 <= a["card"] < a["height"], a)  # one tap: the card in sight
        self.assertEqual(a["button"], "")
        out = self.got("ask: a short explanation stays at the bottom")
        self.assertTrue(out["before"]["atBottom"], out["before"])
        self.assertEqual(out["before"]["button"], "")
        out = self.got("ask: a card that comes live is shown with its explanation")
        b = out["before"]
        self.assertTrue(0 <= b["head"] <= 20, b)
        self.assertEqual(b["button"], "↓ カードへ")

    def test_the_options_descriptions_are_shown_and_send_is_the_default_button(self):
        out = self.got("ask: the options' descriptions shown")
        self.assertEqual(out["descs"], [["A案", "返信を短くする", "B案", "添付を付けて送る"]])   # only the question that has them
        self.assertEqual(out["opts"], ["A案", "B案", "今", "後で"])                         # the buttons as before
        bg, _accent = out["send"]
        self.assertEqual(bg, "oklch(0.922 0 0)")   # button.tsx's default: bg-primary (B2, 12/16 the user)

    def test_waiting_cards_stay_at_the_bottom(self):
        out = self.got("ask: waiting cards stay at the bottom")
        seqs = [x for x in out["end"] if x]
        self.assertEqual(seqs[:3], ["1", "3", "4"], out)
        self.assertEqual(seqs[-1], "6", out)                     # the one still waiting, last
        self.assertLess(seqs.index("2"), seqs.index("9"))        # answered: in the flow again, where it was then
        self.assertLess(seqs.index("7"), seqs.index("2"))        # what came before the answer stays above it
        self.assertTrue(out["visible"])                          # not under the composer

    def test_a_long_choice_name_leaves_room_for_its_description(self):
        out = self.got("ask: a long choice name")
        self.assertGreater(out["ratio"], 0.6, out)        # not a narrow column beside a wide name

    def test_a_permission_denied_with_a_reason(self):
        out = self.got("ask: a permission denied with a reason")
        self.assertEqual(self.posted(out, f"/sessions/{S0}/ask"),
                         [{"ask_id": "a1", "answer": {"behavior": "deny", "message": "危ない"}}])

    def test_a_card_no_longer_open_says_so(self):
        out = self.got("ask: a card no longer open")
        self.assertEqual(out["note"], "このカードにはもう回答できません")
        self.assertTrue(out["inactive"])
        self.assertEqual(out["choices"], [["許可", True], ["拒否", True]])
        self.assertEqual(out["alerts"], [])

    def test_a_posts_page_shows_it_all_as_text_and_allows(self):
        out = self.got("out: a post's page, allowed")
        self.assertFalse(out["term"])    # an outward action is answered here only
        page = out["page"]
        self.assertEqual(page[0], "aiza-out slack(o1)")
        self.assertIn("許可を待っています", page)
        # the URL first; the name is what the preparing side wrote (audit)
        self.assertIn("https://example.slack.com/archives/C1\n名前「#x」は用意した側の申告(開くのは上の URL)", page)
        self.assertIn("<b>本文</b>", page)     # as text, not HTML
        self.assertIn("h" * 64, page)
        self.assertEqual(out["links"], [[f"/agents/api/sessions/{S0}/out/o1/att/0", "a b.pdf"],
                                        [f"/agents/api/sessions/{S0}/out/o1/att/1", "c.png"]])
        self.assertEqual(out["buttons"], ["許可", "許可しない", "閉じる"])
        self.assertEqual(self.posted(out, f"/sessions/{S0}/out/o1"), [{"allow": True}])
        self.assertTrue(out["closed"])

    def test_a_mails_page_and_not_allowing_it(self):
        out = self.got("out: a mail's page, not allowed")
        page = out["page"]
        for v in ("x@example.com", "y@example.com", "件名", "返信", "本文", "なし"):
            self.assertIn(v, page)
        self.assertNotIn("Bcc", page)
        self.assertEqual(self.posted(out, f"/sessions/{S0}/out/o1"), [{"allow": False}])
        self.assertTrue(out["closed"])

    def test_an_answered_action_has_nothing_to_answer(self):
        out = self.got("out: done, no answer to give")
        self.assertIn("実行済み", out["page"])
        self.assertEqual(out["buttons"], ["閉じる"])
        self.assertTrue(out["closed"])

    def test_a_queued_message_stays_below_until_taken(self):
        out = self.got("live: a queued message stays below until taken")
        self.assertEqual([(t, s) for _, t, s in out["shape"]], [("needle", "1"), ("前の続き", "3"), ("待ち", "2"), ("返事", "5")])
        self.assertNotIn("queued", " ".join(c for c, _, _ in out["shape"]))

    def test_a_message_written_again_replaces_its_first_copy(self):
        out = self.got("live: a message written again where Claude took it")
        self.assertEqual([(t, s) for _, t, s in out["shape"]], [("needle", "1"), ("前の続き", "3"), ("待ち", "4"), ("返事", "5")])

    def test_a_live_tail_is_replaced_by_what_settles(self):
        out = self.got("live: a live tail, then what settles")
        self.assertEqual([(c, t) for c, t, _ in out["live"] if "live" in c], [("bubble agent live", "途中まで")])
        self.assertEqual([t for _, t, _ in out["shape"]], ["needle", "できた"])

    def test_what_a_tap_on_an_attachment_opens(self):
        out = self.got("attachments: what a tap opens")
        files = f"/agents/api/sessions/{S0}/files/"
        self.assertEqual([u.replace(files, "F:") for u in out["opened"]], [
            "F:m.obj",                  # no 3D viewer here: the file itself
        ])
        self.assertEqual(sorted(out["links"]), sorted([f"/agents/outbox-browse.html?session={S0}&dir=d&name=d", files + "a.txt", files + "b.zip"]))
        self.assertEqual([u.replace(files, "F:") for u in out["imgs"]], ["_blank F:p.png"])

    def test_the_copy_button(self):
        out = self.got("code: the copy button")
        self.assertEqual(out["copied"], ["ls -l 日本"])
        self.assertEqual(out["mark"], "✓")
        self.assertEqual(out["after"], "⧉")
        self.assertEqual(out["fallback"], "✓")   # the clipboard refused: the old way

    def test_the_screen_pane_its_older_lines_and_back_to_live(self):
        out = self.got("screen: the pane, its older lines, back to live")
        self.assertEqual(out["shown"], "画面S0")
        self.assertFalse(out["live0"])
        self.assertEqual(out["older"], "古い1\n古い2\n画面S0")
        self.assertTrue(out["live1"])          # the way back to live shows while reading back
        self.assertEqual(out["older2"], out["older"])   # nothing more back there
        self.assertEqual(out["back"], "画面S0")
        self.assertTrue(out["closed"])
        resized = self.posted(out, f"/sessions/{S0}/resize")
        self.assertEqual(len(resized), 1)
        self.assertEqual(sorted(resized[0]), ["cols", "rows"])

    def test_a_late_screen_does_not_show_in_another_session(self):
        out = self.got("screen: an answer about the session left")
        self.assertEqual(out["at"], S1)
        self.assertEqual(out["shown"], "")   # s1 has nothing on its screen yet

    def test_the_subagents_list_and_a_log(self):
        out = self.got("agents: the list, one's log, back")
        self.assertEqual(out["rows"], ["[Explore]探す", "[?]g2"])
        self.assertIn("見つけた", out["detail"])
        self.assertEqual(out["link"], "https://example.com/x")
        self.assertEqual(out["again"], 2)
        self.assertTrue(out["closed"])          # closing the screen closes it too

    def test_a_late_subagents_list_does_not_show_in_another_session(self):
        out = self.got("agents: an answer about the session left")
        self.assertNotIn("S0の", out["shown"])


if __name__ == "__main__":
    unittest.main()
