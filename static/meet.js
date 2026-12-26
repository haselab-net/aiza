// 発表の形 (the deployment notes, 2026-11-30): a lab meeting shown from the
// tree. The meeting is the tree store's (op "meet"); here, on the phone:
// - the bar over the tree: a live meeting (入る / 操作する / あなたの番です),
//   a planned one (準備する);
// - the meeting's panel: the agenda (who presents, in what order, for how
//   long -- the moderator orders it, takes the controls back, skips, goes
//   back, extends), one's own place in it (the nodes to show, links, the
//   screen-share plan), and for the presenter now (the holder): begin, the
//   items to put on the room's screen (a node, a file, a link, the shared
//   screen), 「終わる → 次の人」; for everyone: the node shown, followed unless
//   they look elsewhere, their own AI's explanation made before, questions
//   (to the presenter, or to the maker's AI, 段2);
// - making a meeting, or joining one, from a node shared with the lab (⋯).
// The room's screen itself is meet-screen.html. During a meeting nothing
// here asks an AI to think (the deployment notes: only what was made before).
(function () {
  const { ICON, ic, setLabel } = window.aizaIcons;
  let meetings = [];
  const CHANGE = { new: "meet.ch_new", done: "meet.ch_done", ball: "meet.ch_ball", stalled: "meet.ch_stalled", decided: "meet.ch_decided" };
  const STATE = { planned: "meet.state_planned", live: "meet.state_live", ended: "meet.state_ended" };
  const ENTRY = { waiting: "meet.entry_waiting", now: "meet.entry_now", done: "meet.entry_done", skipped: "meet.entry_skipped" };
  const MODE = { tree: "meet.mode_tree", material: "meet.mode_material", share: "meet.mode_share", wait: "meet.mode_wait" };
  const BALL = { person: [ICON.person, "👤"], ai: [ICON.ai, "🤖"], sleep: [ICON.snoozed, "💤"], ext: [ICON.waiting, "⏳"], done: [ICON.done, "✓"] };
  const EXPLAIN_KINDS = ["explain", "detail", "newcomer", "english"];
  const KIND_LABEL = { explain: "meet.kind_explain", detail: "meet.kind_detail", newcomer: "meet.kind_newcomer", english: "meet.kind_english" };
  const PART_LABEL = { did: "meet.part_did", why: "meet.part_why", found: "meet.part_found", open: "meet.part_open" };
  const JSONH = { "Content-Type": "application/json" };
  const post = (body) => api("/tree", { method: "POST", headers: JSONH, body: JSON.stringify(body) });
  const meetOp = (action, extra) => post(Object.assign({ op: "meet", action }, extra || {}));
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };
  // a hint: the page's own words, their marks as icons (el() keeps text as it is: titles, names)
  const hint = (text) => { const e = el("p", "meet-hint"); setLabel(e, text); return e; };
  const marked = (tag, cls, icon, mark, text = "") => {
    const e = el(tag, cls);
    e.append(ic(icon, mark), text);
    return e;
  };
  const foldMark = (open) => open ? ic(ICON.pick, "▾") : ic(ICON.foldClosedSmall, "▸");
  const title = (n) => (n.tr && n.tr.title) || n.title || "";
  const fail = (e) => ui.toast(e.message, { error: true });
  const entryOf = (m) => (Number.isInteger(m.turn) ? (m.agenda || [])[m.turn] : null) || null;
  const nextOf = (m) => (m.agenda || []).find((e, i) => i > (Number.isInteger(m.turn) ? m.turn : -1) && e.state === "waiting") || null;
  const mmss = (s) => `${s < 0 ? "-" : ""}${Math.floor(Math.abs(s) / 60)}:${String(Math.floor(Math.abs(s)) % 60).padStart(2, "0")}`;
  const left = (e) => (e && e.started ? e.started + (e.minutes + (e.extra || 0)) * 60 - Date.now() / 1000 : null);

  // The reorder handle (⠿) of a row, the same wherever the meeting's pages put things in order (2026-12-04,
  // the user): pinched and
  // moved by pointer (a finger too: touch-action none on the handle only, so the rest of the row scrolls
  // and taps as before), or focused and moved with ↑/↓. rows(): the rows in their order; move(from, to)
  // changes the order and draws them again; the handle at the new place is focused after a key.
  // Always movable, without ↕ (aiza-model#ui-ops U5, 2026-12-05): the list and the tree arrange only
  // while ↕ is on (with the same ⠿ and ↑/↓); the meeting's order is a page for putting things in
  // order, so it stays the exception.
  function grip(row, i, rows, move) {
    const g = marked("button", "meet-grip", ICON.grip, "⠿");
    g.type = "button";
    g.title = t("meet.grip_tip");
    g.setAttribute("aria-label", t("meet.grip_tip"));
    const refocus = (j) => { const r = rows()[j]; const h = r && r.querySelector(".meet-grip"); if (h) h.focus(); };
    g.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); });
    g.addEventListener("keydown", (e) => {
      const d = e.key === "ArrowUp" ? -1 : e.key === "ArrowDown" ? 1 : 0;
      if (!d) return;
      e.preventDefault();
      e.stopPropagation();
      const j = i + d;
      if (j < 0 || j >= rows().length) return;
      Promise.resolve(move(i, j)).then(() => refocus(j));
    });
    g.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      e.stopPropagation();
      g.setPointerCapture(e.pointerId);
      const y0 = e.clientY;
      let scroller = row.parentElement;
      while (scroller && scroller !== document.body && !/(auto|scroll)/.test(getComputedStyle(scroller).overflowY)) scroller = scroller.parentElement;
      const top0 = scroller ? scroller.scrollTop : 0;
      let to = i;
      row.classList.add("meet-dragging");
      const mark = (j) => rows().forEach((r, k) => { r.classList.toggle("meet-drop-before", k === j && j < i); r.classList.toggle("meet-drop-after", k === j && j > i); });
      const onMove = (ev) => {
        if (scroller && scroller !== document.body) {
          const b = scroller.getBoundingClientRect();
          if (ev.clientY < b.top + 40) scroller.scrollTop -= 12;
          else if (ev.clientY > b.bottom - 40) scroller.scrollTop += 12;
        }
        const dy = ev.clientY - y0 + (scroller ? scroller.scrollTop - top0 : 0);
        row.style.transform = `translateY(${dy}px)`;
        to = i;
        rows().forEach((r, k) => {
          if (k === i) return;
          const b = r.getBoundingClientRect(), mid = b.top + b.height / 2;
          if (k < i && ev.clientY < mid) to = Math.min(to, k);
          if (k > i && ev.clientY > mid) to = Math.max(to, k);
        });
        mark(to);
      };
      const end = (ev) => {
        g.removeEventListener("pointermove", onMove);
        g.removeEventListener("pointerup", end);
        g.removeEventListener("pointercancel", end);
        row.classList.remove("meet-dragging");
        row.style.transform = "";
        mark(-1);
        if (ev.type === "pointerup" && to !== i) move(i, to);
      };
      g.addEventListener("pointermove", onMove);
      g.addEventListener("pointerup", end);
      g.addEventListener("pointercancel", end);
    });
    return g;
  }
  // an array's item from one place to another
  const moveIn = (arr, from, to) => { const [x] = arr.splice(from, 1); arr.splice(to, 0, x); };

  async function refresh() {
    const bar = document.getElementById("meet-bar");
    if (!bar) return;
    try {
      meetings = (await api("/meetings")).meetings || [];
    } catch (e) {
      meetings = [];
    }
    const me = ui.trees.me();
    bar.textContent = "";
    const show = meetings.filter((m) => m.state === "live" || m.state === "planned");
    bar.hidden = !show.length;
    // 人の番's dot: a live meeting stays lit; a planned one within 30 minutes of its time too (when it has one)
    const soon = (m) => { const at = Date.parse(m.at || m.starts || m.scheduled || ""); return at > 0 && at - Date.now() <= 30 * 60000 && at - Date.now() > -3600000; };
    if (ui.peopleDot) ui.peopleDot.set("meet", show.map((m) => m.id), show.some((m) => m.state === "live" || soon(m)));
    for (const m of show) {
      const e = entryOf(m);
      let key;
      if (m.state === "live") {
        if (e && e.who === me && e.state === "waiting") key = "meet.bar_your_turn";
        else if (m.holder === me) key = "meet.bar_live_mine";
        else key = "meet.bar_live";
      } else key = m.moderator === me ? "meet.bar_planned_mine" : "meet.bar_planned";
      const words = t(key, { title: m.title, who: m.presenter });
      const mark = m.state === "live" ? "🎤" : "🗓";
      const b = marked("button", `meet-bar-btn ${m.state}${key === "meet.bar_your_turn" ? " yours" : ""}`,
        m.state === "live" ? ICON.meeting : ICON.nextMeeting, mark, words.slice(mark.length));
      b.type = "button";
      b.addEventListener("click", () => open(m.id));
      bar.appendChild(b);
    }
    // a live meeting one is in: looked at again soon (the turn moves to them)
    clearTimeout(refresh.timer);
    if (show.some((m) => m.state === "live" && (m.agenda || []).some((e) => e.who === me))) refresh.timer = setTimeout(refresh, 10000);
  }

  // From a node shared with the lab (its ⋯): a new meeting with it, or a
  // place in a planned / live one with it among one's nodes.
  function present(nodeId) {
    const n = ui.trees.node(nodeId);
    const me = ui.trees.me();
    const box = ui.pop.open("meet", "🎤 " + t("meet.new_title"));
    box.querySelector(".close").addEventListener("click", () => ui.pop.close(box));
    const body = box.querySelector(".pop-body");
    const open0 = meetings.filter((m) => m.state !== "ended");
    if (open0.length) {
      body.appendChild(el("p", "pop-text", t("meet.join_hint")));
      for (const m of open0) {
        const mine = (m.agenda || []).find((e) => e.who === me);
        const b = ui.pop.button("", "pop-choice");
        b.textContent = t(mine ? "meet.add_to_mine" : "meet.join_with", { title: m.title });
        // into the big page (発表の準備): this item's tree added, the item
        // checked; saved there (2026-12-01, the user)
        b.addEventListener("click", async () => {
          try {
            if (!mine) await meetOp("join", { meeting: m.id });
            ui.pop.close(box);
            await refresh();
            open(m.id, { prep: nodeId });
          } catch (e) { fail(e); }
        });
        body.appendChild(b);
      }
      body.appendChild(el("p", "meet-sec", t("meet.or_new")));
    }
    body.appendChild(el("p", "pop-text", t("meet.new_hint")));
    const name = el("input");
    name.value = t("meet.default_title", { title: n ? title(n) : "" });
    name.setAttribute("aria-label", t("meet.title"));
    body.appendChild(el("label", "meet-label", t("meet.title"))).appendChild(name);
    const since = el("input");
    since.type = "date";
    const last = meetings.filter((m) => m.state === "ended").map((m) => m.started || m.created).sort().pop();
    const d = new Date((last || Date.now() / 1000 - 7 * 86400) * 1000);
    since.value = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    body.appendChild(el("label", "meet-label", t("meet.since"))).appendChild(since);
    const people = el("input");
    people.placeholder = t("meet.people_placeholder");
    body.appendChild(el("label", "meet-label", t("meet.people"))).appendChild(people);
    const go = ui.pop.button(t("meet.make"), "pop-ok");
    go.addEventListener("click", async () => {
      try {
        const r = await meetOp("new", { title: name.value.trim() || (n ? title(n) : "?"), roots: [nodeId],
          since: since.value ? new Date(since.value + "T00:00:00").getTime() / 1000 : null,
          people: people.value.split(/[\s,、]+/).filter(Boolean) });
        ui.pop.close(box);
        await refresh();
        open(r.meeting.id, { prep: true });
      } catch (e) { fail(e); }
    });
    box.querySelector(".pop-actions").appendChild(go);
  }

  // The meeting's panel.
  function open(mid, opts) {
    // The whole screen (2026-12-02, the user), with two tabs
    // before the meeting: 🎤 発表する (one's own) and 🎧 聞く (other people's).
    const box = ui.pop.open("meet", "🎤");
    const head = box.querySelector(".pop-head span");
    const body = box.querySelector(".pop-body");
    const st = { v: null, sel: null, follow: true, open: new Set(), busy: false, ex: new Map(), shown: {}, toMaker: false,
      figs: new Map(), place: new Map(), pick: new Map(), brk: new Map(), ai: new Map(), aiAll: null, figOpen: null, big: null, tab: null, prep: null, prepAdd: null };
    let timer = null;
    let clock = null;
    const stop = () => { clearTimeout(timer); timer = null; clearInterval(clock); };
    // (the 発表する tab's choice not saved yet is asked about first)
    box.querySelector(".close").addEventListener("click", async (ev) => {
      ev.stopImmediatePropagation();
      if (st.prep && JSON.stringify(st.prep.order) !== st.prep.saved && !(await ui.confirm(t("meet.prep_unsaved")))) return;
      stop();
      ui.pop.close(box);
    }, true);
    const typing = () => { const a = document.activeElement; return !!a && body.contains(a) && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName); };
    async function load() {
      if (!box.isConnected) { stop(); return; }
      try {
        const v = await api(`/meetings/${encodeURIComponent(mid)}`);
        let changed = !st.v || JSON.stringify(v) !== JSON.stringify(st.v);
        const ex = st.sel && st.ex.get(st.sel);
        if (ex && (ex.queued || []).length) {
          const nx = await api(`/meet/explain?node=${encodeURIComponent(st.sel)}`);
          if (JSON.stringify(nx) !== JSON.stringify(ex)) { st.ex.set(st.sel, nx); changed = true; }
        }
        // what is being written is not wiped by a redraw: it waits
        if (!st.busy && !typing()) {
          st.v = v;
          if (changed) draw();
          // made from a node's 🎤 / joined from the agenda: the 発表する tab (with that node in it)
          if (opts && opts.prep && !st.prepShown) {
            st.prepShown = true;
            st.tab = "present";
            st.prepAdd = opts.prep === true ? null : opts.prep;
            if (st.prep && st.prepAdd) st.prep = null;
            draw();
          }
          if (st.prepWant) { st.prepWant = false; st.tab = "present"; st.prep = null; draw(); }
        }
      } catch (e) {
        body.textContent = e.message;
      }
      timer = setTimeout(load, st.v && st.v.meeting.state === "live" ? 2000 : 8000);
    }
    const act = async (fn) => {
      st.busy = true;
      try { await fn(); } catch (e) { fail(e); }
      st.busy = false;
      clearTimeout(timer);
      if (document.activeElement && body.contains(document.activeElement)) document.activeElement.blur();
      load();
    };
    const btn = (label, cls, fn) => { const b = ui.pop.button(label, cls); b.addEventListener("click", fn); return b; };
    const markedBtn = (icon, mark, text, cls, fn) => {
      const b = btn("", cls, fn);
      b.append(ic(icon, mark), text);
      return b;
    };

    function draw() {
      const { meeting: m, nodes } = st.v;
      const me = ui.trees.me();
      const live = m.state === "live";
      const holder = live && m.holder === me;
      const moderator = m.moderator === me;
      const e = entryOf(m);
      // the nodes of the presenter now (the agenda's union before and between turns)
      const roots = live && e && e.nodes && e.nodes.length ? new Set(e.nodes) : new Set(m.roots || []);
      const by = new Map(nodes.map((n) => [n.id, n]));
      const kids = new Map();
      for (const n of nodes) { if (!kids.has(n.parent)) kids.set(n.parent, []); kids.get(n.parent).push(n); }
      const openSet = holder ? new Set(m.open || []) : new Set([...(m.open || []), ...st.open]);
      if (holder || (st.follow && m.cur) || !by.has(st.sel)) st.sel = m.cur || (roots.size ? [...roots][0] : null);
      head.replaceChildren(ic(ICON.meeting, "🎤"), " " + m.title);
      const keep = body.scrollTop;
      body.textContent = "";
      body.appendChild(el("p", "meet-meta", [t(STATE[m.state] || "meet.state_planned"), t("meet.moderator_is", { who: m.moderator }),
        live ? t(MODE[m.mode] || "meet.mode_wait") : "",
        m.since ? t("meet.since_date", { d: new Date(m.since * 1000).toLocaleDateString() }) : ""].filter(Boolean).join(" · ")));
      agendaPart(m, me, moderator);
      if (moderator) moderatorPart(m);
      const mine = (m.agenda || []).find((x) => x.who === me);
      if (m.state === "planned") {
        if (!st.tab) st.tab = mine ? "present" : "listen";
        const tabs = el("div", "meet-tabs tabs");
        tabs.setAttribute("role", "tablist");
        for (const [k, label] of [["present", "🎤 " + t("meet.tab_present")], ["listen", "🎧 " + t("meet.tab_listen")]]) {
          const b = btn(label, `meet-tab tab-item${st.tab === k ? " on" : ""}`, () => { st.tab = k; draw(); });
          b.setAttribute("role", "tab");
          b.setAttribute("aria-selected", st.tab === k ? "true" : "false");
          tabs.appendChild(b);
        }
        body.appendChild(tabs);
        if (st.tab === "present") presentTab(m, mine, by);
        else {
          listenTab(m, me);
          const others = new Set((m.agenda || []).filter((x) => x.who !== me).flatMap((x) => x.nodes || []));
          outlinePart(m, others, by, kids, false, moderator, mine, e);
        }
        body.scrollTop = keep;
        return;
      }
      if (mine && m.state !== "ended") entryPart(m, mine, by);
      if (live && (holder || (e && e.who === me))) holderPart(m, e, by, holder);
      outlinePart(m, roots, by, kids, holder, moderator, mine, e, openSet);
      body.scrollTop = keep;
      clearInterval(clock);
      const timeEls = body.querySelectorAll(".meet-time");
      if (timeEls.length && e && e.started) clock = setInterval(() => { for (const x of timeEls) x.textContent = t("meet.time_left", { t: mmss(left(e)) }); }, 1000);
    }

    // the tree, as open as the meeting has it, and the node chosen in it
    function outlinePart(m, roots, by, kids, holder, moderator, mine, e, openSet0) {
      const live = m.state === "live";
      const openSet = openSet0 || new Set([...(m.open || []), ...st.open]);
      const under = new Set();
      const mark = (id) => { under.add(id); for (const c of kids.get(id) || []) mark(c.id); };
      for (const r of roots) mark(r);
      if (!under.has(st.sel)) st.sel = roots.size ? [...roots][0] : null;
      const nodes = st.v.nodes;
      const outline = el("div", "meet-outline");
      const order = [];
      const walk = (n, depth) => {
        order.push(n.id);
        const row = el("div", `meet-row${n.id === st.sel ? " sel" : ""}${n.id === m.cur ? " cur" : ""}${n.state === "done" ? " done" : ""}`);
        row.style.paddingLeft = `${0.3 + depth * 1.1}rem`;
        const k = kids.get(n.id) || [];
        const tw = el("button", "meet-tw");
        tw.append(k.length ? foldMark(openSet.has(n.id)) : "·");
        tw.type = "button";
        if (k.length) tw.addEventListener("click", (ev) => {
          ev.stopPropagation();
          if (holder) act(() => meetOp(openSet.has(n.id) ? "close" : "open", { meeting: mid, node: n.id }));
          else { openSet.has(n.id) ? st.open.delete(n.id) : st.open.add(n.id); draw(); }
        });
        row.appendChild(tw);
        row.appendChild(el("span", "meet-ttl", title(n)));
        for (const c of n.changes || []) row.appendChild(el("span", `badge meet-badge ${c}`, t(CHANGE[c] || "meet.ch_new")));
        if (n.questions) row.appendChild(el("span", "badge meet-badge q", t("meet.questions_n", { n: n.questions })));
        row.addEventListener("click", () => {
          if (holder) act(() => meetOp("go", { meeting: mid, node: n.id }));
          else { st.sel = n.id; st.follow = n.id === m.cur; draw(); }
        });
        outline.appendChild(row);
        if (openSet.has(n.id)) for (const c of k) walk(c, depth + 1);
      };
      for (const n of nodes) if (roots.has(n.id)) walk(n, 0);
      body.appendChild(outline);
      if (holder && e && e.state === "now") {
        // 次へ (2026-12-03): the node's next screen; after its last, the next node
        const nav = el("div", "meet-nav");
        const i = order.indexOf(m.cur);
        const nPages = (id) => (by.get(id) ? window.aizaMeetPages.pages(by.get(id)).length : 1);
        const pg = Math.min(Number(m.page) || 0, nPages(m.cur) - 1);
        const back = pg > 0 ? { node: m.cur, page: pg - 1 } : i > 0 ? { node: order[i - 1], page: nPages(order[i - 1]) - 1 } : null;
        const fwd = pg + 1 < nPages(m.cur) ? { node: m.cur, page: pg + 1 } : i >= 0 && i + 1 < order.length ? { node: order[i + 1], page: 0 } : null;
        for (const [label, to] of [["◀ " + t("meet.back"), back], [t("meet.next") + " ▶", fwd]]) {
          const b = btn(label, "pop-choice", () => act(() => meetOp("go", { meeting: mid, node: to.node, page: to.page })));
          b.disabled = !to;
          nav.appendChild(b);
        }
        if (nPages(m.cur) > 1) nav.appendChild(el("span", "meet-page-no", t("meet.page_of", { k: pg + 1, n: nPages(m.cur) })));
        body.appendChild(nav);
      }
      if (!holder && !st.follow && live) body.appendChild(btn(t("meet.follow_again"), "pop-choice", () => { st.follow = true; draw(); }));
      const n = by.get(st.sel);
      if (n) nodePart(m, n, holder || moderator || !!mine);
    }

    // 🎤 発表する (before the meeting): one's own -- the items chosen from the trees
    // and put in order, their figures and summaries, 持ち物, and the summaries of all
    function presentTab(m, mine, by) {
      const sec = el("div", "meet-tab-body");
      body.appendChild(sec);
      if (!mine) { sec.appendChild(hint(t("meet.present_join_hint"))); return; }
      const pr = el("div", "meet-practice-box");
      pr.appendChild(btn("▶ " + t("meet.practice"), "pop-choice", () => practice(m, mine)));
      pr.appendChild(hint(t("meet.practice_desc")));
      sec.appendChild(pr);
      sec.appendChild(bulkBox(() => prepState(mine).order.slice()));
      prepInline(sec, mine);
      entryPart(m, mine, by, sec);
    }

    // ▶ 練習する (2026-12-02, the user): one's own presentation through,
    // alone, on the whole screen -- the items in order, pressed or 次へ, their summary,
    // figures and links, the minutes' timer. No meeting, no moderator, no agenda: it tells
    // no one and asks nothing of the store (not in the research's record either: the
    // explanation lists what is recorded, and a rehearsal is not among it). No decisions
    // or homework come from it.
    function practice(m, mine) {
      const me = ui.trees.me();
      const ids = (st.prep ? st.prep.order : mine.nodes || []).slice();
      const viewBy = new Map((st.v.nodes || []).map((n) => [n.id, n]));
      const node = (id) => viewBy.get(id) || ui.trees.node(id) || { id, title: id };
      const page = document.createElement("div");
      page.className = "aiza-pop meet-practice";
      const frame = el("div", "meet-prep-frame");
      page.appendChild(frame);
      const top = el("div", "meet-prep-head");
      top.appendChild(marked("span", "meet-prep-title", ICON.open, "▶", ` ${t("meet.practice")} — ${m.title}`));
      const clockEl = el("span", "meet-time meet-practice-time");
      const closeB = btn("✕", "pop-choice meet-small", () => close());
      closeB.setAttribute("aria-label", t("common.close"));
      top.append(clockEl, closeB);
      frame.appendChild(top);
      // the room's screen (2026-12-03, the user): the
      // item open here, as a meeting shows it; let go on closing (or in 2 hours)
      let onScreen = false;
      let mat = null;
      const links = (mine.links || []).filter((l) => /^https?:\/\//.test(l.url || "")).slice(0, 10)
        .map((l) => ({ url: l.url, title: l.title || "", embed: !!l.embed }));
      const shot = () => ({ nodes: ids, cur: ids[cur], page: pg, mode: mat ? "material" : "tree", material: mat, links });
      const PWHY = { meeting: "meet.practice_screen_meeting", other: "meet.practice_screen_other" };
      const screenR = el("div", "meet-controls meet-practice-screen");
      if (ids.length) {
        screenRow(screenR, async (screen) => {
          try {
            const r = await api("/meet/practice", { method: "POST", headers: JSONH, body: JSON.stringify({ action: "pair", screen, ...shot() }) });
            onScreen = true;
            ui.toast(t("meet.paired"));
            return r;
          } catch (e) {
            ui.toast(t(PWHY[e && e.message] || "meet.practice_screen_fail"), { error: true });
            return null;
          }
        }, async () => {
          onScreen = false;
          try { await api("/meet/practice", { method: "POST", headers: JSONH, body: JSON.stringify({ action: "unpair" }) }); } catch (e) { /* the 2 hours */ }
        });
        screenR.appendChild(hint(t("meet.practice_screen_hint")));
        frame.appendChild(screenR);
      }
      async function follow() {
        if (!onScreen) return;
        try { await api("/meet/practice", { method: "POST", headers: JSONH, body: JSON.stringify({ action: "show", ...shot() }) }); }
        catch (e) { onScreen = false; ui.toast(t("meet.practice_screen_gone"), { error: true }); }
      }
      const main = el("div", "meet-practice-main");
      const list = el("div", "meet-practice-list");
      const view = el("div", "meet-practice-view");
      // 次へ・前へ stay put (2026-12-10): below the slide, not after its content --
      // the slide scrolls in its own box when long
      const side = el("div", "meet-practice-side");
      const nav = el("div", "meet-nav meet-practice-nav");
      side.append(view, nav);
      main.append(list, side);
      frame.appendChild(main);
      document.body.appendChild(page);
      let cur = 0;
      const t0 = Date.now();
      const limit = (Number(mine.minutes) || 10) * 60;
      const tick = () => {
        const sec = Math.floor((Date.now() - t0) / 1000);
        clockEl.textContent = t("meet.practice_time", { t: mmss(sec), m: Math.round(limit / 60) });
        clockEl.classList.toggle("over", sec > limit);
      };
      tick();
      const clockT = setInterval(tick, 1000);
      function close() {
        clearInterval(clockT); page.remove(); document.removeEventListener("keydown", onKey, true);
        if (onScreen) { onScreen = false; api("/meet/practice", { method: "POST", headers: JSONH, body: JSON.stringify({ action: "unpair" }) }).catch(() => {}); }
      }
      function onKey(e) {
        if (!page.isConnected || [...document.querySelectorAll(".aiza-pop")].pop() !== page) return;
        if (e.key === "Escape") { e.preventDefault(); close(); }
        else if (e.key === "ArrowRight") { e.preventDefault(); step(1); }
        else if (e.key === "ArrowLeft") { e.preventDefault(); step(-1); }
      }
      document.addEventListener("keydown", onKey, true);
      // 画面分け (2026-12-03): the node's screens as the room's screen cuts them; 次へ goes
      // through them, after the last to the next node
      let pg = 0;
      const full0 = (id) => ui.trees.node(id) || node(id);
      const pagesOf = (id) => window.aizaMeetPages.pages(full0(id));
      function go(i, p) { if (i >= 0 && i < ids.length) { cur = i; pg = p || 0; mat = null; draw2(); follow(); } }
      function step(d) {
        if (!ids.length) return;
        const np = pagesOf(ids[cur]).length;
        if (d > 0) { if (pg + 1 < np) go(cur, pg + 1); else go(cur + 1); }
        else if (pg > 0) go(cur, pg - 1);
        else if (cur > 0) go(cur - 1, pagesOf(ids[cur - 1]).length - 1);
      }
      function showMat(x) { if (onScreen) { mat = x; follow(); draw2(); } }
      async function draw2() {
        list.textContent = "";
        ids.forEach((id, i) => {
          const b = btn(`${i + 1}. ${title(node(id))}`, `meet-practice-item${i === cur ? " on" : ""}`, () => go(i));
          list.appendChild(b);
        });
        view.textContent = "";
        view.scrollTop = 0;
        nav.textContent = "";
        if (!ids.length) { view.appendChild(hint(t("meet.prep_order_empty"))); return; }
        const id = ids[cur];
        const n = node(id);
        const full = ui.trees.node(id);
        const pages = pagesOf(id);
        pg = Math.min(pg, pages.length - 1);
        const here = pages[pg];
        const back = btn("◀ " + t("meet.back"), "pop-choice", () => step(-1));
        back.disabled = cur <= 0 && pg <= 0;
        const next = btn(t("meet.next") + " ▶", "pop-choice", () => step(1));
        next.disabled = cur >= ids.length - 1 && pg >= pages.length - 1;
        nav.append(back, next);
        view.appendChild(el("h3", "meet-node-title", title(n)));
        if (pages.length > 1) view.appendChild(el("p", "meet-page-no", t("meet.page_of", { k: pg + 1, n: pages.length })));
        // its summary: the one published, else one's own AI's draft (the first screen's)
        let sm = n.summary || null;
        if (!here.first) sm = false;
        else if (!sm) {
          if (!st.ex.has(id)) { try { st.ex.set(id, await api(`/meet/explain?node=${encodeURIComponent(id)}`)); } catch (e) { /* none */ } }
          if (ids[cur] !== id) return;
          sm = ((st.ex.get(id) || {}).items || {}).summary || null;
        }
        if (sm) view.appendChild(summaryBox(sm));
        else if (sm !== false) view.appendChild(hint(t("meet.practice_no_summary")));
        const all = (full && full.shows) || [];
        const shows = here.figs.map((f) => ({ ...f, i: all.indexOf(f) })).filter((f) => f.session && IMGX.test(f.file));
        if (shows.length) {
          const grid = el("div", "meet-fig-grid small");
          for (const f of shows) {
            const img = el("img");
            img.loading = "lazy";
            img.alt = f.file;
            img.src = figUrl({ session: f.session, owner: f.owner || me, file: f.file }, me);
            img.addEventListener("click", () => { showMat({ kind: "file", node: id, i: f.i }); bigView(img.src, f.file); });
            grid.appendChild(img);
          }
          view.appendChild(grid);
        }
        (mine.links || []).forEach((l) => {
          const a = marked("a", "pop-choice meet-practice-link", l.embed ? ICON.roomScreen : ICON.openOutside, l.embed ? "🖼" : "↗", " " + l.title);
          a.href = l.url; a.target = "_blank"; a.rel = "noopener";
          const li = links.findIndex((x) => x.url === l.url);
          // on the room's screen: the link there (as a meeting shows it), not a tab here
          a.addEventListener("click", (e) => { if (onScreen && li >= 0) { e.preventDefault(); showMat({ kind: "link", i: li }); } });
          view.appendChild(a);
        });
        if (mat) view.appendChild(btn(t("meet.practice_screen_back"), "pop-choice meet-practice-back", () => { mat = null; follow(); draw2(); }));
      }
      draw2();
    }

    // 🎧 聞く (before the meeting): other people's items, and one's own AI's
    // explanations of them made before it
    function listenTab(m, me) {
      const sec = el("div", "meet-tab-body");
      const pb = el("div", "meet-bulk");
      pb.appendChild(btn("🤖 " + t("meet.prepare_all"), "pop-choice", () => act(async () => {
        const r = await api("/meet/prepare", { method: "POST", headers: JSONH, body: JSON.stringify({ meeting: mid, kind: "explain", others_only: true }) });
        // made before and nothing new since: kept as they are (2026-12-03)
        if (r.queued) ui.toast(t("meet.prepare_queued", { n: r.queued }) + (r.same ? " — " + t("meet.same_n", { n: r.same }) : ""));
        else if (r.same) ui.toast(t("meet.same_n", { n: r.same }));
        else ui.toast(t({ live: "meet.prepare_none_live", none_shown: "meet.prepare_none_shown", no_others: "meet.prepare_none_others" }[r.why] || "meet.prepare_none_nodes"), { error: true });
      })));
      pb.appendChild(hint(t("meet.prepare_desc")));
      sec.appendChild(pb);
      if (!(m.agenda || []).some((x) => x.who !== me && (x.nodes || []).length)) sec.appendChild(hint(t("meet.listen_none")));
      body.appendChild(sec);
    }

    // who presents, in what order
    function agendaPart(m, me, moderator) {
      const sec = el("div", "meet-agenda");
      sec.appendChild(el("div", "meet-sec", t("meet.agenda")));
      const ag = m.agenda || [];
      if (!ag.length) sec.appendChild(hint(t("meet.agenda_empty")));
      ag.forEach((x, i) => {
        const row = el("div", `meet-entry ${x.state}${i === m.turn ? " turn" : ""}`);
        row.appendChild(el("span", "meet-entry-who", `${i + 1}. ${x.who}`));
        row.appendChild(el("span", "meet-entry-meta", `${t("meet.minutes_n", { n: x.minutes + (x.extra || 0) })} · ${t(ENTRY[x.state] || "meet.entry_waiting")}`
          + (x.nodes && x.nodes.length ? ` · ${t("meet.nodes_n", { n: x.nodes.length })}` : "")));
        if (i === m.turn && x.started) row.appendChild(el("span", "meet-time", t("meet.time_left", { t: mmss(left(x)) })));
        if (moderator && m.state !== "ended") {
          const move = (from, to) => {
            const order = ag.map((y) => y.who);
            moveIn(order, from, to);
            return act(() => meetOp("order", { meeting: mid, order }));
          };
          row.appendChild(grip(row, i, () => [...sec.querySelectorAll(":scope > .meet-entry")], (from, to) => move(from, to)));
        }
        sec.appendChild(row);
      });
      if (m.state !== "ended" && !ag.some((x) => x.who === me)) {
        sec.appendChild(btn("＋ " + t("meet.join"), "pop-choice", () => act(async () => { await meetOp("join", { meeting: mid }); st.prepWant = true; })));
        sec.appendChild(hint(t("meet.join_nodes_hint")));
      }
      body.appendChild(sec);
    }

    // the room's screen: its code, 📺 画面につなぐ / 外す (the moderator's, and ▶ 練習する's)
    // 📺 画面をつなぐ (2026-12-10, no code): the open room screens, each its
    // mark and name (and which login opened it); one picked is joined, and
    // its mark and name stay here with 外す
    function screenMark(sc) {
      const m = el("span", "meet-screen-mark", (sc.mark || [])[0]);
      m.dataset.raw = "";   // the screen's mark is its code (an emoji picked for it), not a word of the page
      if (!m.textContent) m.append(ic(ICON.boxBrowser, "📺"));
      if ((sc.mark || [])[1]) m.style.background = sc.mark[1];
      return m;
    }
    function screenRow(row, pair, unpair) {
      const wrap = el("div", "meet-screens");
      const joined = el("div", "meet-screen-joined");
      joined.hidden = true;
      const list = el("div", "meet-screen-list");
      list.hidden = true;
      async function show() {
        list.hidden = false;
        list.textContent = "";
        list.appendChild(hint(t("meet.screen_pick")));
        let got = [];
        try { got = (await api("/meet/screens")).screens || []; } catch (e) { /* none */ }
        if (!got.length) list.appendChild(hint(t("meet.screens_none", { path: "/screen" })));
        for (const sc of got) {
          const b = el("button", "pop-choice meet-screen-item");
          b.type = "button";
          b.append(screenMark(sc), el("span", "meet-screen-name", sc.name || t("meet.screen_unnamed")),
            el("span", "meet-screen-kind", t({ acct: "meet.screen_kind_acct", user: "meet.screen_kind_user" }[sc.kind] || "meet.screen_kind_dom") + (sc.busy ? " · " + t("meet.screen_busy") : "")));
          b.disabled = !!sc.busy;
          b.addEventListener("click", async () => {
            const r = await pair(sc.id);
            if (!r) return;
            list.hidden = true;
            const scr = r.screen || sc;
            joined.textContent = "";
            joined.append(screenMark(scr), el("span", "", t("meet.screen_joined", { screen: scr.name || t("meet.screen_unnamed") })),
              btn(t("meet.unpair"), "pop-choice meet-unpair", async () => { await unpair(); joined.hidden = true; }));
            joined.hidden = false;
          });
          list.appendChild(b);
        }
      }
      wrap.append(btn("📺 " + t("meet.pair"), "pop-choice meet-pair", () => (list.hidden ? show() : (list.hidden = true))),
        btn(t("meet.unpair"), "pop-choice meet-unpair", async () => { await unpair(); joined.hidden = true; }), list, joined);
      row.appendChild(wrap);
      row.appendChild(hint(t("meet.screen_hint", { path: "/screen" })));
    }

    // the moderator: start / end, the controls back, skip, back, extend, the screens
    function moderatorPart(m) {
      const row = el("div", "meet-controls");
      if (m.state === "planned") row.appendChild(btn("▶ " + t("meet.start"), "pop-ok", () => act(() => meetOp("start", { meeting: mid }))));
      if (m.state === "live") {
        const me = ui.trees.me();
        const e = entryOf(m);
        if (m.holder !== me) row.appendChild(btn(t("meet.take"), "pop-choice", () => act(() => meetOp("take", { meeting: mid }))));
        else if (e && e.who !== me) row.appendChild(btn(t("meet.give", { who: e.who }), "pop-choice", () => act(() => meetOp("give", { meeting: mid }))));
        if (e) row.appendChild(btn(t("meet.skip"), "pop-choice", () => act(() => meetOp("skip", { meeting: mid }))));
        if (Number.isInteger(m.turn) ? m.turn > 0 : (m.agenda || []).length) row.appendChild(btn(t("meet.go_back"), "pop-choice", () => act(() => meetOp("back", { meeting: mid }))));
        if (e) row.appendChild(btn(t("meet.extend"), "pop-choice", () => act(() => meetOp("extend", { meeting: mid, minutes: 5 }))));
        row.appendChild(markedBtn(ICON.endMeeting, "■", " " + t("meet.end"), "pop-danger", async () => {
          if (await ui.confirm(t("meet.end_confirm"))) act(() => meetOp("end", { meeting: mid }));
        }));
      }
      if (m.state !== "ended") {
        screenRow(row, async (screen) => {
          try {
            const r = await api("/meet/pair", { method: "POST", headers: JSONH, body: JSON.stringify({ meeting: mid, screen }) });
            ui.toast(t("meet.paired"));
            return r;
          } catch (e) {
            ui.toast(t(e && e.message === "busy" ? "meet.screen_busy_err" : "meet.practice_screen_fail"), { error: true });
            return null;
          }
        }, () => act(() => api("/meet/unpair", { method: "POST", headers: JSONH, body: JSON.stringify({ meeting: mid }) })));
        if (ui.meet.bmPart) ui.meet.bmPart(row, mid, act);
      }
      body.appendChild(row);
    }

    // one's own place: the nodes to show (in order), minutes, links, the screen-share plan
    // In the 発表する tab (host): the minutes, links, share plan and the save of all
    // (the items come from the trees above it); during a meeting, its own section.
    function entryPart(m, mine, by, host) {
      const d = el(host ? "div" : "details", "meet-more meet-mine");
      if (host) d.appendChild(marked("div", "meet-sec", ICON.allItems, "🗂", " " + t("meet.my_items")));
      else { d.open = m.state === "planned"; d.appendChild(marked("summary", "", ICON.allItems, "🗂", " " + t("meet.my_items"))); }
      const minutes = el("input");
      minutes.type = "number";
      minutes.min = "1";
      minutes.max = "180";
      minutes.value = String(mine.minutes);
      d.appendChild(el("label", "meet-label", t("meet.minutes"))).appendChild(minutes);
      const list = el("div", "meet-items");
      const nodesNow = [...(mine.nodes || [])];
      const redrawNodes = () => {
        list.textContent = "";
        nodesNow.forEach((id, i) => {
          const r = el("div", "meet-item");
          r.appendChild(el("span", "meet-ttl", by.has(id) ? title(by.get(id)) : ui.trees.title(id) || id));
          r.appendChild(btn("✕", "pop-choice meet-small meet-remove", () => { nodesNow.splice(i, 1); redrawNodes(); }));
          r.appendChild(grip(r, i, () => [...list.querySelectorAll(":scope > .meet-item")], (from, to) => { moveIn(nodesNow, from, to); redrawNodes(); }));
          list.appendChild(r);
        });
        if (!nodesNow.length) list.appendChild(hint(t("meet.join_nodes_hint")));
      };
      if (!host) {
        redrawNodes();
        d.appendChild(el("div", "meet-sec", t("meet.my_nodes")));
        d.appendChild(list);
      }
      d.appendChild(el("div", "meet-sec", t("meet.links")));
      const links = (mine.links || []).map((l) => ({ ...l }));
      const linkList = el("div", "meet-items");
      const redrawLinks = () => {
        linkList.textContent = "";
        links.forEach((l, i) => {
          const r = el("div", "meet-item");
          r.appendChild(marked("span", "meet-ttl", l.embed ? ICON.roomScreen : ICON.openOutside, l.embed ? "🖼" : "↗", " " + l.title));
          r.appendChild(btn("✕", "pop-choice meet-small", () => { links.splice(i, 1); redrawLinks(); }));
          linkList.appendChild(r);
        });
      };
      redrawLinks();
      d.appendChild(linkList);
      const lt = el("input");
      lt.placeholder = t("meet.link_title");
      const lu = el("input");
      lu.placeholder = "https://…";
      lu.type = "url";
      d.append(lt, lu, btn("＋ " + t("meet.add_link"), "pop-choice", async () => {
        const url = lu.value.trim();
        if (!/^https?:\/\//.test(url)) { lu.focus(); return; }
        let embed = false;
        try { embed = !!(await api("/meet/link-check", { method: "POST", headers: JSONH, body: JSON.stringify({ url }) })).embed; } catch (e) { /* not known: a tab of its own */ }
        links.push({ title: lt.value.trim() || url, url, embed });
        lt.value = lu.value = "";
        redrawLinks();
      }));
      d.appendChild(hint(t("meet.link_hint")));
      if (!host) for (const id of mine.nodes || []) if (by.has(id)) figPart(d, by, by.get(id));
      const share = el("input");
      share.value = mine.share || "";
      share.placeholder = t("meet.share_placeholder");
      d.appendChild(el("label", "meet-label", t("meet.share_plan"))).appendChild(share);
      d.appendChild(btn(t("meet.save_items"), "pop-ok", () => act(async () => {
        const nodes = host && st.prep ? st.prep.order.slice() : nodesNow;
        await meetOp("entry", { meeting: mid, minutes: Number(minutes.value) || mine.minutes, nodes, links, share: share.value.trim() });
        if (host) { st.prep = null; st.figOpen = null; ui.toast(t("meet.prep_saved", { n: nodes.length })); }
      })));
      if (mine.state === "waiting") {
        d.appendChild(btn(t("meet.leave"), "pop-choice", () => act(() => meetOp("leave", { meeting: mid }))));
        d.appendChild(hint(t("meet.leave_hint")));
      }
      (host || body).appendChild(d);
    }

    // 図の候補 (2026-12-01): the figures, tables and images in the outboxes of
    // the sessions linked on a node of one's own and under it (one's own, and
    // other people's shared with this presenter; never the Email box, never a
    // node not shared with the lab: only the meeting's nodes are walked).
    // Made when 持ち物 is open, before the meeting; chosen with a check, put
    // in order, kept on the node (its 「会議で見せる」 list).
    const FIG = /\.(png|jpe?g|gif|webp|svg|pdf|csv|tsv)$/i;
    const IMGX = /\.(png|jpe?g|gif|webp|svg)$/i;
    const mine0 = (m) => ((m.agenda || []).find((x) => x.who === ui.trees.me()) || {}).nodes;
    const figKey = (f) => `${f.owner}/${f.session}/${f.file}`;
    const figUrl = (f, me) => f.owner === me
      ? `${window.aizaBase}/agents/api/sessions/${encodeURIComponent(f.session)}/files/${encodeURIComponent(f.file)}`
      : `${window.aizaBase}/agents/api/shared/${encodeURIComponent(f.owner)}/sessions/${encodeURIComponent(f.session)}/files/${encodeURIComponent(f.file)}?meet=1`;
    const underIds = (by, id) => {
      const out = [];
      const walk = (x) => { if (out.includes(x)) return; out.push(x); for (const n of by.values()) if (n.parent === x) walk(n.id); };
      walk(id);
      return out;
    };
    // the sessions linked under a node that this viewer may read: [{sid, owner, mine, node}]
    const sessionsUnder = (by, id) => {
      const seen = new Set();
      const out = [];
      for (const x of underIds(by, id)) {
        const s = ui.trees.sessionOf(x);
        if (!s || !s.may || seen.has(s.sid)) continue;
        seen.add(s.sid);
        out.push(Object.assign({ node: x }, s));
      }
      return out;
    };
    // 図と枝 (2026-12-03, the user with the aiza 担当): the figures of the sessions under a
    // node -- linked there now, or that held a node there before (n.held) -- with when they
    // came in; [{session, owner, file, mtime, node: the node its session is on}]
    async function rawFigs(by, id) {
      if (st.figs.has(id)) return st.figs.get(id);
      if (ui.trees.ensureHeld) await ui.trees.ensureHeld(false);      // the list brings only who holds a node now
      const ss = sessionsUnder(by, id);
      const have = new Set(ss.map((s) => `${s.owner}/${s.sid}`));
      for (const x of underIds(by, id)) {
        for (const h of ui.trees.heldOf(x)) {
          if (!h.may || have.has(`${h.owner}/${h.sid}`)) continue;
          have.add(`${h.owner}/${h.sid}`);
          ss.push(Object.assign({ node: x }, h));
        }
      }
      const use = ss.slice(0, 20);
      const lists = await Promise.all(use.map(async (s) => {
        try {
          if (s.mine) return ((await api(`/meet/files?session=${encodeURIComponent(s.sid)}`)).files || []).map((f) => ({ file: f.file, mtime: f.mtime }));
          return ((await api(`/shared/${encodeURIComponent(s.owner)}/sessions/${encodeURIComponent(s.sid)}/outbox-dirs?meet=1`)).files || [])
            .map((f) => ({ file: f.name, mtime: f.mtime }));
        } catch (e) { if (e.unlockRequired) st.figsLocked = e.unlockTier || "root"; return []; }
      }));
      const out = [];
      const seen = new Set();
      use.forEach((s, i) => {
        for (const f of lists[i] || []) {
          if (!FIG.test(f.file) || seen.has(`${s.owner}/${s.sid}/${f.file}`)) continue;
          seen.add(`${s.owner}/${s.sid}/${f.file}`);
          out.push({ session: s.sid, owner: s.owner, file: f.file, mtime: typeof f.mtime === "number" ? f.mtime : null, node: s.node });
        }
      });
      st.figs.set(id, out);
      return out;
    }
    // the top of the presented tree a node is in (the figures are placed among its nodes)
    const topOf = (by, id) => { let x = id; for (let i = 0; i < 60 && by.has(x) && by.has(by.get(x).parent); i++) x = by.get(x).parent; return x; };
    // where each goes: the presenter's own choice, the session's links then, their AI's, else its session's node
    async function figPlaces(by, top) {
      const raw = await rawFigs(by, top);
      if (!st.place.has(top)) {
        let places = {};
        try { places = (await api("/meet/figs", { method: "POST", headers: JSONH, body: JSON.stringify({ root: top, figs: raw.slice(0, 500) }) })).places || {}; } catch (e) { /* their own nodes */ }
        st.place.set(top, places);
      }
      const places = st.place.get(top);
      return raw.map((f) => Object.assign({}, f, { at: (places[figKey(f)] || {}).node || f.node, by: (places[figKey(f)] || {}).by || "linked" }));
    }
    // a node's candidates: the ones placed on it first, those of the nodes under it after (folded)
    async function figCandidates(by, id) {
      const me = ui.trees.me();
      const all = await figPlaces(by, topOf(by, id));
      const under = new Set(underIds(by, id));
      const own = all.filter((f) => f.at === id);
      const below = all.filter((f) => f.at !== id && under.has(f.at));
      if (!st.figs.has("counted:" + id)) {
        st.figs.set("counted:" + id, true);
        // for the research: how many, how many from other people (no names, no files)
        const n = own.concat(below);
        api("/meet/deck", { method: "POST", headers: JSONH, body: JSON.stringify({ node: id, candidates: n.length,
          others: n.filter((f) => f.owner !== me).length }) }).catch(() => {});
      }
      return { own, below };
    }
    // 「別の枝へ」 (the figure's ⋯): a node of the presented tree, or back to where it goes by itself
    async function moveFig(by, f) {
      const top = topOf(by, f.node);
      const opts = underIds(by, top).map((x) => {
        let d = 0;
        for (let p = by.get(x); p && p.id !== top && d < 20; p = by.get(p.parent)) d++;
        return { value: x, label: "\u3000".repeat(d) + title(by.get(x)) };
      });
      const r = await ui.ask({ title: t("meet.fig_move_title"), text: f.file, ok: t("meet.fig_move_ok"),
        fields: [{ name: "node", label: t("meet.fig_move_label"), type: "select", value: f.at,
          options: opts.concat(f.by === "me" ? [{ value: "", label: t("meet.fig_move_auto") }] : []) }] });
      if (!r || r.node === f.at) return false;
      await api("/meet/figs", { method: "POST", headers: JSONH, body: JSON.stringify({ op: "move",
        fig: { owner: f.owner, session: f.session, file: f.file, mtime: f.mtime }, node: r.node || null }) });
      st.place.delete(top);
      return true;
    }
    const byOfView = () => new Map((st.v.nodes || []).map((x) => [x.id, x]));
    function figPart(d, by, n) {
      const me = ui.trees.me();
      const box = el("details", "meet-more meet-figs");
      box.appendChild(marked("summary", "", ICON.roomScreen, "🖼", " " + t("meet.figs_of", { t: title(n) })));
      const inner = el("div");
      box.appendChild(inner);
      const full = ui.trees.node(n.id);
      if (!st.pick.has(n.id)) {
        st.pick.set(n.id, ((full && full.shows) || []).filter((s) => s.by === me)
          .map((s) => ({ session: s.session, owner: s.owner || me, file: s.file })));
      }
      const pick = st.pick.get(n.id);
      // 選ぶ型's band for this node's figures (ui.pick.band): one at a time
      const picking = () => !!(st.figBand && st.figBand.node === n.id && ui.pick.active() === st.figBand);
      let lastGot = null;
      const startPicking = () => {
        if (picking()) return;
        st.figBand = ui.pick.band({ what: t("ui.pick_figs"), count: () => pick.length, scope: inner,
                                    onEnd: () => { st.figBand = null; if (lastGot && inner.isConnected) fill(lastGot); } });
        st.figBand.node = n.id;
      };
      const fill = (got) => {
        lastGot = got;
        const cands = got.own.concat(got.below);
        inner.textContent = "";
        inner.appendChild(hint(t("meet.figs_hint")));
        if (!cands.length) { inner.appendChild(hint(t("meet.figs_none"))); return; }
        let grid = el("div", "meet-fig-grid");
        if (!got.own.length) inner.appendChild(hint(t("meet.figs_none_here")));
        const tiles = got.own.concat(got.below.length ? [null] : [], got.below);
        for (const f of tiles) {
          if (f === null) {
            // the figures of the nodes under it, folded, after its own
            inner.appendChild(grid);
            const fold = el("details", "meet-more meet-figs-below");
            fold.appendChild(el("summary", "", t("meet.figs_below", { n: got.below.length })));
            if (!got.own.length) fold.open = true;
            inner.appendChild(fold);
            grid = el("div", "meet-fig-grid");
            fold.appendChild(grid);
            continue;
          }
          // 選ぶ型 (ui.pick, 2026-12-05): a long press starts picking (the band, a check on each)
          // and picks it; while picking a tap picks or drops, else it opens it full size. A picked
          // one: the frame and ✓ with its place (no check outside the picking: 2026-12-02, the user).
          const on = pick.findIndex((p) => figKey(p) === figKey(f));
          const c = el("div", `meet-fig${picking() ? " pick-on" : ""}`);
          c.setAttribute("role", "button");
          c.tabIndex = 0;
          c.title = t("meet.figs_press");
          const toggle = () => {
            touched();
            const i = pick.findIndex((p) => figKey(p) === figKey(f));
            if (i < 0) pick.push({ session: f.session, owner: f.owner, file: f.file });
            else pick.splice(i, 1);
            if (st.figBand) st.figBand.update();
            fill(got);
          };
          const url = figUrl(f, me);
          const openIt = () => (IMGX.test(f.file) ? bigView(url, f.file) : window.open(url, "_blank", "noopener"));
          ui.pick.press(c, {
            onLong: () => { startPicking(); toggle(); },
            onTap: () => (picking() ? toggle() : openIt()),
          });
          ui.pick.mark(c, on >= 0, on + 1);
          ui.pick.check(c, on >= 0);
          // 🤖: the AI picked it (its why on ⓘ), until the presenter touches this node's figures
          const ai = st.ai.get(n.id);
          if (ai && ai.why.has(figKey(f))) {
            const mk = marked("span", "meet-fig-ai", ICON.ai, "🤖");
            mk.dataset.tip = t("meet.fig_ai_why", { why: ai.why.get(figKey(f)) || "" });
            c.appendChild(mk);
          }
          if (IMGX.test(f.file)) { const img = el("img"); img.loading = "lazy"; img.draggable = false; img.src = url; img.alt = f.file; c.appendChild(img); }
          else c.appendChild(marked("span", "meet-fig-doc", ICON.file, "📄"));
          c.appendChild(el("span", "meet-fig-name", (f.owner === me ? f.file : `${f.file} (${f.owner})`)
            + (f.at !== n.id ? ` → ${title(by.get(f.at) || { id: f.at, title: f.at })}` : "")));
          // ⋯ 別の枝へ (not a press on the figure)
          const more = btn("⋯", "meet-fig-more", () => act(async () => { if (await moveFig(by, f)) { st.figs.delete("counted:" + n.id); fill(await figCandidates(by, n.id)); } }));
          more.title = t("meet.fig_move_title");
          more.setAttribute("aria-label", t("meet.fig_move_title"));
          for (const ev of ["pointerdown", "pointerup", "click", "keydown"]) more.addEventListener(ev, (e) => e.stopPropagation());
          c.appendChild(more);
          grid.appendChild(c);
        }
        if (!grid.isConnected) inner.appendChild(grid);
        if (pick.length) {
          inner.appendChild(el("div", "meet-sec", t("meet.figs_order")));
          // 画面分け (2026-12-03): the screens they go on, as the room's screen cuts them;
          // 「ここで次の画面」 on a figure starts a screen there (or takes that away)
          const P = window.aizaMeetPages;
          const others = ((full && full.shows) || []).filter((x) => x.by !== me && P.IMG.test(x.file)).length;
          const nImg = pick.filter((x) => P.IMG.test(x.file)).length + others;
          const nPts = P.points(full).length;
          const set = st.brk.get(n.id);
          const brk = Array.isArray(set) ? set : set === "auto" || !Array.isArray(full && full.breaks)
            ? P.autoBreaks(nImg, nPts) : full.breaks.filter((x) => x < nImg);
          const auto = set === "auto" || (set === undefined && !Array.isArray(full && full.breaks));
          let k = 0, screen = 1;
          inner.appendChild(el("div", "meet-page-head", t("meet.page_first")));
          pick.forEach((p, i) => {
            const isImg = P.IMG.test(p.file);
            const at = k;
            if (isImg && brk.includes(at)) inner.appendChild(el("div", "meet-page-head", t("meet.page_n", { k: ++screen })));
            const r = el("div", "meet-item");
            r.appendChild(el("span", "meet-ttl", `${i + 1}. ${p.file}${p.owner !== me ? ` (${p.owner})` : ""}`));
            if (isImg) {
              const on = brk.includes(at);
              r.appendChild(btn(on ? t("meet.page_break_off") : t("meet.page_break"), `pop-choice meet-small meet-break${on ? " on" : ""}`, () => {
                st.brk.set(n.id, on ? brk.filter((x) => x !== at) : [...brk, at].sort((a, b) => a - b));
                fill(got);
              }));
              k++;
            }
            r.classList.add("meet-fig-row");
            r.appendChild(grip(r, i, () => [...inner.querySelectorAll(":scope > .meet-fig-row")], (from, to) => { touched(); moveIn(pick, from, to); fill(got); }));
            inner.appendChild(r);
          });
          if (auto) inner.appendChild(hint(t("meet.breaks_auto_note")));
          else inner.appendChild(el("div", "meet-item")).appendChild(btn(t("meet.breaks_auto"), "pop-choice meet-small", () => { st.brk.set(n.id, "auto"); fill(got); }));
        }
        if (st.ai.has(n.id)) inner.appendChild(marked("p", "meet-hint meet-fig-ai-hint", ICON.ai, "🤖", " " + t("meet.fig_ai_unsaved")));
        inner.appendChild(btn(t("meet.figs_save"), "pop-ok", () => act(async () => {
          await withUnlockRetry(() => api("/meet/deck", { method: "POST", headers: JSONH, body: JSON.stringify(Object.assign({ node: n.id, set: pick }, aiCounts())) }));
          st.ai.delete(n.id);
          if (st.aiAll) delete st.aiAll[n.id];
          aiFrom = null;
          // saved: the 🤖 marks and the hint go (here and on the item's row)
          const row = box.closest(".meet-prep-row");
          for (const x of [...inner.querySelectorAll(".meet-fig-ai, .meet-fig-ai-hint"), ...(row ? row.querySelectorAll(".meet-prep-row-head .meet-fig-ai") : [])]) x.remove();
          if (st.brk.has(n.id)) {
            const b = st.brk.get(n.id);
            await api("/meet/deck", { method: "POST", headers: JSONH, body: JSON.stringify({ node: n.id, breaks: b === "auto" ? null : b }) });
            st.brk.delete(n.id);
          }
          st.pick.delete(n.id);
          ui.trees.reload();
          ui.toast(t("meet.figs_saved", { n: pick.length }));
        })));
      };
      // 図を選ぶ (2026-12-06): no figure chosen by the presenter yet and their AI picked some (made
      // with the summary): it starts from those, each marked 🤖, until the presenter touches them;
      // the room shows them only once saved. Touched: the AI never picks for it again.
      let aiFrom = null;    // the AI's picks it started from (for the research's counts)
      const touched = () => {
        const ai = st.ai.get(n.id);
        if (!ai || ai.touched) return;
        ai.touched = true;
        api("/meet/figpick", { method: "POST", headers: JSONH, body: JSON.stringify({ node: n.id }) }).catch(() => {});
      };
      const aiCounts = () => {
        if (!aiFrom) return {};
        const now = new Set(pick.map(figKey));
        const was = new Set(aiFrom);
        return { ai_picked: was.size, ai_changed: [...was].filter((k) => !now.has(k)).length + [...now].filter((k) => !was.has(k)).length };
      };
      const fromAi = async () => {
        if (pick.length || st.ai.has(n.id)) { if (st.ai.has(n.id)) aiFrom = st.ai.get(n.id).from; return; }
        let ex = st.ex.get(n.id);
        if (!ex || !ex.figpick) { try { ex = await api(`/meet/explain?node=${encodeURIComponent(n.id)}`); st.ex.set(n.id, ex); } catch (e) { return; } }
        const fp = ex.figpick;
        if (!fp || fp.touched || !(fp.picks || []).length || pick.length) return;
        for (const p of fp.picks) pick.push({ session: p.session, owner: p.owner || me, file: p.file });
        aiFrom = pick.map(figKey);
        st.ai.set(n.id, { why: new Map(fp.picks.map((p) => [figKey(Object.assign({ owner: me }, p)), p.why])), from: aiFrom, touched: false });
      };
      const go = async () => {
        if (box.dataset.loaded) return;
        box.dataset.loaded = "1";
        inner.textContent = t("meet.figs_loading");
        await fromAi();
        fill(await figCandidates(by, n.id));
        if (st.figsLocked) {
          // root's and the host's chats: their files come once the window is open
          const b = btn("🔓 " + t("meet.figs_locked"), "pop-choice", async () => {
            try { await ensureUnlocked(st.figsLocked); } catch (e) { fail(e); return; }
            st.figsLocked = null;
            st.figs.clear();
            st.place.clear();
            st.ex.delete(n.id);
            b.remove();
            delete box.dataset.loaded;
            go();
          });
          box.appendChild(b);
        }
      };
      box.addEventListener("toggle", () => { if (box.open) go(); });
      // before the meeting they are made at once (予定の会議に入れたとき・持ち物を開いたとき)
      if (st.figOpen === null) st.figOpen = new Set(st.v.meeting.state === "planned" ? (mine0(st.v.meeting) || []) : []);
      if (st.figOpen.has(n.id)) { box.open = true; go(); }
      box.addEventListener("toggle", () => { if (box.open) st.figOpen.add(n.id); else st.figOpen.delete(n.id); });
      d.appendChild(box);
    }

    // 発表の準備 (the deployment notes, 2026-12-01, the user): a page of the whole screen. The trees used are chosen first
    // (＋ 木を足す, from the trees shared with the lab, any number); each is
    // opened and its items checked (an item not shared with the lab is not
    // shown). 発表内容 (right; below on a phone): the checked items, in the
    // trees' order when checked, moved by the handle ⠿ (grip), one list
    // across the trees; each row opens its figures and its summary. Saved,
    // it is one's entry's nodes, as before.
    const PREP_MAX = 20;      // the store's MEET_ENTRY_NODES
    // 要約を全部 (2026-12-02, the user): each item's
    // one-page summary drafted by one's AI, one after another; how far (n/all), the
    // ones not made with why, and 止める. No items: the same reason as 解説の作り置き.
    // Shown in the panel's 持ち物 and at the top of the 発表の準備 page (one run for both).
    const BULK_POLL_MS = 4000;
    const BULK_WAIT_MS = 15 * 60 * 1000;
    const bulkViews = new Set();
    let run = null;
    const WHY = { ai: () => t("meet.bulk_why_ai"), host_login: () => t("meet.bulk_why_host_login"), empty: () => t("meet.bulk_why_empty"), live: () => t("meet.bulk_why_live"),
      not_visible: () => t("meet.bulk_why_not_visible"), stopped: () => t("meet.bulk_why_stopped"), timeout: () => t("meet.bulk_why_timeout") };
    const whyText = (f) => (f.why === "error" || !WHY[f.why] ? t("meet.bulk_why_error", { err: f.err || f.why || "" }) : WHY[f.why]());
    const nodeTitle = (id) => { const n = (st.v.nodes || []).find((x) => x.id === id) || ui.trees.node(id); return n ? title(n) : id; };
    function bulkBox(getIds) {
      const b = el("div", "meet-bulk");
      b.ids = getIds;
      bulkViews.add(b);
      drawBulkIn(b);
      return b;
    }
    function drawBulkIn(b, msg) {
      b.textContent = "";
      const go = btn("🖥 " + t("meet.bulk_make"), "pop-choice", () => runBulk(b));
      go.disabled = !!(run && run.going);
      b.appendChild(go);
      if (run && run.going) b.appendChild(btn(t("meet.bulk_stop"), "pop-choice", () => stopBulk()));
      b.appendChild(hint(t("meet.bulk_desc")));
      if (msg) b.appendChild(window.aizaI18n.fill(el("p", "meet-hint"), msg));
      if (!run) return;
      b.appendChild(el("div", "meet-bulk-progress", t("meet.bulk_progress", { n: run.done, total: run.total })
        + (run.going ? "" : run.stopped ? " — " + t("meet.bulk_stopped") : " — " + t("meet.bulk_finished"))));
      if (run.same.length) b.appendChild(el("div", "meet-bulk-fail", t("meet.bulk_same") + ": " + run.same.map(nodeTitle).join("、")));
      if (run.failed.length) {
        b.appendChild(el("div", "meet-sec", t("meet.bulk_failed")));
        for (const f of run.failed) b.appendChild(el("div", "meet-bulk-fail", `${nodeTitle(f.id)} — ${whyText(f)}`));
      }
    }
    function drawBulk() {
      for (const b of [...bulkViews]) {
        if (!b.isConnected) { bulkViews.delete(b); continue; }
        drawBulkIn(b);
      }
    }
    const explained = async (id) => { try { return await api(`/meet/explain?node=${encodeURIComponent(id)}`); } catch (e) { return null; } };
    async function runBulk(b) {
      if (run && run.going) return;
      const ids = b.ids();
      if (!ids.length) { run = null; drawBulk(); drawBulkIn(b, t("meet.prepare_none_nodes")); return; }
      if (st.v.meeting.state === "live") { run = null; drawBulk(); drawBulkIn(b, t("meet.prepare_none_live_summary")); return; }
      // one made before is added to, not made again (2026-12-03): what it lacks and what
      // is new since; with neither, the AI is not asked (変わりなし). 要点 one changed stay.
      const me = { going: true, stopped: false, total: ids.length, done: 0, failed: [], same: [], asked: new Map() };
      run = me;
      drawBulk();
      const sent = new Set();
      for (const id of ids) {
        if (me.stopped) break;
        sent.add(id);
        // what it had before (a draft or a failure is new once its time changes)
        const ex0 = await explained(id);
        const before = { s: ((ex0 && (ex0.items.summary || (ex0.locked || {}).summary)) || {}).ts || 0, f: (((ex0 && ex0.failed) || {}).summary || {}).ts || 0,
          same: ((ex0 && ex0.same) || {}).summary || 0 };
        try {
          const r = await api("/meet/explain", { method: "POST", headers: JSONH,
            body: JSON.stringify({ node: id, kind: "summary", others: await summaryOthers(id), figs: await summaryFigs(id) }) });
          if (r.after_meeting) me.failed.push({ id, why: "live" });
          else if (r.same) { me.done++; me.same.push(id); }
          else me.asked.set(id, before);
        } catch (e) { me.failed.push({ id, why: "error", err: e.message }); }
        if (run === me) drawBulk();
      }
      const until = Date.now() + BULK_WAIT_MS;
      while (me.asked.size && !me.stopped && Date.now() < until && box.isConnected) {
        await new Promise((r) => setTimeout(r, BULK_POLL_MS));
        for (const [id, before] of [...me.asked]) {
          const ex = await explained(id);
          if (!ex) continue;
          st.ex.set(id, ex);
          const sv = (ex.items.summary || (ex.locked || {}).summary || {}).ts || 0, f = (ex.failed || {}).summary;
          if (sv > before.s) { me.done++; me.asked.delete(id); }
          else if (((ex.same || {}).summary || 0) > before.same) { me.done++; me.same.push(id); me.asked.delete(id); }
          else if (f && f.ts > before.f) { me.failed.push({ id, why: f.why }); me.asked.delete(id); }
        }
        if (run === me) drawBulk();
      }
      for (const id of me.asked.keys()) me.failed.push({ id, why: me.stopped ? "stopped" : "timeout" });
      for (const id of ids) if (!sent.has(id)) me.failed.push({ id, why: "stopped" });
      me.asked.clear();
      me.going = false;
      if (run === me) drawBulk();
    }
    function stopBulk() {
      if (!run || !run.going) return;
      run.stopped = true;
      // the ones not begun yet come off the queue (one being made may still finish)
      for (const id of run.asked.keys()) {
        api("/meet/explain", { method: "POST", headers: JSONH, body: JSON.stringify({ node: id, kind: "summary", cancel: true }) }).catch(() => {});
      }
      drawBulk();
    }
    // The items one presents, chosen from the trees and put in order (the 発表する tab;
    // until 2026-12-02 a page of its own over the panel). What is chosen and not saved
    // yet stays across the panel's redraws (st.prep), until 持ち物を保存.
    function labTrees() {
      const lab = ui.trees.labNodes();
      const byId = new Map(lab.map((n) => [n.id, n]));
      const kids = new Map();
      for (const n of lab) {
        const p = byId.has(n.parent) ? n.parent : null;
        if (!kids.has(p)) kids.set(p, []);
        kids.get(p).push(n);
      }
      for (const v of kids.values()) v.sort((a, b) => (a.order || 0) - (b.order || 0) || (a.created_ts || 0) - (b.created_ts || 0));
      const rootOf = (id) => { let n = byId.get(id); for (let i = 0; n && i < 60 && byId.has(n.parent); i++) n = byId.get(n.parent); return n ? n.id : null; };
      return { lab, byId, kids, rootOf };
    }
    function prepState(mine) {
      if (st.prep) return st.prep;
      const { byId, rootOf } = labTrees();
      const order = [...((mine && mine.nodes) || [])].filter((id) => byId.has(id));
      const saved = JSON.stringify(order);
      const trees = [];
      const addTree = (r) => { if (r && !trees.includes(r)) trees.push(r); };
      for (const id of order) addTree(rootOf(id));
      const add = st.prepAdd;
      st.prepAdd = null;
      if (add && byId.has(add)) { addTree(rootOf(add)); if (!order.includes(add)) order.push(add); }
      const opened = new Set();
      for (const id of order) { let n = byId.get(byId.get(id) && byId.get(id).parent); for (let i = 0; n && i < 60; i++) { opened.add(n.id); n = byId.get(n.parent); } }
      for (const r of trees) opened.add(r);
      st.prep = { order, saved, trees, opened };
      return st.prep;
    }
    function prepInline(host, mine) {
      const me = ui.trees.me();
      const { lab, byId, kids, rootOf } = labTrees();
      const P = prepState(mine);
      const { order, trees, opened } = P;
      const addTree = (r) => { if (r && !trees.includes(r)) trees.push(r); };
      // a node's place in the trees as they are listed: the order a check goes in
      const rank = () => {
        const out = new Map();
        let i = 0;
        const walk = (n) => { out.set(n.id, i++); for (const c of kids.get(n.id) || []) walk(c); };
        for (const r of trees) if (byId.has(r)) walk(byId.get(r));
        return out;
      };
      const count = el("div", "meet-prep-count");
      const main = el("div", "meet-prep-main");
      const left = el("div", "meet-prep-trees");
      const right = el("div", "meet-prep-order");
      main.append(left, right);
      host.append(count, main);
      function check(id, on) {
        const i = order.indexOf(id);
        if (on && i < 0) {
          if (order.length >= PREP_MAX) { ui.toast(t("meet.prep_max", { n: PREP_MAX }), { error: true }); drawTrees(); return; }
          const rk = rank();
          const r = rk.get(id);
          // after the last one above it in the trees (kept where moved by hand)
          let at = 0;
          order.forEach((x, j) => { if ((rk.get(x) ?? -1) < r) at = j + 1; });
          order.splice(at, 0, id);
        }
        if (!on && i >= 0) order.splice(i, 1);
        drawAll();
      }
      function drawTrees() {
        left.textContent = "";
        left.appendChild(el("div", "meet-sec", t("meet.prep_trees")));
        if (!trees.length) left.appendChild(hint(t("meet.prep_no_trees")));
        for (const r of trees) {
          const rn = byId.get(r);
          if (!rn) continue;
          const tb = el("div", "meet-prep-tree");
          const head = el("div", "meet-prep-tree-head");
          head.appendChild(marked("span", "meet-ttl", ICON.workTree, "🌳", " " + title(rn)));
          head.appendChild(btn(t("meet.prep_remove_tree"), "pop-choice meet-small", async () => {
            const inIt = order.filter((id) => rootOf(id) === r);
            if (inIt.length && !(await ui.confirm(t("meet.prep_remove_tree_confirm", { n: inIt.length })))) return;
            trees.splice(trees.indexOf(r), 1);
            for (const id of inIt) order.splice(order.indexOf(id), 1);
            drawAll();
          }));
          tb.appendChild(head);
          const walk = (n, depth) => {
            const row = el("div", `meet-prep-node pick-on${n.state === "done" ? " done" : ""}`);
            row.style.paddingLeft = `${0.2 + depth * 1.1}rem`;
            const k = kids.get(n.id) || [];
            const tw = el("button", "meet-tw");
            tw.append(k.length ? foldMark(opened.has(n.id)) : "·");
            tw.type = "button";
            if (k.length) tw.addEventListener("click", () => { opened.has(n.id) ? opened.delete(n.id) : opened.add(n.id); drawTrees(); });
            // 選ぶ型 (ui.pick, 2026-12-05): a screen made for picking, so always picking -- the
            // check shows, a tap or a long press picks or drops, a picked one has the frame and ✓
            // with its place in the order
            const at = order.indexOf(n.id);
            const lb = el("div", "meet-prep-check");
            lb.setAttribute("role", "checkbox");
            lb.setAttribute("aria-checked", at >= 0 ? "true" : "false");
            lb.tabIndex = 0;
            lb.appendChild(el("span", "meet-ttl", title(n)));
            ui.pick.check(lb, at >= 0);
            const flip = () => check(n.id, !order.includes(n.id));
            ui.pick.press(lb, { onLong: flip, onTap: flip });
            lb.classList.add("pick-on");
            ui.pick.mark(row, at >= 0, at + 1);
            row.append(tw, lb);
            tb.appendChild(row);
            if (opened.has(n.id)) for (const c of k) walk(c, depth + 1);
          };
          walk(rn, 0);
          left.appendChild(tb);
        }
        // ＋ 木を足す: the roots shared with the lab, not yet here
        const add = el("details", "meet-more meet-prep-add");
        add.appendChild(marked("summary", "", ICON.add, "＋", " " + t("meet.prep_add_tree")));
        const cand = (kids.get(null) || []).filter((n) => !trees.includes(n.id));
        if (!cand.length) add.appendChild(hint(t("meet.prep_no_more_trees")));
        for (const n of cand) {
          const who = n.owner && n.owner !== me ? ` (${n.owner})` : "";
          add.appendChild(markedBtn(ICON.workTree, "🌳", ` ${title(n)}${who}`, "pop-choice", () => { addTree(n.id); opened.add(n.id); drawTrees(); }));
        }
        left.appendChild(add);
      }
      function drawOrder() {
        right.textContent = "";
        right.appendChild(el("div", "meet-sec", t("meet.prep_order")));
        // 🤖 the items whose figures the AI picked and the presenter has not saved (GET /meet/figpick)
        if (st.aiAll === null) {
          st.aiAll = {};
          api("/meet/figpick").then((r) => { st.aiAll = r.nodes || {}; if (right.isConnected) drawOrder(); }).catch(() => {});
        }
        const unsaved = order.filter((id) => st.aiAll[id]);
        if (unsaved.length) {
          right.appendChild(marked("p", "meet-hint", ICON.ai, "🤖", " " + t("meet.fig_ai_unsaved_n", { n: unsaved.length })));
          right.appendChild(btn("🤖 " + t("meet.fig_ai_save_all"), "pop-choice meet-fig-ai-save", () => act(async () => {
            for (const id of unsaved) {
              const ps = (st.aiAll[id] || {}).picks || [];
              await withUnlockRetry(() => api("/meet/deck", { method: "POST", headers: JSONH, body: JSON.stringify({ node: id,
                set: ps.map((p) => ({ session: p.session, owner: p.owner, file: p.file })), ai_picked: ps.length, ai_changed: 0 }) }));
              delete st.aiAll[id];
              st.ai.delete(id);
              st.pick.delete(id);
            }
            ui.trees.reload();
            ui.toast(t("meet.fig_ai_saved_all", { n: unsaved.length }));
            drawOrder();
          })));
        }
        count.textContent = t("meet.prep_count", { n: order.length, max: PREP_MAX });
        if (!order.length) right.appendChild(hint(t("meet.prep_order_empty")));
        const treeBy = new Map(lab.map((n) => [n.id, n]));
        const viewBy = new Map((st.v.nodes || []).map((n) => [n.id, n]));
        order.forEach((id, i) => {
          const n = byId.get(id);
          const row = el("details", "meet-more meet-prep-row");
          const sum = el("summary", "meet-prep-row-head");
          // ▸/▾ at the left: whether it opens (the tree's rows' mark)
          const tw = marked("span", "meet-tw", ICON.foldClosedSmall, "▸");
          sum.appendChild(tw);
          const rt = rootOf(id);
          sum.appendChild(el("span", "meet-ttl", `${i + 1}. ${n ? title(n) : id}${rt && rt !== id && byId.get(rt) ? ` — ${title(byId.get(rt))}` : ""}`));
          if (st.aiAll && st.aiAll[id]) { const mk = marked("span", "meet-fig-ai", ICON.ai, "🤖"); mk.dataset.tip = t("meet.fig_ai_unsaved"); sum.appendChild(mk); }
          // ✕ apart from the handle (a slip on one is not the other)
          sum.appendChild(btn("✕", "pop-choice meet-small meet-remove", (e) => { e.preventDefault(); e.stopPropagation(); check(id, false); }));
          sum.appendChild(grip(row, i, () => [...right.querySelectorAll(":scope > .meet-prep-row")], (from, to) => { moveIn(order, from, to); drawOrder(); }));
          row.addEventListener("toggle", () => { tw.replaceChildren(foldMark(row.open)); });
          row.appendChild(sum);
          // the item's own: its figures, its summary (made when opened)
          const inner = el("div", "meet-prep-row-body");
          row.appendChild(inner);
          row.addEventListener("toggle", async () => {
            if (!row.open) return;
            inner.textContent = "";
            const vn = viewBy.get(id) || Object.assign({ shows: [] }, treeBy.get(id) || { id, title: id });
            try { st.ex.set(id, await api(`/meet/explain?node=${encodeURIComponent(id)}`)); } catch (e) { /* drafted later */ }
            figPart(inner, treeBy, vn);
            presenterPart(st.v.meeting, vn, inner);
          });
          right.appendChild(row);
        });
        right.appendChild(hint(t("meet.prep_order_hint")));
      }
      function drawAll() { drawTrees(); drawOrder(); }
      drawAll();
    }

    // the presenter now: begin; what goes on the room's screen; hand over
    function holderPart(m, e, by, holder) {
      const sec = el("div", "meet-holder");
      if (!e) {
        sec.appendChild(hint(t("meet.agenda_over")));
        body.appendChild(sec);
        return;
      }
      if (e.state === "waiting") {
        sec.appendChild(el("p", "meet-your-turn", e.who === ui.trees.me() ? t("meet.your_turn") : t("meet.turn_of", { who: e.who })));
        if (holder) sec.appendChild(btn("▶ " + t("meet.begin"), "pop-ok meet-big", () => act(() => meetOp("begin", { meeting: mid }))));
        body.appendChild(sec);
        return;
      }
      if (!holder) { body.appendChild(sec); return; }
      sec.appendChild(el("p", "meet-time", e.started ? t("meet.time_left", { t: mmss(left(e)) }) : ""));
      // the items, pressed to put on the room's screen
      const items = el("div", "meet-items meet-show");
      const mode = (mo, material) => act(() => meetOp("mode", { meeting: mid, mode: mo, material }));
      items.appendChild(btn("🌳 " + t("meet.mode_tree"), `pop-choice${m.mode === "tree" ? " on" : ""}`, () => mode("tree")));
      const seen = new Set();
      for (const id of [...(e.nodes || []), m.cur]) {
        const n = by.get(id);
        if (!n || seen.has(id)) continue;
        seen.add(id);
        for (const f of n.shows || []) {
          const on = m.mode === "material" && m.material && m.material.kind === "file" && m.material.node === id && m.material.i === f.i;
          items.appendChild(markedBtn(ICON.attach, "📎", " " + f.file, `pop-choice${on ? " on" : ""}`, () => mode("material", { kind: "file", node: id, i: f.i })));
        }
      }
      (e.links || []).forEach((l, i) => {
        const on = m.mode === "material" && m.material && m.material.kind === "link" && m.material.i === i;
        items.appendChild(markedBtn(l.embed ? ICON.roomScreen : ICON.openOutside, l.embed ? "🖼" : "↗", " " + l.title, `pop-choice${on ? " on" : ""}`, () => mode("material", { kind: "link", i })));
      });
      if (ui.meet.sharePart) ui.meet.sharePart(items, m, mid, act);
      else items.appendChild(btn("🖥 " + t("meet.mode_share"), `pop-choice${m.mode === "share" ? " on" : ""}`, () => mode("share")));
      sec.appendChild(items);
      if (e.share) sec.appendChild(hint(t("meet.share_plan_is", { s: e.share })));
      const nxt = nextOf(m);
      sec.appendChild(btn(nxt ? t("meet.hand_over", { who: nxt.who }) : t("meet.finish"), "pop-ok meet-big", () => act(() => meetOp("next", { meeting: mid }))));
      body.appendChild(sec);
    }

    function sourceLinks(sources, nodeClick) {
      const src = el("div", "meet-src");
      for (const sref of sources || []) {
        if (sref.kind === "session") {
          const a = marked("a", "", ICON.reference, "💬", ` ${sref.ref}${sref.owner && sref.owner !== ui.trees.me() ? ` (${sref.owner})` : ""}`);
          a.href = `${window.aizaBase}/agents/#${encodeURIComponent(sref.ref.split("#")[0])}`;
          src.appendChild(a);
        } else if (sref.kind === "node") {
          const b = marked("button", "meet-src-node", ICON.workTree, "🌳", " " + (ui.trees.title(sref.ref) || sref.ref));
          b.type = "button";
          if (nodeClick) b.addEventListener("click", () => { st.sel = sref.ref; st.follow = false; draw(); });
          src.appendChild(b);
        }
      }
      return src;
    }
    function summaryBox(sm) {
      const box = el("div", "meet-summary");
      // 要点 (2026-12-03): the lines under the title on the room's screen
      const pts = (sm.points || []).filter((x) => x && x.trim());
      if (pts.length) {
        const ul = el("ul", "meet-points");
        for (const x of pts) ul.appendChild(el("li", "", x));
        box.appendChild(ul);
      }
      if (!["did", "why", "found", "open"].some((k) => sm[k])) {
        if (!pts.length || sm.text !== pts.join("\n")) box.appendChild(document.createTextNode(sm.text || ""));
        return box;
      }
      for (const k of ["did", "why", "found", "open"]) {
        if (!sm[k]) continue;
        const p = el("div", "meet-ex");
        p.appendChild(el("b", "", t(PART_LABEL[k]) + " "));
        p.appendChild(document.createTextNode(sm[k]));
        box.appendChild(p);
      }
      if ((sm.sources || []).length) box.appendChild(sourceLinks(sm.sources, true));
      return box;
    }
    // the node's figures, small; pressed: full size here (the room's screen
    // follows the presenter's own press, 資料)
    function bigView(src, name) {
      const ov = el("div", "meet-fig-big");
      const big = el("img");
      big.src = src;
      big.alt = name;
      ov.append(big, el("div", "meet-fig-cap", `${name} — ${t("meet.figs_back")}`));
      ov.addEventListener("click", () => ov.remove());
      document.body.appendChild(ov);
    }
    // 画面分け (2026-12-03): in the room screen's screens, the one on it now marked
    function figList(m, n, sec) {
      const figs = (n.shows || []).filter((f) => IMGX.test(f.file));
      if (!figs.length || m.state !== "live") return;
      const pages = window.aizaMeetPages.pages(n);
      pages.forEach((pg, k) => {
        if (!pg.figs.length && pages.length > 1) return;
        const on = n.id === m.cur && k === Math.min(Number(m.page) || 0, pages.length - 1);
        const wrap = el("div", `meet-page${on ? " on" : ""}`);
        if (pages.length > 1) wrap.appendChild(el("div", "meet-page-head", t("meet.page_of", { k: k + 1, n: pages.length })));
        const grid = el("div", "meet-fig-grid small");
        for (const f of pg.figs) {
          const img = el("img");
          img.loading = "lazy";
          img.alt = f.file;
          img.src = `${window.aizaBase}/agents/api/meet/file?meeting=${encodeURIComponent(mid)}&node=${encodeURIComponent(n.id)}&i=${f.i}`;
          img.addEventListener("click", () => bigView(img.src, f.file));
          grid.appendChild(img);
        }
        wrap.appendChild(grid);
        sec.appendChild(wrap);
        if (on && st.follow !== false) requestAnimationFrame(() => { if (wrap.scrollIntoView) wrap.scrollIntoView({ block: "nearest" }); });
      });
    }

    // the node chosen: its state, summary, files, the reader's AI, questions;
    // for those taking part: decision / homework / summary / files
    function nodePart(m, n, part) {
      const me = ui.trees.me();
      const sec = el("div", "meet-node");
      sec.appendChild(el("h3", "meet-node-title", title(n)));
      const b = n.ball || {};
      const sub = el("p", "meet-sub");
      if (n.state === "done") sub.append(t("meet.state_done"));
      else if (b.kind) {
        if (BALL[b.kind]) sub.append(ic(...BALL[b.kind]), " ");
        sub.append(`${(n.tr && n.tr.ball) || b.text || ""}${b.who ? ` (${b.who})` : ""}`.trim());
      }
      if (n.session_owner) sub.append(sub.textContent ? " · " : "", t("meet.maker_is", { who: n.session_owner }));
      if (sub.textContent) sec.appendChild(sub);
      if (n.summary) sec.appendChild(summaryBox(n.summary));
      figList(m, n, sec);
      const href = ui.trees.sessionHref(n.id);
      if (href) {
        const a = marked("a", "meet-link", ICON.reference, "💬", " " + t("meet.open_session"));
        a.href = href;
        sec.appendChild(a);
      }
      explainPart(m, n, sec);
      if ((n.shows || []).length) {
        sec.appendChild(el("div", "meet-sec", t("meet.shown_files")));
        for (const f of n.shows) {
          const r = marked("div", "meet-file", ICON.attach, "📎", ` ${f.file} (${f.by})`);
          const full = ui.trees.node(n.id);
          const sid = full && full.links && full.links.session;
          if (part && f.by === me && sid) {
            r.appendChild(btn(t("meet.unshow"), "pop-choice", () => act(() => api("/meet/show", { method: "POST", headers: JSONH,
              body: JSON.stringify({ node: n.id, session: sid, file: f.file, on: false }) }))));
          }
          sec.appendChild(r);
        }
      }
      if (part) presenterPart(m, n, sec);
      // questions on this node
      const qs = (m.questions || []).filter((q) => q.node === n.id);
      if (qs.length) sec.appendChild(el("div", "meet-sec", t("meet.questions")));
      for (const q of qs) {
        const qe = el("div", `meet-q${q.to_presenter ? " to-presenter" : ""}${q.to_maker ? " to-maker" : ""}`);
        qe.appendChild(el("div", "meet-q-text", `${q.who}${q.to_maker ? ` → ${t("meet.makers_ai", { who: q.maker })}` : ""}: ${q.text}`));
        for (const a of q.answers || []) {
          const tag = a.proxy ? t("meet.makers_ai", { who: a.by }) : a.by;
          const answer = el("div", "meet-a", `${tag}: ${a.withdrawn ? t("meet.withdrawn") : a.text}`);
          if (a.proxy || a.ai) answer.prepend(ic(ICON.ai, "🤖"), " ");
          qe.appendChild(answer);
          if (a.proxy && a.by === me && !a.withdrawn) qe.appendChild(btn(t("meet.withdraw"), "pop-danger", () => act(() => meetOp("withdraw", { meeting: mid, question: q.id }))));
        }
        if (q.to_maker_person) qe.appendChild(el("div", "meet-hint", t("meet.to_maker_person", { who: q.maker })));
        if (q.who === me && !q.to_presenter) qe.appendChild(btn(t("meet.forward"), "pop-choice", () => act(() => meetOp("forward", { meeting: mid, question: q.id }))));
        if (part || q.maker === me) {
          const ta = el("textarea", "meet-answer");
          ta.placeholder = t("meet.answer_placeholder");
          qe.append(ta, btn(t("meet.answer"), "pop-choice", () => { if (ta.value.trim()) act(() => meetOp("answer", { meeting: mid, question: q.id, text: ta.value.trim() })); }));
        }
        sec.appendChild(qe);
      }
      if (m.state !== "ended") {
        const ta = el("textarea", "meet-ask");
        ta.placeholder = t("meet.ask_placeholder");
        const toP = el("input");
        toP.type = "checkbox";
        const lab = el("label", "meet-check");
        lab.append(toP, document.createTextNode(" " + t("meet.to_presenter")));
        const toM = el("input");
        toM.type = "checkbox";
        toM.checked = st.toMaker;
        const labM = el("label", "meet-check");
        labM.append(toM, document.createTextNode(" " + t("meet.to_maker", { who: n.session_owner || "" })));
        const ask = btn(t("meet.ask"), "pop-ok", () => {
          if (!ta.value.trim()) { ta.focus(); return; }
          act(async () => {
            await meetOp("question", { meeting: mid, node: n.id, text: ta.value.trim(), to_presenter: toP.checked, to_maker: toM.checked });
            st.toMaker = false;
            ui.toast(m.state === "live" ? t("meet.asked_live") : t("meet.asked"));
          });
        });
        sec.append(ta, lab);
        if (n.session_owner && n.session_owner !== me) sec.appendChild(labM);
        sec.appendChild(ask);
      }
      body.appendChild(sec);
    }

    // あなたの AI の解説: made before the meeting and kept; during a live
    // meeting only what was made is shown (asking then waits for its end).
    // 継承 (段2): when the records do not say, who made it, and their AI.
    function explainPart(m, n, sec) {
      const ex = st.ex.get(n.id);
      if (!ex) {
        st.ex.set(n.id, { items: {}, queued: [] });
        api(`/meet/explain?node=${encodeURIComponent(n.id)}`).then((r) => { st.ex.set(n.id, r); if (box.isConnected && !typing()) draw(); }).catch(() => {});
        return;
      }
      const wrap = el("div", "meet-explain");
      wrap.appendChild(marked("div", "meet-sec", ICON.ai, "🤖", " " + t("meet.your_ai")));
      const row = el("div", "meet-kinds");
      for (const k of EXPLAIN_KINDS) {
        const have = ex.items[k];
        const waiting = (ex.queued || []).includes(k);
        row.appendChild(btn(t(KIND_LABEL[k]) + (waiting ? " …" : have ? "" : " ＋"), have ? "pop-ok" : "pop-choice", () => {
          if (have) { st.shown[n.id] = k; draw(); return; }
          act(async () => {
            const r = await api("/meet/explain", { method: "POST", headers: JSONH, body: JSON.stringify({ node: n.id, kind: k }) });
            ui.toast(r.after_meeting ? t("meet.explain_after") : t("meet.explain_queued"));
            st.ex.set(n.id, await api(`/meet/explain?node=${encodeURIComponent(n.id)}`));
          });
        }));
      }
      wrap.appendChild(row);
      const k = st.shown[n.id] || EXPLAIN_KINDS.find((x) => ex.items[x]);
      const it = k && ex.items[k];
      if (it) {
        for (const f of ["did", "why", "found", "open"]) {
          if (!it[f]) continue;
          const p = el("div", "meet-ex");
          p.appendChild(el("b", "", t(PART_LABEL[f]) + " "));
          p.appendChild(document.createTextNode(it[f]));
          wrap.appendChild(p);
        }
        const src = el("div", "meet-src");
        for (const sref of it.sources || []) {
          if (sref.kind === "session") {
            const a = marked("a", "", ICON.reference, "💬", " " + sref.ref);
            a.href = `${window.aizaBase}/agents/#${encodeURIComponent(sref.ref.split("#")[0])}`;
            src.appendChild(a);
          } else if (sref.kind === "node") {
            const b = marked("button", "meet-src-node", ICON.workTree, "🌳", " " + (ui.trees.title(sref.ref) || sref.ref));
            b.type = "button";
            b.addEventListener("click", () => { st.sel = sref.ref; st.follow = false; draw(); });
            src.appendChild(b);
          }
        }
        wrap.appendChild(src);
        wrap.appendChild(hint(t("meet.your_ai_hint", { d: new Date(it.ts * 1000).toLocaleString() })));
        if (n.session_owner && n.session_owner !== ui.trees.me()) {
          wrap.appendChild(btn(t("meet.ask_maker", { who: n.session_owner }), "pop-choice", () => {
            st.toMaker = true;
            draw();
            const ta = body.querySelector(".meet-ask");
            if (ta) ta.focus();
          }));
        }
      } else if (m.state === "live") {
        wrap.appendChild(hint(t("meet.live_no_ai")));
      }
      sec.appendChild(wrap);
    }

    // 図と枝: the figures under it, for their AI to place the new ones with the summary
    async function summaryFigs(id) {
      try {
        const by = byOfView();
        const f = (await rawFigs(by, id)).slice(0, 500);
        st.place.delete(topOf(by, id));            // placed anew once made
        return f;
      } catch (e) { return []; }
    }
    // other people's sessions under this node that this presenter may read (shared), read here for the draft
    async function summaryOthers(id) {
      const others = [];
      for (const s of sessionsUnder(new Map(st.v.nodes.map((x) => [x.id, x])), id).filter((x) => !x.mine).slice(0, 4)) {
        try {
          const r = await api(`/shared/${encodeURIComponent(s.owner)}/sessions/${encodeURIComponent(s.sid)}/events/page?limit=300&meet=1`);
          others.push({ session: s.sid, owner: s.owner, label: ui.trees.title(s.node),
            events: (r.events || []).filter((e) => e.type === "user_message" || e.type === "agent_output").map((e) => ({ seq: e.seq, type: e.type, text: e.text })) });
        } catch (e) { /* not readable now: left out */ }
      }
      return others;
    }
    function presenterPart(m, n, sec) {
      const me = ui.trees.me();
      // the summary on the room's screen
      const sum = el("details", "meet-more");
      sum.appendChild(marked("summary", "", ICON.note, "📝", " " + t("meet.summary")));
      // 1枚の要約 (2026-12-01): 何をした・なぜ・分かったこと・未解決, drafted
      // before the meeting by the presenter's AI (also from other people's
      // sessions under it shared with them), changed by the presenter, then shown
      const ex = st.ex.get(n.id) || { items: {}, queued: [] };
      const draft = ex.items.summary;
      const shut = (ex.locked || {}).summary;
      if (shut) {
        // drafted from root's or the host's chats too: shown once their window is open
        sum.appendChild(btn("🔓 " + t("meet.draft_locked"), "pop-choice", () => act(async () => {
          await ensureUnlocked(shut.tier);
          st.ex.set(n.id, await api(`/meet/explain?node=${encodeURIComponent(n.id)}`));
          draw();
        })));
      }
      const have = n.summary || null;
      // a draft newer than what was published is shown (one added to keeps the published words)
      const fromAi = !!draft && (!have || (draft.ts || 0) > (have.ts || 0));
      const src = fromAi ? draft : have || {};
      // 要点 (2026-12-03): one a line -- added, removed, rewritten, moved here. Those the
      // presenter changed stay: an AI's new draft is offered, never put over them.
      const ptsOf = (x) => ((x && x.points) || []).join("\n");
      const keepPts = !!(have && have.points_edited);
      const pts = el("textarea", "meet-summary-edit meet-points-edit");
      pts.rows = 4;
      pts.placeholder = t("meet.points_label");
      pts.value = keepPts ? ptsOf(have) : fromAi ? ptsOf(draft) || ptsOf(have) : ptsOf(have) || ptsOf(draft);
      sum.appendChild(el("label", "meet-label", t("meet.points_label"))).appendChild(pts);
      if (keepPts && draft && (draft.ts || 0) > (have.ts || 0) && ptsOf(draft) && ptsOf(draft) !== ptsOf(have)) {
        sum.appendChild(hint(t("meet.points_ai_differs")));
        sum.appendChild(btn("🤖 " + t("meet.points_use_ai"), "pop-choice", async () => {
          if (await ui.confirm(t("meet.points_use_ai_confirm"))) { pts.value = ptsOf(draft); pts.dataset.ai = "1"; }
        }));
      }
      const fields = {};
      for (const k of ["did", "why", "found", "open"]) {
        const f = el("textarea", "meet-summary-edit");
        f.rows = 2;
        f.placeholder = t(PART_LABEL[k]);
        f.value = src[k] || (k === "did" && have && !have.did ? have.text || "" : "");
        fields[k] = f;
        sum.appendChild(el("label", "meet-label", t(PART_LABEL[k]))).appendChild(f);
      }
      const sources = (fromAi ? draft.sources : have && have.sources) || [];
      if (sources.length) sum.appendChild(sourceLinks(sources, false));
      const vals = () => Object.fromEntries(Object.entries(fields).map(([k, f]) => [k, f.value.trim()]));
      const save = btn(t("meet.summary_publish"), "pop-ok", () => act(() => {
        const v = vals();
        const lines = pts.value.split("\n").map((x) => x.trim()).filter(Boolean).slice(0, 8);
        const aiLines = ((draft && draft.points) || []).map((x) => x.trim()).filter(Boolean);
        const ptsEdited = pts.dataset.ai ? false : keepPts && lines.join("\n") === ptsOf(have) ? true : lines.join("\n") !== aiLines.join("\n");
        return post(Object.assign({ op: "summary", id: n.id, sources, drafted_by_ai: fromAi || !!(have && have.drafted_by_ai),
          edited: !fromAi || !!(draft.from === "published" && have && have.edited) || Object.keys(v).some((k) => v[k] !== (draft[k] || "").trim()),
          points: lines, points_edited: lines.length > 0 && ptsEdited }, v));
      }));
      // 🤖: one made before is kept and only what it lacks is added (2026-12-03, the
      // user); ⋯ 最初から作り直す makes it all again
      const made = !!(draft || have);
      const askAi = (fresh) => act(async () => {
        if (fresh && !(await ui.confirm(t(keepPts ? "meet.summary_fresh_confirm_pts" : "meet.summary_fresh_confirm")))) return;
        const others = await summaryOthers(n.id);
        const r = await api("/meet/explain", { method: "POST", headers: JSONH,
          body: JSON.stringify(Object.assign({ node: n.id, kind: "summary", others, figs: await summaryFigs(n.id) }, fresh ? { fresh: true } : {})) });
        ui.toast(r.same ? t("meet.summary_same") : r.after_meeting ? t("meet.explain_after") : t("meet.explain_queued"));
        st.ex.set(n.id, await api(`/meet/explain?node=${encodeURIComponent(n.id)}`));
      });
      const ai = btn("🤖 " + ((ex.queued || []).includes("summary") ? t("meet.summary_drafting") : made ? t("meet.summary_add") : t("meet.summary_draft")),
        "pop-choice", () => askAi(false));
      sum.append(ai, save);
      if (made) {
        const more = el("details", "meet-more meet-summary-redo");
        const sm = el("summary");
        window.aizaIcons.setLabel(sm, "⋯");
        sm.title = t("meet.summary_more");
        sm.setAttribute("aria-label", t("meet.summary_more"));
        more.appendChild(sm);
        more.appendChild(btn(t("meet.summary_fresh"), "pop-choice", () => askAi(true)));
        sum.appendChild(more);
      }
      if (fromAi && draft.added) sum.appendChild(hint(draft.added.length ? t("meet.summary_added") : t("meet.summary_same")));
      else if (fromAi) sum.appendChild(hint(t("meet.summary_from_ai")));
      sec.appendChild(sum);
      // files of one's own session on this node
      const full = ui.trees.node(n.id);
      const sid = full && full.links && full.links.session;
      if (sid && (full.session_owner || full.owner) === me) {
        const fs = el("details", "meet-more");
        fs.appendChild(marked("summary", "", ICON.attach, "📎", " " + t("meet.add_files")));
        fs.addEventListener("toggle", async () => {
          if (!fs.open || fs.dataset.loaded) return;
          fs.dataset.loaded = "1";
          try {
            const r = await withUnlockRetry(() => api(`/meet/files?session=${encodeURIComponent(sid)}`));
            const have = new Set((n.shows || []).map((f) => f.file));
            if (!(r.files || []).length) fs.appendChild(hint(t("meet.no_files")));
            for (const f of r.files || []) {
              if (have.has(f.file)) continue;
              fs.appendChild(markedBtn(ICON.add, "＋", " " + f.file, "pop-choice", () => act(() => withUnlockRetry(() => api("/meet/show", { method: "POST", headers: JSONH,
                body: JSON.stringify({ node: n.id, session: sid, file: f.file, on: true }) })))));
            }
          } catch (e) { fs.appendChild(hint(e.message)); }
        });
        sec.appendChild(fs);
      }
      if (m.state !== "live" || m.holder !== me) return;
      // what was decided, the homework -- on this node, there and then
      const dec = el("details", "meet-more");
      dec.appendChild(marked("summary", "", ICON.workTab, "✅", " " + t("meet.decided")));
      const dt = el("textarea", "meet-decided-text");
      dt.placeholder = t("meet.decided_placeholder");
      const dw = el("input");
      dw.value = me;
      dw.placeholder = t("issue.decider_placeholder");
      dec.append(dt, dw, btn(t("meet.record"), "pop-ok", () => {
        const text = dt.value.trim();
        if (!text) { dt.focus(); return; }
        act(async () => {
          const r = await post({ op: "issue", action: "new", parent: n.id, title: text.slice(0, 80), decider: dw.value.trim() || me, visibility: "lab" });
          await post({ op: "issue", action: "decide", id: r.node.id, text, where: "meeting" });
          await meetOp("outcome", { meeting: mid, kind: "decision", ref: r.node.id, node: n.id });
          ui.trees.reload();
        });
      }));
      sec.appendChild(dec);
      const hw = el("details", "meet-more");
      hw.appendChild(marked("summary", "", ICON.homework, "📌", " " + t("meet.homework")));
      const ht = el("input");
      ht.placeholder = t("meet.homework_placeholder");
      const hwho = el("input");
      hwho.placeholder = t("meet.homework_who");
      hw.append(ht, hwho, btn(t("meet.record"), "pop-ok", () => {
        if (!ht.value.trim()) { ht.focus(); return; }
        act(async () => {
          const who = hwho.value.trim();
          const r = await post({ op: "add", parent: n.id, title: ht.value.trim(), title_typed: true, ball: who ? { kind: "person", who } : null });
          await meetOp("outcome", { meeting: mid, kind: "homework", ref: r.node.id, node: n.id });
          ui.trees.reload();
        });
      }));
      sec.appendChild(hw);
    }
    load();
  }

  // 画面共有 (段2): this browser's screen to the room's screens, over WebRTC.
  // The offers and answers pass through the gateway (/meet/share), each with
  // its ICE candidates in it; no STUN/TURN (the room's PC and this one are on
  // the same campus net). Only the presenter now may; a turn that moves on,
  // or the browser's own "stop sharing", ends it.
  let sharing = null;
  const gathered = (c) => new Promise((resolve) => {
    if (c.iceGatheringState === "complete") return resolve();
    const done = () => { if (c.iceGatheringState === "complete") { c.removeEventListener("icegatheringstatechange", done); resolve(); } };
    c.addEventListener("icegatheringstatechange", done);
    setTimeout(resolve, 3000);
  });
  const shareApi = (body) => api("/meet/share", { method: "POST", headers: JSONH, body: JSON.stringify(body) });
  async function shareStart(mid) {
    const stream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false });
    const r = await shareApi({ meeting: mid, action: "start" });
    sharing = { mid, stream, share: r.share, pcs: new Map(), timer: null, busy: false, errors: 0 };
    const track = stream.getVideoTracks()[0];
    if (track) track.addEventListener("ended", () => shareStop(true));
    await meetOp("mode", { meeting: mid, mode: "share" });
    sharing.timer = setInterval(shareStep, 1000);
  }
  async function shareStep() {
    const s = sharing;
    if (!s || s.busy) return;
    s.busy = true;
    try {
      const r = await api(`/meet/share?meeting=${encodeURIComponent(s.mid)}`);
      s.errors = 0;
      if (!r.share || r.share !== s.share) { await shareStop(false); return; }
      for (const p of r.peers || []) {
        let pc = s.pcs.get(p.peer);
        if (!p.offered) {                    // a screen ready (again): an offer for it
          if (pc) pc.close();
          pc = new RTCPeerConnection({ iceServers: [] });
          for (const tr of s.stream.getTracks()) pc.addTrack(tr, s.stream);
          s.pcs.set(p.peer, pc);
          await pc.setLocalDescription(await pc.createOffer());
          await gathered(pc);
          await shareApi({ meeting: s.mid, action: "offer", peer: p.peer, sdp: pc.localDescription.sdp });
        } else if (p.answer && pc && !pc.answered) {
          pc.answered = true;
          await pc.setRemoteDescription({ type: "answer", sdp: p.answer });
        }
      }
    } catch (e) {
      if (++s.errors >= 3) await shareStop(false);      // no longer the presenter, or gone
    } finally {
      s.busy = false;
    }
  }
  async function shareStop(backToTree) {
    const s = sharing;
    if (!s) return;
    sharing = null;
    clearInterval(s.timer);
    for (const tr of s.stream.getTracks()) tr.stop();
    for (const pc of s.pcs.values()) { try { pc.close(); } catch (e) { /* closed */ } }
    try { await shareApi({ meeting: s.mid, action: "stop" }); } catch (e) { /* ends by itself */ }
    if (backToTree) { try { await meetOp("mode", { meeting: s.mid, mode: "tree" }); } catch (e) { /* not the presenter any more */ } }
  }
  function sharePart(items, m, mid, act) {
    if (sharing && sharing.mid === mid) {
      const b = ui.pop.button("", "pop-danger");
      b.append(ic(ICON.stopScreenShare, "■"), " " + t("meet.share_stop"));
      b.addEventListener("click", () => act(() => shareStop(true)));
      items.appendChild(b);
      return;
    }
    const can = !!(navigator.mediaDevices && navigator.mediaDevices.getDisplayMedia && window.RTCPeerConnection);
    const b = ui.pop.button("🖥 " + t("meet.share_start"), "pop-choice");
    b.disabled = !can;
    b.addEventListener("click", () => act(() => shareStart(mid)));
    items.appendChild(b);
    if (!can) items.appendChild(hint(t("meet.share_pc_only")));
  }

  // The online meeting room's address of the meeting (段2): the moderator makes it and
  // puts it in the BM room as a shared Web page; it ends with the meeting.
  function bmPart(row, mid, act) {
    const wrap = el("div", "meet-bm");
    const show = (key) => {
      wrap.textContent = "";
      if (!key) {
        wrap.appendChild(ui.pop.button("🎧 " + t("meet.bm_make"), "pop-choice"));
        wrap.lastChild.addEventListener("click", () => act(async () => show((await meetOp("view_key", { meeting: mid })).view_key)));
        return;
      }
      const url = `${location.origin}${window.aizaBase}/agents/meet/v/${key}`;
      const f = el("input", "meet-bm-url");
      f.readOnly = true;
      f.value = url;
      const copy = ui.pop.button(t("meet.bm_copy"), "pop-choice");
      copy.addEventListener("click", async () => {
        try { await navigator.clipboard.writeText(url); ui.toast(t("meet.bm_copied")); } catch (e) { f.select(); }
      });
      const off = ui.pop.button(t("meet.bm_off"), "pop-choice");
      off.addEventListener("click", () => act(async () => { await meetOp("view_key", { meeting: mid, off: true }); show(null); }));
      wrap.append(f, copy, off, hint(t("meet.bm_hint")));
    };
    show(null);
    row.appendChild(wrap);
  }

  ui.meet = Object.assign(ui.meet || {}, { refresh, present, open, bmPart, sharePart, list: () => meetings });
})();
