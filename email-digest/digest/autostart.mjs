// 未決の項目に、クリックを待たずに Claude セッションを起動する(2026-11-07 ユーザー依頼)。
// aiza の notify リスナーの POST /sessions(箱からだけ通る。preset・cwd・group は固定、生きている箱発のセッション 8 件・1時間 10 件まで。サーバー文書 aiza)を使う。
// 1通目はページの「AIで対応」と同じ「新着まとめの項目 <id>「<題>」に対応したいです。」で、aiza が入力欄を待って送る。
// 対象(2026-11-17 ユーザー)。成立前の待ちがあれば、ここで成立させて(理由「スレッドに新しいメッセージ」)1通目に待ちの条件と task を入れる
//   - 待ちが成立してまだ伝えていない(wait.fired・told なし)→ session があれば同じセッション、無ければ新しく起こし、1通目に task を入れる
//   - session が無い未決・byUser なし・成立前の待ちなしで、まだ試していない(autoStart なし、429 と通信の失敗は次の回に再試行)もの
// 使い方: node ~/digest/autostart.mjs [--max N] [--dry] [--id <項目id> [--retry]] [--sure]   run-check.sh・quick-check.sh が add の後に呼ぶ
import fs from 'fs'; import { notifyUrl, fromMe, nowJst, notify, notifyNotWoken, saveItems, withItemsLock, claimItem, releaseClaim, loadItems,
  sig, RESUME_WAIT, RESUME_MISS, newer, pending, replyWake as replyWakeBy, waitWake, fresh, untold, mergeKey, mergeWake, wakeDue, retryDue } from './lib.mjs'; import { DATA, conf } from './conf.mjs';
