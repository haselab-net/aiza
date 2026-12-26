"""The session list's folders, its drag and its archive, in headless Chrome
against the stand-in backend (the deployment notes, the deployment notes):
what the page shows and what it saves (POST /folders/ops, /session-order),
checked in the stand-in's state.

    python3 -m unittest discover -s tests -v
"""
import json
import re
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

import test_page_failures as F   # (not its class itself: unittest would run it here again)
from page_harness import serve
from page_run import budget, steps_js
from test_page_failures import CHROME

S0, S1, S2, S5 = "aaaaaaaaaa00", "aaaaaaaaaa01", "aaaaaaaaaa02", "aaaaaaaaaa05"
# s0 is 子の仕事's session (page_harness): in the tree, under its item. A session among the list's rows:
SB = "bbbbbbbbbb01"
# 仕事 holds s1 and the folder 下 (which holds s2); 止めた holds the ended
# s5 that its last stop stopped; 古い is archived, with the archived s9.
FOLDERS = {"folders": [{"id": "fa", "name": "仕事"}, {"id": "fb", "name": "下", "parent": "fa"},
                       {"id": "fc", "name": "止めた", "last_stopped": [S5]},
                       {"id": "fd", "name": "古い", "archived": True}],
           "assign": {S1: "fa", S2: "fb", S5: "fc", "aaaaaaaaaa09": "fd"}}

# In the page: the rows of the list, and a drag of a row's ⠿ handle to the
# middle of another row (pointer events; the capture is a stand-in).
HELPERS = r"""
  const rows = () => [...document.querySelectorAll("#sessions > .session-row")].map((r) =>
    r.dataset.folderId ? "📁" + r.dataset.folderId : r.dataset.sessionId);
  // A session's row wherever it is (an item's session is in its tree, the deployment notes).
  const row = (k) => document.querySelector(k.startsWith("f") ? `#sessions > [data-folder-id=${k}]` : `#sessions [data-session-id=${k}]`);
  const drag = (from, to, where) => {
    Element.prototype.setPointerCapture = () => {};
    const h = row(from).querySelector(".drag-handle");
    const a = h.getBoundingClientRect(), b = row(to).getBoundingClientRect();
    const y = where === "below" ? b.bottom + 2 : where === "top" ? b.top + b.height * 0.1
      : where === "bottom" ? b.bottom - b.height * 0.1 : b.top + b.height / 2;
    const ev = (type, cy) => h.dispatchEvent(new PointerEvent(type, { pointerId: 7, button: 0, clientX: a.left + 2, clientY: cy, bubbles: true }));
    ev("pointerdown", a.top + 2); ev("pointermove", (a.top + y) / 2); ev("pointermove", y); ev("pointerup", y);
  };
"""

# Under ↕, SB picked by a long press and aaaaaaaaaa0c by a tap
PICK2 = [
    ("document.getElementById('list-arrange-btn').click()", 300),
    (f"row('{SB}').querySelector('.label').dispatchEvent(new PointerEvent('pointerdown', {{ bubbles: true, button: 0, clientX: 5, clientY: 5 }}))", 700),
    (f"const l = row('{SB}').querySelector('.label'); l.dispatchEvent(new PointerEvent('pointerup', {{ bubbles: true }})); l.click()", 1200),
    ("row('aaaaaaaaaa0c').click()", 300),
]

