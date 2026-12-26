// A new message from someone else in an item's thread wakes the item's session, whatever its status, byUser or wait (2026-11-17).
// A fake aiza takes the POST /sessions and /notify that autostart.mjs and wait.mjs send. Only fake data; nothing leaves 127.0.0.1.
import test from 'node:test'; import assert from 'node:assert/strict';
import fs from 'fs'; import path from 'path'; import http from 'http'; import { spawn } from 'child_process';
import { makeBox, PRIVATE } from './helpers.mjs';

// The fake aiza: records each request; /sessions answers as aiza does for a session still running
async function fakeAiza(answer) {
  const got = [];
  const srv = http.createServer((req, res) => {
    let b = ''; req.on('data', c => b += c); req.on('end', () => {
      got.push({ path: req.url, body: JSON.parse(b || '{}') });
      const a = req.url === '/sessions' && answer && answer();
      if (a) { res.writeHead(a[0], { 'content-type': 'application/json' }); res.end(JSON.stringify(a[1])); return; }
      res.writeHead(req.url === '/sessions' ? 201 : 200, { 'content-type': 'application/json' });
      res.end(JSON.stringify(req.url === '/sessions' ? { id: 'sess-1', continued: 'running' } : {}));
    });
  });
  await new Promise(r => srv.listen(0, '127.0.0.1', r));
  return { got, url: `http://127.0.0.1:${srv.address().port}/notify`, sessions: () => got.filter(g => g.path === '/sessions'), close: () => new Promise(r => srv.close(r)) };
}
// spawnSync would block the fake aiza in this process
const run = (b, file, args = []) => new Promise(res => {
  const p = spawn(process.execPath, [path.join(b.code, file), ...args], { cwd: b.code, env: b.env });
  let out = '', err = ''; p.stdout.on('data', c => out += c); p.stderr.on('data', c => err += c);
  p.on('close', status => res({ status, stdout: out, stderr: err }));
});
const SESSION = { id: 'sess-1', claude_session_id: '', created: '2026-11-01T00:00:00Z', seen: '2026-11-01T09:00|x' };
const item = (id, o = {}) => ({ id, source: 'mail', time: '2026-11-01T09:00', from: '佐藤', title: '件 ' + id, summary: 's', action: '', status: '未決', link: '', session: { ...SESSION }, ...o });
const reply = (id, o = {}) => ({ id, source: 'mail', time: '2026-11-05T10:00', from: '佐藤', title: '件 ' + id, summary: '新しい返信', action: '', status: '未決', link: '', ...o });

async function box(items, conf = {}, answer) {
  const ai = await fakeAiza(answer);
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items, runs: [] }, conf: { notifyUrl: ai.url, ...conf } });
  const add = async list => { const f = path.join(b.root, 'new.json'); fs.writeFileSync(f, JSON.stringify(list)); const r = await run(b, 'add.mjs', [f]); assert.equal(r.status, 0, r.stderr); return r; };
  const by = () => Object.fromEntries(b.items().items.map(i => [i.id, i]));
  return { b, ai, add, by, wake: () => run(b, 'autostart.mjs'), done: async () => { await ai.close(); b.cleanup(); } };
}

test('a reply to an item with a pending conditional wait wakes it and fires the wait; the first message carries the wait', async () => {
  const x = await box([item('mail:18a0000000000001', { wait: { cond: '見積りが届いたら', task: '見積りを比べる', set: '2026-11-01T10:00' } })]);
  try {
    await x.add([reply('mail:18a0000000000001', { summary: '確認の問い合わせ' })]);
    assert.equal(x.by()['mail:18a0000000000001'].status, '未読');
    const r = await x.wake(); assert.equal(r.status, 0, r.stderr);
    const [s] = x.ai.sessions();
    assert.equal(s.body.continue, 'sess-1');
    assert.match(s.body.initial_message, /前回から更新されています/);
    assert.match(s.body.initial_message, /待っていた件です\(条件: 見積りが届いたら、頼まれていたこと: 見積りを比べる\)/);
    const it = x.by()['mail:18a0000000000001'];
    assert.ok(it.wait.fired); assert.match(it.wait.why, /スレッドに新しいメッセージ/); assert.ok(it.wait.told);
    assert.equal(x.ai.got.filter(g => g.path === '/notify').length, 1);
  } finally { await x.done(); }
});

