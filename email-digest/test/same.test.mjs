// 同じ件(2026-12-04 利用者)。
// (1) 台本が開いている項目のキーワード・題の語・日付が重なる単位に候補(cases)を付け、Claude の continues(候補の番号)で前の項目の続きにする
// (2) 後から「同じ件にまとめる」(merge.mjs・server.mjs): まとめた先がスレッド・印・キーワードを持ち、元は既決、後から元のスレッドに来た返信はまとめた先へ
// キーワードは箱の中だけ(ページの HTML・候補の一覧に出さない)。作り物のデータだけ
import test from 'node:test'; import assert from 'node:assert/strict';
import fs from 'fs'; import path from 'path'; import http from 'http'; import { spawn } from 'child_process';
import { makeBox, startServer, PRIVATE } from './helpers.mjs';
import { sameScore, dates, cleanKw } from '../digest/same.mjs';

const T = { a: '18a0000000000a01', b: '18a0000000000b02', c: '18a0000000000c03', n: '18a0000000000d04' };
const mail = (thread, subject, from, snippet) => ({ id: 'x' + thread.slice(-4), threadId: thread, date: 'Thu, 04 Dec 2026 10:00:00 +0900', from, subject, snippet, labelIds: ['INBOX', 'UNREAD'] });
const party = { id: 'mail:' + T.a, source: 'mail', time: '2026-12-01T09:00', from: '佐藤', title: '研究室見学のご案内', summary: '12/10 に見学会、後に懇親会', action: '出欠を返す',
  status: '未決', link: '', due: '2026-12-08', kw: ['研究室見学', '12/10', '懇親会', '大岡山'] };
const other = { id: 'mail:' + T.c, source: 'mail', time: '2026-11-20T09:00', from: '田中', title: '書類の提出', summary: '提出のお願い', action: '', status: '未読', link: '' };

test('same.mjs: dates, keywords, and when a few words are not enough', () => {
  assert.deepEqual([...dates('12/10(水) と 2026-12-11、12月12日、1/2/3 は違う')].sort(), ['12-10', '12-11', '12-12']);
  assert.deepEqual(cleanKw(['  研究室見学 ', 'x', 3, '研究室見学', 'Ａ会']), ['研究室見学', 'A会']);
  assert.ok(sameScore('懇親会の場所について(12/10 見学のあと)', party) > 0);        // a keyword and the date
  assert.ok(sameScore('研究室見学の件で', party) > 0);                                 // one keyword of 4+ characters
  assert.equal(sameScore('12/10 の会議', party), 0);                                    // a date alone: not
  assert.equal(sameScore('全然関係ない連絡', party), 0);
  assert.equal(sameScore('研究室見学', { title: '研究室見学' }) > 0, true);            // no kw yet: the title's words
});

test('units: a new mail from someone else that names the open item\'s matter gets it as a case; continues by its number goes to that item, the keywords stay in the box', async () => {
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items: [party, other], runs: [] } });
  try {
    const IN = path.join(b.code, 'in'); fs.mkdirSync(IN);
    fs.writeFileSync(path.join(IN, 'q-mail.jsonl'), [mail(T.b, '懇親会の会場', '"鈴木" <guest@example.com>', '12/10 の研究室見学のあとの懇親会は駅前で'),
      mail(T.n, '別の話', 'x@example.com', '関係のない話')].map(m => JSON.stringify(m)).join('\n') + '\n');
    const r = b.node('units.mjs', [IN]); assert.equal(r.status, 0, r.stderr);
    const U = JSON.parse(fs.readFileSync(path.join(IN, 'units.json'), 'utf8'));
    const by = Object.fromEntries(U.units.map(u => [u.title, u]));
    assert.deepEqual(by['懇親会の会場'].cases, [1]); assert.equal(by['別の話'].cases, undefined);
    assert.equal(U.cases[0].title, '研究室見学のご案内'); assert.deepEqual(U.cases[0].kw, party.kw); assert.equal('id' in U.cases[0], false);
    assert.match(r.stdout, /同じ件の候補 1/);
    fs.writeFileSync(path.join(IN, 'decide.json'), JSON.stringify([
      { u: by['懇親会の会場'].u, item: { status: '未決', summary: '別の人からの同じ件。会場の連絡', action: '', continues: 1, kw: ['懇親会', '駅前'] } },
      { u: by['別の話'].u, skip: '関係ない' }]));
    const a = b.node('apply.mjs', [IN, '--quick'], { env: { Q: IN } }); assert.equal(a.status, 0, a.stderr);
    const items = b.items().items, p = items.find(i => i.id === party.id);
    assert.equal(items.some(i => i.id === 'mail:' + T.b), false);                       // not a second item
    assert.equal(p.threadId, T.b); assert.ok(p.refs.includes('mail:' + T.a));
    assert.deepEqual(p.kw, ['研究室見学', '12/10', '懇親会', '大岡山', '駅前']);
    // the page: no keywords anywhere in its HTML
    const s = await startServer(b);
    try { const html = (await s.get('/email/')).text; assert.doesNotMatch(html, /大岡山|駅前|"kw"/); assert.match(html, /mergeAsk/); }
    finally { await s.stop(); }
  } finally { b.cleanup(); }
});

