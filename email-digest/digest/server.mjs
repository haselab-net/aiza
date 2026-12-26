// 新着まとめビューア。Email の箱の中で動き、aiza 経由で本人だけが開ける
// URL: 設定の pageUrl(aiza の /email/ か /sandbox-box/mail/port9100/)
// 認証: nginx が付ける X-Aiza-User/-Exp/-Sig を ~/.aiza/viewer.key で検算(aiza の箱の画面と同じ方式)
import http from 'http'; import { spawn } from 'child_process'; import fs from 'fs'; import os from 'os'; import crypto from 'crypto';
import { threadOf, saveItems, loadItems, withItemsLock, claimItem, releaseClaim, gone, STATUSES, normStatus } from './lib.mjs'; import { mergeCands, mergeItems, canFrom } from './merge.mjs';
import { CODE, DATA, conf, get as confGet } from './conf.mjs';
// 拡張の読む先(ext.mjs。無ければメールだけ)
import { sources, sourceOfUrl, EXT } from './ext.mjs';
// 表示の言語(i18n.mjs)。ページ・/rows・/row の ?lang= で、要求ごとに組み立てる前に決める(組み立ては同期なので要求どうしで混ざらない)
import { pickLang, translator, valueTranslator, weekday, clientScript, langRedirect } from './i18n.mjs';
let LANG = 'ja', L = translator('ja'), Lv = valueTranslator(L);
// 右上の「設定」(使うもの・ログインの見直し)。aiza の /email/ で開くときは、その隣の /email/setup(aiza の準備の画面)。設定の setupUrl で変えられる
const SETUP_URL = conf.setupUrl || (/\/email\/$/.test(conf.pageUrl || '') ? '/email/setup' : '');
// 右上の「設定」は、初期設定が済んでいる人には出さない(2026-12-18、利用者。済んだ人は aiza の設定の「新着まとめ」の節から開く)。
// 済みの判定は setup.mjs の status().ready(今のファイルから決める、いまある状態)。読めない(公開デモなど setup.mjs の無い所)・
// 落ちたときは済んでいないものとして、今までどおり出す
let SETUP = null; try { SETUP = await import('./setup.mjs'); } catch {}
const setupReady = () => { try { return !!(SETUP && SETUP.status().ready); } catch { return false; } };
const PORT = Number(process.env.DIGEST_PORT || 9100), HOME = os.homedir(), ME = os.userInfo().username;
const DB = `${DATA}/items.json`;
// DIGEST_VIEWER_KEY: the key's path when it is not ~/.aiza/viewer.key (the public demo's room keeps it out of what the box sees)
const KEY = fs.readFileSync(process.env.DIGEST_VIEWER_KEY || `${HOME}/.aiza/viewer.key`, 'utf8').trim();
// DIGEST_NO_TOOLS=1: the page only, without the checking and syncing tools (the public demo's room has only the page's files)
const NO_TOOLS = process.env.DIGEST_NO_TOOLS === '1';
const tool = (...a) => NO_TOOLS ? { unref() {} } : spawn(...a);
const ST = STATUSES;   // 既読は 2026-12-05 になくした(来たら未決として受ける。lib.mjs normStatus)
// AI座 のオリジン(2026-12-05 不具合: 新着のページは 11/29 から別のオリジンなのに、「AIを開く」が相対の /agents/#<id> で、
// 新しいタブで開くと新着のオリジンの 404 になっていた)。AI座 への道はどれもこのオリジンの付いた絶対の URL にする。
// 決まり: 設定の aizaOrigin か、ホストの unit が渡す DIGEST_AIZA_ORIGIN(mailbox-box-run が箱に渡す)だけ。要求の Host からは作らない
// (漏洩対策の監査の前に外した: 行き先を要求の値で決めない)。無ければ空: AI座 への道を出さず(「AIを開く」のリンクを出さない)、
// 記録に1行残す。黙って相対にしない
const ORIGIN_RE = /^https:\/\/[a-z0-9.-]+(:\d+)?$/;
const AIZA_ORIGIN_SET = [conf.aizaOrigin, process.env.DIGEST_AIZA_ORIGIN].map(x => String(x || '')).find(x => ORIGIN_RE.test(x)) || '';
const AIZA_ORIGIN = AIZA_ORIGIN_SET;
let originSaid = false;
const aizaSessionUrl = sid => AIZA_ORIGIN ? `${AIZA_ORIGIN}/agents/#${sid}` : null;
const CLIENT0 = fs.readFileSync(`${CODE}/client.js`, 'utf8').replace(/\/\*DIGEST_SESSION\*\/\{[^}]*\}/, JSON.stringify(conf.session));
const clientFor = origin => CLIENT0.replace("/*DIGEST_AIZA_ORIGIN*/''", JSON.stringify(origin));
// 問い・知らせの枠(pops.js。AI座 の static/pops.js と同じファイル、aiza-model#ui-ops U8、2026-12-05)
const POPS = fs.readFileSync(`${CODE}/pops.js`, 'utf8');
const BUSY = fs.readFileSync(`${CODE}/busy.js`, 'utf8');
const BUSY_CSS = fs.readFileSync(`${CODE}/busy.css`, 'utf8');
// shadcn/ui の形(AI座 の static/tw.css から tools/tailwind-build-digest が作る。2026-12-16、利用者)と、アイコンの表(static/icons.js と同じファイル)
const SHADCN_CSS = fs.readFileSync(`${CODE}/shadcn.css`, 'utf8');
const ICONS_JS = fs.readFileSync(`${CODE}/icons.js`, 'utf8');
// 読み上げ(2026-10-25)。種類名は芯のメールと拡張の label
const SPEAK = fs.readFileSync(`${CODE}/speak.js`, 'utf8').replace(/\/\*DIGEST_SAY_SRC\*\/\{[^}]*\}/, `{ ${[['mail', 'メール'], ...sources.map(s => [s.name, s.label])].map(([k, v]) => `${k}: ${JSON.stringify(v).replace(/^"|"$/g, "'")}`).join(', ')} }`);
// 見出し・ボタン・速報の文字(芯はメール。拡張の読む先を後ろに足す)
const LABELS = ['メール', ...sources.map(s => s.label)];
const quickExt = sources.filter(s => s.quick && s.quick.length);
const FAST = ['メール', ...quickExt.filter(s => s.quick.some(q => !q.slow)).map(s => s.label)].join('・');
const SLOW = quickExt.filter(s => s.quick.some(q => q.slow)).map(s => s.label).join('・');
function isOwner(req) {
  const u = req.headers['x-aiza-user'], exp = Number(req.headers['x-aiza-exp']), sig = String(req.headers['x-aiza-sig'] || '');
  if (u !== ME || !(exp > Date.now() / 1000)) return false;
  const want = crypto.createHmac('sha256', KEY).update(`${u}\n${exp}`).digest('hex');
  return sig.length === want.length && crypto.timingSafeEqual(Buffer.from(sig), Buffer.from(want));
}
const load = () => loadItems();
const save = d => saveItems(d, { by: 'page' });
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
// A link made from a mail's or a source's value: http(s), mailto or one of this page's own (relative);
// any other scheme (javascript:, data:, ...) becomes "#" (the audit, 2026-11-29)
// The scheme is read as a browser does: tabs, newlines and other C0 controls / spaces left out first
// ("java\tscript:", "\x01javascript:"; the audit's re-check, 2026-11-29).
const href = u => { const v = String(u ?? ''), t = v.replace(/[\x00-\x20\x7f]/g, ''); return /^[a-z][a-z0-9+.-]*:/i.test(t) && !/^(https?|mailto):/i.test(t) ? '#' : esc(v); };
// A button's action as data, not inline script (2026-11-28, the public demo: its pages allow no inline handlers):
// data-on='["fn", args...]'; one listener on the page calls window[fn](...args, the element).
const on = (...a) => `data-on="${esc(JSON.stringify(a))}"`;
// 項目のセッションが書いた下準備の一行(set-prep.mjs)。その後に項目が更新されていたら(time が新しい)薄く出す
const prepLine = i => !i.prep || !i.prep.text ? '' : (i.time || '') > (i.prep.at || '')
  ? `<div class="pp old">${L('mail.prepared_t_updated_since', { t: esc(i.prep.text) })}</div>`
  : `<div class="pp">${L('mail.prepared_t', { t: esc(i.prep.text) })}</div>`;
