// 定期チェックの使用量と「新着なし」の見分け(2026-12-04、利用者の決定。中身は読まない: 大きさと空の印だけ、使用量は数だけ)
//   node usage.mjs empty <取り込みのフォルダ>     どのファイルも空(0 バイト・空白だけ・[] や {} だけ)なら 0、何かあれば 1
//   node usage.mjs units <units.json>             単位が無ければ 0、あれば 1
//   node usage.mjs record <claude の json> <モデル> <セッション id>
//                                                 claude -p --output-format json の結果: 最後の文を標準出力へ(run.log に入る)、
//                                                 使用量(読み・キャッシュの読み/書き・出力のトークン、金額、モデル)を <data>/usage.jsonl へ
//   node usage.mjs skip                           Claude を呼ばなかった回(新着なし)を usage.jsonl へ
//   node usage.mjs week [週の数]                   週ごとの合計(回数・呼ばなかった回・トークン・金額。既定は直近 4 週)
import fs from 'fs'; import path from 'path';
const DATA = process.env.DATA || process.env.DIGEST_DATA || path.dirname(new URL(import.meta.url).pathname);
const F = path.join(DATA, 'usage.jsonl');
const append = row => fs.appendFileSync(F, JSON.stringify(row) + '\n', { mode: 0o600 });
const [cmd, a, b, c] = process.argv.slice(2);

function emptyFile(f) {
  const st = fs.statSync(f);
  if (!st.isFile() || st.size === 0) return true;
  if (st.size > 64) return false;                       // more than the empty marks: something came
  const t = fs.readFileSync(f, 'utf8').replace(/\s+/g, '');
  return t === '' || t === '[]' || t === '{}';
}

if (cmd === 'empty') {
  let names = [];
  try { names = fs.readdirSync(a); } catch { process.exit(1); }
  process.exit(names.every(n => emptyFile(path.join(a, n))) ? 0 : 1);
} else if (cmd === 'units') {
  // units.mjs の units.json に単位が1つも無ければ 0(新着なし)
  let n = 1; try { n = JSON.parse(fs.readFileSync(a, 'utf8')).units.length; } catch {}
  process.exit(n ? 1 : 0);
} else if (cmd === 'record') {
  let r = {};
  try { r = JSON.parse(fs.readFileSync(a, 'utf8')); } catch (e) { console.log(`使用量: 結果が読めない(${e.message})`); process.exit(0); }
  if (typeof r.result === 'string') console.log(r.result);
  const u = r.usage || {};
  const row = { ts: Math.round(Date.now() / 1000), sid: c || '', model: b || '',
    in: u.input_tokens || 0, cache_read: u.cache_read_input_tokens || 0, cache_write: u.cache_creation_input_tokens || 0,
    out: u.output_tokens || 0, usd: r.total_cost_usd ?? null, turns: r.num_turns ?? null, error: !!r.is_error,
    models: Object.keys(r.modelUsage || {}) };
  append(row);
  console.log(`使用量: ${row.model} 読み ${row.in}・キャッシュ読み ${row.cache_read}・キャッシュ書き ${row.cache_write}・出力 ${row.out} トークン、$${row.usd}`);
} else if (cmd === 'skip') {
  append({ ts: Math.round(Date.now() / 1000), skipped: true });
} else if (cmd === 'week') {
  const n = Number(a) || 4, now = Date.now() / 1000;
  let rows = [];
  try { rows = fs.readFileSync(F, 'utf8').split('\n').filter(Boolean).map(l => { try { return JSON.parse(l); } catch { return null; } }).filter(Boolean); } catch {}
  const monday = ts => { const d = new Date(ts * 1000); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return d; };
  const weeks = new Map();
  for (const r of rows) {
    if (r.ts < now - n * 7 * 86400) continue;
    const k = monday(r.ts).toLocaleDateString('sv-SE');
    const w = weeks.get(k) || { runs: 0, skipped: 0, in: 0, cache_read: 0, cache_write: 0, out: 0, usd: 0 };
    if (r.skipped) w.skipped++; else { w.runs++; for (const x of ['in', 'cache_read', 'cache_write', 'out']) w[x] += r[x] || 0; w.usd += r.usd || 0; }
    weeks.set(k, w);
  }
  for (const [k, w] of [...weeks].sort()) console.log(`${k} の週: Claude ${w.runs} 回(新着なしで呼ばず ${w.skipped} 回)、読み ${w.in}・キャッシュ読み ${w.cache_read}・キャッシュ書き ${w.cache_write}・出力 ${w.out} トークン、$${w.usd.toFixed(2)}`);
  if (!weeks.size) console.log('記録なし');
} else { console.error('usage: usage.mjs empty <dir> | units <units.json> | record <json> <model> <sid> | skip | week [n]'); process.exit(2); }
