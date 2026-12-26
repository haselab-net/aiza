// The page (aiza): start-up (init), the hash (applyHash), push, the extensions.
//
// One of the page's plain scripts (no build step), loaded last by
// index.html. They share one global scope, so the other files (tree.js ...)
// see this file's functions and top-level let/const by name, and it sees
// theirs (the deployment notes). Until 2026-11-24 all of it was one
// closure; the old indentation is kept.
"use strict";

  const { ICON: appIcon, icHTML: appIcHTML } = window.aizaIcons;
  function urlBase64ToUint8Array(base64) {
    const padding = "=".repeat((4 - (base64.length % 4)) % 4);
    const base64safe = (base64 + padding).replace(/-/g, "+").replace(/_/g, "/");
    const raw = atob(base64safe);
    return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)));
  }

  // Only this site's own service worker stays. An app opened from a box under this same address could have
  // left one of its own, which would go on answering here after the apps have moved to another (2026-12-24).
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.getRegistrations().then((rs) => {
      for (const r of rs) {
        const w = r.active || r.waiting || r.installing;
        if (w && new URL(w.scriptURL).pathname !== window.aizaBase + "/agents/sw.js") r.unregister();
      }
    }).catch(() => { /* not this browser's: nothing to remove */ });
  }

  async function setupPush() {
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) return;
    // The whole site (the tabs' /work, /inbox, /settings; the gateway sends
    // Service-Worker-Allowed: /), the deployment notes.
    const reg = await navigator.serviceWorker.register(window.aizaBase + "/agents/sw.js", { scope: window.aizaBase + "/" });
    // The one registered for /agents/ before: gone, with its push
    // subscription (the server drops a subscription the push service answers
    // 410 for), so a notification does not come twice.
    try {
      for (const r of await navigator.serviceWorker.getRegistrations()) {
        if (new URL(r.scope).pathname === window.aizaBase + "/agents/") await r.unregister();
      }
    } catch (e) { /* not this browser's: nothing to remove */ }
    const perm = await Notification.requestPermission();
    if (perm !== "granted") return;
    const { key } = await api("/vapid-public-key").catch(() => ({ key: null }));
    if (!key) return;
    let sub = await reg.pushManager.getSubscription();
    if (!sub) {
      sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(key),
      });
    }
    await api("/push/subscribe", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(sub.toJSON()),
    });
  }

  // 設定's 通知 card (the deployment notes): whether this device gets the
  // notifications -- its push subscription, on or off (2026-11-26, the user) -- and what the browser allows.
  // Off unsubscribes here; the server drops a subscription the push service
  // then answers 410 for.
  const notifyOnEl = document.getElementById("notify-on");
  async function showNotifyState() {
    const st = document.getElementById("notify-status");
    if (!("Notification" in window) || !("serviceWorker" in navigator) || !("PushManager" in window)) {
      notifyOnEl.checked = false; notifyOnEl.disabled = true;
      st.textContent = t("app.notify_unavailable");
      return;
    }
    const reg = await navigator.serviceWorker.getRegistration(window.aizaBase + "/work").catch(() => null);
    const sub = reg && await reg.pushManager.getSubscription().catch(() => null);
    notifyOnEl.disabled = Notification.permission === "denied";
    notifyOnEl.checked = Notification.permission === "granted" && !!sub;
    st.textContent = Notification.permission === "denied" ? t("app.notify_blocked")
      : notifyOnEl.checked ? t("app.notify_on") : t("app.notify_off");
  }
  notifyOnEl.addEventListener("change", async () => {
    try {
      if (notifyOnEl.checked) await setupPush();
      else {
        const reg = await navigator.serviceWorker.getRegistration(window.aizaBase + "/work");
        const sub = reg && await reg.pushManager.getSubscription();
        if (sub) await sub.unsubscribe();
        try { localStorage.setItem("aiza-notify-off", "1"); } catch (e) {}
      }
      if (notifyOnEl.checked) { try { localStorage.removeItem("aiza-notify-off"); } catch (e) {} }
    } catch (e) { console.warn("notify:", e); }
    showNotifyState();
  });
  ui.subscribe((st, prev) => { if (st.page === "auth" && prev.page !== "auth") showNotifyState(); });

  // Keeps the page pinned to the *actual* visible area (CSS's own 100dvh
  // already handles the browser's own chrome collapsing/expanding, but not
  // the on-screen keyboard reliably across iOS/Android) by tracking
  // window.visualViewport, which is what actually shrinks when the keyboard
  // opens. Sets --app-height, which index.html's `body` rule reads via
  // `var(--app-height, 100dvh)` -- see that file for the full fallback
  // chain. Falls back to window.innerHeight (won't react to the keyboard,
  // but still better than a hardcoded 100vh) on browsers with no
  // VisualViewport support at all.
  function setupViewportHeight() {
    const vv = window.visualViewport;
    const update = () => {
      const h = vv ? vv.height : window.innerHeight;
      document.documentElement.style.setProperty("--app-height", `${h}px`);
    };
    (vv || window).addEventListener("resize", update);
    update();
  }
  setupViewportHeight();

  // ---- extensions (ext/README.md) ------------------------------------------
  //
  // /config's "ext" lists each extension's page files; they are loaded from
  // /agents/ext/<name>/<file> and register themselves with window.aizaExt
  // (static/ext.js), which this file asks at each extension point. What an
  // extension may use of this page is aizaExt.app. None at all is the
  // published core's normal case; one that fails to load is left out.
  window.aizaExt.app = {
    // An extension's view over the page is shown (name) or gone (null):
    // ui.overlay "ext:<name>" (the deployment notes).
    overlay: (name) => ui.set({ overlay: name ? `ext:${name}` : null }),
    api,
    t,
    escapeHtml,
    plainClick: (e) => plainClick(e),
    sessions: () => lastSessions,
    refreshSessions: () => refreshSessions(),
    // Opens one of this user's sessions by id (refreshing the list first);
    // false when there is no such session.
    async openSessionById(id) {
      const all = await refreshSessions().catch(() => lastSessions);
      const meta = (all || lastSessions).find((x) => x.id === id);
      if (meta) chatNow.open(meta);
      return !!meta;
    },
    findSession: (id) => lastSessions.find((x) => x.id === id) || null,
    openSession: (meta) => chatNow.open(meta),
    // To a tab (the deployment notes): "work", "settings" or an extension's own.
    showTab: (tab, view) => ui.tabs.show(tab, view),
    // Runs fn and, when the server asks for the passkey, asks for it and runs fn once more.
    withUnlockRetry: (fn) => withUnlockRetry(fn),
    // The page's own popups (page.js): ui.ask (fields, choices), ui.confirm, ui.toast.
    ask: (o) => ui.ask(o),
    confirm: (text, o) => ui.confirm(text, o),
    toast: (text, o) => ui.toast(text, o),
    // An unexpected error on an extension's own page (the deployment notes): to the desk, as "ext" (no words, no session).
    deskAuto: (r) => ui.deskAuto({ method: r.method, path: r.path, status: r.status, type: r.type, fn: r.fn, kind: "ext", noSession: true }),
    // Redraws what extensions add to (the list, the to-do list).
    render() {
      renderSessionList();
      if (todoOn()) renderTodo();
    },
  };
  function loadExtFile(name, file, kind) {
    return new Promise((resolve) => {
      const url = `${window.aizaBase}/agents/ext/${encodeURIComponent(name)}/${encodeURIComponent(file)}`;
      const el = kind === "css" ? document.createElement("link") : document.createElement("script");
      if (kind === "css") { el.rel = "stylesheet"; el.href = url; } else { el.src = url; el.async = false; }
      el.onload = () => resolve(true);
      el.onerror = () => { console.error(`extension ${name}: could not load ${file}`); resolve(false); };
      document.head.appendChild(el);
    });
  }
  // Waits for the files (a few seconds at most), so the first paint
  // already has the extensions' folders and words.
  let extLoaded = null;
  async function loadExtensions() {
    let conf;
    try { conf = await api("/config"); } catch (e) { return; }
    const loads = [];
    for (const x of Array.isArray(conf && conf.ext) ? conf.ext : []) {
      for (const f of x.css || []) loads.push(loadExtFile(x.name, f, "css"));
      for (const f of x.js || []) loads.push(loadExtFile(x.name, f, "js"));
    }
    await Promise.race([Promise.all(loads), new Promise((r) => setTimeout(r, 4000))]);
  }
  window.aizaExt.onRegister(() => {
    readExtOpenKeys();
    if (lastVisibleSessions.length) renderSessionList();
  });
  // The page's insertion points (aizaExt slots): the header's links and a
  // row of the settings page.
  function fillExtSlots() {
    window.aizaExt.fillSlot("header-links", document.getElementById("ext-slot-header-links"), window.aizaExt.app);
    // 設定's card of the extensions' own (the deployment notes): shown once one puts something in it.
    const setSlot = document.getElementById("ext-slot-settings");
    new MutationObserver(() => { window.aizaSettingsFold.adoptExt(setSlot); setSlot.hidden = !setSlot.children.length; }).observe(setSlot, { childList: true });
    window.aizaExt.fillSlot("settings", setSlot, window.aizaExt.app);
  }

  // A browser-local bookmark, scoped to this installation and authenticated account.
  // Resolve it against fresh session metadata, never against a stored permission.
  let lastChatKey = null;
  function lastChat() {
    if (!lastChatKey) return null;
    try {
      const ref = JSON.parse(localStorage.getItem(lastChatKey));
      if (ref && typeof ref.id === "string" && /^[0-9a-f]{8,32}$/.test(ref.id) &&
          (ref.owner === null || typeof ref.owner === "string")) return ref;
    } catch (_) { /* storage blocked or invalid */ }
    return null;
  }
  ui.rememberChat = (s, listOpen = false) => {
    if (!lastChatKey || s.locked || !/^[0-9a-f]{8,32}$/.test(s.id)) return;
    try { localStorage.setItem(lastChatKey, JSON.stringify({ id: s.id, owner: s.owner || null, listOpen })); }
    catch (_) { /* storage blocked */ }
  };

  ui.rememberDrawer = (open) => {
    const ref = lastChat();
    if (ref && ref.id === chatNow.id && ref.owner === chatNow.owner && ref.listOpen !== open)
      ui.rememberChat(chatNow.meta, open);
  };

  async function init() {
    const initialUrl = location.href;
    const initial = ui.ticket();
    performance.mark("aiza-init-start");
    const extReady = extLoaded = loadExtensions().then((v) => { performance.mark("aiza-ext-done"); return v; });
    const me = await api("/me").catch((e) => (e && e.loginLost ? "lost" : null));
    if (me === "lost") {
      // Logged out already when opened: straight to the login, back to this
      // very place (session hash included) afterwards.
      location.href = loginUrl();
      return;
    }
    if (!me) {
      location.href = window.aizaBase + "/agents/";
      return;
    }
    performance.mark("aiza-me-done");
    setLoginReady();
    whoEl.textContent = me.username;
    if (me.username) lastChatKey = "aiza-last-chat:" + window.aizaBase + ":" + me.username;
    const drawer = history.state?.aiza === "drawer";
    const home = ui.get().tab === "work" && (ui.get().view === "tree" || ui.get().view === "ball");
    // 設定, 新着 or 利用 open in the left pane beside a chat (a wide window): the address is the tab's, without the
    // chat's id, and the entry is still the chat's. Both come back (2026-12-24, the user).
    const beside = history.state?.aiza === "session" && ui.drawer.wide();
    const saved = (home || drawer || beside) && (!location.hash || (drawer && location.hash.startsWith("#machine=")))
      ? lastChat() : null;
    if (saved && drawer) saved.listOpen = true;
    if (saved && initial() && location.href === initialUrl) document.documentElement.classList.add("opening-session");
    buildKeyToolbar();
    // Display language (the deployment notes): the picker on the settings page, and the
    // choice saved on the server (another device may have changed it).
    const langSelectEl = document.getElementById("lang-select");
    for (const [code, name] of Object.entries(window.aizaI18n.LANGS)) {
      const opt = document.createElement("option");
      opt.value = code;
      opt.textContent = name;
      langSelectEl.appendChild(opt);
    }
    langSelectEl.value = window.aizaI18n.lang();
    langSelectEl.addEventListener("change", () => window.aizaI18n.setLang(langSelectEl.value));
    // Light or dark, and the theme's base and accent (2026-12-16): this browser's choice, put on <html> by theme.js
    // (in <head>, before the page draws; another tab's change reaches this one through storage, and its selects follow).
    const themeSelects = [["theme-select", "aiza-theme", "dark"], ["base-select", "aiza-base", "neutral"], ["accent-select", "aiza-accent", ""]];
    const themeShow = () => {
      for (const [id, key, dflt] of themeSelects) {
        const sel = document.getElementById(id);
        try { sel.value = localStorage.getItem(key) || dflt; } catch (e) { sel.value = dflt; }
      }
    };
    themeShow();
    window.aizaTheme.onchange = themeShow;
    for (const [id, key, dflt] of themeSelects) {
      const sel = document.getElementById(id);
      sel.addEventListener("change", () => {
        try { if (sel.value && (sel.value !== dflt || key === "aiza-theme")) localStorage.setItem(key, sel.value); else localStorage.removeItem(key); } catch (e) {}
        window.aizaTheme.apply();
      });
    }
    window.aizaI18n.syncFromServer();

    // A session (or auth) deep link -- typically a push notification's
    // click, see sw.js -- gets in as fast as possible: applyHash()'s own
    // refreshSessions() call is all it needs. Everything below is state
    // only the *list* view's own controls need (capabilities for the
    // preset dropdown and workdirs for new sessions) and none of it should
    // hold up a notification tap
    // that already knows exactly which session it wants -- each of those
    // calls is a real network/SSH round trip, and ssh_reachable() alone can
    // cost several seconds per GPU machine that's asleep or off
    // (2026-08-23). This used to run last, so a
    // notification tap paid for all of them before showing anything.
    // The extensions first (one quick call): their folders decide where a
    // session is listed.
    // A plain reload (no #hash, no saved session to open) does not wait for them (2026-12-17, 一覧の再読み込みが
    // 遅い): the list is drawn at once and redrawn when they arrive (onRegister above); a link to a place
    // (a hash) still waits, as that place may be an extension's.
    const waitExt = !!location.hash || !/^(work|settings)$/.test(ui.get().tab);   // (an extension's tab is its own; a saved session to reopen is a session's, never an extension's)
    if (waitExt) await extReady;
    else extReady.then(() => { ui.tabs.addExt(); if (lastVisibleSessions.length) renderSessionList(); });
    if (waitExt) ui.tabs.addExt();   // their tabs (aizaExt tabs) before the page's own tab is shown
    if (saved && initial() && location.href === initialUrl && !chatNow.id) {
      try { await applyHash(saved); }
      finally { ui.revealPage(); }
    } else {
      if (saved) ui.revealPage();
      await applyHash();
    }

    await applyCapabilities();
    // applyHash() above may have picked a machine (a "machine=" hash, or an
    // opened session's own) before the <select> existed -- and, for a
    // session, before ssh_desktop was known, so a desktop variant's session
    // was attributed to the variant itself rather than its base machine,
    // and shown without its 🐚/🪟 badge. Redo both now.
    if (chatNow.meta) {
      setMachine(sessionMachine(chatNow.meta));
      ui.drawChatLabel(chatNow.meta);
    }
    const wanted = currentMachine;
    syncMachineSelect();
    ui.search.machine.draw();
    if (currentMachine !== "local") rebuildPresetOptions();
    if (wanted !== currentMachine && !chatNow.id) setHash(listHash());
    // Same for the settings page opened by its hash (a reload there):
    // openAuthView() ran before the "auth" option existed.
    if (pageNow() === "auth") machineSelectEl.value = "auth";
    updateMachineBtn();
    initUnlockUI();
    fillExtSlots();
    applyPresetOptions();
    // The folder picker's list is not what the page shows first: after the list is drawn, not before.
    performance.mark("aiza-sessions-ask");   // everything before it: /me, the hash's own page, capabilities
    await refreshSessions({ first: true });
    performance.mark("aiza-list-drawn");
    try {
      const m = (a, b) => Math.round(performance.measure("x", a, b).duration);
      const at = (n) => { const e = performance.getEntriesByName(n).pop(); return e ? Math.round(e.startTime) : "-"; };
      // ms since the page began loading: /me back, extensions' files in, /sessions asked, list drawn
      console.info(`aiza reload (ms from navigation start): me=${at("aiza-me-done")} ext=${at("aiza-ext-done")} ask=${at("aiza-sessions-ask")} drawn=${at("aiza-list-drawn")}; init start=${at("aiza-init-start")}; sessions took ${m("aiza-sessions-ask", "aiza-list-drawn")}ms`);
      // The same numbers to this backend's log, for a phone where there is no Console (numbers only).
      const nav = performance.getEntriesByType("navigation")[0] || {};
      const res = performance.getEntriesByType("resource").filter((r) => /\.(js|css)(\?|$)/.test(r.name));
      const N = (n) => { const v = at(n); return v === "-" ? -1 : v; };
      const R = (v) => (typeof v === "number" && isFinite(v) ? Math.round(v) : -1);
      const note = {
        me: N("aiza-me-done"), ext: N("aiza-ext-done"), ask: N("aiza-sessions-ask"), drawn: N("aiza-list-drawn"),
        init: N("aiza-init-start"), sessions: m("aiza-sessions-ask", "aiza-list-drawn"),
        nav_resp_end: R(nav.responseEnd), nav_dcl: R(nav.domContentLoadedEventEnd), nav_load: R(nav.loadEventEnd),
        nav_type: nav.type === "reload" ? 1 : nav.type === "back_forward" ? 2 : 0,
        sw: navigator.serviceWorker && navigator.serviceWorker.controller ? 1 : 0,
        files: res.length, files_end: R(Math.max(0, ...res.map((r) => r.responseEnd))),
        files_kb: R(res.reduce((a, r) => a + (r.transferSize || 0), 0) / 1024),
        cached: res.filter((r) => r.transferSize === 0).length, hash: location.hash ? 1 : 0,
        // the file that ended last, when it began and how long it took; the number that took over 1s
        last: (res.slice().sort((a, b) => b.responseEnd - a.responseEnd)[0] || { name: "" }).name.split("/").pop().split("?")[0].toLowerCase().replace(/[^a-z0-9_.-]/g, "").slice(0, 24),
        last_start: R((res.slice().sort((a, b) => b.responseEnd - a.responseEnd)[0] || {}).startTime),
        slow_files: res.filter((r) => r.duration > 1000).length,
        max_dur: R(Math.max(0, ...res.map((r) => r.duration))),
      };
      window.aizaReloadNote = note;
      api("/perf-note", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(note) }).catch(() => {});
    } catch (e) { /* no performance API */ }
    refreshWorkdirs(false).catch((e) => console.warn("workdirs:", e));
    // Not awaited: it shells into the container, which is slower than
    // everything else here and shouldn't hold up the first paint.
    refreshAuthStatus();
    let notifyOff = false;
    try { notifyOff = localStorage.getItem("aiza-notify-off") === "1"; } catch (e) {}
    if (!notifyOff) setupPush().catch((e) => console.warn("push setup skipped:", e));   // off on this device: 設定's 通知
  }

  // openSession()/openAuthView() write their state to location.hash
  // precisely so a reload (browser's own, or aiza's #reload-btn/header-
  // swipe) can return here instead of always landing back on the session
  // list -- this reads it back, both right after init() and on every
  // later "hashchange" (below). The hashchange case is what a push
  // notification's click needs: sw.js's client.navigate() changes an
  // already-open client's hash without reloading the page (a same-
  // document, fragment-only navigation), so nothing short of a listener
  // here would ever notice and actually open the session (2026-08-16, at
  // the user's request -- before this, clicking the notification moved
  // the address bar but left whatever view was already on screen alone).
  // #issue=owner/repo%23n (the deployment notes): the link a GitHub issue
  // carries. Asks before starting anything -- the link sits in an issue
  // anyone can read, and what it starts is Claude in this viewer's own devbox.
  async function startIssueSession(ref) {
    let info;
    try {
      info = await api(`/issue?ref=${encodeURIComponent(ref)}`);
    } catch (e) {
      ui.toast(t("app.could_not_read_issue_err", { err: e.message }), { error: true });
      return;
    }
    if (info.sessions.length) {
      if (!(await ui.confirm(t("app.session_issue_already_running_open")))) return;
      const meta = (await refreshSessions()).find((s) => s.id === info.sessions[0]);
      if (meta) chatNow.open(meta);
      return;
    }
    const repo = info.ref.split("/")[1].split("#")[0];
    if (!info.cloned) {
      ui.toast(t("app.sandhome_repo_does_not_exist", { repo }), { error: true });
      return;
    }
    const lines = [
      `#${info.number} ${info.title}`,
      `Status: ${info.status || "-"} / Worker: ${info.worker || "-"} / ${t("common.assignees")}: ${info.assignees.join(", ") || "-"}`,
    ];
    if (info.state !== "OPEN") lines.push(t("app.issue_closed"));
    else if (info.status !== "Ready" && info.status !== "In progress") lines.push(t("app.status_not_ready"));
    lines.push(t("app.start_claude_in_issues_worktree", { repo, n: info.number }));
    // The start screen (the deployment notes 段3): Claude in the devbox, named
    // after the issue, linked to it -- nothing starts until 開始. The issue's
    // own session (its worktree) is Claude in the devbox only.
    ui.start.open({
      title: `#${info.number} ${info.title}`.slice(0, 80), kind: "claude", place: "dev",
      note: "🔗 " + lines.join("\n"),
      prepare(body) { if (body.preset === "claude-tui" || body.preset === "claude-chat") { body.preset = "claude-tui"; body.issue = info.ref; } },
    });
  }

  // The desk (the deployment notes): a popup with two ways in (2026-11-27, the
  // user) -- 📮 a report, 🚀 a deploy request naming
  // a branch or an open pull request of the session's repository, which the
  // backend resolves as this user (GET /desk/choices, POST /desk/report
  // {kind, pick}). From the other host the report comes here as
  // #desk&t=<text>&ref=<host/user/kind/session>[&pos][&c=<{repo, sha}>&l=<what>]
  // (that host resolved the commit) and is sent from this popup.
  // Nothing written is dropped without a word: closing keeps a draft (this
  // browser), a refused send keeps the popup open with why.
  const DESK_DRAFTS = "aiza-desk-drafts";
  function deskDrafts() {
    try { return JSON.parse(localStorage.getItem(DESK_DRAFTS) || "{}") || {}; } catch (e) { return {}; }
  }
  function deskDraftSet(key, v) {
    const d = deskDrafts();
    if (v && v.text && v.text.trim()) d[key] = v; else delete d[key];
    try { localStorage.setItem(DESK_DRAFTS, JSON.stringify(d)); } catch (e) { /* storage blocked: the popup keeps it while open */ }
  }
  let deskEl = null;
  function deskBuild() {
    if (deskEl) return deskEl;
    deskEl = document.createElement("div");
    deskEl.id = "desk-modal";
    deskEl.className = "aiza-pop";
    deskEl.hidden = true;
    deskEl.innerHTML = `<div class="box" role="dialog" aria-modal="true">
      <div class="desk-head"><span>${appIcHTML(appIcon.desk, "📮")} ${escapeHtml(t("app.desk_title"))}</span><button type="button" class="close" aria-label="close">${appIcHTML(appIcon.close, "✕")}</button></div>
      <div class="desk-tabs tabs" role="tablist"><button type="button" class="tab-item" role="tab" data-kind="report">${appIcHTML(appIcon.desk, "📮")} ${escapeHtml(t("app.desk_report_tab"))}</button><button type="button" class="tab-item" role="tab" data-kind="deploy">${appIcHTML(appIcon.deploy, "🚀")} ${escapeHtml(t("app.desk_deploy_tab"))}</button></div>
      <p class="desk-hint"></p>
      <textarea class="desk-text" rows="5"></textarea>
      <div class="desk-deploy"><label class="desk-pick-label"></label><select class="desk-pick"></select><p class="desk-pick-note"></p></div>
      <p class="desk-err" hidden></p>
      <div class="desk-actions"><span class="desk-keep">${escapeHtml(t("app.desk_closing_keeps_draft"))}</span><button type="button" class="desk-send">${escapeHtml(t("app.desk_send"))}</button></div>
    </div>`;
    document.body.appendChild(deskEl);
    return deskEl;
  }

  function deskReport({ session, ref, pos, text, commit, label } = {}) {
    const el = deskBuild();
    const $ = (q) => el.querySelector(q);
    let c = null;
    try { c = commit ? JSON.parse(commit) : null; } catch (e) { c = null; }
    const key = session ? `s:${session}` : `r:${ref || ""}`;
    const draft = deskDrafts()[key];
    let kind = draft && draft.kind ? draft.kind : c ? "deploy" : "report";
    let choices = null;   // GET /desk/choices, once, for a session
    const textEl2 = $(".desk-text"), pickEl = $(".desk-pick"), errEl = $(".desk-err");
    textEl2.value = draft ? draft.text : (text || "");
    errEl.hidden = true;
    const keep = () => deskDraftSet(key, { text: textEl2.value, kind });
    function close() { keep(); el.hidden = true; el.onclick = null; }
    function showKind() {
      for (const b of el.querySelectorAll(".desk-tabs button")) b.classList.toggle("on", b.dataset.kind === kind);
      $(".desk-hint").textContent = t(kind === "deploy" ? "app.desk_deploy_hint" : "app.desk_report_hint");
      textEl2.placeholder = t(kind === "deploy" ? "app.desk_deploy_placeholder" : "app.desk_report_placeholder");
      $(".desk-deploy").hidden = kind !== "deploy";
      if (kind === "deploy") fillPick();
    }
    function fillPick() {
      const note = $(".desk-pick-note"), lab = $(".desk-pick-label");
      pickEl.replaceChildren();
      if (c) {   // from the other host: that host resolved it
        lab.textContent = t("app.desk_commit_from_other_host");
        const o = document.createElement("option");
        o.value = "c";
        o.textContent = `${label ? label + " — " : ""}${c.repo || ""} ${String(c.sha || "").slice(0, 10)}`;
        pickEl.appendChild(o);
        pickEl.disabled = true;
        note.textContent = "";
        return;
      }
      pickEl.disabled = false;
      lab.textContent = t("app.desk_pick_what");
      if (!session) { window.aizaI18n.fill(note, t("app.desk_deploy_needs_session")); return; }
      if (!choices) {
        note.textContent = t("app.desk_reading_branches");
        api(`/desk/choices?session=${encodeURIComponent(session)}`).then((r) => { choices = r; if (kind === "deploy" && !el.hidden) fillPick(); })
          .catch((e) => { choices = { branches: [], pulls: [], note: e.message }; if (kind === "deploy" && !el.hidden) fillPick(); });
        return;
      }
      const ph = document.createElement("option");
      ph.value = ""; ph.textContent = t("app.desk_choose");
      pickEl.appendChild(ph);
      const group = (name, rows, mk) => {
        if (!rows.length) return;
        const g = document.createElement("optgroup");
        g.label = name;
        for (const r of rows) { const o = document.createElement("option"); [o.value, o.textContent] = mk(r); g.appendChild(o); }
        pickEl.appendChild(g);
      };
      group(t("app.desk_pulls"), choices.pulls || [], (p) => [`pull:${p.number}`, `#${p.number} ${p.title} (${p.branch})`]);
      group(t("app.desk_branches"), choices.branches || [], (b) => [`branch:${b.name}`,
        `${b.name}${b.current ? " ★" : ""} — ${b.subject} (${b.sha.slice(0, 7)})`]);
      note.textContent = [choices.note, choices.pulls_note].filter(Boolean).join(" ") || (choices.repo ? choices.repo : "");
    }
    async function send() {
      const v = textEl2.value.trim();
      errEl.hidden = true;
      if (!v) { errEl.textContent = t("app.desk_write_something"); errEl.hidden = false; return; }
      const body = { text: v, kind };
      let what = "";
      if (session) {
        body.session = session;
        if (kind === "deploy") {
          const p = pickEl.value;
          if (!p) { errEl.textContent = t("app.desk_choose_first"); errEl.hidden = false; return; }
          body.pick = p.startsWith("pull:") ? { pull: Number(p.slice(5)) } : { branch: p.slice(7) };
          what = pickEl.selectedOptions[0] ? pickEl.selectedOptions[0].textContent : "";
          body.label = p.startsWith("pull:") ? `#${p.slice(5)}` : p.slice(7);
        }
      } else if (ref) {
        body.ref = ref;
        if (pos) body.pos = pos;
        if (kind === "deploy") {
          if (!c) { window.aizaI18n.fill(errEl, t("app.desk_deploy_needs_session")); errEl.hidden = false; return; }
          body.commit = commit;
        }
      } else if (kind === "deploy") {
        window.aizaI18n.fill(errEl, t("app.desk_deploy_needs_session")); errEl.hidden = false; return;
      }
      const btn = $(".desk-send");
      const r = await ui.busy(btn, api("/desk/report", {   // 処理中 (the deployment notes)
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }), { say: false }).catch((e) => ({ error: e.message }));
      if (r.error) { errEl.textContent = t("app.could_not_send_desk_err", { err: r.error }); errEl.hidden = false; return; }
      deskDraftSet(key, null);
      el.hidden = true; el.onclick = null;
      if (r.desk_url) { location.href = r.desk_url; return; }
      ui.toast(kind === "deploy" ? t("app.desk_deploy_sent", { what }) : t("app.sent_desk_follow_under_ai"));
    }
    for (const b of el.querySelectorAll(".desk-tabs button")) b.onclick = () => { kind = b.dataset.kind; errEl.hidden = true; keep(); showKind(); };
    $(".close").onclick = close;
    $(".desk-send").onclick = send;
    el.onclick = (e) => { if (e.target === el) close(); };
    el.hidden = false;
    showKind();
    textEl2.focus();
  }

  async function applyHash(saved = null) {
    ui.drawer.cancelChatLoad();
    const hashId = saved ? saved.id : location.hash.slice(1);
    if (hashId === "desk" || hashId.startsWith("desk&")) {
      setHash(""); // one-shot
      const q = new URLSearchParams(hashId.slice(5));
      deskReport({ ref: q.get("ref") || undefined, pos: q.get("pos") || undefined, text: q.get("t") || "",
                   commit: q.get("c") || undefined, label: q.get("l") || undefined });
      return;
    }
    if (hashId.startsWith("issue=")) {
      setHash(""); // one-shot: a reload must not offer to start it again
      await refreshSessions();
      await startIssueSession(decodeURIComponent(hashId.slice("issue=".length)));
      return;
    }
    if (hashId.startsWith("tree=")) {
      // A jump's place (the deployment notes): the tree at that branch. Its entry keeps the address it was
      // reached by (Back and Forward come to it again), the tree drawing the tab's own over it.
      const at = location.href, st = history.state;
      jumpToTree(decodeURIComponent(hashId.slice("tree=".length)));
      if (location.href !== at) history.replaceState(st, "", at);
      return;
    }
    if (hashId.startsWith("folder=")) {
      // A folder of the list (the deployment notes; was the ⋯ 「📁 フォルダ」's button): the list, the folder
      // opened and in sight.
      const fid = decodeURIComponent(hashId.slice("folder=".length));
      const at = location.href, st = history.state;
      if (pageNow() === "auth" || ui.get().tab !== "work" || (ui.get().view !== "tree" && ui.get().view !== "ball")) ui.tabs.show("work", "tree");
      if (location.href !== at) history.replaceState(st, "", at);
      await refreshSessions().catch(() => null);
      const row = ui.names.showFolder(fid);
      if (row) { row.scrollIntoView({ block: "center" }); row.classList.add("search-flash"); }
      return;
    }
    if (hashId.startsWith("open=")) {
      // A path to open in this page (2026-12-05: a push's /email/#<item> from another origin, as the backend's
      // app_link writes it): the extension that takes such links opens it here (the new-mail tab at that item),
      // with the page's header. One-shot.
      setHash("");
      openPath(decodeURIComponent(hashId.slice("open=".length)));
      return;
    }
    if (hashId.startsWith("set=")) {
      // A fold of 設定 (2026-12-18): the page, that fold open and in sight (settings.js).
      openAuthView();
      window.aizaSettingsFold.open(decodeURIComponent(hashId.slice("set=".length)));
      return;
    }
    if (hashId === "auth") {
      // Unconditional, not "only if not already showing": openAuthView()
      // is idempotent (setHash() inside it uses replaceState, so it can't
      // re-trigger this same listener), and this path only ever runs from
      // init() or an externally-driven hashchange in the first place.
      openAuthView();
      return;
    }
    // No hash on 設定 or an extension's tab: that tab (the deployment notes).
    if (!hashId && ui.get().tab === "settings") { openAuthView(); return; }
    if (!hashId && ui.get().tab !== "work") { ui.tabs.show(ui.get().tab); return; }
    if (!hashId || hashId.startsWith("machine=")) {
      // A machine's list: leave 設定 if it was showing, as picking a
      // machine in the menu does (applyMachineFilter).
      // An open session is closed by then: every hash move is a popstate
      // first, and that one closes it (pushSessionHistory).
      if (pageNow() === "auth") showPage("list");
      if (ui.get().tab === "work" && ui.get().view === "search") {
        // 探す's 状態, of the machine named (search.js); where a new chat starts stays as it is
        ui.search.machine.read();
        if (hashId) { await refreshSessions(); ui.search.machine.draw(); return; }
      }
      selectMachine(hashId ? decodeURIComponent(hashId.slice("machine=".length)) : "local");
      await refreshSessions({ first: true });
      return;
    }
    if (hashId === chatNow.id) {
      if (pageNow() !== "chat") ui.drawer.hide();
      ui.revealPage();
      return;
    } // already there
    const pending = ui.drawer.beginChatLoad();
    try {
      // Not when the user has gone elsewhere (or a newer hash came) while the list loaded.
      const still = ui.ticket(), newest = ui.ticket("hash");
      // A reload on #<id> (the deployment notes, 2026-12-06, the user): that
      // session first (GET /sessions?id=), the whole list behind it. Not one's own (shared with
      // one) or not found: through the list, as before.
      let meta = null;
      const restoreUrl = location.href;
      const current = () => still() && newest() && (!saved || location.href === restoreUrl);
      if (!listLoaded && !saved?.owner) {
        meta = await api(`/sessions?id=${encodeURIComponent(hashId)}`)
          .then((r) => (r.sessions || []).find((s) => s.id === hashId && !s.owner) || null, () => null);
        if (!pending.isConnected || !current()) { ui.revealPage(); return; }
      }
      const behind = !!meta;
      if (!meta) {
        const sessions = await refreshSessions();
        if (!pending.isConnected || !current()) { ui.revealPage(); return; }
        meta = sessions.find((s) => s.id === hashId && (!saved || (s.owner || null) === saved.owner));
      }
      // a locked one through the passkey, as a tap on its row (U4: opened in another window)
      if (meta) {
        const restoreList = () => {
          if (!ui.drawer.wide() && saved?.listOpen === true && chatNow.id === saved.id && chatNow.owner === saved.owner &&
              !ui.drawer.visible()) ui.drawer.show();
          // the left pane's own tab, with what it reads when it opens (the lists are there already)
          const { tab, view } = ui.get();
          if (saved && ui.drawer.wide() && chatNow.id === saved.id && ui.drawer.visible() &&
              !(tab === "work" && (view === "tree" || view === "ball" || view === "search"))) ui.tabs.back();
        };
        if (meta.locked) Promise.resolve(openLockedSession(meta, saved ? current : null))
          .then(restoreList).finally(ui.revealPage);
        else {
          chatNow.open(meta);
          restoreList();
        }
        if (behind) refreshSessions().catch(() => {});   // the list, once its chat is on its way
      } else {
        // An unavailable bookmark quietly falls back to the list. A transient
        // sharing outage must not discard the bookmark.
        if (saved) return;
        // A link to a session this list does not have (deleted, no longer
        // shared, or on the other host): say so rather than show the list as
        // if that was where the link led.
        ui.revealPage();
        setHash("");
        ui.toast(t("common.cannot_see_session_no_longer"), { error: true });
      }
    } finally {
      pending.remove();   // a later selection has its own status
    }
  }

  // p as the browser reads it, or null when that is not a path of this site: a tab or a line's end in an address
  // is dropped and "\\" is a "/", so "/<tab>/other.example" is another site (#open= comes from the address).
  function sitePath(p) {
    if (typeof p !== "string" || !p.startsWith("/")) return null;
    try {
      const u = new URL(p, location.origin);
      const path = u.pathname + u.search + u.hash;
      return u.origin === location.origin && !path.startsWith("//") ? path : null;
    } catch (e) { return null; }
  }
  // A path of this site to show in this page: an extension's link (aizaExt links) opens it here; else the path itself.
  async function openPath(p) {
    p = sitePath(p);
    if (!p) return;
    await extLoaded;
    const open = window.aizaExt.linkHandler(p);
    if (open) open(p);
    else location.assign(`${window.aizaBase}${p}`);
  }

  // A plain click on a link an extension handles (aizaExt links): its own
  // way of opening it, not the browser's.
  document.addEventListener("click", (e) => {
    const a = e.target.closest && e.target.closest("a[href]");
    if (!a || !plainClick(e)) return;
    const open = window.aizaExt.linkHandler(a.getAttribute("href"), a);
    if (!open) return;
    e.preventDefault();
    open(a.getAttribute("href"));
  });

  // A jump's place, or Back/Forward to one (page.js route): what the hash names.
  window.addEventListener("aiza-route", () => { applyHash(); });
  window.addEventListener("hashchange", () => {
    // The hashchange of a Back from a session: its popstate did it all.
    if (!takePopped()) applyHash();
  });
  // sw.js's notificationclick posts {type: "open-session"} to an already-open
  // window rather than relying on WindowClient.navigate(), which not every
  // browser has (iOS Safari) -- 2026-10-04, at the user's request.
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.addEventListener("message", (e) => {
      const d = e.data || {};
      if (d.type === "open-session" && typeof d.session_id === "string" && /^[a-f0-9]{8,32}$/.test(d.session_id)) {
        setHash(d.session_id);
        applyHash();
      }
      if (d.type === "open-path" && typeof d.path === "string") openPath(d.path);
    });
  }

  init();