// スマホのブラウザだと Gmail はスマホ版(/mail/mu/mp/)へ転送し、パソコン版の #all/FMfcgz… を捨てて受信箱を出す。
// スマホ版はスレッド ID(16進)を #cv/all/<id> で受け付けるので(2026-10-09 ユーザーが実機で確認)、その URL も持たせておき、ページ側で切り替える。
function mobileAttr(i, link = i.link) {
  let url;
  try { url = new URL(link); } catch { return ''; }
  if (url.origin !== 'https://mail.google.com' || url.username || url.password || !url.pathname.startsWith('/mail/')) return '';
  const hex = /^[0-9a-f]{16}$/;
  if (i.threadId != null && (typeof i.threadId !== 'string' || !hex.test(i.threadId))) return '';
  const id = threadOf({ id: i.id, threadId: i.threadId, link: url.hash.slice(0, 96) });
  return hex.test(id) ? ` data-mobile="https://mail.google.com/mail/mu/mp/39/#cv/all/${id}"` : '';
}
// 「続きから」は aiza が作業フォルダ(digest)の会話一覧から探すので、別のフォルダ(cwd が ~/mailbox だった 10/9 以前など)で
// 始まった会話は見つからずにエラーになる(2026-10-11)。ページを出すときに、その会話ログを digest のフォルダへ写しておく
const PROJ = `${HOME}/.claude/projects`, DIGEST_PROJ = `${PROJ}/${`${HOME}/${conf.session.cwd}`.replace(/[^A-Za-z0-9]/g, '-')}`;
function adoptConversations(d) {
  for (const i of d.items) {
    const c = i.session && i.session.claude_session_id; if (!c || !/^[0-9a-f-]{36}$/.test(c) || fs.existsSync(`${DIGEST_PROJ}/${c}.jsonl`)) continue;
    try { const src = fs.readdirSync(PROJ).map(x => `${PROJ}/${x}/${c}.jsonl`).find(f => fs.existsSync(f));
      if (src) { fs.mkdirSync(DIGEST_PROJ, { recursive: true }); fs.copyFileSync(src, `${DIGEST_PROJ}/${c}.jsonl`); console.log('adopted', c, 'from', src); } } catch (e) { console.warn('adopt', c, e.message); }
  }
}
// 「今すぐチェック」の1段目の速報(要約前)。2段目が終わるまでだけ出す
// 動いている途中の状態(running/raw)でも、書いた quick-check.sh がもういない・20分を過ぎたものは止まった回として扱う
function quickState() {
  let q = {}; try { q = JSON.parse(fs.readFileSync(`${DATA}/quick.json`, 'utf8')); } catch { return q; }
  if ((q.state === 'running' || q.state === 'raw') && ((q.pid && !fs.existsSync(`/proc/${q.pid}`)) || !(Date.now() - Date.parse(q.at) < 20 * 60e3))) q.state = 'stopped';
  return q;
}
function quickRaw() {
  try { if (quickState().state !== 'raw') return '';
    const r = JSON.parse(fs.readFileSync(`${DATA}/quick/quick-raw.json`, 'utf8'));
    return `<h2>${L('mail.first_look')} <small>${L('mail.n_summarizing', { n: r.length })}${SLOW ? L('mail.x_follow', { x: SLOW }) : ''}</small></h2>` + (r.map(i => `<div class="it item-row item-outline item-sm flex-col items-stretch gap-2 ${esc(i.source)}"><div class="hd flex flex-wrap items-center gap-2 text-xs text-muted-foreground">${srcBadge(i.source)} <span class="tm">${esc((i.time || '').replace('T', ' '))}</span> <b>${esc(i.from)}</b></div><div class="tt item-title w-auto">${i.link ? `<a href="${href(i.link)}"${mobileAttr(i)} target="_blank">${esc(i.title)}</a>` : esc(i.title)}</div><div class="sm text-sm whitespace-pre-wrap">${linkify(i.text)}</div></div>`).join('') || `<p class="none">${L('mail.nothing_new')}</p>`);
  } catch { return ''; }
}
// 要約の中の長い URL を短いリンク(読む先の名前・「メール」やドメイン名)にする(2026-10-16 ユーザー依頼)
const linkLabel = u => sourceOfUrl(u)?.label || (/mail\.google\.com/.test(u) ? L('mail.source.mail') : (/^https?:\/\/([^/]+)/.exec(u) || [, L('mail.link')])[1].replace(/^www\./, ''));
const linkifyBare = t => esc(t).replace(/https?:\/\/[^\s<>"'）)]+/g, u => `<a href="${u}" target="_blank">${linkLabel(u)}↗</a>`)
  // 元の種類はアイコンで出す(2026-11-04 ユーザー依頼)。要約の行頭の [メール] や [<読む先の名前>] も同じ
  .replace(KINDMARK, (m, k) => srcMark(KIND[k], k));
const SRC_ICON = { mail: '📫', ...Object.fromEntries(sources.map(s => [s.name, s.icon || '🔗'])) };
// 読む先の印: 拡張が自分のロゴ(logo: 24x24 の path の d)を持てばその絵、ほかは絵文字を client.js が線の絵にする(data-label)。絵文字は文字としては残る
const SRC_LOGO = Object.fromEntries(sources.filter(s => /^[-0-9a-zA-Z .,]+$/.test(s.logo || '')).map(s => [s.name, s.logo]));
const srcMark = (s, title, cls = 'ic') => { const e = SRC_ICON[s] || '🔗', at = `class="${cls}"${title ? ` title="${esc(title)}"` : ''}`;
  return SRC_LOGO[s] ? `<span ${at}><svg viewBox="0 0 24 24" fill="currentColor" stroke="none" aria-hidden="true"><path d="${SRC_LOGO[s]}"/></svg><span class="ic-t">${e}</span></span>`
    : `<span ${at} data-label="${esc(e)}">${e}</span>`; };
const KIND = { メール: 'mail', ...Object.fromEntries(sources.map(s => [s.label, s.name])) };
const KINDMARK = new RegExp(`\\[(${Object.keys(KIND).map(k => k.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})\\]`, 'g');
// 要約の中の [表示](ref) を、その語をアンカーにしたリンクにする(2026-11-05 ユーザー依頼)。
// ref は mail:<threadId> か URL。空白区切りで複数書くと、2つ目からは語の後ろに ²³… の小さなリンクを付ける。info(項目の refInfo)があれば件名をツールチップに出す
const B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/', RED = 'BCDFGHJKLMNPQRSTVWXZbcdfghjklmnpqrstvwxz';
const threadToken = hex => { let n = 0n; for (const c of Buffer.from(`f:${BigInt('0x' + hex)}`).toString('base64').replace(/=+$/, '')) n = n * 64n + BigInt(B64.indexOf(c)); let o = ''; while (n) { o = RED[Number(n % 40n)] + o; n /= 40n; } return o; }; // gmail.py の thread_token と同じ
const refHref = r => { const m = /^mail:([0-9a-f]+)$/.exec(r); return m ? [`https://mail.google.com/mail/u/?authuser=${encodeURIComponent(conf.account)}#all/${threadToken(m[1])}`, `https://mail.google.com/mail/mu/mp/39/#cv/all/${m[1]}`] : [r, '']; };
const refA = (r, text, info) => { const [h, mob] = refHref(r), t = (info || {})[r] && info[r].label; return `<a href="${href(h)}"${mob ? ` data-mobile="${esc(mob)}"` : ''}${t ? ` title="${esc(t)}"` : ''} target="_blank">${text}</a>`; };
const SUP = '¹²³⁴⁵⁶⁷⁸⁹';
const REFMARK = /\[([^\]\n]+)\]\(((?:mail:[0-9a-f]+|https?:\/\/[^\s)]+)(?:\s+(?:mail:[0-9a-f]+|https?:\/\/[^\s)]+))*)\)/g;
const linkify = (t, info) => { t = String(t || ''); let out = '', at = 0;
  for (const m of t.matchAll(REFMARK)) { const rs = m[2].split(/\s+/);
    out += linkifyBare(t.slice(at, m.index)) + refA(rs[0], esc(m[1]), info) + rs.slice(1).map((r, k) => refA(r, `<sup>${SUP[k + 1] || k + 2}</sup>`, info)).join(''); at = m.index + m[0].length; }
  return out + linkifyBare(t.slice(at)); };
const refsInText = t => new Set([...String(t || '').matchAll(REFMARK)].flatMap(m => m[2].split(/\s+/)));
const srcBadge = s => SRC_ICON[s] ? srcMark(s, s, 'src ic text-base') : `<span class="src badge bg-secondary text-secondary-foreground">${esc(s)}</span>`;
// 締切(項目の due、"YYYY-MM-DD" か "YYYY-MM-DDTHH:MM"、JST)。未決・未読のときだけ、残り日数つきで出す(2026-10-17 ユーザー依頼)
function dueBadge(i) {
  if (!i.due || !/^(未決|未読)$/.test(i.status)) return '';
  const today = new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10), day = i.due.slice(0, 10);
  const days = Math.round((Date.parse(day) - Date.parse(today)) / 86400e3);
  const text = (T, lang) => T('mail.due_d_rest', { d: md(i.due, lang), rest: days < 0 ? T('mail.n_days_overdue', { n: -days }) : days === 0 ? T('今日') : days === 1 ? T('mail.tomorrow') : T('mail.n_days_left', { n: days }) });
  // 読み上げ(speak.js)は日本語の声で読むので、日本語の文も持たせる
  return ` <span class="due badge ${days <= 2 ? 'soon bg-destructive text-white dark:bg-destructive/60' : 'bg-secondary text-secondary-foreground'}" data-say="${esc(text(JA, 'ja'))}">${text(L, LANG)}</span>`;
}
// 待ち(wait.mjs。条件・日時のリマインダー、2026-10-23 ユーザー依頼): 成立前は状態の欄から外して「待ち」の欄に置き、成立したら未決の先頭に出す
const waiting = i => i.wait && !i.wait.fired && i.status !== '既決';
const firedNew = i => i.wait && i.wait.fired && !i.wait.told;
// id の無い壊れた項目(2026-12-01、add.mjs に入れ子の配列が渡って1件として入った)は出さない。押しても操作できないため
const hasId = i => !!i && typeof i.id === 'string' && i.id !== '';
const sorted = (d, s) => d.items.filter(i => hasId(i) && (s === '待ち' ? waiting(i) : i.status === s && !waiting(i)))
  // 対応不要のまとめは大事でないので、どの欄でも一番下(2026-10-30 ユーザー依頼)
  .sort((a, b) => (a.id === 'misc:noaction') - (b.id === 'misc:noaction') || firedNew(b) - firedNew(a) || (s === '待ち' ? (a.wait.at || '9').localeCompare(b.wait.at || '9') : (b.time || '').localeCompare(a.time || '')));
const JA = translator('ja');
const md = (t, lang = LANG) => { const w = weekday(lang, new Date(t.slice(0, 10) + 'T00:00:00Z').getUTCDay());
  return `${+t.slice(5, 7)}/${+t.slice(8, 10)}${lang === 'en' ? ` (${w})` : `(${w})`}${t.length > 10 ? ' ' + t.slice(11, 16) : ''}`; };
