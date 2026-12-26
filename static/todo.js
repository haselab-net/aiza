// The to-do page (the deployment notes): its one Preact root (TodoPage, TodoList,
// TodoTree), its state (setTodo) and opening / closing it. The tree itself: tree.js.
//
// One of the page's own scripts (the deployment notes): one global scope
// with the others, loaded after page.js and before app.js. What runs here at
// load uses only this file and the earlier ones. Moved out of app.js
// 2026-11-24; the indentation is app.js's.
"use strict";

  const { ICON: todoIcon, ic: todoIc, icHTML: todoIcHTML, label: todoLabel, labelHTML: todoLabelHTML } = window.aizaIcons;

  // The to-do list (the deployment notes, 2026-11-07): whose turn each session is, from
  // the 「状態:」 line the AI ends its reply with (from Stop hooks and Codex
  // public final answers). Your turn first, then 寝かせ whose date came, AI working,
  // 寝かせ, and 済み not looked at yet. Extensions may add entries on top and
  // to a session's entry (aizaExt todo).
  const todoBadge = document.getElementById("todo-badge");
  const todoModalEl = document.getElementById("todo-modal");
  // Its own URL (2026-11-08, the user):
  // since 2026-11-25 仕事's views /work/ball, /work/week, /work/usage
  // (the deployment notes; /todo is sent to /work/ball), every entry a plain
  // link to its session.
  const TODO_PAGE = ui.tabs.start.tab === "work" && ui.tabs.start.view !== "tree" && ui.tabs.start.view !== "ball" && ui.tabs.start.view !== "search";   // 探す (/work/search) is the list page with the search open, not a to-do page
  // 仕事's view <-> the to-do list's view and 見方 (the deployment notes). 番ごと
  // is the list for now; its tree and 人と AI stay inside it until 仕事's
  // tree takes them over (the design's stages 4 and 5).
  const TODO_OF_VIEW = { week: { view: "tree", mode: "usage" }, usage: { view: "tree", mode: "usage" } };
  const viewOfTodo = () => "usage";
  function taskDue(s) {
    return s.task && s.task.state === "snooze" && (s.task.until || 0) * 1000 <= Date.now();
  }
  function taskGroup(s) {
    const tk = s.task;
    if (s.archived || s.owner || s.locked) return null;
    // A helper's declared turn is represented on its request branch and returned to the asker;
    // it is not a separate turn for the user.
    if (tk && tk.handoff_reply) return null;
    // todo_hold: an extension keeps the session off this list till it puts it away (2026-12-11, the user),
    // unless it is working or a card waits for the user.
    if (s.todo_hold && !(s.waiting && s.alive) && !(tk && (tk.state === "working" || (tk.state === "you" && tk.prompt)))) return null;
    // A confirmation on the screen puts the session in "you" -- unless ✓/💤
    // was pressed on it by hand since (2026-11-10, the user). The next
    // message or reply replaces the by-hand state, so a later question shows again.
    const byHand = tk && tk.by_hand && (tk.state === "done" || tk.state === "snooze");
    if (s.waiting && s.alive && !byHand) return "you";
    if (s.codex_limit && (!tk || tk.state === "working")) return "snooze";
    if (!tk) return null;
    if (tk.state === "you") return "you";
    if (tk.state === "snooze") return taskDue(s) ? "due" : "snooze";
    if (tk.state === "working") return s.alive ? "working" : null;
    if (tk.state === "done") return tk.seen ? null : "done";
    return null;
  }
  // 🤝 共有の番 (2026-12-11, the user; 漏洩対策): a session shared with me to write whose
  // owner's turn it is (要…, or a 寝かせ come due). Its task here is the server's narrowed one (state,
  // until, by); I may press ✓ 確認した・済み・寝かせ on it (the partner's /checked and /task). Not in the
  // badge, no push: the turn is the owner's.
  function sharedGroup(s) {
    if (!s.owner || s.share_mode !== "write" || !s.task) return null;
    if (s.task.state === "you") return "you";
    if (taskDue(s)) return "due";
    return null;
  }
  async function sharedPress(s, path, body) {
    try {
      const r = await withUnlockRetry(() => api(sessionPath(s.id, path, s.owner), {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}),
      }));
      s.task = (r && r.task) || undefined;
      if (s.task) s.task = { state: s.task.state, until: s.task.until, by: s.task.by };
    } catch (e) { ui.toast(e.message, { error: true }); }
  }
  function sharedRow(s, g) {
    const tk = s.task || {};
    const row = document.createElement("div");
    row.className = "item shared";
    const sub = [escapeHtml(t("todo.shared_owner", { owner: s.owner }))];
    if (g === "due") sub.push(todoIcHTML(todoIcon.snoozed, "💤") + " " + escapeHtml(fmtUntil(tk.until)));
    if (tk.by) sub.push(todoIcHTML(todoIcon.person, "👤") + " " + escapeHtml(tk.by));
    row.innerHTML = `
      <a class="body item-content" href="${window.aizaBase}/agents/#${encodeURIComponent(s.id)}">
        <div class="who item-title">${todoLabelHTML(typeIcon(s))}${escapeHtml(s.label || "")}</div>
        <div class="when item-desc">${sub.join(" · ")}</div>
      </a>`;
    row.querySelector("a.body").addEventListener("click", (e) => {
      if (!plainClick(e)) return;
      e.preventDefault(); e.stopPropagation();
      openSessionOverTodo(s);
    });
    const btns = document.createElement("span");
    btns.className = "btns item-actions";
    const add = (icon, mark, title, fn) => {
      const b = document.createElement("button");
      b.className = "btn btn-outline btn-icon";
      b.appendChild(todoIc(icon, mark)); b.title = title; b.setAttribute("aria-label", title);
      b.addEventListener("click", async (e) => { e.preventDefault(); b.disabled = true; await fn(); renderTodo(); });
      btns.appendChild(b);
    };
    add(todoIcon.done, "✓", t("chat.status_checked"), () => sharedPress(s, "/checked"));
    add(todoIcon.snoozed, "💤", t("todo.shared_snooze_day"), () => sharedPress(s, "/task", { state: "snooze", until: Date.now() / 1000 + 86400 }));
    row.appendChild(btns);
    return row;
  }
  ui.updateDrawerBadge = () => updateTodoBadge();
  function updateTodoBadge() {
    const n = lastSessions.filter((s) => ["you", "due"].includes(taskGroup(s))).length;
    const badge = document.getElementById("drawer-count");
    const other = lastSessions.filter(s => s.id !== chatNow.id && ["you", "due"].includes(taskGroup(s))).length;
    badge.hidden = !other;
    badge.textContent = other > 99 ? "99+" : String(other || "");
    todoBadge.hidden = !n;
    todoBadge.textContent = n > 99 ? "99+" : String(n || "");
  }
  async function taskSet(s, body) {
    try {
      const r = await api(`/sessions/${encodeURIComponent(s.id)}/task`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      s.task = r.task || undefined;
      taskLocal.set(s.id, { seq: ++taskSeq, task: s.task });
      for (const x of lastSessions) if (x.id === s.id) x.task = s.task;
    } catch (e) { ui.toast(e.message, { error: true }); }
    updateTodoBadge();
  }
  // A task set elsewhere (the list's pen on several picked, list.js stateMany): kept as taskSet keeps it.
  function taskNoted(id, task) {
    taskLocal.set(id, { seq: ++taskSeq, task: task || undefined });
    for (const x of lastSessions) if (x.id === id) x.task = task || undefined;
    updateTodoBadge();
  }
  function markTaskSeen(s) {
    if (s && !s.owner && s.task && !s.task.seen) {
      s.task.seen = true;
      taskSet(s, { seen: true });
    }
  }
  // the deployment notes: the "your turn" push waits 10 minutes and goes only if
  // nobody has looked. A session on screen in a focused page someone has
  // used in the last few minutes is being looked at: say so every 30 s (the
  // backend writes only when it changes; a seen push is taken back). This
  // device's own notification for it closes at once.
  let lastUserActivity = Date.now();
  for (const ev of ["pointerdown", "keydown", "wheel", "touchstart", "touchmove", "input"]) {
    window.addEventListener(ev, (e) => { if (e.isTrusted || ev !== "input") { lastUserActivity = Date.now(); chatTouched(); } },
      { passive: true, capture: true });
  }
  function closeSessionNotifications(id) {
    if (!id || !("serviceWorker" in navigator)) return;
    navigator.serviceWorker.getRegistration(window.aizaBase + "/work")
      .then((r) => r && r.getNotifications({ tag: id }))
      .then((ns) => (ns || []).forEach((n) => n.close()))
      .catch(() => {});
  }
  // An open SSE survives behind the phone drawer. Report the visible chat
  // separately from read receipts so a passive view never marks a task seen.
  const viewTab = Array.from(crypto.getRandomValues(new Uint8Array(16)),
    n => n.toString(16).padStart(2, "0")).join("");
  let viewSeq = 0, viewedId = null;
  // A question card nobody answers for 15 minutes becomes words; not while its owner is at it (the
  // backend's _ask_to_text). So with the view go how long ago this chat was last touched here and
  // whether its open card holds a half-made answer -- never what is picked or written.
  const VIEW_TOUCH_EVERY = 5000;
  let viewTouchedAt = Date.now(), viewSentAt = 0, viewDraft = false, viewTouchTimer = null;
  function chatTouched() {
    if (!viewedId) return;
    viewTouchedAt = lastUserActivity;
    if (viewTouchTimer || !ui.askDraft || ui.askDraft() === null) return;     // no open question: the 30 s report is enough
    const wait = Math.max(0, viewSentAt + VIEW_TOUCH_EVERY - Date.now());
    viewTouchTimer = setTimeout(() => { viewTouchTimer = null; reportChatView(true); }, wait);
  }
  // Later, not in the press's own handler: a POST started there marks the pressed option 処理中 and
  // takes its next press (ui.busyPressed); and a card being drawn is on the page by then.
  ui.askDraftChanged = () => setTimeout(() => {
    if (viewedId && (ui.askDraft() === true) !== viewDraft) reportChatView(true);
  }, 0);
  function reportChatView(refresh = false, leaving = false) {
    const meta = chatNow.meta;
    const owner = !chatNow.owner || chatNow.owner === document.getElementById("who")?.textContent?.trim();
    const id = !leaving && owner && !document.hidden && !document.getElementById("view-chat").inert &&
      !meta?.read_only && !meta?.share_mode && chatNow.id || null;
    if (id === viewedId && !refresh) return;
    const target = id || viewedId;
    if (id && id !== viewedId) viewTouchedAt = Date.now();      // opened, or shown again
    viewedId = id;
    if (!target) return;
    viewSentAt = Date.now();
    viewDraft = !!id && !!ui.askDraft && ui.askDraft() === true;
    api("/sessions/" + encodeURIComponent(target) + "/watching", {
      method: "POST", headers: { "Content-Type": "application/json" }, keepalive: true,
      body: JSON.stringify({ tab: viewTab, seq: ++viewSeq, visible: !!id,
        idle_ms: Math.max(0, Math.round(viewSentAt - viewTouchedAt)), draft: viewDraft }),
    }).catch(() => {});
  }
  ui.reportChatView = reportChatView;
  setInterval(() => reportChatView(true), 30000);
  document.addEventListener("visibilitychange", () => reportChatView());
  window.addEventListener("pagehide", () => reportChatView(false, true));
  window.addEventListener("pageshow", () => reportChatView());
  function watchingPing() {
    const id = chatNow.id;
    if (!id || chatNow.owner || document.visibilityState !== "visible" || !document.hasFocus()
        || Date.now() - lastUserActivity > 5 * 60 * 1000) return;
    closeSessionNotifications(id);
    api(`/sessions/${encodeURIComponent(id)}/task`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ seen: true }),
    }).then((r) => {
      const task = (r && r.task) || undefined;
      for (const x of lastSessions) if (x.id === id) x.task = task;
    }).catch(() => {});
  }
  setInterval(watchingPing, 30000);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") watchingPing(); });
  function snoozeChoices() {
    const at9 = (d) => { d.setHours(9, 0, 0, 0); return d; };
    const now = new Date();
    const tomorrow = at9(new Date(now.getTime() + 86400000));
    const in3 = at9(new Date(now.getTime() + 3 * 86400000));
    const mon = at9(new Date(now.getTime() + ((8 - now.getDay()) % 7 || 7) * 86400000));
    return [[t("todo.tomorrow"), tomorrow], [t("todo.in_3_days"), in3], [t("todo.next_monday"), mon]];
  }
  function fmtUntil(ts) {
    const d = new Date(ts * 1000);
    const p = (n) => String(n).padStart(2, "0");
    return `${d.getMonth() + 1}/${d.getDate()} ${p(d.getHours())}:${p(d.getMinutes())}`;
  }
  // Tracked handoffs (the plan's stage 2): what this user's sessions handed
  // to another with 「済み — 〈相手〉へ引き継ぎ」, until the sender closes it.
  let handoffs = [], handoffsAt = 0, handoffsKey = "";
  function refreshHandoffs() {
    if (Date.now() - handoffsAt < 20000) return;
    handoffsAt = Date.now();
    api("/handoffs").then((r) => {
      handoffs = r.handoffs || [];
      const key = JSON.stringify(handoffs);
      if (key !== handoffsKey) { handoffsKey = key; if (todoOn()) renderTodo(); }
    }).catch(() => {});
  }
  function handoffRow(h) {
    const row = document.createElement("div");
    row.className = "item";
    const st = h.done_ts ? t("todo.done_check_close")
      : h.to_gone ? t("todo.other_session_gone")
      : ({ working: t("todo.other_side_working"), you: t("todo.waiting_on_there"), snooze: t("todo.other_side_waiting"), done: t("todo.other_side_done") }[h.to_state] || t("common.delivered"));
    row.innerHTML = `
      <a class="body item-content" href="${window.aizaBase}/agents/#${encodeURIComponent(h.to)}">
        <div class="who item-title">${todoIcHTML(todoIcon.handoffs, "🔁")} ${escapeHtml(h.from_label)} ${todoIcHTML(todoIcon.next, "→")} ${escapeHtml(h.to_label)}</div>
        <div class="msg" data-raw>${escapeHtml(h.head || "")}</div>
        <div class="when item-desc">${todoLabelHTML(st)} · ${escapeHtml(fmtStamp(h.ts))}</div>
      </a>`;
    const btns = document.createElement("span");
    btns.className = "btns item-actions";
    const b = document.createElement("button");
    b.appendChild(todoIc(todoIcon.done, "✓")); b.title = t("common.close");
    b.setAttribute("aria-label", b.title); b.className = "check";
    b.addEventListener("click", async (e) => {
      e.preventDefault();
      try {
        await api(`/handoffs/${encodeURIComponent(h.id)}`, { method: "POST" });
        handoffs = handoffs.filter((x) => x.id !== h.id);
        handoffsKey = JSON.stringify(handoffs);
      } catch (err) { ui.toast(err.message, { error: true }); }
      renderTodo();
    });
    btns.appendChild(b);
    row.appendChild(btns);
    return row;
  }

  // The work tree (the plan's stage 2): the same page, a second view.
  // Which view, kept in this browser so a reload stays on the tree (2026-11-15,
  // the user).
  // (The tree's own state -- treeData, treeAt, weekData, usageData ... -- is tree.js's.)
  // The to-do view to open with (localStorage, as before) while ui.todo is
  // closed; ui.todo holds the one shown.
  let todoLast = { view: "list", mode: "tree" };
  try { if (localStorage.getItem("aiza-todo-view") === "tree") todoLast.view = "tree"; } catch (e) {}
  // Within the tree view (the plan's stage 3): the tree, by person and AI (B),
  // the week's summary; and the chain holding one job up (C, from a row's ⋯).
  try { todoLast.mode = localStorage.getItem("aiza-tree-mode") || "tree"; } catch (e) {}
  if (TODO_PAGE) todoLast = { ...todoLast, ...TODO_OF_VIEW[ui.tabs.start.view] };
  // ✓/💤/⏰'s sequence (the deployment notes): taskLocal's entries newer than a list refresh win over it.
  let taskSeq = 0;
  const todoOn = () => !!ui.get().todo;
  // 探す's 状態 (search.js) draws the same 番ごと list in its own box, filtered:
  // what refreshes the to-do page refreshes it too.
  let stateBox = null, stateOpts = { q: "", days: 0, machine: null };
  const refreshOn = () => todoOn() || !!stateBox;
  const todoNow = () => ui.get().todo || { ...todoLast, chain: null };
  const todoIs = (view, mode) => { const x = ui.get().todo; return !!x && x.view === view && (!mode || x.mode === mode); };
  // A change to the shown to-do list (its view, the tree's 見方, ⛓): it is
  // drawn again by the subscription below -- the one way it is redrawn for
  // these, renderTodo (which waits while a row is dragged).
  function setTodo(patch) {
    const next = { ...todoNow(), ...patch };
    todoLast = { view: next.view, mode: next.mode };
    if (ui.get().todo) ui.set({ todo: next });
  }
  ui.subscribe((st, prev) => { if (st.todo && prev.todo && st.todo !== prev.todo) renderTodo(); });
  // A 見方 chosen inside the list moves 仕事's view (and its address) with it.
  ui.subscribe((st, prev) => {
    if (!st.todo || st.todo === prev.todo || st.tab !== "work") return;
    const v = viewOfTodo(st.todo);
    if (v !== st.view) { ui.set({ view: v }); history.replaceState(history.state, "", ui.tabs.path() + location.search); ui.tabs.bar(); }
  });
  // The tree view and its menus: tree.js.
  // Usage (an estimate at API list prices, not a subscription's bill).
  function fmtCost(c) { return c == null ? "" : c >= 10 ? `$${c.toFixed(0)}` : c >= 1 ? `$${c.toFixed(2)}` : `$${c.toFixed(4).replace(/0+$/, "").replace(/\.$/, "")}`; }
  function fmtTokens(n) { return n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : String(n || 0); }

  // A part still made by a DOM function: made again on every draw.
  function DomBox({ build }) {
    const ref = PH.useRef(null);
    PH.useLayoutEffect(() => { const el = ref.current; el.innerHTML = ""; build(el); });
    return html`<div class="dom-box" ref=${ref}></div>`;
  }
  function TodoTree() {
    PH.useEffect(() => {
      if (treeData && Date.now() - treeAt > 20000) loadTree();   // the page's own refresh reads it again
      if (!treeData) loadTree();
    });
    if (!treeData) return html`<div key="msg" class="empty">${t("common.loading")}</div>`;
    if (treeData.unavailable) return html`<div key="msg" class="empty">${t("common.host_no_work_tree")}</div>`;
    const { mode, chain } = todoNow();
    const legacy = chain ? renderChain : mode === "week" || mode === "usage" ? renderUsage : null;
    if (!legacy) { setTimeout(() => setTodo({ view: "list" }), 0); return null; }   // its tree and 人と AI are 仕事's tree and 番ごと now
    return html`<${DomBox} key=${"legacy-" + (chain ? "chain" : mode)} build=${legacy} />`;
  }

  // Not in the middle of a drag (⠿): held until it ends. (An open ⋯ no
  // longer needs this: the tree view keeps it through a refresh.)
  let todoRenderHeld = null;
  function renderTodo() {
    if (treeDrag) {
      if (!todoRenderHeld) todoRenderHeld = setInterval(() => {
        if (treeDrag) return;
        clearInterval(todoRenderHeld); todoRenderHeld = null;
        if (refreshOn()) renderTodo();
      }, 300);
      return;
    }
    refreshHandoffs();
    if (stateBox) window.preact.render(html`<${TodoList} ...${stateOpts} />`, stateBox);
    if (!todoOn()) return;
    const box = todoModalEl.querySelector(".box");
    // Only Preact draws in .box: what was there before its first draw goes.
    if (!todoRootDrawn) { box.innerHTML = ""; todoRootDrawn = true; }
    window.preact.render(html`<${TodoPage} />`, box);
  }
  // 探す's 状態: open (box = its element) with the name typed, 動いていない日数 and the one machine.
  ui.stateView = {
    open(box, opts) {
      const was = stateBox;
      if (was && was !== box) window.preact.render(null, was);
      stateBox = box; stateOpts = { ...stateOpts, ...opts };
      renderTodo();
      if (!was) loadTodo(true);
    },
    close() { if (stateBox) { window.preact.render(null, stateBox); stateBox = null; } },
  };
  let todoRootDrawn = false;
  let todoEverLoaded = false;   // loadTodo has had an answer (else 「確認中…」)
  // The to-do page (2026-11-23: one Preact root, with the tree's work).
  // Since the deployment notes 段5: 仕事's views 🙋 番ごと (TodoList), 📅 週 and
  // 📊 利用 (TodoTree), with ⛓ over them; the tabs say where one is, so no
  // heading, no 一覧 | 木 (仕事's own tree took that over) and no 📨 row
  // (新着 is a tab).
  function TodoPage() {
    const view = todoNow().view;
    return view === "tree" ? html`<${TodoTree} key="tree-view" />` : html`<${TodoList} key="list-view" />`;
  }
  // A row still made by its DOM function (todoRow, handoffRow), made again
  // only when its own data changes (sig): what is open in a row (💤's date,
  // a typed note) stays through the 30-second refresh.
  function DomRow({ sig, build }) {
    const ref = PH.useRef(null);
    PH.useLayoutEffect(() => { const el = ref.current; el.innerHTML = ""; el.appendChild(build()); }, [sig]);
    return html`<div class="dom-row" ref=${ref}></div>`;
  }
  const todoGroupOpen = new Map();
  function TodoGroup({ id, kind, icon, title, count, initiallyOpen = true, children }) {
    const open = todoGroupOpen.get(id) ?? initiallyOpen;
    const panel = "todo-group-" + id;
    const toggle = () => { todoGroupOpen.set(id, !open); renderTodo(); };
    return html`<button type="button" class=${"group fold-row " + kind} aria-expanded=${String(open)} aria-controls=${panel} onClick=${toggle}>
      <span class="ficon" aria-hidden="true">${todoLabel(icon)}<span class="ftog" dangerouslySetInnerHTML=${{ __html: todoIcHTML(open ? todoIcon.foldOpen : todoIcon.foldClosed) }}></span></span>${" "}<span class="fold-name">${title}</span>${" "}<span class="fold-n">(${count})</span>
    </button>
    <div id=${panel} hidden=${!open}>${open || todoGroupOpen.has(id) ? children : null}</div>`;
  }
  function TodoList({ q = "", days = 0, machine = null } = {}) {
    if (!todoEverLoaded && !lastSessions.length) return html`<div class="empty">${t("common.checking")}</div>`;
    const groups = { you: [], due: [], working: [], snooze: [], done: [] };
    // 探す's 状態: the name typed (every word) and the days a turn has not moved.
    const terms = q.toLowerCase().split(/\s+/).filter(Boolean);
    const named = (x) => { const l = String(x || "").toLowerCase(); return terms.every((w) => l.includes(w)); };
    const idle = (s) => !days || (s.task && s.task.ts && Date.now() / 1000 - s.task.ts >= days * 86400);
    const filtering = !!terms.length || !!days || !!machine;
    const here = (s) => !machine || ui.sessionMachine(s) === machine;
    for (const s of lastSessions) {
      const g = taskGroup(s);
      if (g && here(s) && named(s.label) && idle(s)) groups[g].push(s);
    }
    const tsOf = (s) => (s.task && s.task.ts) || 0;
    for (const g of Object.values(groups)) g.sort((a, b) => tsOf(b) - tsOf(a));
    // 要手伝い・要判断 first, 要確認 after them (2026-12-03); a prompt on the screen is to decide
    groups.you.sort((a, b) => NEED_RANK[needOf(a)] - NEED_RANK[needOf(b)] || tsOf(b) - tsOf(a));
    const untilOf = (s) => s.task?.until || s.codex_limit?.reset || Infinity;
    groups.snooze.sort((a, b) => untilOf(a) - untilOf(b));
    // Each group with its own mark and colour (2026-11-09, the user).
    const TITLES = {
      you: ["🙋", "common.turn"], due: ["⏰", "todo.snoozes_now_due"], working: ["⚙️", "todo.ai_working"],
      snooze: ["💤", "common.waiting_snoozed"], done: ["✓", "todo.done_not_checked_yet"],
    };
    const sig = (s, g) => JSON.stringify([g, s.label, s.alive, s.waiting, s.preset, s.task, s.owner, s.codex_limit,
      window.aizaExt.todoRows(s)]);
    const out = [];
    for (const g of ["you", "due", "working", "snooze", "done"]) {
      const list = groups[g];
      if (!list.length) continue;
      const [icon, title] = TITLES[g];
      out.push(html`<${TodoGroup} key=${g} id=${g} kind=${g} icon=${icon} title=${t(title)} count=${list.length}>
        ${list.map((s) => html`<${DomRow} key=${s.id} sig=${sig(s, g)} build=${() => todoRow(s, g)} />`)}
      <//>`);
    }
    const shared = lastSessions.filter((s) => sharedGroup(s) && here(s) && named(s.label) && idle(s));
    if (shared.length) {
      shared.sort((a, b) => ((a.task && a.task.until) || 0) - ((b.task && b.task.until) || 0));
      out.push(html`<${TodoGroup} key="shared" id="shared" kind="shared" icon="🤝" title=${t("todo.shared_turn")} count=${shared.length}>
        ${shared.map((s) => html`<${DomRow} key=${s.owner + "-" + s.id}
          sig=${JSON.stringify([sharedGroup(s), s.label, s.task, s.owner, s.preset])} build=${() => sharedRow(s, sharedGroup(s))} />`)}
      <//>`);
    }
    if (handoffs.length && !filtering) {
      const order = [...handoffs].sort((a, b) => (!!b.done_ts - !!a.done_ts) || (b.ts - a.ts));
      out.push(html`<${TodoGroup} key="handoff" id="handoff" kind="handoff" icon="🔁" title=${t("todo.handed_off")} count=${order.length}>
        ${order.map((x) => html`<${DomRow} key=${x.id} sig=${JSON.stringify(x)} build=${() => handoffRow(x)} />`)}
      <//>`);
    }
    if (machine) return machineRest(machine, out, (s) => here(s) && named(s.label) && idle(s), !!days, sig);
    // From the work tree (段5, what 人と AI showed): its open items no session
    // of this list holds -- mine and waiting on others open, someone else's
    // and nobody's yet folded.
    const turns = ui.trees.turns();
    if (!turns) loadTree();
    else {
      const { out: tt, byId, me } = turns;
      const sec = (k, icon, title, initiallyOpen) => {
        const list = tt[k].filter((n) => named(n.title) && (!days || ui.trees.stuckDays(n) >= days));
        if (!list.length) return;
        const id = "turn-" + k;
        out.push(html`<${TodoGroup} key=${id} id=${id} kind=${"turns " + k} icon=${icon} title=${title}
          count=${list.length} initiallyOpen=${initiallyOpen}>
          <${DomRow} sig=${JSON.stringify(list.map((n) => [n.id, n.title, n.ball, n.tr]))}
            build=${() => ui.trees.turnRows(list, byId, me, k === "others")} />
        <//>`);
      };
      sec("you", "🙋", t("todo.your_turn_in_the_tree"), true);
      sec("ext", "✉", t("tree.waiting_on_others"), true);
      sec("others", "🧑", t("todo.others_turn"), false);
      sec("none", "○", t("tree.nobody_holds_yet"), false);
    }
    if (!out.length) return html`<div class="empty">${t("todo.nothing_do_right_now")}</div>`;
    return out;
  }
  // 探す's 状態 of one machine: under the turns, its chats that are nobody's turn -- running, stopped, archived.
  function machineRest(machine, out, wanted, days, sig) {
    const rest = { on: [], off: [], old: [] };
    for (const { s } of ui.names.sessions()) {
      if (!wanted(s) || taskGroup(s) || sharedGroup(s)) continue;
      rest[s.archived ? "old" : s.alive ? "on" : "off"].push(s);
    }
    for (const [k, icon, title] of [["on", "💬", "search.machine_on"], ["off", "⏹", "common.stopped"], ["old", "🗄", "tree.archived"]]) {
      if (!rest[k].length) continue;
      out.push(html`<${TodoGroup} key=${"m-" + k} id=${"m-" + k} kind="rest" icon=${icon} title=${t(title)} count=${rest[k].length} initiallyOpen=${k !== "old"}>
        ${rest[k].map((s) => html`<${DomRow} key=${(s.owner || "") + "-" + s.id} sig=${sig(s, "rest")} build=${() => todoRow(s, "rest")} />`)}
      <//>`);
    }
    if (out.length) return out;
    if (!ui.names.whole()) return html`<div class="empty">${t("common.checking")}</div>`;
    if (days) return html`<div class="empty">${t("common.nothing_found")}</div>`;
    const place = machine === "local" ? "dev" : `ssh:${machine}`;
    const can = [...document.getElementById("place").options].some((o) => o.value === place);
    return html`<div class="empty">${t("search.machine_none")}</div>
      ${can && html`<button type="button" class="btn btn-primary machine-start" onClick=${() => ui.start.open({ place })}>${t("search.machine_start")}</button>`}`;
  }
  // 要判断 in three (2026-12-03, the user): what the session said it needs of the user
  const NEED_RANK = { hand: 0, decide: 1, check: 2 };
  const NEED_MARK = { hand: "✋", decide: "🙋", check: "👀" };
  const needOf = (s) => (s.task && s.task.state === "you" && !s.waiting && NEED_RANK[s.task.need] !== undefined ? s.task.need : "decide");
  function todoRow(s, g) {
    const tk = s.task || {};
    const row = document.createElement("div");
    row.className = "item item-row item-default item-sm" + (tk.seen === false ? " unseen" : "");
    let what = tk.text || "";
    if (g === "you" && s.waiting && !(tk.state === "you" && tk.prompt)) what = t("common.waiting") + (what ? ` — ${what}` : "");
    else if (g === "you" && !what) what = tk.declared === false ? t("todo.stopped_no_status_given")
      : t({ hand: "common.need_hand", check: "common.need_check" }[needOf(s)] || "common.needs");
    // the kind the session said, as its mark (not on a prompt on the screen, nor on a stop with no line)
    const needMark = g === "you" && what && tk.state === "you" && tk.declared && !s.waiting
      ? todoLabelHTML(NEED_MARK[needOf(s)]) + " " : "";
    const sub = s.owner ? [escapeHtml(t("todo.shared_owner", { owner: s.owner }))] : [];
    if (s.codex_limit) {
      sub.push(todoIcHTML(todoIcon.waiting, "⏳") + " " + todoLabelHTML(s.codex_limit.reset
        ? t("limit.codex", { when: fmtUntil(s.codex_limit.reset) }) : t("limit.codex_unknown")));
    }
    if ((g === "snooze" || g === "due") && tk.state === "snooze") sub.push(todoIcHTML(todoIcon.snoozed, "💤") + " " + escapeHtml(fmtUntil(tk.until)));
    if (g === "snooze" && !s.alive) sub.push(todoLabelHTML(t("todo.stopped_now_open_continue")));
    if (tk.ts && g !== "snooze") sub.push(escapeHtml(fmtStamp(tk.ts)));
    // who pressed it, when a write share's partner did (2026-12-11, the user)
    if (tk.by) sub.push(todoIcHTML(todoIcon.person, "👤") + " " + escapeHtml(tk.by));
    if (s.usage && s.usage.cost != null) sub.push(escapeHtml("≈" + fmtCost(s.usage.cost) + " · " + fmtTokens(s.usage.tokens) + " tok"));
    if (s.usage_not_counted === "root_screen_codex") sub.push(todoLabelHTML(t("usage.root_screen_not_counted")));
    // What extensions add to this entry (aizaExt todo.rows): a title in
    // place of the label, link buttons.
    const extra = window.aizaExt.todoRows(s);
    const extraTitle = (extra.find((x) => x && x.title) || {}).title;
    // an extension's note: its leading mark is the page's (an icon), the rest its own words
    for (const x of extra) if (x && x.note) { const m = /^(\S+ )?([\s\S]*)$/u.exec(x.note); sub.push(todoLabelHTML(m[1] || "") + escapeHtml(m[2])); }
    row.innerHTML = `
      <a class="body item-content" href="${window.aizaBase}/agents/#${encodeURIComponent(s.id)}">
        <div class="who item-title">${todoLabelHTML(typeIcon(s))}${escapeHtml(extraTitle || s.label)}</div>
        ${what ? `<div class="msg item-desc">${needMark}<span data-raw>${escapeHtml(what)}</span></div>` : ""}
        ${sub.length ? `<div class="when item-desc">${sub.join(" · ")}</div>` : ""}
      </a>`;
    const btns = document.createElement("span");
    btns.className = "btns item-actions";
    const add = (icon, mark, title, fn) => {
      const b = document.createElement("button");
      b.className = "btn btn-outline btn-icon";
      b.appendChild(todoIc(icon, mark)); b.title = title; b.setAttribute("aria-label", title);
      b.addEventListener("click", async (e) => { e.preventDefault(); await fn(); renderTodo(); });
      btns.appendChild(b);
    };
    for (const x of extra) {
      if (!x || !x.href) continue;
      const a = document.createElement("a");
      a.href = x.href;
      if (x.icon) a.replaceChildren(window.aizaIcons.labelNodes(x.icon));
      else a.appendChild(todoIc(todoIcon.openOutside, "↗"));
      if (x.tip) a.title = x.tip;
      btns.appendChild(a);
    }
    // ✓ (2026-11-10, the user): the row turns green and folds away, and an
    // 8-second "元に戻す" (as after 🗄) puts the task back exactly as it was.
    const check = (label, body, said) => {
      const b = document.createElement("button");
      b.appendChild(todoIc(todoIcon.done, "✓")); b.title = label;
      b.setAttribute("aria-label", label); b.className = "btn btn-outline btn-icon check";
      b.addEventListener("click", async (e) => {
        e.preventDefault();
        const before = s.task ? JSON.parse(JSON.stringify(s.task)) : null;
        row.style.maxHeight = row.offsetHeight + "px";
        void row.offsetHeight;
        row.classList.add("checked");
        await taskSet(s, body);
        showUndoToast(t(said, { label: s.label }), async () => {
          try {
            const r = await api(`/sessions/${encodeURIComponent(s.id)}/task`, {
              method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ restore: before }),
            });
            s.task = r.task || undefined;
            taskLocal.set(s.id, { seq: ++taskSeq, task: s.task });
            for (const x of lastSessions) if (x.id === s.id) x.task = s.task;
          } catch (err) { ui.toast(err.message, { error: true }); }
          updateTodoBadge();
          renderTodo();
          showUndoToast(t("todo.restored_label", { label: s.label }), false);
        });
        setTimeout(() => {
          const cur = lastSessions.find((x) => x.id === s.id);
          if (cur && cur !== s) cur.task = s.task;
          if (todoOn()) renderTodo();
        }, 850);
      });
      btns.appendChild(b);
    };
    if (g === "rest") { /* nobody's turn: nothing to mark */ }
    else if (g !== "done") check(t("common.mark_done"), { state: "done" }, "todo.marked_label_done");
    else check(t("todo.checked"), { seen: true }, "todo.marked_label_seen");
    if (g === "you" || g === "due" || g === "done") {
      add(todoIcon.snoozed, "💤", t("todo.snooze"), async () => {
        const ch = snoozeChoices();
        // Picked, not typed (the deployment notes): the usual times, or a date and time.
        const ans = await ui.ask({
          title: t("todo.snooze_until_when"),
          fields: [{ name: "when", type: "choice", value: String(+ch[0][1]),
                     options: ch.map((c) => ({ value: String(+c[1]), label: `${c[0]} (${fmtUntil(c[1] / 1000)})` })),
                     custom: { type: "datetime", label: t("todo.or_pick_date_time") } }],
          ok: "💤 " + t("todo.snooze"),
        });
        if (ans == null) return;
        const ms = Number(ans.when);
        if (!Number.isFinite(ms) || ms <= Date.now()) return ui.toast(t("todo.could_not_read_date"), { error: true });
        const when = new Date(ms);
        const before = s.task ? JSON.parse(JSON.stringify(s.task)) : null;
        await taskSet(s, { state: "snooze", until: when.getTime() / 1000 });
        // Taken back like ✓ (U7): the toast's 取り消す, or Ctrl+Z
        showUndoToast(t("todo.snoozed_label", { label: s.label }), () => taskSet(s, { restore: before }).then(() => renderTodo()));
      });
    }
    // ⏰ 今やる asks what it needs of you, the one it had first (aiza-verbs B6: chosen by
    // hand too, never dropped by a change by hand)
    if (g === "snooze" && tk.state === "snooze") add(todoIcon.dueNow, "⏰", t("todo.do_now"), async () => {
      const had = s.task && NEED_RANK[s.task.need] !== undefined ? s.task.need : "decide";
      const ans = await ui.ask({
        title: t("todo.do_now"),
        fields: [{ name: "need", type: "choice", value: had,
                   options: ["decide", "check", "hand"].map((k) => ({ value: k, label: `${NEED_MARK[k]} ${t({ decide: "common.needs", check: "common.need_check", hand: "common.need_hand" }[k])}` })) }],
        ok: "⏰ " + t("todo.do_now"),
      });
      if (ans == null) return;
      await taskSet(s, { state: "you", need: ans.need });
    });
    row.appendChild(btns);
    // The same ⋯ as the session's row in the list, at the row's right (2026-12-04, the user); none for
    // another person's session, as in the list
    const menu = ui.names.rowMenu ? ui.names.rowMenu("session", s) : null;
    if (menu) row.append(...menu);
    return row;
  }
  async function loadTodo(light) {
    // The extensions' own parts of this list need them loaded (/todo
    // opened directly starts before they are).
    if (extLoaded) await extLoaded;
    await Promise.all([
      refreshSessions({ light: !!light }).catch(() => {}),
      ...window.aizaExt.loadAll(),
    ]);
    todoEverLoaded = true;
    if (refreshOn()) renderTodo();
  }
  // In the same page (2026-11-08, after trying voice mode): a new page has
  // no user activation, so the browser would not let voice mode speak there.
  // ✅ and the entries still are links (/todo, /agents/#<id>; a middle click
  // or a new tab works as before), but a plain click switches the view here
  // and moves the URL with history.pushState; Back returns.
  const plainClick = (e) => e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey;
  // view: 仕事's view to show (ball | week | usage), else the one last shown.
  // Never a history entry of its own (the deployment notes: a view of a tab).
  function showTodoView(push, view) {
    if (view && TODO_OF_VIEW[view]) todoLast = { ...todoLast, ...TODO_OF_VIEW[view] };
    if (todoOn()) {
      if (view && viewOfTodo(ui.get().todo) !== view) ui.set({ todo: { ...todoLast, chain: null } });
      loadTodo(true);
      return;
    }
    const show = () => {
      ui.set({ todo: { ...todoLast, chain: null } });
      document.body.classList.add("todo-page");
      document.title = t("common.todo") + " - " + t("common.ai_za");
      // At once from the list this page already has (2026-11-10, the user), then again when the fresh one arrives.
      // "確認中…" only when there is no list yet (/todo opened directly).
      renderTodo();   // 「確認中…」 by itself until there is a list
      todoModalEl.hidden = false;
      loadTodo(true);
    };
    const afterOverlay = show;
    // Something an extension shows over the page (aizaExt closeOverlay)
    // goes first.
    if (!window.aizaExt.closeOverlay(() => setTimeout(afterOverlay, 0))) afterOverlay();
  }
  // Closed: an open ⋯ of the tree goes with it (the tree's element stays,
  // and the next opening showed the old ⋯ still open -- タスクR 2026-11-23).
  function closeTodoState() {
    treeMenuClose();
    ui.set({ todo: null });
    if (todoRootDrawn && html) { window.preact.render(null, todoModalEl.querySelector(".box")); todoRootDrawn = false; }
  }
  function hideTodoView(then) {
    if (!todoOn()) { if (then) then(); return; }
    const done = () => {
      closeTodoState();
      document.body.classList.remove("todo-page");
      document.title = `${t("common.ai_za")} (${SHORT_HOSTNAME})`;
      todoModalEl.hidden = true;
      refreshSessions().catch(() => {});
      if (then) then();
    };
    done();
  }
  // A session from the to-do list or the tree: on top of /todo, not instead
  // of it (Back closes the session and the popstate below shows the list
  // again), in this page (voice mode goes on).
  function openSessionOverTodo(meta) {
    closeTodoState();
    document.body.classList.remove("todo-page");
    document.title = `${t("common.ai_za")} (${SHORT_HOSTNAME})`;
    todoModalEl.hidden = true;
    chatNow.open(meta, null, [], true);
  }
  todoModalEl.addEventListener("click", (e) => {
    const a = e.target.closest("a");
    if (!a || !plainClick(e)) return;
    const href = ui.localPath(a.getAttribute("href") || "");
    const m = /^\/agents\/#([0-9a-f]{8,32})$/.exec(href);
    if (m) {
      e.preventDefault();
      const meta = lastSessions.find((x) => x.id === m[1]);
      if (!meta) return;
      openSessionOverTodo(meta);
    } else if (href === "/agents/" || href === "/work") {
      e.preventDefault();
      ui.tabs.show("work", "tree");   // back to the tab's own view: not stacked (the deployment notes Z1, the user)
    }
  });
  if (TODO_PAGE) {
    // After every page script has run, not just this file (2026-11-24: a
    // setTimeout(0) could fire while a later script, api.js, was still being
    // fetched -- "api is not defined" on /todo opened directly).
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => showTodoView(false, ui.tabs.start.view), { once: true });
    else setTimeout(() => showTodoView(false, ui.tabs.start.view), 0);
  }
  // The to-do views are 仕事's (page.js showTab): its own to give.
  ui.pages.showTodo = (view) => showTodoView(false, view);
  ui.pages.hideTodo = () => hideTodoView();
  ui.pages.todoOn = () => todoOn();
  ui.pages.refreshOn = () => refreshOn();
  setInterval(() => { if (refreshOn() && document.visibilityState === "visible") loadTodo(true); }, 30000);
  document.addEventListener("visibilitychange", () => { if (refreshOn() && document.visibilityState === "visible") loadTodo(true); });
