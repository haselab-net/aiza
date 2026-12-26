// Session links (the deployment notes): the remaining time, a row's 🔗 suffix.
//
// One of the page's own scripts (the deployment notes): one global scope
// with the others, loaded after voice.js and before app.js, in this order:
// form, settings, keys, api, links, search, sessionops, compose. What runs
// here at load uses only this file and the earlier ones. Moved out of
// app.js 2026-11-24 as it was; the indentation is app.js's.
"use strict";

  const { ICON: linkIcon, ic: linkIc, icHTML: linkIcHTML, labelHTML: linkLabelHTML } = window.aizaIcons;

  // ---- session links (the deployment notes) --------------------------------
  //
  // Two of one's own sessions whose replies are relayed to each other, for a
  // time (create_link in aiza-backend). Made with the ✎ menu's 👥 ＋ 接続
  // (share.js, ties_set) since 2026-12-06; the list's 🔗 and its armed banner
  // (tap 🔗, then the other one) were taken out then, the ✎ menu being one
  // part in the list and the chat (the user).

  // Remaining time of a link, as "残り1時間23分" -- links are time-limited
  // (2026-10-04; they used to count turns). Refreshed with every session-list
  // poll, which is also when the backend disconnects an expired one.
  function linkRemaining(expiresTs) {
    const min = Math.max(0, Math.ceil((expiresTs - Date.now() / 1000) / 60));
    const h = Math.floor(min / 60), m = min % 60;
    return h ? (m ? t("links.h_h_m_min_left", { h, m }) : t("links.h_h_left", { h })) : t("links.m_min_left", { m });
  }

  // The GitHub issue a session works on (the deployment notes), and 🤖 when
  // the dispatcher started it rather than a person.
  // After it, the issue's Status in its project (issue_status, refreshed by
  // the backend in the background) -- Blocked and In review are the ones
  // waiting for a person. A closed issue with no Status shows "Closed".
  function issueSuffix(s) {
    if (!s.issue) return "";
    return ` &middot; ${s.auto ? linkIcHTML(linkIcon.ai, "🤖") : ""}${escapeHtml(s.issue)}${issueStatusBadge(s.issue_status)}`;
  }

  function issueStatusBadge(st) {
    if (!st) return "";
    const name = st.status || (st.state === "CLOSED" ? "Closed" : "");
    if (!name) return "";
    const cls = name.toLowerCase().replace(/[^a-z]+/g, "-");
    return ` <span class="badge issue-status issue-status-${escapeHtml(cls)}">${escapeHtml(name)}</span>`;
  }

  function linkSuffix(s) {
    // 連携 with others' sessions (the deployment notes): their number on the row, also when they have no time limit
    const x = s.xlinks && s.xlinks.length ? ` &middot; ${linkIcHTML(linkIcon.link, "🔗")}${linkIcHTML(linkIcon.person, "👤")}${s.xlinks.length}` : "";
    if (!s.link) return x;
    const left = s.link.expires_ts == null ? t("common.no_time_limit") : linkRemaining(s.link.expires_ts);
    return ` &middot; ${linkIcHTML(linkIcon.link, "🔗")}${escapeHtml(s.link.partner_label)}(${left})${x}`;
  }

  // Sessions previously placed by a drag keep their
  // saved relative sequence; anything not in `order` (a session created
  // since the last drag) is placed *before* all of them, in the usual
  // alive/ended sort's relative order -- so a brand-new session always
  // shows up at the very top of the list, never buried under whatever was
  // last dragged (2026-09-15: putting it after
  // the saved ones instead defeated "newest first" as soon as anyone had
  // ever dragged the list once).
  function applyCustomOrder(defaultSorted, order) {
    if (!order || order.length === 0) return defaultSorted;
    const byId = new Map(defaultSorted.map((s) => [s.id, s]));
    const orderedIds = order.filter((id) => byId.has(id));
    const orderedSet = new Set(orderedIds);
    const rest = defaultSorted.filter((s) => !orderedSet.has(s.id));
    return [...rest, ...orderedIds.map((id) => byId.get(id))];
  }
  // The Windows machines' blackboard (the deployment notes, 2026-11-06): who
  // (which session) is using which Windows machine, on this host. Sessions
  // on a Windows machine appear by themselves; a session working on one
  // from elsewhere over ssh/scp/sftp/rsync appear by themselves too (the
  // check finds the process); `aiza-board use` / "＋ 使う" are optional notes.
  // The server checks every 3 minutes: ended sessions become 「終了」, a
  // closed ssh 「終了(SSH終了)」, 30 minutes without activity 「30分以上動きなし」.
  // It is a part of 📊 利用 now, not a pop-up (2026-12-16, the user):
  // tree.js renderUsage moves this block into its 🖥 マシン fold (boardMount); the id stays.
  const boardModalEl = document.getElementById("board-modal");
  let boardTimer = null, boardAt = 0;
  const BOARD_WHY = { stopped: "common.stopped", fell: "links.fell", deleted: "common.deleted", released: "links.board_released", disconnected: "links.ssh_closed" };
  async function boardPost(body) {
    try {
      return await api("/board", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    } catch (e) { ui.toast(t("links.could_not_update_board_err", { err: e.message }), { error: true }); return null; }
  }
  async function renderBoard(data) {
    const box = boardModalEl.querySelector(".board-box");
    if (!data) data = await api("/board").catch((e) => ({ error: e.message }));
    const caps = await api("/capabilities").catch(() => ({}));
    const reachable = new Set([...(caps.ssh_machines || []), ...Object.keys(caps.ssh_desktop || {})]);
    // Asleep (not answering, but wakeable): nobody is using it. Opening its
    // session list or starting a session there wakes it.
    const asleep = new Set(caps.ssh_asleep || []);
    const now = Date.now() / 1000;
    const hm = (ts) => fmtStamp(ts).slice(5);
    // The machines (this host, the other ssh machines) come first:
    // this panel took the place of the machine menu (2026-11-09, the user). The Windows machines are the
    // blackboard's cards below; their names open their session lists.
    boardAt = Date.now();
    box.innerHTML = `
      <div class="head"><div class="mlist flex-1"></div><button class="reload btn btn-icon btn-sm" aria-label="${escapeHtml(t("movein.check_again"))}">${linkIcHTML(linkIcon.reload, "⟳")}</button></div>`;
    const mlist = box.querySelector(".mlist");
    for (const o of [...machineSelectEl.options]) {
      // 設定 is a tab of its own now (the deployment notes), not a machine here.
      if (o.dataset.board || o.value === "auth") continue;
      // a jump: a link to that machine's chats (the deployment notes)
      mlist.appendChild(ui.jumpLink(ui.machineHref(o.value), o.textContent, { className: "mpick" }));
    }
    box.querySelector(".reload").addEventListener("click", () => renderBoard());
    if (data.error) { box.insertAdjacentHTML("beforeend", `<div class="note">${escapeHtml(data.error)}</div>`); return; }
    if (!data.available && !(data.machines || []).length) return;
    box.insertAdjacentHTML("beforeend", `
      <div class="head"><h3>${linkIcHTML(linkIcon.pickFromList, "📋")} ${escapeHtml(t("links.windows_machines_board"))}</h3></div>
      <div class="note">${linkLabelHTML(t("links.who_which_session_using_which"))}</div>
      ${data.available ? "" : `<div class="note">${t("links.host_no_place_board")}</div>`}
      ${Object.entries(data.feeds || {}).filter(([, f]) => f.stale).map(([h, f]) => `<div class="note">${t("links.nothing_host_since_time", { host: escapeHtml(h), time: hm(f.at) })}</div>`).join("")}`);
    for (const m of data.machines) {
      const rows = data.entries.filter((e) => e.machine === m)
        .sort((a, b) => (a.state === "ended") - (b.state === "ended") || (a.since || 0) - (b.since || 0));
      const live = rows.filter((e) => e.state !== "ended");
      const card = document.createElement("div");
      card.className = "machine";
      const status = !reachable.has(m) ? `<span class="off">${t("common.unreachable")}</span>`
        : asleep.has(m) ? `<span class="sleep" title="${escapeHtml(t("links.opening_or_starting_session_wakes"))}">${linkIcHTML(linkIcon.snoozed, "💤")} ${escapeHtml(t("links.asleep_free"))}</span>`
        : live.length ? `<span class="busy">${t("links.in_use_n", { n: live.length })}</span>` : `<span class="free">${t("links.free")}</span>`;
      card.innerHTML = `<div class="m-head">${reachable.has(m) && boardMachines.has(m)
        ? `<a class="name jump" href="${escapeHtml(ui.machineHref(m))}" title="${escapeHtml(t("links.machines_sessions"))}">${linkIcHTML(linkIcon.windowsDesktop, "🪟")} ${escapeHtml(m)}</a>`
        : `<span class="name">${linkIcHTML(linkIcon.windowsDesktop, "🪟")} ${escapeHtml(m)}</span>`}${status}<button class="use btn btn-sm">${linkIcHTML(linkIcon.add, "＋")} ${escapeHtml(t("common.use"))}</button></div>`;
      card.querySelector(".use").addEventListener("click", async () => {
        const what = await ui.ask(t("links.what_do_on_m_hand", { m }), "");
        if (what === null) return;
        const r = await boardPost({ op: "use", machine: m, what });
        if (r) renderBoard(r);
      });
      for (const e of rows) {
        const row = document.createElement("div");
        row.className = "entry" + (e.state === "ended" ? " ended" : "");
        let st;
        if (e.state === "ended") st = `<span class="st ended">${t("common.ended")}(${BOARD_WHY[e.ended_why] ? t(BOARD_WHY[e.ended_why]) : escapeHtml(e.ended_why || "")} ${hm(e.ended_at)})</span>`;
        else if (e.state === "asleep") st = `<span class="st asleep">${linkIcHTML(linkIcon.snoozed, "💤")} ${escapeHtml(t("links.asleep"))}</span>`;
        else if (e.state === "idle") st = `<span class="st idle">${t("links.no_activity_30_min")}(${Math.floor((now - (e.last_activity || now)) / 60)}${t("common.min")})</span>`;
        else st = `<span class="st using">${t("links.in_use")}</span>`;
        const mine = e.user === data.me && !e.host;
        const own = mine && e.session_id ? lastSessions.find((x) => x.id === e.session_id && !x.owner) : null;
        const label = e.label || (e.session_id ? e.session_id : t("links.hand_written"));
        const src = { auto: t("common.auto"), ssh: t("links.ssh_auto"), claim: e.session_id ? t("links.written_session") : t("links.hand_written_2") }[e.source] || escapeHtml(e.source || "");
        row.innerHTML = `
          <div class="body">
            <div>${st} <span class="who">${escapeHtml(e.user)}${e.host ? ` (${escapeHtml(e.host)})` : ""} · ${own ? `<a href="#${escapeHtml(e.session_id)}" class="open">${escapeHtml(label)}</a>` : escapeHtml(label)}</span></div>
            ${e.what ? `<div class="what">${escapeHtml(e.what)}</div>` : ""}
            <div class="sub">${src} · ${hm(e.since)}〜</div>
            ${e.command ? `<div class="sub cmd">${escapeHtml(e.command)}</div>` : ""}
          </div>`;
        const open = row.querySelector(".open");
        if (open) open.addEventListener("click", (ev) => { ev.preventDefault(); own.locked ? openLockedSession(own) : chatNow.open(own); });
        if (mine && e.state !== "ended") {
          const ed = document.createElement("button");
          ed.appendChild(linkIc(linkIcon.note, "📝"));   // writing what one does (not the pen of a menu, 2026-12-05)
          ed.title = t("links.edit_what_being_done");
          ed.setAttribute("aria-label", ed.title);
          ed.addEventListener("click", async () => {
            const what = await ui.ask(t("links.edit_what_being_done"), e.what || "");
            if (what === null) return;
            const r = await boardPost({ op: "note", key: e.key, what });
            if (r) renderBoard(r);
          });
          row.appendChild(ed);
          if (e.source === "claim") {
            const rel = document.createElement("button");
            rel.textContent = t("common.remove");
            rel.title = t("links.remove_entry");
            rel.addEventListener("click", async () => {
              const r = await boardPost({ op: "done", key: e.key });
              if (r) renderBoard(r);
            });
            row.appendChild(rel);
          }
        }
        card.appendChild(row);
      }
      box.appendChild(card);
    }
  }
  // Into 利用's fold (tree.js renderUsage, each time it draws): the block moves along with what was
  // drawn; it is fetched again when 30 s old, and every 30 s while it is on the page and open.
  function boardMount(container) {
    container.appendChild(boardModalEl);
    boardModalEl.hidden = false;
    if (!boardAt) boardModalEl.querySelector(".board-box").innerHTML = `<div class="note">${t("common.checking")}</div>`;
    if (Date.now() - boardAt > 30000) renderBoard();
    if (!boardTimer) boardTimer = setInterval(() => {
      if (boardModalEl.isConnected && boardModalEl.closest("details[open]")) renderBoard();
    }, 30000);
  }
  ui.boardMount = boardMount;

  function fmtStamp(ts) {
    const d = new Date(ts * 1000);
    const p = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  }

  // Everyone's Claude / Codex logins (the deployment notes): read-only, no
  // buttons. root's own row only while this user's root window is open
  // (the server decides).
  const loginsModalEl = document.getElementById("logins-modal");
  loginsModalEl.addEventListener("click", (e) => { if (e.target === loginsModalEl) loginsModalEl.hidden = true; });
  document.getElementById("login-list-btn").addEventListener("click", async () => {
    const box = loginsModalEl.querySelector(".box");
    box.innerHTML = `<h3>${linkIcHTML(linkIcon.shared, "🧑‍🤝‍🧑")} ${escapeHtml(t("common.everyones_logins"))}</h3><div class="note">${t("common.checking")}</div>`;
    loginsModalEl.hidden = false;
    let data;
    try {
      data = await api("/logins");
    } catch (e) {
      box.innerHTML = `<h3>${linkIcHTML(linkIcon.shared, "🧑‍🤝‍🧑")} ${escapeHtml(t("common.everyones_logins"))}</h3><div class="note">${escapeHtml(e.message)}</div><button class="close btn">${t("common.close")}</button>`;
      box.querySelector(".close").addEventListener("click", () => { loginsModalEl.hidden = true; });
      return;
    }
    const cell = (v) => {
      if (!v) return `<td class="off"></td>`;
      if (!v.logged_in) return `<td class="off">${t(v.unreadable ? "links.login_unreadable" : "common.not_logged_in")}</td>`;
      const who = v.email ? escapeHtml(v.email) : escapeHtml(v.method || t("common.logged_in"));
      const sub = [v.org, v.plan, v.email ? v.method : null].filter(Boolean).map(escapeHtml).join(" · ");
      return `<td>${who}${sub ? `<div class="sub">${sub}</div>` : ""}</td>`;
    };
    const rows = (data.users || []).map((u) => {
      const sc = u.scopes || {};
      return `<tr><td>${escapeHtml(u.user)}</td>${cell(sc.sandbox?.claude)}${cell(sc.host?.claude)}${cell(sc.email?.claude)}${cell(sc.sandbox?.codex)}${cell(sc.host?.codex)}</tr>`;
    }).join("") + (data.root ? `<tr><td>root</td>${cell(data.root.scopes?.root?.claude)}<td class="off"></td><td class="off"></td>${cell(data.root.scopes?.root?.codex)}<td class="off"></td></tr>` : "");
    box.innerHTML = `
      <h3>${linkIcHTML(linkIcon.shared, "🧑‍🤝‍🧑")} ${escapeHtml(t("common.everyones_logins"))}</h3>
      <div class="note">${linkLabelHTML(t("links.read_only_list_nothing_can"))}</div>
      <table>
        <tr><th>${t("common.user")}</th><th>Claude (devbox)</th><th>Claude (${t("common.host")})</th><th>Claude (mailbox)</th><th>Codex (devbox)</th><th>Codex (${t("common.host")})</th></tr>
        ${rows}
      </table>
      <button class="close btn">${t("common.close")}</button>`;
    box.querySelector(".close").addEventListener("click", () => { loginsModalEl.hidden = true; });
  });

  // Start away from the OS back gesture. Never take over text selection,
  // pane scrolling, multi-touch or a vertical scroll already in progress.
  (function () {
    let drag = null;
    function finish(commit) {
      const d = drag;
      drag = null;
      if (!d) return;
      if (commit && !ui.poppedSince(d.at) && d.sid === chatNow.id && !ui.drawer.wide()) {
        if (d.open) ui.drawer.hide(); else ui.drawer.show();
      }
      ui.drawer.drag(null);
    }
    // Capture only the tab, not the full-height edge strip or the rest of the chat.
    for (const id of ["back-btn", "drawer-close"]) {
      const control = document.getElementById(id);
      const grip = document.createElement("span");
      grip.className = "drawer-grip";
      grip.setAttribute("aria-hidden", "true");
      control.appendChild(grip);
      control.addEventListener("dragstart", e => { if (drag?.pointer != null) e.preventDefault(); });
      let suppressClick = false;
      control.addEventListener("pointerdown", e => {
        suppressClick = false;
        if (e.target !== grip || !e.isPrimary || e.button !== 0 || ui.drawer.wide() || !chatNow.id) return;
        const open = ui.drawer.visible();
        if (open !== (id === "drawer-close")) return;
        grip.setPointerCapture(e.pointerId);
        drag = { open, x: e.clientX, y: e.clientY, sid: chatNow.id, at: Date.now(), pointer: e.pointerId };
      });
      grip.addEventListener("pointermove", e => {
        if (drag?.pointer !== e.pointerId) return;
        if (Math.max(Math.abs(e.clientX - drag.x), Math.abs(e.clientY - drag.y)) >= 9) suppressClick = true;
        move(e, e);
      });
      grip.addEventListener("pointerup", e => {
        if (drag?.pointer !== e.pointerId) return;
        if (Math.abs(e.clientX - drag.x) >= 9) suppressClick = true;
        end(e);
      });
      for (const type of ["pointercancel", "lostpointercapture"]) {
        grip.addEventListener(type, e => { if (drag?.pointer === e.pointerId) finish(false); });
      }
      control.addEventListener("click", e => {
        if (!suppressClick || !e.detail) return;
        suppressClick = false;
        e.preventDefault();
        e.stopImmediatePropagation();
      }, true);
    }
    document.addEventListener("touchstart", e => {
      if (drag?.pointer != null && e.touches.length === 1) return;
      finish(false);
      if (!chatNow.id || ui.drawer.wide() || e.touches.length !== 1
          || document.body.matches(".picking,.list-arrange")
          || e.target.closest("#key-toolbar,#screen-pane,#agents-pane,#composer,input,textarea,select,pre,.drag-handle")) return;
      const open = ui.drawer.visible();
      if (!(open ? e.target.closest("#list-drawer") : viewChat.contains(e.target))) return;
      const t = e.touches[0];
      if ((t.clientX < 30 && !e.target.closest("#back-btn")) ||
          (t.clientX > innerWidth - 30 && !e.target.closest("#drawer-close"))) return;
      drag = { open, x: t.clientX, y: t.clientY, sid: chatNow.id, at: Date.now() };
    }, { passive: true });
    document.addEventListener("touchmove", e => {
      if (!drag || drag.pointer != null) return;
      if (e.touches.length !== 1) return finish(false);
      move(e.touches[0], e);
    }, { passive: false });
    function move(t, e) {
      if (ui.poppedSince(drag.at)) return finish(false);
      const dx = t.clientX - drag.x, dy = t.clientY - drag.y;
      if (!drag.moving) {
        if (Math.max(Math.abs(dx), Math.abs(dy)) < 9) return;
        if (Math.abs(dx) <= Math.abs(dy) || (drag.open ? dx > 0 : dx < 0)) return finish(false);
        drag.moving = true;
      }
      if (e.cancelable) e.preventDefault();
      ui.drawer.drag(Math.max(-innerWidth, Math.min(0, dx - (drag.open ? 0 : innerWidth))));
    }
    document.addEventListener("touchcancel", () => finish(false), { passive: true });
    document.addEventListener("touchend", e => {
      if (!drag || drag.pointer != null) return;
      const t = e.changedTouches[0];
      // A tap on the thin strip may not produce a synthetic click after a captured swipe.
      if (e.cancelable && !drag.moving && e.target.closest("#back-btn,#drawer-close") &&
          Math.max(Math.abs(t.clientX - drag.x), Math.abs(t.clientY - drag.y)) < 9) {
        e.preventDefault();
        finish(true);
      } else end(t);
    }, { passive: false });
    function end(t) {
      const dx = (t.clientX - drag.x) * (drag.open ? -1 : 1);
      finish(dx >= Math.min(80, innerWidth / 4) && (drag.moving || Math.abs(t.clientY - drag.y) < 60));
    }
  })();

  // The ⟳ reload buttons (list and chat headers) were removed on 2026-11-21
  // at the user's request (リロードのアイコンは不要).
