// 2026-12-04 不具合: 定期チェックの autostart と、ページから裏で走る autostart が同時に動き、同じ項目にセッションを2つ作って、
// 後から保存した方が項目の記録を上書きした。autostart は1本ずつ(錠)、送る直前に項目を読み直す。
// 「AIを開く」は href のあるリンク(右クリック・長押しで別のタブ)。作り物のデータだけ、外へは出ない(127.0.0.1)
import test from 'node:test'; import assert from 'node:assert/strict';
import fs from 'fs'; import path from 'path'; import http from 'http'; import { spawn } from 'child_process';
import { makeBox, startServer, PRIVATE } from './helpers.mjs';

async function slowAiza() {
  const got = []; let n = 0;
  const srv = http.createServer((req, res) => { let b = ''; req.on('data', c => b += c); req.on('end', () => {
    got.push({ path: req.url, body: JSON.parse(b || '{}') });
    // slow, as aiza is while a box session starts: the two runs overlap
    setTimeout(() => { res.writeHead(req.url === '/sessions' ? 201 : 200, { 'content-type': 'application/json' });
      res.end(JSON.stringify(req.url === '/sessions' ? { id: `5e5510000${String(++n).padStart(3, '0')}` } : {})); }, 400); }); });
  await new Promise(r => srv.listen(0, '127.0.0.1', r));
  return { got, url: `http://127.0.0.1:${srv.address().port}/notify`, close: () => new Promise(r => srv.close(r)) };
}
const run = (b, args = []) => new Promise(res => {
  const p = spawn(process.execPath, [path.join(b.code, 'autostart.mjs'), ...args], { cwd: b.code, env: b.env });
  let out = '', err = ''; p.stdout.on('data', c => out += c); p.stderr.on('data', c => err += c); p.on('close', status => res({ status, stdout: out, stderr: err }));
});
const fresh = id => ({ id, source: 'mail', time: '2026-12-04T09:00', from: '佐藤', title: '同じ題', summary: 's', action: '', status: '未決', link: '' });

test('two autostart runs at once start one session per item, and the item keeps it', async () => {
  const ai = await slowAiza();
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items: [fresh('mail:18a0000000000001'), fresh('mail:18a0000000000002')], runs: [] }, conf: { notifyUrl: ai.url } });
  try {
    const [r1, r2] = await Promise.all([run(b), run(b)]);
    assert.equal(r1.status, 0, r1.stderr); assert.equal(r2.status, 0, r2.stderr);
    const posts = ai.got.filter(g => g.path === '/sessions');
    assert.equal(posts.length, 2);                                          // one per item, not two
    const items = b.items().items;
    for (const it of items) assert.equal(it.session.id, it.autoStart.id);  // the item's session is the one started for it
    assert.notEqual(items[0].session.id, items[1].session.id);
    assert.equal(fs.existsSync(path.join(b.code, '.autostart.lock')), false);
  } finally { await ai.close(); b.cleanup(); }
});

test('the page and autostart: whoever claims the item first makes the session; the other opens it or waits', async () => {
  const ai = await slowAiza();
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items: [fresh('mail:18a0000000000001')], runs: [] }, conf: { notifyUrl: ai.url } });
  const s = await startServer(b);
  try {
    const held = b.items();
    held.items[0].held = true;
    fs.writeFileSync(path.join(b.code, 'items.json'), JSON.stringify(held));
    assert.equal((await s.post('/email/claim', { id: held.items[0].id, known: '' })).status, 409);
    delete held.items[0].held;
    fs.writeFileSync(path.join(b.code, 'items.json'), JSON.stringify(held));
    // the page claims first (it is about to start a session): autostart leaves the item alone
    assert.equal((await s.post('/email/claim', { id: 'mail:18a0000000000001', known: '' })).status, 200);
    const other = await s.post('/email/claim', { id: held.items[0].id, known: '' });
    assert.equal(other.status, 409); assert.equal(JSON.parse(other.text).busy, 'page');
    const r = await run(b); assert.equal(r.status, 0, r.stderr);
    assert.match(r.stdout, /ほか\(page\)がセッションを用意している/);
    assert.equal(ai.got.filter(g => g.path === '/sessions').length, 0);
    // the page attaches its session (the claim goes); a later claim by the page that knew no session is told of it
    assert.equal((await s.post('/email/session', { id: 'mail:18a0000000000001', session: { id: 'abcdef012345', created: '2026-12-04T12:00:00Z' } })).status, 200);
    const c = await s.post('/email/claim', { id: 'mail:18a0000000000001', known: '' });
    assert.equal(c.status, 409); assert.equal(JSON.parse(c.text).has.id, 'abcdef012345');
    // autostart holding the claim: the page is told to wait
    const items = b.items(); items.items.push(fresh('mail:18a0000000000002')); fs.writeFileSync(path.join(b.code, 'items.json'), JSON.stringify(items));
    fs.writeFileSync(path.join(b.code, '.claims.json'), JSON.stringify({ 'mail:18a0000000000002': { by: 'auto:1', until: Date.now() + 60e3 } }));
    const w = await s.post('/email/claim', { id: 'mail:18a0000000000002', known: '' });
    assert.equal(w.status, 409); assert.equal(JSON.parse(w.text).busy, 'auto:1');
  } finally { await s.stop(); await ai.close(); b.cleanup(); }
});

