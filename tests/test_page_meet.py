"""発表の形 on the phone (the deployment notes, 2026-11-30): the bar over the
tree for a live meeting, the listener's panel (the node now shown, their own
AI's explanation made before, a question left on the node), the
presenter's (next, joining the room's screen picked from the list, what was
decided), and making a meeting from a node shared with the lab.

    python3 -m unittest discover -s tests -v
"""
import json
import re
import subprocess
import tempfile
import unittest

from page_harness import T0, serve
from test_page_flow import CHROME
from test_page_tree import PROBE

A, B, C = "n0000000000d1", "n0000000000d2", "n0000000000d3"
EXTRA = [{"id": A, "parent": None, "title": "研究の根", "visibility": "lab", "created_ts": T0},
         {"id": B, "parent": A, "title": "実験A", "visibility": "lab", "created_ts": T0},
         {"id": C, "parent": A, "title": "実験B", "visibility": "lab", "created_ts": T0}]
NODES = [{"id": A, "parent": None, "title": "研究の根", "state": "open", "ball": {}, "changes": [], "questions": 0, "shows": []},
         {"id": B, "parent": A, "title": "実験A", "state": "open", "session_owner": "v", "ball": {"kind": "person", "who": "v", "text": "見て"},
          "changes": ["new", "stalled"], "questions": 1, "shows": [{"i": 0, "file": "fig1.png", "by": "v"}],
          "summary": {"text": "条件Aで差が出た", "by": "v"}},
         {"id": C, "parent": A, "title": "実験B", "state": "done", "ball": {}, "changes": ["done"], "questions": 0, "shows": []}]


def meeting(presenter, cur=B, moderator=None, agenda=None, holder=None, mode="tree"):
    ag = agenda if agenda is not None else [{"who": presenter, "minutes": 10, "nodes": [A], "links": [], "share": "", "state": "now",
                                             "started": T0, "ended": None, "extra": 0}]
    return {"id": "m0000000000e1", "moderator": moderator or presenter, "presenter": presenter, "title": "週の会議", "state": "live",
            "roots": [A], "cur": cur, "open": [A], "since": T0 - 86400, "people": [], "rev": 3, "screens": 1, "outcomes": [],
            "agenda": ag, "turn": 0, "holder": holder or presenter, "mode": mode, "material": None,
            "questions": [{"id": "q1", "node": B, "who": "w", "text": "なぜこの条件?", "ts": T0, "during": True,
                           "to_presenter": True, "answers": [], "to_maker": False, "maker": None}]}


PRES = [{"who": "u", "minutes": 10, "nodes": [A, B], "state": "now", "started": T0, "ended": None, "extra": 0, "share": "",
         "links": [{"title": "デモ", "url": "https://example.org/demo", "embed": False}]},
        {"who": "w", "minutes": 5, "nodes": [C], "links": [], "share": "", "state": "waiting", "started": None, "ended": None, "extra": 0}]
TURN = [{"who": "u", "minutes": 10, "nodes": [A], "links": [], "share": "", "state": "waiting", "started": None, "ended": None, "extra": 0}]


DECK_EXTRA = [dict(EXTRA[0], owner="u"), dict(EXTRA[1], owner="u", links={"session": "aaaaaaaaaa00"}, session_owner="u"),
              dict(EXTRA[2], owner="v", links={"session": "cccccccccc01"}, session_owner="v")]
DECK_NODES = [dict(NODES[0], summary={"text": "x", "did": "条件を変えて回した", "found": "差が出た", "by": "u",
                                      "sources": [{"kind": "session", "ref": "aaaaaaaaaa00#4"}]}), NODES[1], NODES[2]]
PLANNED = dict(meeting("u", cur=None, agenda=[{"who": "u", "minutes": 10, "nodes": [A], "links": [], "share": "", "state": "waiting",
                                                "started": None, "ended": None, "extra": 0}], mode="wait"), state="planned", turn=None)
EXPLAIN = {"items": {"explain": {"did": "条件Aで回した", "why": "比べるため", "found": "差があった", "open": "条件Bはまだ", "ts": T0,
                                 "sources": [{"kind": "node", "ref": B}]}}, "queued": []}
BAR = "document.querySelector('#meet-bar .meet-bar-btn')"
# 図の候補: a long press on the i-th figure (picks or drops it), and the finger lifted after
FIGS = "const figs = () => document.querySelectorAll('.aiza-pop-meet .meet-figs .meet-fig');"
LONG = lambda i: f"document.querySelectorAll('.aiza-pop-meet .meet-figs .meet-fig')[{i}].dispatchEvent(new PointerEvent('pointerdown', {{ bubbles: true, clientX: 5, clientY: 5 }}));"
LIFT = lambda i: ("window.__lifted = document.querySelectorAll('.aiza-pop-meet .meet-figs .meet-fig');"
                  f" window.__lifted[{i}].dispatchEvent(new PointerEvent('pointerup', {{ bubbles: true }})); window.__lifted[{i}].click();")
D, E, F = "n0000000000d4", "n0000000000d5", "n0000000000d6"
# the meeting is the whole screen, with its tabs before it (2026-12-02): 🎤 発表する is one's own
TAB = "document.querySelector('.aiza-pop-meet .meet-tab-body')"
PREP_OPEN = "[...document.querySelectorAll('.aiza-pop-meet .meet-tab')].find((b) => b.textContent.includes('発表する')).click()"
BULK_GO = "[...document.querySelectorAll('.aiza-pop-meet .meet-bulk button')].find((b) => b.textContent.includes('会議室に出す要約を作る')).click()"
BULK_READ = ("const b = document.querySelector('.aiza-pop-meet .meet-bulk'); out.progress = (b.querySelector('.meet-bulk-progress') || {}).textContent;"
             " out.fails = [...b.querySelectorAll('.meet-bulk-fail')].map((e) => e.textContent);")
PREP_EXTRA = EXTRA + [{"id": D, "parent": None, "title": "別の木", "visibility": "lab", "created_ts": T0 + 5},
                      {"id": E, "parent": D, "title": "枝E", "visibility": "lab", "created_ts": T0 + 5},
                      {"id": F, "parent": A, "title": "ひみつの枝", "created_ts": T0 + 9}]