# name: (folders, [(js, wait ms)])
CASES = {
    "folders open and close": (FOLDERS, [
        ("out.closed = rows(); out.count = row('fa').querySelector('.meta').textContent", 100),
        ("row('fa').querySelector('.ficon').click()", 300),
        ("out.open = rows(); row('fb').querySelector('.ficon').click()", 300),
        ("out.deeper = rows(); row('fa').querySelector('.ficon').click()", 300),
        ("out.again = rows()", 100),
    ]),
    "folder status and root fold icon alignment": (FOLDERS, [
        ("", 100, "!document.getElementById('shared-toggle-btn').hidden"),
        ("const running = row('fa'), stopped = row('fc');"
         " const shared = document.getElementById('shared-toggle-btn');"
         " const archive = document.getElementById('archive-toggle-btn');"
         " out.width = window.innerWidth;"
         " out.icons = [running, stopped, shared, archive].map((r) => r.querySelector('.ficon').getBoundingClientRect().left);"
         " out.greenStop = !!running.querySelector('.dot'); out.canResume = !!stopped.querySelector('.dot.resumable');"
         " running.querySelector('.ficon').click()", 300),
        ("out.rows = rows()", 100),
    ]),
    "resume a folder: what its last stop stopped": (FOLDERS, [
        ("row('fc').querySelector('.dot.resumable').click()", 1500),
    ]),
    "a new folder": (FOLDERS, [
        ("window.prompt = () => '1'; document.querySelector('#top-place-row > .row-more').click(); [...document.querySelectorAll('#top-place-row .row-acts > button')].find((b) => b.classList.contains('make-folder-btn')).click()", 1000),
        ("out.rows = rows()", 100),
    ]),
    # 仕事's top (2026-11-28): four tabs, the chosen one lit; ↕ its row under them, Esc closes it.
    "the tabs and ↕": (FOLDERS, [
        ("const on = () => [...document.querySelectorAll('#work-views a[aria-current=page]')].map((b) => b.dataset.view);"
         " out.steps = [on()];"
         " document.querySelector('#work-views a[data-view=ball]').click(); out.steps.push(on()); out.scopeRow = !document.getElementById('turn-scope-row').hidden;"
         " out.scopes = [...document.querySelectorAll('#turn-scope-row [data-scope]')].map((b) => b.dataset.scope + ':' + b.getAttribute('aria-selected'));"
         " document.querySelector('#work-views a[data-view=tree]').click(); out.scopeRowGone = document.getElementById('turn-scope-row').hidden;"
         " out.tabs = [...document.querySelectorAll('#work-views a')].map((b) => b.dataset.view + '|' + b.textContent.trim());"
         " out.arrangeRight = document.getElementById('list-arrange-btn').parentElement.id === 'work-views';"
         " document.getElementById('list-arrange-btn').click(); out.arr = [!document.getElementById('arrange-row').hidden, document.body.classList.contains('list-arrange')];"
         " document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));"
         " out.arr2 = [!document.getElementById('tool-panel').hidden, document.body.classList.contains('list-arrange')];"
         " out.gone = ['start-btn', 'new-folder-btn', 'new-tree-btn', 'tree-search'].filter((id) => document.getElementById(id));", 300),
    ]),
    "drag a session into a folder": (FOLDERS, [
        ("document.getElementById('list-arrange-btn').click()", 300),
        (f"drag('{SB}', 'fa')", 1000),
        ("out.rows = rows(); row('fa').querySelector('.ficon').click()", 300),
        ("out.open = rows()", 100),
    ]),
    # 選ぶ型 (ui.pick, 2026-12-05): under ↕ a long press picks, then a tap picks too; the picked go
    # together where one of them is dragged; ↕ closed, the picking ends
    "pick sessions and drag them together": (FOLDERS, [
        ("document.getElementById('list-arrange-btn').click()", 300),
        (f"row('{SB}').querySelector('.label').dispatchEvent(new PointerEvent('pointerdown', {{ bubbles: true, button: 0, clientX: 5, clientY: 5 }}))", 700),
        (f"const l = row('{SB}').querySelector('.label'); l.dispatchEvent(new PointerEvent('pointerup', {{ bubbles: true }})); l.click();"
         " out.hash = location.hash; out.band1 = (document.querySelector('.pick-band-text') || {}).textContent", 1200),
        ("row('aaaaaaaaaa0c').click()", 300),
        ("out.band2 = document.querySelector('.pick-band-text').textContent;"
         f" out.checks = [row('{SB}'), row('aaaaaaaaaa0c')].map((r) => r.querySelector('.pick-check').textContent);"
         f" out.marked = [row('{SB}'), row('aaaaaaaaaa0c')].map((r) => r.classList.contains('picked'));"
         f" drag('{SB}', 'fa')", 1000),
        ("row('fa').querySelector('.ficon').click()", 300),
        ("out.open = rows(); document.getElementById('arrange-done').click()", 300),
        ("out.bandAfter = !!document.querySelector('.pick-band'); out.markAfter = document.querySelectorAll('#sessions .picked').length", 100),
    ]),
    # 2026-12-06 (the user): the pen of a picked row is for 「N 件のセッション」 -- archive and delete go to all of them,
    # asked first with the count; what works on one only is pale. The pen of a row not picked: that one alone.
    "pick two, the pen archives both": (FOLDERS, [
        ("document.getElementById('list-arrange-btn').click()", 300),
        (f"row('{SB}').querySelector('.label').dispatchEvent(new PointerEvent('pointerdown', {{ bubbles: true, button: 0, clientX: 5, clientY: 5 }}))", 700),
        (f"const l = row('{SB}').querySelector('.label'); l.dispatchEvent(new PointerEvent('pointerup', {{ bubbles: true }})); l.click()", 1200),
        ("row('aaaaaaaaaa0c').click()", 300),
        (f"row('{SB}').querySelector('.row-more').click()", 200),
        (f"const a = row('{SB}').querySelector('.row-acts'); out.head = a.querySelector('.row-acts-head').textContent;"
         " out.pale = [...a.querySelectorAll('button.only-one')].map((b) => b.dataset.act || b.className.split(' ')[0]);"
         " a.querySelector('[data-act=patrol-rename]').click()", 300),
        ("out.renameAsked = !!document.querySelector('.aiza-pop');"
         " window.__asked = []; window.confirm = (m) => { window.__asked.push(m); return true; };"
         f" row('{SB}').querySelector('.row-more').click(); row('{SB}').querySelector('[data-act=patrol-archive]').click()", 1500),
        ("out.confirm = window.__asked.join('|'); out.toast = [...document.querySelectorAll('.undo-toast')].map((e) => e.textContent).join('|');"
         " out.band = !!document.querySelector('.pick-band')", 100),
    ]),
    "pick two, the pen deletes both": (FOLDERS, [
        ("document.getElementById('list-arrange-btn').click()", 300),
        (f"row('{SB}').querySelector('.label').dispatchEvent(new PointerEvent('pointerdown', {{ bubbles: true, button: 0, clientX: 5, clientY: 5 }}))", 700),
        (f"const l = row('{SB}').querySelector('.label'); l.dispatchEvent(new PointerEvent('pointerup', {{ bubbles: true }})); l.click()", 1200),
        ("row('aaaaaaaaaa0c').click()", 300),
        ("window.__asked = []; window.confirm = (m) => { window.__asked.push(m); return true; };"
         f" row('{SB}').querySelector('.row-more').click(); row('{SB}').querySelector('[data-act=patrol-delete]').click()", 1500),
        ("out.confirm = window.__asked.join('|'); out.band = !!document.querySelector('.pick-band')", 100),
    ]),
    "pick two, the pen: folder for both": (FOLDERS, PICK2 + [
        ("window.__other = rows().find((k) => !k.startsWith('📁') && k !== 'bbbbbbbbbb01' && k !== 'aaaaaaaaaa0c');"
         " window.__labels = []; window.prompt = (label, v) => { window.__labels.push(label); const m = {'フォルダへ移す': 'fa'}; return label in m ? m[label] : v; };"
         " row('bbbbbbbbbb01').querySelector('.row-more').click();"
         " out.acts = [...row('bbbbbbbbbb01').querySelectorAll('.row-acts .many-act > span:not(.ic)')].map((e) => e.textContent)", 200),
        ("[...row('bbbbbbbbbb01').querySelectorAll('.row-acts .many-act')][0].click()", 1500),
        ("out.other = window.__other; out.labels = window.__labels; out.band = !!document.querySelector('.pick-band')", 100),
    ]),
    "pick two, the pen: stop for both": (FOLDERS, PICK2 + [
        ("window.__other = rows().find((k) => !k.startsWith('📁') && k !== 'bbbbbbbbbb01' && k !== 'aaaaaaaaaa0c');"
         " window.__labels = []; window.prompt = (label, v) => { window.__labels.push(label); const m = {}; return label in m ? m[label] : v; };"
         " row('bbbbbbbbbb01').querySelector('.row-more').click();"
         " out.acts = [...row('bbbbbbbbbb01').querySelectorAll('.row-acts .many-act > span:not(.ic)')].map((e) => e.textContent)", 200),
        ("[...row('bbbbbbbbbb01').querySelectorAll('.row-acts .many-act')][1].click()", 1500),
        ("out.other = window.__other; out.labels = window.__labels; out.band = !!document.querySelector('.pick-band')", 100),
    ]),
    "pick two, the pen: state for both": (FOLDERS, PICK2 + [
        ("window.__other = rows().find((k) => !k.startsWith('📁') && k !== 'bbbbbbbbbb01' && k !== 'aaaaaaaaaa0c');"
         " window.__labels = []; window.prompt = (label, v) => { window.__labels.push(label); const m = {'選んだ 2 件の状態': 'you:check'}; return label in m ? m[label] : v; };"
         " row('bbbbbbbbbb01').querySelector('.row-more').click();"
         " out.acts = [...row('bbbbbbbbbb01').querySelectorAll('.row-acts .many-act > span:not(.ic)')].map((e) => e.textContent)", 200),
        ("[...row('bbbbbbbbbb01').querySelectorAll('.row-acts .many-act')][2].click()", 1500),
        ("out.other = window.__other; out.labels = window.__labels; out.band = !!document.querySelector('.pick-band')", 100),
    ]),
    "pick two, the pen: share for both": (FOLDERS, PICK2 + [
        ("window.__other = rows().find((k) => !k.startsWith('📁') && k !== 'bbbbbbbbbb01' && k !== 'aaaaaaaaaa0c');"
         " window.__labels = []; window.prompt = (label, v) => { window.__labels.push(label); const m = {'相手のユーザー名(空なら全員)': 'kim', '選んだ 2 件を共有する': 'write'}; return label in m ? m[label] : v; };"
         " row('bbbbbbbbbb01').querySelector('.row-more').click();"
         " out.acts = [...row('bbbbbbbbbb01').querySelectorAll('.row-acts .many-act > span:not(.ic)')].map((e) => e.textContent)", 200),
        # 👥: the session's 共有の欄 opened in this menu, for the N of them (2026-12-06, the user)
        ("[...row('bbbbbbbbbb01').querySelectorAll('.row-acts .many-act')][3].click();"
         " const p = document.querySelector('.aiza-pop-share .share-sec'); out.panel = !!p; out.caption = p.querySelector('.share-caption').textContent;"
         " const t = p.querySelector('.target'); t.value = 'user'; t.dispatchEvent(new Event('change'));"
         " p.querySelector('.username').value = 'kim'; const m = p.querySelector('.mode'); m.value = 'write'; m.dispatchEvent(new Event('change'));"
         " p.querySelector('.add').click()", 1500),
        ("out.other = window.__other; out.labels = window.__labels; out.band = !!document.querySelector('.pick-band')", 100),
    ]),
    "pick two, the pen: tie for both": (FOLDERS, PICK2 + [
        ("window.__other = rows().find((k) => !k.startsWith('📁') && k !== 'bbbbbbbbbb01' && k !== 'aaaaaaaaaa0c');"
         " window.__labels = []; window.prompt = (label, v) => { window.__labels.push(label); const m = {'相手のチャット': window.__other, '期限(🔗 連携のとき)': '0'}; return label in m ? m[label] : v; };"
         " row('bbbbbbbbbb01').querySelector('.row-more').click();"
         " out.acts = [...row('bbbbbbbbbb01').querySelectorAll('.row-acts .many-act > span:not(.ic)')].map((e) => e.textContent)", 200),
        ("[...row('bbbbbbbbbb01').querySelectorAll('.row-acts .many-act')][4].click()", 1500),
        ("out.other = window.__other; out.labels = window.__labels; out.band = !!document.querySelector('.pick-band')", 100),
    ]),
    "pick two, the pen: help for both": (FOLDERS, PICK2 + [
        ("window.__other = rows().find((k) => !k.startsWith('📁') && k !== 'bbbbbbbbbb01' && k !== 'aaaaaaaaaa0c');"
         " window.__labels = []; window.prompt = (label, v) => { window.__labels.push(label); const m = {'相手のチャット': window.__other}; return label in m ? m[label] : v; };"
         " row('bbbbbbbbbb01').querySelector('.row-more').click();"
         " out.acts = [...row('bbbbbbbbbb01').querySelectorAll('.row-acts .many-act > span:not(.ic)')].map((e) => e.textContent)", 200),
        ("[...row('bbbbbbbbbb01').querySelectorAll('.row-acts .many-act')][5].click()", 1500),
        ("out.other = window.__other; out.labels = window.__labels; out.band = !!document.querySelector('.pick-band')", 100),
    ]),
    "pick two, the pen of another row is that one alone": (FOLDERS, [
        ("document.getElementById('list-arrange-btn').click()", 300),
        (f"row('{SB}').querySelector('.label').dispatchEvent(new PointerEvent('pointerdown', {{ bubbles: true, button: 0, clientX: 5, clientY: 5 }}))", 700),
        (f"const l = row('{SB}').querySelector('.label'); l.dispatchEvent(new PointerEvent('pointerup', {{ bubbles: true }})); l.click()", 1200),
        ("row('aaaaaaaaaa0c').click()", 300),
        (f"window.__other = rows().find((k) => !k.startsWith('📁') && k !== '{SB}' && k !== 'aaaaaaaaaa0c');"
         " const r = row(window.__other); r.querySelector('.row-more').click();"
         " out.head = !!r.querySelector('.row-acts-head'); r.querySelector('[data-act=patrol-archive]').click()", 1500),
        ("out.other = window.__other; out.band = !!document.querySelector('.pick-band')", 100),
    ]),
    "a long press without ↕ picks nothing": (FOLDERS, [
        (f"row('{SB}').querySelector('.label').dispatchEvent(new PointerEvent('pointerdown', {{ bubbles: true, button: 0, clientX: 5, clientY: 5 }}))", 700),
        ("out.band = !!document.querySelector('.pick-band')", 100),
    ]),
    "drag a session below another": (FOLDERS, [
        ("document.getElementById('list-arrange-btn').click()", 300),
        (f"out.before = rows(); drag('{SB}', 'aaaaaaaaaa0c', 'below')", 1000),
        ("out.rows = rows()", 100),
    ]),
    "drag a folder into another": (FOLDERS, [
        ("document.getElementById('list-arrange-btn').click()", 300),
        ("drag('fc', 'fa')", 1000),
        ("out.rows = rows(); row('fa').querySelector('.ficon').click()", 300),
        ("out.open = rows()", 100),
    ]),
    # a folder before / after another (2026-12-08, the user): the row's top or bottom
    # quarter, a line shown on that side while dragging; the middle stays "into"
    "a folder before and after another": (FOLDERS, [
        ("document.getElementById('list-arrange-btn').click()", 300),
        ("out.start = rows().filter((x) => x.startsWith('📁')); window.__mid = (from, to, where) => {"
         "  Element.prototype.setPointerCapture = () => {};"
         "  const h = row(from).querySelector('.drag-handle'), a = h.getBoundingClientRect(), b = row(to).getBoundingClientRect();"
         "  const y = where === 'top' ? b.top + b.height * 0.1 : b.bottom - b.height * 0.1;"
         "  const ev = (type, cy) => h.dispatchEvent(new PointerEvent(type, { pointerId: 7, button: 0, clientX: a.left + 2, clientY: cy, bubbles: true }));"
         "  ev('pointerdown', a.top + 2); ev('pointermove', (a.top + y) / 2); ev('pointermove', y);"
         "  const c = row(to).classList; const seen = [c.contains('drop-before'), c.contains('drop-after'), c.contains('drop-into')];"
         "  ev('pointerup', y); return seen; };"
         " out.lineBefore = __mid('fc', 'fa', 'top')", 1000),
        ("out.afterBefore = rows().filter((x) => x.startsWith('📁')); out.lineAfter = __mid('fa', 'fc', 'bottom')", 1000),
        ("out.afterAfter = rows().filter((x) => x.startsWith('📁'))", 100),
    ]),
    "no drag while the order is locked": (FOLDERS, [
        (f"drag('{SB}', 'fa')", 1000),
        ("out.rows = rows()", 100),
    ]),
    # 仕事's tree, its top (the deployment notes 段4).
    # always shown (2026-12-04, the user): no 止まったセッションも, and an old setting kept off does not hide them
    "stopped sessions always shown": (None, [
        ("try { localStorage.setItem('aiza-show-stopped', ''); } catch (e) {}"
         f" out.shown = !!row('{S5}'); out.box = !!document.getElementById('show-stopped')", 100),
    ]),
    "your turn only": (None, [
        ("out.before = rows(); document.querySelector('#work-views a[data-view=ball]').click()", 300),
        ("out.rows = rows(); out.on = document.querySelector('#tree-filter .on').dataset.f", 100),
    ]),
    "a new tree": (None, [
        ("window.prompt = () => '新しい木'; document.querySelector('#top-place-row > .row-more').click(); [...document.querySelectorAll('#top-place-row .row-acts > button')].find((b) => b.classList.contains('make-tree-btn')).click()", 800),
    ]),
    "a row's ⋯": (None, [
        (f"out.closed = row('{S0}').querySelector('.row-acts').hidden; row('{S0}').querySelector('.row-more').click()", 200),
        (f"const m = row('{S0}').querySelector('.row-acts'); out.open = !m.hidden;"
         " out.items = [...m.querySelectorAll('[data-act]')].map((b) => b.dataset.act); out.ids = m.querySelectorAll('[id]:not(datalist)').length; document.body.click()", 200),
        (f"out.after = row('{S0}').querySelector('.row-acts').hidden; out.height = row('{S0}').getBoundingClientRect().height;"
         f" out.more = row('{S0}').querySelector('.row-more').getBoundingClientRect().width;"
         # s0 is 子の仕事's: in the tree under the item, not in the list's own rows (2026-11-26)
         f" out.inTree = !!document.querySelector('.wtree .tsession [data-session-id=\"{S0}\"]');"
         f" out.inList = !!document.querySelector('#sessions > [data-session-id=\"{S0}\"]')", 100),
    ]),
    # A session dragged onto a tree's item goes under it (2026-11-26, the user).
    "drag a session onto a tree item": (None, [
        ("", 800),
        ("document.getElementById('list-arrange-btn').click()", 300),
        ("Element.prototype.setPointerCapture = () => {};"
         f" const h = row('{SB}').querySelector('.drag-handle'), a = h.getBoundingClientRect();"
         " const t = document.querySelector('.wtree .tnode[data-id=\"n00000000000a\"]').getBoundingClientRect(), y = t.top + t.height / 2;"
         " const ev = (type, cy) => h.dispatchEvent(new PointerEvent(type, { pointerId: 7, button: 0, clientX: a.left + 2, clientY: cy, bubbles: true }));"
         " ev('pointerdown', a.top + 2); ev('pointermove', (a.top + y) / 2); ev('pointermove', y);"
         " out.mark = document.querySelector('.wtree .tnode[data-id=\"n00000000000a\"]').className;"
         # held still over the item, it stays marked (it blinked: the rows' shift moved the item away, 2026-11-27)
         " out.marks = []; for (let i = 0; i < 4; i++) { ev('pointermove', y); out.marks.push(document.querySelector('.wtree .tnode[data-id=\"n00000000000a\"]').classList.contains('drop-into')); }"
         " ev('pointerup', y)", 1500),
    ]),
    # The same, up onto the root of a tree in the session's own folder: the
    # rows shift while dragging, and the tree's box with them -- its items
    # came under the pointer and went away again by turns (2026-11-27, the
    # user).
    "drag a session up onto a tree in its folder": (
        {"folders": [{"id": "fa", "name": "仕事"}], "assign": {SB: "fa", S1: "fa"}}, [
        ("", 800),
        ("for (const r of document.querySelectorAll('#sessions > .session-row[data-folder-id] .ficon')) r.click()", 500),
        ("document.getElementById('list-arrange-btn').click()", 300),
        ("Element.prototype.setPointerCapture = () => {};"
         f" const h = row('{SB}').querySelector('.drag-handle'), a = h.getBoundingClientRect();"
         " const node = () => document.querySelector('.wtree .tnode[data-id=\"n00000000000e\"]');"
         " const box = node().closest('.wtree'), bb = box.getBoundingClientRect(), t = node().getBoundingClientRect(), y = t.top + t.height / 2;"
         " const ev = (type, cy) => h.dispatchEvent(new PointerEvent(type, { pointerId: 7, button: 0, clientX: a.left + 2, clientY: cy, bubbles: true }));"
         " ev('pointerdown', a.top + 2); out.shifted = [];"
         " for (let cy = a.top; cy > y; cy -= 5) { ev('pointermove', cy); if (cy > bb.top && cy < bb.bottom && box.style.transform) out.shifted.push(Math.round(cy)); }"
         " out.marks = []; for (let i = 0; i < 4; i++) { ev('pointermove', y); out.marks.push(node().classList.contains('drop-into')); }"
         " ev('pointerup', y)", 1500),
    ], [{"id": "n00000000000e", "title": "箱の仕事", "folder": {"id": "fa", "how": "set", "path": "仕事"}},
        {"id": "n00000000000f", "parent": "n00000000000e", "title": "箱の子"}]),
    # 🤝 協力 only with its row (2026-11-28, the user):
    # an archived helper takes its label with it; a stopped one is shown (2026-12-04: stopped ones always are).
    # › on a chat is there only when it opens something, and always does (2026-12-16, the user):
    # S2 holds an item whose helpers are an archived one (…09) and someone else's -- nothing to open, no ›;
    # every › shown opens at least one row under it
    "› only when it opens": (None, [
        (f"out.lead = !!document.querySelector('#sessions [data-session-id=\"{S2}\"] .rel-tog');"
         " out.togs = [...document.querySelectorAll('.rel-tog')].map((t) => t.closest('[data-session-id]').dataset.sessionId);"
         " document.querySelectorAll('.rel-tog[aria-expanded=false]').forEach((t) => t.click())", 400),
        ("out.empty = [...document.querySelectorAll('.rel-tog')].map((t) => t.closest('[data-session-id]'))"
         ".filter((r) => !(r.nextElementSibling && r.nextElementSibling.classList.contains('rel-kid')) && !r.closest('.wtree')).map((r) => r.dataset.sessionId)", 100),
    ], [{"id": "n00000000000e", "title": "担当の仕事", "links": {"session": S2}, "session_owner": "u", "linked_ts": 9e9,
         "helpers": [{"owner": "u", "session": "aaaaaaaaaa09"}, {"owner": "x", "session": S1}]}]),
    # A helper (S5) that holds a branch (F) of its 担当's item (E): the branch seen -> its row is under F and not in S2's ›;
    # the branch hidden (E closed) -> in S2's › and nowhere else (2026-12-18, the user)
    "a helper's branch seen or not": (None, [
        (f"ui.rel.flip('{S2}')", 300),
        ("const spots = () => [...document.querySelectorAll('#sessions [data-session-id=\"" + S5 + "\"]')].map((r) => { const b = r.closest('.tkids'); const h = b && b.parentElement.querySelector(':scope > .tnode'); return b ? (h && h.dataset.id === 'n00000000000f' ? 'branch' : 'rel') : 'other'; });"
         " window.__spots = spots; out.first = spots(); out.shown = !!document.querySelector('.tnode[data-id=\"n00000000000f\"]');"
         " const e = document.querySelector('.tnode[data-id=\"n00000000000e\"] .tog'); let k = 0;"
         " while (document.querySelector('.tnode[data-id=\"n00000000000f\"]') && k++ < 4) { e.click(); }", 600),
        ("out.hidden = !document.querySelector('.tnode[data-id=\"n00000000000f\"]'); out.second = window.__spots();"
         " const e = document.querySelector('.tnode[data-id=\"n00000000000e\"] .tog'); let k = 0;"
         " while (!document.querySelector('.tnode[data-id=\"n00000000000f\"]') && k++ < 4) { e.click(); }", 600),
        ("out.third = window.__spots()", 100),
    ], [{"id": "n00000000000e", "title": "担当の仕事", "links": {"session": S2}, "session_owner": "u", "linked_ts": 9e9,
         "helpers": [{"owner": "u", "session": S5}]},
        {"id": "n00000000000f", "parent": "n00000000000e", "title": "協力の枝", "links": {"session": S5}, "session_owner": "u", "linked_ts": 9e9}]),
    # A helper whose branch is inside a closed item, its 担当's branch outside: it is under the 担当's ›, not under the closed item
    "a helper in a closed item": (None, [
        (f"ui.rel.flip('{S2}')", 300),
        ("const t = document.querySelector('.tnode[data-id=n0000000000c1] .tog'); let k = 0; while (document.querySelector('.tnode[data-id=n0000000000c3]') && k++ < 5) t.click()", 600),
        (f"const q = (s) => [...document.querySelectorAll('#sessions [data-session-id=\"' + s + '\"]')].map((r) => r.closest('.tkids') ? 'tree' : r.classList.contains('rel-kid') ? 'rel' : 'other');"
         f" out.s5 = q('{S5}'); out.owner = [...document.querySelectorAll('.tnode[data-id=n0000000000c1] ~ .tkids [data-session-id=\"{S5}\"]')].length", 100),
    ], [{"id": "n00000000000e", "title": "担当 aiza", "links": {"plan": S2}, "session_owner": "u", "linked_ts": 9e9,
         "helpers": [{"owner": "u", "session": S5}]},   # the 担当's branch is its 予定 (links.plan), not a session link
        {"id": "n0000000000c1", "title": "aiza開発", "links": {}},
        {"id": "n0000000000c2", "parent": "n0000000000c1", "title": "枝A", "links": {}},
        {"id": "n0000000000c3", "parent": "n0000000000c2", "title": "協力の枝", "links": {"session": S5}, "session_owner": "u", "linked_ts": 9e9}]),
    # A helper's helper (S1, made by S5 with aiza-spawn) whose branch is in a closed item, S5 itself in S2's ›: it has no
    # seen place to hold S1, so S1 is in its parent S5's › only (nested in S2's, folded with it), once, not under the closed item
    "a helpers helper in a closed item": (None, [
        (f"lastSessions.find((x) => x.id === '{S1}').spawned_by = {{ id: '{S5}' }}; ui.rel.flip('{S2}'); ui.rel.flip('{S5}'); renderSessionList(); treeRerender()", 400),
        ("const t = document.querySelector('.tnode[data-id=n0000000000c1] .tog'); let k = 0; while (document.querySelector('.tnode[data-id=n0000000000c3]') && k++ < 5) t.click()", 600),
        (f"const q = (s) => [...document.querySelectorAll('#sessions [data-session-id=\"' + s + '\"]')].map((r) => r.closest('.tkids') ? 'tree' : r.classList.contains('rel-kid') ? 'rel' : 'other');"
         f" out.s1 = q('{S1}'); out.s5 = q('{S5}'); out.owner = [...document.querySelectorAll('.tnode[data-id=n0000000000c1] ~ .tkids [data-session-id=\"{S1}\"]')].length;"
         f" ui.rel.flip('{S5}')", 300),
        (f"out.folded = [...document.querySelectorAll('#sessions [data-session-id=\"{S1}\"]')].filter((r) => r.classList.contains('rel-kid')).length;"
         f" ui.rel.flip('{S5}'); ui.rel.flip('{S2}')", 300),
        (f"out.parentFolded = [...document.querySelectorAll('#sessions [data-session-id=\"{S1}\"]')].length", 100),
    ], [{"id": "n00000000000e", "title": "担当 aiza", "links": {"plan": S2}, "session_owner": "u", "linked_ts": 9e9,
         "helpers": [{"owner": "u", "session": S5}]},
        {"id": "n0000000000c1", "title": "aiza開発", "links": {}},
        {"id": "n0000000000c2", "parent": "n0000000000c1", "title": "枝A", "links": {}},
        {"id": "n0000000000c3", "parent": "n0000000000c2", "title": "協力の協力の枝", "links": {"session": S1}, "session_owner": "u", "linked_ts": 9e9}]),
    "a hidden helper: no 🤝 label": (None, [
        (f"ui.rel.flip('{S2}')", 300),   # a 担当's helpers are under its › (2026-12-16)
        ("out.roles = [...document.querySelectorAll('.wtree .trole')].map((e) => e.textContent.trim());"
         # the role marks are Lucide icons, the child's too (2026-12-18: ⤵ with a VS15 was not the icon's key)
         " out.roleSvgs = [...document.querySelectorAll('.wtree .trole')].map((e) => !!e.querySelector('svg'));"
         " const fr = document.createElement('div'); fr.innerHTML = '<a class=\"item-title\"></a>';"
         " ui.rel.roleMark(fr, 'child'); out.childSvg = !!fr.querySelector('.item-title > .trole svg');"
         " out.sids = [...document.querySelectorAll('.wtree .tsession-wrap')].map((e) => e.dataset.sid);"
         # one way from a session to its places (2026-12-04): a helper's is the item it helps
         f" const p = treeSessionPlaces('{S5}', treeData.user); out.helping = p.helping.map((n) => n.id); out.lead = p.lead && p.lead.id", 100),
    ], [{"id": "n00000000000e", "title": "担当の仕事", "links": {"session": S2}, "session_owner": "u", "linked_ts": 9e9,
         "helpers": [{"owner": "u", "session": S5}, {"owner": "u", "session": S1}, {"owner": "u", "session": "aaaaaaaaaa09"}]}]),
    # A chat with helpers: a tap left of its name's words (its icon, dot, role mark) opens and closes them, from the
    # words on it opens the chat (2026-12-17, the user)
    "left of the name opens and closes": (None, [
        (f"const r = () => [...document.querySelectorAll('[data-session-id=\"{S2}\"]')].find((x) => x.querySelector('.rel-tog'));"
         " const click = (el, x, y) => el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, button: 0, clientX: x, clientY: y }));"
         " const m = r().querySelector('.item-media').getBoundingClientRect(); out.before = r().querySelector('.rel-tog').getAttribute('aria-expanded');"
         " click(r().querySelector('.item-media'), m.left + m.width / 2, m.top + m.height / 2);"
         " out.after = r().querySelector('.rel-tog').getAttribute('aria-expanded'); out.hash0 = location.hash;"
         " const n = r().querySelector('.label-name'), b = n.getBoundingClientRect(); click(n, b.left + 2, b.top + b.height / 2)", 600),
        ("out.hash = location.hash", 100),
    ], [{"id": "n00000000000e", "title": "担当の仕事", "links": {"session": S2}, "session_owner": "u", "linked_ts": 9e9,
         "helpers": [{"owner": "u", "session": S5}]}]),
    # A stopped session in a tree resumes from its row's dot, as in the list (2026-12-14)
    "resume a stopped session in a tree": (None, [
        (f"ui.rel.flip('{S2}')", 300),
        (f"const d = document.querySelector('.wtree .tsession [data-session-id=\"{S5}\"] .dot');"
         " out.dot = !!d; out.resumable = !!d && d.classList.contains('resumable'); ui.confirm = async () => true; d && d.click()", 600),
    ], [{"id": "n00000000000e", "title": "担当の仕事", "links": {"session": S2}, "session_owner": "u", "linked_ts": 9e9,
         "helpers": [{"owner": "u", "session": S5}]}]),
    # A stopped session with no ↻ says why (2026-12-14)
    "why no resume": (None, [
        ("const w = (m) => ui.resumeBlockedReason({ id: 'x', label: 'x', alive: false, ...m });"
         " out.folder = w({ preset: 'claude-tui-nodrives', claude_session_id: '11111111-1111-1111-1111-111111111111' });"
         " out.noconv = w({ preset: 'claude-tui' }); out.shell = w({ preset: 'shell' });"
         " out.ok = w({ preset: 'claude-tui', claude_session_id: '11111111-1111-1111-1111-111111111111' });"
         " out.alive = ui.resumeBlockedReason({ preset: 'shell', alive: true })", 100),
    ]),
    "search from the toolbar": (None, [
        ("document.querySelector('#work-views a[data-view=search]').click(); document.querySelector('.search-modes [data-mode=full]').click(); const b = document.getElementById('search-input'); b.value = 'needle';"
         " document.getElementById('search-form').requestSubmit()", 800),
        ("out.hits = document.querySelectorAll('.search-hit-row').length", 100),
    ]),
    "the archive: an archived folder, back with ⤴️": (FOLDERS, [
        ("document.getElementById('archive-toggle-btn').click()", 500),
        ("const r = document.querySelector('#archived-list [data-folder-id=fd]'); out.shown = !!r; r.click()", 500),
        ("out.inside = [...document.querySelectorAll('#archived-list .session-row')].map((e) => e.dataset.sessionId || e.dataset.folderId);"
         " document.querySelector('#archived-list [data-folder-id=fd] .archive-btn').click()", 1000),
        ("out.rows = rows()", 100),
    ]),
    # The 🔓 at the top right is as tall as the mic beside it, not the whole
    # header (2026-11-27, the user)
    "the unlock badge's height": (FOLDERS, [
        ("updateUnlockBadge({ ok: true, unlocked: true, expires_at: Date.now() / 1000 + 600, tier: 'root' })", 300),
        ("const b = [...document.querySelectorAll('#top-header > button')].find((x) => !x.hidden && x.textContent === '🔓');"
         " out.badge = b.getBoundingClientRect().height; out.mic = document.getElementById('voice-btn').getBoundingClientRect().height;"
         " out.header = document.getElementById('top-header').getBoundingClientRect().height", 100),
    ]),
}


