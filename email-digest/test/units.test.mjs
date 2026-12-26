// 単位と判断(2026-12-04 利用者): units.mjs が取り込みを単位にし(決まった欄・定形ルールの当たり・待ちの候補を付ける)、
// apply.mjs が Claude の判断(decide.json)から項目・対応不要のまとめ・既読/アーカイブ・待ちの成立を作る。
import test from 'node:test'; import assert from 'node:assert/strict';
import fs from 'fs'; import path from 'path';
import { makeBox, PRIVATE } from './helpers.mjs';

const mail = (thread, subject, from, extra = {}) => ({ id: 'x' + thread.slice(-4), threadId: thread, date: 'Wed, 05 Nov 2026 09:00:00 +0900', from, subject, snippet: '本文の頭 ' + subject, labelIds: ['INBOX', 'UNREAD'], ...extra });
const jsonl = rows => rows.map(r => JSON.stringify(r)).join('\n') + '\n';
const T = { a: '18a00000000000a1', b: '18a00000000000b2', p: '18a00000000000c3', o: '18a00000000000d4', u: '18a00000000000e5', k: '18a00000000000f6' };

function box() {
  const b = makeBox({ drop: PRIVATE, publicOnly: true, items: { items: [
    { id: 'mail:' + T.k, source: 'mail', time: '2026-11-01T09:00', from: '前から', title: '残していた', summary: '', action: '', status: '未読', link: '' },
    { id: 'mail:18a0000000000099', source: 'mail', time: '2026-11-01T09:00', from: '業者', title: '部品の注文', summary: '', action: '', status: '既読', link: '',
      wait: { cond: 'ACME から出荷の知らせ', task: '受け取りを確かめる', set: '2026-11-01T09:00' } },
  ], runs: [] } });
  const IN = path.join(b.code, 'in'); fs.mkdirSync(IN);
  fs.writeFileSync(path.join(IN, 'q-mail.jsonl'), jsonl([mail(T.a, '会議の日程', '"佐藤" <sato@example.com>'), mail(T.b, 'ACME 出荷のお知らせ', 'ACME <ship@acme.example>'),
    mail(T.u, '判断されないもの', 'x@example.com'), mail('18a00000000000ff', '下書き', 'me@example.com', { labelIds: ['DRAFT'] })]));
  fs.writeFileSync(path.join(IN, 'inbox-promotions.jsonl'), jsonl([mail(T.p, 'セール', 'shop@example.com', { labelIds: ['INBOX', 'UNREAD', 'CATEGORY_PROMOTIONS'] })]));
  fs.writeFileSync(path.join(IN, 'inbox-updates.jsonl'), jsonl([mail(T.o, '古い通知', 'noreply@example.com'), mail(T.k, '残していた', '前から')]));
  fs.writeFileSync(path.join(b.code, 'local', 'RULES.md'), '# 定形ルール\n\n## R1. 出荷の知らせ → 記録 {#r1}\n<!-- match: {"source":"mail","from":"acme\\\\.example","subject":"出荷"} -->\n- **処理**: notes に1行\n');
  return { b, IN };
}
const units = IN => JSON.parse(fs.readFileSync(path.join(IN, 'units.json'), 'utf8'));

test('units: mail threads, the inbox kinds, the rule and the wait candidates; the fixed fields stay out of what Claude reads', () => {
  const { b, IN } = box();
  try {
    // a display name made to look like the rule's sender does not match it (G3)
    fs.appendFileSync(path.join(IN, 'q-mail.jsonl'), jsonl([mail('18a0000000000007', '偽の出荷のお知らせ', '"ship@acme.example" <x@evil.example>')]));
    const r = b.node('units.mjs', [IN, '--inbox']);
    assert.equal(r.status, 0, r.stderr);
    const { units: us0, waits } = units(IN);
    const fake = us0.find(u => u.title === '偽の出荷のお知らせ'); assert.equal(fake.rule, undefined);
    const us = us0.filter(u => u !== fake);
    const by = Object.fromEntries(us.map(u => [u.title, u]));
    assert.deepEqual(Object.keys(by).sort(), ['ACME 出荷のお知らせ', 'セール', '会議の日程', '判断されないもの', '古い通知']);   // no draft, no thread already an item
    assert.equal(by['会議の日程'].from, '佐藤'); assert.equal(by['会議の日程'].thread, T.a); assert.match(by['会議の日程'].text, /本文の頭/);
    assert.equal(by['セール'].promo, true); assert.equal('text' in by['セール'], false); assert.equal(by['セール'].cat, 'promotions'); assert.equal(by['セール'].old, true);
    assert.equal(by['古い通知'].cat, 'updates');
    assert.equal('text' in by['古い通知'], false);               // only in the inbox list (not through the gate): no snippet (G2)
    assert.equal(by['ACME 出荷のお知らせ'].rule, 'R1');
    assert.deepEqual(by['ACME 出荷のお知らせ'].waits, [1]); assert.equal(waits[0].cond, 'ACME から出荷の知らせ');
    assert.equal(by['会議の日程'].rule, undefined); assert.equal(by['会議の日程'].waits, undefined);
    for (const u of us) assert.equal('id' in u || 'link' in u, false, u.u);
    assert.match(r.stdout, /units: 6\(m 6\)、定形の当たり 1、待ちの候補 [12]/);
  } finally { b.cleanup(); }
});