// The fake aiza for autostart.mjs (POST /sessions): records the first message
async function fakeAiza() {
  const got = [];
  const srv = http.createServer((req, res) => { let x = ''; req.on('data', c => x += c); req.on('end', () => { got.push({ path: req.url, body: JSON.parse(x || '{}') });
    res.writeHead(req.url === '/sessions' ? 201 : 200, { 'content-type': 'application/json' }); res.end(JSON.stringify(req.url === '/sessions' ? { id: 'sess-9', continued: 'running' } : {})); }); });
  await new Promise(r => srv.listen(0, '127.0.0.1', r));
  return { got, url: `http://127.0.0.1:${srv.address().port}/notify`, close: () => new Promise(r => srv.close(r)) };
}
const run = (b, file, args = []) => new Promise(res => {
  const p = spawn(process.execPath, [path.join(b.code, file), ...args], { cwd: b.code, env: b.env });
  let out = '', err = ''; p.stdout.on('data', c => out += c); p.stderr.on('data', c => err += c); p.on('close', status => res({ status, stdout: out, stderr: err }));
});

test('merge: the candidates (same matter first, no keywords), the merge, a later reply in the merged thread goes to the item merged into, the session told', async () => {
  const ai = await fakeAiza();
  const late = { id: 'mail:' + T.b, source: 'mail', time: '2026-12-03T09:00', from: '鈴木', title: '見学後の懇親会の会場', summary: '研究室見学のあとの懇親会の場所', action: '', status: '未決', link: '',
    kw: ['研究室見学', '懇親会', '駅前'], session: { id: 'sess-b', claude_session_id: 'c0ffee00-0000-4000-8000-00000000000b', created: '2026-12-03T00:00:00Z', seen: 'x' } };
  const withSession = { ...party, session: { id: 'sess-a', claude_session_id: '', created: '2026-12-01T00:00:00Z', seen: '2026-12-01T09:00|x' } };
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items: [withSession, other, late, { id: 'misc:noaction', source: 'misc', title: 'x', status: '未読', summary: '' }], runs: [] },
    conf: { notifyUrl: ai.url } });
  const s = await startServer(b);
  try {
    const c = await s.get('/email/merge-cands?id=' + encodeURIComponent(late.id));
    assert.equal(c.status, 200);
    const list = JSON.parse(c.text).items;
    assert.deepEqual(list.map(x => [x.id, !!x.same]), [[party.id, true], [other.id, false]]);   // the same matter first; not itself, not the summary item
    assert.doesNotMatch(c.text, /駅前|大岡山|kw/);
    assert.equal((await s.get('/email/merge-cands?id=misc%3Anoaction')).status, 404);
    assert.equal((await s.post('/email/merge', { from: late.id, to: 'misc:noaction' })).status, 400);
    assert.equal((await s.post('/email/merge', { from: late.id, to: 'mail:nope' })).status, 404);
    const m = await s.post('/email/merge', { from: late.id, to: party.id });
    assert.equal(m.status, 200, m.text); assert.deepEqual(JSON.parse(m.text), { ok: true, wake: true });
    const by = () => Object.fromEntries(b.items().items.map(i => [i.id, i]));
    let it = by();
    assert.equal(it[late.id].status, '既決'); assert.equal(it[late.id].mergedInto, party.id);
    assert.ok(it[party.id].refs.includes('mail:' + T.b)); assert.ok(it[party.id].mergedKeys.includes('mail:' + T.b));
    assert.deepEqual(it[party.id].kw, ['研究室見学', '12/10', '懇親会', '大岡山', '駅前']);
    assert.equal(it[party.id].merged[0].claude, late.session.claude_session_id);
    assert.equal((await s.post('/email/merge', { from: late.id, to: party.id })).status, 400);        // once
    // the item merged away is no candidate any more, and has no merge button
    assert.equal(JSON.parse((await s.get('/email/merge-cands?id=' + encodeURIComponent(other.id))).text).items.some(x => x.id === late.id), false);
    // the session of the item merged into is told (continue), the way to read the earlier conversation in it
    // (the page's server starts autostart --id itself; one run at a time for the item, the items lock and its claim)
    for (let i = 0; i < 100 && !(by()[party.id].merged[0].told); i++) await new Promise(r => setTimeout(r, 100));
    const w = await run(b, 'autostart.mjs'); assert.equal(w.status, 0, w.stderr);                  // a regular run after it
    assert.equal(ai.got.filter(g => g.path === '/sessions').length, 1, w.stdout);      // told once, not again by a second run
    const first = ai.got.find(g => g.path === '/sessions').body;
    assert.equal(first.continue, 'sess-a');
    assert.match(first.initial_message, new RegExp(`まとめました: ${late.id}「見学後の懇親会の会場」[\\s\\S]*item\\.mjs <まとめた項目の id> --talk`));
    assert.ok(first.initial_message.length <= 500);
    assert.ok(by()[party.id].merged[0].told);
    ai.got.length = 0; await run(b, 'autostart.mjs'); assert.equal(ai.got.filter(g => g.path === '/sessions').length, 0);   // told once
    // a later reply in the merged thread: matched to the item merged into
    const Q = path.join(b.root, 'q'); fs.mkdirSync(Q);
    fs.writeFileSync(path.join(Q, 'q-mail.jsonl'), JSON.stringify({ ...mail(T.b, 'Re: 懇親会の会場', '"鈴木" <guest@example.com>', '追加の連絡'), id: 'y0001', date: 'Fri, 05 Dec 2026 10:00:00 +0900' }) + '\n');
    const r = b.node('match.mjs', [Q], { env: { Q } }); assert.equal(r.status, 0, r.stderr);
    const rep = JSON.parse(fs.readFileSync(path.join(Q, 'replies.json'), 'utf8'));
    assert.deepEqual(rep.map(x => x.id), [party.id]);
    // the events: 'merged' with hashes only
    const ev = fs.readFileSync(path.join(b.code, 'events.jsonl'), 'utf8');
    assert.match(ev, /"ev":"merged"/); assert.doesNotMatch(ev, /懇親会|鈴木/);
  } finally { await s.stop(); await ai.close(); b.cleanup(); }
});