function waitBox(i) {
  if (!i.wait || i.status === '既決') return '';
  const w = i.wait, when = [w.at && md(w.at), w.cond && L('mail.when_x', { x: w.cond })].filter(Boolean).join(L('mail.or'));
  return w.fired ? (w.told ? '' : `<div class="wt fired rounded-lg border px-3 py-2 text-sm border-primary/40 bg-primary/10 text-foreground">${L('mail.met_d_why', { d: esc(md(w.fired)), why: linkify(w.why) })}<br>${L('mail.task_x', { x: esc(w.task) })}</div>`)
    : `<div class="wt rounded-lg border px-3 py-2 text-sm border-border bg-muted/50 text-muted-foreground">${L('mail.waiting_x', { x: esc(when) })}<br>${L('mail.then_x', { x: esc(w.task) })}</div>`;
}
// 保留の項目(held。関門が止めたもの、2026-11-25): items.json には印だけ。題・要約・差出人は DATA/.local-only/prep.json にあり、ここだけが読む
const prepOf = () => { try { return JSON.parse(fs.readFileSync(`${DATA}/.local-only/prep.json`, 'utf8')); } catch { return {}; } };
let PREP = {};
const heldLink = i => i.link || (/^mail:[0-9a-f]+$/.test(i.id) ? refHref(i.id)[0] : '');
const HELD_WHY = { 決まり: 'mail.held_why_rule', 確かめられない: 'mail.held_why_unsure' };
const heldRow = (i, s) => { const p = PREP[i.id] || {}, title = p.title || p.subject || p.conv || i.id, link = heldLink(i), why = HELD_WHY[i.heldWhy] || 'mail.held_why_llm';
  return `
<div class="it held item-row item-outline item-sm flex-col items-stretch gap-2 ${esc(i.source)}" data-id="${esc(i.id)}" data-time="${esc(i.time || '')}"><div class="hd flex flex-wrap items-center gap-2 text-xs text-muted-foreground">${srcBadge(i.source)} <span class="tm">${esc((i.time || '').replace('T', ' ').slice(0, 16))}</span> <b>${esc(p.from || '')}</b> <span class="hb badge badge-outline border-warn/50 text-warn">${L('mail.held_x', { x: L(why) })}</span>${p.due ? ` <span class="due">${esc(p.due)}</span>` : ''}</div>
<div class="tt item-title w-auto">${link ? `<a href="${href(link)}"${mobileAttr(i, link)}${i.heldKept ? '' : ' ' + on('heldOpened', i.id)} target="_blank">${esc(title)}</a>` : esc(title)}</div>${p.conv && p.title ? `<div class="hd flex flex-wrap items-center gap-2 text-xs text-muted-foreground">${esc(p.conv)}</div>` : ''}
${p.summary ? `<div class="sm text-sm whitespace-pre-wrap">${esc(p.summary)}</div>` : ''}${p.action ? `<div class="ac text-sm text-warn">${L('mail.action_x', { x: esc(p.action) })}</div>` : ''}${p.newer ? `<div class="nt text-sm text-link">${L('mail.held_newer_x', { x: esc(md(p.newer)) })}</div>` : ''}<div class="nt text-sm text-link">${L(i.heldKept ? 'mail.kept_from_claude' : 'mail.held_note')}</div>
${s === '既決' && i.syncLeft && !i.synced ? `<div class="nt text-sm text-link">${L('mail.held_sync_left_x', { x: esc(i.syncLeft.why || '') })}</div>` : ''}
<div class="bt item-footer flex-wrap justify-end">${s === '既決' && i.syncLeft && !i.synced ? `<button class="btn btn-outline btn-sm" ${on('heldAct', i.id, 'synced')}>${L('mail.held_synced_btn')}</button>` : ''}<button class="cl btn btn-default btn-sm" ${on('heldAct', i.id, 'release')}>${L('mail.give_to_claude')}</button>${ST.filter(x => x !== s).map(x => `<button class="${x === '既決' ? 'to-done btn btn-secondary' : 'btn btn-outline'} btn-sm" ${on('st', i.id, x)}>${L('mail.move_to_s', { s: Lv(x) })}</button>`).join('')}</div></div>`; };
// 関門がこの回の新着を Claude に渡さなかった(DATA/gate.json の withheld)。「決まりだけで進める」を出す
const gateState = () => { try { return JSON.parse(fs.readFileSync(`${DATA}/gate.json`, 'utf8')); } catch { return {}; } };
function gateBanner() {
  const g = gateState(); if (!g.withheld) return '';
  let since = ''; try { since = new Date((JSON.parse(fs.readFileSync(`${DATA}/cursor.json`, 'utf8')).last) * 1000 + 9 * 3600e3).toISOString().slice(0, 16); } catch {}
  return `<div class="wt fired rounded-lg border px-3 py-2 text-sm border-primary/40 bg-primary/10 text-foreground" id="gate">${L('mail.gate_withheld_x', { x: esc(since ? md(since) : '?') })} <button class="btn btn-outline btn-sm" ${on('gateBypass')}>${L('mail.go_on_rules_only')}</button></div>`;
}
// 前に確かめずに渡した物(2026-12-24): 関門の前の版が見せないまま AI に渡していて、後の確かめで機微と出た物。拡張の道具が DATA/.local-only/past-found.json に
// 読む先と ID だけを置き、本人が見終えた印は past-seen.json に(ここだけが書く)。ページの頭には入れず(ITEMS・/rows・/row・/counts にも)、
// 本人が欄を開いたときに /past で行だけを渡す。元の消去・既読・ラベルには触らない
const pastFile = n => { try { const j = JSON.parse(fs.readFileSync(`${DATA}/.local-only/${n}.json`, 'utf8')); return j && typeof j === 'object' && !Array.isArray(j) ? j : {}; } catch { return {}; } };
// 会話ごとに1行。その中に当たった発言のリンクを1つずつ(同じリンクは1つに)、確かな物から PAST_MAX まで。「見終えた」は出した分だけなので、残りは次に出る
const PAST_MAX = 20;
function pastRows() {
  const seen = pastFile('past-seen'), by = new Map();
  for (const [k, x] of Object.entries(pastFile('past-found'))) {
    if (!x || typeof x !== 'object' || seen[k] || !/^[0-9a-f]{20}$/.test(k)) continue;
    const id = String(x.id || ''), mail = x.source === 'mail';
    const ref = mail ? (/^[0-9a-f]+$/.test(id) ? `mail:${id}` : '') : /^https:\/\//.test(x.link || '') ? x.link : '';
    const conv = `${x.source} ${mail ? id : id.split(':')[0]}`, g = by.get(conv) || { source: String(x.source || ''), links: new Map() };
    const l = g.links.get(ref || k) || { ref, id, how: 9, keys: [], again: true, unchecked: true };
    l.keys.push(k); l.how = Math.min(l.how, Number(x.how) || 0); l.again &&= !!x.again; l.unchecked &&= !!x.unchecked;
    g.links.set(ref || k, l); by.set(conv, g);
  }
  return [...by.values()].map(g => { const all = [...g.links.values()].sort((a, b) => a.how - b.how); return { source: g.source, all, links: all.slice(0, PAST_MAX) }; });
}
const pastBox = () => pastRows().length ? `<details id="past" data-ontoggle="${esc(JSON.stringify(['pastOpen']))}"><summary class="flex items-center gap-2 border-b border-border pb-2 mt-6"><span class="chev ic" data-label="▶">▶</span><h2 class="text-base font-semibold">${L('mail.past_title')}</h2></summary><div class="past-rows"></div></details>` : '';
const pastLink = l => {
  const [h, mob] = l.ref ? refHref(l.ref) : ['', ''], src = l.ref && sourceOfUrl(l.ref), t = src && src.refTime ? src.refTime(l.ref) : '';
  const text = !src ? L('mail.mail_id', { id: l.id }) : linkLabel(l.ref) + ' ' + (src.refLabel ? src.refLabel(l.ref) : l.id.split(':').pop());
  return `<div class="tt item-title w-auto">${h ? `<a href="${href(h)}"${mob ? ` data-mobile="${esc(mob)}"` : ''} target="_blank" rel="noreferrer">${esc(text)}</a>` : esc(text)}${t ? ` <span class="tm text-xs text-muted-foreground">${esc(md(t))}</span>` : ''}${l.unchecked ? ` <span class="badge badge-outline">${L('mail.held_why_unsure')}</span>` : ''}</div>`; };
const pastHtml = () => { const rs = pastRows(); return `<p class="none">${L(rs.length ? 'mail.past_note' : 'mail.none')}</p>` + rs.map(g => `<div class="it held past item-row item-outline item-sm flex-col items-stretch gap-2"><div class="hd flex flex-wrap items-center gap-2 text-xs text-muted-foreground">${srcBadge(g.source)}${g.all.length > 1 ? ` <span>${L('mail.past_n', { n: g.all.length })}</span>` : ''}${g.all.every(l => l.again) ? ` <span class="badge badge-outline">${L('mail.past_again')}</span>` : ''}</div>
${g.links.map(pastLink).join('\n')}${g.all.length > g.links.length ? `<div class="nt text-sm text-link">${L('mail.past_more_n', { n: g.all.length - g.links.length })}</div>` : ''}
<div class="bt item-footer flex-wrap justify-end"><button class="btn btn-outline btn-sm" ${on('pastSeen', g.links.flatMap(l => l.keys))}>${L('mail.past_seen')}</button></div></div>`).join(''); };
const row = (i, s) => i.held ? heldRow(i, s) : `
<div class="it item-row item-outline item-sm flex-col items-stretch gap-2 ${esc(i.source)}"${i.id === 'misc:noaction' ? ' data-last="1"' : ''} data-id="${esc(i.id)}" data-time="${esc(i.time || '')}"><div class="hd flex flex-wrap items-center gap-2 text-xs text-muted-foreground">${srcBadge(i.source)} <span class="tm">${esc((i.time || '').replace('T', ' ').slice(0, 16))}</span> <b>${esc(i.from)}</b>${i.replied && i.status === '未読' ? ` <span class="rp badge badge-outline text-link" title="${L('mail.someone_else_replied_goes_away')}">${L('mail.reply')}</span>` : ''}${dueBadge(i)}</div>
<div class="tt item-title w-auto">${i.link ? `<a href="${href(i.link)}"${mobileAttr(i)} target="_blank">${esc(i.title)}</a>` : esc(i.title)}</div>
<div class="sm text-sm whitespace-pre-wrap">${linkify(i.summary, i.refInfo)}</div>${i.action ? `<div class="ac text-sm text-warn">${L('mail.action_x', { x: esc(i.action) })}</div>` : ''}${i.note ? `<div class="nt text-sm text-link">${L('mail.note_x', { x: esc(i.note) })}</div>` : ''}${prepLine(i)}${refList(i)}${waitBox(i)}${i.doneAsk && i.status === '既決' ? `<div class="wt rounded-lg border px-3 py-2 text-sm border-border bg-muted/50 text-muted-foreground">${L('mail.claude_decides_after_current_work')}</div>` : ''}${i.passedThread ? `<div class="nt text-sm text-link">${L('mail.passed_thread')}</div>` : ''}
<div class="bt item-footer flex-wrap justify-end">${i.session && !gone(i.session) && /^[0-9a-f]{12}$/.test(i.session.id || '')
  // AIを開く: href のあるリンク(右クリック・長押し・Ctrl+クリックで別のタブ・ウィンドウ。左クリックは今のとおり claude()。2026-12-04 利用者)
  ? (aizaSessionUrl(i.session.id) ? `<a class="cl btn btn-default btn-sm" role="button" href="${esc(aizaSessionUrl(i.session.id))}" ${on('claude', i.id)}>${L('mail.open_ai')}</a>` : `<button class="cl btn btn-default btn-sm" ${on('claude', i.id)}>${L('mail.open_ai')}</button>`)
  : `<button class="cl btn btn-default btn-sm" ${on('claude', i.id)}>${L(i.session ? 'mail.continue_ai' : 'mail.handle_ai')}</button>`}${waiting(i) ? `<button class="btn btn-outline btn-sm" ${on('unwait', i.id)}>${L('mail.stop_waiting')}</button>` : ''}${canFrom(i) ? `<button class="btn btn-outline btn-sm" ${on('mergeAsk', i.id)}>${L('mail.merge_same')}</button>` : ''}${i.passedThread ? `<button class="btn btn-outline btn-sm" ${on('heldAct', i.id, 'unpass')} title="${L('mail.passed_thread')}">${L('mail.unpass')}</button>` : ''}${ST.filter(x => x !== s).map(x => `<button class="${x === '既決' ? 'to-done btn btn-secondary' : 'btn btn-outline'} btn-sm" ${on('st', i.id, x)}>${L('mail.move_to_s', { s: Lv(x) })}</button>`).join('')}</div></div>`;