// Someone allowed to open this user's Email box's browser screen (the deployment notes, 2026-12-11): a bar at the top
// while the grant is live and its screen was started, saying so while they are on it.
// Since 2026-12-11 (everyone, with the owner's leave): a request's card here -- the asker's reason (their words,
// as text only), the warnings, [1時間] [今日いっぱい] [許可しない] (allowing needs this user's host passkey window) --
// and [取り消す] on a live grant. The settings card offers it first and asks others (boxViewCard).
const BOX_VIEW_WARN = ["box_view.warn_profile", "box_view.warn_keys", "box_view.warn_stop"];
function boxViewEl(tag, text, cls) {
  const e = document.createElement(tag);
  if (text != null) e.textContent = text;
  if (cls) e.className = cls;
  return e;
}
function boxViewUntil(ts) {
  const d = new Date(ts * 1000), n = new Date();
  const hm = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === n.toDateString() ? hm : `${d.getMonth() + 1}/${d.getDate()} ${hm}`;
}
async function boxViewPost(what, body) {
  const go = () => api(`/box-view/${what}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  return what === "revoke" || body.choice === "deny" ? go() : withUnlockRetry(go);
}
const boxViewHooks = [];
async function boxViewRefresh() {
  let r = null;
  try { r = await api("/box-view/status"); } catch (e) { r = null; }
  for (const f of boxViewHooks) f(r);
}
function boxViewRevokeBtn(v) {
  const b = boxViewEl("button", t("box_view.revoke"), "box-view-btn");
  b.type = "button";
  b.addEventListener("click", async () => {
    if (!confirm(t("box_view.revoke_confirm", { name: v.name }))) return;
    b.disabled = true;
    try { await boxViewPost("revoke", { viewer: v.viewer }); } catch (e) { alert(e.message); }
    boxViewRefresh();
  });
  return b;
}
(function boxViewBar() {
  const bar = document.createElement("div");
  bar.id = "box-view-bar"; bar.hidden = true;
  document.body.prepend(bar);
  boxViewHooks.push((r) => {
    const rows = (r && r.viewers) || [], asks = (r && r.asks) || [];
    bar.hidden = !rows.length && !asks.length;
    const out = rows.map((v) => {
      const p = boxViewEl("div");
      const words = t(v.looking ? "box_view.looking" : "box_view.may_open", { name: v.name, until: boxViewUntil(v.expires_ts) });
      if (words.startsWith("📺 ")) p.append(window.aizaIcons.ic(appIcon.boxBrowser, "📺"), words.slice("📺".length), " ");
      else p.textContent = words + " ";
      p.append(boxViewRevokeBtn(v));
      return p;
    });
    for (const a of asks) {
      const c = boxViewEl("div", null, "box-view-ask");
      const head = boxViewEl("div", null, "box-view-ask-head");
      const words = t("box_view.asks", { name: a.name });
      if (words.startsWith("📺 ")) head.append(window.aizaIcons.ic(appIcon.boxBrowser, "📺"), words.slice("📺".length));
      else head.textContent = words;
      c.append(head);
      if (a.reason) c.append(boxViewEl("div", t("box_view.reason", { reason: a.reason }), "box-view-reason"));
      for (const k of BOX_VIEW_WARN) c.append(boxViewEl("div", "・" + t(k, { name: a.name }), "box-view-warn"));
      const btns = boxViewEl("div");
      for (const [choice, key] of [["1h", "box_view.allow_1h"], ["today", "box_view.allow_today"], ["deny", "box_view.deny"]]) {
        const b = boxViewEl("button", t(key), "box-view-btn");
        b.type = "button";
        b.addEventListener("click", async () => {
          b.disabled = true;
          try { await boxViewPost("answer", { viewer: a.viewer, choice }); } catch (e) { if (!e.unlockFailed) alert(e.message); }
          boxViewRefresh();
        });
        btns.append(b);
      }
      c.append(btns);
      out.push(c);
    }
    bar.replaceChildren(...out);
  });
  boxViewRefresh();
  setInterval(() => { if (!document.hidden) boxViewRefresh(); }, 30000);
})();
(function boxViewCard() {
  const card = document.getElementById("box-view-card");
  if (!card) return;
  let people = null;
  boxViewHooks.push(async (r) => {
    const out = [];
    if (r && r.has_box) {
      out.push(boxViewEl("div", t("box_view.offer_head"), "set-row"));
      for (const v of r.grants || []) {
        const row = boxViewEl("div", t("box_view.granted", { name: v.name, until: boxViewUntil(v.expires_ts) }) + " ", "set-note");
        row.append(boxViewRevokeBtn(v));
        out.push(row);
      }
      if (people === null) {
        try { people = ((await api("/box-view/people")) || {}).people || []; } catch (e) { people = []; }
      }
      const sel = boxViewEl("select");
      sel.append(boxViewEl("option", t("box_view.pick_person")));
      sel.firstChild.value = "";
      for (const p of people) { const o = boxViewEl("option", p.name); o.value = p.user; sel.append(o); }
      const row = boxViewEl("div", null, "set-row");
      row.append(sel);
      for (const [choice, key] of [["1h", "box_view.allow_1h"], ["today", "box_view.allow_today"]]) {
        const b = boxViewEl("button", t(key), "box-view-btn");
        b.type = "button";
        b.addEventListener("click", async () => {
          if (!sel.value) return;
          const name = sel.selectedOptions[0].textContent;
          if (!confirm(t("box_view.offer_confirm", { name }) + "\n" + BOX_VIEW_WARN.map((k) => "・" + t(k, { name })).join("\n"))) return;
          b.disabled = true;
          try { await boxViewPost("offer", { viewer: sel.value, choice }); } catch (e) { if (!e.unlockFailed) alert(e.message); }
          b.disabled = false;
          boxViewRefresh();
        });
        row.append(b);
      }
      out.push(row);
    }
    const a = boxViewEl("a", t("box_view.ask_others"));
    a.href = `${window.aizaBase}/agents/box-view`;
    a.target = "_blank"; a.rel = "noopener";
    const ra = boxViewEl("div", null, "set-row");
    ra.append(a);
    out.push(ra);
    card.replaceChildren(...out);
  });
})();
