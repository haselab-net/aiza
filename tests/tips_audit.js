// ⓘ 説明を見る, its audit (2026-12-05, the user):
// every shown thing a person can press, and every mark (an icon, a state's dot, a date), has its own
// explanation -- a title, or data-tip where a hover's tooltip would be in the way (a whole row). A mark
// inside a button with one is explained by the button. Returns what has none, as short descriptions.
// Exempt (the table in tests/test_page_tips_all.py says why): the links a message's writer put in it,
// the notes (.aiza-toasts: their words are the explanation), and a pop's own text.
window.__tipsAudit = (root = document.body, all = false) => {
  // all: also what has words, "⇒" them; "title": only what has nothing but its own title or data-tip
  const EXEMPT = ".aiza-toasts, #probe-out, .pop-text";
  // what a message itself holds: the links and pictures its writer put in it (not the page's)
  const CONTENT = "#messages .bubble a:not(.attachment-card), #messages .bubble .md-table *, #agents-pane .agent-detail-body a";
  const PRESS = "button, a[href], input:not([type=hidden]), select, textarea, summary, [role=button], [role=tab], [role=checkbox], [onclick], [tabindex]:not([tabindex='-1'])";
  const MARK = /[\p{Extended_Pictographic}←-⏿①-➿⬀-⯿●○◐◑◯▶▸▾▿⋯…✓✕×]/u;
  const DATE = /^(\d{1,2}[/:月]\d{1,2}|\d+\s*(分|時間|日|週|秒|min|h|d)|昨日|今日|今|now)/;
  const shown = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return false;
    const cs = getComputedStyle(el);
    return cs.visibility !== "hidden" && cs.display !== "none" && Number(cs.opacity) > 0.05;
  };
  const tip = (el) => (window.aizaTips ? window.aizaTips.own(el) : el.getAttribute("title") || el.dataset.tip || "").trim();
  const pointer = (el) => getComputedStyle(el).cursor === "pointer";
  const name = (el) => {
    const t = (el.getAttribute("aria-label") || el.textContent || el.value || el.placeholder || "").trim().replace(/\s+/g, " ").slice(0, 24);
    return `${el.tagName.toLowerCase()}${el.id ? "#" + el.id : ""}${el.classList.length ? "." + [...el.classList].slice(0, 2).join(".") : ""} 「${t}」`;
  };
  const miss = [];
  for (const el of root.querySelectorAll("*")) {
    if (el.closest(EXEMPT) || el.matches(CONTENT) || !shown(el)) continue;
    // an icon (icons.js: a Lucide svg with its emoji as hidden text) counts as the letter it was: its
    // insides are not things of their own, and the words around it are read as one text, as before
    if (el.closest(".ic")) continue;
    // something to press: by its kind, or a pointer of its own (not one it only takes from its parent)
    const press = el.matches(PRESS) || (pointer(el) && !(el.parentElement && pointer(el.parentElement)) && !el.closest("label"));
    const text = [...el.children].some((c) => !c.matches(".ic")) ? "" : (el.textContent || "").trim();
    const mark = !press && !!text && text.length <= 6 && (MARK.test(text) || DATE.test(text));
    if (!press && !mark) continue;
    if (tip(el)) {
      const fromTable = window.aizaTips && window.aizaTips.rules.some(([sel]) => el.matches(sel));
      if (all === true || (all === "title" && !fromTable)) miss.push(name(el) + " ⇒ " + tip(el));
      continue;
    }
    if (press && el.closest("label") && tip(el.closest("label"))) continue;    // a checkbox explained by its label
    const host = el.parentElement && el.parentElement.closest("button, a[href], [role=button], [role=tab], label, summary, [title]");
    if (mark && host && tip(host)) continue;
    if (press && el.matches("a[href], [role=tab]") && host && tip(host)) continue;
    miss.push(name(el));
  }
  return [...new Set(miss)];
};
