// 使い方: node ~/digest/item.mjs <item id>
//         node ~/digest/item.mjs <item id> --talk   その項目の前のセッションの会話(同じ件にまとめた先が引き継ぐとき)
//         node ~/digest/item.mjs --open   内容で続きにできる項目の一覧(新着チェックの continues の候補。lib.mjs の contTarget)。1件1行の JSON
// まとめページの項目を1件出す(「AIで対応」で起動された Claude が最初に読む。~/digest/CLAUDE.md)
import fs from 'fs'; import os from 'os'; import path from 'path'; import { threadOf, contTarget } from './lib.mjs'; import { DATA } from './conf.mjs';
const id = process.argv[2];
if (id === '--open') {
  for (const i of JSON.parse(fs.readFileSync(`${DATA}/items.json`, 'utf8')).items.filter(x => contTarget(x)))
    console.log(JSON.stringify({ id: i.id, status: i.status, time: i.time, from: i.from, title: i.title, action: i.action || '', session: !!i.session,
      ...(i.wait && !i.wait.fired ? { wait: { cond: i.wait.cond, at: i.wait.at, task: i.wait.task } } : {}) }));
  process.exit(0);
}
const all = JSON.parse(fs.readFileSync(`${DATA}/items.json`, 'utf8')).items, it = all.find(x => x.id === id);
// --talk: その項目の前のセッションの会話(本人と Claude の文だけ、新しい方の 12000 字)。同じ件にまとめた先のセッションが、まとめた項目の経緯を
// 引き継ぐときに読む(2026-12-04 利用者、merge.mjs)。会話は箱の中の ~/.claude/projects にあるものだけ
if (it && process.argv[3] === '--talk') {
  // 同じ件にまとめた項目だけ。保留(held: 関門の後に Claude に渡さなかった)は読まない(漏洩対策)
  if (it.held || !it.mergedInto) { console.error('同じ件にまとめた項目の前の会話だけ読めます: ' + id); process.exit(3); }
  const csid = (it.session && it.session.claude_session_id) || (all.flatMap(x => x.merged || []).find(m => m.id === id) || {}).claude || '';
  const root = path.join(os.homedir(), '.claude', 'projects');
  const file = /^[\w-]+$/.test(csid) ? (() => { try { return fs.readdirSync(root).map(d => path.join(root, d, csid + '.jsonl')).find(f => fs.existsSync(f)); } catch { return null; } })() : null;
  if (!file) { console.error('この項目の前の会話が見つからない: ' + id); process.exit(1); }
  const text = c => typeof c === 'string' ? c : Array.isArray(c) ? c.filter(x => x && x.type === 'text').map(x => x.text).join('\n') : '';
  const out = [];
  for (const l of fs.readFileSync(file, 'utf8').split('\n')) {
    let e; try { e = JSON.parse(l); } catch { continue; }
    if ((e.type !== 'user' && e.type !== 'assistant') || e.isMeta || !e.message) continue;
    const t = text(e.message.content).trim(); if (!t || /^<(command|local-command|system-reminder)/.test(t)) continue;
    out.push(`[${e.type === 'user' ? '本人' : 'Claude'}] ${t}`);
  }
  const all2 = out.join('\n\n');
  console.log(all2.length > 12000 ? '…' + all2.slice(-12000) : all2);
  process.exit(0);
}
if (!it) { console.error('no such item: ' + id); process.exit(1); }
if (it.held) { console.error('ローカルの確認で保留中の項目(held)。本人がまとめのページで「Claudeに渡す」を選ぶまで扱えません: ' + id); process.exit(3); }
const { session, ...rest } = it;
if (it.source === 'mail') rest.threadId = threadOf(it);
console.log(JSON.stringify(rest, null, 1));