PREP_M = dict(PLANNED, agenda=[dict(PLANNED["agenda"][0], nodes=[B])])
BULK_M = dict(PLANNED, agenda=[dict(PLANNED["agenda"][0], nodes=[A, B])])
# 🎧 聞く and ▶ 練習する (2026-12-02): u presents 実験A, w presents 実験B
LISTEN_M = dict(PLANNED, roots=[B, C], agenda=[dict(PLANNED["agenda"][0], nodes=[B, A], minutes=7,
                                                    links=[{"title": "デモ", "url": "https://example.org/demo", "embed": False}]),
                                                dict(PLANNED["agenda"][0], who="w", nodes=[C])])
# 要点 and 画面分け (2026-12-03): 実験A with 3 figures and 2 points -- by itself two screens (2 + 1 figures)
PTS = ["指令値 0.5 で回った", "電圧 3V では回らない"]
PAGE_NODES = [NODES[0], dict(NODES[1], shows=[{"i": i, "file": f"g{i}.png", "by": "u"} for i in range(3)],
                             summary={"text": "x", "did": "回した", "points": PTS, "by": "u"}), NODES[2]]
PAGE_EXTRA = [EXTRA[0], dict(EXTRA[1], owner="u", links={"session": "aaaaaaaaaa00"}, session_owner="u",
                             shows=[{"session": "aaaaaaaaaa00", "file": f"g{i}.png", "by": "u"} for i in range(3)],
                             summary={"text": "x", "did": "回した", "points": PTS, "by": "u"}), EXTRA[2]]
