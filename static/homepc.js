// 自宅の PC (the deployment notes): a card of 設定. This user's own PCs at home, up to three.
//
// Loaded after movein.js and before app.js; at load it only finds its card. /capabilities says whether the
// host has it (ui.homePc.allow, form.js). GET /home-pc gives how many and their states; their names and the
// rest only while the passkey window is open. Every step needs that window but one: ending a registration.
//  - 登録: POST /home-pc/start gives the script (saved as a file); the text it prints on the PC goes to
//    POST /home-pc/register, which first answers with the account and its rights, shown here to agree to.
//  - つながりを確かめる: POST /home-pc/check. 登録をやめる: POST /home-pc/revoke (again until nothing is left).
// Everything shown is text through Preact (escaped).
"use strict";

  const homePcHost = document.getElementById("home-pc-card");
  const homePcHtml = window.htm && window.preact ? window.htm.bind(window.preact.h) : null;
  let homePcState = { on: false, list: null, name: "", text: "", said: {} };
  function setHomePc(patch) {
    homePcState = { ...homePcState, ...patch };
    const sec = document.getElementById("set-homepc");
    if (sec) sec.hidden = !(homePcState.on && homePcState.list && homePcState.list.available);
    if (homePcHost && homePcHtml) window.preact.render(homePcHtml`<${HomePcs} s=${homePcState} />`, homePcHost);
  }
  const homePcPost = (what, body) => api(`/home-pc/${what}`, { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}) });
  async function homePcRefresh() {
    if (!homePcState.on) return;
    const list = await api("/home-pc").catch(() => null);
    if (list) setHomePc({ list });
  }
  // Each button: 処理中 while it runs, what went wrong as a toast, then the list again.
  function homePcDo(ev, fn) {
    return ui.busy(ev.currentTarget, async () => {
      try { await fn(); } catch (e) { if (!e.unlockFailed) ui.toast(e.message, { error: true }); }
      await homePcRefresh();
    });
  }
  const homePcSay = (slot, text) => setHomePc({ said: { ...homePcState.said, [slot]: text } });

  async function homePcStart(label) {
    const r = await withUnlockRetry(() => homePcPost("start", { label }));
    if (!r) return;
    const bytes = Uint8Array.from(atob(r.script), (c) => c.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([bytes], { type: "application/octet-stream" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = r.name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    setHomePc({ name: "", text: "" });
  }
  async function homePcRegister() {
    const text = homePcState.text;
    const r = await withUnlockRetry(() => homePcPost("register", { text }));
    if (!r || !r.confirm) return;
    const c = r.confirm;
    const words = t("home_pc.impact", { label: c.label, account: c.account }) + (c.admin ? `\n\n${t("home_pc.impact_admin")}` : "");
    if (!(await ui.confirm(words, { ok: t("home_pc.do_register") }))) return;
    if (!(await withUnlockRetry(() => homePcPost("register", { text, understood: true })))) return;
    setHomePc({ text: "" });
    homePcSay(c.slot, t("home_pc.registered"));
    ui.homesChanged();
  }
  async function homePcCheck(slot) {
    const r = await withUnlockRetry(() => homePcPost("check", { slot }));
    if (r) homePcSay(slot, homePcChecked(r));
  }
  const homePcBlocked = (r) => !r.connected ? "home_pc.check_off" : !r.same ? "home_pc.check_other" : !r.tmux ? "home_pc.check_logon" : "";
  // logged_in null: that PC's claude gave no answer that can be read, which is not "ready".
  const homePcChecked = (r) => t(homePcBlocked(r)
    || (r.logged_in === true ? "home_pc.check_ok" : r.logged_in === false ? "home_pc.check_login" : "home_pc.check_unsure"));
  // Looked at first: one already logged in is asked whether to log in again, and a PC that cannot start one says why.
  async function homePcLogin(slot) {
    const r = await withUnlockRetry(() => homePcPost("check", { slot }));
    if (!r) return;
    if (homePcBlocked(r)) return homePcSay(slot, homePcChecked(r));
    if (r.logged_in === true) {
      homePcSay(slot, homePcChecked(r));
      if (!(await ui.confirm(t("home_pc.login_again"), { ok: t("home_pc.login") }))) return;
    }
    homePcSay(slot, "");
    await ui.authLogin("claude", `ssh:home${slot}`);
  }
  async function homePcEnd(slot, ask) {
    if (ask && !(await ui.confirm(t("home_pc.end_confirm"), { ok: t("home_pc.end"), danger: true }))) return;
    const r = await homePcPost("revoke", { slot });       // no unlock: taking away is never held up
    homePcSay(slot, "");
    if (r.state === "revoked" && ask) ui.toast(t(r.stopped !== true ? "home_pc.ended_running" : "home_pc.ended"));
    ui.homesChanged();
  }

  function HomePcRow({ p, s }) {
    const btn = (cls, key, fn, off) => homePcHtml`<button type="button" class=${`${cls} auth-btn btn btn-outline btn-sm`} disabled=${!!off} onClick=${(ev) => homePcDo(ev, fn)}>${t(key)}</button>`;
    const state = p.state === "pending" ? t("home_pc.state_pending") : p.state === "revoking" || p.state === "unreadable" ? ""
      : p.connected === undefined ? t("home_pc.state_active") : t(p.connected ? "home_pc.state_on" : "home_pc.state_off");
    return homePcHtml`<div class="home-pc border-t border-border py-2" data-slot=${p.slot}>
      <div class="set-row"><span class="min-w-0 break-words">${p.label || t("home_pc.numbered", { n: p.slot })}</span><span class="home-pc-state text-sm text-muted-foreground">${state}</span></div>
      ${p.state === "revoking" ? homePcHtml`<div class="set-note">${t("home_pc.left")}</div>` : null}
      ${p.state === "unreadable" ? homePcHtml`<div class="set-note">${t("home_pc.unreadable")}</div>` : null}
      ${p.taken ? homePcHtml`<div class="set-note">${t("home_pc.taken")}</div>` : null}
      ${s.said[p.slot] ? homePcHtml`<div class="set-note home-pc-said">${s.said[p.slot]}</div>` : null}
      ${p.state === "pending" && !s.list.locked ? homePcHtml`
        <ol class="home-pc-steps m-0 flex list-none flex-col gap-4 p-0 py-2 text-sm">
          <li class="flex flex-col items-start gap-2"><span>${t("home_pc.step1")}</span>
            ${btn("home-pc-script", "home_pc.get_script", () => homePcStart(p.label))}</li>
          <li class="flex flex-col items-start gap-2"><span>${t("home_pc.step2")}</span>
            <textarea class="home-pc-text input box-border w-full" rows="3" spellcheck="false" autocomplete="off" aria-label=${t("home_pc.paste")} placeholder=${t("home_pc.paste")}
              value=${s.text} onInput=${(e) => setHomePc({ text: e.target.value })}></textarea>
            ${btn("home-pc-register", "home_pc.next", homePcRegister, !s.text.trim())}</li>
          <li>${t("home_pc.step3")}</li>
        </ol>` : null}
      <div class="movein-actions">
        ${p.state === "active" ? homePcHtml`
          ${btn("home-pc-check", "home_pc.check", () => homePcCheck(p.slot))}
          ${s.list.locked ? null : btn("home-pc-login", "home_pc.login", () => homePcLogin(p.slot))}` : null}
        ${btn("home-pc-end", p.state === "revoking" ? "home_pc.again" : p.state === "pending" ? "home_pc.stop_making" : "home_pc.end",
          () => homePcEnd(p.slot, p.state === "active" || p.state === "unreadable"))}
      </div>
    </div>`;
  }
  function HomePcs({ s }) {
    const list = s.list;
    if (!s.on || !list || !list.available) return null;
    const rows = list.slots.filter((p) => p.state !== "revoked");
    const making = rows.some((p) => p.state === "pending");
    return homePcHtml`
      <div class="set-note">${t("home_pc.about")}</div>
      <div class="set-note home-pc-admin">${t("home_pc.admin_note")}</div>
      <div class="set-note home-pc-seen">${t("home_pc.seen")}</div>
      <div class="set-note home-pc-usage">${t("home_pc.usage")}</div>
      ${rows.map((p) => homePcHtml`<${HomePcRow} key=${p.slot} p=${p} s=${s} />`)}
      ${list.error ? homePcHtml`<div class="set-note">${list.error}</div>` : null}
      ${rows.length && list.locked ? homePcHtml`<div class="movein-actions"><button type="button" class="home-pc-unlock auth-btn btn btn-outline btn-sm"
        onClick=${(ev) => homePcDo(ev, async () => { if (await withUnlockRetry(() => homePcPost("open"))) ui.homesChanged(); })}>${t("home_pc.unlock")}</button></div>` : null}
      ${!list.ready ? homePcHtml`<div class="set-note">${t("home_pc.not_ready")}</div>`
        : rows.length < list.max && !making ? homePcHtml`<div class="movein-actions">
          <input class="home-pc-name input" maxlength="40" aria-label=${t("home_pc.name")} placeholder=${t("home_pc.name")} value=${s.name}
            onInput=${(e) => setHomePc({ name: e.target.value })} />
          <button type="button" class="home-pc-add auth-btn btn btn-outline btn-sm" disabled=${!s.name.trim()}
            onClick=${(ev) => homePcDo(ev, () => homePcStart(s.name.trim()))}>${t("home_pc.add")}</button></div>` : null}`;
  }
  // 設定 opening asks again how each PC is (as movein.js's).
  if (homePcHost && homePcHtml) {
    const openSettings = ui.pages.settings;
    ui.pages.settings = (...a) => { const r = openSettings(...a); homePcRefresh(); return r; };
  }
  ui.homePc = { allow: (on) => { if (on !== homePcState.on) setHomePc({ on }); homePcRefresh(); } };
