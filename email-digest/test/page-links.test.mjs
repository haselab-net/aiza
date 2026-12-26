// The digest's page shows values made from mail: a link may only be http(s), mailto or the page's own,
// whatever a browser would strip before reading the scheme (the audit before publishing, 2026-11-29).
import test from 'node:test'; import assert from 'node:assert/strict';
import { makeBox, startServer, PRIVATE } from './helpers.mjs';

test('page: links from mail cannot be javascript:, and values in attributes are escaped', async () => {
  const bad = ['java\tscript:alert(1)', '\u0001javascript:alert(2)', ' JavaScript:alert(3)', 'data:text/html,x'];
  const items = bad.map((link, n) => ({ id: `mail:bad${n}`, source: 'mail', time: '2026-11-01T09:00', from: 'x', title: `t${n}`,
    summary: 's', action: 'a', status: '未決', link }));
  items.push({ id: 'mail:ok', source: 'mail', time: '2026-11-01T09:00', from: 'x', title: 'ok', summary: 's', action: 'a', status: '未決',
    link: 'https://mail.google.com/mail/u/#inbox/1' });
  items.push({ id: 'mail:src', source: 'mail" onmouseover="alert(4)', time: '2026-11-01T09:00', from: 'x', title: 'src', summary: 's', action: 'a', status: '未決' });
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items, runs: [] } });
  const s = await startServer(b);
  try {
    const p = await s.get('/email/');
    assert.equal(p.status, 200);
    assert.doesNotMatch(p.text, /href="[^"]*script:/i);
    assert.doesNotMatch(p.text, /href="data:/i);
    assert.match(p.text, /href="https:\/\/mail\.google\.com\/mail\/u\/#inbox\/1"/);
    assert.doesNotMatch(p.text, /" onmouseover="/);
  } finally { await s.stop(); b.cleanup(); }
});