CASES = {
    "listener": ({"/meetings": {"meetings": [meeting("v")]}, "/meetings/m0000000000e1": {"meeting": meeting("v"), "nodes": NODES},
                  "/meet/explain": EXPLAIN, "meet:question": {"ok": True}}, [
        ("", 400),
        (f"out.bar = {BAR}.textContent; {BAR}.click()", 900),
        ("const p = document.querySelector('.aiza-pop-meet'); out.text = p.textContent;"
         " out.rows = [...p.querySelectorAll('.meet-row')].map((r) => r.textContent);"
         " out.buttons = [...p.querySelectorAll('button')].map((b) => b.textContent);"
         " p.querySelector('.meet-ask').value = '条件Bは?'; [...p.querySelectorAll('button')].find((b) => b.textContent === '質問する').click()", 700),
    ]),
    "presenter": ({"/meetings": {"meetings": [meeting("u", cur=A, agenda=PRES)]},
                   "/meetings/m0000000000e1": {"meeting": meeting("u", cur=A, agenda=PRES), "nodes": NODES},
                   "/meet/explain": {"items": {}, "queued": []}, "meet:go": {"ok": True}, "meet:mode": {"ok": True}, "meet:next": {"ok": True},
                   "/meet/pair": {"ok": True, "screen": {"id": "s1", "name": "3F 会議室", "mark": ["🍎", "#e5534b"]}},
                   "/meet/screens": {"screens": [{"id": "s1", "name": "3F 会議室", "mark": ["🍎", "#e5534b"], "kind": "acct", "busy": False},
                                                {"id": "s2", "name": "", "mark": ["🐟", "#539bf5"], "kind": "user", "busy": True}]}}, [
        ("", 400),
        (f"out.bar = {BAR}.textContent; {BAR}.click()", 900),
        ("const p = document.querySelector('.aiza-pop-meet'); out.buttons = [...p.querySelectorAll('button')].map((b) => b.textContent);"
         " out.agenda = [...p.querySelectorAll('.meet-entry')].map((e) => e.textContent);"
         " [...p.querySelectorAll('button')].find((b) => b.textContent === '次へ ▶').click()", 600),
        ("const p = document.querySelector('.aiza-pop-meet'); [...p.querySelectorAll('button')].find((b) => b.textContent === '↗ デモ').click()", 600),
        ("const p = document.querySelector('.aiza-pop-meet'); [...p.querySelectorAll('button')].find((b) => b.textContent.startsWith('終わる → 次の')).click()", 600),
        ("const p = document.querySelector('.aiza-pop-meet'); [...p.querySelectorAll('button')].find((b) => b.textContent === '📺 画面をつなぐ').click()", 600),
        ("const p = document.querySelector('.aiza-pop-meet'); out.screens = [...p.querySelectorAll('.meet-screen-item')].map((b) => [b.textContent, b.disabled]);"
         " p.querySelector('.meet-screen-item').click()", 600),
        ("const p = document.querySelector('.aiza-pop-meet'); out.joined = p.querySelector('.meet-screen-joined').textContent", 100),
    ]),
    "your turn": ({"/meetings": {"meetings": [meeting("u", cur=None, moderator="v", agenda=TURN, mode="wait")]},
                   "/meetings/m0000000000e1": {"meeting": meeting("u", cur=None, moderator="v", agenda=TURN, mode="wait"), "nodes": NODES},
                   "/meet/explain": {"items": {}, "queued": []}, "meet:begin": {"ok": True}}, [
        ("", 400),
        (f"out.bar = {BAR}.textContent; {BAR}.click()", 900),
        ("const p = document.querySelector('.aiza-pop-meet'); out.turn = p.querySelector('.meet-your-turn').textContent;"
         " out.buttons = [...p.querySelectorAll('button')].map((b) => b.textContent);"
         " [...p.querySelectorAll('button')].find((b) => b.textContent === '▶ 始める').click()", 600),
    ]),
    # 図の候補 (2026-12-01): a planned meeting's 持ち物 gathers the figures of the sessions under one's node --
    # one's own (s0) and another person's shared with one (v's) -- they are checked, ordered and saved;
    # the node's one-page summary in four parts
    "deck": ({"/meetings": {"meetings": [PLANNED]}, "/meetings/m0000000000e1": {"meeting": PLANNED, "nodes": DECK_NODES},
              "/meet/explain": {"items": {}, "queued": []}, "/meet/files": {"files": [{"file": "plot.png"}, {"file": "notes.txt"}]},
              "/shared/v/sessions/cccccccccc01/outbox-dirs": {"dir": "", "subdirs": [], "files": [{"name": "table.csv"}, {"name": "x.log"}]},
              "/meet/deck": {"ok": True}}, [
        ("", 500),
        (f"{BAR}.click()", 1200),
        # 🎤 発表する: the item's row opened shows its figures and its summary
        ("document.querySelector('.aiza-pop-meet .meet-prep-row').open = true", 1200),
        ("const p = document.querySelector('.aiza-pop-meet'); const f = p.querySelector('.meet-figs');"
         " out.figs = f ? [...f.querySelectorAll('.meet-fig-name')].map((e) => e.textContent) : null;"
         " out.summary = [...p.querySelectorAll('.meet-summary-edit')].map((x) => x.value).join(' | ');"
         " out.inputs = f.querySelectorAll('.meet-fig input').length;"
         # 要約を全部 in the panel's 持ち物 too (2026-12-02, the user)
         " out.bulk_in_panel = [...p.querySelectorAll('.meet-bulk button')].map((b) => b.textContent);"
         # no checkbox; the panel is the screen's width (2026-12-02)
         " out.wide = Math.round(p.querySelector('.box').getBoundingClientRect().width) >= p.clientWidth - 20;"
         " " + LONG(1), 700),
        (LIFT(1) + " out.big_after_lift = !!document.querySelector('.meet-fig-big'); " + FIGS + " " + LONG(0), 700),
        (LIFT(0), 1700),
        # 選ぶ型 (ui.pick, 2026-12-05): picking, the band says how many and a tap picks; ended, a tap
        # opens it full size and picks nothing
        (FIGS + " out.band = (document.querySelector('.pick-band-text') || {}).textContent;"
         " out.checks = [...figs()].map((c) => (c.querySelector('.pick-check') || {}).textContent);"
         " document.querySelector('.pick-band-end').click()", 300),
        (FIGS + " out.picked = [...figs()].filter((c) => c.classList.contains('picked')).length;"
         " out.marks = [...figs()].map((c) => (c.querySelector('.pick-mark') || {}).textContent || ''); figs()[0].click();"
         " out.big = !!document.querySelector('.meet-fig-big'); document.querySelector('.meet-fig-big').click();", 300),
        ("const f = document.querySelector('.aiza-pop-meet .meet-figs'); out.order = [...f.querySelectorAll('.meet-item .meet-ttl')].map((e) => e.textContent);"
         " f.querySelectorAll('.meet-grip')[1].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true }))", 300),
        ("const f = document.querySelector('.aiza-pop-meet .meet-figs'); [...f.querySelectorAll('button')].find((b) => b.textContent === '選んだ図を保存').click()", 600),
    ], DECK_EXTRA),
    # 発表の準備 (2026-12-01): the big page -- trees added, items checked in the trees' order, one order across
    # them, moved, saved as the entry's nodes; an item not shared with the lab is not there
    "prep": ({"/meetings": {"meetings": [PREP_M]}, "/meetings/m0000000000e1": {"meeting": PREP_M, "nodes": NODES},
              "/meet/explain": {"items": {}, "queued": []}, "meet:entry": {"ok": True, "meeting": PREP_M}}, [
        ("", 500),
        (f"{BAR}.click()", 1200),
        (PREP_OPEN, 500),
        ("const g = " + TAB + "; out.prep_rows = [...g.querySelectorAll('.meet-prep-node')].map((r) => r.textContent);"
         " out.order0 = [...g.querySelectorAll('.meet-prep-row-head .meet-ttl')].map((e) => e.textContent);"
         " const row = (t) => [...g.querySelectorAll('.meet-prep-node')].find((r) => r.textContent.includes(t)); row('実験B').querySelector('.meet-prep-check').click();", 300),
        ("const g = " + TAB + "; [...g.querySelectorAll('.meet-prep-node')].find((r) => r.textContent.includes('研究の根')).querySelector('.meet-prep-check').click();", 300),
        ("const g = " + TAB + "; g.querySelector('.meet-prep-add').open = true;"
         " out.cands = [...g.querySelectorAll('.meet-prep-add button')].map((b) => b.textContent);"
         " [...g.querySelectorAll('.meet-prep-add button')].find((b) => b.textContent.includes('別の木')).click()", 300),
        ("const g = " + TAB + "; [...g.querySelectorAll('.meet-prep-node')].find((r) => r.textContent.includes('枝E')).querySelector('.meet-prep-check').click();", 300),
        ("const g = " + TAB + "; out.order1 = [...g.querySelectorAll('.meet-prep-row-head .meet-ttl')].map((e) => e.textContent);"
         " out.trees = [...g.querySelectorAll('.meet-prep-tree-head .meet-ttl')].map((e) => e.textContent);"
         " out.all = g.textContent; const rows = [...g.querySelectorAll('.meet-prep-row-head')];"
         " out.heads = rows.map((r) => [...r.children].map((c) => c.className || c.tagName));"
         " rows[3].querySelector('.meet-grip').dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true }))", 300),
        ("out.focused = document.activeElement.className; const g = " + TAB + "; out.order2 = [...g.querySelectorAll('.meet-prep-row-head .meet-ttl')].map((e) => e.textContent);"
         " [...g.querySelectorAll('button')].find((b) => b.textContent === '持ち物を保存').click()", 800),
        ("out.tab = document.querySelector('.aiza-pop-meet .meet-tab.on').textContent", 100),
    ], PREP_EXTRA),
    # 要約を全部 (2026-12-02): one button drafts the summary of every item one presents, n/all, the ones
    # not made with why; 止める takes the rest off the queue
    "bulk": ({"/meetings": {"meetings": [BULK_M]}, "/meetings/m0000000000e1": {"meeting": BULK_M, "nodes": NODES},
              "/meet/explain": {"items": {}, "queued": [], "failed": {}}}, [
        ("", 500),
        (f"{BAR}.click()", 1200),
        (PREP_OPEN, 500),
        (BULK_GO, 6000),
        (BULK_READ + " const g = " + TAB + ";"
         # at the top of the page, above the trees (on a phone the order's column comes below them)
         " out.bulk_above_trees = g.querySelector('.meet-bulk').getBoundingClientRect().top < g.querySelector('.meet-prep-trees').getBoundingClientRect().top;", 100),
    ], PREP_EXTRA, {
        # (read before it is asked, then while it is made)
        f"GET /meet/explain?node={A}": [{"body": {"items": {}, "queued": [], "failed": {}}},
                                         {"every": True, "body": {"items": {"summary": {"ts": 9, "did": "回した"}}, "queued": [], "failed": {}}}],
        f"GET /meet/explain?node={B}": [{"body": {"items": {}, "queued": [], "failed": {}}},
                                         {"every": True, "body": {"items": {}, "queued": [], "failed": {"summary": {"ts": 9, "why": "empty"}}}}]}),
    "bulk-stop": ({"/meetings": {"meetings": [BULK_M]}, "/meetings/m0000000000e1": {"meeting": BULK_M, "nodes": NODES},
                   "/meet/explain": {"items": {}, "queued": ["summary"], "failed": {}}}, [
        ("", 500),
        (f"{BAR}.click()", 1200),
        (PREP_OPEN, 500),
        (BULK_GO, 600),
        ("[...document.querySelectorAll('.meet-bulk button')].find((b) => b.textContent === '止める').click()", 5000),
        (BULK_READ, 100),
    ], PREP_EXTRA),
    "listen": ({"/meetings": {"meetings": [LISTEN_M]}, "/meetings/m0000000000e1": {"meeting": LISTEN_M, "nodes": NODES},
                "/meet/explain": {"items": {}, "queued": [], "failed": {}}}, [
        ("", 500),
        (f"{BAR}.click()", 1200),
        ("out.tab0 = document.querySelector('.aiza-pop-meet .meet-tab.on').textContent;"
         " out.full = Math.round(document.querySelector('.aiza-pop-meet .box').getBoundingClientRect().width) >= document.querySelector('.aiza-pop-meet').clientWidth - 2;"
         " [...document.querySelectorAll('.aiza-pop-meet .meet-tab')].find((b) => b.textContent.includes('聞く')).click()", 400),
        ("const p = document.querySelector('.aiza-pop-meet'); out.rows = [...p.querySelectorAll('.meet-row .meet-ttl')].map((e) => e.textContent);"
         " out.listen_btns = [...p.querySelectorAll('.meet-tab-body button')].map((b) => b.textContent);"
         " [...p.querySelectorAll('.meet-tab-body button')].find((b) => b.textContent.includes('自分向けの解説を作り置く')).click()", 600),
    ]),
    "practice": ({"/meetings": {"meetings": [LISTEN_M]}, "/meetings/m0000000000e1": {"meeting": LISTEN_M, "nodes": NODES},
                  "/meet/explain": {"items": {}, "queued": [], "failed": {}}}, [
        ("", 500),
        (f"{BAR}.click()", 1200),
        ("window.__before = window.__probeLog ? 0 : 0; [...document.querySelectorAll('.aiza-pop-meet button')].find((b) => b.textContent === '▶ 練習する').click()", 2500),
        ("const g = document.querySelector('.meet-practice'); out.items = [...g.querySelectorAll('.meet-practice-item')].map((b) => b.textContent);"
         " out.title0 = g.querySelector('.meet-node-title').textContent; out.time = g.querySelector('.meet-practice-time').textContent;"
         " out.summary0 = (g.querySelector('.meet-summary') || {}).textContent; out.links = [...g.querySelectorAll('.meet-practice-link')].map((a) => a.textContent);"
         " out.nav_apart = !g.querySelector('.meet-practice-view .meet-nav') && !!g.querySelector('.meet-practice-side > .meet-practice-nav');"
         " [...g.querySelectorAll('button')].find((b) => b.textContent === '次へ ▶').click()", 400),
        ("const g = document.querySelector('.meet-practice'); out.title1 = g.querySelector('.meet-node-title').textContent;"
         " out.next_off = [...g.querySelectorAll('button')].find((b) => b.textContent === '次へ ▶').disabled;"
         " [...g.querySelectorAll('button')].find((b) => b.getAttribute('aria-label') === '閉じる').click()", 300),
        ("out.closed = !document.querySelector('.meet-practice')", 100),
    ]),
    # ▶ 練習する on the room's screen (2026-12-03): the moderator's code row, a meeting's screen refused,
    # then the item, 次へ and a link followed; closing lets it go
    "practice_screen": ({"/meetings": {"meetings": [LISTEN_M]}, "/meetings/m0000000000e1": {"meeting": LISTEN_M, "nodes": NODES},
                         "/meet/explain": {"items": {}, "queued": [], "failed": {}}, "/meet/practice": {"ok": True},
                         "/meet/screens": {"screens": [{"id": "s1", "name": "3F 会議室", "mark": ["🍎", "#e5534b"], "kind": "acct", "busy": False},
                                                {"id": "s2", "name": "", "mark": ["🐟", "#539bf5"], "kind": "user", "busy": True}]}}, [
        ("", 500),
        (f"{BAR}.click()", 1200),
        ("[...document.querySelectorAll('.aiza-pop-meet button')].find((b) => b.textContent === '▶ 練習する').click()", 2500),
        ("const g = document.querySelector('.meet-practice .meet-practice-screen'); out.row = [...g.querySelectorAll('button')].map((b) => b.textContent);"
         " out.hint = g.textContent; g.querySelector('.meet-pair').click()", 600),
        ("document.querySelector('.meet-practice .meet-screen-item').click()", 600),
        ("out.refused = document.body.textContent.includes('その画面は会議に使われています');"
         " document.querySelector('.meet-practice .meet-screen-item').click()", 600),
        ("const g = document.querySelector('.meet-practice'); [...g.querySelectorAll('button')].find((b) => b.textContent === '次へ ▶').click()", 600),
        ("const g = document.querySelector('.meet-practice'); g.querySelector('.meet-practice-link').click()", 600),
        ("const g = document.querySelector('.meet-practice'); out.back = !!g.querySelector('.meet-practice-back');"
         " [...g.querySelectorAll('button')].find((b) => b.getAttribute('aria-label') === '閉じる').click()", 600),
    ], None, {"POST /meet/practice": [{"status": 409, "body": {"error": "meeting"}}]}),
    # the presenter's 次へ goes through the item's screens; the phone shows them cut the same way
    "pages": ({"/meetings": {"meetings": [meeting("u", cur=B, agenda=PRES)]},
               "/meetings/m0000000000e1": {"meeting": meeting("u", cur=B, agenda=PRES), "nodes": PAGE_NODES},
               "/meet/explain": {"items": {}, "queued": []}, "meet:go": {"ok": True}}, [
        ("", 400),
        (f"{BAR}.click()", 900),
        ("const p = document.querySelector('.aiza-pop-meet'); out.no = (p.querySelector('.meet-nav .meet-page-no') || {}).textContent;"
         " out.pages = [...p.querySelectorAll('.meet-page')].map((g) => [g.classList.contains('on'), g.querySelectorAll('img').length]);"
         " out.points = [...p.querySelectorAll('.meet-points li')].map((e) => e.textContent);"
         " [...p.querySelectorAll('.meet-nav button')].find((b) => b.textContent === '次へ ▶').click()", 600),
    ]),
    # ▶ 練習する through the screens, the room's screen told which
    "practice_pages": ({"/meetings": {"meetings": [LISTEN_M]}, "/meetings/m0000000000e1": {"meeting": LISTEN_M, "nodes": PAGE_NODES},
                        "/meet/explain": {"items": {}, "queued": [], "failed": {}}, "/meet/practice": {"ok": True},
                        "/meet/screens": {"screens": [{"id": "s1", "name": "3F 会議室", "mark": ["🍎", "#e5534b"], "kind": "acct", "busy": False},
                                                {"id": "s2", "name": "", "mark": ["🐟", "#539bf5"], "kind": "user", "busy": True}]}}, [
        ("", 500),
        (f"{BAR}.click()", 1200),
        ("[...document.querySelectorAll('.aiza-pop-meet button')].find((b) => b.textContent === '▶ 練習する').click()", 2500),
        ("document.querySelector('.meet-practice .meet-pair').click()", 600),
        ("document.querySelector('.meet-practice .meet-screen-item').click()", 600),
        ("const g = document.querySelector('.meet-practice'); out.no1 = g.querySelector('.meet-page-no').textContent;"
         " out.figs1 = g.querySelectorAll('.meet-fig-grid img').length; out.pts1 = g.querySelectorAll('.meet-points li').length;"
         " [...g.querySelectorAll('button')].find((b) => b.textContent === '次へ ▶').click()", 600),
        ("const g = document.querySelector('.meet-practice'); out.no2 = g.querySelector('.meet-page-no').textContent;"
         " out.figs2 = g.querySelectorAll('.meet-fig-grid img').length; out.pts2 = g.querySelectorAll('.meet-points li').length;"
         " out.title2 = g.querySelector('.meet-node-title').textContent;"
         " [...g.querySelectorAll('button')].find((b) => b.textContent === '次へ ▶').click()", 600),
        ("const g = document.querySelector('.meet-practice'); out.title3 = g.querySelector('.meet-node-title').textContent;"
         " [...g.querySelectorAll('button')].find((b) => b.textContent === '◀ 戻る').click()", 600),
        ("const g = document.querySelector('.meet-practice'); out.back = g.querySelector('.meet-page-no').textContent", 100),
    ], PAGE_EXTRA),
    # 「ここで次の画面」 among the chosen figures, saved; the 要点 put right and published
    "breaks": ({"/meetings": {"meetings": [PLANNED]}, "/meetings/m0000000000e1": {"meeting": PLANNED, "nodes": DECK_NODES},
                "/meet/explain": {"items": {"summary": {"did": "回した", "why": "", "found": "", "open": "", "points": ["AIの要点"], "ts": T0,
                                                         "sources": []}}, "queued": []},
                "/meet/files": {"files": [{"file": "p1.png"}, {"file": "p2.png"}, {"file": "p3.png"}]},
                "/shared/v/sessions/cccccccccc01/outbox-dirs": {"dir": "", "subdirs": [], "files": []},
                "/meet/deck": {"ok": True}}, [
        ("", 500),
        (f"{BAR}.click()", 1200),
        ("document.querySelector('.aiza-pop-meet .meet-prep-row').open = true", 1200),
        (LONG(0), 700),
        (LIFT(0) + " " + LONG(1), 700),
        (LIFT(1) + " " + LONG(2), 700),
        (LIFT(2), 1700),
        ("const f = document.querySelector('.aiza-pop-meet .meet-figs'); out.heads0 = [...f.querySelectorAll('.meet-page-head')].map((e) => e.textContent);"
         " out.auto = f.textContent.includes('区切りは自動です');"
         " const bs = [...f.querySelectorAll('.meet-break')]; out.breaks0 = bs.map((b) => b.textContent); bs[1].click()", 400),
        ("const f = document.querySelector('.aiza-pop-meet .meet-figs'); out.heads1 = [...f.querySelectorAll('.meet-page-head')].map((e) => e.textContent);"
         " out.reset = [...f.querySelectorAll('button')].some((b) => b.textContent === '区切りを自動に戻す');"
         " [...f.querySelectorAll('button')].find((b) => b.textContent === '選んだ図を保存').click()", 900),
        ("const p = document.querySelector('.aiza-pop-meet'); const pe = p.querySelector('.meet-points-edit'); out.pts0 = pe.value;"
         " pe.value = '自分で直した要点\\nもう1行'; [...pe.closest('details').querySelectorAll('button')].find((b) => b.textContent === '要約を出す').click()", 800),
    ], DECK_EXTRA),
    # 図と枝 (2026-12-03): the figures of the nodes under it folded after its own; ⋯ 別の枝へ moves one
    "fig-move": ({"/meetings": {"meetings": [PLANNED]}, "/meetings/m0000000000e1": {"meeting": PLANNED, "nodes": DECK_NODES},
                  "/meet/explain": {"items": {}, "queued": []}, "/meet/files": {"files": [{"file": "plot.png", "mtime": 5}]},
                  "/shared/v/sessions/cccccccccc01/outbox-dirs": {"dir": "", "subdirs": [], "files": [{"name": "table.csv"}]},
                  "/meet/deck": {"ok": True}}, [
        ("", 500),
        (f"{BAR}.click()", 1200),
        ("document.querySelector('.aiza-pop-meet .meet-prep-row').open = true", 1500),
        ("const f = document.querySelector('.aiza-pop-meet .meet-figs');"
         " out.hint0 = [...f.querySelectorAll('.meet-hint')].map((e) => e.textContent).join(' | ');"
         " out.fold0 = (f.querySelector('.meet-figs-below > summary') || {}).textContent;"
         " window.prompt = (label, v) => { out.asked = label; out.was = v; return '" + A + "'; };"
         " f.querySelector('.meet-fig-more').click()", 1500),
        ("const f = document.querySelector('.aiza-pop-meet .meet-figs');"
         " out.own = [...f.querySelectorAll(':scope > div > .meet-fig-grid .meet-fig-name')].map((e) => e.textContent);"
         " out.fold1 = (f.querySelector('.meet-figs-below > summary') || {}).textContent;"
         " out.big = !!document.querySelector('.meet-fig-big')", 100),
    ], DECK_EXTRA, {"POST /meet/figs": [{"body": {"places": {}}}, {"body": {"ok": True}},
                                        {"every": True, "body": {"places": {"u/aaaaaaaaaa00/plot.png": {"node": A, "by": "me"}}}}]}),
    # 追加分だけ (2026-12-03): with one made before, 🤖 adds what is missing (変わりなし when nothing);
    # ⋯ 最初から作り直す asks first and makes it all again
    "summary-add": ({"/meetings": {"meetings": [PLANNED]}, "/meetings/m0000000000e1": {"meeting": PLANNED, "nodes": DECK_NODES},
                     "/meet/explain": {"items": {"summary": {"did": "条件を変えて回した", "why": "", "found": "差が出た", "open": "",
                                                             "points": ["足した要点"], "ts": T0, "added": ["points"], "from": "published",
                                                             "sources": []}}, "queued": [], "same": {}},
                     "/shared/v/sessions/cccccccccc01/outbox-dirs": {"dir": "", "subdirs": [], "files": []}}, [
        ("", 500),
        (f"{BAR}.click()", 1200),
        ("document.querySelector('.aiza-pop-meet .meet-prep-row').open = true", 1200),
        ("const d = document.querySelector('.aiza-pop-meet .meet-points-edit').closest('details');"
         " out.pts = d.querySelector('.meet-points-edit').value; out.did = d.querySelectorAll('.meet-summary-edit')[1].value;"
         " out.hints = [...d.querySelectorAll('.meet-hint')].map((e) => e.textContent);"
         " out.more = !!d.querySelector('.meet-summary-redo');"
         " const ai = [...d.querySelectorAll('button')].find((b) => b.textContent.startsWith('🤖')); out.ai = ai.textContent; ai.click()", 900),
        ("out.alerts1 = window.__alerts.slice(); window.confirm = (m) => { out.conf = m; return true; };"
         " const r = document.querySelector('.aiza-pop-meet .meet-summary-redo'); r.open = true;"
         " [...r.querySelectorAll('button')].find((b) => b.textContent === '最初から作り直す').click()", 900),
        ("out.alerts2 = window.__alerts.slice()", 100),
    ], DECK_EXTRA, {"POST /meet/explain": [{"body": {"queued": False, "same": True, "after_meeting": False}},
                                           {"body": {"queued": True, "after_meeting": False}}]}),
    # 試しの木 (2026-12-04): one's own trial tree is offered in 発表の準備 (with the lab's), another person's is not,
    # and it is nobody's turn in 番ごと
    "trial tree": ({"/meetings": {"meetings": [PLANNED]}, "/meetings/m0000000000e1": {"meeting": PLANNED, "nodes": NODES},
                    "/meet/explain": {"items": {}, "queued": []}}, [
        ("", 800),
        ("out.lab = ui.trees.labNodes().map((n) => n.id); const tt = ui.trees.turns(); out.turns = tt ? Object.values(tt.out).flat().map((n) => n.id) : null", 300),
    ], EXTRA + [{"id": "n0000000000f1", "parent": None, "title": "試しの根", "visibility": "self", "owner": "u", "trial": True, "created_ts": T0},
                {"id": "n0000000000f2", "parent": "n0000000000f1", "title": "試しの枝", "visibility": "self", "owner": "u", "created_ts": T0},
                {"id": "n0000000000f3", "parent": None, "title": "人の試し", "visibility": "lab", "owner": "v", "trial": True, "created_ts": T0}]),
    "make": ({"meet:new": {"ok": True, "meeting": meeting("u")}, "/meetings/m0000000000e1": {"meeting": meeting("u"), "nodes": NODES},
              "/meet/explain": {"items": {}, "queued": []}}, [
        ("", 500),
        (f"window.__popManual = true; ui.meet.present('{A}')", 400),
        ("const p = document.querySelector('.aiza-pop-meet'); out.title = p.querySelector('input').value;"
         " [...p.querySelectorAll('button')].find((b) => b.textContent === '会議を作る').click()", 900),
    ]),
}


