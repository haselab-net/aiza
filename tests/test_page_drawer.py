"""Stage 1: the list drawer preserves the current chat at phone and desktop widths."""

import unittest

from test_page_folder_icon_alignment import CHROME, FOLDERS, NODE, FolderPageDriver


FIRST = "aaaaaaaaaa00"
SECOND = "aaaaaaaaaa01"
DRAFT = "Unsent text belonging to the first chat"
HISTORY = [
    {"type": "user_message", "seq": seq, "ts": 1790000000, "text": f"History line {seq}"}
    for seq in range(1, 61)
]

PREPARE = r"""(() => {
  const drawer = window.drawerTest = {};
  drawer.id = id => document.getElementById(id);
  drawer.row = sid => document.querySelector('#view-list [data-session-id="' + sid + '"] a.label');
  drawer.streams = [];
  window.EventSource = class {
    constructor(url) {
      this.url = url;
      this.closed = false;
      drawer.streams.push(this);
    }
    close() { this.closed = true; }
  };
  drawer.point = node => {
    if (!node) throw new Error('Drawer control or chat row is absent');
    node.scrollIntoView({block: 'nearest', inline: 'nearest'});
    const rect = node.getBoundingClientRect();
    const x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
    if (!node.contains(document.elementFromPoint(x, y))) {
      throw new Error('Drawer control or chat row is not reachable: ' + node.outerHTML);
    }
    return [x, y];
  };
  drawer.until = async (condition, label) => {
    const deadline = performance.now() + 5000;
    while (!condition()) {
      if (performance.now() >= deadline) throw new Error(label);
      await new Promise(resolve => setTimeout(resolve, 25));
    }
  };
  drawer.state = () => {
    const bounds = id => {
      const node = drawer.id(id), rect = node.getBoundingClientRect();
      return {left: rect.left, right: rect.right, width: rect.width,
              onscreen: getComputedStyle(node).visibility === 'visible' &&
                        rect.right > 1 && rect.left < innerWidth - 1 && rect.height > 0};
    };
    const messages = drawer.id('messages');
    return {
      page: ui.get().page, width: innerWidth, list: bounds('list-drawer'), chat: bounds('view-chat'),
      opened: drawer.streams.map(stream => new URL(stream.url, location.href).pathname),
      closed: drawer.streams.map(stream => stream.closed),
      connected: !!drawer.stream && drawer.streams.at(-1) === drawer.stream && !drawer.stream.closed,
      receivedWhileOpen: !!messages.querySelector('[data-seq="61"]'),
      sameHistory: !!drawer.line && messages.querySelector('[data-seq="1"]') === drawer.line,
      sameComposer: !!drawer.composer && drawer.id('text') === drawer.composer,
      scroll: messages.scrollTop, draft: drawer.id('text').value
    };
  };
})()"""


