// The session list (the list page): folders, rows, the archive and the shared
// sections, the patrol bar, dragging rows, archive / undo, tmux sessions to adopt.
//
// One of the page's own scripts (the deployment notes): one global scope
// with the others, loaded after page.js and before app.js. What runs here at
// load uses only this file and the earlier ones. Moved out of app.js
// 2026-11-24; the indentation is app.js's.
"use strict";
// The marks of the list's own words as Lucide icons, called by meaning (icons.js, 2026-12-16).
const Ico = window.aizaIcons;

  // The list's own state and badge (only it uses them; from form.js, 2026-11-24).
  // A built-in folder's own archive list (ownArchive): folder id -> its
  // archived sessions, and which of those lists are open.
  const extArchived = new Map();
  const extArchivedOpen = new Set();
  // The archive's 済んだ木: open or closed as this browser left it (2026-12-26, the user).
  let doneTreesOpen = true;
  try { doneTreesOpen = localStorage.getItem("aiza-done-trees") !== "0"; } catch (e) {}
  const openSharedOwners = new Set();
  // "確認待ち" (the deployment notes): the backend saw a Claude Code dialog (a
  // permission prompt or a choice) on this session's screen.
  function waitingBadge(meta) {
    if (meta.waiting) return `<span class="badge waiting-badge">${t("common.waiting")}</span>`;
    // the deployment notes: the state Claude declared, as a small mark on the row.
    const tk = !meta.owner && !meta.archived && meta.task;
    if (!meta.owner && !meta.archived && meta.codex_limit)
      return `<span class="badge task-badge limit-badge">${Ico.icHTML(Ico.ICON.waiting, "⏳")} ${escapeHtml(codexLimitLabel(meta.codex_limit))}</span>`;
    if (!tk) return "";
    // 要判断 in three (2026-12-03): 要手伝い・要判断・要確認, by the kind the session said (`need`)
    if (tk.state === "you") return `<span class="badge waiting-badge need-${tk.need || "decide"}">${t({ hand: "common.need_hand", check: "common.need_check" }[tk.need] || "common.needs")}</span>`;
    // a usage-limit stop (2026-12-11, the user): ⏳ and when it ends
    if (tk.state === "snooze" && tk.limit) return `<span class="badge task-badge limit-badge">${Ico.icHTML(Ico.ICON.waiting, "⏳")} ${escapeHtml(t(tk.limit_known ? "limit.badge" : "limit.badge_guess", { when: limitWhen(tk.until) }))}</span>`;
    if (tk.state === "snooze") {
      const d = new Date((tk.until || 0) * 1000);
      return `<span class="badge task-badge${d <= new Date() ? " due" : ""}">${Ico.icHTML(Ico.ICON.snoozed, "💤")}${d.getMonth() + 1}/${d.getDate()}</span>`;
    }
    if (tk.state === "done" && !tk.seen) return `<span class="badge task-badge">${t("common.done")}</span>`;
    return "";
  }

  // This file's own elements of the page (only it uses them; from page.js, 2026-11-24).
  const sessionsEl = document.getElementById("sessions");
  const archiveToggleBtn = document.getElementById("archive-toggle-btn");
  const archivedListEl = document.getElementById("archived-list");
  // Sessions others shared with me, folded like the archive and grouped by
  // owner (the deployment notes).
  const sharedToggleBtn = document.getElementById("shared-toggle-btn");
  const sharedListEl = document.getElementById("shared-list");
  const sharedArchiveGroupEl = document.getElementById("shared-archive-group");

  // Queries used by list DnD must stay inside normal rows. The shared/archive
  // block is rendered between folder and folderless rows, but is never a
  // source row or target for the ordinary session-list drag.
  function normalListElements(selector) {
    return Array.from(sessionsEl.querySelectorAll(selector)).filter((el) => !sharedArchiveGroupEl.contains(el));
  }
  function normalListNodes() {
    return Array.from(sessionsEl.children).filter((el) => el !== sharedArchiveGroupEl);
  }

  // Manual drag order of the session list: an array of
  // session ids, persisted server-side (GET/POST /session-order) so it
  // survives reloads and other devices. Sessions not in it (new, or from
  // before this feature existed) fall back to the usual alive/ended sort --
  // see applyCustomOrder(). Kept alongside the last full sessions array
  // (own + shared, unfiltered by machine) so a drag on the filtered view can
  // be merged back into a full order without losing hidden sessions' spots.
  // (Declared here, where they change; read from the other files too.)
  let sessionOrder = [];
  let lastSessions = [];
  // Where a session runs (sessionKind's place), from its meta or its row here; null: not known here.
  ui.placeOf = (sid, owner, meta) => {
    const s = meta || lastSessions.find((x) => x.id === sid && (x.owner || "") === (owner || ""));
    if (!s || s.mail === true) return s ? "mail" : null;
    const k = sessionKind(s);
    return k.atHome ? "host" : k.place;     // one's own PC (the deployment notes) is behind the same window as the host
  };
  let dragState = null;
  // Archived sessions are display-only: hidden
  // from the main list, shown instead in #archived-list once the toggle
  // button is pressed. Recomputed on every refreshSessions(); archivedVisible
  // survives across refreshes (a manual toggle) but resets to closed on
  // reload, same as sessionMachine/currentMachine.
  let archivedVisible = false;
  let lastArchivedSessions = [];
  let sharedVisible = false;
  let lastSharedSessions = [];
  // owner -> {root id: [folder name, ...]}: where each owner keeps the trees they share with this user
  // (/shared-with-me's tree_folders, 2026-12-08), for 📁 <owner> in the owner's folders' shape
  let sharedTreeFolders = {};

  // Rows a browser without the needed passkey window gets back from
  // GET /sessions with label "🔒" and locked: true (aiza-backend's
  // redact_locked_sessions). This bar above it (not inside #sessions, whose
  // children the drag-reorder code counts) asks for the passkey by itself
  // once (autoAskPasskey, 2026-11-17) and keeps the button for a browser
  // that wants a tap first; a tap on a locked row asks first and then opens
  // the row with its real name (2026-10-09, at the user's request).
  const lockedListBarEl = document.createElement("div");
  lockedListBarEl.hidden = true;
  lockedListBarEl.className = "locked-bar";   // style.css
  const lockedListTextEl = document.createElement("span");
  lockedListTextEl.className = "locked-text";
  const lockedListBtnEl = document.createElement("button");
  lockedListBtnEl.type = "button";
  Ico.setLabel(lockedListBtnEl, t("list.unlock_show"));
  lockedListBtnEl.className = "locked-unlock btn btn-default btn-sm";
  lockedListBarEl.append(lockedListTextEl, lockedListBtnEl);
  // Above the list and its folders, not under them (2026-11-03, the user).
  const listToolsEl = document.getElementById("tree-tools");
  listToolsEl.parentNode.insertBefore(lockedListBarEl, listToolsEl);
  let lockedListTier = "host";

  function lockedTierFor(list) {
    return list.some((s) => sessionKind(s).root) ? "root" : "host";
  }

  async function unlockAndRefresh(tier) {
    await ensureUnlocked(tier);
    return refreshSessions();
  }

  // 処理中 through the passkey and the list's refresh (the deployment notes)
  lockedListBtnEl.addEventListener("click", () => ui.busy(lockedListBtnEl, () => unlockAndRefresh(lockedListTier)).catch(() => {}));

  async function openLockedSession(s, stillCurrent = null) {
    const pending = ui.drawer.beginChatLoad();
    try {
      const all = await unlockAndRefresh(sessionKind(s).root ? "root" : "host");
      const fresh = (all || []).find((x) => x.id === s.id && (x.owner || null) === (s.owner || null));
      if (stillCurrent && (!stillCurrent() || !fresh || fresh.locked)) return;
      if (pending.isConnected) chatNow.open(fresh || s);
    } catch (e) {
      if (pending.isConnected) ui.toast(e.message, { error: true });
    } finally {
      pending.remove();
    }
  }

  // ---- Session folders (the deployment notes, 2026-11-04, user request) ----
  //
  // The list is a tree: folders (unlimited depth) hold sessions and other folders. An extension may add built-in
  // ones (aizaExt folders; the server's own list has them first), and a
  // default folder for a session no folder was chosen for (aizaExt
  // folderOf). Stored per user as GET/POST /folders ({folders, assign}); a
  // session's place is assign[id] ("" = top), else that default, else the top.
  // A folder's 🗄 covers everything under it; its grey dot resumes sessions
  // recorded in last_stopped. Rows and folders move by
  // dragging ⠿: onto the middle of a folder row puts the item in it,
  // between rows puts it where it was dropped.
  let folderDoc = { folders: [], assign: {} };
  let folderSaving = 0;
  let orderSaving = 0;
  // Bumped by every local change to the order or the folders, so a list
  // refresh that started before it does not put the old state back.
  let listEditSeq = 0;
  let lastVisibleSessions = [];
  let listLoaded = false;  // the first GET /sessions answered (no hint before it)
  const FOLDERS_OPEN_KEY = "aiza-folders-open";
  const openFolders = new Set();
  try { for (const id of JSON.parse(localStorage.getItem(FOLDERS_OPEN_KEY) || "[]")) openFolders.add(id); } catch (e) {}
  // A built-in folder may keep its open state under a key of its own too
  // (aizaExt folders, openKey): read when it registers.
  function readExtOpenKeys() {
    for (const f of window.aizaExt.folders()) {
      if (!f.openKey) continue;
      try { if (localStorage.getItem(f.openKey) === "1") openFolders.add(f.id); } catch (e) {}
    }
  }
  const openArchivedFolders = new Set();
  function saveOpenFolders() {
    try { localStorage.setItem(FOLDERS_OPEN_KEY, JSON.stringify([...openFolders])); } catch (e) {}
    for (const f of window.aizaExt.folders()) {
      if (!f.openKey) continue;
      try { localStorage.setItem(f.openKey, openFolders.has(f.id) ? "1" : "0"); } catch (e) {}
    }
  }
  function folderById(id) {
    return folderDoc.folders.find((f) => f.id === id) || null;
  }
  function folderOfSession(s) {
    const a = folderDoc.assign[s.id];
    if (a !== undefined) return a && folderById(a) ? a : null;
    const d = window.aizaExt.folderOf(s);
    return d && folderById(d) ? d : null;
  }
  function childFolders(parentId) {
    return folderDoc.folders.filter((f) => (f.parent || null) === parentId);
  }
  // The folder itself or any folder above it is archived.
  function folderHidden(id) {
    for (let f = id && folderById(id); f; f = f.parent && folderById(f.parent)) {
      if (f.archived) return true;
    }
    return false;
  }
  function folderAncestors(id) {
    const out = [];
    for (let f = id && folderById(id); f; f = f.parent && folderById(f.parent)) out.push(f.id);
    return out;
  }
  function folderSubtree(id) {
    const out = new Set([id]);
    let grew = true;
    while (grew) {
      grew = false;
      for (const f of folderDoc.folders) {
        if (f.parent && out.has(f.parent) && !out.has(f.id)) { out.add(f.id); grew = true; }
      }
    }
    return out;
  }
  function sessionsInSubtree(id, list) {
    const ids = folderSubtree(id);
    return list.filter((s) => ids.has(folderOfSession(s)));
  }
  function openFolderPath(id) {
    const path = folderAncestors(id);
    if (path.every((x) => openFolders.has(x))) return;
    for (const x of path) openFolders.add(x);
    saveOpenFolders();
    renderSessionList();
  }
  // Sessions in the order the tree shows them, every folder open.
  function treeOrder(list) {
    const out = [];
    const walk = (pid) => {
      for (const f of childFolders(pid)) if (!f.archived) walk(f.id);
      for (const s of list) if (folderOfSession(s) === pid) out.push(s);
    };
    walk(null);
    return out;
  }
  // Sends only the change (POST /folders/ops), applied by the backend to
  // the tree as it is then: another tab's moves are not overwritten. The
  // change is already made here too, so the list shows it at once.
  // failKey: the toast's words when it fails (the folder share's own, as the
  // session's share says it, aiza-verbs B19).
  async function saveFolders(ops, failKey) {
    listEditSeq++;
    folderSaving++;
    try {
      folderDoc = await api("/folders/ops", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ops }),
      });
    } catch (e) {
      ui.toast(t(failKey || "list.could_not_save_folders_err", { err: e.message }), { error: true });
      folderDoc = await api("/folders").catch(() => folderDoc);
    } finally {
      folderSaving--;
    }
    renderSessionList();
  }
  function newFolderId() {
    return "f" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  }
  async function createFolder(parentId, given) {
    const name = (given !== undefined ? given : (await ui.ask(t("list.folder_name"), "")) || "").trim();
    if (!name) return;
    const f = { id: newFolderId(), name, parent: parentId, archived: false, last_stopped: [] };
    folderDoc.folders.push(f);
    if (parentId) { for (const x of folderAncestors(parentId)) openFolders.add(x); saveOpenFolders(); }
    await saveFolders([{ op: "put", folder: f }]);
  }
  async function renameFolder(f) {
    const name = ((await ui.ask(t("list.new_name"), f.name)) || "").trim();
    if (!name || name === f.name) return;
    f.name = name;
    await saveFolders([{ op: "put", folder: { id: f.id, name } }]);
  }
  // A folder's 作業フォルダ (the deployment notes): relative to ~/sandhome
  // for the sandbox, to $HOME for host-shell and to /root for root-shell;
  // a folder without one uses the nearest folder above's.
  async function setFolderWorkdir(f) {
    const raw = await ui.ask(t("list.working_folder_relative_sandhome_in"), f.workdir || "");
    if (raw === null) return;
    const workdir = raw.trim().replace(/^~\//, "").replace(/^\/+|\/+$/g, "");
    if (workdir.split("/").includes("..")) { ui.toast(t("list.not_allowed"), { error: true }); return; }
    f.workdir = workdir;
    await saveFolders([{ op: "put", folder: { id: f.id, workdir } }]);
  }
  function folderEffectiveWorkdir(id) {
    for (let f = id && folderById(id); f; f = f.parent && folderById(f.parent)) {
      if (f.workdir) return f.workdir;
    }
    return folderDoc.root_workdir || "";   // the top's (its row's ⋯)
  }
  // ＋ → このフォルダで新しいセッション: the bar above the list says where
  // it goes; 開始 sends the folder, and the backend starts it in the
  // folder's 作業フォルダ (made if missing) and files it there.
  let newSessionFolder = null;
  const nsbFolderEl = document.getElementById("nsb-folder");
  // For the start screen (form.js, the deployment notes 段3): its folder, and the
  // names already taken (its name suggestion).
  ui.start = Object.assign(ui.start || {}, {
    setFolder: (id) => setNewSessionFolder(id),
    folderWorkdir: (id) => folderEffectiveWorkdir(id && folderById(id) ? id : null),
    names: () => lastSessions.filter((s) => !s.owner).map((s) => s.label),
  });
  function setNewSessionFolder(id) {
    newSessionFolder = id && folderById(id) ? id : null;
    nsbFolderEl.hidden = !newSessionFolder;
    nsbFolderEl.innerHTML = "";
    if (!newSessionFolder) return;
    const wd = folderEffectiveWorkdir(id);
    const span = document.createElement("span");
    span.replaceChildren(Ico.ic(Ico.ICON.folder, "📁"), " " + folderById(id).name + (wd ? " · " + t("list.working_folder_dir", { dir: wd }) : ""));
    const x = document.createElement("button");
    x.replaceChildren(Ico.ic(Ico.ICON.close, "✕"));
    x.title = t("list.do_not_put_in_folder");
    x.addEventListener("click", () => setNewSessionFolder(null));
    nsbFolderEl.append(span, x);
  }
  async function deleteFolder(f) {
    const subs = childFolders(f.id).length;
    const inside = lastSessions.filter((s) => !s.owner && folderOfSession(s) === f.id).length;
    if (subs || inside) {
      ui.toast(t("list.name_not_empty_so_cannot", { name: f.name, f: subs, n: inside }), { error: true });
      return;
    }
    if (!(await ui.confirm(t("list.delete_folder_name", { name: f.name }), { danger: true }))) return;
    folderDoc.folders = folderDoc.folders.filter((x) => x.id !== f.id);
    openFolders.delete(f.id);
    saveOpenFolders();
    await saveFolders([{ op: "delete", id: f.id }]);
  }
  // Its sessions go with it, and come back with it (the backend's
  // archive_folder_sessions; 2026-12-04, the user, D2).
  // Archiving asks first, saying how many chats and folders go with it (2026-12-08, the user).
  async function archiveFolder(f, archived) {
    if (archived) {
      const n = sessionsInSubtree(f.id, lastSessions.filter((s) => !s.owner && !s.archived)).length;
      const sub = folderSubtree(f.id).size - 1;
      if (!(await ui.confirm(t("list.archive_folder_confirm", { name: f.name, n, m: sub }), { danger: n > 0 || sub > 0 }))) return;
    }
    f.archived = archived;
    await saveFolders([{ op: "put", folder: { id: f.id, archived } }]);
    await refreshSessions();
    if (archived) {
      pushUndo(() => restoreArchived({ id: f.id, label: f.name, folder: true }));
      showUndoToast(t("list.archived_folder_label", { label: f.name }), true);
    }
  }
  // A session archived since the last folder stop stays in the archive.
  function folderResumable(f) {
    const ids = new Set(f.last_stopped || []);
    return lastVisibleSessions.filter((s) => ids.has(s.id) && !s.owner && !s.alive && !s.archived);
  }
  // Resume: only what this folder's last stop stopped, two at a time.
  async function resumeFolder(f) {
    let list = folderResumable(f);
    if (!list.length) return;
    if (!(await ui.confirm(t("list.resume_n_sessions_last_stop", { name: f.name, n: list.length })))) return;
    if (list.some((s) => s.locked)) {
      try {
        await unlockAndRefresh(lockedTierFor(list.filter((s) => s.locked)));
      } catch (e) {
        ui.toast(e.message, { error: true });
        return;
      }
      list = folderResumable(f);
    }
    const failed = [];
    await runLimited(list, 2, async (s) => {
      if (!canResumeEnded(s)) { failed.push(`${s.label}: ${t("list.kind_cannot_resumed")}`); return; }
      try {
        await withUnlockRetry(() => api("/sessions", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(resumeBody(s)),
        }));
      } catch (e) {
        // already running (resumed elsewhere meanwhile): that is what was wanted (2026-12-04, the review)
        if (!e.runningSession) failed.push(`${s.label}: ${e.message}`);
      }
    });
    f.last_stopped = [];
    await saveFolders([{ op: "put", folder: { id: f.id, last_stopped: [] } }]);
    if (failed.length) ui.toast(t("list.could_not_resume") + "\n" + failed.join("\n"), { error: true });
    await refreshSessions();
  }
  async function runLimited(items, n, fn) {
    const queue = [...items];
    await Promise.all(Array.from({ length: Math.min(n, queue.length) }, async () => {
      while (queue.length) await fn(queue.shift());
    }));
  }

  // A folder's rows a little to the right, and the open folder with what
  // it holds in a frame (2026-11-27, the user): the rows stay
  // one flat list (the drag counts on it), so the frames are drawn over it.
  function indentRow(row, depth) {
    row.dataset.depth = depth;
    if (depth) row.style.marginLeft = `calc(${Math.min(depth, 8)} * var(--folder-indent, 0.45rem))`;
  }
  function drawFolderFrames(listEl) {
    let layer = listEl._frames;
    if (!layer) {
      layer = listEl._frames = document.createElement("div");
      layer.className = "folder-frames";
      listEl.before(layer);   // under the rows: a chosen row's ground lies over the lines
      const host = listEl.parentElement;
      if (getComputedStyle(host).position === "static") host.style.position = "relative";
      let queued = false;
      new ResizeObserver(() => {
        if (queued) return;
        queued = true;
        requestAnimationFrame(() => { queued = false; drawFolderFrames(listEl); });
      }).observe(listEl);
    }
    layer.textContent = "";
    if (listEl.hidden) return;
    const host = listEl.parentElement, hb = host.getBoundingClientRect();
    const dx = host.scrollLeft - hb.left - host.clientLeft, dy = host.scrollTop - hb.top - host.clientTop;
    const rows = Array.from(listEl.children);
    rows.forEach((r, i) => {
      if (!r.classList.contains("folder-row") || r.dataset.open !== "1") return;
      const d = +r.dataset.depth || 0;
      let last = null;
      for (let j = i + 1; j < rows.length; j++) {
        const x = rows[j];
        if (x.dataset.depth === undefined || +x.dataset.depth <= d) break;
        last = x;
      }
      if (!last) return;
      const a = r.getBoundingClientRect(), b = last.getBoundingClientRect();
      const f = document.createElement("div");
      // The selected folder's frame is lit (2026-11-27, the user).
      f.className = "folder-frame" + (sel && sel.kind === "folder" && sel.id === r.dataset.folderId ? " sel" : "");
      f.style.cssText = `left:${a.left + dx}px;top:${a.top + dy}px;width:${a.width}px;height:calc(${b.bottom - a.top}px + var(--folder-frame-bottom, 4px))`;
      layer.appendChild(f);
    });
  }
  // A folder's icon with its ▸/▾ small at its lower right (2026-11-27, the
  // user).
  // A built-in folder's label starts with its own icon.
  // the ▶ / ▼ small at the icon's lower right, as icons
  const foldTogHtml = (open) => `<span class="ftog">${Ico.icHTML(open ? Ico.ICON.foldOpen : Ico.ICON.foldClosed, open ? "▼" : "▶")}</span>`;
  function folderLabelHtml(open, label, icon) {
    if (!icon) {
      const m = /^(\p{Extended_Pictographic}(?:\uFE0F|\u200D\p{Extended_Pictographic})*)\s*/u.exec(label);
      icon = m ? m[1] : "📁";
      if (m) label = label.slice(m[0].length);
    }
    return `${foldTogHtml(open)}<span class="ficon">${Ico.labelHTML(icon)}</span> <span class="folder-name">${escapeHtml(label)}</span>`;
  }
  function makeFolderRow(f, depth, list) {
    const inside = sessionsInSubtree(f.id, list);
    const alive = inside.filter((s) => s.alive).length;
    const waiting = inside.filter((s) => s.waiting).length;
    const open = openFolders.has(f.id);
    // A built-in folder (aizaExt folders): its own label, a drag handle only
    // if it says so, and only ＋ for a folder inside it.
    const builtin = window.aizaExt.folder(f.id);
    const row = document.createElement("div");
    row.className = "session-row item-row item-sm item-link folder-row";
    row.dataset.folderId = f.id;
    if (open) row.dataset.open = "1";
    const selected = !!(sel && sel.kind === "folder" && sel.id === f.id);
    if (selected) row.classList.add("sel");
    if (f.workdir) row.title = t("list.working_folder_dir", { dir: f.workdir });
    row.innerHTML = `
      <div class="folder-main">
        ${builtin && !builtin.draggable ? "" : `<span class="drag-handle" title="${t("common.drag_move")}">${Ico.icHTML(Ico.ICON.grip, "⠿")}</span>`}
        ${alive ? '<span class="folder-status-space" aria-hidden="true"></span>' : '<span class="dot stopped"></span>'}
        <span class="label">${builtin ? folderLabelHtml(open, builtin.label || f.name) : folderLabelHtml(open, f.name, "📁")}</span>
        <span class="meta">${inside.length}</span>${waiting ? `<span class="badge waiting-badge">${t("common.waiting")}${waiting}</span>` : ""}${(f.shared_with || []).length || (f.shared_read || []).length ? `<span class="meta" title="${t("list.shared_folder")}">🧑‍🤝‍🧑</span>` : ""}${f.workdir ? `<span class="workdir">~/${escapeHtml(f.workdir)}</span>` : ""}
      </div>`;
    indentRow(row, depth);
    // A tap opens and closes it (2026-11-28: no selection since the top
    // row's ＋ went into the ⋯).
    row.addEventListener("click", (e) => {
      if (open) openFolders.delete(f.id); else openFolders.add(f.id);
      saveOpenFolders();
      renderSessionList();
    });
    const handle = row.querySelector(".drag-handle");
    if (handle) wireSessionDrag(handle, row);
    const dot = row.querySelector(".dot");
    if (dot && folderResumable(f).length) {
      dot.classList.add("resumable");
      dot.title = t("list.tap_resume_what_last_stop");
      dot.addEventListener("click", (e) => { e.stopPropagation(); resumeFolder(f); });
    }
    // Making a session, a folder or a tree in it is in its ⋯ (2026-11-28,
    // the user).
    // Its own actions in one ⋯, as a session's (2026-11-27, the user).
    if (!builtin) folderMenu(row, f);
    return row;
  }

  // A folder's pen (2026-12-06, the user): a session's ✎ in its layout -- what it does on
  // one row (🗑 right of 🗄), then its 共有の欄 (share.js drawShareSection; was a window of its own) --
  // drawn each time it opens, in the list and in 探す's rows (ui.names.rowMenu).
  function folderMenu(row, f) {
    const acts = document.createElement("div");
    acts.className = "row-acts session-menu folder-menu menu";
    acts.hidden = true;
    const close = () => { acts.hidden = true; };
    const fill = () => {
      const x = folderById(f.id) || f;
      acts.replaceChildren();
      const bar = document.createElement("div");
      bar.className = "share-save share-acts";
      const item = (cls, icon, label, title, fn) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = cls;
        b.dataset.act = cls.split(" ")[0];
        if (icon === "dir") { const i = document.createElement("i"); i.className = "dir-icon"; b.appendChild(i); } else b.append(Ico.labelNodes(icon));
        if (title) b.title = title;
        const l = document.createElement("span");
        l.textContent = label;
        b.appendChild(l);
        b.addEventListener("click", () => { close(); fn(); });
        bar.appendChild(b);
      };
      makeItems(item, { folder: x.id });
      item("edit-btn", "🏷️", t("common.rename"), "", () => renameFolder(x));
      item("workdir-btn", "dir", t("list.set_working_folder"), "", () => setFolderWorkdir(x));
      item("archive-btn", "🗄", t("list.archive"), t("list.archive_folder_everything_in"), () => archiveFolder(x, true));
      if (!childFolders(x.id).length && !lastSessions.some((s) => !s.owner && folderOfSession(s) === x.id)) {
        item("delete-btn risky", "🗑", t("common.delete"), t("list.delete_empty_folder"), () => deleteFolder(x));
      }
      acts.appendChild(bar);
      // A failure is said as the session's share says it (B19): saveFolders toasts it. The list is drawn
      // anew after it: this pen opened again on the folder's new row (or this one, in 探す).
      const run = async (op) => {
        await saveFolders([op], op.op === "unshare" ? "share.could_not_stop_sharing_err" : "share.could_not_share_err");
        if (acts.isConnected) { fill(); acts.hidden = false; return; }
        const again = document.querySelector(`#sessions [data-folder-id="${CSS.escape(x.id)}"] > .row-more`);
        if (again) again.click();
      };
      // 共有 in a Dialog (a Drawer on a phone), as a session's (2026-12-18): the pen's menu has no field
      item("share-open-btn", "👥", t("share.open_short").replace(/^\S*\s*/, ""), t("share.share_title"), () => {
        const d = ui.dialog(t("share.section_caption"));
        const draw = () => {
          const y = folderById(f.id) || f;
          d.body.replaceChildren();
          // everyone reads only; a person may co-work
          ui.shareSection(d.body, {
            entries: [...(y.shared_read || []).map((u) => ({ u, m: "read" })), ...(y.shared_with || []).map((u) => ({ u, m: "write" }))],
            note: t("share.folder_note"), tip: t("share.every_session_in_shared_including"),
            writeOk: (everyone) => !everyone,
            add: async (username, mode) => { await saveFolders([{ op: "share", id: y.id, username, mode }], "share.could_not_share_err"); if (d.el.isConnected) draw(); },
            remove: async (username) => { await saveFolders([{ op: "unshare", id: y.id, username }], "share.could_not_stop_sharing_err"); if (d.el.isConnected) draw(); },
          });
        };
        draw();
      });
    };
    const more = document.createElement("button");
    more.className = "row-more pen item-actions";   // a pen, as a session's (2026-12-05, the user)
    more.innerHTML = ui.menuSvg;
    more.title = t("list.row_actions");
    more.setAttribute("aria-label", t("list.row_actions"));
    more.setAttribute("aria-haspopup", "menu");
    ui.expandedWith(more, acts);
    more.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = acts.hidden;
      for (const m of document.querySelectorAll(".row-acts")) m.hidden = true;
      if (open) fill();
      acts.hidden = !open;
    });
    // its own controls: the row under it neither opens nor folds
    for (const ev of ["click", "pointerdown", "keydown"]) acts.addEventListener(ev, (e) => e.stopPropagation());
    row.append(more, acts);
  }

  // ---- Making (2026-11-28, the user's mock) ----
  // The top row's ＋ 🤖 / ＋ 📁 / ＋ 🌳 went into the ⋯ of the place each
  // makes in: a folder's (here), a tree item's (tree.js treeMenuItems) and
  // the row with only a ⋯ above 🗄 アーカイブを開く (the top, in no folder).
  // No selected row any more: ui.sel stays, empty, for what still asks.
  const sel = null;
  ui.sel = { get: () => null, is: () => false, set: () => {}, startCtx: () => ({}) };
  async function makeTreeIn(folder) {
    const f = folder && folderById(folder);
    const title = ((await ui.ask(f ? t("list.new_tree_in_folder", { name: f.name }) : t("tree.title_job"), "")) || "").trim();
    if (!title) return;
    if (folder) { openFolders.add(folder); saveOpenFolders(); }
    ui.trees.add(title, folder);
  }
  // The three, into a ⋯ made by item(cls, icon, label, title, fn).
  function makeItems(item, where) {
    const folder = where.folder || null;
    item("make-session-btn", "🤖", t("list.make_session"), "", () => { madeFromMenu(); ui.start.open(folder ? { folder } : {}); });
    if (ui.chatWarm) ui.chatWarm();     // a ⋯ with 🤖 in it: a chat started ahead for it
    item("make-folder-btn", "📁", t("list.make_folder"), "", () => { madeFromMenu(); createFolder(folder); });
    item("make-tree-btn", "🌳", t("list.make_tree"), "", () => { madeFromMenu(); makeTreeIn(folder); });
  }
  // 🤝 協力セッションを作る (the deployment notes, 2026-12-01, the user): the start
  // screen with the 担当's AI, place, folder and working directory in it
  // (all changeable); once made, the new session helps it (the store's
  // help with {lead}; talkto with no time limit; nothing in the tree).
  function helperStartCtx(s) {
    const k = sessionKind(s);
    const kind = k.ai || (k.localShell || /^shell-/.test(k.preset) ? "shell" : "claude");
    const place = k.place === "ssh" ? "ssh:" + k.machine : k.place;
    let cwd = null;
    if (s.cwd) cwd = k.place === "ssh" || k.place === "host" || k.place === "root" ? s.cwd : s.cwd.replace(/^.*\/sandhome(\/|$)/, "");
    return {
      kind, place, cwd,
      folder: folderOfSession(s) || null,
      title: t("list.helper_title", { s: s.label }),
      note: t("list.helper_note", { s: s.label }),
      async after(meta) {
        try {
          await api("/tree", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ op: "help", lead: s.id, session: meta.id }) });
          ui.trees.reload();
        } catch (e) { ui.toast(t("list.helper_failed", { err: e.message }), { error: true }); }
      },
    };
  }
  // Who may get one: one's own session, not a helper itself, not one
  // aiza-spawn made (it talks to its parent only, whose helper it is).
  // Email, the devbox and root may help each other (2026-12-01, the user).
  function canMakeHelper(s) {
    if (!s || s.owner || s.archived || s.spawned_by || sessionKind(s).atHome) return false;
    return !ui.trees.teams().some((tm) => (tm.helpers || []).some((h) => h.session === s.id && h.owner === ui.trees.me()));
  }
  ui.helper = { canMake: canMakeHelper, start: (s) => ui.start.open(helperStartCtx(s)) };
  // The hint left of the row with only a ⋯ (the deployment notes, 2026-12-01,
  // the user). Long until the person has once made something from a
  // ⋯, short after; the mark is in their own backend (/prefs
  // made_from_menu), so it holds on every device.
  let madeMark = false;
  function madeFromMenu() {
    if (madeMark) return;
    madeMark = true;
    renderPlaceHint();
    api("/prefs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ made_from_menu: true }) }).catch(() => {});
  }
  ui.madeFromMenu = madeFromMenu;
  let placeHintEl = null;
  function renderPlaceHint() {
    if (!placeHintEl) return;
    // the short words where the long ones do not fit (style.css: .ph-long / .ph-short by the width)
    const long = document.createElement("span"), short = document.createElement("span");
    long.className = "ph-long"; short.className = "ph-short";
    window.aizaI18n.fill(long, t(madeMark ? "list.place_hint_short" : "list.place_hint"));
    window.aizaI18n.fill(short, t("list.place_hint_short"));
    placeHintEl.replaceChildren(long, short);
  }
  // Asked at the first draw (api.js is loaded after this file).
  let madeAsked = false;
  function askMadeMark() {
    if (madeAsked) return;
    madeAsked = true;
    api("/prefs").then((p) => { if (p && p.made_from_menu && !madeMark) { madeMark = true; renderPlaceHint(); } }).catch(() => {});
  }
  // The top's 作業ディレクトリ: where a session made in no folder starts,
  // and a folder without one of its own or above it (the deployment notes).
  async function setRootWorkdir() {
    const raw = await ui.ask(t("list.working_folder_relative_sandhome_in"), folderDoc.root_workdir || "");
    if (raw === null) return;
    const workdir = raw.trim().replace(/^~\//, "").replace(/^\/+|\/+$/g, "");
    if (workdir.split("/").includes("..")) { ui.toast(t("list.not_allowed"), { error: true }); return; }
    folderDoc.root_workdir = workdir;
    await saveFolders([{ op: "root", workdir }]);
  }
  // The row with only a ⋯ (2026-11-28, the user).
  const placeRowEl = document.getElementById("top-place-row");
  (function placeRow() {
    const acts = document.createElement("div");
    acts.className = "row-acts menu";
    acts.hidden = true;
    const item = (cls, icon, label, title, fn) => {
      const b = document.createElement("button");
      b.className = cls + " menu-item";
      if (icon === "dir") { const i = document.createElement("i"); i.className = "dir-icon"; b.appendChild(i); } else b.append(Ico.labelNodes(icon));
      if (title) b.title = title;
      const l = document.createElement("span");
      l.textContent = label;
      b.appendChild(l);
      b.addEventListener("click", (e) => { e.stopPropagation(); acts.hidden = true; fn(); });
      acts.appendChild(b);
    };
    makeItems(item, {});
    item("workdir-btn", "dir", t("list.set_working_folder"), "", () => setRootWorkdir());
    item("adopt-pane-btn", "⇥", t("index.existing_tmux_sessions"), "", chooseTmuxSession);
    const more = document.createElement("button");
    more.type = "button";
    more.className = "row-more";
    more.textContent = "≡";
    more.title = t("list.make_at_top");
    more.setAttribute("aria-label", t("list.make_at_top"));
    more.setAttribute("aria-haspopup", "menu");
    ui.expandedWith(more, acts);
    const toggle = (e) => {
      e.stopPropagation();
      const open = acts.hidden;
      for (const m of document.querySelectorAll(".row-acts")) m.hidden = true;
      acts.hidden = !open;
    };
    more.addEventListener("click", toggle);
    // The hint opens the same menu: the words point at the ✎.
    placeHintEl = document.createElement("button");
    placeHintEl.type = "button";
    placeHintEl.className = "place-hint";
    placeHintEl.setAttribute("aria-haspopup", "menu");
    placeHintEl.addEventListener("click", toggle);
    renderPlaceHint();
    placeRowEl.append(placeHintEl, more, acts);
  })();
  function renderPlaceRow() {
    askMadeMark();
    placeRowEl.title = folderDoc.root_workdir ? t("list.working_folder_dir", { dir: folderDoc.root_workdir }) : "";
  }

  // 仕事's tree (the deployment notes 段4): the work tree's roots in their
  // folders (tree.js ui.trees), each folder's in a box kept across redraws
  // so the tree's own state (an open ⋯) lives on.
  const treeBoxes = new Map();
  function treeBox(key, roots, depth) {
    let box = treeBoxes.get(key);
    if (!box) { box = document.createElement("div"); box.className = "wtree"; treeBoxes.set(key, box); }
    box.style.setProperty("--wd", depth);
    box.dataset.depth = depth;
    ui.trees.mount(box, roots);
    return box;
  }
  // ---- 仕事's tree: what to show (the deployment notes 段4, the user's mock) ----
  // 全部 / 🙋 あなたの番 / ⏳ 3日止まり: the work tree's own filter (its
  // items, tree.js) and the same for the sessions. Stopped sessions are
  // always shown (2026-12-04, the user); 止まったセッションも is gone, and an
  // old "aiza-show-stopped" kept in a browser no longer hides them.
  const treeFilterEl = document.getElementById("tree-filter");
  // 🔍 探す is not here any more: it is one of 仕事's views, /work/search
  // (2026-12-15, the user).
  function syncTreeFilter() {
    for (const b of treeFilterEl.querySelectorAll(".view-tab")) {
      const on = b.dataset.f === ui.trees.filter();
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    }
  }
  treeFilterEl.addEventListener("click", (e) => {
    const b = e.target.closest(".view-tab");
    if (!b) return;
    if (b.dataset.f === "you" && b.classList.contains("on")) {
      turnScopeSel = turnScopeSel === "me" ? "all" : "me";
      try { localStorage.setItem("aiza-turn-scope", turnScopeSel); } catch (e) {}
      syncTurnScope();
    }
    // 📅 週の流れ is 仕事's /work/week (the tree's other look), not a filter of the list
    if (b.dataset.f === "week") { ui.tabs.show("work", "usage"); return; }
    ui.trees.setFilter(b.dataset.f);
    syncTreeFilter();
    renderSessionList();
  });
  // あなたの番 (/work/ball) opened directly: its filter once the page has loaded (the list is drawn from app.js)
  if (ui.tabs.start.view === "ball") document.addEventListener("DOMContentLoaded", () => { ui.trees.setFilter("you"); syncTreeFilter(); }, { once: true });
  syncTreeFilter();
  // search.js opens and closes 探す (and a found tree item sets 全部): the tabs and the list again.
  ui.syncTreeTabs = () => { syncTreeFilter(); renderSessionList(); };
  // 💬 聞く (aiza-quick-ask-1207): one Claude kept warm in this user's box while the list is in use
  // (the backend ends one nobody took after 30 minutes), so the first answer needs no start-up.
  // The button and its panel are ask.js's, read when first pressed.
  let askWarmAt = 0;
  function askWarm() {
    if (Date.now() - askWarmAt < 5 * 60 * 1000 || document.hidden) return;
    askWarmAt = Date.now();
    api("/ask/warm", { method: "POST" }).catch(() => { askWarmAt = 0; });
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden && listLoaded) askWarm(); });
  document.getElementById("ask-btn").addEventListener("click", () => ui.load("ask").then(() => ui.quickAsk.toggle()));
  // 探す's 名前 (search.js, 2026-11-29): the sessions and folders the page has,
  // and showing a folder found there.
  ui.names = {
    // the list read again, and a session of it by id (💬 聞く's own ones too: ask.js)
    refresh: () => refreshSessions(),
    raw: (id) => lastSessions.find((x) => x.id === id) || null,
    whole: () => archivedCopy !== null,   // the archived ones are in too
    sessions: () => lastSessions.filter((x) => x.preset !== "ask").map((x) => ({ s: x, label: x.label || "", archived: !!x.archived, owner: x.owner || null })),
    folders: () => folderDoc.folders.map((f) => ({
      id: f.id, name: f.name || "", archived: folderHidden(f.id),
      path: folderAncestors(f.parent || null).reverse().map((id) => folderById(id).name) })),
    // at a finished tree found by 探す: its fold too (the one kept in the browser stays as it was)
    openArchive: () => { if (!archivedVisible || !doneTreesOpen) { archivedVisible = doneTreesOpen = true; renderArchivedSection(); } },
    // 探す's rows (2026-12-03, the user): the ⋯ of the
    // list's row of the same kind, made the same way ([more, acts]); none for
    // another person's session (as in the list)
    rowMenu: (kind, x) => {
      let row = null;
      if (kind === "folder") {
        const f = folderById(x.id);
        if (!f) return null;
        row = folderHidden(f.id) ? makeArchivedFolderRow(f, 0, false) : makeFolderRow(f, 0, lastSessions);
      } else if (x.owner) return null;
      else if (x.archived) { const box = document.createElement("div"); fillArchivedList(box, [x]); row = box.firstElementChild; }
      else row = makeSessionRow(x);
      const more = row && row.querySelector(":scope > .row-more"), acts = row && row.querySelector(":scope > .row-acts");
      return more && acts ? [more, acts] : null;
    },
    // In the list (an archived one: in the archive, opened down to it); the row, once drawn.
    showFolder: (id) => {
      if (!folderById(id)) return null;
      // opened, as a tap on its row in the list opens it (2026-12-03: the same as the list)
      if (folderHidden(id)) {
        openArchivedFolders.add(id);
        for (const a of folderAncestors(id)) openArchivedFolders.add(a);
        archivedVisible = true;
        renderArchivedSection();
        return archivedListEl.querySelector(`.folder-row[data-folder-id="${CSS.escape(id)}"]`);
      }
      openFolders.add(id);
      saveOpenFolders();
      ui.trees.reveal(id);
      return sessionsEl.querySelector(`.folder-row[data-folder-id="${CSS.escape(id)}"]`);
    },
  };
  // 人の番: 自分 ⇄ 皆 the same way (2026-11-28, the user's decision): 皆 is
  // every item a person holds the ball of (the row says whose).
  const TURN_CHOICES = { me: "index.scope_me", all: "index.scope_all" };
  let turnScopeSel = "me";
  try { const v = localStorage.getItem("aiza-turn-scope"); if (TURN_CHOICES[v]) turnScopeSel = v; } catch (e) {}
  function syncTurnScope() {
    const b = treeFilterEl.querySelector("[data-f=you]");
    b.querySelector(".turn-scope").textContent = t(TURN_CHOICES[turnScopeSel]);
    b.title = t(turnScopeSel === "all" ? "index.only_anyones_turn" : "index.only_your_turn");
    ui.trees.setTurnScope(turnScopeSel);
    for (const x of document.querySelectorAll("#turn-scope-row [data-scope]")) { x.setAttribute("aria-selected", String(x.dataset.scope === turnScopeSel)); x.classList.toggle("on", x.dataset.scope === turnScopeSel); }
  }
  // あなたの番's row: 自分 | 皆 (the tab itself no longer toggles it)
  document.getElementById("turn-scope-row").addEventListener("click", (e) => {
    const b = e.target.closest("[data-scope]");
    if (!b || b.dataset.scope === turnScopeSel) return;
    turnScopeSel = b.dataset.scope;
    try { localStorage.setItem("aiza-turn-scope", turnScopeSel); } catch (e2) {}
    syncTurnScope();
    renderSessionList();
  });
  syncTurnScope();
  function sessionShown(s) {
    const f = ui.trees.filter();
    if (f === "you") return ["you", "due"].includes(taskGroup(s));
    return true;
  }
  // ↕'s row (what to do, 終わる) opens right under the tabs; ↕ again, or
  // Esc, closes it.
  const toolPanelEl = document.getElementById("tool-panel");
  const arrangeRowEl = document.getElementById("arrange-row");
  let toolOpen = null;        // "arrange"
  function closeTool() {
    if (!toolOpen) return;
    toolOpen = null;
    arrangeRowEl.hidden = true;
    setArrange(false);
    toolPanelEl.hidden = true;
  }
  function openTool(name) {
    if (toolOpen === name || name !== "arrange") { closeTool(); return; }
    toolOpen = name;
    toolPanelEl.hidden = false;
    arrangeRowEl.hidden = false;
    setArrange(true);
  }
  ui.tool = { open: openTool, close: closeTool, current: () => toolOpen, startClosed: () => {} };
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || e.isComposing || !toolOpen) return;
    e.preventDefault();
    closeTool();
  });
  // A tree's folder opened (🌳 from a session, the deployment notes 段5), with the folders above it.
  ui.trees.reveal = (fid) => {
    for (let f = fid && folderById(fid), i = 0; f && i < 100; f = f.parent && folderById(f.parent), i++) openFolders.add(f.id);
    saveOpenFolders();
    renderSessionList();
  };
  // A tree's item's session, as the list draws it (tree.js TreeSessionRow).
  ui.trees.sessionRow = (sid) => {
    const s = lastSessions.find((x) => x.id === sid && !x.owner);
    return s && !s.archived && sessionShown(s) ? makeSessionRow(s) : null;
  };
  ui.trees.sessionVisible = (sid) => {
    const s = lastSessions.find((x) => x.id === sid && !x.owner);
    return !!s && !s.archived && sessionShown(s);
  };
  ui.trees.sessionSig = (sid) => {
    const s = lastSessions.find((x) => x.id === sid && !x.owner);
    // the choosing's and the picking's marks are the row's too: without them here it was not made again when they began or ended
    return s ? JSON.stringify([s.label, s.alive, s.waiting, s.archived, s.task, s.codex_limit, s.link, s.preset, sessionShown(s), relOpen.has(s.id), relKids(s),
                               listChoosing() && chooseCan(s), listChoosing(), listPicking(), listPicked.has(s.id)]) : "";
  };
  // The tree came (or came again): its roots' places may have changed.
  ui.trees.loaded = () => { renderSessionList(); renderSharedSection(); };
  // Usage-limit notices above the list, each linked to the chat that stopped.
  function limitWhen(ts) {
    const d = new Date((ts || 0) * 1000), n = new Date();
    const hm = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    return d.toDateString() === n.toDateString() ? hm : `${d.getMonth() + 1}/${d.getDate()} ${hm}`;
  }
  function codexLimitLabel(limit) {
    return limit.reset
      ? t("limit.codex", { when: limitWhen(limit.reset) })
      : t("limit.codex_unknown");
  }
  const limitBar = document.createElement("div");
  limitBar.id = "limit-bar"; limitBar.hidden = true;
  sessionsEl.parentNode.insertBefore(limitBar, sessionsEl);
  function renderLimitBar() {
    const now = Date.now() / 1000;
    const notices = [];
    for (const s of lastSessions) {
      if (s.owner || s.archived || typeof s.id !== "string" || !/^[a-f0-9]{8,32}$/.test(s.id)) continue;
      const task = s.task;
      let notice;
      if (s.codex_limit) {
        notice = "⏳ " + codexLimitLabel(s.codex_limit);
      } else if (task?.limit && task.state === "snooze" && task.until > now) {
        const key = task.limit_place?.startsWith("codex:") ? "limit.stopped_codex"
          : task.limit_known ? "limit.stopped" : "limit.stopped_guess";
        notice = t(key, { when: limitWhen(task.until) });
      } else {
        continue;
      }
      // Follow the normal hash route: current session metadata and passkey handling.
      notices.push(ui.jumpLink(`#${s.id}`, `${notice} · ${s.label || s.id}`));
    }
    limitBar.replaceChildren(...notices);
    limitBar.hidden = !notices.length;
  }

  // 「📺 見本 さんの箱のブラウザを開ける(〜23:59) [開く]」: a bar above the list for one who holds a box-view grant
  // (the deployment notes; 2026-12-11, the user). The grants are root's file, read by the gateway.
  const boxViewBar = document.createElement("div");
  boxViewBar.id = "box-view-mine-bar"; boxViewBar.hidden = true;
  sessionsEl.parentNode.insertBefore(boxViewBar, sessionsEl);
  async function loadBoxViewBar() {
    let rows = [];
    try { rows = ((await api("/box-view/mine")) || {}).grants || []; } catch { rows = []; }
    const now = Date.now() / 1000;
    rows = rows.filter((g) => g && typeof g.owner === "string" && (g.expires_ts || 0) > now);
    boxViewBar.replaceChildren();
    boxViewBar.hidden = !rows.length;
    for (const g of rows) {
      const line = document.createElement("div");
      const span = document.createElement("span");
      span.replaceChildren(Ico.ic(Ico.ICON.boxBrowser, "📺"), " " + t("box_view.you_may_open", { name: g.name || g.owner, until: limitWhen(g.expires_ts) }) + " ");
      const a = document.createElement("a");
      a.href = `${window.aizaBase}/agents/box-view`;
      a.target = "_blank"; a.rel = "noopener";
      a.className = "box-view-open";
      a.textContent = t("box_view.open");
      line.append(span, a);
      boxViewBar.appendChild(line);
    }
  }
  loadBoxViewBar();
  setInterval(loadBoxViewBar, 5 * 60 * 1000);

  function renderSessionList() {
    if (dragState) return;
    renderPlaceRow();
    renderLimitBar();
    const visible = lastVisibleSessions;
    ui.trees.load();
    // A session an item of a tree holds is in that tree, under the item
    // (tree.js TreeSessionRow), not again in its folder (2026-11-26, the user).
    const held = ui.trees.linked();
    // which trees are drawn (open folders), so which chats' branches are seen: a helper or child whose branch is
    // not seen is in its lead's › (tree.js treePlan, 2026-12-18)
    const planLists = [];
    const planWalk = (pid) => {
      for (const f of childFolders(pid)) if (!f.archived && openFolders.has(f.id)) planWalk(f.id);
      const r = pid ? ui.trees.rootsIn(pid, false) : ui.trees.rootsIn(null, false);
      if (r.length) planLists.push(r);
    };
    planWalk(null);
    const plan = ui.trees.plan ? ui.trees.plan(planLists) : { drawn: new Set() };
    const shownIds = new Set(visible.filter((s) => !s.archived && !s.owner && !folderHidden(folderOfSession(s)) && sessionShown(s)).map((s) => s.id));
    // what a shown chat's › opens (ui.rel.kids: its helpers and children) is under it, not again in its folder
    const nested = new Set();
    for (const id of shownIds) { const p = visible.find((x) => x.id === id && !x.owner); if (!p || (held.has(id) && !plan.drawn.has(id) && !(plan.dependent && plan.dependent.has(id)))) continue; const k = relKids(p); for (const x of [...k.helpers, ...k.children]) nested.add(x); }
    const main = visible.filter((s) => !s.archived && !s.owner && !folderHidden(folderOfSession(s)) && sessionShown(s) && !held.has(s.id) && !nested.has(s.id));
    // A folder's count, its dot and its waiting: every chat filed in it, those drawn under a tree or
    // under their 担当 too (2026-12-08: a folder whose chats were all in a tree looked empty)
    const filed = visible.filter((s) => shownIds.has(s.id));
    // What the list shows, in order; put in place at the end without taking
    // the trees' boxes out (an input typed in a tree's ⋯ keeps its focus).
    // A ≡ open now (2026-12-18, the user): the rows are made anew below, the menu with
    // them; the same row's ≡ is opened again after.
    const openActs = sessionsEl.querySelector(".row-acts:not([hidden])");
    const openRow = openActs && openActs.closest("[data-session-id], [data-folder-id]");
    const openKey = openRow && (openRow.dataset.sessionId ? ["data-session-id", openRow.dataset.sessionId] : ["data-folder-id", openRow.dataset.folderId]);
    const nodes = [];
    const put = (...x) => nodes.push(...x);
    // What is under a chat's › when it is open: its helpers, then its children, each a step in (relKids)
    const putRel = (s, depth, level, path, seen) => {
      if (!relOpen.has(s.id)) return;
      const { helpers, children } = relKids(s);
      // its 🔗 連携 (the deployment notes), as the description line said it before: a small line first
      const ln = relLinkEl(s, depth, level);
      if (ln) put(ln);
      for (const [ids, helper] of [[helpers, true], [children, false]]) for (const id of ids) {
        const h = nested.has(id) && !seen.has(id) && visible.find((x) => x.id === id && !x.owner);
        if (!h) continue;
        seen.add(id);
        const hr = makeSessionRow(h);
        hr.classList.add("rel-kid");
        if (helper) { hr.classList.add("helper-row"); hr.title = t("list.helper_of", { s: s.label }); }
        relRoleMark(hr, helper ? "helper" : "child");
        hr.dataset.path = path.join("/");
        indentRow(hr, depth + level);
        put(hr);
        putRel(h, depth, level + 1, path, seen);
      }
    };
    const walk = (pid, depth, path) => {
      for (const f of childFolders(pid)) {
        if (f.archived) continue;
        // A built-in folder that says so is shown only once it has
        // something in it (aizaExt folders, hideWhenEmpty).
        const spec = window.aizaExt.folder(f.id);
        if (spec && spec.hideWhenEmpty
            && !childFolders(f.id).some(child => !window.aizaExt.folder(child.id)?.hideWhenEmpty || childFolders(child.id).length)
            && !sessionsInSubtree(f.id, lastSessions).some(s => !s.owner)) continue;
        const row = makeFolderRow(f, depth, filed);
        row.dataset.path = path.join("/");
        put(row);
        if (openFolders.has(f.id)) walk(f.id, depth + 1, [...path, f.id]);
      }
      // Shared and archived items form a distinct block after ordinary
      // folders and before the rows/tree that have no folder.
      if (pid === null) put(sharedArchiveGroupEl);
      // The folder's trees, after its folders and before its sessions.
      const roots = pid ? ui.trees.rootsIn(pid, false) : [];
      if (roots.length) put(treeBox("f:" + pid, roots, depth));
      for (const s of main) {
        if (folderOfSession(s) !== pid) continue;
        const row = makeSessionRow(s);
        relRoleRow(row, s);
        row.dataset.path = path.join("/");
        indentRow(row, depth);
        put(row);
        putRel(s, depth, 1, path, new Set([s.id]));
      }
    };
    walk(null, 0, []);
    // The trees in no folder (each one's place is its own to arrange).
    const loose = ui.trees.rootsIn(null, false);
    if (loose.length) put(treeBox("f:", loose, 0));
    // A new account (no session of its own, no folder in sight): say how to
    // begin, instead of an empty list (2026-11-24, the user).
    if (listLoaded && !nodes.some((x) => x !== sharedArchiveGroupEl) && !lastSessions.some((s) => !s.owner)) {
      const hint = document.createElement("div");
      hint.className = "list-empty";
      window.aizaI18n.fill(hint, t("list.no_sessions_yet_choose_ai"));
      // PC の Claude Code (Desktop) から来た人への一言と道: 設定の 🧳 の欄へ (2026-12-11, 担当)
      const mv = document.createElement("div");
      mv.className = "list-empty-movein";
      mv.append(t("list.from_desktop_hint") + " ");
      const go = document.createElement("button");
      go.type = "button";
      go.className = "list-empty-movein-go";
      go.textContent = t("index.movein");
      go.addEventListener("click", () => {
        document.querySelector('#tabs [data-tab="settings"]').click();
        // the login rows above it are filled in a moment later and push it down: in sight again then
        const toCard = () => window.aizaSettingsFold.open("movein");   // that fold open, its heading in sight
        toCard(); setTimeout(toCard, 400); setTimeout(toCard, 1200);
      });
      mv.append(go);
      hint.append(mv);
      put(hint);
    }
    for (const x of [...sessionsEl.childNodes]) if (!nodes.includes(x)) x.remove();
    let at = sessionsEl.firstChild;
    for (const x of nodes) {
      if (x === at) { at = at.nextSibling; continue; }
      sessionsEl.insertBefore(x, at);
    }
    if (openKey) {
      const again = [...sessionsEl.querySelectorAll(`[${openKey[0]}]`)].find((r) => r.getAttribute(openKey[0]) === openKey[1]);
      const more = again && again.querySelector(":scope > .row-more");
      if (more) more.click();
    }
    drawFolderFrames(sessionsEl);
    // Archive: the same folder tree (fillArchivedFolders), with archived
    // sessions in no folder at its top level; those in a built-in folder
    // with an archive of its own (ownArchive) in that list.
    const archivedOwn = visible.filter((s) => s.archived && !s.owner && !folderHidden(folderOfSession(s)));
    extArchived.clear();
    for (const f of window.aizaExt.folders()) {
      if (f.ownArchive && folderById(f.id)) extArchived.set(f.id, archivedOwn.filter((s) => folderOfSession(s) === f.id));
    }
    lastArchivedSessions = archivedOwn.filter((s) => !extArchived.has(folderOfSession(s)));
    lastArchivedFolders = folderDoc.folders.filter((f) => f.archived && !folderHidden(f.parent));
    renderArchivedSection();
  }
  let lastArchivedFolders = [];
  // ↕ The list's order is locked by default (2026-11-23, the user): the ⠿ handles show, and drag, only while this is on. Not kept:
  // every load starts locked.
  function updateSpeakBgBtn() {
    if (audioMenuEl) audioMenuEl.refresh();
  }
  const listArrangeBtnEl = document.getElementById("list-arrange-btn");
  listArrangeBtnEl.replaceChildren(Ico.ic(Ico.ICON.arrange, "↕"));
  listArrangeBtnEl.title = t("list.show_drag_sessions_folders_into");
  // The sessions picked to move together (選ぶ型, ↕ only): dragging one of them takes them all
  // into the same place, in their order (endSessionDrag). Ends with ↕.
  const listPicked = new Set();
  let listBand = null;
  // One session chosen from the list for another (ui.names.chooseOne, 2026-12-06: ＋ 接続's
  // 📋 一覧から選ぶ): a band says what for; a tap on a row it can take does it, the band ends.
  // o.why(s): the words why a row cannot be taken ("": it can), said at its tap; or o.can(s) alone.
  let listChoose = null;
  const chooseCan = (s) => (listChoose.o.why ? !listChoose.o.why(s) : !!listChoose.o.can(s));
  // How many of these can be chosen now: said on a closed fold of 共有されたもの, which is not opened by itself
  // (2026-12-25, the user)
  const chooseIn = (list) => (listChoosing() ? list.filter(chooseCan).length : 0);
  const chooseInWords = (n) => (n ? " " + t("list.choose_inside", { n }) : "");
  function listChoosing() { return !!listChoose && ui.pick.active() === listChoose.band; }
  ui.names.chooseOne = (o) => {
    const band = ui.pick.band({ what: o.what, text: o.text, actions: [], inList: true,
                                onEnd: () => {
                                  if (!listChoose || listChoose.band !== band) return;
                                  const c = listChoose;
                                  listChoose = null;
                                  renderSessionList();
                                  renderSharedSection();
                                  if (!c.chosen && o.cancel) o.cancel();   // 終わる / Esc: back where it began
                                } });
    listChoose = { band, o, chosen: false };
    band.update();
    renderSessionList();
    renderSharedSection();     // others' co-worked sessions can be chosen too (the deployment notes)
  };
  // A row's tap while choosing: taken if it can be, else why not (true: the tap was the choosing's)
  function listChooseTap(s) {
    if (!listChoosing()) return false;
    const c = listChoose;
    if (!chooseCan(s)) { ui.toast((c.o.why && c.o.why(s)) || t("list.choose_cannot")); return true; }
    c.chosen = true;
    c.band.end();
    c.o.done(s);
    return true;
  }
  // A search result's session row (search.js) is the list's row while choosing or picking (2026-12-10, the
  // user): its look, and its tap choosing or
  // picking instead of opening (true: the tap was the choosing's or the picking's).
  ui.names.pickLook = (row, s) => {
    row.classList.toggle("choose-on", listChoosing() && chooseCan(s));
    row.classList.toggle("choose-off", listChoosing() && !chooseCan(s));
    row.classList.toggle("pick-on", listPicking() && !s.owner);
    if (listPicking() && !s.owner) ui.pick.check(row, listPicked.has(s.id));
    else { const c = row.querySelector(":scope > .pick-check"); if (c) c.remove(); }
    ui.pick.mark(row, listPicking() && listPicked.has(s.id));
  };
  ui.names.pickTap = (s) => {
    if (listChooseTap(s)) return true;
    if (listPicking()) { if (!s.owner) listPickFlip(s.id); return true; }
    return false;
  };
  function listPicking() { return !!listBand && ui.pick.active() === listBand; }
  function listPickFlip(id) {
    if (!listPicking()) {
      listBand = ui.pick.band({ what: t("ui.pick_sessions"), count: () => listPicked.size,
                                onEnd: () => { listBand = null; listPicked.clear(); renderSessionList(); } });
    }
    listPicked.has(id) ? listPicked.delete(id) : listPicked.add(id);
    listBand.update();
    renderSessionList();
  }
  // The pen's menu on a picked row, with others picked: for all of them (archiveMany, deleteMany).
  function pickedMany(s) {
    return listPicking() && listPicked.size > 1 && (!s || listPicked.has(s.id));
  }
  // The pen of a row not picked: that one alone, and the picking ends.
  function pickedDrop() { if (listPicking()) listBand.end(); }
  // After an action on the picked: what failed stays picked; nothing failed, the picking ends.
  function pickedLeft(failed) {
    if (!listPicking()) return;
    listPicked.clear();
    for (const id of failed) listPicked.add(id);
    if (!failed.length) listBand.end(); else { listBand.update(); renderSessionList(); }
  }
  async function eachSession(ids, path) {
    const done = [], failed = [];
    for (const id of ids) {
      try { await api(`/sessions/${encodeURIComponent(id)}/${path}`, { method: "POST" }); done.push(id); }
      catch (e) { failed.push(id); }
    }
    return { done, failed };
  }
  // What the pen of a picked row adds for all of them (2026-12-06, the user's list): folder,
  // stop, state, share, ＋ 接続 (all with the same one), 協力にする. [mark, words, run(ids)]
  function manyActions() {
    return [["📁", t("list.many_folder"), folderMany], ["⏹", t("list.many_stop"), stopMany], ["🔖", t("list.many_state"), stateMany],
            ["👥", t("list.many_share"), shareMany], ["＋", t("list.many_tie"), tieMany], ["🐝", t("list.many_help"), helpMany]];
  }
  const byIdNow = (id) => lastVisibleSessions.find((x) => x.id === id && !x.owner);
  const JSON_POST = (body) => ({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  // Each in turn: {done, failed}
  async function eachDo(ids, fn) {
    const done = [], failed = [];
    for (const id of ids) {
      try { await fn(id); done.push(id); } catch (e) { failed.push(id); }
    }
    return { done, failed };
  }
  // 「N 件に〜しました(失敗 M 件)」, with 取り消す when undo is given; what failed stays picked.
  async function manyDone(what, r, undo) {
    const text = r.failed.length ? t("list.many_done_failed", { what, n: r.done.length, m: r.failed.length })
                                 : t("list.many_done", { what, n: r.done.length });
    if (undo && r.done.length) {
      showUndoToast(text, async () => {
        const back = await eachDo(r.done, undo);
        await refreshSessions();
        showUndoToast(t("list.many_undone", { what, n: back.done.length }), false);
      });
    } else ui.toast(text, r.failed.length ? { error: true } : undefined);
    pickedLeft(r.failed);
    await refreshSessions();
  }
  async function folderMany(ids) {
    const name = (f) => { const p = []; for (let x = f; x; x = x.parent ? folderById(x.parent) : null) p.unshift(x.name); return p.join(" / "); };
    const options = [{ value: "", label: t("list.many_folder_top") }].concat(
      folderDoc.folders.filter((f) => !folderHidden(f.id)).map((f) => ({ value: f.id, label: name(f) })));
    const ans = await ui.ask({ title: t("list.many_folder_title", { n: ids.length }),
                               fields: [{ name: "folder", type: "select", label: t("list.many_folder"), options, value: "" }], ok: t("list.many_folder") });
    if (!ans) return;
    const was = new Map(ids.map((id) => [id, folderOfSession(byIdNow(id) || { id }) || ""]));
    const r = await eachDo(ids, (id) => api("/folders/ops", JSON_POST({ ops: [{ op: "assign", session: id, folder: ans.folder || "" }] })));
    folderDoc = await api("/folders").catch(() => folderDoc);
    await manyDone(t("list.many_folder"), r, (id) => api("/folders/ops", JSON_POST({ ops: [{ op: "assign", session: id, folder: was.get(id) }] })));
    folderDoc = await api("/folders").catch(() => folderDoc);
    renderSessionList();
  }
  async function stopMany(ids) {
    const alive = ids.filter((id) => (byIdNow(id) || {}).alive);
    if (!alive.length) { ui.toast(t("list.many_none_running")); return; }
    if (!(await ui.confirm(t("list.many_stop_confirm", { n: alive.length }), { danger: true }))) return;
    const r = await eachDo(alive, (id) => api(`/sessions/${encodeURIComponent(id)}/stop`, { method: "POST" }));
    await manyDone(t("list.many_stop"), r, null);   // taken back by resuming each (the grey dot), not here
  }
  async function stateMany(ids) {
    const ans = await ui.ask({ title: t("list.many_state_title", { n: ids.length }), fields: [{ name: "state", type: "choice", value: "done", options: [
      { value: "done", label: "✓ " + t("common.mark_done") },
      { value: "you:check", label: "👀 " + t("common.need_check") }, { value: "you:decide", label: "🙋 " + t("common.needs") },
      { value: "you:hand", label: "✋ " + t("common.need_hand") }, { value: "snooze", label: "💤 " + t("todo.snooze") }] }],
      ok: t("list.many_state") });
    if (!ans) return;
    let body;
    if (ans.state === "snooze") {
      const at9 = (d) => { d.setHours(9, 0, 0, 0); return d; };
      const tomorrow = at9(new Date(Date.now() + 86400000));
      const w = await ui.ask({ title: t("todo.snooze_until_when"), fields: [{ name: "when", type: "choice", value: String(+tomorrow),
        options: [{ value: String(+tomorrow), label: t("todo.tomorrow") }], custom: { type: "datetime", label: t("todo.or_pick_date_time") } }],
        ok: "💤 " + t("todo.snooze") });
      if (!w) return;
      const ms = Number(w.when);
      if (!Number.isFinite(ms) || ms <= Date.now()) { ui.toast(t("todo.could_not_read_date"), { error: true }); return; }
      body = { state: "snooze", until: ms / 1000 };
    } else if (ans.state.startsWith("you:")) body = { state: "you", need: ans.state.slice(4) };
    else body = { state: "done" };
    const before = new Map(ids.map((id) => { const x = byIdNow(id); return [id, x && x.task ? JSON.parse(JSON.stringify(x.task)) : null]; }));
    const setTask = async (id, b) => {
      const res = await api(`/sessions/${encodeURIComponent(id)}/task`, JSON_POST(b));
      taskNoted(id, res.task);
    };
    const r = await eachDo(ids, (id) => setTask(id, body));
    await manyDone(t("list.many_state"), r, (id) => setTask(id, { restore: before.get(id) }));
  }
  // 👥 for all of them (2026-12-06, the user): the session's 共有の欄 (share.js drawShareSection)
  // in the 「N 件のセッション」 menu, its rows those all of them are shared with; each one in turn, said as N 件
  // with 取り消す (what failed stays picked)
  function shareMany(ids, root) {
    const all = ids.map(byIdNow).filter(Boolean);
    const both = (key) => all.map((x) => x[key] || []).reduce((a, b) => a.filter((u) => b.includes(u)), all.length ? all[0][key] || [] : []);
    const kinds = all.map((x) => sessionKind(x));
    const share = (username, mode) => (id) => api(`/sessions/${encodeURIComponent(id)}/share`, JSON_POST({ username, mode }));
    const unshare = (username) => (id) => api(`/sessions/${encodeURIComponent(id)}/unshare`, JSON_POST({ username }));
    return ui.shareSection(root, {
      entries: [...both("shared_read").map((u) => ({ u, m: "read" })), ...both("shared_with").map((u) => ({ u, m: "write" }))],
      note: t("list.many_share_note", { n: ids.length }), tip: t("list.many_share_tip", { n: ids.length }),
      readOk: () => true,
      writeOk: (everyone) => kinds.every((k) => !k.root && (everyone ? k.place === "dev" : true)),
      prefer: kinds.some((k) => k.place === "mail") ? "read" : "write",   // as one session's (share.js)
      add: async (username, mode) => manyDone(t("list.many_share"), await eachDo(ids, share(username, mode)), unshare(username)),
      remove: async (username) => manyDone(t("list.many_unshare"), await eachDo(ids, unshare(username)), null),
    });
  }
  shareMany.panel = true;
  // The other one, the same for all: one's own, not archived, not among the picked
  async function askOther(ids, title, extra) {
    const picked = new Set(ids);
    const who = lastVisibleSessions.filter((x) => !x.owner && !x.archived && !picked.has(x.id)).map((x) => ({ value: x.id, label: x.label || x.id }));
    if (!who.length) { ui.toast(t("share.add_tie_no_one")); return null; }
    return ui.ask({ title, fields: [{ name: "who", type: "select", label: t("share.add_tie_who"), options: who, value: who[0].value }, ...(extra || [])],
                    ok: t("share.add_tie_ok") });
  }
  async function tieMany(ids) {
    const D = [[30, "links.d_30m"], [60, "links.d_1h"], [180, "links.d_3h"], [480, "links.d_8h"], [1440, "links.d_24h"], [0, "links.d_never"]]
      .map(([v, k]) => ({ value: String(v), label: t(k) }));
    const ans = await askOther(ids, t("list.many_tie_title", { n: ids.length }),
                               [{ name: "m", type: "choice", label: t("share.add_tie_until"), value: "180", options: D }]);
    if (!ans || !ans.who) return;
    const time = ans.m === "0" ? { forever: true } : { duration_minutes: Number(ans.m) || 180 };
    // through ties_set, as the ✎'s ＋ (段3): each a 🔗 連携 with the same one
    const r = await eachDo(ids, (id) => api("/sessions/ties", JSON_POST(Object.assign({ a: id, b: ans.who, role: "peer" }, time))));
    await manyDone(t("list.many_tie"), r, (id) => api("/sessions/ties-drop", JSON_POST({ a: id, b: ans.who, role: "peer" })));
  }
  async function helpMany(ids) {
    const ans = await askOther(ids, t("list.many_help_title", { n: ids.length }));
    if (!ans || !ans.who) return;
    // through ties_set / ties_drop, as the ✎'s ＋ 協力にする: each one helps that one (its 担当)
    // those that are 担当s let their items go first (asked once for all); 元に戻す gives them back
    const free = await ui.trees.freeToHelp(ids, ans.who);
    if (!free) return;
    let restored = false;
    const r = await eachDo(ids, async (id) => {
      try { await api("/sessions/ties", JSON_POST({ a: ans.who, b: id, role: "helper" })); }
      catch (e) {
        if (free.released(id) && await free.restore(id)) restored = true;
        throw e;
      }
    });
    await manyDone(t("list.many_help"), r, async (id) => {
      await api("/sessions/ties-drop", JSON_POST({ a: ans.who, b: id, role: "helper" }));
      if (!(await free.restore(id))) throw new Error("not restored");
    });
    if (restored) ui.toast(t("tree.lead_restored"), { error: true });
  }
  async function archiveMany(ids) {
    if (!(await ui.confirm(t("list.archive_n_confirm", { n: ids.length })))) return;
    const { done, failed } = await eachSession(ids, "archive");
    if (done.length) {
      pushUndo(async () => {
        const back = await eachSession(done, "unarchive");
        await refreshSessions();
        showUndoToast(t("list.restored_n_archive", { n: back.done.length }), false);
      });
    }
    showUndoToast(failed.length ? t("list.archived_n_failed", { n: done.length, m: failed.length }) : t("list.archived_n", { n: done.length }),
                  done.length > 0);
    pickedLeft(failed);
    await refreshSessions();
  }
  async function deleteMany(ids) {
    if (!(await ui.confirm(t("list.delete_n_confirm", { n: ids.length }), { danger: true }))) return;
    const { done, failed } = await eachSession(ids, "delete");
    ui.toast(failed.length ? t("list.deleted_n_failed", { n: done.length, m: failed.length }) : t("list.deleted_n", { n: done.length }),
             failed.length ? { error: true } : undefined);
    pickedLeft(failed);
    await refreshSessions();
  }
  function setArrange(on) {
    if (!on && listBand) listBand.end();
    document.body.classList.toggle("list-arrange", on);
    listArrangeBtnEl.classList.toggle("on", on);
    listArrangeBtnEl.setAttribute("aria-pressed", on ? "true" : "false");
    ui.trees.setArrange(on);   // the trees in the folders too (仕事's tree, the deployment notes 段4)
  }
  // On while its row (what to do, 終わる) is open in the panel.
  listArrangeBtnEl.addEventListener("click", () => openTool("arrange"));
  document.getElementById("arrange-done").addEventListener("click", () => closeTool());

  // The archive as a tree (the deployment notes; 2026-11-04, at the user's
  // request). Nothing is stored for this: an archived
  // session keeps its folder, so the archive shows, under the same folders,
  //  - every archived session, and
  //  - every archived folder with all it holds (⤴️ brings it back).
  // A folder appears only when something archived is under it; a folder that
  // is not itself archived has no ⤴️ (it is only the way to its contents).
  function fillArchivedFolders(listEl) {
    const all = lastVisibleSessions.filter((s) => !s.owner);
    // What a folder shows directly: everything in an archived folder, only
    // the archived sessions in one that is not.
    const shownIn = (f) => all.filter((s) => folderOfSession(s) === f.id && (s.archived || folderHidden(f.id)));
    const count = new Map();
    const countOf = (f) => {
      if (count.has(f.id)) return count.get(f.id);
      let n = shownIn(f).length;
      for (const sub of childFolders(f.id)) n += countOf(sub);
      count.set(f.id, n);
      return n;
    };
    const anyArchived = (f) => folderHidden(f.id) || childFolders(f.id).some(anyArchived);
    const walk = (pid, depth) => {
      for (const f of childFolders(pid)) {
        if (extArchived.has(f.id)) continue; // it has its own archive list
        const n = countOf(f);
        if (!n && !anyArchived(f)) continue;
        const open = openArchivedFolders.has(f.id);
        const row = makeArchivedFolderRow(f, n, open);
        indentRow(row, depth);
        listEl.appendChild(row);
        if (!open) continue;
        walk(f.id, depth + 1);
        const sub = document.createElement("div");
        fillArchivedList(sub, shownIn(f));
        for (const r of [...sub.children]) { indentRow(r, depth + 1); listEl.appendChild(r); }
      }
    };
    walk(null, 0);
  }

  // The machine a row runs on, when not this host (the list holds every
  // machine's since the deployment notes 段4).
  function machinePrefix(s) {
    const m = sessionMachine(s);
    return m && m !== "local" ? `${Ico.icHTML(Ico.ICON.screen, "🖥")} ${escapeHtml(ui.machineLabel(m))} &middot; ` : "";
  }

  // A chat's helpers and children (aiza-spawn) open under it from › on its description line, in place of the
  // marks that listed them (2026-12-16, the user): one step in, a line at their left (SidebarMenuSub's).
  // Kept per chat across visits; the tree's rows (tree.js) open from the same ›.
  const relOpen = new Set();
  try { for (const id of JSON.parse(localStorage.getItem("aiza-rel-open") || "[]")) relOpen.add(id); } catch (e) {}
  function relKids(s) {
    if (!s || s.owner) return { helpers: [], children: [] };
    const me = ui.trees.me();
    const helpers = [];
    for (const tm of ui.trees.teams()) {
      const lead = tm.lead || {};
      if (lead.session !== s.id || lead.owner !== me) continue;
      for (const h of tm.helpers || []) if (h.owner === me && h.session !== s.id && !helpers.includes(h.session)) helpers.push(h.session);
    }
    for (const h of ui.trees.itemHelpers ? ui.trees.itemHelpers(s.id) : []) if (h !== s.id && !helpers.includes(h)) helpers.push(h);
    // only what will be drawn under it: one's own, not archived, shown (its filter), and not holding an open
    // item of its own (that one is at its item) -- › is there only when these are (2026-12-16, the user)
    const holders = ui.trees.holders ? ui.trees.holders() : new Set();
    const shown = (x) => x && !x.owner && !x.archived && sessionShown(x) && !holders.has(x.id) && x.id !== s.id;
    const children = lastSessions.filter((k) => shown(k) && k.spawned_by && k.spawned_by.id === s.id && !helpers.includes(k.id)).map((k) => k.id);
    return { helpers: helpers.filter((id) => shown(lastSessions.find((x) => x.id === id && !x.owner))), children };
  }
  function relFlip(sid) {
    relOpen.has(sid) ? relOpen.delete(sid) : relOpen.add(sid);
    try { localStorage.setItem("aiza-rel-open", JSON.stringify([...relOpen])); } catch (e) {}
    renderSessionList();
    if (ui.trees.rerender) ui.trees.rerender();
  }
  // A chat's role before its name, an icon (2026-12-16, the user): 🧭 担当, 🐝 協力, ⤵ 下の協力
  function relRoleMark(row, role, title2) {
    const title = row && row.querySelector(".item-title, a.label");
    if (!title || !role || title.querySelector(".trole")) return;
    const m = document.createElement("span");
    m.className = "trole";
    m.title = title2 || t(role === "lead" ? "tree.lead" : role === "child" ? "tree.spawn_helper" : "tree.helper");
    Ico.setLabel(m, role === "lead" ? "🧭" : role === "child" ? "⤵" : "🐝");
    title.prepend(m);
  }
  // A chat's own role, for a row standing alone (a folder's, a tree branch's, a search result's), 2026-12-18:
  // a child (made by aiza-spawn) ⤵, else a helper 🐝, else a lead 🧭 (it has helpers or children); the
  // helper/child wins over lead. { role, title } or null; another person's chat: none.
  function relRoleOf(s) {
    if (!s || s.owner) return null;
    const me = ui.trees.me();
    const labelOf = (id) => { const x = lastSessions.find((y) => y.id === id && !y.owner); return x ? x.label : ""; };
    if (s.spawned_by) {
      const l = typeof s.spawned_by.label === "string" ? s.spawned_by.label : labelOf(s.spawned_by.id);
      return { role: "child", title: l ? t("list.spawned_from", { label: l }) : t("tree.spawn_helper") };
    }
    for (const tm of ui.trees.teams()) {
      const lead = tm.lead || {};
      if ((tm.helpers || []).some((h) => h.session === s.id && h.owner === me && lead.session !== s.id)) {
        const l = lead.owner === me ? labelOf(lead.session) : "";
        return { role: "helper", title: l ? t("list.helper_of", { s: l }) : t("tree.helper") };
      }
    }
    const leads = ui.trees.teams().some((tm) => tm.lead && tm.lead.session === s.id && tm.lead.owner === me && (tm.helpers || []).some((h) => h.owner === me && h.session !== s.id))
      || (ui.trees.itemHelpers ? ui.trees.itemHelpers(s.id) : []).some((h) => h !== s.id)
      || lastSessions.some((k) => !k.owner && k.spawned_by && k.spawned_by.id === s.id);
    return leads ? { role: "lead", title: t("tree.lead") } : null;
  }
  function relRoleRow(row, s) {
    const r = relRoleOf(s);
    if (r) relRoleMark(row, r.role, r.title);
  }
  ui.rel = { roleMark: relRoleMark, roleOf: relRoleOf, roleRow: relRoleRow, kids: relKids, isOpen: (sid) => relOpen.has(sid), flip: relFlip, linkEl: (s) => relLinkEl(s, 0, 0) };
  function relLinkEl(s, depth, level) {
    const words = linkSuffix(s).replace(/^ &middot; /, "");
    if (!words) return null;
    const el = document.createElement("div");
    el.className = "rel-note";
    el.innerHTML = words;
    if (level) indentRow(el, depth + level);
    return el;
  }
  function relTogHtml(s) {
    const { helpers, children } = relKids(s);
    // only one that has something to open (2026-12-16, the user); the others keep the place empty
    if (!helpers.length && !children.length) return `<span class="rel-tog-space" aria-hidden="true"></span>`;
    // at the row's start, a folder's chevron (2026-12-16, the user)
    // its own button, opening and closing only; a SidebarMenuAction's wider place to tap on a phone, not wider to see (案3a)
    const open = relOpen.has(s.id);
    return `<button type="button" class="rel-tog ftog${open ? " open" : ""}" aria-expanded="${open}">${Ico.icHTML(Ico.ICON.foldClosed, open ? "▼" : "▶")}</button>`;
  }

  function makeSessionRow(s) {
    const row = document.createElement("div");
    row.className = "session-row item-row item-default item-sm item-link";
    row.dataset.sessionId = s.id;
    // s.owner is only ever present on a /shared-with-me
    // entry -- shown as a badge so a shared session is never mistaken for
    // one's own, since it can be co-worked (messages/keys/stop) but not
    // renamed/deleted/archived from here (owner-only, see aiza-backend).
    const ownerBadge = s.owner ? ` &middot; ${t("common.shared_owner", { owner: escapeHtml(s.owner) })}` : "";
    row.innerHTML = `
      <div class="item-main">
        <span class="drag-handle" title="${t("list.drag_reorder")}">${Ico.icHTML(Ico.ICON.grip, "⠿")}</span>
        ${relTogHtml(s)}<span class="item-media item-media-icon" data-slot="item-media">${Ico.labelHTML(typeIcon(s).trim())}<span class="dot ${s.alive ? "alive" : "stopped"}"></span></span>
        <div class="item-content" data-slot="item-content">
          <a class="label item-title" data-slot="item-title" href="${escapeHtml(ui.sessionHref(s))}">${Ico.labelHTML(screenBadge(s))}<span class="label-name">${escapeHtml(s.label)}</span>${waitingBadge(s)}</a>
          <div class="meta item-desc" data-slot="item-description">${machinePrefix(s)}${cwdPrefix(s)}${fmtTime(s.created_ts)}${ownerBadge}${issueSuffix(s)}</div>
        </div>
        <span class="item-actions item-open" aria-hidden="true">${Ico.icHTML(Ico.ICON.foldClosed, "›")}</span>
      </div>`;
    // the chat open now: its ground and its name bold, as a chosen menu item (案3a)
    if (!s.owner && typeof chatNow !== "undefined" && chatNow.id === s.id) row.dataset.active = "true";
    const relTog = row.querySelector(".rel-tog");
    if (relTog) {
      const flip = (e) => { e.preventDefault(); e.stopPropagation(); relFlip(s.id); };
      relTog.addEventListener("click", flip);
      relTog.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") flip(e); });
    }
    // While choosing the other side of a link (the banner is up), a tap on
    // one's own session adds it to the link rather than opening it, the same
    // as its 🔗 (2026-11-27, the user).
    // The armed one itself still opens (backing out is the banner's キャンセル).
    ui.rowLink(row.querySelector("a.label"));   // its name the session's link (U4)
    // 選ぶ型 (ui.pick, 2026-12-05): while ↕ is on, a long press picks one's own sessions to
    // move together (the band, a check on each); while picking a tap picks or drops.
    ui.pick.press(row, {
      onLong: (e) => {
        if (!document.body.classList.contains("list-arrange") || s.owner) return false;
        if (e && e.target instanceof Element && e.target.closest(".drag-handle")) return false;   // ⠿ drags
        listPickFlip(s.id);
      },
      onTap: (e) => {
        if (listChooseTap(s)) return;
        if (listPicking()) { if (!s.owner) listPickFlip(s.id); return; }
        // one with helpers or children: a tap left of its name's words (the ›, the icon and dot, the role mark)
        // opens and closes them; from the words on it opens the chat (2026-12-17, the user)
        const name = relTog && e && e.type === "click" && e.clientX && row.querySelector(".label-name");
        if (name && !e.target.closest(".drag-handle") && e.clientX < name.getBoundingClientRect().left) { relFlip(s.id); return; }
        s.locked ? openLockedSession(s) : chatNow.open(s, null, [], true);
      },
    });
    if (listChoosing()) row.classList.add(chooseCan(s) ? "choose-on" : "choose-off");
    if (listPicking() && !s.owner) { row.classList.add("pick-on"); ui.pick.check(row, listPicked.has(s.id)); }
    if (listPicked.has(s.id)) ui.pick.mark(row, true);
    wireSessionDrag(row.querySelector(".drag-handle"), row);
    // Tapping an ended session's grey dot offers to resume it (2026-10-09,
    // user request) --
    // instead of a separate ↻ button. Only one's own, resumable sessions
    // (a locked row carries no conversation id, so never qualifies).
    wireDot(row, s);

    if (!s.owner) sessionMenu(row, s);

    return row;
  }
  // A session's pen (2026-12-06, the user): the chat's ✎ panel, drawn by the same drawSessionMenu (share.js) each time it opens --
  // here, in 探す's and in 番ごと's rows (ui.names.rowMenu). Picked with others: its 「N 件のセッション」
  // form, for all of them (archiveMany, deleteMany, manyActions); pressed on a row not picked: that
  // one, as before (the picking ends).
  function sessionMenu(row, s) {
    const acts = document.createElement("div");
    acts.className = "row-acts session-menu menu";
    acts.hidden = true;
    const now = () => lastSessions.find((x) => x.id === s.id && !x.owner) || s;
    let many = null;
    const ctx = {
      place: "list",
      close: () => { acts.hidden = true; },
      redraw: () => { if (!acts.hidden) fill(); },
      ticket: () => () => true,
      shared: null,
      onShared: async () => { await refreshSessions(); ctx.redraw(); },
      rename: () => renameSession(now()),
      archive: () => (many ? archiveMany(many.ids) : (pickedDrop(), archiveSession(now()))),
      del: () => (many ? deleteMany(many.ids) : (pickedDrop(), deleteSession(now()))),
      archiveOne: () => archiveSession(now()),
      many: null,
    };
    const fill = () => {
      const x = now();
      many = pickedMany(x) ? { ids: [...listPicked], actions: manyActions() } : null;
      ctx.many = many;
      ctx.shared = { with: x.shared_with || [], read: x.shared_read || [] };
      ui.sessionMenu(acts, x, ctx);
    };
    const more = document.createElement("button");
    more.className = "row-more pen item-actions";
    more.innerHTML = ui.menuSvg;
    more.title = t("list.row_actions");
    more.setAttribute("aria-label", t("list.row_actions"));
    more.setAttribute("aria-haspopup", "menu");
    ui.expandedWith(more, acts);
    more.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = acts.hidden;
      for (const m of document.querySelectorAll(".row-acts")) m.hidden = true;
      if (open) fill();
      acts.hidden = !open;
    });
    // its own controls: the row under it neither opens nor is picked
    for (const ev of ["click", "pointerdown", "keydown"]) acts.addEventListener(ev, (e) => e.stopPropagation());
    row.append(more, acts);
    return [more, acts];
  }
  // A row's pen and its menu, from [button, label] pairs (an archived folder's): in a session's ✎ layout,
  // the actions on one row (2026-12-06, the user).
  function rowMenu(row, entries) {
    const acts = document.createElement("div");
    acts.className = "row-acts session-menu folder-menu menu";
    acts.hidden = true;
    const bar = document.createElement("div");
    bar.className = "share-save share-acts";
    acts.appendChild(bar);
    for (const [b, label] of entries) {
      const l = document.createElement("span");
      l.textContent = label;
      b.appendChild(l);
      bar.appendChild(b);
    }
    const more = document.createElement("button");
    more.className = "row-more pen item-actions";
    more.innerHTML = ui.menuSvg;
    more.title = t("list.row_actions");
    more.setAttribute("aria-label", t("list.row_actions"));
    more.setAttribute("aria-haspopup", "menu");
    ui.expandedWith(more, acts);
    more.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = acts.hidden;
      for (const m of document.querySelectorAll(".row-acts")) m.hidden = true;
      acts.hidden = !open;
    });
    // its own controls: the row under it (an archived folder's: open / fold) neither opens nor folds
    acts.addEventListener("click", (e) => { e.stopPropagation(); acts.hidden = true; });
    for (const ev of ["pointerdown", "keydown"]) acts.addEventListener(ev, (e) => e.stopPropagation());
    row.append(more, acts);
    return [more, acts];
  }
  // A ⋯ menu of a row closes with a tap anywhere else.
  ui.dismissRowMenus = () => dismissRowMenus();
  function dismissRowMenus(e) {
    if (e?.target.closest?.(".row-more, .row-acts")) return;
    for (const m of document.querySelectorAll(".row-acts:not([hidden])")) m.hidden = true;
  }
  for (const event of ["pointerdown", "click"]) document.addEventListener(event, dismissRowMenus, true);
  ui.subscribe((st, prev) => {
    if (st.page !== prev.page || st.tab !== prev.tab || st.view !== prev.view) dismissRowMenus();
  });

  // The periodic refreshes (the list every 20 s, やること every 30 s) ask
  // for the sessions without the archived ones (2026-11-10, the deployment notes:
  // they were ~80% of the list's bytes) and reuse the archived ones of the
  // last full answer. Every other refresh -- after archiving, unarchiving,
  // opening, any action -- is a full one, and so is a periodic one when the
  // full copy is older than ARCHIVED_REUSE_MS.
  const ARCHIVED_REUSE_MS = 5 * 60 * 1000;
  let archivedCopy = null;
  let archivedCopyAt = 0;
  // A light refresh while another refresh is still on its way rides on that
  // one instead of asking again (2026-11-10, the deployment notes: going from a
  // session to やること asked for the whole list three times in 4 s). A full
  // one -- after an action, whose result it must show -- always asks anew.
  // Pulled down at the top of the list: the list is read again (2026-12-05,
  // aiza-model#ui-ops U11: as the screen panel and 探す do). Armed only at
  // scrollTop 0 and past 70px, so an ordinary scroll up is not taken; never
  // while ↕ arranges or a row is dragged. Not preventDefault'd (the header's
  // own pull reloads the page, search.js).
  (function () {
    const PULL = 70;
    let y0 = null, pulled = false;
    viewList.addEventListener("touchstart", (e) => {
      y0 = e.touches.length === 1 && viewList.scrollTop <= 0 && !dragState && !document.body.classList.contains("list-arrange") ? e.touches[0].clientY : null;
      pulled = false;
    }, { passive: true });
    viewList.addEventListener("touchmove", (e) => {
      if (y0 !== null && e.touches.length === 1) pulled = e.touches[0].clientY - y0 > PULL;
    }, { passive: true });
    viewList.addEventListener("touchend", () => {
      if (pulled && !dragState) refreshSessions();
      y0 = null; pulled = false;
    });
  })();
  let refreshInFlight = null;
  let refreshQueued = null;
  function startRefresh(opts) {
    const p = refreshSessionsNow(opts);
    refreshInFlight = p;
    const clear = () => { if (refreshInFlight === p) refreshInFlight = null; };
    p.then(clear, clear);
    return p;
  }
  // Full asks that come while one is on its way share ONE next ask (2026-12-17, 一覧の再読み込みが遅い: a reload
  // asked for the whole list -- 580KB -- several times at once, each slower than the last): it starts when the
  // one on its way ends, so what they get is read after every one of them was made (an action's result shows).
  function refreshSessions(opts) {
    if (!refreshInFlight) return startRefresh(opts);   // (a first draw asked while one is on its way rides on it)
    if (opts && (opts.light || opts.first)) return refreshInFlight;
    if (!refreshQueued) {
      refreshQueued = refreshInFlight.catch(() => {}).then(() => { refreshQueued = null; return startRefresh(); });
    }
    return refreshQueued;
  }
  async function refreshSessionsNow(opts) {
    const editSeq = listEditSeq;
    const tseq = taskSeq;
    const light = !!(opts && opts.light) && archivedCopy !== null && Date.now() - archivedCopyAt < ARCHIVED_REUSE_MS;
    // The first draw of a page (opts.first) leaves the archived ones out too (most of the list, 2026-12-17), and
    // the whole list follows once it is drawn.
    const first = !!(opts && opts.first) && archivedCopy === null && !listLoaded;
    const fetchedAt = Date.now();
    const [{ sessions: fetched }, sharedSessions, order, folders] = await Promise.all([
      api(light || first ? "/sessions?archived=0" : "/sessions"),
      api("/shared-with-me").then((r) => { sharedTreeFolders = (r && r.tree_folders) || {}; return r.sessions; }).catch(() => []),
      api("/session-order").then((r) => r.order).catch(() => sessionOrder),
      api("/folders").catch(() => folderDoc),
    ]);
    // A drag saved while this was in flight: what came back is older than
    // what this page already has (2026-11-04, the user).
    if (editSeq === listEditSeq && !folderSaving && !orderSaving) {
      sessionOrder = order;
      folderDoc = folders;
    }
    // owner is absent (falsy) on every entry from /sessions (one's own) and
    // set to the owning username on every /shared-with-me entry -- the same
    // field openSession() reads into chatNow.owner.
    let ownSessions = fetched;
    if (light) {
      // Unarchived since (another tab, another device): it came back in
      // the answer, so its archived copy is dropped.
      const ids = new Set(fetched.map((x) => x.id));
      ownSessions = fetched.concat(archivedCopy.filter((x) => !ids.has(x.id)));
    } else if (!first) {
      archivedCopy = fetched.filter((x) => x.archived);
      archivedCopyAt = fetchedAt;
    }
    const merged = [...ownSessions, ...sharedSessions];
    for (const x of merged) {
      const o = taskLocal.get(x.id);
      if (o && o.seq > tseq) x.task = o.task;
    }
    // Currently-running sessions first (2026-08-15, at the user's request);
    // among those, newest-started first, since "which one is still going"
    // matters more than when it started. Among the rest, most-recently-
    // *ended* first (aiza-backend's ended_ts, set wherever meta["stopped"]
    // becomes true) rather than created_ts -- a session started long ago
    // but finished a minute ago belongs near the top, not buried under
    // everything created more recently but finished earlier. ended_ts can be
    // missing on older sessions from before this field existed; created_ts
    // is the closest fallback. This is only the fallback baseline now --
    // applyCustomOrder() below layers the user's own drag order on top.
    merged.sort((a, b) => {
      if (a.alive !== b.alive) return a.alive ? -1 : 1;
      // sort_ts: a resumed session keeps the place of the one it replaced
      // (aiza-backend create_session, 2026-11-01).
      if (a.alive) return (b.sort_ts ?? b.created_ts) - (a.sort_ts ?? a.created_ts);
      return (b.ended_ts ?? b.created_ts) - (a.ended_ts ?? a.created_ts);
    });
    const sessions = applyCustomOrder(merged, sessionOrder);
    // Kept unfiltered so a drag's saveSessionOrder() can merge the visible
    // (machine-filtered) subset's new order back without losing the
    // relative position of sessions the filter is currently hiding.
    lastSessions = sessions;
    ui.refreshMailResume(fetched);
    listLoaded = true;
    askWarm();
    try { bgCheck(merged); } catch (e) {}  // the deployment notes
    try { updateTodoBadge(); } catch (e) {}  // the deployment notes (not yet set up on the very first list)
    // Filtered by the header's machine selector -- the full unfiltered list
    // is still returned below so init()'s hash-restore can find a session
    // that belongs to a machine other than the one currently selected.
    // Archived sessions are excluded from this
    // main list -- they still count towards the drag-order/machine-filter
    // bookkeeping via `sessions`/`lastSessions` above, only the rendering
    // splits them out into #archived-list below.
    // Every machine's (the deployment notes 段4, 2026-11-25: no machine filter
    // any more; a row says its machine, and the start screen's どこで picks one).
    // 💬 聞く's unnamed conversations are in its own panel (ask.js), not the list
    const visible = sessions.filter((s) => s.preset !== "ask");
    const lockedRows = visible.filter((s) => s.locked && !s.archived);
    lockedListTier = lockedTierFor(lockedRows);
    Ico.setLabel(lockedListTextEl, t("list.n_sessions_hidden_until_unlock", { n: lockedRows.length }));
    lockedListBarEl.hidden = lockedRows.length === 0;
    lockedListBarEl.style.display = lockedRows.length === 0 ? "none" : "flex";
    if (lockedRows.length) {
      autoAskPasskey(`list:${lockedListTier}`, () => unlockAndRefresh(lockedListTier),
        lockedListBtnEl, () => !lockedListBarEl.hidden);
    }
    lastVisibleSessions = visible;
    // The main list as a folder tree, and the archive (the deployment notes).
    renderSessionList();
    // Not filtered by the machine selector: a shared log is found by its
    // owner, not by where it ran.
    lastSharedSessions = sessions.filter((s) => s.owner);
    renderSharedSection();
    updatePatrolBar();
    if (first) refreshSessions().catch(() => null);   // the archived ones, after the first draw
    return sessions;
  }

  // Patrol (the deployment notes, 2026-11-04, at the user's request): ◀ ▶ under the
  // chat header go to the previous/next session without the list -- every
  // non-archived own session of the selected machine in list order (the
  // folder tree's order, open or not), folders ignored, wrapping around. The
  // filter narrows it to running or "確認待ち" ones. Locked rows are left
  // out (a passkey prompt would stop the round). Moving does not add browser
  // history: Back still returns to the list (see sessionHistoryPushed).
  const patrolBarEl = document.getElementById("patrol-bar");
  const patrolPosEl = document.getElementById("patrol-pos");
  const patrolFilterEl = document.getElementById("patrol-filter");
  const PATROL_FILTER_KEY = "aiza-patrol-filter";
  try { patrolFilterEl.value = localStorage.getItem(PATROL_FILTER_KEY) || "all"; } catch (e) {}
  if (!patrolFilterEl.value) patrolFilterEl.value = "all";
  function patrolBase() {
    const own = lastSessions.filter((s) => !s.archived && !s.owner && !s.locked
      && !folderHidden(folderOfSession(s)));
    return treeOrder(own);
  }
  function patrolPasses(s) {
    const f = patrolFilterEl.value;
    return f === "alive" ? !!s.alive : f === "waiting" ? !!s.waiting
      : f === "you" ? ["you", "due"].includes(taskGroup(s)) : true;
  }
  // A tap on the chat title opens and closes the bar (2026-11-04, user
  // request); kept in this browser, open at first.
  const PATROL_OPEN_KEY = "aiza-patrol-open";
  let patrolOpen = true;
  try { patrolOpen = localStorage.getItem(PATROL_OPEN_KEY) !== "0"; } catch (e) {}
  chatLabelEl.title = t("list.tap_show_or_hide_patrol");
  chatLabelEl.addEventListener("click", () => {
    if (!chatNow.id) return;
    patrolOpen = !patrolOpen;
    try { localStorage.setItem(PATROL_OPEN_KEY, patrolOpen ? "1" : "0"); } catch (e) {}
    updatePatrolBar();
  });
  const patrolFolderEl = document.getElementById("patrol-folder");
  function updatePatrolBar() {
    if (!patrolBarEl) return;
    const show = !!chatNow.id && !chatNow.owner && !isLoginPreset(chatNow.preset) && patrolOpen;
    patrolBarEl.hidden = !show;
    if (!show) return;
    const list = patrolBase().filter(patrolPasses);
    const i = list.findIndex((s) => s.id === chatNow.id);
    patrolPosEl.textContent = `${i >= 0 ? i + 1 : "–"}/${list.length}`;
    // Where it sits in the list's folders (2026-11-05, at the user's request).
    const cur = lastSessions.find((s) => s.id === chatNow.id && !s.owner);
    const fid = cur ? folderOfSession(cur) : null;
    const path = fid ? folderAncestors(fid).reverse().map((x) => folderById(x)?.name || "").filter(Boolean) : [];
    // in a folder: a link to it (a jump, the deployment notes), as the ⋯'s 📁
    const words = " " + (path.length ? path.join(" / ") : t("list.no_folder"));
    if (fid && path.length) patrolFolderEl.replaceChildren(Ico.ic(Ico.ICON.folder, "📁"), " ", ui.jumpLink(ui.folderHref(fid), words.trim()));
    else patrolFolderEl.replaceChildren(Ico.ic(Ico.ICON.folder, "📁"), words);
  }
  function patrolTarget(dir) {
    const base = patrolBase();
    const n = base.length;
    let at = base.findIndex((s) => s.id === chatNow.id);
    if (at < 0) at = dir > 0 ? -1 : 0;
    for (let k = 1; k <= n; k++) {
      const s = base[(((at + dir * k) % n) + n) % n];
      if (s.id !== chatNow.id && patrolPasses(s)) return s;
    }
    return null;
  }
  async function patrolGo(dir) {
    if (!chatNow.id) return;
    const still = ui.ticket();
    await refreshSessions().catch(() => null);
    if (!still()) return;   // moved elsewhere meanwhile (the deployment notes)
    const s = patrolTarget(dir);
    if (s) { chatNow.open(s); return; }
    showUndoToast(t("list.no_other_session_matches"), false);
  }
  // 🗄 / 🗑 (2026-11-05, at the user's request): act on the session being
  // shown. Only delete and explicit advance move to the next session.
  // The undo toast/Ctrl+Z still covers the archive. In the patrol bar until
  // 2026-12-02, then moved into the session's ⋯ (share.js; the user).
  async function patrolAct(kind, { advance = false } = {}) {
    const id = chatNow.id;
    if (!id || chatNow.owner) return;
    await refreshSessions().catch(() => null);
    const meta = lastSessions.find((s) => s.id === id && !s.owner);
    if (!meta) return;
    if (kind === "delete" && !(await ui.confirm(t("list.delete_conversation_log_label_cannot", { label: meta.label }), { danger: true }))) return;
    const next = patrolTarget(1);
    if (kind === "archive") {
      if (!(await archiveSession(meta))) return false;
      if (!advance) return true;
    } else {
      const ok = await api(`/sessions/${id}/delete`, { method: "POST" }).then(() => true, (e) => {
        ui.toast(t("list.could_not_delete_err", { err: e.message }), { error: true });
        return false;
      });
      if (!ok) return false;
      await refreshSessions().catch(() => null);
    }
    if (chatNow.id !== id) return true; // moved elsewhere meanwhile
    const fresh = next && lastSessions.find((s) => s.id === next.id && !s.archived);
    if (fresh) chatNow.open(fresh);
    else chatNow.close();
    return true;
  }
  // ✏️ (2026-11-16, at the user's request): rename the session being shown
  // without going back to the list. In the patrol bar until 2026-12-02, then
  // in the session's ⋯ (share.js; the user).
  async function patrolRename() {
    const id = chatNow.id;
    if (!id || chatNow.owner) return;
    await refreshSessions().catch(() => null);
    const meta = lastSessions.find((s) => s.id === id && !s.owner);
    if (meta && chatNow.id === id) await renameSession(meta);
  }
  ui.refreshDrawer = () => refreshSessions({ light: true }).catch(() => null);
  // The list keeps "確認待ち" current on its own while it is on screen (the
  // list otherwise refreshes only on navigation): every 20 s while visible.
  setInterval(() => {
    if (!dragState && document.visibilityState === "visible" && (pageNow() === "list" || chatNow.id)) {
      refreshSessions({ light: true }).catch(() => null);
    }
  }, 20000);
  document.getElementById("patrol-prev").addEventListener("click", () => patrolGo(-1));
  document.getElementById("patrol-next").addEventListener("click", () => patrolGo(1));
  patrolFilterEl.addEventListener("change", () => {
    try { localStorage.setItem(PATROL_FILTER_KEY, patrolFilterEl.value); } catch (e) {}
    updatePatrolBar();
  });

  // The bottom-of-list "🗄 アーカイブを開く" button and the (initially
  // hidden) archived-sessions panel it reveals.
  // Re-run on every refreshSessions() so counts/rows stay current; the open
  // state itself (archivedVisible) is only ever flipped by the button click
  // below.
  // The bottom's folds (🗄 アーカイブ, 🧑‍🤝‍🧑 共有されたもの, a built-in folder's archive): their names with the
  // folder's ▶ / ▼ on the icon, as a folder row says it (2026-12-08, the user)
  function foldRow(btn, icon, name, n, open) {
    btn.innerHTML = `${foldTogHtml(open)}<span class="ficon">${Ico.labelHTML(icon)}</span> `
      + `<span class="fold-name">${escapeHtml(name)}</span>${open ? "" : ` <span class="fold-n">(${n})</span>`}`;
    btn.setAttribute("aria-expanded", open ? "true" : "false");
  }
  // One of the archive's own folds: the box that gives its row the look of the bottom's folds.
  function inFold(btn) {
    const box = document.createElement("div");
    box.className = "folder-fold";
    box.appendChild(btn);
    return box;
  }
  function renderArchivedSection() {
    const extCount = [...extArchived.values()].reduce((n, list) => n + list.length, 0);
    const count = lastArchivedSessions.length + lastArchivedFolders.length + extCount;
    foldRow(archiveToggleBtn, "🗄", t("list.archive_name"), count, archivedVisible);
    archivedListEl.hidden = !archivedVisible;
    archivedListEl.innerHTML = "";
    if (archivedVisible) {
      fillExtArchives(archivedListEl);
      // The finished trees (a root that is done), as the tree kept them at its end.
      // By folder: a finished tree can be dragged (↕) onto a folder row,
      // an archived one too, and is then shown under its name here.
      const done = ui.trees.doneRoots();
      if (done.length) {
        const h = document.createElement("button");
        h.type = "button";
        h.className = "done-trees-toggle fold-row";
        foldRow(h, "✓", t("list.finished_trees"), done.length, doneTreesOpen);
        h.addEventListener("click", () => {
          doneTreesOpen = !doneTreesOpen;
          try { localStorage.setItem("aiza-done-trees", doneTreesOpen ? "1" : "0"); } catch (e) {}
          renderArchivedSection();
        });
        archivedListEl.append(inFold(h));
        const by = new Map();
        if (doneTreesOpen) for (const d of done) { if (!by.has(d.folder || "")) by.set(d.folder || "", []); by.get(d.folder || "").push(d.id); }
        for (const [fid, ids] of by) {
          if (fid) {
            const names = [];
            for (let f = folderById(fid), i = 0; f && i < 100; f = f.parent && folderById(f.parent), i++) names.unshift(f.name);
            const fh = document.createElement("div");
            fh.className = "list-section sub";
            fh.replaceChildren(Ico.ic(Ico.ICON.folder, "📁"), " " + names.join(" / "));
            archivedListEl.append(fh);
          }
          archivedListEl.append(treeBox("done:" + fid, ids, 0));
        }
      }
      fillArchivedFolders(archivedListEl);
      // Top level: archived sessions that are in no folder.
      fillArchivedList(archivedListEl, lastArchivedSessions.filter((s) => !folderOfSession(s)));
    }
    drawFolderFrames(archivedListEl);
  }
  // A built-in folder's own archive (aizaExt folders, ownArchive), with its own open/close words: first in
  // the archive (2026-12-26, the user).
  function fillExtArchives(into) {
    const extArchivesEl = document.createElement("div");
    extArchivesEl.id = "ext-archives";
    for (const [fid, list] of extArchived) {
      const spec = window.aizaExt.folder(fid) || {};
      const shown = extArchivedOpen.has(fid);
      if (!list.length && !shown) continue;
      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "ext-archive-toggle-btn fold-row";
      if (spec.archiveName) foldRow(toggle, spec.archiveIcon || "🗄", t(spec.archiveName), list.length, shown);
      else {
        toggle.textContent = shown ? t(spec.archiveClose || "list.close_archive") : t(spec.archiveOpen || "list.open_archive_n", { n: list.length });
        toggle.setAttribute("aria-expanded", shown ? "true" : "false");
      }
      toggle.addEventListener("click", () => {
        if (shown) extArchivedOpen.delete(fid); else extArchivedOpen.add(fid);
        renderArchivedSection();
      });
      const fold = extArchivesEl.appendChild(inFold(toggle));
      if (!shown) continue;
      const listEl = document.createElement("div");
      listEl.className = "ext-archived-list folder-fold-contents";
      fillArchivedList(listEl, list);
      fold.appendChild(listEl);
    }
    if (extArchivesEl.childElementCount) into.appendChild(extArchivesEl);
  }

  // A folder in the archive: a tap opens and closes it; its ⋯ holds ⤴️ (the top archived one's).
  function makeArchivedFolderRow(f, n, open) {
    const row = document.createElement("div");
    row.className = "session-row item-row item-sm item-link folder-row";
    row.dataset.folderId = f.id;
    if (open) row.dataset.open = "1";
    row.innerHTML = `
        <div class="folder-main">
          <span class="label">${folderLabelHtml(open, f.name, "📁")}</span>
          <span class="meta">${n}</span>
        </div>`;
    row.addEventListener("click", () => {
      if (open) openArchivedFolders.delete(f.id); else openArchivedFolders.add(f.id);
      renderArchivedSection();
    });
    // ⤴️ on the folder that was archived; one inside it comes back with it
    const top = (() => { let x = f; while (x && x.parent && folderHidden(x.parent) && folderById(x.parent)) x = folderById(x.parent); return x; })();
    const btn = document.createElement("button");
    btn.className = "archive-btn";
    btn.replaceChildren(Ico.ic(Ico.ICON.parent, "⤴️"));
    btn.title = t("list.restore_folder_everything_in");
    btn.addEventListener("click", (e) => { e.stopPropagation(); archiveFolder(top, false); });
    rowMenu(row, [[btn, top === f ? t("list.restore_folder_everything_in") : t("list.restore_folder_with", { name: top.name })]]);
    return row;
  }

  // The row's dot: an ended one's grey dot offers to resume it, a running one's
  // green dot to stop it (the chat header's dot). The same in the archive's rows
  // (2026-12-04, the review; resuming brings it back, D3).
  function wireDot(row, s) {
    const dot = row.querySelector(".dot");
    if (!dot) return;
    if (!s.alive && !s.owner && canResumeEnded(s, true)) {
      dot.classList.add("resumable");
      dot.title = t("common.tap_resume");
      dot.addEventListener("click", (e) => {
        e.stopPropagation(); // don't also open the ended session
        resumeEndedSession(s);
      });
    } else if (!s.alive && !s.owner && !s.archived && ui.resumeBlockedReason(s)) {
      // no ↻: say why (on hover and on a tap) rather than nothing
      const why = ui.resumeBlockedReason(s);
      dot.title = why;
      dot.addEventListener("click", (e) => { e.stopPropagation(); ui.toast(why); });
    }
    // a running one's green dot only opens its row (2026-12-17, the user);
    // the chat's own dot at its top still stops it
  }

  function fillArchivedList(listEl, list) {
    for (const s of list) {
      const row = document.createElement("div");
      row.className = "session-row item-row item-default item-sm item-link";
      row.dataset.sessionId = s.id;
      const ownerBadge = s.owner ? ` &middot; ${t("common.shared_owner", { owner: escapeHtml(s.owner) })}` : "";
      row.innerHTML = `
        <div class="item-main">
          <span class="rel-tog-space" aria-hidden="true"></span><span class="item-media item-media-icon" data-slot="item-media">${Ico.labelHTML(typeIcon(s).trim())}<span class="dot ${s.alive ? "alive" : "stopped"}"></span></span>
          <div class="item-content" data-slot="item-content">
            <a class="label item-title" data-slot="item-title" href="${escapeHtml(ui.sessionHref(s))}">${Ico.labelHTML(screenBadge(s))}${escapeHtml(s.label)}</a>
            <div class="meta item-desc" data-slot="item-description">${machinePrefix(s)}${cwdPrefix(s)}${fmtTime(s.created_ts)}${ownerBadge}</div>
          </div>
        </div>`;
      wireDot(row, s);
      ui.rowLink(row.querySelector("a.label"));
      row.addEventListener("click", () => {
        if (listChooseTap(s)) return;
        s.locked ? openLockedSession(s) : chatNow.open(s, null, [], true);
      });
      if (listChoosing()) row.classList.add(chooseCan(s) ? "choose-on" : "choose-off");

      // the same ✎ as a row of the list (its ⤴️ in place of 🗄)
      if (!s.owner) sessionMenu(row, s);

      listEl.appendChild(row);
    }
  }

  // Whom one's own session is shared with (2026-12-06, the user via the aiza 担当): its own shares, then a shared folder's it is in (and the folders above), each
  // person once, co-working before read-only. A folder shared with everyone does not reach an Email
  // session, and makes no Email session but the box's Claude/Codex co-worked (folder_share_mode).
  // -> [{u, m: "write"|"read", folder: name|null}]
  function mySharesOf(s) {
    const mail = sessionKind(s).place === "mail";
    const out = new Map();
    const add = (u, m, folder) => {
      if (mail && u === "*") return;
      const old = out.get(u);
      if (!old || (old.m === "read" && m === "write")) out.set(u, { u, m, folder: old ? old.folder : folder });
    };
    for (const u of s.shared_with || []) add(u, "write", null);
    for (const u of s.shared_read || []) add(u, "read", null);
    const seen = new Set();
    for (let f = folderById(folderOfSession(s)); f && !seen.has(f.id); f = f.parent && folderById(f.parent)) {
      seen.add(f.id);
      for (const u of f.shared_with || []) add(u, "write", f.name);
      for (const u of f.shared_read || []) add(u, "read", f.name);
    }
    return [...out.values()];
  }
  function mySharedSessions() {
    return lastSessions.filter((s) => !s.owner && mySharesOf(s).length);
  }
  // 📨 an Email session co-worked: its box is in someone else's hands while they type (the deployment notes)
  function mailCoworked(s, shares) {
    return sessionKind(s).place === "mail" && shares.some((x) => x.m === "write");
  }
  function shareWords(x) {
    const who = x.u === "*" ? t("common.everyone") : x.u;
    const how = x.m === "read" ? t("common.read_only") : t("common.co_work");
    return `${who} ${how}${x.folder ? " " + t("list.shared_by_folder", { f: x.folder }) : ""}`;
  }
  const MINE = "\u0000mine";     // openSharedOwners' key of 📁 自分 (no user is named so); MINE + "/" + id: its folders
  // 📁 自分 (2026-12-08, the user via the aiza 担当): one's own chats and trees shared with others, in the
  // shape of one's own folders -- only the folders that hold some (nested as in the list), each closed
  // until opened. A list to read: nothing is moved from here (no ⠿ on its trees).
  function renderMine(mine, trees) {
    const open = openSharedOwners.has(MINE);
    sharedListEl.appendChild(sharedFolderRow("shared-mine", t("list.shared_mine"), mine.length + trees.length, open, 0, () => {
      if (open) openSharedOwners.delete(MINE); else openSharedOwners.add(MINE);
      renderSharedSection();
    }, chooseIn(mine)));
    if (!open) return;
    // one's own folders, by their ids
    const pathOf = (fid) => {
      const out = [], seen = new Set();
      for (let f = fid && folderById(fid); f && !seen.has(f.id); f = f.parent && folderById(f.parent)) { seen.add(f.id); out.unshift({ key: f.id, name: f.name }); }
      return out;
    };
    const order = new Map(folderDoc.folders.map((f, i) => [f.id, i]));
    drawShape(MINE, mine.map((s) => [pathOf(folderOfSession(s)), s]), trees.map((r) => [pathOf(r.folder), r.id]),
              (s, depth) => mineRow(s, depth), (k) => order.get(k) ?? 0);
  }
  // A 📁's items in a shape of folders (📁 自分's own, an owner's by the names they gave): items are
  // [[path: [{key, name}] top first, item]]; only the folders that hold some, nested, each closed until
  // opened (openSharedOwners, under prefix); in each, its folders, then its trees (to read: no ⠿), then
  // its chats (row(s, depth)). sortKey(key) orders sibling folders.
  // A folder in 共有されたもの: one's own folder row's parts (sidebar-11's: chevron, icon, name, count) and its
  // indent step, not a box of its own (2026-12-16, the user)
  function sharedFolderRow(cls, name, n, open, depth, onClick, inside) {
    const row = document.createElement("div");
    row.className = "session-row item-row item-sm item-link folder-row shared-folder " + cls;
    row.setAttribute("role", "button");
    row.tabIndex = 0;
    if (open) row.dataset.open = "1";
    if (open) inside = 0;                     // its rows say it themselves
    if (inside) row.classList.add("choose-on");
    row.innerHTML = `<div class="folder-main"><span class="label">${folderLabelHtml(open, name, "📁")}</span><span class="meta">${n}${escapeHtml(chooseInWords(inside))}</span></div>`;
    indentRow(row, depth);
    row.addEventListener("click", onClick);
    row.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onClick(); } });
    return row;
  }
  function drawShape(prefix, sessions, trees, row, sortKey) {
    const root = { kids: new Map(), sessions: [], trees: [], n: 0, inside: 0 };
    const put = (path, kind, x) => {
      let at = root;
      const inside = kind === "sessions" ? chooseIn([x]) : 0;
      root.n++;
      for (const p of path) {
        if (!at.kids.has(p.key)) at.kids.set(p.key, { name: p.name, kids: new Map(), sessions: [], trees: [], n: 0, inside: 0 });
        at = at.kids.get(p.key);
        at.n++;
        at.inside += inside;
      }
      at[kind].push(x);
    };
    for (const [path, s] of sessions) put(path, "sessions", s);
    for (const [path, id] of trees) put(path, "trees", id);
    const draw = (at, key, depth) => {
      for (const [k, f] of [...at.kids].sort((a, b) => sortKey(a[0]) - sortKey(b[0]))) {
        const fk = key + "/" + k, fopen = openSharedOwners.has(fk);
        sharedListEl.appendChild(sharedFolderRow("shared-mine-folder", f.name, f.n, fopen, depth + 1, () => {
          if (fopen) openSharedOwners.delete(fk); else openSharedOwners.add(fk);
          renderSharedSection();
        }, f.inside));
        if (fopen) draw(f, fk, depth + 1);
      }
      if (at.trees.length) {
        const box = treeBox(`shared:${key}`, at.trees, depth + 1);
        box.classList.add("shared-mine-tree");
        sharedListEl.appendChild(box);
      }
      for (const s of at.sessions) row(s, depth + 1);
    };
    draw(root, prefix, 0);
  }
  function mineRow(s, depth) {
    const shares = mySharesOf(s);
    const row = document.createElement("div");
    row.className = "session-row item-row item-default item-sm item-link shared-row shared-mine-row";
    indentRow(row, depth);
    row.dataset.sessionId = s.id;
    const warn = mailCoworked(s, shares);
    row.innerHTML = `
      <div class="item-main">
        <span class="rel-tog-space" aria-hidden="true"></span><span class="item-media item-media-icon" data-slot="item-media">${Ico.labelHTML(typeIcon(s).trim())}<span class="dot ${s.alive ? "alive" : "stopped"}"></span></span>
        <div class="item-content" data-slot="item-content">
          <a class="label item-title" data-slot="item-title" href="${escapeHtml(ui.sessionHref(s))}">${Ico.labelHTML(screenBadge(s))}${escapeHtml(s.label)}</a>
          ${warn ? `<span class="shared-mail-cowork">${escapeHtml(t("list.shared_mail_cowork"))}</span>` : ""}
          <div class="meta item-desc shared-to" data-slot="item-description">${escapeHtml(shares.map(shareWords).join("・"))}</div>
        </div>
      </div>`;
    wireDot(row, s);
    ui.rowLink(row.querySelector("a.label"));
    row.addEventListener("click", () => { if (!listChooseTap(s)) s.locked ? openLockedSession(s) : chatNow.open(s, null, [], true); });
    if (listChoosing()) row.classList.add(chooseCan(s) ? "choose-on" : "choose-off");
    sessionMenu(row, s);       // the same menu ☰ as the list's: its 共有 takes a share off
    sharedListEl.appendChild(row);
  }

  // "🧑‍🤝‍🧑 共有されたもの" (the deployment notes): folded like the archive; open, one
  // folder per owner, each opened on its own -- 📁 自分が共有したもの first, one's own shared with others.
  function renderSharedSection() {
    const mine = mySharedSessions();
    const myTrees = ui.trees.mySharedRoots();
    // Others' trees not moved to the top by this user (tree.js treePlaceOf, 2026-12-08), by owner.
    const trees = ui.trees.sharedRoots();
    let nTrees = 0;
    for (const ids of trees.values()) nTrees += ids.length;
    const n = lastSharedSessions.length + mine.length + myTrees.length + nTrees;
    const shown = sharedVisible;     // as it was left, choosing or not
    sharedToggleBtn.hidden = n === 0 && !shown;
    foldRow(sharedToggleBtn, "🧑‍🤝‍🧑", t("list.shared_name"), n, shown);
    const inside = shown ? 0 : chooseIn([...lastSharedSessions, ...mine]);
    sharedToggleBtn.classList.toggle("choose-on", inside > 0);
    if (inside) sharedToggleBtn.insertAdjacentHTML("beforeend", `<span class="fold-n choose-n">${escapeHtml(chooseInWords(inside))}</span>`);
    sharedListEl.hidden = !shown;
    sharedListEl.innerHTML = "";
    if (!shown) return;
    if (mine.length || myTrees.length) renderMine(mine, myTrees);
    const byOwner = new Map();
    for (const s of lastSharedSessions) {
      if (!byOwner.has(s.owner)) byOwner.set(s.owner, []);
      byOwner.get(s.owner).push(s);
    }
    for (const owner of trees.keys()) if (!byOwner.has(owner)) byOwner.set(owner, []);
    for (const owner of [...byOwner.keys()].sort()) {
      const list = byOwner.get(owner);
      const ownerTrees = trees.get(owner) || [];
      const open = openSharedOwners.has(owner);
      sharedListEl.appendChild(sharedFolderRow("shared-owner", owner, list.length + ownerTrees.length, open, 0, () => {
        if (open) openSharedOwners.delete(owner); else openSharedOwners.add(owner);
        renderSharedSection();
      }, chooseIn(list)));
      if (!open) continue;
      // in the owner's folders' shape, by the names their backend gave (share_folder, tree_folders); what
      // has none (an Email box's, the host's, root's, or not in a folder) in その他 (2026-12-08)
      const tf = sharedTreeFolders[owner] || {};
      const OTHER = [{ key: "\u0000other", name: t("list.shared_other_folder") }];
      const named = (names) => Array.isArray(names) && names.length
        ? names.map((nm, i) => ({ key: names.slice(0, i + 1).join("\u0000"), name: nm })) : OTHER;
      const anyNamed = list.some((s) => Array.isArray(s.share_folder) && s.share_folder.length)
        || ownerTrees.some((id) => Array.isArray(tf[id]) && tf[id].length);
      const shape = (names) => (anyNamed ? named(names) : []);    // no folder at all: as before, flat
      drawShape(owner, list.map((s) => [shape(s.share_folder), s]), ownerTrees.map((id) => [shape(tf[id]), id]),
                (s, depth) => othersRow(s, depth), (k) => (k === "\u0000other" ? 1 : 0));
    }
    drawFolderFrames(sharedListEl);   // an open folder's line, as in the list
  }
  function othersRow(s, depth) {
        const row = document.createElement("div");
        row.className = "session-row item-row item-default item-sm item-link shared-row shared-mine-row";
        indentRow(row, depth);
        row.dataset.sessionId = s.id;
        const mode = s.share_mode === "read" ? t("common.read_only") : t("common.co_work");
        row.innerHTML = `
          <div class="item-main">
            <span class="rel-tog-space" aria-hidden="true"></span><span class="item-media item-media-icon" data-slot="item-media">${Ico.labelHTML(typeIcon(s).trim())}<span class="dot ${s.alive ? "alive" : "stopped"}"></span></span>
            <div class="item-content" data-slot="item-content">
              <a class="label item-title" data-slot="item-title" href="${escapeHtml(ui.sessionHref(s))}">${Ico.labelHTML(screenBadge(s))}${escapeHtml(s.label)}</a>
              <div class="meta item-desc" data-slot="item-description">${fmtTime(s.created_ts)} &middot; ${mode}</div>
            </div>
          </div>`;
        ui.rowLink(row.querySelector("a.label"));
        row.addEventListener("click", () => { if (!listChooseTap(s)) s.locked ? openLockedSession(s) : chatNow.open(s, null, [], true); });
        if (listChoosing()) row.classList.add(chooseCan(s) ? "choose-on" : "choose-off");
        // Co-working: its green dot only opens it, as one's own rows' (2026-12-17, the user; the chat's dot stops it)
        if (!s.alive && s.share_mode === "write" && !s.locked && canResumeEnded(s)) {
          // and its grey dot resumes it (2026-12-07, a member; the owner's backend decides by its place)
          const dot = row.querySelector(".dot");
          dot.classList.add("resumable");
          dot.title = t("common.tap_resume");
          dot.addEventListener("click", (e) => { e.stopPropagation(); resumeEndedSession(s); });
        }
        sharedListEl.appendChild(row);
  }

  sharedToggleBtn.addEventListener("click", () => {
    sharedVisible = !sharedVisible;
    renderSharedSection();
  });

  archiveToggleBtn.addEventListener("click", () => {
    archivedVisible = !archivedVisible;
    renderArchivedSection();
  });

  // Undo for 🗄 (2026-11-04, at the user's request): the sessions archived
  // from this page, newest last. A notice with "元に戻す" shows for a few
  // seconds after each archive, and Ctrl+Z (⌘Z) on the list -- not inside a
  // session, where the key belongs to the terminal, nor in a text field --
  // takes back the latest one, again and again down this list.
  // Every operation that can be taken back (U7, 2026-12-05, the user): its toast
  // has 取り消す, and Ctrl+Z takes back the latest of them, whatever it was (an
  // archive, a ✓ on the to-do list or the tree, a 💤) -- one stack, newest last.
  const undoStack = [];
  function pushUndo(run) {
    undoStack.push(run);
    if (undoStack.length > 50) undoStack.shift();
    return run;
  }
  let undoToastEl = null;
  let undoToastTimer = null;
  function hideUndoToast() {
    clearTimeout(undoToastTimer);
    if (undoToastEl) undoToastEl.remove();
    undoToastEl = null;
  }
  function showUndoToast(text, withButton, procedure) {
    hideUndoToast();
    // one of the page's notes (pops.js: the same place, swipe and stepping aside), with its button
    const el = window.aizaPops.toast(text, { ms: 8000 });
    el.classList.add("undo-toast");
    if (withButton) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = t("common.undo");
      // withButton: true = the undo just pushed (an archive); a function = its own
      // undo (✓ on /todo, the tree), put on the same stack so Ctrl+Z reaches it too.
      const run = typeof withButton === "function" ? pushUndo(withButton) : undoStack[undoStack.length - 1];
      btn.addEventListener("click", () => {
        const i = undoStack.lastIndexOf(run);
        if (i >= 0) undoStack.splice(i, 1);
        hideUndoToast();
        if (run) run();
      });
      el.appendChild(btn);
    }
    if (procedure) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = t("docref.make_procedure");
      btn.onclick = (event) => { event.stopPropagation(); procedure(); };
      el.appendChild(btn);
    }
    undoToastEl = el;
    undoToastTimer = setTimeout(hideUndoToast, 8000);
  }
  async function undoLast() {
    const run = undoStack.pop();
    if (!run) {
      showUndoToast(t("list.nothing_undo"), false);
      return;
    }
    hideUndoToast();
    await run();
  }
  async function restoreArchived(meta) {
    if (meta.folder) {
      const f = folderById(meta.id);
      if (f) {
        await archiveFolder(f, false);
        showUndoToast(t("list.restored_folder_label_archive", { label: meta.label }), false);
      }
      return;
    }
    if (await unarchiveSession(meta)) showUndoToast(t("list.restored_label_archive", { label: meta.label }), false);
  }
  document.addEventListener("keydown", (e) => {
    if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey || e.key.toLowerCase() !== "z") return;
    if (!ui.drawer.visible()) return;
    const tgt = e.target;
    if (tgt && (tgt.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(tgt.tagName))) return;
    e.preventDefault();
    undoLast();
  });

  async function archiveSession(meta) {
    const ok = await api(`/sessions/${meta.id}/archive`, { method: "POST" }).then(() => true, (e) => {
      ui.toast(t("list.could_not_archive_err", { err: e.message }), { error: true });
      return false;
    });
    if (ok) {
      pushUndo(() => restoreArchived({ id: meta.id, label: meta.label }));
      showUndoToast(t("list.archived_label", { label: meta.label }), true);
    }
    await refreshSessions();
    return ok;
  }

  // An extension's actions on a session (aizaExt paneActions: on one's own,
  // not a login one), the same in every ⋯ that shows the session -- the chat's,
  // the list's and its folders' rows, 探す, the archive, the tree's item, the
  // 番ごと row (2026-12-04, the user). Asked first
  // (confirm), then run(); true -> archived by archive() (the chat: and on to
  // the next, patrolAct), then archived().
  function extActions(s) {
    return s && !s.owner && !isLoginPreset(s.preset) ? window.aizaExt.paneActions(s) : [];
  }
  async function runExtAction(a, archive, before) {
    if (a.confirm && !(await ui.confirm(a.confirm, { danger: !!a.risky }))) return;
    if (before) before();
    let go = false;
    try { go = await a.run(); } catch (e) { ui.toast(e.message, { error: true }); }
    if (go && (await archive()) && typeof a.archived === "function") {
      try { await a.archived(); } catch (e) { ui.toast(e.message, { error: true }); }
    }
  }
  // for the chat's ⋯ (share.js), the tree's item's (tree.js) and the 番ごと row (todo.js)
  ui.sessionExt = { actions: extActions, run: runExtAction, archive: archiveSession, unarchive: unarchiveSession };

  async function unarchiveSession(meta) {
    const ok = await api(`/sessions/${meta.id}/unarchive`, { method: "POST" }).then(() => true, (e) => {
      ui.toast(t("list.could_not_restore_err", { err: e.message }), { error: true });
      return false;
    });
    await refreshSessions();
    return ok;
  }

  // Drag (⠿) for session and folder rows alike (the deployment notes):
  // pointer events cover mouse and touch. Each row's place is taken once,
  // at pointerdown; the dragged row follows the pointer, and either
  //  - the pointer is over the middle half of a folder row: the item goes
  //    into that folder (the row lights up), or
  //  - it is between rows: the others slide apart and the item goes there,
  //    into whatever the row above it is in (an open folder's row: into
  //    that folder).
  // A folder carries its open contents along (hidden while dragging) and
  // can never go into itself. The list is redrawn from the saved state.
  function wireSessionDrag(handle, row) {
    handle.addEventListener("pointerdown", (e) => {
      // Left button / touch / pen only: a right click opens the context menu,
      // which swallows the pointerup -- the drag never ended and, with it
      // never ending, the list stopped redrawing (2026-11-04, the user).
      if (e.button !== 0 || dragState || !document.body.classList.contains("list-arrange")) return;
      e.preventDefault(); // no text selection / native drag while dragging
      const folderId = row.dataset.folderId || null;
      // A session in a tree (under its item): it can go onto another item, not among the list's rows.
      const inTree = !sessionsEl.contains(row) || row.parentElement !== sessionsEl;
      const all = inTree ? [row] : normalListNodes();
      const carried = folderId
        ? all.filter((r) => r !== row && (r.dataset.path || "").split("/").includes(folderId))
        : [];
      for (const r of carried) r.style.display = "none";
      const rows = all.filter((r) => !carried.includes(r));
      // Places relative to the list's own top, so a scroll (or the header
      // above the list changing height while it scrolls) moves nothing.
      const base = sessionsEl.getBoundingClientRect().top;
      const rects = new Map(rows.map((r) => {
        const b = r.getBoundingClientRect();
        return [r, { top: b.top - base, bottom: b.bottom - base, height: b.height }];
      }));
      dragState = {
        pointerId: e.pointerId,
        row,
        rows,
        rects,
        carried,
        folderId,
        forbidden: folderId ? folderSubtree(folderId) : new Set(),
        originalIndex: rows.indexOf(row),
        targetIndex: rows.indexOf(row),
        into: null,
        inTree,
        moved: false,
        // The trees' items where they were at the start, like the rows: the
        // rows shift while dragging and the trees with them, and measured
        // where they are now an item came under the pointer and went away
        // again by turns (2026-11-27, the user).
        // A 担当's own row (and its team's) in the tree, measured the same way:
        // a session dropped there helps that 担当 (2026-11-27, the user).
        leadRects: new Map(normalListElements(".wtree .tsession-wrap[data-node]").map((n) => {
          const b = n.getBoundingClientRect();
          return [n, { top: b.top - base, bottom: b.bottom - base, height: b.height }];
        })),
        treeBox: inTree ? row.closest(".wtree") : null,
        nodeRects: new Map(normalListElements(".wtree .tnode[data-id]").map((n) => {
          const b = n.getBoundingClientRect();
          return [n, { top: b.top - base, bottom: b.bottom - base, height: b.height }];
        })),
        // An open folder's frame (its row down to the last row inside it,
        // as drawFolderFrames draws it): a drop anywhere in it goes into
        // that folder, the innermost one (2026-11-27, the user).
        frames: inTree ? [] : rows.flatMap((r, i) => {
          if (!r.dataset.folderId || r.dataset.open !== "1" || r === row) return [];
          const d = +r.dataset.depth || 0;
          let last = null;
          for (let j = i + 1; j < rows.length; j++) {
            const x = rows[j];
            if (x.dataset.depth === undefined || +x.dataset.depth <= d) break;
            last = x;
          }
          return last ? [{ row: r, depth: d, top: rects.get(r).top, bottom: rects.get(last).bottom }] : [];
        }),
        // A tree's boxes (an item with its branches) and groups (a root's):
        // a drop between two items goes under the box around them.
        boxRects: normalListElements(".wtree .tbox, .wtree .tgroup").map((n) => {
          const b = n.getBoundingClientRect();
          let depth = n.classList.contains("tgroup") ? -1 : 0;
          for (let p = n.parentElement && n.parentElement.closest(".tbox"); p; p = p.parentElement && p.parentElement.closest(".tbox")) depth++;
          return { el: n, top: b.top - base, bottom: b.bottom - base, depth };
        }),
        rowHeight: rects.get(row).height + 8,
        startY: e.clientY - base,
        lastY: e.clientY,
        edge: dragEdgeScroll(viewList, () => { if (dragState) dragMoved(); }),
      };
      row.classList.add("dragging");
      handle.setPointerCapture(e.pointerId);
    });
    handle.addEventListener("pointermove", (e) => {
      if (!dragState || dragState.pointerId !== e.pointerId) return;
      dragState.lastY = e.clientY;
      dragMoved();
      // Near the top or bottom edge of the list, scroll it (a long list's
      // target can be off screen): page.js's dragEdgeScroll.
      dragState.edge.move(e.clientY);
    });
    const stop = (e) => {
      if (!dragState || dragState.pointerId !== e.pointerId) return;
      if (dragState.edge) dragState.edge.stop();
      endSessionDrag();
    };
    handle.addEventListener("pointerup", stop);
    handle.addEventListener("pointercancel", stop);
    // Capture lost without a pointerup (the window lost focus, the pointer
    // was taken by the browser): the drag ends there too.
    handle.addEventListener("lostpointercapture", stop);
    // A plain tap on the handle must not open the session / fold the folder.
    handle.addEventListener("click", (e) => e.stopPropagation());
    // ↑/↓ on a focused ⠿ while ↕ is on: one row up or down, as a drag of one
    // row would put it (into the folder above when it passes an open folder's
    // row), the same keys as the tree's and the meeting's order (2026-12-05,
    // aiza-model#ui-ops U5). Not for a session under a tree's item.
    handle.tabIndex = 0;
    handle.addEventListener("keydown", (e) => {
      const d = e.key === "ArrowUp" ? -1 : e.key === "ArrowDown" ? 1 : 0;
      if (!d || dragState || !document.body.classList.contains("list-arrange") || row.parentElement !== sessionsEl) return;
      e.preventDefault();
      e.stopPropagation();
      const folderId = row.dataset.folderId || null;
      const all = normalListNodes().filter((r) => r.style.display !== "none");
      const carried = folderId ? all.filter((r) => r !== row && (r.dataset.path || "").split("/").includes(folderId)) : [];
      const rows = all.filter((r) => !carried.includes(r));
      const i = rows.indexOf(row), j = i + d;
      if (i < 0 || j < 0 || j > rows.length - 1) return;
      dragState = { row, rows, carried, folderId, forbidden: folderId ? folderSubtree(folderId) : new Set(),
                    originalIndex: i, targetIndex: j, into: null, inTree: false, moved: true };
      endSessionDrag();
      const key = folderId ? `[data-folder-id="${CSS.escape(folderId)}"]` : `[data-session-id="${CSS.escape(row.dataset.sessionId || "")}"]`;
      setTimeout(() => { const h = sessionsEl.querySelector(`.session-row${key} .drag-handle`); if (h) h.focus(); }, 80);
    });
  }

  // Lays out the drag for the pointer's last position. The rows' places
  // were taken at pointerdown, relative to the list's top; the pointer is
  // compared the same way.
  function dragMoved() {
    const st = dragState;
    {
      const y = st.lastY - sessionsEl.getBoundingClientRect().top;
      const dy = y - st.startY;
      if (Math.abs(dy) > 4) st.moved = true;
      st.row.style.transform = `translateY(${dy}px)`;
      // A folder dragged onto another folder's row (2026-12-08, the user): its top
      // quarter -- before it, its bottom quarter -- after it (beside it, under the same parent, at the
      // top or in a folder alike), the middle -- into it. A line shows before/after, the frame into.
      if (st.folderId && !st.inTree) {
        let place = null;
        for (const r of st.rows) {
          if (r === st.row || !r.dataset.folderId) continue;
          const b = st.rects.get(r);
          if (y < b.top || y >= b.bottom) continue;
          const f = (y - b.top) / b.height;
          const where = f < 0.25 ? "before" : f > 0.75 ? "after" : "into";
          if (where === "into" && st.forbidden.has(r.dataset.folderId)) break;
          place = { row: r, where };
          break;
        }
        st.place = place;
        for (const r of st.rows) {
          if (r === st.row) continue;
          r.classList.toggle("drop-before", !!place && place.row === r && place.where === "before");
          r.classList.toggle("drop-after", !!place && place.row === r && place.where === "after");
          r.classList.toggle("drop-into", !!place && place.row === r && place.where === "into");
          if (place) r.style.transform = "";
          if (r.dataset.folderId && r.dataset.drop !== undefined && !(place && place.row === r && place.where === "into")) r.removeAttribute("data-drop");
        }
        if (place) {
          if (place.where === "into") {
            const f = folderById(place.row.dataset.folderId), b = window.aizaExt.folder(place.row.dataset.folderId);
            place.row.dataset.drop = t("list.drop_into_folder", { name: (b && b.label) || (f && f.name) || "" });
          }
          st.into = place.where === "into" ? place.row : null;
          st.gapFolder = null;
          return;
        }
      }
      // Into a folder?
      let into = null;
      for (const r of st.inTree ? [] : st.rows) {
        if (r === st.row || !r.dataset.folderId || st.forbidden.has(r.dataset.folderId)) continue;
        const b = st.rects.get(r);
        if (y > b.top + b.height * 0.25 && y < b.bottom - b.height * 0.25) { into = r; break; }
      }
      // A session onto an item of a tree (仕事's tree, 2026-11-26, the user): that item's.
      let intoNode = null;
      if (!into && !st.folderId) {
        for (const r of normalListElements(".wtree .tnode[data-id]")) {
          if (st.inTree && r === st.row.closest(".tsession")?.previousElementSibling) continue;   // its own item
          let b = st.nodeRects.get(r);
          if (!b) {   // drawn after the start (the tree refreshed): where it is now
            const n = r.getBoundingClientRect(), top = sessionsEl.getBoundingClientRect().top;
            b = { top: n.top - top, bottom: n.bottom - top, height: n.height };
          }
          if (b.height && y > b.top + b.height * 0.2 && y < b.bottom - b.height * 0.2) { intoNode = r; break; }
        }
      }
      let intoLead = null;
      if (!into && !intoNode && !st.folderId) {
        const mine = st.row.closest(".tsession-wrap");
        for (const [r, b] of st.leadRects) {
          if (r === mine || !r.isConnected) continue;
          if (b.height && y > b.top + b.height * 0.15 && y < b.bottom - b.height * 0.15) { intoLead = r; break; }
        }
      }
      // Between two items of a tree: the item whose box holds them (the
      // innermost, else its root), 2026-11-27 (the user).
      if (!into && !intoNode && !intoLead && !st.folderId) {
        let best = null;
        for (const b of st.boxRects) {
          if (!b.el.isConnected || y <= b.top || y >= b.bottom) continue;
          if (!best || b.depth > best.depth) best = b;   // the innermost
        }
        const n = best && best.el.querySelector(".tnode[data-id]");
        if (n && !(st.inTree && n === st.row.closest(".tsession")?.previousElementSibling)) intoNode = n;
      }
      for (const r of normalListElements(".wtree .tsession-wrap.drop-into")) if (r !== intoLead) r.classList.remove("drop-into");
      if (intoLead) intoLead.classList.add("drop-into");
      st.intoLead = intoLead;
      if (intoLead) into = null;
      for (const r of normalListElements(".wtree .tnode.drop-into")) if (r !== intoNode) r.classList.remove("drop-into");
      if (intoNode) intoNode.classList.add("drop-into");
      st.intoNode = intoNode;
      if (intoNode) into = null;
      // Inside an open folder's frame (not on its name, nor on a tree): on
      // a row, into that folder; between rows, placed there, in it.
      st.gapFolder = null;
      if (!into && !intoNode && !intoLead && !st.inTree) {
        let fr = null;
        for (const f of st.frames) {
          if (y <= f.top || y >= f.bottom || st.forbidden.has(f.row.dataset.folderId)) continue;
          if (!fr || f.depth > fr.depth) fr = f;
        }
        const onTree = st.rows.some((r) => r.classList.contains("wtree") && y > st.rects.get(r).top && y < st.rects.get(r).bottom);
        if (fr && !onTree) {
          const on = st.rows.find((r) => {
            if (r === st.row || r.classList.contains("wtree")) return false;
            const b = st.rects.get(r);
            return y > b.top + b.height * 0.2 && y < b.bottom - b.height * 0.2;
          });
          if (on) into = fr.row; else st.gapFolder = fr.row;
        }
      }
      for (const r of st.rows) r.classList.toggle("drop-into", r === into);
      st.into = into;
      // On the folder: 「📁 〈名前〉へ」, as the tree's items say theirs.
      const fTgt = into || st.gapFolder;
      for (const r of st.rows) if (r !== fTgt && r.dataset.drop !== undefined && r.dataset.folderId) r.removeAttribute("data-drop");
      if (fTgt) {
        const f = folderById(fTgt.dataset.folderId), b = window.aizaExt.folder(fTgt.dataset.folderId);
        fTgt.dataset.drop = t("list.drop_into_folder", { name: (b && b.label) || (f && f.name) || "" });
      }
      // What letting go there does, or ✕ why not, on the target itself
      // (2026-11-27, the user).
      const tgt = intoLead || intoNode;
      st.verdict = null;
      if (tgt) {
        const s = lastSessions.find((x) => x.id === st.row.dataset.sessionId);
        st.verdict = ui.trees.dropVerdict(intoLead ? tgt.dataset.node : tgt.dataset.id, s, !!intoLead);
      }
      for (const r of normalListElements(".wtree [data-drop]")) if (r !== tgt) { r.removeAttribute("data-drop"); r.classList.remove("drop-no"); }
      if (tgt) {
        tgt.dataset.drop = st.verdict.label;
        tgt.classList.toggle("drop-no", !st.verdict.ok);
      }
      // Otherwise: how many of the other rows are above the pointer.
      const others = st.rows.filter((r) => r !== st.row);
      let idx = 0;
      for (const r of others) {
        const b = st.rects.get(r);
        if (b.top + b.height / 2 < y) idx++;
      }
      st.targetIndex = idx;
      const orig = st.originalIndex;
      // Over a tree's box (where it was at the start), the rows stay put: the
      // box shifting under the pointer moved its items to and fro.
      const overTree = others.some((r) => {
        if (!r.classList.contains("wtree")) return false;
        const b = st.rects.get(r);
        return y > b.top && y < b.bottom;
      });
      if (overTree && !intoNode && !intoLead) st.targetIndex = orig;   // let go there: stays where it was
      for (const r of others) {
        const j = st.rows.indexOf(r);
        let shift = 0;
        if (!into && !intoNode && !intoLead && !overTree) {   // between rows (in a frame too): they make room
          if (j > orig && j <= idx) shift = -st.rowHeight;
          else if (j < orig && j >= idx) shift = st.rowHeight;
        }
        r.style.transform = shift ? `translateY(${shift}px)` : "";
      }
    }
  }

  function rowParent(r) {
    if (r.dataset.folderId) return folderById(r.dataset.folderId)?.parent || null;
    const s = lastSessions.find((x) => x.id === r.dataset.sessionId);
    return s ? folderOfSession(s) : null;
  }

  function endSessionDrag() {
    const st = dragState;
    dragState = null;
    if (st.edge) st.edge.stop();
    for (const r of st.rows) {
      r.style.transform = "";
      r.classList.remove("dragging", "drop-into", "drop-before", "drop-after");
    }
    for (const r of st.carried) r.style.display = "";
    for (const r of normalListElements(".wtree .tnode.drop-into, .wtree .tsession-wrap.drop-into")) r.classList.remove("drop-into");
    for (const r of normalListElements(".wtree [data-drop]")) { r.removeAttribute("data-drop"); r.classList.remove("drop-no"); }
    for (const r of st.rows) r.removeAttribute("data-drop");
    if (!st.moved) return;
    if ((st.intoLead || st.intoNode) && st.verdict && !st.verdict.ok) { renderSessionList(); return; }   // ✕: nothing happens
    if (st.intoLead) {   // onto a 担当's row: it helps that 担当 (🤝)
      const s = lastSessions.find((x) => x.id === st.row.dataset.sessionId);
      if (s) ui.trees.helpLead(st.intoLead.dataset.node, s);
      return;
    }
    if (st.inTree && !st.intoNode) {
      // Out of its tree's box: it lets its item go (or stops helping) and is
      // back in its folder (2026-11-27, the user).
      const b = st.treeBox && st.treeBox.getBoundingClientRect();
      if (b && (st.lastY < b.top || st.lastY > b.bottom)) ui.trees.release(st.row.dataset.sessionId);
      else renderSessionList();
      return;
    }
    if (st.intoNode) {   // onto a tree's item: the session goes under it (▶'s 既存)
      const s = lastSessions.find((x) => x.id === st.row.dataset.sessionId);
      if (s) ui.trees.linkSession(st.intoNode.dataset.id, s);
      return;
    }
    // A folder before or after another (st.place, dragMoved): beside it, under its parent
    if (st.folderId && st.place && st.place.where !== "into") {
      const f = folderById(st.folderId), g = folderById(st.place.row.dataset.folderId);
      if (!f || !g || g === f) { renderSessionList(); return; }
      const parent = g.parent || null;
      if (parent && st.forbidden.has(parent)) { renderSessionList(); return; }
      folderDoc.folders = folderDoc.folders.filter((x) => x !== f);
      let before = g;
      if (st.place.where === "after") {
        const i = folderDoc.folders.indexOf(g);
        before = folderDoc.folders.slice(i + 1).find((x) => (x.parent || null) === parent) || null;
      }
      f.parent = parent;
      folderDoc.folders.splice(before ? folderDoc.folders.indexOf(before) : folderDoc.folders.length, 0, f);
      saveFolders([{ op: "put", folder: { id: f.id, parent }, before: before ? before.id : "end" }]);
      return;
    }
    const others = st.rows.filter((r) => r !== st.row);
    let parent;
    if (st.into) {
      parent = st.into.dataset.folderId;
    } else if (st.gapFolder) {
      parent = st.gapFolder.dataset.folderId;
    } else {
      const above = others[st.targetIndex - 1];
      if (!above) parent = null;
      else if (above.dataset.folderId && openFolders.has(above.dataset.folderId)) parent = above.dataset.folderId;
      else parent = rowParent(above);
    }
    if (parent && st.forbidden.has(parent)) { renderSessionList(); return; }
    if (st.folderId) {
      const f = folderById(st.folderId);
      f.parent = parent;
      folderDoc.folders = folderDoc.folders.filter((x) => x !== f);
      // Before the next folder with the same parent below the drop point,
      // else after the last of them.
      let before = null;
      if (!st.into) {
        for (const r of others.slice(st.targetIndex)) {
          const g = r.dataset.folderId && folderById(r.dataset.folderId);
          if (g && (g.parent || null) === parent) { before = g; break; }
        }
      }
      const at = before ? folderDoc.folders.indexOf(before) : folderDoc.folders.length;
      folderDoc.folders.splice(at, 0, f);
      // The folder it went into stays as it was, open or closed (2026-11-04,
      // the user).
      saveFolders([{ op: "put", folder: { id: f.id, parent }, before: before ? before.id : "end" }]);
      return;
    }
    const id = st.row.dataset.sessionId;
    // Picked ones go with it (選ぶ型): the same place, together, in the list's order.
    const rowIds = st.rows.filter((r) => r.dataset.sessionId).map((r) => r.dataset.sessionId);
    const group = listPicked.has(id) && listPicked.size > 1
      ? [...listPicked].filter((x) => x === id || lastSessions.some((y) => y.id === x && !y.owner))
          .sort((a, b) => (rowIds.indexOf(a) + 1 || 1e9) - (rowIds.indexOf(b) + 1 || 1e9))
      : [id];
    const ops = [];
    for (const g of group) {
      const s = lastSessions.find((x) => x.id === g);
      if (s && folderOfSession(s) !== parent) {
        folderDoc.assign[g] = parent || "";
        ops.push({ op: "assign", session: g, folder: parent || "" });
      }
    }
    if (!st.into) {
      const inGroup = new Set(group);
      const ids = others.filter((r) => r.dataset.sessionId && !inGroup.has(r.dataset.sessionId)).map((r) => r.dataset.sessionId);
      const k = others.slice(0, st.targetIndex).filter((r) => r.dataset.sessionId && !inGroup.has(r.dataset.sessionId)).length;
      ids.splice(k, 0, ...group);
      saveSessionOrder(ids);
    }
    if (ops.length) saveFolders(ops);
    else renderSessionList();
  }

  // Merges the just-dragged, machine-filtered subset's new relative order
  // back into the full (unfiltered) saved order, leaving any session the
  // machine filter is currently hiding at its existing relative position --
  // same idea as a stable merge: walk the previous full order, and every
  // time a visible id comes up, take the next one off the new sequence
  // instead of the old one.
  function saveSessionOrder(visibleIdsNewOrder) {
    const visibleSet = new Set(visibleIdsNewOrder);
    const base = sessionOrder.length ? sessionOrder : lastSessions.map((s) => s.id);
    const full = base.filter((id) => lastSessions.some((s) => s.id === id)); // drop stale/deleted ids
    for (const s of lastSessions) {
      if (!full.includes(s.id)) full.push(s.id); // sessions never placed yet (new, or first drag ever)
    }
    const queue = [...visibleIdsNewOrder];
    sessionOrder = full.map((id) => (visibleSet.has(id) ? queue.shift() : id));
    // Drawn in the new order now, not only after the next list refresh
    // (2026-11-24: the row went back to where it was for up to 20 s).
    lastSessions = applyCustomOrder(lastSessions, sessionOrder);
    lastVisibleSessions = applyCustomOrder(lastVisibleSessions, sessionOrder);
    listEditSeq++;
    orderSaving++;
    api("/session-order", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ order: sessionOrder }),
    }).catch(() => {}).finally(() => { orderSaving--; });
  }

  async function deleteSession(meta) {
    if (!(await ui.confirm(t("list.delete_conversation_log_label_cannot", { label: meta.label }), { danger: true }))) return;
    // a failure is said, as patrolAct does (2026-12-04, the review)
    const ok = await api(`/sessions/${meta.id}/delete`, { method: "POST" }).then(() => true, (e) => {
      ui.toast(t("list.could_not_delete_err", { err: e.message }), { error: true });
      return false;
    });
    await refreshSessions();
    return ok;
  }

  async function renameSession(meta) {
    const next = await ui.ask(t("list.new_name"), meta.label);
    if (next === null) return; // cancelled
    const trimmed = next.trim();
    if (!trimmed || trimmed === meta.label) return;
    const got = await api(`/sessions/${meta.id}/rename`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ label: trimmed }),
    }).catch((e) => { ui.toast(t("list.could_not_rename_err", { err: e.message }), { error: true }); return null; });
    // the name was another live session's: the backend made it 「名前 2」 (label_asked: the one asked for)
    const label = got && typeof got.label === "string" ? got.label : trimmed;
    if (got && got.label_asked) ui.toast(t("list.rename_taken", { asked: got.label_asked, label }));
    await refreshSessions();
    // The chat header's own label is a separate DOM element (set once in
    // openSession(), not re-read from the session list) -- keep it in sync
    // if the session being renamed is the one currently open.
    if (chatNow.id === meta.id) chatLabelEl.textContent = typeIcon(meta) + screenBadge(meta) + label;
  }

  // Discover existing panes only when the user asks to attach one.
  async function chooseTmuxSession() {
    const machine = currentMachine;
    try {
      const { sessions } = await api("/tmux-sessions");
      const panes = (sessions || []).filter(({ location }) => (
        location.startsWith("ssh:") ? location.slice(4) : "local") === machine);
      if (!panes.length) return ui.toast(t("list.no_tmux_sessions_here"));
      const options = panes.map(({ name, location, owner, read_only }, value) => {
        const place = location.startsWith("ssh:") ? location.slice(4) : location;
        const who = owner ? " · " + t("common.owner", { owner }) : "";
        const action = t(read_only ? "common.watch" : "common.connect");
        return { value, label: `${name} (${place})${who} · ${action}` };
      });
      const picked = await ui.ask({ title: t("index.existing_tmux_sessions"),
        fields: [{ name: "pane", type: "select", label: t("index.existing_tmux_sessions"), options }],
        ok: t("common.open") });
      if (picked && panes[picked.pane]) {
        const { name, location } = panes[picked.pane];
        await adoptSession(name, location);
      }
    } catch (e) {
      ui.toast(t("list.could_not_connect_err", { err: e.message }), { error: true });
    }
  }

  async function adoptSession(tmuxName, location) {
    // An adopted pane was never sized for this phone -- it may have been
    // created by hand, or by aiza itself on some other, wider device --
    // so this resizes it to the current screen the same way create_session
    // already does for a brand-new pane.
    const meta = await withUnlockRetry(() => api("/sessions/adopt", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tmux_name: tmuxName, location, label: tmuxName,
        cols: computeScreenCols(), rows: computeScreenRows(),
      }),
    })).catch((e) => {
      ui.toast(t("list.could_not_connect_err", { err: e.message }), { error: true });
      return null;
    });
    if (!meta) return;
    await refreshSessions();
    chatNow.open(meta);
  }

