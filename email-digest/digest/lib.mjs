// digest の小道具が共有する関数
// メールの threadId: id が mail:<16進> ならそれ、そうでなければリンクのトークンから復元
const RED = 'BCDFGHJKLMNPQRSTVWXZbcdfghjklmnpqrstvwxz', FULL = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
export function threadOf(i) {
  // threadId: Gmail が別スレッドに分けた同じ話を add.mjs が前の項目にまとめたとき、いちばん新しいスレッド(前のスレッドは refs)
  if (/^[0-9a-f]{16}$/.test(i.threadId || '')) return i.threadId;
  const m = /^mail:([0-9a-f]{16})$/.exec(i.id); if (m) return m[1];
  const t = /#all\/([B-Zb-z]{20,})/.exec(i.link || ''); if (!t) return null;
  let n = 0n; for (const c of t[1]) n = n * 40n + BigInt(RED.indexOf(c));
  let s = ''; while (n) { s = FULL[Number(n % 64n)] + s; n /= 64n; }
  const f = /^f:(\d+)$/.exec(Buffer.from(s, 'base64').toString()); return f ? BigInt(f[1]).toString(16) : null;
}

import fs from 'fs'; import { createHash } from 'crypto'; import { spawnSync } from 'child_process'; import { DATA, conf } from './conf.mjs';
const DB = `${DATA}/items.json`;
// 読んだときの項目(id → 中身の印)を覚えておき、saveItems は「読んだ後にこのプロセスが変えた項目」だけを書き、ほかの項目は
// 今のファイルのものを残す(2026-12-04: done-sync などが前に読んだ items.json を後から書き戻し、その間に付いた印を消していた)
const BASES = new WeakMap();
const mark = i => createHash('sha1').update(JSON.stringify(i)).digest('hex');
export const loadItems = () => {
  let d; try { d = JSON.parse(fs.readFileSync(DB, 'utf8')); } catch { d = { items: [], runs: [] }; }
  if (!Array.isArray(d.items)) d.items = [];
  BASES.set(d, Object.fromEntries(d.items.filter(i => i && i.id).map(i => [i.id, mark(i)])));
  // 前の「既読」は未決として読む(印を取った後に変えるので、次に書く人がそのまま未決で書く)
  for (const i of d.items) if (i && i.status === '既読') i.status = '未決';
  return d;
};
// 項目の状態は 未読・未決・既決 の3つ(待ちの欄は「待ちがあって成り立っていない未決・未読」)。既読は 2026-12-05 になくした
// (利用者): 前の記録・古いタブ・古い道具から既読が来たら未決として受ける
export const STATUSES = ['未決', '未読', '既決'];
export const normStatus = s => s === '既読' ? '未決' : s;
// d(書くもの)を disk(今のファイル)と合わせる。base: 読んだときの項目の印(無ければ項目ごとの合わせはせずセッションだけ残す)
export function mergeItems3(d, disk, base) {
  if (!disk || !Array.isArray(disk.items)) return d;
  if (base) {
    const now = new Map(disk.items.filter(i => i && i.id).map(i => [i.id, i])), mine = new Set(d.items.map(i => i.id));
    d.items = d.items.map(i => (base[i.id] && base[i.id] === mark(i) && now.has(i.id)) ? now.get(i.id) : i);   // 変えていない項目は今のもの
    for (const i of disk.items) if (i && i.id && !mine.has(i.id) && !(i.id in base)) d.items.push(i);          // その間にほかが足した項目
  }
  keepSessions(d, disk);
  return d;
}
// 項目の出来事の記録(the deployment notes、2026-11-29 利用者の決定): 書く前の items.json と比べ、項目の作成・状態の変更・
// 待ちを付けた/成立(返信・日時・条件)/外した・セッションが付いた(ページ・自動)を DATA/events.jsonl に1行ずつ足す。
// 時刻と種類と誰が(page = 本人のページ・ai = 項目のセッションの AI・auto = 自動)だけ。項目は id のハッシュで、題・差出人・出どころ・中身は書かない。
// by は書く側が渡す。fired は成立の理由の種類(reply・time・cond)。記録に失敗しても保存は止めない。
// aiza 側の研究の記録(research.jsonl)は Email の箱のセッションについて ts と kind だけ: 箱は本人だけの段なので、中身の移りはここ(箱の中)に
// 残し、細かさを aiza 側と揃えない(B#39、2026-12-05。the deployment notes)
const EVENTS = `${DATA}/events.jsonl`;
const itemKey = id => createHash('sha256').update(String(id)).digest('hex').slice(0, 12);
export function itemEvents(before, after, o = {}) {
  const by = ['page', 'ai', 'auto'].includes(o.by) ? o.by : 'auto', ts = Date.now() / 1000, out = [];
  const old = new Map(((before && before.items) || []).map(i => [i.id, i]));
  for (const i of (after && after.items) || []) {
    const p = old.get(i.id), item = itemKey(i.id), ev = (e, x = {}) => out.push({ ts, kind: 'digest', ev: e, by, item, ...x });
    if (!p) { ev('create', { status: i.status || null }); if (i.wait) ev('wait_set'); continue; }
    // why: なぜ自動で変えたか(待ちの欄へ、2026-12-05): waiting(待ちのある項目を既決にしようとした)・snooze(セッションが寝かせにした)・adopt(前からのもの)
    if ((p.status || null) !== (i.status || null)) ev('status', { from: p.status || null, to: i.status || null, ...(['waiting', 'snooze', 'adopt', 'read-gone'].includes(o.why) ? { why: o.why } : {}) });
    if (!p.wait && i.wait) ev('wait_set');
    else if (p.wait && !i.wait) ev('wait_removed');
    else if (p.wait && i.wait && !p.wait.fired && i.wait.fired) ev('wait_fired', { cause: ['reply', 'time', 'cond'].includes(o.fired) ? o.fired : null });
    else if (p.wait && i.wait && p.wait.set !== i.wait.set) ev('wait_set');
    const sid = x => (x && x.session && !gone(x.session) ? x.session.id : null);
    // 自動で付いたものは起こした理由(autostart.mjs の causeOf)も。種類だけ(B#38)
    const auto = i.autoStart && i.autoStart.id === sid(i), cause = auto && ['reply', 'wait', 'merge', 'new', 'asked'].includes(i.autoStart.why) ? i.autoStart.why : null;
    if (sid(i) && sid(i) !== sid(p)) ev('session', { how: auto ? 'auto' : by, ...(cause ? { cause } : {}) });
    if (i.mergedInto && !p.mergedInto) ev('merged', { into: itemKey(i.mergedInto) });     // 同じ件にまとめた(どちらも id のハッシュだけ)
  }
  return out;
}
// items.json の錠(2026-12-04 不具合: 1つの項目にセッションが2つ。利用者)。
// カーネルの flock 1つ(DATA/.items.lock): 持ち主のプロセスが居なくなれば OS が外すので、古い錠を取り直す手順が無い(取り違えない)。
// gate.py も同じ錠で書く。
//   saveItems: 錠の下の子プロセス(items-write.mjs)が、ディスクの今の中身と合わせて書く。ほかのプロセスがその間に項目に付けた
//              セッションは消さない(keepSessions)。錠の中(withItemsLock)からは { locked: true } で直に書く
//   withItemsLock(fn): 錠を持つ小さな子(flock … cat)を立て、その間に fn。このプロセスが落ちれば子の標準入力が閉じて外れる
//   項目にセッションを付ける道(autostart・ページの「AIで対応・続きから」・同じ件にまとめる)は、錠の中で読み直し、
//   作る間は予約(DATA/.claims.json、claimItem)を置き、作った後に錠の中で付ける(attachSession)
export const LOCKF = `${DATA}/.items.lock`;
// 項目のセッションが片付け済み(AI座 でアーカイブされている)か(2026-12-04 利用者)。
// 欄の名は archived(時刻)。前の deleted も同じ意味で読む
export const gone = s => !!(s && (s.archived || s.deleted));
const CLAIMS = `${DATA}/.claims.json`;
const stampOf = s => !s ? '' : [s.created, s.resumed, s.at].filter(x => typeof x === 'string').sort().pop() || '';
// d(これから書くもの)に、disk(今のファイル)の項目のセッションを残す: d に無い・d の方が古いとき
export function keepSessions(d, disk) {
  const was = new Map(((disk && disk.items) || []).map(i => [i.id, i]));
  let kept = 0;
  for (const it of (d && d.items) || []) {
    const p = was.get(it.id); if (!p || !p.session || !p.session.id) continue;
    const s = it.session;
    if (!s || !s.id || (s.id !== p.session.id && stampOf(p.session) > stampOf(s))) {
      it.session = p.session; if (p.autoStart) it.autoStart = p.autoStart; kept++;
    } else if (s.id === p.session.id) {
      // 同じセッション: 片付けの印(deleted・archived)はどちらかにあれば残す
      for (const k of ['deleted', 'archived', 'resumed']) if (p.session[k] && !s[k]) s[k] = p.session[k];
    }
  }
  keepHeld(d, was);
  return kept;
}
// 機微の関門(gate.py)が付ける保留の印(held・heldWhy)は一方向: 読んだ後に関門が付けたものを、書く側が知らずに消さない
// (漏洩対策の指摘、2026-12-04)。外すのは gate.py release(本人の「AIに渡す」)だけで、それは関門自身が書く
function keepHeld(d, was) {
  for (const it of (d && d.items) || []) {
    const p = was.get(it.id);
    if (p && p.held && !it.held) { it.held = p.held; if (p.heldWhy && !it.heldWhy) it.heldWhy = p.heldWhy; }
  }
}
export async function withItemsLock(fn, waitSec = 120) {
  const { spawn } = await import('child_process');
  const h = spawn('flock', ['-w', String(waitSec), LOCKF, 'sh', '-c', 'echo locked; exec cat'], { stdio: ['pipe', 'pipe', 'ignore'] });
  const gone = new Promise(r => h.on('exit', r));
  await new Promise((ok, no) => { h.stdout.once('data', ok); h.once('exit', c => no(new Error(`items の錠が取れない(${c})`))); });
  try { return await fn(); } finally { h.stdin.end(); await gone; }
}
const readJson = (f, d) => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch { return d; } };
// 項目 id を予約する(錠の中で呼ぶ)。by: 'auto' | 'page'。fresh: セッションが無いときだけ(あれば { has })
export function claimItem(id, by, { ttl = 300, fresh = false, known = undefined } = {}) {
  const d = readJson(DB, { items: [] }), it = d.items.find(x => x.id === id);
  if (!it) return { gone: true };
  if (by === "page" && it.held) return { held: true };
  if (fresh && it.session && it.session.id && !gone(it.session)) return { has: it.session };
  if (known !== undefined && ((it.session && it.session.id) || '') !== (known || '')) return { has: it.session || null };
  const c = readJson(CLAIMS, {}), now = Date.now();
  for (const k of Object.keys(c)) if (!(c[k] && c[k].until > now)) delete c[k];
  if (c[id] && (by === 'page' || c[id].by !== by)) return { busy: c[id].by };
  c[id] = { by, until: now + ttl * 1000 };
  fs.writeFileSync(CLAIMS + '.tmp', JSON.stringify(c)); fs.renameSync(CLAIMS + '.tmp', CLAIMS);
  return { ok: true };
}
export function releaseClaim(id, by) {
  const c = readJson(CLAIMS, {});
  if (c[id] && (!by || c[id].by === by)) { delete c[id]; fs.writeFileSync(CLAIMS + '.tmp', JSON.stringify(c)); fs.renameSync(CLAIMS + '.tmp', CLAIMS); }
}
export const claimedBy = id => { const c = readJson(CLAIMS, {})[id]; return c && c.until > Date.now() ? c.by : null; };
export const saveItems = (d, o = {}) => {
  if (!o.locked) {
    // 錠の下の子プロセスが、今のファイルと合わせて書く(その間にほかで付いたセッションを消さない)
    const r = spawnSync('flock', ['-w', '60', LOCKF, process.execPath, new URL('./items-write.mjs', import.meta.url).pathname, JSON.stringify(o)],
      { input: JSON.stringify({ d, base: BASES.get(d) || null }), encoding: 'utf8', maxBuffer: 256 << 20, env: process.env });
    if (r.status !== 0) throw new Error(`items.json を書けない: ${(r.stderr || r.error || '').toString().trim().split('\n').pop()}`);
    return;
  }
  let before = null;
  try { before = JSON.parse(fs.readFileSync(DB, 'utf8')); } catch { /* 初めて */ }
  if (o.keep !== false) mergeItems3(d, before, o.base !== undefined ? o.base : BASES.get(d));
  fs.writeFileSync(DB + '.tmp', JSON.stringify(d, null, 1), o.mode ? { mode: o.mode } : undefined); fs.renameSync(DB + '.tmp', DB);
  try {
    const rows = itemEvents(before, d, o);
    if (rows.length) fs.appendFileSync(EVENTS, rows.map(r => JSON.stringify(r)).join('\n') + '\n', { mode: 0o600 });
  } catch { /* 記録は保存を止めない */ }
};
export const nowJst = () => new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 16);
// 項目の最新のメッセージが本人のものか(本人の返信だけではセッションを起こさない、2026-11-17 ユーザー)。
// 項目の fromMe(定期チェックの Claude・見張りが付ける)が先。無ければ from が設定の本人(名前・アカウント・nameRe 全体)そのものか
export function fromMe(it) {
  if (typeof it.fromMe === 'boolean') return it.fromMe;
  const f = String(it.from || '').trim().toLowerCase(); if (!f) return false;
  const me = [conf.me && conf.me.name, conf.account].filter(Boolean).map(s => String(s).toLowerCase());
  if (me.includes(f) || me.some(m => m.includes('@') && f.includes(m))) return true;
  try { return !!(conf.me && conf.me.nameRe) && new RegExp(`^(?:${conf.me.nameRe})$`, 'i').test(f); } catch { return false; }
}
// 内容で続きにできる前の項目(add.mjs の continues・item.mjs --open、2026-11-24 ユーザー)
export const CONT_DAYS = 30;
export const contTarget = (p, now = Date.now()) => !!p && !/^misc:/.test(p.id || '') && p.source !== 'misc' && !p.held && !p.mergedInto &&
  (p.status !== '既決' || (!!p.session && (p.time || '') >= new Date(now + 9 * 3600e3 - CONT_DAYS * 86400e3).toISOString().slice(0, 16)));
