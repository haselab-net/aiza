"""A session's ⋯ pane and a folder's sharing (the deployment notes,
the deployment notes, the deployment notes), in headless Chrome against the
stand-in backend: 💾 the log saved under the server's file name (or its
own), a session shared with me offering only that; 共有する / 解除 and
their refusals; the linked sessions' → and ✂; a folder shared with
everyone or one person, co-working only with a person, and taken back.

    python3 -m unittest discover -s tests -v
"""
import copy
import json
import unittest
from concurrent.futures import ThreadPoolExecutor

import test_page_failures as F   # (not its class itself: unittest would run it here again)
import test_page_folders as P
import test_page_list as L
from page_harness import NEW, T0, sessions
from page_run import STEPS, budget, posted, run_page, steps_js
from test_page_flow import CHROME

S0, S1, S2, SH = "aaaaaaaaaa00", "aaaaaaaaaa01", "aaaaaaaaaa02", "cccccccccc01"
OPS = "POST /folders/ops"
SHARE, UNSHARE = f"POST /sessions/{S2}/share", f"POST /sessions/{S2}/unshare"
DOWNLOAD = f"GET /sessions/{S2}/download"
REFUSED = lambda key: {key: [{"every": True, "status": 500, "body": {"error": "だめ"}}]}
# s0's link with a member this list does not have (a session of the other host's)
GONE = sessions({"rev": 0})
GONE[0]["link"] = dict(GONE[0]["link"], members=[{"id": "aaaaaaaaaa77", "label": "向こう", "stopped": True}])

HELPERS = P.HELPERS + r"""
  const pane = () => document.getElementById('share-pane');
  // 👥 話せる相手 is folded at first (2026-12-06): these cases read its rows, so it was left open on
  // this device -- the "👥 folded" case clears it
  try { localStorage.setItem('aiza.ties_open', '1'); } catch (e) { /* no storage */ }
  // Only what is seen (2026-12-02: a CSS rule hid the ⋯'s row of actions, and
  // a test that read the DOM still found them): a box on the page, no [hidden].
  const seenB = (b) => !b.closest('[hidden]') && b.getClientRects().length > 0;
  const paneButtons = () => [...pane().querySelectorAll('button, a.jump')].filter(seenB).map((b) => b.textContent);
  // A button in the folded 連携: opened first, as one would tap its line.
  const paneTap = (text) => { pane().querySelectorAll('details.share-links:not([open])').forEach((d) => {
      if ([...d.querySelectorAll('button, a.jump')].some((x) => x.textContent === text)) d.open = true; });
    const bs = [...pane().querySelectorAll('button, a.jump')].filter(seenB);
    // 👥 話せる相手's rows (aiza-ties-1206) by a part of their words: "🛠️ s1 🔗 連携 残り1時間" (its place mark, no ↔ nor ●/○: 2026-12-10, the user)
    const b = bs.find((x) => x.textContent === text) || bs.find((x) => x.classList.contains('tie-row') && x.textContent.includes(text));
    if (b) b.click(); else out.missing = "pane " + text; };
  // A session's ✎ as words: each part's name (data-act) and what it shows, in order
  const penWords = (root) => [...root.querySelectorAll('button, select, input')].filter(seenB)
    .map((b) => (b.dataset.act || b.className.split(' ')[0]) + ':' + b.textContent.replace(/\s+/g, ' ').trim());
  const shareRows = (root) => [...root.querySelectorAll('.share-row span, .share-empty')].map((e) => e.textContent);
  const catchDownload = () => { const c = HTMLAnchorElement.prototype.click;
    HTMLAnchorElement.prototype.click = function () { if (this.download) out.download = this.download; else c.call(this); }; };
  // a folder's 共有の欄: in its pen since 2026-12-06 (list.js folderMenu, the session's drawShareSection)
  const fs = () => document.querySelector('.aiza-pop-share .share-sec');
  const dlg = () => document.querySelector('.aiza-pop-share .pop-body');
  const fsSet = (sel, v) => { const e = fs().querySelector(sel); e.value = v; e.dispatchEvent(new Event('change')); };
"""
OPEN = lambda sid: (f"row('{sid}').click()", 1500)
PANE = ("document.getElementById('share-btn').click()", 500)
# 共有 is in a Dialog (2026-12-18): the pane's 共有… opens it, its section is dlg()
SHARE_DLG = ("document.getElementById('share-open-btn').click()", 400)
FOLDER_SHARE = [("more('fa')", 300), ("document.querySelector('.folder-menu:not([hidden]) [data-act=share-open-btn]').click()", 400)]
# the same steps, each waiting until what the next one reads is there (page_run's until)
IN_CHAT = OPEN(S0) + (f"document.getElementById('share-btn') && location.hash === '#{S0}'",)
PANE_OPEN = PANE + ("pane().classList.contains('visible') && pane().querySelector('.ties-list button')",)
POP_MORE = "document.querySelector('.aiza-pop .pop-more')"
START_SHOWN = "!document.getElementById('start-modal').hidden"
START_GONE = "document.getElementById('start-modal').hidden"
TIES_ADD = "document.querySelector('.session-menu:not([hidden]) [data-act=ties-add-btn]')"

# v's co-worked devbox chat shared with me (the deployment notes)
XLINK_SHARED = {"gets": {"/shared-with-me": {"sessions": [dict(sessions({"rev": 0})[0], id=SH, owner="v", label="theirs",
                                                               share_mode="write", link=None)]}}}

# one's own on root (its name shown, locked, in a folder, archived, the parent of s2) and one only to read
ROOT_OPEN, ROOT_LOCKED, ROOT_FILED, ROOT_ARCH, ROOT_UP = ("aaaaaaaaaa%d" % i for i in range(20, 25))
_root = lambda sid, label, **more: dict({"id": sid, "label": label, "alive": True, "stopped": False, "created_ts": T0 - 30,
                                         "preset": "root-shell", "tmux_location": "root", "launch": "claude", "chat": True}, **more)
UP_OPEN = (f"row('{ROOT_UP}').querySelector('.rel-tog').click()", 200)      # s2 is under its parent's ›
_choose = sessions({"rev": 0}) + [_root(ROOT_OPEN, "root"), _root(ROOT_LOCKED, "🔒", locked=True), _root(ROOT_FILED, "filed"),
                                  _root(ROOT_ARCH, "old", archived=True), _root(ROOT_UP, "up")]
_choose[2]["spawned_by"] = {"id": ROOT_UP, "label": "up"}
CHOOSE_SET = {"folders": {"folders": [{"id": "fa", "name": "F", "open": True}], "assign": {ROOT_FILED: "fa"}},
              "gets": {"/sessions": {"sessions": _choose},
                       "/shared-with-me": {"sessions": [dict(sessions({"rev": 0})[0], id="cccccccccc02", owner="v", label="ro",
                                                             share_mode="read", link=None)]}}}

# 🤝 a 担当 holding no item (s2) and its helper (s1): s1 is under s2's row (2026-12-01)
TEAM_TREE = {"user": "u", "nodes": [], "tr_pending": 0, "lang": "ja", "lab_users": [],
             "teams": [{"lead": {"owner": "u", "session": S2}, "helpers": [{"owner": "u", "session": S1}]}]}


def add_team_to_tree(*helpers):
    tree = dict(TEAM_TREE, teams=[{"lead": TEAM_TREE["teams"][0]["lead"],
                                  "helpers": [{"owner": "u", "session": sid} for sid in helpers]}])
    faults = {"GET /tree": [{"body": tree}]}
    if NEW["id"] in helpers:
        faults["GET /sessions"] = [{"body": {"sessions": sessions({"rev": 0}) + [NEW]}}]
    return ("window.treeChanged = false; fetch('/agents/api/__faults', {method: 'POST', "
            f"body: JSON.stringify({json.dumps(faults)})}}).then(() => {{ window.treeChanged = true; }})")


# 📥 an Email session from an extension's marked group (origin_icon), s1, linked to s0
MARKED = sessions({"rev": 0})
MARKED[1] = dict(MARKED[1], preset="mail-tui", tmux_location="host", origin="feed", origin_icon="📥")
MARKED[0]["link"] = dict(MARKED[0]["link"], members=[dict(MARKED[0]["link"]["members"][0], origin_icon="📥")])

# 📁 自分 (2026-12-06): one's own shared -- s0 co-worked with bob, s1 an Email box co-worked with bob,
# s2 read by everyone
MINE = sessions({"rev": 0})
MINE[0]["shared_with"] = ["bob"]
MINE[1] = dict(MINE[1], preset="mail-tui", tmux_location="host", shared_with=["bob"])
MINE[2]["shared_read"] = ["*"]

# 自宅の PC (the deployment notes): s0 on it, s1 in the Email box, s2 in the devbox; then s0 and s2 allowed to talk
HOME = sessions({"rev": 0})
HOME[0] = dict(HOME[0], preset="claude-tui-home1", tmux_location="ssh:home1", chat=True, link=None)
HOME[1] = dict(HOME[1], preset="mail-tui", tmux_location="host", link=None)
HOME_SET = {"gets": {"/sessions": {"sessions": HOME}}, "faults": {"POST /home-pc/tie": [{"every": True, "body": {"ok": True}}]}}
HOME_SCREEN = copy.deepcopy(HOME)
HOME_SCREEN[0]["chat"] = False
# s2 (devbox) picks: s0 can be, the other home ones cannot, each with its reason
HOME_ON_SCREEN, HOME_TAKEN = "aaaaaaaaaa30", "aaaaaaaaaa31"
HOME_PICK = copy.deepcopy(HOME) + [dict(copy.deepcopy(HOME[0]), id=HOME_ON_SCREEN, label="h-screen", chat=False),
                                   dict(copy.deepcopy(HOME[0]), id=HOME_TAKEN, label="h-taken", home_ties=["aaaaaaaaaa32"])]
