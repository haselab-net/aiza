// 「AIで対応」のセッションが自分で項目を既決にしたとき、返答を終えたところでそのセッションを止めてアーカイブする(2026-10-21 ユーザー依頼)。
// 待ちはAI座の定期同期が待ちフォルダに移し、静かになってから止める(2026-10-25 ユーザー依頼。成立したら「AIで続きから」で同じ会話を再開する)。
// ページから既決にしたときは client.js(cleanupSessions)が aiza API の stop・archive を叩くが、箱の中からは aiza のログインもパスキーも無いので、こちらは
// (2つの道があるのは意図的。2026-12-04 の見直し 70: 箱に aiza のログインを置かないため)
//   アーカイブ: ~/.aiza/<自分の aiza id>/archive-on-exit に空のファイルを置く。aiza が終了を記録するときにアーカイブして印を消す(サーバー文書 the deployment notes)。
//               meta.json は aiza が書くので触らない(最初は直接書く作りだったが、root 側が印の口を足した)
//   止める  : ~/.aiza/<id>/stop-later を置く。AI座 がすぐアーカイブし、10 分静かなら止める(その間に文・talkto が来たら止めない。2026-12-09)
// 返答の途中で止めないよう、Claude Code の Stop フック(~/digest/.claude/settings.json)が返答の終わりに run を起こす。
//   request <item id> [done|wait]  set-status.mjs が既決にしたとき(done)・wait.mjs set が待ちを付けたとき(wait)に呼ぶ。
//                      今のセッションがその項目の会話なら、終了の依頼を置く(後の依頼が前のものを置き換える)
//   hook               Stop フック。まだ動かしていない依頼があれば run を切り離して起動する(フックが返ってから止めるため)
//   run <依頼ファイル> items.json の session に deleted・archived を付け(ページが二度片付けない・続きからが replace_session になる)、印を置いて止める
// 既決はアーカイブと停止、待ち・寝かせは停止だけを返答の終わりに依頼する(2026-12-05 利用者)。WAIT_MS(既定 0)を環境で与えたときだけ待ち、
//   その間に利用者がセッションに送ったら(aiza の events.jsonl の user_message)止めるのをやめ、既決になったらすぐ止める
import fs from 'fs'; import os from 'os'; import { spawn } from 'child_process';
import { saveItems, loadItems, withItemsLock, nowJst } from './lib.mjs';
import { DATA } from './conf.mjs';
const HOME = os.homedir(), DIR = `${DATA}/end-requests`, DB = `${DATA}/items.json`, LOG = `${DATA}/session-end.log`;
const log = m => fs.appendFileSync(LOG, `${new Date().toISOString()} ${m}\n`);
const load = () => loadItems(); // 初めての箱では items.json がまだ無い
const sleep = ms => new Promise(r => setTimeout(r, ms));
const alive = pid => { try { process.kill(pid, 0); return true; } catch { return false; } };
const [cmd, arg, kindArg] = process.argv.slice(2);
const WAIT_MS = Number(process.env.DIGEST_END_WAIT_MS) || 0, POLL_MS = Number(process.env.DIGEST_END_POLL_MS) || 5e3;
const SNOOZE_LOOK_MS = Number(process.env.DIGEST_SNOOZE_LOOK_MS) || 20e3;   // 返答の終わりから AI座 が状態の行を読むまで
const readReq = f => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch { return null; } };

