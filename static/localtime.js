// "resets 9:30am (UTC)" in the reader's own time zone (the deployment notes).
//
// Claude's usage-limit notice ("You've hit your 5-hour limit · resets 9:30am
// (UTC)") comes into a session as Claude wrote it, in UTC. 2026-11-29, the
// user. Only what the page shows is
// changed; the session's own record keeps the original words.
//   aizaLocalTime.localize(text, {ref, tz})
//     ref: when the text was written (ms; default now) -- a time without a
//          date is the next such time from then. tz: for tests (default: the
//          browser's own zone).
// A form not read is left as it is. The date is added when the reset is not
// on the same local day as ref (or the original gave one).
// Loaded by index.html (chat.js) and sw.js (a notification's text).
(function (root) {
  const MON = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
  const RE = /\b(resets?(?:\s+at)?)\s+(?:(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(?:at\s+)?)?(\d{1,2})(?::(\d{2}))?\s*([ap]\.?m\.?)?\s*\(UTC\)/gi;

  function parts(ms, tz) {
    const o = {};
    for (const p of new Intl.DateTimeFormat("en-US", {
      timeZone: tz, hourCycle: "h23", year: "numeric", month: "numeric", day: "numeric",
      hour: "2-digit", minute: "2-digit",
    }).formatToParts(new Date(ms))) o[p.type] = p.value;
    return { y: +o.year, mo: +o.month, d: +o.day, h: +o.hour % 24, mi: +o.minute };
  }

  // A short name ("JST", "PST"); a GMT+9 kind only when no locale knows better.
  function zoneName(ms, tz) {
    let first = "";
    for (const loc of ["en-US", "ja-JP"]) {
      try {
        const p = new Intl.DateTimeFormat(loc, { timeZone: tz, timeZoneName: "short" })
          .formatToParts(new Date(ms)).find((x) => x.type === "timeZoneName");
        const n = p ? p.value : "";
        if (!first) first = n;
        if (n && !/^(GMT|UTC)[+-−]/.test(n)) return n;
      } catch (e) { /* unknown zone */ }
    }
    return first || tz || "";
  }

  function localize(text, opts) {
    if (typeof text !== "string" || text.indexOf("(UTC)") < 0) return text;
    opts = opts || {};
    const ref = typeof opts.ref === "number" && isFinite(opts.ref) ? opts.ref : Date.now();
    let tz = opts.tz;
    try { if (!tz) tz = Intl.DateTimeFormat().resolvedOptions().timeZone; } catch (e) { return text; }
    if (!tz || tz === "UTC" || tz === "Etc/UTC") return text;
    return text.replace(RE, (all, word, mon, day, hh, mm, ap) => {
      let h = +hh;
      const mi = mm === undefined ? 0 : +mm;
      if (mi > 59) return all;
      if (ap) {
        if (h < 1 || h > 12) return all;
        h = h % 12 + (/^p/i.test(ap) ? 12 : 0);
      } else if (h > 23 || mm === undefined) {
        return all;   // "resets 9 (UTC)": not a form we know
      }
      let at;
      try {
        if (mon) {
          const r = new Date(ref);
          const m = MON.indexOf(mon.toLowerCase());
          let y = r.getUTCFullYear();
          at = Date.UTC(y, m, +day, h, mi);
          // the nearest such day: "Jan 2" written on Dec 30 is next year's
          if (at < ref - 183 * 86400e3) at = Date.UTC(++y, m, +day, h, mi);
          else if (at > ref + 183 * 86400e3) at = Date.UTC(--y, m, +day, h, mi);
          if (new Date(at).getUTCDate() !== +day) return all;
        } else {
          const r = new Date(ref);
          at = Date.UTC(r.getUTCFullYear(), r.getUTCMonth(), r.getUTCDate(), h, mi);
          if (at < ref - 60e3) at += 86400e3;   // the next such time
        }
        const p = parts(at, tz), q = parts(ref, tz);
        const sameDay = p.y === q.y && p.mo === q.mo && p.d === q.d;
        const date = mon || !sameDay ? `${p.mo}/${p.d} ` : "";
        const hm = `${p.h}:${String(p.mi).padStart(2, "0")}`;
        return `${word} ${date}${hm} (${zoneName(at, tz)})`;
      } catch (e) {
        return all;
      }
    });
  }

  const api = { localize };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.aizaLocalTime = api;
})(typeof self !== "undefined" ? self : this);
