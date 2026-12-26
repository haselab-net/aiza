// まとめページから aiza の Email(既定 mail-tui)セッションを起動・再開する。preset・cwd・group は設定の session(server.mjs が埋める)。
// aiza の画面の中(枠)で開いているときは、aiza を直接叩かず、親の aiza のページに決まった頼みだけを送る(postMessage。
// 2026-11-29、利用者)。
// 頼めるのは 新着まとめのセッションの一覧・画面・始める・送る・止める・アーカイブ・開く だけで、親が確かめて行い、解錠も親がする。
// 1つで開いたとき(枠の外)は前のとおり /agents/api を直接叩く(同じ名前で出すとき。別の名前ではログインが無いので使えない)。
// mail-tui は host 階層の解錠(パスキー)が要るので、aiza の app.js と同じ手順で解錠してから再試行する。
// このページの入り(新着のオリジンのクッキー)が切れたとき(2026-12-05、利用者): nginx は 302 で
// AI座 の入り直しの道(/agents/inbox-ticket)へ送るが、fetch はそれを追って別のオリジンで CORS に落ち、「Failed to fetch」だけが出ていた。
// このページの道への fetch は追わずに受け(redirect: 'manual')、302(opaqueredirect)か 401 なら「ログインが切れました。押すと入り直します」を
// 1つだけ出す。押すとページを読み直し、ticket の道で入り直す(パスキーの窓が閉じていればその画面)。書きかけ・開いている確かめを
// 失わないよう、押すまでは読み直さない。呼んだ側には 401 を返す(failMsg は失敗の知らせを重ねない)
let loginGone = null;
function loginGoneSay() {
  if (loginGone && loginGone.isConnected) return;
  popStyle();
  loginGone = aizaPops.toast(L('mail.login_gone_tap'), { error: true, ms: 24 * 3600e3 });
  loginGone.addEventListener('click', () => location.reload());
}
// 予期しないエラーを AI座 の窓口へ(the deployment notes、2026-12-05): 捕まえていない例外・Promise の reject と、このページの道の
// 想定していない答え(5xx、401・403・404・409・410・429 以外の 4xx)。枠の中だけ(親の AI座 に頼む。枠の外は送らない)。
// 送るのは種類・道(問い合わせは外す)・状態・関数だけで、文は送らない(メールの中身でありうる)。同じものは 10 分に1回
const deskSeen = new Map();
const deskRoute = u => { try { return new URL(u, location.href).pathname.replace(/[^A-Za-z0-9_./-]/g, '_').slice(0, 120); } catch { return '-'; } };
function deskAuto(r) {
  if (window.parent === window) return;
  const k = [r.method, r.path, r.status, r.type, r.fn].join('|');
  if (Date.now() - (deskSeen.get(k) || 0) < 600e3) return;
  deskSeen.set(k, Date.now());
  try { ask('desk_auto', r).catch(() => {}); } catch { /* not ready yet */ }
}
const deskFn = (e, file, line) => { const m = /([\w$.<>]*)@?[^\s(]*?:(\d+):\d+/.exec((e && e.stack) || ''); return m ? `${(m[1] || 'anon').slice(0, 40)}@digest-page.js:${m[2]}` : file ? `@digest-page.js:${line || 0}` : ''; };
window.addEventListener('error', e => { if (!e.message || /^Script error/.test(e.message)) return; deskAuto({ type: (e.error && e.error.name) || 'Error', fn: deskFn(e.error, e.filename, e.lineno) }); });
window.addEventListener('unhandledrejection', e => { const x = e.reason; if (!x || x.unlockRequired || (x && x.name === 'AbortError')) return; deskAuto({ type: (x && x.name) || 'Rejection', fn: deskFn(x) }); });
{
  const f0 = window.fetch.bind(window);
  window.fetch = (u, o = {}) => {
    const s = typeof u === 'string' ? u : (u && u.url) || '';
    if (/^[a-z][a-z0-9+.-]*:/i.test(s) && !s.startsWith(location.origin + '/')) return f0(u, o);   // ほかのオリジンはそのまま
    return f0(u, { ...o, redirect: 'manual' }).then(r => {
      if (!r.ok && r.type !== 'opaqueredirect' && ![401, 403, 404, 409, 410, 429].includes(r.status))
        deskAuto({ method: ((o && o.method) || 'GET').toUpperCase(), path: deskRoute(s), status: r.status, type: 'HTTP' + r.status });
      if (r.type !== 'opaqueredirect' && r.status !== 401) return r;
      loginGoneSay();
      return new Response('', { status: 401 });
    });
  };
}
const SESSION = /*DIGEST_SESSION*/{ preset: 'mail-tui', cwd: 'digest', group: 'digest' };
// 親の aiza のページの origin。サーバーが埋めたもの(DIGEST_AIZA_ORIGIN)、無ければ、inbox.<ホスト> から出ているときは
// https://<ホスト>(aiza が新着まとめのページを出す名前の決まり、ext/digest の AIZA_INBOX_URL)、ほかはこのページと同じ
const AIZA_ORIGIN = /*DIGEST_AIZA_ORIGIN*/'' || (location.hostname.startsWith('inbox.')
  ? `${location.protocol}//${location.hostname.slice('inbox.'.length)}${location.port ? ':' + location.port : ''}` : location.origin);
const FRAMED = window.parent !== window;
let bridgeN = 0; const bridgeWait = {};
window.addEventListener('message', e => {
  if (e.source !== window.parent || e.origin !== AIZA_ORIGIN || !e.data || e.data.aizaInbox !== 1 || !bridgeWait[e.data.id]) return;
  const { ok, err } = bridgeWait[e.data.id]; delete bridgeWait[e.data.id];
  if (e.data.error) { const x = new Error(e.data.error); if (e.data.unlockRequired) x.unlockRequired = true; if (e.data.runningSession) x.runningSession = e.data.runningSession; err(x); }
  else ok(e.data.result);
});
// 親への頼み。tap: 押したときの頼み(親が解錠を求めてよい)
function ask(op, args = {}, tap = false) {
  return new Promise((ok, err) => {
    const id = ++bridgeN; bridgeWait[id] = { ok, err };
    setTimeout(() => { if (bridgeWait[id]) { delete bridgeWait[id]; err(new Error(L('mail.aiza_did_not_answer'))); } }, tap ? 180000 : 30000);
    window.parent.postMessage({ aizaInbox: 1, id, op, args, tap }, AIZA_ORIGIN);
  });
}
// aiza の操作(枠の中なら親に頼む、外なら直接)
const A = {
  sessions: () => FRAMED ? ask('sessions') : api('/sessions'),
  screen: sid => FRAMED ? ask('screen', { sid }) : api(`/sessions/${sid}/screen`),
  start: (body, tap = true) => FRAMED ? ask('start', body, tap) : withUnlock(() => post('/sessions', body)),
  send: (sid, text, tap = true) => FRAMED ? ask('send', { sid, text }, tap) : withUnlock(() => post(`/sessions/${sid}/messages`, { text, submit: true })),
  // 既決の片付けは止めずに「しばらくして止める」(2026-12-09 利用者)
  stopLater: (sid, tap) => FRAMED ? ask('stop-later', { sid }, tap) : (tap ? withUnlock(() => post(`/sessions/${sid}/stop-later`, {})) : post(`/sessions/${sid}/stop-later`, {})),
  stop: (sid, tap) => FRAMED ? ask('stop', { sid }, tap) : (tap ? withUnlock(() => post(`/sessions/${sid}/stop`, {})) : post(`/sessions/${sid}/stop`, {})),
  archive: (sid, tap) => FRAMED ? ask('archive', { sid }, tap) : (tap ? withUnlock(() => post(`/sessions/${sid}/archive`, {})) : post(`/sessions/${sid}/archive`, {})),
  // 続きから: aiza の新着まとめの道(autostart・見張りと同じ1本、2026-12-04)。動いていればそれへ、止まった・アーカイブ中なら戻して再開
  cont: (sid, text, tap = true) => FRAMED ? ask('continue', { sid, ...(text ? { text } : {}) }, tap) : withUnlock(() => post('/digest/continue', { session: sid, ...(text ? { message: text } : {}) })),
  open: sid => { if (FRAMED) return ask('open', { sid }); if (AZ) { location.href = AZ + '/agents/#' + sid; return Promise.resolve(); } popToast(L('mail.aiza_unknown'), true); return Promise.reject(new Error(L('mail.aiza_unknown'))); },
};
const BASE = location.pathname.replace(/\/?$/, '/');
// aiza の道筋の頭(公開デモの席は "/r/<席>"、ほかは "")。/agents/... はこれを前に付ける(2026-11-28、公開デモ)
const AB = (/^\/r\/[a-z0-9]{24}(?=\/)/.exec(location.pathname) || [''])[0];
// AI座 への道の頭: オリジンの付いた絶対の URL(2026-12-05: 相対の /agents は新着のオリジンで 404。server.mjs の AIZA_ORIGIN と同じ)。
// AZ は移る道(リンク・open)に。AI座 に頼む fetch(API・Google の声)は AZ_SAME: このページが AI座 と同じオリジンのときだけ
// (別のオリジンからは AI座 のログインが無く、枠の中なら親に頼む。別のオリジンへ新しく送る道は作らない。漏洩対策の監査の前に分けた)
const AZ = AIZA_ORIGIN ? AIZA_ORIGIN + AB : '';
const AZ_SAME = AIZA_ORIGIN && AIZA_ORIGIN === location.origin ? AZ : '';
// このページの問い・知らせ(aiza の ui.confirm・ui.toast と同じ形と見た目。the deployment notes、2026-11-27 利用者)。
// ブラウザの confirm・alert は使わない。popConfirm は約束(はい=true)、危ないものは赤いボタン。popToast は下に数秒、失敗は赤く8秒、押すと全文。
function popStyle() {
  if (document.getElementById('pop-style')) return;
  const st = document.createElement('style'); st.id = 'pop-style';
  st.textContent = ':root{--panel:#131a22;--panel-2:#1c2531;--border:#2a3542;--border-strong:#34465d;--text:#e6e6e6;--text-strong:#d7dde5;--accent:#4285f4;--danger:#c0392b;--backdrop:#0008}'
    + '.aiza-pop{position:fixed;inset:0;background:var(--backdrop);z-index:80;display:flex;align-items:flex-start;justify-content:center;padding:16px}'
    + '.aiza-pop .box{background:var(--panel);color:var(--text);border:1px solid var(--border);border-radius:12px;padding:.8rem;width:min(560px,100%);margin-top:8vh}'
    + '.aiza-pop .pop-text{white-space:pre-wrap;margin:.3rem 0 .6rem;line-height:1.5}.aiza-pop .pop-actions{display:flex;justify-content:flex-end;gap:.5rem;margin-top:.7rem}'
    + '.aiza-pop .pop-actions button{min-height:44px;padding:0 1.2rem;border-radius:8px;cursor:pointer;font-weight:700;font-size:1em}'
    + '.aiza-pop .pop-cancel{border:1px solid var(--border);background:var(--panel-2);color:var(--text)}.aiza-pop .pop-ok{border:none;background:var(--accent);color:var(--text-strong)}'
    + '.aiza-pop .pop-danger{border:none;background:var(--danger);color:var(--text-strong)}'
    + '.aiza-toasts{position:fixed;left:50%;bottom:max(var(--toast-bottom,0px),calc(16px + env(safe-area-inset-bottom,0px)));transform:translateX(-50%);transition:opacity .2s,width .2s;z-index:90;display:flex;flex-direction:column;gap:.4rem;width:min(520px,calc(100vw - 32px));pointer-events:none}'
    + '.aiza-toast{pointer-events:auto;padding:.6rem .9rem;border-radius:10px;border:1px solid var(--border-strong);background:var(--panel-2);color:var(--text);font-size:.9em;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}'
    + '.aiza-toasts.aside{left:auto;right:8px;transform:none;width:min(45vw,260px);opacity:.45}.aiza-toasts.aside .aiza-toast{padding:.35rem .6rem;font-size:.8em}.aiza-toast{touch-action:pan-y}'
    + '.aiza-toast.open{white-space:pre-wrap}.aiza-toast.error{border-color:var(--danger);background:var(--panel)}'
    // pops.js の枠の頭(題と ✕)・中身・誤り(AI座 の style.css と同じ)
    + '.aiza-pop .pop-head{display:flex;align-items:center;gap:.5rem;font-weight:700}.aiza-pop .pop-head span{flex:1}'
    + '.aiza-pop .close{background:none;border:none;color:var(--text);font-size:1.1rem;cursor:pointer;min-width:44px;min-height:44px}.aiza-pop .pop-err{color:#ff8a80;margin:.4rem 0}';
  document.head.appendChild(st);
}
// 確かめは AI座 と同じ pops.js(aiza-model#ui-ops U8): Esc・✕・外のタップはやめる、OK に焦点(Enter は OK)
function popConfirm(text, o = {}) {
  popStyle();
  return aizaPops.confirm(text, { ...o, cancel: L('mail.cancel'), ok: o.ok || 'OK' });
}
// 一覧から1つ選ぶ(同じ件にまとめる相手)。items: [{id, title, from, time, same}]。選んだ id、やめたら null
function popPick(text, items) {
  popStyle();
  return new Promise(resolve => {
    const el = document.createElement('div'); el.className = 'aiza-pop aiza-pop-pick';
    el.innerHTML = '<div class="box" role="dialog" aria-modal="true" aria-labelledby="pop-pick-t"><p class="pop-text" id="pop-pick-t"></p><div class="pop-list" style="max-height:60vh;overflow:auto;display:flex;flex-direction:column;gap:.3rem"></div><div class="pop-actions"><button type="button" class="pop-cancel"></button></div></div>';
    el.querySelector('.pop-text').textContent = text;
    const list = el.querySelector('.pop-list');
    const done = v => { el.remove(); aizaPops.release(el); resolve(v); };
    for (const x of items) {
      const b = document.createElement('button'); b.type = 'button';
      b.style.cssText = 'text-align:left;min-height:44px;padding:.4rem .6rem;border-radius:8px;border:1px solid var(--border);background:var(--panel-2);color:var(--text);cursor:pointer';
      b.textContent = `${x.same ? '★ ' : ''}${x.title || x.id}`;
      const sub = document.createElement('div'); sub.style.cssText = 'font-size:.8em;opacity:.75';
      sub.textContent = [String(x.time || '').replace('T', ' ').slice(0, 16), x.from, x.status ? Lv(x.status) : ''].filter(Boolean).join(' · ');
      b.appendChild(sub); b.onclick = () => done(x.id); list.appendChild(b);
    }
    const no = el.querySelector('.pop-cancel'); no.textContent = L('mail.cancel'); no.onclick = () => done(null);
    el.onclick = e => { if (e.target === el) done(null); };
    document.body.appendChild(el); el.setAttribute('popover', 'manual'); el.style.cssText += ';width:100%;height:100%;max-width:none;max-height:none;margin:0;border:0;color:inherit'; try { el.showPopover(); } catch (e) {} el._popEsc = () => done(null); aizaPops.modal(el);   // pops.js: 背面 inert・Tab 閉じ込め・Esc は最上段・閉じたら起点へ
    setTimeout(() => (list.querySelector('button') || no).focus(), 0);
  });
}
// 同じ件にまとめる(2026-12-04 利用者)
async function mergeAsk(id, btn) {
  const r = await fetch(BASE + 'merge-cands?id=' + encodeURIComponent(id)).then(x => x.ok ? x.json() : { items: [] }).catch(() => ({ items: [] }));
  if (!r.items.length) return popToast(L('mail.merge_none'));
  const to = await popPick(L('mail.merge_pick'), r.items); if (!to) return;
  const t = r.items.find(x => x.id === to);
  if (!await popConfirm(L('mail.merge_confirm', { a: (ITEMS[id] || {}).title || id, b: t.title || to }), { ok: L('mail.merge_same') })) return;
  if (btn) btn.disabled = true;
  // 生きているセッションがあれば、既決と同じく止めずに「作業を終えたら既決にしてよいか決めて」と頼む(ask。66)
  const live = await liveSession(ITEMS[id]).catch(() => null);
  const res = await fetch(BASE + 'merge', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ from: id, to, ask: !!live }) }).catch(e => ({ ok: false, status: e.message }));
  if (!res.ok) { if (btn) btn.disabled = false; return popToast(failMsg(res.status), true); }
  ITEMS[id].status = '既決'; ITEMS[id].mergedInto = to;
  if (live) { ITEMS[id].doneAsk = 1; await askDone(id, live.id).catch(e => popToast(L('mail.could_not_reach_claude_so', { x: e.message }), true)); }
  else if (ITEMS[id].session && !gone(ITEMS[id].session)) await cleanupSessions(id, true).catch(e => popToast(L('mail.could_not_stop_session_x', { x: e.message }), true));
  // 読み直さず、元とまとめた先の行だけ取り直す(B#16・R7)
  popToast(L('mail.merged')); if (!(await reRow(id)) | !(await reRow(to))) setTimeout(() => location.reload(), 800);
}
function popToast(text, error) {
  if (!text) return null;   // 言うことが無い(failMsg の 401: ログインの知らせが出ている)
  popStyle();
  return aizaPops.toast(text, { error: !!error });
}
function api(path, opts) {
  if (!AZ_SAME) return Promise.reject(new Error(L('mail.aiza_unknown')));
  return fetch(AZ_SAME + '/agents/api' + path, opts).then(async r => {
    if (!r.ok) { const b = await r.json().catch(() => null); const e = new Error(b && b.error ? b.error : String(r.status));
      if (b && b.unlock_required) { e.unlockRequired = true; e.unlockTier = b.tier; } if (b && b.running_session) e.runningSession = b.running_session; throw e; }
    return r.json();
  });
}
const post = (path, body) => api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
const b2buf = s => { const r = atob((s + '='.repeat((4 - s.length % 4) % 4)).replace(/-/g, '+').replace(/_/g, '/')); const u = new Uint8Array(r.length); for (let i = 0; i < r.length; i++) u[i] = r.charCodeAt(i); return u.buffer; };
const buf2b = b => { let s = ''; for (const x of new Uint8Array(b)) s += String.fromCharCode(x); return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''); };
async function unlock(tier) {
  const begin = await post('/unlock/begin-assertion', { tier: tier === 'host' ? 'host' : 'root' });
  if (!begin.ok) throw new Error(begin.error || L('mail.could_not_start_authentication'));
  const o = begin.options.publicKey || begin.options;
  const cred = await navigator.credentials.get({ publicKey: { ...o, challenge: b2buf(o.challenge), allowCredentials: (o.allowCredentials || []).map(c => ({ ...c, id: b2buf(c.id) })) } });
  const r = cred.response;
  const json = typeof cred.toJSON === 'function' ? cred.toJSON() : { id: cred.id, rawId: buf2b(cred.rawId), type: cred.type,
    response: { clientDataJSON: buf2b(r.clientDataJSON), authenticatorData: buf2b(r.authenticatorData), signature: buf2b(r.signature), userHandle: r.userHandle ? buf2b(r.userHandle) : undefined },
    clientExtensionResults: cred.getClientExtensionResults ? cred.getClientExtensionResults() : {} };
  const fin = await post('/unlock/finish-assertion', { credential: json });
  if (!fin.ok) throw new Error(fin.error || L('mail.authentication_failed'));
}
async function withUnlock(fn) { try { return await fn(); } catch (e) { if (!e.unlockRequired) throw e; await unlock(e.unlockTier); return await fn(); } }
const sleep = ms => new Promise(r => setTimeout(r, ms));
// 1通目は短く。読み方・守ること・片付け方は ~/digest/CLAUDE.md(作業フォルダが digest なので Claude Code が自動で読む)に置いた(2026-10-11)
const context = it => `新着まとめの項目 ${it.id}「${it.title}」に対応したいです。`;
// session.withMail(公開デモの部屋、2026-11-28): 箱にメールが無いので、項目の見本のメール(it.mail)を1通目に入れる
const contextOf = it => SESSION.withMail && it.mail ? `${context(it)}\n\n--- メール(見本) ---\n差出人: ${it.from || ''}\n宛先: ${it.mail.to || ''}\n日時: ${(it.time || '').replace('T', ' ')}\n件名: ${it.title || ''}\n\n${it.mail.body || ''}` : context(it);
// 続きから・開いたときに、前回から項目が変わっていれば(新しい返信など)知らせる。seen は前回伝えた時点の時刻と要約
const sig = it => { let h = 0; for (const c of `${it.summary || ''}|${it.action || ''}`) h = (h * 31 + c.charCodeAt(0)) | 0; return `${it.time || ''}|${(h >>> 0).toString(36)}`; };
const updateNote = it => `この項目(${it.id})は前回から更新されています(最新 ${it.time || '?'} ${it.from || ''})。node ~/digest/item.mjs ${it.id} と元のメッセージを読み直して、新しい返信などで変わった点と対応案を教えてください。`;
// 待ち(wait.mjs)が成立していれば、その知らせと頼まれていたことを送る(2026-10-23)。送ったら told を付ける
const waitNote = it => it.wait && it.wait.fired && !it.wait.told ? `待っていた条件が成立しました(${it.wait.why})。頼まれていたこと: ${it.wait.task}\nnode ~/digest/item.mjs ${it.id} と関係するメールなどを読んで、進めてください。` : '';
const toldWait = id => fetch(BASE + 'wait-told', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ id }) }).then(() => { ITEMS[id].wait.told = true; });
async function waitPrompt(sid, btn) {
  // Claude Code の入力欄が出るまで待つ(最大90秒)
  for (let i = 0; i < 90; i++) {
    await sleep(1000);
    const sc = await A.screen(sid).catch(() => null);
    if (sc && /for shortcuts|bypass permissions|❯/.test(sc.text || '')) { await sleep(1500); return; }
  }
}
async function saveSession(id, session) {
  const r = await fetch(BASE + 'session', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ id, session }) });
  if (!r.ok) throw new Error(L('mail.could_not_save_in_digest', { x: r.status }));
}
async function claude(id, btn, prepareOnly = false) {
  const it = ITEMS[id]; let label0 = btn.textContent, claimed = false; btn.disabled = true;
  try {
    let resume = '';
    if (it.session) {
      // 既にあるセッションがまだ生きていればそれを開くだけ
      const { sessions } = await A.sessions();
      const m = sessions.find(s => s.id === it.session.id);
      // 生きているかは liveSession と同じ見方(アーカイブ済みは生きていないとみなし、続きから。67)
      if (m && m.alive !== false && !m.archived && !gone(it.session)) {
        const wn = waitNote(it);
        if (wn || it.session.seen !== sig(it)) {
          await A.send(m.id, wn || updateNote(it));
          await saveSession(id, { ...it.session, seen: sig(it) });
          if (wn) await toldWait(id);
        }
        if (!prepareOnly) await A.open(m.id);
        return;
      }
      // 終わっていたら同じ会話を「続きから」で起動し直す
      resume = (m && m.claude_session_id) || it.session.claude_session_id || '';
      if (!resume && !await popConfirm(L('mail.earlier_session_ended_conversation'))) return;
    }
    // 作る前に予約する(2026-12-04 不具合: autostart と同時に作って1つの項目にセッションが2つ)。その間にほかで付いていればそれを開く
    const cl = await fetch(BASE + 'claim', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ id, known: (it.session && it.session.id) || '' }) })
      .then(async r => ({ status: r.status, j: await r.json().catch(() => ({})) })).catch(e => ({ status: 0, j: { error: e.message } }));
    if (cl.status === 409 && cl.j.has) { it.session = cl.j.has; popToast(L('mail.session_made_meanwhile')); if (!prepareOnly && !gone(cl.j.has)) await A.open(cl.j.has.id); return; }
    if (cl.status === 409) {
      popToast(L('mail.session_being_prepared'));
      if (cl.j.held) return refreshItem(id);
      // Autostart or another page owns the claim. Observe its save without retrying or navigating.
      for (const delay of [500, 1000, 2000, 4000, 8000, 15000]) {
        await sleep(delay);
        if (!ITEMS[id] || ITEMS[id].held) return;
        const reply = await fetch(BASE + 'row?json=1&id=' + encodeURIComponent(id) + LQ,
          { cache: 'no-store' }).catch(() => null);
        if (reply?.status === 404) return refreshItem(id);
        if (!reply?.ok) continue;
        const row = await reply.json().catch(() => null);
        if (row?.item?.id === id && row.item.session && !gone(row.item.session)) return refreshItem(id);
      }
      return;
    }
    if (cl.status !== 200) return popToast(L('mail.failed_x', { x: cl.status }), true);
    claimed = true;
    const label = String(it.title || '').slice(0, 40).replace(/[\uD800-\uDBFF]$/, '') || 'mail';
    // group: digest で aiza の「📨 Digest」の欄に入る。アーカイブした前のセッションから続けるときは replace_session で履歴を引き継ぐ
    const old = it.session && it.session.archived ? it.session.id : '';
    // 1通目(新規なら項目の内容、続きからなら変わっていたときの知らせ)は aiza が Claude の起動を待って送る(2026-11-05)。
    // 前はこのページが待って送っていたので、待っている間に別のセッションを開くと届かなかった
    const wn = waitNote(it);
    const firstText = r => !r ? [contextOf(it), wn].filter(Boolean).join('\n') : (wn || (it.session && it.session.seen === sig(it) ? '' : updateNote(it)));
    // 続きからは、上の A.cont(aiza の /digest/continue: autostart の continue・見張りと同じ1本の道、2026-12-04 利用者)。
    // ページからはパスキーを通し、箱から作る数の上限(1時間 10 件)は使わない。下の start は前のセッションが aiza に残っていないときだけ
    const start = r => A.start({ preset: SESSION.preset, label, cwd: SESSION.cwd, resume: r, cols: 100, rows: 40, group: SESSION.group, ...(r && old ? { replace_session: old } : {}), ...(firstText(r) ? { initial_message: firstText(r) } : {}) });
    let meta;
    // 前のセッションがあれば、まず1本の道で続ける(動いていればそれへ・止まった・アーカイブ中なら戻して同じ会話で再開。
    // 1通目もそちらが送る)。前のセッションが aiza に残っていない(404)ときだけ、下の resume で始める
    if (it.session && it.session.id) {
      try {
        const r = await A.cont(it.session.id, firstText(true) || '');
        if (r && r.id) meta = { id: r.id, claude_session_id: r.claude_session_id || resume || '', viaCont: true };
      } catch (e) { if (e.unlockRequired || !/404|no such|not a session/i.test(e.message)) throw e; }
    }
    if (!meta) try { meta = await start(resume); }
    catch (e) {
      // この会話はもう別のセッションで動いている(aiza が二重の起動を断る。2026-11-04): そちらを使う
      if (e.runningSession) { meta = { id: e.runningSession, claude_session_id: resume, reused: true }; }
      else {
      // 会話ログが見つからないなどで続きから始められないときは、新しく始めるか聞く(2026-10-11)
      if (!resume || !await popConfirm(L('mail.could_not_continue_earlier_conversation', { x: e.message }))) throw e;
      resume = ''; meta = await start('');
      }
    }
    await saveSession(id, { id: meta.id, claude_session_id: meta.claude_session_id || resume || '', created: new Date().toISOString(), seen: sig(it) });
    claimed = false;       // 付けた(サーバーが予約を外した)
    // 新規なら1通目を、続きからなら前回から変わっていたときだけ更新の知らせを送る
    // 待ちが成立していれば、更新の知らせの代わりにその知らせを送る(新規なら1通目に足す)
    // 動いていた別のセッションを使うとき(409)は、1通目はここから送る
    const text = meta.viaCont ? firstText(true) : firstText(resume);
    if (text && meta.reused) { await waitPrompt(meta.id); await A.send(meta.id, text); }
    if (text && wn) await toldWait(id);
    // 起動したら画面は移らず、ボタンを「AIを開く」に変えるだけ(急に切り替わると割り込みになる。2026-10-30 ユーザー依頼)。開くのはもう一度押したとき
    it.session = { id: meta.id, claude_session_id: meta.claude_session_id || resume || '', seen: sig(it) }; label0 = L('mail.open_ai');
  } catch (e) { popToast(L('mail.could_not_prepare_claude_session', { x: e.message }), true); throw e; }
  finally {
    if (claimed) fetch(BASE + 'claim-release', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ id }) }).catch(() => {});
    btn.disabled = false; btn.textContent = label0;
    if (!claimed && it.session && !gone(it.session)) await refreshItem(id);
  }
}

