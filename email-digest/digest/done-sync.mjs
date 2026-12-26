// 既決にした項目を元の場所でも片付ける(2026-10-09 ユーザー依頼)。既決を外したメールは受信トレイに戻す(2026-12-04)
//   メール : ~/gmail.py のトークンが gmail.modify なら `gmail.py archive` で INBOX を外す。無ければ threadId を出すだけで、Claude が Gmail コネクタでアーカイブし、
//            済んだら `node done-sync.mjs --mail-done <threadId>...` で記録する
//   拡張の読む先: 拡張の markRead(ext.mjs)
// 使い方: node ~/digest/done-sync.mjs [--mail-list] [--mail-done id...]
import fs from 'fs'; import path from 'path'; import { execFileSync } from 'child_process';
import { DATA, GMAIL, conf } from './conf.mjs';
import { threadOf, within, saveItems, loadItems } from './lib.mjs'; import { sources, byName, sourceOfRef, goodLink } from './ext.mjs';
const DB = `${DATA}/items.json`;
const args = process.argv.slice(2);
const load = () => loadItems(); // 初めての箱では items.json がまだ無い
const save = d => saveItems(d, { by: 'auto' });
const mark = (ids, how) => { const d = load(); for (const i of d.items) if (ids.includes(i.id)) i.synced = { at: new Date().toISOString(), how }; save(d); };
// doneAsk(ページで既決にしたが Claude の確認待ち)は、Claude が既決にしてから片付ける
// --all: 片付け済み(synced)の物も含めて、既決の全部をもう一度通す(一度きりの洗い直し、2026-12-11 利用者)
const ALL = args.includes('--all');
const todo = () => load().items.filter(i => i.status === '既決' && (ALL || !i.synced) && !i.doneAsk);
// まとめ項目(misc:noaction など)は refs に元のメール(mail:<threadId>)と拡張の読む先の URL を持つ。既決にしたらそれも片付ける
const expand = items => items.flatMap(i => [i, ...(i.refs || []).map(r => /^mail:/.test(r) ? { id: i.id, ref: true, source: 'mail', thread: r.slice(5) } : { id: i.id, ref: true, source: sourceOfRef(r)?.name || 'other', link: r })]);
// 片付けられなかった理由(拡張の markRead が ctx.fail で残す)。保留の項目はページに出す(下の syncLeft)
const fails = new Map();
const ctx = { conf, DATA, load, save, mark, within, fail: (id, why) => fails.set(id, why) };
// 保留(held、2026-12-11): 中身は Claude に見せない。片付けは仕組みだけ(id・link・thread の印)で行い、Claude に渡す一覧(--mail-list)にも出さない
const held = i => !!i.held;
if (args[0] === '--mail-done') { const ids = new Set(args.slice(1)); mark(todo().filter(i => i.source === 'mail' && ids.has(threadOf(i))).map(i => i.id), 'gmail archived'); process.exit(0); }
const items = expand(todo()), tid = i => i.thread || threadOf(i);
console.log('#', new Date().toISOString(), 'todo', items.filter(i => !i.ref).length, 'refs', items.filter(i => i.ref).length);
if (!args.includes('--mail-list')) {
  // 拡張の読む先ごとに、別々に失敗させる(一つが固まっても次が動くように)
  for (const s of sources) if (s.markRead) await s.markRead(items.filter(i => i.source === s.name), ctx).catch(e => console.log(`${s.name} FAILED`, e.message));
  // 片付ける元(link・thread・refs)の無い項目は、片付け済みにする(2026-12-11: 毎回「link が無い」で止まり続けた)。
  // 拡張が id から片付けられるもの(拡張の tidyFromId)は除く(拡張の markRead が片付ける)
  const none = items.filter(i => !i.ref && !goodLink(i.link) && !tid(i) && !(i.refs && i.refs.length) && !(byName[i.source]?.tidyFromId?.(i.id)));
  for (const i of none) console.log(i.source, i.id, 'nothing to tidy (no link, thread or refs): settled');
  if (none.length) mark(none.map(i => i.id), 'nothing to tidy (no link, thread or refs)');
}
const mails = items.filter(i => i.source === 'mail' && tid(i)), heldMails = mails.filter(held);
// gmail.py のトークン(MAILBOX_DIR、無ければ gmail.py の隣の .gmail/)
const canModify = () => { try { return JSON.parse(fs.readFileSync(path.join(process.env.MAILBOX_DIR || path.dirname(GMAIL), '.gmail', 'token.json'), 'utf8')).scopes.includes('https://www.googleapis.com/auth/gmail.modify'); } catch { return false; } };
if (mails.length && canModify() && !args.includes('--mail-list')) {
  const out = execFileSync(GMAIL, ['archive', ...new Set(mails.map(tid))], { encoding: 'utf8' });
  const ok = new Set(out.trim().split('\n').map(l => { try { return JSON.parse(l); } catch { return {}; } }).filter(r => r.ok).map(r => r.thread));
  // 既決は既読にも(2026-12-11 利用者)。既読にできなくても片付けは止めない(ログに出す)
  const rd = ok.size ? execFileSync(GMAIL, ['read', ...ok], { encoding: 'utf8' }) : '';
  const readOk = new Set(rd.trim().split('\n').map(l => { try { return JSON.parse(l); } catch { return {}; } }).filter(r => r.ok).map(r => r.thread));
  for (const i of mails) console.log('mail', tid(i), ok.has(tid(i)) ? (readOk.has(tid(i)) ? 'archived+read' : 'archived (read FAILED)') : 'FAILED', i.ref ? `(${i.id} の refs)` : held(i) ? '(保留)' : i.title);
  for (const i of mails) if (!ok.has(tid(i))) fails.set(i.id, 'Gmail: アーカイブできなかった');
  mark(mails.filter(i => ok.has(tid(i))).map(i => i.id), 'gmail.py archive');
} else {
  // Claude が Gmail コネクタでアーカイブする一覧。保留の項目は入れない(仕組みだけで片付けられないので、ページで本人に)
  for (const i of mails.filter(i => !held(i))) console.log('mail', tid(i), i.title);
  for (const i of heldMails) fails.set(i.id, 'Gmail: この箱の鍵ではアーカイブできない(gmail.modify が無い)');
}
// 保留の項目で片付かずに残ったものは、理由をページに出す(本人が自分で片付けて「片付けた」を押せる)。片付いたら消す
{ const d = load(); let ch = false;
  for (const i of d.items) {
    if (!i.held) continue;
    const why = i.status === '既決' && !i.synced ? fails.get(i.id) : null;
    if (why && (!i.syncLeft || i.syncLeft.why !== why)) { i.syncLeft = { at: new Date().toISOString(), why }; ch = true; }
    else if (!why && i.syncLeft && (i.synced || i.status !== '既決')) { delete i.syncLeft; ch = true; }
  }
  if (ch) save(d); }