def posted(out, method_path):
    method, path = method_path.split(" ", 1)
    return [b for m, p, b in out["log"] if m == method and p == path]


def run_case(folders, steps, tree_extra=None, *, width=420, faults=None):
    js = steps_js(steps)
    probe = F.PROBE.replace("  const steps = __STEPS__;", HELPERS + "  const steps = " + js + ";")
    srv = serve(probe, folders=folders, tree_extra=tree_extra, faults=faults)
    try:
        with tempfile.TemporaryDirectory() as prof:
            r = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={prof}",
                                f"--virtual-time-budget={budget(steps)}", f"--window-size={width},1400",
                                "--dump-dom", f"http://127.0.0.1:{srv.server_address[1]}/agents/"],
                               capture_output=True, text=True, timeout=120)
    finally:
        srv.shutdown()
        srv.server_close()
    m = re.search(r'<pre id="probe-out">(.*?)</pre>', r.stdout, re.S)
    out = json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")) \
        if m else {"unfinished": True}
    out["log"], out["state"] = srv.state["log"], srv.state
    return out


# まとめて 協力にする where a picked one (SB) is a 担当: asked once; 元に戻す; a registration that fails
HELD = [{"id": "n0000000000f1", "parent": None, "title": "paracam", "links": {"session": SB}, "session_owner": "u",
         "linked_ts": 100, "ball": {"kind": "ai", "text": "作業中"}}]