// 本人以外から返信が来た項目(2026-11-17 ユーザー)。本人がページで状態を変えると消える)
export function markReplied(it, at, from) {
  if (it.status === '既決') { it.reopened = nowJst(); delete it.synced; }
  it.status = '未読'; it.byUser = false; it.replied = { at: at || '', from: from || '' };
}
// 待ちが成立した項目をスマホに知らせる。aiza の notify 専用リスナー(docker0、172.17.0.1:23000+(uid-1000))に、
// セッションに依らない通知(タップでまとめページを開く)を頼む。届かなくても待ちの成立は済んでいるので、失敗は wait.log に残すだけ
// 送り先は設定の notifyUrl(local/config.json。無ければ uid から決まる aiza の notify 専用リスナー。conf.mjs)
export function notifyUrl() {
  if (!conf.notifyUrl) throw new Error('設定の notifyUrl が空');
  return conf.notifyUrl;
}
// aiza の上限(title 60字・message 300字、超えると 400)に合わせて切る。10分に12件を超えると 429
const cut = (t, n) => [...t].length > n ? [...t].slice(0, n - 1).join('') + '…' : t;
// 送るのは種類(kind)と押した先だけ(2026-12-05 利用者、R5 例外なし: 待ち成立の題にメールの件名が、本文に要約が入り、ロック画面に出ていた)。
// ロック画面の文は AI座 が種類から決める(backend の NOTIFY_KINDS)。中身は押した先のページで見る。題・本文はここの記録(run.log・wait.log)にだけ
// url: このページの道(/email/、項目があれば /email/#<id>)。押したときは AI座 がそれを自分のページの新着のタブで開く(backend の app_link)
export const NOTIFY_KINDS = ['wait', 'stopped', 'not_given', 'unread_source', 'denied', 'not_woken', 'other'];
async function post(kind, id) {
  const body = { kind: NOTIFY_KINDS.includes(kind) ? kind : 'other', url: conf.pageUrl.replace(/^https?:\/\/[^/]+/, '') + (id ? '#' + encodeURIComponent(id) : '') };
  let r; try { const res = await fetch(notifyUrl(), { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body), signal: AbortSignal.timeout(5000) }); r = `${res.status} ${(await res.text()).slice(0, 200)}`; }
  catch (e) { r = 'ERR ' + e.message; console.error('notify: ' + r); }
  return r;
}
export async function notify(it) {
  const r = await post('wait', it.id);
  fs.appendFileSync(`${DATA}/wait.log`, `${new Date().toISOString()} notify ${it.id} → ${r}\n`);
}
// 待ちが成立したのに、そのチャットを起こせなかった(何度か試した後の1回。autostart.mjs)。理由も記録に
export async function notifyNotWoken(it, why) {
  fs.appendFileSync(`${DATA}/wait.log`, `${new Date().toISOString()} not woken ${it.id}: ${why} → ${await post('not_woken', it.id)}\n`);
}
// 項目に依らない知らせ(チェックを止めたときなど)。結果は標準出力(run.log)に
// 台本の知らせ(題は台本の決まった文): 種類にして送り、題と本文はこの記録にだけ
const kindOfTitle = t => /を止めた/.test(t) ? 'stopped' : /渡していない/.test(t) ? 'not_given' : /読めなかった/.test(t) ? 'unread_source' : 'other';
export async function notifyText(title, message) { console.log(`notify ${title}: ${message || ''} → ${await post(kindOfTitle(title))}`); }
// 待ちに時限を付けて例外にする(固まった相手で止まらないように)
export const within = (p, ms, what) => Promise.race([p, new Promise((_, rej) => setTimeout(() => rej(new Error(`timeout: ${what}`)), ms))]);