// ページで既決にした項目に生きている Claude セッションがあれば、止めずに「作業を終えたら既決にしてよいか決めて」と伝える(2026-11-07 ユーザー依頼)。
// Claude が set-status で既決にすれば今までどおり片付けて止まりアーカイブ、未決に戻せば項目は未決の欄に戻る
// 片付け済み(AI座 でアーカイブ)。欄は archived、前の deleted も同じ(lib.mjs の gone)
const gone = s => !!(s && (s.archived || s.deleted));
const liveSession = async it => { if (!it.session || gone(it.session)) return null;
  const { sessions } = await A.sessions();
  return sessions.find(s => s.alive !== false && !s.archived && (s.id === it.session.id || (it.session.claude_session_id && s.claude_session_id === it.session.claude_session_id))) || null; };
const doneAskText = id => `利用者がまとめページでこの項目(${id})を既決にしました。今している作業があれば、そのまま最後まで続けてください。終わったら既決にしてよいか判断し、よければ CLAUDE.md の 5 のとおり set-status で既決にして片付けてください。まだ対応やユーザーの判断が要るなら node ~/digest/set-status.mjs ${id} 未決 "<理由>" で未決に戻し、理由を伝えてください(ページの未決の欄に戻ります)。`;
async function askDone(id, sid) { await A.send(sid, doneAskText(id)); }