def help_held(answer, *after):
    return PICK2 + [
        ("window.__other = rows().find((k) => !k.startsWith('📁') && k !== 'bbbbbbbbbb01' && k !== 'aaaaaaaaaa0c');"
         " window.prompt = (label, v) => label === '相手のチャット' ? window.__other : v; window.__asked = [];"
         f" window.confirm = (m) => {{ window.__asked.push(m); return {answer}; }};"
         " row('bbbbbbbbbb01').querySelector('.row-more').click()", 200),
        ("[...row('bbbbbbbbbb01').querySelectorAll('.row-acts .many-act')][5].click()", 2500),
        ("out.other = window.__other; out.asked = window.__asked; out.band = !!document.querySelector('.pick-band')", 100),
        *after]


CASES["help for a 担当 picked: yes, undone"] = (FOLDERS, help_held(
    "true", ("[...document.querySelectorAll('.undo-toast button')].find((b) => b.textContent === t('common.undo')).click()", 2500)), HELD)
CASES["help for a 担当 picked: no"] = (FOLDERS, help_held("false"), HELD)


# A chat's row in the work tree takes the choosing's and the picking's marks, and loses them after
SEEN = lambda k: (f"const r = row('{SB}'); (out.marks = out.marks || {{}}).{k} = [!!r.closest('.tsession'), "
                  "['choose-on', 'choose-off', 'pick-on', 'picked'].filter((c) => r.classList.contains(c)).join(' '), !!r.querySelector(':scope > .pick-check')]", 100)
