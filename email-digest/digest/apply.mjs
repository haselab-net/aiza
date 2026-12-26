// Claude の判断(<dir>/decide.json)を、項目・対応不要のまとめ・既読/アーカイブ・待ちの成立にする(2026-12-04 利用者)。
//   node apply.mjs <dir> [--quick]      <dir> は units.mjs の置き場(units.json・.units-meta.json・decide.json)
// decide.json = [ {u, item?, items?, skip?, fire?, why?}, ..., {note?} ](書き方は手順書の「判断の書き方」)
//   item  {status, summary, action, due?, title?, kw?, forMe?, continues?, same?}   単位を1つの項目に(チャットは最新のメッセージ。at で番号を選べる)
//         kw: キーワード数語(箱の中だけ)。continues: 同じ件の候補の番号(units.json の cases)か項目の id
//   items [{at, ...item}]                                                     チャットの束の中の複数のメッセージを1件ずつ
//   skip  "一言"                                                               対応不要(まとめの1行。項目にしなかった残りも)
//   fire  [待ちの番号], why "一言"                                             待ちの条件が成立した
// 決まった欄は単位から埋める: id・link・time・from・source(Claude は書かない)。対応不要の行は「MM/DD HH:MM [読む先] [差出人か題](印): 一言」。
// 受信トレイに残った未読(cat のある単位)は、項目にしなければ既読(プロモーションはアーカイブ)。判断の無い新着は未読の項目にして数を出す。
import fs from 'fs'; import path from 'path'; import { execFileSync } from 'child_process';
import { CODE, GMAIL } from './conf.mjs'; import { byName } from './ext.mjs'; import { nowJst } from './lib.mjs'; import { cleanKw } from './same.mjs';
const D = process.argv[2], QUICK = process.argv.includes('--quick');
if (!D) { console.error('usage: apply.mjs <dir> [--quick]'); process.exit(2); }
const json = f => JSON.parse(fs.readFileSync(path.join(D, f), 'utf8'));
const { units } = json('units.json'), { meta, waits, cases = {}, issues = [] } = json('.units-meta.json');
let raw = [];
if (!fs.existsSync(path.join(D, 'decide.json'))) console.error('apply: decide.json が無い(Claude が判断を書かなかった。新着は判断の無いものとして扱う)');
else try { raw = json('decide.json'); } catch (e) { console.error(`apply: decide.json の JSON が読めない(${e.message.split('\n')[0]})`); }
const list = (Array.isArray(raw) ? raw : (raw && raw.decisions) || []).flat(Infinity).filter(x => x && typeof x === 'object');
const note = [...list.filter(x => x.note).map(x => String(x.note)), ...(raw && !Array.isArray(raw) && raw.note ? [String(raw.note)] : [])].join(' ');
const dec = new Map();
for (const x of list) if (x.u) { const p = dec.get(x.u) || {}; dec.set(x.u, { ...p, ...x, items: [...(p.items || []), ...(x.items || [])] }); }
const unknown = [...dec.keys()].filter(u => !meta[u]);
if (unknown.length) console.error(`apply: 知らない単位 ${unknown.join(' ')}(飛ばす)`);