def run_case(gets, steps, extra=None, faults=None):
    js = "[" + ",".join(f"[() => {{ {s} }}, {w}]" for s, w in steps) + "]"
    srv = serve(PROBE.replace("__STEPS__", js), tree_extra=extra or EXTRA, gets=gets, faults=faults)
    try:
        with tempfile.TemporaryDirectory() as prof:
            r = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={prof}",
                                f"--virtual-time-budget={6000 + sum(w for _, w in steps)}", "--window-size=420,900", "--dump-dom",
                                f"http://127.0.0.1:{srv.server_address[1]}/agents/"], capture_output=True, text=True, timeout=120)
    finally:
        srv.shutdown()
        srv.server_close()
    m = re.search(r'<pre id="probe-out">(.*?)</pre>', r.stdout, re.S)
    out = json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")) if m else {"unfinished": True}
    out["log"] = srv.state["log"]
    return out


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageMeetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = {k: run_case(*v) for k, v in CASES.items()}

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out, out.get("thrown"))
        self.assertEqual(out.get("errors"), [], out.get("errors"))
        return out

    def meet_ops(self, out):
        return [b for m, p, b in out["log"] if m == "POST" and p == "/tree" and (b or {}).get("op") == "meet"]

    def test_listener(self):
        out = self.got("listener")
        self.assertEqual(out["bar"], "🎤 会議中: 週の会議(発表 v)— 入る")
        self.assertEqual(len(out["rows"]), 3)
        self.assertIn("新しい", out["rows"][1])
        self.assertIn("止まっている", out["rows"][1])
        for s in ("実験A", "条件Aで差が出た", "fig1.png", "あなたの AI の解説", "何をした: 条件Aで回した", "未解決: 条件Bはまだ",
                  "w: なぜこの条件?", "作った人 v", "v さんの AI に聞く"):
            self.assertIn(s, out["text"])
        for b in ("解説して", "詳しく ＋", "新しい人向け ＋", "英語で ＋", "質問する"):
            self.assertIn(b, out["buttons"])
        self.assertNotIn("次へ ▶", out["buttons"])        # the presenter's only
        self.assertIn({"op": "meet", "action": "question", "meeting": "m0000000000e1", "node": B, "text": "条件Bは?",
                       "to_presenter": False, "to_maker": False}, self.meet_ops(out))

    def test_presenter(self):
        out = self.got("presenter")
        self.assertEqual(out["bar"], "🎤 発表中: 週の会議 — 操作する")
        for b in ("■ 終える", "📺 画面をつなぐ", "◀ 戻る", "次へ ▶", "🌳 木", "↗ デモ", "終わる → 次の w さんへ", "5 分延ばす", "飛ばす"):
            self.assertIn(b, out["buttons"])
        self.assertIn("1. u", out["agenda"][0])
        self.assertIn("待ち", out["agenda"][1])
        ops = self.meet_ops(out)
        self.assertIn({"op": "meet", "action": "go", "meeting": "m0000000000e1", "node": B, "page": 0}, ops)
        self.assertIn({"op": "meet", "action": "mode", "meeting": "m0000000000e1", "mode": "material", "material": {"kind": "link", "i": 0}}, ops)
        self.assertIn({"op": "meet", "action": "next", "meeting": "m0000000000e1"}, ops)
        # 📺 画面をつなぐ (2026-12-10): the open screens to pick, one in use not pickable; the one joined stays shown
        self.assertEqual(out["screens"], [["🍎3F 会議室画面用", False], ["🐟名前なし人のアカウント · 使用中", True]])
        pair = [b for m, p, b in out["log"] if m == "POST" and p == "/meet/pair"]
        self.assertEqual(pair, [{"meeting": "m0000000000e1", "screen": "s1"}])
        self.assertIn("この画面につなぎました: 3F 会議室", out["joined"])

    def test_your_turn(self):
        out = self.got("your turn")
        self.assertEqual(out["bar"], "🎤 あなたの番です: 週の会議 — 始める")
        self.assertIn("あなたの番です", out["turn"])
        self.assertNotIn("■ 終える", out["buttons"])        # the moderator's only
        self.assertIn({"op": "meet", "action": "begin", "meeting": "m0000000000e1"}, self.meet_ops(out))

    def test_figure_candidates_and_the_summary(self):
        out = self.got("deck")
        # figures only; another person's marked; those of the nodes under it after, with their node (図と枝)
        self.assertEqual(out["figs"], ["plot.png → 実験A", "table.csv (v) → 実験B"])
        self.assertIn("条件を変えて回した", out["summary"])
        self.assertIn("差が出た", out["summary"])
        self.assertEqual(out["order"], ["1. table.csv (v)", "2. plot.png"])   # picked by a long press, in that order
        self.assertEqual(out["inputs"], 0)                                     # no checkbox over the images
        self.assertTrue(out["wide"])                                           # the panel is the screen's width
        self.assertEqual(out["picked"], 2)
        self.assertEqual(out["band"], "発表で見せる図を選んでいます · 2 件")
        self.assertEqual(out["checks"], ["☑", "☑"])
        self.assertEqual(out["marks"], ["✓ 2", "✓ 1"])                       # the frame and ✓ with its place
        self.assertIn("🖥 会議室に出す要約を作る(自分の発表の枝すべて)", out["bulk_in_panel"])                                     # a lifted finger picks nothing more
        self.assertTrue(out["big"])                                            # a tap opens it full size
        self.assertFalse(out["big_after_lift"])                                # but not the lift after a long press
        decks = [b for m, p, b in out["log"] if m == "POST" and p == "/meet/deck"]
        self.assertIn({"node": A, "candidates": 2, "others": 1}, decks)
        self.assertIn({"node": A, "set": [{"session": "aaaaaaaaaa00", "owner": "u", "file": "plot.png"},
                                          {"session": "cccccccccc01", "owner": "v", "file": "table.csv"}]}, decks)
        reads = [p for m, p, b in out["log"] if m == "GET" and "outbox-dirs" in p]
        self.assertTrue(all("meet=1" in p for p in reads), reads)         # the owner's backend refuses an Email box session

    def test_the_preparation_page(self):
        out = self.got("prep")
        self.assertEqual(out["order0"], ["1. 実験A — 研究の根"])
        self.assertTrue(any("実験B" in r for r in out["prep_rows"]))
        self.assertIn("🌳 別の木", out["cands"])
        self.assertEqual(out["trees"], ["🌳 研究の根", "🌳 別の木"])
        self.assertEqual(out["order1"], ["1. 研究の根", "2. 実験A — 研究の根", "3. 実験B — 研究の根", "4. 枝E — 別の木"])
        self.assertNotIn("ひみつの枝", out["all"])             # not shared with the lab: not there
        self.assertEqual(out["order2"], ["1. 研究の根", "2. 実験A — 研究の根", "3. 枝E — 別の木", "4. 実験B — 研究の根"])
        # each row: ▸ at the left, ✕, the handle ⠿ at the right; no ↑↓ (2026-12-04); a key keeps the handle focused
        self.assertEqual(out["heads"][0], ["meet-tw", "pop-choice meet-small meet-remove", "meet-grip"][:1] + ["meet-ttl"] + ["pop-choice meet-small meet-remove", "meet-grip"])
        self.assertNotIn("↑", out["all"])
        self.assertEqual(out["focused"], "meet-grip")
        self.assertIn([A, B, E, C], [b.get("nodes") for b in self.meet_ops(out) if b["action"] == "entry"])
        self.assertEqual(out["tab"], "🎤 発表する")                       # the tab stays

    def test_make_a_meeting(self):
        out = self.got("make")
        self.assertEqual(out["title"], "研究の根 の報告")
        new = [b for b in self.meet_ops(out) if b["action"] == "new"]
        self.assertEqual(len(new), 1)
        self.assertEqual(new[0]["roots"], [A])
        self.assertIsInstance(new[0]["since"], (int, float))


    def test_summaries_of_all_items_at_once(self):
        out = self.got("bulk")
        asked = [b for m, p, b in out["log"] if m == "POST" and p == "/meet/explain"]
        self.assertEqual([(b["node"], b["kind"]) for b in asked], [(A, "summary"), (B, "summary")])
        self.assertEqual(out["progress"], "要約 1/2 — 終わりました")
        self.assertTrue(out["bulk_above_trees"])
        self.assertEqual(len(out["fails"]), 1)
        self.assertIn("実験A", out["fails"][0])                                  # B's title
        self.assertIn("読める記録から書けることがありませんでした", out["fails"][0])   # why it was not made

    def test_summaries_stopped(self):
        out = self.got("bulk-stop")
        cancels = [b["node"] for m, p, b in out["log"] if m == "POST" and p == "/meet/explain" and (b or {}).get("cancel")]
        self.assertEqual(sorted(cancels), sorted([A, B]))                          # off the queue
        self.assertEqual(out["progress"], "要約 0/2 — 止めました")
        self.assertEqual(len(out["fails"]), 2)
        self.assertTrue(all("止めたので作っていません" in f for f in out["fails"]))

    def test_listen_tab(self):
        out = self.got("listen")
        self.assertEqual(out["tab0"], "🎤 発表する")                         # one presenting starts in their own
        self.assertTrue(out["full"])                                          # the whole screen
        self.assertEqual(out["rows"], ["実験B"])                              # only other people's items
        self.assertIn("🤖 自分向けの解説を作り置く(人の発表の枝すべて)", out["listen_btns"])
        prep = [b for m, p, b in out["log"] if m == "POST" and p == "/meet/prepare"]
        self.assertEqual(prep, [{"meeting": "m0000000000e1", "kind": "explain", "others_only": True}])

    def test_practice_alone(self):
        out = self.got("practice")
        self.assertTrue(out["nav_apart"])               # 次へ・前へ below the slide, not after its content (2026-12-10)
        self.assertEqual(out["items"], ["1. 実験A", "2. 研究の根"])          # one's own items in order
        self.assertEqual(out["title0"], "実験A")
        self.assertIn("/ 7 分", out["time"])                                  # the minutes' timer
        self.assertIn("条件Aで差が出た", out["summary0"])
        self.assertEqual(out["links"], ["↗ デモ"])
        self.assertEqual(out["title1"], "研究の根")
        self.assertTrue(out["next_off"])
        self.assertTrue(out["closed"])
        # tells no one, records nothing: no meeting op, nothing posted at all while practising
        self.assertEqual([p for m, p, b in out["log"] if m == "POST" and p not in ("/unlock/begin-assertion", "/unlock/finish-assertion", "/ask/warm", "/chat/warm")], [])

    def test_practice_on_the_room_screen(self):
        out = self.got("practice_screen")
        self.assertEqual(out["row"], ["📺 画面をつなぐ", "画面を外す"])        # the moderator's row, as it is
        self.assertIn("2時間", out["hint"])
        self.assertTrue(out["refused"])                                   # a meeting's screen is not taken
        sent = [b for m, p, b in out["log"] if m == "POST" and p == "/meet/practice"]
        self.assertEqual([b["action"] for b in sent], ["pair", "pair", "show", "show", "unpair"])
        self.assertEqual(sent[0]["screen"], "s1")
        self.assertEqual((sent[1]["nodes"], sent[1]["cur"], sent[1]["mode"]), ([B, A], B, "tree"))
        self.assertEqual((sent[2]["cur"], sent[2]["mode"]), (A, "tree"))                       # 次へ: the screen follows
        self.assertEqual((sent[3]["mode"], sent[3]["material"]), ("material", {"kind": "link", "i": 0}))   # the link, there
        self.assertTrue(out["back"])
        self.assertEqual(self.meet_ops(out), [])                          # no meeting op: no one told, nothing recorded


    def test_the_presenter_goes_through_the_screens(self):
        out = self.got("pages")
        self.assertEqual(out["no"], "画面 1/2")
        self.assertEqual(out["pages"], [[True, 2], [False, 1]])           # cut as the room's screen cuts them, the one on it marked
        self.assertEqual(out["points"], PTS)
        self.assertIn({"op": "meet", "action": "go", "meeting": "m0000000000e1", "node": B, "page": 1}, self.meet_ops(out))

    def test_practice_goes_through_the_screens(self):
        out = self.got("practice_pages")
        self.assertEqual((out["no1"], out["figs1"], out["pts1"]), ("画面 1/2", 2, 2))
        self.assertEqual((out["no2"], out["figs2"], out["pts2"], out["title2"]), ("画面 2/2", 1, 0, "実験A"))
        self.assertEqual(out["title3"], "研究の根")                       # after the last screen: the next item
        self.assertEqual(out["back"], "画面 2/2")                         # 戻る: the last screen of the one before
        shows = [b for m, p, b in out["log"] if m == "POST" and p == "/meet/practice" and b["action"] == "show"]
        self.assertEqual([(b["cur"], b["page"]) for b in shows], [(B, 1), (A, 0), (B, 1)])

    def test_breaks_and_points(self):
        out = self.got("breaks")
        self.assertEqual(out["heads0"], ["画面 1(題・要点)", "画面 2"])    # by itself: 2 figures, then the rest
        self.assertTrue(out["auto"])
        self.assertEqual(out["breaks0"], ["✂ ここで次の画面", "✂ ここで次の画面", "✂ 区切りを消す"])
        self.assertEqual(out["heads1"], ["画面 1(題・要点)", "画面 2", "画面 3"])
        self.assertTrue(out["reset"])
        decks = [b for m, p, b in out["log"] if m == "POST" and p == "/meet/deck"]
        self.assertIn({"node": A, "breaks": [1, 2]}, decks)
        self.assertEqual(out["pts0"], "AIの要点")                          # the AI's draft
        s = [b for m, p, b in out["log"] if m == "POST" and p == "/tree" and (b or {}).get("op") == "summary"]
        self.assertEqual((s[-1]["points"], s[-1]["points_edited"]), (["自分で直した要点", "もう1行"], True))

    def test_figures_to_another_node(self):
        out = self.got("fig-move")
        self.assertIn("この枝に振り分けた図はありません", out["hint0"])
        self.assertEqual(out["fold0"], "下の枝の図(2)")
        self.assertEqual((out["asked"], out["was"]), ("この図を出す枝", B))      # where it goes now: its session's node
        figs = [b for m, p, b in out["log"] if m == "POST" and p == "/meet/figs"]
        self.assertEqual(figs[0]["root"], A)
        self.assertEqual(figs[1], {"op": "move", "fig": {"owner": "u", "session": "aaaaaaaaaa00", "file": "plot.png", "mtime": 5}, "node": A})
        self.assertEqual(out["own"], ["plot.png"])                              # now on the item itself
        self.assertEqual(out["fold1"], "下の枝の図(1)")
        self.assertFalse(out["big"])                                            # the ⋯ is not a tap on the figure

    def test_a_trial_tree_in_the_preparation(self):
        out = self.got("trial tree")
        self.assertIn("n0000000000f1", out["lab"])
        self.assertIn("n0000000000f2", out["lab"])
        self.assertIn("n0000000000f3", out["lab"])            # (another person's lab-shared one is the lab's as before)
        self.assertNotIn("n0000000000f1", out["turns"] or [])
        self.assertNotIn("n0000000000f2", out["turns"] or [])

    def test_summary_added_to_not_made_again(self):
        out = self.got("summary-add")
        self.assertEqual(out["ai"], "🤖 AI に足りない分を足させる")
        self.assertEqual((out["pts"], out["did"]), ("足した要点", "条件を変えて回した"))   # the newer draft, the words before kept
        self.assertTrue(any("前の文はそのまま" in h for h in out["hints"]))
        self.assertTrue(out["more"])
        self.assertIn("前の要約の後に増えた記録が無く", out["alerts1"][-1])              # 変わりなし: the AI was not asked
        self.assertIn("最初から書き直した", out["conf"])
        asked = [b for m, p, b in out["log"] if m == "POST" and p == "/meet/explain"]
        self.assertEqual([b.get("fresh") for b in asked], [None, True])


if __name__ == "__main__":
    unittest.main()
