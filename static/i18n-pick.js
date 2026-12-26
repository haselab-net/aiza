// Which words the page reads (the deployment notes, 2026-12-06, the user):
// i18n.js holds every word in three languages; this page asks for the one it shows
// (i18n.js?lang=<code>, made by aiza-gateway from the same file) -- the same choice i18n.js
// itself reads (this browser's aiza-lang, a demo seat's own; Japanese by default).
// Written into the page here so that it runs, as i18n.js did, before everything after it.
// A language changed: i18n.js reloads the page, which asks again.
"use strict";
// A reload on a session (#<its id>, the deployment notes, 2026-12-06, the user): nothing of the list is drawn until that session's chat is shown, or the
// page decides otherwise (page.js ui.revealPage).
if (/^#[0-9a-f]{8,32}$/.test(location.hash)) document.documentElement.classList.add("opening-session");
(function () {
  const m = /^\/r\/[a-z0-9]{24}(?=\/)/.exec(location.pathname);
  const base = m ? m[0] : "";
  const LANGS = ["ja", "en", "zh-CN"];
  let v = null;
  try {
    const P = m ? `seat:${m[0].slice(3)}:` : "";
    v = localStorage.getItem(P + "aiza-lang");
    if (v === null && !m) v = localStorage.getItem("aigw-lang");   // aigw-legacy: i18n.js copies it over
  } catch (e) { /* storage blocked: Japanese, as i18n.js */ }
  const lang = LANGS.includes(v) ? v : "ja";
  document.write(`<script src="${base}/agents/i18n.js?lang=${encodeURIComponent(lang)}"><\/script>`);
})();
