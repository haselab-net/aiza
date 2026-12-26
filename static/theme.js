// The page's light or dark and its shadcn/ui base and accent colour sets: this browser's choice (aiza-theme,
// aiza-base, aiza-accent in localStorage), set on <html> before the page draws (a plain script in <head>), and
// again at once when another tab or page changes them (storage) or the device turns light or dark ("system").
// Every page drawn with style.css loads it (index.html, md-view.html, meet-screen.html).
(function () {
  var d = document.documentElement, q = matchMedia("(prefers-color-scheme: light)");
  function apply() {
    try {
      var m = localStorage.getItem("aiza-theme"), b = localStorage.getItem("aiza-base"), c = localStorage.getItem("aiza-accent");
      d.classList.toggle("light", m === "light" || (m === "system" && q.matches));
      if (b) d.dataset.base = b; else delete d.dataset.base;
      if (c) d.dataset.accent = c; else delete d.dataset.accent;
    } catch (e) { /* no storage: the default (dark, neutral) */ }
  }
  apply();
  addEventListener("storage", function (e) {
    if (e.key === null || /^aiza-(theme|base|accent)$/.test(e.key)) { apply(); if (window.aizaTheme.onchange) window.aizaTheme.onchange(); }
  });
  if (q.addEventListener) q.addEventListener("change", apply);
  window.aizaTheme = { apply: apply, onchange: null };
})();
