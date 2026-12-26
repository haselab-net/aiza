// 🛡 Root cards (the deployment notes, 2026-12-09): a root duty asks this person to allow something. A band
// under the top bar, not any session's. Choosing an option asks for the passkey; aiza-unlockd checks it
// (through aiza-gateway, not this person's backend), so nothing of theirs can answer in their place.
// The duty's text, effect and options are shown as plain text only. After an answer the band says what
// was chosen and when it takes effect; until then it can be taken back (again with the passkey).
// Loaded after api.js (requestOptionsFromWire, credentialToJSON); keeps its own names to itself.
"use strict";
(() => {
  const box = document.getElementById("root-cards");
  if (!box) return;
  let busy = false;
  const url = (p) => `${window.aizaBase}/agents/root-cards${p}`;

  async function post(p, body) {
    const r = await fetch(url(p), { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok || !j.ok) throw new Error(j.error || `${r.status}`);
    return j;
  }

  async function answer(card, option, note) {
    if (busy) return;
    busy = true;
    note.textContent = "";
    try {
      if (!window.PublicKeyCredential) throw new Error(t("api.browser_does_not_support_passkeys"));
      const begin = await post(`/${card.id}/begin`, { option });
      const cred = await navigator.credentials.get({ publicKey: requestOptionsFromWire(begin.options) });
      await post(`/${card.id}/finish`, { credential: credentialToJSON(cred) });
    } catch (e) {
      note.textContent = t("rootcards.failed", { err: e.message });
    } finally {
      busy = false;
    }
    load();
  }

  function el(tag, cls, text) {
    const x = document.createElement(tag);
    if (cls) x.className = cls;
    if (text != null) x.textContent = text;
    return x;
  }

  function render(cards) {
    if (busy) return;
    box.replaceChildren();
    box.hidden = !cards.length;
    for (const c of cards) {
      const d = el("div", "root-card");
      const title = el("div", "root-card-title");
      window.aizaIcons.setLabel(title, t("rootcards.title"));
      d.append(title);
      d.append(el("div", "root-card-text", String(c.text || "")));
      if (c.effect) d.append(el("div", "root-card-effect", `${t("rootcards.effect")} ${c.effect}`));
      const row = el("div", "root-card-row");
      const note = el("div", "root-card-note");
      if (c.state === "open") {
        (c.options || []).forEach((o, i) => {
          const b = el("button", "root-card-opt btn btn-sm " + (i ? "btn-outline" : "btn-default"), String(o));   // shadcn's Button (C3, 12/16): the first choice default, the rest outline
          b.type = "button";
          b.addEventListener("click", () => answer(c, i, note));
          row.append(b);
        });
        note.textContent = t("rootcards.passkey_note");
      } else {
        const at = c.takes_effect_at ? new Date(c.takes_effect_at * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";
        row.append(el("span", "root-card-done", t("rootcards.answered", { answer: String(c.answer || ""), time: at })));
        const u = el("button", "root-card-undo btn btn-outline btn-sm", t("rootcards.undo"));
        u.type = "button";
        u.addEventListener("click", () => answer(c, "undo", note));
        row.append(u);
      }
      d.append(row, note);
      box.append(d);
    }
  }

  async function load() {
    try {
      const r = await fetch(url(""), { credentials: "same-origin" });
      if (!r.ok) return;
      const j = await r.json();
      render(Array.isArray(j.cards) ? j.cards : []);
    } catch (e) {
      // offline for a moment: the next round shows them
    }
  }

  load();
  setInterval(load, 60000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) load(); });
})();
