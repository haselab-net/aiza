// The stop of an 「AIで対応」 session after it changed its own item (session-end.mjs, 2026-12-01, the user):
// 既決 and a wait both stop it at the end of that reply (2026-12-05, the user). Only when
// WAIT_MS is given does a wait stop that long after the end of the reply, not if the user sent to the session
// meanwhile, and at once if the item turned 既決 meanwhile. A fake claude process stands in for Claude Code.
// The stop itself is AI座's since 2026-12-09 (the user): the box leaves
// ~/.aiza/<id>/stop-later, and AI座 puts the session away at once and stops it once quiet, not at all if spoken to. A wait leaves
// stop-later-only instead (2026-12-19): stopped once quiet, not put away.
import test from 'node:test'; import assert from 'node:assert/strict'; import fs from 'fs'; import path from 'path';
import { spawn } from 'child_process';
import { makeBox } from './helpers.mjs';

const CSID = '11111111-2222-3333-4444-555555555555', AIZA = 'a1b2c3d4e5f6', ID = 'mail:1111111111111111';
const sleep = ms => new Promise(r => setTimeout(r, ms));
const alive = pid => { try { process.kill(pid, 0); return true; } catch { return false; } };

function setup(t, wait = 1500) {
  const now = new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 16);
  const b = makeBox({ items: { items: [{ id: ID, source: 'mail', time: now, from: 'x', title: 't', summary: 's', action: 'a', status: '未決', link: 'L',
    session: { id: AIZA, claude_session_id: CSID } }], runs: [] } });
  const dir = path.join(b.home, '.aiza', AIZA); fs.mkdirSync(path.join(dir, 'outbox'), { recursive: true });
  fs.writeFileSync(path.join(dir, 'meta.json'), '{}'); fs.writeFileSync(path.join(dir, 'events.jsonl'), '');
  const claude = spawn(process.execPath, ['-e', 'process.on("SIGINT",()=>process.exit(0));setInterval(()=>{},1e3)', 'claude', '--resume', CSID], { stdio: 'ignore' });
  const env = { CLAUDE_CODE_SESSION_ID: CSID, CLAUDE_PID: String(claude.pid), AIZA_OUTBOX: path.join(dir, 'outbox'),
    ...(wait == null ? {} : { DIGEST_END_WAIT_MS: String(wait) }), DIGEST_END_POLL_MS: '100' };
  const node = (args, o = {}) => { const r = b.node(...[args[0], args.slice(1), { env, ...o }]); assert.equal(r.status, 0, r.stderr); return r; };
  const se = (...a) => node(['session-end.mjs', ...a]);
  const hook = () => { const r = b.run(process.execPath, [path.join(b.code, 'session-end.mjs'), 'hook'], { env, input: JSON.stringify({ session_id: CSID }) }); assert.equal(r.status, 0, r.stderr); };
  const setItem = o => { const p = path.join(b.code, 'items.json'), d = JSON.parse(fs.readFileSync(p, 'utf8')); Object.assign(d.items[0], o); fs.writeFileSync(p, JSON.stringify(d)); };
  const userSent = () => fs.appendFileSync(path.join(dir, 'events.jsonl'), JSON.stringify({ seq: 1, ts: Date.now() / 1000, type: 'user_message', text: 'x' }) + '\n');
  const asked = async (ms, mark = 'stop-later') => { const end = Date.now() + ms; while (Date.now() < end) { if (fs.existsSync(path.join(dir, mark))) return true; await sleep(100); } return false; };
  // a wait's session is stopped but keeps its place and its conversation (2026-12-19): neither of the marks that put it away
  const notArchived = () => { for (const f of ['stop-later', 'archive-on-exit']) assert.ok(!fs.existsSync(path.join(dir, f)), f); assert.equal(b.items().items[0].session.archived, undefined); };
  const log = () => { try { return fs.readFileSync(path.join(b.code, 'session-end.log'), 'utf8'); } catch { return ''; } };
  t.after(() => { try { claude.kill('SIGKILL'); } catch {} b.cleanup(); });
  return { b, dir, se, hook, setItem, userSent, asked, notArchived, log, claude };
}

test('session-end: 既決 stops at the end of the reply and is put away', async t => {
  const s = setup(t, 60e3);
  s.setItem({ status: '既決' }); assert.match(s.se('request', ID, 'done').stdout, /返答を終えたあと停止/);
  s.hook();
  assert.ok(await s.asked(6000), 'AI座 asked to stop it');
  assert.ok(alive(s.claude.pid), 'not killed from inside the box');
  assert.ok(fs.existsSync(path.join(s.dir, 'archive-on-exit')));
  assert.ok(s.b.items().items[0].session.archived); assert.equal(s.b.items().items[0].session.deleted, undefined);   // archived (a time), no deleted (2026-12-04)
});

test('session-end: a wait stops at the end of the reply, like 既決 (no 5 minutes)', async t => {
  const s = setup(t, null);
  s.setItem({ wait: { cond: 'c', task: 't', set: 'x' } }); assert.match(s.se('request', ID, 'wait').stdout, /「待ち」に移り、静かになってから停止/);
  s.hook();
  assert.ok(await s.asked(6000, 'stop-later-only'), 'asked at once');
  s.notArchived();
});

test('session-end: with WAIT_MS given, a wait stops only after it', async t => {
  const s = setup(t, 1500);
  s.setItem({ wait: { cond: 'c', task: 't', set: 'x' } }); s.se('request', ID, 'wait');
  s.hook();
  await sleep(1000); assert.ok(!fs.existsSync(path.join(s.dir, 'stop-later-only')), 'not asked during the wait');
  s.hook();                                     // a later reply's end does not count again
  assert.ok(await s.asked(6000, 'stop-later-only'), 'asked after the wait');
  s.notArchived();
});

test('session-end: the user sending during the wait keeps it running', async t => {
  const s = setup(t, 1500);
  s.setItem({ wait: { cond: 'c', task: 't', set: 'x' } }); s.se('request', ID, 'wait'); s.hook();
  await sleep(300); s.userSent();
  assert.equal(await s.asked(4500, 'stop-later-only'), false, 'not asked');
  s.notArchived();
  assert.match(s.log(), /利用者が送ったので止めない/);
  assert.equal(fs.readdirSync(path.join(s.b.code, 'end-requests')).length, 0);
  assert.equal(s.b.items().items[0].session.archived, undefined);
});

test('session-end: 既決 during the wait stops it at once', async t => {
  const s = setup(t, 60e3);
  s.setItem({ wait: { cond: 'c', task: 't', set: 'x' } }); s.se('request', ID, 'wait'); s.hook();
  await sleep(300); s.setItem({ status: '既決' });
  assert.ok(await s.asked(5000), 'asked long before the wait');
  assert.match(s.log(), /既決になったので、すぐ止める/);
});

test('session-end: a new wait counts again from its own reply end', async t => {
  const s = setup(t, 1500);
  s.setItem({ wait: { cond: 'c', task: 't', set: 'x' } }); s.se('request', ID, 'wait'); s.hook();
  await sleep(1000); s.se('request', ID, 'wait'); s.hook();
  await sleep(1000); assert.ok(!fs.existsSync(path.join(s.dir, 'stop-later-only')), 'the first count was dropped');
  assert.ok(await s.asked(6000, 'stop-later-only'));
});
