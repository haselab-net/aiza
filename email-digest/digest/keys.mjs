// 項目のスレッドの印(match.mjs が取り込みと突き合わせ、add.mjs が突き合わせ済みの話で別の項目を作らないようにする)。
// メールは今のスレッドと、同じ話にまとめた前のスレッド(refs)。拡張の読む先は拡張の keys(項目)。
// marks は突き合わせで当たったメッセージの印(match.mjs が残す。そのメッセージへの返信も同じ項目に当てるため)
import { threadOf } from './lib.mjs'; import { sources } from './ext.mjs';
// 保留中の項目(held。関門が止めたもの)にも当てない: 返信で進めるとセッションが起きるため
// 同じ件として別の項目にまとめたもの(mergedInto)にも当てない: その印はまとめた先が mergedKeys で持つ(後から来た返信はまとめた先へ)
export const skipItem = i => /^misc:/.test(i.id || '') || i.source === 'misc' || !!i.held || !!i.mergedInto;
const mailKeys = i => i.source === 'mail' ? [threadOf(i), ...(i.refs || []).filter(r => /^mail:[0-9a-f]{16}$/.test(r)).map(r => r.slice(5))].filter(Boolean).map(t => 'mail:' + t) : [];
const MAIL = /^mail:[0-9a-f]{16}$/;
const linkKeys = (i, link, own) => sources.flatMap(s => s.keys && (own === s.name || (s.hostRe && s.hostRe.test(link || ''))) ? s.keys({ ...i, link }) || [] : []);
// 項目自身の話の印(link のスレッド・当たったメッセージ・まとめた元)
export const ownKeys = i => [...mailKeys(i), ...linkKeys(i, i.link, i.source), ...(Array.isArray(i.marks) ? i.marks : []),
  ...(Array.isArray(i.mergedKeys) ? i.mergedKeys.filter(k => typeof k === 'string') : [])];
// refs のスレッドの印(2026-12-24)。項目の source によらない: メールの項目に続きとして足したチャットのスレッドへの返信も当てるため
export const refKeys = i => (i.refs || []).flatMap(r => typeof r !== 'string' ? [] : MAIL.test(r) ? [r] : linkKeys(i, r));
export const keysOf = i => [...new Set([...ownKeys(i), ...refKeys(i)])];
