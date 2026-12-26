// 項目の time は後戻りしない(2026-12-16): 同じ id で古い時刻のものが来ても(古いスレッドの読み直し・同じ件にまとめた別のスレッドなど)
// time・from を昔に戻さない。戻すと、次の取り込みで同じメッセージが「新しい」とみなされ、返信が無いのに既決が未読に戻った
import test from 'node:test'; import assert from 'node:assert/strict'; import fs from 'fs'; import path from 'path';
import { makeBox } from './helpers.mjs';

const T1 = '2026-12-10T09:00', T2 = '2026-12-12T15:00';
const stubRefInfo = b => { fs.writeFileSync(path.join(b.code, 'ref-info.py'), "#!/bin/sh\necho '{}'\n"); fs.chmodSync(path.join(b.code, 'ref-info.py'), 0o755); };
const item = o => ({ id: 'mail:1111111111111111', source: 'mail', time: T2, from: '見本 花子', title: '題', summary: 's', action: '', status: '既決', link: 'L', ...o });

test('add: an older time for the same item does not move its time back, and the same message later does not reopen it', () => {
  const b = makeBox({ items: { items: [item()], runs: [] } }); stubRefInfo(b);
  try {
    const add = o => { const f = path.join(b.root, 'n.json'); fs.writeFileSync(f, JSON.stringify([item({ status: '未読', ...o })])); return b.node('add.mjs', [f, 'x']); };
    let r = add({ time: T1, from: '見本 太郎' });
    assert.equal(r.status, 0, r.stderr);
    let it = b.items().items[0];
    assert.deepEqual([it.time, it.from, it.status], [T2, '見本 花子', '既決']);
    r = add({ time: T2, from: '見本 花子' });
    assert.equal(r.status, 0, r.stderr);
    assert.doesNotMatch(r.stderr, /REPLY|REOPEN/);
    it = b.items().items[0];
    assert.deepEqual([it.time, it.status], [T2, '既決']);
    // 本当に新しいメッセージなら今までどおり返信として開く
    r = add({ time: '2026-12-13T10:00', from: '見本 花子' });
    assert.match(r.stderr, /REPLY/); assert.equal(b.items().items[0].status, '未読');
  } finally { b.cleanup(); }
});

// 監査 同じ分でも最後のメッセージが違えば新着、time の無い取り込み、時刻の形がまじっても順を取り違えない
test('add: a different last message in the same minute is new (reopens); the same one is not', () => {
  const b = makeBox({ items: { items: [item({ lastMsg: 'mA' })], runs: [] } }); stubRefInfo(b);
  try {
    const add = o => { const f = path.join(b.root, 'n.json'); fs.writeFileSync(f, JSON.stringify([item({ status: '未読', ...o })])); return b.node('add.mjs', [f, 'x']); };
    let r = add({ time: T2, lastMsg: 'mA' });
    assert.doesNotMatch(r.stderr, /REPLY|REOPEN/); assert.equal(b.items().items[0].status, '既決');
    r = add({ time: T2, lastMsg: 'mB', from: '見本 太郎' });
    assert.match(r.stderr, /REPLY/); const it = b.items().items[0];
    assert.deepEqual([it.status, it.lastMsg], ['未読', 'mB']);
  } finally { b.cleanup(); }
});

test('add: no time warns and is handled as before (the stored time stays); mixed time forms compare in JST', () => {
  const b = makeBox({ items: { items: [item()], runs: [] } }); stubRefInfo(b);
  try {
    const add = o => { const f = path.join(b.root, 'n.json'); fs.writeFileSync(f, JSON.stringify([item({ status: '未読', ...o })])); return b.node('add.mjs', [f, 'x']); };
    let r = add({ time: '' });
    assert.match(r.stderr, /WARN .*time が無い/);
    let it0 = b.items().items[0]; assert.equal(it0.time, T2);
    fs.writeFileSync(path.join(b.code, 'items.json'), JSON.stringify({ items: [item()], runs: [] }));
    r = add({ time: '2026-12-12 16:00' }); assert.match(r.stderr, /WARN .*読めない形の time/); assert.equal(b.items().items[0].time, T2);
    r = add({ time: '2026-12-12' }); assert.match(r.stderr, /WARN .*読めない形の time/); assert.equal(b.items().items[0].time, T2);
    fs.writeFileSync(path.join(b.code, 'items.json'), JSON.stringify({ items: [item()], runs: [] }));
    r = add({ time: '' });
    let it = b.items().items[0]; assert.equal(it.time, T2); assert.equal(it.status, '未読');   // 今までどおり(開き直す)
    // 15:00 JST = 06:00Z(同じ時刻): 新着ではない。06:30Z(=15:30 JST)は新着で、置く time は JST の分まで
    fs.writeFileSync(path.join(b.code, 'items.json'), JSON.stringify({ items: [item()], runs: [] }));
    r = add({ time: '2026-12-12T06:00:00Z' }); assert.doesNotMatch(r.stderr, /REPLY|REOPEN/); assert.equal(b.items().items[0].status, '既決');
    r = add({ time: '2026-12-12T14:59:30+09:00' }); assert.doesNotMatch(r.stderr, /REPLY|REOPEN/); assert.equal(b.items().items[0].time, T2);
    r = add({ time: '2026-12-12T06:30:00Z', from: '見本 太郎' }); assert.match(r.stderr, /REPLY/); assert.equal(b.items().items[0].time, '2026-12-12T15:30');
  } finally { b.cleanup(); }
});
