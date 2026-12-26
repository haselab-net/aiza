// 回の後の点検(2026-11-18 ユーザー): 取り込みを Claude より前に機械でするようにしたので、
// 取ったものが Claude の段で抜けていないかを数えて run.log に出す。
//   メール: 取ったスレッド(下書き・送信済みを除く)が、どこか(項目の id・threadId・refs・link・まとめの文)に出ているか。
//           プロモーションは手順 1 で除いてよいので別に数える。
//   拡張の読む先: 拡張の fetched(read) が返す {unit, id, needle, alt?, loose?} ごとに、needle(か alt のどれか)が項目のどこかに出ているか(粒度は拡張が決める)。
//           needle の代わりに {keys, time, marks?} なら、keys のどれかの話の項目(keys.mjs)が time まで進んでいるか、marks(メッセージの印)のどれかを項目が知っているか(会話の中のスレッドごとに見る)。
//           対応不要のまとめ(misc:noaction)は手順で「サーバーごとに1行」のように粗く書くので、そこに loose(文字列か、そのどれか)が出ていれば
//           抜けには数えず「まとめに粗く」として別に数える。
//   拡張の fetchNotes(read) は、読む先が取り切れなかったことの文(件数だけ)。そのまま出す。
// 出すのは件数と id だけ(件名・本文は出さない)。
// 使い方: node cover.mjs <dir>
import fs from 'fs';
import { loadItems } from './lib.mjs'; import { sources } from './ext.mjs'; import { keysOf, ownKeys, skipItem } from './keys.mjs';
const D = process.argv[2];
if (!D) { console.error('usage: cover.mjs <dir>'); process.exit(2); }
const read = f => { try { return fs.readFileSync(`${D}/${f}`, 'utf8'); } catch { return ''; } };
const items = loadItems().items;
const blob = JSON.stringify(items), naBlob = JSON.stringify(items.filter(i => i.id === 'misc:noaction'));
const byKey = new Map(), known = new Set();   // 話の印 → その話の項目のいちばん新しい時刻 / 項目が知っている印の全部
for (const i of items) if (!skipItem(i)) for (const k of keysOf(i)) known.add(k);
for (const i of items) if (!skipItem(i)) for (const k of ownKeys(i)) if (!((byKey.get(k) ?? '') > (i.time || ''))) byKey.set(k, i.time || '');
// refs で持つだけの項目はほかの話で先に進んでいることがあるので、時刻でなく、メッセージの印(marks)を知っているかで見る
const shown = x => x.keys ? (x.marks || []).some(k => known.has(k)) || x.keys.some(k => byKey.has(k) && byKey.get(k) >= (x.time || '')) : [x.needle, ...(x.alt || [])].some(n => blob.includes(n));
const mail = new Map();   // threadId → プロモーションか
for (const l of read('q-mail.jsonl').split('\n')) {
  let m; try { m = JSON.parse(l); } catch { continue; }
  const lb = m.labelIds || [];
  if (!m.threadId || lb.some(x => x === 'DRAFT' || x === 'SENT')) continue;
  mail.set(m.threadId, (mail.get(m.threadId) ?? true) && lb.includes('CATEGORY_PROMOTIONS'));
}
// apply.mjs がアーカイブしたプロモーション(2026-12-04: 台本が判断どおりに片付けたもの)は抜けに数えない
let handled = new Set(); try { handled = new Set(JSON.parse(read('.handled.json')).threads || []); } catch {}
const missMail = [...mail].filter(([t]) => !blob.includes(t) && !handled.has(t));
const parts = [`メール ${missMail.filter(([, p]) => !p).length}/${[...mail.values()].filter(p => !p).length}(プロモーション ${missMail.filter(([, p]) => p).length}/${[...mail.values()].filter(p => p).length})`];
const miss = missMail.filter(([, p]) => !p).map(([t]) => 'mail:' + t);
for (const s of sources) if (s.fetched) {
  let got = []; try { got = s.fetched(read) || []; } catch (e) { console.error(`cover: ${s.name}: ${String(e.message || e).split('\n')[0]}`); continue; }
  const by = new Map(); for (const x of got) {
    // 印で見る単位は、いちばん早いメッセージの時刻で見る(束のどのメッセージを代表に項目が作られていてもよいように)
    const k = `${x.unit}\t${x.id}`, p = by.get(k);
    by.set(k, p && p.keys && (p.time || '') <= (x.time || '') ? p : x);
  }
  const units = [...new Set([...by.values()].map(x => x.unit))];
  for (const u of units) {
    const all = [...by.values()].filter(x => x.unit === u), out = all.filter(x => !shown(x));
    const rough = out.filter(x => [].concat(x.loose || []).some(l => naBlob.includes(l))), bad = out.filter(x => !rough.includes(x));
    parts.push(`${u} ${bad.length}/${all.length}${rough.length ? `(対応不要のまとめに粗く ${rough.length})` : ''}`); miss.push(...bad.map(x => `${u}:${x.id}`));
  }
}
for (const s of sources) if (s.fetchNotes) {
  try { for (const t of s.fetchNotes(read) || []) console.log(`cover: 取り切れなかったもの ${t}`); } catch (e) { console.error(`cover: ${s.name}: ${String(e.message || e).split('\n')[0]}`); }
}
console.log(`cover: どこにも出ていないもの ${parts.join('、')}`);
if (miss.length) console.log(`cover: 未処理 ${miss.slice(0, 20).join(' ')}${miss.length > 20 ? ` ほか ${miss.length - 20}` : ''}`);
