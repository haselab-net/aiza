// Sharing (the deployment notes): one session's share pane, and a folder's share panel.
//
// One of the page's own scripts (the deployment notes): one global scope
// with the others, loaded after page.js and before app.js. What runs here at
// load uses only this file and the earlier ones. Moved out of app.js
// 2026-11-24; the indentation is app.js's.
"use strict";

  const { ICON: shareIcon, ic: shareIc, icHTML: shareIcHTML, labelHTML: shareLabelHTML, labelNodes: shareLabelNodes, setLabel: setShareLabel } = window.aizaIcons;

  // This file's own elements of the page (only it uses them; from page.js, 2026-11-24).
  const sharePaneEl = document.getElementById("share-pane");

  // ---- sharing --------------------------------------------------------
  //
  // Owner-only panel (shareBtn itself is hidden in openSession() whenever
  // chatNow.owner is set): add/remove usernames from this session's
  // shared_with, kept in currentSharedWith and re-rendered after every
  // change rather than polled, since only this tab's own actions can change
  // it while the panel is open.

  let shareVisible = false;
  let currentSharedWith = [];
  let currentSharedRead = [];
  // "read" when the open session is someone else's shared with me read-only
  // (the deployment notes): the log only -- no composer, keys, screen or stop.
  let currentShareMode = null;
  // The open session's sharing, from its meta (null: closed) -- chat.js's
  // openSession / closeSession. Someone else's: how it is shared with me.
  function setSessionShare(meta) {
    currentShareMode = meta && meta.owner ? (meta.share_mode || "write") : null;
    currentSharedWith = meta && !meta.owner ? (meta.shared_with || []) : [];
    currentSharedRead = meta && !meta.owner ? (meta.shared_read || []) : [];
  }

  // aiza-backend sends Content-Disposition: attachment, but a same-tab
  // navigation to it is not reliable in a standalone PWA on every mobile
  // browser (some just navigate the app itself away from the chat). Fetch
  // + blob + a synthetic <a download> forces a real download regardless of
  // how the platform would otherwise have handled the response.
  async function downloadTranscript(sid = chatNow.id, owner = chatNow.owner) {
    if (!sid) return;
    // Not api(): that always calls .json() on the response, which would
    // throw on this endpoint's plain-text body.
    const res = await fetch(sessionApiUrl(sid, "/download", owner)).catch(() => null);
    if (!res || !res.ok) {
      ui.toast(t("share.download_failed") + (res ? `: ${res.status}` : ""), { error: true });
      return;
    }
    const disposition = res.headers.get("Content-Disposition") || "";
    const m = /filename="([^"]+)"/.exec(disposition);
    const filename = m ? m[1] : `aiza-${sid}.txt`;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  // Distinct from .active (which just means "panel open right now") --
  // .shared means "this session is currently shared with someone", so the
  // button still tells you that at a glance even with the panel closed.
  // Meaningless for a shared viewer's own copy of this button (they don't
  // control shared_with), so only ever set for one's own session.
  function updateShareBtnColor() {
    shareBtn.classList.toggle("shared", !chatNow.owner && currentSharedWith.length + currentSharedRead.length > 0);
  }

  // The session's ✎ menu (2026-12-06, the user): one part, drawSessionMenu(root, s, ctx), for the chat's ✎ panel (#share-pane, the
  // open session) and the list's row's pen (list.js sessionMenu, also 探す's and 番ごと's rows) --
  // only where it is put and what its archive / delete go on to differ (ctx). Picked with others
  // (選ぶ型), the list's is the 「N 件のセッション」 form of it (ctx.many).
  // ctx: { place: "chat" | "list", close(), redraw(), ticket(), shared: {with, read}, onShared(meta, still),
  //        rename(), archive(), del(), archiveOne(), many: null | {ids, actions, archive, del} }
  // The ⋯ panel (2026-11-21, the user): save and sharing, and
  // above them つながり.
  function chatMenuSession() {
    if (!chatNow.id) return null;
    const own = chatNow.owner ? null : lastSessions.find((x) => x.id === chatNow.id && !x.owner);
    return own || Object.assign({}, chatNow.meta || {}, { id: chatNow.id, preset: chatNow.preset, owner: chatNow.owner || undefined });
  }
  function chatMenuCtx() {
    return {
      place: "chat",
      close: () => setShareVisible(false),
      redraw: () => { if (shareVisible) renderSharePane(); },
      ticket: () => ui.ticket("session"),
      shared: { with: currentSharedWith, read: currentSharedRead },
      // The answer is the session's it was asked for: shown only while that
      // one is still open (the deployment notes).
      onShared: (meta, still) => {
        if (!still()) return;
        currentSharedWith = meta.shared_with || [];
        currentSharedRead = meta.shared_read || [];
        renderSharePane();
      },
      // Keep the chat on plain archive. Delete and extension actions advance (list.js), ✏️ rename (patrolRename)
      rename: () => patrolRename(),
      archive: () => patrolAct("archive"),
      del: () => patrolAct("delete"),
      archiveOne: () => patrolAct("archive", { advance: true }),
      many: null,
    };
  }
  function renderSharePane() {
    updateShareBtnColor();
    const s = chatMenuSession();
    if (!s) { sharePaneEl.innerHTML = ""; return; }
    drawSessionMenu(sharePaneEl, s, chatMenuCtx());
  }
  // 👥 話せる相手 at the top of a drawn menu, again (the tree arrived, a つながり changed)
  function putTies(root, s, ctx) {
    const old = root.querySelector(".share-ties");
    const me = s.owner ? null : lastSessions.find((x) => x.id === s.id && !x.owner);
    const box = !s.owner && !me ? null : tiesBox(me, s, ctx);
    if (!box) { if (old) old.remove(); return; }
    if (!old) root.appendChild(box);   // the menu's last (2026-12-18, the user)
    else if (!old.isEqualNode(box)) old.replaceWith(box);
  }

  // 👥 話せる相手 (aiza-ties-1206, 2026-12-06, the user): 🔗 連携・🤝 協力・⤵ 下 as one list,
  // a row per session with its role, the stronger one when two meet -- the
  // backend's ties_of and `talkto --list` read the same records by the same
  // rules (TIE_RANK). Below it 🌳 担当 (the branch it holds, its 🕘 history:
  // a 依頼の枝 is not a つながり). Someone else's session shared with me: only what is mine.
  const TIE_RANK = { helper: 0, lead: 0, child: 1, parent: 1, peer: 2, cohelper: 3 };
  function pageTies(sid, whose, me) {
    const self = ui.trees.me();
    const rows = new Map();
    const put = (id, owner, role, expires, more) => {
      if (!id || (id === sid && (owner || self) === (whose || self))) return;
      // a 🔗 連携 is a row of its own beside a 🐝 / 🧭 / ⤵ ⤴ one (2026-12-10: ✂ takes off its row's alone)
      const key = `${owner || self}/${id}/${role === "peer" ? "peer" : "team"}`;
      const o = rows.get(key);
      if (!o || TIE_RANK[role] < TIE_RANK[o.role]) rows.set(key, Object.assign({ session: id, owner: owner || self, role, expires_ts: expires == null ? null : expires }, more));
    };
    // A link's member carries its name, mark and state (one not in the list: another kind's)
    if (me && me.link) for (const m of me.link.members || []) put(m.id, self, "peer", m.expires_ts !== undefined ? m.expires_ts : me.link.expires_ts, { label: m.label, icon: m.origin_icon, stopped: m.stopped, preset: m.preset, tmux_location: m.tmux_location });
    const at = (x) => x && x.session === sid && x.owner === (whose || self);
    for (const tm of ui.trees.teams()) {
      const lead = tm.lead || {}, hs = tm.helpers || [];
      if (at(lead)) { for (const h of hs) put(h.session, h.owner, h.spawn ? "child" : "helper"); continue; }
      const mine = hs.find(at);
      if (!mine) continue;
      put(lead.session, lead.owner, mine.spawn ? "parent" : "lead");
      if (!mine.spawn) for (const h of hs) if (!h.spawn) put(h.session, h.owner, "cohelper");
    }
    // 🔗 連携 with another person's co-worked session (the deployment notes): its owner's, named by the backend
    if (me && !whose && me.xlinks) for (const x of me.xlinks) put(x.session, x.owner, "peer", x.expires_ts, { label: x.label, xlink: true });
    // with a chat on one's own PC at home, as allowed there (the deployment notes): the backend gives the ID alone
    if (me && !whose && me.home_ties) for (const id of me.home_ties) put(id, self, "peer", null, { home: true });
    // ... and in another person's chat, the sessions of mine in a 連携 with it (2026-12-10, the user)
    if (whose) for (const k of lastSessions) if (!k.owner && k.xlinks) for (const x of k.xlinks)
      if (x.owner === whose && x.session === sid) put(k.id, self, "peer", x.expires_ts, { xlink: true, mine: true });
    // an archived parent or child is no つながり, as the backend's ties_of (2026-12-10, the aiza 担当:
    // 「🗄 ⤵ 子」 stayed under 接続; the deployment notes: アーカイブすると外れる)
    const live = (id) => { const k = lastSessions.find((x) => !x.owner && x.id === id); return !(k && k.archived); };
    if (me && me.spawned_by && me.spawned_by.id && live(me.spawned_by.id)) put(me.spawned_by.id, self, "parent");
    if (me) for (const k of lastSessions) if (!k.owner && !k.archived && k.spawned_by && k.spawned_by.id === sid) put(k.id, self, "child");
    const out = [...rows.values()].filter((r) => !whose || r.owner === self);
    return out.sort((a, b) => TIE_RANK[a.role] - TIE_RANK[b.role]);
  }
  ui.chatTiesOf = pageTies;
  const tieWord = (role) => ({ peer: t("share.tie_peer"), helper: t("share.tie_helper"), lead: t("share.tie_lead"),
    cohelper: t("share.tie_cohelper"), child: t("share.tie_child"), parent: t("share.tie_parent") })[role];   // for the tests' and the list's own use
  // An element's name in a drawn menu: its id in the chat's panel only (one of each on the page), data-act in both
  const actAttr = (ctx, name) => ` data-act="${name}"${ctx.place === "chat" ? ` id="${name}"` : ""}`;
  const actName = (ctx, el, name) => { el.dataset.act = name; if (ctx.place === "chat") el.id = name; return el; };
  function tiesBox(me, s, ctx) {
    const sid = s.id, whose = s.owner || null;
    const self = ui.trees.me();
    const mineOnly = !!whose;
    const box = document.createElement("div");
    box.className = "share-save share-links share-ties";
    actName(ctx, box, "share-ties");
    let into = box;     // where head() and mk() put what they make (the 👥 list while it is drawn)
    const head = (text, cls) => {
      const h = document.createElement("div");
      h.className = "share-links-head" + (cls ? " " + cls : "");
      setShareLabel(h, text);
      into.appendChild(h);
      return h;
    };
    const mk = (text, title, onclick) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = text;
      if (title) b.title = title;
      if (onclick) b.addEventListener("click", onclick); else b.disabled = true;
      into.appendChild(b);
      return b;
    };
    // A session: one's own (no owner in the list), else one shared with me.
    const own = (owner) => !owner || owner === self;
    const sOf = (id, owner) => lastSessions.find((x) => x.id === id && (own(owner) ? !x.owner : x.owner === owner));
    const open = (id, owner) => async () => {
      const still = ui.ticket();
      const all = sOf(id, owner) ? lastSessions : await refreshSessions();
      if (!still()) return;
      const meta = (all || []).find((x) => x.id === id && (own(owner) ? !x.owner : x.owner === owner));
      if (!meta) { ui.toast(t("common.cannot_see_session_no_longer"), { error: true }); return; }
      ctx.close();
      // a jump (the deployment notes): stacked over this chat, Back returns to it
      ui.go(`${ui.tabs.path()}${location.search}#${encodeURIComponent(id)}`, { show: () => chatNow.open(meta) });
    };

    // The branch it holds as a link on top; under it [▸ 担当した枝 N] and, at the right, [▸ 連携セッション N ＋]
    // (2026-12-06, the user). 連携 (was 👥 話せる相手, the user) folded at first (the user) -- ▸ or the words open the list, ＋ adds without opening; 担当した枝 opens the
    // same way. Open or closed is kept on this device, each.
    const ties = pageTies(sid, whose, me);
    if (ui.trees.ensureHeld) ui.trees.ensureHeld();      // the past ones come after (the list brings only who holds now)
    const p = ui.trees.places(sid, whose || self);
    const lead = p.lead && (!mineOnly || p.lead.owner === self) ? p.lead : null;
    const held = mineOnly ? [] : p.held;
    const helping = ties.some((x) => x.role === "lead") ? p.helping.filter((n) => !mineOnly || n.owner === self) : [];
    const top = document.createElement("div");
    top.className = "ties-top";
    box.appendChild(top);
    const list = document.createElement("div");
    list.className = "ties-list";
    // one open at a time (2026-12-06, the user): opening one
    // closes the other, and this device keeps that
    const folds = [];
    const folder = (key, words, body) => {
      const f = { opened: false };
      try { f.opened = localStorage.getItem(key) === "1"; } catch (e) { /* no storage: closed */ }
      if (folds.some((o) => o.opened)) f.opened = false;
      const tog = document.createElement("button");
      tog.type = "button";
      tog.className = "ties-head ties-toggle";
      f.set = (on) => {
        f.opened = on;
        try { localStorage.setItem(key, on ? "1" : "0"); } catch (e) { /* kept for this time only */ }
        f.show();
      };
      f.show = () => {
        tog.replaceChildren(shareIc(f.opened ? shareIcon.foldOpen : shareIcon.foldClosed, f.opened ? "▾" : "▸"), " ", words);
        tog.setAttribute("aria-expanded", String(f.opened));
        body.hidden = !f.opened;
      };
      tog.addEventListener("click", () => {
        if (!f.opened) for (const o of folds) if (o !== f && o.opened) o.set(false);
        f.set(!f.opened);
        if (f.opened && key === TIES_OPEN_KEY && ctx.place === "chat") refreshChatTies();
      });
      f.show();
      folds.push(f);
      return tog;
    };
    const grp = document.createElement("span");
    grp.className = "ties-grp";
    top.appendChild(grp);
    const atHome = !!me && sessionKind(me).atHome;      // one's own PC (the deployment notes): only what is allowed one by one (addHomeTie)
    grp.appendChild(folder(TIES_OPEN_KEY, t("share.ties_people", { n: ties.length }), list));
    // ＋ 接続 in another person's co-worked devbox chat, too: a 🔗 連携 with a devbox chat of mine (the deployment notes)
    const theirs = !me && whose ? lastSessions.find((x) => x.id === sid && x.owner === whose) : null;
    const xlinkable = !!theirs && xlinkOk(theirs);
    if ((me && (!atHome || homeTieOk(me))) || xlinkable) {
      const add = document.createElement("button");
      add.type = "button";
      actName(ctx, add, "ties-add-btn");
      add.className = "ties-add";
      add.append(shareIc(shareIcon.add, "＋"), " ", t("share.add_tie"));
      add.title = t(atHome ? "share.home_tie_tip" : "share.add_tie_tip");
      add.setAttribute("aria-label", t("share.add_tie"));
      add.addEventListener("click", () => (atHome ? addHomeTie(me, ties, ctx) : me ? addTie(me, ties, ctx) : addXlinkTo(theirs, ties, ctx)));
      grp.appendChild(add);
    } else if (atHome && !me.chat && !me.archived && !me.stopped) {
      const why = document.createElement("span");
      why.className = "tie-none";
      why.textContent = t("share.home_tie_screen");
      grp.appendChild(why);
    }
    let heldBox = null;
    if (held.length) {
      heldBox = document.createElement("div");
      heldBox.className = "tree-held-list";
      ui.trees.heldList(heldBox, sid, whose || self);
      heldBox.querySelectorAll("button, a.jump").forEach((x) => x.addEventListener("click", () => ctx.close()));
      const hb = folder(HELD_OPEN_KEY, t("tree.held_branches", { n: held.length }), heldBox);
      hb.classList.add("held-toggle");
      actName(ctx, hb, "tree-held-btn");
      top.appendChild(hb);
    }
    // the branch it holds (and a helper's 担当's it works in): a link to it in the tree, not a button
    const branchLink = (n) => {
      const a = ui.jumpLink(ui.treeHref(n.id), n.title, { className: "tie-branch", title: n.title, before: () => ctx.close() });
      a.prepend(shareIc(shareIcon.workTree, "🌳"), " ");
      top.appendChild(a);
      return a;
    };
    if (lead) actName(ctx, branchLink(lead), "tree-jump-btn");
    for (const n of helping) branchLink(n);
    // its folder at the right of the branch (2026-12-09, the user): a jump (the deployment notes)
    const fid = me && !me.owner ? folderOfSession(me) : null;
    if (fid && folderById(fid)) {
      const fpath = folderAncestors(fid).reverse().map((x) => folderById(x)?.name || "").filter(Boolean).join(" / ");
      const a = ui.jumpLink(ui.folderHref(fid), folderById(fid).name,
        { className: "tie-branch tie-folder", title: fpath, before: () => ctx.close() });
      a.prepend(shareIc(shareIcon.folder, "📁"), " ");
      top.appendChild(actName(ctx, a, "folder-jump-btn"));
    }
    // the branch on top, under it 担当した枝 and, at the right, 連携セッション ＋ (2026-12-06, the user)
    const branches = document.createElement("div");
    branches.className = "tie-branches";
    branches.append(...top.querySelectorAll(":scope > .tie-branch"));
    const heldTog = top.querySelector(":scope > .held-toggle");
    top.replaceChildren(...(branches.children.length ? [branches] : []), ...(heldTog ? [heldTog] : []), grp);
    box.appendChild(list);
    if (heldBox) box.appendChild(heldBox);
    into = list;
    for (const tie of ties) {
      const s2 = sOf(tie.session, tie.owner);
      const label = (tie.xlink && tie.label) || (s2 && s2.label) || tie.label || (own(tie.owner) ? tie.session : t("share.ties_others", { owner: tie.owner }));
      // its place mark at the head, as the list's (typeIcon: 🛠️ 🏠 🔒 📫 💻, a marked group's own); no ↔, no ●/○
      // (2026-12-10, the user). Another person's co-worked session (the deployment notes) is in their devbox.
      const kindOf = s2 || (tie.preset !== undefined ? { preset: tie.preset, tmux_location: tie.tmux_location, origin_icon: tie.icon } : null);
      const icon = kindOf ? typeIcon(kindOf).trim() : tie.xlink ? PLACE_ICON.dev : (tie.icon || "");
      const left = tie.home ? ([s2, me].some((x) => x && sessionKind(x).place === "root") ? " " + t("share.home_tie_when") : "") : tie.role === "peer" ? " " + (tie.expires_ts == null ? t("common.no_time_limit") : linkRemaining(tie.expires_ts)) : "";
      const line = document.createElement("div");
      line.className = "tie-line";
      into.appendChild(line);
      // a session one can open: a link to it (a jump, the deployment notes); else words only
      const b = s2 || own(tie.owner)
        ? ui.rowLink(ui.jumpLink(ui.sessionHref({ id: tie.session }), label, { className: "tie-row", title: s2 ? t("share.open_session") : "" }))
        : mk(label, "", null);
      if (icon) b.prepend(shareLabelNodes(icon + " "));
      if (s2 && s2.archived) b.append(" ", shareIc(shareIcon.archive, "🗄"));
      const roleWord = tieWord(tie.role);
      if (tie.role === "parent" || tie.role === "child") {
        const mark = roleWord.slice(0, roleWord.indexOf(" "));
        b.append(" ", shareIc(shareIcon[tie.role], mark), roleWord.slice(mark.length), left);
      } else {
        b.append(" ", shareLabelNodes(roleWord), left);
      }
      if (s2 || own(tie.owner)) b.addEventListener("click", (e) => { if (e.defaultPrevented) open(tie.session, tie.owner)(); });
      b.classList.add("tie-row");
      b.dataset.role = tie.role;
      line.appendChild(b);
      // The row's pen (段2): ✂ 外す, and ⏱ 期限を延ばす for a 対等 -- what this user may undo
      const acts = mineOnly ? (tie.xlink && tie.mine ? tieActs(Object.assign({}, tie, { owner: whose, session: sid }), tie.session, label, ctx) : []) : tieActs(tie, sid, label, ctx);
      if (acts.length === 1) {
        // ✂ alone (2026-12-06, the user): no pen to open
        const [text, fn] = acts[0];
        const cut = document.createElement("button");
        cut.type = "button";
        cut.className = "tie-cut";
        cut.appendChild(shareIc(shareIcon.cut, "✂"));
        cut.title = text;
        cut.setAttribute("aria-label", text);
        cut.addEventListener("click", fn);
        line.appendChild(cut);
      } else if (acts.length) {
        const pen = document.createElement("button");
        pen.type = "button";
        pen.className = "tie-pen pen";
        pen.innerHTML = ui.menuSvg;
        pen.title = t("share.tie_pen");
        pen.setAttribute("aria-label", t("share.tie_pen"));
        pen.setAttribute("aria-expanded", "false");
        pen.addEventListener("click", () => {
          const was = line.nextElementSibling && line.nextElementSibling.classList.contains("tie-acts") ? line.nextElementSibling : null;
          box.querySelectorAll(".tie-acts").forEach((x) => x.remove());
          box.querySelectorAll(".tie-pen").forEach((x) => x.setAttribute("aria-expanded", "false"));
          if (was) return;
          pen.setAttribute("aria-expanded", "true");
          const row = document.createElement("div");
          row.className = "tie-acts";
          for (const [text, fn] of acts) {
            const x = document.createElement("button");
            x.type = "button";
            setShareLabel(x, text);
            x.addEventListener("click", fn);
            row.appendChild(x);
          }
          line.after(row);
        });
        line.appendChild(pen);
      }
    }
    if (!ties.length && (!atHome || homeTieOk(me))) head(t("share.ties_none_yet"), "ties-none");
    into = box;

    // ＋ 接続 (段2, on the 👥 line since 2026-12-06): a session of one's own, then 🔗 連携 (for
    // how long) or 🤝 協力 (this one its 担当), or a new 🤝 協力セッション. A ⤵ 下 is made by the AI only
    // (aiza-spawn); the tree's drag and aiza-tree helper make a 協力 too.
    if (mineOnly && !ties.length && !lead && !xlinkable) return null;   // shared with me, nothing of mine (nor a 連携 to make): nothing
    return box;
  }
  const JSONH = { "Content-Type": "application/json" };
  const TIES_OPEN_KEY = "aiza.ties_open";
  const HELD_OPEN_KEY = "aiza.held_open";
  const tiesChanged = async (ctx) => {
    await refreshSessions();
    if (typeof loadTree === "function") await loadTree();
    ctx.redraw();
  };
  const DURATIONS = () => [[30, t("links.d_30m")], [60, t("links.d_1h")], [180, t("links.d_3h")], [480, t("links.d_8h")],
    [1440, t("links.d_24h")], [0, t("links.d_never")]].map(([value, label]) => ({ value: String(value), label }));
  const tieTime = (m) => (m === "0" ? { forever: true } : { duration_minutes: Number(m) || 180 });
  // What the row's pen offers: [words, what it does]
  function tieActs(tie, sid, label, ctx) {
    const out = [];
    const off = (body) => async () => {
      if (!(await ui.confirm(t("share.tie_remove_confirm", { s: label }), { danger: true }))) return;
      try { await api(body.path, { method: "POST", headers: JSONH, body: JSON.stringify(body.json) }); }
      catch (e) { ui.toast(e.message, { error: true }); return; }
      await tiesChanged(ctx);
    };
    // another person's session (the deployment notes): ✂ alone, either side
    if (tie.xlink) return [["✂ " + t("share.tie_remove"), off({ path: "/sessions/xlink-drop", json: { session: sid, owner: tie.owner, peer: tie.session } })]];
    // with a chat on one's own PC at home (the deployment notes): ✂ alone, either side, no unlock
    if (tie.home) {
      const atHome = (x) => { const k = lastSessions.find((y) => !y.owner && y.id === x); return !!k && sessionKind(k).atHome; };
      const [home, peer] = atHome(sid) ? [sid, tie.session] : [tie.session, sid];
      return [["✂ " + t("share.tie_remove"), off({ path: "/home-pc/untie", json: { home, peer } })]];
    }
    // ✂ 外す: the つながり this row shows, through ties_drop (段3)
    const drop = off({ path: "/sessions/ties-drop", json: { a: sid, b: tie.session, role: tie.role } });
    if (tie.role === "peer") {
      out.push(["✂ " + t("share.tie_remove"), drop]);
      if (tie.expires_ts != null) out.push(["⏱ " + t("share.tie_extend"), async () => {
        const ans = await ui.ask({ title: t("share.tie_extend"), fields: [{ name: "m", type: "choice", label: t("links.unlink_after"), value: "180", options: DURATIONS() }], ok: t("share.tie_extend") });
        if (!ans) return;
        try { await api("/sessions/link-extend", { method: "POST", headers: JSONH, body: JSON.stringify(Object.assign({ session_id: sid, peer: tie.session }, tieTime(ans.m))) }); }
        catch (e) { ui.toast(e.message, { error: true }); return; }
        await tiesChanged(ctx);
      }]);
    }
    if (tie.role === "helper" || tie.role === "lead") out.push(["✂ " + t("share.tie_remove"), drop]);
    return out;
  }
  // ＋ 接続 (2026-12-06, the user): two ways,
  // 📋 the other picked in the list, or 🤝 a new 協力セッション; the role (and a 🔗's time) asked once
  // the other is known, so no choice that cannot be.
  // A session in its owner's devbox that a 🔗 連携 can take (the deployment notes; the backends decide again)
  const inBox = (x) => (x.tmux_location || "container") === "container";
  const xlinkOk = (x) => inBox(x) && !x.archived && !["agent", "ask"].includes(x.preset) && (!x.owner || x.share_mode === "write");
  // To the list to pick in, from the chat's ≡ or a row's: on a wide screen the list is beside the chat, which stays
  // (2026-12-25, the user), its column opened if folded; on a narrow one the chat
  // steps back. -> what goes back to where it began
  function toPickFrom(ctx, s) {
    ctx.close();
    if (ctx.place !== "chat") return () => {};
    let folded = false;
    if (ui.drawer.wide()) {
      folded = !ui.drawer.visible();
      if (folded) ui.drawer.show();
      const { tab, view } = ui.get();
      if (tab !== "work" || !["tree", "ball"].includes(view)) ui.tabs.show("work", "tree");   // 設定, 会議 …: the list's rows are not there
    } else if (chatNow.id === s.id) chatNow.close();
    return () => {
      if (chatNow.id !== s.id) chatNow.open(lastSessions.find((y) => y.id === s.id && (y.owner || "") === (s.owner || "")) || s);
      else if (folded && ui.drawer.wide()) ui.drawer.hide();
    };
  }
  // Why x can be tied to `me` in no way, in words for a tap on its row ("": it may be)
  function whyNever(x, me, ties) {
    if (x.id === me.id && (x.owner || "") === (me.owner || "")) return t("share.why_itself");
    const self = ui.trees.me();
    const tie = ties.find((y) => y.session === x.id && (y.owner || self) === (x.owner || self));
    if (tie) return t("share.why_tied", { role: tieWord(tie.role) });
    if (x.archived) return t("share.why_archived");
    return "";
  }
  // ＋ 接続 from another person's co-worked chat (2026-12-10, the user):
  // a devbox chat of mine picked in the list, then the time; both sides show it
  async function addXlinkTo(theirs, ties, ctx) {
    const why = (x) => whyNever(x, theirs, ties) || (x.owner ? t("share.why_not_mine") : xlinkOk(x) ? "" : t("share.why_devbox_only"));
    if (!lastSessions.some((x) => !why(x))) { ui.toast(t("share.add_tie_no_one")); return; }
    const back = toPickFrom(ctx, theirs);
    ui.names.chooseOne({
      what: t("ui.pick_sessions"),
      text: t("share.add_tie_pick", { s: theirs.label || theirs.id }),
      why,
      cancel: back,
      done: async (x) => {
        back();
        const m = await ui.ask({ title: t("share.tie_peer"), fields: [{ name: "m", type: "choice", label: t("links.unlink_after"), value: "180", options: DURATIONS() }],
                                 ok: t("share.add_tie_connect") });
        if (!m) return;
        try { await api("/sessions/xlink", { method: "POST", headers: JSONH, body: JSON.stringify(Object.assign({ a: x.id, owner: theirs.owner, b: theirs.id }, tieTime(m.m))) }); }
        catch (e) { ui.toast(e.message, { error: true }); return; }
        ui.toast(t("share.add_tie_done", { s: x.label || x.id }));
        await refreshSessions();
      },
    });
  }
  // 🔗 between a chat on one's own PC at home and one of one's own here (the deployment notes): allowed once, from
  // either side, with the passkey window open and what it can bring read first. The backend decides again.
  const homeTieOk = (x) => !x.archived && !x.stopped && sessionKind(x).atHome && x.chat && !x.home_ties;     // one to one, with no screen
  const homePeerOk = (x) => !x.owner && !x.archived && !x.stopped && !["agent", "ask", "claude"].includes(x.preset)
    && ["dev", "host", "root"].includes(sessionKind(x).place);
  // Why these two cannot be ("": they may)
  const homeTieWhy = (home, peer) => !homePeerOk(peer) ? t("share.why_home_peer")
    : home.home_ties || peer.home_ties ? t("share.why_home_taken")
    : !home.chat ? t("share.home_tie_screen")
    : homeTieOk(home) ? "" : t("share.why_home_stopped");
  async function addHomeTie(me, ties, ctx) {
    const why = (x) => whyNever(x, me, ties) || homeTieWhy(me, x);
    if (!lastSessions.some((x) => !why(x))) { ui.toast(t("share.add_tie_no_one")); return; }
    const back = toPickFrom(ctx, me);
    ui.names.chooseOne({
      what: t("ui.pick_sessions"),
      text: t("share.add_tie_pick", { s: me.label || me.id }),
      why,
      cancel: back,
      done: async (x) => { back(); await allowHomeTie(me, x, x); },
    });
  }
  // The warning, then the permission; `picked`: the one of the two chosen in the list
  async function allowHomeTie(home, peer, picked) {
    const place = sessionKind(peer).place;
    const more = place === "dev" ? t("share.home_tie_dev") : place === "root" ? t("share.home_tie_root") : "";
    if (!(await ui.confirm(t("share.home_tie_confirm", { home: home.label || home.id, s: peer.label || peer.id, more: more && more + "\n" }),
                           { ok: t("share.home_tie_allow") }))) return;
    try {
      // the notice just read says: it may run without asking, also in a mode switched to later (loose); no
      // card is shown for the texts its AI sends (no_card)
      const ok = await withUnlockRetry(() => api("/home-pc/tie", { method: "POST", headers: JSONH, body: JSON.stringify({ home: home.id, peer: peer.id, understood: true, loose: true, no_card: true }) }));
      if (!ok) return;
    } catch (e) { if (!e.unlockFailed) ui.toast(e.message, { error: true }); return; }
    ui.toast(t("share.add_tie_done", { s: picked.label || picked.id }));
    await refreshSessions();
  }
  async function addTie(me, ties, ctx) {
    // an unnamed 💬 聞く one: named into the list first (ask.js), then tied
    if (me.preset === "ask") {
      ctx.close();
      me = await ui.namedFirst(me);
      if (!me) return;
    }
    // one's own; or a session shared with me to co-work, in its owner's devbox (the deployment notes), from a devbox session of mine
    const why = (x) => whyNever(x, me, ties) || (x.owner ? (xlinkOk(me) && xlinkOk(x) ? "" : t("share.why_others"))
      : sessionKind(x).atHome ? homeTieWhy(x, me) : x.preset === "ask" ? t("share.why_unnamed") : "");
    const canAny = lastSessions.some((x) => !why(x));
    const canMake = ui.helper && ui.helper.canMake(me);
    if (!canAny && !canMake) { ui.toast(t("share.add_tie_no_one")); return; }
    if (canMake) {
      const ans = await ui.ask({
        title: t("share.add_tie"), text: t("share.add_tie_text"), fields: [],
        ok: "📋 " + t("share.add_tie_from_list"),
        more: [{ label: "🐝 " + t("list.make_helper"), act: "new" }],
      });
      if (!ans) return;
      if (ans._act === "new") { ctx.close(); ui.helper.start(me); return; }
      if (!canAny) { ui.toast(t("share.add_tie_no_one")); return; }
    }
    // back to the chat it began in, chosen or not (2026-12-06, the user)
    const back = toPickFrom(ctx, me);
    ui.names.chooseOne({
      what: t("ui.pick_sessions"),
      text: t("share.add_tie_pick", { s: me.label || me.id }),
      why,
      cancel: back,
      done: async (x) => {
        back();
        const name = x.label || x.id;
        if (x.owner) {
          // another person's: a 🔗 連携 only, for its time (the deployment notes)
          const m = await ui.ask({ title: t("share.tie_peer"), fields: [{ name: "m", type: "choice", label: t("links.unlink_after"), value: "180", options: DURATIONS() }],
                                   ok: t("share.add_tie_connect") });
          if (!m) return;
          try { await api("/sessions/xlink", { method: "POST", headers: JSONH, body: JSON.stringify(Object.assign({ a: me.id, owner: x.owner, b: x.id }, tieTime(m.m))) }); }
          catch (e) { ui.toast(e.message, { error: true }); return; }
          ui.toast(t("share.add_tie_done", { s: name }));
          await refreshSessions();
          return;
        }
        if (sessionKind(x).atHome) { await allowHomeTie(x, me, x); return; }     // that alone, no 協力 nor time
        const how = await ui.ask({ title: t("share.add_tie_how", { s: name }), fields: [],
                                   ok: t("share.tie_peer"), more: [{ label: t("share.add_tie_helper"), act: "helper" }] });
        if (!how) return;
        const role = how._act === "helper" ? "helper" : "peer";
        let time = {};
        if (role === "peer") {
          const m = await ui.ask({ title: t("share.tie_peer"), fields: [{ name: "m", type: "choice", label: t("links.unlink_after"), value: "180", options: DURATIONS() }],
                                   ok: t("share.add_tie_connect") });
          if (!m) return;
          time = tieTime(m.m);
        }
        // a 担当 becomes a helper only once it lets its items go (tree.js, asked there)
        const free = role === "helper" ? await ui.trees.freeToHelp([x.id], me.id) : null;
        if (role === "helper" && !free) return;
        // through ties_set alone (段3): 🔗 連携 for its time, or 🤝 協力 (that one helps this one)
        try { await api("/sessions/ties", { method: "POST", headers: JSONH, body: JSON.stringify(Object.assign({ a: me.id, b: x.id, role }, time)) }); }
        catch (e) {
          const back = free && free.released(x.id) && await free.restore(x.id);
          ui.toast(back ? `${e.message} ${t("tree.lead_restored")}` : e.message, { error: true });
          await refreshSessions();
          return;
        }
        ui.toast(t("share.add_tie_done", { s: name }));
        await refreshSessions();
        if (typeof loadTree === "function") loadTree();
      },
    });
  }
  // The tree arrives after the ⋯ opened (tree.js updateChatTreeBtn): つながり again, open as it was.
  ui.chatMenuRedraw = () => { if (shareVisible && chatNow.id) renderSharePane(); };
  ui.chatTies = () => {
    if (!shareVisible || !chatNow.id) return;
    putTies(sharePaneEl, chatMenuSession(), chatMenuCtx());
  };

  const weekdayNames = () => [t("weekly.mon"), t("weekly.tue"), t("weekly.wed"), t("weekly.thu"), t("weekly.fri"), t("weekly.sat"), t("weekly.sun")];

  async function weeklyDialog(s) {
    const dialog = ui.dialog(t("weekly.title"));
    const box = dialog.body;
    const help = document.createElement("p");
    help.textContent = t("weekly.help");
    box.append(help);
    const form = document.createElement("form");
    const weekday = document.createElement("select");
    weekdayNames().forEach((name, i) => {
      const option = document.createElement("option"); option.value = String(i); option.textContent = name; weekday.append(option);
    });
    const time = document.createElement("input"); time.type = "time"; time.value = "09:00"; time.required = true;
    const zone = document.createElement("input"); zone.value = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"; zone.required = true;
    for (const [title, input] of [[t("weekly.weekday"), weekday], [t("weekly.time"), time], [t("weekly.zone"), zone]]) {
      const label = document.createElement("label"); label.textContent = title; label.append(input); form.append(label);
    }
    const add = document.createElement("button"); add.type = "submit"; add.textContent = t("notice.register_replace"); form.append(add);
    box.append(form);
    const status = document.createElement("p"); status.setAttribute("role", "status"); box.append(status);
    const rows = document.createElement("div"); box.append(rows);
    const post = (body) => api(`/sessions/${encodeURIComponent(s.id)}/weekly`, { method: "POST", headers: JSONH, body: JSON.stringify(body) });
    const draw = (data) => {
      rows.replaceChildren();
      for (const r of data.registrations.filter((r) => r.source === "weekly")) {
        const row = document.createElement("p");
        row.textContent = `${weekdayNames()[r.spec.weekday]} ${r.spec.time} (${r.spec.timezone}) — ${r.active ? t("weekly.next", { at: new Date(r.next * 1000).toLocaleString() }) : t("notice.revoked")} `;
        if (r.active) {
          const cancel = document.createElement("button"); cancel.textContent = t("notice.revoke");
          cancel.onclick = async () => { cancel.disabled = true; try { draw(await post({ action: "revoke", id: r.id })); status.textContent = t("weekly.revoke_done"); } catch (e) { status.textContent = e.message; cancel.disabled = false; } };
          row.append(cancel);
        }
        rows.append(row);
      }
      for (const q of data.receipts) {
        const row = document.createElement("p");
        row.textContent = `${new Date(q.created * 1000).toLocaleString()} — ${{ accepted: t("weekly.accepted"), sent: t("weekly.sent"), unconfirmed: t("weekly.unconfirmed"), rejected: t("weekly.rejected") }[q.status] || q.status}`;
        rows.append(row);
      }
    };
    form.onsubmit = async (e) => {
      e.preventDefault(); add.disabled = true;
      try { draw(await post({ action: "register", weekday: Number(weekday.value), time: time.value, timezone: zone.value })); status.textContent = t("weekly.registered"); }
      catch (e) { status.textContent = e.message; }
      finally { add.disabled = false; }
    };
    try { draw(await post({ action: "list" })); } catch (e) { status.textContent = e.message; }
  }

  async function externalNoticeDialog(s, kind) {
    const bridge = kind === "bridge";
    const dialog = ui.dialog(bridge ? t("notice.bridge") : t("notice.events"));
    dialog.el.dataset.noticeKind = kind;
    const box = dialog.body;
    const paragraph = (text, parent = box) => { const p = document.createElement("p"); p.className = "pop-text"; p.textContent = text; parent.append(p); return p; };
    paragraph(bridge
      ? t("notice.bridge_help")
      : t("notice.events_help"));
    paragraph(t("notice.scope"));
    const status = paragraph(t("notice.checking")); status.setAttribute("role", "status");
    const rows = document.createElement("div"); rows.dataset.noticeRows = ""; box.append(rows);
    const refresh = document.createElement("button"); refresh.type = "button"; refresh.className = "pop-cancel"; refresh.textContent = t("notice.check");
    const refreshActions = document.createElement("div"); refreshActions.className = "pop-actions"; refreshActions.append(refresh); box.append(refreshActions);
    const form = document.createElement("form"); form.autocomplete = "off";
    const fields = document.createElement("fieldset"); fields.disabled = true;
    const legend = document.createElement("legend"); legend.textContent = t("notice.new"); fields.append(legend);
    const inputs = {};
    const field = (key, label, options = {}) => {
      const row = document.createElement("p"); row.className = "pop-text"; const wrap = document.createElement("label"); wrap.textContent = label;
      const input = document.createElement(options.choices ? "select" : options.lines ? "textarea" : "input");
      input.dataset.noticeField = key; input.required = true; input.autocomplete = "off";
      input.spellcheck = false; input.style.width = "100%";
      if (options.choices) for (const [value, text] of options.choices) { const option = document.createElement("option"); option.value = value; option.textContent = text; input.append(option); }
      else { input.maxLength = options.max || (bridge ? 128 : 256); if (options.lines) input.rows = options.lines; else input.type = options.type || "text"; }
      if (options.placeholder) input.placeholder = options.placeholder;
      wrap.append(document.createElement("br"), input); row.append(wrap); fields.append(row); inputs[key] = input; return input;
    };
    field("service", t("notice.service"), bridge ? { choices: [["slack", "Slack"], ["discord", "Discord"]] } : { placeholder: t("notice.service_ph") });
    field("organization", bridge ? t("notice.workspace_id") : t("notice.org_id"));
    field("installation", bridge ? "Slack App / Discord Bot application ID" : t("notice.install_id"));
    if (bridge) {
      field("channel", t("notice.channel_id"));
      field("thread", t("notice.thread_id"));
      field("sender", t("notice.sender_id"));
      field("work_scope", t("notice.work_scope_label"), { lines: 3, max: 2000 });
    } else {
      field("repository", t("notice.repo_id"));
      field("allowed", t("notice.allowed_label"), { lines: 3, max: 33000, placeholder: "ci,completed" });
    }
    const secret = field("secret", bridge ? t("notice.secret_bridge") : t("notice.secret_events"), { type: "password", max: 256 });
    secret.setAttribute("data-1p-ignore", "true"); secret.setAttribute("data-lpignore", "true");
    paragraph(t("notice.secret_note"), fields);
    let consent = null;
    if (bridge) {
      const label = document.createElement("label"); consent = document.createElement("input"); consent.type = "checkbox"; consent.required = true; consent.dataset.noticeConsent = "";
      label.append(consent, document.createTextNode(t("notice.consent")));
      fields.append(label);
      for (const [key, input] of Object.entries(inputs)) if (key !== "secret") {
        input.addEventListener("input", () => { consent.checked = false; });
        input.addEventListener("change", () => { consent.checked = false; });
      }
    }
    const submit = document.createElement("button"); submit.type = "submit"; submit.className = "pop-ok"; submit.textContent = t("notice.register_replace");
    const submitActions = document.createElement("div"); submitActions.className = "pop-actions"; submitActions.append(submit); fields.append(submitActions);
    form.append(fields); box.append(form);
    const clearSecret = () => { secret.value = ""; };
    const clearOnHide = () => { clearSecret(); if (consent) consent.checked = false; };
    window.addEventListener("pagehide", clearOnHide);
    const observer = new MutationObserver(() => {
      if (!dialog.el.isConnected) { clearOnHide(); window.removeEventListener("pagehide", clearOnHide); observer.disconnect(); }
    });
    observer.observe(document.body, { childList: true, subtree: true });
    dialog.el.querySelector(".close").addEventListener("click", clearOnHide, { capture: true });
    const post = (body) => api(`/sessions/${encodeURIComponent(s.id)}/${kind}`, { method: "POST", headers: JSONH, body: JSON.stringify(body) });
    let available = false, busy = false;
    const lock = () => { fields.disabled = !available || busy; refresh.disabled = busy; rows.querySelectorAll("button").forEach((b) => { b.disabled = busy; }); };
    const load = async () => {
      const data = await post({ action: "list" });
      if (!dialog.el.isConnected) return;
      available = data.available === true; rows.replaceChildren();
      if (!available) { clearOnHide(); status.textContent = t("notice.unavailable"); lock(); return; }
      const registrations = Array.isArray(data.registrations) ? data.registrations : [];
      if (!registrations.length) paragraph(t("notice.none"), rows);
      for (const registration of registrations) {
        const section = document.createElement("section"); const spec = registration.spec || {};
        paragraph(`${registration.active ? t("notice.active") : t("notice.revoked")} — ${spec.service || ""}`, section);
        const labels = bridge
          ? [["organization", t("notice.org")], ["installation", "App / Bot"], ["channel", t("notice.channel")], ["thread", t("notice.thread")], ["sender", t("notice.sender")], ["work_scope", t("notice.work_scope")]]
          : [["organization", t("notice.org")], ["installation", t("notice.installation")], ["repository", t("notice.repository")]];
        for (const [key, label] of labels) paragraph(`${label}: ${spec[key] || ""}`, section);
        if (!bridge) paragraph(t("notice.types") + ": " + (spec.allowed || []).map((pair) => pair.join(" / ")).join(t("notice.list_sep")), section);
        paragraph(t("notice.registration_id") + ": " + registration.id, section);
        if (registration.active) {
          const remove = document.createElement("button"); remove.type = "button"; remove.className = "pop-danger"; remove.textContent = t("notice.revoke");
          remove.onclick = async () => {
            if (busy) return; busy = true; lock(); clearOnHide();
            try { await post({ action: "revoke", id: registration.id }); await load(); status.textContent = t("notice.revoke_done"); }
            catch (_) { status.textContent = t("notice.revoke_unknown"); }
            finally { busy = false; lock(); }
          };
          const removeActions = document.createElement("div"); removeActions.className = "pop-actions"; removeActions.append(remove); section.append(removeActions);
        }
        rows.append(section);
      }
      status.textContent = t("notice.ready"); lock();
    };
    form.onsubmit = async (event) => {
      event.preventDefault(); if (busy || !available || !form.reportValidity()) return;
      if (bridge && !consent.checked) return;
      const scope = {};
      for (const [key, input] of Object.entries(inputs)) if (key !== "secret" && key !== "allowed") scope[key] = input.value;
      if (bridge) scope.allow_body = true;
      else {
        scope.allowed = inputs.allowed.value.split(/\r?\n/).filter((line) => line.trim()).map((line) => line.split(",").map((part) => part.trim()));
        if (!scope.allowed.length || scope.allowed.length > 64 || scope.allowed.some((pair) => pair.length !== 2 || pair.some((part) => !/^[A-Za-z0-9_-]{1,256}$/.test(part)))) {
          clearSecret(); status.textContent = t("notice.bad_types"); return;
        }
      }
      const body = { action: "register", scope, secret: secret.value };
      clearOnHide(); busy = true; lock(); status.textContent = t("notice.registering");
      try {
        const request = post(body); body.secret = "";
        await request; await load(); status.textContent = t("notice.registered");
      } catch (_) { status.textContent = t("notice.register_unknown"); }
      finally { body.secret = ""; clearSecret(); busy = false; lock(); }
    };
    refresh.onclick = async () => {
      if (busy) return; busy = true; lock(); clearOnHide();
      try { await load(); }
      catch (_) { available = false; status.textContent = t("notice.cannot_reach"); }
      finally { busy = false; lock(); }
    };
    await refresh.onclick();
  }

  function drawSessionMenu(root, s, ctx) {
    const q = (name) => root.querySelector(`[data-act="${name}"]`);
    // The pane's actions: short words side by side on one row, the whole
    // sentence in the title (2026-12-02, the user).
    const saveBtn = `<button${actAttr(ctx, "share-download-btn")} title="${t("share.save_conversation_log")}">${shareLabelHTML(t("share.save_short"))}</button>`;
    const save = `<div class="share-save share-acts">${saveBtn}</div>`;
    // Sharing *management* stays owner-only -- s.owner set means this
    // session was shared to me, not mine to re-share.
    if (s.owner) {
      // ⎇ 分岐 of someone else's, shared with one (the deployment notes): where its owner's backend says it would
      const theirs = lastSessions.find((x) => x.id === s.id && x.owner === s.owner) || s;
      root.innerHTML = save;
      q("share-download-btn").addEventListener("click", () => { ctx.close(); downloadTranscript(s.id, s.owner); });
      // ✍ 共同作業 · 🤛 引き取る (chat.js), on the same row as 💾, not in the chat's bar (2026-12-08)
      const acts = ctx.place === "chat" && ui.chatTakeActs ? ui.chatTakeActs(s.id, s.owner) : [];
      const row = root.querySelector(".share-acts");
      for (const a of acts) {
        const b = document.createElement("button");
        b.type = "button"; b.className = "take-btn"; setShareLabel(b, a.label);
        b.addEventListener("click", () => { ctx.close(); a.run(); });
        row.appendChild(b);
      }
      putTies(root, s, ctx);   // つながり: what of mine it is tied to
      if (!treeData) loadTree();
      return;
    }
    // the deployment notes: everyone, read-only is the default. A root shell is
    // only ever shared read-only; Email only with a named person (read-only,
    // or co-working its Claude or Codex since 2026-11-25), so it gets the
    // name box. Everyone may
    // co-work only a devbox session (2026-11-25; the backend rechecks).
    const kind = sessionKind(s);
    const isRoot = kind.root;
    const isMail = kind.place === "mail";
    const everyoneCowork = kind.place === "dev";
    const mailCowork = isMail && (kind.preset === "mail-tui" || kind.launch === "codex");
    const shareOpts = {
      act: (name) => actAttr(ctx, name),
      entries: [...ctx.shared.read.map((u) => ({ u, m: "read" })), ...ctx.shared.with.map((u) => ({ u, m: isRoot ? "read" : "write" }))],
      // one line under the rule (2026-12-06, the user); the whole words on ⓘ
      note: t(isMail ? "share.note_mail_short" : "share.note_short"),
      tip: t(isMail ? "share.mailbox_sessions_can_shared_only" : "share.read_only_they_see_only"),
      warn: kind.place === "host" ? t("share.warn_short") : "",
      warnTip: t("share.sharing_co_work_lets_them"),
      userOnly: isMail, readOnly: isRoot,
      // 全員 + 共同作業 first (2026-12-08, the user); where everyone may only read (host, root, ssh)
      // it falls to 閲覧のみ, and an Email box's stays 閲覧のみ for the person named
      prefer: isMail ? "read" : "write",
      writeOk: (everyone) => (everyone ? everyoneCowork : (isMail ? mailCowork : true)),
      // whose co-worker's turn keeps the Email box from being read, ended or no longer shared ones too
      turns: () => (isMail && !s.owner ? lastSessions.filter((x) => x.guest_turn && !x.owner) : []),
      add: async (username, mode) => {
        const still = ctx.ticket();
        const ask = (more) => api(`/sessions/${s.id}/share`, { method: "POST", headers: JSONH, body: JSON.stringify({ username, mode, ...more }) });
        // An Email 会話だけ chat to co-work (2026-12-25): the backend says it wants the owner's yes to the
        // warning, and refuses without it; "no" shares nothing
        const meta = await ask({}).catch(async (e) => {
          if (e.confirmRequired !== "mail_chat_cowork") throw e;
          const yes = await ui.confirm(t("share.mail_chat_cowork_warning", { user: username }),
            { title: t("share.mail_chat_cowork_title"), ok: t("share.mail_chat_cowork_ok"), danger: true });
          return yes ? ask({ confirmed: true }) : null;
        });
        if (!meta) return null;
        ctx.onShared(meta, still);
        return meta;
      },
      remove: async (username) => {
        const still = ctx.ticket();
        const meta = await api(`/sessions/${s.id}/unshare`, { method: "POST", headers: JSONH, body: JSON.stringify({ username }) });
        ctx.onShared(meta, still);
        return meta;
      },
    };
    // Move into the Email box (2026-11-15, the user):
    // Only devbox conversations; the backend rechecks scope and resume identity.
    const codexMove = hasMailboxCodex && (s.preset === "codex-tui" || s.preset === "codex-chat" || (s.preset === "shell" && s.codex_resume_id));
    const chatMove = hasMailboxChat && s.preset === "claude-chat" && s.claude_session_id && !s.archived;
    const shareBtn = `<button${actAttr(ctx, "share-open-btn")} title="${t("share.share_title")}">${shareLabelHTML(t("share.open_short"))}</button>`;
    const move = hasMailbox && kind.place === "dev" && !s.read_only && (s.preset === "claude-tui" || chatMove || codexMove)
      ? `<button${actAttr(ctx, "move-mail-btn")} title="${t("share.move_into_box", { box: escapeHtml(mailboxLabel) })}">${shareLabelHTML(t("share.move_short", { box: "{box}" })).replace("{box}", () => escapeHtml(mailboxLabel))}</button>` : "";
    // The desk (the deployment notes): a report with a link to this session.
    const desk = `<button${actAttr(ctx, "desk-report-btn")} title="${t("share.send_desk_bug_request")}">${shareLabelHTML(t("share.desk_short"))}</button>`;
    // Its place in the work tree (2026-11-20, the user) is in つながり since 2026-12-05 (tiesBox).
    // Its folder is a link in つながり, at the right of its branch (tiesBox, 2026-12-09).
    const me = lastSessions.find((x) => x.id === s.id && !x.owner);
    // ⎇ 分岐 (the deployment notes, 2026-12-02, the user): a new session with this
    // conversation (claude --resume --fork-session); one's own Claude of the
    // devbox, the Email box, the host or root only, and not an extension's group (its items
    // are tied to this session). The backend checks the same (fork_kind).
    // 🖥 画面を着ける / 画面を外す (the deployment notes): the same conversation as the other kind, in its place
    // (one made before meta had launch: Claude ran in it -- claude_cwd -- and it is not a Codex one)
    const ranClaude = !!me && (me.launch === "claude" || (!me.launch && !!(me.claude_cwd || me.claude_ran)));
    // a devbox Codex: by its thread (codex_resume_id, the hook's record)
    const codexSwitch = !me || me.read_only || !me.codex_resume_id ? null
      : (me.tmux_location || "container") === "container" ? (me.preset === "codex-chat" ? "tui" : me.preset === "codex-tui" ? "chat" : null)
      : me.launch === "codex" && ((me.preset === "host-shell" && me.tmux_location === "host")
                                  || (me.preset === "root-shell" && me.tmux_location === "root")) ? (me.chat ? "tui" : "chat") : null;
    const switchTo = codexSwitch ? codexSwitch : !me || me.read_only || !me.claude_session_id ? null
      : me.preset === "claude-chat" ? "tui"
      : me.preset === "claude-tui" && (me.tmux_location || "container") === "container" ? "chat"
      : me.preset === "host-shell" && ranClaude && me.tmux_location === "host" ? (me.chat ? "tui" : "chat")
      : me.preset === "root-shell" && ranClaude && me.tmux_location === "root" ? (me.chat ? "tui" : "chat")
      : me.preset.startsWith("claude-tui-") && String(me.tmux_location || "").startsWith("ssh:") ? (me.chat ? "tui" : "chat")
      // shared: only the screen, after the owner's yes (mail_chat_screen); never 会話だけ under its viewers
      : me.preset === "mail-tui" && me.chat ? "tui"
      : me.preset === "mail-tui" && !(me.shared_with || []).length && !(me.shared_read || []).length ? "chat" : null;
    const switchBtn = switchTo
      ? `<button${actAttr(ctx, "switch-kind-btn")} title="${t(switchTo === "tui" ? "share.switch_tui_title" : "share.switch_chat_title")}">${switchTo === "tui" ? shareLabelHTML(t("share.switch_tui")) : `${shareIcHTML(shareIcon.noScreen, "💻")} ${t("share.switch_chat")}`}</button>` : "";
    // Archive / delete (ctx: the chat's goes on to the next one), ✏️ rename. Not for a login session in the chat,
    // like the patrol bar (the list's row of one has them, as it always had). An archived session: ⤴️ brings
    // it back, in place of 🗄 (2026-12-04, the review).
    const archivedNow = !!s.archived;
    const restoreLabel = escapeHtml(t("list.restore_archive"));
    const hasEnds = !(ctx.place === "chat" && isLoginPreset(s.preset));
    const ends = hasEnds ? "x" : "";
    const renameBtn = hasEnds ? `<button${actAttr(ctx, "patrol-rename")} title="${t("common.rename")}">${shareLabelHTML(t("share.rename_short"))}</button>` : "";
    const archiveBtn = !hasEnds ? ""
      : archivedNow ? `<button${actAttr(ctx, "patrol-unarchive")} title="${restoreLabel}"><span aria-hidden="true">${shareIcHTML(shareIcon.reopen, "⤴️")}</span> ${restoreLabel}</button>`
                    : `<button${actAttr(ctx, "patrol-archive")} title="${t("share.archive_go_next")}">${shareLabelHTML(t("share.archive_short"))}</button>`;
    // What is hard to undo, on a line of its own at the right (2026-12-02, the
    // user): an extension's (risky: true) and 🗑.
    const delBtn = ends ? `<button${actAttr(ctx, "patrol-delete")} class="risky" title="${t("share.delete_chat_log_go_next")}">${shareLabelHTML(t("share.delete_short"))}</button>` : "";
    // An extension's own (aizaExt paneActions, 2026-12-02).
    const extActs = ends ? ui.sessionExt.actions(s) : [];
    const extBtn = (a, i) => `<button class="ext-act${a.risky ? " risky" : ""}" data-i="${i}" title="${escapeHtml(a.title || "")}">${shareLabelHTML(a.label)}</button>`;
    const extBtns = extActs.map((a, i) => (a.risky ? "" : extBtn(a, i))).join("");
    // 🗑 削除 beside 🗄 アーカイブ on the same row (2026-12-06, the user; it still asks first); an
    // extension's risky ones on a line of their own as before
    const riskyBtns = extActs.map((a, i) => (a.risky ? extBtn(a, i) : "")).join("");
    // 共有: what is done first, the words after (2026-12-06, the user) -- one small line (the whole note on ⓘ), the
    // controls, the warning, who it is shared with
    // The user's order (2026-12-18, 3 columns): 1 削除 · アーカイブ · 窓口 / 2 画面 · 名前 · 保存 / 3 what else (箱へ移す,
    // 分岐, an extension's) with 共有 always the last cell, at the right of the bottom row; a place with nothing is left empty
    const gap = '<span class="acts-gap"></span>';
    const row12 = [delBtn, archiveBtn, kind.atHome ? "" : desk, switchBtn, renameBtn, saveBtn].map((b) => b || gap);
    const rest = [move, ...extActs.map((x, i) => extBtn(x, i))].filter(Boolean);
    while ((rest.length + 1) % 3) rest.push(gap);
    const cells = row12.join("") + rest.join("") + (kind.atHome ? gap : shareBtn);
    root.innerHTML = `
      <div class="share-save share-acts">${cells}</div>`;
    // 共有 is a Dialog (a Drawer on a phone), not fields in this menu (2026-12-18, the user): the menu goes away, the section is drawn in the dialog and again after each change
    q("share-open-btn")?.addEventListener("click", () => {
      ctx.close();
      const entriesOf = (meta) => [...(meta.shared_read || []).map((u) => ({ u, m: "read" })), ...(meta.shared_with || []).map((u) => ({ u, m: isRoot ? "read" : "write" }))];
      let entries = shareOpts.entries;
      const d = ui.dialog(t("share.section_caption"));
      const after = (meta) => { if (d.el.isConnected && meta && (meta.shared_with || meta.shared_read)) { entries = entriesOf(meta); draw(); } };
      const draw = () => {
        d.body.replaceChildren();
        drawShareSection(d.body, Object.assign({}, shareOpts, {
          act: (name) => actAttr(ctx, name), entries,
          add: async (u, m) => after(await shareOpts.add(u, m)),
          remove: async (u) => after(await shareOpts.remove(u)),
        }));
      };
      draw();
    });
    if (s.preset === "claude-chat" && !ctx.many) {
      const weekly = document.createElement("button"); weekly.textContent = t("weekly.title");
      weekly.onclick = () => { ctx.close(); weeklyDialog(s); };
      weekly.dataset.tip = t("weekly.tip");
      root.append(weekly);
      for (const [kind, label] of [["webhooks", t("notice.events")], ["bridge", t("notice.bridge")]]) {
        const button = document.createElement("button"); button.textContent = label;
        button.dataset.act = "external-notice-" + kind;
        button.dataset.tip = kind === "webhooks"
          ? t("notice.events_tip")
          : t("notice.bridge_tip");
        button.onclick = () => { ctx.close(); externalNoticeDialog(s, kind); };
        root.append(button);
      }
    }
    q("share-download-btn").addEventListener("click", () => { ctx.close(); downloadTranscript(s.id, s.owner); });
    q("desk-report-btn")?.addEventListener("click", () => { ctx.close(); deskReport({ session: s.id }); });
    const switchEl = q("switch-kind-btn");
    if (switchEl) switchEl.addEventListener("click", async () => {
      ctx.close();
      const still = ui.ticket();
      // 処理中 till the session is switched (the deployment notes); a failure: red and its reason
      await ui.busy(switchEl, async () => {
        const ask = (more) => withUnlockRetry(() => api(`/sessions/${s.id}/switch`, { method: "POST", headers: JSONH, body: JSON.stringify({ to: switchTo, ...more }) }));
        // An Email chat shared for co-working: with a screen its co-workers see it and press keys, so the backend
        // wants the owner's yes to those names; "no" leaves it as it is
        const meta = await ask({}).catch(async (e) => {
          if (e.confirmRequired !== "mail_chat_screen") throw e;
          const names = e.confirmNames || [];
          const yes = await ui.confirm(t("share.mail_chat_screen_warning", { users: names.join(t("share.names_sep")) }),
            { title: t("share.mail_chat_screen_title"), ok: t("share.mail_chat_screen_ok"), danger: true });
          return yes ? ask({ confirmed: names }) : null;
        });
        if (!meta) return;
        await refreshSessions();
        if (ctx.place === "chat" && still()) chatNow.open(meta); else ctx.redraw();
      }).catch(() => {});
    });
    root.querySelectorAll(".ext-act").forEach((b) => b.addEventListener("click", async () => {
      // Already archived: nothing more to do there (the review), then the action's archived() as usual.
      await ui.sessionExt.run(extActs[+b.dataset.i], () => (archivedNow ? Promise.resolve(true) : ctx.archiveOne()),
                              () => { ctx.close(); b.disabled = true; });
    }));
    for (const [name, run] of [["patrol-rename", ctx.rename], ["patrol-archive", ctx.archive], ["patrol-delete", ctx.del]]) {
      const b = q(name);
      if (b) b.addEventListener("click", () => { ctx.close(); run(); });
    }
    const unarchiveBtn = q("patrol-unarchive");
    if (unarchiveBtn) unarchiveBtn.addEventListener("click", async () => {
      ctx.close();
      if (await ui.sessionExt.unarchive(s)) {
        const fresh = lastSessions.find((x) => x.id === s.id);
        ui.toast(t("list.restored_label_archive", { label: (fresh && fresh.label) || "" }));
      }
    });
    if (!treeData) loadTree();
    const moveBtn = q("move-mail-btn");
    if (moveBtn) moveBtn.addEventListener("click", async () => {
      ctx.close();
      if (!(await ui.confirm(t("share.move_session_into_box_conversation", { box: mailboxLabel })))) return;
      const sid = s.id;
      const still = ui.ticket();
      // 処理中 after the confirm, till moved (the deployment notes)
      await ui.busy(moveBtn, async () => {
        const meta = await withUnlockRetry(() => api(`/sessions/${sid}/to-mailbox`, { method: "POST" }));
        await refreshSessions();
        if (ctx.place === "chat" && still()) chatNow.open(meta);   // moved elsewhere meanwhile: it is in the list
        else ctx.redraw();
      }).catch(() => {});
    });
    if (ctx.many) drawManyForm(root, ctx);
    else putTies(root, s, ctx);
  }
  // 共有の欄 (2026-12-06, the user): one part for a session's, a folder's, a tree item's and
  // the picked sessions' sharing. One line under the rule, 共有 — a few words (the user), then the controls, a warning, who it is shared with. What differs is only what may be chosen and where it goes:
  // o = { act(name) -> attributes, entries: [{u, m}] (u "*": everyone; m "read" | "write"), note, warn,
  //       tip, warnTip (the whole words, on ⓘ), userOnly (no everyone), readOnly (no mode), writeOk(everyone) -> bool, readOk(everyone) -> bool,
  //       words: {read, write} (what the modes are called), people: [{user, name}] (offered while typing),
  //       add(username, mode), remove(username) -- each may throw: said as the session's are }
  // The lab's people for a share field's candidates, by user name or display name (GET /lab-users, once
  // per page): as the tree's panel has them (2026-12-07, a member: 表示名でも候補を). One's own left out.
  let labPeople = null, labPeopleAsk = null;
  function askLabPeople() {
    if (!labPeopleAsk) {
      labPeopleAsk = api("/lab-users").then((r) => {
        labPeople = (r.users || []).filter((x) => x.user !== r.me);
        return labPeople;
      }).catch(() => { labPeopleAsk = null; return []; });
    }
    return labPeopleAsk;
  }
  function drawShareSection(root, o) {
    if (!o.people) {
      // the session's and the folder's fields: the lab's people, filled in when they come
      o = Object.assign({}, o, { people: labPeople || [] });
      if (!labPeople) {
        askLabPeople().then((people) => {
          const dl = root.querySelector(".share-sec datalist");
          if (dl && !dl.children.length) dl.innerHTML = people.map((x) => `<option value="${escapeHtml(x.user)}">${escapeHtml(x.name || "")}</option>`).join("");
        });
      }
    }
    const A = o.act || ((name) => ` data-act="${name}"`);
    const words = Object.assign({ read: t("common.read_only"), write: t("common.co_work") }, o.words || {});
    const readOk = o.readOk || (() => true);
    const sec = document.createElement("div");
    sec.className = "share-sec";
    const turns = o.turns ? o.turns() : [];
    const listId = o.people ? "share-people-" + Math.random().toString(36).slice(2) : "";
    sec.innerHTML = `
      <div class="share-caption"${o.tip ? ` data-tip="${escapeHtml(o.tip)}" title="${escapeHtml(o.tip)}"` : ""}>${t("share.section_caption")} — ${escapeHtml(o.note)}</div>
      <div class="share-add">
        <select class="target"${A("share-target")} ${o.userOnly ? "hidden" : ""}>
          <option value="*">${t("common.everyone")}</option>
          <option value="user" ${o.userOnly ? "selected" : ""}>${t("share.specific_user")}</option>
        </select>
        <input type="text" class="username"${A("share-username")} placeholder="${t("common.username")}" autocapitalize="off" autocorrect="off" ${o.userOnly ? "" : "hidden"}${listId ? ` list="${listId}"` : ""}>
        ${listId ? `<datalist id="${listId}">${o.people.map((x) => `<option value="${escapeHtml(x.user)}">${escapeHtml(x.name || "")}</option>`).join("")}</datalist>` : ""}
        <select class="mode"${A("share-mode")} ${o.readOnly ? "hidden" : ""}>
          <option value="write">${escapeHtml(words.write)}</option>
          <option value="read">${escapeHtml(words.read)}</option>
        </select>
        <button class="add"${A("share-add-btn")} title="${t("share.share_title")}">${t("share.share")}</button>
      </div>
      ${o.warn ? `<div class="share-warn"${o.warnTip ? ` data-tip="${escapeHtml(o.warnTip)}" title="${escapeHtml(o.warnTip)}"` : ""}>${shareLabelHTML(o.warn)}</div>` : ""}
      ${turns.length ? `<div class="share-warn share-turns">${escapeHtml(t("share.guest_turn_on"))}${turns.map((x) => ` <a href="${escapeHtml(ui.sessionHref(x))}">${escapeHtml(x.label)}</a>`).join("")}</div>` : ""}
      ${o.entries.length ? o.entries.map(({ u, m }) => `
        <div class="share-row" data-user="${escapeHtml(u)}">
          <span>${u === "*" ? t("common.everyone") : escapeHtml(u)} &middot; ${escapeHtml(m === "read" ? words.read : words.write)}</span>
          <button class="unshare-btn" title="${t("share.unshare_title")}">${t("common.remove_2")}</button>
        </div>`).join("") : `<div class="share-empty">${t("share.not_shared_anyone_yet")}</div>`}`;
    root.appendChild(sec);
    const targetEl = sec.querySelector(".target"), userEl = sec.querySelector(".username"), modeEl = sec.querySelector(".mode");
    // what may be chosen for this target: o.prefer ("write": co-work first, the session's own since
    // 2026-12-08, the user) where it may be, else the other mode
    const prefer = o.prefer || "read";
    const fit = () => {
      const everyone = targetEl.value === "*";
      userEl.hidden = everyone;
      const r = modeEl.querySelector('option[value="read"]'), w = modeEl.querySelector('option[value="write"]');
      r.disabled = !readOk(everyone);
      w.disabled = !o.writeOk(everyone);
      const p = prefer === "write" ? w : r;
      modeEl.value = !p.disabled ? prefer : (r.disabled ? "write" : "read");
    };
    targetEl.addEventListener("change", fit);
    fit();
    sec.querySelectorAll(".unshare-btn").forEach((btn) => btn.addEventListener("click", async () => {
      try { await o.remove(btn.closest(".share-row").dataset.user); }
      catch (e) { ui.toast(t("share.could_not_stop_sharing_err", { err: e.message }), { error: true }); }
    }));
    sec.querySelector(".add").addEventListener("click", async () => {
      const username = targetEl.value === "user" ? userEl.value.trim() : "*";
      if (!username) return;
      const mode = o.readOnly ? "read" : modeEl.value;
      try { await o.add(username, mode); }
      catch (e) { ui.toast(t("share.could_not_share_err", { err: e.message }), { error: true }); }
    });
    return sec;
  }
  // ⎇ 分岐 (the deployment notes) and ⎇ ここで分岐 (the deployment notes, 2026-12-08): a new chat of one's own going on
  // from this one -- the whole (at: null) or up to a message's turn (at: its seq). One's own (no owner):
  // POST /sessions/<id>/fork; someone else's shared with one, at any level, into one's own devbox --
  // the owner's backend decides (fork_ok only says where it would); the copy stays after the share is
  // taken away.
  // Where a message's ⎇ ここで分岐 is offered (chat.js messageMenu; the backend's fork_kind is the last word): one's own
  // Claude of the devbox, the Email box, the host or root; someone else's shared with one where its owner's
  // backend says it would (fork_ok, chat.js); not an extension's group (its items are tied to the session).
  ui.forkable = (m) => !!m && !m.read_only && !m.group && (!!m.claude_session_id &&
    (m.preset === "claude" || m.preset === "claude-tui" || m.preset === "claude-chat" || m.preset === "mail-tui" ||
     ((m.preset === "host-shell" || m.preset === "root-shell") && m.launch === "claude")));
  const forking = new Set();        // someone else's chats being forked: one at a time of each, its button pale meanwhile
  ui.forkBusy = (s) => !!s.owner && forking.has(s.owner + "/" + s.id);
  async function forkAt(src, at) {
    const theirs = !!src.owner;
    if (ui.forkBusy(src)) { ui.toast(t("share.fork_busy")); return; }
    const cowork = theirs && src.share_mode === "write";
    // co-worked: what goes to one's own AI account is said and picked here; read-only, the text alone ever goes
    const how = cowork ? [{ name: "how", type: "choice", value: "whole", label: t("share.fork_how"),
                            options: [{ value: "whole", label: t("share.fork_how_whole") }, { value: "text", label: t("share.fork_how_text") }] }] : [];
    const r = await ui.ask({ title: t("share.fork_short"), ok: t("share.fork_go"),
                             text: t(cowork ? "share.fork_cowork_note" : theirs ? "share.fork_shared_note" : "share.fork_note"),
                             fields: [...how, { name: "label", label: t("share.fork_name"),
                                        value: t(theirs ? "share.fork_shared_label" : "share.fork_label", { s: src.label || "" }) }] });
    if (!r) return;
    const post = () => api(theirs ? `/shared/${encodeURIComponent(src.owner)}/sessions/${src.id}/fork-shared` : `/sessions/${src.id}/fork`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ at, label: r.label, ...(cowork && r.how === "whole" ? { whole: true } : {}) }),
    });
    if (ui.forkBusy(src)) { ui.toast(t("share.fork_busy")); return; }
    const key = src.owner + "/" + src.id;
    let note = null;
    if (theirs) {
      forking.add(key);
      note = ui.toast(t(cowork && r.how === "whole" ? "share.fork_reading" : "share.fork_making"), { ms: 330000 });   // till it is done
    }
    const made = await (theirs ? post() : withUnlockRetry(post))
      .catch((e) => { ui.toast(t("share.fork_failed", { err: e.message }), { error: true }); return null; })
      .finally(() => { forking.delete(key); if (note) note.remove(); });
    if (!made) return;
    await refreshSessions();
    chatNow.open(made);
  }
  ui.forkAt = forkAt;
  ui.shareSection = drawShareSection;
  // A Dialog (a Drawer from below on a phone, style.css .aiza-pop-share) for what needs a field: the menu it came
  // from is gone, the keyboard cannot close it. -> { el, body, close }
  ui.dialog = (title) => {
    const el = window.aizaPops.open("share", title);
    const close = () => window.aizaPops.close(el);
    el._popEsc = close;
    el.querySelector(".close").addEventListener("click", close);
    el.addEventListener("click", (e) => { if (e.target === el) close(); });
    return { el, body: el.querySelector(".pop-body"), close };
  };
  // for the list's row's pen (list.js sessionMenu)
  ui.sessionMenu = drawSessionMenu;
  // Picked with others (選ぶ型, 2026-12-06, the user): the same menu as 「N 件のセッション」 -- what is for all of them first (list.js
  // manyActions), 🗄 and 🗑 for all of them, and what works on one only pale, saying so (its title, for ⓘ).
  function drawManyForm(root, ctx) {
    const head = document.createElement("div");
    head.className = "row-acts-head many-head";
    head.textContent = t("list.picked_n_sessions", { n: ctx.many.ids.length });
    const row = document.createElement("div");
    row.className = "share-save share-acts many-acts";
    for (const [mark, label, run] of ctx.many.actions) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "many-act";
      b.title = label;
      b.append(shareLabelNodes(mark + " "));
      const l = document.createElement("span");
      l.textContent = label;
      b.appendChild(l);
      // a panel's (👥 共有): opened under the row, in this menu
      b.addEventListener("click", () => {
        if (!run.panel) { ctx.close(); run(ctx.many.ids); return; }
        ctx.close();
        const d = ui.dialog(label);
        run(ctx.many.ids, d.body);
      });
      row.appendChild(b);
    }
    // one session's 共有の欄 is not for all of them: the 👥 above is
    root.querySelectorAll(".share-sec").forEach((x) => x.remove());
    for (const b of root.querySelectorAll("button, select, input")) {
      if (b.dataset.act === "patrol-archive" || b.dataset.act === "patrol-delete") continue;
      b.classList.add("only-one");
      b.setAttribute("aria-disabled", "true");
      b.title = t("list.only_one_session");
      b.addEventListener("click", (e) => { e.stopImmediatePropagation(); e.preventDefault(); ui.toast(t("list.only_one_session")); }, true);
      if (b.tagName !== "BUTTON") b.disabled = true;
    }
    root.prepend(head, row);
  }

  // A pop-up under the bar's ☰, as a list row's menu (2026-12-08, the user): over the conversation,
  // as wide as the chat, its top under the bar, kept on the screen; a tap on the chat outside closes it.
  function placeSharePane() {
    const bar = document.getElementById("chat-header").getBoundingClientRect();
    const vh = window.visualViewport ? window.visualViewport.height : window.innerHeight;
    const top = Math.round(bar.bottom) - 2;
    sharePaneEl.style.top = `${top}px`;
    sharePaneEl.style.left = `${Math.round(bar.left) + 6}px`;
    sharePaneEl.style.width = `${Math.max(0, Math.round(bar.width) - 12)}px`;
    sharePaneEl.style.maxHeight = `${Math.max(160, vh - top - 10)}px`;
  }
  async function refreshChatTies() {
    if (!chatNow.id) return;
    await ui.trees.reload();
    if (!shareVisible || !chatNow.id || chatNow.owner) return;
    // A helper can be a session that was created after this chat opened.
    const own = new Set(lastSessions.filter((s) => !s.owner).map((s) => s.id));
    const ties = pageTies(chatNow.id, null, chatMenuSession());
    if (ties.some((tie) => tie.role !== "peer" && tie.owner === ui.trees.me() && !own.has(tie.session))) {
      await refreshSessions({ light: true }).catch(() => null);
      ui.chatTies();
    }
  }

  setInterval(() => {
    if (shareVisible && document.visibilityState === "visible" && sharePaneEl.querySelector(".ties-list:not([hidden])")) {
      refreshChatTies();
    }
  }, 20000);

  function setShareVisible(on) {
    shareVisible = on;
    sharePaneEl.classList.toggle("visible", on);
    shareBtn.classList.toggle("active", on);
    shareBtn.setAttribute("aria-expanded", on ? "true" : "false");
    if (on) {
      renderSharePane();
      placeSharePane();
      refreshChatTies();
    }
  }
  window.addEventListener("resize", () => { if (shareVisible) placeSharePane(); });
  if (window.visualViewport) window.visualViewport.addEventListener("resize", () => { if (shareVisible) placeSharePane(); });
  // The other pane and the header are outside view-chat. Keyboard clicks
  // need the same dismissal as pointer taps, even if propagation stops.
  function dismissShareOutside(e) {
    if (shareVisible && !sharePaneEl.contains(e.target) && !shareBtn.contains(e.target)) setShareVisible(false);
  }
  for (const event of ["pointerdown", "click"]) document.addEventListener(event, dismissShareOutside, true);

  shareBtn.addEventListener("click", () => setShareVisible(!shareVisible));

  // Sharing a whole folder (the deployment notes): in the folder's pen since 2026-12-06 (list.js folderMenu).
