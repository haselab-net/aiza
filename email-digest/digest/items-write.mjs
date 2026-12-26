// saveItems の書き手(lib.mjs)。flock(DATA/.items.lock)の下で動き、標準入力の items を今のファイルと合わせて書く
// (読んだ後に書き手が変えた項目だけを書き、ほかは今のもの。その間に付いたセッションは消さない。lib.mjs の mergeItems3)。
// 標準入力は {d, base}、引数は saveItems のオプション(JSON)
import fs from 'fs'; import { saveItems } from './lib.mjs';
const o = (() => { try { return JSON.parse(process.argv[2] || '{}'); } catch { return {}; } })();
const { d, base } = JSON.parse(fs.readFileSync(0, 'utf8'));
saveItems(d, { ...o, locked: true, base });