@unittest.skipUnless(CHROME and NODE, "headless Chrome and node are needed")
class DrawerPageTest(FolderPageDriver, unittest.TestCase):
    def test_list_drawer_keeps_chat_until_a_different_chat_is_selected(self):
        for width in (390, 1280):
            with self.subTest(width=width):
                self.check_drawer(width)

    def check_drawer(self, width):
        phone = width == 390

        def click(expression):
            return {"touch" if phone else "mouse": [{"eval": f"drawerTest.point({expression})"}]}

        def wait_for(condition, label):
            return {"eval": f"drawerTest.until(() => {condition}, {label!r})", "keep": False}

        state = {"eval": "drawerTest.state()"}
        list_visible = "drawerTest.state().list.onscreen"
        list_settled = f"{list_visible} && Math.abs(drawerTest.state().list.left) <= 1"
        closed = wait_for(f"!{list_visible}", "list drawer did not close")
        open_drawer = click("drawerTest.id('back-btn')" if phone else "drawerTest.id('list-divider')")
        close_drawer = click("drawerTest.id('drawer-close')") if phone else {
            "mouse": [{"eval": "drawerTest.point(drawerTest.id('list-divider'))"}, [250, 300]]
        }
        choose_first = click(f"drawerTest.row('{FIRST}')")
        choose_second = click(f"drawerTest.row('{SECOND}')")
        wait_open = wait_for(list_settled, "list drawer did not settle in the viewport")
        first_loaded = wait_for(
            f"drawerTest.streams.some(s => s.url.includes('{FIRST}/events?'))",
            "first chat did not connect",
        )
        steps = [
            {"eval": PREPARE, "keep": False},
            wait_for(f"drawerTest.row('{FIRST}') && drawerTest.row('{SECOND}')", "chat rows did not render"),
            state, choose_first, first_loaded, closed if phone else wait_open,
            {"eval": f"""(() => {{
              const d = drawerTest, messages = d.id('messages');
              d.line = messages.querySelector('[data-seq="1"]');
              d.stream = d.streams.at(-1);
              d.composer = d.id('text');
              d.composer.value = {DRAFT!r};
              d.composer.dispatchEvent(new Event('input', {{bubbles: true}}));
              messages.scrollTop = 173;
              return {{view: d.state(), glyph: d.id('back-btn').textContent.trim()}};
            }})()"""},
        ]
        if phone:
            steps += [
                {"eval": """(() => {
                  const link = drawerTest.id('back-btn'), r = link.getBoundingClientRect();
                  const hit = (x, y) => link.contains(document.elementFromPoint(x, y));
                  if (getComputedStyle(link).fontSize !== '0px' || r.left !== 0 ||
                      Math.abs(r.top + r.height / 2 - innerHeight / 2) > 1 ||
                      !hit(24, innerHeight / 2) || hit(28, innerHeight / 2) ||
                      hit(3, 120) || hit(3, innerHeight - 120) || r.height !== 56 ||
                      hit(3, r.top - 1) || hit(24, r.bottom + 1) ||
                      !hit(3, r.top + 1) || !hit(24, r.bottom - 1))
                    throw new Error('Missing grip or incorrect mobile edge hit area');
                })()""", "keep": False},
                {"eval": """(() => {
                  drawerTest.captures = [];
                  document.addEventListener('gotpointercapture', e => {
                    if (e.target.matches('.drawer-grip'))
                      drawerTest.captures.push([e.target.parentElement.id, getComputedStyle(e.target).touchAction]);
                  }, true);
                })()""", "keep": False},
                # The finger leaves the grip. A short pull must settle back, not click.
                {"touch": [{"eval": f"[{x}, innerHeight / 2]"} for x in (22, 42, 65)]},
                {"wait": 350},
                {"eval": "(() => { if (drawerTest.state().list.onscreen) throw new Error('short drag opened list'); })()", "keep": False},
                {"touch": [{"eval": f"[{x}, innerHeight / 2]"} for x in (22, 60, 120, 180)]}, wait_open,
                {"touch": [{"eval": f"[innerWidth - {x}, innerHeight / 2]"} for x in (22, 60, 120, 180)]}, closed, {"wait": 400},
                {"eval": """(() => {
                  const c = drawerTest.captures;
                  if (c.length !== 3 || c.some(([id, action], i) =>
                      id !== (i < 2 ? 'back-btn' : 'drawer-close') || action !== 'none'))
                    throw new Error('Missing grip capture: ' + JSON.stringify(c));
                })()""", "keep": False},
                # over the messages: at (3, 120) is the edge of ‹ 前, which Chrome now and then takes for a press of it
                {"touch": [{"eval": """(() => {
                  const y = innerHeight / 2 - 100;
                  if (!document.elementFromPoint(3, y).closest('#messages')) throw new Error('not over the messages');
                  return [3, y];
                })()"""}]}, {"wait": 350},
                {"eval": "(() => { if (drawerTest.state().list.onscreen) throw new Error('edge opened list'); })()", "keep": False},
                {"touch": [{"eval": "[20, innerHeight / 2]"}]}, wait_open,
                {"eval": """(() => {
                  const button = drawerTest.id('drawer-close'), r = button.getBoundingClientRect();
                  const list = drawerTest.id('view-list');
                  if (getComputedStyle(list).scrollbarWidth === 'none' ||
                      Math.abs(list.getBoundingClientRect().right - innerWidth) > 1)
                    throw new Error('Scrollbar hidden or list narrower than the viewport');
                  const hit = (x, y) => button.contains(document.elementFromPoint(innerWidth - x, y));
                  const grip = (e, edge, inner) => {
                    const s = getComputedStyle(e, '::after'), strip = getComputedStyle(e, '::before');
                    return s[edge.toLowerCase()] === '0px' && s.width === '4.5px' && s.height === '56px' &&
                      s.borderTopWidth === '1px' && strip.boxShadow.includes(s.borderTopColor) &&
                      ['Top', 'Bottom'].every(side => s['border' + side + edge + 'Radius'] === '0px' &&
                        s['border' + side + inner + 'Radius'] === '3px');
                  };
                  if (Math.abs(r.right - innerWidth) > 1 || Math.abs(r.top + r.height / 2 - innerHeight / 2) > 1 ||
                      !hit(24, innerHeight / 2) || hit(28, innerHeight / 2) ||
                      hit(3, 120) || hit(3, innerHeight - 120) || r.height !== 56 ||
                      hit(3, r.top - 1) || hit(24, r.bottom + 1) ||
                      !hit(3, r.top + 1) || !hit(24, r.bottom - 1) ||
                      !grip(button, 'Right', 'Left') || !grip(drawerTest.id('back-btn'), 'Left', 'Right'))
                    throw new Error('Missing matching grip or incorrect right edge hit area');
                })()""", "keep": False},
                {"touch": [{"eval": "[innerWidth - 3, 120]"}]}, {"wait": 320},
                {"touch": [{"eval": "[innerWidth - 3, innerHeight - 120]"}]}, {"wait": 320},
                {"eval": "(() => { if (!drawerTest.state().list.onscreen) throw new Error('edge closed list'); })()", "keep": False},
                {"touch": [{"eval": "[innerWidth - 20, innerHeight / 2]"}]}, closed,
            ]
        else:
            steps += [
                {"mouse": [{"eval": "drawerTest.point(drawerTest.id('list-divider'))"}, [542, 300]]},
                {"eval": """(() => {
                  const d = drawerTest, v = d.state(), w = v.list.right;
                  if (d.id('drawer-close').getClientRects().length || d.id('back-btn').getClientRects().length || Math.abs(w - 540) > 3 ||
                      Math.abs(v.chat.left - w) > 1 || Number(localStorage.getItem('aiza-list-width')) !== w)
                    throw new Error('List resize failed ' + JSON.stringify(v));
                })()""", "keep": False},
                close_drawer, closed, state,
            ]
        steps += [
            open_drawer, wait_open,
            {"eval": """drawerTest.stream.onmessage({data: JSON.stringify({
              seq: 61, type: 'system', ts: Date.now() / 1000, text: 'Received while list is open'
            })})""", "keep": False},
            state,
            close_drawer, closed, state,
            open_drawer, wait_open, choose_first, closed if phone else wait_open, state,
            *([open_drawer, wait_open] if phone else []), choose_second,
            wait_for(
                f"drawerTest.streams.some(s => s.url.includes('{SECOND}/events?'))",
                "second chat did not connect",
            ),
            closed if phone else wait_open, state,
        ]
        out, requests = self.drive(
            width, steps, folders={**FOLDERS, "assign": {}},
            faults={
                f"GET /sessions/{sid}/events/page": [{
                    "every": True, "body": {"events": HISTORY, "has_more": False},
                }] for sid in (FIRST, SECOND)
            },
        )

        initial, start, *later = out
        self.assertEqual(initial["width"], width)
        self.assert_full_list(initial, width)
        self.assertEqual(initial["page"], "list")
        self.assertFalse(initial["chat"]["onscreen"])
        self.assertEqual(start["glyph"], "◧")
        before = start["view"]
        self.assertEqual(before["page"], "chat")
        self.assertGreater(before["scroll"], 0)
        self.assertTrue(before["sameHistory"])
        self.assertTrue(before["chat"]["onscreen"])
        if phone:
            self.assertFalse(before["list"]["onscreen"])
            opened, collapsed, reselected, switched = later
            self.assert_full_list(opened, width)
            self.assertEqual(opened["page"], "list")
        else:
            self.assert_two_columns(before, width)
            initially_collapsed, opened, collapsed, reselected, switched = later
            self.assert_retained(initially_collapsed, before)
            self.assert_two_columns(opened, width)
            self.assertEqual(opened["page"], "chat")
        for snapshot in (opened, collapsed, reselected):
            self.assert_retained(snapshot, before)
            self.assertTrue(snapshot["receivedWhileOpen"], snapshot)
        for snapshot in (collapsed, reselected, switched):
            self.assertEqual(snapshot["page"], "chat")
            self.assertTrue(snapshot["chat"]["onscreen"])
            if phone or snapshot is collapsed:
                self.assertFalse(snapshot["list"]["onscreen"])
            else:
                self.assert_two_columns(snapshot, width)

        self.assertFalse(switched["sameHistory"])
        self.assertFalse(switched["receivedWhileOpen"])
        self.assertEqual(switched["draft"], "")
        self.assertEqual(switched["closed"], [True, False])
        self.assertEqual([path.split("/")[-2] for path in switched["opened"]], [FIRST, SECOND])
        histories = [
            url.split("/")[2] for method, url, _ in requests
            if method == "GET" and "/events/page?" in url
        ]
        self.assertEqual(histories, [FIRST, SECOND])

    def test_start_and_reload_restore_the_last_accessible_chat(self):
        def act(js):
            return {"eval": js, "keep": False}

        def reload_at(path):
            return [act(f"history.replaceState(null, '', {path!r}); setTimeout(() => location.reload(), 0)"),
                    {"wait": 850}, state]

        state = {"eval": "[window.__aizaSession(),location.hash,window.__aizaPageErrors]"}
        listing = {"eval": "[window.__aizaSession(),location.hash,document.getElementById('list-drawer').inert,window.__aizaPageErrors]"}
        steps = [
            act(PREPARE), act(f"drawerTest.until(() => drawerTest.row('{FIRST}'), 'no session')"),
            act(f"drawerTest.row('{FIRST}').click()"), {"wait": 400},
            act("document.getElementById('back-btn').click()"), {"wait": 400},
            act("setTimeout(() => location.reload(), 0)"), {"wait": 850}, state,
            {"nav": True}, {"wait": 850}, listing,
            act("document.getElementById('drawer-close').click()"), {"wait": 450}, listing,
            {"nav": True}, {"wait": 850}, listing,
            *reload_at('/work#' + SECOND),   # direct link wins
            {"nav": True}, {"wait": 850}, state,  # ordinary launch
            *reload_at('/work#cccccccccc01'),  # accessible share
            *reload_at('/work'),
            act("localStorage.setItem('aiza-last-chat::u', JSON.stringify({id:'aaaaaaaaaa00',owner:'v'}))"),
            *reload_at('/work'),   # no matching share: never open the local namesake
            act("localStorage.setItem('aiza-last-chat::u', JSON.stringify({id:'bbbbbbbbbbbb',owner:null}))"),
            *reload_at('/work'),   # deleted
            act("localStorage.removeItem('aiza-last-chat::u'); localStorage.setItem('aiza-last-chat::other', JSON.stringify({id:'aaaaaaaaaa00',owner:null}))"),
            *reload_at('/work'),  # another account in this browser
            act("localStorage.setItem('aiza-last-chat::u', 'bad json')"),
            *reload_at('/work'),
        ]
        out, requests = self.drive(390, steps, folders={**FOLDERS, "assign": {}})
        self.assertEqual(out[:4], [[FIRST, '', []], [FIRST, '', False, []],
                                  [FIRST, '#' + FIRST, True, []], [FIRST, '#' + FIRST, True, []]])
        self.assertEqual(out[4:], [[sid, '#' + sid if sid else '', []] for sid in
                               (SECOND, SECOND, 'cccccccccc01', 'cccccccccc01', None, None, None, None)])
        self.assertFalse(any(m == "POST" and p.endswith(("/messages", "/resume")) for m, p, _ in requests))

    def test_a_tab_beside_the_chat_comes_back_with_it(self):
        """A wide window, 設定 (or 利用) in the left pane: a reload keeps both (2026-12-24)."""
        def act(js):
            return {"eval": js, "keep": False}

        state = {"eval": """(() => [window.__aizaSession(), location.pathname, ui.get().tab, ui.get().view,
          getComputedStyle(document.getElementById('view-auth')).display !== 'none',
          getComputedStyle(document.getElementById('view-chat')).display !== 'none', window.__aizaPageErrors])()"""}
        reload_page = [act("setTimeout(() => location.reload(), 0)"), {"wait": 950}, state]
        steps = [
            act(PREPARE), act(f"drawerTest.until(() => drawerTest.row('{FIRST}'), 'no session')"),
            act(f"drawerTest.row('{FIRST}').click()"), {"wait": 400},
            act("document.querySelector('#tabs [data-tab=settings]').click()"), {"wait": 300}, state, *reload_page, *reload_page,
            act("ui.tabs.show('work', 'usage')"), {"wait": 300}, state, *reload_page,
            # the tab alone, no chat beside it: nothing is opened
            act("history.replaceState(null, '', '/settings'); setTimeout(() => location.reload(), 0)"), {"wait": 950}, state,
        ]
        out, requests = self.drive(1280, steps, folders={**FOLDERS, "assign": {}})
        settings, usage = [FIRST, "/settings", "settings", None, True, True, []], [FIRST, "/work/usage", "work", "usage", False, True, []]
        self.assertEqual(out[:3], [settings] * 3)
        self.assertEqual(out[3:5], [usage] * 2)
        self.assertEqual(out[5], [None, "/settings", "settings", None, True, False, []])
        self.assertFalse(any(m == "POST" and p.endswith(("/messages", "/resume")) for m, p, _ in requests))

    def test_desktop_drag_and_click_restore_after_reload(self):
        point = {"eval": "(() => {const r=document.getElementById('list-divider').getBoundingClientRect();return [r.x+r.width/2,300]})()"}
        state = {"eval": """(() => {
          const list = document.getElementById('list-drawer'), grip = document.getElementById('list-divider');
          return [list.inert, Math.round(list.getBoundingClientRect().width), grip.offsetLeft,
                  getComputedStyle(document.getElementById('back-btn')).display, window.__aizaPageErrors];
        })()"""}
        reload_page = [{"eval": "setTimeout(() => location.reload(), 0)", "keep": False}, {"wait": 950}]
        steps = [
            {"eval": PREPARE, "keep": False},
            {"eval": f"drawerTest.until(() => drawerTest.row('{FIRST}'), 'no row')", "keep": False},
            {"eval": f"drawerTest.row('{FIRST}').click()", "keep": False}, {"wait": 400},
            {"mouse": [point, [522, 300]]}, state,
            {"mouse": [point, [240, 300]]}, state, *reload_page, state,
            {"mouse": [point]}, state, {"mouse": [point, [220, 300]]},
            {"mouse": [point, [455, 300]]}, state, *reload_page, state,
        ]
        out, _ = self.drive(1280, steps, folders={**FOLDERS, "assign": {}})
        for row, hidden, width in zip(out, [False, True, True, False, False, False], [520]*4 + [450]*2, strict=True):
            self.assertEqual(row[0], hidden, out)
            self.assertAlmostEqual(row[1], width, delta=2)
            self.assertEqual(row[2], 0 if hidden else row[1]-3)
            self.assertEqual(row[3:], ["none", []])

    def test_slow_chat_link_keeps_the_list_width(self):
        def act(js):
            return {"eval": js, "keep": False}

        steps = [
            act(PREPARE),
            act(f"drawerTest.until(() => drawerTest.row('{FIRST}'), 'first row missing')"),
            act(f"drawerTest.row('{FIRST}').click()"),
            act("drawerTest.until(() => drawerTest.streams.length === 1, 'no stream')"),
            act("""(() => {
              const d = drawerTest, original = window.fetch;
              d.width = d.state().list.width;
              d.link = sid => {
                const a = ui.jumpLink(ui.sessionHref({id:sid}), 'chat');
                d.id('view-list').append(a); a.click(); a.remove();
              };
              d.hold = part => {
                const gate = new Promise(resolve => d.release = resolve);
                window.fetch = async (input, ...args) => {
                  if (String(input).includes(part)) await gate;
                  return original(input, ...args);
                };
              };
              d.hold('/sessions');
            })()"""),
            act(f"drawerTest.link('{SECOND}')"), {"wait": 200},
            {"eval": """(() => {
              const d = drawerTest, r = d.id('chat-loading')?.getBoundingClientRect();
              return [d.width, d.state().list.width, r?.left, r?.right, d.state().chat.onscreen];
            })()"""},
            act(f"drawerTest.release(); drawerTest.hold('/{SECOND}/events/page')"),
            act(f"drawerTest.until(() => window.__aizaSession() === '{SECOND}', 'chat missing')"),
            {"eval": "[drawerTest.state().list.width, document.querySelector('#messages .chat-loading')?.offsetHeight > 0]"},
            act("drawerTest.release()"),
            act("drawerTest.until(() => drawerTest.streams.length === 2, 'history missing')"),
            act(f"drawerTest.hold('/sessions'); drawerTest.link('{FIRST}')"), {"wait": 150},
            act(f"drawerTest.row('{SECOND}').click(); drawerTest.release()"), {"wait": 400},
            {"eval": "[window.__aizaSession(), drawerTest.state().list.width, !!document.querySelector('.chat-loading'), window.__aizaPageErrors]"},
        ]
        steps += [
            act("drawerTest.alerts = []; window.alert = msg => drawerTest.alerts.push(msg); drawerTest.link('bbbbbbbbbbbb')"),
            act("drawerTest.until(() => !location.hash && !drawerTest.id('chat-loading'), 'missing chat left a placeholder')"),
            {"eval": "[drawerTest.state().list.width, drawerTest.alerts, window.__aizaPageErrors]"},
        ]
        out, _ = self.drive(1280, steps, folders={**FOLDERS, "assign": {}})
        width = out[0][0]
        self.assertLess(width, 1280)
        self.assertEqual(out[:3], [[width, width, width, 1280, False], [width, True], [SECOND, width, False, []]])
        self.assertEqual(out[3][0], 1280)
        self.assertEqual(len(out[3][1]), 1)  # inaccessible chat
        self.assertEqual(out[3][2], [])

    def test_back_keeps_the_chat_and_a_hash_replaces_it(self):
        for width in (390, 1280):
            with self.subTest(width=width):
                def action(js):
                    return {"eval": js, "keep": False}

                state = {"eval": "[window.__aizaSession(), location.hash, drawerTest.id('text').value,"
                                 "drawerTest.streams.length, drawerTest.id('list-drawer').inert, window.__aizaPageErrors]"}
                steps = [
                    action(PREPARE),
                    action(f"drawerTest.until(() => drawerTest.row('{FIRST}'), 'first row missing')"),
                    action(f"drawerTest.row('{FIRST}').click()"),
                    action("drawerTest.until(() => drawerTest.streams.length === 1, 'no stream')"),
                    action("drawerTest.id('text').value = 'draft'"), {"wait": 310}, state,
                ]
                if width == 390:
                    steps += [action("drawerTest.id('back-btn').click()"), {"wait": 310}, state,
                              action("history.back()"), {"wait": 350}, state,
                              action("drawerTest.id('back-btn').click()"), {"wait": 310}]
                steps += [action(f"location.hash = '#{SECOND}'"),
                          action("drawerTest.until(() => drawerTest.streams.length === 2, 'second chat missing')"),
                          {"wait": 350}, state, action("history.back()"), {"wait": 350}, state,
                          action("history.forward()"), {"wait": 350}, state]
                out, log = self.drive(width, steps, folders={**FOLDERS, "assign": {}})
                views = [body["visible"] for method, path, body in log if path == f"/sessions/{FIRST}/watching"]
                self.assertEqual(views[:4], [True, False, True, False] if width == 390 else [True])
                initial = [FIRST, "#" + FIRST, "draft", 1, width == 390, []]
                self.assertEqual(out[0], initial)
                if width == 390:
                    self.assertEqual(out[1], [FIRST, "", "draft", 1, False, []])
                    self.assertEqual(out[2], initial)
                second = [SECOND, "#" + SECOND, "", 2, width == 390, []]
                self.assertEqual(out[-3:], [second, [SECOND, "", "", 2, False, []], second])

    def assert_full_list(self, view, width):
        self.assertTrue(view["list"]["onscreen"])
        self.assertAlmostEqual(view["list"]["left"], 0, delta=1)
        self.assertAlmostEqual(view["list"]["right"], width, delta=1)

    def assert_two_columns(self, view, width):
        left, right = view["list"], view["chat"]
        self.assertTrue(left["onscreen"] and right["onscreen"], view)
        self.assertLess(left["left"], right["left"])
        self.assertLessEqual(left["right"], right["left"] + 1)
        self.assertAlmostEqual(right["right"], width, delta=1)

    def assert_retained(self, snapshot, before):
        self.assertTrue(snapshot["sameHistory"] and snapshot["sameComposer"], snapshot)
        self.assertTrue(snapshot["connected"], snapshot)
        self.assertEqual(snapshot["opened"], before["opened"])
        self.assertEqual(snapshot["draft"], DRAFT)
        self.assertEqual(snapshot["scroll"], before["scroll"])
