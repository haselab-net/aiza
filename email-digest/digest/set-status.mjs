// 使い方: node ~/digest/set-status.mjs <item id> <未決|未読|既決> ["メモ"](前の既読は未決として受ける、2026-12-05)
// まとめページから起動した Claude セッションが、作業を終えたときに項目の状態を変えるためのもの
import fs from 'fs'; import { execFileSync } from 'child_process'; import { DATA, CODE } from './conf.mjs';
import { saveItems, loadItems, STATUSES as ST, normStatus } from './lib.mjs';
const DB = `${DATA}/items.json`;
const [id, status0, note] = process.argv.slice(2);
let status = normStatus(status0);
if (!id || !ST.includes(status)) { console.error('usage: set-status.mjs <id> <' + ST.join('|') + '> [memo]'); process.exit(2); }
const d = loadItems();
const it = d.items.find(x => x.id === id);
if (!it) { console.error('no such item: ' + id); process.exit(1); }
if (it.held) { console.error('ローカルの確認で保留中の項目(held)。本人がまとめのページで「Claudeに渡す」を選ぶまで扱えません: ' + id); process.exit(3); }
// 待っている項目は既決にしない(2026-12-05 利用者): 成り立つ前の待ちがあれば、既決の代わりに待ちの欄に置き
// (状態は未決。待ちの欄は、待ちが成り立っていない未決の項目)、セッションは待ちと同じく返答の終わりで止めてアーカイブ。
// 待ちをやめて既決にするなら、先に wait.mjs clear
const waiting = status === '既決' && it.wait && !it.wait.fired;
if (waiting) { status = '未決'; console.log(`${id}: 待ちが付いているので既決にせず、待ちの欄に置きます(待ちをやめて既決にするなら wait.mjs clear のあとで)`); }
it.status = status; it.changed = new Date().toISOString(); it.byUser = true;
// 元の片付け(done-sync.mjs: メールのアーカイブ・読む先の既読)はここでは走らせない(意図的、2026-12-04 の見直し 69)。ページで本人が既決にしたときは
// server.mjs がすぐ走らせるが、Claude が既決にしたものは次の定期チェックの終わり(run-check.sh の finish)にまとめて片付ける。
// その間は本人がページで見て未決に戻せ、戻せば元のメールも残る
delete it.doneAsk; // ページで既決にされた後の Claude の判断(既決で確定・未決で戻す)
if (note) it.note = note;
saveItems(d, { by: 'ai', ...(waiting ? { why: 'waiting' } : {}) });
console.log(`${id}: ${status}`);
// その項目の「AIで対応」のセッションから既決にしたら、返答を終えたところでセッションを止めてアーカイブする(session-end.mjs)
if (status === '既決') execFileSync(process.execPath, [`${CODE}/session-end.mjs`, 'request', id, 'done'], { stdio: 'inherit' });
else if (waiting) execFileSync(process.execPath, [`${CODE}/session-end.mjs`, 'request', id, 'wait'], { stdio: 'inherit' });
