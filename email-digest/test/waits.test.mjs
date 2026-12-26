// 待っている項目は既決にせず、待ちの欄へ(2026-12-05 利用者)。作り物のデータだけ
import test from 'node:test'; import assert from 'node:assert/strict'; import fs from 'node:fs'; import path from 'node:path'; import { spawn } from 'node:child_process';
import { makeBox, PRIVATE } from './helpers.mjs';
const sleep = ms => new Promise(r => setTimeout(r, ms));
const item = (id, o = {}) => ({ id, source: 'mail', time: '2026-12-05T09:00', from: 'x', title: 't ' + id, summary: '', action: '', status: '未決', link: '', ...o });
const W = { at: '2099-01-01T09:00', task: 'y', set: '2026-12-05T09:00' };
const events = b => fs.readFileSync(path.join(b.code, 'events.jsonl'), 'utf8').trim().split('\n').map(l => JSON.parse(l));
const task = (b, sid, t) => { const d = path.join(b.home, '.aiza', sid); fs.mkdirSync(d, { recursive: true }); fs.writeFileSync(path.join(d, 'task.json'), JSON.stringify(t)); fs.writeFileSync(path.join(d, 'meta.json'), '{}'); };

test('set-status 既決 on an item that waits: it stays in 待ち (未決), with the reason in the record', () => {
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items: [item('mail:18a00000000000b1', { wait: W }), item('mail:18a00000000000b2')], runs: [] } });
  try {
    let r = b.node('set-status.mjs', ['mail:18a00000000000b1', '既決']);
    assert.equal(r.status, 0, r.stderr);
    assert.match(r.stdout, /待ちが付いているので既決にせず/);
    r = b.node('set-status.mjs', ['mail:18a00000000000b2', '既決']);
    const by = Object.fromEntries(b.items().items.map(i => [i.id, i]));
    assert.equal(by['mail:18a00000000000b1'].status, '未決');
    assert.equal(by['mail:18a00000000000b2'].status, '既決');
    assert.ok(events(b).every(e => e.ev !== 'status' || e.to !== '既決' || !e.why));
  } finally { b.cleanup(); }
});

test('adopt: 既決 that waits (a wait, or its session snoozed) goes to 待ち; counts only; the mail stays archived', () => {
  const until = Math.floor(Date.now() / 1000) + 86400 * 3;
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items: [
    item('mail:18a00000000000c1', { status: '既決', wait: W, synced: { at: 'x', how: 'gmail.py archive' } }),
    item('mail:18a00000000000c2', { status: '既決', session: { id: 'abcdef0000c2', claude_session_id: 'c2' }, synced: { at: 'x', how: 'gmail.py archive' } }),
    item('mail:18a00000000000c3', { status: '既決', session: { id: 'abcdef0000c3', claude_session_id: 'c3' } }),
    item('mail:18a00000000000c4', { status: '既決' })], runs: [] } });
  try {
    task(b, 'abcdef0000c2', { state: 'snooze', until });
    task(b, 'abcdef0000c3', { state: 'done' });
    const r = b.node('wait.mjs', ['adopt']);
    assert.equal(r.status, 0, r.stderr);
    assert.match(r.stdout, /待ちのある既決 1、寝かせのセッションの既決 1/);
    const by = Object.fromEntries(b.items().items.map(i => [i.id, i]));
    assert.equal(by['mail:18a00000000000c1'].status, '未決');
    assert.equal(by['mail:18a00000000000c2'].status, '未決');
    assert.equal(by['mail:18a00000000000c2'].wait.from, 'snooze');
    assert.equal(by['mail:18a00000000000c3'].status, '既決');
    assert.equal(by['mail:18a00000000000c4'].status, '既決');
    assert.equal(events(b).filter(e => e.ev === 'status' && e.why === 'adopt' && e.by === 'auto').length, 2);
    // done-sync: the items in 待ち do not go back to the inbox
    const s = b.node('done-sync.mjs');
    assert.equal(s.status, 0, s.stderr);
    assert.ok(!b.calls().some(c => c[0] === 'gmail.py' && c[1] === 'unarchive'));
  } finally { b.cleanup(); }
});

