"""探す (the deployment notes, 2026-11-29): the field kept at the top with the tabs, only
探す's results while it is open, and 名前 -- the tree's items, the sessions and
the folders the page has, by name -- beside 全文."""
import json
import re
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

from page_harness import T0, serve
from test_page_flow import CHROME
from test_page_tree import PROBE

F1, F2 = "f0000000001", "f0000000002"
FOLDERS = {"folders": [{"id": F1, "name": "仕事の棚"}, {"id": F2, "name": "古い仕事", "archived": True}], "assign": {}}
DONE = "n0000000000e1"
EXTRA = [{"id": DONE, "parent": None, "title": "済んだ仕事", "state": "done", "created_ts": T0}]
CHILD = "n00000000000b"   # 子の仕事 (page_harness)

OPEN_RAW = "document.querySelector('#work-views a[data-view=search]').click()"
OPEN = OPEN_RAW + "; document.getElementById('search-tab-name').click()"   # 探す opens on 状態; these are 名前's
TYPE = "const i = document.getElementById('search-input'); i.value = {v}; i.dispatchEvent(new Event('input', {{ bubbles: true }}))"
HITS = ("out.{k} = [...document.querySelectorAll('#name-results > .name-section')].flatMap((g) => ["
        "'# ' + g.querySelector('.fold-name').textContent + ' ' + g.querySelector('.fold-n').textContent,"
        "... [...g.querySelectorAll(':scope > .name-section-rows > .name-hit')].map((e) =>"
        " (e.classList.contains('closed') ? '- ' : '+ ') + e.querySelector('.name-main').firstChild.textContent + (e.querySelector('.path') ? ' @' + e.querySelector('.path').textContent : ''))])")
SHOWN = "(sel) => { const e = document.querySelector(sel); return !!e && !!e.offsetParent; }"

# every row's ⋯ (2026-12-03, the user): which kind, and the items of a folder's and a tree item's
MENUS = ("out.menus = [...document.querySelectorAll('#name-results .name-hit')].map((e) => (e.querySelector('.name-main').firstChild.textContent)"
         " + '=' + (e.querySelector(':scope > .row-more') ? 'list' : e.querySelector('.name-menu .tmore') ? 'tree' : 'none'));"
         " const f = [...document.querySelectorAll('#name-results .name-hit')].find((e) => e.dataset.folderId);"
         " if (f) f.querySelector(':scope > .row-more').click();"
         " out.folderItems = f ? [...f.querySelectorAll('.row-acts button span')].map((x) => x.textContent) : null; document.body.click();"
         " const tn = document.querySelector('#name-results .name-menu .tmore'); if (tn) tn.click()")
