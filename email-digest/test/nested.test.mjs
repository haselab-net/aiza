// add.mjs given an array inside the array of new items (2026-12-01): it used to push { status, ...array } as one item
// with no id, which the page showed empty and could not move (POST /status 400). Now the inner array is opened and
// id-less entries are left out with a notice; the page leaves id-less items out and /status answers 404 for a missing id
import test from 'node:test'; import assert from 'node:assert/strict'; import fs from 'fs'; import path from 'path';
import { makeBox, startServer } from './helpers.mjs';

const now = new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 16);
const it = (tid, o) => ({ id: 'mail:' + tid, source: 'mail', time: now, from: '差出人', title: '件名 ' + tid.slice(0, 2), summary: 's', action: 'a', status: '未決', link: 'L', ...o });
const A = '1111111111111111', B = '2222222222222222', C = '3333333333333333';

test('nested: an inner array is opened, id-less entries are left out with a notice', () => {
  const b = makeBox({ items: { items: [it(A)], runs: [] } });
  fs.writeFileSync(path.join(b.code, 'ref-info.py'), "#!/bin/sh\necho '{}'\n"); fs.chmodSync(path.join(b.code, 'ref-info.py'), 0o755);
  try {
    const f = path.join(b.root, 'n.json'); fs.writeFileSync(f, JSON.stringify([it(B), [it(A, { summary: 's2' }), it(C)], { title: 'no id' }, 7]));
    const r = b.node('add.mjs', [f, 'x']);
    assert.equal(r.status, 0, r.stderr);
    assert.match(r.stderr, /SKIP-BAD 2 3:/);
    const items = b.items().items;
    assert.ok(items.every(i => typeof i.id === 'string' && i.id), JSON.stringify(items.map(i => Object.keys(i))));
    assert.deepEqual(items.map(i => i.id).sort(), ['mail:' + A, 'mail:' + B, 'mail:' + C]);
    assert.equal(items.find(i => i.id === 'mail:' + A).summary, 's2');
  } finally { b.cleanup(); }
});

test('nested: a top level that is not an array is refused and items.json is untouched', () => {
  const b = makeBox({ items: { items: [it(A)], runs: [] } });
  try {
    const before = fs.readFileSync(path.join(b.code, 'items.json'), 'utf8');
    const f = path.join(b.root, 'n.json'); fs.writeFileSync(f, JSON.stringify({ items: [it(B)] }));
    const r = b.node('add.mjs', [f, 'x']);
    assert.equal(r.status, 2); assert.match(r.stderr, /項目の配列ではない/);
    assert.equal(fs.readFileSync(path.join(b.code, 'items.json'), 'utf8'), before);
  } finally { b.cleanup(); }
});

test('nested: the page leaves out an id-less item; /status on a missing id is 404, not 400', async () => {
  const broken = { ...[it(B), it(C)], status: '未読' };
  const b = makeBox({ items: { items: [it(A, { status: '未読' }), broken], runs: [] } });
  const s = await startServer(b);
  try {
    const p = await s.get('/email/');
    assert.equal(p.status, 200);
    assert.doesNotMatch(p.text, /data-id="(undefined)?"/);
    assert.match(p.text, new RegExp(`data-id="mail:${A}"`));
    assert.equal((await s.post('/email/status', { id: 'undefined', status: '既読' })).status, 404);
    assert.equal((await s.post('/email/status', { status: '既読' })).status, 404);
    assert.equal((await s.post('/email/status', { id: 'mail:' + A, status: 'x' })).status, 400);
    assert.equal((await s.post('/email/status', { id: 'mail:' + A, status: '既読' })).status, 200);
    assert.equal(b.items().items.length, 2); // the broken one is kept in the file (not lost), only hidden
  } finally { await s.stop(); b.cleanup(); }
});
