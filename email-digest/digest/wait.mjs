// 使い方: 項目に「待ち」(条件・日時のリマインダー)を付け、成立したら未決に戻して通知する(2026-10-23 ユーザー依頼)
//   node ~/digest/wait.mjs set <id> [--at 2026-11-16T09:00] [--cond "条件"] --task "<Claude に頼むこと>"
//   node ~/digest/wait.mjs fire <id> "成立の理由(元のメッセージのリンクなど)"   定期チェックの Claude が条件の成立を判定したとき
//   node ~/digest/wait.mjs clear <id>                                            待ちを外す
//   node ~/digest/wait.mjs list                                                   成立前の待ち(定期チェックが条件を照らす)
//   node ~/digest/wait.mjs tick                                                   日時を過ぎた待ちを成立させる(server.mjs が1分ごとに呼ぶ)
//   node ~/digest/wait.mjs rewake [--go]                                          一度きり: 前の版が1回で諦めた項目をもう一度起こす(--go が無ければ件数だけ)
// --at は JST。--cond と --at は少なくとも一方。両方なら先に来た方で成立する
// 成立すると status を未決にし、wait.fired・wait.why を付けて通知する。セッションがあれば autostart.mjs が同じセッションを起こして「待っていた条件が成立しました」を送り、
// wait.told を付ける(tick は自分で autostart を呼ぶ。fire は定期チェックの後の autostart)。起きなかったときは、続きから開くと client.js が送る
import { loadItems, saveItems, withItemsLock, nowJst, notify, retryDue } from './lib.mjs'; import { CODE } from './conf.mjs';
import { execFileSync } from 'child_process'; import os from 'os'; import fs from 'fs';
const [cmd, id, ...rest] = process.argv.slice(2);
const usage = () => { console.error('usage: wait.mjs set <id> [--at YYYY-MM-DDTHH:MM] [--cond 条件] --task 頼むこと | fire <id> 理由 | clear <id> | list | tick | rewake [--go]'); process.exit(2); };
const d = loadItems();
const find = () => { const it = d.items.find(x => x.id === id); if (!it) { console.error('no such item: ' + id); process.exit(1); } return it; };
function fire(it, why) {
  // byUser は付けない(付けると autostart.mjs がセッションを起こさなかった。2026-11-17)
  it.wait.fired = nowJst(); it.wait.why = why; it.status = '未決'; it.changed = new Date().toISOString();
}
// 成立したら、セッションのある項目は同じセッションを起こす(autostart.mjs。起こす数の上限と同じ版を二度起こさない守りは autostart のもの)
const wake = (...args) => { try { execFileSync(process.execPath, [`${CODE}/autostart.mjs`, ...args], { stdio: 'inherit', timeout: 120e3 }); } catch (e) { console.error('autostart: ' + e.message.split('\n')[0]); } };
if (cmd === 'set') {
  const it = find(), o = {};
  for (let i = 0; i < rest.length; i += 2) { const k = rest[i].replace(/^--/, ''); if (!['at', 'cond', 'task'].includes(k)) usage(); o[k] = rest[i + 1]; }
  if (!o.task || !(o.at || o.cond)) usage();
  if (o.at && !/^\d{4}-\d\d-\d\d(T\d\d:\d\d)?$/.test(o.at)) { console.error('--at は 2026-11-16 か 2026-11-16T09:00(JST)'); process.exit(2); }
  if (o.at && o.at.length === 10) o.at += 'T09:00';
  it.wait = { ...o, set: nowJst() };
  saveItems(d, { by: 'ai' }); console.log(`${id}: 待ち ${o.at ? o.at.replace('T', ' ') + ' ' : ''}${o.cond ? '条件: ' + o.cond : ''}`);
  // その項目の「AIで対応」のセッションから待ちを付けたら、返答の終わりで止めてアーカイブする(2026-12-05 利用者)
  execFileSync(process.execPath, [`${CODE}/session-end.mjs`, 'request', id, 'wait'], { stdio: 'inherit' });
} else if (cmd === 'fire') {
  const it = find(); if (!it.wait) { console.error('待ちが付いていない: ' + id); process.exit(1); }
  if (it.wait.fired) { console.log(`${id}: 既に成立(${it.wait.fired})`); process.exit(0); }
  // 既決の項目では成立させない(tick と list と同じ。未決に戻して起こしてしまうため。68)
  if (it.status === '既決') { console.log(`${id}: 既決なので成立させない`); process.exit(0); }
  fire(it, rest.join(' ') || '条件が成立');
  saveItems(d, { by: 'auto', fired: 'cond' }); console.log(`${id}: 成立 → 未決`); await notify(it);
} else if (cmd === 'clear') {
  const it = find(); delete it.wait; saveItems(d, { by: 'ai' }); console.log(`${id}: 待ちを外した`);
} else if (cmd === 'list') {
  for (const it of d.items.filter(x => x.wait && !x.wait.fired && x.status !== '既決'))
    console.log(JSON.stringify({ id: it.id, title: it.title, at: it.wait.at, cond: it.wait.cond, task: it.wait.task, set: it.wait.set }));
} else if (cmd === 'tick') {
  const now = nowJst(), due = d.items.filter(x => x.wait && !x.wait.fired && x.status !== '既決' && x.wait.at && x.wait.at <= now);
  const again = d.items.filter(x => retryDue(x)).slice(0, 5).map(x => x.id);
  if (due.length) {
    for (const it of due) fire(it, `${it.wait.at.replace('T', ' ')} になりました`);
    saveItems(d, { by: 'auto', fired: 'time' });
    for (const it of due) { console.log(`${it.id}: 日時で成立`); await notify(it); }
    wake();
  }
  // 起こせずに試し直す時刻が来たもの(lib.mjs の RESUME_WAIT)も、ここから。その項目だけを起こす(上で起きたものは --retry が読み直して外す)
  for (const id of again) wake('--id', id, '--retry', '--sure');
} else if (cmd === 'adopt') {
  // 前からのもの(2026-12-05 利用者): 既決だが待っている項目を待ちの欄へ。
  //   wait: 成り立つ前の待ちがある既決 → 未決(待ちの欄)
  //   snooze: セッションが寝かせ(期限が先)で待ちの無い既決 → その期限の待ち(from snooze)を付けて未決
  // 既決を外したときの逆の片付け(受信トレイに戻す)はしない(done-sync は待ちの欄の項目を戻さない)。数だけを出す
  const n = { wait: 0, snooze: 0 }, now = Date.now() / 1000;
  for (const it of d.items) {
    if (it.status !== '既決' || it.held || it.mergedInto) continue;
    if (it.wait && !it.wait.fired) { it.status = '未決'; it.changed = new Date().toISOString(); n.wait++; continue; }
    if (it.wait || !it.session || !/^[\w-]+$/.test(it.session.id || '')) continue;
    let task = null; try { task = JSON.parse(fs.readFileSync(`${os.homedir()}/.aiza/${it.session.id}/task.json`, 'utf8')); } catch {}
    if (!task || task.state !== 'snooze' || !(Number(task.until) > now)) continue;
    it.wait = { at: new Date(Number(task.until) * 1000 + 9 * 3600e3).toISOString().slice(0, 16), task: 'このセッションが寝かせにした期限。来たら続きを確かめる', set: nowJst(), from: 'snooze' };
    it.status = '未決'; it.changed = new Date().toISOString(); n.snooze++;
  }
  if (n.wait + n.snooze) saveItems(d, { by: 'auto', why: 'adopt' });
  console.log(`wait adopt: 待ちのある既決 ${n.wait}、寝かせのセッションの既決 ${n.snooze} を待ちの欄へ`);
} else if (cmd === 'rewake') {
  // 一度きり(2026-12-26): 409 の1回で諦め、知らせも出していなかった前の版の項目(tries も notWoken も無い)を、もう一度だけ試す。
  //   起こす理由がまだある物だけに、試し直す時刻を今にして付ける。起こすのは次の tick(1分ごとに5つまで)で、だめなら今の決まりで試し直し・知らせる。
  //   --go が無ければ数えるだけ。題も id も出さない
  const go = id === '--go', now = new Date().toISOString();
  if (id && !go) usage();
  let n = 0;
  await withItemsLock(() => {
    const d = loadItems();
    for (const it of d.items) {
      const a = it.autoStart;
      if (!a || !it.session || it.rewoke || a.retry !== false || a.tries || (it.wait && it.wait.notWoken) || !/^409\b/.test(a.error || '')) continue;
      const next = { ...a, retry: true, next: now };
      if (!retryDue({ ...it, autoStart: next })) continue;
      n++; if (go) { it.autoStart = next; it.rewoke = now; }
    }
    if (go && n) saveItems(d, { by: 'auto', why: 'rewake', locked: true });
  });
  console.log(`wait rewake: ${n} 件${go ? 'を、次の見回りから起こす' : '(数えただけ。起こすには --go)'}`);
} else usage();
