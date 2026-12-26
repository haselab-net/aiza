// The settings page (aiza): Claude's and Codex's logins in each place, and
// stopping the headful Chrome.
//
// One of the page's own scripts (the deployment notes): one global scope
// with the others, loaded after voice.js and before app.js, in this order:
// form, settings, keys, api, links, search, sessionops, compose. What runs
// here at load uses only this file and the earlier ones. Moved out of
// app.js 2026-11-24 as it was; the indentation is app.js's.
"use strict";

  // ---- Claude Code auth inside the container -----------------------------
  //
  // `claude auth status`/`logout` are one-shot commands and answer inline.
  // Login is not: it prints a URL and waits for the code, so it opens as an
  // ordinary chat session (POST /claude-auth/login -> the "claude-login"
  // tmux preset) where the soft keyboard and composer already work.

  // The sign-in rows of 設定 (2026-11-23, moved to Preact: the deployment notes).
  // One table of the tools and the places; the rows are drawn from authState
  // alone (each place's answer, whether a tool's buttons are busy, root, the
  // ssh machines), so no row can show one tool's answer with another's
  // buttons, or stay "確認中…". A place's status is one of GET /claude-auth's
  // or /codex-auth's per-scope values: null (no access), {"error"}, or
  // {loggedIn, ...}; "checking" while asked. Login opens a chat session
  // (POST …/login -> the "claude-login"/"codex-login" preset) where the soft
  // keyboard and composer already work; status and logout answer inline.
  const AUTH_PLACES = [["container", "devbox"], ["host", "common.host"], ["root", "common.root"], ["mail", "settings.mailbox_place"]];
  // The Email box's Claude (2026-12-03, the user via the aiza 担当):
  // whose account what runs in the box uses. Claude only, shown when there is an Email box; its
  // login is the box's (scope "mail"), no logout here.
  const mailAuthText = (st) => {
    const seat = st.subscriptionType ? t("settings.mail_seat", { s: st.subscriptionType }) : "";
    const until = st.loginExpiresAt ? t("settings.mail_until", { d: new Date(st.loginExpiresAt).toLocaleDateString() }) : "";
    return [st.email || t("common.logged_in"), [st.orgName, seat].filter(Boolean).join(" / "), until].filter(Boolean).join(" — ");
  };
  const AUTH_TOOLS = {
    claude: { api: "/claude-auth", cls: "auth", name: "Claude Code",
      text: (st) => {
        const detail = [st.authMethod, st.orgName, st.subscriptionType].filter(Boolean).join(" / ");
        return `${st.email || t("common.logged_in")}${detail ? ` (${detail})` : ""}`;
      } },
    codex: { api: "/codex-auth", cls: "codex-auth", name: "Codex", text: (st) => st.text || t("common.logged_in"),
      outText: (st) => st.text || t("common.not_logged_in") },
  };
  // Where each row acts, and what to call it when asking to confirm a logout
  // -- "ログアウトしますか" is not a safe question without saying whose.
  const AUTH_SCOPE_LABELS = {
    windows: t("settings.windows_logout_scope"),
    container: t("settings.devbox_container"),
    host: t("settings.host_outside_sandbox"),
    root: t("settings.root_on_host"),
  };
  let authState = { claude: {}, codex: {}, busy: { claude: false, codex: false }, root: false, mail: false, machines: [], keyshare: [] };
  const authCards = Object.keys(AUTH_TOOLS).map((tool) => ({
    tool,
    refresh: document.getElementById(`${tool}-auth-refresh`),
    host: document.getElementById(`${tool}-auth-rows`),
  }));
  const authHtml = window.htm && window.preact ? window.htm.bind(window.preact.h) : null;
  function setAuth(patch) {
    authState = { ...authState, ...patch };
    for (const { tool, refresh, host } of authCards) {
      refresh.disabled = authState.busy[tool];
      if (authHtml) window.preact.render(authHtml`<${AuthRows} tool=${tool} s=${authState} />`, host);
    }
  }
  function authStatusView(tool, st, scope) {
    if (st === "checking" || st === undefined) return ["", t("common.checking")];
    if (st == null) return ["", t("settings.no_access")];
    if (st.unreachable) return ["err", t("common.unreachable")];
    if (st.error) return ["err", st.error];
    if (scope === "mail" && st.loggedIn && st.expired) return ["err", t("settings.mailbox_expired")];
    if (scope === "mail" && st.loggedIn) return ["in", mailAuthText(st)];
    if (scope === "mail") return ["err", t("settings.mailbox_logged_out")];
    if (st.loggedIn) return ["in", AUTH_TOOLS[tool].text(st)];
    return ["out", AUTH_TOOLS[tool].outText ? AUTH_TOOLS[tool].outText(st) : t("common.not_logged_in")];
  }
  // A Windows machine whose Claude directory is on the host
  // (the deployment notes): say so, whether its watch runs, and the last time
  // a process other than the user's Claude touched the login.
  function keysNotes(st) {
    if (!st || typeof st !== "object") return [];
    // the deployment notes (U1): the login is in a shared account there.
    const shared = { windows: "settings.shared_account_windows", linux: "settings.shared_account_linux",
      desktop: "settings.shared_account_desktop" }[st.shared_account];
    const head = shared ? [["warn", t(shared)]] : [];
    if (!st.keys_watch) return head;
    const notes = [["", t("settings.keys_on_host")], ...head];
    if (st.keys_watch === "none") notes.push(["err", window.aizaIcons.label(t("settings.keys_no_watch"))]);
    if (st.keys_missed) notes.push(["err", window.aizaIcons.label(t("settings.keys_missed", { time: new Date(st.keys_missed * 1000).toLocaleString() }))]);
    const a = st.keys_alert;
    if (a) {
      const text = t("settings.keys_alert", { time: new Date(a.ts * 1000).toLocaleString(), img: a.img || "?",
        rotated: a.rotated === "ok" ? t("settings.keys_rotated") : a.product ? t("settings.keys_product_told") : a.notify_until ? t("settings.keys_notify_only") : "" });
      const mark = /^⚠️?/u.exec(text);
      notes.push(["err", mark ? [window.aizaIcons.label(mark[0]), text.slice(mark[0].length)] : text]);
    }
    return notes;
  }
  function AuthRow({ tool, scope, label, sub, s }) {
    const [cls, text] = authStatusView(tool, s[tool][scope], scope);
    const notes = keysNotes(s[tool][scope]);
    if (scope === "mail") notes.push(["", t("settings.mailbox_relogin_hint")]);
    const c = AUTH_TOOLS[tool].cls, busy = s.busy[tool];
    return authHtml`<div class="auth-row">
      <div class="auth-line">
        <span class="auth-label">${label}</span>
        <span class=${"auth-status-text" + (cls ? " " + cls : "")}>${text}</span>
      </div>
      ${sub ? authHtml`<div class="auth-sub">${sub}</div>` : null}
      ${notes.map(([ncls, ntext]) => authHtml`<div class=${"auth-status-text auth-keys-note" + (ncls ? " " + ncls : "")}>${ntext}</div>`)}
      <div class="auth-actions">
        <button class=${c + "-login btn btn-primary"} data-scope=${scope} disabled=${busy} onClick=${() => authLogin(tool, scope)}>${t("common.log_in")}</button>
        ${scope === "mail" ? null : authHtml`<button class=${c + "-logout btn"} data-scope=${scope} disabled=${busy} onClick=${() => authLogout(tool, scope)}>${t("common.log_out")}</button>`}
      </div>
    </div>`;
  }
  function AuthRows({ tool, s }) {
    const places = AUTH_PLACES.filter(([scope]) => (scope !== "root" || s.root)
      && (scope !== "mail" || (tool === "claude" && s.mail)));
    return authHtml`
      ${tool === "codex" && s.windows ? authHtml`<${AuthRow} tool=${tool} scope="windows" label=${t("settings.ssh_keyshare_label")}
        sub=${t("settings.windows_codex_note")} s=${s} />` : null}
      ${places.map(([scope, label]) => authHtml`<${AuthRow} key=${scope} tool=${tool} scope=${scope} label=${t(label)} s=${s} />`)}
      ${tool === "claude" && (s.machines.length || s.keyshare.length) ? authHtml`
        <h4 class="auth-section">${t("settings.other_hosts")}</h4>
        ${s.keyshare.length ? authHtml`<${AuthRow} key="keyshare" tool=${tool} scope=${`ssh:${s.keyshare[0]}`}
          label=${t("settings.ssh_keyshare_label")} sub=${s.keyshare.join(" ") + " — " + t("settings.ssh_keyshare_note")} s=${s} />` : null}
        ${s.machines.map((m) => authHtml`<${AuthRow} key=${m} tool=${tool} scope=${`ssh:${m}`} label=${m} s=${s} />`)}` : null}`;
  }
  // Each place is asked on its own (GET …?scope=) and its row is drawn as
  // soon as its answer comes (2026-11-29, the user). A refresh numbers itself so a late answer from an older one
  // can't overwrite a newer one.
  const authGen = { claude: 0, codex: 0 };
  function authScopes(tool) {
    const scopes = AUTH_PLACES.map(([scope]) => scope).filter((scope) => (scope !== "root" || authState.root)
      && (scope !== "mail" || (authState.mail && tool === "claude")));
    if (tool === "codex" && authState.windows) scopes.push("windows");
    const ks = authState.keyshare.length ? [`ssh:${authState.keyshare[0]}`] : [];
    return tool === "claude" ? [...scopes, ...ks, ...authState.machines.map((m) => `ssh:${m}`)] : scopes;
  }
  async function refreshScope(tool, scope, gen) {
    setAuth({ [tool]: { ...authState[tool], [scope]: "checking" } });
    const st = await api(`${AUTH_TOOLS[tool].api}?scope=${encodeURIComponent(scope)}`)
      .then((r) => r[scope]).catch((e) => ({ error: e.message }));
    if (gen !== authGen[tool]) return;
    setAuth({ [tool]: { ...authState[tool], [scope]: st } });
  }
  async function refreshToolStatus(tool) {
    const gen = ++authGen[tool];
    setAuth({ [tool]: {} });
    await Promise.all(authScopes(tool).map((scope) => refreshScope(tool, scope, gen)));
  }
  // A row that appears after a refresh began (root, an ssh machine: the
  // capabilities answer can come later) is asked on its own.
  function refreshNewScope(tool, scope) {
    if (authGen[tool]) refreshScope(tool, scope, authGen[tool]);
  }
  // Entering 設定 refreshes both cards. Each card can also refresh its own rows.
  async function refreshAuthStatus() {
    await Promise.all([refreshToolStatus("claude"), refreshToolStatus("codex")]);
  }
  // These commands can take a few seconds; a second tap would queue another
  // `sandbox exec` (or root pane) behind the first, so a tool's buttons are
  // off while one of its commands runs.
  async function withAuthBusy(tool, fn) {
    setAuth({ busy: { ...authState.busy, [tool]: true } });
    try {
      await fn();
    } finally {
      setAuth({ busy: { ...authState.busy, [tool]: false } });
    }
  }
  for (const { tool, refresh } of authCards) {
    refresh.addEventListener("click", () => withAuthBusy(tool, () => refreshToolStatus(tool)));
  }
  function authLogout(tool, scope) {
    return withAuthBusy(tool, async () => {
      const where = AUTH_SCOPE_LABELS[scope] || scope.replace(/^ssh:/, "");
      if (!(await ui.confirm(t(tool === "claude" ? "settings.log_claude_code_out_where" : "settings.log_codex_out_where", { where }), { danger: true }))) return;
      const r = await withUnlockRetry(() => api(`${AUTH_TOOLS[tool].api}/logout`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scope }),
      })).catch((e) => ({ error: e.message }));
      if (r.error) ui.toast(t("settings.logout_failed_err", { err: r.error }), { error: true });
      await refreshToolStatus(tool);
    });
  }
  ui.authLogin = (tool, scope) => authLogin(tool, scope);
  function authLogin(tool, scope) {
    return withAuthBusy(tool, async () => {
      const meta = await withUnlockRetry(() => api(`${AUTH_TOOLS[tool].api}/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scope }),
      })).catch((e) => {
        ui.toast(t("common.could_not_start_login_err", { err: e.message }), { error: true });
        return null;
      });
      if (!meta) return;
      await refreshSessions();
      openSessionFromAuth(meta);
    });
  }
  // One more Claude row per reachable ssh machine (applyCapabilities: which
  // machines exist is a live backend answer).
  // The root rows, for a user who can reach the root tmux server at all.
  function allowRootAuth() {
    if (authState.root) return;
    setAuth({ root: true });
    refreshNewScope("claude", "root");
    refreshNewScope("codex", "root");
  }
  function allowWindowsAuth() {
    if (authState.windows) return;
    setAuth({ windows: true });
    refreshNewScope("codex", "windows");
  }
  function allowMailAuth() {
    if (authState.mail) return;
    setAuth({ mail: true });
    refreshNewScope("claude", "mail");
  }
  // The machines whose login is the host's shared key (the deployment notes) share one row (2026-12-11, the user):
  // named by all of them, asked and logged in through the first.
  function addSshAuthRow(machine, keyshare) {
    if (keyshare) {
      if (authState.keyshare.includes(machine)) return;
      const first = !authState.keyshare.length;
      setAuth({ keyshare: [...authState.keyshare, machine] });
      if (first) refreshNewScope("claude", `ssh:${machine}`);
      return;
    }
    if (authState.machines.includes(machine)) return;
    setAuth({ machines: [...authState.machines, machine] });
    refreshNewScope("claude", `ssh:${machine}`);
  }
  setAuth({});

  // ---- 設定の節を開閉する (2026-12-18, the user) ---------------------------------------------------
  // shadcn's Accordion (type=multiple): a card's heading (h3) is the whole row to press, ChevronDown at the right, aria-expanded;
  // the rest of the card is its body. All closed at first; what is open is kept in this browser (aiza-settings-open),
  // and /settings#set=<id> opens that fold (a small heading opens its card) and shows it.
  const SET_OPEN_KEY = "aiza-settings-open";
  const setOpenLoad = () => { try { const v = JSON.parse(localStorage.getItem(SET_OPEN_KEY) || "[]"); return Array.isArray(v) ? v : []; } catch { return []; } };
  const setOpenSave = (ids) => { try { localStorage.setItem(SET_OPEN_KEY, JSON.stringify(ids)); } catch { /* storage refused: not kept */ } };
  function settingsFold(root) {
    const open = new Set(setOpenLoad());
    const apply = (card, on) => {
      card.classList.toggle("fold-open", on);
      card.querySelector(":scope > h3").setAttribute("aria-expanded", String(on));
      card.querySelector(":scope > .set-body").hidden = !on;
    };
    // A card [data-fold]: its h3 the row to press, the rest its body.
    function foldCard(card) {
      const id = card.dataset.fold, h = card.querySelector(":scope > h3");
      const body = document.createElement("div");
      body.className = "set-body"; body.id = `set-body-${id}`;
      while (h.nextSibling) body.append(h.nextSibling);
      card.append(body);
      h.classList.add("fold-head");
      h.setAttribute("role", "button"); h.tabIndex = 0; h.setAttribute("aria-controls", body.id);
      const chev = window.aizaIcons.ic(window.aizaIcons.ICON.foldOpen, "▼");
      chev.classList.add("fold-ic");
      h.append(chev);
      const toggle = () => {
        const on = !card.classList.contains("fold-open");
        apply(card, on);
        if (on) open.add(id); else open.delete(id);
        setOpenSave([...open]);
      };
      h.addEventListener("click", (e) => { if (!e.target.closest("button, a")) toggle(); });
      h.addEventListener("keydown", (e) => {
        if ((e.key === "Enter" || e.key === " ") && e.target === h) { e.preventDefault(); toggle(); }
      });
      apply(card, open.has(id));
    }
    root.querySelectorAll(".set-card[data-fold]").forEach(foldCard);
    // What an extension puts in the slot "settings" (its own h3, then its rows) is taken in, once it is there (so only for those
    // it shows it to: the conditions stay the extension's): by default a small heading of the account card; h3[data-set-group=<card>]
    // a small heading of that card; h3[data-set-card=<id>] a fold card of its own, before the account card.
    function adoptExt(slot) {
      for (const h of [...slot.querySelectorAll(":scope > h3")]) {
        const own = h.dataset.setCard;
        const group = root.querySelector(`.set-card[data-fold="${h.dataset.setGroup || "account"}"]`);
        if (!own && !group) continue;
        const rows = [];
        for (let n = h.nextSibling, nx; n && n.nodeName !== "H3"; n = nx) { nx = n.nextSibling; rows.push(n); }
        if (own) {
          const card = document.createElement("section");
          card.className = "set-card card card"; card.dataset.fold = own;
          card.append(h, ...rows);
          const acc = root.querySelector('.set-card[data-fold="account"]');
          if (acc) acc.before(card); else root.append(card);
          foldCard(card);
          continue;
        }
        const sec = document.createElement("div");
        sec.className = "set-sub-sec";
        if (h.id) sec.id = `set-${h.id}`;
        const h4 = document.createElement("h4");
        h4.className = "set-sub"; h4.append(...h.childNodes);
        sec.append(h4, ...rows);
        h.remove();
        // (above アカウント, as the extensions' card was before)
        const before = group.dataset.fold === "account" ? group.querySelector("#set-account") : null;
        if (before) before.before(sec); else group.querySelector(":scope > .set-body").append(sec);
      }
    }
    // #set=<id>: open the card of that id, or the card of the small heading with it, and bring it into sight.
    return {
      adoptExt,
      open(id) {
        const el = root.querySelector(`.set-card[data-fold="${id}"]`) || document.getElementById(`set-${id}`);
        const card = el && el.closest(".set-card");
        if (!card) return false;
        if (!card.classList.contains("fold-open")) { apply(card, true); open.add(card.dataset.fold); setOpenSave([...open]); }
        el.scrollIntoView({ block: "start" });
        return true;
      },
    };
  }
  window.aizaSettingsFold = settingsFold(document.getElementById("claude-auth-section"));

  // (Kill Chrome left 設定 on 2026-11-26, the user)