if (cmd === 'request') {
  const csid = process.env.CLAUDE_CODE_SESSION_ID, pid = Number(process.env.CLAUDE_PID);
  const it = load().items.find(x => x.id === arg);
  // 定期チェックやほかの作業フォルダの Claude、ターミナルから set-status したときは何もしない
  // aiza の id は今のセッションのもの(灰色のドットから続きで開くと id が変わり、items.json は古い id のまま)
  const aiza = /\/\.aiza\/([\w-]+)\/outbox$/.exec(process.env.AIZA_OUTBOX || '')?.[1];
  if (!csid || !pid || !aiza || !it || !it.session || it.session.claude_session_id !== csid) process.exit(0);
  fs.mkdirSync(DIR, { recursive: true });
  const kind = kindArg === 'done' || kindArg === 'wait' ? kindArg : it.status === '既決' ? 'done' : 'wait';
  fs.writeFileSync(`${DIR}/${csid}.json`, JSON.stringify({ item: arg, csid, pid, aiza, kind, at: new Date().toISOString() }));
  console.log(kind === 'done' ? 'このセッションは返答を終えたあと停止・アーカイブします(続きはまとめページの「AIで続きから」)'
    : 'このセッションは「新着まとめ」の「待ち」に移り、静かになってから停止します(待ちが成り立てば AI座 が続きから起こします。まとめページの「AIで続きから」でも)');
}
else if (cmd === 'hook') {
  let input = ''; for await (const c of process.stdin) input += c;
  const csid = (() => { try { return JSON.parse(input).session_id; } catch { return ''; } })();
  const f = `${DIR}/${csid}.json`, req = csid && readReq(f);
  // 待っている依頼(hooked)は、利用者とのやりとりの返答の終わりで数え直さない
  if (req && !req.hooked) {
    fs.writeFileSync(f, JSON.stringify({ ...req, hooked: new Date().toISOString() }));
    spawn(process.execPath, [process.argv[1], 'run', f], { detached: true, stdio: 'ignore' }).unref();
  } else if (csid && !req) {
    // 依頼の無い返答の終わり: 項目の会話なら、AI座 がこの返答の「状態: 寝かせ」を読んだかを少し後で見る(snooze。2026-12-05 利用者)
    const pid = Number(process.env.CLAUDE_PID), aiza = /\/\.aiza\/([\w-]+)\/outbox$/.exec(process.env.AIZA_OUTBOX || '')?.[1];
    const it = load().items.find(x => x.session && x.session.claude_session_id === csid);
    if (it && pid && aiza) {
      fs.mkdirSync(DIR, { recursive: true });
      const at = new Date().toISOString();
      fs.writeFileSync(f, JSON.stringify({ item: it.id, csid, pid, aiza, kind: 'snooze', at, hooked: at }));
      spawn(process.execPath, [process.argv[1], 'run', f], { detached: true, stdio: 'ignore' }).unref();
    }
  }
}
else if (cmd === 'run') {
  const req = readReq(arg); if (!req) process.exit(0);
  const mine = () => { const r = readReq(arg); return r && r.at === req.at; };   // 新しい依頼に置き換わっていない
  const drop = () => { if (mine()) fs.unlinkSync(arg); };
  if (req.kind === 'snooze') {
    // AI座 が返答の状態の行を task.json に書くのを待って読む。寝かせでなければ何もしない
    await sleep(SNOOZE_LOOK_MS);
    if (!mine()) process.exit(0);
    let task = null; try { task = JSON.parse(fs.readFileSync(`${HOME}/.aiza/${req.aiza}/task.json`, 'utf8')); } catch {}
    if (!task || task.state !== 'snooze' || !(Number(task.until) > Date.now() / 1000)) { drop(); process.exit(0); }
    const set = await withItemsLock(() => {
      const d = load(), it = d.items.find(x => x.id === req.item);
      if (!it || it.held || (it.session && it.session.claude_session_id !== req.csid)) return null;
      if (it.wait && !it.wait.fired) return 'had';                             // 待ちはもう付いている(wait.mjs set の依頼が来るはず)
      // 期限の日時(JST)の待ち。成り立つと未決に戻り、セッションは期限に AI座 が起こす(autostart は起こさない、wait.from snooze)
      it.wait = { at: new Date(Number(task.until) * 1000 + 9 * 3600e3).toISOString().slice(0, 16), task: 'このセッションが寝かせにした期限。来たら続きを確かめる', set: nowJst(), from: 'snooze' };
      if (it.status === '既決') it.status = '未決';
      it.changed = new Date().toISOString();
      saveItems(d, { by: 'auto', why: 'snooze', locked: true });
      return 'set';
    });
    if (!set) { drop(); process.exit(0); }
    log(`${req.item}: 寝かせなので待ちの欄へ(${set})。待ちと同じく止める`);
    req.kind = 'wait';
  }
  if ((req.kind || 'done') === 'wait') {
    const since = Date.parse(req.hooked || req.at) / 1000, until = Date.now() + WAIT_MS;
    const sent = () => { try { return fs.readFileSync(`${HOME}/.aiza/${req.aiza}/events.jsonl`, 'utf8').split('\n').some(l => { try { const e = JSON.parse(l); return e.type === 'user_message' && e.ts > since; } catch { return false; } }); } catch { return false; } };
    for (;;) {
      if (!mine()) process.exit(0);                                       // 新しい依頼(また待ち・既決)が数え直す
      const it = load().items.find(x => x.id === req.item);
      if (it && it.status === '既決') { log(`${req.item}: 待ちの間に既決になったので、すぐ止める`); break; }
      if (sent()) { drop(); log(`${req.item}: 待ちの間に利用者が送ったので止めない`); process.exit(0); }
      if (Date.now() >= until) break;
      await sleep(Math.min(POLL_MS, Math.max(0, until - Date.now())));
    }
  }
  drop();
  const d = load(), it = d.items.find(x => x.id === req.item);
  // 返答を待つあいだに本人が既決を外した・待ちを外したら止めない
  if (!it || !(it.status === '既決' || (it.wait && !it.wait.fired))) { log(`${req.item}: 既決でも待ちでもなくなったので止めない`); process.exit(0); }
  // pid の使い回しに備えて、その pid が同じ会話の claude かを確かめる
  // ps -o args= はフックが受け継いだ COLUMNS の幅で切るので、末尾の --resume <会話id> が落ちる。/proc の cmdline を読む
  let args = ''; try { args = fs.readFileSync(`/proc/${req.pid}/cmdline`, 'utf8').split('\0').join(' '); } catch {}
  if (!/claude/.test(args) || !args.includes(req.csid)) { log(`${req.item}: pid ${req.pid} が会話 ${req.csid} の claude ではない`); process.exit(0); }
  const dir = `${HOME}/.aiza/${req.aiza}`;
  if (!fs.existsSync(`${dir}/meta.json`)) { log(`${req.item}: ${dir} が aiza のセッションではない`); process.exit(0); }
  // Neither archive-on-exit nor stop-later is safe for waits. Both archive
  // and unlink the conversation. Use the quiet-stop-only request instead.
  if (it.status !== '既決') {
    try { fs.writeFileSync(dir + '/stop-later-only', '', { flag: 'wx', mode: 0o600 }); }
    catch (e) { if (e.code !== 'EEXIST') throw e; }
    process.exit(0);
  }
  it.session = { ...it.session, id: req.aiza, archived: new Date().toISOString() }; delete it.session.deleted;
  saveItems(d, { by: 'auto' });
  // 止めるのは AI座 に任せる(2026-12-09 利用者): stop-later の印を置くと、
  // AI座 がすぐアーカイブし、10 分なにも無ければ止める。その間に利用者の文や talkto が来たら止めない。
  // 前はここで SIGINT×2 を送っていたので、既決のすぐ後に talkto で起こしたセッションが、次の返答の終わりでまた止められた。
  fs.writeFileSync(`${dir}/archive-on-exit`, '');
  fs.writeFileSync(`${dir}/stop-later`, JSON.stringify({ item: req.item, csid: req.csid, at: new Date().toISOString() }));
  log(`${req.item}: aiza ${req.aiza} に stop-later を置いた(AI座 がアーカイブし、しばらく静かなら止める)`);
}
else { console.error('usage: session-end.mjs request <item id> | hook | run <file>'); process.exit(2); }
