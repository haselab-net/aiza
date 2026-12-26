// 問い・知らせの枠 pops.js は AI座 の static/pops.js と同じファイル(aiza-model#ui-ops U8、2026-12-05)。
// 新着のページは別のオリジンで AI座 のスクリプトを読めないので写しを持つ。写しが同じで、ページが使っていること
import test from 'node:test'; import assert from 'node:assert/strict'; import fs from 'node:fs'; import path from 'node:path'; import { fileURLToPath } from 'node:url';
const HERE = path.dirname(fileURLToPath(import.meta.url)), D = path.join(HERE, '..', 'digest'), CORE = path.join(HERE, '..', '..', 'static', 'pops.js');
test('pops.js is the same as AI座\'s, and the page and client.js use it', { skip: !fs.existsSync(CORE) && 'AI座 の static が無い所' }, () => {
  assert.equal(fs.readFileSync(path.join(D, 'pops.js'), 'utf8'), fs.readFileSync(CORE, 'utf8'), 'digest/pops.js と static/pops.js が違う: 両方を直す');
  assert.match(fs.readFileSync(path.join(D, 'server.mjs'), 'utf8'), /\$\{POPS\}\n\$\{clientFor\(AIZA_ORIGIN\)\}/);
  const c = fs.readFileSync(path.join(D, 'client.js'), 'utf8');
  assert.match(c, /aizaPops\.confirm\(/); assert.match(c, /aizaPops\.toast\(/);
});