test('byUser (bound with 「AIで対応」) or 既読 by the owner: a reply turns it back to 未読 (↩ 返信) and wakes it', async () => {
  const x = await box([item('mail:18a0000000000001', { byUser: true }), item('mail:18a0000000000002', { status: '既読', byUser: true })]);
  try {
    await x.add([reply('mail:18a0000000000001'), reply('mail:18a0000000000002', { status: '未読' })]);
    for (const id of ['mail:18a0000000000001', 'mail:18a0000000000002']) {
      const it = x.by()[id]; assert.equal(it.status, '未読'); assert.equal(it.byUser, false); assert.deepEqual(it.replied, { at: '2026-11-05T10:00', from: '佐藤' });
    }
    await x.wake();
    assert.equal(x.ai.sessions().length, 2);
  } finally { await x.done(); }
});

test('a chat item judged not for the owner (forMe:false) goes back to 未読 but is not woken; without forMe it is', async () => {
  const chat = (id, o) => item(id, { source: 'chat', link: 'https://chat.example/' + id, ...o });
  const x = await box([chat('chat:a'), chat('chat:b')]);
  try {
    await x.add([{ ...reply('chat:a', { source: 'chat', link: 'https://chat.example/a' }), forMe: false }, reply('chat:b', { source: 'chat', link: 'https://chat.example/b' })]);
    assert.equal(x.by()['chat:a'].status, '未読');
    await x.wake();
    assert.deepEqual(x.ai.sessions().map(s => s.body.initial_message.match(/項目\((\S+?)\)/)[1]), ['chat:b']);
  } finally { await x.done(); }
});

test('the owner\'s own reply moves time but wakes nothing', async () => {
  const x = await box([item('mail:18a0000000000001'), item('mail:18a0000000000002')]);
  try {
    await x.add([reply('mail:18a0000000000001', { fromMe: true, status: '既決' }), reply('mail:18a0000000000002', { from: '田中' })]);
    assert.equal(x.by()['mail:18a0000000000002'].replied, undefined);
    await x.wake();
    assert.equal(x.ai.sessions().length, 0);
  } finally { await x.done(); }
});

test('a wait reaching its time (tick) wakes the session with the task; the same version is not woken twice', async () => {
  const x = await box([item('mail:18a0000000000001', { status: '既読', wait: { at: '2026-01-01T09:00', task: '返事が無ければ催促する', set: '2025-12-01T10:00' } })]);
  try {
    const r = await run(x.b, 'wait.mjs', ['tick']); assert.equal(r.status, 0, r.stderr);
    const [s] = x.ai.sessions();
    assert.equal(s.body.continue, 'sess-1');
    assert.match(s.body.initial_message, /^待っていた条件が成立しました\(2026-01-01 09:00 になりました\)。頼まれていたこと: 返事が無ければ催促する/);
    const it = x.by()['mail:18a0000000000001'];
    assert.equal(it.status, '未決'); assert.ok(!it.byUser); assert.ok(it.wait.told);
    await x.wake(); await x.wake();
    assert.equal(x.ai.sessions().length, 1);
  } finally { await x.done(); }
});

