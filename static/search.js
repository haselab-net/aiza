// The chat search (aiza): the 🔍 on the list, the hits, opening one.
//
// One of the page's own scripts (the deployment notes): one global scope
// with the others, loaded after voice.js and before app.js, in this order:
// form, settings, keys, api, links, search, sessionops, compose. What runs
// here at load uses only this file and the earlier ones. Moved out of
// app.js 2026-11-24 as it was; the indentation is app.js's.
"use strict";

  const { ICON: searchIcon, ic: searchIc, labelNodes: searchLabelNodes } = window.aizaIcons;

  // ---- chat search (2026-10-11, at the user's request) ----------------------
  //
  // GET /search scans this user's own sessions' chat logs (aiza-backend's
  // search_events), and GET /shared/<owner>/search, once per owner who
  // shares something with this user, the sessions shared with them -- the
  // owner's backend applies the same shared_with check as opening one.
  // host/root/Email sessions only while this browser has their passkey
  // window (the reply counts the skipped ones). Tapping a hit opens that
  // session and jumps to the message (openSession's jumpSeq).
  const searchPanelEl = document.getElementById("search-panel");
  const searchInputEl = document.getElementById("search-input");
  const searchStatusEl = document.getElementById("search-status");
  const searchResultsEl = document.getElementById("search-results");
  const SEARCH_TYPE_LABEL = { user_message: t("common.me"), agent_output: "AI", agent_thinking: t("search.ai_thinking"), system: t("search.system") };

  // ---- 探す: open / closed, 名前 / 全文 (2026-11-29, the user) --------------------------
  // The field is in the tabs' row (#search-bar, sticky with it); while open,
  // #view-list shows only 探す (the class "searching"), and closing puts the
  // list back where it was scrolled to.
  const searchBarEl = document.getElementById("search-bar");
  const nameResultsEl = document.getElementById("name-results");
  const searchListEl = document.getElementById("view-list");
  let searchMode = "state";
  const stateResultsEl = document.getElementById("state-results");
  const stateOptsEl = document.getElementById("state-opts");
  const stateDaysEl = document.getElementById("state-days");
  // 誰の番 / 動いていない期間: as the 人の番 and 止まり tabs kept them in this browser.
  try { const d = localStorage.getItem("aiza-stale-days"); if ([...stateDaysEl.options].some((o) => o.value === d)) stateDaysEl.value = d; } catch (e) {}
  function drawState() {
    // opened at load (/work/search): the to-do page's parts (app.js) are there once the page has loaded
    if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", drawState, { once: true }); return; }
    if (searchMode !== "state" || searchPanelEl.hidden) return;
    ui.stateView.open(stateResultsEl, { q: "", days: +stateDaysEl.value, machine: searchMachine });
  }
  // 状態 of one machine's chats (2026-12-26, the user): its address is
  // /work/search#machine=<name> ("local": this host), read by applyHash (app.js); × takes it off.
  const machineOfHash = () => {
    const m = /^#machine=(.+)$/.exec(location.hash);
    let name = "";
    try { name = m ? decodeURIComponent(m[1]) : ""; } catch (e) {}
    return /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(name) ? name : null;
  };
  let searchMachine = null;
  function drawMachine() {
    const box = document.getElementById("state-machine");
    box.textContent = "";
    if (!searchMachine) return;
    const b = document.createElement("button");
    b.type = "button";
    b.className = "btn btn-outline btn-sm";
    b.append(t("search.machine_is", { m: ui.machineLabel(searchMachine) }), " ×");
    b.title = t("search.machine_off");
    b.addEventListener("click", () => ui.tabs.show("work", "search"));
    box.appendChild(b);
  }
  function setMachineOnly(m) {
    const was = searchMachine;
    searchMachine = m;
    drawMachine();
    if (searchPanelEl.hidden) return;
    if (m && searchMode !== "state") setSearchMode("state", false);   // (the mode last used stays the browser's)
    else if (m || was) drawState();
  }
  stateDaysEl.addEventListener("change", () => { try { localStorage.setItem("aiza-stale-days", stateDaysEl.value); } catch (e) {} drawState(); });
  // The one last used, as this browser keeps it (read at each opening: another tab may have changed it).
  function storedSearchMode() {
    try { const m = localStorage.getItem("aiza-search-mode"); return m === "full" || m === "name" || m === "work" ? m : "state"; } catch (e) { return searchMode; }
  }
  let searchScrollBack = 0;
  function setSearchMode(m, keep = true) {
    searchMode = m;
    ui.ticket("search");   // an answer still on its way was for the tab left
    if (keep) try { localStorage.setItem("aiza-search-mode", m); } catch (e) {}
    for (const b of searchBarEl.querySelectorAll("[data-mode]")) {
      const on = b.dataset.mode === m;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    }
    searchBarEl.classList.toggle("name-mode", m !== "full");
    stateOptsEl.hidden = m !== "state";
    document.getElementById("search-form").style.display = m === "state" ? "none" : "";   // 状態 has no field: its list is 番ごと
    stateResultsEl.hidden = m !== "state";
    if (m !== "state") ui.stateView.close();
    searchInputEl.placeholder = t(m === "full" ? "index.search_chats_separate_words_spaces" : m === "work" ? "search.work_placeholder" : "search.name_placeholder");
    searchStatusEl.textContent = "";
    nameResultsEl.textContent = "";
    searchResultsEl.textContent = "";
    searchResultsEl.setAttribute("aria-labelledby", m === "work" ? "search-tab-work" : "search-tab-full");
    if (m === "name") runNameSearch(searchInputEl.value.trim());
    if (m === "work") runWorkSearch();
    if (m === "state") drawState();
  }
  function setSearchOpen(open, back = null) {
    if (open === !searchPanelEl.hidden) return;
    if (open) {
      searchScrollBack = typeof back === "number" ? back : searchListEl.scrollTop;   // page.js reads it before the view changes
      searchPanelEl.hidden = false;
      searchBarEl.hidden = false;
      searchListEl.classList.add("searching");
      searchListEl.scrollTop = 0;
      setSearchMode(searchMachine ? "state" : storedSearchMode(), !searchMachine);
      if (searchMode !== "state") searchInputEl.focus();
    } else {
      searchPanelEl.hidden = true;
      searchBarEl.hidden = true;
      searchListEl.classList.remove("searching");
      ui.stateView.close();
      ui.ticket("search");
      searchResultsEl.textContent = searchStatusEl.textContent = "";   // no hit stays in the page, unseen
      searchMachine = null;
      drawMachine();
      searchListEl.scrollTop = searchScrollBack;
    }
    if (ui.syncTreeTabs) ui.syncTreeTabs();
    // 探す is a view of its own (/work/search): closed from inside (a found tree item), the tree is where it goes.
    if (!open && ui.get().tab === "work" && ui.get().view === "search") ui.tabs.show("work", "tree");
  }
  ui.search = { open: (back) => setSearchOpen(true, back), close: () => setSearchOpen(false), isOpen: () => !searchPanelEl.hidden,
    // the machine its 状態 is narrowed to: as the address says, none, or drawn again (the machines' names are in)
    machine: { read: () => setMachineOnly(machineOfHash()), off: () => setMachineOnly(null), draw: () => setMachineOnly(searchMachine) },
    hash: () => (searchMachine ? `machine=${encodeURIComponent(searchMachine)}` : "") };
  // Opened at /work/search itself (page.js could not open it before this file ran).
  if (ui.get().tab === "work" && ui.get().view === "search") { searchMachine = machineOfHash(); setSearchOpen(true); }
  document.getElementById("search-toggle-btn").addEventListener("click", () => setSearchOpen(searchPanelEl.hidden));
  searchBarEl.querySelector(".search-modes").addEventListener("click", (e) => {
    const b = e.target.closest("[data-mode]");
    if (b && b.dataset.mode !== searchMode) { setSearchMode(b.dataset.mode); if (searchMode !== "state") searchInputEl.focus(); }
  });
  searchInputEl.addEventListener("input", () => { if (searchMode === "name") runNameSearch(searchInputEl.value.trim()); else if (searchMode === "work") workSoon(250); else drawState(); });

  // The row found, marked once it is drawn (the tree draws after its data and folds change).
  function flashWhenDrawn(sel, tries = 20) {
    const el = document.querySelector(sel);
    if (el) { el.classList.remove("search-flash"); void el.offsetWidth; el.classList.add("search-flash"); return; }
    if (tries > 0) setTimeout(() => flashWhenDrawn(sel, tries - 1), 50);
  }
  // 名前: only what the page already has (no server), as it is typed.
  // Every word (spaces between) must be in the name, as 全文.
  // Open ones first, then the finished / archived ones (marked ✓ / 🗄).
  const NAME_MAX = 100;
  // Keep this page's section state while each keystroke replaces the result DOM.
  const nameSectionOpen = new Map();
  function runNameSearch(q) {
    nameResultsEl.textContent = "";
    const terms = q.toLowerCase().split(/\s+/).filter(Boolean);
    if (!terms.length) { searchStatusEl.textContent = ""; return; }
    const hit = (x) => { const l = x.toLowerCase(); return terms.every((w) => l.includes(w)); };
    const compareCodePoints = (a, b) => {
      const aa = Array.from(a, (c) => c.codePointAt(0)), bb = Array.from(b, (c) => c.codePointAt(0));
      for (let i = 0; i < Math.min(aa.length, bb.length); i++) if (aa[i] !== bb[i]) return aa[i] - bb[i];
      return aa.length - bb.length;
    };
    const secondaryName = (kind, x) => {
      const path = kind !== "session" && x.path && x.path.length ? x.path.join(" / ") : "";
      return { path, owner: x.owner || "" };
    };
    // Per kind: open before done/archived, then first-word prefix before middle matches; compare names
    // themselves in Unicode code-point order. Only identical names use raw path / owner as a stable tie-break.
    const ordered = (kind, list, nameOf) => list.sort((a, b) => {
      const closed = Number(!!a.closed) - Number(!!b.closed);
      if (closed) return closed;
      const prefix = Number(!nameOf(a).toLowerCase().startsWith(terms[0]))
        - Number(!nameOf(b).toLowerCase().startsWith(terms[0]));
      const name = compareCodePoints(nameOf(a), nameOf(b));
      const sa = secondaryName(kind, a), sb = secondaryName(kind, b);
      return prefix || name || compareCodePoints(sa.path, sb.path) || compareCodePoints(sa.owner, sb.owner);
    });
    const items = ordered("tree", (ui.trees.nameItems ? ui.trees.nameItems() : []).filter((n) => hit(n.title))
      .map((n) => ({ ...n, closed: n.done || n.rootDone })), (x) => x.title);
    const sessions = ordered("session", ui.names.sessions().filter((x) => hit(x.label)).map((x) => ({ ...x, closed: x.archived })), (x) => x.label);
    const folders = ordered("folder", ui.names.folders().filter((f) => hit(f.name)).map((x) => ({ ...x, closed: x.archived })), (x) => x.name);
    const n = items.length + sessions.length + folders.length;
    searchStatusEl.textContent = n ? t("common.n_hits", { n }) : t("common.nothing_found");
    const section = (kind, key, list, row) => {
      if (!list.length) return;
      const open = nameSectionOpen.get(kind) ?? true;
      const group = document.createElement("div");
      group.className = "name-section";
      const panelId = `name-section-${kind}`;
      const h = document.createElement("button");
      h.type = "button";
      h.className = "name-sec fold-row";
      h.id = `${panelId}-toggle`;
      h.setAttribute("aria-expanded", String(open));
      h.setAttribute("aria-controls", panelId);
      const icon = document.createElement("span");
      icon.className = "ficon";
      icon.setAttribute("aria-hidden", "true");
      icon.appendChild(kind === "folders" ? searchIc(searchIcon.folder, "📁")
        : kind === "sessions" ? searchIc(searchIcon.reference, "💬") : searchIc(searchIcon.workTree, "🌳"));
      const toggle = document.createElement("span");
      toggle.className = "ftog";
      toggle.appendChild(open ? searchIc(searchIcon.foldOpen, "▼") : searchIc(searchIcon.foldClosed, "▶"));
      icon.appendChild(toggle);
      h.appendChild(icon);
      const title = document.createElement("span");
      title.className = "fold-name";
      title.textContent = t(key);
      const count = document.createElement("span");
      count.className = "fold-n";
      count.textContent = `(${list.length})`;
      h.append(" ", title, " ", count);
      group.appendChild(h);
      const panel = document.createElement("div");
      panel.className = "name-section-rows";
      panel.id = panelId;
      panel.setAttribute("role", "region");
      panel.setAttribute("aria-labelledby", h.id);
      panel.hidden = !open;
      group.appendChild(panel);
      nameResultsEl.appendChild(group);
      for (const x of list.slice(0, NAME_MAX)) {
        const el = document.createElement("div");
        el.className = "name-hit" + (x.closed ? " closed" : "");
        row(el, x);
        panel.appendChild(el);
      }
    };
    if (!nameResultsEl.dataset.foldHandler) {
      nameResultsEl.dataset.foldHandler = "true";
      nameResultsEl.addEventListener("click", (e) => {
        const button = e.target.closest("button.name-sec");
        if (!button || !nameResultsEl.contains(button)) return;
        const kind = button.getAttribute("aria-controls").slice("name-section-".length);
        const open = button.getAttribute("aria-expanded") !== "true";
        nameSectionOpen.set(kind, open);
        button.setAttribute("aria-expanded", String(open));
        button.querySelector(".ftog").replaceChildren(open ? searchIc(searchIcon.foldOpen, "▼") : searchIc(searchIcon.foldClosed, "▶"));
        document.getElementById(button.getAttribute("aria-controls")).hidden = !open;
      });
    }
    // The ⋯ of the same kind of row in the list or the tree (2026-12-03, the user),
    // at the row's right; another person's session has none, as in the list.
    const withMenu = (el, kind, x) => {
      const box = document.createElement("div");
      box.className = "name-main";
      while (el.firstChild) box.appendChild(el.firstChild);
      el.appendChild(box);
      if (kind === "tree") {
        const m = document.createElement("span");
        m.className = "name-menu";
        el.appendChild(m);
        if (ui.trees.menuInto) ui.trees.menuInto(m, x.id);
        // its menu (drawn by tree.js when its ≡ opens it) on top too, under or above its ≡ (ui.floatMenu)
        new MutationObserver(() => {
          const tm = m.querySelector(".tmenu"), b = m.querySelector("button");
          if (tm && b && !tm.classList.contains("menu-float")) ui.floatMenu(b, tm);
        }).observe(m, { childList: true, subtree: true });
        return;
      }
      const got = ui.names.rowMenu ? ui.names.rowMenu(kind, x) : null;
      if (!got) return;
      el.append(...got);
      // opened, on top of the results and the page, not under them (ui.floatMenu; its own handler opened it)
      const [more, acts] = got;
      more.addEventListener("click", () => { if (!acts.hidden) ui.floatMenu(more, acts); });
    };
    const line = (el, mark, text, path, owner) => {
      const main = document.createElement("div");
      if (mark) main.append(searchLabelNodes(mark + " "));
      if (owner) main.append(t("search.owner", { owner }).trim(), " ");
      appendHighlighted(main, text, terms);
      el.appendChild(main);
      if (path && path.length) {
        const p = document.createElement("div");
        p.className = "path";
        p.textContent = path.join(" / ");
        el.appendChild(p);
      }
    };
    // フォルダ → セッション → 木 (2026-12-03, the user)
    section("folders", "search.sec_folders", folders, (el, x) => {
      el.dataset.folderId = x.id;
      line(el, x.archived ? "🗄 📁" : "📁", x.name, x.path);
      // its name a link to the folder (a jump, the deployment notes), the row's tap the same jump
      const fa = ui.rowLink(document.createElement("a"));
      fa.className = "label"; fa.href = ui.folderHref(x.id);
      fa.append(...el.firstChild.childNodes);
      el.firstChild.appendChild(fa);
      withMenu(el, "folder", x);
      el.addEventListener("click", () => {
        setSearchOpen(false);
        ui.go(ui.folderHref(x.id));
      });
    });
    section("sessions", "search.sec_sessions", sessions, (el, x) => {
      el.dataset.sessionId = x.s.id;
      el.dataset.owner = x.s.owner || "";
      line(el, x.archived ? "🗄" : "", x.label, null, x.owner);
      // its name a link, as the list's rows (U4)
      const a = ui.rowLink(document.createElement("a"));
      a.className = "label"; a.href = ui.sessionHref(x.s);
      a.append(...el.firstChild.childNodes);
      el.firstChild.appendChild(a);
      withMenu(el, "session", x.s);
      if (ui.rel && ui.rel.roleRow) ui.rel.roleRow(el, x.s);   // its role before its name (2026-12-18)
      // a locked one through the passkey, as the list's rows (2026-12-04, the review); while choosing
      // or picking in the list (＋ 接続, ↕), the tap is the choosing's or the picking's as there (2026-12-10)
      ui.names.pickLook(el, x.s);
      el.addEventListener("click", async () => {
        if (ui.names.pickTap(x.s)) { searchPickedLook(); return; }
        x.s.locked ? openLockedSession(x.s) : chatNow.open(x.s);
      });
    });
    section("tree", "search.sec_tree", items, (el, x) => {
      el.dataset.node = x.id;
      line(el, x.closed ? "✓" : "", x.title, x.path, x.owner);
      // its name a link to the branch (a jump, the deployment notes): stacked, then shown here
      const ta = ui.rowLink(document.createElement("a"));
      ta.className = "label"; ta.href = ui.treeHref(x.id);
      ta.append(...el.firstChild.childNodes);
      el.firstChild.appendChild(ta);
      withMenu(el, "tree", x);
      if (ui.trees.pickLook) ui.trees.pickLook(el, x.id);
      el.addEventListener("click", () => {
        if (ui.trees.pickTap && ui.trees.pickTap(x.id)) { searchPickedLook(); return; }
        setSearchOpen(false);
        if (chatNow.id) ui.go(ui.treeHref(x.id));
        else ui.push(ui.treeHref(x.id));
        if (x.rootDone) ui.names.openArchive();
        ui.trees.jump(x.id);
        if (ui.syncTreeTabs) ui.syncTreeTabs();
        flashWhenDrawn(`.wtree .tnode[data-id="${CSS.escape(x.id)}"]`);
      });
    });
  }

  // After a choosing or picking tap on a result: every result row shows it (or the choosing is over and
  // the panel closes, back to where the choosing began)
  function searchPickedLook() {
    if (!ui.pick.active()) { setSearchOpen(false); return; }
    for (const el of searchResultsEl.querySelectorAll("[data-session-id]")) {
      const s = lastSessions.find((y) => y.id === el.dataset.sessionId && (y.owner || "") === (el.dataset.owner || ""));
      if (s) ui.names.pickLook(el, s);
    }
    if (ui.trees.pickLook) for (const el of searchResultsEl.querySelectorAll("[data-node]")) ui.trees.pickLook(el, el.dataset.node);
  }

  function appendHighlighted(el, text, terms) {
    const lower = text.toLowerCase();
    let i = 0;
    while (i < text.length) {
      let best = -1, bestLen = 0;
      for (const t of terms) {
        const j = lower.indexOf(t, i);
        if (j !== -1 && (best === -1 || j < best)) { best = j; bestLen = t.length; }
      }
      if (best === -1) break;
      if (best > i) el.appendChild(document.createTextNode(text.slice(i, best)));
      const m = document.createElement("mark");
      m.textContent = text.slice(best, best + bestLen);
      el.appendChild(m);
      i = best + bestLen;
    }
    if (i < text.length) el.appendChild(document.createTextNode(text.slice(i)));
  }

  async function openSearchHit(hit, terms) {
    const match = (s) => s.id === hit.session_id && (s.owner || null) === (hit.owner || null);
    let meta = lastSessions.find(match);
    if (!meta) {
      const still = ui.ticket();
      const sessions = await refreshSessions();
      if (!still()) return;
      meta = sessions.find(match);
    }
    if (!meta) {
      searchStatusEl.textContent = t("search.session_no_longer_exists");
      return;
    }
    if (ui.names.pickTap(meta)) { searchPickedLook(); return; }   // while choosing or picking, as a row of the list
    if (meta.locked) { openLockedSession(meta); return; }
    chatNow.open(meta, hit.seq, terms);
  }

  let fullAsked = "";      // what 全文's rows are of
  async function runSearch(q) {
    fullAsked = q;
    const still = ui.ticket("search");   // a newer search wins over a slower older one
    const terms = q.toLowerCase().split(/\s+/).filter(Boolean);
    searchResultsEl.innerHTML = "";
    if (!terms.length) { searchStatusEl.textContent = ""; return; }
    searchStatusEl.textContent = t("search.searching");
    const qp = `/search?q=${encodeURIComponent(q)}`;
    const owners = [...new Set(lastSessions.filter((s) => s.owner).map((s) => s.owner))];
    let r;
    try {
      const [own, ...shared] = await Promise.all([
        api(qp),
        ...owners.map((o) => api(`/shared/${encodeURIComponent(o)}${qp}`)
          .then((x) => ({ ...x, hits: x.hits.map((h) => ({ ...h, owner: o })) }))
          .catch(() => ({ hits: [], locked: 0, truncated: false }))),
      ]);
      const all = [own, ...shared];
      const hits = all.flatMap((x) => x.hits).sort((a, b) => (b.ts || 0) - (a.ts || 0));
      r = {
        hits: hits.slice(0, 200),
        locked: all.reduce((n, x) => n + (x.locked || 0), 0),
        truncated: hits.length > 200 || all.some((x) => x.truncated),
      };
    } catch (e) {
      if (still()) searchStatusEl.textContent = t("search.search_failed_err", { err: e.message });
      return;
    }
    if (!still()) return;
    const notes = [r.hits.length ? t("common.n_hits", { n: r.hits.length }) + (r.truncated ? t("search.newest_first_older_ones_omitted") : "") : t("common.nothing_found")];
    if (r.locked) notes.push(t("search.n_sessions_host_root_mailbox", { n: r.locked }));
    window.aizaIcons.setLabel(searchStatusEl, notes.join(t("common.period")));
    for (const hit of r.hits) {
      const row = document.createElement("div");
      row.className = "search-hit-row";
      row.dataset.sessionId = hit.session_id;
      if (hit.owner) row.dataset.owner = hit.owner;
      row.dataset.seq = hit.seq;
      const metaEl = document.createElement("div");
      metaEl.className = "meta";
      metaEl.textContent = `${hit.owner ? t("search.owner", { owner: hit.owner }) : ""}${hit.label} · ${hit.ts ? fmtDateTime(hit.ts) : ""} · ${SEARCH_TYPE_LABEL[hit.type] || hit.type}`;
      if (hit.archived) metaEl.prepend(searchIc(searchIcon.archive, "🗄"), " ");
      const snip = document.createElement("div");
      snip.className = "snippet";
      appendHighlighted(snip, hit.snippet, terms);
      // the session's address on the line that names it (U4)
      const a = ui.rowLink(document.createElement("a"));
      a.className = "label"; a.href = ui.sessionHref({ id: hit.session_id });
      a.append(...metaEl.childNodes);
      metaEl.appendChild(a);
      row.appendChild(metaEl);
      row.appendChild(snip);
      row.addEventListener("click", () => openSearchHit(hit, terms));
      searchResultsEl.appendChild(row);
    }
  }

  // ---- 仕事 (2026-12-26, the user): POST /search/work (aiza-backend's
  // search_work), one row a chat, nearest first, as it is typed; an empty field: the work finished last.
  // While the backend is still reading some chats ("building"), it is asked again and the rows filled in.
  const WORK_MARK = { done: "✅", check: "👀", decide: "🙋", hand: "✋", snooze: "💤", branch: "🌳", first: "💬" };
  let workTimer = null;
  function workSoon(ms) {
    clearTimeout(workTimer);
    workTimer = setTimeout(() => { if (searchMode === "work" && !searchPanelEl.hidden) runWorkSearch(); }, ms);
  }
  async function runWorkSearch() {
    // opened at load (/work/search): once the page's later parts are there, as drawState
    if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", () => { if (searchMode === "work") runWorkSearch(); }, { once: true }); return; }
    clearTimeout(workTimer);
    const still = ui.ticket("search");
    if (!searchResultsEl.childElementCount) searchStatusEl.textContent = t("search.searching");
    let r;
    try {
      r = await api("/search/work", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ q: searchInputEl.value.trim().slice(0, 200) }) });
    } catch (e) {
      if (still()) { searchResultsEl.textContent = ""; searchStatusEl.textContent = t("search.search_failed_err", { err: e.message }); }
      return;
    }
    if (!still() || searchPanelEl.hidden) return;
    const notes = [!r.hits.length ? t("common.nothing_found") : r.recent ? t("search.work_recent") : t("common.n_hits", { n: r.hits.length })];
    if (r.building) notes.push(t("search.work_building", { n: r.building }));
    if (r.locked) notes.push(t("search.n_sessions_host_root_mailbox", { n: r.locked }));
    window.aizaIcons.setLabel(searchStatusEl, notes.join(t("common.period")));
    searchResultsEl.replaceChildren(...r.hits.map(workRow));
    if (r.building) workSoon(1000);
  }
  // The passkey window closed (api.js): the rows may be of chats behind it. They go at once, and it is asked
  // again without the window; an answer still on its way, asked with it, is dropped by the newer one.
  window.addEventListener("aiza-window-closed", () => {
    if (searchPanelEl.hidden || (searchMode !== "work" && searchMode !== "full")) return;
    searchResultsEl.textContent = searchStatusEl.textContent = "";
    if (searchMode === "work") runWorkSearch(); else runSearch(fullAsked);
  });
  function workRow(hit) {
    const row = document.createElement("div");
    row.className = "search-hit-row";
    row.dataset.sessionId = hit.session_id;
    const s = lastSessions.find((x) => x.id === hit.session_id && !x.owner);
    const metaEl = document.createElement("div");
    metaEl.className = "meta";
    const a = ui.rowLink(document.createElement("a"));
    a.className = "label"; a.href = ui.sessionHref({ id: hit.session_id });
    if (hit.archived) a.append(searchIc(searchIcon.archive, "🗄"), " ");
    else if (s ? !s.alive : hit.stopped) {
      const dot = document.createElement("span");
      dot.className = "dot stopped";
      dot.title = t("common.stopped");
      metaEl.append(dot, " ");      // before the name, whose role mark comes first in it
    }
    appendHighlighted(a, hit.label, hit.marks);
    if (hit.ts) a.append(` · ${fmtDateTime(hit.ts)}`);
    metaEl.appendChild(a);
    const snip = document.createElement("div");
    snip.className = "snippet";
    if (WORK_MARK[hit.kind]) snip.append(searchLabelNodes(WORK_MARK[hit.kind] + " "));
    appendHighlighted(snip, hit.text, hit.marks);
    row.append(metaEl, snip);
    if (ui.rel) hit.role ? ui.rel.roleMark(row, hit.role) : ui.rel.roleRow(row, s);
    row.addEventListener("click", () => openSearchHit(hit, hit.at ? [hit.at] : []));
    return row;
  }

  document.getElementById("search-form").addEventListener("submit", (e) => {
    e.preventDefault();
    searchInputEl.blur(); // closes the phone keyboard so the results are visible
    if (searchMode === "work") runWorkSearch();
    if (searchMode !== "full") return;   // 状態 and 名前 show its hits as it is typed
    runSearch(searchInputEl.value.trim());
  });

  // Logging out moved from its own always-visible header link to a
  // tap-to-confirm on the username itself (2026-08-28, at the user's
  // request, to free up header space) -- whoEl.textContent is read at click
  // time, not registration time, since applyCapabilities() only fills it in
  // once GET /api/me answers.
  // POST, not a plain `location.href = "/agents/logout"` navigation: logging
  // out changes server state now that there is a real session store (Phase 3),
  // and SameSite=Lax still attaches the session cookie to a top-level GET
  // navigation any other site can trigger -- so a GET logout route is a
  // logout-CSRF anyone can fire at you. The gateway now answers this only on
  // POST and returns {"ok": true} rather than a 302, so the redirect happens
  // here afterwards instead. Failure is ignored on purpose: the server-side
  // revoke either happened or the session was already invalid, and either way
  // sending the user back to /agents/ is the right next step.
  // 設定's アカウント card (the deployment notes): its ログアウト button.
  document.getElementById("logout-btn").addEventListener("click", async () => {
    if ((await ui.confirm(t("search.log_out_who", { who: whoEl.textContent }), { danger: true }))) {
      ui.copies.end();          // half-made answers and words from a card, kept in this tab
      try {
        await fetch(window.aizaBase + "/agents/logout", { method: "POST", credentials: "same-origin" });
      } catch (e) { /* fall through to the redirect regardless */ }
      location.href = window.aizaBase + "/agents/";
    }
  });

  // A hand-rolled approximation of the same gesture, scoped to the header:
  // native pull-to-refresh needs the document itself to be at scroll
  // position 0 and dragged down, which never applies here, so this just
  // watches for a downward drag starting on the (always-visible, never
  // scrolling) header and reloads past a threshold. Not preventDefault'd
  // anywhere, so an ordinary tap on 再読み込み/ログアウト still behaves as a
  // plain click -- only a real drag past PULL_THRESHOLD does anything.
  // Both bars: the list's and, since 2026-11-21 (the user), the chat's.
  for (const header of [document.getElementById("top-header"), document.getElementById("chat-header")]) {
    const PULL_THRESHOLD = 70;
    let startY = null;
    let pulling = false;
    header.addEventListener("touchstart", (e) => {
      if (e.touches.length !== 1) return;
      startY = e.touches[0].clientY;
      pulling = false;
    }, { passive: true });
    header.addEventListener("touchmove", (e) => {
      if (startY === null || e.touches.length !== 1) return;
      pulling = e.touches[0].clientY - startY > PULL_THRESHOLD;
    }, { passive: true });
    header.addEventListener("touchend", () => {
      if (pulling) location.reload();
      startY = null;
      pulling = false;
    });
  }
