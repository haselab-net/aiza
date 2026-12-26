// 発表の形: the room's screen (the deployment notes). Opened with no login at
// /screen (/agents/meet/screen until 2026-12-10, which sends here): it shows a code until someone of the meeting types it
// on their phone, then follows the meeting. The same page is the online meeting room's
// address of a meeting, /agents/meet/v/<key> (段2): no code, the key in the
// address, framed in the BM room. Four ways to show (the meeting's mode):
// 木 -- the presenter's open tree on the left, the node now on the right (its
// title, state, the presenter's summary, the files marked 「会議で見せる」, its
// children), what changed since the last meeting marked; 資料 -- one file or
// link full size (a site that refuses frames: a big button to open it in a
// tab of this PC); 画面共有 -- the presenter's screen (meet-share.js, the
// room's screen only); 待ち -- between presenters, who is next and what they
// show. In a corner: who presents, the time left, who is next. A screen
// showing a code may also follow someone's ▶ 練習する (their items, the same
// ways; its code stays in the head so a meeting can take it).
// Meeting content is inserted as text. Only the page's own icons add markup.
(function () {
  const t = window.aizaI18n.t;
  const { ICON, ic, setLabel } = window.aizaIcons;
  const base = window.aizaBase || "";
  const $ = (id) => document.getElementById(id);
  const view = /^\/agents\/meet\/v\/([A-Za-z0-9_-]{20,64})\/?$/.exec(location.pathname.slice(base.length));
  const API = view ? `${base}/agents/meet/v/${view[1]}` : `${base}/agents/meet/screen`;
  const CHANGE = { new: "meet.ch_new", done: "meet.ch_done", ball: "meet.ch_ball", stalled: "meet.ch_stalled", decided: "meet.ch_decided" };
  const STAGE = { raise: "issue.stage_raise", gather: "issue.stage_gather", options: "issue.stage_options", decided: "issue.stage_decided", review: "issue.stage_review" };
  const BALL = { person: [ICON.person, "👤"], ai: [ICON.ai, "🤖"], sleep: [ICON.snoozed, "💤"], ext: [ICON.waiting, "⏳"], done: [ICON.done, "✓"] };
  const IMG = /\.(png|jpe?g|gif|webp|svg)$/i;
  const VID = /\.(mp4|webm|ogg|mov)$/i;
  const PANES = ["wait", "show", "waitnext", "material", "share"];
  let last = "";
  let entry = null;
  let shownMaterial = "";
  let current = "wait";
  window.aizaMeetScreen = { api: API, view: !!view, state: null };

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function titleWithState(n) {
    const e = el("span", "ttl", title(n));
    if (n.state === "done") e.append(ic(ICON.done));
    return e;
  }
  function pane(name) {
    current = name;
    if (name !== "show") $("pageno").hidden = true;
    for (const p of PANES) $(p).hidden = p !== name;
    $("head").hidden = name === "wait";
    $("corner").hidden = name === "wait" || !entry;
  }
  const title = (n) => (n.tr && n.tr.title) || n.title || "";
  const fileUrl = (node, i) => `${API}/file?node=${encodeURIComponent(node)}&i=${i}`;
  function badges(e, n) {
    for (const c of n.changes || []) e.appendChild(el("span", `badge ${c}`, t(CHANGE[c] || "meet.ch_new")));
    if (n.questions) e.appendChild(el("span", "badge q", t("meet.questions_n", { n: n.questions })));
  }
  function stateLine(n) {
    const f = document.createDocumentFragment();
    if (n.state === "done") f.append(t("meet.state_done"));
    const b = n.ball || {};
    if (n.state !== "done" && b.kind) {
      if (BALL[b.kind]) f.append(ic(...BALL[b.kind]), " ");
      f.append(`${(n.tr && n.tr.ball) || b.text || ""}${b.who ? ` (${b.who})` : ""}`.trim());
    }
    if (n.issue) f.append(f.textContent ? " · " : "", ic(ICON.issue, "⚖"),
      ` ${t(STAGE[n.issue.stage] || "issue.stage_raise")}${n.issue.decision ? `: ${n.issue.decision}` : ""}`);
    return f;
  }
  function mmss(s) {
    return `${s < 0 ? "-" : ""}${Math.floor(Math.abs(s) / 60)}:${String(Math.floor(Math.abs(s)) % 60).padStart(2, "0")}`;
  }
  function corner(m) {
    const ag = m.agenda || [];
    entry = Number.isInteger(m.turn) ? ag[m.turn] || null : null;
    const nxt = ag.find((e, i) => i > (Number.isInteger(m.turn) ? m.turn : -1) && e.state === "waiting");
    $("c-now").textContent = entry ? t("meet.screen_now", { who: entry.who }) : "";
    $("c-next").textContent = nxt ? t("meet.screen_next", { who: nxt.who }) : "";
    tickClock();
  }
  function tickClock() {
    const e = entry;
    const c = $("c-left");
    if (!e || !e.started) { c.textContent = ""; return; }
    const s = e.started + (e.minutes + (e.extra || 0)) * 60 - Date.now() / 1000;
    c.textContent = t("meet.time_left", { t: mmss(s) });
    c.classList.toggle("over", s < 0);
  }

  function renderTree(v) {
    const m = v.meeting;
    const nodes = v.nodes || [];
    const roots = entry && (entry.nodes || []).length ? new Set(entry.nodes) : new Set(m.roots || []);
    const by = new Map(nodes.map((n) => [n.id, n]));
    const kids = new Map();
    for (const n of nodes) {
      if (!kids.has(n.parent)) kids.set(n.parent, []);
      kids.get(n.parent).push(n);
    }
    pane("show");
    // the open tree
    const open = new Set(m.open || []);
    const ol = $("outline");
    ol.textContent = "";
    const walk = (n, depth) => {
      const r = el("div", `row${n.id === m.cur ? " cur" : ""}${n.state === "done" ? " done" : ""}`);
      r.style.paddingLeft = `${0.6 + depth * 1.4}vw`;
      const k = kids.get(n.id) || [];
      const fold = el("span");
      if (k.length) {
        const expanded = open.has(n.id);
        fold.append(ic(expanded ? ICON.pick : ICON.foldClosedSmall, expanded ? "▾" : "▸"), " ");
      } else fold.append("· ");
      r.append(fold, titleWithState(n));
      badges(r, n);
      ol.appendChild(r);
      if (open.has(n.id)) for (const c of k) walk(c, depth + 1);
    };
    if (m.practice) {
      // ▶ 練習する (2026-12-10): the presenter's own list -- the items chosen, in their
      // order, numbered, nothing under them (the same rows as the presenter's screen)
      const order = (entry && entry.nodes && entry.nodes.length ? entry.nodes : m.roots || []).filter((id) => by.has(id));
      order.forEach((id, i) => {
        const x = by.get(id);
        const r = el("div", `row${id === m.cur ? " cur" : ""}${x.state === "done" ? " done" : ""}`);
        r.appendChild(el("span", "no", `${i + 1}. `));
        r.appendChild(titleWithState(x));
        ol.appendChild(r);
      });
    } else for (const n of nodes) if (roots.has(n.id)) walk(n, 0);
    const cur = ol.querySelector(".row.cur");
    if (cur && cur.scrollIntoView) cur.scrollIntoView({ block: "nearest" });
    // the node shown
    const n = by.get(m.cur) || nodes.find((x) => roots.has(x.id));
    if (!n) {
      $("cur-title").textContent = t("meet.nothing_shared");
      $("pageno").hidden = true;
      return;
    }
    const path = [];
    for (let p = by.get(n.parent); p; p = by.get(p.parent)) path.unshift(title(p));
    $("path").textContent = path.join(" › ");
    $("cur-title").textContent = title(n);
    badges($("cur-title"), n);
    $("cur-state").replaceChildren(stateLine(n));
    // 画面分け (2026-12-03): this screen of the node (m.page), 「1/2」 in the corner;
    // the first has its 要点 under the title, the last its other files and children
    const P = window.aizaMeetPages;
    const pages = P.pages(n);
    const pg = pages[Math.min(Math.max(Number(m.page) || 0, 0), pages.length - 1)];
    $("pageno").hidden = pages.length < 2;
    $("pageno").textContent = `${pages.indexOf(pg) + 1}/${pages.length}`;
    const pts = P.points(n);
    const pl = $("points");
    pl.textContent = "";
    pl.hidden = !pg.first || !pts.length;
    for (const x of pts) pl.appendChild(el("li", "", x));
    $("cur-state").hidden = !pg.first;
    // the one-page summary (何をした・なぜ・分かったこと・未解決, 2026-12-01): when it has no 要点
    const sm = $("summary");
    sm.hidden = !n.summary || pts.length > 0 || !pg.first;
    sm.textContent = "";
    if (sm.hidden) { /* the points stand for it */ } else if (n.summary && ["did", "why", "found", "open"].some((k) => n.summary[k])) {
      for (const k of ["did", "why", "found", "open"]) {
        if (!n.summary[k]) continue;
        const p = el("div", "part");
        p.appendChild(el("b", "", t(`meet.part_${k}`) + " "));
        p.appendChild(document.createTextNode(n.summary[k]));
        sm.appendChild(p);
      }
    } else if (n.summary) sm.textContent = n.summary.text;
    // its figures, small: one pressed is full size here, until pressed again
    // (the online meeting room's frame and a listener; the room's screen follows the presenter)
    const files = $("files");
    files.textContent = "";
    const here = new Set(pg.figs);
    files.classList.toggle("small", pg.figs.length > 1);
    for (const f of n.shows || []) {
      if (IMG.test(f.file) && !here.has(f)) continue;           // another screen's
      if (!IMG.test(f.file) && !pg.last) continue;
      if (IMG.test(f.file)) {
        const fig = el("figure");
        const img = el("img");
        img.src = fileUrl(n.id, f.i);
        img.alt = f.file;
        img.addEventListener("click", () => {
          const ov = el("div", "big");
          const b = el("img");
          b.src = img.src;
          b.alt = f.file;
          ov.append(b, el("div", "cap", f.file));
          ov.addEventListener("click", () => ov.remove());
          document.body.appendChild(ov);
        });
        fig.appendChild(img);
        fig.appendChild(el("figcaption", "", f.file));
        files.appendChild(fig);
      } else {
        const file = el("div", "file");
        file.append(ic(ICON.attach, "📎"), " " + f.file);
        files.appendChild(file);
      }
    }
    const ul = $("kids");
    ul.textContent = "";
    for (const c of pg.last ? kids.get(n.id) || [] : []) {
      const li = el("li", c.state === "done" ? "done" : "");
      li.appendChild(titleWithState(c));
      badges(li, c);
      const s = stateLine(c);
      if (s.textContent) li.appendChild(el("div", "sub")).appendChild(s);
      ul.appendChild(li);
    }
    fit();
  }

  // 枠に収める (2026-12-10): the node's text shrinks (all of it, by one scale) until
  // the pane holds it; below 0.55 it stays there and the pane scrolls
  function fit() {
    const mn = $("main");
    let f = 1;
    mn.style.setProperty("--fit", "1");
    while (f > 0.55 && mn.scrollHeight > mn.clientHeight + 1) {
      f = Math.round((f - 0.05) * 100) / 100;
      mn.style.setProperty("--fit", String(f));
    }
  }
  let fitT = null;
  window.addEventListener("resize", () => { clearTimeout(fitT); fitT = setTimeout(() => { if (current === "show") fit(); }, 150); });
  // a figure that loads later may make it longer
  document.addEventListener("load", (e) => { if (e.target && e.target.tagName === "IMG" && current === "show") fit(); }, true);

  // 待ち: between presenters -- who is next and what they will show
  function renderWait(v) {
    const m = v.meeting;
    const ag = m.agenda || [];
    const e = Number.isInteger(m.turn) ? ag[m.turn] : null;
    pane("waitnext");
    $("w-who").textContent = e ? t("meet.screen_wait_next", { who: e.who }) : t("meet.agenda_over");
    const ul = $("w-nodes");
    ul.textContent = "";
    const by = new Map((v.nodes || []).map((n) => [n.id, n]));
    for (const id of (e && e.nodes) || []) if (by.has(id)) ul.appendChild(el("li", "", title(by.get(id))));
  }

  // 資料: one file or link, full size
  function renderMaterial(v) {
    const m = v.meeting;
    const mat = m.material || {};
    const key = JSON.stringify([mat, m.turn]);
    pane("material");
    if (key === shownMaterial) return;      // the frame is not reloaded on every tick
    shownMaterial = key;
    const box = $("material");
    box.textContent = "";
    if (mat.kind === "file") {
      const n = (v.nodes || []).find((x) => x.id === mat.node);
      const f = n && (n.shows || [])[mat.i];
      if (!f) return;
      const src = fileUrl(n.id, f.i);
      if (IMG.test(f.file)) { const img = el("img"); img.src = src; img.alt = f.file; box.appendChild(img); }
      else if (VID.test(f.file)) { const vd = el("video"); vd.src = src; vd.controls = true; vd.autoplay = true; box.appendChild(vd); }
      else {
        const fr = el("iframe");
        fr.src = src;
        fr.title = f.file;
        if (!/\.pdf$/i.test(f.file)) fr.setAttribute("sandbox", "");   // a page a session made runs nothing here (a PDF needs the viewer)
        box.appendChild(fr);
      }
      return;
    }
    if (mat.kind === "link") {
      const l = ((entry && entry.links) || [])[mat.i];
      if (!l || !/^https?:\/\//.test(l.url)) return;
      if (l.embed) {
        const fr = el("iframe");
        fr.src = l.url;
        fr.title = l.title;
        fr.setAttribute("sandbox", "allow-scripts allow-same-origin allow-forms allow-popups");
        fr.setAttribute("referrerpolicy", "no-referrer");
        box.appendChild(fr);
        return;
      }
      // a site that refuses frames: a tab of this PC (a pop-up the browser may stop -- then the button)
      const tab = el("div", "tab");
      tab.appendChild(el("div")).append(ic(ICON.openOutside, "↗"), " " + l.title);
      tab.appendChild(el("p", "", t("meet.screen_open_tab")));
      // its address as a link (the deployment notes), into the same tab as the automatic opening
      const b = el("a", "", l.url);
      if (/^https?:\/\//i.test(l.url)) b.href = l.url;
      b.target = "aiza-meet-material"; b.rel = "noopener noreferrer";
      const openIt = () => window.open(l.url, "aiza-meet-material", "noopener,noreferrer");
      tab.appendChild(b);
      box.appendChild(tab);
      if (!view) { try { openIt(); } catch (e) { /* stopped: the button */ } }
    }
  }

  function renderShare(v) {
    pane("share");
    if (view) {                                     // the online meeting room: its own screen share
      $("share-video").hidden = true;
      $("share-note").textContent = t("meet.screen_share_elsewhere");
      return;
    }
    if (window.aizaMeetShare) window.aizaMeetShare.show(v);
    else $("share-note").textContent = t("meet.screen_share_waiting");
  }

  function render(v) {
    const m = v.meeting;
    const heading = $("m-title");
    if (v.practice) heading.replaceChildren(ic(ICON.open, "▶"), " " + t("meet.screen_practice", { who: m.presenter || "" }));
    else heading.textContent = m.title || "";
    // ▶ 練習する (2026-12-03): its code stays here -- a meeting's moderator who types it takes the screen
    $("m-meta").textContent = v.practice ? t("meet.screen_practice_code", { name: (v.screen && v.screen.name) || "" })
      : [m.since ? t("meet.since_date", { d: new Date(m.since * 1000).toLocaleDateString() }) : "",
        m.questions ? t("meet.questions_n", { n: m.questions }) : ""].filter(Boolean).join(" · ");
    corner(m);
    if (m.mode !== "share" && window.aizaMeetShare) window.aizaMeetShare.stop();
    if (m.mode !== "material") shownMaterial = "";
    if (m.mode === "wait" || (!entry && m.mode !== "tree")) renderWait(v);
    else if (m.mode === "material") renderMaterial(v);
    else if (m.mode === "share") renderShare(v);
    else renderTree(v);
    $("corner").hidden = current === "wait" || !entry;
  }

  // open, not joined (2026-12-10): this screen's mark and name, big; its name
  // may be set here (kept on this PC for the next time it opens)
  function savedName() {
    try { return localStorage.getItem("aiza-screen-name") || ""; } catch (e) { return ""; }
  }
  function waiting(s, note) {
    entry = null;
    pane("wait");
    $("login").hidden = true;
    const mk = $("mark");
    mk.hidden = !s;
    mk.textContent = s && s.mark ? s.mark[0] : "";
    mk.dataset.raw = "";   // the screen's code mark, not a word of the page
    mk.style.background = s && s.mark ? s.mark[1] : "";
    $("sname").textContent = s ? s.name || "" : note || "";
    $("pair-hint").hidden = !s;
    $("name-form").hidden = !s || view;
    if (s && document.activeElement !== $("name-in")) $("name-in").value = s.name || "";
    if (window.aizaMeetShare) window.aizaMeetShare.stop();
  }
  function needLogin(note) {
    entry = null;
    pane("wait");
    for (const id of ["mark", "pair-hint", "name-form"]) $(id).hidden = true;
    $("sname").textContent = note || "";
    $("login").hidden = !!note;
    last = "";
  }
  $("name-in").placeholder = t("meet.screen_name_ph");
  $("name-btn").textContent = t("meet.screen_name_set");
  $("name-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = $("name-in").value.trim();
    const r = await fetch(`${base}/agents/meet/screen/name`, { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }) });
    $("name-err").hidden = r.status !== 409;
    $("name-err").textContent = r.status === 409 ? t("meet.screen_name_taken") : "";
    if (r.ok) { try { localStorage.setItem("aiza-screen-name", name); } catch (x) { /* this time only */ } last = ""; $("name-in").blur(); }
  });

  async function tick() {
    try {
      let r = await fetch(`${API}/state?lang=${encodeURIComponent(window.aizaI18n.lang())}`, { credentials: view ? "omit" : "same-origin" });
      if (r.status === 401 && !view) {
        r = await fetch(`${base}/agents/meet/screen/code`, { method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: savedName() }) });
        if (r.status === 401) { needLogin(); setTimeout(tick, 15000); return; }
        if (r.status === 503) { needLogin(t("meet.screen_full")); setTimeout(tick, 15000); return; }
      }
      if (r.ok) {
        const v = await r.json();
        window.aizaMeetScreen.state = v;
        const key = JSON.stringify(v);
        if (key !== last) {
          last = key;
          if (v.paired && v.meeting && v.meeting.state === "live") render(v);
          else waiting(v.paired ? null : v, v.paired ? t("meet.not_started") : "");
        }
      } else if (view) {
        waiting(null, t("meet.not_started"));
      }
    } catch (e) { /* the network: the next tick tries again */ }
    setTimeout(tick, 1500);
  }

  const sel = $("lang");
  for (const [k, name] of Object.entries(window.aizaI18n.LANGS)) {
    const o = el("option", "", name);
    o.value = k;
    o.selected = k === window.aizaI18n.lang();
    sel.appendChild(o);
  }
  sel.addEventListener("change", () => {
    try { localStorage.setItem("aiza-lang", sel.value); } catch (e) { /* this time only */ }
    location.reload();
  });
  window.aizaI18n.apply(document.documentElement);
  setLabel($("pair-hint"), $("pair-hint").textContent);
  setInterval(tickClock, 1000);
  tick();
})();