// 2026-12-26, the desk: a wait came true, the resume was refused once (409), and nothing tried again nor said so
const ID = 'mail:18a0000000000001';
const cameTrue = () => item(ID, { wait: { at: '2026-11-02T10:00', task: '確かめる', set: '2026-11-01T10:00' } });
const tick = x => run(x.b, 'wait.mjs', ['tick']);
const passed = x => { const f = path.join(x.b.code, 'items.json'), d = JSON.parse(fs.readFileSync(f, 'utf8')); d.items[0].autoStart.next = '2026-11-02T10:00:00Z'; fs.writeFileSync(f, JSON.stringify(d)); };
const kinds = x => x.ai.got.filter(g => g.path === '/notify').map(g => g.body.kind);
const refused = retry => [409, { error: 'could not resume the session', why: '今は再開できません', retry }];

test('a wait whose session could not be resumed is tried again later, by the tick, and then goes on', async () => {
  let ans = refused(true);
  const x = await box([cameTrue()], {}, () => ans);
  try {
    const r = await tick(x); assert.equal(r.status, 0, r.stderr);
    assert.match(r.stdout, /FAILED 409 could not resume the session \(今は再開できません\)/);      // why, for wait.log
    assert.equal(x.ai.sessions().length, 1);
    await tick(x); await x.wake();
    assert.equal(x.ai.sessions().length, 1);                      // not before its time
    passed(x); ans = null;
    await tick(x);
    assert.equal(x.ai.sessions().length, 2);
    assert.match(x.ai.sessions()[1].body.initial_message, /待っていた条件が成立しました/);
    assert.ok(x.by()[ID].wait.told);
    await tick(x); assert.equal(x.ai.sessions().length, 2);
    assert.deepEqual(kinds(x), ['wait']);
  } finally { await x.done(); }
});

test('after the last try the owner is told once that the chat did not wake', async () => {
  const x = await box([cameTrue()], {}, () => refused(true));
  try {
    await tick(x); passed(x); await tick(x);
    assert.deepEqual(kinds(x), ['wait']);
    passed(x); await tick(x);
    assert.equal(x.ai.sessions().length, 3);
    assert.deepEqual(kinds(x), ['wait', 'not_woken']);
    await tick(x); await x.wake();
    assert.equal(x.ai.sessions().length, 3); assert.equal(kinds(x).length, 2);
    assert.match(fs.readFileSync(path.join(x.b.code, 'wait.log'), 'utf8'), /not woken mail:18a0000000000001: 409 .*今は再開できません/);
    assert.ok(!x.by()[ID].wait.told);                             // the next message still carries it
  } finally { await x.done(); }
});

test('a refusal no later try can change is told at once; the digest paused is neither', async () => {
  const x = await box([cameTrue()], {}, () => refused(false));
  try { await tick(x); await tick(x); assert.equal(x.ai.sessions().length, 1); assert.deepEqual(kinds(x), ['wait', 'not_woken']); } finally { await x.done(); }
  const y = await box([cameTrue()], {}, () => [409, { error: '新着まとめは停止中です' }]);
  try { await tick(y); assert.deepEqual(kinds(y), ['wait']); } finally { await y.done(); }
});

// 2026-12-26, the audit of the tries above
const OTHER = 'mail:18a0000000000002';
const merged = () => [{ id: 'mail:18a0000000000009', title: '同じ件', at: '2026-11-01T10:00' }];
const edit = (x, id, f) => { const p = path.join(x.b.code, 'items.json'), d = JSON.parse(fs.readFileSync(p, 'utf8')); f(d.items.find(i => i.id === id)); fs.writeFileSync(p, JSON.stringify(d)); };
const toThe = (x, id) => x.ai.sessions().filter(s => s.body.initial_message.includes(id)).length;

test('a merge that could not be told is not sent again on every run', async () => {
  const x = await box([item(ID, { merged: merged() })], {}, () => refused(true));
  try {
    for (const n of [1, 2, 3]) {
      await x.wake(); await x.wake(); await tick(x);
      assert.equal(x.ai.sessions().length, n);
      if (n < 3) passed(x);
    }
    await x.wake(); await tick(x);
    assert.equal(x.ai.sessions().length, 3);
    assert.ok(!x.by()[ID].merged[0].told);
  } finally { await x.done(); }
});

