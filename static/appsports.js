// ほかの人に見せているページ: a card of 設定. The ports of this user's devbox that others may open now
// (GET /apps-ports), and closing one (POST /apps-ports/close). Opening is asked by a chat (aiza-port) and
// allowed on its card. Shown only where the deployment lets others see pages ("available").
// Loaded after homepc.js and before app.js. Everything shown is text through Preact (escaped).
"use strict";

  const appsPortsHost = document.getElementById("apps-ports-card");
  const appsPortsHtml = window.htm && window.preact ? window.htm.bind(window.preact.h) : null;
  function appsPortsShow(r) {
    document.getElementById("set-appsports").hidden = !r.available;
    window.preact.render(appsPortsHtml`<${AppsPorts} ports=${r.available ? r.ports : []} />`, appsPortsHost);
  }
  async function appsPortsRefresh() {
    const r = await api("/apps-ports").catch(() => null);
    if (r) appsPortsShow(r);
  }
  function appsPortsClose(ev, port) {
    return ui.busy(ev.currentTarget, async () => {
      try {
        appsPortsShow(await api("/apps-ports/close", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ port }) }));
      } catch (e) {
        ui.toast(e.message, { error: true });
        await appsPortsRefresh();
      }
    });
  }
  function AppsPorts({ ports }) {
    const until = (exp) => new Date(exp * 1000).toLocaleString([], { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
    return appsPortsHtml`
      <div class="set-note">${t("apps_ports.about")}</div>
      ${ports.length ? null : appsPortsHtml`<div class="set-note apps-ports-none">${t("apps_ports.none")}</div>`}
      ${ports.map((p) => appsPortsHtml`<div class="apps-port set-row border-t border-border py-2" key=${p.port} data-port=${p.port}>
        <span class="min-w-0 break-words"><a class="apps-port-open" href=${p.url} target="_blank" rel="noopener">${p.port}</a>${" "}
          <span class="text-sm text-muted-foreground">${t("apps_ports.row", { people: p.for ? p.for.join(", ") : t("apps_ports.everyone"), until: until(p.exp) })}</span></span>
        <button type="button" class="apps-port-close auth-btn btn btn-outline btn-sm" onClick=${(ev) => appsPortsClose(ev, p.port)}>${t("apps_ports.close")}</button>
      </div>`)}`;
  }
  if (appsPortsHost && appsPortsHtml) {
    const openSettings = ui.pages.settings;
    ui.pages.settings = (...a) => { const r = openSettings(...a); appsPortsRefresh(); return r; };
  }
