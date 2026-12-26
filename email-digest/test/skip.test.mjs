// The regular check (2026-12-04, the user's decisions): a run with nothing new does not call claude and only moves the cursor;
// the request has the same bytes before its last block on every run (so the cache holds across runs); every run's usage
// (tokens, model) goes to usage.jsonl, and `usage.mjs week` totals it.
import test from 'node:test'; import assert from 'node:assert/strict';
import fs from 'fs'; import path from 'path';
import { makeBox, PRIVATE, oneMail } from './helpers.mjs';

const box = () => makeBox({ drop: PRIVATE, publicOnly: true, items: { items: [], runs: [] } });
const cursor = b => JSON.parse(fs.readFileSync(path.join(b.code, 'cursor.json'), 'utf8'));
const usage = b => fs.readFileSync(path.join(b.code, 'usage.jsonl'), 'utf8').split('\n').filter(Boolean).map(l => JSON.parse(l));
const check = (b, env = {}) => b.run('sh', [path.join(b.code, 'run-check.sh')], { env });

test('regular: nothing new — claude is not called, the cursor moves on, the run is counted as skipped', () => {
  const b = box();
  try {
    fs.writeFileSync(path.join(b.code, 'cursor.json'), '{"last": 1700000000, "held": {"at": 1700000500}}');
    const r = check(b);
    assert.equal(r.status, 0, r.stderr);
    assert.equal(b.calls().filter(c => c[0] === 'claude').length, 0);
    const c = cursor(b);
    assert.ok(c.last > 1700000000); assert.equal('held' in c, false);
    assert.match(fs.readFileSync(path.join(b.code, 'run.log'), 'utf8'), /end: 新着なし/);
    assert.deepEqual(usage(b).map(u => u.skipped), [true]);
    for (const f of ['.failed-sources', '.cursor-before']) assert.ok(!fs.existsSync(path.join(b.code, f)), f);
  } finally { b.cleanup(); }
});

test('regular: nothing new but a source failed — no claude, told, and the cursor stays (held)', () => {
  const b = box();
  try {
    fs.writeFileSync(path.join(b.code, 'cursor.json'), '{"last": 1700000000}');
    const g = path.join(b.home, 'gmail.py'), real = fs.readFileSync(g, 'utf8');
    fs.writeFileSync(g, '#!/usr/bin/env python3\nimport sys\nsys.exit(3) if sys.argv[1:2] == ["list"] else exec(open(__file__ + ".real").read())\n');
    fs.writeFileSync(g + '.real', real);
    const r = check(b);
    assert.equal(r.status, 0, r.stderr);
    assert.equal(b.calls().filter(c => c[0] === 'claude').length, 0);
    const log = fs.readFileSync(path.join(b.code, 'run.log'), 'utf8');
    assert.match(log, /notify 定期チェックで読めなかった読む先/);
    assert.equal(cursor(b).last, 1700000000); assert.ok(cursor(b).held);
  } finally { b.cleanup(); }
});

test('regular: two runs give the same fixed part; only the message with the run\'s values differs', () => {
  const b = box();
  try {
    const prompts = [];
    for (const [last, thread] of [[1700000000, '18a0000000000021'], [1700003600, '18a0000000000022']]) {
      fs.writeFileSync(path.join(b.code, 'cursor.json'), JSON.stringify({ last }));
      fs.writeFileSync(b.log, '');
      assert.equal(check(b, oneMail(b, thread)).status, 0);
      const cl = b.calls().find(c => c[0] === 'claude');
      prompts.push({ fixed: cl[cl.indexOf('--append-system-prompt-file') + 1], p: cl[cl.indexOf('-p') + 1] });
    }
    // the fixed part (the end of the system prompt) is the same bytes; only the message, the run's values, differs
    assert.ok(prompts[0].fixed.length > 1000);
    assert.equal(prompts[0].fixed, prompts[1].fixed);
    assert.notEqual(prompts[0].p, prompts[1].p);
    assert.match(prompts[1].p, /\n# この回の値\n置き場: .*\/in\nlast: 1700003600\nstart: \d+$/);
  } finally { b.cleanup(); }
});

test('regular: the usage of a run with claude is recorded from its json, and week totals it', () => {
  const b = box();
  try {
    fs.writeFileSync(path.join(b.code, 'cursor.json'), '{"last": 1700000000}');
    fs.writeFileSync(path.join(b.bin, 'claude'), `#!/bin/sh
echo '{"type":"result","is_error":false,"result":"新規の未決なし","num_turns":7,"total_cost_usd":0.25,"usage":{"input_tokens":12,"cache_read_input_tokens":30000,"cache_creation_input_tokens":4000,"output_tokens":900},"modelUsage":{"claude-sonnet-5-5":{}}}'
`);
    assert.equal(check(b, oneMail(b)).status, 0);
    const log = fs.readFileSync(path.join(b.code, 'run.log'), 'utf8');
    assert.match(log, /新規の未決なし/);
    assert.match(log, /使用量: opus 読み 12・キャッシュ読み 30000・キャッシュ書き 4000・出力 900 トークン/);
    const [u] = usage(b);
    assert.deepEqual({ ...u, ts: 0, sid: '' }, { ts: 0, sid: '', model: 'opus', in: 12, cache_read: 30000, cache_write: 4000, out: 900, usd: 0.25, turns: 7, error: false, models: ['claude-sonnet-5-5'] });
    fs.writeFileSync(path.join(b.code, 'cursor.json'), '{"last": 1700000000}');
    assert.equal(check(b).status, 0);                                  // nothing new: skipped
    const w = b.node('usage.mjs', ['week'], { env: { DATA: b.code } });
    assert.match(w.stdout, /の週: Claude 1 回\(新着なしで呼ばず 1 回\)、読み 12・キャッシュ読み 30000・キャッシュ書き 4000・出力 900 トークン、\$0\.25/);
    assert.ok(!fs.existsSync(path.join(b.code, '.claude-out.json')));
  } finally { b.cleanup(); }
});

test('usage.mjs empty: empty marks only count as nothing new', () => {
  const b = box();
  try {
    const d = path.join(b.root, 'in'); fs.mkdirSync(d);
    const empty = () => b.node('usage.mjs', ['empty', d]).status;
    assert.equal(empty(), 0);
    for (const [f, t] of [['a.json', '[]'], ['b.json', ' {}\n'], ['c.jsonl', ''], ['d.json', '\n']]) fs.writeFileSync(path.join(d, f), t);
    assert.equal(empty(), 0);
    fs.writeFileSync(path.join(d, 'e.json'), '[{"x":1}]');
    assert.equal(empty(), 1);
    assert.equal(b.node('usage.mjs', ['empty', path.join(b.root, 'none')]).status, 1);   // a missing folder is not "nothing new"
  } finally { b.cleanup(); }
});