HOME_PICK_SET = dict(HOME_SET, gets={"/sessions": {"sessions": HOME_PICK}})
HOME_PICK_TIED = copy.deepcopy(HOME_PICK)
HOME_PICK_TIED[2]["home_ties"] = [HOME_TAKEN]
HOME_TOASTS = "[...document.querySelectorAll('.undo-toast, .aiza-toast, [data-slot=toast]')].map((e) => e.textContent).join('|')"
HOME_TIED = copy.deepcopy(HOME)
HOME_TIED[0]["home_ties"], HOME_TIED[2]["home_ties"] = [S2], [S0]
HOME_TIED_SET = {"gets": {"/sessions": {"sessions": HOME_TIED}}, "faults": {"POST /home-pc/untie": [{"every": True, "body": {"ok": True}}]}}

# つながり (2026-12-05): s2 a 担当 with s1 helping (TEAM_TREE), and two it spawned: "ended" (stopped), "archived"
TIES = sessions({"rev": 0})
for x in TIES:
    if x["id"] in ("aaaaaaaaaa05", "aaaaaaaaaa09"):
        x["spawned_by"] = {"label": "s2", "kind": "claude", "id": S2}
TIES_SET = {"gets": {"/tree": TEAM_TREE, "/sessions": {"sessions": TIES}}}
# S1 helps S2 and is in a 🔗 連携 with it too (2026-12-10: two rows, ✂ takes off its own)
BOTH = copy.deepcopy(TIES)
for x in BOTH:
    if x["id"] in (S1, S2):
        o = S2 if x["id"] == S1 else S1
        x["link"] = {"id": "L" + min(S1, S2), "expires_ts": None, "partner": o, "partner_label": "s",
                     "members": [{"id": o, "label": "s", "stopped": False, "expires_ts": None}]}
BOTH_SET = {"gets": {"/tree": TEAM_TREE, "/sessions": {"sessions": BOTH}}}
TIES_SEEN = ("const d = document.getElementById('share-ties'); out.people = d && d.querySelector('.ties-head').textContent;"
             " out.heads = [...pane().querySelectorAll('.share-links-head')].map((h) => h.textContent);"
             " out.buttons = paneButtons()", 100)

# ＋接続 で協力にする相手 (s2) が枝の担当 (and has a helper of its own, s1)
PARA = {"id": "n00000000000c", "parent": None, "title": "paracam", "owner": "u", "members": [], "visibility": "self",
        "state": "open", "created_ts": T0 - 50, "links": {"session": S2}, "session_owner": "u", "linked_ts": T0 - 50,
        "ball": {"kind": "ai", "text": "作業中"}}
HELD_TREE = {"user": "u", "nodes": [PARA], "tr_pending": 0, "lang": "ja", "lab_users": [],
             "teams": [{"lead": {"owner": "u", "session": S2}, "helpers": [{"owner": "u", "session": S1 + "x"}]}]}


def help_held(answer, **settings):
    return (dict({"gets": {"/tree": HELD_TREE}}, **settings), [
        OPEN(S0), PANE, ("window.__popManual = true; paneTap('＋ 接続')", 500),
        ("document.querySelector('.aiza-pop .pop-actions button:last-child').click()", 800),
        (f"row('{S2}').click()", 1500),
        ("window.__popManual = false; window.__asked = []; window.__toasts = [];"
         f" window.confirm = (m) => {{ window.__asked.push(m); return {answer}; }};"
         " new MutationObserver(() => document.querySelectorAll('[data-sonner-toast], .aiza-toast, .toast').forEach((e) => window.__toasts.push(e.textContent)))"
         ".observe(document.body, { childList: true, subtree: true });"
         " [...document.querySelectorAll('.aiza-pop .pop-actions button')].find((b) => b.textContent.includes('協力にする')).click()", 2500),
        ("out.asked = window.__asked", 100),
    ])