test('a save from what was read earlier keeps what others wrote meanwhile (the session, its marks, items they added)', () => {
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items: [fresh('mail:18a0000000000001'), fresh('mail:18a0000000000002')], runs: [] } });
  try {
    const lib = path.join(b.code, 'lib.mjs');
    const script = `import { loadItems, saveItems } from ${JSON.stringify(lib)}; import fs from 'fs';
      const d = loadItems();                                              // read before
      const o = JSON.parse(fs.readFileSync(process.env.DB, 'utf8'));      // meanwhile, someone else writes
      o.items[0].session = { id: 'abcdef012345', created: '2026-12-04T12:00:00Z' }; o.items[0].merged = [{ id: 'x', told: 't' }];
      o.items.push({ id: 'mail:18a0000000000003', title: 'new', status: '未読' });
      o.items[1].held = true; o.items[1].heldWhy = '決まり';             // the gate held item 2 meanwhile
      fs.writeFileSync(process.env.DB, JSON.stringify(o));
      d.items[1].status = '既決';                                         // this one changed only item 2
      saveItems(d);`;
    const f = path.join(b.root, 'w.mjs'); fs.writeFileSync(f, script);
    const r = b.run(process.execPath, [f], { env: { DB: path.join(b.code, 'items.json') } }); assert.equal(r.status, 0, r.stderr);
    const by = Object.fromEntries(b.items().items.map(i => [i.id, i]));
    assert.equal(by['mail:18a0000000000001'].session.id, 'abcdef012345');
    assert.deepEqual(by['mail:18a0000000000001'].merged, [{ id: 'x', told: 't' }]);
    assert.equal(by['mail:18a0000000000002'].status, '既決');
    assert.equal(by['mail:18a0000000000002'].held, true);                   // the gate's mark is one way: kept (漏洩対策)
    assert.ok(by['mail:18a0000000000003']);
    // Python (gate.py) keeps the session too
    const py = `import json,sys; sys.path.insert(0, ${JSON.stringify(b.code)}); from items_lock import save_items
d = json.load(open(${JSON.stringify(path.join(b.code, 'items.json'))})); [i.pop('session', None) for i in d['items']]
save_items(${JSON.stringify(path.join(b.code, 'items.json'))}, d)`;
    assert.equal(b.run('python3', ['-c', py]).status, 0);
    assert.equal(b.items().items.find(i => i.id === 'mail:18a0000000000001').session.id, 'abcdef012345');
  } finally { b.cleanup(); }
});

test('the items lock is the kernel\'s: a holder that is killed lets the next one in', async () => {
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items: [], runs: [] } });
  try {
    // a process that took the lock with withItemsLock and then died (killed): its holder's input closes, the lock goes
    const f = path.join(b.root, 'hold.mjs');
    fs.writeFileSync(f, `import { withItemsLock } from ${JSON.stringify(path.join(b.code, 'lib.mjs'))};
      await withItemsLock(() => { console.log('held'); return new Promise(() => {}); });`);
    const holder = spawn(process.execPath, [f], { env: b.env, stdio: ['ignore', 'pipe', 'ignore'] });
    await new Promise(r => holder.stdout.once('data', r));
    const busy = spawn('flock', ['-n', path.join(b.code, '.items.lock'), 'true']);
    assert.equal(await new Promise(res => busy.on('exit', res)), 1);              // held
    holder.kill('SIGKILL'); await new Promise(r => holder.on('exit', r));
    const t0 = Date.now();
    const r = spawn('flock', ['-w', '5', path.join(b.code, '.items.lock'), 'true']);
    assert.equal(await new Promise(res => r.on('exit', res)), 0);
    assert.ok(Date.now() - t0 < 3000);
  } finally { b.cleanup(); }
});

test('AIを開く is a link to the session in AI-za (another tab on right click / long press); the others stay buttons', async () => {
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items: [
    { ...fresh('mail:18a0000000000001'), session: { id: 'abcdef012345', claude_session_id: '', created: '', seen: '' } },
    { ...fresh('mail:18a0000000000002'), session: { id: 'abcdef012346', claude_session_id: '', created: '', seen: '', deleted: 'x', archived: true } },
    fresh('mail:18a0000000000003')], runs: [] }, conf: { aizaOrigin: 'https://aiza.example.org' } });   // AI座 のオリジン(2026-12-05: 絶対の URL)
  const s = await startServer(b);
  try {
    const html = (await s.get('/email/')).text;
    assert.match(html, /<a class="cl btn btn-default btn-sm" role="button" href="https:\/\/aiza\.example\.org\/agents\/#abcdef012345" data-on="\[&quot;claude&quot;,&quot;mail:18a0000000000001&quot;\]">AIを開く<\/a>/);
    assert.match(html, /<button class="cl btn btn-default btn-sm" data-on="\[&quot;claude&quot;,&quot;mail:18a0000000000002&quot;\]">AIで続きから<\/button>/);
    assert.match(html, /<button class="cl btn btn-default btn-sm" data-on="\[&quot;claude&quot;,&quot;mail:18a0000000000003&quot;\]">AIで対応<\/button>/);
    assert.match(html, /if\(b\.tagName==='A'\)\{if\(e\.button!==0\|\|e\.ctrlKey/);   // only a plain left click is taken
  } finally { await s.stop(); b.cleanup(); }
});
