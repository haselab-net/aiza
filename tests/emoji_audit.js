// The emoji audit (2026-12-16, the user): the shown text of the
// page's own words holds no emoji -- each became a Lucide icon (static/icons.js: span.ic, its emoji
// only as hidden text). Not asked: what a person or the AI wrote ([data-raw], a message's bubble),
// what one types (input, textarea), code and pre, and the icons' own text; a select's options are
// asked apart (below).
// Returns the texts that still show one, as "where 「text」".
window.__emojiAudit = (root = document.body) => {
  const SKIP = "script,style,noscript,textarea,input,select,option,code,pre,.ic,[data-raw],#probe-out," +
    "#messages .bubble.user > *:not(.tag), #messages .bubble.agent > .md, .agent-detail-body";
  const EMOJI = /[\p{Extended_Pictographic}▶✓✕☰ⓘ⋯]/u;
  const shown = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return false;
    const cs = getComputedStyle(el);
    return cs.visibility !== "hidden" && cs.display !== "none";
  };
  const where = (el) => `${el.tagName.toLowerCase()}${el.id ? "#" + el.id : ""}${el.classList.length ? "." + [...el.classList].slice(0, 2).join(".") : ""}`;
  const out = [];
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  while (w.nextNode()) {
    const n = w.currentNode, el = n.parentElement;
    if (!el || !EMOJI.test(n.data) || el.closest(SKIP) || !shown(el)) continue;
    out.push(`${where(el)} 「${n.data.trim().replace(/\s+/g, " ").slice(0, 30)}」`);
  }
  // A choice's words (an option, a group's name) too: no icon fits in one, so the page's own words there
  // do without (2026-12-23). The fixtures name nothing with an emoji (a person's own name may). Not ♀ ♂:
  // the voices keep them as letters (tools/icon-table/map.py).
  for (const sel of root.querySelectorAll("select")) {
    if (sel.closest("[data-raw],#probe-out") || !shown(sel)) continue;
    for (const o of sel.querySelectorAll("option,optgroup")) {
      const text = o.label.replace(/[♀♂]/g, "");
      if (EMOJI.test(text)) out.push(`${where(sel)} option 「${text.trim().slice(0, 30)}」`);
    }
  }
  return [...new Set(out)];
};
