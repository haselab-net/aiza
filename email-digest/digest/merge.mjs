// 同じ件にまとめる(2026-12-04 利用者)。
// ページの項目の「同じ件にまとめる」・aiza のセッションの ⋯ から(server.mjs の POST /merge)。同じ箱の項目どうしだけ。
//   まとめた先(to): 元(from)のスレッド・元のメッセージ(refs)・突き合わせの印(mergedKeys。後から元のスレッドに来た返信もこちらへ)・
//                   キーワードを持つ。merged に元の id・題・前のセッション(Claude の会話 id)。told が無い間、autostart.mjs が
//                   まとめた先のセッションに知らせる(前の会話は item.mjs <元> --talk で読む)
//   元(from):       mergedInto に先の id、既決(元の片付けは /status の既決と同じく done-sync.mjs)。セッションが生きていればページは既決と同じく
//                   止めずに Claude に頼む(doneAsk)。aiza の ⋯ からは、既決にしてアーカイブと同じく止めてアーカイブ
// 候補(GET /merge-cands)は続きにできる項目(lib.mjs の contTarget)を、同じ件の手がかり(same.mjs)の多い順・新しい順に。
import { contTarget, threadOf, nowJst } from './lib.mjs'; import { keysOf } from './keys.mjs'; import { sameScore, hayOf, cleanKw, rarity } from './same.mjs';
const misc = i => /^misc:/.test(i.id || '') || i.source === 'misc';
export const canFrom = i => !!i && !misc(i) && !i.held && !i.mergedInto;
export function mergeCands(items, fromId, now = Date.now()) {
  const f = items.find(x => x.id === fromId); if (!canFrom(f)) return null;
  const hay = hayOf(f), pool = items.filter(i => i.id !== fromId && contTarget(i, now)), rare = rarity([...pool, f]);
  return pool
    .map(i => ({ i, n: Math.max(sameScore(hay, i, rare), sameScore(hayOf(i), f, rare)) }))
    .sort((a, b) => (b.n > 0) - (a.n > 0) || b.n - a.n || (b.i.time || '').localeCompare(a.i.time || ''))
    .slice(0, 40).map(({ i, n }) => ({ id: i.id, title: i.title || '', from: i.from || '', time: i.time || '', status: i.status || '', ...(n > 0 ? { same: true } : {}) }));
}
const ownRef = i => i.source === 'mail' ? (threadOf(i) ? 'mail:' + threadOf(i) : null) : (i.link || null);
// ask: 元に生きているセッションがある(ページが見た)。既決と同じく、止めずに Claude に既決にしてよいか決めてもらう(doneAsk。66)
export function mergeItems(d, fromId, toId, now = Date.now(), ask = false) {
  const f = d.items.find(x => x.id === fromId), t = d.items.find(x => x.id === toId);
  if (!f || !t) return { ok: false, code: 404, why: 'no such item' };
  if (fromId === toId || !canFrom(f) || !contTarget(t, now)) return { ok: false, code: 400, why: 'cannot merge these' };
  const own = ownRef(f), refs = new Set([...(t.refs || []), ...(f.refs || []), ...(own ? [own] : [])]);
  const tOwn = ownRef(t); if (tOwn) refs.delete(tOwn);
  t.refs = [...refs];
  t.refInfo = { ...(f.refInfo || {}), ...(t.refInfo || {}), ...(own && !(t.refInfo || {})[own] ? { [own]: { label: `${f.from || ''}: ${f.title || ''}`.trim(), time: f.time || '', ...(own !== f.link && f.link ? { url: f.link } : {}) } } : {}) };
  t.mergedKeys = [...new Set([...(t.mergedKeys || []), ...keysOf(f)])];
  const kw = cleanKw([...(t.kw || []), ...(f.kw || [])]); if (kw.length) t.kw = kw;
  // どちらにもセッションが無ければ、引き継ぐ会話も起こすセッションも無い(told を付けておき、autostart.mjs は起こさない)
  const wake = !!(f.session || t.session);
  t.merged = [...(t.merged || []), { id: f.id, title: f.title || '', from: f.from || '', at: nowJst(),
    ...(f.session && f.session.claude_session_id ? { claude: f.session.claude_session_id } : {}), ...(wake ? {} : { told: 'none' }) }];
  // まとめた先が既決なら開き直す(元が未決なら未決、ほかは未読)
  if (t.status === '既決') { t.status = f.status === '未決' ? '未決' : '未読'; t.reopened = nowJst(); delete t.synced; t.byUser = false; }
  t.changed = new Date(now).toISOString();
  f.mergedInto = t.id; f.status = '既決'; f.byUser = true; f.changed = new Date(now).toISOString(); delete f.replied;
  if (ask) f.doneAsk = new Date(now).toISOString(); else delete f.doneAsk;
  return { ok: true, wake };
}