const hm = t => (t || '').replace(/^\d{4}-(\d\d)-(\d\d)T(\d\d:\d\d).*/, '$1/$2 $3');
const label = src => (src === 'mail' ? 'メール' : (byName[src] && byName[src].label) || src);
const brk = s => String(s || '').replace(/[[\]()]/g, ' ').replace(/\s+/g, ' ').trim();
const ITEM_KEYS = ['status', 'summary', 'action', 'due', 'title', 'forMe', 'continues', 'fromMe', 'kw'];
// continues は同じ件の候補の番号(units.json の cases)か項目の id。kw(キーワード)は数語の文字列の並び(箱の中だけ、same.mjs)
const pick = o => {
  const x = Object.fromEntries(ITEM_KEYS.filter(k => o[k] !== undefined && o[k] !== null && o[k] !== '').map(k => [k, o[k]]));
  if (x.continues !== undefined) { const c = cases[x.continues] || (typeof x.continues === 'string' && !/^\d+$/.test(x.continues) ? x.continues : ''); if (c) x.continues = c; else delete x.continues; }
  if (x.kw !== undefined) { x.kw = cleanKw(x.kw); if (!x.kw.length) delete x.kw; }
  return x;
};
// 判断の無い新着は未読の項目にする(見落とさないように。数は run.log とメモに)
const UNDECIDED = { status: '未読', summary: '(新着チェックが判断しなかったもの。元のメッセージを見てください)' };
const add = [], lines = [], refs = [], toRead = [], toArchive = [], undecided = [], fires = [];
let kept = 0;
for (const u of units) {
  const m = meta[u.u], d = dec.get(u.u) || {};
  const one = (base, x) => {
    const it = { ...base, ...pick(x) };
    if (u.rule && /^\[定形\]/.test(it.summary || '') && !/^\[定形\]\s*未処理/.test(it.summary || '') && !/^\[定形済\]/.test(it.title || '')) it.title = '[定形済] ' + (it.title || '');
    if (!it.summary) it.summary = '';
    if (it.action === undefined) it.action = '';
    add.push(it);
  };
  const line = (mark, who, phrase) => lines.push(`${hm(u.time || m.time)} [${label(m.source || u.src)}] [${brk(who) || '—'}](${mark}): ${String(phrase).replace(/\s+/g, ' ').trim()}`);
  for (const w of [].concat(d.fire || [])) if (waits[w]) fires.push([waits[w], `${d.why || '条件に当たる新着'}(${m.link || m.title || u.u})`]);
  if (m.kind === 'mail') {
    const base = { id: m.id, source: 'mail', time: m.time, from: m.from, title: m.title, link: m.link, ...(m.lastMsg ? { lastMsg: m.lastMsg } : {}) };
    if (d.item) { one(base, d.item); if (m.cat === 'promotions') kept++; continue; }
    const skip = d.skip || (!m.fresh ? '' : null);
    if (skip === null) { undecided.push(u.u); one(base, UNDECIDED); continue; }
    if (m.promo && m.cat) { toArchive.push(m.thread); continue; }       // プロモーション: 差出人と件名だけで決め、アーカイブ(既読にしない)
    if (m.fresh) line(`mail:${m.thread}`, m.from, skip);
    else refs.push(`mail:${m.thread}`);                                   // 受信トレイに残っていた未読: 既読にしてまとめの refs に
    if (m.cat) toRead.push(m.thread);
  } else if (m.kind === 'chat') {
    const its = [...(d.items || []), ...(d.item ? [d.item] : [])];
    for (const x of its) {
      const k = Number(x.at) || m.msgs.length, g = m.msgs[k - 1] || m.msgs[m.msgs.length - 1];
      one({ id: g.id, source: m.source, time: g.time, from: g.from, title: m.title, link: g.link, lastMsg: g.link || g.id, ...(g.toMe ? { forMe: true } : {}) }, x);
    }
    const mark = m.refLink || m.link;
    if (d.skip) line(mark, m.title, d.skip);
    else if (!its.length) { undecided.push(u.u); const g = m.msgs[m.msgs.length - 1]; one({ id: g.id, source: m.source, time: g.time, from: g.from, title: m.title, link: g.link, lastMsg: g.link || g.id }, UNDECIDED); }
  } else if (m.kind === 'reply') {
    if (d.item) one({ id: m.id, source: m.source, time: m.time, from: m.from }, d.item);
    else undecided.push(u.u);
  } else if (m.kind === 'dm') {
    const x = d.item || (d.items || [])[0];
    if (!x) { undecided.push(u.u); continue; }
    const c = Number(x.same), cid = c && m.cands[c - 1];
    if (cid) one({ id: cid, time: m.time, from: m.from }, { ...x, same: undefined });
    else if (m.id) one({ id: m.id, source: m.source, time: m.time, from: m.from, title: x.title || '', link: m.link }, x);
    if (d.skip && !cid && !m.id) line(m.link, m.from, d.skip);
  }
}
for (const it of add) delete it.same;
if (lines.length || refs.length) add.push({ id: 'misc:noaction', source: 'misc', time: nowJst(), from: '定期チェック', title: '対応不要のまとめ',
  summary: lines.join('\n'), action: '', link: '', refs: [...new Set(refs)] });

// 受信トレイの片付け(定期チェックだけ): 既読・アーカイブ(取り消しは unarchive)
const gm = (cmd, ts) => { if (!ts.length) return 0; try { execFileSync(GMAIL, [cmd, ...ts], { encoding: 'utf8', timeout: 300e3 }); return ts.length; } catch (e) { console.error(`apply: gmail.py ${cmd}: ${e.message.split('\n')[0]}`); return 0; } };
const nRead = QUICK ? 0 : gm('read', [...new Set(toRead)]), nArch = QUICK ? 0 : gm('archive', [...new Set(toArchive)]);
// アーカイブしたプロモーションは項目にもまとめにも出ないので、回の後の点検(cover.mjs)に片付けたものとして渡す
if (nArch) fs.writeFileSync(path.join(D, '.handled.json'), JSON.stringify({ threads: [...new Set(toArchive)] }));
const memo = [`項目 ${add.filter(i => i.id !== 'misc:noaction').length}`, `対応不要の行 ${lines.length}`,
  ...(QUICK ? [] : [`受信トレイ: 既読 ${nRead}・アーカイブ ${nArch}・残した ${kept}`]), ...(undecided.length ? [`判定なし ${undecided.length}`] : []), ...issues, ...(note ? [note] : [])].join('、');
let rc = 0;
if (add.length) {
  const f = path.join(D, '.add.json');
  fs.writeFileSync(f, JSON.stringify(add, null, 1));
  try { process.stdout.write(execFileSync(process.execPath, [path.join(CODE, 'add.mjs'), f, memo], { encoding: 'utf8', timeout: 600e3, env: { ...process.env, Q: D } })); }
  catch (e) { rc = 1; console.error(`apply: add.mjs: ${e.message.split('\n')[0]}`); }
}
for (const [id, why] of fires) {
  try { execFileSync(process.execPath, [path.join(CODE, 'wait.mjs'), 'fire', id, why], { stdio: 'inherit', timeout: 180e3 }); } catch (e) { console.error(`apply: wait fire ${id}: ${e.message.split('\n')[0]}`); }
}
console.log(`apply: ${memo}${fires.length ? `、待ちの成立 ${fires.length}` : ''}${undecided.length ? `(判定なし: ${undecided.join(' ')})` : ''}`);
process.exit(rc);