test('apply: items with their fields from the units, the summary line, read and archive, a wait fired, the undecided kept as unread', () => {
  const { b, IN } = box();
  try {
    assert.equal(b.node('units.mjs', [IN, '--inbox']).status, 0);
    const u = Object.fromEntries(units(IN).units.map(x => [x.title, x.u]));
    fs.writeFileSync(path.join(IN, 'decide.json'), JSON.stringify([
      { u: u['会議の日程'], item: { status: '未決', summary: '日程の相談', action: '候補を返す', due: '2026-11-10' } },
      { u: u['ACME 出荷のお知らせ'], skip: '出荷の知らせ', fire: [1], why: '出荷の知らせが来た' },
      { note: 'メモです' },
    ]));
    const r = b.node('apply.mjs', [IN], { env: { Q: IN } });
    assert.equal(r.status, 0, r.stderr);
    const items = b.items().items, get = id => items.find(i => i.id === id);
    const a = get('mail:' + T.a);
    assert.equal(a.status, '未決'); assert.equal(a.title, '会議の日程'); assert.equal(a.from, '佐藤'); assert.equal(a.time, '2026-11-05T09:00');
    assert.match(a.link, /FAKE18a00000000000a1/); assert.equal(a.due, '2026-11-10');
    const na = get('misc:noaction');
    assert.equal(na.summary, `11/05 09:00 [メール] [ACME](mail:${T.b}): 出荷の知らせ`);
    assert.ok(na.refs.includes('mail:' + T.b) && na.refs.includes('mail:' + T.o));
    assert.equal(get('mail:' + T.u).status, '未読');                     // not decided: kept as unread, counted
    assert.match(get('mail:' + T.u).summary, /判断しなかった/);
    assert.equal(get('mail:18a0000000000099').wait.fired ? true : false, true);
    assert.match(get('mail:18a0000000000099').wait.why, /出荷の知らせが来た/);
    const calls = b.calls().filter(c => c[0] === 'gmail.py' && (c[1] === 'read' || c[1] === 'archive'));
    assert.deepEqual(calls.map(c => c.slice(1)), [['read', T.o], ['archive', T.p]]);
    assert.deepEqual(JSON.parse(fs.readFileSync(path.join(IN, '.handled.json'), 'utf8')), { threads: [T.p] });   // cover.mjs counts it as handled
    assert.match(r.stdout, /apply: 項目 2、対応不要の行 1、受信トレイ: 既読 1・アーカイブ 1・残した 0、判定なし 1、メモです、待ちの成立 1/);
  } finally { b.cleanup(); }
});

test('apply: a rule done gets [定形済], a promotion kept stays in the inbox as an item, no decide.json makes every new one unread', () => {
  const { b, IN } = box();
  try {
    assert.equal(b.node('units.mjs', [IN, '--inbox']).status, 0);
    const u = Object.fromEntries(units(IN).units.map(x => [x.title, x.u]));
    fs.writeFileSync(path.join(IN, 'decide.json'), JSON.stringify([
      { u: u['ACME 出荷のお知らせ'], item: { status: '未読', summary: '[定形] notes に記録した。出荷の知らせ' } },
      { u: u['セール'], item: { status: '未読', summary: 'プロモーションに分類されていた' } },
    ]));
    assert.equal(b.node('apply.mjs', [IN], { env: { Q: IN } }).status, 0);
    const items = b.items().items, get = id => items.find(i => i.id === id);
    assert.equal(get('mail:' + T.b).title, '[定形済] ACME 出荷のお知らせ');
    assert.equal(get('mail:' + T.p).status, '未読');
    assert.ok(!b.calls().some(c => c[1] === 'archive'));
    // again with no decisions at all: the new ones become unread items (none is lost)
    const { b: b2, IN: IN2 } = box();
    try {
      assert.equal(b2.node('units.mjs', [IN2]).status, 0);
      const r = b2.node('apply.mjs', [IN2, '--quick'], { env: { Q: IN2 } });
      assert.match(r.stderr, /decide\.json が無い/);
      assert.deepEqual(['mail:' + T.a, 'mail:' + T.b, 'mail:' + T.u].map(id => b2.items().items.find(i => i.id === id)?.status), ['未読', '未読', '未読']);
    } finally { b2.cleanup(); }
  } finally { b.cleanup(); }
});