# name: (stand-in settings, [(js, wait ms)])
CASES = {
    "📥 a marked group's sessions": ({"gets": {"/sessions": {"sessions": MARKED}}}, [
        ("", 800),
        (f"out.row1 = row('{S1}').querySelector('.item-media').textContent + ' ' + row('{S1}').querySelector('.label').textContent;"
         f" out.row0 = row('{S0}').querySelector('.item-media').textContent + ' ' + row('{S0}').querySelector('.label').textContent;", 100),   # the place's icon in the Item's media box
        OPEN(S0), PANE,
        ("out.members = [...pane().querySelectorAll('.share-links button, .share-links a.jump')].map((b) => b.textContent)", 100),
    ]),
    # 🤝 協力チャットを作る from the chat's ⋯ (first in it), 連携 folded to one line; the start
    # screen with s0's AI and place, the new session made s0's helper (the store's help with lead)
    # Each step waits until what the next one reads is there (the steps' until, page_run), not a fixed time only: under
    # load the fixed waits ran out before the start screen or the new session came (2026-12-06)
    "🤝 from the chat, 連携 folded": ({}, [
        IN_CHAT, PANE + (PANE_OPEN[2] + " && pane().querySelector('#share-ties .tie-row')",),
        ("out.first = pane().querySelector('.ties-list .tie-row').textContent;"
         " out.ties = [...pane().querySelectorAll('#share-ties .tie-row')].map((b) => b.textContent);"
         " window.__popManual = true; paneTap('＋ 接続')", 500, POP_MORE),
        ("out.acts = [...document.querySelectorAll('.aiza-pop .pop-actions button')].map((b) => b.textContent);"
         " document.querySelector('.aiza-pop .pop-more').click()", 1000,
         START_SHOWN + " && document.getElementById('label').value"
         " && document.getElementById('start-note').textContent"),
        ("out.kind = document.getElementById('kind').value; out.place = document.getElementById('place').value;"
         " out.label = document.getElementById('label').value; out.note = document.getElementById('start-note').textContent;"
         " document.getElementById('create-btn').click()", 1500, "location.hash !== '#" + S0 + "'"),
        ("out.hashMade = location.hash", 100),
    ]),
    # 🤝 協力チャットを作る from ＋, closed: back in the chat it began in (2026-12-06, the user)
    "🤝 from ＋, closed": ({}, [
        IN_CHAT, PANE_OPEN, ("window.__popManual = true; paneTap('＋ 接続')", 500, POP_MORE),
        ("document.querySelector('.aiza-pop .pop-more').click()", 1000, START_SHOWN),
        ("out.hash = location.hash; out.startShown = !document.getElementById('start-modal').hidden; out.len = history.length;"
         " document.querySelector('#start-modal .start-head .close').click()", 1000, START_GONE),
        ("out.hash2 = location.hash; out.startShown2 = !document.getElementById('start-modal').hidden;"
         " out.chat = !document.getElementById('view-chat').hidden && document.getElementById('view-chat').getClientRects().length > 0;"
         " out.paneOpen = pane().classList.contains('visible')", 100),
    ]),
    "🤝 from ＋, Back": ({}, [
        IN_CHAT, PANE_OPEN, ("window.__popManual = true; paneTap('＋ 接続')", 500, POP_MORE),
        ("document.querySelector('.aiza-pop .pop-more').click()", 1000, START_SHOWN),
        ("history.back()", 1000, START_GONE),
        ("out.hash = location.hash; out.startShown = !document.getElementById('start-modal').hidden", 100),
        ("history.back()", 1000, f"location.hash !== '#{S0}'"),
        ("out.hash2 = location.hash", 100),
    ]),
    # the list's pen: what it began in is the list
    "🤝 from the list's ＋, closed": ({}, [
        (f"row('{S0}').querySelector('.row-more').click()", 300, TIES_ADD),
        ("window.__popManual = true; document.querySelector('.session-menu:not([hidden]) [data-act=ties-add-btn]').click()", 500, POP_MORE),
        ("document.querySelector('.aiza-pop .pop-more').click()", 1000, START_SHOWN),
        ("document.querySelector('#start-modal .start-head .close').click()", 1000, START_GONE),
        (f"out.hash = location.hash; out.start = !document.getElementById('start-modal').hidden; row('{S1}').click()", 1500,
         f"location.hash === '#{S1}'"),
        ("out.hash2 = location.hash; history.back()", 1000, f"location.hash !== '#{S1}'"),
        ("out.hash3 = location.hash", 100),
    ]),
    "📋 from the list's ＋, 終わる": ({}, [
        (f"row('{S0}').querySelector('.row-more').click()", 300, TIES_ADD),
        ("window.__popManual = true; document.querySelector('.session-menu:not([hidden]) [data-act=ties-add-btn]').click()", 500,
         "document.querySelector('.aiza-pop .pop-actions button:last-child')"),
        ("document.querySelector('.aiza-pop .pop-actions button:last-child').click()", 500, "document.querySelector('.pick-band')"),
        ("out.band = !!document.querySelector('.pick-band'); document.querySelector('.pick-band-end').click()", 800,
         "!document.querySelector('.pick-band')"),
        ("out.hash = location.hash; out.band2 = !!document.querySelector('.pick-band')", 100),
    ]),
    # picked, then the role's or the time's やめる: in the chat, nothing tied
    "📋 picked, role cancelled": ({}, [
        OPEN(S0), PANE, ("window.__popManual = true; paneTap('＋ 接続')", 500),
        ("document.querySelector('.aiza-pop .pop-actions button:last-child').click()", 800),
        (f"row('{S2}').click()", 1500),
        ("out.hash = location.hash; out.title = document.querySelector('.aiza-pop .pop-head span').textContent;"
         " out.roleActs = [...document.querySelectorAll('.aiza-pop .pop-actions button')].map((b) => b.textContent);"
         " document.querySelector('.aiza-pop .close').click()", 500),
        ("out.hash2 = location.hash; out.pop = !!document.querySelector('.aiza-pop')", 100),
    ]),
    "📋 picked, time cancelled": ({}, [
        OPEN(S0), PANE, ("window.__popManual = true; paneTap('＋ 接続')", 500),
        ("document.querySelector('.aiza-pop .pop-actions button:last-child').click()", 800),
        (f"row('{S2}').click()", 1500),
        ("document.querySelector('.aiza-pop .pop-actions button:last-child').click()", 500),
        ("out.title = document.querySelector('.aiza-pop .pop-head span').textContent; document.querySelector('.aiza-pop .pop-cancel').click()", 500),
        ("out.hash = location.hash; out.pop = !!document.querySelector('.aiza-pop')", 100),
    ]),
    "external helpers refresh when ties open and stay open": ({"gets": {"/tree": dict(TEAM_TREE, teams=[])}}, [
        OPEN(S2),
        ("localStorage.removeItem('aiza.ties_open')", 100),
        PANE + ("pane().querySelector('.ties-toggle')?.textContent === '▸ 接続 0'",),
        (add_team_to_tree(S0, S1), 100, "window.treeChanged"),
        ("pane().querySelector('.ties-toggle').click()", 100,
         "pane().querySelector('.ties-toggle')?.textContent === '▾ 接続 2'"),
        ("out.before = paneButtons().filter((b) => b.endsWith('🐝 協力'))", 100),
        (add_team_to_tree(S0, S1, NEW["id"]), 100, "window.treeChanged"),
        ("", 20000, "paneButtons().some((b) => b.endsWith('new 🐝 協力'))"),
        ("out.after = paneButtons().filter((b) => b.endsWith('🐝 協力')); out.hash = location.hash", 100),
    ]),
    "つながり: a 担当's 🤝 and ⤵": (TIES_SET, [("", 800), OPEN(S2), PANE, TIES_SEEN,
                                              ("paneTap('ended ⤵ 子')", 1500), ("out.hash = location.hash", 100)]),
    # a 担当's helpers and children are under its › (2026-12-16): opened first
    "つながり: a helper's 🧭": (TIES_SET, [("", 800), (f"ui.rel.flip('{S2}')", 300), OPEN(S1), PANE, TIES_SEEN]),
    "つながり: a child's ⤴": (TIES_SET, [("", 800), (f"ui.rel.flip('{S2}')", 300), ("location.hash = '#aaaaaaaaaa05'", 1500), PANE, TIES_SEEN]),
    "🤝 helpers under a 担当 with no item": ({"gets": {"/tree": TEAM_TREE}}, [
        ("", 800), (f"ui.rel.flip('{S2}')", 300),
        ("out.rows = [...document.querySelectorAll('#sessions .session-row')].map((r) => (r.classList.contains('helper-row') ? '🤝' : '')"
         " + r.dataset.sessionId);", 100),
    ]),
    "💾 under the server's name": ({"faults": {DOWNLOAD: [{"body": {"x": 1}}]}}, [
        OPEN(S2), PANE, ("out.buttons = paneButtons(); catchDownload(); paneTap('💾 保存')", 800),
    ]),
    "⋯: 🏷️ 🗄 🗑 seen on one's own session": ({}, [
        OPEN(S2), PANE, ("out.own = paneButtons()", 100),
        # 44px targets and room between them (2026-12-02, the user)
        ("const r = (e) => { const b = e.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; };"
         " out.acts = [...pane().querySelectorAll('.share-acts button')].filter(seenB).map((b) => [b.textContent, ...r(b)]);"
         " out.bar = [...document.querySelectorAll('#patrol-bar button, #patrol-bar select')].filter((e) => e.getClientRects().length).map((e) => [e.id, ...r(e)])", 100),
    ]),
    "💾 refused": ({"faults": {DOWNLOAD: [{"status": 404, "body": {}}]}}, [
        OPEN(S2), PANE, ("paneTap('💾 保存')", 800),
    ]),
    "📁 自分: mine shared with others": ({"gets": {"/sessions": {"sessions": MINE}}}, [
        ("out.toggle = document.getElementById('shared-toggle-btn').textContent;"
         " document.getElementById('shared-toggle-btn').click()", 300),
        ("out.shfolders = [...document.querySelectorAll('#shared-list .shared-folder')].map(((e) => (e.dataset.open && e.classList.contains('shared-mine-folder') ? '📂 ' : '📁 ') + e.querySelector('.folder-name').textContent + ' (' + e.querySelector('.meta').textContent + ')'));"
         " document.querySelector('#shared-list .shared-mine').click()", 300),
        ("out.rows = [...document.querySelectorAll('#shared-list .shared-mine-row')].map((r) => [r.dataset.sessionId,"
         " r.querySelector('.shared-to').textContent, !!r.querySelector('.shared-mail-cowork'), !!r.querySelector('.row-more')]);"
         f" document.querySelector('#shared-list .shared-mine-row[data-session-id={S0}] a.label').click()", 1500),
        ("out.hash = location.hash", 100),
    ]),
    # (a shared folder is a folder row since 2026-12-16: its name and count read as they were shown)
    # 📁 自分 in the shape of one's folders (2026-12-08): S1 in 仕事, S0 and a tree shown to the lab in 仕事 / 下,
    # S2 in none; 止めた and 古い hold nothing shared (not shown); each folder closed until opened; the tree no ⠿
    **{f"📁 自分: folders and a tree ({w})": ({"gets": {"/sessions": {"sessions": MINE}},
                                             "folders": {"folders": [{"id": "fa", "name": "仕事"}, {"id": "fb", "name": "下", "parent": "fa"},
                                                                     {"id": "fc", "name": "止めた"}, {"id": "fd", "name": "古い", "archived": True}],
                                                         "assign": {S1: "fa", S0: "fb"}},
                                             "tree_extra": [{"id": "n0000000000e1", "title": "見せている木", "visibility": "lab",
                                                             "folder": {"id": "fb", "how": "set", "path": "仕事 / 下"}}]}, [
        ("document.getElementById('shared-toggle-btn').click()", 300),
        ("out.top = [...document.querySelectorAll('#shared-list .shared-folder')].map(((e) => (e.dataset.open && e.classList.contains('shared-mine-folder') ? '📂 ' : '📁 ') + e.querySelector('.folder-name').textContent + ' (' + e.querySelector('.meta').textContent + ')'));"
         " document.querySelector('#shared-list .shared-mine').click()", 300),
        ("const L = () => [...document.querySelectorAll('#shared-list > *')].map((e) => e.classList.contains('shared-folder') ? ((e) => (e.dataset.open && e.classList.contains('shared-mine-folder') ? '📂 ' : '📁 ') + e.querySelector('.folder-name').textContent + ' (' + e.querySelector('.meta').textContent + ')')(e)"
         "   : e.classList.contains('wtree') ? 'tree:' + [...e.querySelectorAll('.tnode[data-id]')].map((n) => n.dataset.id).join(',') : e.dataset.sessionId);"
         " window.__L = L; out.mine = L();"
         " [...document.querySelectorAll('#shared-list .shared-mine-folder')].find((b) => b.textContent.includes('仕事')).click()", 300),
        ("out.work = __L(); [...document.querySelectorAll('#shared-list .shared-mine-folder')].find((b) => b.textContent.includes('下')).click()", 300),
        ("out.under = __L(); const t = document.querySelector('#shared-list .shared-mine-tree');"
         " out.grips = [...t.querySelectorAll('.tgrip')].filter((g) => g.getClientRects().length).length;"
         " out.inside = [...document.querySelectorAll('#shared-list > *')].every((e) => e.getBoundingClientRect().right <= innerWidth + 1)", 100),
    ], {"width": wd, "height": ht}) for w, wd, ht in (("phone", 390, 844), ("pc", 1280, 900))},
    # 📁 v in v's folders' shape (2026-12-08): the names v's backend gave (share_folder, tree_folders), an
    # Email box's in その他; closed until opened
    "📁 v: in v's folders": ({"folders": {"folders": [], "assign": {}, "tree_top": []},
                             "gets": {"/shared-with-me": {
                                 "sessions": [dict(sessions({"rev": 0})[0], id=SH, owner="v", label="shared", share_mode="read",
                                                   share_folder=["研究", "下書き"]),
                                              dict(sessions({"rev": 0})[0], id="cccccccccc02", owner="v", label="box",
                                                   share_mode="read", preset="mail-tui", mail=True)],
                                 "tree_folders": {"v": {"n00000000000d": ["研究"]}}}}}, [
        ("document.getElementById('shared-toggle-btn').click()", 300),
        ("const L = () => [...document.querySelectorAll('#shared-list > *')].map((e) => e.classList.contains('shared-folder') ? ((e) => (e.dataset.open && e.classList.contains('shared-mine-folder') ? '📂 ' : '📁 ') + e.querySelector('.folder-name').textContent + ' (' + e.querySelector('.meta').textContent + ')')(e)"
         "   : e.classList.contains('wtree') ? 'tree:' + [...e.querySelectorAll('.tnode[data-id]')].map((n) => n.dataset.id).join(',') : e.dataset.sessionId);"
         " window.__L = L; out.top = L(); [...document.querySelectorAll('#shared-list .shared-folder')].find((b) => ((e) => (e.dataset.open && e.classList.contains('shared-mine-folder') ? '📂 ' : '📁 ') + e.querySelector('.folder-name').textContent + ' (' + e.querySelector('.meta').textContent + ')')(b).startsWith('📁 v')).click()", 300),
        ("out.v = __L(); [...document.querySelectorAll('#shared-list .shared-mine-folder')].find((b) => b.textContent.includes('研究')).click()", 300),
        ("out.work = __L(); [...document.querySelectorAll('#shared-list .shared-mine-folder')].find((b) => b.textContent.includes('下書き')).click()", 300),
        ("out.under = __L(); [...document.querySelectorAll('#shared-list .shared-mine-folder')].find((b) => b.textContent.includes('その他')).click()", 300),
        ("out.other = __L()", 100),
    ]),
    "shared with me: only 💾": ({"faults": {f"GET /shared/v/sessions/{SH}/download": [{"body": {}}]}}, [
        ("document.getElementById('shared-toggle-btn').click()", 300),
        ("document.querySelector('#shared-list .shared-folder').click()", 300),
        (f"document.querySelector('#shared-list [data-session-id={SH}]').click()", 1500),
        PANE, ("out.buttons = paneButtons(); catchDownload(); paneTap('💾 保存')", 800),
    ]),
    "共有する and 解除": ({"faults": {SHARE: [{"body": {"shared_with": [], "shared_read": ["*"]}}],
                                     UNSHARE: [{"body": {"shared_with": [], "shared_read": []}}]}}, [
        OPEN(S2), PANE, SHARE_DLG, ("out.before = shareRows(dlg()); document.getElementById('share-add-btn').click()", 800),
        ("out.rows = shareRows(dlg()); out.colored = document.getElementById('share-btn').classList.contains('shared');"
         " dlg().querySelector('.unshare-btn').click()", 800),
        ("out.after = shareRows(dlg())", 100),
    ]),
    "共有する: a person, co-working": ({"faults": {SHARE: [{"body": {"shared_with": ["bob"], "shared_read": []}}]}}, [
        OPEN(S2), PANE, SHARE_DLG,
        ("const t = document.getElementById('share-target'); t.value = 'user'; t.dispatchEvent(new Event('change'));"
         " out.writeOk = !document.querySelector('#share-mode option[value=write]').disabled;"
         " document.getElementById('share-username').value = ' bob '; document.getElementById('share-mode').value = 'write';"
         " document.getElementById('share-add-btn').click()", 800),
        ("out.rows = shareRows(dlg())", 100),
    ]),
    "共有する and 解除 refused": ({"faults": {**REFUSED(SHARE), UNSHARE: [{"status": 500, "body": {"error": "いや"}}]}}, [
        OPEN(S2), PANE, SHARE_DLG, ("document.getElementById('share-add-btn').click()", 800),
        # a row to take off: the dialog drawn again with one
        ("document.querySelector('.aiza-pop-share .close').click(); currentSharedRead = ['*']; document.getElementById('share-btn').click(); document.getElementById('share-btn').click()", 300),
        SHARE_DLG, ("dlg().querySelector('.unshare-btn').click()", 800),
    ]),
    "linked: → the other, ✂": ({}, [
        OPEN(S0), PANE, ("out.buttons = paneButtons(); out.heads = [...pane().querySelectorAll('.share-links-head')].map((h) => h.textContent);"
                         " window.confirm = (m) => { out.asked = m; return true }; pane().querySelector('#share-ties .tie-pen').click(); paneTap('✂ 外す')", 1000),
        # Confirming outside the menu dismisses it. Open it again for the next action.
        ("out.afterDrop = pane().classList.contains('visible')", 100), PANE,
        ("out.hash = location.hash; paneTap('s1 🔗 連携')", 1500),
        ("out.hash2 = location.hash; out.paneOpen = pane().classList.contains('visible')", 100),
    ]),
    "linked: → one not here": ({"faults": {"GET /sessions": [{"every": True, "body": {"sessions": GONE}}]}}, [
        OPEN(S0), PANE, ("paneTap('向こう 🔗 連携')", 1500),
        ("out.hash = location.hash", 100),
    ]),
    # 👥 folded at first (2026-12-06, the user): ▸, the count and ＋
    # in one line; ＋ works without opening; ▸ opens the list and this device keeps it open
    "👥 folded": ({}, [
        ("localStorage.removeItem('aiza.ties_open')", 100),
        OPEN(S0), PANE,
        ("const top = pane().querySelector('.ties-top'); out.top = [...top.querySelectorAll('button')].map((b) => b.textContent);"
         " out.listShown = !pane().querySelector('.ties-list').hidden; out.rowSeen = paneButtons().some((b) => b.includes('🔗 連携'));"
         " out.topH = Math.round(top.getBoundingClientRect().height);"
         " window.prompt = (l, v) => v; top.querySelector('#ties-add-btn').click()", 800),
        (f"row('{S2}').click()", 1500),
        ("pane().querySelector('.ties-grp .ties-toggle').click()", 200),
        ("out.listShown2 = !pane().querySelector('.ties-list').hidden; out.toggle2 = pane().querySelector('.ties-grp .ties-toggle').textContent;"
         " out.kept = localStorage.getItem('aiza.ties_open')", 100),
    ]),
    # ✂ alone (2026-12-06, the user): a 🤝's row, no pen
    "つながり: 🔗 and 🐝 apart": (BOTH_SET, [("", 800), OPEN(S2), PANE,
        ("const ls = [...pane().querySelectorAll('.tie-line')];"
         f" out.rows = ls.filter((l) => l.querySelector('[href*=\"{S1}\"], a, button') && l.textContent.match(/🔗|🐝/)).map((l) => (l.textContent.match(/🔗 連携|🐝 協力/) || [''])[0]);"
         " window.confirm = () => true;"
         " const l = ls.find((x) => x.textContent.includes('🔗 連携')); l.querySelector('.tie-pen, .tie-cut').click()", 600),
        ("const b = [...document.querySelectorAll('.aiza-pop button, .tie-acts button')].find((x) => x.textContent.startsWith('✂')); if (b) b.click()", 1000)]),
    "つながり: ✂ alone": (TIES_SET, [("", 800), OPEN(S2), PANE,
        ("const l = [...pane().querySelectorAll('.tie-line')].find((x) => x.textContent.includes('🐝 協力'));"
         " out.parts = [...l.querySelectorAll('button, a.jump')].map((b) => b.className.split(' ')[0]);"
         " out.cutH = Math.round(l.querySelector('.tie-cut').getBoundingClientRect().height);"
         " window.confirm = (m) => { out.asked = m; return true }; l.querySelector('.tie-cut').click()", 1000)]),
    # ＋'s 📋 一覧から選ぶ (2026-12-06, the user): the chat steps back,
    # a band, the list's rows; one already tied is not taken, another is; the chat again
    "linked: ＋ from the list": ({}, [
        OPEN(S0), PANE, ("window.prompt = (l, v) => v; window.__popManual = true; paneTap('＋ 接続')", 500),
        ("const p = document.querySelector('.aiza-pop'); out.acts = [...p.querySelectorAll('.pop-actions button')].map((b) => b.textContent);"
         " out.fields = p.querySelectorAll('.pop-field').length; p.querySelector('.pop-actions button:last-child').click(); window.__popManual = false", 800),
        ("out.hash = location.hash; out.band = (document.querySelector('.pick-band') || {}).textContent;"
         f" out.off = row('{S1}').classList.contains('choose-off'); out.on = row('{S2}').classList.contains('choose-on');"
         f" row('{S1}').click()", 500),
        ("out.still = !!document.querySelector('.pick-band');"
         f" row('{S2}').click()", 1500),
        ("out.hash2 = location.hash; out.band2 = !!document.querySelector('.pick-band')", 100),
    ]),
    "linked: ＋ from the list, 終わる": ({}, [
        OPEN(S0), PANE, ("window.__popManual = true; paneTap('＋ 接続')", 500),
        ("document.querySelector('.aiza-pop .pop-actions button:last-child').click()", 800),
        ("out.hash = location.hash; document.querySelector('.pick-band-end').click()", 1500),
        ("out.hash2 = location.hash; out.band2 = !!document.querySelector('.pick-band')", 100),
    ]),
    # 🔗 連携 with another person's co-worked chat (the deployment notes, 2026-12-10, the user):
    # ＋ in their chat, a chat of mine chosen; and from mine, their row in 共有されたもの chosen (it opened it before)
    "xlink: ＋ in their chat": (XLINK_SHARED, [
        ("document.getElementById('shared-toggle-btn').click()", 300),
        ("document.querySelector('#shared-list .shared-folder').click()", 300),
        (f"document.querySelector('#shared-list [data-session-id={SH}]').click()", 1500),
        PANE, ("out.buttons = paneButtons(); window.prompt = (l, v) => v; paneTap('＋ 接続')", 800),
        (f"out.band = !!document.querySelector('.pick-band'); out.on = row('{S2}').classList.contains('choose-on'); row('{S2}').click()", 1500),
        ("out.hash = location.hash", 100),
    ]),
    "xlink: ＋ from mine, their row": (XLINK_SHARED, [
        OPEN(S0), PANE, ("window.prompt = (l, v) => v; paneTap('＋ 接続')", 800),
        ("const tg = document.getElementById('shared-toggle-btn'); out.shut = document.getElementById('shared-list').hidden;"
         " out.cue = [tg.classList.contains('choose-on'), tg.textContent.includes('選べる 1')]; tg.click()", 200),
        ("const f = document.querySelector('#shared-list .shared-folder'); out.folderCue = [f.classList.contains('choose-on'), f.textContent.includes('選べる 1')];"
         " out.folderShut = !document.querySelector('#shared-list [data-session-id]'); f.click()", 200),
        ("document.querySelector('#shared-list .shared-folder').click()", 200),
        ("out.folderShutAgain = !document.querySelector('#shared-list [data-session-id]'); document.querySelector('#shared-list .shared-folder').click()", 200),
        ("document.getElementById('shared-toggle-btn').click()", 200),
        ("out.shutAgain = document.getElementById('shared-list').hidden; document.getElementById('shared-toggle-btn').click()", 200),
        (f"const r = document.querySelector('#shared-list [data-session-id={SH}]'); out.shown = !!r && !r.closest('[hidden]');"
         " out.on = !!r && r.classList.contains('choose-on'); r.click()", 1500),
        ("out.hash = location.hash; out.band = !!document.querySelector('.pick-band')", 100),
    ]),
    # every kind of row (2026-12-25, the user): what can be taken is, what cannot says why
    **{f"choose: every row, {w}": (CHOOSE_SET, [
        UP_OPEN, OPEN(S2), PANE, ("window.prompt = (l, v) => v; paneTap('＋ 接続')", 900),
        ("out.hash = location.hash; out.chat = chatNow.id; const b = document.querySelector('.pick-band').getBoundingClientRect();"
         " out.list = !document.getElementById('list-drawer').inert; out.listW = document.getElementById('list-drawer').getBoundingClientRect().width;"
         " out.bandR = b.right; out.look = Object.fromEntries([...document.querySelectorAll('#sessions .session-row[data-session-id]')]"
         ".map((r) => [r.dataset.sessionId, r.classList.contains('choose-on')])); out.said = {};"
         " document.getElementById('archive-toggle-btn').click(); document.getElementById('shared-toggle-btn').click()", 200),
        ("document.querySelector('#shared-list .shared-folder.shared-owner').click()", 200),
        *[(f"window.__say = [...document.querySelectorAll('[data-session-id={x}]')].filter(seenB)[0]; if (!window.__say) out.missing = '{x}'; else window.__say.click()", 200)
          if i == 0 else (f"out.said['{x}'] = [...document.querySelectorAll('.undo-toast, .aiza-toast, [data-slot=toast]')].map((e) => e.textContent).join('|')", 50)
          for x in (S2, ROOT_UP, ROOT_ARCH, "cccccccccc02") for i in (0, 1)],
        (f"out.still = !!document.querySelector('.pick-band'); out.chat2 = chatNow.id; row('{ROOT_LOCKED}').click()", 1500),
        ("out.hash2 = location.hash; out.chat3 = chatNow.id; out.band2 = !!document.querySelector('.pick-band')", 100),
    ], {"width": w}) for w in (1400, 420)},
    # wide, the list folded: opened to pick in, folded again at 終わる
    "choose: wide, folded list": (CHOOSE_SET, [
        UP_OPEN, OPEN(S2), ("ui.drawer.hide()", 200), PANE, ("window.prompt = (l, v) => v; paneTap('＋ 接続')", 900),
        ("out.on = [ui.drawer.visible(), chatNow.id]; document.querySelector('.pick-band-end').click()", 500),
        ("out.off = [ui.drawer.visible(), chatNow.id, location.hash]", 50),
    ], {"width": 1400}),
    "home: ＋ asks first": (HOME_SET, [
        OPEN(S0), PANE, ("window.confirm = (w) => { (out.asked = out.asked || []).push(w); return !!window.__yes; }; paneTap('＋ 接続')", 800),
        (f"out.on = ['{S0}', '{S1}', '{S2}'].map((x) => row(x).classList.contains('choose-on')); row('{S2}').click()", 1500),
        ("window.__yes = true; document.getElementById('share-pane').classList.contains('visible') || document.getElementById('share-btn').click()", 500),
        ("paneTap('＋ 接続')", 800),
        (f"row('{S2}').click()", 1500),
    ]),
    # the same from the devbox side, in the chat's ≡ and the row's, wide and narrow
    **{f"home: ＋ from the devbox, {at}, {w}": (HOME_PICK_SET, [
        *([OPEN(S2), PANE] if at == "chat" else [(f"more('{S2}')", 400)]),
        ("window.confirm = (m) => { out.asked = m; return true; }; window.prompt = (l, v) => v;"
         + (" paneTap('＋ 接続')" if at == "chat" else f" {TIES_ADD}.click()"), 900),
        (f"out.on = ['{S0}', '{HOME_ON_SCREEN}', '{HOME_TAKEN}'].map((x) => row(x).classList.contains('choose-on')); row('{HOME_ON_SCREEN}').click()", 200),
        (f"out.screen = {HOME_TOASTS}; row('{HOME_TAKEN}').click()", 200),
        (f"out.taken = {HOME_TOASTS}; row('{S0}').click()", 1500),
        ("out.hash = location.hash", 50),
    ], {"width": w}) for at in ("chat", "row") for w in (1400, 420)},
    "home: ＋ from the devbox, already tied": ({"gets": {"/sessions": {"sessions": HOME_PICK_TIED}}}, [
        OPEN(S2), PANE, ("window.prompt = (l, v) => v; paneTap('＋ 接続')", 900),
        (f"out.on = row('{S0}').classList.contains('choose-on'); row('{S0}').click()", 200),
        (f"out.said = {HOME_TOASTS}", 50)]),
    "home: one with a screen": ({"gets": {"/sessions": {"sessions": HOME_SCREEN}}}, [
        OPEN(S0), PANE, ("out.add = !!pane().querySelector('.ties-add'); out.why = pane().querySelector('.tie-none')?.textContent", 100)]),
    "home: ✂ from the home chat": (HOME_TIED_SET, [
        OPEN(S0), PANE, ("out.rows = [...pane().querySelectorAll('.tie-row')].map((x) => x.textContent); window.confirm = () => true;"
                         " pane().querySelector('.tie-cut').click()", 1000)]),
    "home: ✂ from the other": (HOME_TIED_SET, [
        OPEN(S2), PANE, ("out.rows = [...pane().querySelectorAll('.tie-row')].map((x) => x.textContent); window.confirm = () => true;"
                         " pane().querySelector('.tie-cut').click()", 1000)]),
    "linked: ＋ another": ({}, [
        OPEN(S0), PANE, ("window.__labels = []; window.prompt = (l, v) => { window.__labels.push(l); return v; }; paneTap('＋ 接続')", 800),
        (f"row('{S2}').click()", 1500),
        ("out.hash = location.hash; out.labels = window.__labels", 100),
    ]),
    # One ✎ for a session (2026-12-06, the user):
    # the list's row's pen draws what the chat's ✎ panel draws, and its parts do the same
    "the list's pen is the chat's ✎": ({}, [
        (f"row('{S0}').querySelector('.row-more').click()", 300),
        (f"out.list = penWords(row('{S0}').querySelector('.session-menu')); document.body.click()", 200),
        OPEN(S0), PANE,
        ("out.chat = penWords(pane())", 100),
    ]),
    # 担当した枝 (2026-12-06, the user): it
    # opens from the list's row's pen as from the chat's ✎; one line [▸ 連携 N ＋] [▸ 担当した枝 N] 🌳 link
    "担当した枝 from the list and the chat": ({}, [
        ("localStorage.removeItem('aiza.held_open')", 100),
        (f"row('{S0}').querySelector('.row-more').click()", 300),
        (f"const m = row('{S0}').querySelector('.session-menu');"
         " out.top = [...m.querySelector('.ties-top').children].map((e) => e.tagName + ':' + e.textContent);"
         " out.branchIsLink = m.querySelector('.tie-branches > a.tie-branch') !== null;"
         " out.tiesX = m.querySelector('.ties-grp').getBoundingClientRect().right; out.heldX = m.querySelector('.held-toggle').getBoundingClientRect().right;"
         " out.closed = m.querySelector('.tree-held-list').hidden; m.querySelector('[data-act=tree-held-btn]').click();"
         " out.list = [...m.querySelectorAll('.tree-held-list .theld-jump')].filter(seenB).map((b) => b.textContent);"
         " out.kept = localStorage.getItem('aiza.held_open'); out.tiesShut = m.querySelector('.ties-list').hidden;"
         " out.tiesKept = localStorage.getItem('aiza.ties_open'); document.body.click()", 200),
        OPEN(S0), PANE,
        ("out.chat = [...pane().querySelectorAll('.tree-held-list .theld-jump')].filter(seenB).map((b) => b.textContent)", 100),
    ]),
    # At a phone's width (2026-12-06, the user): opened, the main
    # controls are seen without scrolling the panel -- 名前・アーカイブ/削除・連携・担当・共有 -- and the share
    # section is one line under the rule (the user), then the controls
    "390: the ✎'s controls in sight": ({}, [
        OPEN(S0), PANE,
        ("const p = pane(), pr = p.getBoundingClientRect(); out.paneScroll = p.scrollTop;"
         " const inSight = (e) => { const r = e.getBoundingClientRect(); return r.height > 0 && r.top >= pr.top - 1 && r.bottom <= pr.bottom + 1 && r.bottom <= innerHeight; };"
         " out.seen = Object.fromEntries(['patrol-rename', 'patrol-archive', 'patrol-delete', 'tree-held-btn', 'tree-jump-btn', 'share-open-btn']"
         "   .map((k) => [k, !!p.querySelector(`[data-act=\"${k}\"]`) && inSight(p.querySelector(`[data-act=\"${k}\"]`))]));"
         " out.ties = inSight(p.querySelector('.ties-toggle'));"
         " out.heights = [...p.querySelectorAll('.ties-top button, .ties-top a')].map((e) => Math.round(e.getBoundingClientRect().height));"
         " document.getElementById('share-open-btn').click()", 400),
        ("const d = dlg(); const sec = [...d.querySelectorAll('.share-caption, .share-add, .share-note')]; out.order = sec.map((e) => e.className);"
         " out.caption = d.querySelector('.share-caption').textContent; out.noteTip = d.querySelector('.share-caption').dataset.tip.length;"
         " const r = d.getBoundingClientRect(); out.dlgIn = r.bottom <= innerHeight && r.width <= innerWidth", 100),
    ], {"width": 390, "height": 844}),
    "the list's pen: ＋, share and archive": ({}, [
        (f"row('{S0}').querySelector('.row-more').click()", 300),
        (f"const m = row('{S0}').querySelector('.session-menu');"
         " window.prompt = (l, v) => v; m.querySelector('[data-act=ties-add-btn]').click()", 800),
        (f"row('{S2}').click()", 1500),
        (f"row('{S0}').querySelector('.row-more').click()", 300),
        (f"row('{S0}').querySelector('.session-menu [data-act=share-open-btn]').click()", 400),
        ("document.querySelector('.aiza-pop-share [data-act=share-add-btn]').click()", 800),
        (f"out.openAfterShare = !!document.querySelector('.aiza-pop-share .share-sec');"
         " document.querySelector('.aiza-pop-share .close').click()", 300),
        (f"row('{S0}').querySelector('.row-more').click()", 300),
        (f"window.confirm = () => true; row('{S0}').querySelector('.session-menu [data-act=patrol-archive]').click()", 1200),
        ("out.hash = location.hash", 100),
    ]),
    "folder: shared with everyone, then a person co-working, taken back": ({"folders": L.FOLDERS}, [
        *FOLDER_SHARE,
        ("out.shown = !!fs(); out.title = fs().querySelector('.share-caption').textContent;"
         " out.before = shareRows(fs()); fs().querySelector('.add').click()", 800),
        ("out.everyone = shareRows(fs()); fsSet('.target', 'user');"
         " out.userShown = !fs().querySelector('.username').hidden; out.writeOk = !fs().querySelector('.mode option[value=write]').disabled;"
         " fs().querySelector('.username').value = 'bob'; fsSet('.mode', 'write'); fs().querySelector('.add').click()", 800),
        ("out.both = shareRows(fs()); out.badge = !!row('fa').querySelector('.meta[title]');"
         " [...fs().querySelectorAll('.share-row')].find((r) => r.dataset.user === '*').querySelector('.unshare-btn').click()", 800),
        ("out.left = shareRows(fs()); fsSet('.target', 'user'); fsSet('.mode', 'write'); fsSet('.target', '*');"
         " out.reset = [fs().querySelector('.username').hidden, fs().querySelector('.mode').value]; document.querySelector('.aiza-pop-share').click()", 300),
        ("out.closed = !fs()", 100),
    ]),
    "folder: a person's name empty, the backdrop": ({"folders": L.FOLDERS}, [
        *FOLDER_SHARE,
        ("fsSet('.target', 'user'); fs().querySelector('.username').value = '  '; fs().querySelector('.add').click()", 500),
        ("document.querySelector('.aiza-pop-share').click()", 200),
        ("out.closed = !fs()", 100),
    ]),
}