test('item.mjs --talk: the earlier session\'s conversation (the user and Claude only) from the box\'s own transcripts', () => {
  const csid = 'c0ffee00-0000-4000-8000-00000000000b';
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items: [{ ...party, merged: [{ id: 'mail:' + T.b, title: '懇親会の会場', claude: csid }] }, { id: 'mail:' + T.b, source: 'mail', title: '懇親会の会場', status: '既決', mergedInto: party.id, summary: '' }], runs: [] } });
  try {
    const dir = path.join(b.env.HOME, '.claude', 'projects', '-home-x-digest'); fs.mkdirSync(dir, { recursive: true });
    fs.writeFileSync(path.join(dir, csid + '.jsonl'), [
      { type: 'user', message: { content: '会場を確かめて' } },
      { type: 'assistant', message: { content: [{ type: 'text', text: '駅前の店と分かりました' }, { type: 'tool_use', name: 'Bash', input: { command: 'secret' } }] } },
      { type: 'user', message: { content: [{ type: 'tool_result', content: 'tool output' }] } },
      { type: 'user', isMeta: true, message: { content: 'meta' } },
    ].map(x => JSON.stringify(x)).join('\n'));
    const r = b.node('item.mjs', ['mail:' + T.b, '--talk']);
    assert.equal(r.status, 0, r.stderr);
    assert.equal(r.stdout.trim(), '[本人] 会場を確かめて\n\n[Claude] 駅前の店と分かりました');
    assert.equal(b.node('item.mjs', [party.id, '--talk']).status, 3);                 // not merged away: not read (M1)
  } finally { b.cleanup(); }
});