CASES = {
    # every result's ⋯ / ≡ opens on top of the results and the page, inside the screen (2026-12-17, the user)
    "a result's menu on top": [
        (OPEN, 300),
        (TYPE.format(v="'仕事'"), 300),
        # the worst place for it: the results in a stacking context of their own (a transform, a raised row) and a
        # layer over the whole page above everything -- only the browser's top layer stays above that
        ("const st = document.createElement('style'); st.textContent = '#name-results { transform: translateZ(0); } #name-results .name-hit { position: relative; z-index: 1; }';"
         " document.head.append(st); const c = document.createElement('div'); c.id = 'cover';"
         " c.style.cssText = 'position: fixed; inset: 0; z-index: 2147483647; pointer-events: auto'; document.body.append(c)", 100),
        ("out.menus = []; for (const b of document.querySelectorAll('#name-results .name-hit > .row-more')) {"
         " b.click(); const m = b.parentElement.querySelector(':scope > .row-acts'); if (m.hidden) { out.menus.push('none'); continue; }"
         " const r = m.getBoundingClientRect(), bs = [...m.querySelectorAll('button')].filter((x) => x.offsetParent); const hidden = bs.filter((x) => { const q = x.getBoundingClientRect(); if (q.bottom > r.bottom || q.top < r.top) return false; const e = document.elementFromPoint(q.left + q.width / 2, q.top + q.height / 2); return !(e && (e === x || x.contains(e))); }).length; out.menus.push([getComputedStyle(m).position, m.matches(':popover-open'), r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth, hidden]); document.body.click(); }; const t = document.querySelector('#name-results .name-menu .tmore'); out.tree = !!t; if (t) t.click()", 500),
        ("const m = document.querySelector('#name-results .tmenu'); if (!m) { if (out.tree) out.menus.push('none'); } else { const r = m.getBoundingClientRect(), bs = [...m.querySelectorAll('button')].filter((x) => x.offsetParent); const hidden = bs.filter((x) => { const q = x.getBoundingClientRect(); if (q.bottom > r.bottom || q.top < r.top) return false; const e = document.elementFromPoint(q.left + q.width / 2, q.top + q.height / 2); return !(e && (e === x || x.contains(e))); }).length; out.menus.push([getComputedStyle(m).position, m.matches(':popover-open'), r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth, hidden]); }", 100),
    ],
    "name: three kinds, open ones first": [
        (OPEN, 300),
        (f"const shown = {SHOWN}; out.open = {{ bar: shown('#search-input'), tree: shown('#sessions'), tabs: shown('.view-tabs'),"
         " searching: document.getElementById('view-list').classList.contains('searching'),"
         " mode: document.querySelector('.search-modes .on').dataset.mode, full: shown('#search-form button') }; "
         + TYPE.format(v="'仕事'"), 300),
        (HITS.format(k="work") + "; " + MENUS, 300),
        ("out.treeMenu = !!document.querySelector('#name-results .tmenu'); out.treeMenuItems = document.querySelectorAll('#name-results .tmenu > button').length; "
         + TYPE.format(v="'ED'"), 300),
        (HITS.format(k="ed") + "; out.edMenus = [...document.querySelectorAll('#name-results .name-hit')].map((e) => e.querySelector('.name-main').firstChild.textContent"
         " + '=' + (e.querySelector(':scope > .session-menu') ? (e.querySelector(':scope > .row-more').click(),"
         " [...e.querySelectorAll(':scope > .session-menu [data-act]')].map((x) => x.dataset.act).join('/'))"
         " : e.querySelector(':scope > .row-more') ? [...e.querySelectorAll('.row-acts button span')].map((x) => x.textContent).join('/') : 'none')); "
         + TYPE.format(v="'仕事 棚'"), 300),
        (HITS.format(k="two"), 100),
    ],
    "inverse prefixes and Unicode code-point order": [
        ("ui.names.folders = () => ["
         "{id:'f-astral', name:'amber𐀀', path:[]}, {id:'f-pua', name:'amber\\uE000', path:[]},"
         "{id:'f-path-z', name:'amber', path:['z suffix']}, {id:'f-path-a', name:'amber', path:['a suffix']},"
         "{id:'f-middle', name:'z amber', path:[]}, {id:'f-closed-middle', name:'z amber archived', archived:true, path:[]},"
         "{id:'f-closed-prefix', name:'amber archived', archived:true, path:[]}];"
         " ui.names.sessions = () => ["
         "{s:{id:'s-astral'}, label:'amber𐀀', archived:false}, {s:{id:'s-pua'}, label:'amber\\uE000', archived:false},"
         "{s:{id:'s-middle'}, label:'z amber', archived:false},"
         "{s:{id:'s-closed-middle'}, label:'z amber archived', archived:true},"
         "{s:{id:'s-closed-prefix'}, label:'amber archived', archived:true}];"
         " ui.trees.nameItems = () => ["
         "{id:'t-astral', title:'amber𐀀'}, {id:'t-pua', title:'amber\\uE000'}, {id:'t-middle', title:'z amber'},"
         "{id:'t-closed-middle', title:'z amber archived', done:true}, {id:'t-closed-prefix', title:'amber archived', done:true}];"
         " ui.names.rowMenu = () => null; ui.names.pickLook = () => {}; ui.names.pickTap = () => false; ui.trees.menuInto = () => {}; " + OPEN, 300),
        (TYPE.format(v="'amber'"), 250),
        ("const rows = [...document.querySelectorAll('#name-results .name-hit')];"
         " out.sections = [...document.querySelectorAll('#name-results .name-sec')].map(x => x.querySelector('.fold-name').textContent);"
         " out.sectionControls = [...document.querySelectorAll('#name-results .name-sec')].map(h => "
         "({tag:h.tagName, expanded:h.getAttribute('aria-expanded'), controls:!!document.getElementById(h.getAttribute('aria-controls'))}));"
         " out.folders = rows.filter(x => x.dataset.folderId).map(x => x.dataset.folderId);"
         " out.sessions = rows.filter(x => x.dataset.sessionId).map(x => x.dataset.sessionId);"
         " out.trees = rows.filter(x => x.dataset.node).map(x => x.dataset.node);", 100),
        ("ui.names.folders = () => [{id:'f-multi-middle', name:'z amber alpha'}, {id:'f-multi-prefix', name:'amber alpha z'}];"
         " ui.names.sessions = () => []; ui.trees.nameItems = () => []; " + TYPE.format(v="'amber z'"), 200),
        ("out.multiple = [...document.querySelectorAll('#name-results .name-hit')].map(x => x.dataset.folderId)", 100),
        ("ui.names.folders = () => []; ui.names.sessions = () => ["
         "{s:{id:'s-owner-z', owner:'zeta'}, label:'alpha', owner:'zeta', archived:false},"
         "{s:{id:'s-owner-a', owner:'alice'}, label:'alpine', owner:'alice', archived:false}];"
         " ui.trees.nameItems = () => []; " + TYPE.format(v="'al'"), 200),
        ("out.sharedOrigin = [...document.querySelectorAll('#name-results .name-hit[data-session-id]')].map(x => x.dataset.sessionId)", 100),
    ],
    "name and full: the last used is kept, the field stays when the hits scroll": [
        (OPEN, 300),
        ("document.querySelector('.search-modes [data-mode=full]').click()", 200),
        ("out.kept = localStorage.getItem('aiza-search-mode'); document.querySelector('#work-views a[data-view=tree]').click()", 300),
        ("out.closed = document.getElementById('search-bar').hidden; " + OPEN_RAW, 300),
        ("out.reopened = document.querySelector('.search-modes .on').dataset.mode;"
         " out.fullBtn = !!document.querySelector('#search-form button').offsetParent;"
         " document.querySelector('.search-modes [data-mode=name]').click(); " + TYPE.format(v="'仕事'"), 300),
        ("const r = document.getElementById('name-results'); for (let k = 0; k < 80; k++) { const d = document.createElement('div');"
         " d.className = 'name-hit'; d.textContent = 'x' + k; r.appendChild(d); }"
         " document.getElementById('view-list').scrollTop = 1500", 300),
        ("const v = document.getElementById('view-list'), i = document.getElementById('search-input');"
         " const r = i.getBoundingClientRect(), vr = v.getBoundingClientRect(); out.scrolled = v.scrollTop;"
         " const at = document.elementFromPoint(r.left + 10, r.top + r.height / 2); out.fieldOnTop = at === i && r.top >= vr.top && r.bottom < vr.top + 140", 100),
    ],
    "name sections fold, retain state, and remain operable": [
        (OPEN, 300), (TYPE.format(v="'s1'"), 300),
        ("const h = document.querySelector('#name-results .name-sec'); const p = document.getElementById(h.getAttribute('aria-controls'));"
         " out.initial = { button: h.tagName, expanded: h.getAttribute('aria-expanded'), controlled: p.hidden, count: h.querySelector('.fold-n').textContent };"
         " h.click(); out.closed = { expanded: h.getAttribute('aria-expanded'), hidden: p.hidden };", 100),
        (TYPE.format(v="'s1 '"), 250),
        ("document.querySelector('.search-modes [data-mode=full]').click();"
         " document.querySelector('.search-modes [data-mode=name]').click();", 250),
        ("const h = document.querySelector('#name-results .name-sec'); const p = document.getElementById(h.getAttribute('aria-controls'));"
         " out.afterRedraw = { expanded: h.getAttribute('aria-expanded'), hidden: p.hidden, count: h.querySelector('.fold-n').textContent };"
         " h.click(); const row = p.querySelector('.name-hit[data-session-id]');"
         " out.openAgain = { expanded: h.getAttribute('aria-expanded'), hidden: p.hidden, rowVisible: !!row.offsetParent, mainFlex: getComputedStyle(row.querySelector(':scope > .name-main')).flexGrow }; row.click();", 600),
        ("out.page = document.getElementById('view-chat').style.display", 100),
    ],
    "closing 探す brings the tree back where it was": [
        ("const v = document.getElementById('view-list'); const f = document.createElement('div'); f.style.height = '3000px'; v.appendChild(f); v.scrollTop = 400", 300),
        ("out.before = document.getElementById('view-list').scrollTop; " + OPEN, 300),
        ("out.during = document.getElementById('view-list').scrollTop; document.querySelector('#work-views a[data-view=search]').click(); "
         "document.querySelector('#work-views a[data-view=tree]').click()", 300),
        ("out.after = document.getElementById('view-list').scrollTop; out.tree = !!document.getElementById('sessions').offsetParent", 100),
    ],
    "a tree item found: to the tree, there": [
        (OPEN, 300), (TYPE.format(v="'子の仕事'"), 300),
        ("document.querySelector('#name-results .name-hit').click()", 600),
        (f"out.bar = document.getElementById('search-bar').hidden; const n = document.querySelector('.wtree .tnode[data-id=\"{CHILD}\"]');"
         " out.flash = !!n && n.classList.contains('search-flash'); const r = n && n.getBoundingClientRect();"
         " const vr = document.getElementById('view-list').getBoundingClientRect(); out.inSight = !!r && r.top >= vr.top && r.bottom <= vr.bottom;"
         " out.tab = document.querySelector('#tree-filter .view-tab.on').dataset.f", 100),
    ],
    "a finished tree found: the archive opened to it": [
        (OPEN, 300), (TYPE.format(v="'済んだ'"), 300),
        ("document.querySelector('#name-results .name-hit').click()", 900),
        (f"out.archive = !document.getElementById('archived-list').hidden;"
         f" out.inArchive = !!document.querySelector('#archived-list .tnode[data-id=\"{DONE}\"]')", 100),
    ],
    "a folder found: the list opened to it; an archived one in the archive": [
        (OPEN, 300), (TYPE.format(v="'棚'"), 300),
        ("document.querySelector('#name-results .name-hit').click()", 400),
        (f"out.row = !!document.querySelector('#sessions .folder-row[data-folder-id=\"{F1}\"].search-flash'); " + OPEN, 300),
        (TYPE.format(v="'古い'"), 300),
        ("document.querySelector('#name-results .name-hit').click()", 400),
        (f"out.archived = !!document.querySelector('#archived-list .folder-row[data-folder-id=\"{F2}\"].search-flash')", 100),
    ],
    "a session found: it opens": [
        (OPEN, 300), (TYPE.format(v="'s1'"), 300),
        ("document.querySelector('#name-results .name-hit').click()", 600),
        ("out.page = document.getElementById('view-chat').style.display", 100),
    ],
    # 2026-12-10, the user
    "choosing: a session found is chosen, not opened": [
        ("ui.names.chooseOne({ what: 'w', text: 't', can: () => true, done: (x) => { window.chosenId = x.id; } }); " + OPEN, 300),
        (TYPE.format(v="'s1'"), 300),
        ("out.look = document.querySelector('#name-results .name-hit[data-session-id]').classList.contains('choose-on');"
         " document.querySelector('#name-results .name-hit[data-session-id]').click()", 600),
        ("out.chosen = window.chosenId || null; out.page = document.getElementById('view-chat').style.display;"
         " out.band = !!ui.pick.active(); out.bar = document.getElementById('search-bar').hidden", 100),
    ],
}


