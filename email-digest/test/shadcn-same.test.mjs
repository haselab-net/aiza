// 新着の頁の shadcn(2026-12-16): icons.js は AI座 の static/icons.js と同じファイル、shadcn.css は tools/tailwind-build-digest が作ったもの、頁がそれを使っていること
import test from 'node:test'; import assert from 'node:assert/strict'; import fs from 'node:fs'; import path from 'node:path'; import { fileURLToPath } from 'node:url'; import { spawnSync } from 'node:child_process';
const HERE = path.dirname(fileURLToPath(import.meta.url)), D = path.join(HERE, '..', 'digest'), CORE = path.join(HERE, '..', '..', 'static'), TOOL = path.join(HERE, '..', '..', 'tools', 'tailwind-build-digest');
const skip = !fs.existsSync(path.join(CORE, 'icons.js')) && 'AI座 の static が無い所';
test('icons.js is the same as AI座\'s', { skip }, () => {
  assert.equal(fs.readFileSync(path.join(D, 'icons.js'), 'utf8'), fs.readFileSync(path.join(CORE, 'icons.js'), 'utf8'), 'digest/icons.js と static/icons.js が違う: 写し直す');
});
test('the page inlines shadcn.css and icons.js', () => {
  const s = fs.readFileSync(path.join(D, 'server.mjs'), 'utf8');
  assert.match(s, /<style>\$\{SHADCN_CSS\}<\/style>/); assert.match(s, /\n\$\{ICONS_JS\}\n/);
});
test('shadcn.css is what tools/tailwind-build-digest makes (needs the Tailwind CLI: AIZA_SLOW=1)', { skip: skip || !process.env.AIZA_SLOW && 'AIZA_SLOW=1 で走らせる' }, () => {
  const r = spawnSync('sh', [TOOL, '--check'], { encoding: 'utf8' });
  assert.equal(r.status, 0, r.stderr);
});
