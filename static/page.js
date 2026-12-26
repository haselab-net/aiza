// The page's state and the pieces every other script leans on (aiza):
// which page is shown (ui, showPage, checkPage), what kind a session is
// (sessionKind), the new-session form's table (FORM_PRESETS), Preact + htm
// (html, PH).
//
// The first of the page's own scripts (the deployment notes): one
// global scope with tree.js and app.js, loaded before them. What runs here
// at load may use only this file and the vendored libraries; the functions
// use the later files' names when they are called. The indentation is
// app.js's, where this came from (2026-11-24).
"use strict";

  const viewList = document.getElementById("view-list");
  const viewChat = document.getElementById("view-chat");
  const viewAuth = document.getElementById("view-auth");
  const topHeaderEl = document.getElementById("top-header");

  // Scrolling while a row is dragged near the list's top or bottom edge (2026-12-08, the user). The edge is the part of the scroller one can see:
  // below the top bar and the tabs (and any sticky row stuck at its top, as 仕事's tabs' row),
  // above the bottom of the screen (the phone's keyboard too). Within max(60px, 15% of that
  // height) of an edge it scrolls, the faster the nearer (past the edge: the fastest), every
  // frame while the pointer stays there. dragEdgeScroll(scroller, onScroll) -> {move(y), stop()}.
  function dragEdgeBox(scroller) {
    const doc = scroller === document.scrollingElement || scroller === document.body || scroller === document.documentElement;
    const r = doc ? { top: 0, bottom: innerHeight } : scroller.getBoundingClientRect();
    let top = r.top, bottom = r.bottom;
    if (topHeaderEl && topHeaderEl.offsetParent !== null) {
      const h = topHeaderEl.getBoundingClientRect();
      if (h.bottom > top && h.top <= top + 1) top = h.bottom;
    }
    for (const el of doc ? [] : scroller.children) {
      if (getComputedStyle(el).position !== "sticky") continue;
      const b = el.getBoundingClientRect();
      if (b.height && b.top <= top + 1 && b.bottom > top) top = Math.max(top, b.bottom);
    }
    const vv = window.visualViewport;
    if (vv) bottom = Math.min(bottom, vv.offsetTop + vv.height);
    return { top, bottom };
  }
  function dragEdgeScroll(scroller, onScroll) {
    let y = null, raf = 0;
    const step = () => {
      raf = 0;
      if (y === null) return;
      const { top, bottom } = dragEdgeBox(scroller);
      const edge = Math.max(60, 0.15 * (bottom - top));
      const depth = y < top + edge ? -Math.min(1, (top + edge - y) / edge)
                  : y > bottom - edge ? Math.min(1, (y - (bottom - edge)) / edge) : 0;
      if (!depth) return;
      const before = scroller.scrollTop;
      scroller.scrollTop += Math.sign(depth) * (2 + 30 * depth * depth);
      if (scroller.scrollTop !== before && onScroll) onScroll();
      raf = requestAnimationFrame(step);
    };
    return {
      move(clientY) { y = clientY; if (!raf) raf = requestAnimationFrame(step); },
      stop() { y = null; if (raf) cancelAnimationFrame(raf); raf = 0; },
    };
  }

  // The page shown (the deployment notes, 2026-11-23, after the settings
  // page stayed on screen with the machine menu saying this host): "list" |
  // "chat" | "auth". Changed only by showPage(), which also sets the header
  // and the machine menu from it; read it here, never from the elements'
  // style. checkPage() then looks at the screen itself and reports what
  // does not agree (console, window.__aizaPageErrors for the tests, and
  // once per kind to the backend's log).
  // The page's state in one place (the deployment notes; agreed with the
  // tree's Preact work 2026-11-23): ui.get(), ui.set(patch) and
  // ui.subscribe(fn(state, prev)). No signals library: if one comes later,
  // makeStore is what it replaces.
  //   page  "list" | "chat" | "auth"   (showPage)
  //   todo  null (closed) | { view: "list"|"tree",
  //         mode: "tree"|"people"|"week"|"usage", chain: node id | null }
  //         (showTodoView / hideTodoView / setTodo)
  //   overlay null |
  //         "ext:<name>" (an extension's view over the page, app.overlay)
  function makeStore(init) {
    let state = init;
    const subs = new Set();
    return {
      get: () => state,
      set(patch) {
        const prev = state;
        state = { ...state, ...patch };
        for (const f of [...subs]) f(state, prev);
      },
      subscribe(f) { subs.add(f); return () => subs.delete(f); },
    };
  }
  // ---- The tabs (the deployment notes, 2026-11-25, the user's design) ---------
  // The page's top: 仕事 (/work, with its views /work/ball|week|usage), the
  // extensions' tabs (aizaExt tabs: 新着 /inbox) and 設定 (/settings). A tab
  // is a root: switching tabs replaces the URL and adds no history entry, so
  // Back never goes from one tab to another (the user). What is over a tab (a session,
  // a panel) is pushed, and Back closes it back to that tab.
  //   tab   "work" | "settings" | an extension's tab id ("inbox")
  //   view  仕事's view: "tree" (the session list) | "ball" | "week" | "usage"
  //         (the to-do page, the deployment notes), null on the other tabs
  // A path of this page without a demo seat's base (the deployment notes); as it is on a deployment.
  function localPath(p) { return window.aizaBase && p.startsWith(window.aizaBase + "/") ? p.slice(window.aizaBase.length) : p; }
  // 全部 ("tree") and あなたの番 ("ball") both show the session list (the second filtered).
  const isListView = (v) => v === "tree" || v === "ball";
  const WORK_PATHS = { tree: "/work", ball: "/work/ball", week: "/work/week", usage: "/work/usage", search: "/work/search" };
  function tabFromPath(path) {
    let p = String(path || "");
    p = localPath(p);
    p = p.replace(/\/+$/, "") || "/";
    if (p === "/settings") return { tab: "settings", view: null };
    const m = /^\/work(?:\/(ball|week|usage|search))?$/.exec(p);
    if (m) return { tab: "work", view: m[1] === "week" ? "usage" : m[1] || "tree" };
    // An extension's tab (aizaExt tabs): known once the extensions are
    // loaded, so kept by its path until then (startTabs, app.js).
    if (/^\/[a-z]+$/.test(p) && p !== "/agents" && p !== "/todo") return { tab: p.slice(1), view: null, ext: true };
    if (p === "/todo") return { tab: "work", view: "ball" };
    return { tab: "work", view: "tree" };   // /agents/ (the old address) and anything else
  }
  function tabPath(tab, view) {
    const b = window.aizaBase;
    if (tab === "work") return b + (WORK_PATHS[view] || WORK_PATHS.tree);
    if (tab === "settings") return b + "/settings";
    const x = window.aizaExt.tab(tab);
    return b + (x ? x.path : "/" + tab);
  }
  // Where the page opened. The old addresses become the new ones at once:
  // /agents/ -> /work, /agents/#auth -> /settings; a session's /agents/#<id>
  // (a notification's, a shared link) keeps its #<id>: /work#<id>.
  const START_TAB = (() => {
    let at = tabFromPath(location.pathname);
    if (location.hash === "#auth") at = { tab: "settings", view: null };
    const hash = location.hash === "#auth" ? "" : location.hash;
    const url = tabPath(at.tab, at.view) + location.search + hash;
    if (location.pathname + location.search + location.hash !== url) history.replaceState(null, "", url);
    return at;
  })();
  const ui = makeStore({ page: "list", todo: null, overlay: null, tab: START_TAB.tab, view: START_TAB.view });
  ui.localPath = localPath;   // for the other scripts (todo.js's links)
  const pageNow = () => ui.get().page;
  // A late answer must not write into what the user has since moved to
  // (the deployment notes, 2026-11-24): take a ticket before the first
  // await, and after each await write only while ticket() still holds.
  //   ui.ticket()              the page, the machine and the session
  //   ui.ticket("session", …)  only those of: "page" (showPage to another
  //                            page), "machine" (another machine looked at),
  //                            "session" (a session opened or closed, even
  //                            the same one again)
  //   ui.ticket("search")      any other name: the newest ticket of that name
  //                            wins (an earlier one no longer holds)
  // What a dropped answer carried that the user made (typed text, an
  // attached file's path) is not dropped with it: see unsentFor (app.js).
  const moves = { page: 0, machine: 0, session: 0 };
  ui.moved = (kind) => { moves[kind] = (moves[kind] || 0) + 1; };
  ui.ticket = (...kinds) => {
    if (!kinds.length) kinds = ["page", "machine", "session"];
    for (const k of kinds) if (!(k in { page: 1, machine: 1, session: 1 })) ui.moved(k);
    const at = kinds.map((k) => moves[k] || 0);
    return () => kinds.every((k, i) => (moves[k] || 0) === at[i]);
  };
  // The list kept out of sight on a reload on #<session> (i18n-pick.js) is shown: when the chat or
  // 設定 shows, when the page decides on something else (app.js applyHash), or after 8 s whatever.
  ui.revealPage = () => document.documentElement.classList.remove("opening-session");
  setTimeout(ui.revealPage, 8000);
  // One persistent list and one connected chat. Only the foreground changes on phones.
  const drawer = document.createElement("div");
  drawer.id = "list-drawer";
  topHeaderEl.before(drawer);
  const drawerClose = document.getElementById("drawer-close");
  const drawerToggle = document.getElementById("back-btn");
  const wideList = matchMedia("(min-width: 900px)");
  const divider = document.createElement("div");
  divider.id = "list-divider";
  divider.tabIndex = 0;
  divider.setAttribute("role", "separator");
  divider.setAttribute("aria-orientation", "vertical");
  divider.setAttribute("aria-controls", drawer.id);
  divider.setAttribute("aria-label", t("common.list"));
  drawer.after(divider);
  // A session link can close the old chat before the next session is known.
  // Reserve the column without making the old composer or messages available.
  function chatLoadingStatus() {
    const el = document.createElement("div");
    el.className = "chat-loading";
    el.setAttribute("role", "status");
    el.textContent = t("common.loading");
    return el;
  }
  function cancelChatLoad() {
    document.getElementById("chat-loading")?.remove();
  }
  function beginChatLoad() {
    cancelChatLoad();
    const pending = chatLoadingStatus();
    pending.id = "chat-loading";
    drawer.before(pending);
    return pending;
  }
  const widthKey = "aiza-list-width";
  let preferredWidth = 0;
  try { preferredWidth = Number(localStorage.getItem(widthKey)) || 0; } catch {}
  function setListWidth(preferred) {
    if (!wideList.matches) return;
    const max = innerWidth - 420;
    const initial = Math.min(470, Math.max(350, innerWidth * .32));
    const width = Math.round(Math.min(max, Math.max(300, preferred || initial)));
    document.body.style.setProperty("--list-width", width + "px");
    divider.setAttribute("aria-valuemin", "0");
    divider.setAttribute("aria-valuemax", String(max));
    divider.setAttribute("aria-valuenow", drawer.inert ? "0" : String(width));
    return width;
  }
  function saveWidth(width) {
    preferredWidth = width;
    try { localStorage.setItem(widthKey, String(width)); } catch {}
  }
  const foldedKey = "aiza-list-folded";
  let foldedList = false;
  try { foldedList = localStorage.getItem(foldedKey) === "1"; } catch {}
  let resizeDrag = null;
  divider.addEventListener("pointerdown", e => {
    if (e.button !== 0 || !e.isPrimary || resizeDrag) return;
    divider.setPointerCapture(e.pointerId);
    resizeDrag = { id: e.pointerId, start: e.clientX, folded: drawer.inert,
      width: drawer.inert ? 0 : drawer.getBoundingClientRect().width };
    e.preventDefault();
  });
  function previewWidth(e) {
    const drag = resizeDrag;
    const dx = e.clientX - drag.start;
    if (!drag.moved && Math.abs(dx) < 4) return;
    drag.moved = true;
    const width = drag.width + dx;
    // Opening from the edge takes a short pull. Closing from an open pane
    // takes dragging its boundary past the minimum width.
    drag.hide = drag.folded ? dx < 4 : width < 300;
    if (!drag.hide) drag.nextWidth = setListWidth(width);
    if (drawer.inert !== drag.hide) syncDrawer();
  }
  divider.addEventListener("pointermove", e => {
    if (resizeDrag?.id === e.pointerId && wideList.matches) previewWidth(e);
  });
  divider.addEventListener("pointerup", e => {
    if (resizeDrag?.id !== e.pointerId || !wideList.matches) return;
    previewWidth(e);
    const drag = resizeDrag;
    resizeDrag = null;
    if (drag.moved && !drag.hide) saveWidth(drag.nextWidth);
    else setListWidth(preferredWidth);
    if (drag.moved ? drag.hide !== drag.folded : drag.folded)
      drawerAction(drag.moved ? !drag.hide : true);
  });
  divider.addEventListener("lostpointercapture", () => {
    if (!resizeDrag) return;
    resizeDrag = null;
    setListWidth(preferredWidth);
    syncDrawer();
  });
  divider.addEventListener("keydown", e => {
    if (!["ArrowLeft", "ArrowRight", "Enter"].includes(e.key)) return;
    e.preventDefault();
    if (e.key === "Enter") return drawerAction(drawer.inert);
    if (drawer.inert) return e.key === "ArrowRight" && drawerAction(true);
    const width = drawer.getBoundingClientRect().width + (e.key === "ArrowLeft" ? -16 : 16);
    if (width < 300) drawerAction(false);
    else saveWidth(setListWidth(width));
  });
  window.addEventListener("resize", () => setListWidth(preferredWidth));
  setListWidth(preferredWidth);
  function syncDrawer() {
    const active = !!chatNow.id;
    const shown = !active || (wideList.matches && resizeDrag?.moved
      ? !resizeDrag.hide : pageNow() !== "chat" || (wideList.matches && !foldedList));
    if (wideList.matches) {
      divider.setAttribute("aria-valuemin", "0");
      divider.setAttribute("aria-valuenow", shown ? String(parseInt(document.body.style.getPropertyValue("--list-width"), 10)) : "0");
    }
    document.body.classList.toggle("with-chat", active);
    document.body.classList.toggle("list-shown", shown);
    drawer.inert = !shown;
    if (active && !wideList.matches) ui.rememberDrawer?.(shown);
    const tab = ui.get().tab;
    if (tab !== "work" && tab !== "settings") {
      if (shown) window.aizaExt.tabShow(tab);
      else window.aizaExt.tabHide(tab);
    }
    drawerClose.hidden = !active || wideList.matches;
    drawerToggle.setAttribute("aria-expanded", String(shown));
    viewChat.inert = active && shown && !wideList.matches;
    viewChat.style.display = active ? "flex" : "none";
    ui.reportChatView?.();
    const settings = ui.get().tab === "settings";
    viewAuth.style.display = settings ? "flex" : "none";
    viewList.style.display = settings ? "none" : "block";
    topHeaderEl.style.display = "flex";
    updateTabBar();
  }
  window.addEventListener("aiza-pops-released", syncDrawer);   // pops.js's dialog un-inerted what we keep inert
  // A drawer opened by the user sits above the session. Browser Back
  // from the session itself lands on the list below it and adds no entry.
  let returningFromDrawer = false;
  function restoreDrawerTab() {
    const at = tabFromPath(location.pathname);
    if (ui.pages.todoOn()) ui.pages.hideTodo();
    if (at.tab !== ui.get().tab && !["settings", "work"].includes(ui.get().tab)) window.aizaExt.tabHide(ui.get().tab);
    ui.set(at);
  }
  function pushDrawer() {
    if (!chatNow.id || wideList.matches || !sessionHistoryPushed || returningFromDrawer
        || history.state?.aiza !== "session") return;
    history.pushState({ aiza: "drawer" }, "", location.href);
  }
  function finishDrawer() {
    if (!chatNow.id || returningFromDrawer) return;
    // The new-session dialog can leave its own entry above the drawer.
    if (!["drawer", "incoming"].includes(history.state?.aiza) && !(spareEntry && sessionHistoryPushed)) return;
    spareEntry = false;
    returningFromDrawer = true;
    history.back();
  }
  function drawerAction(open, fromHistory = false) {
    if (!chatNow.id) return;
    if (wideList.matches && !fromHistory) {
      foldedList = !open;
      try { localStorage.setItem(foldedKey, foldedList ? "1" : "0"); } catch {}
    }
    if (open && !wideList.matches && viewChat.contains(document.activeElement)) document.activeElement.blur();
    if (open) {
      if (!fromHistory) pushDrawer();
      if (!fromHistory && wideList.matches && ui.get().tab === "work" && isListView(ui.get().view)) {
        // No showPage on a split screen. Invalidate pending chat dialogs here too.
        ui.moved("page");
        ui.dismissChat();
        syncDrawer();
      }
      else returnToTab();
      ui.refreshDrawer();
    } else {
      if (ui.pages.todoOn()) ui.pages.hideTodo();
      showPage("chat");
      if (!fromHistory) {
        if (!sessionHistoryPushed) pushSessionHistory();
        finishDrawer();
        setHash(chatNow.id);
      }
    }
  }
  ui.drawer = {
    beginChatLoad, cancelChatLoad, chatLoadingStatus,
    visible: () => !drawer.inert,
    wide: () => wideList.matches,
    toggle: () => drawerAction(drawer.inert),
    show: () => drawerAction(true),
    hide: () => drawerAction(false),
    drag: x => {
      drawer.classList.toggle("dragging", x !== null);
      drawer.style.transform = x === null ? "" : "translateX(" + x + "px)";
    },
  };
  drawerClose.addEventListener("click", ui.drawer.hide);
  wideList.addEventListener("change", () => {
    setListWidth(preferredWidth);
    if (chatNow.id) syncDrawer();
  });
  function showPage(page) {
    if (page !== "list") ui.revealPage();
    if (page !== ui.get().page) ui.moved("page");
    // 設定 is the settings tab; the list shown from it is 仕事's.
    if (page === "auth") ui.set({ page, tab: "settings", view: null });
    else if (page === "list" && ui.get().tab === "settings") ui.set({ page, tab: "work", view: "tree" });
    else ui.set({ page });
    syncDrawer();
    if (machineSelectEl.options.length) {
      machineSelectEl.value = page === "auth" ? "auth" : currentMachine;
      updateMachineBtn();
    }
    setTimeout(() => checkPage("showPage " + page), 0);
  }
  // The real tablists (buttons that switch what is shown: 名前/全文, 全部/あなたの番/週, the to-do and desk
  // tabs), as Radix's Tabs (2026-12-17, the deployment notes): one Tab stop (the chosen tab; the rest are
  // tabindex -1), ArrowLeft/Right and Home/End move and choose (automatic activation). Also for one drawn
  // later (a MutationObserver keeps the stop on the chosen tab).
  const tabsOf = (list) => [...list.querySelectorAll('[role="tab"]')].filter((x) => !x.disabled && x.getClientRects().length);
  function syncTabStops(list) {
    const all = [...list.querySelectorAll('[role="tab"]')];
    const on = all.find((x) => x.getAttribute("aria-selected") === "true" || x.classList.contains("on")) || all[0];
    for (const x of all) { const v = x === on ? "0" : "-1"; if (x.getAttribute("tabindex") !== v) x.setAttribute("tabindex", v); }
  }
  const tabsSeen = new WeakSet();
  function watchTabs(root) {
    const lists = [...(root.querySelectorAll ? root.querySelectorAll('[role="tablist"]') : [])];
    if (root.matches && root.matches('[role="tablist"]')) lists.push(root);
    for (const list of lists) {
      if (!list.querySelector('[role="tab"]')) continue;
      syncTabStops(list);
      if (tabsSeen.has(list)) continue;
      tabsSeen.add(list);
      new MutationObserver(() => syncTabStops(list)).observe(list, { subtree: true, childList: true, attributes: true, attributeFilter: ["aria-selected", "class", "role"] });
    }
  }
  document.addEventListener("keydown", (e) => {
    const tab = e.target.closest && e.target.closest('[role="tab"]');
    if (!tab || e.altKey || e.ctrlKey || e.metaKey) return;
    const list = tab.closest('[role="tablist"]');
    if (!list) return;
    const tabs = tabsOf(list), i = tabs.indexOf(tab), rtl = getComputedStyle(list).direction === "rtl";
    let to = null;
    if (e.key === (rtl ? "ArrowLeft" : "ArrowRight")) to = tabs[(i + 1) % tabs.length];
    else if (e.key === (rtl ? "ArrowRight" : "ArrowLeft")) to = tabs[(i - 1 + tabs.length) % tabs.length];
    else if (e.key === "Home") to = tabs[0];
    else if (e.key === "End") to = tabs[tabs.length - 1];
    else return;
    e.preventDefault();
    if (to && to !== tab) { to.click(); to.focus(); }   // (a click may move the focus on, to its field: it stays on the tab)
  });
  watchTabs(document);
  new MutationObserver((recs) => { for (const r of recs) for (const n of r.addedNodes) if (n instanceof Element) watchTabs(n); })
    .observe(document.body, { childList: true, subtree: true });
  // The tab bar and 仕事's views: which one is on, the views only on 仕事.
  const tabsEl = document.getElementById("tabs");
  const workViewsEl = document.getElementById("work-views");
  // あなたの番's own row sits in the list column, right under the top tabs (not over the chat)
  drawer.append(topHeaderEl, workViewsEl, document.getElementById("turn-scope-row"), viewList, viewAuth, document.getElementById("todo-modal"));
  // 人の番's red dot (2026-12-18, the user): lit by what is new there since it was last opened (a meeting or an issue
  // candidate not seen) or by a meeting that is live; opening 人の番 puts out the first, never the second.
  const PEOPLE_SEEN_KEY = "aiza-people-seen";
  const peopleNow = { meet: { ids: [], urgent: false }, cand: { ids: [], urgent: false } };
  function peopleSeen() { try { return new Set(JSON.parse(localStorage.getItem(PEOPLE_SEEN_KEY) || "[]")); } catch (e) { return new Set(); } }
  function peopleDotDraw() {
    const dot = document.getElementById("people-dot");
    if (!dot) return;
    const on = ui.get().tab === "work" && ui.get().view === "ball";
    if (on) {   // looking at it now: what is there is seen
      const seen = peopleSeen();
      for (const k of ["meet", "cand"]) for (const id of peopleNow[k].ids) seen.add(k + ":" + id);
      try { localStorage.setItem(PEOPLE_SEEN_KEY, JSON.stringify([...seen].slice(-200))); } catch (e) {}
    }
    const seen = peopleSeen();
    const fresh = ["meet", "cand"].some((k) => peopleNow[k].ids.some((id) => !seen.has(k + ":" + id)));
    dot.hidden = !(peopleNow.meet.urgent || peopleNow.cand.urgent || fresh);
  }
  ui.peopleDot = { set(kind, ids, urgent) { peopleNow[kind] = { ids, urgent: !!urgent }; peopleDotDraw(); } };
  function updateTabBar() {
    const st = ui.get();
    for (const b of tabsEl.querySelectorAll("[data-tab]")) {
      const on = b.dataset.tab === st.tab;
      b.classList.toggle("on", on);
      if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");   // links of a nav, not a tablist
    }
    workViewsEl.hidden = st.tab !== "work";
    // 週の流れ (/work/week) is 🌳 木's other half (its 今 / 週の流れ): 🌳 木 stays on.
    for (const b of workViewsEl.querySelectorAll("[data-view]")) {
      const on = b.dataset.view === st.view;
      b.classList.toggle("on", on);
      if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
    }
    document.body.classList.toggle("view-ball", st.tab === "work" && st.view === "ball");
    peopleDotDraw();
    document.getElementById("turn-scope-row").hidden = !(st.tab === "work" && st.view === "ball");
    document.getElementById("list-arrange-btn").hidden = !(st.tab === "work" && isListView(st.view));
    document.body.dataset.tab = drawer.inert ? "" : st.tab;
    document.body.classList.toggle("search-view", st.tab === "work" && st.view === "search");
  }
  // 仕事's view last shown: 仕事 chosen again comes back to it.
  let lastWorkView = START_TAB.tab === "work" ? START_TAB.view : "tree";
  ui.subscribe((st) => { if (st.tab === "work" && st.view) lastWorkView = st.view; });
  // To a tab (and 仕事's view): what was over the page goes (an open session
  // is not: the tabs are not on screen while one is), the tab's own page is
  // shown, and the URL is replaced -- no history entry (see above).
  function showTab(tab, view) {
    cancelChatLoad();
    if (pageNow() === "chat" && chatNow.id) showPage("list");
    const prev = ui.get().tab;
    if (tab !== "work" && tab !== "settings" && !window.aizaExt.tab(tab)) { tab = "work"; view = "tree"; }
    if (tab === "work") view = WORK_PATHS[view] ? view : lastWorkView;
    else view = null;
    if (prev !== tab && prev !== "work" && prev !== "settings") window.aizaExt.tabHide(prev);
    if (tab === "settings") { if (ui.pages.todoOn()) ui.pages.hideTodo(); ui.pages.settings(); updateTabBar(); return; }
    // 探す keeps where the tree was scrolled before the view changes: the view's change moves rows above
    // at once, and the browser's scroll anchoring moved the list before 探す read it (closing put the
    // tree back 44px short).
    const listBack = tab === "work" && view === "search" && ui.search && !ui.search.isOpen()
      ? document.getElementById("view-list").scrollTop : null;
    ui.set({ tab, view });
    if (pageNow() === "auth") showPage("list");
    else syncDrawer();
    if (tab === "work" && !isListView(view) && view !== "search") ui.pages.showTodo(view);
    else if (ui.pages.todoOn()) ui.pages.hideTodo();
    // 全部 and あなたの番 are the one tree, the second filtered to its own turns.
    if (tab === "work" && isListView(view) && ui.trees && ui.trees.filter() !== (view === "ball" ? "you" : "all")) {
      ui.trees.setFilter(view === "ball" ? "you" : "all");
      if (ui.syncTreeTabs) ui.syncTreeTabs();
    }
    // 🔍 探す (/work/search) is the list page with only the search open; the other views close it.
    if (ui.search) { if (tab === "work" && view === "search") { ui.search.open(listBack); ui.search.machine.off(); } else ui.search.close(); }
    setHash(viewHash());
    updateTabBar();
  }
  // The hash of 仕事's view shown: the list's machine, or the one 探す's 状態 is narrowed to.
  function viewHash() {
    const { tab, view } = ui.get();
    return tab !== "work" ? "" : isListView(view) ? listHash() : view === "search" && ui.search ? ui.search.hash() : "";
  }
  // A place of the list itself, shown beside or over the open chat: a branch, a folder, a machine's chats.
  const isListJump = (path, hash) => /^#(tree|folder)=/.test(hash) || (/^#machine=/.test(hash) && tabFromPath(path).view === "search");
  // After a session over a tab is closed: the tab again, as it was.
  function returnToTab() {
    const { tab, view } = ui.get();
    if (tab === "settings") { ui.pages.settings(); return; }
    showPage("list");
    if (tab === "work" && !isListView(view) && view !== "search") ui.pages.showTodo(view);
    if (tab === "work" && (isListView(view) || view === "search")) setHash(viewHash());
    updateTabBar();
  }
  tabsEl.addEventListener("click", (e) => {
    const a = e.target.closest("[data-tab]");
    if (!a || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    showTab(a.dataset.tab);
  });
  workViewsEl.addEventListener("click", (e) => {
    const a = e.target.closest("[data-view]");
    if (!a || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    showTab("work", a.dataset.view);
  });
  // An extension's tab button (aizaExt tabs), added once the extensions are loaded.
  function addExtTabs() {
    const slot = document.getElementById("ext-slot-tabs");
    slot.textContent = "";
    for (const x of window.aizaExt.tabs()) {
      const a = document.createElement("a");
      a.className = "tab tab-item";
      a.dataset.tab = x.id;
      a.href = window.aizaBase + x.path;
      a.textContent = x.label;
      const n = document.createElement("span");
      n.className = "n";
      n.hidden = true;
      n.id = `tab-badge-${x.id}`;
      a.appendChild(n);
      slot.appendChild(a);
    }
    updateTabBar();
  }
  // The tabs for the other scripts, through the base (the deployment notes),
  // and the pages a tab shows, which their own files give (ui.pages: todo.js
  // the to-do views, form.js 設定).
  ui.tabs = { show: showTab, back: returnToTab, addExt: addExtTabs, bar: updateTabBar, start: START_TAB, path: () => appPath() };
  ui.pages = {};
  // The top bar (2026-12-05, the user): the mic, an extension's links (📖) and the 🔓/🔑 of the host's window are always in one ⋯; ⓘ
  // stays on the bar (情報を出す i は残す). It never scrolls sideways: when it still does not fit, the tabs
  // narrow (.tight). ⋯ has a dot while a window is open (what the 🔓 used to say at a glance).
  const topMoreBtn = document.getElementById("top-more-btn");
  const topMoreMenu = document.getElementById("top-more-menu");
  // In ⋯ in this order: the links (📖 first, 2026-12-06, the user), 音声, the 🔓.
  const topMovable = () => [...document.querySelectorAll("#ext-slot-header-links > *"), document.getElementById("voice-btn"),
    topHeaderEl.querySelector(":scope > .unlock-badge")].filter((x) => x && !x.hidden);
  const topOver = () => topHeaderEl.scrollWidth > topHeaderEl.clientWidth + 1 ||
    document.getElementById("tabs").scrollWidth > document.getElementById("tabs").clientWidth + 1;
  let topFitting = false, topMovedKey = "";
  function fitTopHeader() {
    if (topFitting) return;
    topFitting = true;
    const items = topMovable();
    for (const x of items) x.classList.add("in-more");
    topMoreBtn.hidden = !items.length;
    const badge = items.find((x) => x.classList.contains("unlock-badge"));
    topMoreBtn.classList.toggle("unlocked", !!badge);
    const key = items.map((x) => x.id || x.className || x.tagName).join("|");
    if (key !== topMovedKey) { topMovedKey = key; closeTopMore(); }
    if (topHeaderEl.clientWidth) {   // (0 while a chat hides it: nothing to measure)
      topHeaderEl.classList.remove("tight");
      if (topOver()) topHeaderEl.classList.add("tight");
    }
    topFitting = false;
  }
  function closeTopMore() {
    topMoreMenu.hidden = true;
    topMoreBtn.setAttribute("aria-expanded", "false");
  }
  function openTopMore() {
    topMoreMenu.replaceChildren();
    for (const x of topMovable().filter((y) => y.classList.contains("in-more"))) {
      // A button whose own menu is laid out here instead, under its heading (speak.js: 音声).
      const part = ui.topMoreParts[x.id];
      if (part) {
        const head = document.createElement("div");
        head.className = "top-more-head";
        head.textContent = part.head();
        if (part.tip) head.title = part.tip();
        const box = document.createElement("div");
        box.className = "top-more-part";
        box.dataset.part = x.id;
        topMoreMenu.append(head, box);
        part.fill(box, closeTopMore);
        continue;
      }
      // a link moved in (📖, an extension's): a link here too (the deployment notes); the rest buttons
      const isLink = x.tagName === "A" && x.getAttribute("href");
      const b = document.createElement(isLink ? "a" : "button");
      if (isLink) { b.href = x.href; if (x.target) b.target = x.target; if (x.rel) b.rel = x.rel; b.classList.add("jump"); }
      else b.type = "button";
      b.setAttribute("role", "menuitem");
      b.classList.toggle("on", x.classList.contains("on"));
      if (x.classList.contains("toggle")) { b.classList.add("toggle"); b.setAttribute("aria-pressed", x.getAttribute("aria-pressed") || "false"); }
      const ico = document.createElement("span");
      ico.className = "ico";
      ico.append(...[...x.childNodes].map((n) => n.cloneNode(true)));
      const label = document.createElement("span");
      label.textContent = x.getAttribute("aria-label") || x.title || "";
      if (x.title) b.title = x.title;   // its tip (ⓘ), as on the button
      b.append(ico, label);
      b.addEventListener("click", (e) => {
        closeTopMore();
        if (!isLink) { x.click(); return; }
        // a plain click goes the original's way (an extension's handler); a new tab is the browser's
        if (e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) { e.preventDefault(); x.click(); }
      });
      topMoreMenu.appendChild(b);
    }
    topMoreMenu.hidden = false;
    topMoreBtn.setAttribute("aria-expanded", "true");
  }
  // The buttons whose menu ⋯ lays out in itself: { head(), fill(box, close) } by the button's id (speak.js).
  ui.topMoreParts = {};
  // What a moved button's own popup hangs under: ⋯ while the button is in it.
  ui.topAnchor = (el) => (el.classList.contains("in-more") ? topMoreBtn : el);
  topMoreBtn.addEventListener("click", () => (topMoreMenu.hidden ? openTopMore() : closeTopMore()));
  document.addEventListener("pointerdown", (e) => {
    if (!topMoreMenu.hidden && !topMoreMenu.contains(e.target) && !topMoreBtn.contains(e.target)) closeTopMore();
  }, true);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !topMoreMenu.hidden) closeTopMore(); });
  new ResizeObserver(fitTopHeader).observe(topHeaderEl);
  // A tab, a link, the 🔓 or a badge come and go: fit again (not for ⋯'s own changes).
  new MutationObserver((recs) => { if (recs.some((r) => r.target !== topMoreBtn)) fitTopHeader(); })
    .observe(topHeaderEl, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ["hidden"] });
  if (document.fonts) document.fonts.ready.then(fitTopHeader);
  fitTopHeader();
  window.__aizaTab = () => `${ui.get().tab}${ui.get().view ? "/" + ui.get().view : ""}`;   // tests/test_page_flow.py
  window.__aizaPage = () => {
    const x = ui.get().todo;
    return pageNow() + (x ? ` todo:${x.view}` + (x.view === "tree" ? `/${x.chain ? "chain" : x.mode}` : "") : "")
      + (ui.get().overlay ? ` overlay:${ui.get().overlay}` : "");
  };   // for tests/test_page_flow.py,
  window.__aizaCheckPage = (w) => checkPage(w);   // which checks after every step itself
  window.__aizaSession = () => chatNow.id;   // and which session is open
  window.__aizaMachine = () => currentMachine;     // on which machine
  const pageErrorsSent = new Set();
  window.__aizaPageErrors = [];
  function checkPage(where) {
    const bad = [];

    // With the to-do list open, body.todo-page hides the page under it; on
    // an extension's tab its page does (the deployment notes).
    const extTab = !["work", "settings"].includes(ui.get().tab) && !drawer.inert;
    const under = ui.get().todo || extTab ? null : getComputedStyle;
    if (under) {
      const active = !!chatNow.id;
      if ((under(viewChat).display !== "none") !== active) bad.push("chat display");
      if ((under(viewAuth).display !== "none") !== (ui.get().tab === "settings")) bad.push("settings display");
      if ((under(viewList).display !== "none") !== (ui.get().tab !== "settings")) bad.push("list display");
      if (pageNow() !== "chat" && drawer.inert && !document.querySelector(".aiza-pop")) bad.push("list unavailable");   // (a dialog makes the page behind inert)
    }
    if (machineSelectEl.options.length && (machineSelectEl.value === "auth") !== (pageNow() === "auth")) {
      bad.push(`machine menu "${machineSelectEl.value === "auth" ? "auth" : "machine"}" on ${pageNow()}`);
    }
    if (pageNow() === "chat" && !chatNow.id) bad.push("chat with no session");
    // The to-do list over the page (ui.todo): its box and the body's class.
    const todoEl = document.getElementById("todo-modal");
    if (todoEl && todoEl.hidden === !!ui.get().todo) bad.push(`to-do list ${todoEl.hidden ? "hidden" : "shown"} with ui.todo ${ui.get().todo ? "set" : "null"}`);
    if (document.body.classList.contains("todo-page") !== !!ui.get().todo) bad.push("body.todo-page disagrees with ui.todo");
    // What is over the page (ui.overlay): the blackboard, an extension's view.
    const ov = ui.get().overlay;
    const extShown = !!document.querySelector(".ext-overlay:not([hidden])");
    if (extShown !== (typeof ov === "string" && ov.startsWith("ext:"))) bad.push(`extension view ${extShown ? "shown" : "hidden"} with overlay ${ov}`);

    for (const b of bad) {
      const msg = `page check (${where}): ${b}`;
      console.error(msg);
      window.__aizaPageErrors.push(msg);
      if (!pageErrorsSent.has(b) && loginReady) {
        pageErrorsSent.add(b);
        api("/page-check", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ where: String(where).slice(0, 80), what: b.slice(0, 160) }) }).catch(() => {});
      }
    }
    return bad;
  }

  // Presets that take a working directory and an optional conversation to
  // resume -- both run Claude Code (see CWD_PRESETS in aiza-backend). Only
  // "claude-tui" is creatable from the dropdown now; "claude" stays listed
  // so sessions made before it was removed still behave correctly. Never
  // applies to the ssh:<machine> presets (rebuildPresetOptions()) -- those
  // machines share no filesystem with this host, so there is no ~/sandhome
  // for a working directory to mean anything in. A drives-capable machine's
  // own Claude preset (claude-tui-<machine>) gets a *different* cwd picker
  // instead (#ssh-cwd-opts/#ssh-resume, sshCwdMachines below) -- never
  // added to this list, since it's rooted at a drive letter, not
  // ~/sandhome, and (unlike the two members below) has no fixed default
  // directory to resume "the current one" against before a drive/folder is
  // actually chosen (the deployment notes).
  // (CWD_PRESETS: picker "claude" in FORM_PRESETS below.)
  // Working-directory-only pickers (2026-09-27,
  // the deployment notes, user request). No resume row for any of these (aiza-backend's SHELL_CWD_PRESETS
  // has no notion of resuming a specific past conversation) -- see
  // #shell-cwd-opts, shown instead of #claude-opts/#ssh-cwd-opts.
  // "shell" browses the exact same ~/sandhome tree "claude"/"claude-tui" do
  // (GET /workdirs?scope=sandhome, the default, unchanged); "host-shell"
  // this user's real host filesystem (scope=host); "root-shell" the real
  // root filesystem via the root tmux pane (scope=root, can pop the same
  // passkey prompt opening the session itself already can). "codex-tui"
  // joined this list 2026-09-28 (user request), same scope=sandhome as
  // "shell" -- it just has no resume of its own (aiza-backend's own
  // SHELL_CWD_PRESETS comment), unlike claude-tui/CWD_PRESETS above.
  // claude-host/-root and codex-host/-root (KIND_PLACE): their place's shell,
  // so the same picker and scope as that shell.
  // One row per preset the new-session form can start (2026-11-23: these
  // were five separate lists, each checked in its own place):
  //   picker  "claude" #claude-opts in ~/sandhome (CWD_PRESETS above)
  //           "mail"   #claude-opts in the Email box
  //           "shell"  #shell-cwd-opts, in scope (SHELL_CWD_PRESETS above)
  //           "ssh"    #ssh-cwd-opts (a drives-capable machine's Claude)
  //   resume  offers a conversation to resume
  //   skip    the permission checkbox: "claude" | "codex" (#skip-row).
  //           Not root's: Claude refuses to skip permissions as root, and
  //           root's Codex does not skip either (2026-11-24, the user); the
  //           backend starts them without the flag whatever is asked, and
  //           their prompts come as cards (the deployment notes).
  // claude-host/-root and codex-host/-root (KIND_PLACE) are their place's
  // shell, so the same picker and scope as that shell.
  const FORM_PRESETS = {
    "claude-tui": { picker: "claude", resume: true, skip: "claude" },
    "claude-chat": { picker: "claude", resume: true, skip: "claude" },
    claude: { picker: "claude", resume: true },
    "mail-tui": { picker: "mail", resume: true },
    "mail-shell": { picker: "mail" },
    "codex-mail": { picker: "mail" },
    "codex-tui": { picker: "shell", scope: "sandhome", skip: "codex" },
    "codex-chat": { picker: "shell", scope: "sandhome", skip: "codex" },
    shell: { picker: "shell", scope: "sandhome" },
    "host-shell": { picker: "shell", scope: "host" },
    "root-shell": { picker: "shell", scope: "root" },
    "claude-host": { picker: "shell", scope: "host", skip: "claude" },
    "claude-chat-host": { picker: "shell", scope: "host", skip: "claude" },
    "claude-chat-root": { picker: "shell", scope: "root" },
    "claude-root": { picker: "shell", scope: "root" },
    "codex-host": { picker: "shell", scope: "host", skip: "codex" },
    "codex-root": { picker: "shell", scope: "root" },
    // the agent (Claude Agent SDK, one turn per message): no folder or conversation to pick
    agent: { picker: "agent" },
  };
  ui.isHomeMachine = (m) => /^home[1-9][0-9]?$/.test(m);      // the backend's HOME_NAME_RE
  function presetForm(p) {
    const base = { picker: null, scope: null, resume: false, skip: null };
    if (FORM_PRESETS[p]) return { ...base, ...FORM_PRESETS[p] };
    // A machine's Claude (claude-tui-<machine>): the drive/folder picker
    // where the machine has drives. Its permission flag is sent without
    // the checkbox row (as before).
    const m = /^claude-tui-(.+)$/.exec(String(p || ""));
    if (m && ui.isHomeMachine(m[1])) return { ...base, picker: sshCwdMachines.includes(m[1]) ? "ssh" : null, resume: true, skip: "home" };
    if (m && sshCwdMachines.includes(m[1])) return { ...base, picker: "ssh", resume: true };
    return base;
  }

  // The Email presets: its own folder tree (#claude-opts with scope "mail").
  const MAIL_PRESETS_UI = ["mail-tui", "mail-shell", "codex-mail"];
  // What a session is, decided once from its meta (2026-11-23, the user). The checks were
  // preset-name compares spread over the file, and "root-shell" alone missed
  // the root login panes. Ask this, not the preset name:
  //   place  "dev" | "mail" | "host" | "root" | "ssh" (where it runs)
  //   root   runs as root (any preset there, the login panes too)
  //   ai     "claude" | "codex" | null: the program, its own pane or typed
  //          into a shell (meta.launch)
  //   tui    Claude/Codex in a pane of its own (claude-tui[-<machine>], codex-tui)
  //   localShell  this host's shell, devbox/host/root (the program typed in)
  //   headless, login, machine
  // Sessions only; the new-session form still works on its own choices.
  function sessionKind(meta) {
    meta = meta || {};
    const p = String(meta.preset || ""), loc = meta.tmux_location || "container";
    const login = /^(claude|codex)-login/.test(p);
    const place = MAIL_PRESETS_UI.includes(p) ? "mail" : loc === "root" ? "root" : loc === "host" ? "host"
      : loc.startsWith("ssh:") ? "ssh" : "dev";
    const ai = meta.launch === "codex" || (p.startsWith("codex-") && !login) ? "codex"
      : meta.launch === "claude" || p === "claude" || p === "ask" || p === "mail-tui" || p === "claude-chat" || p.startsWith("claude-tui") ? "claude" : null;
    return {
      preset: p, place, root: place === "root", ai, login,
      tui: /^(claude|codex)-tui(-|$)/.test(p),
      localShell: ["shell", "host-shell", "root-shell"].includes(p),
      headless: HEADLESS_PRESETS.includes(p) || !!meta.pty_login,   // a login on the backend's own pty: the chat only
      chat: p.startsWith("codex-win-") || p === "claude-chat" || p === "codex-chat" || ((p === "host-shell" || p === "root-shell") && (meta.launch === "claude" || meta.launch === "codex") && !!meta.chat)
        || ((p.startsWith("claude-tui-") || p === "mail-tui") && !!meta.chat),   // 会話だけ(画面なし): no pane, keys or screen (the deployment notes)
      launch: meta.launch || null,
      machine: sessionMachine(meta),
      atHome: loc.startsWith("ssh:") && ui.isHomeMachine(loc.slice(4)),   // one's own PC (the deployment notes): not shared, tied or helped
    };
  }

  // Preact + htm for the page's components (the to-do page, tree.js).
  const html = window.htm && window.preact ? window.htm.bind(window.preact.h) : null;
  const PH = window.preactHooks || {};
  // Text into HTML (for the pages built from strings): one of the base the
  // other scripts use, with html/PH above (the deployment notes).
  function escapeHtml(s) {
    return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  // From app.js (the deployment notes): the history and the login check, whose listeners
  // must come before the other scripts' own, and the page's elements those scripts use while loading.

  // Every internal navigation (openSession/closeSession/openAuthView) writes
  // its state to location.hash so a reload can return to it -- but a plain
  // `location.hash = x` assignment pushes a *new* browser history entry each
  // time, which iOS/Android's own edge-swipe-back gesture then treats as
  // real navigation history to pop, entirely independently of aiza's own
  // JS-driven swipe-back handler (see below).
  // The two fighting over the same swipe was reported 2026-08-16 as "after
  // swiping back, the page I just left reappears" -- the OS gesture was
  // popping a stale hash entry back into view a moment after aiza's own
  // handler had already moved on. history.replaceState never adds an entry,
  // so there is nothing left for a native back gesture to find. See
  // setHash()'s callers for where `location.hash = ...` used to be.
  // Browser Back from a session returns to the list (2026-11-04, at the
  // user's request, with patrol): opening a session from a list view adds
  // one history entry; moving to another session (patrol, links) does not
  // add more; Back pops it and closes the session, and closing it any other
  // way (←, swipe) pops it too, so no stale entry is left for the OS
  // back gesture to find (the 2026-08-16 problem below).
  // The app's own path for any URL that names a session or the list: never
  // /todo (2026-11-08, the user).
  // (2026-11-25: the tab's own address, the deployment notes.)
  function appPath() { return tabPath(ui.get().tab, ui.get().view); }
  let sessionHistoryPushed = false;
  // Back from a session takes one path (2026-11-24): the popstate below
  // closes the session and shows where it returns to (the list, 設定); the
  // hashchange of that same Back (the session's #<id> to the list's hash)
  // does not do it again. Before, applyHash did it as well, so either one
  // broken went unnoticed (tests/page_mutation.py). backHash: the hash of the
  // entry Back returns to; poppedTo: the hash a Back just landed on, whose
  // hashchange is already handled.
  let backHash = null;
  let poppedTo = null;
  // A layer's own history entry (始める, the deployment notes) that the session
  // it starts takes over: 開始 turns the layer into the chat, so Back from
  // the chat returns to the tab, not to a layer that is gone.
  let spareEntry = false;
  // ---- The page's own dialogs (the deployment notes, 2026-11-27) ------------
  // In place of the browser's alert / confirm / prompt (the user): ui.ask (fields to fill), ui.confirm (yes or no, red for
  // what deletes or stops) and ui.toast (a few seconds at the bottom; an
  // error's toast opens its detail when tapped). Each is a promise, and a
  // popup is its own element (.aiza-pop), so one can open over another.
  // Nothing written is dropped without a word: cancelling a popup whose
  // text was changed asks first. The desk's popup (app.js) wears the same
  // .aiza-pop look.
  // The frame, the confirm and the toast are pops.js's (aiza-model#ui-ops U8, 2026-12-05): the
  // same file the 新着 page uses, so the two look and answer the keys alike.
  // A modal may live in the browser top layer, outside the pane that opened it.
  ui.dismissChatPops = (leavingChat) => {
    function belongsToChat(el) {
      let from = el._popFrom;
      while (from?.closest(".aiza-pop")) from = from.closest(".aiza-pop")._popFrom;
      if (drawer.contains(from)) return false;
      return viewChat.contains(from) || leavingChat;
    }
    // Unwind in stack order so focus and inert are restored by each dialog.
    for (const el of [...document.querySelectorAll(".aiza-pop")].reverse()) {
      if (!belongsToChat(el) || !el.isConnected) continue;
      if (el._popLeave) el._popLeave();
      else if (el._popEsc) el._popEsc();
      else el.querySelector(".pop-head .close")?.click();
    }
    tipHide();
  };
  const popOpen = (kind, title) => window.aizaPops.open(kind, title);
  const popClose = (el) => window.aizaPops.close(el);
  const popButton = (text, cls) => window.aizaPops.button(text, cls);

  // ui.ask({title, text, fields: [{name, label, value, type, options, custom,
  // placeholder}], ok, danger, more}) -> {name: value} or null (cancelled).
  // more: [{label, act}] -- buttons before ok, each answering the values with {_act: act}. A popup of
  // such choices has no やめる below: its ✕ above closes it (2026-12-06, the user).
  // type: "text" (default), "textarea", "select" (options [{value, label}]),
  // "choice" (options as buttons, and custom: {type: "number"|"datetime"|"text",
  // label} for a value of one's own; a datetime comes back as epoch ms).
  // ui.ask("title", "value") is one text field: its string, or null.
  ui.ask = (opts, value) => {
    if (typeof opts === "string") {
      return ui.ask({ title: opts, fields: [{ name: "v", value: value == null ? "" : String(value) }] })
        .then((r) => (r ? r.v : null));
    }
    return new Promise((resolve) => {
      const el = popOpen("ask", opts.title);
      const body = el.querySelector(".pop-body"), err = el.querySelector(".pop-err");
      if (opts.text) { const p = document.createElement("p"); p.className = "pop-text"; p.textContent = opts.text; body.appendChild(p); }
      const getters = {}, initial = {};
      for (const f of opts.fields || []) {
        const wrap = document.createElement("label");
        wrap.className = "pop-field";
        if (f.label) { const l = document.createElement("span"); l.textContent = f.label; wrap.appendChild(l); }
        let input;
        if (f.type === "select") {
          input = document.createElement("select");
          for (const o of f.options || []) { const x = document.createElement("option"); x.value = String(o.value); x.textContent = o.label; input.appendChild(x); }
          if (f.value != null) input.value = String(f.value);
          getters[f.name] = () => input.value;
        } else if (f.type === "choice") {
          const row = document.createElement("div");
          row.className = "pop-choices";
          let chosen = f.value != null ? String(f.value) : null;
          const btns = [];
          let custom = null;
          const mark = () => { for (const b of btns) b.classList.toggle("on", b.dataset.value === chosen); };
          for (const o of f.options || []) {
            const b = popButton(o.label, "pop-choice");
            b.dataset.value = String(o.value);
            b.addEventListener("click", (e) => { e.preventDefault(); chosen = b.dataset.value; if (custom) custom.value = ""; mark(); });
            btns.push(b);
            row.appendChild(b);
          }
          wrap.appendChild(row);
          if (f.custom) {
            const cl = document.createElement("span");
            cl.className = "pop-custom-label";
            cl.textContent = f.custom.label || "";
            wrap.appendChild(cl);
            custom = document.createElement("input");
            custom.className = "pop-custom";
            custom.type = f.custom.type === "datetime" ? "datetime-local" : "text";
            if (f.custom.type === "number") custom.inputMode = "numeric";
            custom.addEventListener("input", () => { if (custom.value) { chosen = null; mark(); } });
            wrap.appendChild(custom);
          }
          mark();
          getters[f.name] = () => {
            if (custom && custom.value !== "") {
              if (f.custom.type === "datetime") { const ms = new Date(custom.value).getTime(); return Number.isFinite(ms) ? ms : NaN; }
              return custom.value;
            }
            return chosen;
          };
          input = null;
        } else {
          input = document.createElement(f.type === "textarea" ? "textarea" : "input");
          if (f.type === "textarea") input.rows = 4; else input.type = "text";
          input.value = f.value == null ? "" : String(f.value);
          if (f.placeholder) input.placeholder = f.placeholder;
          getters[f.name] = () => input.value;
        }
        if (input) { input.name = f.name; wrap.appendChild(input); }
        initial[f.name] = getters[f.name]();
        body.appendChild(wrap);
      }
      const done = (v) => { popClose(el); document.removeEventListener("keydown", onKey, true); resolve(v); };
      el._popLeave = () => done(null);
      const values = () => Object.fromEntries(Object.entries(getters).map(([k, g]) => [k, g()]));
      const changed = () => Object.entries(getters).some(([k, g]) => typeof g() === "string" && g().trim() !== "" && g() !== initial[k]);
      function cancel() {
        if (!changed()) return done(null);
        // what was written is not dropped without a word
        const acts = el.querySelector(".pop-actions");
        acts.replaceChildren();
        err.textContent = t("page.discard_what_you_wrote");
        err.hidden = false;
        const back = popButton(t("page.keep_writing"), "pop-ok");
        const drop = popButton(t("page.discard"), "pop-danger");
        back.addEventListener("click", () => { err.hidden = true; buttons(); });
        drop.addEventListener("click", () => done(null));
        acts.append(drop, back);
      }
      function buttons() {
        const acts = el.querySelector(".pop-actions");
        acts.replaceChildren();
        const no = popButton(t("common.cancel"), "pop-cancel");
        const ok = popButton(opts.ok || t("common.ok"), opts.danger ? "pop-danger" : "pop-ok");
        no.addEventListener("click", cancel);
        ok.addEventListener("click", () => done(values()));
        if (!(opts.more || []).length) acts.append(no);
        for (const m of opts.more || []) {
          const b = popButton(m.label, "pop-more");
          b.addEventListener("click", () => done(Object.assign(values(), { _act: m.act })));
          acts.append(b);
        }
        acts.append(ok);
      }
      function onKey(e) {
        if (!el.isConnected) return;
        if (e.key === "Escape") { e.preventDefault(); cancel(); }
        else if (e.key === "Enter" && !ui.imeEnter(e) && e.target && e.target.tagName === "INPUT" && el.contains(e.target)) { e.preventDefault(); done(values()); }
      }
      document.addEventListener("keydown", onKey, true);
      el.querySelector(".close").addEventListener("click", cancel);
      el.addEventListener("click", (e) => { if (e.target === el) cancel(); });
      buttons();
      const first = el.querySelector(".pop-field input, .pop-field textarea, .pop-field select");
      if (first) setTimeout(() => first.focus(), 0);
    });
  };

  // ui.confirm(text, {title, ok, danger}) -> true / false. danger: a red
  // button, for what deletes, stops or cannot be undone.
  // A dialog of one's own (chat.js's 発言を消す): the same box as ui.ask's.
  ui.pop = { open: popOpen, close: popClose, button: popButton };
  // Text to select and copy (2026-12-03, the user):
  // a mouse drag that leaves a selection inside what it was pressed on is a selection, not a
  // click, so a row that opens on a click (a session, a folder, the tree's) stays as it is. A
  // press that does not move, or a drag that selects nothing, is a click as before; a drag
  // handle selects nothing. (Links do not drag as links: style.css, -webkit-user-drag.)
  let pressAt = null;
  document.addEventListener("pointerdown", (e) => { pressAt = e.pointerType === "mouse" ? [e.clientX, e.clientY] : null; }, true);
  document.addEventListener("click", (e) => {
    const at = pressAt;
    pressAt = null;
    if (!at || Math.abs(e.clientX - at[0]) + Math.abs(e.clientY - at[1]) < 5) return;
    const sel = window.getSelection && window.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount || !sel.getRangeAt(0).toString().trim()) return;
    const t = e.target instanceof Element ? e.target : null;
    if (!t || t.closest("input, textarea, select, [contenteditable]")) return;
    const box = t.closest("a, button, [role=button], .session-row, .tnode, .item, .row") || t;
    if (!box.contains(sel.anchorNode) && !box.contains(sel.focusNode)) return;
    e.stopPropagation();
    e.preventDefault();
  }, true);

  // An Enter that confirms the IME's conversion, not one that sends (2026-12-04, the review: the same
  // guard everywhere, compose.js's): isComposing / keyCode 229 cover most browsers; Safari-style ordering
  // fires compositionend just before that keydown, so an Enter within 50ms of compositionend counts too.
  let imeEndAt = 0;
  document.addEventListener("compositionend", () => { imeEndAt = Date.now(); }, true);
  ui.imeEnter = (e) => e.isComposing || e.keyCode === 229 || Date.now() - imeEndAt < 50;
  // A session's own address (U4, 2026-12-05, the user): the list's and 探す's rows
  // carry it as a link, as the tree's do, so the browser can open it in another
  // window or tab (the page there opens it from the hash, a locked one through
  // the passkey, app.js applyHash). A plain tap still does what the row does
  // (the lock, choosing the other side of a link): rowLink keeps the browser's
  // own move to the plain click only when it is not plain.
  ui.sessionHref = (s) => `${window.aizaBase}/agents/#${encodeURIComponent(s.id)}`;
  ui.rowLink = (a) => {
    if (!a) return a;
    a.draggable = false;
    a.addEventListener("click", (e) => {
      if (e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) e.preventDefault();
      else e.stopPropagation();
    });
    return a;
  };

  // ui.floatMenu(btn, menu): an open menu on top of everything, as shadcn's DropdownMenu in its portal
  // (2026-12-17, the user) -- fixed, under its
  // button's right edge, above it when there is more room there, kept inside the screen (scrolling inside
  // when taller than the room). ui.floatMenu.close() puts the open ⋯ ones away (their parent scrolled; a tree's own menu closes itself).
  ui.floatMenu = (btn, menu) => {
    menu._floatBtn = btn;
    const pad = 8, gap = 4, st = menu.style;
    // the browser's top layer (popover="manual", as shadcn's portal), above whatever the results are inside
    // (a transform, a z-index, a dialog: 2026-12-17, the user); left again
    // when the menu is hidden or taken out
    if (menu.showPopover) {
      if (!menu.hasAttribute("popover")) {
        menu.setAttribute("popover", "manual");
        new MutationObserver((_, ob) => {
          if (!menu.hidden && menu.isConnected) return;
          ob.disconnect();
          try { if (menu.matches(":popover-open")) menu.hidePopover(); } catch (e) { /* gone */ }
          menu.removeAttribute("popover");
          menu.classList.remove("menu-float");
        }).observe(menu, { attributes: true, attributeFilter: ["hidden"] });
      }
      try { if (!menu.matches(":popover-open")) menu.showPopover(); } catch (e) { /* not in the page */ }
    }
    Object.assign(st, { position: "fixed", zIndex: "50", margin: "0", right: "auto", bottom: "auto", left: "0px", top: "0px", maxHeight: "" });
    menu.classList.add("menu-float");
    const b = btn.getBoundingClientRect(), m = menu.getBoundingClientRect();
    const vw = document.documentElement.clientWidth, vv = window.visualViewport;
    const vtop = vv ? vv.offsetTop : 0, vh = vv ? vv.offsetTop + vv.height : innerHeight;
    const below = vh - b.bottom - gap - pad, above = b.top - vtop - gap - pad;
    const up = m.height > below && above > below;
    const h = Math.max(0, Math.min(m.height, up ? above : below));
    st.maxHeight = `${h}px`;
    st.overflowY = "auto";
    st.top = `${up ? b.top - gap - h : b.bottom + gap}px`;
    st.left = `${Math.max(pad, Math.min(b.right - m.width, vw - m.width - pad))}px`;
  };
  // a field inside the menu has the focus (the phone's keyboard is up: it resizes/scrolls the page, 2026-12-18 共有の名前が入れられない):
  // keep it and place it again on the visual viewport instead of putting it away
  ui.floatMenu.close = () => {
    for (const m of document.querySelectorAll(".row-acts.menu-float:not([hidden])")) {
      const a = document.activeElement;
      if (a && a !== document.body && m.contains(a) && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) && m._floatBtn && m._floatBtn.isConnected) ui.floatMenu(m._floatBtn, m);
      else m.hidden = true;
    }
  };
  // what it was placed by moved (a scroll anywhere but inside it, the window's size): put away, not left floating
  document.addEventListener("scroll", (e) => { if (!(e.target instanceof Element && e.target.closest(".menu-float"))) ui.floatMenu.close(); }, { capture: true, passive: true });
  addEventListener("resize", () => ui.floatMenu.close());
  if (window.visualViewport) visualViewport.addEventListener("resize", () => { if (document.querySelector(".row-acts.menu-float:not([hidden])")) ui.floatMenu.close(); });

  // A short note on an icon button, as shadcn's Tooltip (2026-12-17, the deployment notes): on the mouse
  // pointing at it a moment, or at once on the keyboard's focus; gone at leaving, Escape, a press or a
  // scroll. Only for a button that has an aria-label of its own (the name stays; the note is more). While
  // it shows, the browser's own title note is not (the title is put back after).
  const tipSel = "button[title][aria-label], a[title][aria-label]";
  let tipEl = null, tipFor = null, tipTitle = "", tipTimer = 0;
  function tipHide() {
    clearTimeout(tipTimer);
    if (tipFor) { if (tipTitle && !tipFor.hasAttribute("title")) tipFor.setAttribute("title", tipTitle); tipFor.removeAttribute("aria-describedby"); }
    if (tipEl) { try { tipEl.hidePopover(); } catch (e) { /* not open */ } tipEl.remove(); }
    tipEl = tipFor = null; tipTitle = "";
  }
  function tipShow(btn) {
    const text = (btn.getAttribute("title") || "").trim();
    if (!text || btn.disabled || btn.closest("[role=menu]")) return;
    tipHide();
    tipFor = btn; tipTitle = text;
    btn.removeAttribute("title");
    tipEl = document.createElement("div");
    tipEl.className = "aiza-tooltip";
    tipEl.id = "aiza-tip";
    tipEl.setAttribute("role", "tooltip");
    tipEl.textContent = text;
    if (text !== (btn.getAttribute("aria-label") || "").trim()) btn.setAttribute("aria-describedby", tipEl.id);
    tipEl.setAttribute("popover", "manual");
    document.body.appendChild(tipEl);
    try { tipEl.showPopover(); } catch (e) { /* no top layer: it stays in the page */ }
    const b = btn.getBoundingClientRect(), m = tipEl.getBoundingClientRect(), vw = document.documentElement.clientWidth;
    const up = b.top - m.height - 6 >= 4;
    tipEl.style.top = `${up ? b.top - m.height - 6 : b.bottom + 6}px`;
    tipEl.style.left = `${Math.max(4, Math.min(b.left + b.width / 2 - m.width / 2, vw - m.width - 4))}px`;
  }
  document.addEventListener("pointerover", (e) => {
    if (e.pointerType !== "mouse") return;
    const b = e.target.closest && e.target.closest(tipSel);
    if (b === tipFor) return;
    tipHide();
    if (b) tipTimer = setTimeout(() => tipShow(b), 500);
  }, true);
  document.addEventListener("focusin", (e) => {
    const b = e.target.closest && e.target.closest(tipSel);
    if (b && !tipByPointer) tipShow(b); else tipHide();   // (a focus the pointer made is not the keyboard's)
  }, true);
  let tipByPointer = false;
  document.addEventListener("pointerdown", () => { tipByPointer = true; }, true);
  document.addEventListener("keydown", () => { tipByPointer = false; }, true);
  document.addEventListener("focusout", tipHide, true);
  document.addEventListener("pointerdown", tipHide, true);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && tipEl) tipHide(); }, true);
  document.addEventListener("scroll", tipHide, { capture: true, passive: true });

  ui.confirm = (text, o = {}) => window.aizaPops.confirm(text, { ...o, cancel: o.cancel || t("common.cancel"), ok: o.ok || t("common.ok") });

  // ui.toast(text, {error, detail, ms}): a few seconds at the bottom (an
  // error longer). An error's toast, tapped, opens it whole with its detail;
  // it stays while open. Several stack.
  ui.toast = (text, o = {}) => window.aizaPops.toast(text, o);
  // ⏳ 処理中 (the deployment notes, 2026-12-10, the user): a button whose work
  // takes time is aria-busy="true" from the press to the end -- not pressed in (that is a toggle's and a held
  // press's alone), its content a little pale, a thin light running along its bottom edge (style.css, one
  // rule); presses in between do nothing; past BUSY_NOTE_MS 「処理中…」 beside it; on failure its edge goes
  // red a moment and the reason is said (a toast, unless the caller says it: {say: false}).
  // ui.busy(btn, workOrPromise, {say}) -> the work's promise (rejected as it was, after the red).
  // A press that starts a change through api() (not a GET) in its own handler is marked by itself
  // (ui.busyPressed, from api.js); ui.busy is for work that starts later or is not api()'s.
  const BUSY_NOTE_MS = 3000, BUSY_FAIL_MS = 1200;
  ui.busy = (btn, work, o = {}) => {
    const p = typeof work === "function" ? Promise.resolve().then(work) : Promise.resolve(work);
    if (!btn) return p;
    btn._busyN = (btn._busyN || 0) + 1;
    btn.setAttribute("aria-busy", "true");
    btn.classList.remove("busy-fail");
    if (!btn._busyTimer) btn._busyTimer = setTimeout(() => {
      if (!btn.isConnected || btn.getAttribute("aria-busy") !== "true") return;
      const note = document.createElement("span");
      note.className = "busy-note";
      note.setAttribute("role", "status");
      note.textContent = t("common.busy_note");
      btn.after(note);
      btn._busyNote = note;
    }, BUSY_NOTE_MS);
    const end = () => {
      if (--btn._busyN > 0) return;
      clearTimeout(btn._busyTimer);
      btn._busyTimer = null;
      btn.removeAttribute("aria-busy");
      if (btn._busyNote) { btn._busyNote.remove(); btn._busyNote = null; }
    };
    return p.then((v) => { end(); return v; }, (e) => {
      end();
      btn.classList.add("busy-fail");
      setTimeout(() => btn.classList.remove("busy-fail"), BUSY_FAIL_MS);
      if (o.say !== false) ui.toast((e && e.message) || String(e), { error: true });
      throw e;
    });
  };
  // the button being pressed, while its click is handled (then forgotten)
  let busyPress = null;
  document.addEventListener("click", (e) => {
    const b = e.target && e.target.closest ? e.target.closest('[aria-busy="true"]') : null;
    if (b && b.matches("button, [role=button]")) { e.preventDefault(); e.stopImmediatePropagation(); return; }   // in between: nothing
    const pressed = e.target && e.target.closest ? e.target.closest("button, [role=button]") : null;
    busyPress = pressed;
    if (pressed) setTimeout(() => { if (busyPress === pressed) busyPress = null; }, 0);
  }, true);
  ui.busyPressed = (promise) => {
    const b = busyPress;
    if (b && b.isConnected) ui.busy(b, promise, { say: false }).catch(() => {});
  };
  // A page script read when it is first used (the deployment notes, 2026-12-06, the user): ui.load("meet") -> a promise, one read per name; a small 読み込み中… while it
  // takes longer than a moment. Failed: asked again next time.
  const loadingScripts = new Map();
  // An unnamed 💬 聞く conversation is in no つながり: named into the list first (ask.js), and the
  // named one is what gets tied; nothing when not named. Any other session as it is.
  ui.namedFirst = async (s) => {
    if (!s || s.preset !== "ask") return s;
    await ui.load("ask");
    return ui.quickAsk.name(s, window.aizaI18n.t("ask.name_for_tie"));
  };
  ui.load = (name) => {
    if (!loadingScripts.has(name)) {
      loadingScripts.set(name, new Promise((ok, no) => {
        const el = document.createElement("script");
        el.src = `${window.aizaBase}/agents/${name}.js`;
        let note = null;
        const slow = setTimeout(() => { note = ui.toast(t("common.loading"), { ms: 15000 }); }, 300);
        const end = () => { clearTimeout(slow); if (note) note.remove(); };
        el.onload = () => { end(); ok(); };
        el.onerror = () => { end(); loadingScripts.delete(name); el.remove(); no(new Error(t("common.loading_failed", { name }))); };
        document.head.appendChild(el);
      }));
    }
    return loadingScripts.get(name);
  };
  // The pen that opens the menu of a thing's own acts -- a session's (the list's row, the chat's bar) and
  // a work tree branch's (2026-12-05, the user). Line art in the
  // text's colour; index.html's #share-btn has the same drawing.
  // ☰: a thing's menu -- the button's inside, for the rows made as HTML strings or by the DOM
  ui.menuSvg = window.aizaIcons.icHTML(window.aizaIcons.ICON.menu, "", "menu-ico");
  // A menu button says whether its menu is open (aria-expanded; the style marks it then,
  // 2026-12-08 the user): kept in step with the menu's `hidden`, however it was closed.
  // It also gives the menu shadcn's DropdownMenu behaviour (2026-12-17, the deployment notes): opened, it
  // floats on top (ui.floatMenu: flips up, keeps inside the screen) and the first item has the focus;
  // ArrowDown/Up, Home/End and a typed letter move between items; Escape closes it and returns to the
  // button; Tab closes it and goes on from the button. A menu with fields in it (a share form, a
  // working folder) is a Popover instead: no menu roles, the keys of its fields are left alone.
  const MENU_ITEMS = "button:not([disabled]), a[href], [role=menuitem]";
  const menuItems = (menu) => [...menu.querySelectorAll(MENU_ITEMS)].filter((x) => x.getClientRects().length);
  ui.expandedWith = (btn, menu) => {
    const set = () => btn.setAttribute("aria-expanded", menu.hidden ? "false" : "true");
    set();
    const plain = () => !menu.querySelector("input, select, textarea");
    new MutationObserver(() => {
      set();
      if (menu.hidden) return;
      if (!menu.classList.contains("menu-float")) ui.floatMenu(btn, menu);
      if (plain()) { menu.setAttribute("role", "menu"); for (const x of menuItems(menu)) if (!x.getAttribute("role")) x.setAttribute("role", "menuitem"); btn.setAttribute("aria-haspopup", "menu"); }
      else btn.setAttribute("aria-haspopup", "dialog");
      const first = menuItems(menu)[0];
      if (first) first.focus({ preventScroll: true });
    }).observe(menu, { attributes: true, attributeFilter: ["hidden"] });
    let typed = "", typedAt = 0;
    menu.addEventListener("keydown", (e) => {
      if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey) return;
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); menu.hidden = true; btn.focus(); return; }
      if (e.key === "Tab") { menu.hidden = true; btn.focus(); return; }
      if (/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || !plain()) return;
      const items = menuItems(menu), i = items.indexOf(document.activeElement);
      let to = null;
      if (e.key === "ArrowDown") to = items[(i + 1) % items.length];
      else if (e.key === "ArrowUp") to = items[(i < 0 ? items.length : i) - 1] || items[items.length - 1];
      else if (e.key === "Home") to = items[0];
      else if (e.key === "End") to = items[items.length - 1];
      else if (e.key.length === 1 && e.key !== " ") {
        const now = Date.now();
        typed = (now - typedAt > 600 ? "" : typed) + e.key.toLowerCase(); typedAt = now;
        const from = typed.length === 1 ? i + 1 : Math.max(i, 0);
        to = [...items.slice(from), ...items.slice(0, from)].find((x) => (x.textContent || "").trim().toLowerCase().startsWith(typed));
      } else return;
      e.preventDefault();
      if (to) to.focus();
    });
  };
  ui.expandedWith(topMoreBtn, topMoreMenu);   // the top ⋯: the same menu behaviour as the pens and ≡

  // 選ぶ型 (aiza-model#ui-ops, 2026-12-05, the user's decision U1・U2・U3・U12): one way of
  // picking things, for every place that picks several (会議の図・発表の準備・発言を消す・一覧の ↕):
  //  - a long press (450ms; Space on a keyboard) picks: it starts the picking and picks what was
  //    pressed. Not where text is to be selected (the chat's lines, a mail's body: the OS's own).
  //  - while picking, a band at the bottom says what is being picked and how many, with its
  //    actions and 終わる (Esc too); each item shows its check (☐/☑), and a tap picks or drops.
  //  - a picked one: the frame's colour and ✓ (✓ n where the order counts), picking or not.
  // ui.pick.press(el, {onLong, onTap}): onLong on a long press (returning false: not taken, a
  //   slow click stays a click), onTap on a tap (not the tap a long press's lift makes); Enter
  //   taps, Space presses long.
  // ui.pick.mark(el, picked, n): the mark (n: its place, when the order counts).
  // ui.pick.check(el, picked): the check shown while picking (el.classList "pick-on").
  // ui.pick.band({what, count, actions: [{label, run, danger}], onEnd, scope, text, inList}) -> {update(), end()}
  //   (inList: under the list's column when a chat is beside it, not over the chat's composer)
  //   (text: the band's whole words in place of 「{what}を選んでいます · N 件」):
  //   one at a time; a new one ends the one before.
  const PICK_MS = 450;
  let pickBand = null;
  let pickLongAt = 0;     // the last long press anywhere: what it redrew is under the lifting finger
  ui.pick = {
    press(el, { onLong, onTap }) {
      let timer = null, long = false, x0 = 0, y0 = 0;
      const cancel = () => { clearTimeout(timer); timer = null; };
      el.addEventListener("pointerdown", (e) => {
        if (e.button !== 0) return;
        long = false; x0 = e.clientX; y0 = e.clientY;
        cancel();
        if (!onLong) return;
        timer = setTimeout(() => {
          timer = null;
          if (onLong(e) === false) return;     // not picking here now: a slow click stays a click
          long = true; pickLongAt = Date.now();
          if (navigator.vibrate) try { navigator.vibrate(15); } catch (er) { /* none */ }
        }, PICK_MS);
      });
      el.addEventListener("pointermove", (e) => { if (Math.abs(e.clientX - x0) + Math.abs(e.clientY - y0) > 10) cancel(); });
      for (const ev of ["pointerup", "pointercancel", "pointerleave"]) el.addEventListener(ev, cancel);
      el.addEventListener("contextmenu", (e) => { if (long) e.preventDefault(); });   // the phone's own long-press menu
      // The lift after a long press makes a click on what is under the finger (redrawn, maybe):
      // not a tap, for a moment.
      el.addEventListener("click", (e) => {
        if (long || Date.now() - pickLongAt < 1000) { long = false; e.preventDefault(); e.stopPropagation(); return; }
        if (onTap) onTap(e);
      });
      el.addEventListener("keydown", (e) => {
        if (e.target !== el) return;
        if (e.key === " " && onLong) { if (onLong(e) !== false) e.preventDefault(); }
        else if (e.key === "Enter" && onTap && !ui.imeEnter(e)) { e.preventDefault(); onTap(e); }
      });
    },
    mark(el, picked, n) {
      el.classList.toggle("picked", !!picked);
      el.setAttribute("aria-pressed", picked ? "true" : "false");
      let m = el.querySelector(":scope > .pick-mark");
      if (!picked) { if (m) m.remove(); return; }
      if (!m) { m = document.createElement("span"); m.className = "pick-mark"; el.prepend(m); }
      window.aizaIcons.setLabel(m, n ? `✓ ${n}` : "✓");
    },
    check(el, picked) {
      let c = el.querySelector(":scope > .pick-check");
      if (!c) { c = document.createElement("span"); c.className = "pick-check"; c.setAttribute("aria-hidden", "true"); el.prepend(c); }
      window.aizaIcons.setLabel(c, picked ? "☑" : "☐");
    },
    band(o) {
      if (pickBand) pickBand.end();
      const bar = document.createElement("div");
      bar.className = "pick-band visible" + (o.inList ? " in-list" : "");
      bar.setAttribute("role", "status");
      const text = document.createElement("span");
      text.className = "pick-band-text";
      const acts = document.createElement("span");
      acts.className = "pick-band-acts";
      bar.append(text, acts);
      const h = {
        update() {
          text.textContent = o.text || t("ui.pick_band", { what: o.what, n: o.count ? o.count() : 0 });
          for (const b of acts.querySelectorAll("button[data-need]")) b.disabled = !(o.count && o.count() > 0);
        },
        end() {
          if (pickBand !== h) return;
          pickBand = null;
          clearInterval(watch);
          bar.remove();
          document.body.classList.remove("picking");
          document.removeEventListener("keydown", onKey, true);
          if (o.onEnd) o.onEnd();
        },
      };
      for (const a of o.actions || []) {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = a.label;
        if (a.danger) b.classList.add("danger");
        if (a.needs !== false) b.dataset.need = "1";
        b.addEventListener("click", () => a.run(h));
        acts.appendChild(b);
      }
      const end = document.createElement("button");
      end.type = "button";
      end.className = "pick-band-end";
      end.textContent = t("ui.pick_end");
      end.addEventListener("click", () => h.end());
      acts.appendChild(end);
      function onKey(e) {
        if (e.key === "Escape" && !document.querySelector(".aiza-pop")) { e.preventDefault(); h.end(); }
      }
      document.addEventListener("keydown", onKey, true);
      // scope: the element it picks in; gone (another page, closed), the picking ends
      const watch = o.scope ? setInterval(() => { if (!o.scope.isConnected || !o.scope.getClientRects().length) h.end(); }, 700) : null;
      document.body.appendChild(bar);
      document.body.classList.add("picking");
      pickBand = h;
      h.update();
      return h;
    },
    active: () => pickBand,
  };

  // A layer's entry (ui.layer.push), taken off by its own Back (history.back() or the browser's):
  // counted, so the popstate below knows that Back is the layer's, not the chat's.
  let layersOpen = 0;
  ui.layer = {
    push: () => { history.pushState({ aiza: "layer" }, "", location.pathname + location.search + location.hash); layersOpen++; },
    handToSession: () => { spareEntry = true; layersOpen = Math.max(0, layersOpen - 1); },
  };
  function pushSessionHistory() {
    if (sessionHistoryPushed) { finishDrawer(); return; }
    // On reload the drawer still has its own session entry underneath.
    if (history.state?.aiza === "drawer" && !wideList.matches) {
      sessionHistoryPushed = true;
      backHash = history.state.back || "";
      return;
    }
    // Back (or Forward) onto a session's own entry (a jump from the chat was stacked on it, the deployment notes):
    // the chat comes back on that entry, nothing more is stacked.
    if (history.state && history.state.aiza === "session") {
      sessionHistoryPushed = true;
      backHash = typeof history.state.back === "string" ? history.state.back : "";
      return;
    }
    // Opened by a jump (its entry just stacked, ui.go): that entry is the session's.
    if (history.state && history.state.aiza === "nav" && !isListJump(location.pathname, location.hash)) {
      backHash = "";
      history.replaceState({ aiza: "session", back: "" }, "", location.pathname + location.search + location.hash);
      sessionHistoryPushed = true;
      return;
    }
    // The entry Back returns to must be the list's own URL. Opened from a
    // URL that already names the session (#<id>: a reload, a notification,
    // a page in the Email box) it would otherwise be that #<id>, and Back's
    // hashchange opened the same session again (2026-11-04, the user).
    // Opened from 設定 (a login): Back returns there, #auth (2026-11-23: it
    // was the list's URL, and the hashchange of that Back took 設定 away
    // again -- the root of 「設定のまま名前だけ別のホスト」, found by test_page_flow).
    // (2026-11-25: the tab's own address, the deployment notes: /settings for
    // a login opened from 設定, the machine's list on 仕事's tree.)
    const back = viewHash();
    const listUrl = back ? `${appPath()}${location.search}#${back}` : `${appPath()}${location.search}`;
    backHash = back ? `#${back}` : "";
    // Opened from the to-do list (/todo): that entry stays, so Back returns
    // to the list it was opened from (2026-11-09, the user).
    if (spareEntry) {   // the layer's entry becomes the session's
      spareEntry = false;
      history.replaceState({ aiza: "session", back: backHash }, "", listUrl);
      sessionHistoryPushed = true;
      return;
    }
    history.replaceState(null, "", listUrl);
    history.pushState({ aiza: "session", back: backHash }, "", listUrl);
    sessionHistoryPushed = true;
  }
  function popSessionHistory() {
    if (!sessionHistoryPushed) return false;
    sessionHistoryPushed = false;
    history.back();
    return true;
  }
  window.addEventListener("popstate", () => {
    lastPopAt = Date.now();
    if (window.aizaExt.back()) return; // an extension's own entry (aizaExt back)
    // Back from a layer (the start screen; over the chat for 🤝 協力セッションを作る) lands on the
    // entry under it: over the chat, the chat stays (2026-12-06, the user)
    if (layersOpen > 0) { layersOpen--; return; }
    if (returningFromDrawer && chatNow.id) {
      returningFromDrawer = false;
      if (history.state?.aiza === "drawer") {
        finishDrawer();
        return;
      }
      history.replaceState({ aiza: "session", back: backHash }, "", location.href);
      setHash(chatNow.id);
      poppedTo = location.hash;
      return;
    }
    returningFromDrawer = false;
    // A browser-created #id entry is above the current chat or drawer.
    // Resolve the URL before dismissing either; adoption reuses the chat entry.
    if (chatNow.id && sessionHistoryPushed && !history.state && /^#[0-9a-f]{8,32}$/.test(location.hash)) {
      history.replaceState({ aiza: "incoming" }, "", location.href);
      poppedTo = location.hash;
      route();
      return;
    }
    if (chatNow.id && history.state?.aiza === "drawer") {
      restoreDrawerTab();
      const jump = isListJump(location.pathname, location.hash) && location.href;
      drawerAction(true, true);
      if (jump) {
        history.replaceState(history.state, "", jump);
        route();
      }
      poppedTo = location.hash;
      return;
    }
    if (chatNow.id && history.state?.aiza === "session" && location.hash === "#" + chatNow.id) {
      sessionHistoryPushed = true;
      backHash = history.state.back || "";
      restoreDrawerTab();
      drawerAction(false, true);
      poppedTo = location.hash;
      return;
    }
    // The chat's entry with a tab opened beside it (a wide window; its address is the tab's): that tab
    // again, the chat staying (Back from a machine's chats opened from 利用).
    if (chatNow.id && wideList.matches && sessionHistoryPushed && history.state?.aiza === "session" && !location.hash) {
      backHash = history.state.back || "";
      restoreDrawerTab();
      drawerAction(true, true);
      poppedTo = location.hash;
      return;
    }
    if (chatNow.id && !history.state && location.hash === backHash && sessionHistoryPushed) {
      sessionHistoryPushed = false;
      restoreDrawerTab();
      drawerAction(true, true);
      poppedTo = location.hash;
      return;
    }
    if (sessionHistoryPushed && chatNow.id && history.state && (history.state.aiza === "nav" || history.state.aiza === "session")) {
      // Forward from a chat onto a jump stacked over it, or Back/Forward to another chat's entry (one chat
      // jumped to from another): this chat goes, the entry landed on is shown
      const at = { state: history.state, url: location.pathname + location.search + location.hash };
      sessionHistoryPushed = false;
      chatNow.close();
      history.replaceState(at.state, "", at.url);
      poppedTo = location.hash;
      route();
      return;
    }
    if (!sessionHistoryPushed || !chatNow.id) {
      // Back or Forward between the page's own places (a jump's entry, a session's entry under one,
      // the deployment notes): the place the URL names is shown again. Its hashchange is this one's.
      sessionHistoryPushed = false;
      poppedTo = location.hash;
      route();
      return;
    }
    sessionHistoryPushed = false;
    // A Back to the entry pushed for it; any other hash (a notification's
    // #<id>, a link) is still applyHash's to open after the close.
    const back = location.hash === backHash;
    chatNow.close();
    if (back) poppedTo = location.hash;
  });

  // closeSession went back by history.back() (← or a swipe): that Back's
  // hashchange is done by the close already.
  function backPopped() { poppedTo = backHash; }
  // In the hashchange handler (app.js): whether this one was a Back the
  // popstate above (or backPopped) has done already. Clears the mark.
  function takePopped() {
    const handled = poppedTo !== null && location.hash === poppedTo;
    poppedTo = null;
    return handled;
  }

  function setHash(value) {
    poppedTo = null;
    const url = value ? `${appPath()}${location.search}#${value}` : `${appPath()}${location.search}`;
    history.replaceState(history.state, "", url);   // the entry stays what it is (a session's, a jump's)
  }

  // ---- Jumps (the deployment notes, 2026-12-09, the user) ------------------------------------------------------------------------------
  // A jump is a real link (<a class="jump" href>: long-press, a new tab) whose plain click comes here:
  // the URL is stacked (pushState) and the place it names is shown (route). Back -- the browser's, the
  // OS's edge swipe, the chat's own swipe (history.back() only, links.js) -- comes back through the
  // popstate above, one way for all (the 2026-08-16 fight of two Backs, the deployment notes).
  // From an open chat the chat's entry stays under the jump (Back returns to the chat).
  let lastPopAt = 0;
  ui.poppedSince = (t) => lastPopAt >= t;
  function route() {
    const at = tabFromPath(location.pathname);
    const want = location.pathname + location.search + location.hash;
    const st = ui.get();
    if (at.tab !== st.tab || (at.tab === "work" && at.view !== st.view) || pageNow() === "auth" && at.tab !== "settings") {
      const keep = history.state;
      showTab(at.tab, at.view);
      if (location.pathname + location.search + location.hash !== want) history.replaceState(keep, "", want);
    }
    window.dispatchEvent(new CustomEvent("aiza-route"));   // app.js: the hash's place (applyHash)
  }
  // opts.show: the caller shows the place itself (its own way, as before), in place of route().
  ui.go = (href, opts) => {
    const show = (opts && opts.show) || route;
    let u;
    try { u = new URL(href, location.href); } catch (e) { return; }
    if (u.origin !== location.origin) { location.assign(u.href); return; }
    const url = u.pathname + u.search + u.hash;
    if (chatNow.id && isListJump(u.pathname, u.hash)) {
      if (url !== location.pathname + location.search + location.hash) history.pushState({ aiza: "drawer" }, "", url);
      if (pageNow() === "chat") showPage("list");
      show();
      return;
    }
    if (chatNow.id) {
      // The chat's entry stays under the jump: closed here without its Back, its URL put back after
      // the close redraws the tab under it.
      const keep = { state: history.state, url: location.pathname + location.search + location.hash };
      sessionHistoryPushed = false;
      chatNow.close();
      history.replaceState(keep.state, "", keep.url);
    }
    if (url === location.pathname + location.search + location.hash) { show(); return; }
    history.pushState({ aiza: "nav" }, "", url);
    show();
  };
  // The places' addresses, and a jump's link: <a class="jump" href> (the link's look, style.css). before():
  // what the click does first (a menu closing), the jump itself is the document's click below.
  // A jump the caller shows itself: only stacked (its Back and Forward come through route like any).
  ui.push = (href) => { history.pushState({ aiza: "nav" }, "", href); };
  ui.treeHref = (id) => `${window.aizaBase}/work#tree=${encodeURIComponent(id)}`;
  ui.folderHref = (id) => `${window.aizaBase}/work#folder=${encodeURIComponent(id)}`;
  ui.jumpLink = (href, text, opts) => {
    const o = opts || {};
    const a = document.createElement("a");
    a.href = href;
    a.className = (o.className ? o.className + " " : "") + "jump";
    a.textContent = text;
    if (o.title) a.title = o.title;
    if (o.before) a.addEventListener("click", (e) => { if (e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) o.before(); });
    return a;
  };
  // A link's plain click that is the page's own place: a jump (not an extension's link, app.js; not one a
  // row keeps for itself, rowLink, which prevents the default first).
  const APP_PATH = /^\/(work(\/(ball|week|usage|search))?|settings|agents\/?)$/;
  document.addEventListener("click", (e) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = e.target.closest && e.target.closest("a[href]");
    if (!a || a.target || a.hasAttribute("download")) return;
    let u;
    try { u = new URL(a.getAttribute("href"), location.href); } catch (err) { return; }
    if (u.origin !== location.origin || !APP_PATH.test(localPath(u.pathname))) return;
    e.preventDefault();
    let path = localPath(u.pathname);
    // the old address: a session's (/agents/#<id>) opens over the tab shown now (Back returns to it), the list's is 仕事's
    if (/^\/agents\/?$/.test(path)) { if (/^#[0-9a-f]{8,32}$/.test(u.hash)) { ui.go(`${appPath()}${location.search}${u.hash}`); return; } path = "/work"; }
    ui.go(`${window.aizaBase}${path}${u.search}${u.hash}`);
  });

  const whoEl = document.getElementById("who");
  const messagesEl = document.getElementById("messages");
  const chatLabelEl = document.getElementById("chat-label");
  const chatDotEl = document.getElementById("chat-dot");
  const textEl = document.getElementById("text");
  const sendBtn = document.getElementById("send-btn");
  const attachFileInputEl = document.getElementById("attach-file-input");
  const shareBtn = document.getElementById("share-btn");
  const presetEl = document.getElementById("preset");

  // ---- Google login gone (2026-11-19, the user) ----------
  // The gateway answers 401 "not logged in" once the session cookie is past
  // its absolute lifetime; the chat's stream then only retried quietly. Any
  // such answer, and a check whenever the page is shown again, put up a box
  // asking to log in again. The button keeps the unsent text of the open
  // session in this browser and brings it back after the login's reload.
  const LOGIN_DRAFT_KEY = "aiza-login-draft";
  let loginLostEl = null;
  let loginReady = false;   // set once init() has the user; before that init() goes to the login itself
  function setLoginReady() { loginReady = true; }   // init (app.js)
  const loginUrl = () => `${window.aizaBase}/agents/login?next=${encodeURIComponent(location.pathname + location.search + location.hash)}`;
  function loginLost() {
    if (loginLostEl || !loginReady) return;
    stopSessionEvents();
    loginLostEl = document.createElement("div");
    loginLostEl.id = "login-lost";
    loginLostEl.innerHTML = `<div class="box"><h3>${escapeHtml(t("page.google_login_expired"))}</h3>`
      + `<div class="note">${escapeHtml(t("page.chat_stopped_updating_too_log"))}</div>`
      + `<button type="button">${escapeHtml(t("common.log_in_again"))}</button></div>`;
    loginLostEl.querySelector("button").addEventListener("click", () => {
      try {
        if (chatNow.id && textEl.value.trim()) {
          localStorage.setItem(LOGIN_DRAFT_KEY, JSON.stringify({ sid: chatNow.id, text: textEl.value, at: Date.now() }));
        }
      } catch (e) { /* storage off: the text cannot be kept */ }
      location.href = loginUrl();
    });
    document.body.appendChild(loginLostEl);
  }
  function restoreLoginDraft(sid) {
    try {
      const d = JSON.parse(localStorage.getItem(LOGIN_DRAFT_KEY) || "null");
      if (!d || d.sid !== sid) return;
      localStorage.removeItem(LOGIN_DRAFT_KEY);
      if (Date.now() - (d.at || 0) > 3600e3 || textEl.value.trim()) return;
      textEl.value = d.text;
      autoResizeTextarea();
    } catch (e) { /* nothing kept */ }
  }
  async function checkLogin() {
    if (loginLostEl || !loginReady) return;
    try {
      const r = await fetch(window.aizaBase + "/agents/api/me", { cache: "no-store" });
      if (r.status === 401) loginLost();
    } catch (e) { /* offline: the next showing checks again */ }
  }
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") checkLogin(); });
  // A page left open keeps the scripts it loaded: after a deploy it went on
  // with the old ones (2026-12-05, the user). When the page shows
  // again, the scripts' validators (the gateway's ETag of name, size, mtime)
  // are asked; changed, a toast offers to reload (never by itself: a draft
  // or an open card may be in hand).
  const VERSION_FILES = ["chat.js", "page.js", "app.js"];
  let versionSeen = null, versionSaid = false;
  async function versionNow() {
    try {
      const tags = await Promise.all(VERSION_FILES.map((f) => fetch(window.aizaBase + "/agents/" + f, { cache: "no-cache" })
        .then((r) => (r.ok ? r.headers.get("ETag") || "" : ""))));
      return tags.every(Boolean) ? tags.join(" ") : null;
    } catch (e) { return null; }
  }
  async function checkVersion() {
    if (versionSaid) return;
    const v = await versionNow();
    if (!v) return;
    if (versionSeen === null) {
      versionSeen = v;
      // the page's version as the desk's automatic reports name it (the deployment notes): a short mark of the scripts' validators
      let h = 0;
      for (const c of v) h = (h * 31 + c.charCodeAt(0)) >>> 0;
      ui.pageVersion = h.toString(16).padStart(8, "0");
      return;
    }
    if (v === versionSeen) return;
    versionSaid = true;
    const el = ui.toast(t("page.new_version_tap_reload"), { ms: 600000 });
    el.addEventListener("click", () => location.reload());
  }
  setTimeout(checkVersion, 3000);
  // ⓘ 説明を見る (2026-12-05, aiza-model#ui-ops U10): many buttons say what
  // they do only in their title, which a phone never shows. While this is on,
  // a tap on anything with a title shows that title instead of doing it; ⓘ
  // again (or Esc) ends it. Taken in the window's capture, before the page's
  // own handlers.
  // The list's bar has one (#tips-btn), the chat's bar another (#chat-tips-btn, 2026-12-05): one mode.
  const tipsBtns = ["tips-btn", "chat-tips-btn"].map((id) => document.getElementById(id)).filter(Boolean);
  let tipsOn = false, tipsBand = null;
  function showTip(words) {
    if (tipsBand) tipsBand.remove();
    tipsBand = ui.toast(words, { explanation: true });
  }
  function setTips(on) {
    tipsOn = on;
    document.body.classList.toggle("tips-on", on);
    for (const b of tipsBtns) { b.classList.toggle("on", on); b.setAttribute("aria-pressed", on ? "true" : "false"); }
    if (tipsBand) { tipsBand.remove(); tipsBand = null; }
    if (on) showTip(t("page.tips_on"));
  }
  for (const b of tipsBtns) b.addEventListener("click", () => setTips(!tipsOn));
  window.addEventListener("click", (e) => {
    if (!tipsOn || !(e.target instanceof Element)) return;
    if (tipsBtns.some((b) => b.contains(e.target))) return;
    if (tipsBand && tipsBand.contains(e.target)) return;
    // the words of tips.js's table for it (what it is, what a press does, when), else its title
    const words = window.aizaTips ? window.aizaTips.of(e.target) : (e.target.closest("[title]") || e.target).getAttribute("title");
    e.preventDefault();
    e.stopPropagation();
    if (words) showTip(words);
  }, true);
  window.addEventListener("keydown", (e) => { if (tipsOn && e.key === "Escape") setTips(false); });   // after the page has come up (no load-time use of the other scripts)
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") checkVersion(); });
  window.addEventListener("pageshow", (e) => { if (e.persisted) checkLogin(); });
  window.addEventListener("online", checkLogin);
