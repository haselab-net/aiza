// 💬 聞く (aiza-quick-ask-1207, 2026-12-07): a quick question, answered at once. The button on the
// list's bar opens this panel: a field to write in at once, and this user's recent unnamed
// conversations (7 days; older ones are archived). Sent, the conversation opens in the chat
// (its answer streams there as it comes); its 「名前を付けて一覧へ」 makes it an ordinary session
// in the list. Only its owner sees it. Read when first pressed (ui.load("ask")).
(function () {
  const t = window.aizaI18n.t;
  const JSONH = { "Content-Type": "application/json" };
  const panel = document.getElementById("ask-panel");
  const btn = document.getElementById("ask-btn");
  let sending = false;

  panel.innerHTML = `
    <form class="ask-form">
      <textarea class="ask-input" rows="2" enterkeyhint="send"></textarea>
      <button type="submit" class="ask-send btn btn-default"></button>
    </form>
    <div class="ask-recent"></div>`;
  const form = panel.querySelector(".ask-form");
  const input = panel.querySelector(".ask-input");
  const sendB = panel.querySelector(".ask-send");
  const recent = panel.querySelector(".ask-recent");
  input.placeholder = t("ask.placeholder");
  sendB.textContent = t("ask.send");

  const day = (ts) => {
    if (!ts) return "";
    const d = new Date(ts * 1000);
    return `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  };

  async function openOne(id) {
    await ui.names.refresh();
    const meta = ui.names.raw(id);
    if (!meta) return;
    close();
    chatNow.open(meta);
  }

  async function fillRecent() {
    let items = [];
    try { items = (await api("/ask")).items || []; } catch (e) { /* the field still works */ }
    recent.replaceChildren();
    if (!items.length) return;
    const head = document.createElement("div");
    head.className = "ask-recent-head";
    head.textContent = t("ask.recent");
    recent.appendChild(head);
    for (const it of items) {
      // a jump to that chat: a link (the deployment notes), its plain tap opened here
      const b = ui.rowLink(document.createElement("a"));
      b.href = ui.sessionHref({ id: it.id });
      b.className = "ask-row jump";
      b.dataset.id = it.id;
      const when = document.createElement("span");
      when.className = "ask-when";
      when.textContent = day(it.created_ts);
      const what = document.createElement("span");
      what.className = "ask-what";
      what.textContent = it.label || "…";
      b.append(when, what);
      b.addEventListener("click", () => openOne(it.id));
      recent.appendChild(b);
    }
  }

  async function send() {
    const text = input.value.trim();
    if (!text || sending) return;
    sending = true;
    // 処理中 on the send button, by Enter too (the deployment notes); a failure: red, and its reason
    await ui.busy(sendB, async () => {
      const meta = await api("/ask", { method: "POST", headers: JSONH, body: JSON.stringify({ text }) });
      input.value = "";
      await openOne(meta.id);
    }).catch(() => {});
    sending = false;
  }
  form.addEventListener("submit", (e) => { e.preventDefault(); send(); });
  input.addEventListener("keydown", (e) => {
    // Enter sends (Shift+Enter a new line), as the chat's composer; not while converting
    if (e.key === "Enter" && !e.shiftKey && !ui.imeEnter(e)) { e.preventDefault(); send(); }
    else if (e.key === "Escape") { e.preventDefault(); close(); }
  });

  function open() {
    panel.hidden = false;
    btn.classList.add("active");
    btn.setAttribute("aria-expanded", "true");
    input.focus();
    fillRecent();
  }
  function close() {
    panel.hidden = true;
    btn.classList.remove("active");
    btn.setAttribute("aria-expanded", "false");
  }

  // The field opens at once with what it had; 「〜について」 from the conversation replaces it when it
  // comes, unless the person has typed meanwhile. None made: the field stays as it was.
  function suggest(id) {
    const field = [...document.querySelectorAll(".aiza-pop input[name=v]")].pop();
    if (!field) return;
    let typed = false;
    field.addEventListener("input", () => { typed = true; });
    const was = field.value;
    api(`/ask/${encodeURIComponent(id)}/title`, { method: "POST" }).then((r) => {
      if (!r.title || typed || !field.isConnected || field.value !== was) return;
      field.value = r.title;
      field.select();
    }).catch(() => {});
  }

  // 名前を付けて一覧へ: an ordinary session in the list from here on (its conversation resumed in a pane).
  // Resolves to it; nothing when not named. `title`: why it is asked (share.js, before a 接続).
  async function name(meta, title) {
    if (!meta || meta.preset !== "ask") return;
    const asked = ui.ask(title || t("ask.name_title"), meta.label || "");
    suggest(meta.id);
    const label = await asked;
    if (label == null || !label.trim()) return;
    let named;
    try {
      named = await api(`/ask/${encodeURIComponent(meta.id)}/name`, { method: "POST", headers: JSONH, body: JSON.stringify({ label: label.trim() }) });
    } catch (e) {
      ui.toast(e.message, { error: true });
      return;
    }
    await ui.names.refresh();
    const s = ui.names.raw(named.id);
    if (s && chatNow.id === meta.id) chatNow.open(s);   // from its chat; a tree's drop stays on the tree
    ui.toast(t("ask.named", { s: label.trim() }));
    return s;
  }

  ui.quickAsk = { toggle: () => (panel.hidden ? open() : close()), open, close, name };
})();