const DB = `${DATA}/items.json`;
const load = () => loadItems(); // 初めての箱では items.json がまだ無い
const ME = `auto:${process.pid}`;     // 予約の持ち主(autostart はプロセスごと)
// fired: この保存で待ちが成立したときの理由(lib.mjs の記録)。成立させない保存は null(B#38、2026-12-05: 前はどの保存も「返信」だった)
const save = (d, locked, fired = null) => saveItems(d, { by: 'auto', fired, locked });
const arg = k => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : null; };
const MAX = Number(arg('--max') || 5), DRY = process.argv.includes('--dry'), ONLY = arg('--id');
// client.js と同じもの(1通目・seen の印)
const context = it => `新着まとめの項目 ${it.id}「${it.title}」に対応したいです。`;
const updateNote = it => `この項目(${it.id})は前回から更新されています(最新 ${it.time || '?'} ${it.from || ''})。node item.mjs ${it.id} と元のメッセージを読み直して、新しい返信などで変わった点と対応案を教えてください。`;
// 続き(2026-11-10 ユーザー依頼):
// 前のセッションがある項目に、それより新しい返信が来たら(add.mjs の開き直し・同じ話のまとめ)、aiza に continue で前のセッションを渡す。
// 動いていればそこへ知らせを送り、終わって(アーカイブされて)いれば同じ id・同じ会話で再開して知らせを送る(the deployment notes)
// --sure: 突き合わせ(match.mjs)の直後、Claude より前に呼ぶ。チャットで本人宛てか機械で分からない返信(forMe が無い)は Claude の判断を待つ
const SURE = process.argv.includes('--sure');
// --retry: --id の項目の試し直し(wait.mjs の tick)。起こす理由がまだあるときだけ
const RETRY = process.argv.includes('--retry');
const replyWake = i => replyWakeBy(i, SURE);
// 同じ件にまとめた(2026-12-04 利用者、merge.mjs): まとめた先のセッションを起こし(無ければ新しく)、まとめた項目と前の会話の読み方を伝える
const mergeNote = it => `利用者が、同じ件として次の項目をこの項目(${it.id})にまとめました: ${untold(it).map(m => `${m.id}「${cut(String(m.title || '').replace(/[\s「」`]+/g, ' ').trim(), 30)}」`).join('、')}。`
  + `node ~/digest/item.mjs ${it.id} で両方の元のメッセージを、node ~/digest/item.mjs <まとめた項目の id> --talk で前のセッションの会話を読み、要点を引き継いで進めてください。返信が両方の相手に要るかも確かめてください。`;
// 同じ項目にセッションを2つ作らない(2026-12-04 不具合: 定期チェックの autostart と、ページの「AIに渡す」などから裏で走る autostart・
// ページの「AIで対応」が同時に動くと、どれも同じ項目にまだセッションが無いと見て2つ作り、後から保存した方が項目の記録を上書きした。
// 11/27・12/02・12/04 に起きた)。項目ごとに、items.json の錠(lib.mjs の withItemsLock、flock)の中で読み直して予約し(claimItem)、
// 作った後に錠の中で付ける。予約がある・その間にセッションが付いた・変わった項目は作らない
// 保留中の項目(held)は起こさない(本人が「Claudeに渡す」を選ぶまで)
// 起こす理由(autoStart.why・run.log・記録の session の cause。B#38): 返信・待ちの成立・まとめた・新しい未決・--id で頼まれた
const causeOf = i => replyWake(i) ? 'reply' : waitWake(i) ? 'wait' : mergeWake(i) ? 'merge' : fresh(i) ? 'new' : 'asked';
const want = load().items.filter(i => ONLY ? !i.held && i.id === ONLY && (!RETRY || retryDue(i)) : wakeDue(i, SURE));
// 1通目に足す待ちの文。成立前の待ちに返信が来たときと、条件・日時で成立したとき
// 1通目は 500 字まで(aiza)。長い条件・task は切る(全文は item.mjs の wait)
const cut = (t, n) => { const a = [...String(t || '')]; return a.length > n ? a.slice(0, n - 1).join('') + '…' : a.join(''); };
const when = w => [w.at && '日時: ' + w.at.replace('T', ' '), w.cond && '条件: ' + cut(w.cond, 80)].filter(Boolean).join('、');
const waitNote = (it, byReply) => byReply
  ? `待っていた件です(${when(it.wait)}、頼まれていたこと: ${cut(it.wait.task, 100)})。新しいメッセージを読み、待ちを外すか(wait.mjs clear)、続けて待つか(wait.mjs set で付け直す)を決めてください。`
  : `待っていた条件が成立しました(${cut(it.wait.why, 80)})。頼まれていたこと: ${cut(it.wait.task, 100)}\nnode ~/digest/item.mjs ${it.id} と関係するメールなどを読んで、進めてください。`;
const url = (notifyUrl() || '').replace(/\/notify$/, '/sessions');
if (!/\/sessions$/.test(url)) { console.error('autostart: 設定の notifyUrl から送り先が分からない'); process.exit(1); }
const ts = () => new Date().toISOString();
const post = async body => {
  const r = await fetch(url, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body), signal: AbortSignal.timeout(30000) });
  return { status: r.status, j: await r.json().catch(() => ({})) };
};
for (const w0 of want.slice(0, MAX)) {
  if (DRY) { console.log('dry', w0.id, w0.session ? 'continue ' + w0.session.id : 'new', replyWake(w0) && pending(w0) ? 'wait-by-reply' : waitWake(w0) ? 'wait' : ''); continue; }
  // 錠の中で読み直して予約する(成立前の待ちに返信が来たものは、ここで成立させる)
  const known = (w0.session && w0.session.id) || '';
  let fired = null;
  const got = await withItemsLock(() => {
    const d = load(), it = d.items.find(x => x.id === w0.id);
    if (!it || it.held) return { skip: '消えた・保留になった' };
    if (RETRY && !retryDue(it)) return { skip: '起こす理由がもう無い' };
    const c = claimItem(w0.id, ME, { ttl: 180, known });
    if (!c.ok) return { skip: c.busy ? `ほか(${c.busy})がセッションを用意している` : c.gone ? '消えた' : 'その間にセッションが付いた・変わった' };
    const cause = causeOf(it);
    if (replyWake(it) && pending(it)) {
      it.wait.fired = nowJst(); it.wait.why = `スレッドに新しいメッセージ(${it.time || ''} ${it.from || ''})`; it.changed = new Date().toISOString();
      save(d, true, 'reply'); fired = it;
    }
    return { it: JSON.parse(JSON.stringify(it)), byReply: !!fired, cause };
  });
  if (got.skip) { console.log(`autostart ${w0.id}: ${got.skip}`); continue; }
  const it0 = got.it, cont = it0.session && it0.session.id, byReply = got.byReply, cause = got.cause;
  if (fired) await notify(fired);
  // 1通目は 500 字まで: まとめたことを先に(読み方の指示が切れないように)
  const mn = untold(it0).length ? mergeNote(it0) : '';
  const wn = [mn, it0.wait && it0.wait.fired && !it0.wait.told ? waitNote(it0, byReply) : ''].filter(Boolean).join('\n');
  const first = cont ? [mn, newer(it0) ? updateNote(it0) : '', wn.slice(mn.length).trim()].filter(Boolean).join('\n') : context(it0) + (wn ? '\n' + wn : '');
  if (!first) { console.log(`autostart ${it0.id}: 伝えることが無い`); continue; }
  const body = { preset: conf.session.preset, cwd: conf.session.cwd, group: conf.session.group, label: String(it0.title || '').slice(0, 40).replace(/[\uD800-\uDBFF]$/, '') || 'mail', cols: 100, rows: 40,
    initial_message: first.slice(0, 500), ...(cont ? { continue: cont } : {}) };
  let rec, paused = false;
  // この試しが伝えるもの(待ちの成立・まとめたこと)。前の試しと同じなら、数えた回数を引き継ぐ
  const about = { ...(it0.wait && it0.wait.fired && !it0.wait.told ? { wait: it0.wait.fired } : {}), ...(untold(it0).length ? { merge: mergeKey(it0) } : {}) };
  const a = it0.autoStart, before = a && a.tries && a.sig === sig(it0) && a.wait === about.wait && a.merge === about.merge ? a.tries : 0;
  let miss = before && a.miss || 0;
  try {
    let { status, j } = await post(body);
    if (status === 404 && cont) { // 前のセッションが aiza に残っていない: 新しく始める
      ({ status, j } = await post({ ...body, continue: undefined, initial_message: (context(it0) + (wn ? '\n' + wn : '')).slice(0, 500).replace(/[\uD800-\uDBFF]$/, '') }));
      if (status === 201) j.continued = 'lost';
    }
    if ((status === 201 || status === 200) && j.id) rec = { ok: true, how: j.continued || 'started', session: { id: j.id, claude_session_id: j.claude_session_id || '', created: ts(), seen: sig(it0), auto: true } };
    else {
      paused = status === 409 && /新着まとめは停止中/.test(j.error || '');
      rec = { ok: false, error: `${status} ${j.error || ''}${j.why ? ` (${String(j.why).replace(/\s+/g, ' ').slice(0, 120)})` : ''}`.trim(),
        // 新着まとめの停止中は、再び動いてからの定期チェックで(回数に数えない)
        retry: status === 429 || status >= 500 || paused };
      if (status === 409 && cont && 'retry' in j) {      // 再開できなかった(停止中の 409 には retry が無い)
        const tries = before + 1, w = j.retry === true ? RESUME_WAIT[tries - 1] : undefined;
        rec = { ...rec, tries, retry: !!w, ...(w ? { next: new Date(Date.now() + w).toISOString() } : { gaveUp: true }) };
      }
    }
  } catch (e) { rec = { ok: false, error: e.message, retry: true }; }
  // 試し直しの間に 429・5xx・通信の失敗が挟まっても、回数を忘れず、また間をあけて試す(RESUME_MISS まで)。停止中は時刻を付けず、数えない
  if (!rec.ok && rec.retry && !rec.tries && before) {
    if (!paused) miss++;
    rec = { ...rec, tries: before, ...(paused ? {} : miss > RESUME_MISS ? { retry: false, gaveUp: true } : { next: new Date(Date.now() + RESUME_WAIT[0]).toISOString() }) };
  }
  // 錠の中で付ける(予約はここで外す)
  let tell = false;
  await withItemsLock(() => {
  const d = load(), it = d.items.find(x => x.id === it0.id);
  if (!it) { releaseClaim(it0.id, ME); return; }
  if (rec.ok && (!it.session || cont)) it.session = rec.how === 'running' || rec.how === 'resumed' ? { ...it.session, ...rec.session, created: it.session.created || rec.session.created, resumed: ts(), deleted: undefined, archived: undefined } : rec.session;
  const waitTold = !!about.wait;
  it.autoStart = { at: ts(), why: cause, sig: sig(it0), ...about, ...(rec.ok ? { id: rec.session.id, how: rec.how } : { error: rec.error, retry: rec.retry, ...(rec.tries ? { tries: rec.tries } : {}), ...(rec.tries && miss ? { miss } : {}), ...(rec.next ? { next: rec.next } : {}) }) };
  // 1通目で待ちを伝えたので、続きから開いたときに client.js が重ねて送らない
  if (rec.ok && waitTold && it.wait) it.wait.told = ts();
  // まとめたことを伝えた(1通目に入れた分)
  if (rec.ok) for (const m of it.merged || []) if (!m.told && untold(it0).some(x => x.id === m.id)) m.told = ts();
  // 起こせなかった知らせは、1つの成立につき1回だけ(まとめ・返信で後からまた起こせなくても)
  if (rec.gaveUp && waitTold && it.wait && it.wait.fired === about.wait && !it.wait.told && it.wait.notWoken !== about.wait) { it.wait.notWoken = about.wait; tell = true; }
  save(d, true);
  releaseClaim(it0.id, ME);
  });
  console.log(`autostart ${it0.id} (${cause}): ${rec.ok ? rec.how + ' ' + rec.session.id : 'FAILED ' + rec.error}${rec.next ? `(${rec.tries}回目。${rec.next} より後に試し直す)` : ''}`);
  if (tell) await notifyNotWoken(it0, rec.error);
  if (!rec.ok && rec.error.startsWith('429')) break; // 上限。残りは次の回に
}