// まとめ項目の元のメッセージ(refs)を開閉できる一覧で出す(2026-11-05 ユーザー依頼)。
// 差出人・件名は refInfo(add.mjs と ref-info.py が付ける)。無いものは URL だけ。新しい順
function refList(i) {
  // 要約の中でリンクにしたものは除き、残り(要約に印の無いもの)だけ出す
  const inText = refsInText(i.summary), rest = (i.refs || []).filter(r => !inText.has(r));
  if (!rest.length) return '';
  const info = i.refInfo || {};
  // 読む先の拡張が URL から時刻を出せれば出す(refInfo に time が無いとき)
  const refTime = r => { const s = sourceOfUrl(r); return s && s.refTime ? s.refTime(r) : ''; };
  const rs = rest.map(r => ({ r, time: refTime(r), ...(info[r] || {}) })).sort((a, b) => (b.time || '').localeCompare(a.time || ''));
  const li = rs.map(x => {
    const mail = /^mail:/.test(x.r), url = x.url || (mail ? '' : x.r);
    const src = mail ? null : sourceOfUrl(x.r);
    const label = x.label || (mail ? L('mail.mail_id', { id: x.r.slice(5) }) : linkLabel(x.r) + ' ' + (src && src.refLabel ? src.refLabel(x.r) : x.r));
    const tm = x.time ? `<span class="tm">${esc(md(x.time))}</span> ` : '';
    return `<li>${srcMark(mail ? 'mail' : src ? src.name : '')} ${tm}${url ? `<a href="${href(url)}"${mail ? mobileAttr({id:x.r}, url) : ''} target="_blank">${esc(label)}</a>` : esc(label)}</li>`;
  }).join('');
  return `<details class="refs"><summary class="flex items-center gap-1"><span class="chev ic" data-label="▶">▶</span>${L(inText.size ? 'mail.original_messages_not_in_summary' : 'mail.original_messages_n', { n: rs.length })}</summary><ul>${li}</ul></details>`;
}
// 明暗とテーマの地の色・強調の色(2026-12-16): AI座 の設定(aiza-theme・aiza-base・aiza-accent)に合わせる。親の AI座 が postMessage で知らせる(別のオリジンなので localStorage は共有されない)。次に開くときのためにここにも覚える。色の組は shadcn.css(html.light・html[data-base|accent])
const THEME_SCRIPT = `<script>(function(){var h=document.documentElement,ok=/^[a-z]{0,16}$/,set=function(t,b,a){h.classList.toggle('light',t);if(b)h.dataset.base=b;else delete h.dataset.base;if(a)h.dataset.accent=a;else delete h.dataset.accent};try{var m=localStorage.getItem('aiza-digest-theme'),b=localStorage.getItem('aiza-digest-base')||'',a=localStorage.getItem('aiza-digest-accent')||'';set(m==='light'||m!=='dark'&&matchMedia('(prefers-color-scheme: light)').matches,ok.test(b)?b:'',ok.test(a)?a:'')}catch(e){}addEventListener('message',function(e){var d=e.data;if(e.source!==parent||!d||d.aizaInbox!==1||d.theme!=='light'&&d.theme!=='dark')return;var b=typeof d.base==='string'&&ok.test(d.base)?d.base:'',a=typeof d.accent==='string'&&ok.test(d.accent)?d.accent:'';set(d.theme==='light',b,a);try{localStorage.setItem('aiza-digest-theme',d.theme);localStorage.setItem('aiza-digest-base',b);localStorage.setItem('aiza-digest-accent',a)}catch(x){}})})()</script>`;
function page(d) {
  adoptConversations(d); PREP = prepOf();
  // 欄の並びは 未読・未決・待ち・既決(2026-11-04 ユーザー依頼。既読の欄は 2026-12-05 になくした)
  const groups = ['未読', '未決', '待ち', '既決'].map(s => {
    const its = sorted(d, s);
    // どの欄も開閉でき、開閉はブラウザに覚えておく(localStorage、2026-10-23 ユーザー依頼)。既定は既決だけ閉じる。
    // 既決は開いたら、ページ全体のスクロールが下まで来たところで古いものを読み足す(/rows、2026-10-18。枠の中のスクロールは 10-23 にやめた)
    const rows = s === '既決' ? '' : its.slice(0, 500).map(i => row(i, s)).join('') || `<p class="none">${L('mail.none')}</p>`;
    return `<details id="g-${s}" data-s="${s}"${s === '既決' ? '' : ' open'} data-ontoggle="${esc(JSON.stringify(['tog']))}"><summary class="flex items-center gap-2 border-b border-border pb-2 mt-6"><span class="chev ic" data-label="▶">▶</span><h2 class="text-base font-semibold">${Lv(s)}</h2><span class="n badge badge-outline">${its.length}</span></summary><div class="rows"${s === '既決' ? ' id="donebox"' : ''}>${rows}</div></details>`;
  }).join('');
  const last = d.runs.at(-1);
  return `<!doctype html><html lang="${LANG}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
${langRedirect(LANG)}<title>${L('mail.digest')}</title>${THEME_SCRIPT}<style>${SHADCN_CSS}</style><style>
body{font-family:var(--font-sans);margin:0 auto;max-width:760px;padding:12px 16px;background:var(--color-background);color:var(--color-foreground)}
a:not(.btn){color:var(--link);text-decoration:underline;text-underline-offset:4px}
h1{display:flex;align-items:baseline;gap:8px;font-size:1.25rem;font-weight:600}h1 .ttl{flex:1}h1 .setup{font-size:.8rem;font-weight:400;color:var(--link);text-decoration:none}
details>summary{cursor:pointer;list-style:none}details>summary::-webkit-details-marker{display:none}
details>summary .chev{transition:transform .15s;color:var(--color-muted-foreground)}details[open]>summary .chev{transform:rotate(90deg)}
.it{margin:8px 0}${sources.map(s => s.color ? `.${s.name} .src.badge{background:${s.color}}` : '').join('')}
.pp{font-size:.88em;color:var(--ok);margin-top:3px}.pp.old{opacity:.5}.none{color:var(--color-muted-foreground);font-size:.875rem;padding:8px 0}.run{white-space:pre-wrap}
.refs{font-size:.88em;margin-top:4px}.refs summary{color:var(--color-muted-foreground)}.refs ul{margin:4px 0;padding-left:1.2em;list-style:none}.refs li{margin:2px 0;padding-left:0}.refs .tm{color:var(--color-muted-foreground)}
.it.saying{border-color:var(--link);box-shadow:0 0 0 2px color-mix(in oklab,var(--link) 40%,transparent)}#sp{-webkit-touch-callout:none;user-select:none;-webkit-user-select:none;touch-action:manipulation}
${BUSY_CSS}
.saypop{position:fixed;z-index:9;display:flex;flex-direction:column;gap:8px;padding:12px;background:var(--color-popover);color:var(--color-popover-foreground);border:1px solid var(--color-border);border-radius:var(--radius-lg);box-shadow:var(--shadow-pop);font-size:.875rem;max-width:calc(100vw - 16px)}
.saypop label{display:flex;align-items:center;gap:8px}.saypop select{flex:1;min-width:0;max-width:16em;height:2.25rem;background:var(--color-background);color:var(--color-foreground);border:1px solid var(--color-input);border-radius:var(--radius-md);padding:0 8px}.saypop button{align-self:flex-end}.saypop .sl{font-weight:600}.saypop [hidden]{display:none}.saypop .sn{color:var(--color-muted-foreground);font-size:.8rem}.saypop .sn:empty{display:none}#spbar{position:sticky;top:0;z-index:1;background:var(--color-background);padding:4px 0}
.it.busy{opacity:.45;pointer-events:none}.it .mv{font-size:.85em;color:var(--warn);margin-top:4px}
#toast{position:fixed;left:50%;bottom:16px;transform:translateX(-50%);max-width:calc(100% - 32px);background:var(--color-popover);color:var(--color-popover-foreground);border:1px solid var(--color-border);border-radius:var(--radius-lg);padding:8px 14px;font-size:.875rem;box-shadow:var(--shadow-pop);display:none}
h3.sub{font-size:.8rem;font-weight:500;color:var(--color-muted-foreground);margin:14px 0 4px;padding-bottom:4px;border-bottom:1px solid var(--color-border);cursor:pointer;user-select:none}h3.sub::before{content:'▼ '}h3.sub.shut::before{content:'▶ '}.it.fold{display:none}
</style></head><body><h1><span class="ttl">${L('mail.digest_x', { x: LABELS.map(x => Lv(x)).join('・') })}</span>${SETUP_URL && !setupReady() ? `<a class="setup" href="${SETUP_URL}">${L('mail.settings')}</a>` : ''}</h1>
<div class="run flex flex-wrap items-center gap-2 text-xs text-muted-foreground my-2"><button id="qc" class="btn btn-outline btn-sm" ${on('quick')}>${L('mail.check_now_x', { x: [L('mail.source.mail'), ...sources.map(s => s.quickTag || s.label)].join('・') })}</button> <span id="qs"></span></div>
<div class="run flex flex-wrap items-center gap-2 text-xs text-muted-foreground my-2" id="spbar" style="display:none"><button id="sp" class="btn btn-outline btn-sm" title="${L('mail.long_press_speed_voice')}" ${on('sayAll')}>${L('mail.read_out_do_unread')}</button><button id="spn" class="btn btn-outline btn-sm" style="display:none" ${on('sayNext')}>${L('mail.next')}</button> <button id="sps" class="btn btn-outline btn-sm" style="display:none" ${on('sayStop')}>${L('mail.stop')}</button> <span id="spi"></span></div>
<div class="run flex flex-wrap items-center gap-2 text-xs text-muted-foreground my-2">${L('mail.last_check_x', { x: esc(last ? last.at.replace('T', ' ').slice(0, 16) + ' JST  ' + (last.note || '') : L('mail.not_yet')) })}</div>
${gateBanner()}${quickRaw()}${pastBox()}${groups}<div id="toast"></div><script>
${ICONS_JS}
${clientScript(LANG)}
${BUSY}
const ITEMS=${JSON.stringify(Object.fromEntries(d.items.filter(hasId).map(({ kw, mergedKeys, ...i }) => [i.id, i]))).replace(/</g, '\\u003c')};
${POPS}
${clientFor(AIZA_ORIGIN)}
${SPEAK}
// Gmail: rows can arrive after first paint (/row, /rows). Keep native link activation.
function gmailThread(a) {
  if (!a || !a.closest('.it')) return '';
  let u;
  try { u = new URL(a.href); } catch { return ''; }
  if (u.origin !== 'https://mail.google.com' || u.username || u.password || !u.pathname.startsWith('/mail/')) return '';
  const base = 'https://mail.google.com/mail/mu/mp/39/#cv/all/';
  const value = a.dataset.mobile || '';
  const id = value.slice(base.length);
  return value.startsWith(base) && /^[0-9a-f]{16}$/.test(id) ? base + id : '';
}
document.addEventListener('click', e => {
  if (!e.isTrusted || e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  const a = e.target.closest?.('a[data-mobile][href]');
  const mobile = gmailThread(a);
  if (!mobile) return;
  const ua = navigator.userAgent;
  if (!(navigator.userAgentData?.mobile || /Android|iPhone|iPad|iPod|Mobile/i.test(ua)
        || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1))) return;
  const original = a.getAttribute('href');
  a.href = mobile;
  setTimeout(() => { if (a.href === mobile) a.setAttribute('href', original); }, 0);
}, true);
// End Gmail links.
// /email/#<項目id> でその項目へ飛ぶ(aiza のやること一覧からのリンク、2026-11-07)。欄に無ければ(既決など)/row でもらって先頭に出す
async function gotoHash(){const id=decodeURIComponent(location.hash.slice(1));if(!id)return;let el=[...document.querySelectorAll('.it[data-id]')].find(x=>x.dataset.id===id);
 if(!el){const h=await fetch(location.pathname.replace(/\\/?$/,'/')+'row?id='+encodeURIComponent(id)+LQ).then(r=>r.ok?r.text():'').catch(()=>'');if(!h)return;const w=document.createElement('div');w.innerHTML=h;el=w.querySelector('.it');if(!el)return;document.querySelector('h1').after(el)}
 const g=el.closest('details');if(g)g.open=true;el.scrollIntoView({block:'center'});el.classList.add('saying');setTimeout(()=>el.classList.remove('saying'),3000)}
gotoHash();window.addEventListener('hashchange',gotoHash);
function sayNext(){sayAt(sayIdx+1)}
// only these may be named in data-on (2026-11-28, the public demo's review: not any global)
const ACT=new Set(['st','claude','heldAct','heldOpened','gateBypass','quick','sayAll','sayNext','sayStop','tog','unwait','cleanupTap','mergeAsk','pastOpen','pastSeen']);
function onAct(b,k){if(b.getAttribute('aria-busy')==='true')return;let a;try{a=JSON.parse(b.dataset[k])}catch{return}if(!Array.isArray(a)||!ACT.has(a[0]))return;const f=window[a[0]];if(typeof f==='function'){const run=()=>f(...a.slice(1),b);if(a[0]==='claude'||a[0]==='cleanupTap')window.digestBusy(b,run,{note:L('mail.processing')}).catch(()=>{});else run()}}
document.addEventListener('click',e=>{const b=e.target.closest&&e.target.closest('[data-on]');if(!b)return;if(b.getAttribute('aria-busy')==='true'){e.preventDefault();e.stopImmediatePropagation();return}if(b.tagName==='A'){if(e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;if(!b.closest('.held')||!gmailThread(b))e.preventDefault()}onAct(b,'on')},true);
document.addEventListener('toggle',e=>{if(e.target.dataset&&e.target.dataset.ontoggle)onAct(e.target,'ontoggle')},true);
const QB=location.pathname.replace(/\\/?$/,'/');
// 前に確かめずに渡した物: 開いたときだけ行をもらう。閉じたら消す
async function pastOpen(el){const b=el.querySelector('.past-rows');if(!el.open){b.replaceChildren();return}
 const r=await fetch(QB+'past?'+LQ.slice(1),{cache:'no-store'}).catch(e=>({ok:false,status:e.message}));if(!r.ok)return popToast(failMsg(r.status),true);const t=await r.text();if(el.open)b.innerHTML=t}
async function pastSeen(keys,btn,undo){if(btn)btn.disabled=true;
 const r=await fetch(QB+'past-seen',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({keys,undo:!!undo})}).catch(e=>({ok:false,status:e.message}));
 if(!r.ok){if(btn)btn.disabled=false;return popToast(failMsg(r.status),true)}
 const el=document.getElementById('past');if(el)await pastOpen(el);if(!undo)undoToast(L('mail.past_seen_done'),()=>pastSeen(keys,null,true))}
let doneN=0,doneBusy=false,doneEnd=false,doneVersion=0;
async function doneMore(){
 const b=document.getElementById('donebox');
 if(doneBusy||doneEnd||!document.getElementById('g-既決').open||doneN&&scrollY+innerHeight<document.documentElement.scrollHeight-600)return;
 doneBusy=true;
 const version=doneVersion;
 const t=await fetch(QB+'rows?status='+encodeURIComponent('既決')+'&offset='+doneN+LQ,{cache:'no-store'}).then(r=>r.ok?r.text():null).catch(()=>null);
 doneBusy=false;
 if(version!==doneVersion)return doneMore();
 if(t===null)return popToast(L('mail.item_gone_reload'),true);
 if(!t){doneEnd=true;if(!doneN)b.innerHTML='<p class="none">'+L('mail.none')+'</p>';return}
 const rows=document.createElement('div');rows.innerHTML=t;
 if(!rows.querySelector(':scope>.it'))return popToast(L('mail.item_gone_reload'),true);
 for(const row of rows.querySelectorAll(':scope>.it')){
  doneN++;
  b.querySelector('p.none')?.remove();
  if(!b.querySelector('.it[data-id="'+CSS.escape(row.dataset.id)+'"]'))insertRow(b,row);
 }
 regroup();doneMore();
}
// 既決は、今日・昨日・1週間以内・1ヶ月以内・それ以前の小見出しで分ける(項目の時刻、JST。2026-11-17 ユーザー依頼)。
// 読み足したとき・項目が出入りしたときに付け直す。並びは時刻の新しい順なので、見出しは上から順に一度ずつ
const BN=['今日','昨日','1週間以内','1ヶ月以内','それ以前'];
function bucket(t){if(!t)return 4;const d=(Date.parse(new Date(Date.now()+9*3600e3).toISOString().slice(0,10))-Date.parse(t.slice(0,10)))/864e5;return d<=0?0:d<=1?1:d<=7?2:d<=31?3:4}
// 小見出しは押すと閉じる・開く(その下の項目を隠す)。閉じたものはブラウザに覚えておく(既決の欄の開閉と同じ OPEN に「既決:<見出し>」)
function regroup(){const b=document.getElementById('donebox');if(!b)return;b.querySelectorAll(':scope>h3.sub').forEach(h=>h.remove());let last=-1,shut=false;for(const x of b.querySelectorAll(':scope>.it')){const k=x.dataset.last?4:bucket(x.dataset.time||'');if(k!==last){const h=document.createElement('h3');h.className='sub';h.textContent=Lv(BN[k]);h.dataset.k=BN[k];shut=OPEN['既決:'+BN[k]]===false;if(shut)h.classList.add('shut');h.onclick=()=>{OPEN['既決:'+h.dataset.k]=h.classList.contains('shut');try{localStorage.setItem('digest-open',JSON.stringify(OPEN))}catch{}regroup();doneMore()};b.insertBefore(h,x);last=k}x.classList.toggle('fold',shut)}}
const OPEN=(()=>{try{return JSON.parse(localStorage.getItem('digest-open'))||{}}catch{return {}}})();
function tog(el){OPEN[el.dataset.s]=el.open;try{localStorage.setItem('digest-open',JSON.stringify(OPEN))}catch{}if(el.dataset.s==='既決')doneMore()}
document.querySelectorAll('details[data-s]').forEach(el=>{const o=OPEN[el.dataset.s];if(o!==undefined&&o!==el.open)el.open=o});
addEventListener('scroll',doneMore,{passive:true});
async function qpoll(prev){const q=await fetch(QB+'quick-status').then(r=>r.json()).catch(()=>({}));const el=document.getElementById('qs'),b=document.getElementById('qc');
 const live=(q.state==='running'||q.state==='raw')&&Date.now()-Date.parse(q.at)<20*60e3, st=live?q.state:'idle';
 if(prev&&prev!==st&&prev!=='start'&&(st==='raw'||st==='idle'))return location.reload();
 if(prev==='start'&&q.state==='busy'){b.disabled=false;el.textContent=L('mail.regular_check_running_press_again');return}
 if(prev==='start'&&st==='idle'&&(q.state==='done'||q.state==='gated')&&Date.now()-Date.parse(q.at)<60e3)return location.reload();
 if(live){b.disabled=true;el.textContent=st==='running'?L('mail.checking_x_about_10_seconds',{x:${JSON.stringify(FAST.replace(/^メール/, L('mail.source.mail')))}}):${SLOW ? `L('mail.showing_first_look_summary_x',{x:${JSON.stringify(SLOW)}})` : `L('mail.showing_first_look_summary_in')`};return setTimeout(()=>qpoll(st),3000)}
 if(prev==='start')return setTimeout(()=>qpoll('start'),2000);
 b.disabled=false}
async function quick(){document.getElementById('qc').disabled=true;document.getElementById('qs').textContent=L('mail.starting');await fetch(QB+'quick-check',{method:'POST'});setTimeout(()=>qpoll('start'),1500)}
qpoll(null);
// 状態の変更はページを読み直さず、その場で項目を移す。既決のセッションの停止(aiza が Claude の終了を最大10秒待つ)は裏で進め、下に経過を出す(2026-10-22 ユーザー指摘)
function toast(t,ms){const e=document.getElementById('toast');e.textContent=t;e.style.display=t?'block':'none';clearTimeout(e._t);if(ms)e._t=setTimeout(()=>e.style.display='none',ms)}
// 項目の操作の失敗は同じ文言で(B#15・R7): 項目が無い(404)は「見つからない」、ほかは「失敗: <状態>」
// 401 はログインが切れた(client.js の loginGoneSay が「押すと入り直します」を出している): 重ねない
function failMsg(s){return s===401?'':s===404?L('mail.item_gone_reload'):L('mail.failed_x',{x:s})}
// 操作の後はページを読み直さず、その行だけ取り直して欄を移す(B#16・R7、2026-12-05)。取れなければ false(呼ぶ側は読み直す)
const rowReads=new Map();
let syncTimer;
function syncOnReturn(){
 clearTimeout(syncTimer);
 syncTimer=setTimeout(async()=>{
  if(document.hidden)return;
  const rows=await fetch(QB+'rows?state=1',{cache:'no-store'}).then(r=>r.ok?r.json():null).catch(()=>null);
  if(!Array.isArray(rows))return;
  const missing=new Set(Object.keys(ITEMS));
  const changed=[];
  for(const row of rows){
   const id=row[0];missing.delete(id);
   const i=ITEMS[id];
   if(!i||JSON.stringify(row)!==JSON.stringify([id,i.status,!!i.held,!!i.heldKept,
       !!i.passedThread,!!i.doneAsk,!!i.wait,!!i.wait?.fired,!!i.wait?.told,
       i.session?.id||'',!!gone(i.session)]))changed.push(id);
  }
  for(const id of [...changed,...missing]){
   if(rowReads.has(id))continue;
   const el=document.querySelector('.it[data-id="'+CSS.escape(id)+'"]');
   if(el&&(el.matches('.busy')||el.querySelector('[aria-busy=true]')))continue;
   if(!await refreshItem(id))break;
  }
 },150);
}
window.addEventListener('focus',syncOnReturn);
window.addEventListener('pageshow',e=>{if(e.persisted)syncOnReturn()});
document.addEventListener('visibilitychange',()=>{if(!document.hidden)syncOnReturn()});
if(FRAMED&&window.IntersectionObserver){
 let hidden=false;
 new IntersectionObserver(entries=>{
  for(const e of entries){
   if(e.isIntersecting&&hidden)syncOnReturn();
   hidden=!e.isIntersecting;
  }
 }).observe(document.body);
}
async function refreshItem(id){
 if(await reRow(id))return true;
 location.reload();return false;
}
async function reRow(id){
 const read={};rowReads.set(id,read);
 const get=()=>fetch(QB+'row?json=1&id='+encodeURIComponent(id)+LQ,{cache:'no-store'}).then(x=>x.ok?x.json():x.status===404?{gone:1}:null).catch(()=>null);
 let r=await get();
 if(!r&&rowReads.get(id)===read)r=await get();
 if(rowReads.get(id)!==read)return true;
 rowReads.delete(id);
 if(!r||(!r.gone&&(r.item?.id!==id||!r.html||!['未読','未決','待ち','既決'].includes(r.group))))return false;
 const old=Object.hasOwn(ITEMS,id)?ITEMS[id]:null;
 const copies=[...document.querySelectorAll('.it[data-id="'+CSS.escape(id)+'"]')];
 const group=copies.find(el=>el.closest('details[data-s]'))?.closest('details[data-s]').dataset.s;
 const from=group||old&&(old.wait&&!old.wait.fired&&old.status!=='既決'?'待ち':old.status);
 const done=document.getElementById('donebox');
 const inDone=copies.some(el=>el.parentNode===done);
 if(from==='既決'||r.group==='既決'){
  ++doneVersion;
  // A changed row may sort beyond the loaded prefix. Overlap the next
  // page and deduplicate by id instead of skipping an unseen neighbour.
  if(from==='既決'&&doneN)doneN--;
 }
 for(const el of copies){
  const box=el.parentNode;el.remove();
  if(box.classList.contains('rows')&&!box.querySelector('.it'))box.innerHTML='<p class="none">'+L('mail.none')+'</p>';
 }
 if(inDone)regroup();
 if(from)bump(from,-1);
 if(r.gone){delete ITEMS[id];return true}
 ITEMS[id]=r.item;bump(r.group,1);
 const dest=document.querySelector('#g-'+r.group+' .rows');
 if(!dest)return false;
 if(dest===done){
  if(!doneN&&!doneEnd&&!inDone){doneMore();return true}
 }
 putRow(dest,r.html);
 return true;
}
function putRow(dest,h){const t=document.createElement('div');t.innerHTML=h.trim();const nr=t.firstElementChild;if(!nr)return;
 const nn=dest.querySelector('p.none');if(nn)nn.remove();
 insertRow(dest,nr);if(dest.id==='donebox')regroup()}
function insertRow(dest,nr){
 const after=nr.dataset.last?null:[...dest.querySelectorAll(':scope>.it')].find(x=>x.dataset.last||(x.dataset.time||'')<(nr.dataset.time||''));
 dest.insertBefore(nr,after||null)}
async function unwait(id,btn){if(!await popConfirm(L('mail.stop_waiting_2')))return;if(btn)btn.disabled=true;const r=await fetch(QB+'wait-clear',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({id})}).catch(e=>({ok:false,status:e.message}));if(!r.ok){if(btn)btn.disabled=false;return popToast(failMsg(r.status),true)}if(!await reRow(id))location.reload()}
async function heldAct(id,act,btn){
 if(act==='release'){
   if(btn.disabled)return;
   btn.disabled=true;
   let confirmed;
   try{confirmed=await popConfirm(L('mail.give_to_claude_confirm'),{danger:true,ok:L('mail.give_to_claude')})}
   catch{btn.disabled=false;return popToast(L('mail.held_no_confirm'),true)}
   if(confirmed!==true||!btn.isConnected){btn.disabled=false;return popToast(L('mail.held_cancelled'))}
 }
 if(act==='unpass'&&!await popConfirm(L('mail.unpass_confirm')))return;btn.disabled=true;const r=await fetch(QB+'held',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({id,act})}).catch(e=>({ok:false,status:e.message}));if(!r.ok){btn.disabled=false;if(r.status===404||r.status===409)await refreshItem(id);return popToast(failMsg(r.status),true)}
 if(!await refreshItem(id))return;
 if(act!=='release')return;
 if(!ITEMS[id]||ITEMS[id].held){btn.disabled=false;return popToast(L('mail.held_unverified'),true)}
 const button=document.querySelector('.it[data-id="'+CSS.escape(id)+'"] .cl')||btn;
 await window.digestBusy(button,()=>claude(id,button,true),{note:L('mail.processing')}).catch(()=>{});
}
// 保留の項目の元を開いたら、AI に渡さないと決めたことにする(2026-11-27 利用者)。開くのは止めない。
// 失敗を出さないのは揃えない所(B#18): 元を開く=ページを離れる瞬間の keepalive で、答えを出す先が無い。届かなければ保留のまま残るので、
// 次にページを開いたとき保留の行として出る(そこで「AIに渡す」か元を開き直す)
function heldOpened(id){const el=document.querySelector('.it[data-id="'+CSS.escape(id)+'"]');if(el)el.querySelectorAll('.tt a[data-on]').forEach(a=>a.removeAttribute('data-on'));fetch(QB+'held',{method:'POST',keepalive:true,headers:{'content-type':'application/json'},body:JSON.stringify({id,act:'keep'})}).then(r=>{if(r.ok&&el)el.querySelectorAll('.nt').forEach(n=>{if(n.textContent===L('mail.held_note'))n.textContent=L('mail.kept_from_claude')})}).catch(()=>{})}
async function gateBypass(btn){if(!await popConfirm(L('mail.go_on_rules_only_confirm'),{danger:true}))return;btn.disabled=true;await fetch(QB+'gate-bypass',{method:'POST'});setTimeout(()=>qpoll('start'),1500)}
function bump(s,k){const n=document.querySelector('#g-'+s+' .n');if(n)n.textContent=Math.max(0,+n.textContent+k)}
// 戻せる操作は toast の「取り消す」、Ctrl+Z は直前の操作(U7、2026-12-05 利用者。AI座 と同じ決まり)。欄移しを戻すのは元の欄へ移すこと。
// 既決にして Claude に判断を頼んだときは戻さない(頼んだのは取り消せない)。同じ件にまとめるは戻す道が無いので確かめだけ(例外)
let lastUndo=null;
function undoToast(text,run){const el=popToast(text);const b=document.createElement('button');b.type='button';b.className='undo';b.textContent=L('mail.undo');b.style.marginLeft='.6em';
 b.onclick=e=>{e.stopPropagation();el.remove();if(lastUndo===run)lastUndo=null;run()};el.appendChild(b);lastUndo=run}
document.addEventListener('keydown',e=>{if(!(e.ctrlKey||e.metaKey)||e.shiftKey||e.altKey||e.key.toLowerCase()!=='z'||!lastUndo)return;const t=e.target;
 if(t&&(t.isContentEditable||/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)))return;e.preventDefault();const r=lastUndo;lastUndo=null;
 document.querySelectorAll('.aiza-toast .undo').forEach(x=>x.closest('.aiza-toast').remove());r()});
async function st(id,s,btn){
 const el=(btn&&btn.closest('.it'))||document.querySelector('.it[data-id="'+CSS.escape(id)+'"]'),from=ITEMS[id]&&ITEMS[id].status;
 if(el){el.classList.add('busy');el.insertAdjacentHTML('beforeend','<div class="mv">'+L('mail.moving_s',{s:Lv(s)})+'</div>')}
 const live=s==='既決'?await liveSession(ITEMS[id]).catch(()=>null):null;
 const r=await fetch(QB+'status',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({id,status:s,ask:!!live})}).catch(e=>({ok:false,status:e.message}));
 if(!r.ok){if(el){el.classList.remove('busy');el.querySelector('.mv').remove()}return popToast(failMsg(r.status),true)}
 if(!await reRow(id))return location.reload();
 if(!ITEMS[id]||ITEMS[id].status!==s)return;
 if(btn&&from&&from!==s&&!live)undoToast(L('mail.moved_s',{s:Lv(s)}),()=>st(id,from,null));
 if(live){toast(L('mail.asking_claude_decide_once_work'));
  askDone(id,live.id).then(()=>toast(L('mail.done_if_claude_decides_still'),5000)).catch(async e=>{toast(L('mail.could_not_reach_claude_so',{x:e.message}),8000);
   await fetch(QB+'status',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({id,status:'既決'})});delete ITEMS[id].doneAsk;cleanupSessions(null,true)})}
 else if(s==='既決'&&ITEMS[id].session&&!gone(ITEMS[id].session)){toast(L('mail.stopping_archiving_claude_session'));
  cleanupSessions(null,true).then(left=>toast(L(left?'mail.stopping_session_needs_unlock_button':'mail.stopped_archived_claude_session'),4000)).catch(e=>toast(L('mail.could_not_stop_session_x',{x:e.message}),8000))}
}
</script></body></html>`;
}
http.createServer((req, res) => {
  if (!isOwner(req)) { res.writeHead(403); return res.end('forbidden'); }
  LANG = pickLang(new URL(req.url, 'http://x').searchParams.get('lang')); L = translator(LANG); Lv = valueTranslator(L);
  if (!AIZA_ORIGIN && !originSaid) { originSaid = true; console.warn('digest: AI座 のオリジンが分からない(DIGEST_AIZA_ORIGIN が無い)。AI座 への道を出さない'); }
  const path = req.url.split('?')[0].replace(/^\/(sandbox-box\/mail\/port9100|email)(?=\/|$)/, '') || '/';
  // 「今すぐチェック」: quick-check.sh を裏で起動し、状態は quick.json を返す(2026-10-16)
  if (req.method === 'POST' && path === '/quick-check') {
    tool('sh', [`${CODE}/quick-check.sh`], { detached: true, stdio: 'ignore' }).unref();
    res.writeHead(200); return res.end('started');
  }
  // Reconcile an already-open tab/frame after a decision in another view.
  // No titles, messages or wait conditions in this response.
  if (path === '/rows' && new URL(req.url, 'http://x').searchParams.get('state') === '1') {
    const rows = load().items.filter(hasId).map(i => [i.id, i.status, !!i.held, !!i.heldKept,
      !!i.passedThread, !!i.doneAsk, !!i.wait, !!i.wait?.fired, !!i.wait?.told,
      i.session?.id || '', !!gone(i.session)]);
    res.writeHead(200, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' });
    return res.end(JSON.stringify(rows));
  }
  if (path === '/rows') {
    const q = new URL(req.url, 'http://x').searchParams, st = normStatus(q.get('status')), off = Math.max(0, +q.get('offset') || 0);
    PREP = prepOf();
    const html = ST.includes(st) ? sorted(load(), st).slice(off, off + 30).map(i => row(i, st)).join('') : '';
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store' }); return res.end(html);
  }
  // ?json=1: 操作の後にページが行だけ取り直す(reRow。B#16、2026-12-05)。欄(group)と ITEMS に入れる中身(ページの頭と同じく kw・mergedKeys は出さない)も
  if (path === '/row') {
    const q = new URL(req.url, 'http://x').searchParams, id = q.get('id'), it = load().items.find(x => x.id === id); PREP = prepOf();
    if (q.get('json') === '1') {
      res.writeHead(it ? 200 : 404, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' });
      if (!it) return res.end(JSON.stringify({ error: 'no such item' }));
      const { kw, mergedKeys, ...item } = it;
      return res.end(JSON.stringify({ group: waiting(it) ? '待ち' : it.status, html: hasId(it) ? row(it, it.status) : '', item }));
    }
    res.writeHead(it ? 200 : 404, { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store' }); return res.end(it ? row(it, it.status) : '');
  }
  if (path === '/past') {
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store' }); return res.end(pastHtml());
  }
  // 本人が見終えた(undo: 戻す)。印だけで、元には触らない
  if (req.method === 'POST' && path === '/past-seen') {
    let b = ''; req.on('data', c => b += c); req.on('end', () => {
      let keys, undo; try { ({ keys, undo } = JSON.parse(b)); } catch {}
      const all = pastFile('past-found');
      if (!Array.isArray(keys) || !keys.length || !keys.every(k => typeof k === 'string' && Object.hasOwn(all, k))) { res.writeHead(400); return res.end('bad'); }
      const seen = pastFile('past-seen'), f = `${DATA}/.local-only/past-seen.json`;
      for (const k of keys) if (undo === true) delete seen[k]; else seen[k] = new Date().toISOString();
      try { fs.writeFileSync(`${f}.tmp`, JSON.stringify(seen), { mode: 0o600 }); fs.renameSync(`${f}.tmp`, f); } catch { res.writeHead(500); return res.end('failed'); }
      res.writeHead(200); res.end('ok');
    });
    return;
  }
  // aiza の backend が「やること」一覧に出す数と、セッションのある項目の題(2026-11-07、root セッションと決めた)。
  // 片付け済み(アーカイブ)かの正は AI座 の meta(2026-12-04 利用者)。やることの行に出すかも backend が meta で決める。
  // 既決で片付け済みの古いもの(30 日より前)は送らない。題は aiza のログイン済みの一覧にだけ出す約束(通知には出さない)
  // wait: 成立前の待ちがある(既決でない)。AI座 がその項目のセッションを待ちフォルダへ移し、待ちが解けたら戻して続ける(2026-12-11 利用者)
  if (path === '/counts') {
    const old = new Date(Date.now() - 30 * 86400e3).toISOString();
    const d = load(), live = d.items.filter(i => i.session && i.session.id && !(gone(i.session) && i.status === '既決' && String(i.changed || i.session.created || '') < old))
      .sort((a, b) => String(b.changed || b.time || '').localeCompare(String(a.changed || a.time || ''))).slice(0, 200);
    const body = { unread: sorted(d, '未読').filter(i => i.id !== 'misc:noaction').length, undecided: sorted(d, '未決').length,
      fired: d.items.filter(i => i.wait && i.wait.fired && !i.wait.told && i.status !== '既決').length,
      items: Object.fromEntries(live.map(i => [i.id, { title: String(i.title || '').slice(0, 80).replace(/[\uD800-\uDBFF]$/, ''), url: '/email/#' + encodeURIComponent(i.id), status: i.status, session: i.session.id, claude: i.session.claude_session_id || '', archived: gone(i.session), wait: !!waiting(i) }])) };
    res.writeHead(200, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' }); return res.end(JSON.stringify(body));
  }
  if (path === '/quick-status') {
    res.writeHead(200, { 'content-type': 'application/json', 'cache-control': 'no-store' }); return res.end(JSON.stringify(quickState()));
  }
  if (req.method === 'POST' && path === '/status') {
    let b = ''; req.on('data', c => b += c); req.on('end', () => {
      try { const { id, status: raw, ask } = JSON.parse(b), status = normStatus(raw); if (!ST.includes(status)) throw 0;
        const d = load(); const it = typeof id === 'string' && id && d.items.find(x => x.id === id);
        // 項目が無い(別の画面で消えた・壊れた項目)は 404 にして、ページが「見つからない」と出す(400 の「失敗: 400」では分からない)
        if (!it) { res.writeHead(404, { 'content-type': 'text/plain; charset=utf-8' }); return res.end('gone'); }
        const was = it.status;
        it.status = status; it.changed = new Date().toISOString(); it.byUser = true; delete it.replied;
        // 保留の項目を欄へ移したら、AI に渡さないと決めたことにする(gate.py keep と同じ heldKept、JST。2026-11-27 利用者)
        if (it.held && !it.heldKept) it.heldKept = new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 16);
        // ask: 生きている Claude セッションのある項目を既決にした。Claude が作業を終えて既決にしてよいか決めるまで、元の片付けとセッションの停止を待つ(2026-11-07 ユーザー依頼)
        if (status === '既決' && ask) it.doneAsk = new Date().toISOString(); else delete it.doneAsk;
        save(d); res.writeHead(200); res.end('ok');
        // 既決にしたらすぐ元も片付ける: メールはアーカイブ(gmail.py のトークンが gmail.modify なら)、拡張の読む先は既読
        // 既決を外したときも(片付け済みなら受信トレイに戻す、2026-12-04)
        if ((status === '既決' && !ask) || (status !== '既決' && was === '既決')) tool('node', [`${CODE}/done-sync.mjs`], { detached: true, stdio: ['ignore', fs.openSync(`${DATA}/done-sync.log`, 'a'), fs.openSync(`${DATA}/done-sync.log`, 'a')] }).unref();
      } catch { res.writeHead(400); res.end('bad'); } });
    return;
  }
  // 保留の項目の「AIに渡す」(release)と、元を開いたときの「渡さないと決めた」(keep。欄へ移したときは /status が heldKept を付ける)。拡張の held のコマンドを $ID に項目の id で動かし、終わるのを待つ
  if (req.method === 'POST' && path === '/held') {
    let b = ''; req.on('data', c => b += c); req.on('end', () => {
      let id, act; try { ({ id, act } = JSON.parse(b)); } catch {}
      if (typeof id !== 'string' || !['release', 'keep', 'unpass', 'synced'].includes(act)) { res.writeHead(400); return res.end('bad'); }
      // 項目が無いのは 404(ほかの操作と同じ。ページは「見つからない」と出す。B#15)
      const it = load().items.find(x => x.id === id); if (!it) { res.writeHead(404); return res.end('gone'); }
      // synced(2026-12-11): 保留の既決の項目で、仕組みでは元を片付けられなかったもの(syncLeft)を、本人が自分で片付けた印
      if (act === 'synced') {
        const d = load(), x = d.items.find(y => y.id === id);
        if (!x || !x.held || x.status !== '既決' || x.synced || !x.syncLeft) { res.writeHead(409); return res.end('stale'); }
        x.synced = { at: new Date().toISOString(), how: 'the person tidied it themselves' }; delete x.syncLeft;
        save(d); res.writeHead(200); return res.end('ok');
      }
      // unpass: 渡し済みのスレッドの取り消し(漏洩対策、2026-12-04)。ほかは保留の項目だけ。もうそうでなければ 409(別の画面・回が先に変えた)
      if (act === 'unpass' ? !it.passedThread : !it.held) { res.writeHead(409); return res.end('stale'); }
      // 本人のこの要求のための一度きりの鍵(漏洩対策): .local-only に置き、DIGEST_HELD_KEY で渡す。gate.py は合わなければ断る(箱の AI からは呼べない)
      const name = 'held-key-' + crypto.randomBytes(8).toString('hex'), key = crypto.randomBytes(16).toString('hex');
      try { fs.mkdirSync(`${DATA}/.local-only`, { recursive: true, mode: 0o700 }); fs.writeFileSync(`${DATA}/.local-only/${name}`, key, { mode: 0o600, flag: 'wx' }); }
      catch (e) { console.warn('held key', e.message); res.writeHead(500); return res.end('failed'); }
      const p = spawn('sh', ['-c', `node "${CODE}/ext.mjs" cmds held ${act} | while read -r c; do sh -c "$c" < /dev/null || exit 1; done`],
        { env: (({ CLAUDECODE, ...e }) => ({ ...e, CODE, DATA, EXT, ID: id, DIGEST_HELD_KEY: `${name}:${key}` }))(process.env), stdio: ['ignore', 'ignore', 'pipe'] });
      let err = ''; p.stderr.on('data', c => err += c);
      p.on('exit', code => {
        try { fs.unlinkSync(`${DATA}/.local-only/${name}`); } catch { /* gate.py が使って消した */ }
        const now = load().items.find(x => x.id === id);
        const bad = act === 'unpass' ? !!(now && now.passedThread) : now?.held === (act === 'release');
        if (code !== 0 || bad) { console.warn('held', act, id, err.slice(-300)); res.writeHead(500); return res.end('failed'); }
        res.writeHead(200); res.end('ok');
        // 渡したら、未決になった項目のセッションをすぐ起こす(普段の回を待たない)
        // 出力は run.log に(どの道で起こしたか後で分かるように。2026-12-04 の重複を調べたとき、ここからのものだけ記録が無かった)
        if (act === 'release') tool('node', [`${CODE}/autostart.mjs`], { detached: true, stdio: ['ignore', fs.openSync(`${DATA}/run.log`, 'a'), fs.openSync(`${DATA}/run.log`, 'a')] }).unref();
      });
    });
    return;
  }
  // 関門が止めた回の「決まりだけで進める」: ローカルに届かない間だけ、決まりに当たらないものを渡す(gate.json の bypass。届いた回に消える)。そのまま今すぐチェック
  if (req.method === 'POST' && path === '/gate-bypass') {
    const g = gateState(); g.bypass = true; g.bypassAt = new Date().toISOString();
    fs.writeFileSync(`${DATA}/gate.json.tmp`, JSON.stringify(g)); fs.renameSync(`${DATA}/gate.json.tmp`, `${DATA}/gate.json`);
    tool('sh', [`${CODE}/quick-check.sh`], { detached: true, stdio: 'ignore' }).unref();
    res.writeHead(200); return res.end('started');
  }
  // ページの「AIで対応・続きから」が新しくセッションを作る前の予約(2026-12-04 不具合: 1つの項目にセッションが2つ)。
  // items.json の錠の中で読み直し、ページが知っているセッション(known)と今の項目のものが違えば作らずにそれを返す(409 has)、
  // ほか(autostart)が用意中なら 409 busy。作った後の POST /session が錠の中で付けて予約を外す。やめたら /claim-release
  if (req.method === 'POST' && (path === '/claim' || path === '/claim-release')) {
    let b = ''; req.on('data', c => b += c); req.on('end', async () => {
      let id, known; try { ({ id, known } = JSON.parse(b)); } catch {}
      if (typeof id !== 'string' || (known !== undefined && typeof known !== 'string')) { res.writeHead(400); return res.end('bad'); }
      try {
        const r = await withItemsLock(() => path === '/claim' ? claimItem(id, 'page', { ttl: 300, known: known || '' }) : (releaseClaim(id, 'page'), { ok: true }));
        res.writeHead(r.ok ? 200 : r.gone ? 404 : 409, { 'content-type': 'application/json' }); res.end(JSON.stringify(r));
      } catch (e) { res.writeHead(503); res.end(String(e.message || e)); }
    });
    return;
  }
  if (req.method === 'POST' && path === '/session') {
    // まとめページが起動した aiza セッションを項目に紐付ける(次からは「開く」になる)。錠の中で付け、ページの予約を外す
    let b = ''; req.on('data', c => b += c); req.on('end', async () => {
      let id, session; try { ({ id, session } = JSON.parse(b)); } catch {}
      if (typeof id !== 'string' || !session || !/^[\w-]+$/.test(session.id || '')) { res.writeHead(400); return res.end('bad'); }
      try {
        const ok = await withItemsLock(() => {
          const d = load(); const it = d.items.find(x => x.id === id); if (!it) return 404;
          it.session = { id: session.id, claude_session_id: String(session.claude_session_id || ''), created: String(session.created || ''), seen: String(session.seen || '').slice(0, 64) };
          if (it.status === '未読') { it.status = '未決'; it.byUser = true; }
          saveItems(d, { by: 'page', locked: true, keep: false }); releaseClaim(id, 'page'); return 200;
        });
        res.writeHead(ok); res.end(ok === 200 ? 'ok' : 'gone');
      } catch (e) { res.writeHead(503); res.end(String(e.message || e)); }
    });
    return;
  }
  // 待ちの成立を Claude に伝えた(told)/待ちを外す(clear)
  if (req.method === 'POST' && (path === '/wait-told' || path === '/wait-clear')) {
    let b = ''; req.on('data', c => b += c); req.on('end', () => {
      let id; try { ({ id } = JSON.parse(b)); } catch {}
      if (typeof id !== 'string') { res.writeHead(400); return res.end('bad'); }
      // 項目が無い 404、待ちがもう無い 409(B#15)
      const d = load(); const it = d.items.find(x => x.id === id);
      if (!it) { res.writeHead(404); return res.end('gone'); }
      if (!it.wait) { res.writeHead(409); return res.end('stale'); }
      if (path === '/wait-told') it.wait.told = new Date().toISOString(); else delete it.wait;
      save(d); res.writeHead(200); res.end('ok'); });
    return;
  }
  // 同じ件にまとめる(2026-12-04 利用者、merge.mjs): 相手の候補(題・差出人・時刻・状態と、手がかりが重なるかの印だけ。キーワードは出さない)と、まとめること。
  // 同じ箱の項目どうしだけ。元のセッションはページ・aiza が止めてアーカイブする。まとめた先にセッションがあれば(元にあれば新しく)autostart.mjs が起こして知らせる
  if (path === '/merge-cands') {
    const id = new URL(req.url, 'http://x').searchParams.get('id'), c = mergeCands(load().items, id);
    res.writeHead(c ? 200 : 404, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' }); return res.end(JSON.stringify(c ? { items: c } : { error: 'no such item' }));
  }
  if (req.method === 'POST' && path === '/merge') {
    let b = ''; req.on('data', c => b += c); req.on('end', async () => {
      let from, to, ask; try { ({ from, to, ask } = JSON.parse(b)); } catch {}
      if (typeof from !== 'string' || typeof to !== 'string') { res.writeHead(400); return res.end('bad'); }
      // 錠の中で読み直してまとめる(2つの項目を一度に書く)
      let r;
      try { r = await withItemsLock(() => { const d = load(), x = mergeItems(d, from, to, Date.now(), ask === true); if (x.ok) saveItems(d, { by: 'page', locked: true }); return x; }); }
      catch (e) { res.writeHead(503); return res.end(String(e.message || e)); }
      if (!r.ok) { res.writeHead(r.code, { 'content-type': 'text/plain; charset=utf-8' }); return res.end(r.why); }
      res.writeHead(200, { 'content-type': 'application/json' }); res.end(JSON.stringify({ ok: true, wake: r.wake }));
      // 元の片付けは既決と同じ: Claude に頼んでいる間(ask)は待つ
      if (ask !== true) tool('node', [`${CODE}/done-sync.mjs`], { detached: true, stdio: ['ignore', fs.openSync(`${DATA}/done-sync.log`, 'a'), fs.openSync(`${DATA}/done-sync.log`, 'a')] }).unref();
      if (r.wake) tool('node', [`${CODE}/autostart.mjs`, '--id', to], { detached: true, stdio: ['ignore', fs.openSync(`${DATA}/run.log`, 'a'), fs.openSync(`${DATA}/run.log`, 'a')] }).unref();
    });
    return;
  }
  // 項目のセッションが AI座 でアーカイブされた(/session-deleted、名は前のまま)・戻された(/session-restored)。正は AI座 の meta(2026-12-04 利用者)。欄は archived(時刻)、前の deleted は消す。錠の中で
  if (req.method === 'POST' && (path === '/session-deleted' || path === '/session-restored')) {
    let b = ''; req.on('data', c => b += c); req.on('end', async () => {
      let id, sid; try { ({ id, session: sid } = JSON.parse(b)); } catch {}
      if (typeof id !== 'string') { res.writeHead(400); return res.end('bad'); }
      try {
        const ok = await withItemsLock(() => {
          // 項目が無い 404、セッションが無い・もう別のもの 409(B#15)
          const d = load(); const it = d.items.find(x => x.id === id); if (!it) return 404; if (!it.session) return 409;
          if (sid !== undefined && sid !== it.session.id) return 409;          // 項目のセッションがもう別のもの
          if (path === '/session-deleted') { if (!it.session.archived) it.session.archived = new Date().toISOString(); }
          else delete it.session.archived;
          delete it.session.deleted;
          saveItems(d, { by: 'page', locked: true, keep: false }); return 200;
        });
        res.writeHead(ok); res.end(ok === 200 ? 'ok' : ok === 404 ? 'gone' : 'stale');
      } catch (e) { res.writeHead(503); res.end(String(e.message || e)); }
    });
    return;
  }
  // The page only at its own address: another one (/setup, a mistyped one) answered with the page made its
  // buttons ask under that address, which nothing answers (2026-11-29, the user)
  if (path !== '/') { res.writeHead(404, { 'content-type': 'text/plain; charset=utf-8' }); res.end('not found'); return; }
  res.writeHead(200, { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store' }); res.end(page(load()));
}).listen(PORT, process.env.DIGEST_HOST || '0.0.0.0', () => {
  console.log('digest: ' + conf.pageUrl);
  // 配備の後の確かめ(tryflow の aiza の手順)がこの行を見る: AI座 のオリジンを持って起きたか
  console.log('digest: aiza origin ' + (AIZA_ORIGIN_SET || 'MISSING'));
});

// 待ちの日時が来たら成立させて通知する(wait.mjs tick、1分ごと)
if (!NO_TOOLS) setInterval(() => { const log = fs.openSync(`${DATA}/wait.log`, 'a'); spawn('node', [`${CODE}/wait.mjs`, 'tick'], { stdio: ['ignore', log, log] }).on('exit', () => fs.closeSync(log)); }, 60e3);
// 前からの「待っているのに既決」を待ちの欄へ、一度だけ(2026-12-05、wait.mjs adopt。数は起きたときの記録に)
if (!NO_TOOLS && !fs.existsSync(`${DATA}/.waits-adopted-1205`)) {
  const p = spawn('node', [`${CODE}/wait.mjs`, 'adopt'], { stdio: ['ignore', 'pipe', 'pipe'] });
  let out = ''; p.stdout.on('data', c => out += c); p.stderr.on('data', c => out += c);
  p.on('exit', code => { console.log('digest: ' + out.trim().split('\n').pop()); if (code === 0) fs.writeFileSync(`${DATA}/.waits-adopted-1205`, new Date().toISOString()); });
}
// 既読をなくした(2026-12-05 利用者)。数は起きたときの記録に
if (!NO_TOOLS) {
  let n = 0; try { n = JSON.parse(fs.readFileSync(DB, 'utf8')).items.filter(i => i && i.status === '既読').length; } catch {}
  if (n) { try { saveItems(loadItems(), { by: 'auto', why: 'read-gone' }); console.log(`digest: 既読の項目 ${n} を未決へ`); } catch (e) { console.warn('digest: 既読を未決へ移せない', e.message); } }
}
// 1時間おきに動かすもの(設定の hooks.hourly。ログインを保つ keep-login など、2026-10-13)。シェルで $HOME などを展開する
if (!NO_TOOLS) setInterval(() => { for (const h of conf.hooks.hourly || []) { const c = typeof h === 'string' ? h : h.cmd; if (c) spawn('sh', ['-c', c], { detached: true, stdio: 'ignore' }).unref(); } }, 3600e3);