test('one more item merged in is told at once, with those not told yet', async () => {
  let ans = refused(false);
  const x = await box([item(ID, { merged: merged() })], {}, () => ans);
  try {
    await x.wake(); await x.wake(); assert.equal(x.ai.sessions().length, 1);
    edit(x, ID, i => i.merged.push({ id: 'mail:18a0000000000008', title: 'もう1件', at: '2026-11-01T11:00' })); ans = null;
    await x.wake(); await x.wake();
    assert.equal(x.ai.sessions().length, 2);
    assert.match(x.ai.sessions()[1].body.initial_message, /18a0000000000009.*18a0000000000008/);
    assert.ok(x.by()[ID].merged.every(m => m.told));
  } finally { await x.done(); }
});

test('the owner is told once for one wait come true, whatever else then fails to wake the chat', async () => {
  const x = await box([{ ...cameTrue(), merged: merged() }], {}, () => refused(false));
  try {
    await tick(x); await x.wake(); await x.wake();
    assert.equal(x.ai.sessions().length, 1);
    assert.deepEqual(kinds(x), ['wait', 'not_woken']);
    await x.add([reply(ID)]); await x.wake(); await x.wake();     // a reply tries again, and fails too
    assert.equal(x.ai.sessions().length, 2);
    assert.equal(kinds(x).filter(k => k === 'not_woken').length, 1);
  } finally { await x.done(); }
});

test('opened by the owner, or the wait taken off: the tick wakes nothing more', async () => {
  for (const [what, f] of [['opened', i => { i.wait.told = '2026-11-02T10:01'; i.session.seen = `${i.time}|y`; }], ['off', i => { delete i.wait; }]]) {
    const x = await box([cameTrue(), item(OTHER)], {}, () => refused(true));
    try {
      await tick(x); assert.equal(x.ai.sessions().length, 1);
      passed(x); edit(x, ID, f);
      edit(x, OTHER, i => { delete i.session; });                 // one the checks would wake
      await tick(x); await tick(x);
      assert.equal(x.ai.sessions().length, 1, what);
    } finally { await x.done(); }
  }
});

test('a try again wakes that item only, not one Claude has yet to judge nor a new one', async () => {
  const x = await box([cameTrue(), item(OTHER), item('chat:a', { source: 'chat', link: 'https://chat.example/a' })], {}, () => refused(true));
  try {
    await tick(x); assert.equal(x.ai.sessions().length, 1);
    passed(x);
    edit(x, OTHER, i => { delete i.session; });
    edit(x, 'chat:a', i => { i.time = '2026-11-05T10:00'; i.bump = 'match'; i.bumpSource = 'chat'; });
    await tick(x);
    assert.equal(x.ai.sessions().length, 2);
    assert.equal(toThe(x, OTHER) + toThe(x, 'chat:a'), 0);
  } finally { await x.done(); }
});

test('a 429, a 5xx or no answer between the tries does not forget how many there were', async () => {
  let ans = refused(true);
  const x = await box([cameTrue()], {}, () => ans);
  try {
    await tick(x); assert.equal(x.by()[ID].autoStart.tries, 1);
    for (const a of [[429, { error: 'too many' }], [503, { error: 'busy' }]]) {
      passed(x); ans = a; await tick(x);
      const { tries, next } = x.by()[ID].autoStart;
      assert.equal(tries, 1); assert.ok(Date.parse(next) > Date.now());
    }
    ans = refused(true);
    passed(x); await tick(x); assert.equal(x.by()[ID].autoStart.tries, 2);
    passed(x); await tick(x);
    assert.deepEqual(kinds(x), ['wait', 'not_woken']);
    await tick(x); await x.wake(); assert.equal(x.ai.sessions().length, 5);
  } finally { await x.done(); }
});

