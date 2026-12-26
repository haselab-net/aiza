// 🧳 Desktop から引っ越す (the deployment notes, 段1; the 漏洩対策 audit of 2026-12-10): a card of 設定.
//
// One of the page's own scripts (the deployment notes), loaded after compose.js and before app.js;
// what runs here at load only finds its card. Three parts:
//  - 受け取り口を作る: POST /agents/movein/ticket (this browser's cookie; the gateway checks Origin, so a
//    box session, a link or a share proxy can't make one) gives a one-use receiver for 30 minutes; the
//    card shows the words to paste into the Desktop Claude Code, the host they upload to, and when it ends.
//  - ファイルを選んで上げる: the same tar.gz picked by hand (POST /agents/api/movein/upload; the same checks).
//  - 届いた物: GET /movein -- what passed, what was left out and why, what looked secret (not kept), the
//    settings keys by kind (only the plain ones picked first; never/unknown can't be), plugins and MCP
//    (shown only); 入れる puts the picked ones into the devbox's ~/.claude (the old ones to backups/).
// Everything shown is text through Preact (escaped); a diff is a <pre>.
"use strict";

  const { ICON: moveIcon, icHTML: moveIcHTML, label: moveLabel } = window.aizaIcons;
  const moveHost = document.getElementById("movein-card");
  const moveHtml = window.htm && window.preact ? window.htm.bind(window.preact.h) : null;
  let moveState = { ticket: null, waiting: undefined, picks: null, keys: null, diff: null,
    convs: {}, flagged: {}, places: {}, newNames: {}, mems: {}, replace: {}, moved: [],
    sync: null, syncEdit: {}, syncNew: null, syncName: "", syncDiff: null };
  function setMove(patch) {
    moveState = { ...moveState, ...patch };
    if (moveHost && moveHtml) window.preact.render(moveHtml`<${MoveIn} s=${moveState} />`, moveHost);
    if ("moved" in patch) renderMovedList();
  }
  const MOVE_KIND = { safe: "movein.kind_safe", runs: "movein.kind_runs", permissions: "movein.kind_permissions",
    outside: "movein.kind_outside", env: "movein.kind_env", never: "movein.kind_never", unknown: "movein.kind_unknown" };
  const MOVE_STATUS = { new: "movein.status_new", same: "movein.status_same", differs: "movein.status_differs" };
  const moveSize = (n) => n >= 1024 * 1024 ? `${(n / 1048576).toFixed(1)} MB` : n >= 1024 ? `${Math.round(n / 1024)} KB` : `${n} B`;

  function movePrompt(tk) {
    return t("movein.prompt", { host: tk.host, url: tk.url, key: tk.key, expires: new Date(tk.expires * 1000).toLocaleTimeString() });
  }
  async function moveTicket() {
    const r = await fetch(`${window.aizaBase}/agents/movein/ticket`, { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: "{}" });
    const body = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(body.error || `${r.status}`);
    setMove({ ticket: body });
  }
  async function moveCopy(text) {
    try {
      await navigator.clipboard.writeText(text);
      ui.toast(t("movein.copied"));
    } catch (e) {
      const ta = moveHost && moveHost.querySelector(".movein-prompt");
      if (ta) { ta.focus(); ta.select(); }
    }
  }
  async function moveRefresh() {
    const [r, mv] = await Promise.all([api("/movein").catch(() => null), api("/movein/convs").catch(() => null)]);
    const w = r ? r.waiting : null;
    const picks = w ? Object.fromEntries(w.files.map((f) => [f.path, f.status !== "same"])) : null;
    const keys = w ? Object.fromEntries(w.settings.map((k) => [k.key, !!k.default])) : null;
    // 段2: a project's plain conversations picked (but not ones already there or running); the secret-looking
    // ones and memory never by default (the audit); each project to the folder its git remote matched
    const projects = (w && w.projects) || [];
    const convs = {}, places = {};
    for (const p of projects) {
      places[p.dir] = p.suggest || "";
      for (const c of p.convs) if (!c.hits.length) convs[c.id] = !c.exists && !c.running;
    }
    setMove({ waiting: w, picks, keys, diff: null, convs, flagged: {}, places, newNames: {}, mems: {}, replace: {},
      moved: (mv && mv.convs) || [] });
  }
  async function moveUpload(file) {
    if (!file) return;
    if (file.size > 1024 * 1024 * 1024) { ui.toast(t("movein.too_large"), { error: true }); return; }
    await api("/movein/upload", { method: "POST", headers: { "Content-Type": "application/gzip" }, body: file });
    await moveRefresh();
  }
  async function moveDiff(path, folder) {
    const r = await api(`/movein/diff?path=${encodeURIComponent(path)}${folder ? `&folder=${encodeURIComponent(folder)}` : ""}`);
    setMove({ diff: r });
  }
  const moveFolderOf = (s, dir) => (s.places[dir] === "\u0000new" ? (s.newNames[dir] || "").trim() : s.places[dir] || "");
  async function moveInstall(w, s) {
    const paths = Object.keys(s.picks).filter((p) => s.picks[p]);
    const settings = Object.keys(s.keys).filter((k) => s.keys[k]);
    const projects = w.projects || [];
    const plain = Object.keys(s.convs).filter((u) => s.convs[u]);
    const flagged = Object.keys(s.flagged).filter((u) => s.flagged[u]);
    const mems = Object.keys(s.mems).filter((r) => s.mems[r]);
    const convs = [...plain, ...flagged];
    if (!paths.length && !settings.length && !convs.length && !mems.length) { ui.toast(t("movein.nothing_picked")); return; }
    const used = new Set();
    for (const p of projects) {
      if (p.convs.some((c) => convs.includes(c.id)) || p.mems.some((m) => mems.includes(m.path))) used.add(p.dir);
    }
    const places = {}, newFolders = [];
    for (const dir of used) {
      const f = moveFolderOf(s, dir);
      if (!f) { ui.toast(t("movein.conv_no_folder"), { error: true }); return; }
      places[dir] = f;
      if (s.places[dir] === "\u0000new") newFolders.push(f);
    }
    // the one check (2026-12-11, the user): counts, and what a conversation in the devbox means (the audit)
    let msg = t("movein.install_confirm", { files: paths.length, keys: settings.length });
    if (convs.length || mems.length) msg += "\n\n" + t("movein.conv_confirm", { n: convs.length, m: mems.length }) + "\n" + t("movein.conv_after");
    if (flagged.length) msg += "\n\n" + t("movein.conv_confirm_flagged", { n: flagged.length });
    if (!(await ui.confirm(msg))) return;
    const r = await api("/movein/install", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: w.id, paths, settings, convs, places, new_folders: newFolders, mems,
        replace: Object.keys(s.replace).filter((u) => s.replace[u]), confirm_flagged: flagged }) });
    ui.toast(t("movein.installed", { files: r.files, keys: (r.settings || []).length })
      + (r.convs || r.mems ? " " + t("movein.conv_installed", { n: r.convs || 0, m: r.mems || 0 }) : "")
      + ((r.skipped || []).length ? " " + t("movein.conv_skipped", { n: r.skipped.length }) : ""));
    if (r.flagged_in) ui.toast(t("movein.conv_rotate", { n: r.flagged_in, kinds: (r.flagged_kinds || []).join("・") }), { error: true });
    await moveRefresh();
  }
  async function moveResume(c) {
    const m = await api("/movein/resume", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: c.id }) });
    if (m && m.id && typeof chatNow !== "undefined") chatNow.open(m);
    await moveRefresh();
  }
  async function moveDiscard(w) {
    if (!(await ui.confirm(t("movein.discard_confirm"), { danger: true }))) return;
    await api("/movein/discard", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: w.id }) });
    await moveRefresh();
  }

  function MoveTicket({ tk }) {
    if (!tk) return null;
    const text = movePrompt(tk);
    return moveHtml`<div class="movein-ticket">
      <div class="set-note movein-host">${t("movein.host_line", { host: tk.host })}</div>
      <div class="set-note">${t("movein.ticket_until", { time: new Date(tk.expires * 1000).toLocaleTimeString() })}</div>
      <textarea class="movein-prompt" readonly rows="8" value=${text}></textarea>
      <div class="movein-actions"><button class="movein-copy auth-btn btn btn-outline btn-sm" onClick=${() => moveCopy(text)}>${t("movein.copy")}</button></div>
    </div>`;
  }
  function MoveWaiting({ s }) {
    const w = s.waiting;
    if (!w) return null;
    const pick = (path, on) => setMove({ picks: { ...s.picks, [path]: on } });
    const pickKey = (k, on) => setMove({ keys: { ...s.keys, [k]: on } });
    const plugins = w.plugins || [], mcp = Object.entries(w.mcp || {});
    return moveHtml`<div class="movein-waiting">
      <h4>${t("movein.waiting_head", { time: new Date(w.ts * 1000).toLocaleString(), n: w.files.length })}</h4>
      <div class="set-note movein-sha">${t("movein.sha_line", { sha: w.sha256_8 })}</div>
      ${w.source === "peer" ? moveHtml`<div class="set-note warn">${t("movein.from_peer")}</div>` : null}
      <div class="set-note warn">${t("movein.instructions_note")}</div>
      ${w.files.length ? moveHtml`<div class="movein-files">${w.files.map((f) => moveHtml`<label class="movein-row" key=${f.path}>
        <input type="checkbox" checked=${!!s.picks[f.path]} onChange=${(e) => pick(f.path, e.target.checked)} />
        <code>${f.path}</code><span class=${"movein-status " + f.status}>${t(MOVE_STATUS[f.status])}</span>
        <span class="set-note">${moveSize(f.size)}${f.exec ? ` ${t("movein.exec_mark")}` : ""}</span>
        ${f.status !== "same" ? moveHtml`<button class="movein-diff-btn" onClick=${(e) => { e.preventDefault(); return moveDiff(f.path); }}>${t(f.status === "new" ? "movein.show_content" : "movein.show_diff")}</button>` : null}
      </label>`)}</div>` : null}
      ${s.diff ? moveHtml`<div class="movein-diff"><div class="set-note"><code>${s.diff.path}</code>
        <button onClick=${() => setMove({ diff: null })}>${t("common.close")}</button></div>${s.diff.big ? moveHtml`<div class="set-note">${t("movein.big_note")}</div>
          <div class="set-note"><code>${t("movein.big_new", { size: moveSize(s.diff.size), sha: (s.diff.sha256 || "").slice(0, 16) })}</code></div>
          ${s.diff.cur_size != null ? moveHtml`<div class="set-note"><code>${t("movein.big_now", { size: moveSize(s.diff.cur_size), sha: (s.diff.cur_sha256 || "").slice(0, 16) })}</code></div>` : null}`
        : moveHtml`<pre>${s.diff.diff || t("movein.no_diff")}</pre>`}
        ${s.diff.more ? moveHtml`<div class="set-note warn">${moveLabel(t("movein.diff_more", { n: s.diff.more }))}</div>` : null}</div>` : null}
      ${w.settings.length ? moveHtml`<h4>${t("movein.settings_head")}</h4><div class="set-note">${t("movein.settings_replace")}</div><div class="movein-keys">${w.settings.map((k) => {
        const off = k.kind === "never" || k.kind === "unknown";
        return moveHtml`<div class="movein-key" key=${k.key}><label class="movein-row">
          <input type="checkbox" disabled=${off} checked=${!off && !!s.keys[k.key]} onChange=${(e) => pickKey(k.key, e.target.checked)} />
          <code>${k.key}</code><span class=${"movein-kind " + k.kind}>${moveLabel(t(MOVE_KIND[k.kind]))}</span></label>
          <pre class="movein-value">${k.value}</pre>
          ${k.current != null && k.current !== k.value ? moveHtml`<div class="set-note">${t("movein.now_value")}</div><pre class="movein-value">${k.current}</pre>` : null}
        </div>`;
      })}</div>` : null}
      ${w.flagged.length ? moveHtml`<h4>${t("movein.flagged_head")}</h4>${w.flagged.map((f) => moveHtml`<div class="set-note err" key=${f.path}>
        <code>${f.path}</code> — ${f.hits.map((h) => t("movein.flag_hit", { kind: h.kind, line: h.line })).join(", ")}</div>`)}` : null}
      ${w.dropped.length ? moveHtml`<details class="movein-dropped"><summary>${t("movein.dropped_head", { n: w.dropped.length })}</summary>
        ${w.dropped.map((d, i) => moveHtml`<div class="set-note" key=${i}><code>${d.path}</code> — ${d.why}</div>`)}</details>` : null}
      ${plugins.length ? moveHtml`<h4>${t("movein.plugins_head")}</h4><div class="set-note">${t("movein.plugins_note")}</div>
        ${plugins.map((p, i) => moveHtml`<div class="set-note" key=${i}><code>${p.name}${p.marketplace ? "@" + p.marketplace : ""}</code>${p.source ? ` — ${t("movein.source", { src: p.source })}` : ""}</div>`)}` : null}
      ${mcp.length ? moveHtml`<h4>${t("movein.mcp_head")}</h4><div class="set-note">${t("movein.mcp_note")}</div>
        ${mcp.map(([name, m]) => moveHtml`<div class="set-note" key=${name}><code>${name}</code> — <code>${m.url || [m.command, ...(m.args || [])].filter(Boolean).join(" ")}</code></div>`)}` : null}
      <${MoveConvs} s=${s} w=${w} />
      <div class="movein-actions">
        <button class="movein-install auth-btn btn btn-outline btn-sm" onClick=${() => moveInstall(w, s)}>${t("movein.install")}</button>
        <button class="movein-discard auth-btn btn btn-outline btn-sm" onClick=${() => moveDiscard(w)}>${t("movein.discard")}</button>
      </div>
    </div>`;
  }
  const moveDate = (ts) => (ts ? new Date(ts * 1000).toLocaleString() : "");
  // 段2: each PC project with the AI座 folder it goes to, its plain conversations (「全部」 for them) and its
  // memory; then the secret-looking ones of all projects in one place, none picked at first, 「全部選ぶ」 too
  // (2026-12-11, the user and the audit). Titles and the PC's paths came from outside: text through Preact.
  function MoveConvs({ s, w }) {
    const projects = w.projects || [];
    if (!projects.length) return null;
    const folders = w.folders || [];
    const flaggedAll = [];
    for (const p of projects) for (const c of p.convs) if (c.hits.length) flaggedAll.push({ p, c });
    const pickConv = (u, on) => setMove({ convs: { ...s.convs, [u]: on } });
    const pickFlag = (u, on) => setMove({ flagged: { ...s.flagged, [u]: on } });
    const allFlag = flaggedAll.length > 0 && flaggedAll.every(({ c }) => s.flagged[c.id]);
    const mark = (c) => c.running ? t("movein.conv_running") : c.exists ? t("movein.conv_exists") : "";
    return moveHtml`<div class="movein-convs">
      <h4>${t("movein.conv_head")}</h4>
      <div class="set-note warn">${t("movein.conv_after")}</div>
      ${projects.map((p) => {
        const plain = p.convs.filter((c) => !c.hits.length);
        const all = plain.length > 0 && plain.every((c) => s.convs[c.id] || c.running);
        const folder = moveFolderOf(s, p.dir);
        return moveHtml`<div class="movein-project" key=${p.dir}>
          <div class="movein-row"><code>${p.cwd || p.dir}</code>${p.remote ? moveHtml` <span class="set-note">${p.remote}</span>` : null}</div>
          <label class="movein-row">${t("movein.conv_to")}
            <select value=${s.places[p.dir] || ""} onChange=${(e) => setMove({ places: { ...s.places, [p.dir]: e.target.value } })}>
              <option value="">${t("movein.conv_pick_folder")}</option>
              ${folders.map((f) => moveHtml`<option value=${f.path} key=${f.path}>${f.path}${f.path === p.suggest ? ` ${t("movein.suggested")}` : ""}</option>`)}
              <option value="\u0000new">${t("movein.conv_new_folder")}</option>
            </select>
            ${s.places[p.dir] === "\u0000new" ? moveHtml`<input class="movein-new-folder" value=${s.newNames[p.dir] || ""}
              placeholder=${t("movein.conv_new_folder_name")} onInput=${(e) => setMove({ newNames: { ...s.newNames, [p.dir]: e.target.value } })} />` : null}
          </label>
          ${plain.length ? moveHtml`<label class="movein-row movein-all"><input type="checkbox" checked=${all}
            onChange=${(e) => setMove({ convs: { ...s.convs, ...Object.fromEntries(plain.filter((c) => !c.running).map((c) => [c.id, e.target.checked])) } })} />
            ${t("movein.conv_all", { n: plain.length, size: moveSize(plain.reduce((a, c) => a + c.size, 0)) })}</label>` : null}
          ${plain.map((c) => moveHtml`<label class="movein-row movein-conv" key=${c.id}>
            <input type="checkbox" disabled=${c.running} checked=${!!s.convs[c.id] && !c.running} onChange=${(e) => pickConv(c.id, e.target.checked)} />
            <span class="movein-conv-title">${c.title || t("movein.conv_untitled")}</span>
            <span class="set-note">${moveDate(c.mtime)} · ${moveSize(c.size)}${mark(c) ? " · " + mark(c) : ""}</span>
            ${c.exists && !c.running ? moveHtml`<label class="set-note"><input type="checkbox" checked=${!!s.replace[c.id]}
              onChange=${(e) => setMove({ replace: { ...s.replace, [c.id]: e.target.checked } })} />${t("movein.conv_replace")}</label>` : null}
          </label>`)}
          ${p.mems.length ? moveHtml`<div class="set-note warn">${t("movein.mem_note")}</div>${p.mems.map((m) => moveHtml`<label class="movein-row" key=${m.path}>
            <input type="checkbox" checked=${!!s.mems[m.path]} onChange=${(e) => setMove({ mems: { ...s.mems, [m.path]: e.target.checked } })} />
            <code>memory/${m.name}</code><span class="set-note">${moveSize(m.size)}</span>
            ${folder ? moveHtml`<button class="movein-diff-btn" onClick=${(e) => { e.preventDefault(); return moveDiff(m.path, folder); }}>${t("movein.show_content")}</button>` : null}
          </label>`)}` : null}
        </div>`;
      })}
      ${flaggedAll.length ? moveHtml`<div class="movein-flagged-convs">
        <h4>${t("movein.conv_flagged_head", { n: flaggedAll.length })}</h4>
        <div class="set-note warn">${t("movein.conv_flagged_note")}</div>
        <label class="movein-row movein-all"><input type="checkbox" checked=${allFlag}
          onChange=${(e) => setMove({ flagged: Object.fromEntries(flaggedAll.filter(({ c }) => !c.running).map(({ c }) => [c.id, e.target.checked])) })} />
          ${t("movein.conv_flagged_all")}</label>
        ${flaggedAll.map(({ p, c }) => moveHtml`<label class="movein-row movein-conv" key=${c.id}>
          <input type="checkbox" disabled=${c.running} checked=${!!s.flagged[c.id] && !c.running} onChange=${(e) => pickFlag(c.id, e.target.checked)} />
          <code>${p.cwd || p.dir}</code> <span class="movein-conv-title">${c.title || t("movein.conv_untitled")}</span>
          <span class="set-note">${moveDate(c.mtime)}${mark(c) ? " · " + mark(c) : ""}</span>
          <span class="set-note err">${c.hits.map((h) => t("movein.flag_hit", { kind: h.kind, line: h.line })).join(", ")}</span>
        </label>`)}
      </div>` : null}
    </div>`;
  }
  function MoveMoved({ s, bare }) {
    if (!s.moved.length) return null;
    return moveHtml`<div class="movein-moved">${bare ? null : moveHtml`<h4>${moveLabel(t("movein.moved_head", { n: s.moved.length }))}</h4>`}
      ${s.moved.map((c) => moveHtml`<div class="movein-row" key=${c.id}>
        <span class="movein-conv-title">${c.title || t("movein.conv_untitled")}</span>
        <span class="set-note"><code>${c.folder}</code> · ${moveDate(c.ts)}</span>
        <button class="movein-resume" onClick=${(e) => ui.busy(e.currentTarget, () => moveResume(c))}>${t("movein.moved_resume")}</button>
      </div>`)}</div>`;
  }
  // 段3a 同期 (PC → AI座; the 漏洩対策 audit): the PCs (added and taken off here only, on this
  // page: the gateway checks the cookie and Origin; a key is shown once), per PC the kinds ticked (all off at
  // first) and its projects tied to AI座 folders, and what waits for the person: both changed (pick one), gone
  // from the PC (delete or keep), a secret-looking conversation (in or not). Names and counts only.
  const SYNC_KINDS = ["claude_md", "skills", "commands", "agents", "rules", "memory", "convs"];
  const SYNC_DOWN_KINDS = ["claude_md", "skills", "commands", "agents", "rules", "memory"];      // never conversations
  const SYNC_KIND_WORD = { claude_md: "movein.sync_kind_claude_md", skills: "movein.sync_kind_skills", commands: "movein.sync_kind_commands",
    agents: "movein.sync_kind_agents", rules: "movein.sync_kind_rules", memory: "movein.sync_kind_memory", convs: "movein.sync_kind_convs" };
  async function syncGate(path, body) {
    const r = await fetch(`${window.aizaBase}/agents/movein/${path}`, body === undefined ? { credentials: "same-origin" }
      : { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const out = await r.json().catch(() => ({}));
    if (!r.ok) {
      const e = new Error(out.error || `${r.status}`);
      if (out.unlock_required) { e.unlockRequired = true; e.unlockTier = out.tier; }   // withUnlockRetry: the host window
      throw e;
    }
    return out;
  }
  async function syncRefresh() {
    const [g, b] = await Promise.all([syncGate("sync-devices").catch(() => null), api("/movein/sync").catch(() => null)]);
    if (!g) return;
    const edit = {};
    for (const d of g.devices) {
      const st = (b && b.devices[d.id]) || { kinds: [], projects: [] };
      edit[d.id] = { kinds: Object.fromEntries(SYNC_KINDS.map((k) => [k, st.kinds.includes(k)])),
        down: Object.fromEntries(SYNC_KINDS.map((k) => [k, (st.down || []).includes(k)])),
        places: Object.fromEntries(st.projects.map((p) => [p.dir, p.folder || ""])) };
    }
    setMove({ sync: { devices: g.devices, scripts: g.scripts || {}, state: (b && b.devices) || {}, folders: (b && b.folders) || [] },
      syncEdit: edit });
  }
  async function syncAdd(name) {
    if (!name.trim()) return;
    const r = await withUnlockRetry(() => syncGate("sync-device", { name: name.trim() }));
    setMove({ syncNew: { id: r.id, key: r.key, host: r.host || location.host, name: name.trim() }, syncName: "" });
    await syncRefresh();
  }
  async function syncDelete(d) {
    if (!(await ui.confirm(t("movein.sync_delete_confirm", { name: d.name }), { danger: true }))) return;
    await syncGate("sync-device-delete", { id: d.id });
    if (moveState.syncNew && moveState.syncNew.id === d.id) setMove({ syncNew: null });
    await syncRefresh();
  }
  async function syncSave(dev, e) {
    const kinds = SYNC_KINDS.filter((k) => e.kinds[k]);
    const down = SYNC_DOWN_KINDS.filter((k) => e.kinds[k] && e.down && e.down[k]);
    const projects = Object.fromEntries(Object.entries(e.places).filter(([, f]) => f));
    await api("/movein/sync/settings", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dev, kinds, projects, down }) });
    ui.toast(t("movein.sync_saved"));
    await syncRefresh();
  }
  async function syncDecide(dev, what, key, choice) {
    await api("/movein/sync/decide", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dev, what, key, choice }) });
    setMove({ syncDiff: null });
    await syncRefresh();
  }
  // 段3b: what changed in AI座 waits here; each file goes down only when let go here, for its sha256 then
  // (the host window: withUnlockRetry), never one marked dangerous (the backend refuses it too)
  async function syncDown(dev, f, choice) {
    const post = () => api("/movein/sync/down-decide", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dev, path: f.path, sha: f.sha, choice }) });
    await (choice === "ok" ? withUnlockRetry(post) : post());
    setMove({ syncDiff: null });
    await syncRefresh();
  }
  async function syncDownView(dev, f) {
    const r = await api(`/movein/sync/down-view?dev=${encodeURIComponent(dev)}&path=${encodeURIComponent(f.path)}`);
    setMove({ syncDiff: { dev, path: f.path, text: r.text, why: r.why } });
  }
  async function syncShowDiff(dev, path) {
    const r = await api(`/movein/sync/diff?dev=${encodeURIComponent(dev)}&path=${encodeURIComponent(path)}`);
    setMove({ syncDiff: { dev, path, text: r.text, why: r.why } });
  }
  function SyncSetup({ n, scripts }) {
    const sh = [`curl -fsSO https://${n.host}/agents/movein/aiza-sync.sh`, "shasum -a 256 aiza-sync.sh",
      `sh aiza-sync.sh setup ${n.host} ${n.id}`].join("\n");
    const ps = [`Invoke-WebRequest https://${n.host}/agents/movein/aiza-sync.ps1 -OutFile aiza-sync.ps1`, "Get-FileHash aiza-sync.ps1",
      `powershell -ExecutionPolicy Bypass -File aiza-sync.ps1 setup ${n.host} ${n.id}`].join("\n");
    return moveHtml`<div class="movein-sync-new">
      <div class="set-note warn">${t("movein.sync_key_once", { name: n.name })}</div>
      <div class="movein-row"><code class="movein-sync-key">${n.key}</code>
        <button class="auth-btn btn btn-outline btn-sm" onClick=${() => moveCopy(n.key)}>${t("movein.copy")}</button>
        <button onClick=${() => setMove({ syncNew: null })}>${t("common.close")}</button></div>
      <div class="set-note">${t("movein.sync_setup_mac")}</div><pre>${sh}</pre>
      <div class="set-note">${t("movein.sync_setup_win")}</div><pre>${ps}</pre>
      ${Object.entries(scripts).map(([name, sha]) => moveHtml`<div class="set-note" key=${name}><code>${t("movein.sync_script_sha", { name, sha: sha || "—" })}</code></div>`)}
      <div class="set-note">${t("movein.sync_run_again")}</div>
    </div>`;
  }
  function SyncDevice({ d, st, e, s }) {
    const setE = (patch) => setMove({ syncEdit: { ...s.syncEdit, [d.id]: { ...e, ...patch } } });
    const folders = s.sync.folders;
    const all = () => setE({ kinds: Object.fromEntries(SYNC_KINDS.map((k) => [k, true])),
      places: Object.fromEntries((st.projects || []).map((p) => [p.dir, e.places[p.dir] || p.suggest || ""])) });
    const rep = st.report;
    const waits = (st.conflicts || []).length + (st.deletions || []).length + (st.flagged || []).length;
    return moveHtml`<div class="movein-sync-dev">
      <h4>${d.name} <span class="set-note">${t("movein.sync_last", { time: d.last ? moveDate(d.last) : t("movein.sync_never") })}</span>
        ${waits ? moveHtml` <span class="movein-sync-waits">${t("movein.sync_waits", { n: waits })}</span>` : null}</h4>
      ${d.stopped ? moveHtml`<div class="set-note err">${t("movein.sync_stopped")}</div>` : null}
      ${rep ? moveHtml`<div class="set-note">${t("movein.sync_report", { time: moveDate(rep.ts), put: rep.put, held: rep.held, flagged: rep.flagged, skipped: rep.skipped, secret: rep.secret })}</div>` : null}
      <div class="set-note">${t("movein.sync_kinds")}</div>
      <div class="set-note warn">${t("movein.instructions_note")}</div>
      <div class="movein-sync-kinds">${SYNC_KINDS.map((k) => moveHtml`<div class="movein-row" key=${k}><label>
        <input type="checkbox" checked=${!!e.kinds[k]} onChange=${(ev) => setE({ kinds: { ...e.kinds, [k]: ev.target.checked } })} />
        ${t(SYNC_KIND_WORD[k])}</label>
        ${SYNC_DOWN_KINDS.includes(k) ? moveHtml`<label class="set-note movein-sync-down"><input type="checkbox" disabled=${!e.kinds[k]}
          checked=${!!e.kinds[k] && !!(e.down && e.down[k])} onChange=${(ev) => setE({ down: { ...(e.down || {}), [k]: ev.target.checked } })} />
          ${t("movein.sync_down_too")}</label>` : null}</div>`)}</div>
      <div class="set-note">${t("movein.sync_down_note")}</div>
      <div class="set-note">${t("movein.sync_projects")}</div>
      ${(st.projects || []).length ? (st.projects || []).map((p) => moveHtml`<label class="movein-row" key=${p.dir}><code>${p.dir}</code>
        <select value=${e.places[p.dir] || ""} onChange=${(ev) => setE({ places: { ...e.places, [p.dir]: ev.target.value } })}>
          <option value="">${t("movein.sync_project_none")}</option>
          ${folders.map((f) => moveHtml`<option value=${f} key=${f}>${f}${f === p.suggest ? ` ${t("movein.suggested")}` : ""}</option>`)}
        </select></label>`) : moveHtml`<div class="set-note">${t("movein.sync_projects_empty")}</div>`}
      <div class="movein-actions">
        <button class="auth-btn btn btn-outline btn-sm" onClick=${all}>${moveLabel(t("movein.sync_all"))}</button>
        <button class="auth-btn movein-sync-save btn btn-outline btn-sm" onClick=${(ev) => ui.busy(ev.currentTarget, () => syncSave(d.id, e))}>${t("movein.sync_save")}</button>
        <button class="auth-btn movein-discard btn btn-outline btn-sm" onClick=${(ev) => ui.busy(ev.currentTarget, () => syncDelete(d))}>${t("movein.sync_delete")}</button>
      </div>
      ${(st.conflicts || []).length ? moveHtml`<h4>${t("movein.sync_conflicts", { n: st.conflicts.length })}</h4>${st.conflicts.map((c) => moveHtml`<div class="movein-row" key=${c.path}>
        <code>${c.path}</code>
        <button class="movein-diff-btn" onClick=${(ev) => ui.busy(ev.currentTarget, () => syncShowDiff(d.id, c.path))}>${t("movein.show_diff")}</button>
        <button onClick=${(ev) => ui.busy(ev.currentTarget, () => syncDecide(d.id, "conflict", c.path, "pc"))}>${t("movein.sync_take_pc")}</button>
        <button onClick=${(ev) => ui.busy(ev.currentTarget, () => syncDecide(d.id, "conflict", c.path, "aiza"))}>${t("movein.sync_keep_aiza")}</button>
      </div>`)}` : null}
      ${s.syncDiff && s.syncDiff.dev === d.id ? moveHtml`<div class="movein-diff"><div class="set-note"><code>${s.syncDiff.path}</code>
        <button onClick=${() => setMove({ syncDiff: null })}>${t("common.close")}</button></div>
        <pre>${s.syncDiff.text || s.syncDiff.why || t("movein.no_diff")}</pre></div>` : null}
      ${(st.down_pending || []).length ? moveHtml`<h4>${t("movein.sync_down_head", { n: st.down_pending.length })}</h4>
        <div class="set-note warn">${t("movein.sync_down_warn")}</div>${st.down_pending.map((f) => moveHtml`<div class="movein-row" key=${f.path}>
        <code>${f.pc}</code><span class="set-note">${f.new ? t("movein.sync_down_new") : t("movein.sync_down_changed")} · ${moveSize(f.size)}</span>
        ${f.danger.length ? moveHtml`<span class="set-note err">${t("movein.sync_down_danger", { what: f.danger.join("・") })}</span>` : null}
        ${(f.notes || []).includes("code") ? moveHtml`<span class="set-note warn">${t("movein.sync_down_code")}</span>` : null}
        ${(f.notes || []).includes("imports") ? moveHtml`<span class="set-note err">${t("movein.sync_down_imports")}</span>` : null}
        <button class="movein-diff-btn" onClick=${(ev) => ui.busy(ev.currentTarget, () => syncDownView(d.id, f))}>${t("movein.show_content")}</button>
        ${f.danger.length ? null : moveHtml`<button class="movein-sync-down-ok" onClick=${(ev) => ui.busy(ev.currentTarget, () => syncDown(d.id, f, "ok"))}>${t("movein.sync_down_ok")}</button>`}
        <button onClick=${(ev) => ui.busy(ev.currentTarget, () => syncDown(d.id, f, "skip"))}>${t("movein.sync_down_skip")}</button>
      </div>`)}` : null}
      ${(st.down_ok || []).length ? moveHtml`<h4>${t("movein.sync_down_ok_head", { n: st.down_ok.length })}</h4>${st.down_ok.map((f) => moveHtml`<div class="movein-row" key=${f.path}>
        <code>${f.pc}</code><span class="set-note"><code>${f.sha.slice(0, 16)}</code></span>
        <button onClick=${(ev) => ui.busy(ev.currentTarget, () => syncDown(d.id, f, "cancel"))}>${t("movein.sync_down_cancel")}</button>
      </div>`)}` : null}
      ${(st.deletions || []).length ? moveHtml`<h4>${t("movein.sync_deletions", { n: st.deletions.length })}</h4>${st.deletions.map((c) => moveHtml`<div class="movein-row" key=${c.path}>
        <code>${c.path}</code>
        <button onClick=${(ev) => ui.busy(ev.currentTarget, () => syncDecide(d.id, "deletion", c.path, "delete"))}>${t("movein.sync_del_yes")}</button>
        <button onClick=${(ev) => ui.busy(ev.currentTarget, () => syncDecide(d.id, "deletion", c.path, "keep"))}>${t("movein.sync_del_no")}</button>
      </div>`)}` : null}
      ${(st.flagged || []).length ? moveHtml`<h4>${t("movein.sync_flagged", { n: st.flagged.length })}</h4>
        <div class="set-note warn">${t("movein.sync_flagged_note")}</div>${st.flagged.map((c) => moveHtml`<div class="movein-row" key=${c.id}>
        <code>${c.dir}</code> <span class="movein-conv-title">${c.title || t("movein.conv_untitled")}</span>
        <span class="set-note err">${c.hits.map((h) => t("movein.flag_hit", { kind: h.kind, line: h.line })).join(", ")}</span>
        <button onClick=${(ev) => ui.busy(ev.currentTarget, () => syncDecide(d.id, "flagged", c.id, "in"))}>${t("movein.sync_flag_in")}</button>
        <button onClick=${(ev) => ui.busy(ev.currentTarget, () => syncDecide(d.id, "flagged", c.id, "out"))}>${t("movein.sync_flag_out")}</button>
      </div>`)}` : null}
    </div>`;
  }
  function MoveSync({ s }) {
    const y = s.sync;
    return moveHtml`<div class="movein-sync">
      <h4>${moveLabel(t("movein.sync_head"))}</h4>
      <div class="set-note">${t("movein.sync_about")}</div>
      ${y ? y.devices.map((d) => moveHtml`<${SyncDevice} key=${d.id} d=${d} st=${y.state[d.id] || {}} e=${s.syncEdit[d.id] || { kinds: {}, places: {} }} s=${s} />`) : null}
      ${s.syncNew ? moveHtml`<${SyncSetup} n=${s.syncNew} scripts=${(y && y.scripts) || {}} />` : null}
      <div class="movein-actions">
        <input class="movein-sync-name" maxlength="40" value=${s.syncName} placeholder=${t("movein.sync_add_name")}
          onInput=${(ev) => setMove({ syncName: ev.target.value })} />
        <button class="auth-btn movein-sync-add btn btn-outline btn-sm" onClick=${(ev) => ui.busy(ev.currentTarget, () => syncAdd(s.syncName))}>${t("movein.sync_add")}</button>
      </div>
    </div>`;
  }
  function MoveIn({ s }) {
    return moveHtml`
      <div class="set-note">${t("movein.about")}</div>
      <div class="set-note warn">${t("movein.paste_only_own")}</div>
      <div class="movein-actions">
        <button class="movein-make auth-btn btn btn-outline btn-sm" onClick=${(e) => ui.busy(e.currentTarget, moveTicket)}>${t("movein.make_ticket")}</button>
        <label class="movein-file auth-btn btn btn-outline btn-sm">${t("movein.pick_file")}
          <input type="file" accept=".gz,.tgz,application/gzip" hidden onChange=${(e) => { const f = e.target.files[0]; e.target.value = "";
            ui.busy(e.target.closest("label"), () => moveUpload(f)).catch(() => {}); }} /></label>
        <button class="movein-check" title=${t("movein.check_again")} onClick=${(e) => ui.busy(e.currentTarget, moveRefresh)} aria-label=${t("movein.check_again")} dangerouslySetInnerHTML=${{ __html: moveIcHTML(moveIcon.reload, "⟳") }}></button>
      </div>
      <${MoveTicket} tk=${s.ticket} />
      <${MoveWaiting} s=${s} />
      <${MoveMoved} s=${s} />
      <${MoveSync} s=${s} />`;
  }
  // 🧳 引っ越した会話 above the session list too: asked when the page opens and after each change here
  const movedHost = document.getElementById("movein-moved");
  function renderMovedList() {
    if (!movedHost || !moveHtml) return;
    movedHost.hidden = !moveState.moved.length;
    window.preact.render(moveHtml`<details class="movein-moved-list"><summary>${moveLabel(t("movein.moved_head", { n: moveState.moved.length }))}</summary>
      <${MoveMoved} s=${moveState} bare=${true} /></details>`, movedHost);
  }
  async function movedRefresh() {
    const mv = await api("/movein/convs").catch(() => null);
    setMove({ moved: (mv && mv.convs) || [] });
  }
  if (movedHost) setTimeout(() => movedRefresh().catch(() => {}), 1500);
  // 設定 opening (its tab, ui.pages.settings) asks what waits.
  if (moveHost && moveHtml) {
    const openSettings = ui.pages.settings;
    ui.pages.settings = (...a) => { const r = openSettings(...a); moveRefresh(); syncRefresh().catch(() => {}); return r; };
  }
  setMove({});
