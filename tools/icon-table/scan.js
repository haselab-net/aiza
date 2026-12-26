#!/usr/bin/env node
// scan.js -- list the emoji and table marks left in the page's code (the user, 2026-12-16). A mark on a line that passes it through icons.js (ic, icv,
// label, setLabel, labelNodes, labelHTML, ICON.) counts as done; the rest are printed.
// Run: node tools/icon-table/scan.js [--all]   (from the repo root)
"use strict";
const fs = require("fs"), path = require("path");
const src = fs.readFileSync("static/icons.js", "utf8");
const table = new RegExp(src.match(/const RE = new RegExp\("(.*?)\\uFE0F\?", "gu"\)/)[1].replace(/\\\\/g, "\\"), "u");
const MARK = new RegExp("(?:" + table.source + "|\\p{Extended_Pictographic})\\uFE0F?", "gu");
const DONE = /\b(?:ic|icv|icHTML|label|setLabel|labelNodes|labelHTML|[A-Za-z]*Ic[A-Za-z]*|[A-Za-z]*Label[A-Za-z]*)\(|ICON\.|[a-z]+Icon\./;
const files = [];
const walk = (d) => { for (const f of fs.readdirSync(d)) { const p = path.join(d, f);
  if (fs.statSync(p).isDirectory()) { if (!/vendor|fonts|icons$/.test(f)) walk(p); }
  else if (/\.(js|html)$/.test(f) && !/^(icons\.js|icons\.html|sw\.js)$/.test(f)) files.push(p); } };
walk("static"); for (const e of fs.readdirSync("ext")) if (fs.statSync("ext/" + e).isDirectory()) walk("ext/" + e);
const all = process.argv.includes("--all");
let n = 0, done = 0;
for (const f of files) {
  fs.readFileSync(f, "utf8").split("\n").forEach((line, i) => {
    const t = line.trim();
    if (/^(\/\/|\*|\/\*|<!--|#)/.test(t)) return;
    const code = line.replace(/\s\/\/\s.*$/, "");
    const m = code.match(MARK); if (!m) return;
    const ok = DONE.test(code);
    if (ok) done += m.length; else n += m.length;
    if (all || !ok) console.log(`${ok ? "ok " : "-- "}${f}:${i + 1}: ${[...new Set(m)].join(" ")}  | ${t.slice(0, 110)}`);
  });
}
console.log(`left ${n}, through icons.js ${done}`);
