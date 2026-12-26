// The outbox .md viewer's page (md-view.html, the deployment notes). Query:
// session, owner (a shared session), and either file (a top-level outbox
// file, GET .../files/<name>) or path (a file inside an outbox folder, GET
// .../outbox-files/<path>); name is what to call it. Relative links and
// images resolve inside the same outbox, never above it.
"use strict";
(function () {
  window.aizaI18n.apply(document.documentElement);
  const qs = new URLSearchParams(location.search);
  // a session's id (12 hex digits) and its owner's name only: never a path into
  // another route (the audit, 2026-11-29: M1). One that is not that form
  // opens nothing -- not even the viewer's own session of that id.
  const SESSION_RE = /^[0-9a-f]{12}$/, OWNER_RE = /^[a-z_][a-z0-9_-]{0,31}$/;
  const rawSession = qs.get("session") || "", rawOwner = qs.get("owner");
  const formOk = SESSION_RE.test(rawSession) && (rawOwner === null || OWNER_RE.test(rawOwner));
  const session = formOk ? rawSession : "";
  const owner = formOk && rawOwner ? rawOwner : "";
  const file = qs.get("file") || "", path = (qs.get("path") || "").replace(/^\/+/, "");
  const name = qs.get("name") || (path || file).split("/").pop() || "";
  const $ = (id) => document.getElementById(id);
  const api = (suffix) => `${window.aizaBase}/agents/api${owner ? `/shared/${encodeURIComponent(owner)}` : ""}/sessions/${session}${suffix}`;
  const outboxUrl = (rel) => api(`/outbox-files/${rel.split("/").map(encodeURIComponent).join("/")}`);
  const src = file ? api(`/files/${encodeURIComponent(file)}`) : outboxUrl(path);
  const dir = path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "";

  // A path relative to this file's folder, inside the outbox: null if it
  // leaves it (.. above the top), is absolute, or names nothing.
  function inOutbox(rel) {
    const clean = rel.split("#")[0].split("?")[0];
    if (!clean || clean.startsWith("/")) return null;
    let parts;
    try { parts = (dir ? dir.split("/") : []).concat(clean.split("/").map(decodeURIComponent)); } catch (e) { return null; }
    const out = [];
    for (const p of parts) {
      if (p === "" || p === ".") continue;
      if (p === "..") { if (!out.length) return null; out.pop(); continue; }
      if (p.includes("\\") || p.includes("\u0000")) return null;
      out.push(p);
    }
    return out.length ? out.join("/") : null;
  }
  const viewer = (rel) => {
    const p = new URLSearchParams({ session, path: rel });
    if (owner) p.set("owner", owner);
    return `${window.aizaBase}/agents/md-view.html?${p}`;
  };
  const opts = {
    resolveLink: (url) => {
      const rel = inOutbox(url);
      if (!rel) return null;
      // another file's heading: its id as that page will make it (md-h-…, M2)
      const hash = url.includes("#") ? "#" + window.aizaMarkdown.anchorId(decodeURIComponentSafe(url.slice(url.indexOf("#") + 1))) : "";
      return /\.(md|markdown)$/i.test(rel) ? { href: viewer(rel) + hash, newTab: false } : { href: outboxUrl(rel), newTab: true };
    },
    resolveImage: (url) => { const rel = inOutbox(url); return rel ? outboxUrl(rel) : null; },
  };

  document.title = name ? `${name} — ${t("mdview.title")}` : t("mdview.title");
  $("md-name").textContent = name;
  const dl = $("md-dl");
  dl.textContent = t("mdview.download");
  dl.href = src;
  dl.setAttribute("download", name || "file.md");
  const show = (raw) => {
    $("md-out").hidden = raw;
    $("md-src").hidden = !raw;
    $("md-raw").textContent = t(raw ? "mdview.rendered" : "mdview.raw");
    $("md-raw").setAttribute("aria-pressed", raw ? "true" : "false");
  };
  let raw = false;
  $("md-raw").addEventListener("click", () => { raw = !raw; show(raw); });
  function decodeURIComponentSafe(x) { try { return decodeURIComponent(x); } catch (e) { return x; } }
  const fail = (msg) => { const e = $("md-error"); e.textContent = msg; e.hidden = false; };
  if (!session || !(file || path)) { fail(t("mdview.no_file")); return; }
  fetch(src, { credentials: "same-origin" }).then(async (res) => {
    if (!res.ok) throw new Error(String(res.status));
    const text = new TextDecoder("utf-8").decode(await res.arrayBuffer());
    $("md-src").textContent = text;
    if (text.length > 2000000) { raw = true; show(true); return; }   // too big to lay out: the text itself
    $("md-out").appendChild(window.aizaMarkdown.toDom(window.aizaMarkdown.parse(text), opts));
    // only a heading of the file (md-h-…), never one of the page's own parts
    const want = location.hash ? decodeURIComponentSafe(location.hash.slice(1)) : "";
    if (want.startsWith("md-h-")) { const h = document.getElementById(want); if (h) h.scrollIntoView(); }
  }).catch((e) => fail(t("common.could_not_load_err", { err: e.message })));
})();
