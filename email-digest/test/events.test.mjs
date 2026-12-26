// The research record of the digest's items (the deployment notes, 2026-11-29, the user via the aiza 担当): every write of
// items.json adds what changed to events.jsonl -- created, status (from/to), wait set/fired (why: reply, time,
// cond)/removed, a session attached -- with when and who (page, the item's session AI, auto) only. Why: (1) the
// item is a hash, never its id, title, sender or source; (2) each writer says who it is; (3) the record never
// stops the save.
import test from 'node:test'; import assert from 'node:assert/strict'; import fs from 'node:fs'; import path from 'node:path';
import { makeBox, PRIVATE } from './helpers.mjs';

const ID = 'mail:18a00000000000e1';
const ITEMS = () => ({ items: [
  { id: ID, source: 'mail', time: '2026-11-05T09:00', from: '差出人の名前', title: '題の中身', summary: '要約の中身', status: '未決' },
], runs: [] });

test('set-status and wait record kinds and who, nothing of the item', () => {
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: ITEMS() });
  try {
    const ev = () => fs.readFileSync(path.join(b.code, 'events.jsonl'), 'utf8').trim().split('\n').map(l => JSON.parse(l));
    assert.equal(b.node('set-status.mjs', [ID, '未読']).status, 0);
    assert.equal(b.node('wait.mjs', ['set', ID, '--at', '2026-11-06T09:00', '--task', '頼むこと']).status, 0);
    assert.equal(b.node('wait.mjs', ['tick']).status, 0);
    assert.equal(b.node('wait.mjs', ['clear', ID]).status, 0);
    const rows = ev();
    assert.deepEqual(rows.map(r => [r.ev, r.by]), [['status', 'ai'], ['wait_set', 'ai'], ['status', 'auto'], ['wait_fired', 'auto'], ['wait_removed', 'ai']]);
    assert.equal(rows[0].from, '未決'); assert.equal(rows[0].to, '未読');
    assert.equal(rows[3].cause, 'time');
    const blob = JSON.stringify(rows);
    for (const s of [ID, '18a00000000000e1', '差出人', '題の中身', '要約', '頼むこと', 'mail']) assert.ok(!blob.includes(s), s);
    assert.ok(rows.every(r => r.kind === 'digest' && /^[0-9a-f]{12}$/.test(r.item) && typeof r.ts === 'number'));
    assert.equal((fs.statSync(path.join(b.code, 'events.jsonl')).mode & 0o777).toString(8), '600');
  } finally { b.cleanup && b.cleanup(); }
});