test('paused when a wait came true: woken by the next check once it runs again', async () => {
  let ans = [409, { error: '新着まとめは停止中です' }];
  const x = await box([cameTrue()], {}, () => ans);
  try {
    await tick(x); await tick(x); assert.equal(x.ai.sessions().length, 1);
    ans = null; await x.wake(); await x.wake();
    assert.equal(x.ai.sessions().length, 2);
    assert.ok(x.by()[ID].wait.told); assert.deepEqual(kinds(x), ['wait']);
  } finally { await x.done(); }
});

test('failures between the tries end too, with one notice; paused sets no time and is not counted', async () => {
  let ans = refused(true);
  const x = await box([cameTrue()], {}, () => ans);
  try {
    await tick(x);
    ans = [409, { error: '新着まとめは停止中です' }];
    passed(x); await tick(x);
    let a = x.by()[ID].autoStart; assert.deepEqual([a.tries, a.miss, a.next, a.retry], [1, undefined, undefined, true]);
    const n = x.ai.sessions().length; await tick(x); assert.equal(x.ai.sessions().length, n);
    ans = [503, { error: 'busy' }]; await x.wake();
    a = x.by()[ID].autoStart; assert.deepEqual([a.tries, a.miss], [1, 1]); assert.ok(a.next);
    edit(x, ID, i => { i.autoStart.miss = 9; });
    passed(x); await tick(x);
    assert.deepEqual(kinds(x), ['wait']);                         // the tenth: still tried again
    passed(x); await tick(x);
    assert.deepEqual(kinds(x), ['wait', 'not_woken']);
    const m = x.ai.sessions().length;
    await tick(x); await x.wake();
    assert.equal(x.ai.sessions().length, m); assert.equal(kinds(x).length, 2);
  } finally { await x.done(); }
});

test('rewake: those the version before gave up on are tried once more, and only those', async () => {
  const fired = { at: '2026-11-02T10:00', task: '確かめる', set: '2026-11-01T10:00', fired: '2026-11-02T10:00', why: '日時' };
  const old = (o = {}) => ({ at: '2026-11-02T01:00:00Z', why: 'wait', wait: fired.fired, error: '409 could not resume the session', retry: false, ...o });
  const n = k => 'mail:18a000000000000' + k;
  const x = await box([
    item(n(1), { wait: fired, autoStart: old() }),
    item(n(2), { wait: { ...fired, told: '2026-11-02T11:00' }, autoStart: old() }),          // opened since
    item(n(3), { wait: { ...fired, notWoken: fired.fired }, autoStart: old({ tries: 3 }) }),  // the new version's
    item(n(4), { wait: fired, status: '既決', autoStart: old() }),
    item(n(5), { wait: fired, autoStart: old({ error: '400 bad' }) }),
    item(n(6), { wait: fired, held: true, autoStart: old() }),
  ], {}, () => refused(false));
  try {
    const before = JSON.stringify(x.b.items());
    let r = await run(x.b, 'wait.mjs', ['rewake']); assert.equal(r.status, 0, r.stderr);
    assert.match(r.stdout, /^wait rewake: 1 件/); assert.equal(JSON.stringify(x.b.items()), before);
    r = await run(x.b, 'wait.mjs', ['rewake', '--go']); assert.equal(r.status, 0, r.stderr);
    assert.match(r.stdout, /^wait rewake: 1 件/); assert.doesNotMatch(r.stdout + r.stderr, /18a0|件 mail/);
    assert.equal(x.ai.sessions().length, 0);
    await tick(x); await tick(x);
    assert.equal(x.ai.sessions().length, 1); assert.equal(toThe(x, '確かめる'), 1);
    assert.deepEqual(kinds(x), ['not_woken']);
    r = await run(x.b, 'wait.mjs', ['rewake', '--go']); assert.match(r.stdout, /rewake: 0 件/);
    assert.equal((await run(x.b, 'wait.mjs', ['rewake', 'x'])).status, 2);
  } finally { await x.done(); }
});