// 既決になった項目の aiza セッションを止めてアーカイブする(2026-10-17 ユーザー依頼)。
// stop は Claude に Ctrl+C を2回送って会話ログを書き終えさせる。group が digest のアーカイブ済みは aiza のどの一覧にも出ない(the deployment notes)。
// 既決の項目の「AIで続きから」は resume と replace_session で開き、チャットの履歴を引き継ぐ(元のセッションは aiza が消す)。
// 箱のサーバーは aiza のログインを持たないので、ページ(本人のブラウザ)が /agents/api を叩く。
// ページを開いたときと、ボタンで既決にしたときに走る。起動された Claude が set-status で既決にした分も、次に開いたときに片付ける。
// パスキーはタップからしか始められないので、開いたときは解錠なしで試し、鍵が掛かっていたら残りの件数のボタンを出す
// (2026-10-19 ユーザー指摘。開いたときの解錠が通らず、Claude が既決にした分が残っていた)。
// tap(タップから呼ぶとき)は解錠してから続ける。ボタンで既決にしたときは、ついでに残っている分も全部片付ける。
async function cleanupSessions(only, tap) {
  // Claude の確認待ち(doneAsk)は、セッションがもう動いていないときだけ普通の既決として片付ける
  const asked = Object.values(ITEMS).filter(i => i.status === '既決' && i.doneAsk && i.session && !gone(i.session) && (!only || i.id === only));
  for (const it of asked) { if (await liveSession(it).catch(() => true)) continue;
    await fetch(BASE + 'status', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ id: it.id, status: '既決' }) }); delete it.doneAsk; }
  const ids = Object.values(ITEMS).filter(i => i.status === '既決' && !i.doneAsk && i.session && !gone(i.session) && (!only || i.id === only)).map(i => i.id);

  for (const [n, id] of ids.entries()) {
    try {
      const sid = ITEMS[id].session.id;
      // 止めるのは AI座 が静かになってから(stop-later)。止まっているセッションではエラーになるので無視して、アーカイブへ進む
      await A.stopLater(sid, tap).catch(e => { if (e.unlockRequired) throw e; console.warn('session stop-later', id, e.message); });
      await A.archive(sid, tap);
    } catch (e) {
      if (e.unlockRequired) return ids.length - n;
      if (!/^404$|not found|no such/i.test(e.message)) { console.warn('session archive failed', id, e); continue; }
    }
    const saved = await fetch(BASE + 'session-deleted', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ id, archived: true }) });
    await refreshItem(id);
    if (!saved.ok) throw new Error(failMsg(saved.status));
  }
  return 0;
}
async function cleanupTap(btn) {
  btn.disabled = true; btn.textContent = L('mail.stopping_archiving');
  try { await cleanupSessions(null, true); btn.parentNode.remove(); }
  catch (e) { btn.disabled = false; btn.textContent = L('mail.failed_x_press_again', { x: e.message }); }
}
cleanupSessions().then(left => {
  if (left) document.querySelector('h1').insertAdjacentHTML('afterend', `<div class="run"><button data-on='["cleanupTap"]'>${L('mail.stop_archive_n_claude_sessions', { n: left })}</button></div>`);
}).catch(e => console.warn(e));
// 項目の印([data-label]。読む先の絵文字)を icons.js の絵にする(2026-12-16、利用者)。
// 描くのはこちらで付けた [data-label] だけ(メールの題・要約など書かれた文には触れない)。行は後から差し替わるので、入ったものを見て描く
{
  const paint = root => { if (!window.aizaIcons || !root.querySelectorAll) return;
    for (const el of [root, ...root.querySelectorAll('[data-label]')]) if (el.dataset && el.dataset.label && !el.dataset.painted) { el.dataset.painted = '1'; el.innerHTML = window.aizaIcons.labelHTML(el.dataset.label); }
    // 自分の言葉のボタンの絵文字(🔗 同じ件にまとめる など)も絵に。書かれた文(題・要約)は対象外
    for (const b of [root, ...root.querySelectorAll('button')]) if (b.tagName === 'BUTTON' && !b.dataset.painted) { b.dataset.painted = '1'; if (!b.children.length) window.aizaIcons.setLabel(b, b.textContent); } };
  paint(document.body);
  new MutationObserver(ms => { for (const m of ms) for (const n of m.addedNodes) if (n.nodeType === 1) paint(n); }).observe(document.body, { childList: true, subtree: true });
}
