"""The viewer's page with only what the owner's backend tells of a shared chat (aiza-backend viewer_row): the shared
list, its folders and order, the home, the opened chat and its ⋯ are as with the whole row. In headless Chrome.

    python3 -m unittest test_page_viewer_row -v
"""
import unittest

import test_page_share as S
from page_harness import sessions
from test_page_flow import CHROME
from test_shared_search import B

IDS = [f"cccccccccc0{i}" for i in range(1, 7)]
OWNERS_ONLY = dict(shared_with=["u", "carol"], shared_read=["dave"], shared_ts={"u": 1}, desk="n1", group=None, tmux_name="t",
                   claude_cwd="/home/v/sandhome/w", record=1, sort_ts=1, resumed_from="x", spawned_by={"id": "x", "label": "SECRET"},
                   link={"id": "l", "partner": "x", "partner_label": "SECRET", "members": [{"id": "x", "label": "SECRET"}]})


def rows():
    """[(row, mode)]: each kind, read and co-worked, running, ended, waiting, archived."""
    base = {k: v for k, v in sessions({"rev": 0})[0].items() if k != "link"}
    kinds = [
        ("read", dict(preset="claude-tui", tmux_location="container", alive=True, waiting=True, share_folder=["研究"])),
        ("write", dict(preset="claude-chat", tmux_location="container", chat=True, alive=False, stopped=True, claude_session_id="c1",
                       share_folder=["研究", "下書き"], issue="o/r#1", auto=True, fork_ok=True, partner_permit=True)),
        ("write", dict(preset="shell", tmux_location="container", alive=False, stopped=True, claude_session_id="c2",
                       partner_permit=True, task={"state": "you"})),
        ("write", dict(preset="mail-tui", tmux_location="host", chat=True, alive=True, mail=True, locked_kind="email", send_only=True)),
        ("write", dict(preset="codex-chat", tmux_location="container", chat=True, alive=False, stopped=True, codex_resume_id="t1")),
        ("read", dict(preset="host-shell", tmux_location="host", launch="claude", alive=False, stopped=True, archived=True)),
    ]
    return [(dict(base, **OWNERS_ONLY, id=sid, label=f"chat{i}", share_mode=mode, created_ts=1000 + i, cwd="/home/v/sandhome/w", **kw), mode)
            for i, (sid, (mode, kw)) in enumerate(zip(IDS, kinds))]


def case(filtered):
    shown = [dict(B.viewer_row(r, m) if filtered else r, owner="v") for r, m in rows()]
    look = "const look = (e) => e ? e.innerHTML.replace(/share-people-\\w+|radix-\\w+/g, '') : null;"
    steps = [("document.getElementById('shared-toggle-btn').click()", 300),
             ("document.querySelector('#shared-list .shared-folder').click()", 300)]
    steps += [("[...document.querySelectorAll('#shared-list .shared-mine-folder:not([data-open])')].forEach((b) => b.click())", 300)] * 2
    steps += [(look + " window.__look = look; out.list = look(document.getElementById('shared-list')); "
               " out.order = [...document.querySelectorAll('#shared-list [data-session-id]')].map((e) => e.dataset.sessionId); out.chats = {}", 100)]
    steps += [("document.querySelector('#work-views a[data-view=search]').click()", 800),
              ("out.home = [__look(document.getElementById('state-results')), document.getElementById('todo-badge').textContent]", 100)]
    for sid in IDS[:5]:
        steps += [(f"window.aizaExt.app.openSessionById('{sid}')", 700),
                  (f"out.chats['{sid}'] = [__look(document.getElementById('chat-header')), [...document.querySelectorAll('textarea')].map((x) => x.id + x.disabled + x.placeholder),"
                   " [...document.querySelectorAll('button')].filter((b) => b.getClientRects().length).map((b) => b.id + ':' + b.textContent.trim() + ':' + b.disabled + ':' + b.className),"
                   " [...document.querySelectorAll('.dot')].map((d) => d.className + ':' + d.title)]", 50)]
    return S.run_case({"gets": {"/shared-with-me": {"sessions": shown, "tree_folders": {}},
                                **{f"/shared/v/sessions/{x}/events/page": {"events": [], "has_more": False} for x in IDS}}}, steps)


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageViewerRowTest(unittest.TestCase):
    maxDiff = 3000

    def test_the_viewers_page_is_the_same_with_what_is_told(self):
        whole, told = case(False), case(True)
        for out in (whole, told):
            self.assertEqual([(k, out[k]) for k in ("unfinished", "thrown", "missing") if k in out] + out["errors"] + out["alerts"], [])
        self.assertEqual(sorted(told["order"]), IDS)       # all of them are there
        self.assertEqual(told["order"], whole["order"])
        self.assertEqual(told["list"], whole["list"])
        self.assertEqual(told["home"], whole["home"])
        self.assertEqual(told["chats"], whole["chats"])
        self.assertIn("chat2", told["home"][0])                        # the co-worked one whose turn it is
        self.assertNotIn("SECRET", told["list"])


if __name__ == "__main__":
    unittest.main()
