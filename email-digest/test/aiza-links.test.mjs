// 新着のページから AI座 への道(2026-12-05 不具合: 新着のページは 11/29 から別のオリジンなのに「AIを開く」が相対の /agents/#<id> で、
// 新しいタブで開くと新着のオリジンの 404。利用者):
// (1) ページが出す AI座 への href・location・fetch は、どれも AI座 のオリジンの付いた絶対の URL(相対の /agents が1つでもあれば落ちる)
// (2) オリジンが分からないときは黙って相対にせず、リンクを出さずに記録に1行。起きたときの行(配備の後の確かめが見る)
// (3) ログインが切れた fetch(302 → opaqueredirect・401)では「押すと入り直します」を1つだけ出し、勝手に読み直さない
import test from 'node:test'; import assert from 'node:assert/strict'; import fs from 'node:fs'; import path from 'node:path'; import http from 'node:http';
import vm from 'node:vm'; import { fileURLToPath } from 'node:url';
import { makeBox, startServer, PRIVATE } from './helpers.mjs';
const HERE = path.dirname(fileURLToPath(import.meta.url)), D = path.join(HERE, '..', 'digest');
const ORIGIN = 'https://aiza.example.org';
const item = (id, o = {}) => ({ id, source: 'mail', time: '2026-12-05T09:00', from: 'x', title: 't ' + id, summary: '', action: '', status: '未決', link: '', ...o });
const ITEMS = { items: [item('mail:18a00000000000a1', { session: { id: 'abcdef012345', created: '2026-12-05T00:00:00Z' } }), item('mail:18a00000000000a2')], runs: [] };

// the page's text: every way to AI座 (an attribute, or a string the scripts put a path in) must carry the origin
function relativeAgents(html) {
  const bad = [];
  for (const m of html.matchAll(/(?:href|src|action)="([^"]*\/agents[^"]*)"/g)) if (!m[1].startsWith(ORIGIN + '/')) bad.push(m[0]);
  for (const m of html.matchAll(/(.{0,40})(['"`])\/agents\//g)) if (!/(?:AZ|AZ_SAME|AIZA_ORIGIN[^)]*)\s*\+\s*$/.test(m[1]) && !/\/\/[^'"`]*$/.test(m[1])) bad.push(m[0].trim());
  return bad;
}

test('the page: every way to AI座 is an absolute URL of AI座\'s origin', async () => {
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: ITEMS, conf: { aizaOrigin: ORIGIN } });
  const s = await startServer(b);
  try {
    const p = await s.get('/email/');
    assert.equal(p.status, 200);
    assert.match(p.text, new RegExp(`href="${ORIGIN}/agents/#abcdef012345"`));     // 「AIを開く」
    assert.deepEqual(relativeAgents(p.text), []);
    assert.match(s.output(), new RegExp(`digest: aiza origin ${ORIGIN}`));         // what the deploy's check looks for
  } finally { await s.stop(); b.cleanup(); }
});

test('client.js and speak.js: no relative /agents (open, the API, the voices)', () => {
  for (const f of ['client.js', 'speak.js']) {
    const src = fs.readFileSync(path.join(D, f), 'utf8').split('\n').filter(l => !/^\s*\/\//.test(l)).join('\n');
    assert.deepEqual(relativeAgents(src), [], f);
  }
});

test('without an origin: no link to AI座 (not a relative one), a line in the log; the Host never picks the origin', async () => {
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: ITEMS });
  const s = await startServer(b);
  const get = host => new Promise((res, rej) => http.get({ host: '127.0.0.1', port: s.port, path: '/email/', headers: { ...s.headers, host } },
    r => { let t = ''; r.setEncoding('utf8'); r.on('data', c => t += c); r.on('end', () => res({ status: r.statusCode, text: t })); }).on('error', rej));
  try {
    for (let i = 0; i < 40 && !/digest: aiza origin/.test(s.output()); i++) await new Promise(r => setTimeout(r, 50));   // startServer waits for the first line only
    assert.match(s.output(), /digest: aiza origin MISSING/);
    for (const host of ['inbox.aiza.example.org', 'inbox.evil.example', '127.0.0.1']) {
      const p = await get(host);
      assert.equal(p.status, 200);
      assert.doesNotMatch(p.text, /href="[^"]*\/agents/, host);                  // no link rather than a relative one
      assert.doesNotMatch(p.text, /evil\.example/, host);
      assert.deepEqual(relativeAgents(p.text), [], host);
    }
    for (let i = 0; i < 40 && !/AI座 のオリジンが分からない/.test(s.output()); i++) await new Promise(r => setTimeout(r, 50));   // stderr comes a little later
    assert.match(s.output(), /AI座 のオリジンが分からない/);
  } finally { await s.stop(); b.cleanup(); }
});

