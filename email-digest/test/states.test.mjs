// 新着の状態を AI座 と Gmail に揃える(2026-12-04 利用者)。
//     欄の名は archived(前の deleted も同じ意味で読む)
// (3) Gmail と両向き: 既決を外したら、片付け済みのメールは受信トレイに戻す(synced を消す)。作り物のデータだけ
import test from 'node:test'; import assert from 'node:assert/strict';
import { makeBox, startServer, PRIVATE } from './helpers.mjs';
const sleep = ms => new Promise(r => setTimeout(r, ms));
const item = (id, o = {}) => ({ id, source: 'mail', time: '2026-12-04T09:00', from: '佐藤', title: '件 ' + id, summary: '', action: '', status: '未決', link: '', ...o });

test('the put-away mark: /counts carries the box\'s view; restored and archived by AI-za\'s word, for that session only; the old deleted reads the same', async () => {
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items: [
    item('mail:18a0000000000001', { session: { id: 'abcdef012345', created: '2026-12-04T00:00:00Z', deleted: '2026-12-04T01:00:00Z', archived: true } }),
    item('mail:18a0000000000002', { session: { id: 'abcdef012346', created: '2026-12-04T00:00:00Z' } })], runs: [] }, conf: { aizaOrigin: 'https://aiza.example.org' } });
  const s = await startServer(b);
  try {
    let c = JSON.parse((await s.get('/email/counts')).text).items;
    assert.equal(c['mail:18a0000000000001'].archived, true); assert.equal(c['mail:18a0000000000002'].archived, false);
    // restored in AI-za: the box follows
    assert.equal((await s.post('/email/session-restored', { id: 'mail:18a0000000000001', session: 'abcdef012345' })).status, 200);
    const by = () => Object.fromEntries(b.items().items.map(i => [i.id, i]));
    assert.equal(by()['mail:18a0000000000001'].session.archived, undefined); assert.equal(by()['mail:18a0000000000001'].session.deleted, undefined);
    // the page then shows 「AIを開く」 again (a link), not 「AIで続きから」
    assert.match((await s.get('/email/')).text, /href="https:\/\/aiza\.example\.org\/agents\/#abcdef012345"/);
    // archived in AI-za: archived (a time), no deleted
    assert.equal((await s.post('/email/session-deleted', { id: 'mail:18a0000000000002', session: 'abcdef012346' })).status, 200);
    assert.match(by()['mail:18a0000000000002'].session.archived, /^2026|^20\d\d-/);
    // another session than the item's: refused (the item has moved on: 409); no such item: 404 (B#15)
    assert.equal((await s.post('/email/session-restored', { id: 'mail:18a0000000000002', session: 'ffffffffffff' })).status, 409);
    assert.equal((await s.post('/email/session-deleted', { id: 'mail:18a00000000000ff', session: 'abcdef012346' })).status, 404);
    assert.ok(by()['mail:18a0000000000002'].session.archived);
    c = JSON.parse((await s.get('/email/counts')).text).items;
    assert.equal(c['mail:18a0000000000001'].archived, false); assert.equal(c['mail:18a0000000000002'].archived, true);
  } finally { await s.stop(); b.cleanup(); }
});

test('Gmail both ways: taking 既決 off a tidied mail puts the thread back in the inbox and clears synced; 既決 again tidies it again', async () => {
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items: [
    item('mail:18a0000000000003', { status: '既決', synced: { at: '2026-12-04T00:00:00Z', how: 'gmail.py archive' } })], runs: [] } });
  const s = await startServer(b);
  try {
    assert.equal((await s.post('/email/status', { id: 'mail:18a0000000000003', status: '未決' })).status, 200);
    let it; for (let i = 0; i < 100; i++) { it = b.items().items[0]; if (!it.synced) break; await sleep(100); }
    assert.equal(it.synced, undefined);
    assert.ok(b.calls().some(c => c[0] === 'gmail.py' && c[1] === 'unarchive' && c.includes('18a0000000000003')));
    assert.equal((await s.post('/email/status', { id: 'mail:18a0000000000003', status: '既決' })).status, 200);
    for (let i = 0; i < 100; i++) { it = b.items().items[0]; if (it.synced) break; await sleep(100); }
    assert.equal(it.synced.how, 'gmail.py archive');
  } finally { await s.stop(); b.cleanup(); }
});

// B#15・B#16(2026-12-05): 項目が無いのはどの操作も 404、もうその状態でないのは 409。ページは /row?json=1 で行だけ取り直す
test('a missing item is 404 on every action; a changed one 409; /row?json=1 gives the row, its column and the item without kw', async () => {
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items: [
    item('mail:18a0000000000004', { kw: ['秘密の語'], wait: { set: '2026-12-04T00:00', cond: 'x', task: 'y' } }),
    item('mail:18a0000000000005')], runs: [] } });
  const s = await startServer(b);
  try {
    const gone = 'mail:18a00000000000fe';
    for (const [p, body] of [['/email/held', { id: gone, act: 'keep' }], ['/email/wait-clear', { id: gone }], ['/email/wait-told', { id: gone }],
      ['/email/session', { id: gone, session: { id: 'abcdef012347' } }], ['/email/session-restored', { id: gone }]])
      assert.equal((await s.post(p, body)).status, 404, p);
    assert.equal((await s.post('/email/held', { id: 'mail:18a0000000000005', act: 'keep' })).status, 409);
    assert.equal((await s.post('/email/held', { id: 'mail:18a0000000000005', act: 'nope' })).status, 400);
    assert.equal((await s.post('/email/wait-clear', { id: 'mail:18a0000000000005' })).status, 409);
    let r = JSON.parse((await s.get('/email/row?json=1&id=mail:18a0000000000004')).text);
    assert.equal(r.group, '待ち'); assert.match(r.html, /data-id="mail:18a0000000000004"/); assert.equal(r.item.kw, undefined);
    assert.equal((await s.post('/email/wait-clear', { id: 'mail:18a0000000000004' })).status, 200);
    r = JSON.parse((await s.get('/email/row?json=1&id=mail:18a0000000000004')).text);
    assert.equal(r.group, '未決'); assert.equal(r.item.wait, undefined);
    assert.equal((await s.get('/email/row?json=1&id=' + gone)).status, 404);
  } finally { await s.stop(); b.cleanup(); }
});
