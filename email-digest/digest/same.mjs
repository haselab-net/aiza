// 同じ件の候補(2026-12-04 利用者)。
// 項目のキーワード(kw: 会・行事・手続きの名前・日付・場所など数語。新着チェックの Claude が要約のときに付ける。箱の中だけで、ページにも
// 箱の外にも出さない)と題の語・日付が、新しい単位(units.mjs)や、まとめる元の項目(server.mjs の「同じ件にまとめる」)に出てくるかを数える。
// 候補を絞るだけで、同じ件かどうかは Claude・本人が決める。
const STOP = new Set(['メール', '返信', '連絡', '確認', '来たら', '依頼', '件', '場合', '本人', '相手', 'から', 'こと', 'もの', 'について',
  'お知らせ', '案内', 'ご案内', '開催', '通知', '重要', '更新', '予定', '回答', 'お願い', 'ください', '本日', '今日', '明日',
  're', 'fw', 'fwd', 'the', 'and', 'for', 'you', 'your', 'from', 'with', 'http', 'https', 'www', 'com']);
const norm = s => String(s || '').normalize('NFKC').toLowerCase();
export const words = s => [...new Set((norm(s).match(/[ァ-ヶー]{2,}|[一-龥々]{2,}|[a-z0-9][a-z0-9._@-]{2,}/g) || []).filter(w => !STOP.has(w)))];
// 日付(月と日だけ): 12/10・12月10日・2026-12-10 → "12-10"
export const dates = s => {
  const out = new Set(), t = norm(s);
  for (const m of t.matchAll(/(?:20\d\d)[-/.年](\d{1,2})[-/.月](\d{1,2})|(?<![\d/])(\d{1,2})(?:\/|月)(\d{1,2})(?![\d/])/g)) {
    const mo = +(m[1] || m[3]), d = +(m[2] || m[4]);
    if (mo >= 1 && mo <= 12 && d >= 1 && d <= 31) out.add(`${String(mo).padStart(2, '0')}-${String(d).padStart(2, '0')}`);
  }
  return out;
};
export const cleanKw = v => Array.isArray(v)
  ? [...new Set(v.filter(x => typeof x === 'string').map(x => x.normalize('NFKC').replace(/\s+/g, ' ').trim().slice(0, 30).replace(/[\uD800-\uDBFF]$/, '')).filter(x => x.length >= 2))].slice(0, 8) : [];
// 項目の側の手がかり: キーワード(句のまま)・題の語・日付(期日・キーワード・題)
const signs = it => {
  const all = cleanKw(it.kw).map(norm), kw = all.filter(k => !/^[\d\s/.\-年月日()]+$/.test(k));   // 日付だけのキーワードは日付として数える
  return { kw, words: words(it.title).filter(w => !kw.includes(w)), dates: new Set([...dates(`${it.due || ''} ${all.join(' ')} ${it.title || ''}`)]) };
};
// 候補の項目の集まりで、いくつの項目に出る語か(題の語とキーワード)。多くの項目に出る語(研究室・大学・会議など)は手がかりにしない
export function rarity(items) {
  const df = new Map();
  for (const it of items) { const s = signs(it); for (const w of new Set([...s.kw, ...s.words])) df.set(w, (df.get(w) || 0) + 1); }
  const max = Math.max(2, Math.ceil(items.length * 0.01));
  return w => (df.get(w) || 0) <= max;
}
// hay(単位・元の項目の文)に項目 it の手がかりがいくつ出るか。候補でなければ 0。rare は rarity() の答え(無ければ語を絞らない)。
// head は hay のうち題の部分: 項目の題の語は head に出たときだけ数える(本文に偶然出る語に当たりすぎる。キーワードと日付は本文でも数える)
export function sameScore(hay, it, rare = () => true, head = hay) {
  const h = norm(hay), t = norm(head), s = signs(it), hd = dates(hay);
  const kw = s.kw.filter(k => rare(k) && h.includes(k)), w = s.words.filter(x => rare(x) && t.includes(x)), d = [...s.dates].some(x => hd.has(x));
  const n = kw.length + w.length + (d ? 1 : 0);
  // キーワード1つ(4字以上)・手がかり2つ以上・5字以上の題の語1つのどれか(短い語1つでは当たりすぎる。待ちの候補と同じ考え)
  const ok = kw.some(k => k.length >= 4) || n >= 2 || w.some(x => x.length >= 5);
  return ok ? kw.length * 3 + w.length + (d ? 2 : 0) : 0;
}
// 項目を「元」として見たときの文(まとめる相手を探すとき)
export const hayOf = it => `${it.title || ''} ${cleanKw(it.kw).join(' ')} ${it.due || ''}`;   // 要約は入れない(長い文は関係の無い語に当たりすぎる)