def run_case(steps):
    js = "[" + ",".join(f"[() => {{ {s} }}, {w}]" for s, w in steps) + "]"
    srv = serve(PROBE.replace("__STEPS__", js), folders=FOLDERS, tree_extra=EXTRA)
    try:
        with tempfile.TemporaryDirectory() as prof:
            r = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={prof}",
                                f"--virtual-time-budget={6000 + sum(w for _, w in steps)}", "--window-size=420,900", "--dump-dom",
                                f"http://127.0.0.1:{srv.server_address[1]}/agents/"], capture_output=True, text=True, timeout=120)
    finally:
        srv.shutdown()
        srv.server_close()
    m = re.search(r'<pre id="probe-out">(.*?)</pre>', r.stdout, re.S)
    if not m:
        return {"unfinished": True}
    return json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">"))


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class NameSearchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(max_workers=4) as pool:
            cls.results = dict(zip(CASES, pool.map(run_case, CASES.values())))

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("missing", out, out)
        self.assertEqual(out.get("errors"), [], out)
        return out

    def test_three_kinds_open_ones_first(self):
        out = self.got("name: three kinds, open ones first")
        # 探す open: the field (名前 by default, no 検索 button), no tree and no 全部・あなたの番・止まっている tabs
        self.assertEqual(out["open"], {"bar": True, "tree": False, "tabs": False, "searching": True, "mode": "name", "full": False})
        # フォルダ → セッション → 木 (2026-12-03, the user); within each, as before
        self.assertEqual(out["work"][:3], ["# フォルダ (2)", "+ 📁 仕事の棚", "- 🗄 📁 古い仕事"])
        self.assertEqual(out["work"][3], "# 木の項目 (4)")
        self.assertEqual(out["work"][4:], ["+ [vさん] 共有の仕事", "+ 子の仕事 @親の仕事", "+ 親の仕事", "- ✓ 済んだ仕事"])
        # case does not matter; an archived session after the others, marked
        self.assertEqual(out["ed"][0], "# チャットとシェル (%d)" % (len(out["ed"]) - 1))
        self.assertIn("+ ended", out["ed"])
        self.assertIn("+ [vさん] shared", out["ed"])             # shared with this user
        self.assertEqual(out["ed"][-1], "- 🗄 archived")
        self.assertTrue(all(x.startswith("+") for x in out["ed"][1:-1]))
        # every word
        self.assertEqual(out["two"], ["# フォルダ (1)", "+ 📁 仕事の棚"])

    def test_forward_then_middle_matches_sort_by_display_code_points(self):
        out = self.got("inverse prefixes and Unicode code-point order")
        self.assertEqual(out["sections"], ["フォルダ", "チャットとシェル", "木の項目"])
        self.assertEqual(out["sectionControls"], [{"tag": "BUTTON", "expanded": "true", "controls": True}] * 3)
        self.assertEqual(out["folders"], ["f-path-a", "f-path-z", "f-pua", "f-astral",
                                          "f-middle", "f-closed-prefix", "f-closed-middle"])
        self.assertEqual(out["sessions"], ["s-pua", "s-astral", "s-middle", "s-closed-prefix", "s-closed-middle"])
        self.assertEqual(out["trees"], ["t-pua", "t-astral", "t-middle", "t-closed-prefix", "t-closed-middle"])
        # Every word still has to occur; only the first word decides prefix priority.
        self.assertEqual(out["multiple"], ["f-multi-prefix", "f-multi-middle"])
        # The name is the primary key; a lexically earlier sharing owner cannot reorder different names.
        self.assertEqual(out["sharedOrigin"], ["s-owner-z", "s-owner-a"])

    def test_a_results_menu_is_on_top_and_inside_the_screen(self):
        out = self.results["a result's menu on top"]
        self.assertEqual(out["errors"], [])
        self.assertTrue(out["menus"])
        for m in out["menus"]:
            self.assertEqual(m, ["fixed", True, True, 0], out["menus"])   # fixed, in the top layer, on the screen, nothing over it

    def test_every_row_has_the_menu_of_its_kind(self):
        out = self.got("name: three kinds, open ones first")
        kinds = dict(m.rsplit("=", 1) for m in out["menus"])
        self.assertEqual({k for k, v in kinds.items() if "📁" in k}, {k for k, v in kinds.items() if "📁" in k and v == "list"})
        self.assertEqual(kinds["親の仕事"], "tree")
        self.assertIn("[vさん] 共有の仕事", kinds)
        self.assertTrue(out["folderItems"])                          # the list's folder ⋯, its items
        self.assertTrue(out["treeMenu"])                             # the tree's ⋯ opens its menu
        self.assertGreater(out["treeMenuItems"], 2)
        ed = dict(m.rsplit("=", 1) for m in out["edMenus"])
        self.assertEqual(ed["[vさん] shared"], "none")                # another person's session: none, as in the list
        # a session's: the ✎ of the list and the chat (share.js drawSessionMenu), つながり through its 👥 ＋
        self.assertIn("ties-add-btn", ed["ended"].split("/"))
        self.assertIn("patrol-archive", ed["ended"].split("/"))
        archived = ed["🗄 archived"].split("/")
        self.assertLessEqual({"patrol-unarchive", "patrol-delete"}, set(archived))
        self.assertNotIn("patrol-archive", archived)

    def test_the_last_mode_is_kept_and_the_field_stays(self):
        out = self.got("name and full: the last used is kept, the field stays when the hits scroll")
        self.assertEqual(out["kept"], "full")
        self.assertTrue(out["closed"])                 # 木 (仕事's view) closes 探す
        self.assertEqual(out["reopened"], "full")      # opened again: the one last used
        self.assertTrue(out["fullBtn"])                # 全文 has its 検索 button
        self.assertGreater(out["scrolled"], 1000)
        self.assertTrue(out["fieldOnTop"], out)

    def test_name_sections_fold_and_retain_state(self):
        out = self.got("name sections fold, retain state, and remain operable")
        self.assertEqual(out["initial"], {"button": "BUTTON", "expanded": "true", "controlled": False, "count": "(1)"})
        self.assertEqual(out["closed"], {"expanded": "false", "hidden": True})
        self.assertEqual(out["afterRedraw"], {"expanded": "false", "hidden": True, "count": "(1)"})
        self.assertEqual(out["openAgain"], {"expanded": "true", "hidden": False, "rowVisible": True, "mainFlex": "1"})
        self.assertEqual(out["page"], "flex")

    def test_closing_brings_the_tree_back_where_it_was(self):
        out = self.got("closing 探す brings the tree back where it was")
        self.assertEqual(out["during"], 0)
        self.assertEqual(out["after"], out["before"])
        self.assertTrue(out["tree"])

    def test_a_tree_item_found(self):
        out = self.got("a tree item found: to the tree, there")
        self.assertEqual((out["bar"], out["flash"], out["inSight"], out["tab"]), (True, True, True, "all"), out)

    def test_a_finished_tree_found(self):
        out = self.got("a finished tree found: the archive opened to it")
        self.assertTrue(out["archive"])
        self.assertTrue(out["inArchive"])

    def test_a_folder_found(self):
        out = self.got("a folder found: the list opened to it; an archived one in the archive")
        self.assertTrue(out["row"])
        self.assertTrue(out["archived"])

    def test_a_session_found_opens(self):
        out = self.got("a session found: it opens")
        self.assertEqual(out["page"], "flex")


    def test_choosing_a_session_found(self):
        out = self.got("choosing: a session found is chosen, not opened")
        self.assertTrue(out["look"], out)
        self.assertTrue(out["chosen"], out)
        self.assertNotEqual(out["page"], "flex")
        self.assertEqual((out["band"], out["bar"]), (False, True), out)


if __name__ == "__main__":
    unittest.main()