test('a session that answered 寝かせ: its item goes to 待ち (the deadline as the wait), the wait is not woken by autostart', async () => {
  const until = Math.floor(Date.now() / 1000) + 86400;
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items: [item('mail:18a00000000000d1', { status: '既決', session: { id: 'abcdef0000d1', claude_session_id: 'conv-d1', seen: '2026-12-05T09:00|x' } })], runs: [] } });
  try {
    task(b, 'abcdef0000d1', { state: 'snooze', until });
    fs.mkdirSync(path.join(b.home, '.aiza', 'abcdef0000d1', 'outbox'), { recursive: true });
    const p = spawn(process.execPath, [path.join(b.code, 'session-end.mjs'), 'hook'], { cwd: b.code,
      env: { ...b.env, CLAUDE_PID: String(process.pid), AIZA_OUTBOX: path.join(b.home, '.aiza', 'abcdef0000d1', 'outbox'), DIGEST_SNOOZE_LOOK_MS: '100', DIGEST_END_WAIT_MS: '100', DIGEST_END_POLL_MS: '50' },
      stdio: ['pipe', 'ignore', 'ignore'] });
    p.stdin.end(JSON.stringify({ session_id: 'conv-d1' }));
    let it; for (let i = 0; i < 100; i++) { await sleep(100); it = b.items().items[0]; if (it.wait) break; }
    assert.equal(it.status, '未決');
    assert.equal(it.wait.from, 'snooze');
    assert.ok(events(b).some(e => e.ev === 'status' && e.why === 'snooze'));
    // fired: back to 未決, but AI座 wakes the session at its deadline itself (D1), not autostart
    const d = b.items(); d.items[0].wait.fired = '2026-12-06T09:00'; fs.writeFileSync(path.join(b.code, 'items.json'), JSON.stringify(d));
    const r = b.node('autostart.mjs', ['--dry'], { env: { DIGEST_NOTIFY_URL: 'http://127.0.0.1:9/notify' } });
    assert.doesNotMatch(r.stdout, /mail:18a00000000000d1/);
  } finally { b.cleanup(); }
});

// R5 without exceptions (2026-12-05, the user): what the box sends to AI座's /notify is a kind and a link, never a title or a summary
test('a wait that comes true notifies with its kind and the item\'s link only', async () => {
  const http = await import('node:http');
  const got = [];
  const srv = http.createServer((q, r) => { let b = ''; q.on('data', c => b += c); q.on('end', () => { if (q.url === '/notify') got.push(JSON.parse(b)); r.end('{}'); }); });   // /sessions: autostart's own
  await new Promise(r => srv.listen(0, '127.0.0.1', r));
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items: [item('mail:18a00000000000e1', { title: '件名の秘密', wait: { ...W, at: '2020-01-01T09:00' } })], runs: [] },
    conf: { notifyUrl: `http://127.0.0.1:${srv.address().port}/notify` } });
  try {
    // not spawnSync: the fake AI座 above answers in this same process
    const p = spawn(process.execPath, [path.join(b.code, 'wait.mjs'), 'tick'], { cwd: b.code, env: b.env, stdio: 'ignore' });
    assert.equal(await new Promise(r => p.on('exit', r)), 0);
    assert.equal(got.length, 1);
    assert.deepEqual(Object.keys(got[0]).sort(), ['kind', 'url']);
    assert.equal(got[0].kind, 'wait');
    assert.equal(got[0].url, '/email/#mail%3A18a00000000000e1');
    assert.doesNotMatch(JSON.stringify(got), /秘密/);
  } finally { srv.close(); b.cleanup(); }
});