// refs を持つまとめ項目は、一部が失敗しても(ログに出る)片付け済みにする。次の回に同じものを何度も試さない
mark(todo().filter(i => i.refs && i.refs.length).map(i => i.id), 'refs');
// 逆向き(2026-12-04 利用者): 片付けた後に既決を外したメールの項目は、Gmail の受信トレイに戻し、
// 片付けの印(synced)を消す(また既決にすれば、また片付く)。まとめ項目の refs は戻さない(項目ごとに既決を外したものだけ)
// 待ちの欄の項目(成り立つ前の待ちがある)は受信トレイに戻さない(2026-12-05 利用者)
const undo = load().items.filter(i => i.synced && i.status !== '既決' && !(i.wait && !i.wait.fired) && i.source === 'mail' && !/^misc:/.test(i.id) && threadOf(i));
if (undo.length && canModify() && !args.includes('--mail-list')) {
  const out = execFileSync(GMAIL, ['unarchive', ...new Set(undo.map(i => threadOf(i)))], { encoding: 'utf8' });
  const ok = new Set(out.trim().split('\n').map(l => { try { return JSON.parse(l); } catch { return {}; } }).filter(r => r.ok).map(r => r.thread));
  for (const i of undo) console.log('mail', threadOf(i), ok.has(threadOf(i)) ? 'back to the inbox' : 'FAILED (inbox)', i.title);
  const d = load(); for (const i of d.items) if (undo.some(u => u.id === i.id) && ok.has(threadOf(i)) && i.status !== '既決') delete i.synced; save(d);
}
process.exit(0);
