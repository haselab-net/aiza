// Markdown for the outbox viewer (md-view.html, the deployment notes, 2026-11-28, the
// user). Our own small renderer, no
// library and nothing from a CDN.
//
// Safe by construction: parse() makes a plain tree ({t: "h", level, kids} ...)
// and toDom() builds it with createElement / textContent only -- never a
// string parsed as HTML -- so raw HTML in the text is shown as text, never
// run. Links and images go through the caller's resolveLink/resolveImage;
// a link that is not http(s)/mailto/a page anchor/a path in the same outbox
// (javascript:, data:, vbscript:, //host ...) is dropped to its text.
//
// Covers: ATX and setext headings, paragraphs, **strong**, *em*, ~~del~~,
// `code`, fenced and indented code, > quotes, - / 1. lists (nested, [ ]
// tasks), | tables | with alignment, ---, [links](url), ![images](url),
// <autolinks>, bare https:// URLs, hard breaks.
"use strict";
(function (root) {
  const FENCE = /^ {0,3}(`{3,}|~{3,})\s*([^`\s]*)[^`]*$/;
  const ATX = /^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$/;
  const HR = /^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$/;
  const LIST = /^( {0,3})([-*+]|\d{1,9}[.)])([ \t]+|$)/;
  const QUOTE = /^ {0,3}> ?/;
  const TABLE_SEP = /^ {0,3}\|?[ \t]*:?-+:?[ \t]*(\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$/;
  const SETEXT = /^ {0,3}(=+|-+)[ \t]*$/;

  const blank = (s) => /^[ \t]*$/.test(s);
  const indentOf = (s) => { let n = 0; for (const c of s) { if (c === " ") n++; else if (c === "\t") n += 4 - (n % 4); else break; } return n; };
  const dedent = (s, n) => { let i = 0, w = 0; while (i < s.length && w < n && (s[i] === " " || s[i] === "\t")) { w += s[i] === "\t" ? 4 - (w % 4) : 1; i++; } return s.slice(i); };
  const startsBlock = (s) => FENCE.test(s) || ATX.test(s) || HR.test(s) || QUOTE.test(s) || LIST.test(s);

  function splitRow(line) {
    let s = line.trim();
    if (s.startsWith("|")) s = s.slice(1);
    if (s.endsWith("|") && !s.endsWith("\\|")) s = s.slice(0, -1);
    const out = [];
    let cur = "";
    for (let i = 0; i < s.length; i++) {
      if (s[i] === "\\" && s[i + 1] === "|") { cur += "|"; i++; continue; }
      if (s[i] === "|") { out.push(cur.trim()); cur = ""; continue; }
      cur += s[i];
    }
    out.push(cur.trim());
    return out;
  }

  function blocks(lines, depth) {
    const out = [];
    let i = 0;
    if (depth > 40) return [{ t: "p", kids: inline(lines.join("\n"), 0) }];
    while (i < lines.length) {
      const line = lines[i];
      if (blank(line)) { i++; continue; }
      let m;
      if ((m = FENCE.exec(line))) {
        const fence = m[1], body = [];
        const ind = indentOf(line);
        i++;
        while (i < lines.length && !new RegExp("^ {0,3}" + fence[0] + "{" + fence.length + ",}[ \\t]*$").test(lines[i])) body.push(dedent(lines[i++], ind));
        i++;
        out.push({ t: "code", lang: m[2] || "", text: body.join("\n") });
        continue;
      }
      if (indentOf(line) >= 4) {
        const body = [];
        while (i < lines.length && (indentOf(lines[i]) >= 4 || blank(lines[i]))) body.push(dedent(lines[i++], 4));
        while (body.length && blank(body[body.length - 1])) body.pop();
        out.push({ t: "code", lang: "", text: body.join("\n") });
        continue;
      }
      if ((m = ATX.exec(line))) {
        out.push({ t: "h", level: m[1].length, kids: inline(m[2] || "", 0) });
        i++;
        continue;
      }
      if (HR.test(line)) { out.push({ t: "hr" }); i++; continue; }
      if (QUOTE.test(line)) {
        const body = [];
        while (i < lines.length && !blank(lines[i]) && (QUOTE.test(lines[i]) || !startsBlock(lines[i]))) body.push(lines[i++].replace(QUOTE, ""));
        out.push({ t: "quote", kids: blocks(body, depth + 1) });
        continue;
      }
      if (line.includes("|") && i + 1 < lines.length && TABLE_SEP.test(lines[i + 1]) && lines[i + 1].includes("-")) {
        const head = splitRow(line);
        const align = splitRow(lines[i + 1]).map((c) => (c.startsWith(":") && c.endsWith(":") ? "center" : c.endsWith(":") ? "right" : c.startsWith(":") ? "left" : ""));
        i += 2;
        const rows = [];
        while (i < lines.length && !blank(lines[i]) && lines[i].includes("|")) rows.push(splitRow(lines[i++]));
        const cell = (c) => inline(c, 0);
        out.push({ t: "table", align, head: head.map(cell), rows: rows.map((r) => head.map((_, k) => cell(r[k] || ""))) });
        continue;
      }
      if ((m = LIST.exec(line))) {
        const ordered = /\d/.test(m[2]);
        const start = ordered ? parseInt(m[2], 10) : null;
        const items = [];
        const base = m[1].length;
        while (i < lines.length) {
          const lm = LIST.exec(lines[i]);
          if (!lm || lm[1].length > base + 3 || /\d/.test(lm[2]) !== ordered) break;
          const pad = lm[1].length + lm[2].length + (lm[3] ? Math.min(lm[3].length, 4) : 1);
          const body = [lines[i].slice(lm[0].length)];
          i++;
          while (i < lines.length) {
            const l = lines[i];
            if (blank(l)) {
              // a blank line ends the item unless what follows is indented into it
              let j = i;
              while (j < lines.length && blank(lines[j])) j++;
              if (j < lines.length && indentOf(lines[j]) >= pad) { while (i < j) { body.push(""); i++; } continue; }
              break;
            }
            if (indentOf(l) >= pad) { body.push(dedent(l, pad)); i++; continue; }
            if (LIST.test(l) || startsBlock(l)) break;
            body.push(l.trim()); i++;   // a lazy continuation of the paragraph
          }
          let check = null;
          const tm = /^\[([ xX])\][ \t]+/.exec(body[0]);
          if (tm) { check = tm[1] !== " "; body[0] = body[0].slice(tm[0].length); }
          const kids = blocks(body, depth + 1);
          items.push({ check, kids });
          while (i < lines.length && blank(lines[i])) {
            let j = i;
            while (j < lines.length && blank(lines[j])) j++;
            const nm = j < lines.length && LIST.exec(lines[j]);
            if (nm && nm[1].length <= base + 3 && /\d/.test(nm[2]) === ordered) i = j; else break;
          }
        }
        out.push({ t: "list", ordered, start, items });
        continue;
      }
      // a paragraph, or a setext heading
      const para = [line];
      i++;
      while (i < lines.length && !blank(lines[i])) {
        const sm = SETEXT.exec(lines[i]);
        if (sm) { i++; out.push({ t: "h", level: sm[1][0] === "=" ? 1 : 2, kids: inline(para.join("\n"), 0) }); para.length = 0; break; }
        if (startsBlock(lines[i])) break;
        para.push(lines[i++]);
      }
      if (para.length) out.push({ t: "p", kids: inline(para.join("\n"), 0) });
    }
    return out;
  }

  // ---- inline ----
  const PUNCT = "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~";
  function findClose(s, from, open, close) {   // the ] / ) matching, nesting allowed
    let d = 0;
    for (let i = from; i < s.length; i++) {
      if (s[i] === "\\") { i++; continue; }
      if (s[i] === open) d++;
      else if (s[i] === close) { if (d === 0) return i; d--; }
    }
    return -1;
  }
  function linkTarget(raw) {
    let s = raw.trim(), title = "";
    const tm = /^(\S+)\s+("([^"]*)"|'([^']*)')$/.exec(s);
    if (tm) { s = tm[1]; title = tm[3] || tm[4] || ""; }
    if (s.startsWith("<") && s.endsWith(">")) s = s.slice(1, -1);
    return { url: s.replace(/\\(.)/g, "$1"), title };
  }
  function inline(s, depth) {
    const out = [];
    let text = "";
    const flush = () => { if (text) { out.push({ t: "text", text }); text = ""; } };
    if (depth > 20) return [{ t: "text", text: s }];
    for (let i = 0; i < s.length;) {
      const c = s[i];
      if (c === "\\" && i + 1 < s.length && PUNCT.includes(s[i + 1])) { text += s[i + 1]; i += 2; continue; }
      if (c === "\\" && s[i + 1] === "\n") { flush(); out.push({ t: "br" }); i += 2; continue; }
      if (c === "\n") {
        if (/ {2,}$/.test(text)) { text = text.replace(/ +$/, ""); flush(); out.push({ t: "br" }); }
        else text = text.replace(/ +$/, "") + "\n";
        i++;
        continue;
      }
      if (c === "`") {
        let n = 0;
        while (s[i + n] === "`") n++;
        const ticks = "`".repeat(n);
        const end = s.indexOf(ticks, i + n);
        if (end > -1 && s[end + n] !== "`") {
          flush();
          let code = s.slice(i + n, end).replace(/\n/g, " ");
          if (/^ .* $/.test(code) && code.trim()) code = code.slice(1, -1);
          out.push({ t: "code", text: code });
          i = end + n;
          continue;
        }
        text += ticks; i += n; continue;
      }
      const img = c === "!" && s[i + 1] === "[";
      if (c === "[" || img) {
        const at = i + (img ? 1 : 0);
        const close = findClose(s, at + 1, "[", "]");
        if (close > -1 && s[close + 1] === "(") {
          const end = findClose(s, close + 2, "(", ")");
          if (end > -1) {
            flush();
            const label = s.slice(at + 1, close);
            const tg = linkTarget(s.slice(close + 2, end));
            if (img) out.push({ t: "img", alt: label.replace(/\\(.)/g, "$1"), url: tg.url, title: tg.title });
            else out.push({ t: "a", url: tg.url, title: tg.title, kids: inline(label, depth + 1) });
            i = end + 1;
            continue;
          }
        }
      }
      if (c === "<") {
        const am = /^<((?:https?:\/\/|mailto:)[^\s<>]+)>/i.exec(s.slice(i));
        if (am) { flush(); out.push({ t: "a", url: am[1], title: "", kids: [{ t: "text", text: am[1].replace(/^mailto:/i, "") }] }); i += am[0].length; continue; }
      }
      if ((c === "h" || c === "H") && /^https?:\/\//i.test(s.slice(i, i + 8)) && (i === 0 || /[\s(\[*_~]/.test(s[i - 1]))) {
        const um = /^https?:\/\/[^\s<>]+/i.exec(s.slice(i));
        let u = um[0].replace(/[.,:;!?'"]+$/, "");
        if (u.endsWith(")") && (u.match(/\(/g) || []).length < (u.match(/\)/g) || []).length) u = u.slice(0, -1);
        flush(); out.push({ t: "a", url: u, title: "", kids: [{ t: "text", text: u }] }); i += u.length; continue;
      }
      if (c === "~" && s[i + 1] === "~") {
        const end = s.indexOf("~~", i + 2);
        if (end > i + 2) { flush(); out.push({ t: "del", kids: inline(s.slice(i + 2, end), depth + 1) }); i = end + 2; continue; }
      }
      if (c === "*" || c === "_") {
        const dbl = s[i + 1] === c;
        const mark = dbl ? c + c : c;
        const prev = s[i - 1] || " ", next = s[i + mark.length] || " ";
        // _ inside a word (snake_case) is just a character
        const opens = !/\s/.test(next) && !(c === "_" && /[\p{L}\p{N}]/u.test(prev));
        if (opens) {
          let end = i + mark.length;
          for (;;) {
            end = s.indexOf(mark, end);
            if (end < 0) break;
            const before = s[end - 1], after = s[end + mark.length] || " ";
            if (!/\s/.test(before) && end > i + mark.length && !(c === "_" && /[\p{L}\p{N}]/u.test(after))
                && (dbl || s[end + 1] !== c || s[end - 1] === c)) break;
            end += 1;
          }
          if (end > -1) {
            flush();
            out.push({ t: dbl ? "strong" : "em", kids: inline(s.slice(i + mark.length, end), depth + 1) });
            i = end + mark.length;
            continue;
          }
        }
      }
      text += c; i++;
    }
    flush();
    return out;
  }

  function parse(src) {
    const s = String(src == null ? "" : src).replace(/\r\n?/g, "\n").replace(/\u0000/g, "�");
    return blocks(s.split("\n"), 0);
  }

  // ---- links ----
  // What a link may point to: http(s), mailto, an anchor in the page, or a
  // path (the caller resolves it in the same outbox). Browsers drop tabs,
  // newlines and leading control characters from a URL, so "java\tscript:"
  // is checked as "javascript:".
  function urlKind(url) {
    const u = String(url || "").replace(/[\u0000- \u007f]+/g, "");
    if (!u) return null;
    if (u.startsWith("#")) return "anchor";
    if (u.startsWith("//") || u.startsWith("\\\\") || u.startsWith("/\\") || u.startsWith("\\")) return null;
    const sm = /^([a-z][a-z0-9+.-]*):/i.exec(u);
    if (sm) return /^(https?|mailto)$/i.test(sm[1]) ? "web" : null;
    return "path";
  }

  const slug = (txt) => txt.toLowerCase().trim().replace(/[\s]+/g, "-").replace(/[^\p{L}\p{N}_-]/gu, "");
  // A heading's id, and what an in-page link (#…) points at: always under
  // "md-h-", so a heading can never take the page's own ids (md-out, md-src,
  // md-raw ...) (the audit, 2026-11-29).
  const HEAD_PREFIX = "md-h-";
  const anchorId = (txt) => HEAD_PREFIX + (slug(txt) || "h");
  function plain(nodes) { return nodes.map((n) => n.text || (n.kids ? plain(n.kids) : n.alt || "")).join(""); }

  // opts: { doc, resolveLink(url) -> {href, newTab} | null, resolveImage(url) -> src | null }
  function toDom(tree, opts) {
    const doc = opts.doc || document;
    const el = (tag, cls) => { const e = doc.createElement(tag); if (cls) e.className = cls; return e; };
    const seen = new Map();
    function inl(nodes, parent) {
      for (const n of nodes) {
        if (n.t === "text") parent.appendChild(doc.createTextNode(n.text));
        else if (n.t === "br") parent.appendChild(el("br"));
        else if (n.t === "code") { const e = el("code"); e.textContent = n.text; parent.appendChild(e); }
        else if (n.t === "strong" || n.t === "em" || n.t === "del") { const e = el(n.t); inl(n.kids, e); parent.appendChild(e); }
        else if (n.t === "a") {
          const kind = urlKind(n.url);
          const r = kind === "web" ? { href: n.url.trim(), newTab: true } : kind === "anchor" ? { href: "#" + anchorId(decodeURIComponentSafe(n.url.trim().slice(1))), newTab: false }
            : kind === "path" && opts.resolveLink ? opts.resolveLink(n.url.trim()) : null;
          if (!r) { const e = el("span", "md-dropped-link"); inl(n.kids, e); parent.appendChild(e); continue; }
          const a = el("a");
          a.href = r.href;
          if (n.title) a.title = n.title;
          if (r.newTab) { a.target = "_blank"; a.rel = "noopener noreferrer"; }
          inl(n.kids, a);
          parent.appendChild(a);
        } else if (n.t === "img") {
          const kind = urlKind(n.url);
          const src = kind === "path" && opts.resolveImage ? opts.resolveImage(n.url.trim()) : null;
          if (!src) {   // only images in the same outbox are shown; the rest say what they were
            const e = el("span", "md-missing-img");
            const I = window.aizaIcons;   // the page's mark, as an icon where icons.js is loaded
            e.replaceChildren(I ? I.ic(I.ICON.image, "🖼") : "🖼", " " + (n.alt || n.url));
            parent.appendChild(e);
            continue;
          }
          const im = el("img");
          im.loading = "lazy";
          im.alt = n.alt;
          if (n.title) im.title = n.title;
          im.src = src;
          parent.appendChild(im);
        }
      }
    }
    function blk(nodes, parent) {
      for (const n of nodes) {
        if (n.t === "p") { const e = el("p"); inl(n.kids, e); parent.appendChild(e); }
        else if (n.t === "h") {
          const e = el("h" + n.level);
          let id = anchorId(plain(n.kids));
          const k = seen.get(id) || 0; seen.set(id, k + 1);
          if (k) id += "-" + k;
          e.id = id;
          inl(n.kids, e);
          parent.appendChild(e);
        } else if (n.t === "hr") parent.appendChild(el("hr"));
        else if (n.t === "code") {
          const pre = el("pre"), code = el("code");
          if (/^[\w+#.-]{1,30}$/.test(n.lang)) code.dataset.lang = n.lang;
          codeCells(code, n.text);
          pre.appendChild(code);
          parent.appendChild(pre);
        } else if (n.t === "quote") { const e = el("blockquote"); blk(n.kids, e); parent.appendChild(e); }
        else if (n.t === "list") {
          const e = el(n.ordered ? "ol" : "ul");
          if (n.ordered && n.start !== 1) e.start = n.start;
          for (const it of n.items) {
            const li = el("li");
            if (it.check !== null) {
              li.className = "md-task";
              const box = el("input");
              box.type = "checkbox"; box.disabled = true; box.checked = it.check;
              li.appendChild(box);
            }
            // a tight item's lone paragraph sits in the li itself
            if (it.kids.length === 1 && it.kids[0].t === "p") inl(it.kids[0].kids, li); else blk(it.kids, li);
            e.appendChild(li);
          }
          parent.appendChild(e);
        } else if (n.t === "table") {
          const wrap = el("div", "md-table"), tb = el("table"), th = el("thead"), tr = el("tr");
          n.head.forEach((c, k) => { const x = el("th"); if (n.align[k]) x.style.textAlign = n.align[k]; inl(c, x); tr.appendChild(x); });
          th.appendChild(tr); tb.appendChild(th);
          const body = el("tbody");
          for (const r of n.rows) {
            const row = el("tr");
            r.forEach((c, k) => { const x = el("td"); if (n.align[k]) x.style.textAlign = n.align[k]; inl(c, x); row.appendChild(x); });
            body.appendChild(row);
          }
          tb.appendChild(body); wrap.appendChild(tb); parent.appendChild(wrap);
        }
      }
    }
    // Laid out as the chat's code blocks are (chat.js buildCodeBlock, 2026-12-04,
    // the user): every
    // non-ASCII character in a fixed cell, 2ch for East Asian wide/fullwidth
    // and emoji, 1ch for the rest (box drawing, arrows), so a line with
    // Japanese in it does not drift against one without. The text stays
    // the same for copying.
    function codeCells(code, text) {
      let ascii = "";
      const flush = () => { if (ascii) code.appendChild(doc.createTextNode(ascii)); ascii = ""; };
      for (const ch of text) {
        if (ch <= "\x7e") { ascii += ch; continue; }
        flush();
        const cell = el("span");
        cell.className = WIDE_RE.test(ch) ? "cw2" : "cw1";
        cell.textContent = ch;
        code.appendChild(cell);
      }
      flush();
    }
    const frag = doc.createDocumentFragment();
    blk(tree, frag);
    return frag;
  }
  // The same list as chat.js's WIDE_RE (test_md_render checks they match).
  const WIDE_RE = /[ᄀ-ᅟ⺀-〾ぁ-㏿㐀-䶿一-鿿ꀀ-꓏가-힣豈-﫿︰-﹏＀-｠￠-￦\u{1F300}-\u{1F64F}\u{1F900}-\u{1F9FF}\u{20000}-\u{3FFFD}]/u;
  function decodeURIComponentSafe(s) { try { return decodeURIComponent(s); } catch (e) { return s; } }

  const api = { parse, toDom, urlKind, slug, anchorId };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.aizaMarkdown = api;
})(typeof window !== "undefined" ? window : this);