// ---- 項目のセッションを起こす条件(autostart.mjs と、試し直しを呼ぶ wait.mjs の tick が同じ物を見る。2026-12-26) ----
// 版の印。client.js と同じもの(seen)
export const sig = it => { let h = 0; for (const c of `${it.summary || ''}|${it.action || ''}`) h = (h * 31 + c.charCodeAt(0)) | 0; return `${it.time || ''}|${(h >>> 0).toString(36)}`; };
// 再開できない(409)は、間をあけて RESUME_WAIT の数だけ試し直す(2026-12-26 報告: 1回の失敗で、起きないままだった)。
// 次に試す時刻は autoStart.next。時刻が来たら wait.mjs の tick(1分ごと。その項目だけ)か定期チェックが呼ぶ。だめなら本人に知らせる
export const RESUME_WAIT = [3, 15].map(m => m * 60e3);
// その間に挟まった 429・5xx・通信の失敗は、合わせてこの数まで(3分ごと。越えたら諦めて知らせる)
export const RESUME_MISS = 10;
const again = a => !!a.retry && !(a.next && Date.parse(a.next) > Date.now());
const retryable = a => !a || again(a);
export const newer = i => i.session && (i.time || '') > String(i.session.seen || '').split('|')[0];
const tried = i => i.autoStart && i.autoStart.sig === sig(i) && !again(i.autoStart);
export const pending = i => i.wait && !i.wait.fired;
const unsure = i => i.bump === 'match' && (i.source !== 'mail' || (i.bumpSource || 'mail') !== 'mail') && i.forMe === undefined;
export const replyWake = (i, sure) => i.session && newer(i) && !tried(i) && !fromMe(i) && i.forMe !== false && !(sure && unsure(i)) && i.status !== '既決';
// セッションの寝かせから付いた待ち(wait.from snooze、session-end.mjs)は、期限に AI座 がセッションを起こす(D1)ので、ここでは起こさない
export const waitWake = i => i.wait && i.wait.fired && !i.wait.told && i.wait.from !== 'snooze' && i.status !== '既決' && !(i.autoStart && i.autoStart.wait === i.wait.fired && !again(i.autoStart));
export const fresh = i => !i.session && i.status === '未決' && !i.byUser && !pending(i) && retryable(i.autoStart);
export const untold = i => (i.merged || []).filter(m => !m.told);
// まとめたことを伝えようとして起きなかったもの(autoStart.merge)も、返信・待ちと同じく、試し直す時までは送り直さない(2026-12-26 監査: 走るたびに送っていた)
export const mergeKey = i => untold(i).map(m => m.id).join(' ');
export const mergeWake = i => untold(i).length > 0 && i.status !== '既決' && !(i.autoStart && i.autoStart.merge === mergeKey(i) && !again(i.autoStart));
// どれかの理由で今起こすか。sure: 本人宛てか分からない返信は Claude の判断を待つ(autostart.mjs の --sure)
export const wakeDue = (i, sure) => !i.held && i.id !== 'misc:noaction' && !!(replyWake(i, sure) || waitWake(i) || mergeWake(i) || fresh(i));
// 試し直す時刻が来ていて、起こす理由がまだあるか(本人が開いた・待ちを外した項目には、next が残っていても無い)
export const retryDue = i => !!(i.autoStart && i.autoStart.retry && i.autoStart.next) && again(i.autoStart) && wakeDue(i, true);