CASES["協力にする a 担当: yes"] = help_held("true")
CASES["協力にする a 担当: no"] = help_held("false")
CASES["協力にする a 担当: refused by the server"] = help_held("true", faults={"POST /sessions/ties": [{"status": 500, "body": {"error": "だめ"}}]})


def probe(steps):
    return F.PROBE.replace(STEPS, HELPERS + "  const steps = " + steps_js(steps) + ";")


def run_case(settings, steps, static=None, **size):
    return run_page(probe(steps), settings, budget(steps), static=static, **size)


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageShareTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(max_workers=4) as pool:
            cls.results = dict(zip(CASES, pool.map(lambda v: run_case(*v[:2], **(v[2] if len(v) > 2 else {})), CASES.values())))

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out)
        self.assertNotIn("missing", out)
        self.assertEqual(out["errors"], [])
        return out

    def test_a_marked_groups_sessions_are_marked(self):
        out = self.got("📥 a marked group's sessions")
        self.assertTrue(out["row1"].startswith("📥 "), out["row1"])        # instead of 📫
        self.assertNotIn("📥", out["row0"])
        self.assertTrue(any("📥 s1 🔗 連携" in m for m in out["members"]), out["members"])

    def test_make_a_helper_from_the_chat(self):
        out = self.got("🤝 from the chat, 連携 folded")
        # 残り from T0 however late this runs: the page's clock starts at T0 (page_harness PRE_JS)
        self.assertTrue(out["first"].endswith("s1 🔗 連携 残り1時間"), out["first"])   # 👥 first; 🤝 is in ＋ 相手を足す
        self.assertEqual([x.split(" ", 2)[2][:4] for x in out["ties"]], ["🔗 連携"])   # 👥 laid open, a row each
        self.assertEqual((out["kind"], out["place"], out["label"]), ("claude", "dev", "s0 の協力"))
        self.assertIn("「s0」の協力として作ります", out["note"])
        self.assertIn(("POST", "/tree", {"op": "help", "lead": S0, "session": "aaaaaaaaaa07"}), out["log"])
        self.assertEqual(out["acts"], ["🐝 協力チャットを作る", "📋 一覧から選ぶ"])
        self.assertEqual(out["hashMade"], "#aaaaaaaaaa07")      # made: the new one opens

    # Every way out of ＋ (2026-12-06, the user):
    # back where it began -- the chat, or the list for the list's pen
    def test_make_a_helper_closed_goes_back_to_the_chat(self):
        out = self.got("🤝 from ＋, closed")
        self.assertTrue(out["startShown"])
        self.assertFalse(out["startShown2"])
        self.assertEqual((out["hash2"], out["chat"]), (f"#{S0}", True))

    def test_make_a_helper_backed_out_goes_back_to_the_chat(self):
        out = self.got("🤝 from ＋, Back")
        self.assertEqual((out["hash"], out["startShown"]), (f"#{S0}", False))
        self.assertEqual(out["hash2"], "")                      # the next Back: the list, as ever

    def test_make_a_helper_from_the_lists_pen_closed_stays_in_the_list(self):
        out = self.got("🤝 from the list's ＋, closed")
        self.assertEqual((out["hash"], out["start"]), ("", False))
        self.assertEqual(out["hash2"], f"#{S1}")
        self.assertEqual(out["hash3"], "")                      # its Back not taken by the layer gone

    def test_picking_from_the_lists_pen_ended_stays_in_the_list(self):
        out = self.got("📋 from the list's ＋, 終わる")
        self.assertTrue(out["band"])
        self.assertEqual((out["hash"], out["band2"]), ("", False))

    def test_choice_popups_have_no_cancel_below(self):
        # its ✕ above closes it (2026-12-06, the user)
        self.assertEqual(self.got("📋 picked, role cancelled")["roleActs"], ["🐝 協力にする(こちらが担当)", "🔗 連携"])

    def test_picked_then_cancelled_stays_in_the_chat(self):
        for name, title in (("📋 picked, role cancelled", "「s2」とどうつなぐ?"), ("📋 picked, time cancelled", "🔗 連携")):
            out = self.got(name)
            self.assertEqual(out["title"], title)
            self.assertEqual(out.get("hash2", out["hash"]), f"#{S0}")
            self.assertFalse(out["pop"])
            self.assertEqual(posted(out, "POST /sessions/ties"), [])

    def test_a_lead_made_a_helper_lets_its_branch_go_first(self):
        out = self.got("協力にする a 担当: yes")
        self.assertEqual(len(out["asked"]), 1)
        self.assertIn("「s2」は「paracam」の担当です", out["asked"][0])
        self.assertIn("協力 1 件は外れず", out["asked"][0])
        sent = [(p, b) for m, p, b in out["log"] if m == "POST" and (p == "/sessions/ties" or p == "/tree" and b.get("op") in ("update", "help"))]
        self.assertEqual(sent, [("/tree", {"op": "update", "id": PARA["id"], "links": {}, "ball": None}),
                                ("/sessions/ties", {"a": S0, "b": S2, "role": "helper"})])

    def test_a_lead_not_made_a_helper_on_no(self):
        out = self.got("協力にする a 担当: no")
        self.assertEqual(len(out["asked"]), 1)
        self.assertEqual(posted(out, "POST /sessions/ties"), [])
        self.assertEqual([b for b in posted(out, "POST /tree") if b.get("op") in ("update", "help", "unhelp")], [])

    def test_a_refused_tie_gives_the_branch_back(self):
        out = self.got("協力にする a 担当: refused by the server")
        self.assertEqual([b for b in posted(out, "POST /tree") if b.get("op") == "update"],
                         [{"op": "update", "id": PARA["id"], "links": {}, "ball": None},
                          {"op": "update", "id": PARA["id"], "links": {"session": S2}, "ball": PARA["ball"]}])

    def test_external_helpers_refresh_when_ties_open_and_stay_open(self):
        out = self.got("external helpers refresh when ties open and stay open")
        self.assertEqual(out["before"], ["🛠️ s0 🐝 協力", "🛠️ s1 🐝 協力"])
        self.assertEqual(out["after"], [*out["before"], "🛠️ new 🐝 協力"])
        self.assertEqual(out["hash"], f"#{S2}")

    def test_ties_of_a_lead(self):
        out = self.got("つながり: a 担当's 🤝 and ⤵")
        self.assertEqual(out["people"], "▾ 接続 2")
        rows = [b for b in out["buttons"] if "🐝 協力" in b or "⤵ 子" in b]
        # the place mark at the head as the list's, no ↔ nor ●/○ (2026-12-10, the user)
        # ⤴ ⤵ as text, not the coloured ⤴️ of 「アーカイブから戻す」 (U+FE0E, 2026-12-10, the user)
        # an archived child is no つながり (the deployment notes: アーカイブすると外れる; 2026-12-10, the aiza 担当)
        self.assertEqual(rows, ["🛠️ s1 🐝 協力", "🛠️ ended ⤵ 子"])
        self.assertEqual(out["hash"], "#aaaaaaaaaa05")

    def test_ties_of_a_helper_and_a_child(self):
        out = self.got("つながり: a helper's 🧭")
        self.assertTrue(any(b.endswith("s2 🧭 担当") for b in out["buttons"]), out["buttons"])
        out = self.got("つながり: a child's ⤴")
        self.assertTrue(any(b.endswith("s2 ⤴ 親") for b in out["buttons"]), out["buttons"])
        self.assertEqual(out["people"], "▾ 接続 1")

    def test_helpers_of_a_lead_with_no_item_are_under_its_row(self):
        rows = self.got("🤝 helpers under a 担当 with no item")["rows"]
        self.assertIn(S2, rows)
        self.assertEqual(rows[rows.index(S2) + 1], "🤝" + S1)
        self.assertNotIn(S1, rows)              # not again in its folder

    def test_the_log_saved_under_its_own_name_when_the_server_gives_none(self):
        out = self.got("💾 under the server's name")
        self.assertIn("💾 保存", out["buttons"])
        self.assertIn("👥 共有…", out["buttons"])
        self.assertEqual(out["download"], f"aiza-{S2}.txt")
        self.assertEqual(out["alerts"], [])

    def test_the_panes_actions_are_seen(self):
        # Where the patrol bar had them (own sessions, not a login one): in the
        # ⋯, and seen there (2026-12-02, the user).
        out = self.got("⋯: 🏷️ 🗄 🗑 seen on one's own session")
        for b in ("💾 保存", "📮 窓口", "🏷️ 名前", "🗄 アーカイブ", "🗑 削除"):
            self.assertIn(b, out["own"])

    def test_the_panes_actions_and_the_patrol_bar_are_big_enough(self):
        out = self.got("⋯: 🏷️ 🗄 🗑 seen on one's own session")
        for name, l, t, r, b in out["acts"] + out["bar"]:
            self.assertGreaterEqual(min(r - l, b - t), 44, name)
        # neighbours on a line at least 8px apart; 🗑 beside 🗄 on its row (2026-12-06, the user)
        acts = sorted(out["acts"], key=lambda x: (round(x[2]), x[1]))
        for (n1, l1, t1, r1, b1), (n2, l2, t2, r2, b2) in zip(acts, acts[1:]):
            if round(t1) == round(t2):
                self.assertGreaterEqual(l2 - r1, 8, (n1, n2))
        dele = next(x for x in out["acts"] if x[0] == "🗑 削除")
        arch = next(x for x in out["acts"] if x[0] == "🗄 アーカイブ")
        self.assertEqual(round(dele[2]), round(arch[2]))
        self.assertLess(dele[3], arch[1])                                # 12/18, the user's order: 🗑 at the left of 🗄 on the first row
        self.assertGreaterEqual(len(out["bar"]), 3)      # ‹ 前, 次 ›, the filter

    def test_the_log_not_saved_is_said(self):
        out = self.got("💾 refused")
        self.assertEqual(out["alerts"], ["ダウンロードに失敗しました: 404"])

    def test_mine_shared_with_others(self):
        out = self.got("📁 自分: mine shared with others")
        self.assertEqual(out["toggle"], "▶🧑‍🤝‍🧑 共有されたもの (4)")   # ▶ before the icon, as a folder (sidebar-11, 2026-12-16)              # mine (3) and v's (1)
        self.assertEqual(out["shfolders"], ["📁 自分が共有したもの (3)", "📁 v (1)"])          # mine first
        self.assertEqual(out["rows"], [[S0, "bob 共同作業", False, True],
                                       [S1, "bob 共同作業", True, True],     # the box co-worked stands out
                                       [S2, "全員 閲覧のみ", False, True]])
        self.assertEqual(out["hash"], f"#{S0}")

    def test_mine_in_the_shape_of_my_folders(self):
        for w in ("phone", "pc"):
            out = self.got(f"📁 自分: folders and a tree ({w})")
            self.assertEqual(out["top"], ["📁 自分が共有したもの (4)", "📁 v (1)"], w)
            self.assertEqual(out["mine"][:3], ["📁 自分が共有したもの (4)", "📁 仕事 (3)", S2], w)          # closed; 止めた・古い not there
            self.assertEqual(out["work"][:4], ["📁 自分が共有したもの (4)", "📂 仕事 (3)", "📁 下 (2)", S1], w)
            self.assertEqual(out["under"][:5], ["📁 自分が共有したもの (4)", "📂 仕事 (3)", "📂 下 (2)", "tree:n0000000000e1", S0], w)
            self.assertEqual(out["grips"], 0, w)                                            # to read, not to move
            self.assertTrue(out["inside"], w)

    def test_others_in_their_folders(self):
        out = self.got("📁 v: in v's folders")
        self.assertEqual(out["top"], ["📁 v (3)"])
        self.assertEqual(out["v"], ["📁 v (3)", "📁 研究 (2)", "📁 その他 (1)"])                # closed, その他 last
        self.assertEqual(out["work"], ["📁 v (3)", "📂 研究 (2)", "📁 下書き (1)", "tree:n00000000000d", "📁 その他 (1)"])
        self.assertEqual(out["under"], ["📁 v (3)", "📂 研究 (2)", "📂 下書き (1)", SH, "tree:n00000000000d", "📁 その他 (1)"])
        self.assertEqual(out["other"][-2:], ["📂 その他 (1)", "cccccccccc02"])

    def test_xlink_from_their_chat(self):
        out = self.got("xlink: ＋ in their chat")
        self.assertIn("＋ 接続", out["buttons"])
        self.assertTrue(out["band"])
        self.assertTrue(out["on"])
        self.assertEqual([(b["a"], b["owner"], b["b"]) for b in posted(out, "POST /sessions/xlink")], [(S2, "v", SH)])
        self.assertEqual(out["hash"], f"#{SH}")        # back in their chat

    def test_xlink_from_mine_picks_their_row(self):
        out = self.got("xlink: ＋ from mine, their row")
        # 共有されたもの stays as it was left, says how many are inside, and opens and closes while choosing
        self.assertEqual((out["shut"], out["folderShut"], out["folderShutAgain"], out["shutAgain"]), (True,) * 4)
        self.assertEqual((out["cue"], out["folderCue"]), ([True, True], [True, True]))
        self.assertTrue(out["shown"])
        self.assertTrue(out["on"])
        self.assertEqual([(b["a"], b["owner"], b["b"]) for b in posted(out, "POST /sessions/xlink")], [(S0, "v", SH)])
        self.assertFalse(out["band"])
        self.assertEqual(out["hash"], f"#{S0}")

    def test_every_row_is_chosen_or_says_why(self):
        for w in (1400, 420):
            out = self.got(f"choose: every row, {w}")
            wide = w == 1400
            self.assertEqual((out["chat"], out["chat2"]), (S2, S2) if wide else (None, None))    # wide: the chat stays beside the list
            self.assertTrue(out["list"])
            if wide:
                self.assertLess(out["listW"], 600)
                self.assertLessEqual(out["bandR"], out["listW"])                                  # not over the composer
            self.assertTrue(out["look"][ROOT_OPEN] and out["look"][ROOT_LOCKED])
            self.assertFalse(out["look"][S2])
            for sid, words in ((S2, "つなぐ元のチャット"), (ROOT_UP, "すでにつながっています"), (ROOT_ARCH, "アーカイブ中"),
                               ("cccccccccc02", "ほかの人のチャットは")):
                self.assertIn(words, out["said"][sid], (w, sid))
            self.assertTrue(out["still"])
            self.assertEqual(posted(out, "POST /sessions/ties"), [{"a": S2, "b": ROOT_LOCKED, "role": "peer", "duration_minutes": 180}])
            self.assertEqual((out["hash2"], out["chat3"], out["band2"]), (f"#{S2}", S2, False))

    def test_a_folded_list_opens_to_pick_in_and_folds_again(self):
        out = self.got("choose: wide, folded list")
        self.assertEqual(out["on"], [True, S2])
        self.assertEqual(out["off"], [False, S2, f"#{S2}"])

    def test_a_home_chat_is_tied_only_after_the_warning(self):
        out = self.got("home: ＋ asks first")
        self.assertEqual(out["on"], [False, False, True])          # never the Email box's
        self.assertEqual(len(out["asked"]), 2)
        for words in ("悪い指示", "解錠していない間も", "モードによらず", "許可のカードは出ません", "聞かずに読める物(作業フォルダの中など)", "後で替えたときも", "聞かずに読み書き", "同じ devbox のほかのチャットやプログラムも"):
            self.assertIn(words, out["asked"][0])
        self.assertNotIn("{more}", out["asked"][0])
        self.assertEqual([(b["home"], b["peer"], b["understood"], b["loose"], b["no_card"]) for b in posted(out, "POST /home-pc/tie")],
                         [(S0, S2, True, True, True)])

    def test_a_home_chat_is_tied_from_the_devbox_side_too(self):
        for at in ("chat", "row"):
            for w in (1400, 420):
                out, name = self.got(f"home: ＋ from the devbox, {at}, {w}"), (at, w)
                self.assertEqual(out["on"], [True, False, False], name)
                self.assertIn("画面なしのチャットだけ", out["screen"], name)
                self.assertIn("相手は1つまで", out["taken"], name)
                labels = {x["id"]: x["label"] for x in HOME}
                self.assertIn(f"自宅の PC のチャット「{labels[S0]}」と、「{labels[S2]}」の連携", out["asked"], name)
                self.assertIn("同じ devbox のほかのチャットやプログラムも", out["asked"], name)
                self.assertIn("聞かずに読める物(作業フォルダの中など)", out["asked"], name)
                self.assertNotRegex(out["asked"], r"\{\w+\}|相手の AI|この AI|このチャット", name)
                self.assertEqual(posted(out, "POST /home-pc/tie"), [{"home": S0, "peer": S2, "understood": True, "loose": True, "no_card": True}], name)
                self.assertEqual(posted(out, "POST /sessions/ties"), [], name)
                if at == "chat":
                    self.assertEqual(out["hash"], f"#{S2}", name)

    def test_a_devbox_chat_already_tied_to_a_home_one_says_so(self):
        out = self.got("home: ＋ from the devbox, already tied")
        self.assertFalse(out["on"])
        self.assertIn("相手は1つまで", out["said"])

    def test_a_home_chat_with_a_screen_says_why_not(self):
        out = self.got("home: one with a screen")
        self.assertEqual((out["add"], out["why"]), (False, "画面なしのチャットだけが連携できます"))

    def test_a_home_tie_is_cut_from_either_side(self):
        for name in ("home: ✂ from the home chat", "home: ✂ from the other"):
            out = self.got(name)
            self.assertEqual(len(out["rows"]), 1, name)
            self.assertNotIn("解錠中だけ", out["rows"][0])      # said of root's only
            self.assertEqual([(b["home"], b["peer"]) for b in posted(out, "POST /home-pc/untie")], [(S0, S2)], name)

    def test_a_session_shared_with_me_offers_only_the_log(self):
        out = self.got("shared with me: only 💾")
        # the two ways to take on the branch it leads, beside 💾 (in the bar before 2026-12-08)
        self.assertEqual(out["buttons"], ["💾 保存", "🤛 引き取る"])   # no ✍ 共同作業 by oneself (2026-12-08, the user)
        self.assertEqual(out["download"], f"aiza-{SH}.txt")
        self.assertEqual(len(posted(out, f"GET /shared/v/sessions/{SH}/download")), 1)

    def test_share_with_everyone_and_take_it_back(self):
        out = self.got("共有する and 解除")
        self.assertEqual(out["before"], ["まだ誰とも共有していません"])
        self.assertEqual(posted(out, SHARE), [{"username": "*", "mode": "write"}])   # 全員 + 共同作業 first (2026-12-08)
        self.assertEqual(out["rows"], ["全員 · 閲覧のみ"])
        self.assertTrue(out["colored"])
        self.assertEqual(posted(out, UNSHARE), [{"username": "*"}])
        self.assertEqual(out["after"], ["まだ誰とも共有していません"])

    def test_share_with_a_person_co_working(self):
        out = self.got("共有する: a person, co-working")
        self.assertTrue(out["writeOk"])
        self.assertEqual(posted(out, SHARE), [{"username": "bob", "mode": "write"}])
        self.assertEqual(out["rows"], ["bob · 共同作業"])

    def test_share_and_unshare_refused_are_said(self):
        out = self.got("共有する and 解除 refused")
        self.assertEqual(out["alerts"], ["共有に失敗しました: だめ", "共有を解除できませんでした: いや"])

    def test_linked_unlink_and_go_to_the_other(self):
        out = self.got("linked: → the other, ✂")
        self.assertTrue(any("s1 🔗 連携" in b for b in out["buttons"]), out["buttons"])
        self.assertIn("＋ 接続", out["buttons"])
        # つながり (2026-12-05): its 担当 branch first, then 連携 with the time left
        self.assertEqual(out["heads"], [])                               # no 担当 heading: its branch a link on the 連携 line
        self.assertIn("s1", out["asked"])
        self.assertFalse(out["afterDrop"])
        self.assertEqual(posted(out, "POST /sessions/ties-drop"), [{"a": S0, "b": S1, "role": "peer"}])   # ties_drop alone (段3), the row's role (2026-12-10)
        self.assertEqual(out["hash"], f"#{S0}")
        self.assertEqual(out["hash2"], f"#{S1}")
        self.assertFalse(out["paneOpen"])

    def test_linked_one_not_here_is_said(self):
        out = self.got("linked: → one not here")
        self.assertEqual(len(out["alerts"]), 1)
        self.assertIn("このチャットは見られません", out["alerts"][0])
        self.assertEqual(out["hash"], f"#{S0}")

    def test_ties_folded_at_first(self):
        out = self.got("👥 folded")
        self.assertEqual(out["top"], ["▸ 担当した枝 1", "▸ 接続 1", "＋ 接続"])
        self.assertFalse(out["listShown"])
        self.assertFalse(out["rowSeen"])
        self.assertLess(out["topH"], 110)                                 # its branch's line, then one line
        self.assertEqual(len(posted(out, "POST /sessions/ties")), 1)      # ＋ without opening
        self.assertTrue(out["listShown2"])
        self.assertTrue(out["toggle2"].startswith("▾"))
        self.assertEqual(out["kept"], "1")

    def test_add_a_peer_from_the_panel(self):
        out = self.got("linked: ＋ another")
        self.assertEqual(out["hash"], f"#{S0}")   # back in the chat once picked in the list
        self.assertEqual(out["labels"], ["自動で切るまで"])   # 🔗 連携 (the role's first button), then its time alone
        self.assertEqual(posted(out, "POST /sessions/ties"), [{"a": S0, "b": S2, "role": "peer", "duration_minutes": 180}])   # ties_set (段3)

    def test_a_tie_with_only_cut_has_the_scissors(self):
        out = self.got("つながり: ✂ alone")
        self.assertEqual(out["parts"], ["tie-row", "tie-cut"])
        self.assertGreaterEqual(out["cutH"], 44)
        self.assertIn("外し", out["asked"])
        self.assertEqual(posted(out, "POST /sessions/ties-drop"), [{"a": S2, "b": S1, "role": "helper"}])

    def test_a_link_and_a_helper_are_two_rows(self):
        out = self.got("つながり: 🔗 and 🐝 apart")
        self.assertEqual(sorted(out["rows"]), ["🐝 協力", "🔗 連携"])
        self.assertEqual(posted(out, "POST /sessions/ties-drop"), [{"a": S2, "b": S1, "role": "peer"}])

    def test_add_a_tie_by_picking_in_the_list(self):
        out = self.got("linked: ＋ from the list")
        # two ways, nothing else (2026-12-06, the user)
        self.assertEqual(out["acts"], ["🐝 協力チャットを作る", "📋 一覧から選ぶ"])
        self.assertEqual(out["fields"], 0)
        self.assertNotEqual(out["hash"], f"#{S0}")              # the chat stepped back to the list
        self.assertIn("「s0」とつなぐチャットをタップ", out["band"])
        self.assertTrue(out["off"] and out["on"])
        self.assertTrue(out["still"])                            # one already tied: not taken
        self.assertEqual(posted(out, "POST /sessions/ties"), [{"a": S0, "b": S2, "role": "peer", "duration_minutes": 180}])
        self.assertEqual((out["hash2"], out["band2"]), (f"#{S0}", False))

    def test_picking_in_the_list_ended_goes_back_to_the_chat(self):
        out = self.got("linked: ＋ from the list, 終わる")
        self.assertNotEqual(out["hash"], f"#{S0}")
        self.assertEqual((out["hash2"], out["band2"]), (f"#{S0}", False))
        self.assertEqual(posted(out, "POST /sessions/ties"), [])

    def test_the_lists_pen_is_the_chats(self):
        out = self.got("the list's pen is the chat's ✎")
        self.assertEqual(out["list"], out["chat"])
        self.assertIn("ties-add-btn:＋ 接続", out["list"])
        self.assertIn("share-open-btn:👥 共有…", out["list"])

    def test_held_branches_open_from_the_list_and_the_chat(self):
        out = self.got("担当した枝 from the list and the chat")
        self.assertTrue(out["closed"])                                  # closed at first, as 連携
        self.assertTrue(out["list"], out)                               # opened from the list's pen
        self.assertEqual(out["kept"], "1")
        # one open at a time (the user): 連携セッション was open, now shut
        self.assertTrue(out["tiesShut"])
        self.assertEqual(out["tiesKept"], "0")
        self.assertEqual(out["chat"], out["list"])                      # open in the chat too (kept on this device)
        # the branch (a link) on top; under it 担当した枝 and, at the right, 連携セッション ＋
        self.assertEqual([x.split(":", 1)[0] for x in out["top"]], ["DIV", "BUTTON", "SPAN"])
        self.assertEqual(out["top"][0], "DIV:🌳 子の仕事")
        self.assertTrue(out["top"][1].startswith("BUTTON:▸ 担当した枝 "), out["top"])
        self.assertRegex(out["top"][2], r"^SPAN:[▸▾] 接続 1＋ 接続$")
        self.assertTrue(out["branchIsLink"])
        self.assertGreater(out["tiesX"], out["heldX"])                  # 連携セッション at the right

    def test_the_pens_controls_in_sight_at_390(self):
        out = self.got("390: the ✎'s controls in sight")
        self.assertEqual(out["paneScroll"], 0)
        self.assertEqual([k for k, v in out["seen"].items() if not v], [])
        self.assertTrue(out["ties"])
        self.assertTrue(out["dlgIn"])                                    # 共有 in a Dialog (a Drawer at this width), in sight
        self.assertTrue(out["heights"])
        self.assertGreaterEqual(min(out["heights"]), 44)                 # 連携・担当した枝・its branch: as tall as the rest
        self.assertEqual(out["order"], ["share-caption", "share-add"])  # one line under the rule, then the controls
        self.assertEqual(out["caption"], "共有 — 一緒に作業する・見せる")
        self.assertLessEqual(len(out["caption"]), 30)                    # one short line; the whole on ⓘ
        self.assertGreater(out["noteTip"], 30)

    def test_the_lists_pen_does_what_the_chats_does(self):
        out = self.got("the list's pen: ＋, share and archive")
        self.assertEqual(posted(out, "POST /sessions/ties"), [{"a": S0, "b": S2, "role": "peer", "duration_minutes": 180}])
        self.assertEqual(posted(out, f"POST /sessions/{S0}/share"), [{"username": "*", "mode": "write"}])
        self.assertTrue(out["openAfterShare"])                             # the dialog drawn again, still open
        self.assertEqual(len(posted(out, f"POST /sessions/{S0}/archive")), 1)
        self.assertNotEqual(out["hash"], f"#{S0}")                         # the list's: no chat opened

    def test_folder_sharing(self):
        out = self.got("folder: shared with everyone, then a person co-working, taken back")
        self.assertTrue(out["shown"])
        self.assertEqual(out["title"], "共有 — 中のチャットとシェル全部(後から入る物も)")   # the session's 共有の欄, in the folder's pen
        self.assertEqual(out["before"], ["まだ誰とも共有していません"])
        self.assertEqual(out["everyone"], ["全員 · 閲覧のみ"])
        self.assertTrue(out["userShown"])
        self.assertTrue(out["writeOk"])
        self.assertEqual(out["both"], ["全員 · 閲覧のみ", "bob · 共同作業"])
        self.assertTrue(out["badge"])
        self.assertEqual(out["left"], ["bob · 共同作業"])
        self.assertEqual(out["reset"], [True, "read"])
        self.assertTrue(out["closed"])
        self.assertEqual([o["ops"] for o in posted(out, OPS)], [
            [{"op": "share", "id": "fa", "username": "*", "mode": "read"}],
            [{"op": "share", "id": "fa", "username": "bob", "mode": "write"}],
            [{"op": "unshare", "id": "fa", "username": "*"}]])
        fa = next(f for f in out["folders"]["folders"] if f["id"] == "fa")
        self.assertEqual((fa["shared_with"], fa["shared_read"]), (["bob"], []))

    def test_folder_share_with_no_name_sends_nothing_and_a_tap_elsewhere_closes(self):
        out = self.got("folder: a person's name empty, the backdrop")
        self.assertEqual(posted(out, OPS), [])
        self.assertTrue(out["closed"])


if __name__ == "__main__":
    unittest.main()