CHOOSE = lambda can: (f"ui.names.chooseOne({{ what: 'x', can: (s) => {can}, done: () => {{}} }})", 800)
CHANGED = (f"const s = lastSessions.find((x) => x.id === '{SB}'); s.waiting = !s.waiting; ui.trees.loaded()", 800)
END = ("document.querySelector('.pick-band-end').click()", 800)
ESC = ("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))", 800)

CASES["a tree's chat row while choosing"] = (FOLDERS, [
    ("", 800), SEEN("before"),
    CHOOSE("true"), SEEN("on"), CHANGED, SEEN("changed"), END, SEEN("ended"),
    CHOOSE("false"), SEEN("off"), ESC, SEEN("escaped")], HELD)
CASES["a tree's chat row while picking"] = (FOLDERS, PICK2 + [SEEN("picked"), CHANGED, SEEN("changed"), END, SEEN("ended")], HELD)


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageListTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(max_workers=4) as pool:
            failing = pool.submit(run_case, FOLDERS, help_held("true"), HELD,
                                  faults={"POST /sessions/ties": [{"every": True, "status": 500, "body": {"error": "だめ"}}]})
            cls.results = dict(zip(CASES, pool.map(lambda v: run_case(*v), CASES.values())))
            cls.results["help for a 担当 picked: refused"] = failing.result()

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out)
        self.assertNotIn("missing", out)
        self.assertEqual(out["errors"], [])
        return out

    @staticmethod
    def ops(out):
        return [op for m, p, b in out["log"] if m == "POST" and p == "/folders/ops" for op in b["ops"]]

    @staticmethod
    def folder(out, fid):
        return next((f for f in out["state"]["folders"]["folders"] if f["id"] == fid), None)

    def test_folders_open_and_close(self):
        out = self.got("folders open and close")
        self.assertEqual(out["closed"][:3], ["📁fa", "📁fc", SB])   # s0: in the tree
        self.assertNotIn(S1, out["closed"])
        self.assertEqual(out["count"], "2")   # s1 and, in 下, s2
        self.assertEqual(out["open"][:3], ["📁fa", "📁fb", S1])
        self.assertEqual(out["deeper"][:4], ["📁fa", "📁fb", S2, S1])
        self.assertEqual(out["again"], out["closed"])

    def test_folder_without_green_stop_and_root_icon_alignment(self):
        mobile = self.got("folder status and root fold icon alignment")
        desktop = run_case(*CASES["folder status and root fold icon alignment"], width=1280)
        for out in (mobile, desktop):
            with self.subTest(width=out.get("width")):
                self.assertNotIn("unfinished", out)
                self.assertNotIn("thrown", out)
                self.assertEqual(out["errors"], [])
                self.assertFalse(out["greenStop"])
                self.assertTrue(out["canResume"])
                self.assertGreater(out["icons"][0], 0)
                self.assertEqual(out["icons"], [out["icons"][0]] * 4)
                self.assertIn(S1, out["rows"])
                self.assertFalse(any(m == "POST" and p.endswith("/stop") for m, p, _ in out["log"]))

    def test_resuming_a_folder_resumes_what_its_last_stop_stopped(self):
        out = self.got("resume a folder: what its last stop stopped")
        made = [b for m, p, b in out["log"] if m == "POST" and p == "/sessions"]
        self.assertEqual(len(made), 1)
        self.assertEqual(made[0].get("resume"), "c0ffee")
        self.assertEqual(self.folder(out, "fc")["last_stopped"], [])

    def test_a_new_folder(self):
        out = self.got("a new folder")
        new = [f for f in out["state"]["folders"]["folders"] if f["id"] not in ("fa", "fb", "fc", "fd")]
        self.assertEqual([(f["name"], f["parent"]) for f in new], [("1", None)])
        self.assertIn("📁" + new[0]["id"], out["rows"])

    def test_the_tabs_and_arrange(self):
        out = self.got("the tabs and ↕")
        self.assertEqual(out["tabs"], ["tree|全部", "ball|人の番", "search|🔍 探す", "usage|📊 利用"])
        self.assertEqual(out["steps"], [["tree"], ["ball"]])
        self.assertTrue(out["scopeRow"] and out["scopeRowGone"])   # あなたの番 | 皆の番: only under 人の番
        self.assertEqual(out["scopes"], ["me:true", "all:false"])
        self.assertTrue(out["arrangeRight"])
        self.assertEqual(out["arr"], [True, True])
        self.assertEqual(out["arr2"], [False, False])
        self.assertEqual(out["gone"], [])

    def test_dragging_a_session_into_a_folder(self):
        out = self.got("drag a session into a folder")
        self.assertEqual(out["state"]["folders"]["assign"].get(SB), "fa")
        self.assertNotIn(SB, out["rows"])
        self.assertIn(SB, out["open"])

    def test_picked_sessions_go_together(self):
        out = self.got("pick sessions and drag them together")
        self.assertEqual(out["hash"], "")                      # the lift after the long press opened nothing
        self.assertEqual(out["band1"], "まとめて扱うチャットとシェル(⠿ で動かす・メニューで全部に)を選んでいます · 1 件")
        self.assertEqual(out["band2"], "まとめて扱うチャットとシェル(⠿ で動かす・メニューで全部に)を選んでいます · 2 件")
        self.assertEqual(out["checks"], ["☑", "☑"])
        self.assertEqual(out["marked"], [True, True])
        assign = out["state"]["folders"]["assign"]
        self.assertEqual((assign.get(SB), assign.get("aaaaaaaaaa0c")), ("fa", "fa"))
        self.assertIn(SB, out["open"])
        self.assertIn("aaaaaaaaaa0c", out["open"])
        self.assertFalse(out["bandAfter"])
        self.assertEqual(out["markAfter"], 0)
        self.assertFalse(self.got("a long press without ↕ picks nothing")["band"])

    @staticmethod
    def posted_to(out, end):
        return sorted(p.split("/")[2] for m, p, _ in out["log"] if m == "POST" and p.endswith(end))

    def test_the_pen_of_a_picked_row_acts_on_all_picked(self):
        out = self.got("pick two, the pen archives both")
        self.assertEqual(out["head"], "2 件のチャットとシェル")
        self.assertLessEqual({"patrol-rename", "share-download-btn", "desk-report-btn"}, set(out["pale"]))
        self.assertIn("share-open-btn", out["pale"])           # one's 共有… is pale (only one): the 👥 for all of them is
        self.assertNotIn("patrol-archive", out["pale"])
        self.assertFalse(out["renameAsked"])                   # renaming is for one: not asked
        self.assertIn("2 件", out["confirm"])
        self.assertEqual(self.posted_to(out, "/archive"), sorted([SB, "aaaaaaaaaa0c"]))
        self.assertIn("2 件をアーカイブしました", out["toast"])
        self.assertIn("取り消す", out["toast"])
        self.assertFalse(out["band"])                          # none failed: the picking ends
        out = self.got("pick two, the pen deletes both")
        self.assertIn("2 件", out["confirm"])
        self.assertEqual(self.posted_to(out, "/delete"), sorted([SB, "aaaaaaaaaa0c"]))
        self.assertFalse(out["band"])
        out = self.got("pick two, the pen of another row is that one alone")
        self.assertFalse(out["head"])
        self.assertEqual(self.posted_to(out, "/archive"), [out["other"]])
        self.assertFalse(out["band"])

    def test_the_pen_of_picked_rows_offers_every_action_for_all(self):
        both = sorted([SB, "aaaaaaaaaa0c"])

        def bodies(out, end):
            return [(p, b or {}) for m, p, b in out["log"] if m == "POST" and p.endswith(end)]
        out = self.got("pick two, the pen: folder for both")
        self.assertEqual(out["acts"], ["フォルダへ移す", "止める", "状態を付ける", "共有する", "接続", "協力にする"])
        assign = out["state"]["folders"]["assign"]
        self.assertEqual((assign.get(SB), assign.get("aaaaaaaaaa0c")), ("fa", "fa"))
        self.assertFalse(out["band"])                          # none failed: the picking ends
        out = self.got("pick two, the pen: state for both")
        self.assertEqual(sorted((p.split("/")[2], b["state"], b.get("need")) for p, b in bodies(out, "/task") if "state" in b),
                         [(x, "you", "check") for x in both])
        out = self.got("pick two, the pen: share for both")
        self.assertTrue(out["panel"])
        self.assertEqual(out["caption"], "共有 — 選んだ 2 件それぞれに")
        self.assertEqual(sorted((p.split("/")[2], b["username"], b["mode"]) for p, b in bodies(out, "/share")),
                         [(x, "kim", "write") for x in both])
        out = self.got("pick two, the pen: tie for both")
        self.assertEqual(sorted((b["a"], b["b"], b["role"], b.get("forever")) for _p, b in bodies(out, "/sessions/ties")),
                         [(x, out["other"], "peer", True) for x in both])          # ties_set, as the ✎'s ＋
        out = self.got("pick two, the pen: help for both")
        self.assertEqual(sorted((b["b"], b["a"], b["role"]) for _p, b in bodies(out, "/sessions/ties")),
                         [(x, out["other"], "helper") for x in both])              # each helps the other one (its 担当)
        out = self.got("pick two, the pen: stop for both")
        stopped = [p.split("/")[2] for p, _b in bodies(out, "/stop")]
        self.assertEqual(sorted(stopped), both)                # both running: both stopped, asked first

    def test_help_for_picked_leads_asks_once_and_undo_gives_the_lead_back(self):
        gone = {"op": "update", "id": "n0000000000f1", "links": {}, "ball": None}
        back = {"op": "update", "id": "n0000000000f1", "links": {"session": SB}, "ball": HELD[0]["ball"]}
        updates = lambda out: [b for b in posted(out, "POST /tree") if b.get("op") == "update"]
        out = self.got("help for a 担当 picked: yes, undone")
        self.assertEqual(len(out["asked"]), 1)
        self.assertIn("paracam", out["asked"][0])
        self.assertEqual(len(posted(out, "POST /sessions/ties")), 2)
        self.assertEqual(len(posted(out, "POST /sessions/ties-drop")), 2)
        self.assertEqual(updates(out), [gone, back])
        out = self.got("help for a 担当 picked: no")
        self.assertEqual((posted(out, "POST /sessions/ties"), updates(out)), ([], []))
        self.assertTrue(out["band"])
        out = self.got("help for a 担当 picked: refused")
        self.assertEqual(updates(out), [gone, back])

    def test_a_trees_chat_row_is_marked_while_choosing_and_picking_only(self):
        plain = [True, "", False]
        m = self.got("a tree's chat row while choosing")["marks"]
        self.assertEqual(m, {"before": plain, "on": [True, "choose-on", False], "changed": [True, "choose-on", False],
                             "ended": plain, "off": [True, "choose-off", False], "escaped": plain})
        m = self.got("a tree's chat row while picking")["marks"]
        self.assertEqual(m["picked"], [True, "pick-on picked", True])
        self.assertEqual(m["changed"], m["picked"])
        self.assertEqual(m["ended"], plain)

    def test_dragging_a_session_below_another_saves_the_order(self):
        out = self.got("drag a session below another")
        order = out["state"]["order"]
        self.assertLess(order.index("aaaaaaaaaa0c"), order.index(SB))
        top = [x for x in out["rows"] if not x.startswith("📁")]
        self.assertLess(top.index("aaaaaaaaaa0c"), top.index(SB))
        self.assertEqual(self.ops(out), [])   # still in no folder

    def test_dragging_a_folder_into_another(self):
        out = self.got("drag a folder into another")
        self.assertEqual(self.folder(out, "fc")["parent"], "fa")
        self.assertNotIn("📁fc", out["rows"])
        self.assertIn("📁fc", out["open"])

    def test_a_folder_before_and_after_another(self):
        out = self.got("a folder before and after another")
        self.assertEqual(out["lineBefore"], [True, False, False])                     # a line above fa
        self.assertEqual(out["lineAfter"], [False, True, False])                      # a line below fc
        puts = [op for op in self.ops(out) if op["op"] == "put"]
        self.assertEqual(puts[0], {"op": "put", "folder": {"id": "fc", "parent": None}, "before": "fa"})
        self.assertEqual(puts[1]["folder"], {"id": "fa", "parent": None})
        self.assertEqual(out["afterBefore"][:2], ["📁fc", "📁fa"])                    # fc now first
        self.assertLess(out["afterAfter"].index("📁fc"), out["afterAfter"].index("📁fa"))   # fa after fc
        self.assertIsNone(self.folder(out, "fc")["parent"])                           # not into it
        order = [f["id"] for f in out["state"]["folders"]["folders"]]
        self.assertLess(order.index("fc"), order.index("fa"))                         # kept (the store's order)

    def test_no_drag_while_the_order_is_locked(self):
        out = self.got("no drag while the order is locked")
        self.assertEqual(self.ops(out), [])
        self.assertEqual(out["state"]["order"], [])

    def test_an_archived_folder_shows_in_the_archive_and_comes_back(self):
        out = self.got("the archive: an archived folder, back with ⤴️")
        self.assertTrue(out["shown"])
        self.assertIn("aaaaaaaaaa09", out["inside"])
        self.assertFalse(self.folder(out, "fd")["archived"])
        self.assertIn("📁fd", out["rows"])




