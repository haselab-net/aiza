// 画面分け (the deployment notes, 2026-12-03): one node on the room's screen, in
// screens. The first has its title and its 要点 (the few lines of its
// summary's points) with up to 2 figures; then 4 figures a screen. Many
// points (more than 4): the first is the points alone. The presenter may set
// where a new screen starts among the figures (n.breaks: the places of the
// figures that start one; 0 -- the first screen has none); unset, it splits
// by itself. Used alike by the room's screen (meet-screen.js), the phones
// (meet.js: the presenter's 次へ, a listener following, ▶ 練習する) and the
// editor of the breaks, so every one cuts in the same places.
(function () {
  const IMG = /\.(png|jpe?g|gif|webp|svg)$/i;
  const FIRST_FIGS = 2;
  const PER = 4;
  const MANY_POINTS = 4;
  const points = (n) => ((n && n.summary && n.summary.points) || []).filter((x) => typeof x === "string" && x.trim());
  const figs = (n) => ((n && n.shows) || []).filter((f) => IMG.test(f.file || ""));

  // where screens 2.. start, by itself
  function autoBreaks(nFigs, nPoints) {
    const out = [];
    for (let i = nPoints > MANY_POINTS ? 0 : FIRST_FIGS; i < nFigs; i += PER) out.push(i);
    return out;
  }
  function breaksOf(n) {
    const f = figs(n).length;
    if (Array.isArray(n && n.breaks)) return [...new Set(n.breaks.filter((b) => Number.isInteger(b) && b >= 0 && b < f))].sort((a, b) => a - b);
    return autoBreaks(f, points(n).length);
  }
  // [{figs: [...], first, last}] -- never empty
  function pages(n) {
    const fs = figs(n);
    const starts = breaksOf(n);
    const cuts = [0, ...starts, fs.length];
    const out = [];
    for (let k = 0; k + 1 < cuts.length; k++) {
      if (k > 0 && cuts[k] === cuts[k + 1]) continue;
      out.push({ figs: fs.slice(cuts[k], cuts[k + 1]) });
    }
    if (!out.length) out.push({ figs: [] });
    out.forEach((p, i) => { p.first = i === 0; p.last = i === out.length - 1; });
    return out;
  }
  window.aizaMeetPages = { IMG, pages, points, figs, breaksOf, autoBreaks };
})();
