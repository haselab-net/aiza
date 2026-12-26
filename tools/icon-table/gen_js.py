"""Write static/icons.js from map.py: the page's marks as Lucide icons; and the shapes the style draws
(map.py CSS_ICONS) into style.css and outbox-browse.html.
    python3 tools/icon-table/gen_js.py <unpacked lucide-static package dir> [repo]
"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from map import M, EXTRA, CSS_ICONS, svg_file

LUCIDE = sys.argv[1]
REPO = sys.argv[2] if len(sys.argv) > 2 else "."
VER = json.load(open(f"{LUCIDE}/package.json"))["version"]


def inner(name):
    t = open(svg_file(LUCIDE, name), encoding="utf-8").read()
    body = re.search(r"<svg[^>]*>(.*)</svg>", t, re.S).group(1)
    return re.sub(r"\s+", " ", body).replace("> <", "><").replace(" />", "/>").strip()


icon_lines, mark_lines, used = [], [], {}
for row in M:
    sym, mean, kind, cands = row[:4]
    if not cands:
        continue
    labels = row[5] if len(row) > 5 and row[5] else None
    sems = row[6] if len(row) > 6 else []
    sems = sems * len(cands) if len(sems) == 1 else sems
    # more meanings than icons: the extra meanings use the last icon (🏠: the host's place, the home branch)
    pairs = list(zip(cands, sems)) + [(cands[-1], x) for x in sems[len(cands):]]
    for j, (lucide, sem) in enumerate(pairs):
        use = f"{mean}" + (f"({labels[j]})" if labels and j < len(labels) else "") + ("(2つ目の意味)" if j >= len(cands) else "")
        icon_lines.append(f'    {sem}: {json.dumps(lucide)},{" " * max(1, 22 - len(sem) - len(lucide))}// {sym} {use}')
        used[lucide] = inner(lucide)
        for after, extra, icon, comment in EXTRA:
            if after == sem:
                icon_lines.append(f'    {extra}: {json.dumps(icon)},{" " * max(1, 22 - len(extra) - len(icon))}// {comment}')
                used[icon] = inner(icon)
    mark_lines.append(f"    {json.dumps(sym, ensure_ascii=False)}: {json.dumps(sems[0])},")

svg_lines = [f"    {json.dumps(n)}: {json.dumps(v)}," for n, v in sorted(used.items())]
marks = sorted((r[0] for r in M if r[3]), key=len, reverse=True)   # 🧑‍🤝‍🧑 before 🧑
alts = "|".join(re.escape(m).replace("\\", "\\\\") for m in marks)

js = f'''// icons.js -- the page's marks as Lucide icons (2026-12-16, the user: every emoji of the page's own words
// becomes a Lucide icon; the table: /agents/icons.html). Made by tools/icon-table/gen_js.py from
// tools/icon-table/map.py: do not edit by hand. Icons: Lucide {VER} (ISC: LICENSE-lucide, in static/vendor or beside this file).
// bee-side: drawn for this page (tools/icon-table/own/).
//
// Replaced when drawn, never afterwards (no watching the DOM): code that draws a word passes it through
// label() (Preact), setLabel()/labelNodes() (DOM) or labelHTML() (an HTML string), and an icon of its own
// is ic(ICON.<meaning>). Call an icon by its meaning, never by its Lucide name: one icon may serve two
// meanings (ICON.stopSession and ICON.stopMany are both circle-stop), each keeps its own name.
// The emoji stays in the icon's span as hidden text, so the text (textContent, copying) is what it was.
// Not for what a person wrote (a chat, a title, a note), nor in input, textarea, option, code or pre.
(function () {{
  "use strict";
  // ICON.<meaning> = the Lucide icon; the comment: the emoji it replaces and what it is used for.
  const ICON = Object.freeze({{
{chr(10).join(icon_lines)}
  }});
  // Each emoji of the page's words -> its meaning (label() splits a word on these).
  const MARK = {{
{chr(10).join(mark_lines)}
  }};
  // Lucide's drawing of each icon used (inside a 24x24 viewBox).
  const SVG = {{
{chr(10).join(svg_lines)}
  }};
  const RE = new RegExp("(?:{alts})[\\uFE0E\\uFE0F]?", "gu");
  const ESC = {{ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }};
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ESC[c]);

  // The inside of an icon's span: the drawing, then the emoji as hidden text.
  function icInner(name, ch) {{
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" ' +
      'stroke-linejoin="round" focusable="false">' + (SVG[name] || "") + "</svg>" +
      (ch ? '<span class="ic-t">' + esc(ch) + "</span>" : "");
  }}
  // cls: the place's own class beside .ic (its size).
  function icHTML(name, ch, cls) {{
    return '<span class="ic' + (cls ? " " + cls : "") + '" aria-hidden="true">' + icInner(name, ch) + "</span>";
  }}
  function ic(name, ch) {{
    const s = document.createElement("span");
    s.className = "ic"; s.setAttribute("aria-hidden", "true");
    s.innerHTML = icInner(name, ch);
    return s;
  }}
  // A word cut into [text, mark, text, mark, ...]: each mark {{ ch, name }}.
  function split(text) {{
    const out = [];
    let at = 0;
    for (const m of String(text).matchAll(RE)) {{
      out.push(text.slice(at, m.index), {{ ch: m[0], name: ICON[MARK[m[0].replace("\\uFE0F", "")]] }});
      at = m.index + m[0].length;
    }}
    out.push(String(text).slice(at));
    return out;
  }}
  function labelNodes(text) {{
    const f = document.createDocumentFragment();
    for (const p of split(text == null ? "" : text)) {{
      if (typeof p === "string") {{ if (p) f.append(p); }}
      else f.append(ic(p.name, p.ch));
    }}
    return f;
  }}
  function setLabel(el, text) {{
    if (/^(OPTION|TEXTAREA|INPUT|TITLE|CODE|PRE)$/.test(el.tagName)) el.textContent = text;
    else el.replaceChildren(labelNodes(text));
  }}
  function labelHTML(text) {{
    return split(text == null ? "" : text).map((p) => typeof p === "string" ? esc(p) : icHTML(p.name, p.ch)).join("");
  }}
  // Preact: the word as children (strings and icon spans), for html`<b>${{label(word)}}</b>`.
  function label(text) {{
    if (typeof text !== "string") return text;   // a part already (a vnode, null): as it is
    const h = window.preact.h;
    const parts = split(text == null ? "" : text);
    if (parts.length === 1) return parts[0];
    return parts.map((p, i) => typeof p === "string" ? p :
      h("span", {{ key: "ic" + i, class: "ic", "aria-hidden": "true", dangerouslySetInnerHTML: {{ __html: icInner(p.name, p.ch) }} }}));
  }}
  // Preact: one icon by its meaning, html`${{icv(ICON.homeBranch, "🏠")}}`.
  function icv(name, ch, key, cls) {{
    return window.preact.h("span", {{ key, class: cls ? "ic " + cls : "ic", "aria-hidden": "true", dangerouslySetInnerHTML: {{ __html: icInner(name, ch) }} }});
  }}
  // The page's own markup (index.html), once, as it is first drawn (after aizaI18n.apply): its words
  // and the marks written in it. Not a watch: what code draws later goes through the calls above.
  const SKIP = "script,style,textarea,input,select,option,code,pre,.ic,[data-raw]";
  function paintStatic(root) {{
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {{
      acceptNode: (n) => (RE.lastIndex = 0, RE.test(n.data)) && !n.parentElement.closest(SKIP)
        ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT,
    }});
    const found = [];
    while (w.nextNode()) found.push(w.currentNode);
    for (const n of found) n.replaceWith(labelNodes(n.data));
    // A button's mark that is no character of a word: <span data-ic="<meaning>">, its class kept.
    for (const el of root.querySelectorAll("[data-ic]")) {{
      const s = ic(ICON[el.dataset.ic]);
      s.classList.add(...el.classList);
      el.replaceWith(s);
    }}
  }}
  // The pages of their own (outbox-browse, md-view, the extensions' pages) have no tw.css: the icon's
  // shape comes with this file, at the head's start and with no weight (:where), so a page's own wins.
  if (document.head && !document.getElementById("aiza-icons-css")) {{
    const css = document.createElement("style");
    css.id = "aiza-icons-css";
    // In a layer of its own, first, so the lowest: outside a layer it out-ranked every layered rule of
    // tw.css whatever their weight (12/16: the round button's mark kept 1.1em).
    css.textContent = "@layer aiza-icons{{:where(.ic){{display:inline-block;width:1.1em;height:1.1em;vertical-align:-0.2em;flex:none;position:relative}}" +
      ":where(.ic>svg){{display:block;width:100%;height:100%}}" +
      ":where(.ic-t){{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap;border:0}}}}";
    document.head.prepend(css);
  }}
  window.aizaIcons = {{ ICON, ic, icv, icHTML, label, labelNodes, labelHTML, setLabel, split, paintStatic }};
}})();
'''
open(f"{REPO}/static/icons.js", "w", encoding="utf-8").write(js)
print(len(js), len(used), "icons")


def data_url(name, filled):
    paint = "fill='black'" if filled else "fill='none'"
    body = inner(name).replace('"', "'")
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' {paint} stroke='black' stroke-width='2' "
           f"stroke-linecap='round' stroke-linejoin='round'>{body}</svg>")
    return 'url("data:image/svg+xml,' + svg.replace("%", "%25").replace("<", "%3C").replace(">", "%3E").replace("#", "%23") + '")'


def css_block(path, icons):
    """Put the shapes' variables between the file's icons:begin and icons:end marks."""
    text = open(path, encoding="utf-8").read()
    rows = "".join(f"  --ic-{n}{'-fill' if f else ''}: {data_url(n, f)};\n" for n, f in icons)
    new, count = re.subn(r"(/\* icons:begin[^\n]*\*/\n).*?(/\* icons:end \*/)",
                         lambda m: m.group(1) + ":root {\n" + rows + "}\n" + m.group(2), text, flags=re.S)
    assert count == 1, f"{path}: icons:begin / icons:end"
    open(path, "w", encoding="utf-8").write(new)


css_block(f"{REPO}/static/style.css", CSS_ICONS)
css_block(f"{REPO}/static/outbox-browse.html", [("database", False)])