test('fetches to AI座 (the API, the voices) only from AI座\'s own origin: no new way out from another origin', () => {
  const c = fs.readFileSync(path.join(D, 'client.js'), 'utf8'), sp = fs.readFileSync(path.join(D, 'speak.js'), 'utf8');
  assert.match(c, /const AZ_SAME = AIZA_ORIGIN && AIZA_ORIGIN === location\.origin \? AZ : '';/);
  assert.match(c, /if \(!AZ_SAME\) return Promise\.reject\(/);
  assert.match(c, /fetch\(AZ_SAME \+ '\/agents\/api'/);
  assert.equal((sp.match(/fetch\(AZ_SAME \+ '\/agents\/tts/g) || []).length, 2);
  assert.doesNotMatch(sp + c, /fetch\(AZ \+/);                                  // AZ (another origin) is for moving there only
});

test('login gone (302 → opaqueredirect, 401): one 「押すと入り直します」, no reload until it is tapped', async () => {
  const src = fs.readFileSync(path.join(D, 'client.js'), 'utf8');
  const block = src.slice(src.indexOf('let loginGone = null;'), src.indexOf('const SESSION = '));
  const toasts = [], fetched = [], asked = [];
  let reloads = 0, answer = { type: 'opaqueredirect', status: 0 };
  const window = { fetch: (u, o) => { fetched.push([u, o]); return Promise.resolve(answer); }, addEventListener: () => {} };
  window.parent = {};   // in AI座's frame
  const ctx = vm.createContext({
    window, URL, location: { origin: 'https://inbox.example.org', href: 'https://inbox.example.org/email/', reload: () => { reloads++; } }, Response: class { constructor(b, o) { this.status = o.status; this.ok = false; } },
    popStyle: () => {}, L: k => k, ask: (op, r) => { asked.push([op, r]); return Promise.resolve(); },
    aizaPops: { toast: (text, o) => { const el = { text, o, isConnected: true, click: null, addEventListener: (k, f) => { el.click = f; } }; toasts.push(el); return el; } },
  });
  vm.runInContext(block + '\n;globalThis.f = window.fetch;', ctx);
  let r = await ctx.f('/email/status', { method: 'POST' });
  assert.equal(r.status, 401);
  assert.equal(fetched[0][1].redirect, 'manual');                                  // the redirect is not followed
  answer = { type: 'basic', status: 401 };
  r = await ctx.f('/email/rows?status=x');
  await ctx.f('/email/quick-status');
  assert.equal(toasts.length, 1);                                                  // one note however many fail
  assert.equal(toasts[0].text, 'mail.login_gone_tap');
  assert.equal(reloads, 0);                                                        // nothing reloads by itself
  toasts[0].click();
  assert.equal(reloads, 1);
  answer = { type: 'basic', status: 200, ok: true };
  r = await ctx.f('https://elsewhere.example.org/x');
  assert.equal((fetched.at(-1)[1] || {}).redirect, undefined);                       // another origin: as it was
  // the deployment notes: an answer this page did not expect goes to AI座's desk through the parent -- kind, route, status only
  answer = { type: 'basic', status: 500, ok: false };
  await ctx.f('/email/status?id=mail:1', { method: 'POST' });
  await ctx.f('/email/status?id=mail:2', { method: 'POST' });                    // the same once
  assert.deepEqual(JSON.parse(JSON.stringify(asked)), [['desk_auto', { method: 'POST', path: '/email/status', status: 500, type: 'HTTP500' }]]);
  answer = { type: 'basic', status: 404, ok: false };
  await ctx.f('/email/row?id=x');
  assert.equal(asked.length, 1);                                                  // gone is expected
});