class TreeTopTest(unittest.TestCase):
    """仕事's tree, its top (the deployment notes 段4): what to show, ＋ 🌳, 🔍."""
    @classmethod
    def setUpClass(cls):
        names = ["stopped sessions always shown", "your turn only", "a new tree", "search from the toolbar", "a row's ⋯",
                 "drag a session onto a tree item", "drag a session up onto a tree in its folder", "a hidden helper: no 🤝 label",
                 "resume a stopped session in a tree", "why no resume", "› only when it opens", "left of the name opens and closes", "a helper's branch seen or not", "a helper in a closed item", "a helpers helper in a closed item"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            cls.out = dict(zip(names, pool.map(lambda n: run_case(*CASES[n]), names)))

    def test_the_left_chevron_only_when_it_opens_something(self):
        out = self.out["› only when it opens"]
        self.assertEqual(out["errors"], [])
        self.assertFalse(out["lead"], out["togs"])
        self.assertEqual(out["empty"], [], out["togs"])

    def test_left_of_the_name_opens_and_closes_its_helpers(self):
        out = self.out["left of the name opens and closes"]
        self.assertEqual(out["errors"], [])
        self.assertNotEqual(out["before"], out["after"])   # the icon's tap flipped it
        self.assertNotIn(S2, out["hash0"])                 # and did not open the chat
        self.assertEqual(out["hash"], f"#{S2}")           # the name's words open it

    def test_a_helpers_branch_seen_or_not(self):
        out = self.out["a helper's branch seen or not"]
        self.assertEqual(out["errors"], [])
        self.assertTrue(out["shown"])
        self.assertEqual(out["first"], ["branch"], out)     # seen: under its branch, once
        self.assertTrue(out["hidden"])
        self.assertEqual(out["second"], ["rel"], out)       # hidden: in the 担当's ›, once
        self.assertEqual(out["third"], ["branch"], out)     # shown again: back under the branch

    def test_a_helper_in_a_closed_item_is_in_its_leads_arrow(self):
        out = self.out["a helper in a closed item"]
        self.assertEqual(out["errors"], [])
        self.assertEqual(out["s5"], ["rel"], out)   # once, under S2's › in the list (its branch is only planned)
        self.assertEqual(out["owner"], 0, out)        # not under the closed item itself

    def test_a_helpers_helper_in_a_closed_item_is_in_the_arrow_above(self):
        out = self.out["a helpers helper in a closed item"]
        self.assertEqual(out["errors"], [])
        self.assertEqual(out["s1"], ["rel"], out)    # once, in its parent S5's › (nested in S2's), not under the closed item
        self.assertEqual(out["owner"], 0, out)
        self.assertEqual(out["folded"], 0, out)       # S5's › shut: S1 is folded with it
        self.assertEqual(out["parentFolded"], 0, out) # S2's › shut: S5 and S1 both folded

    def test_a_hidden_helper_takes_its_label_with_it(self):
        out = self.out["a hidden helper: no 🤝 label"]
        self.assertEqual(out["errors"], [])
        # stopped S5 shown with its 🤝; archived …09 never shows, nor its 🤝
        self.assertEqual(out["roles"], ["🧭", "🐝", "🐝"])
        self.assertTrue(out["roleSvgs"] and all(out["roleSvgs"]), out["roleSvgs"])
        self.assertTrue(out["childSvg"])   # an icon before the name (2026-12-16)
        self.assertIn(S5, out["sids"])
        self.assertNotIn("aaaaaaaaaa09", out["sids"])
        self.assertEqual(out["helping"], ["n00000000000e"])
        self.assertIsNone(out["lead"])

    def test_resume_a_stopped_session_in_a_tree(self):
        out = self.out["resume a stopped session in a tree"]
        self.assertEqual(out["errors"], [])
        self.assertTrue(out["dot"])
        self.assertTrue(out["resumable"])
        made = [b for m, p, b in out["log"] if m == "POST" and p == "/sessions"]
        self.assertEqual(len(made), 1)
        self.assertTrue(made[0].get("resume"))

    def test_why_no_resume(self):
        out = self.out["why no resume"]
        self.assertEqual(out["errors"], [])
        self.assertIn("作業フォルダを選ばずに", out["folder"])
        self.assertIn("会話の記録がありません", out["noconv"])
        self.assertIn("シェルは再開できません", out["shell"])
        self.assertIsNone(out["ok"])
        self.assertIsNone(out["alive"])

    def test_stopped_sessions_always_shown(self):
        out = self.out["stopped sessions always shown"]
        self.assertTrue(out["shown"])
        self.assertFalse(out["box"])

    def test_your_turn_only(self):
        out = self.out["your turn only"]
        self.assertEqual(out["on"], "you")
        self.assertLess(len(out["rows"]), len(out["before"]))
        self.assertTrue(set(out["rows"]) <= set(out["before"]))

    def test_a_new_tree(self):
        out = self.out["a new tree"]
        self.assertIn({"op": "add", "title": "新しい木"}, [b for m, p, b in out["log"] if m == "POST" and p == "/tree"])

    def test_a_rows_actions_are_in_its_menu(self):
        out = self.out["a row's ⋯"]
        self.assertEqual((out["closed"], out["open"], out["after"]), (True, True, True))
        # the chat's ✎ panel's part (share.js drawSessionMenu), with no id of its own (the chat's has them)
        self.assertLessEqual({"share-ties", "ties-add-btn", "share-download-btn", "patrol-rename", "patrol-archive", "patrol-delete",
                              "share-open-btn"}, set(out["items"]))
        self.assertEqual(out["ids"], 0)
        self.assertGreaterEqual(out["height"], 56)   # 64 until 2026-12-08 (the user); ☰ and the dot stay 44px
        self.assertGreaterEqual(out["more"], 44)
        self.assertEqual((out["inTree"], out["inList"]), (True, False))

    def test_a_session_dragged_onto_a_tree_item(self):
        out = self.out["drag a session onto a tree item"]
        self.assertIn("drop-into", out["mark"])
        self.assertEqual(out["marks"], [True] * 4)

    def test_a_session_dragged_up_onto_a_tree_in_its_folder(self):
        out = self.out["drag a session up onto a tree in its folder"]
        self.assertEqual(out["shifted"], [])               # over the tree's box, nothing moves under the pointer
        self.assertEqual(out["marks"], [True] * 4)
        ops = [b for m, p, b in out["log"] if m == "POST" and p == "/tree"]
        self.assertEqual(len(ops), 1, ops)
        self.assertEqual((ops[0].get("links") or {}).get("session"), SB, ops[0])
        ops = [b for m, p, b in out["log"] if m == "POST" and p == "/tree"]
        self.assertEqual(len(ops), 1)
        # s0 has an item of its own already (子の仕事): that item moves under 親の仕事 (▶'s 既存 does the same)
        self.assertTrue((ops[0].get("links") or {}).get("session") == SB, ops[0])
        self.assertFalse([b for m, p, b in out["log"] if m == "POST" and p in ("/session-order", "/folders/ops")])

    def test_search_from_the_toolbar(self):
        out = self.out["search from the toolbar"]
        self.assertTrue(any(m == "GET" and p.startswith("/search") and "needle" in p for m, p, b in out["log"]))
        self.assertGreater(out["hits"], 0)


if __name__ == "__main__":
    unittest.main()
