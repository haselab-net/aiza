// ext/digest: starting the mail digest (2026-11-17, the user). The page /email/ shows when the box's digest is not
// there or not running (nginx's @email_off: email-off.html, a shell that loads
// this file): GET /agents/api/digest/setup lists the steps (the shared
// setup.mjs, which the box's Claude can run too) and each step not done yet
// gets its button. The logins are the member's own: Google's approval page and
// the box's browser screen (noVNC) are opened for them, never filled in.
// The same page shows inside aiza's 📨 overlay (an iframe of /email/).
(() => {
  "use strict";
  const t = window.t;

  /* i18n-begin */ window.aizaI18n.define({
    "digest.power.stop": {
      ja: "新着まとめを止める", en: "Stop the digest", "zh-CN": "停止新邮件汇总",
    },
    "digest.power.resume": {
      ja: "新着まとめを再開", en: "Resume the digest", "zh-CN": "恢复新邮件汇总",
    },
    "digest.power.confirm": {
      ja: "新着まとめを止めますか？ 再開するまで新着の取得と見張りが止まります。",
      en: "Stop the digest? Fetching and monitoring will pause until you resume.",
      "zh-CN": "停止新邮件汇总？在您恢复前不会再获取或监视新消息。",
    },
    "digest.power.close": {
      ja: "箱の共有画面を閉じる", en: "Close the shared screen", "zh-CN": "关闭共享屏幕",
    },
    "digest.power.recover": {
      ja: "共有画面はほかの作業でも使います。閉じる前に保存してください。処理が残るときは一度再開してから停止してください。",
      en: "Save your work before closing the shared screen. For remaining jobs, resume once and stop again.",
      "zh-CN": "关闭共享屏幕前请保存工作。若仍有进程，请恢复后再次停止。",
    },
    "digest.power.keep": {
      ja: "ログイン・設定・過去のまとめは残ります。手動で始めた別の作業や、ほかの作業と共用中のものは終了しません。",
      en: "Sign-ins, settings and past digests are kept. Separate manual tasks and resources in use by other tasks stay open.",
      "zh-CN": "保留登录、设置和以往摘要。不会关闭手动启动的其他任务或其他任务正在使用的共享资源。",
    },
    "digest.power.off": {
      ja: "新着まとめは停止中です。", en: "The digest is stopped.", "zh-CN": "新邮件汇总已停止。",
    },
    "digest.power.partial": {
      ja: "一部の処理が動いています。新着の会話や箱の共有画面が開いていれば、作業を保存して閉じ、停止を再試行してください。",
      en: "Some tasks are still running. Finish stopping the digest.",
      "zh-CN": "部分任务仍在运行。请完成停止操作。",
    },
    "digest.power.pending": {
      ja: "切り替え中です…", en: "Updating…", "zh-CN": "正在切换…",
    },
    "digest.power.unknown": {
      ja: "状態を確認できませんでした。画面を読み直してください。",
      en: "Could not confirm the status. Reload the page to check.",
      "zh-CN": "无法确认状态。请重新加载页面。",
    },
    // digest.setup
    "digest.setup.back_mail_digest": {
      ja: "新着まとめに戻る",
      en: "Back to the mail digest",
      "zh-CN": "返回新邮件汇总",
    },
    "digest.setup.can_also_ask_boxs_claude": {
      ja: "同じことは、箱の Claude に「新着まとめの準備を続けて」と頼んでもできます。",
      en: "You can also ask the box's Claude: \"continue setting up the mail digest\".",
      "zh-CN": "也可以对邮箱里的 Claude 说“继续准备新邮件汇总”。",
    },
    "digest.setup.choose_again": {
      ja: "使うものを選び直す",
      en: "Choose again",
      "zh-CN": "重新选择",
    },
    "digest.setup.choose_what_digest_reads_can": {
      ja: "新着まとめに読ませるものを選んでください。あとから変えられます。",
      en: "Choose what the digest reads. You can change it later.",
      "zh-CN": "请选择让汇总读取的内容。之后可以更改。",
    },
    "digest.setup.could_not_do_err": {
      ja: "できませんでした: {err}",
      en: "Could not do it: {err}",
      "zh-CN": "无法完成: {err}",
    },
    "digest.setup.could_not_load_err": {
      ja: "読み込めませんでした: {err}",
      en: "Could not load: {err}",
      "zh-CN": "无法读取: {err}",
    },
    "digest.setup.could_not_turn_on_err": {
      ja: "動かせませんでした: {err}",
      en: "Could not turn it on: {err}",
      "zh-CN": "无法启动: {err}",
    },
    "digest.setup.done": {
      ja: "済んだ",
      en: "Done",
      "zh-CN": "已完成",
    },
    "digest.setup.e_g_yamada": {
      ja: "例: 山田",
      en: "e.g. Yamada",
      "zh-CN": "例：山田",
    },
    "digest.setup.email_box_no_mail_digest": {
      ja: "この箱にはまだ新着まとめがありません。",
      en: "Your Email box has no mail digest yet.",
      "zh-CN": "你的邮箱中还没有新邮件汇总。",
    },
    "digest.setup.log_in_again": {
      ja: "ログインし直す",
      en: "Log in again",
      "zh-CN": "重新登录",
    },
    "digest.setup.log_in_boxs_browser": {
      ja: "(箱のブラウザでログイン)",
      en: "(log in with the box's browser)",
      "zh-CN": "（在邮箱的浏览器中登录）",
    },
    "digest.setup.log_in_google": {
      ja: "Google でログイン",
      en: "Log in with Google",
      "zh-CN": "用 Google 登录",
    },
    "digest.setup.logged_in": {
      ja: "ログインできた",
      en: "Logged in",
      "zh-CN": "已登录",
    },
    "digest.setup.logged_out": {
      ja: "ログインが切れています",
      en: "Logged out",
      "zh-CN": "登录已失效",
    },
    "digest.setup.mail_digest": {
      ja: "📨 新着まとめ",
      en: "📨 Mail digest",
      "zh-CN": "📨 新邮件汇总",
    },
    "digest.setup.mail_digest_off": {
      ja: "新着まとめは止まっています。",
      en: "The mail digest is off.",
      "zh-CN": "新邮件汇总已停止。",
    },
    "digest.setup.mail_digest_on": {
      ja: "新着まとめは動いています。",
      en: "The mail digest is on.",
      "zh-CN": "新邮件汇总正在运行。",
    },
    "digest.setup.name_digest_calls": {
      ja: "まとめの中で自分を指す名前",
      en: "The name the digest calls you",
      "zh-CN": "汇总中称呼你的名字",
    },
    "digest.setup.open_boxs_screen": {
      ja: "箱の画面を開く",
      en: "Open the box's screen",
      "zh-CN": "打开邮箱的画面",
    },
    "digest.setup.open_in_boxs_browser": {
      ja: "箱のブラウザで開く",
      en: "Open in the box's browser",
      "zh-CN": "在邮箱的浏览器中打开",
    },
    "digest.setup.open_in_boxs_screen": {
      ja: "箱の画面で開く",
      en: "Open in the box's screen",
      "zh-CN": "在邮箱的画面中打开",
    },
    "digest.setup.open_in_browser": {
      ja: "このブラウザで開く",
      en: "Open in this browser",
      "zh-CN": "在此浏览器中打开",
    },
    "digest.setup.open_tutorial": {
      ja: "チュートリアルを開く",
      en: "Open the tutorial",
      "zh-CN": "打开教程",
    },
    "digest.setup.opening_some_tens_seconds_when": {
      ja: "開いています…(箱を起動するときは数十秒)",
      en: "Opening… (some tens of seconds when the box has to start)",
      "zh-CN": "正在打开…(需要启动邮箱时要几十秒)",
    },
    "digest.setup.set_up": {
      ja: "この内容で準備する",
      en: "Set it up",
      "zh-CN": "按此准备",
    },
    "digest.setup.set_up_again": {
      ja: "もう一度準備する",
      en: "Set up again",
      "zh-CN": "重新准备",
    },
    "digest.setup.setting_up": {
      ja: "準備しています…",
      en: "Setting up…",
      "zh-CN": "正在准备…",
    },
    "digest.setup.turn_mail_digest_on": {
      ja: "▶ 新着まとめを動かす",
      en: "▶ Turn the mail digest on",
      "zh-CN": "▶ 启动新邮件汇总",
    },
    "digest.setup.turn_on_anyway": {
      ja: "残りがあっても動かす",
      en: "Turn it on anyway",
      "zh-CN": "仍然启动",
    },
    "digest.setup.turning_on_takes_some_tens": {
      ja: "動かしています…(箱の中で動き出すまで数十秒)",
      en: "Turning it on… (it takes some tens of seconds to start in the box)",
      "zh-CN": "正在启动…(在邮箱中启动需要几十秒)",
    },
    "digest.setup.user_no_email_box": {
      ja: "この利用者には Email の箱がありません。",
      en: "This user has no Email box.",
      "zh-CN": "此用户没有 Email 箱。",
    },
    "digest.setup.what_left_log_in_yourself": {
      ja: "準備の残り。ログインは本人がします(パスワードはここに入れません)。",
      en: "What is left. You log in yourself (no password goes in here).",
      "zh-CN": "剩余的准备。登录由你自己完成（密码不在这里输入）。",
    },
    "digest.setup.within_5_minutes_approve_google": {
      ja: "5分以内に、読ませたい Google アカウントで承認してください。",
      en: "Within 5 minutes, approve with the Google account to be read.",
      "zh-CN": "请在5分钟内用要读取的 Google 账号批准。",
    },
    // digest.setup.choice / digest.setup.step (setup.mjs sends these keys)
    "digest.setup.choice.calendar": {
      ja: "Google カレンダー",
      en: "Google Calendar",
      "zh-CN": "Google 日历",
    },
    "digest.setup.step.box_login": {
      ja: "{name} にログイン(箱のブラウザで)",
      en: "Log in to {name} (in the box's browser)",
      "zh-CN": "登录 {name}(在邮箱的浏览器中)",
    },
    "digest.setup.step.calendar": {
      ja: "Google カレンダーにログイン",
      en: "Log in to Google Calendar",
      "zh-CN": "登录 Google 日历",
    },
    "digest.setup.step.choose": {
      ja: "使うものと名前を選ぶ",
      en: "Choose what to read and your name",
      "zh-CN": "选择要读取的内容和名字",
    },
    "digest.setup.step.claude": {
      ja: "新着まとめ用の Claude ログイン",
      en: "Log in to Claude for the digest",
      "zh-CN": "为摘要登录 Claude",
    },
    "digest.setup.step.entries": {
      ja: "箱の準備(自動)",
      en: "Prepare the box (automatic)",
      "zh-CN": "准备邮箱(自动)",
    },
    "digest.setup.step.client": {
      ja: "Google の OAuth クライアントを置く(自分で作ったもの)",
      en: "Add your Google OAuth client (one you made)",
      "zh-CN": "放入 Google OAuth 客户端(自己创建的)",
    },
    "digest.setup.client_paste": {
      ja: "ダウンロードした JSON をここに貼る",
      en: "Paste the downloaded JSON here",
      "zh-CN": "在此粘贴下载的 JSON",
    },
    "digest.setup.client_save": {
      ja: "置く",
      en: "Save",
      "zh-CN": "保存",
    },
    "digest.setup.client_howto": {
      ja: "作り方: Google Cloud Console で Gmail API と Google Calendar API を有効にし、OAuth 同意画面を作って公開ステータスを「本番環境」にし、認証情報で「デスクトップアプリ」の OAuth クライアントを作って JSON をダウンロードする。詳しくは docker/README.md。",
      en: "How: in the Google Cloud Console, enable the Gmail API and Google Calendar API, set up the OAuth consent screen with publishing status \"In production\", create an OAuth client of type \"Desktop app\" under Credentials and download its JSON. See docker/README.md.",
      "zh-CN": "做法:在 Google Cloud Console 中启用 Gmail API 和 Google Calendar API,设置 OAuth 同意屏幕并将发布状态设为\"正式版\",在凭据中创建\"桌面应用\"类型的 OAuth 客户端并下载 JSON。详见 docker/README.md。",
    },
    "digest.setup.step.gmail": {
      ja: "Gmail にログイン",
      en: "Log in to Gmail",
      "zh-CN": "登录 Gmail",
    },
    "digest.setup.step.gmail_relogin": {
      ja: "Gmail にログインし直す(今のログインは読むだけで、アーカイブできない)",
      en: "Log in to Gmail again (the current login can only read, not archive)",
      "zh-CN": "重新登录 Gmail(当前登录只能读取,无法归档)",
    },
  }); /* i18n-end */

  const TUTORIAL_MAILBOX = "/agents/tutorial/lab.html#mailbox";

  function api(path, init) {
    return fetch(`/agents/api${path}`, { credentials: "same-origin", ...(init || {}) }).then(async (r) => {
      const body = await r.json().catch(() => null);
      if (!r.ok) {
        const e = new Error(body && body.error ? body.error : `${r.status}`);
        e.status = r.status;
        throw e;
      }
      return body;
    });
  }
  const post = (body, signal) => api("/digest/setup", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal });

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    // the extension's own words: their marks as icons where icons.js is loaded (aiza, email-off.html)
    if (text != null) { if (window.aizaIcons) window.aizaIcons.setLabel(e, String(text)); else e.textContent = text; }
    return e;
  }
  function link(href, text) {
    const a = el("a", "go", text);
    a.href = href; a.target = "_blank"; a.rel = "noopener";
    return a;
  }

  // The digest's own page answers /email/ (not this page: nginx marks it with X-Aiza-Email-Off).
  async function digestUp() {
    try {
      const r = await fetch("/email/", { method: "HEAD", credentials: "same-origin", cache: "no-store" });
      return r.ok && !r.headers.get("X-Aiza-Email-Off");
    } catch (e) { return false; }
  }

  // /email/ (the digest off: this page stands in for it) or /email/setup (the
  // digest page's 「準備」 link: looking over the choices and logins while it runs).
  const AT_EMAIL = !/\/setup\/?$/.test(location.pathname);

  function mount(root, { embedded = false } = {}) {
    root.classList.add("digest-setup");
    const msg = el("p", "msg");
    const body = el("div", "body");
    const status = el("p", "status");
    const tut = link(TUTORIAL_MAILBOX, t("digest.setup.open_tutorial"));
    tut.classList.add("tut");
    const controls = el("div", "power");
    controls.hidden = true;
    status.setAttribute("role", "status");
    root.replaceChildren(msg, controls, status, body, tut);
    let changing = false;
    let power = null;
    const setupAllowed = () => !changing && (power === "on" || power === "unconfigured");
    function displayPower(result) {
      const state = result?.available === true ? result.state : null;
      power = ["unconfigured", "on", "off", "partial"].includes(state) ? state : null;
      controls.hidden = !power || power === "unconfigured";
      controls.replaceChildren();
      if (!setupAllowed()) {
        clearTimeout(poll);
        body.replaceChildren();
        shown = null;
        for (const key of Object.keys(brought)) delete brought[key];
        asked.clear();
        status.textContent = "";
        msg.textContent = power === "off" ? t("digest.power.off")
          : power === "partial" ? t("digest.power.partial") : t("digest.power.unknown");
      }
      if (controls.hidden) return;
      const off = power === "off";
      const b = el("button", off ? "on btn btn-default" : "plain btn btn-outline btn-sm",
        off ? t("digest.power.resume") : t("digest.power.stop"));
      b.type = "button";
      b.onclick = async () => {
        if (changing || !visible() || !b.isConnected || b.disabled) return;
        if (!off && !window.confirm(t("digest.power.confirm") + "\n" + t("digest.power.keep"))) return;
        changing = true;
        clearTimeout(poll);
        request?.abort();
        b.disabled = true;
        body.replaceChildren();
        shown = null;
        status.textContent = t("digest.power.pending");
        let result;
        try {
          result = await api("/digest/power", { method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action: off ? "resume" : "stop" }) });
        } catch (_) { /* An uncertain result must never retry a POST. */ }
        changing = false;
        status.textContent = "";
        displayPower(result?.state === (off ? "on" : "off") || result?.state === "partial" ? result : null);
        if (power === "on" && visible()) load();
      };
      controls.append(b, el("p", "note", t("digest.power.keep")));
      if (power === "partial" && result.paused === true) {
        controls.append(el("p", "note", t("digest.power.recover")));
        for (const [action, key] of [["close-screen", "close"], ["resume", "resume"]]) {
          const button = el("button", "plain btn btn-outline btn-sm", key === "close" ? t("digest.power.close") : t("digest.power.resume"));
          button.type = "button";
          button.onclick = async () => {
            if (changing || !visible() || !button.isConnected ||
                !window.confirm(button.textContent + "?\n" + t("digest.power.recover"))) return;
            changing = true;
            status.textContent = t("digest.power.pending");
            let state;
            try {
              state = await api("/digest/power", {method:"POST", headers:{"Content-Type":"application/json"},
                body:JSON.stringify({action})});
            } catch (_) { /* no retry */ }
            changing = false;
            status.textContent = "";
            displayPower(state);
            if (power === "on" && visible()) load();
          };
          controls.append(button);
        }
      }
    }
    let poll = null;
    let active = false;
    let request = null;
    const visible = () => document.visibilityState === "visible" &&
      (!embedded || (root.isConnected && !!root.closest(".set-card.fold-open") && root.getClientRects().length > 0));
    function syncVisibility() {
      const next = visible();
      if (next === active) return;
      active = next;
      clearTimeout(poll);
      if (!active) { request?.abort(); request = null; }
      else load();
    }
    let shown = null;   // the steps last drawn (see load)
    // What a step's button brought (the approval page's links...), kept across redraws.
    const brought = {};
    const sigOf = (st) => JSON.stringify([st.steps, st.running, st.login && st.login.state === "failed" ? st.login : null]);
    const fail = (e) => { status.textContent = t("digest.setup.could_not_do_err").replace("{err}", e.message); };

    async function load() {
      clearTimeout(poll);
      if (!visible() || changing) return;
      request?.abort();
      const current = request = new AbortController();
      let st, checked = false;
      try {
        const result = await api("/digest/power", { signal: current.signal, cache: "no-store" });
        if (current.signal.aborted || !visible()) return;
        checked = true;
        displayPower(result);
        if (!setupAllowed()) return;
        st = await api("/digest/setup", { signal: current.signal });
      } catch (e) {
        if (current.signal.aborted || !visible()) return;
        if (!checked) {
          displayPower(null);
          if (e.status === 404) msg.textContent = t("digest.setup.user_no_email_box");
          return;
        }
        msg.textContent = e.status === 404 ? t("digest.setup.user_no_email_box") : t("digest.setup.could_not_load_err").replace("{err}", e.message);
        if (!body.querySelector("form.choose")) body.replaceChildren();
        return;
      }
      if (current.signal.aborted || !visible()) return;
      if (st.running && !embedded && AT_EMAIL && await digestUp()) {
        if (!current.signal.aborted && visible()) location.reload();
        return;
      }
      if (current.signal.aborted || !visible()) return;
      const entries = (st.steps || []).find((s) => s.id === "entries");
      msg.replaceChildren(st.running ? t("digest.setup.mail_digest_on")
        : entries && entries.done ? t("digest.setup.mail_digest_off") : t("digest.setup.email_box_no_mail_digest"));
      if (!embedded && !AT_EMAIL) { msg.append(" "); const back = el("a", "go", t("digest.setup.back_mail_digest")); back.href = "/email/"; msg.append(back); }
      // Drawn again only when a step changed, and never over the choices
      // being filled in (2026-11-17, the user). Links already shown stay.
      const sig = sigOf(st);
      if (!body.querySelector("form.choose") && sig !== shown) render(st);
      readNames(st);
      // Logins finish elsewhere (Google's page, the box's screen): look again now and then.
      if (!st.ready && visible()) poll = setTimeout(load, 8000);
    }
    document.addEventListener("visibilitychange", syncVisibility);
    // The host owns folds and page visibility; observe those without adding digest logic to it.
    if (embedded) {
      new MutationObserver(syncVisibility).observe(document.body, {
        subtree: true, childList: true, attributes: true, attributeFilter: ["class", "hidden", "style"],
      });
    }

    // The names the box's browser is logged in with (Discord, Slack): read in
    // the box in the background, once per page load for each such step not
    // showing a name yet; shown when found (2026-11-17, the user).
    const asked = new Set();
    let reading = false;
    async function readNames(st) {
      if (reading || !visible() || !setupAllowed()) return;
      const current = request;
      const todo = (st.steps || []).filter((s) => s.whoami && !s.account && !asked.has(s.id));
      if (!todo.length) return;
      reading = true;
      try {
        for (const s of todo) {
          if (!visible() || !setupAllowed() || current !== request || current.signal.aborted) break;
          asked.add(s.id);
          await post({ action: "whoami", what: s.id }, request?.signal).catch((e) => { if (e.name === "AbortError") asked.delete(s.id); });
        }
      } finally { reading = false; }
      if (setupAllowed() && current === request && !current.signal.aborted) load();
    }

    function chooseForm(st) {
      const f = el("form", "choose");
      f.append(el("p", null, t("digest.setup.choose_what_digest_reads_can")));
      const name = el("input", "input");
      name.value = st.name || ""; name.maxLength = 40; name.required = true;
      name.placeholder = t("digest.setup.e_g_yamada");
      const nl = el("label", "name", t("digest.setup.name_digest_calls") + " ");
      nl.append(name);
      f.append(nl);
      const boxes = [];
      for (const c of st.choices || []) {
        const l = el("label", "src");
        const cb = el("input");
        cb.type = "checkbox"; cb.value = c.id;
        cb.checked = c.required || (st.sources || []).includes(c.id);
        cb.disabled = !!c.required;
        boxes.push(cb);
        l.append(cb, " " + (c.label_key ? t(c.label_key) : c.label) + (c.url ? " " + t("digest.setup.log_in_boxs_browser") : ""));
        f.append(l);
      }
      const go = el("button", "on btn btn-default", t("digest.setup.set_up"));
      go.type = "submit";
      f.append(go);
      f.onsubmit = async (ev) => {
        ev.preventDefault();
        clearTimeout(poll);
        go.disabled = true;
        status.textContent = t("digest.setup.setting_up");
        try {
          const r = await post({ action: "init", name: name.value.trim(), sources: boxes.filter((b) => b.checked).map((b) => b.value) });
          if (!f.isConnected || !setupAllowed()) return;
          status.textContent = "";
          render(r);
        } catch (e) { if (f.isConnected && setupAllowed()) { fail(e); go.disabled = false; } }
      };
      return f;
    }

    function render(st) {
      if (!setupAllowed()) return;
      shown = sigOf(st);
      const steps = st.steps || [];
      const choose = steps.find((s) => s.id === "choose");
      if (!choose || !choose.done) { body.replaceChildren(chooseForm(st)); return; }
      const list = el("ol", "steps");
      for (const s of steps) {
        const li = el("li", s.done ? "done" : "todo");
        li.append(el("span", "mark", s.done ? "✓" : "・"), el("span", "label", s.label_key ? t(s.label_key, s.vars) : s.label));
        if (s.account) li.append(el("span", "acct", s.account));
        if (s.loggedOut) li.append(el("span", "acct err", t("digest.setup.logged_out")));
        // Claude's sign-in ends on a date of its own (the run log warns days
        // ahead); logging in again before then is allowed (2026-11-18, the user).
        if (!s.done || s.id === "claude") li.append(actions(s, st));
        list.append(li);
      }
      const parts = [el("p", null, t("digest.setup.what_left_log_in_yourself")), list];
      // Ready: the button. Not yet but the box has the digest: it can still be
      // turned on (what is missing just yields nothing from that source).
      const entries = steps.find((s) => s.id === "entries");
      if (power === "unconfigured" && !st.running && (st.ready || (entries && entries.done))) {
        const on = el("button", st.ready ? "on btn btn-default" : "plain btn btn-outline btn-sm", st.ready ? t("digest.setup.turn_mail_digest_on") : t("digest.setup.turn_on_anyway"));
        on.type = "button";
        on.onclick = () => turnOn(on);
        parts.push(on);
      }
      const again = el("button", "plain btn btn-outline btn-sm", t("digest.setup.choose_again"));
      again.type = "button";
      again.onclick = () => { clearTimeout(poll); body.replaceChildren(chooseForm(st)); };
      parts.push(again, el("p", "hint", t("digest.setup.can_also_ask_boxs_claude")));
      body.replaceChildren(...parts);
    }

    function actions(s, st) {
      const box = el("span", "acts");
      const btn = (text, fn) => {
        const b = el("button", "plain btn btn-outline btn-sm", text);
        b.type = "button";
        b.onclick = async () => { b.disabled = true; try { await fn(b); } catch (e) { if (b.isConnected && setupAllowed()) fail(e); } b.disabled = false; };
        box.append(b);
        return b;
      };
      const links = (...as) => {
        box.querySelector(".links")?.remove();
        const out = el("span", "links");
        out.append(...as);
        box.append(out);
        brought[s.id] = out;
      };
      // Slow ones (the box may be starting): say so while waiting.
      const busy = (b) => { status.textContent = t("digest.setup.opening_some_tens_seconds_when"); return b; };
      if (s.id === "entries") {
        btn(t("digest.setup.set_up_again"), async () => render(await post({ action: "init", name: st.name, sources: st.sources })));
      } else if (s.id === "client") {
        // One's own OAuth client (the Docker version: setup.mjs client), pasted as Google gives it.
        const ta = el("textarea", "client-json input");
        ta.rows = 4;
        ta.placeholder = t("digest.setup.client_paste");
        ta.setAttribute("aria-label", t("digest.setup.client_paste"));
        box.append(ta);
        btn(t("digest.setup.client_save"), async () => render(await post({ action: "client", json: ta.value })));
        box.append(el("span", "note", t("digest.setup.client_howto")));
      } else if (s.login === "google") {
        btn(t("digest.setup.log_in_google"), async () => {
          busy();
          const r = await post({ action: "login", which: s.id, screen: true });
          status.textContent = "";
          links(...(r.screen ? [link(r.screen, t("digest.setup.open_in_boxs_screen"))] : []), link(r.url, t("digest.setup.open_in_browser")),
            el("span", "note", t("digest.setup.within_5_minutes_approve_google")));
        });
      } else if (s.id === "claude") {
        // A session of aiza's: aiza makes and opens it (?digest-claude, ext/digest/static/digest.js).
        const a = el("a", "plain btn btn-outline btn-sm", s.done ? t("digest.setup.log_in_again") : t("common.log_in"));
        a.href = "/agents/?digest-claude"; a.target = "_top";
        box.append(a);
      } else if (s.login === "box") {
        btn(t("digest.setup.open_in_boxs_browser"), async () => {
          busy();
          const r = await post({ action: "open", what: s.id });
          status.textContent = "";
          links(...(r.screen ? [link(r.screen, t("digest.setup.open_boxs_screen"))] : []));
        });
        btn(t("digest.setup.logged_in"), async () => {
          // The name first, while the screen's browser is still the logged-in one.
          asked.add(s.id);
          await post({ action: "whoami", what: s.id }, request?.signal).catch((e) => { if (e.name === "AbortError") asked.delete(s.id); });
          if (!setupAllowed() || !box.isConnected) return;
          await post({ action: "close" }).catch(() => {});
          if (setupAllowed() && box.isConnected) render(await post({ action: "confirm", what: s.id }));
        });
      } else if (s.manual) {
        if (s.url) box.append(link(s.url, t("common.open")));
        btn(t("digest.setup.done"), async () => render(await post({ action: "confirm", what: s.id })));
      }
      if (brought[s.id]) box.append(brought[s.id]);
      if (st.login && s.id === st.login.which && st.login.state === "failed") box.append(el("span", "note err", st.login.error));
      return box;
    }

    async function turnOn(on) {
      clearTimeout(poll);
      on.disabled = true;
      status.textContent = t("digest.setup.turning_on_takes_some_tens");
      try {
        await api("/digest/on", { method: "POST" });
      } catch (e) {
        status.textContent = t("digest.setup.could_not_turn_on_err").replace("{err}", e.message);
        on.disabled = false;
        return;
      }
      for (let i = 0; i < 40; i++) {
        if (!on.isConnected || !setupAllowed() || !visible()) return;
        if (await digestUp()) break;
        await new Promise((r) => setTimeout(r, 3000));
      }
      if (!on.isConnected || !setupAllowed() || !visible()) return;
      if (embedded) { await load(); return; }
      location.href = "/email/";
    }

    syncVisibility();
  }

  window.aizaDigestSetup = { mount };
})();
