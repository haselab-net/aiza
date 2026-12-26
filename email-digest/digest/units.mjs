// 取り込みを「単位」にまとめる(2026-12-04 利用者)。Claude は単位ごとの判断(項目にするか・要約・対応・状態・期日、
// 対応不要の一言)だけを書き、項目の決まった欄(id・link・time・from・source)・まとめの行の形・既読/アーカイブは apply.mjs が埋める。
//   node units.mjs <dir> [--inbox]   → <dir>/units.json(Claude が読む)と <dir>/.units-meta.json(apply.mjs が使う。Claude には見せない)
// 単位の種類(u の頭):
//   m  メールのスレッド(<dir>/q-mail.jsonl。--inbox なら受信トレイに残った未読 inbox-<分類>.jsonl も。cat に分類)
//   r  既存の項目への返信の束(match.mjs の replies.json)
//   o  話題で決めるもの(match.mjs の dm-open.json。cands から選ぶか新しい項目)
//   拡張の読む先は拡張の units(read) が返す束ごとに、その頭の字(s・d など)
// 返信の束・話題で決めるものに入ったメッセージ(matched.json)は、新しい単位から外す。
// 付ける印: rule(local/RULES.md の match 行に当たったルール)、waits(成立前の待ちの条件の語が出てくるもの。番号は units.json の waits)、
// cases(開いている項目のキーワード・題の語・日付が出てくるもの。番号は units.json の cases。same.mjs)
import fs from 'fs'; import path from 'path'; import { execFileSync } from 'child_process';
import { GMAIL, LOCAL } from './conf.mjs'; import { loadItems, fromMe, contTarget } from './lib.mjs'; import { sameScore, rarity } from './same.mjs'; import { sources } from './ext.mjs';
const D = process.argv[2], INBOX = process.argv.includes('--inbox');
if (!D) { console.error('usage: units.mjs <dir> [--inbox]'); process.exit(2); }
const read = f => { try { return fs.readFileSync(path.join(D, f), 'utf8'); } catch { return ''; } };
const json = (f, d) => { try { return JSON.parse(read(f)) ?? d; } catch { return d; } };
const lines = f => read(f).split('\n').filter(Boolean).flatMap(l => { try { return [JSON.parse(l)]; } catch { return []; } });
const jst = t => new Date(t + 9 * 3600e3).toISOString().slice(0, 16);
const clip = (s, n) => { s = String(s || '').replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n).replace(/[\uD800-\uDBFF]$/, '') + '…' : s; };
const nameOf = f => String(f || '').replace(/<.*>/, '').replace(/"/g, '').trim() || String(f || '');
const matched = json('matched.json', { threads: [], links: [] });
const items = loadItems().items, byId = new Map(items.map(i => [i.id, i]));
const takenT = new Set(matched.threads || []), takenL = new Set(matched.links || []);
const units = [], meta = {};
const count = {};
const push = (head, shown, m) => { count[head] = (count[head] || 0) + 1; const u = head + count[head]; units.push({ u, ...shown }); meta[u] = m; return u; };

// メール: スレッドごと(新しい順に並べた最新のメッセージを代表に)
const threads = new Map();
// 機微の関門(gate.py)を通ったのは q-mail.jsonl だけ。受信トレイの一覧にしか無いメッセージ(関門より前からの未読・2つの一覧の間に
// 届いたもの)は件名と差出人だけにし、snippet は渡さない(漏洩対策、2026-12-04)
const gated = new Set();
const addMail = (m, cat) => {
  if (!m.threadId || takenT.has(m.threadId) || (m.labelIds || []).some(l => l === 'DRAFT' || l === 'SENT')) return;
  const t = threads.get(m.threadId) || { msgs: [], cats: new Set(), fresh: false };
  if (cat) t.cats.add(cat); else { t.fresh = true; gated.add(m.id); }
  if (!t.msgs.some(x => x.id === m.id)) t.msgs.push(m);
  threads.set(m.threadId, t);
};
for (const m of lines('q-mail.jsonl')) addMail(m, '');
const CATS = ['updates', 'social', 'forums', 'promotions'];
if (INBOX) for (const c of CATS) for (const m of lines(`inbox-${c}.jsonl`)) addMail(m, c);
// 受信トレイに残っているだけ(この回の新着でない)で、もう項目のあるスレッドは渡さない(残したプロモーションなどを毎回出さない)
for (const [tid, t] of [...threads]) if (!t.fresh && byId.has('mail:' + tid)) threads.delete(tid);
const tids = [...threads.keys()], links = {};
if (tids.length) {
  try { const ls = execFileSync(GMAIL, ['link', ...tids], { encoding: 'utf8', timeout: 60e3 }).trim().split('\n'); tids.forEach((t, i) => links[t] = ls[i] || ''); }
  catch (e) { console.error('units: gmail link: ' + e.message.split('\n')[0]); }
}
for (const [tid, t] of [...threads].sort((a, b) => Date.parse(a[1].msgs[0].date || 0) - Date.parse(b[1].msgs[0].date || 0))) {
  t.msgs.sort((a, b) => Date.parse(a.date || 0) - Date.parse(b.date || 0));
  const last = t.msgs[t.msgs.length - 1], time = last.date ? jst(Date.parse(last.date)) : '';
  const promo = t.cats.has('promotions') || (last.labelIds || []).includes('CATEGORY_PROMOTIONS');
  const cat = [...t.cats][0] || '';
  const shown = { src: 'mail', thread: tid, time, from: nameOf(last.from), title: last.subject || '', n: t.msgs.length,
    ...(cat ? { cat } : {}), ...(t.fresh ? {} : { old: true }),
    // プロモーションは差出人と件名だけで決める(本文も snippet も渡さない)
    ...(promo ? { promo: true } : { text: clip(t.msgs.filter(m => gated.has(m.id)).map(m => m.snippet || '').filter(Boolean).join(' / '), 600) }) };
  if (!shown.text) delete shown.text;
  push('m', shown, { kind: 'mail', id: 'mail:' + tid, thread: tid, source: 'mail', link: links[tid] || '', time, lastMsg: last.id || '', from: nameOf(last.from),
    title: last.subject || '', fresh: t.fresh, cat, promo, addr: last.from || '' });
}

// 拡張の読む先: 束(会話ごと)に、メッセージに番号(k)
for (const s of sources) if (s.units) {
  let got = [];
  try { got = s.units(read) || []; } catch (e) { console.error(`units: ${s.name}: ${String(e.message || e).split('\n')[0]}`); continue; }
  for (const g of got) {
    const msgs = (g.msgs || []).filter(m => m.link && !takenL.has(m.link));
    if (!msgs.length) continue;
    msgs.sort((a, b) => (a.time || '').localeCompare(b.time || ''));
    const last = msgs[msgs.length - 1];
    push(s.unitHead || s.name[0], { src: s.name, title: g.title || '', time: last.time || '', ...(g.note ? { note: g.note } : {}),
      msgs: msgs.map((m, i) => ({ k: i + 1, time: m.time || '', from: m.from || '', text: clip(m.text, 500), ...(m.toMe ? { toMe: true } : {}), ...(m.me ? { me: true } : {}) })) },
    { kind: 'chat', source: s.name, title: g.title || '', link: g.link || last.link, conv: g.conv || '', refLink: g.refLink === false ? '' : last.link,
      msgs: msgs.map(m => ({ id: m.id, link: m.link, time: m.time || '', from: m.from || '', toMe: !!m.toMe })) });
  }
}

// 既存の項目への返信の束(match.mjs): 項目はもう進めてある。Claude は要約・対応・状態・期日を書き直すだけ
for (const r of json('replies.json', [])) {
  const it = byId.get(r.id); if (!it) continue;
  push('r', { src: r.source, title: r.title || it.title || '', was: clip(r.summary || it.summary, 300),
    msgs: (r.messages || []).map((m, i) => ({ k: i + 1, time: m.time || '', from: m.from || '', text: clip(m.text, 500) })) },
  { kind: 'reply', id: r.id, source: it.source, title: it.title || '', link: it.link || '', time: it.time || '', from: it.from || '' });
}
// 話題で決めるもの: 候補の項目の続きか、新しい項目か
const idOfLink = l => { for (const s of sources) if (s.idOf) { const v = s.idOf(l); if (v) return v; } return ''; };
for (const o of json('dm-open.json', [])) {
  const ms = (o.messages || []).slice().sort((a, b) => (a.time || '').localeCompare(b.time || '')), last = ms[ms.length - 1];
  if (!last) continue;
  const src = (sources.find(s => s.hostRe && s.hostRe.test(last.link || '')) || {}).name || '';
  push('o', { src, msgs: ms.map((m, i) => ({ k: i + 1, time: m.time || '', from: m.from || '', text: clip(m.text, 500) })),
    cands: (o.items || []).map((c, i) => ({ c: i + 1, title: c.title || '', time: c.time || '', summary: clip(c.summary, 200) })) },
  { kind: 'dm', source: src, cands: (o.items || []).map(c => c.id), id: idOfLink(last.link), link: last.link || '', time: last.time || '', from: last.from || '' });
}

// 定形ルール: local/RULES.md の各ルールの見出し(## R1. …)の下の <!-- match: {...} --> 行(値は正規表現、大文字小文字は無視、書いたキーが全部当たれば当たり。
// 行が複数ならどれか)。source(mail・拡張の名前)、from、subject(メールの件名・チャットは束の題)、text(snippet・本文)、conv(チャットの束の id)
const rules = [];
{
  let cur = null;
  for (const l of (() => { try { return fs.readFileSync(path.join(LOCAL, 'RULES.md'), 'utf8'); } catch { return ''; } })().split('\n')) {
    const h = /^##\s+(R\d+)\b/.exec(l); if (h) { cur = h[1]; continue; }
    const m = /<!--\s*match:\s*(\{.*\})\s*-->/.exec(l);
    if (m && cur) { try { rules.push({ rule: cur, ...JSON.parse(m[1]) }); } catch { console.error(`units: RULES.md の ${cur} の match が読めない`); } }
  }
}
const re = s => { try { return new RegExp(s, 'i'); } catch { return null; } };
for (const u of units) {
  const m = meta[u.u];
  // メールの from はアドレスの部分だけに当てる(表示名は誰でも付けられる、漏洩対策)
  const addr = m.addr ? ((/<([^<>]+)>\s*$/.exec(m.addr) || [])[1] || m.addr).trim() : '';
  const text = u.text || (u.msgs || []).map(x => x.text).join(' '), from = m.kind === 'mail' ? addr : (u.msgs || []).map(x => x.from).join(' ');
  for (const r of rules) {
    const ok = (!r.source || r.source === (m.source || u.src)) && (!r.from || (re(r.from) && re(r.from).test(from)))
      && (!r.subject || (re(r.subject) && re(r.subject).test(u.title || ''))) && (!r.text || (re(r.text) && re(r.text).test(text)))
      && (!r.conv || String(m.conv || m.link || '').includes(r.conv));
    if (ok) { u.rule = r.rule; break; }
  }
}

// 待ちの条件: 成立前の待ちの条件の語(カタカナ・漢字・英数字の続き、2字以上。よくある語は除く)が出てくる単位に、その待ちの番号を付ける。
// 候補を絞るだけ: 成立かどうかは Claude が条件を読んで決める
const STOP = new Set(['メール', '返信', '連絡', '確認', '来たら', '依頼', '件', '場合', '本人', '相手', 'から', 'こと', 'もの', 'について']);
const waits = items.filter(i => i.wait && i.wait.cond && !i.wait.fired && i.status !== '既決')   // 既決は成立させない(wait.mjs と同じ)
  .map((i, n) => ({ w: n + 1, id: i.id, title: i.title || '', cond: i.wait.cond, task: i.wait.task || '' }));
const words = s => [...new Set((String(s).match(/[ァ-ヶー]{2,}|[一-龥々]{2,}|[A-Za-z0-9][A-Za-z0-9._@-]{2,}/g) || []).filter(w => !STOP.has(w)))];
for (const w of waits) w.words = words(`${w.cond} ${w.title}`);
for (const u of units) {
  const hay = `${u.from || ''} ${u.title || ''} ${u.text || ''} ${(u.msgs || []).map(x => `${x.from} ${x.text}`).join(' ')}`.toLowerCase();
  // 語が2つ以上、または 5 字以上の語が1つ当たったものだけ(短い語1つでは当たりすぎる。2026-12-04 の本物の取り込みで、16 単位に 11 の待ちが付いた)
  const hit = waits.filter(w => { const h = w.words.filter(x => hay.includes(x.toLowerCase())); return h.length >= 2 || h.some(x => x.length >= 5); }).map(w => w.w);
  if (hit.length) u.waits = hit;
}
const shownWaits = waits.filter(w => units.some(u => (u.waits || []).includes(w.w))).map(({ w, title, cond, task }) => ({ w, title, cond, task }));

// 同じ件の候補(2026-12-04 利用者)。別の人からの別のメール・メッセージでも、同じ会・手続き・行事なら continues にする
const open = items.filter(i => contTarget(i)), rare = rarity(open), caseNo = new Map(), cases = [];
for (const u of units) {
  const m = meta[u.u], own = new Set([m.id, ...(m.cands || [])]);
  const hay = `${u.title || ''} ${u.text || ''} ${(u.msgs || []).map(x => x.text).join(' ')}`;
  const hit = open.filter(i => !own.has(i.id)).map(i => [i, sameScore(hay, i, rare, u.title || '')]).filter(([, n]) => n > 0)
    .sort((a, b) => b[1] - a[1] || (b[0].time || '').localeCompare(a[0].time || '')).slice(0, 3);
  if (!hit.length) continue;
  u.cases = hit.map(([i]) => {
    if (!caseNo.has(i.id)) { caseNo.set(i.id, cases.length + 1); cases.push(i); }
    return caseNo.get(i.id);
  });
}
const shownCases = cases.map((i, n) => ({ n: n + 1, title: i.title || '', from: i.from || '', time: i.time || '', status: i.status || '',
  ...(i.due ? { due: i.due } : {}), ...(Array.isArray(i.kw) && i.kw.length ? { kw: i.kw } : {}) }));
fs.writeFileSync(path.join(D, 'units.json'), JSON.stringify({ units, waits: shownWaits, ...(shownCases.length ? { cases: shownCases } : {}) }, null, 1));
const issues = sources.flatMap(s => { try { return s.issues ? s.issues(read) || [] : []; } catch { return []; } });
fs.writeFileSync(path.join(D, '.units-meta.json'), JSON.stringify({ meta, waits: Object.fromEntries(waits.map(w => [w.w, w.id])), cases: Object.fromEntries(cases.map((i, n) => [n + 1, i.id])), issues }));
const by = {}; for (const u of units) by[u.u.replace(/\d+$/, '')] = (by[u.u.replace(/\d+$/, '')] || 0) + 1;
console.log(`units: ${units.length}(${Object.entries(by).map(([k, v]) => `${k} ${v}`).join('・') || 'なし'})、定形の当たり ${units.filter(u => u.rule).length}、待ちの候補 ${shownWaits.length}、同じ件の候補 ${shownCases.length}`);
