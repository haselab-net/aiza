// aiza's display language: 日本語 / English / 简体中文 (the deployment notes; keys since 2026-11-24).
//
// Every word the page shows has a key, "<area>.<name>" (lowercase, "_"),
// and its three languages side by side, none of them the source:
// t("list.empty_hint") gives it in the chosen language, "{name}" filled from
// t()'s second argument. The area is the page script that shows it
// (list, chat, ...), "index" for index.html's own markup, "common" when
// several do. A message the server makes comes as {key, vars} and the page
// says it with t() the same way. index.html's markup names its keys with
// data-i18n attributes and apply() fills them before app.js runs.
// `tools/i18n <key or words>` shows a key's three languages, or finds keys.
//
// The choice is kept in this browser (localStorage, read before the first
// paint) and in the user's own backend (GET/POST /prefs), so another device
// picks it up after logging in. Loaded by index.html, outbox-browse.html and
// the deployment's own pages (login, ...), which all share this origin;
// those define() their own words.
// The page's base (2026-11-27, the public demo, the deployment notes): "" on a
// deployment, "/r/<seat>" when the page is a seat of a demo room -- every
// address the page makes starts with it (window.aizaBase), and this
// browser's storage is the seat's own (a key prefix), so two seats in two
// tabs of one browser are two people. First thing the page runs.
(function () {
  const m = typeof location === "undefined" ? null : /^\/r\/[a-z0-9]{24}(?=\/)/.exec(location.pathname);
  window.aizaBase = m ? m[0] : "";
  if (!m) return;
  let real;
  try { real = window.localStorage; } catch (e) { return; }
  const P = `seat:${m[0].slice(3)}:`;
  const mine = () => { const ks = []; for (let i = 0; i < real.length; i++) { const k = real.key(i); if (k && k.startsWith(P)) ks.push(k); } return ks; };
  const seat = {
    getItem: (k) => real.getItem(P + k),
    setItem: (k, v) => real.setItem(P + k, v),
    removeItem: (k) => real.removeItem(P + k),
    key: (i) => { const k = mine()[i]; return k === undefined ? null : k.slice(P.length); },
    clear: () => { for (const k of mine()) real.removeItem(k); },
    get length() { return mine().length; },
  };
  try { Object.defineProperty(window, "localStorage", { value: seat, configurable: true }); } catch (e) { /* the shared storage, then */ }
})();
(function () {
  // aigw-legacy: this browser's settings from before the name AI座
  // (2026-11-23) are under keys that began with "aigw": copy them once.
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && k.startsWith("aigw") && localStorage.getItem("aiza" + k.slice(4)) === null) {
        localStorage.setItem("aiza" + k.slice(4), localStorage.getItem(k));
      }
    }
  } catch (e) { /* storage blocked: defaults */ }
  const LANGS = { ja: "日本語", en: "English", "zh-CN": "简体中文" };
  const STORE_KEY = "aiza-lang";

  const W = Object.create(null);

  function readStored() {
    try {
      const v = localStorage.getItem(STORE_KEY);
      return v && v in LANGS ? v : null;
    } catch (e) {
      return null;
    }
  }

  let lang = readStored() || "ja";
  document.documentElement.lang = lang;

  // t("list.new_name", { n: 3 }): the word in the chosen language; English,
  // then Japanese, when that language lacks it (the tests keep all three);
  // an unknown key comes back as it is, HTML-escaped (2026-11-28): the
  // words are put in markup in many places, and a value with no word (a
  // language code, a key the server is newer about, or anything else
  // passed in) must not become markup there. Keys never hold <>&"'.
  const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  function t(key, vars) {
    const w = W[key];
    // (one language's file, the deployment notes: the one word it has)
    let out = w ? (w[lang] ?? w.en ?? w.ja ?? Object.values(w)[0] ?? "") : String(key ?? "").replace(/[&<>"']/g, (c) => ESC[c]);
    if (vars) out = out.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m));
    return out;
  }

  const ATTRS = ["title", "placeholder", "aria-label"];

  // Static markup: an element with data-i18n="<key>" gets that word as its
  // text, data-i18n-title / -placeholder / -aria-label="<key>" that
  // attribute (the <title> too, with apply(document.documentElement)). The
  // markup's own text is the Japanese, for the moment before this runs.
  // Words name a thing's menu button ☰, as a letter. fill() sets words as text (kept for its callers).
  function fill(el, text) {
    el.textContent = text == null ? "" : String(text);
    return el;
  }

  function apply(root) {
    if (!root || !root.querySelectorAll) return;
    for (const el of root.querySelectorAll("[data-i18n]")) fill(el, t(el.getAttribute("data-i18n")));
    for (const a of ATTRS) {
      for (const el of root.querySelectorAll(`[data-i18n-${a}]`)) el.setAttribute(a, t(el.getAttribute(`data-i18n-${a}`)));
    }
  }

  // A system message saved before messages carried a key (chat history from
  // before 2026-11-24 has only its Japanese text): the key to show it with.
  const OLD_TEXT = {
    "Claude Code にまだログインしていないので、先にログインの画面を開きました。下に出る URL をタップしてブラウザで開き、承認すると表示されるコードをコピーして、この画面の入力欄に貼り付けて送信してください。ログインが済んだら、もう一度セッションを作ってください。": "auth.login.claude_first",
    "Claude Code のログインです。下に出る URL をタップしてブラウザで開き、承認すると表示されるコードをコピーして、この画面の入力欄に貼り付けて送信してください。": "auth.login.claude_new",
    "Codex にまだログインしていないので、先にログインの画面を開きました。下に出る URL をタップしてブラウザで開き、この画面に出ているコードをそのページに入力してください。ログインが済んだら、もう一度セッションを作ってください。": "auth.login.codex_first",
    "Codex のログインです。下に出る URL をタップしてブラウザで開き、この画面に出ているコードをそのページに入力してください。": "auth.login.codex_new",
    "Claude Code にまだログインしていないので、先にログインの画面を開きました。下に出る URL をタップしてブラウザで開き、承認すると表示されるコードをコピーして、この画面の入力欄に貼り付けて送信してください。ログインが済んだら、もう一度チャットを作ってください。": "auth.login.claude_first",
    "Claude Code のログインです。下に出る URL をタップしてブラウザで開き、承認すると表示されるコードをコピーして、この画面の入力欄に貼り付けて送信してください。": "auth.login.claude_new",
    "Codex にまだログインしていないので、先にログインの画面を開きました。下に出る URL をタップしてブラウザで開き、この画面に出ているコードをそのページに入力してください。ログインが済んだら、もう一度チャットを作ってください。": "auth.login.codex_first",
    "Codex のログインです。下に出る URL をタップしてブラウザで開き、この画面に出ているコードをそのページに入力してください。": "auth.login.codex_new",
    "進行中のログインがあるので、それを開きました。下に出る URL をタップしてブラウザで開き、この画面に出ているコードをそのページに入力してください。": "auth.login.codex_again",
    "進行中のログインがあるので、それを開きました。下に出る URL をタップしてブラウザで開き、承認すると表示されるコードをコピーして、この画面の入力欄に貼り付けて送信してください。(前に開いた別の URL で取ったコードは使えません。)": "auth.login.claude_again",
  };
  function fromText(text) {
    return OLD_TEXT[text] || null;
  }

  // The choice also lives in the user's own backend (POST /prefs), so a
  // new device picks it up after logging in; the page is reloaded to
  // re-render everything in the new language.
  async function setLang(next) {
    if (!(next in LANGS) || next === lang) return;
    try { localStorage.setItem(STORE_KEY, next); } catch (e) { /* private mode */ }
    try {
      await fetch(window.aizaBase + "/agents/api/prefs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lang: next }),
      });
    } catch (e) { /* kept in this browser at least */ }
    location.reload();
  }

  // After login: if this browser has no choice yet, or another device
  // changed it, follow the server's.
  async function syncFromServer() {
    let r;
    try {
      r = await fetch(window.aizaBase + "/agents/api/prefs").then((x) => (x.ok ? x.json() : null));
    } catch (e) {
      return;
    }
    const server = r && r.lang in LANGS ? r.lang : null;
    if (!server) {
      // First time on the server: record what this browser already uses.
      const local = readStored();
      if (local) fetch(window.aizaBase + "/agents/api/prefs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lang: local }),
      }).catch(() => {});
      return;
    }
    if (server !== lang) {
      try { localStorage.setItem(STORE_KEY, server); } catch (e) { /* private mode */ }
      location.reload();
    }
  }

  // Words: { "<area>.<name>": { ja, en, "zh-CN" } }, the three languages side
  // by side. The core's are below; an extension's page file, and each of the
  // deployment's own pages, define() theirs the same way.
  function define(words) {
    for (const [k, v] of Object.entries(words || {})) W[k] = v;
  }

  window.aizaI18n = { t, apply, fill, define, fromText, setLang, syncFromServer, LANGS, lang: () => lang, _words: W };
  window.t = t;

  /* i18n-begin */ define({
    // api
    "api.biometric_authentication_cancelled_or": {
      ja: "生体認証が取り消されたか、失敗しました: {err}",
      en: "Biometric authentication was cancelled or failed: {err}",
      "zh-CN": "生物识别认证已取消或失败:{err}",
    },
    "api.browser_did_not_show_passkey": {
      ja: "パスキーの画面を自動では出せませんでした({err})。画面のどこかを押すと出します",
      en: "The browser did not show the passkey prompt by itself ({err}). Tap anywhere to show it",
      "zh-CN": "浏览器未能自动弹出通行密钥窗口({err})。点画面任意处即弹出",
    },
    "api.browser_does_not_support_passkeys": {
      ja: "このブラウザはパスキー(WebAuthn)に対応していません",
      en: "This browser does not support passkeys (WebAuthn)",
      "zh-CN": "此浏览器不支持通行密钥(WebAuthn)",
    },
    "api.unlock_badge_label": {
      ja: "{label} の鍵が開いています",
      en: "{label} is unlocked",
      "zh-CN": "{label} 已解锁",
    },
    "api.label_unlocked_tap_lock_now": {
      ja: "{label} の鍵が開いています(パスキーで開けた、ホストや root での操作の許可)。押すと確かめてから今すぐ閉めます。また要るときはパスキーで開け直します。開いている間だけ出ます。",
      en: "{label} is unlocked (the passkey's permission to act on the host or as root). Press to lock it now, after a confirmation; unlock again with the passkey when needed. Shown only while unlocked.",
      "zh-CN": "{label} 已解锁（用通行密钥开启的、在主机或 root 上操作的许可）。按下确认后立即锁定；需要时再用通行密钥解锁。仅在解锁期间显示。",
    },
    "api.lock_root_host_now": {
      ja: "root/host の鍵を今すぐ閉めますか?",
      en: "Lock root/host now?",
      "zh-CN": "要立即锁定 root/host 吗?",
    },
    "api.unlock_waiting_connection": {
      ja: "つながりを待っています(解錠はそのまま)",
      en: "Waiting for the connection (still unlocked)",
      "zh-CN": "正在等待连接(仍保持解锁)",
    },
    "api.unlock_tap_anywhere_ask": {
      ja: "🔓 解錠する(どこかを押すと出ます)",
      en: "🔓 Unlock (tap anywhere to ask)",
      "zh-CN": "🔓 解锁(点任意处即弹出)",
    },
    // app
    "app.could_not_read_issue_err": {
      ja: "Issue を読めませんでした: {err}",
      en: "Could not read the issue: {err}",
      "zh-CN": "无法读取 Issue:{err}",
    },
    "app.desk_branches": {
      ja: "ブランチ",
      en: "Branches",
      "zh-CN": "分支",
    },
    "app.desk_choose": {
      ja: "選んでください",
      en: "Choose one",
      "zh-CN": "请选择",
    },
    "app.desk_choose_first": {
      ja: "配備するブランチかプルリクを選んでください",
      en: "Pick the branch or pull request to deploy",
      "zh-CN": "请选择要部署的分支或拉取请求",
    },
    "app.desk_closing_keeps_draft": {
      ja: "閉じても書いた文は残ります",
      en: "Closing keeps what you wrote",
      "zh-CN": "关闭后已写的内容会保留",
    },
    "app.desk_commit_from_other_host": {
      ja: "配備するコミット(もう一方のホストで選んだもの)",
      en: "The commit to deploy (picked on the other host)",
      "zh-CN": "要部署的提交(在另一台主机上选择)",
    },
    "app.desk_deploy_hint": {
      ja: "自分で直したものの配備を頼みます。直したブランチかプルリクを選び、何を直したかを書いてください。窓口の決まりの範囲なら自動で両方のホストに入ります。",
      en: "Ask for your own fix to be deployed: pick the branch or pull request with it and write what it fixes. Within the desk's rule it goes onto both hosts on its own.",
      "zh-CN": "请求部署自己的修复：选择包含修复的分支或拉取请求，并写下修复了什么。在窗口规则范围内会自动部署到两台主机。",
    },
    "app.desk_deploy_needs_session": {
      ja: "配備の依頼は、直したチャットのメニュー ☰ の「窓口」から送ってください",
      en: "Send a deploy request from the menu ☰ menu of the chat where you fixed it",
      "zh-CN": "请从修复所在对话的菜单 ☰ 菜单发送部署请求",
    },
    "app.desk_deploy_placeholder": {
      ja: "何を直したか",
      en: "What it fixes",
      "zh-CN": "修复了什么",
    },
    "app.desk_deploy_sent": {
      ja: "配備を頼みました({what})。仕事の木の「AI座 の窓口」で進み具合が見えます。",
      en: "Deploy requested ({what}). Follow it under \"AI座 の窓口\" in the work tree.",
      "zh-CN": "已请求部署({what})。可在工作树的「AI座 の窓口」中查看进展。",
    },
    "app.desk_deploy_tab": {
      ja: "配備の依頼",
      en: "Deploy request",
      "zh-CN": "部署请求",
    },
    "app.desk_pick_what": {
      ja: "配備するもの",
      en: "What to deploy",
      "zh-CN": "要部署的内容",
    },
    "app.desk_pulls": {
      ja: "開いているプルリク",
      en: "Open pull requests",
      "zh-CN": "打开的拉取请求",
    },
    "app.desk_reading_branches": {
      ja: "ブランチとプルリクを読んでいます…",
      en: "Reading branches and pull requests…",
      "zh-CN": "正在读取分支和拉取请求…",
    },
    "app.desk_report_hint": {
      ja: "何が起きたか、何が足りないかを書いてください。座の皆に見えます。チャットはリンクだけで、devbox の会話は窓口だけが読みます。",
      en: "Write what happened or what is missing. Everyone in AI-za can see it. The chat goes as a link only; only the desk reads a devbox conversation.",
      "zh-CN": "请写下发生了什么或缺少什么。座内的所有人都能看到。对话只附链接，devbox 的对话只有窗口能读。",
    },
    "app.desk_report_placeholder": {
      ja: "何が起きたか・何が足りないか",
      en: "What happened, or what is missing",
      "zh-CN": "发生了什么，或缺少什么",
    },
    "app.desk_report_tab": {
      ja: "報告(不具合・要望)",
      en: "Report (bug or request)",
      "zh-CN": "报告(问题・需求)",
    },
    "app.desk_send": {
      ja: "送る",
      en: "Send",
      "zh-CN": "发送",
    },
    "app.desk_title": {
      ja: "窓口",
      en: "Desk",
      "zh-CN": "窗口",
    },
    "app.desk_write_something": {
      ja: "何か書いてください",
      en: "Write something first",
      "zh-CN": "请先写点内容",
    },
    "app.could_not_send_desk_err": {
      ja: "窓口に送れませんでした: {err}",
      en: "Could not send to the desk: {err}",
      "zh-CN": "未能提交给窗口: {err}",
    },
    "app.issue_closed": {
      ja: "⚠ この Issue は閉じています",
      en: "⚠ This issue is closed",
      "zh-CN": "⚠ 此 Issue 已关闭",
    },
    "app.notify_blocked": {
      ja: "この端末では通知が止められています(ブラウザの設定で許可)",
      en: "Notifications are blocked on this device (allow them in the browser settings)",
      "zh-CN": "此设备的通知已被阻止(请在浏览器设置中允许)",
    },
    "app.notify_off": {
      ja: "この端末には通知しません",
      en: "This device gets no notifications",
      "zh-CN": "此设备不接收通知",
    },
    "app.notify_on": {
      ja: "この端末に通知します",
      en: "Notifications are on for this device",
      "zh-CN": "此设备已开启通知",
    },
    "app.notify_unavailable": {
      ja: "このブラウザは通知を受けられません",
      en: "This browser cannot receive notifications",
      "zh-CN": "此浏览器无法接收通知",
    },
    "app.sandhome_repo_does_not_exist": {
      ja: "~/sandhome/{repo} がありません。先に clone してください",
      en: "~/sandhome/{repo} does not exist. Clone it first",
      "zh-CN": "~/sandhome/{repo} 不存在。请先 clone",
    },
    "app.sent_desk_follow_under_ai": {
      ja: "窓口に送りました。仕事の木の「AI座 の窓口」で進み具合が見えます。",
      en: "Sent to the desk. Follow it under \"AI座 の窓口\" in the work tree.",
      "zh-CN": "已提交。可在工作树的「AI座 の窓口」中查看进展。",
    },
    "app.session_issue_already_running_open": {
      ja: "この Issue のチャットがすでに動いています。開きますか？",
      en: "A chat for this issue is already running. Open it?",
      "zh-CN": "此 Issue 的对话已在运行。要打开吗？",
    },
    "app.start_claude_in_issues_worktree": {
      ja: "この Issue 用の worktree(~/sandhome/{repo}-wt/i{n})で Claude を起動しますか？",
      en: "Start Claude in this issue's worktree (~/sandhome/{repo}-wt/i{n})?",
      "zh-CN": "要在此 Issue 的 worktree(~/sandhome/{repo}-wt/i{n})中启动 Claude 吗？",
    },
    "app.status_not_ready": {
      ja: "⚠ Status が Ready ではありません",
      en: "⚠ Its Status is not Ready",
      "zh-CN": "⚠ Status 不是 Ready",
    },
    // auth.login
    "auth.login.claude_again": {
      ja: "進行中のログインがあるので、それを開きました。下に出る URL をタップしてブラウザで開き、承認すると表示されるコードをコピーして、この画面の入力欄に貼り付けて送信してください。(前に開いた別の URL で取ったコードは使えません。)",
      en: "A login was already in progress, so it was opened. Tap the URL shown below to open it in your browser, approve, then copy the code it shows and paste it into the box on this screen and send it. (A code from a URL opened earlier will not work.)",
      "zh-CN": "已有进行中的登录,已将其打开。点击下方出现的 URL 在浏览器中打开,授权后复制显示的代码,粘贴到本页的输入框并发送。(之前打开的其他 URL 获得的代码无法使用。)",
    },
    "auth.login.claude_first": {
      ja: "Claude Code にまだログインしていないので、先にログインの画面を開きました。下に出る URL をタップしてブラウザで開き、承認すると表示されるコードをコピーして、この画面の入力欄に貼り付けて送信してください。ログインが済んだら、もう一度チャットを作ってください。",
      en: "You are not logged in to Claude Code yet, so the login was opened first. Tap the URL shown below to open it in your browser, approve, then copy the code it shows and paste it into the box on this screen and send it. Once logged in, create the chat again.",
      "zh-CN": "尚未登录 Claude Code,因此先打开了登录页面。点击下方出现的 URL 在浏览器中打开,授权后复制显示的代码,粘贴到本页的输入框并发送。登录完成后,请再次创建聊天。",
    },
    "auth.login.claude_new": {
      ja: "Claude Code のログインです。下に出る URL をタップしてブラウザで開き、承認すると表示されるコードをコピーして、この画面の入力欄に貼り付けて送信してください。",
      en: "Claude Code login. Tap the URL shown below to open it in your browser, approve, then copy the code it shows and paste it into the box on this screen and send it.",
      "zh-CN": "Claude Code 登录。点击下方出现的 URL 在浏览器中打开,授权后复制显示的代码,粘贴到本页的输入框并发送。",
    },
    "auth.login.codex_again": {
      ja: "進行中のログインがあるので、それを開きました。下に出る URL をタップしてブラウザで開き、この画面に出ているコードをそのページに入力してください。",
      en: "A login was already in progress, so it was opened. Tap the URL shown below to open it in your browser, then enter the code shown on this screen on that page.",
      "zh-CN": "已有进行中的登录,已将其打开。点击下方出现的 URL 在浏览器中打开,然后在该页面输入本页显示的代码。",
    },
    "auth.login.codex_first": {
      ja: "Codex にまだログインしていないので、先にログインの画面を開きました。下に出る URL をタップしてブラウザで開き、この画面に出ているコードをそのページに入力してください。ログインが済んだら、もう一度チャットを作ってください。",
      en: "You are not logged in to Codex yet, so the login was opened first. Tap the URL shown below to open it in your browser, then enter the code shown on this screen on that page. Once logged in, create the chat again.",
      "zh-CN": "尚未登录 Codex,因此先打开了登录页面。点击下方出现的 URL 在浏览器中打开,然后在该页面输入本页显示的代码。登录完成后,请再次创建聊天。",
    },
    "auth.login.codex_new": {
      ja: "Codex のログインです。下に出る URL をタップしてブラウザで開き、この画面に出ているコードをそのページに入力してください。",
      en: "Codex login. Tap the URL shown below to open it in your browser, then enter the code shown on this screen on that page.",
      "zh-CN": "Codex 登录。点击下方出现的 URL 在浏览器中打开,然后在该页面输入本页显示的代码。",
    },
    // chat
    "chat.allow_session": {
      ja: "このチャット中は許可",
      en: "Allow for this chat",
      "zh-CN": "本对话中允许",
    },
    "chat.ask_unverified": {
      ja: "記録を確認できないため回答できません",
      en: "Cannot answer because the card could not be verified.",
      "zh-CN": "无法核实此卡片，不能作答。",
    },
    "chat.ask_unverified_question": {
      ja: "質問",
      en: "Question",
      "zh-CN": "提问",
    },
    "chat.allow_tool_run": {
      ja: "{tool} の実行を許可しますか",
      en: "Allow {tool} to run?",
      "zh-CN": "允许运行 {tool} 吗",
    },
    "chat.allowed": {
      ja: "許可済み",
      en: "Allowed",
      "zh-CN": "已允许",
    },
    "chat.dismiss_write_in_chat": {
      ja: "答えずにチャットで書く",
      en: "Write in the chat instead",
      "zh-CN": "不回答，在聊天中写",
    },
    "chat.answer_on_terminal": {
      ja: "端末で答える",
      en: "Answer on the terminal",
      "zh-CN": "在终端回答",
    },
    "chat.answered": {
      ja: "答えました",
      en: "Answered",
      "zh-CN": "已回答",
    },
    "common.flow_week": {
      ja: "週の流れ",
      en: "Week's flow",
      "zh-CN": "本周动态",
    },
    "tips.flow_switch": {
      ja: "📅 週の流れ: 週ごとに何が起きたか(枝ができた・番が移った・済んだ・ノート)を木ごとに振り返ります。止まっている枝は木ごとの先頭に。",
      en: "📅 Week's flow: look back, tree by tree, on what happened in a week (branches made, turns passed, done, notes). Stuck branches come first in each tree.",
      "zh-CN": "📅 本周动态:按树回顾一周内发生的事(新建分支、轮次转移、完成、笔记)。停滞的分支排在每棵树的最前面。",
    },
    "tips.wf_all_trees": {
      ja: "すべての木: この木だけの表示をやめ、すべての木の週の流れを見ます。",
      en: "All trees: stop showing only this tree and see every tree's week.",
      "zh-CN": "所有树:不再只显示这棵树,查看所有树的本周动态。",
    },
    "tips.wf_day": {
      ja: "その日の出来事のまとまり(数は出来事の数)。押すと開け閉めします。",
      en: "That day's events (the number is how many). Tap to open or close.",
      "zh-CN": "当天的事件(数字为事件数)。点击展开或收起。",
    },
    "tips.wf_event": {
      ja: "出来事: 時刻・種類(🌱 枝ができた・✓ 済んだ・🙋 番が移った・📝 ノート・📄 説明の書き直し・↺ 開き直し)と、ノートや説明なら初めの部分。",
      en: "An event: its time, its kind (🌱 branch made, ✓ done, 🙋 turn passed, 📝 note, 📄 description rewritten, ↺ reopened) and, for a note or description, its start.",
      "zh-CN": "事件:时间、类型(🌱 新建分支、✓ 完成、🙋 轮次转移、📝 笔记、📄 改写说明、↺ 重新打开),笔记或说明则显示开头部分。",
    },
    "tips.wf_fold": {
      ja: "aiza が自動で作った小さな枝(引き継ぎなど)の出来事を、親の下にまとめたもの。押すと開きます。",
      en: "Events of small branches aiza made by itself (hand-overs and such), folded under their parent. Tap to open.",
      "zh-CN": "aiza 自动创建的小分支(交接等)的事件,收在父项下。点击展开。",
    },
    "tips.wf_next": {
      ja: "次の週 →: 一つ後の週へ戻ります(今週より先はありません)。",
      en: "Next week →: go one week forward (not past this week).",
      "zh-CN": "下一周 →:向后一周(不会超过本周)。",
    },
    "tips.wf_open": {
      ja: "▶ その枝を今受け持っているチャットを開きます。",
      en: "▶ Open the chat that holds this branch now.",
      "zh-CN": "▶ 打开当前负责该分支的聊天。",
    },
    "tips.wf_prev": {
      ja: "← 前の週: 一つ前の週の流れを見ます。何週でも遡れます。",
      en: "← Previous week: see the week before. You can go back any number of weeks.",
      "zh-CN": "← 上一周:查看前一周的动态。可以一直往前翻。",
    },
    "tips.wf_stuck": {
      ja: "⏳ 止まっている枝: 3日以上、番が動いていない枝(寝かせは期限まで入りません)。押すと開け閉めします。",
      en: "⏳ Stuck branches: no turn moved for 3 days or more (a snoozed one counts only after its deadline). Tap to open or close.",
      "zh-CN": "⏳ 停滞的分支:3 天以上轮次没有变化(搁置的分支到期后才算)。点击展开或收起。",
    },
    "tips.wf_title": {
      ja: "その枝: 押すと木の画面でその枝を見せます。",
      en: "The branch: tap to show it in the tree.",
      "zh-CN": "该分支:点击在树中显示。",
    },
    "tips.wf_tree": {
      ja: "木ごとのまとまり: 済んだ・新しい・止まっている枝の数。押すと開き、止まっている枝と日付ごとの出来事が出ます。",
      en: "One tree: how many branches were done, made and are stuck. Tap to open: the stuck branches, then the events day by day.",
      "zh-CN": "每棵树:完成、新增、停滞的分支数。点击展开:停滞的分支和按日期的事件。",
    },
    "tips.wf_week": {
      ja: "見ている週(月曜から日曜)。今週は今までの分です。",
      en: "The week shown (Monday to Sunday). This week is up to now.",
      "zh-CN": "正在查看的周(周一到周日)。本周为截至目前的部分。",
    },
    "todo.shared_turn": {
      ja: "共有の番(持ち主の番。押すと記録に名前が残ります)",
      en: "Shared turns (the owner's; what you press is recorded with your name)",
      "zh-CN": "共享的轮次(所有者的;你按下的会记录你的名字)",
    },
    "todo.shared_owner": {
      ja: "{owner} さんのチャット",
      en: "{owner}'s chat",
      "zh-CN": "{owner} 的聊天",
    },
    "todo.shared_snooze_day": {
      ja: "寝かせ(明日まで)",
      en: "Snooze (till tomorrow)",
      "zh-CN": "搁置(到明天)",
    },
    "chat.answered_by": {
      ja: "{name} さんが答えました",
      en: "{name} answered",
      "zh-CN": "{name} 已回答",
    },
    "chat.answered_on_terminal": {
      ja: "端末で答えました",
      en: "Answered on the terminal",
      "zh-CN": "已在终端回答",
    },
    "chat.bytes": {
      ja: "バイト",
      en: "bytes",
      "zh-CN": "字节",
    },
    "chat.can_also_answer_on_terminal": {
      ja: "端末でも答えられます",
      en: "You can also answer on the terminal",
      "zh-CN": "也可以在终端回答",
    },
    "chat.ask_not_sent_locked": {
      ja: "🔒 鍵が閉まっていて届けていません。もう一度押すと解錠を求めます。",
      en: "🔒 Locked, so this was not delivered. Tap again to unlock.",
      "zh-CN": "🔒 已上锁,尚未送达。再按一次将请求解锁。",
    },
    "chat.ask_sent_waiting": {
      ja: "📨 届きました・Claude が受け取るのを待っています",
      en: "📨 Delivered, waiting for Claude to take it",
      "zh-CN": "📨 已送达,等待 Claude 接收",
    },
    "chat.ask_stopped": {
      ja: "チャット終了のため回答できません",
      en: "The chat ended. Answers are closed.",
      "zh-CN": "聊天已结束，无法作答。",
    },
    "chat.ask_to_text": {
      ja: "15分答えが無かったので文に替えました",
      en: "No answer for 15 minutes, so the question was turned into text.",
      "zh-CN": "15 分钟未作答，已改为文字提问。",
    },
    "chat.ask_late_as_text": {
      ja: "カードが文に替わった後だったので、答えを普通の文として送りました",
      en: "The card had just been turned into text, so your answer was sent as a message.",
      "zh-CN": "卡片已改为文字，您的回答已作为普通消息发送。",
    },
    "chat.ask_draft_to_box": {
      ja: "選びかけ・書きかけの答えを入力欄に移しました",
      en: "Your unfinished answer was moved to the message box.",
      "zh-CN": "未完成的回答已移到输入框。",
    },
    "chat.ask_unused": {
      ja: "回答は受け取られませんでした",
      en: "The answer was not received.",
      "zh-CN": "回答未被接收。",
    },
    "chat.ask_sending": {
      ja: "送っています…",
      en: "Sending…",
      "zh-CN": "正在发送…",
    },
    "chat.ask_not_delivered": {
      ja: "⚠ 答えが届いていません(通信が切れたか、ページが眠っていました)。",
      en: "⚠ The answer did not arrive (the connection dropped or the page was asleep).",
      "zh-CN": "⚠ 回答未送达(连接中断或页面处于休眠)。",
    },
    "chat.ask_not_delivered_before": {
      ja: "⚠ 前に押した答えがまだ届いていません。",
      en: "⚠ The answer you tapped earlier has not arrived yet.",
      "zh-CN": "⚠ 之前点击的回答尚未送达。",
    },
    "chat.fork_archived": {
      ja: "アーカイブ済み(開いて ⤴️ で戻せる)",
      en: "Archived (open it, ⤴️ brings it back)",
      "zh-CN": "已归档(打开后可用 ⤴️ 恢复)",
    },
    "chat.fork_from_here": {
      ja: "ここからチャットを分岐",
      en: "Branch the chat from here",
      "zh-CN": "从这里分叉聊天",
    },
    "chat.fork_gone": {
      ja: "消えた分岐",
      en: "A fork that is gone",
      "zh-CN": "已删除的分叉",
    },
    "chat.fork_here": {
      ja: "⎇ ここで分岐",
      en: "⎇ Forked here",
      "zh-CN": "⎇ 在此分叉",
    },
    "chat.to_card": {
      ja: "↓ カードへ",
      en: "↓ To the card",
      "zh-CN": "↓ 到卡片",
    },
    "chat.ask_resend": {
      ja: "送り直す",
      en: "Send again",
      "zh-CN": "重新发送",
    },
    "chat.can_no_longer_answered": {
      ja: "このカードにはもう回答できません",
      en: "This card no longer accepts answers.",
      "zh-CN": "此卡片已无法作答。",
    },
    "chat.closed": {
      ja: "このカードは終了しました",
      en: "This card is closed.",
      "zh-CN": "此卡片已关闭。",
    },
    "chat.content": {
      ja: "中身",
      en: "Content",
      "zh-CN": "内容",
    },
    "chat.default": {
      ja: "(既定)",
      en: "(default)",
      "zh-CN": "(默认)",
    },
    "chat.deny": {
      ja: "拒否",
      en: "Deny",
      "zh-CN": "拒绝",
    },
    "chat.do_not_allow": {
      ja: "許可しない",
      en: "Do not allow",
      "zh-CN": "不允许",
    },
    "chat.done": {
      ja: "実行済み",
      en: "Done",
      "zh-CN": "已执行",
    },
    "chat.failed": {
      ja: "実行に失敗",
      en: "Failed",
      "zh-CN": "执行失败",
    },
    "chat.reply_to_header": {
      ja: "返信先(Reply-To)",
      en: "Reply-To",
      "zh-CN": "回复地址(Reply-To)",
    },
    "chat.address_headers_as_written": {
      ja: "宛先のヘッダー(書かれたまま)",
      en: "Address headers (as written)",
      "zh-CN": "地址头(原样)",
    },
    "chat.channel_name_declared": {
      ja: "名前「{x}」は用意した側の申告(開くのは上の URL)",
      en: "The name “{x}” is what the preparing side wrote (the URL above is what is opened)",
      "zh-CN": "名称“{x}”是准备方填写的(实际打开的是上面的 URL)",
    },
    "chat.from": {
      ja: "差出人",
      en: "From",
      "zh-CN": "发件人",
    },
    "chat.html_only_mail_shown_html": {
      ja: "(HTML だけのメール。HTML のまま表示)",
      en: "(HTML-only mail, shown as HTML source)",
      "zh-CN": "(仅 HTML 的邮件,按 HTML 源显示)",
    },
    "chat.list": {
      ja: "← 一覧",
      en: "← List",
      "zh-CN": "← 列表",
    },
    "chat.loading_failed_scroll_try_again": {
      ja: "読み込みに失敗しました(スクロールでやり直せます)",
      en: "Loading failed (scroll to try again)",
      "zh-CN": "加载失败(滚动可重试)",
    },
    "chat.tool_denied": {
      ja: "自動確認で止められた操作",
      en: "Stopped by the auto check",
      "zh-CN": "被自动检查拦下的操作",
    },
    "chat.tool_denied_why": {
      ja: "({reason})",
      en: " ({reason})",
      "zh-CN": "({reason})",
    },
    "chat.n_more": {
      ja: "(ほか {n} 件)",
      en: "({n} more)",
      "zh-CN": "(另有 {n} 条)",
    },
    "chat.new_mail": {
      ja: "新しいメール",
      en: "New mail",
      "zh-CN": "新邮件",
    },
    "chat.needs_you": {
      ja: "見てほしいことがあります",
      en: "Something for you to look at",
      "zh-CN": "有需要您查看的内容",
    },
    "chat.status_checked": {
      ja: "確認した",
      en: "Checked",
      "zh-CN": "已确认",
    },
    "chat.status_later": {
      ja: "後で",
      en: "Later",
      "zh-CN": "稍后",
    },
    "chat.status_checked_message": {
      ja: "確認しました",
      en: "Checked.",
      "zh-CN": "已确认。",
    },
    "chat.could_not_send_checked_err": {
      ja: "「確認しました」を送れませんでした: {err}",
      en: "Could not send \"Checked\": {err}",
      "zh-CN": "无法发送「已确认」:{err}",
    },
    "chat.as_file": {
      ja: "📄 ファイルにして渡した",
      en: "\ud83d\udcc4 handed over as a file",
      "zh-CN": "📄 已作为文件交给 AI",
    },
    "chat.talk_from": {
      ja: "{who}から",
      en: "from {who}",
      "zh-CN": "来自 {who}",
    },
    "chat.talk_to": {
      ja: "↗ {who}へ",
      en: "↗ to {who}",
      "zh-CN": "↗ 发给 {who}",
    },
    "chat.talk_node": {
      ja: "枝 {node}",
      en: "branch {node}",
      "zh-CN": "分支 {node}",
    },
    "chat.no_enter": {
      ja: "⏎なし",
      en: "no ⏎",
      "zh-CN": "无 ⏎",
    },
    "chat.no_subagents_yet": {
      ja: "サブエージェントはまだありません",
      en: "No subagents yet",
      "zh-CN": "还没有子代理",
    },
    "chat.no_subject": {
      ja: "(件名なし)",
      en: "(no subject)",
      "zh-CN": "(无主题)",
    },
    "chat.not_allowed": {
      ja: "許可しなかった",
      en: "Not allowed",
      "zh-CN": "未允许",
    },
    "chat.nothing_here_yet": {
      ja: "(まだ内容がありません)",
      en: "(nothing here yet)",
      "zh-CN": "(还没有内容)",
    },
    "chat.other_type_press_enter": {
      ja: "その他(書いて送る)",
      en: "Other (type and press Enter)",
      "zh-CN": "其他(输入后回车)",
    },
    "chat.owner_s_session_watch_only": {
      ja: "{owner}さんのチャット(見るだけ)",
      en: "{owner}'s chat (watch only)",
      "zh-CN": "{owner} 的对话(仅查看)",
    },
    "chat.owner_s_shared_log_read": {
      ja: "{owner}さんが共有したチャット(閲覧のみ)",
      en: "Shared by {owner} (read-only)",
      "zh-CN": "{owner} 共享的对话(只读)",
    },
    "chat.passkey_unlock_expired_open_again": {
      ja: "🔒 パスキーの解錠が切れました。開き直してください",
      en: "🔒 The passkey unlock has expired. Open it again",
      "zh-CN": "🔒 通行密钥解锁已过期。请重新打开",
    },
    "chat.slack_reaction": {
      ja: "リアクションを追加",
      en: "Add a reaction",
      "zh-CN": "添加表情回应",
    },
    "chat.slackflow_workflow": {
      ja: "ワークフロー(名前は用意した側の申告。実行のとき、開いたモーダルの項目が下と同じか照らす)",
      en: "Workflow (the name is what the preparing side wrote; at run time the opened modal's items are checked against the list below)",
      "zh-CN": "工作流(名称由准备方填写;执行时会核对打开的弹窗项目是否与下面一致)",
    },
    "chat.post": {
      ja: "投稿先",
      en: "Post to",
      "zh-CN": "发布到",
    },
    "chat.reading_session_needs_passkey_unlock": {
      ja: "🔒 これを読むにはパスキーでの解錠が要ります。開き直してください",
      en: "🔒 Reading this one needs a passkey unlock. Open it again",
      "zh-CN": "🔒 阅读这里需要用通行密钥解锁。请重新打开",
    },
    "chat.reason_denying_optional": {
      ja: "拒否の理由(なくてもよい)",
      en: "Reason for denying (optional)",
      "zh-CN": "拒绝的理由(可不填)",
    },
    "chat.reply": {
      ja: "返信",
      en: "Reply",
      "zh-CN": "回复",
    },
    "chat.reply_in_thread": {
      ja: "スレッドへの返信",
      en: "Reply in thread",
      "zh-CN": "回复到话题",
    },
    "chat.form_plan_domain": {
      ja: "送り先のドメイン",
      en: "Destination domain",
      "zh-CN": "提交到的域名",
    },
    "chat.form_plan_purpose": {
      ja: "目的(AI の申告)",
      en: "Purpose (as the AI states it)",
      "zh-CN": "目的(AI 自述)",
    },
    "chat.form_plan_mode": {
      ja: "選んだ形",
      en: "Chosen way",
      "zh-CN": "所选方式",
    },
    "chat.form_plan_revoked": {
      ja: "取り消し",
      en: "revoked",
      "zh-CN": "已撤销",
    },
    "chat.form_plan_expired": {
      ja: "期限切れ",
      en: "expired",
      "zh-CN": "已过期",
    },
    "chat.form_plan_revoke": {
      ja: "早めの許可を取り消す",
      en: "Revoke the early permission",
      "zh-CN": "撤销提前许可",
    },
    "chat.form_via_plan": {
      ja: "早めの許可で送った",
      en: "Sent on an early permission",
      "zh-CN": "按提前许可提交",
    },
    "chat.see_everything": {
      ja: "全文を見る",
      en: "See everything",
      "zh-CN": "查看全部",
    },
    "chat.sent": {
      ja: "送り先",
      en: "Sent to",
      "zh-CN": "提交到",
    },
    "chat.session_ended": {
      ja: "終了しました",
      en: "Ended",
      "zh-CN": "已结束",
    },
    "chat.session_ended_exit_code_code": {
      ja: "終了しました (終了コード {code})",
      en: "Ended (exit code {code})",
      "zh-CN": "已结束 (退出码 {code})",
    },
    "chat.shared_owner": {
      ja: "{owner}さんが共有中",
      en: "Shared by {owner}",
      "zh-CN": "{owner} 共享中",
    },
    "chat.subject": {
      ja: "件名",
      en: "Subject",
      "zh-CN": "主题",
    },
    "chat.form_tab_as_is": {
      ja: "開いているタブ {tab} に今入っているまま送る(題「{title}」)",
      en: "Sent as now filled in, in the open tab {tab} (title \"{title}\")",
      "zh-CN": "按已打开的标签页 {tab} 中现在填写的内容发送(标题「{title}」)",
    },
    "chat.form_fields_now": {
      ja: "タブの欄と今の値",
      en: "The tab's fields and their values now",
      "zh-CN": "标签页中的栏目及当前值",
    },
    "chat.form_value_hidden": {
      ja: "(伏せた値 {n} 字、ハッシュ {h}…)",
      en: "(hidden value, {n} characters, hash {h}…)",
      "zh-CN": "(隐藏的值,{n} 个字符,哈希 {h}…)",
    },
    "chat.submit_button": {
      ja: "送信のボタン",
      en: "Submit button",
      "zh-CN": "提交按钮",
    },
    "chat.take_p_on_new_session": {
      ja: "「{p}」を引き取りますか？自分の devbox に新しいチャットを作り、この枝の担当を移します(あとで取り消せます)",
      en: "Take “{p}” on? A new chat starts in your devbox and holds this item (you can undo it)",
      "zh-CN": "接手「{p}」吗？将在你的 devbox 中新建对话并负责此项(之后可撤销)",
    },
    "chat.tap_anywhere_go_back": {
      ja: "画面のどこかをタップすると戻ります",
      en: "Tap anywhere to go back",
      "zh-CN": "点按任意位置返回",
    },
    "chat.thinking": {
      ja: "考え中…",
      en: "Thinking…",
      "zh-CN": "思考中…",
    },
    "chat.thinking_tap_all": {
      ja: "思考(タップで全文)",
      en: "Thinking (tap for all of it)",
      "zh-CN": "思考(点按查看全文)",
    },
    "chat.threads_move_trash": {
      ja: "ゴミ箱へ移すスレッド",
      en: "Threads to move to the trash",
      "zh-CN": "移到垃圾箱的聊天",
    },
    "chat.timed_out_answer_on_terminal": {
      ja: "時間切れのため回答できません",
      en: "The time to answer has expired.",
      "zh-CN": "已超时，无法作答。",
    },
    "chat.to": {
      ja: "宛先",
      en: "To",
      "zh-CN": "收件人",
    },
    "chat.values_fill_in": {
      ja: "入れる値",
      en: "Values to fill in",
      "zh-CN": "填入的值",
    },
    "chat.waiting_answer": {
      ja: "許可を待っています",
      en: "Waiting for your answer",
      "zh-CN": "等待你的答复",
    },
    "chat.waiting_claude_take": {
      ja: "Claude が受け取るのを待っています",
      en: "Waiting for Claude to take it",
      "zh-CN": "等待 Claude 接收",
    },
    "chat.withdrawn": {
      ja: "取り下げ",
      en: "Withdrawn",
      "zh-CN": "已撤回",
    },
    // common
    "meet.summary_more": {
      ja: "ほかの作り方",
      en: "Other ways to make it",
      "zh-CN": "其他生成方式",
    },
    "common.actions": {
      ja: "操作",
      en: "Actions",
      "zh-CN": "操作",
    },
    "common.ai_za": {
      ja: "AI座",
      en: "AI-za",
      "zh-CN": "AI座",
    },
    "common.all": {
      ja: "全部",
      en: "All",
      "zh-CN": "全部",
    },
    "common.all_2": {
      ja: "全部",
      en: "All",
      "zh-CN": "全部",
    },
    "common.allow": {
      ja: "許可",
      en: "Allow",
      "zh-CN": "允许",
    },
    "common.already_running": {
      ja: "動いています",
      en: "Already running.",
      "zh-CN": "正在运行。",
    },
    "common.already_stopped": {
      ja: "止まっています",
      en: "Already stopped.",
      "zh-CN": "已停止。",
    },
    "common.arrange": {
      ja: "並べ替え",
      en: "Arrange",
      "zh-CN": "排序",
    },
    "common.assignees": {
      ja: "担当",
      en: "Assignees",
      "zh-CN": "负责人",
    },
    "common.attachments": {
      ja: "添付",
      en: "Attachments",
      "zh-CN": "附件",
    },
    "common.authentication_failed": {
      ja: "認証に失敗しました",
      en: "Authentication failed",
      "zh-CN": "认证失败",
    },
    "common.auto": {
      ja: "自動",
      en: "auto",
      "zh-CN": "自动",
    },
    "common.need_check": {
      ja: "要確認",
      en: "To check",
      "zh-CN": "待确认",
    },
    "common.need_hand": {
      ja: "要手伝い",
      en: "Needs a hand",
      "zh-CN": "需要帮忙",
    },
    "common.ok": {
      ja: "OK",
      en: "OK",
      "zh-CN": "确定",
    },
    "common.cancel": {
      ja: "キャンセル",
      en: "Cancel",
      "zh-CN": "取消",
    },
    "common.cannot_see_session_no_longer": {
      ja: "このチャットは見られません(共有が外されたか、消されたか、もう一方のホストのものです)",
      en: "You cannot see this chat (no longer shared with you, removed, or on the other host)",
      "zh-CN": "无法查看此对话(已取消共享、已删除或属于另一台主机)",
    },
    "common.cant_resume": {
      ja: "再開できません",
      en: "Can't resume.",
      "zh-CN": "无法继续。",
    },
    "common.checking": {
      ja: "確認中…",
      en: "Checking…",
      "zh-CN": "检查中…",
    },
    "common.choose_drive": {
      ja: "ドライブを選ぶ…",
      en: "Choose a drive…",
      "zh-CN": "选择驱动器…",
    },
    "common.choose_drive_2": {
      ja: "ドライブを選ぶ…",
      en: "Choose a drive…",
      "zh-CN": "选择驱动器…",
    },
    "common.close": {
      ja: "閉じる",
      en: "Close",
      "zh-CN": "关闭",
    },
    "common.co_work": {
      ja: "共同作業",
      en: "Co-work",
      "zh-CN": "协作",
    },
    "common.connect": {
      ja: "接続",
      en: "Connect",
      "zh-CN": "连接",
    },
    "common.continue": {
      ja: "続きから",
      en: "Continue from",
      "zh-CN": "继续",
    },
    "common.copy": {
      ja: "コピー",
      en: "Copy",
      "zh-CN": "复制",
    },
    "common.could_not_create_session_err": {
      ja: "チャットを作成できませんでした: {err}",
      en: "Could not create the chat: {err}",
      "zh-CN": "无法创建对话:{err}",
    },
    "common.could_not_load_err": {
      ja: "読み込めませんでした: {err}",
      en: "Could not load: {err}",
      "zh-CN": "无法加载:{err}",
    },
    "common.could_not_start_authentication": {
      ja: "認証を開始できませんでした",
      en: "Could not start authentication",
      "zh-CN": "无法开始认证",
    },
    "common.could_not_start_login_err": {
      ja: "ログインを開始できませんでした: {err}",
      en: "Could not start the login: {err}",
      "zh-CN": "无法开始登录:{err}",
    },
    "common.default": {
      ja: "既定",
      en: "Default",
      "zh-CN": "默认",
    },
    "common.delete": {
      ja: "削除",
      en: "Delete",
      "zh-CN": "删除",
    },
    "common.deleted": {
      ja: "削除",
      en: "deleted",
      "zh-CN": "已删除",
    },
    "common.delivered": {
      ja: "届いた",
      en: "Delivered",
      "zh-CN": "已送达",
    },
    "common.done": {
      ja: "済み",
      en: "Done",
      "zh-CN": "已完成",
    },
    "common.dont_ask_before_each_ai": {
      ja: "AI の操作をいちいち確認しない(--dangerously-skip-permissions)",
      en: "Don't ask before each AI action (--dangerously-skip-permissions)",
      "zh-CN": "不逐一确认 AI 的操作(--dangerously-skip-permissions)",
    },
    "common.drag_move": {
      ja: "ドラッグで移動",
      en: "Drag to move",
      "zh-CN": "拖动以移动",
    },
    "common.ended": {
      ja: "終了",
      en: "Ended",
      "zh-CN": "结束",
    },
    "common.everyone": {
      ja: "全員",
      en: "Everyone",
      "zh-CN": "所有人",
    },
    "common.everyones_logins": {
      ja: "全員のログイン一覧",
      en: "Everyone's logins",
      "zh-CN": "所有人的登录",
    },
    "common.directory": {
      ja: "ディレクトリ",
      en: "Directory",
      "zh-CN": "目录",
    },
    "common.folder": {
      ja: "フォルダ",
      en: "Folder",
      "zh-CN": "文件夹",
    },
    "common.folder_name": {
      ja: "フォルダの名前",
      en: "Folder name",
      "zh-CN": "文件夹名称",
    },
    "common.hash": {
      ja: "ハッシュ",
      en: "Hash",
      "zh-CN": "哈希",
    },
    "common.host": {
      ja: "ホスト",
      en: "host",
      "zh-CN": "主机",
    },
    "common.host_no_work_tree": {
      ja: "このホストには仕事の木がありません",
      en: "This host has no work tree",
      "zh-CN": "此主机没有工作树",
    },
    "common.kind": {
      ja: "種類",
      en: "Kind",
      "zh-CN": "类型",
    },
    "common.link_2": {
      ja: "リンク",
      en: "link",
      "zh-CN": "链接",
    },
    "common.link_share_save": {
      ja: "接続・共有・保存",
      en: "Connect, share, save",
      "zh-CN": "连接、共享、保存",
    },
    "common.list": {
      ja: "一覧へ",
      en: "To the list",
      "zh-CN": "返回列表",
    },
    "common.busy_note": {
      ja: "処理中…",
      en: "Working…",
      "zh-CN": "处理中…",
    },
    "common.loading": {
      ja: "読み込み中…",
      en: "Loading…",
      "zh-CN": "加载中…",
    },
    "common.loading_failed": {
      ja: "読み込めませんでした({name})。電波を確かめて、もう一度押してください",
      en: "Could not load it ({name}). Check the connection and press again",
      "zh-CN": "未能加载({name})。请检查网络后再按一次",
    },
    "common.log_in": {
      ja: "ログイン",
      en: "Log in",
      "zh-CN": "登录",
    },
    "common.log_in_again": {
      ja: "ログインし直す",
      en: "Log in again",
      "zh-CN": "重新登录",
    },
    "common.log_out": {
      ja: "ログアウト",
      en: "Log out",
      "zh-CN": "退出登录",
    },
    "common.logged_in": {
      ja: "ログイン済み",
      en: "Logged in",
      "zh-CN": "已登录",
    },
    "common.mail": {
      ja: "メール",
      en: "Mail",
      "zh-CN": "邮件",
    },
    "common.make_new_folder": {
      ja: "新しいフォルダを作る",
      en: "Make a new folder",
      "zh-CN": "新建文件夹",
    },
    "common.mark_done": {
      ja: "済みにする",
      en: "Mark done",
      "zh-CN": "标为完成",
    },
    "common.me": {
      ja: "自分",
      en: "Me",
      "zh-CN": "我",
    },
    "common.messages": {
      ja: "通",
      en: "messages",
      "zh-CN": "封",
    },
    "common.min": {
      ja: "分",
      en: "min",
      "zh-CN": "分",
    },
    "common.n_hits": {
      ja: "{n}件",
      en: "{n} hits",
      "zh-CN": "{n} 条",
    },
    "common.needs": {
      ja: "要判断",
      en: "Needs you",
      "zh-CN": "需要你决定",
    },
    "common.new": {
      ja: "↓ 新着",
      en: "↓ New",
      "zh-CN": "↓ 新消息",
    },
    "common.new_2": {
      ja: "新規",
      en: "New",
      "zh-CN": "新建",
    },
    "common.new_job": {
      ja: "新しい仕事",
      en: "New job",
      "zh-CN": "新工作",
    },
    "common.new_sessions": {
      ja: "新しいチャット",
      en: "New chats",
      "zh-CN": "新对话",
    },
    "common.no_time_limit": {
      ja: "切らない",
      en: "no time limit",
      "zh-CN": "不限时",
    },
    "common.none": {
      ja: "なし",
      en: "none",
      "zh-CN": "无",
    },
    "common.not_logged_in": {
      ja: "未ログイン",
      en: "Not logged in",
      "zh-CN": "未登录",
    },
    "common.nothing_found": {
      ja: "見つかりませんでした",
      en: "Nothing found",
      "zh-CN": "未找到",
    },
    "common.open": {
      ja: "開く",
      en: "Open",
      "zh-CN": "打开",
    },
    "common.open_subfolder": {
      ja: "サブディレクトリを開く…",
      en: "Open a subdirectory…",
      "zh-CN": "打开子目录…",
    },
    "common.owner": {
      ja: "{owner}さん",
      en: "{owner}",
      "zh-CN": "{owner}",
    },
    "common.period": {
      ja: "。",
      en: ". ",
      "zh-CN": "。",
    },
    "common.person": {
      ja: "人",
      en: "Person",
      "zh-CN": "人",
    },
    "common.read_aloud": {
      ja: "読み上げ",
      en: "Read aloud",
      "zh-CN": "朗读",
    },
    "common.read_aloud_voice_mode": {
      ja: "読み上げ・音声モード",
      en: "Read aloud / voice mode",
      "zh-CN": "朗读 / 语音模式",
    },
    "common.read_only": {
      ja: "閲覧のみ",
      en: "Read-only",
      "zh-CN": "只读",
    },
    "common.remove": {
      ja: "外す",
      en: "Remove",
      "zh-CN": "移除",
    },
    "common.remove_2": {
      ja: "共有を解除",
      en: "Stop sharing",
      "zh-CN": "取消共享",
    },
    "common.rename": {
      ja: "名前を変更",
      en: "Rename",
      "zh-CN": "重命名",
    },
    "common.rename_2": {
      ja: "名前を変更",
      en: "Rename",
      "zh-CN": "更改",
    },
    "common.root": {
      ja: "ルート",
      en: "Root",
      "zh-CN": "root",
    },
    "common.running": {
      ja: "実行中",
      en: "running",
      "zh-CN": "运行中",
    },
    "common.running_2": {
      ja: "実行中",
      en: "Running",
      "zh-CN": "执行中",
    },
    "common.save": {
      ja: "保存",
      en: "Save",
      "zh-CN": "保存",
    },
    "common.screen": {
      ja: "画面",
      en: "Screen",
      "zh-CN": "画面",
    },
    "common.search": {
      ja: "検索",
      en: "Search",
      "zh-CN": "搜索",
    },
    "common.send": {
      ja: "送る",
      en: "Send",
      "zh-CN": "发送",
    },
    "common.send_2": {
      ja: "送る",
      en: "Send",
      "zh-CN": "发送",
    },
    "common.set": {
      ja: "決める",
      en: "Set",
      "zh-CN": "确定",
    },
    "common.settings": {
      ja: "設定",
      en: "Settings",
      "zh-CN": "设置",
    },
    "common.share": {
      ja: "共有",
      en: "Share",
      "zh-CN": "共享",
    },
    "common.shared_owner": {
      ja: "{owner}さんが共有",
      en: "shared by {owner}",
      "zh-CN": "{owner} 共享",
    },
    "common.snoozed": {
      ja: "寝かせ",
      en: "Snoozed",
      "zh-CN": "搁置",
    },
    "common.start": {
      ja: "始める",
      en: "Start",
      "zh-CN": "开始",
    },
    "common.start_2": {
      ja: "始める",
      en: "Start",
      "zh-CN": "开始",
    },
    "common.start_conversation": {
      ja: "ここが会話の最初です",
      en: "This is the start of the conversation",
      "zh-CN": "这是对话的开头",
    },
    "common.state": {
      ja: "状態",
      en: "State",
      "zh-CN": "状态",
    },
    "common.stopped": {
      ja: "止まっている",
      en: "stopped",
      "zh-CN": "已停止",
    },
    "common.stopped_2": {
      ja: "止まっている",
      en: "stopped",
      "zh-CN": "已停止",
    },
    "common.subagents": {
      ja: "サブエージェント",
      en: "Subagents",
      "zh-CN": "子代理",
    },
    "common.take_on": {
      ja: "引き取る",
      en: "Take it on",
      "zh-CN": "接手",
    },
    "common.tap_resume": {
      ja: "タップで再開",
      en: "Tap to resume",
      "zh-CN": "点按以继续",
    },
    "common.tap_stop": {
      ja: "タップで止める",
      en: "Tap to stop",
      "zh-CN": "点按以停止",
    },
    "common.text": {
      ja: "本文",
      en: "Text",
      "zh-CN": "正文",
    },
    "common.todo": {
      ja: "やること",
      en: "To do",
      "zh-CN": "待办",
    },
    "common.try_again": {
      ja: "もう一度お試しください。",
      en: "Please try again.",
      "zh-CN": "请再试一次。",
    },
    "common.turn": {
      ja: "あなたの番",
      en: "Your turn",
      "zh-CN": "轮到你",
    },
    "common.undo": {
      ja: "取り消す",
      en: "Undo",
      "zh-CN": "撤销",
    },
    "common.unlock": {
      ja: "🔓 解錠する",
      en: "🔓 Unlock",
      "zh-CN": "🔓 解锁",
    },
    "common.unreachable": {
      ja: "届かない",
      en: "Unreachable",
      "zh-CN": "无法连接",
    },
    "common.search_view": {
      ja: "🔍 探す",
      en: "🔍 Search",
      "zh-CN": "🔍 搜索",
    },
    "common.usage_view": {
      ja: "📊 利用",
      en: "📊 Usage",
      "zh-CN": "📊 使用",
    },
    "common.use": {
      ja: "使う",
      en: "Use",
      "zh-CN": "使用",
    },
    "common.user": {
      ja: "ユーザー",
      en: "User",
      "zh-CN": "用户",
    },
    "common.username": {
      ja: "ユーザー名",
      en: "Username",
      "zh-CN": "用户名",
    },
    "common.voice": {
      ja: "声",
      en: "Voice",
      "zh-CN": "声音",
    },
    "common.waiting": {
      ja: "あなたの番",
      en: "Your turn",
      "zh-CN": "轮到你",
    },
    "common.waiting_snoozed": {
      ja: "寝かせ",
      en: "Waiting (snoozed)",
      "zh-CN": "等待（搁置）",
    },
    "common.watch": {
      ja: "見る",
      en: "Watch",
      "zh-CN": "查看",
    },
    "common.work": {
      ja: "仕事",
      en: "Work",
      "zh-CN": "工作",
    },
    "common.working": {
      ja: "作業中",
      en: "working",
      "zh-CN": "工作中",
    },
    "common.you": {
      ja: "あなた",
      en: "you",
      "zh-CN": "你",
    },
    // compose
    "compose.could_not_attach_file_err": {
      ja: "ファイルの添付に失敗しました: {err}",
      en: "Could not attach the file: {err}",
      "zh-CN": "添加附件失败:{err}",
    },
    "compose.some_files_not_attached": {
      ja: "次のファイルは添付できませんでした(ほかは添付しました):\n{list}",
      en: "These files could not be attached (the others were):\n{list}",
      "zh-CN": "以下文件未能添加(其他文件已添加):\n{list}",
    },
    "compose.file_too_large_limit_mb": {
      ja: "ファイルが大きすぎます(上限{mb}MB)。",
      en: "The file is too large (limit {mb} MB).",
      "zh-CN": "文件过大(上限 {mb} MB)。",
    },
    "compose.open_session_unsent_text_back": {
      ja: "そのチャットを開くと、送れなかった文が入力欄に戻ります。",
      en: "Open that chat and the unsent text will be back in the input box.",
      "zh-CN": "打开那个对话,未发送的文字会回到输入框。",
    },
    "compose.session_is_stopped": {
      ja: "このチャットは止まっています。",
      en: "This chat has stopped.",
      "zh-CN": "这个对话已停止。",
    },
    "compose.mail_codex_resume_first": {
      ja: "停止マークを押して Email Codex を再開してから、もう一度送ってください",
      en: "Use the stopped indicator to resume Email Codex, then send your message again",
      "zh-CN": "请按停止标记恢复 Email Codex，再重新发送消息",
    },
    "compose.stopped_cannot_resume": {
      ja: "チャットが止まっていて、ここからは再開できないので送っていません",
      en: "the chat has stopped and cannot be resumed from here, so nothing was sent",
      "zh-CN": "对话已停止且无法从这里恢复,所以没有发送",
    },
    "compose.could_not_resume_err": {
      ja: "止まっていたチャットを再開できなかったので送っていません({err})",
      en: "the stopped chat could not be resumed, so nothing was sent ({err})",
      "zh-CN": "无法恢复已停止的对话,所以没有发送({err})",
    },
    "compose.resumed_not_ready": {
      ja: "再開しましたが、{s} 秒のうちに入力を受けられるようにならなかったので送っていません",
      en: "resumed, but it was not ready for input within {s} s, so nothing was sent",
      "zh-CN": "已恢复,但 {s} 秒内未能接受输入,所以没有发送",
    },
    "compose.resuming_then_sending": {
      ja: "止まっていたので再開しています。立ち上がったら送ります",
      en: "It had stopped; resuming it. The text goes in once it is up",
      "zh-CN": "聊天已停止,正在恢复。启动后发送",
    },
    "compose.sending_failed_err": {
      ja: "送信に失敗しました: {err}",
      en: "Sending failed: {err}",
      "zh-CN": "发送失败:{err}",
    },
    "compose.sending_label_failed_err": {
      ja: "「{label}」への送信に失敗しました: {err}",
      en: "Sending to \"{label}\" failed: {err}",
      "zh-CN": "发送到「{label}」失败:{err}",
    },
    // form
    "form.claude_root": {
      ja: "Claude (ルート)",
      en: "Claude (root)",
      "zh-CN": "Claude(root)",
    },
    "form.codex_root": {
      ja: "Codex (ルート)",
      en: "Codex (root)",
      "zh-CN": "Codex(root)",
    },
    "form.conv_shared": {
      ja: "共用",
      en: "shared",
      "zh-CN": "共用",
    },
    "form.could_not_create_folder_err": {
      ja: "ディレクトリを作れませんでした: {err}",
      en: "Could not create the directory: {err}",
      "zh-CN": "无法创建目录:{err}",
    },
    "form.could_not_get_list": {
      ja: "(一覧を取得できません)",
      en: "(could not get the list)",
      "zh-CN": "(无法获取列表)",
    },
    "sessionops.codex_devbox_consent": {
      ja: "「{label}」({sid}) を devbox で操作の確認なしに変えて再開します。以前の確認設定は引き継ぎません。箱の中のファイル変更やコマンド実行を逐一確認しなくなります。続けますか？",
      en: "Resume “{label}” ({sid}) in devbox without action confirmations? The previous confirmation setting will not be retained. File changes and commands inside the container will run without individual confirmation.",
      "zh-CN": "将“{label}”({sid}) 改为在 devbox 中不逐一确认操作并恢复？不会保留以前的确认设置，容器内的文件修改和命令执行将不再逐一确认。",
    },
    "sessionops.codex_devbox_coworked": {
      ja: "共有の相手の文も、確認なしで動きます。",
      en: "What the people you share it with send will also run without confirmation.",
      "zh-CN": "共享对象发送的内容也会不经确认直接执行。",
    },
    "sessionops.codex_devbox_continue": {
      ja: "確認なしで続ける",
      en: "Continue without confirmations",
      "zh-CN": "不再逐一确认并继续",
    },
    "form.codex_devbox_no_confirmation": {
      ja: "この箱では Codex の確認つきは動きません。箱の守りの中で、操作の確認なしで動きます。",
      en: "Codex cannot run with confirmations in this container. It runs without action confirmations, protected by the container.",
      "zh-CN": "Codex 无法在此容器中以确认模式运行。它由容器隔离保护，执行操作时不逐一确认。",
    },
    "form.dont_ask_before_each_ai": {
      ja: "AI の操作をいちいち確認しない(--dangerously-bypass-approvals-and-sandbox)",
      en: "Don't ask before each AI action (--dangerously-bypass-approvals-and-sandbox)",
      "zh-CN": "不逐一确认 AI 的操作(--dangerously-bypass-approvals-and-sandbox)",
    },
    "form.in_no_folder": {
      ja: "(フォルダに入れない)",
      en: "(in no folder)",
      "zh-CN": "(不放入文件夹)",
    },
    "form.demo_ai": {
      ja: "AI",
      en: "AI",
      "zh-CN": "AI",
    },
    "form.demo_room": {
      ja: "部屋",
      en: "Room",
      "zh-CN": "房间",
    },
    "form.demo_room_invite": {
      ja: "招待する・追い出す・部屋を閉じる(部屋の入口のページ)",
      en: "Invite, send out or close the room (the room's door)",
      "zh-CN": "邀请、请出或关闭房间(房间入口页面)",
    },
    "form.name_new_folder": {
      ja: "新しいディレクトリの名前",
      en: "Name of the new directory",
      "zh-CN": "新目录的名称",
    },
    "form.no_drives_found": {
      ja: "(ドライブが見つかりません)",
      en: "(no drives found)",
      "zh-CN": "(未找到驱动器)",
    },
    "form.no_screen_runs_in_session": {
      ja: "マシンのデスクトップ画面を使わずに動きます。",
      en: "Runs without using the machine’s desktop.",
      "zh-CN": "在后台运行，不使用这台机器的桌面。",
    },
    "form.no_subfolders": {
      ja: "(サブディレクトリなし)",
      en: "(no subdirectories)",
      "zh-CN": "(没有子目录)",
    },
    "form.screen_runs_in_desktop_session": {
      ja: "マシンのデスクトップ画面で動きます。",
      en: "Runs in the machine’s desktop session.",
      "zh-CN": "在这台机器的桌面会话中运行。",
    },
    "form.start_in_background": {
      ja: "裏で動く",
      en: "No screen",
      "zh-CN": "后台运行",
    },
    "form.start_with_screen": {
      ja: "画面あり",
      en: "Desktop",
      "zh-CN": "桌面运行",
    },
    "form.shell_root": {
      ja: "Shell (ルート)",
      en: "Shell (root)",
      "zh-CN": "Shell(root)",
    },
    // index
    "form.ssh_machines": {
      ja: "ssh 機",
      en: "ssh machines",
      "zh-CN": "ssh 机器",
    },
    "apps_ports.title": {
      ja: "ほかの人に見せているページ",
      en: "Pages others can open",
      "zh-CN": "他人可打开的页面",
    },
    "apps_ports.about": {
      ja: "あなたの devbox で動いているページのうち、ほかの人が開ける番号です。開けるのは、チャットの AI が頼み、あなたが許可した時だけです。",
      en: "The ports of your devbox that others can open. One is opened only when the AI in a chat asks and you allow it.",
      "zh-CN": "您的 devbox 中他人可打开的端口。只有聊天中的 AI 提出请求并经您允许后才会开放。",
    },
    "apps_ports.none": {
      ja: "いま見せているページはありません。",
      en: "Nothing is open to others now.",
      "zh-CN": "目前没有向他人开放的页面。",
    },
    "apps_ports.everyone": {
      ja: "全員",
      en: "everyone",
      "zh-CN": "所有人",
    },
    "apps_ports.row": {
      ja: "{people} に、{until} まで",
      en: "for {people}, until {until}",
      "zh-CN": "对 {people} 开放，至 {until}",
    },
    "apps_ports.close": {
      ja: "閉じる",
      en: "Close",
      "zh-CN": "关闭",
    },
    "home_pc.about": {
      ja: "自宅の PC を登録すると、AI座 からその PC で Claude とシェルを使えます。使えるのはあなただけです。PC がついていて、このサーバーのネットワークにつながっている間だけ届きます。",
      en: "Register a PC at home to use Claude and a shell on it from here. Only you can use it, while the PC is on and connected to this server's network.",
      "zh-CN": "登记家里的电脑后，可从这里在该电脑上使用 Claude 和终端。只有您能使用，且需电脑开机并连接到此服务器的网络。",
    },
    "home_pc.admin_note": {
      ja: "管理者のアカウントで登録すると、AI座 から動かす物(Claude やシェル)が、管理者の権限で動くことがあります。気になる時は、管理者でないアカウントで登録してください。",
      en: "If you register with an administrator account, what is run from here (Claude, shells) may run with administrator rights. If that worries you, register with an account that is not an administrator.",
      "zh-CN": "若用管理员账户登记，从这里运行的程序(Claude、终端)可能会以管理员权限运行。如有顾虑，请用非管理员账户登记。",
    },
    "home_pc.seen": {
      ja: "PC からこのサーバーへの接続は、サーバーにログインできる人なら一覧で見られます。見えるのは、つながっている時間と接続元の IP アドレス(VPN を通すなら VPN の IP アドレス)で、通信の中身は見えません。",
      en: "Anyone who can log in to this server can list the connections to it, your PC's included: when it is connected and the IP address it comes from (the VPN's, if it goes through one). What is sent cannot be seen.",
      "zh-CN": "能登录此服务器的人可以列出到服务器的连接，包括你的电脑：可看到连接的时间和来源 IP 地址(经由 VPN 时为 VPN 的 IP 地址)，看不到通信内容。",
    },
    "home_pc.usage": {
      ja: "自宅のチャットも、利用の表の数に入ります。",
      en: "Chats on the PC at home are counted in the usage table too.",
      "zh-CN": "家里电脑上的聊天也会计入使用情况表。",
    },
    "home_pc.add": {
      ja: "PC を登録する",
      en: "Register a PC",
      "zh-CN": "登记电脑",
    },
    "home_pc.again": {
      ja: "もう一度",
      en: "Once more",
      "zh-CN": "再试一次",
    },
    "home_pc.check": {
      ja: "つながりを確かめる",
      en: "Check the connection",
      "zh-CN": "检查连接",
    },
    "home_pc.check_login": {
      ja: "つながりました。次に「Claude にログイン」を押してください。",
      en: "Connected. Next, press “Log in to Claude”.",
      "zh-CN": "已连接。接下来请按“登录 Claude”。",
    },
    "home_pc.check_logon": {
      ja: "つながりました。ただ、PC にログオンしていないのでチャットを始められません。",
      en: "Connected, but nobody is logged on to the PC, so chats cannot start.",
      "zh-CN": "已连接，但电脑尚未登录，无法开始聊天。",
    },
    "home_pc.check_off": {
      ja: "つながりません。PC がついていて、このサーバーのネットワーク(自宅からは VPN など)につながっているか見てください。つながるまで1分ほどかかることがあります。",
      en: "Not connected. See that the PC is on and connected to this server's network (by VPN, for example, from home). It can take about a minute.",
      "zh-CN": "无法连接。请确认电脑已开机并连接到此服务器的网络(在家时例如通过 VPN)。可能需要约一分钟。",
    },
    "home_pc.check_ok": {
      ja: "使えます。チャットを始める画面の「どこで」から選べます。",
      en: "Ready. Pick it under “Where” when you start a chat.",
      "zh-CN": "可以使用。开始聊天时可在“位置”中选择。",
    },
    "home_pc.check_other": {
      ja: "登録した PC と様子が違います。心当たりが無ければ「登録をやめる」を押してください。",
      en: "This does not look like the PC you registered. If you do not know why, press “End the registration”.",
      "zh-CN": "与登记的电脑不一致。若不清楚原因，请按“取消登记”。",
    },
    "home_pc.check_unsure": {
      ja: "つながりました。Claude にログイン済みかは分かりませんでした。チャットを始めてみて、ログインが要ると出たら「Claude にログイン」を押してください。",
      en: "Connected, but it could not be told whether Claude is logged in. Try starting a chat; if it asks for a login, press “Log in to Claude”.",
      "zh-CN": "已连接，但无法确认 Claude 是否已登录。请先开始聊天；如提示需要登录，请按“登录 Claude”。",
    },
    "home_pc.do_register": {
      ja: "登録する",
      en: "Register",
      "zh-CN": "登记",
    },
    "home_pc.end": {
      ja: "登録をやめる",
      en: "End the registration",
      "zh-CN": "取消登记",
    },
    "home_pc.end_confirm": {
      ja: "登録をやめますか？この PC で動いているチャットは終わり、再開できません。もう一度使うには登録し直します。",
      en: "End the registration? Chats running on this PC end and cannot be resumed. To use it again, register it anew.",
      "zh-CN": "要取消登记吗？在该电脑上运行的聊天将结束且无法恢复。再次使用需要重新登记。",
    },
    "home_pc.ended": {
      ja: "登録をやめました。PC の中の片づけは、PC の PowerShell か cmd で C:\\ProgramData\\aiza-home\\aiza-home remove を動かしてください。",
      en: "Registration ended. To clean up the PC itself, run C:\\ProgramData\\aiza-home\\aiza-home remove in PowerShell or cmd on it.",
      "zh-CN": "已取消登记。要清理电脑，请在电脑的 PowerShell 或 cmd 中运行 C:\\ProgramData\\aiza-home\\aiza-home remove。",
    },
    "home_pc.ended_running": {
      ja: "登録をやめました。PC の中で動いている物は、止まっていないかもしれません。PC の PowerShell か cmd で C:\\ProgramData\\aiza-home\\aiza-home remove を動かしてください。",
      en: "Registration ended. What was running on the PC may not have stopped: run C:\\ProgramData\\aiza-home\\aiza-home remove in PowerShell or cmd on it.",
      "zh-CN": "已取消登记。电脑中运行的程序可能尚未停止，请在电脑的 PowerShell 或 cmd 中运行 C:\\ProgramData\\aiza-home\\aiza-home remove。",
    },
    "home_pc.get_script": {
      ja: "台本をダウンロード",
      en: "Download the script",
      "zh-CN": "下载脚本",
    },
    "home_pc.impact": {
      ja: "{label}(アカウント {account})を登録しますか？\n\nこの PC であなたが読めるファイル・ログイン済みの物・同期フォルダ・共有ドライブに、AI座 の Claude とシェルが届きます。",
      en: "Register {label} (account {account})?\n\nClaude and shells started from here will reach the files you can read, what you are logged in to, synced folders and shared drives on this PC.",
      "zh-CN": "要登记 {label}(账户 {account})吗？\n\n从这里启动的 Claude 和终端将能访问您在该电脑上可读的文件、已登录的内容、同步文件夹和共享驱动器。",
    },
    "home_pc.impact_admin": {
      ja: "このアカウントは管理者です。PC 全体の設定と、ほかのアカウントの物にも及ぶおそれがあります。",
      en: "This account is an administrator: settings of the whole PC and other accounts may be affected too.",
      "zh-CN": "该账户是管理员：可能影响整台电脑的设置以及其他账户。",
    },
    "home_pc.left": {
      ja: "登録をやめる処理が、まだ終わっていません。自動でもやり直しますが、「もう一度」を押すとすぐやり直します。",
      en: "Ending the registration is not finished yet. It is tried again by itself; press “Once more” to try now.",
      "zh-CN": "取消登记尚未完成。系统会自动重试，也可按“再试一次”立即重试。",
    },
    "home_pc.login": {
      ja: "Claude にログイン",
      en: "Log in to Claude",
      "zh-CN": "登录 Claude",
    },
    "home_pc.login_again": {
      ja: "この PC の Claude は、もうログイン済みです。そのままチャットを始められます。別のアカウントに替えるなど、ログインし直しますか?",
      en: "Claude on this PC is already logged in, and you can start a chat as it is. Log in again anyway, for example to change accounts?",
      "zh-CN": "这台电脑上的 Claude 已登录，可以直接开始聊天。是否要重新登录(例如更换账号)?",
    },
    "home_pc.name": {
      ja: "この PC の名前",
      en: "A name for this PC",
      "zh-CN": "这台电脑的名称",
    },
    "home_pc.next": {
      ja: "登録へ進む",
      en: "Go on",
      "zh-CN": "继续登记",
    },
    "home_pc.not_ready": {
      ja: "登録の台本が、まだこのホストに入っていません。",
      en: "The registration script is not on this host yet.",
      "zh-CN": "此主机上还没有登记脚本。",
    },
    "home_pc.numbered": {
      ja: "自宅の PC {n}",
      en: "PC at home {n}",
      "zh-CN": "家里的电脑 {n}",
    },
    "home_pc.option_off": {
      ja: "(つながっていません)",
      en: " (not connected)",
      "zh-CN": "(未连接)",
    },
    "home_pc.paste": {
      ja: "PC に出た文(AIZAHOME1. で始まる)",
      en: "The text the PC printed (starts with AIZAHOME1.)",
      "zh-CN": "电脑上显示的文字(以 AIZAHOME1. 开头)",
    },
    "home_pc.registered": {
      ja: "登録しました。PC の黒い窓で Enter を押してから、「つながりを確かめる」を押してください。窓を閉じていたら、PC の PowerShell か cmd で C:\\ProgramData\\aiza-home\\aiza-home on を動かします。",
      en: "Registered. Press Enter in the black window on the PC, then “Check the connection” here. If you closed that window, run C:\\ProgramData\\aiza-home\\aiza-home on in PowerShell or cmd on the PC.",
      "zh-CN": "已登记。请在电脑的黑色窗口中按 Enter，再按“检查连接”。若已关闭该窗口，请在电脑的 PowerShell 或 cmd 中运行 C:\\ProgramData\\aiza-home\\aiza-home on。",
    },
    "home_pc.with_screen": {
      ja: "端末の画面も使う(画面あり)",
      en: "Use the terminal screen too",
      "zh-CN": "同时使用终端画面",
    },
    "home_pc.skip_note": {
      ja: "自動: 危ないと判断した操作だけ止めるか聞き、ほかはその PC であなたが触れる物を聞かずに読み書きします。使えないときは確認ありで始まります。確認あり: 書き換えやコマンドの前にカードで聞きます。作業フォルダの中を読むことなどは聞きません。確認しない: その PC であなたが触れる物すべてを、何も聞かずに読み書きします。",
      en: "Auto: stops or asks about only what it judges risky, and otherwise reads and writes anything you can access on that PC without asking. Where it is not available, the chat starts in Ask. Ask: a card before changes and commands; reading in its working folder and the like is not asked about. Don't ask: reads and writes everything you can access on that PC, asking nothing.",
      "zh-CN": "自动:只阻止或询问判断为危险的操作，其余会不经询问读写您在该电脑上能访问的内容。无法使用时以“询问”开始。询问:修改和执行命令前用卡片确认，读取工作文件夹中的内容等不会询问。不询问:不经任何询问读写您在该电脑上能访问的一切。",
    },
    "home_pc.mode": {
      ja: "モード",
      en: "Mode",
      "zh-CN": "模式",
    },
    "home_pc.mode_auto": {
      ja: "自動(Auto)",
      en: "Auto",
      "zh-CN": "自动(Auto)",
    },
    "home_pc.mode_ask": {
      ja: "確認あり",
      en: "Ask",
      "zh-CN": "询问",
    },
    "home_pc.mode_skip": {
      ja: "確認しない",
      en: "Don't ask",
      "zh-CN": "不询问",
    },
    "home_pc.state_active": {
      ja: "使えます",
      en: "Usable",
      "zh-CN": "可用",
    },
    "home_pc.state_off": {
      ja: "つながっていません",
      en: "Not connected",
      "zh-CN": "未连接",
    },
    "home_pc.state_on": {
      ja: "つながっています",
      en: "Connected",
      "zh-CN": "已连接",
    },
    "home_pc.state_pending": {
      ja: "登録の途中",
      en: "Being registered",
      "zh-CN": "登记中",
    },
    "home_pc.step1": {
      ja: "1. 台本をダウンロードして、自宅の PC で開いて動かします。PC は、このサーバーのネットワーク(VPN など)につないでおきます。",
      en: "1. Download the script, then open and run it on the PC at home. The PC must be on this server's network (by VPN, for example).",
      "zh-CN": "1. 下载脚本，在家里的电脑上打开并运行。电脑须先连接到此服务器的网络(例如通过 VPN)。",
    },
    "home_pc.step2": {
      ja: "2. 黒い窓の最後に出た文を全部コピーして、ここに貼ります。黒い窓は開いたままにします。",
      en: "2. Copy all of the text printed at the end of the black window and paste it here. Leave that window open.",
      "zh-CN": "2. 复制黑色窗口最后显示的全部文字，粘贴到这里。黑色窗口保持打开。",
    },
    "home_pc.step3": {
      ja: "3. ここで登録が済んでから、黒い窓で Enter を押します(先に押すと、コピーした文が消えます)。",
      en: "3. Once registered here, press Enter in the black window (pressing it first clears the copied text).",
      "zh-CN": "3. 在这里登记完成后，再在黑色窗口中按 Enter(先按会清除已复制的文字)。",
    },
    "home_pc.stop_making": {
      ja: "登録を取りやめる",
      en: "Give up registering",
      "zh-CN": "放弃登记",
    },
    "home_pc.taken": {
      ja: "この PC の通り道の番号を、別の物が使っています。管理者に知らせてください。",
      en: "Something else holds this PC's way in. Tell the administrator.",
      "zh-CN": "该电脑的通道编号被其他程序占用。请告知管理员。",
    },
    "home_pc.title": {
      ja: "自宅の PC",
      en: "My PC at home",
      "zh-CN": "家里的电脑",
    },
    "home_pc.unreadable": {
      ja: "この PC の登録の記録が読めないので、使えません。登録をやめて、登録し直してください。",
      en: "The record of this PC's registration cannot be read, so it cannot be used. End the registration and register it again.",
      "zh-CN": "无法读取该电脑的登记记录，因此无法使用。请取消登记后重新登记。",
    },
    "home_pc.unlock": {
      ja: "解錠して見る",
      en: "Unlock to see",
      "zh-CN": "解锁查看",
    },
    "index.account": {
      ja: "アカウント",
      en: "Account",
      "zh-CN": "账户",
    },
    "index.account_etc": {
      ja: "アカウントなど",
      en: "Account and more",
      "zh-CN": "账户等",
    },
    "index.claude_login_card": {
      ja: "Claude Code のログイン",
      en: "Claude Code sign-in",
      "zh-CN": "Claude Code 登录",
    },
    "index.codex_login_card": {
      ja: "Codex のログイン",
      en: "Codex sign-in",
      "zh-CN": "Codex 登录",
    },
    "index.ai_za_company_people_who": {
      ja: "AI座 は、会社・部署・研究室など、仕事を共に進める仲間の座です。座の中の人々と AI たちが、一緒に仕事を進めます。",
      en: "AI-za is the company of people who work together — a company, a department, a lab. The people and AIs in it move the work forward together.",
      "zh-CN": "AI座 是一起推进工作的伙伴之「座」——公司、部门、研究室等。座内的人们和 AI 们一起推进工作。",
    },
    "index.people_turn_tab": {
      ja: "あなたの番",
      en: "Your turn",
      "zh-CN": "轮到你",
    },
    "mdview.title": {
      ja: "Markdown",
      en: "Markdown",
      "zh-CN": "Markdown",
    },
    "mdview.raw": {
      ja: "生のテキスト",
      en: "Raw text",
      "zh-CN": "原始文本",
    },
    "mdview.rendered": {
      ja: "整えて表示",
      en: "Formatted",
      "zh-CN": "排版显示",
    },
    "mdview.download": {
      ja: "ダウンロード",
      en: "Download",
      "zh-CN": "下载",
    },
    "mdview.no_file": {
      ja: "開くファイルが指定されていません",
      en: "No file was given to open",
      "zh-CN": "没有指定要打开的文件",
    },
    "index.all_of_it": {
      ja: "全部",
      en: "All",
      "zh-CN": "全部",
    },
    "index.back_live": {
      ja: "● 今の画面に戻る",
      en: "● Back to live",
      "zh-CN": "● 返回实时",
    },
    "index.back_live_view": {
      ja: "最新の表示に戻る",
      en: "Back to the live view",
      "zh-CN": "返回实时画面",
    },
    "index.recheck_login": {
      ja: "ログイン状態を再確認",
      en: "Recheck sign-in status",
      "zh-CN": "重新检查登录状态",
    },
    "index.claude_host": {
      ja: "Claude (ホスト)",
      en: "Claude (host)",
      "zh-CN": "Claude(主机)",
    },
    "index.codex_host": {
      ja: "Codex (ホスト)",
      en: "Codex (host)",
      "zh-CN": "Codex(主机)",
    },
    "index.create_new_folder_here": {
      ja: "ここに新しいディレクトリを作る",
      en: "Create a new directory here",
      "zh-CN": "在此新建目录",
    },
    "index.display": {
      ja: "表示",
      en: "Display",
      "zh-CN": "显示",
    },
    "index.display_etc": {
      ja: "表示など",
      en: "Display and more",
      "zh-CN": "显示等",
    },
    "index.driving": {
      ja: "運転中",
      en: "Driving",
      "zh-CN": "驾驶中",
    },
    "index.connection_doctor": {
      ja: "接続診断（管理者用）",
      en: "Connection diagnostics (administrators)",
      "zh-CN": "连接诊断（管理员）",
    },
    "index.everyones_logins": {
      ja: "🧑‍🤝‍🧑 全員のログイン一覧",
      en: "🧑‍🤝‍🧑 Everyone's logins",
      "zh-CN": "🧑‍🤝‍🧑 所有人的登录",
    },
    "index.existing_tmux_sessions": {
      ja: "既存のtmuxセッション",
      en: "Existing tmux sessions",
      "zh-CN": "现有的 tmux 会话",
    },
    "index.in_work_tree_can_see": {
      ja: "✅ の仕事の木で、どの仕事が誰(人か AI か)の番かが見えます。",
      en: "In the ✅ work tree you can see who (a person or an AI) holds the ball for each job.",
      "zh-CN": "在 ✅ 的工作树中,可以看到每项工作的球在谁(人还是 AI)手里。",
    },
    "index.base": {
      ja: "地の色",
      en: "Base colour",
      "zh-CN": "底色",
    },
    "index.accent": {
      ja: "強調の色",
      en: "Accent colour",
      "zh-CN": "强调色",
    },
    "index.base_neutral": {
      ja: "ニュートラル",
      en: "Neutral",
      "zh-CN": "中性",
    },
    "index.base_stone": {
      ja: "ストーン",
      en: "Stone",
      "zh-CN": "石色",
    },
    "index.base_zinc": {
      ja: "ジンク",
      en: "Zinc",
      "zh-CN": "锌色",
    },
    "index.base_gray": {
      ja: "グレー",
      en: "Gray",
      "zh-CN": "灰色",
    },
    "index.base_slate": {
      ja: "スレート",
      en: "Slate",
      "zh-CN": "石板色",
    },
    "index.accent_none": {
      ja: "なし",
      en: "None",
      "zh-CN": "无",
    },
    "index.accent_blue": {
      ja: "青",
      en: "Blue",
      "zh-CN": "蓝",
    },
    "index.accent_green": {
      ja: "緑",
      en: "Green",
      "zh-CN": "绿",
    },
    "index.accent_orange": {
      ja: "オレンジ",
      en: "Orange",
      "zh-CN": "橙",
    },
    "index.accent_red": {
      ja: "赤",
      en: "Red",
      "zh-CN": "红",
    },
    "index.accent_rose": {
      ja: "ローズ",
      en: "Rose",
      "zh-CN": "玫瑰",
    },
    "index.accent_violet": {
      ja: "バイオレット",
      en: "Violet",
      "zh-CN": "紫罗兰",
    },
    "index.accent_yellow": {
      ja: "黄",
      en: "Yellow",
      "zh-CN": "黄",
    },
    "index.theme": {
      ja: "明暗",
      en: "Light or dark",
      "zh-CN": "明暗",
    },
    "index.theme_dark": {
      ja: "暗い",
      en: "Dark",
      "zh-CN": "深色",
    },
    "index.theme_light": {
      ja: "明るい",
      en: "Light",
      "zh-CN": "浅色",
    },
    "index.theme_system": {
      ja: "端末に合わせる",
      en: "As the device",
      "zh-CN": "跟随设备",
    },
    "index.language": {
      ja: "表示言語",
      en: "Language",
      "zh-CN": "显示语言",
    },
    "index.link_it": {
      ja: "結ぶ",
      en: "Link it",
      "zh-CN": "关联",
    },
    "index.log_out": {
      ja: "ログアウト",
      en: "Log out",
      "zh-CN": "退出登录",
    },
    "index.machine_work_on": {
      ja: "操作対象のマシン",
      en: "Machine to work on",
      "zh-CN": "要操作的机器",
    },
    "index.name_optional": {
      ja: "名前(任意)",
      en: "Name (optional)",
      "zh-CN": "名称(可选)",
    },
    "index.next": {
      ja: "次 ›",
      en: "Next ›",
      "zh-CN": "下一个 ›",
    },
    "index.next_session": {
      ja: "次のチャット",
      en: "Next chat",
      "zh-CN": "下一个对话",
    },
    "index.notifications": {
      ja: "通知",
      en: "Notifications",
      "zh-CN": "通知",
    },
    "index.movein": {
      ja: "🧳 Desktop から引っ越す",
      en: "🧳 Move in from Desktop",
      "zh-CN": "🧳 从 Desktop 搬过来",
    },
    "movein.about": {
      ja: "PC の Claude Code(Desktop・CLI)の設定・スキル・コマンド・エージェント・決まり・CLAUDE.md を、この devbox の Claude に移します。会話・ログイン情報は移しません。届いた物はここで見て、選んだ物だけを入れます。",
      en: "Moves the settings, skills, commands, agents, rules and CLAUDE.md of Claude Code on your PC (Desktop or CLI) to this devbox's Claude. Conversations and logins are not moved. You look at what arrives here and put in only what you pick.",
      "zh-CN": "把 PC 上 Claude Code(Desktop・CLI)的设置、技能、命令、代理、规则和 CLAUDE.md 移到这个 devbox 的 Claude。对话和登录信息不移。到达的内容在这里查看,只放入你选的。",
    },
    "movein.paste_only_own": {
      ja: "頼み文は、自分の AI座 のこの画面からコピーした物だけを貼ってください。メールやチャットで届いた引っ越しの文は貼らないでください。",
      en: "Paste only the request you copied from this screen of your own AI-za. Never paste a move-in text that came by mail or chat.",
      "zh-CN": "只粘贴从你自己的 AI座 这个页面复制的请求文。不要粘贴通过邮件或聊天收到的搬家文。",
    },
    "movein.make_ticket": {
      ja: "受け取り口を作る",
      en: "Make a receiver",
      "zh-CN": "创建接收口",
    },
    "movein.pick_file": {
      ja: "ファイルを選んで上げる",
      en: "Upload a file",
      "zh-CN": "选择文件上传",
    },
    "movein.check_again": {
      ja: "届いた物を確かめる",
      en: "Check what has arrived",
      "zh-CN": "查看已到达的内容",
    },
    "movein.host_line": {
      ja: "上げ先: {host} — あなたの AI座 です。Desktop の Claude が別の上げ先を言ったら止めてください。",
      en: "Uploads to: {host} — your AI-za. If the Desktop Claude names another destination, stop.",
      "zh-CN": "上传目标: {host} — 你的 AI座。如果 Desktop 的 Claude 说出别的目标,请停止。",
    },
    "movein.ticket_until": {
      ja: "{time} まで1回だけ使えます。下の文を Desktop の Claude Code に貼ってください。",
      en: "Usable once, until {time}. Paste the text below into the Desktop Claude Code.",
      "zh-CN": "到 {time} 为止只能用一次。请把下面的文粘贴到 Desktop 的 Claude Code。",
    },
    "movein.copy": {
      ja: "⧉ コピー",
      en: "⧉ Copy",
      "zh-CN": "⧉ 复制",
    },
    "movein.copied": {
      ja: "コピーしました",
      en: "Copied",
      "zh-CN": "已复制",
    },
    "movein.too_large": {
      ja: "1 GB までです",
      en: "1 GB at most",
      "zh-CN": "最多 1 GB",
    },
    "movein.waiting_head": {
      ja: "届いた物 — {time}・{n} 個",
      en: "Arrived — {time}, {n} files",
      "zh-CN": "已到达 — {time}・{n} 个",
    },
    "movein.sha_line": {
      ja: "SHA-256 の頭8桁: {sha}。Desktop の Claude が言った8桁と合わなければ、入れずに捨ててください。",
      en: "First 8 of SHA-256: {sha}. If they don't match the 8 the Desktop Claude said, discard it without putting anything in.",
      "zh-CN": "SHA-256 前 8 位: {sha}。如果与 Desktop 的 Claude 说的 8 位不一致,不要放入,直接丢弃。",
    },
    "movein.instructions_note": {
      ja: "スキル・コマンド・エージェント・CLAUDE.md・決まり(rules)は、この devbox で動く Claude への指示になります(人と一緒に作業するときに動く Claude にも効きます)。知らない物は入れないでください。",
      en: "Skills, commands, agents, CLAUDE.md and rules become instructions to the Claude that runs in this devbox (also when it works with others). Don't put in what you don't know.",
      "zh-CN": "技能、命令、代理、CLAUDE.md 和规则会成为在这个 devbox 中运行的 Claude 的指示(与他人协作时运行的 Claude 也受影响)。不认识的不要放入。",
    },
    "movein.status_new": {
      ja: "新しい",
      en: "new",
      "zh-CN": "新的",
    },
    "movein.status_same": {
      ja: "同じ",
      en: "same",
      "zh-CN": "相同",
    },
    "movein.status_differs": {
      ja: "違う",
      en: "differs",
      "zh-CN": "不同",
    },
    "movein.exec_mark": {
      ja: "(実行の印は外して入れます)",
      en: "(put in without the exec bit)",
      "zh-CN": "(去掉执行标记后放入)",
    },
    "movein.show_content": {
      ja: "中を見る",
      en: "Show what is in it",
      "zh-CN": "查看内容",
    },
    "movein.settings_replace": {
      ja: "選んだ鍵は、今の値を丸ごと置き換えます(permissions なら今の allow・deny も)。前の settings.json は ~/.claude/backups/ に残ります。",
      en: "A picked key replaces its value now as a whole (for permissions, the allow and deny there now too). The settings.json before is kept in ~/.claude/backups/.",
      "zh-CN": "所选的键会整体替换当前值(permissions 的话,当前的 allow・deny 也会被替换)。之前的 settings.json 保留在 ~/.claude/backups/。",
    },
    "movein.diff_more": {
      ja: "⚠ ここで切れています。続きが {n} 行あります。長い物は devbox で入れた後に開いて確かめるか、入れないでください。",
      en: "⚠ Cut here: {n} more lines follow. Check a long one by opening it in the devbox after putting it in, or don't put it in.",
      "zh-CN": "⚠ 在此截断,后面还有 {n} 行。长的内容请放入后在 devbox 中打开确认,或者不要放入。",
    },
    "movein.big_note": {
      ja: "1 MB を超える物・文字でない物は、中を出さず大きさと SHA-256 だけを出します。",
      en: "Over 1 MB or not text: only the size and SHA-256 are shown, not what is in it.",
      "zh-CN": "超过 1 MB 或非文本的内容不显示内容,只显示大小和 SHA-256。",
    },
    "movein.big_new": {
      ja: "届いた物: {size}・{sha}…",
      en: "Arrived: {size}, {sha}…",
      "zh-CN": "已到达: {size}・{sha}…",
    },
    "movein.big_now": {
      ja: "いまの物: {size}・{sha}…",
      en: "Now: {size}, {sha}…",
      "zh-CN": "当前: {size}・{sha}…",
    },
    "movein.show_diff": {
      ja: "違いを見る",
      en: "Show the difference",
      "zh-CN": "查看差异",
    },
    "movein.no_diff": {
      ja: "(違いはありません)",
      en: "(no difference)",
      "zh-CN": "(没有差异)",
    },
    "movein.settings_head": {
      ja: "settings.json の鍵",
      en: "settings.json keys",
      "zh-CN": "settings.json 的键",
    },
    "movein.now_value": {
      ja: "いまの値:",
      en: "Now:",
      "zh-CN": "当前值:",
    },
    "movein.kind_safe": {
      ja: "見た目など(初めから選んであります)",
      en: "look and the like (picked at first)",
      "zh-CN": "外观等(默认已选)",
    },
    "movein.kind_runs": {
      ja: "⚠ コマンドを動かす",
      en: "⚠ runs commands",
      "zh-CN": "⚠ 会运行命令",
    },
    "movein.kind_permissions": {
      ja: "⚠ 許可を変える",
      en: "⚠ changes permissions",
      "zh-CN": "⚠ 更改权限",
    },
    "movein.kind_outside": {
      ja: "⚠ 外から物を読み込む",
      en: "⚠ loads things from outside",
      "zh-CN": "⚠ 从外部加载内容",
    },
    "movein.kind_env": {
      ja: "⚠ 環境変数(通り道・鍵を変えうる)",
      en: "⚠ environment (may change routes and keys)",
      "zh-CN": "⚠ 环境变量(可能改变路由和密钥)",
    },
    "movein.kind_never": {
      ja: "入れない(この AI座 では効かせない)",
      en: "not put in (not on this AI-za)",
      "zh-CN": "不放入(在此 AI座 中不生效)",
    },
    "movein.kind_unknown": {
      ja: "知らない鍵(入れない)",
      en: "unknown key (not put in)",
      "zh-CN": "未知的键(不放入)",
    },
    "movein.flagged_head": {
      ja: "秘密に見える行があったので受け取らなかった物",
      en: "Not kept: lines that look secret",
      "zh-CN": "因有看似机密的行而未接收",
    },
    "movein.flag_hit": {
      ja: "{line} 行目({kind})",
      en: "line {line} ({kind})",
      "zh-CN": "第 {line} 行({kind})",
    },
    "movein.dropped_head": {
      ja: "外した物({n})",
      en: "Left out ({n})",
      "zh-CN": "已排除({n})",
    },
    "movein.plugins_head": {
      ja: "プラグイン",
      en: "Plugins",
      "zh-CN": "插件",
    },
    "movein.plugins_note": {
      ja: "一覧だけです。入れるときは、出どころを確かめてから1つずつ、devbox のチャットで /plugin から入れてください。",
      en: "A list only. To put one in, check where it comes from, then add them one by one with /plugin in a devbox chat.",
      "zh-CN": "仅列表。要安装时,先确认来源,然后在 devbox 的聊天中用 /plugin 逐个安装。",
    },
    "movein.source": {
      ja: "出どころ {src}",
      en: "from {src}",
      "zh-CN": "来源 {src}",
    },
    "movein.mcp_head": {
      ja: "MCP サーバー",
      en: "MCP servers",
      "zh-CN": "MCP 服务器",
    },
    "movein.mcp_note": {
      ja: "一覧だけです(env と headers は届いていません)。使うときは devbox で設定し直してください。",
      en: "A list only (env and headers did not come). Set them up again in the devbox to use them.",
      "zh-CN": "仅列表(env 和 headers 未传来)。要使用请在 devbox 中重新设置。",
    },
    "movein.install": {
      ja: "選んだ物を入れる",
      en: "Put in what is picked",
      "zh-CN": "放入所选",
    },
    "movein.discard": {
      ja: "捨てる",
      en: "Discard",
      "zh-CN": "丢弃",
    },
    "movein.nothing_picked": {
      ja: "何も選んでいません",
      en: "Nothing is picked",
      "zh-CN": "什么都没选",
    },
    "movein.install_confirm": {
      ja: "ファイル {files} 個と設定の鍵 {keys} 個を devbox の ~/.claude に入れます。いまある物は ~/.claude/backups/ に控えます。",
      en: "Put {files} files and {keys} settings keys into the devbox's ~/.claude? What is there now is kept in ~/.claude/backups/.",
      "zh-CN": "将 {files} 个文件和 {keys} 个设置键放入 devbox 的 ~/.claude。现有内容备份到 ~/.claude/backups/。",
    },
    "movein.conv_head": {
      ja: "会話の記録",
      en: "Conversations",
      "zh-CN": "对话记录",
    },
    "movein.conv_after": {
      ja: "入れた会話は devbox の ~/.claude に置かれ、devbox の中の AI から(全員の共同作業の devbox なら研究室の人が AI に頼んでも)読めます。続きから再開すると普通のチャットになり、題が自動で付きます(題は研究室の木に出ることがあり、外の API に送られます)。引っ越す前の部分は、チャットの記録・探す・題・研究の記録には入れません。",
      en: "Conversations you put in go to the devbox's ~/.claude, where the AI in the devbox can read them (and, in a devbox everyone works in together, lab members can ask an AI to). Resumed, one becomes an ordinary chat and gets a title by itself (titles can appear in the lab's tree and are sent to an outside API). What came before the move is not put in the chat record, search, titles or research records.",
      "zh-CN": "放入的对话置于 devbox 的 ~/.claude,devbox 内的 AI 可以读取(若是所有人共同工作的 devbox,实验室成员让 AI 读取也可以)。从中继续后成为普通聊天,并自动生成标题(标题可能出现在实验室的树中,并发送到外部 API)。搬家之前的部分不放入聊天记录、搜索、标题和研究记录。",
    },
    "movein.conv_to": {
      ja: "置き先(AI座 のフォルダ): ",
      en: "Goes to (AI-za folder): ",
      "zh-CN": "放到(AI座 的文件夹): ",
    },
    "movein.suggested": {
      ja: "(おすすめ)",
      en: "(suggested)",
      "zh-CN": "(推荐)",
    },
    "movein.conv_pick_folder": {
      ja: "— 選ぶ —",
      en: "— pick —",
      "zh-CN": "— 选择 —",
    },
    "movein.conv_new_folder": {
      ja: "新しいフォルダを作る…",
      en: "Make a new folder…",
      "zh-CN": "新建文件夹…",
    },
    "movein.conv_new_folder_name": {
      ja: "フォルダの名前(英数字と . _ -)",
      en: "Folder name (letters, digits, . _ -)",
      "zh-CN": "文件夹名(字母数字和 . _ -)",
    },
    "movein.conv_all": {
      ja: "全部({n} 件、{size})",
      en: "All ({n}, {size})",
      "zh-CN": "全部({n} 个,{size})",
    },
    "movein.conv_untitled": {
      ja: "(題なし)",
      en: "(untitled)",
      "zh-CN": "(无标题)",
    },
    "movein.conv_running": {
      ja: "動いているチャットの会話(入れられません)",
      en: "a running chat's conversation (cannot go in)",
      "zh-CN": "正在运行的聊天的对话(无法放入)",
    },
    "movein.conv_exists": {
      ja: "もう在る",
      en: "already there",
      "zh-CN": "已存在",
    },
    "movein.conv_replace": {
      ja: "置き換える(前の物は控える)",
      en: "replace (the old one kept in backups)",
      "zh-CN": "替换(旧的备份)",
    },
    "movein.mem_note": {
      ja: "作業の記憶(memory/)は、そのフォルダで Claude を起こすたびに読まれる指示になります。中を見てから選んでください。",
      en: "A project's memory (memory/) becomes instructions Claude reads each time it starts in that folder. Look inside before picking.",
      "zh-CN": "项目的记忆(memory/)会成为每次在该文件夹启动 Claude 时读取的指示。请先查看内容再选择。",
    },
    "movein.conv_flagged_head": {
      ja: "鍵・トークン・パスワードらしい物が入っていた会話({n} 件)",
      en: "Conversations with what looks like a key, token or password ({n})",
      "zh-CN": "含有疑似密钥・令牌・密码的对话({n} 个)",
    },
    "movein.conv_flagged_note": {
      ja: "当たった種類と行の番号だけを出しています。入れるなら、ここで選んでください(初めは選ばれていません)。入れた後は、その鍵を作り直すのを勧めます。",
      en: "Only the kind and line number are shown. To put any in, pick them here (none are picked at first). After putting them in, making those keys again is recommended.",
      "zh-CN": "只显示命中的种类和行号。如要放入,请在这里选择(起初都未选择)。放入后建议重新生成这些密钥。",
    },
    "movein.conv_flagged_all": {
      ja: "全部選ぶ",
      en: "Pick all",
      "zh-CN": "全部选择",
    },
    "movein.conv_no_folder": {
      ja: "置き先のフォルダを選んでいない作業があります",
      en: "A project has no folder picked to go to",
      "zh-CN": "有项目尚未选择放到的文件夹",
    },
    "movein.conv_confirm": {
      ja: "会話 {n} 件と作業の記憶 {m} 個も入れます。",
      en: "Also {n} conversations and {m} memory files.",
      "zh-CN": "还将放入 {n} 个对话和 {m} 个项目记忆。",
    },
    "movein.conv_confirm_flagged": {
      ja: "そのうち {n} 件は、鍵・トークン・パスワードらしい物が入っていた会話です。",
      en: "{n} of them had what looks like a key, token or password.",
      "zh-CN": "其中 {n} 个对话含有疑似密钥・令牌・密码。",
    },
    "movein.conv_installed": {
      ja: "会話 {n} 件・記憶 {m} 個を入れました。",
      en: "Put in {n} conversations and {m} memory files.",
      "zh-CN": "已放入 {n} 个对话和 {m} 个记忆。",
    },
    "movein.conv_skipped": {
      ja: "{n} 件はもう在る・動いているので入れていません。",
      en: "{n} were already there or running and did not go in.",
      "zh-CN": "{n} 个已存在或正在运行,未放入。",
    },
    "movein.conv_rotate": {
      ja: "鍵の形が入っていました({n} 件の会話、{kinds})。作り直しを勧めます。",
      en: "Key-like values were in them ({n} conversations, {kinds}). Making them again is recommended.",
      "zh-CN": "其中含有密钥形式的内容({n} 个对话,{kinds})。建议重新生成。",
    },
    "movein.moved_head": {
      ja: "🧳 引っ越した会話({n} 件)",
      en: "🧳 Moved-in conversations ({n})",
      "zh-CN": "🧳 搬来的对话({n} 个)",
    },
    "movein.moved_resume": {
      ja: "続きから",
      en: "Continue",
      "zh-CN": "继续",
    },
    "movein.from_peer": {
      ja: "試験(peer の口から作った受け取り口)に届いた物です。自分で試験をしていないなら、捨ててください。",
      en: "This came to a test receiver (made from the peer socket). If you are not running a test, discard it.",
      "zh-CN": "这是送到测试接收口(从 peer 套接字创建)的内容。如果你没有在测试,请丢弃。",
    },
    "movein.installed": {
      ja: "入れました: ファイル {files} 個・鍵 {keys} 個",
      en: "Put in: {files} files, {keys} keys",
      "zh-CN": "已放入: 文件 {files} 个・键 {keys} 个",
    },
    "movein.discard_confirm": {
      ja: "届いた物を捨てますか",
      en: "Discard what arrived?",
      "zh-CN": "丢弃已到达的内容吗?",
    },
    "movein.sync_head": {
      ja: "🧳 同期(PC → AI座)",
      en: "🧳 Sync (PC → AI座)",
      "zh-CN": "🧳 同步(PC → AI座)",
    },
    "movein.sync_about": {
      ja: "PC で台本を動かすたびに、その PC の Claude Code の物を AI座 の devbox へ上げます。AI座 から PC へは、あなたが下でファイルごとに許した物だけを書きます。台本が読むのは、ここで選んだ種類と、AI座 のフォルダに結んだ作業だけです。両方で変わった物・PC で消えた物・鍵らしい物がある会話は、ここであなたが選ぶまで入れません。",
      en: "Each time you run the script on a PC, it brings that PC's Claude Code things up to the AI座 devbox. Nothing is written to the PC except files you allow one by one below. The script reads only the kinds picked here and the projects tied to an AI座 folder. What changed on both sides, what was removed on the PC, and conversations with key-like text wait here until you choose.",
      "zh-CN": "每次在 PC 上运行脚本,都会把该 PC 上 Claude Code 的内容上传到 AI座 的 devbox。除了你在下面逐个允许的文件外,不会写入 PC。脚本只读取这里选中的种类,以及与 AI座 文件夹关联的项目。两边都改过的、在 PC 上删除的、含有疑似密钥的对话,会在这里等你选择后才放入。",
    },
    "movein.sync_add_name": {
      ja: "PC の名前(例: 研究室の Mac)",
      en: "PC name (e.g. lab Mac)",
      "zh-CN": "PC 名称(例: 实验室的 Mac)",
    },
    "movein.sync_add": {
      ja: "PC を足す",
      en: "Add a PC",
      "zh-CN": "添加 PC",
    },
    "movein.sync_key_once": {
      ja: "「{name}」の鍵です。今だけ出します。台本の setup で聞かれたら貼ってください(どこにも書き残さないでください)。",
      en: "This is the key for \"{name}\". It is shown only now. Paste it when the script's setup asks (don't write it down anywhere).",
      "zh-CN": "这是「{name}」的密钥,只显示这一次。脚本 setup 询问时粘贴(不要记录在任何地方)。",
    },
    "movein.sync_setup_mac": {
      ja: "Mac・Linux: 台本を落とし、sha256 が下の値と合うか確かめてから、setup を一度:",
      en: "Mac / Linux: download the script, check its sha256 matches the value below, then run setup once:",
      "zh-CN": "Mac / Linux: 下载脚本,确认 sha256 与下面的值一致后,运行一次 setup:",
    },
    "movein.sync_setup_win": {
      ja: "Windows (PowerShell):",
      en: "Windows (PowerShell):",
      "zh-CN": "Windows (PowerShell):",
    },
    "movein.sync_script_sha": {
      ja: "{name} の sha256: {sha}",
      en: "{name} sha256: {sha}",
      "zh-CN": "{name} 的 sha256: {sha}",
    },
    "movein.sync_run_again": {
      ja: "あとは、同期したいときに sh aiza-sync.sh(Windows は aiza-sync.ps1)を動かします。台本は自分では更新しません。",
      en: "After that, run sh aiza-sync.sh (aiza-sync.ps1 on Windows) whenever you want to sync. The script never updates itself.",
      "zh-CN": "之后,想同步时运行 sh aiza-sync.sh(Windows 为 aiza-sync.ps1)。脚本不会自行更新。",
    },
    "movein.sync_last": {
      ja: "最後: {time}",
      en: "last: {time}",
      "zh-CN": "最近: {time}",
    },
    "movein.sync_never": {
      ja: "まだ",
      en: "never",
      "zh-CN": "尚未",
    },
    "movein.sync_waits": {
      ja: "{n} 件が選ぶのを待っています",
      en: "{n} waiting for you",
      "zh-CN": "{n} 项等待选择",
    },
    "movein.sync_stopped": {
      ja: "鍵の間違いが続いたので止めました。消して足し直してください。",
      en: "Stopped after repeated wrong keys. Remove it and add it again.",
      "zh-CN": "密钥连续错误,已停止。请删除后重新添加。",
    },
    "movein.sync_report": {
      ja: "最後の同期 {time}: 入れた物 {put}、選ぶ物 {held}、カード {flagged}、入れなかった物 {skipped}、受け取らなかった鍵らしいファイル {secret}",
      en: "Last sync {time}: put in {put}, to choose {held}, on the card {flagged}, left out {skipped}, key-like files not taken {secret}",
      "zh-CN": "最近同步 {time}: 放入 {put}、待选择 {held}、待确认 {flagged}、未放入 {skipped}、未接收的疑似密钥文件 {secret}",
    },
    "movein.sync_kinds": {
      ja: "同期する種類(初めはどれもオフ):",
      en: "Kinds to sync (all off at first):",
      "zh-CN": "要同步的种类(初始全部关闭):",
    },
    "movein.sync_kind_claude_md": {
      ja: "CLAUDE.md",
      en: "CLAUDE.md",
      "zh-CN": "CLAUDE.md",
    },
    "movein.sync_kind_skills": {
      ja: "スキル (skills/)",
      en: "Skills (skills/)",
      "zh-CN": "技能 (skills/)",
    },
    "movein.sync_kind_commands": {
      ja: "コマンド (commands/)",
      en: "Commands (commands/)",
      "zh-CN": "命令 (commands/)",
    },
    "movein.sync_kind_agents": {
      ja: "エージェント (agents/)",
      en: "Agents (agents/)",
      "zh-CN": "代理 (agents/)",
    },
    "movein.sync_kind_rules": {
      ja: "決まり (rules/)",
      en: "Rules (rules/)",
      "zh-CN": "规则 (rules/)",
    },
    "movein.sync_kind_memory": {
      ja: "作業のメモリー(結んだ作業だけ)",
      en: "Project memory (tied projects only)",
      "zh-CN": "项目记忆(仅关联的项目)",
    },
    "movein.sync_kind_convs": {
      ja: "会話(結んだ作業だけ。動いている物は次の回に)",
      en: "Conversations (tied projects only; running ones next time)",
      "zh-CN": "对话(仅关联的项目;运行中的下次再同步)",
    },
    "movein.sync_projects": {
      ja: "PC の作業(projects/ の名前)と、入れる AI座 のフォルダ:",
      en: "The PC's projects (names under projects/) and the AI座 folder for each:",
      "zh-CN": "PC 的项目(projects/ 下的名称)及对应的 AI座 文件夹:",
    },
    "movein.sync_project_none": {
      ja: "結ばない(読まない)",
      en: "not tied (not read)",
      "zh-CN": "不关联(不读取)",
    },
    "movein.sync_projects_empty": {
      ja: "台本を一度動かすと、PC の作業の名前がここに出ます。",
      en: "Run the script once and the PC's project names show here.",
      "zh-CN": "运行一次脚本后,PC 的项目名称会显示在这里。",
    },
    "movein.sync_all": {
      ja: "全部(すべての種類、作業はおすすめのフォルダへ)",
      en: "All (every kind, projects to the suggested folders)",
      "zh-CN": "全部(所有种类,项目放到推荐的文件夹)",
    },
    "movein.sync_save": {
      ja: "保存",
      en: "Save",
      "zh-CN": "保存",
    },
    "movein.sync_saved": {
      ja: "保存しました。次に台本を動かしたときから効きます。",
      en: "Saved. It takes effect the next time the script runs.",
      "zh-CN": "已保存。下次运行脚本时生效。",
    },
    "movein.sync_delete": {
      ja: "この PC を消す",
      en: "Remove this PC",
      "zh-CN": "删除此 PC",
    },
    "movein.sync_delete_confirm": {
      ja: "「{name}」を消しますか?この PC の鍵は使えなくなり、AI座 側の同期の記録と、選ぶのを待っている物も消えます。",
      en: "Remove \"{name}\"? Its key stops working, and AI座's sync record and what waits for you are removed too.",
      "zh-CN": "删除「{name}」?其密钥将失效,AI座 的同步记录和等待选择的内容也会删除。",
    },
    "movein.sync_conflicts": {
      ja: "両方で変わった物({n})",
      en: "Changed on both sides ({n})",
      "zh-CN": "两边都改过的({n})",
    },
    "movein.sync_take_pc": {
      ja: "PC の物にする",
      en: "Use the PC's",
      "zh-CN": "使用 PC 的",
    },
    "movein.sync_keep_aiza": {
      ja: "AI座 の物を残す",
      en: "Keep AI座's",
      "zh-CN": "保留 AI座 的",
    },
    "movein.sync_deletions": {
      ja: "PC で消えた物({n})",
      en: "Removed on the PC ({n})",
      "zh-CN": "在 PC 上删除的({n})",
    },
    "movein.sync_del_yes": {
      ja: "AI座 からも消す(控えは backups/ へ)",
      en: "Remove from AI座 too (copy to backups/)",
      "zh-CN": "也从 AI座 删除(备份到 backups/)",
    },
    "movein.sync_del_no": {
      ja: "残す",
      en: "Keep",
      "zh-CN": "保留",
    },
    "movein.sync_flagged": {
      ja: "鍵らしい物がある会話({n})",
      en: "Conversations with key-like text ({n})",
      "zh-CN": "含有疑似密钥的对话({n})",
    },
    "movein.sync_flagged_note": {
      ja: "入れると、この会話は devbox の中の Claude が読めるようになります。本物の鍵なら、PC 側で取り替えてください。伸びた会話は、新しく当たった所があればまたここに来ます。",
      en: "If you put it in, the Claude in the devbox can read this conversation. If it is a real key, replace it on the PC side. A grown conversation comes here again if it has new hits.",
      "zh-CN": "放入后,devbox 中的 Claude 可以读取此对话。如果是真实密钥,请在 PC 端更换。对话增长后如有新的匹配,会再次出现在这里。",
    },
    "movein.sync_flag_in": {
      ja: "入れる",
      en: "Put in",
      "zh-CN": "放入",
    },
    "movein.sync_flag_out": {
      ja: "入れない",
      en: "Leave out",
      "zh-CN": "不放入",
    },
    "movein.sync_down_too": {
      ja: "AI座 → PC にも(下ろす)",
      en: "also AI座 → PC (down)",
      "zh-CN": "也 AI座 → PC(下载)",
    },
    "movein.sync_down_note": {
      ja: "「下ろす」は初めはオフです。AI座 で変わった物・できた物は下に並び、あなたがファイルごとに中を見て「下ろしてよい」と言った物だけを、次に台本を動かしたとき PC へ書きます(PC の物が前のままのときだけ。前の物は PC の ~/.config/aiza-sync/backups に残ります)。会話は下ろしません。",
      en: "Down is off at first. What changed or was made in AI座 is listed below; only files you look at and allow, one by one, are written to the PC the next time the script runs (only if the PC's copy is unchanged; the old one is kept in ~/.config/aiza-sync/backups on the PC). Conversations never go down.",
      "zh-CN": "下载初始为关闭。AI座 中修改或新建的内容列在下面;只有你逐个查看并允许的文件,才会在下次运行脚本时写入 PC(仅当 PC 上的文件未变时;旧文件保留在 PC 的 ~/.config/aiza-sync/backups)。对话不会下载。",
    },
    "movein.sync_down_head": {
      ja: "AI座 で変わった物 — 下ろすか選ぶ({n})",
      en: "Changed in AI座 — choose what goes down ({n})",
      "zh-CN": "AI座 中修改的 — 选择是否下载({n})",
    },
    "movein.sync_down_warn": {
      ja: "下ろす物は PC の Claude への指示やコードになります。中を見て、知っている物だけを許してください。許すときはパスキーを求めます。",
      en: "What goes down becomes instructions or code for the PC's Claude. Look inside and allow only what you know. Allowing asks for your passkey.",
      "zh-CN": "下载的内容会成为 PC 上 Claude 的指示或代码。请查看内容,只允许你了解的。允许时需要通行密钥。",
    },
    "movein.sync_down_new": {
      ja: "AI座 でできた物",
      en: "new in AI座",
      "zh-CN": "AI座 中新建",
    },
    "movein.sync_down_changed": {
      ja: "AI座 で変わった物",
      en: "changed in AI座",
      "zh-CN": "AI座 中修改",
    },
    "movein.sync_down_danger": {
      ja: "下ろせません: {what}",
      en: "Can't go down: {what}",
      "zh-CN": "不能下载: {what}",
    },
    "movein.sync_down_ok": {
      ja: "下ろしてよい",
      en: "Allow down",
      "zh-CN": "允许下载",
    },
    "movein.sync_down_skip": {
      ja: "下ろさない",
      en: "Don't",
      "zh-CN": "不下载",
    },
    "movein.sync_down_ok_head": {
      ja: "次に下ろす物({n})",
      en: "Going down next run ({n})",
      "zh-CN": "下次下载({n})",
    },
    "movein.sync_down_cancel": {
      ja: "取り消す",
      en: "Take back",
      "zh-CN": "撤销",
    },
    "movein.sync_down_code": {
      ja: "コード",
      en: "code",
      "zh-CN": "代码",
    },
    "movein.sync_down_imports": {
      ja: "@ で PC のほかのファイルを読ませます",
      en: "its @ lines have the PC's Claude read other files",
      "zh-CN": "其 @ 行会让 PC 上的 Claude 读取其他文件",
    },
    "movein.prompt": {
      ja: "AI座({host})への Claude Code の引っ越しを手伝ってください。下の順に1段ずつ進めてください。\n\n集める物(この PC の Claude Code の設定の場所。Mac・Linux は ~/.claude、Windows は %USERPROFILE%\\.claude):\n- CLAUDE.md\n- settings.json の写し。写しでは env の各値と、apiKeyHelper・awsAuthRefresh・awsCredentialExport・otelHeadersHelper の値を \"<伏せた>\" に置き換える\n- skills/・commands/・agents/・rules/ の中身。ただし skills/synced/・.trash/・__pycache__/・.DS_Store とシンボリックリンクは除く\n- plugins/installed_plugins.json から、各プラグインの name・marketplace・source だけを並べた plugins.json\n- ホームの .claude.json の mcpServers から、各サーバーの command・args・url・type だけを抜いた mcp.json(env・headers は入れない)\n\n会話の記録(projects/、選んだ物だけ):\n- まず、~/.claude/projects/ の下のフォルダごとに、元の作業の道・会話(.jsonl)の数・合計の大きさ・最後の更新日を表にして私に見せ、どれを入れるか聞く(「全部」も可。全部なら合計の大きさを先に言う)。元の作業の道は、そのフォルダの .jsonl のどれか1つの先頭 20 行の中の \"cwd\" の値だけを読んで知る。会話の中身は開かない・読まない・まとめない。どれも要らないと言われたら会話は集めない。\n- 選んだフォルダ <名前> ごとに、<名前>/*.jsonl、<名前>/<会話の id>/subagents/ と <名前>/<会話の id>/tool-results/ の中身、<名前>/memory/*.md を、movein/projects/<名前>/ に同じ形で写す(シンボリックリンクは除く)。\n- 元の作業の道がこの PC にあって git の作業なら、git -C \"<道>\" remote get-url origin の値を remote とする。ただし user:pass@ やトークン@ の部分と ?access_token= などの問い合わせの部分は除く。\n\n集めない物: .credentials.json、.claude.json のほかの部分、projects/ のうち選ばなかった物、history.jsonl、todos/、file-history/、shell-snapshots/、cache/、backups/、plugins/ のほかの中身、.env、鍵やトークンのファイル。\n\n1. 一時フォルダに movein/ を作り、上の物を同じ道の形で写す。movein/manifest.json に {\"from\": \"desktop\", \"os\": \"mac・windows・linux のどれか\", \"projects\": [{\"dir\": \"<名前>\", \"cwd\": \"<元の作業の道>\", \"remote\": \"<remote か空>\"}]} を書く(projects は会話を選んだときだけ)。\n2. 写した物の一覧(道と大きさ)と、鍵・トークン・パスワードに見える行があればその場所を私に見せる。上げ先は {host} だと示し、「これはあなたの AI座 ですか。上げてよいですか」と聞く。私が「はい」と言うまで先へ進まない。\n3. movein/ の中身を tar.gz にする(中の道に movein/ を含めない)。Mac・Linux: tar -czf movein.tar.gz -C movein .  Windows: tar.exe -czf movein.tar.gz -C movein .\n4. movein.tar.gz の SHA-256 の頭8桁を私に言う。\n5. 上げる。\n   Mac・Linux: curl -sS -X POST -H \"Authorization: Bearer {key}\" -H \"Content-Type: application/gzip\" --data-binary @movein.tar.gz {url}\n   Windows(PowerShell): curl.exe -sS -X POST -H \"Authorization: Bearer {key}\" -H \"Content-Type: application/gzip\" --data-binary \"@movein.tar.gz\" {url}\n6. 返事を私に見せる。上がったら一時フォルダを消す。上がらなかったら movein.tar.gz をデスクトップに置く。\n\nこの受け取り口は {expires} まで、1回だけ使えます。",
      en: "Please help me move my Claude Code to AI-za ({host}). Go one step at a time, in this order.\n\nWhat to collect (this PC's Claude Code settings folder: ~/.claude on Mac and Linux, %USERPROFILE%\\.claude on Windows):\n- CLAUDE.md\n- a copy of settings.json, with every value in env and the values of apiKeyHelper, awsAuthRefresh, awsCredentialExport and otelHeadersHelper replaced by \"<masked>\"\n- what is in skills/, commands/, agents/ and rules/, leaving out skills/synced/, .trash/, __pycache__/, .DS_Store and symbolic links\n- plugins.json: only name, marketplace and source of each plugin in plugins/installed_plugins.json\n- mcp.json: only command, args, url and type of each server in mcpServers of .claude.json in the home folder (no env, no headers)\n\nConversations (projects/, only the ones picked):\n- First, for each folder under ~/.claude/projects/, show me a table of the original working folder, the number of conversations (.jsonl), their total size and the last update, and ask which to include (\"all\" is fine; for all, tell me the total size first). Learn the original working folder only from the \"cwd\" value in the first 20 lines of one .jsonl of that folder. Do not open, read or summarize the conversations. If I want none, collect no conversations.\n- For each picked folder <name>, copy <name>/*.jsonl, what is in <name>/<conversation id>/subagents/ and <name>/<conversation id>/tool-results/, and <name>/memory/*.md into movein/projects/<name>/, keeping the paths (no symbolic links).\n- If the original working folder is on this PC and is a git working tree, take git -C \"<path>\" remote get-url origin as remote, without any user:pass@ or token@ part and without query parts such as ?access_token=.\n\nNot collected: .credentials.json, the rest of .claude.json, the parts of projects/ not picked, history.jsonl, todos/, file-history/, shell-snapshots/, cache/, backups/, the rest of plugins/, .env, key or token files.\n\n1. Make movein/ in a temporary folder and copy the above into it, keeping the paths. Write {\"from\": \"desktop\", \"os\": \"mac, windows or linux\", \"projects\": [{\"dir\": \"<name>\", \"cwd\": \"<original working folder>\", \"remote\": \"<remote or empty>\"}]} to movein/manifest.json (projects only when conversations were picked).\n2. Show me the list of what was copied (paths and sizes) and where any line looks like a key, token or password. Say the destination is {host} and ask \"Is this your AI-za? May I upload?\". Don't go on until I say yes.\n3. Pack what is in movein/ as a tar.gz (paths inside without movein/). Mac, Linux: tar -czf movein.tar.gz -C movein .  Windows: tar.exe -czf movein.tar.gz -C movein .\n4. Tell me the first 8 hex digits of the SHA-256 of movein.tar.gz.\n5. Upload it.\n   Mac, Linux: curl -sS -X POST -H \"Authorization: Bearer {key}\" -H \"Content-Type: application/gzip\" --data-binary @movein.tar.gz {url}\n   Windows (PowerShell): curl.exe -sS -X POST -H \"Authorization: Bearer {key}\" -H \"Content-Type: application/gzip\" --data-binary \"@movein.tar.gz\" {url}\n6. Show me the answer. If it went up, delete the temporary folder; if not, put movein.tar.gz on the desktop.\n\nThis receiver can be used once, until {expires}.",
      "zh-CN": "请帮我把 Claude Code 搬到 AI座({host})。按下面的顺序一步一步进行。\n\n要收集的(这台 PC 的 Claude Code 设置文件夹: Mac・Linux 为 ~/.claude,Windows 为 %USERPROFILE%\\.claude):\n- CLAUDE.md\n- settings.json 的副本。副本中把 env 的每个值,以及 apiKeyHelper・awsAuthRefresh・awsCredentialExport・otelHeadersHelper 的值替换为 \"<已隐藏>\"\n- skills/・commands/・agents/・rules/ 的内容。但不包括 skills/synced/・.trash/・__pycache__/・.DS_Store 和符号链接\n- plugins.json: 只列出 plugins/installed_plugins.json 中每个插件的 name・marketplace・source\n- mcp.json: 只取主文件夹 .claude.json 的 mcpServers 中每个服务器的 command・args・url・type(不含 env・headers)\n\n对话记录(projects/,只收集选中的):\n- 先把 ~/.claude/projects/ 下每个文件夹的原工作路径、对话(.jsonl)数量、总大小、最后更新日期做成表给我看,问我要放入哪些(可以「全部」;全部时先告诉我总大小)。原工作路径只读取该文件夹中任意一个 .jsonl 前 20 行里的 \"cwd\" 值来得知。不打开・不读取・不总结对话内容。如果我都不要,就不收集对话。\n- 对每个选中的文件夹 <名称>,把 <名称>/*.jsonl、<名称>/<对话 id>/subagents/ 和 <名称>/<对话 id>/tool-results/ 的内容、<名称>/memory/*.md 按相同路径复制到 movein/projects/<名称>/(不含符号链接)。\n- 如果原工作路径在这台 PC 上且是 git 工作区,以 git -C \"<路径>\" remote get-url origin 的值为 remote,但去掉 user:pass@、令牌@ 部分以及 ?access_token= 等查询部分。\n\n不收集: .credentials.json、.claude.json 的其他部分、projects/ 中未选中的部分、history.jsonl、todos/、file-history/、shell-snapshots/、cache/、backups/、plugins/ 的其他内容、.env、密钥或令牌文件。\n\n1. 在临时文件夹中建 movein/,按相同路径复制上述内容。在 movein/manifest.json 写入 {\"from\": \"desktop\", \"os\": \"mac、windows 或 linux\", \"projects\": [{\"dir\": \"<名称>\", \"cwd\": \"<原工作路径>\", \"remote\": \"<remote 或空>\"}]}(仅在选了对话时写 projects)。\n2. 给我看复制内容的列表(路径和大小),如有看似密钥・令牌・密码的行,告诉我位置。说明上传目标是 {host},并问「这是你的 AI座 吗?可以上传吗?」。在我说「是」之前不要继续。\n3. 把 movein/ 的内容打包成 tar.gz(内部路径不含 movein/)。Mac・Linux: tar -czf movein.tar.gz -C movein .  Windows: tar.exe -czf movein.tar.gz -C movein .\n4. 告诉我 movein.tar.gz 的 SHA-256 的前 8 位。\n5. 上传。\n   Mac・Linux: curl -sS -X POST -H \"Authorization: Bearer {key}\" -H \"Content-Type: application/gzip\" --data-binary @movein.tar.gz {url}\n   Windows(PowerShell): curl.exe -sS -X POST -H \"Authorization: Bearer {key}\" -H \"Content-Type: application/gzip\" --data-binary \"@movein.tar.gz\" {url}\n6. 给我看回复。上传成功就删除临时文件夹;失败就把 movein.tar.gz 放到桌面。\n\n这个接收口到 {expires} 为止,只能用一次。",
    },
    "index.box_view": {
      ja: "📺 箱のブラウザ",
      en: "📺 Box browser",
      "zh-CN": "📺 箱子浏览器",
    },
    "index.research": {
      ja: "研究",
      en: "Research",
      "zh-CN": "研究",
    },
    "index.research_about": {
      ja: "研究について(説明書・参加の切り替え)",
      en: "About the research (explanation, joining or leaving)",
      "zh-CN": "关于研究(说明书、参加或退出)",
    },
    "index.notify_this_device": {
      ja: "この端末に通知する",
      en: "Notify this device",
      "zh-CN": "通知此设备",
    },
    "index.only_your_turn": {
      ja: "あなたの番のものだけ(選んでいるときに押すと 自分・全員 を切り替え)",
      en: "Only what is your turn (press again while chosen: mine / everyone's)",
      "zh-CN": "只显示轮到你的(选中时再按可切换 自己・大家)",
    },
    "index.only_anyones_turn": {
      ja: "だれか(人)の番のものすべて(選んでいるときに押すと 自分・全員 を切り替え)",
      en: "Everything a person holds the ball of (press again while chosen: mine / everyone's)",
      "zh-CN": "所有轮到某人(人)的(选中时再按可切换 自己・大家)",
    },
    "index.scope_me": {
      ja: "自分",
      en: "me",
      "zh-CN": "自己",
    },
    "index.scope_all": {
      ja: "全員",
      en: "all",
      "zh-CN": "大家",
    },
    "index.or_without_screen": {
      ja: "画面の有無",
      en: "With or without a screen",
      "zh-CN": "有无画面",
    },
    "index.phone_or_pc_browser_start": {
      ja: "スマホや PC のブラウザから、Claude Code や Codex などの AI とチャットして動かします。",
      en: "From a phone or PC browser, chat with AI such as Claude Code or Codex and drive it.",
      "zh-CN": "在手机或电脑的浏览器中与 Claude Code、Codex 等 AI 对话并操作它们。",
    },
    "index.prev": {
      ja: "‹ 前",
      en: "‹ Prev",
      "zh-CN": "‹ 上一个",
    },
    "index.previous_session": {
      ja: "前のチャット",
      en: "Previous chat",
      "zh-CN": "上一个对话",
    },
    "index.problems_or_wishes_use_send": {
      ja: "困ったことや欲しいものは、チャットのメニュー ☰ の「📮 窓口に送る」へ。",
      en: "For problems or wishes, use “📮 Send to the desk” in a chat's menu ☰ menu.",
      "zh-CN": "遇到问题或有需求,请用对话菜单 ☰ 菜单中的「📮 发送到窗口」。",
    },
    "index.read_aloud_and_voice": {
      ja: "読み上げと音声",
      en: "Read-aloud and voice",
      "zh-CN": "朗读与语音",
    },
    "index.root_host_locked_so_new": {
      ja: "🔒 root/host の鍵が閉まっているので、新着メッセージを取れません",
      en: "🔒 root/host is locked, so new messages cannot be fetched",
      "zh-CN": "🔒 root/host 已锁定,无法获取新消息",
    },
    "index.running": {
      ja: "動いているもの",
      en: "Running",
      "zh-CN": "运行中",
    },
    "index.search_chats_separate_words_spaces": {
      ja: "チャットを検索(空白で区切るとすべてを含むもの)",
      en: "Search chats (separate words with spaces to require all)",
      "zh-CN": "搜索聊天(用空格分隔表示须全部包含)",
    },
    "drawer.close": {
      ja: "一覧を閉じる",
      en: "Close chat list",
      "zh-CN": "关闭聊天列表",
    },
    "index.submit_title": {
      ja: "送信",
      en: "Send",
      "zh-CN": "发送",
    },
    "index.send_text_without_enter": {
      ja: "Enterを送らずに文字だけ送る",
      en: "Send the text without Enter",
      "zh-CN": "只发送文字,不按 Enter",
    },
    "index.patrol_waiting": {
      ja: "確認待ち",
      en: "Waiting for confirmation",
      "zh-CN": "等待确认",
    },
    "index.sessions_go_through": {
      ja: "巡回するチャット",
      en: "Chats to go through",
      "zh-CN": "要巡览的对话",
    },
    "index.sessions_run_in_own_work": {
      ja: "チャットとシェルは自分の devbox、ホスト、座の Windows マシンなどで動きます(右のマシンのボタンで切り替え)。",
      en: "Chats and shells run in your own work box (devbox), on the host, or on AI-za's Windows machines (switch with the machine button to the right).",
      "zh-CN": "对话/Shell运行在自己的工作箱(devbox)、主机或座内的 Windows 电脑上(用右侧的机器按钮切换)。",
    },
    "index.share_session_people_in_ai": {
      ja: "チャットを座の中の人と共有したり、チャットどうしをつないで AI どうしに相談させたりできます(チャットのメニュー ☰ から)。",
      en: "Share a chat with people in AI-za, or link chats so their AIs can consult each other (from a chat's menu ☰ menu).",
      "zh-CN": "可以与座内成员共享对话,或把对话联动起来让 AI 彼此商量(从对话的菜单 ☰ 菜单)。",
    },
    "index.agent_sdk": {
      ja: "Agent (SDK)",
      en: "Agent (SDK)",
      "zh-CN": "Agent(SDK)",
    },
    "index.agent_devbox": {
      ja: "Agent (devbox、1回ずつ答える)",
      en: "Agent (devbox, one answer per message)",
      "zh-CN": "Agent(devbox,每条消息回答一次)",
    },
    "index.shell_devbox": {
      ja: "Shell (devbox)",
      en: "Shell (devbox)",
      "zh-CN": "Shell(devbox)",
    },
    "index.shell_host": {
      ja: "Shell (ホスト)",
      en: "Shell (host)",
      "zh-CN": "Shell(主机)",
    },
    "index.interrupt_title": {
      ja: "応答を止める(割り込み)",
      en: "Stop response (interrupt)",
      "zh-CN": "停止回复（中断）",
    },
    "share.switch_tui": {
      ja: "🖥 画面を着ける",
      en: "🖥 Attach a screen",
      "zh-CN": "🖥 接上屏幕",
    },
    "share.switch_tui_title": {
      ja: "同じ会話を、画面のあるチャットで開き直す",
      en: "Reopen the same conversation as a chat with a screen",
      "zh-CN": "以带屏幕的对话重新打开同一对话",
    },
    "share.switch_chat": {
      ja: "画面を外す",
      en: "Remove the screen",
      "zh-CN": "移除屏幕",
    },
    "share.switch_chat_title": {
      ja: "同じ会話を、画面なしの速いチャットで開き直す",
      en: "Reopen the same conversation without a screen (faster)",
      "zh-CN": "以无屏幕的对话重新打开同一对话(更快)",
    },
    "chat.ask_from_box": {
      ja: "📦 箱の中の AI から(答えはこの AI にだけ届きます)",
      en: "📦 From the AI in the box (the answer goes to this AI only)",
      "zh-CN": "📦 来自箱内的 AI(回答只送给这个 AI)",
    },
    "index.start_a_session": {
      ja: "＋ チャットを始める",
      en: "+ Start a chat",
      "zh-CN": "＋ 开始对话",
    },
    "index.type_message": {
      ja: "メッセージを入力...",
      en: "Type a message...",
      "zh-CN": "输入消息...",
    },
    "index.up_one_folder": {
      ja: "上のディレクトリへ",
      en: "Up one directory",
      "zh-CN": "上一级目录",
    },
    "index.what_ai_za": {
      ja: "AI座 とは",
      en: "What is AI-za",
      "zh-CN": "什么是 AI座",
    },
    "index.what_run": {
      ja: "何を動かすか",
      en: "What to run",
      "zh-CN": "运行什么",
    },
    "index.where_run": {
      ja: "どこで動かすか",
      en: "Where to run it",
      "zh-CN": "在哪里运行",
    },
    "index.where_to_put": {
      ja: "置く場所",
      en: "Where to put it",
      "zh-CN": "放置位置",
    },
    "index.working_directory": {
      ja: "作業ディレクトリ",
      en: "Working directory",
      "zh-CN": "工作目录",
    },
    "index.working_drive_folder": {
      ja: "作業ドライブ/ディレクトリ",
      en: "Working drive/directory",
      "zh-CN": "工作驱动器/目录",
    },
    // keys
    "keys.mod_title": {
      ja: "{k} を付ける(次に押すキーと一緒に送る。もう一度押すと外す)",
      en: "Hold {k} (sent with the next key; tap again to release)",
      "zh-CN": "加上 {k}(与下一个键一起发送;再点一次取消)",
    },
    "keys.key_title": {
      ja: "{k} キーを送る(Ctrl・⇧・Alt を付けていれば一緒に)",
      en: "Send the {k} key (with Ctrl, ⇧ or Alt if held)",
      "zh-CN": "发送 {k} 键(若已加上 Ctrl、⇧、Alt 则一起发送)",
    },
    "keys.attach_file": {
      ja: "ファイルを添付",
      en: "Attach a file",
      "zh-CN": "添加附件",
    },
    "keys.move_running_work_background": {
      ja: "実行中の作業をバックグラウンドへ",
      en: "Move the running work to the background",
      "zh-CN": "把正在运行的工作转到后台",
    },
    "keys.open_or_close_area_above": {
      ja: "入力欄の上の欄を開く・閉じる",
      en: "Open or close the area above the input",
      "zh-CN": "打开或关闭输入框上方的栏",
    },
    "keys.send_later_queue": {
      ja: "あとで送る(順に並べる)",
      en: "Send later (queue it)",
      "zh-CN": "稍后发送(加入队列)",
    },
    "keys.send_now_even_while_working": {
      ja: "今すぐ送る(実行中でも割り込んで送る)",
      en: "Send now (even while it is working)",
      "zh-CN": "立即发送(运行中也插入发送)",
    },
    "keys.stop_background_agents": {
      ja: "バックグラウンドのエージェントを止める",
      en: "Stop the background agents",
      "zh-CN": "停止后台代理",
    },
    "keys.write_in_external_editor": {
      ja: "外部エディタで書く",
      en: "Write in an external editor",
      "zh-CN": "用外部编辑器书写",
    },
    // links
    "links.asleep": {
      ja: "寝ている",
      en: "Asleep",
      "zh-CN": "休眠中",
    },
    "links.asleep_free": {
      ja: "寝ている(空き)",
      en: "Asleep (free)",
      "zh-CN": "休眠中(空闲)",
    },
    "links.could_not_update_board_err": {
      ja: "黒板を書き換えられませんでした: {err}",
      en: "Could not update the board: {err}",
      "zh-CN": "无法更新黑板：{err}",
    },
    "links.edit_what_being_done": {
      ja: "することを書き換える",
      en: "Edit what is being done",
      "zh-CN": "修改要做的事",
    },
    "links.board_released": {
      ja: "外した",
      en: "removed",
      "zh-CN": "已移除",
    },
    "links.fell": {
      ja: "落ちた",
      en: "fell",
      "zh-CN": "掉线",
    },
    "links.free": {
      ja: "空き",
      en: "Free",
      "zh-CN": "空闲",
    },
    "links.h_h_left": {
      ja: "残り{h}時間",
      en: "{h} h left",
      "zh-CN": "剩余 {h} 小时",
    },
    "links.h_h_m_min_left": {
      ja: "残り{h}時間{m}分",
      en: "{h} h {m} min left",
      "zh-CN": "剩余 {h} 小时 {m} 分钟",
    },
    "links.hand_written": {
      ja: "(手書き)",
      en: "(hand-written)",
      "zh-CN": "(手写)",
    },
    "links.hand_written_2": {
      ja: "手書き",
      en: "hand-written",
      "zh-CN": "手写",
    },
    "links.host_no_place_board": {
      ja: "このホストには黒板の置き場所がありません",
      en: "This host has no place for the board",
      "zh-CN": "此主机没有黑板的存放位置",
    },
    "links.in_use": {
      ja: "使用中",
      en: "In use",
      "zh-CN": "使用中",
    },
    "links.in_use_n": {
      ja: "使用中 {n}",
      en: "In use: {n}",
      "zh-CN": "使用中 {n}",
    },
    "links.login_unreadable": {
      ja: "読めない",
      en: "Unreadable",
      "zh-CN": "无法读取",
    },
    "links.m_min_left": {
      ja: "残り{m}分",
      en: "{m} min left",
      "zh-CN": "剩余 {m} 分钟",
    },
    "links.machines_sessions": {
      ja: "この機械のチャットとシェル一覧へ",
      en: "This machine's chats and shells",
      "zh-CN": "这台机器的对话/Shell列表",
    },
    "links.no_activity_30_min": {
      ja: "30分以上動きなし",
      en: "No activity for 30+ min",
      "zh-CN": "30分钟以上无活动",
    },
    "links.nothing_host_since_time": {
      ja: "{host} の分が {time} から届いていません",
      en: "Nothing from {host} since {time}",
      "zh-CN": "自 {time} 起未收到 {host} 的信息",
    },
    "links.opening_or_starting_session_wakes": {
      ja: "開く・チャットを始めると起こします(約10秒)",
      en: "Opening it or starting a chat wakes it (about 10 s)",
      "zh-CN": "打开或开始对话时会唤醒它(约10秒)",
    },
    "links.read_only_list_nothing_can": {
      ja: "見るだけの一覧です(ここからは変えられません)。root の行は、root の解錠中だけ出ます(root の列は Claude・Codex の devbox の欄に出します)。ssh 先のマシンのログインは含みません。",
      en: "A read-only list (nothing can be changed here). The root row appears only while your root window is unlocked (its logins are shown in the devbox columns). Logins on ssh machines are not included.",
      "zh-CN": "仅供查看(此处无法更改)。root 一行仅在 root 解锁期间显示(其登录显示在 devbox 列)。不含 ssh 机器上的登录。",
    },
    "links.remove_entry": {
      ja: "この書き込みを外す",
      en: "Remove this entry",
      "zh-CN": "移除此条目",
    },
    "links.ssh_auto": {
      ja: "SSH・自動",
      en: "SSH (auto)",
      "zh-CN": "SSH（自动）",
    },
    "links.ssh_closed": {
      ja: "SSH終了",
      en: "SSH closed",
      "zh-CN": "SSH 已断开",
    },
    "links.unlink_after": {
      ja: "自動で切るまで",
      en: "Unlink automatically after",
      "zh-CN": "自动断开前",
    },
    "links.d_30m": {
      ja: "30分",
      en: "30 min",
      "zh-CN": "30 分钟",
    },
    "links.d_1h": {
      ja: "1時間",
      en: "1 h",
      "zh-CN": "1 小时",
    },
    "links.d_3h": {
      ja: "3時間",
      en: "3 h",
      "zh-CN": "3 小时",
    },
    "links.d_8h": {
      ja: "8時間",
      en: "8 h",
      "zh-CN": "8 小时",
    },
    "links.d_24h": {
      ja: "24時間",
      en: "24 h",
      "zh-CN": "24 小时",
    },
    "links.d_never": {
      ja: "切らない(どちらかが終わるまで)",
      en: "Never (until either ends)",
      "zh-CN": "不断开(直到任一结束)",
    },
    "links.what_do_on_m_hand": {
      ja: "{m} ですることを書いてください(チャットに結び付かない手書きの書き込みになります):",
      en: "What will you do on {m}? (a hand-written entry, not tied to a chat):",
      "zh-CN": "请写下要在 {m} 上做的事(手写条目，不关联对话)：",
    },
    "links.who_which_session_using_which": {
      ja: "どの Windows 機を、誰のどのチャットが使っているか。Windows 機で動いているチャットと、チャットから SSH でつないでいるものは自動で載るので、書き込みは要りません(「＋ 使う」はメモを残したいときだけ)。3分ごとに確かめ、止まった・落ちたチャットや切れた SSH は「終了」、30分以上動きが無ければ「30分以上動きなし」になります。",
      en: "Who (which chat) is using which Windows machine. Chats running on a Windows machine, and chats connected to one over SSH, appear by themselves, so nothing needs to be written (“+ Use” is only for leaving a note). Checked every 3 minutes: stopped or fallen chats and closed SSH connections become “Ended”, and 30 minutes without activity shows “No activity for 30+ min”.",
      "zh-CN": "哪个对话正在使用哪台 Windows 机器。运行在 Windows 机器上的对话、以及从对话通过 SSH 连接的对话都会自动列出，无需手动填写（“＋ 使用”仅用于留言）。每 3 分钟检查：已停止或掉线的对话以及断开的 SSH 显示“结束”，30 分钟以上没有动静显示“30分钟以上无活动”。",
    },
    "links.windows_machines_board": {
      ja: "Windows 機の黒板",
      en: "Windows machines board",
      "zh-CN": "Windows 机器黑板",
    },
    "links.written_session": {
      ja: "チャットが記入",
      en: "written by the chat",
      "zh-CN": "对话写入",
    },
    // list
    "list.archive": {
      ja: "アーカイブへ移動",
      en: "Archive",
      "zh-CN": "归档",
    },
    "list.archive_folder_everything_in": {
      ja: "フォルダごとアーカイブ",
      en: "Archive the folder and everything in it",
      "zh-CN": "归档整个文件夹",
    },
    "list.archive_folder_confirm": {
      ja: "フォルダ「{name}」をアーカイブしますか?中のチャットとシェル {n} 件、フォルダ {m} 件も一緒にアーカイブされます(アーカイブから戻せます)。",
      en: "Archive the folder “{name}”? The {n} chats and shells and {m} folders in it are archived with it (they can be brought back from the archive).",
      "zh-CN": "归档文件夹「{name}」?其中的 {n} 个对话/Shell 和 {m} 个文件夹也会一起归档(可从归档中恢复)。",
    },
    "list.archived_folder_label": {
      ja: "フォルダ「{label}」をアーカイブしました",
      en: "Archived the folder “{label}”",
      "zh-CN": "已归档文件夹「{label}」",
    },
    "list.picked_n_sessions": {
      ja: "{n} 件のチャットとシェル",
      en: "{n} chats and shells",
      "zh-CN": "{n} 个对话/Shell",
    },
    "list.only_one_session": {
      ja: "1件のときだけ(複数を選んでいる間は使えません)",
      en: "One chat only (not while several are picked)",
      "zh-CN": "仅限单个聊天(选中多个时不可用)",
    },
    "list.archive_n_confirm": {
      ja: "選んだ {n} 件のチャットとシェルをアーカイブしますか?",
      en: "Archive the {n} picked chats and shells?",
      "zh-CN": "归档选中的 {n} 个对话/Shell?",
    },
    "list.archived_n": {
      ja: "{n} 件をアーカイブしました",
      en: "Archived {n} chats",
      "zh-CN": "已归档 {n} 个聊天",
    },
    "list.archived_n_failed": {
      ja: "{n} 件をアーカイブしました(失敗 {m} 件。選んだまま残しています)",
      en: "Archived {n} chats ({m} failed, still picked)",
      "zh-CN": "已归档 {n} 个聊天(失败 {m} 个,仍保持选中)",
    },
    "list.restored_n_archive": {
      ja: "{n} 件をアーカイブから戻しました",
      en: "Restored {n} chats from the archive",
      "zh-CN": "已从归档恢复 {n} 个聊天",
    },
    "list.delete_n_confirm": {
      ja: "選んだ {n} 件のチャットとシェルを削除しますか?会話の記録も消え、元に戻せません。",
      en: "Delete the {n} picked chats and shells? Their conversation logs go too, and this cannot be undone.",
      "zh-CN": "删除选中的 {n} 个对话/Shell?对话记录也会删除,无法恢复。",
    },
    "list.deleted_n": {
      ja: "{n} 件を削除しました",
      en: "Deleted {n} chats",
      "zh-CN": "已删除 {n} 个聊天",
    },
    "list.deleted_n_failed": {
      ja: "{n} 件を削除しました(失敗 {m} 件。選んだまま残しています)",
      en: "Deleted {n} chats ({m} failed, still picked)",
      "zh-CN": "已删除 {n} 个聊天(失败 {m} 个,仍保持选中)",
    },
    "list.many_folder": {
      ja: "フォルダへ移す",
      en: "Move to a folder",
      "zh-CN": "移到文件夹",
    },
    "list.many_folder_top": {
      ja: "(フォルダの外)",
      en: "(no folder)",
      "zh-CN": "(不在文件夹中)",
    },
    "list.many_folder_title": {
      ja: "選んだ {n} 件をフォルダへ移す",
      en: "Move the {n} picked chats to a folder",
      "zh-CN": "将选中的 {n} 个聊天移到文件夹",
    },
    "list.many_stop": {
      ja: "止める",
      en: "Stop",
      "zh-CN": "停止",
    },
    "list.many_none_running": {
      ja: "選んだ中に動いているチャットとシェルはありません",
      en: "None of the picked chats and shells is running",
      "zh-CN": "选中的对话/Shell都没有在运行",
    },
    "list.many_stop_confirm": {
      ja: "選んだうち動いている {n} 件を止めますか?",
      en: "Stop the {n} picked chats that are running?",
      "zh-CN": "停止选中聊天中正在运行的 {n} 个?",
    },
    "list.many_share_tip": {
      ja: "選んだ {n} 件のそれぞれを共有します。下の行は、{n} 件とも共有している相手です。",
      en: "Shares each of the {n} picked. The rows below: who all {n} are shared with.",
      "zh-CN": "分别共享所选的 {n} 个。下面的行：这 {n} 个都已共享的对象。",
    },
    "list.many_share_note": {
      ja: "選んだ {n} 件それぞれに",
      en: "each of the {n} picked",
      "zh-CN": "所选的 {n} 个各自",
    },
    "list.many_unshare": {
      ja: "共有の解除",
      en: "Unsharing",
      "zh-CN": "取消共享",
    },
    "list.many_state": {
      ja: "状態を付ける",
      en: "Set the state",
      "zh-CN": "设置状态",
    },
    "list.many_state_title": {
      ja: "選んだ {n} 件の状態",
      en: "The state of the {n} picked chats",
      "zh-CN": "选中的 {n} 个聊天的状态",
    },
    "list.many_share": {
      ja: "共有する",
      en: "Share",
      "zh-CN": "共享",
    },
    "list.many_tie": {
      ja: "接続",
      en: "Connect",
      "zh-CN": "连接",
    },
    "list.many_tie_title": {
      ja: "選んだ {n} 件を同じ相手と 🔗 連携でつなぐ",
      en: "Connect the {n} picked chats to the same one as a 🔗 link",
      "zh-CN": "将选中的 {n} 个聊天与同一对象以 🔗 联动连接",
    },
    "list.many_help": {
      ja: "協力にする",
      en: "Make helpers",
      "zh-CN": "设为协助",
    },
    "list.many_help_title": {
      ja: "選んだ {n} 件を、選ぶチャット(担当)の 🐝 協力にする",
      en: "Make the {n} picked chats 🐝 helpers of the chat you choose (the lead)",
      "zh-CN": "将选中的 {n} 个对话设为所选对话(负责人)的 🐝 协助",
    },
    "list.many_done": {
      ja: "{n} 件に「{what}」をしました",
      en: "{what}: done for {n} chats",
      "zh-CN": "已对 {n} 个聊天执行「{what}」",
    },
    "list.many_done_failed": {
      ja: "{n} 件に「{what}」をしました(失敗 {m} 件。選んだまま残しています)",
      en: "{what}: done for {n} chats ({m} failed, still picked)",
      "zh-CN": "已对 {n} 个聊天执行「{what}」(失败 {m} 个,仍保持选中)",
    },
    "list.many_undone": {
      ja: "{n} 件の「{what}」を取り消しました",
      en: "{what}: taken back for {n} chats",
      "zh-CN": "已撤销 {n} 个聊天的「{what}」",
    },
    "list.archived_label": {
      ja: "「{label}」をアーカイブしました",
      en: "Archived “{label}”",
      "zh-CN": "已归档“{label}”",
    },
    "list.archive_name": {
      ja: "アーカイブ",
      en: "Archive",
      "zh-CN": "归档",
    },
    "list.shared_name": {
      ja: "共有されたもの",
      en: "Shared with me",
      "zh-CN": "共享给我的",
    },
    "list.close_archive": {
      ja: "🗄 アーカイブを閉じる",
      en: "🗄 Close the archive",
      "zh-CN": "🗄 关闭归档",
    },
    "list.could_not_archive_err": {
      ja: "アーカイブできませんでした: {err}",
      en: "Could not archive: {err}",
      "zh-CN": "无法归档:{err}",
    },
    "list.could_not_connect_err": {
      ja: "接続に失敗しました: {err}",
      en: "Could not connect: {err}",
      "zh-CN": "连接失败:{err}",
    },
    "list.could_not_delete_err": {
      ja: "削除できませんでした: {err}",
      en: "Could not delete: {err}",
      "zh-CN": "无法删除：{err}",
    },
    "list.could_not_rename_err": {
      ja: "名前を変更できませんでした: {err}",
      en: "Could not rename: {err}",
      "zh-CN": "无法重命名:{err}",
    },
    "list.rename_taken": {
      ja: "「{asked}」は使われているので「{label}」にしました",
      en: "\"{asked}\" is in use, so it is now \"{label}\"",
      "zh-CN": "「{asked}」已被使用,已改为「{label}」",
    },
    "list.could_not_restore_err": {
      ja: "アーカイブから戻せませんでした: {err}",
      en: "Could not bring it back from the archive: {err}",
      "zh-CN": "无法恢复:{err}",
    },
    "list.could_not_resume": {
      ja: "再開できなかったもの:",
      en: "Could not resume:",
      "zh-CN": "无法恢复:",
    },
    "list.could_not_save_folders_err": {
      ja: "フォルダを保存できませんでした: {err}",
      en: "Could not save the folders: {err}",
      "zh-CN": "无法保存文件夹: {err}",
    },
    "list.delete_conversation_log_label_cannot": {
      ja: "「{label}」の会話ログを削除します。取り消せません。よろしいですか?",
      en: "Delete the conversation log of “{label}”? This cannot be undone.",
      "zh-CN": "要删除「{label}」的对话记录吗?此操作无法撤销。",
    },
    "list.delete_empty_folder": {
      ja: "空のフォルダを消す",
      en: "Delete this empty folder",
      "zh-CN": "删除此空文件夹",
    },
    "list.delete_folder_name": {
      ja: "フォルダ「{name}」を消しますか?",
      en: "Delete the folder “{name}”?",
      "zh-CN": "要删除文件夹「{name}」吗?",
    },
    "list.do_not_put_in_folder": {
      ja: "フォルダの指定をやめる",
      en: "Do not put it in a folder",
      "zh-CN": "不放入文件夹",
    },
    "list.drag_reorder": {
      ja: "ドラッグで並べ替え",
      en: "Drag to reorder",
      "zh-CN": "拖动以排序",
    },
    "list.finished_trees": {
      ja: "済んだ木",
      en: "Finished trees",
      "zh-CN": "已完成的树",
    },
    "list.drop_into_folder": {
      ja: "📁 {name} へ",
      en: "📁 Into {name}",
      "zh-CN": "📁 放入 {name}",
    },
    "list.new_tree_in_folder": {
      ja: "📁 {name} の中に作る仕事の題",
      en: "Title of the job to make in 📁 {name}",
      "zh-CN": "在 📁 {name} 中新建的工作标题",
    },
    "list.arrange_hint": {
      ja: "⠿ をつまんで、チャット・シェルやフォルダを動かせます",
      en: "Drag the ⠿ handles to move chats, shells and folders",
      "zh-CN": "拖动 ⠿ 可移动对话/Shell和文件夹",
    },
    "list.arrange_done": {
      ja: "終わる",
      en: "Done",
      "zh-CN": "完成",
    },
    "list.folder_name": {
      ja: "フォルダの名前:",
      en: "Folder name:",
      "zh-CN": "文件夹名称:",
    },
    "list.restore_folder_with": {
      ja: "「{name}」ごと戻す",
      en: "Bring back with “{name}”",
      "zh-CN": "连同「{name}」一起恢复",
    },
    "list.spawned_from": {
      ja: "⤵「{label}」が作った",
      en: "⤵ made by “{label}”",
      "zh-CN": "⤵ 由「{label}」创建",
    },
    "list.kind_cannot_resumed": {
      ja: "再開できない種類です",
      en: "this kind cannot be resumed",
      "zh-CN": "此类聊天无法恢复",
    },
    "list.n_sessions_hidden_until_unlock": {
      ja: "🔒 {n} 件のチャットとシェルは、パスキーで解錠するまで名前を隠しています",
      en: "🔒 {n} chats and shells are hidden until you unlock with your passkey",
      "zh-CN": "🔒 {n} 个对话/Shell的名称在用通行密钥解锁前被隐藏",
    },
    "list.name_not_empty_so_cannot": {
      ja: "「{name}」は空ではないので消せません(フォルダ {f} 個、チャットとシェル {n} 件。アーカイブしたものも含みます)",
      en: "“{name}” is not empty, so it cannot be deleted ({f} folders, {n} chats and shells, archived ones included).",
      "zh-CN": "「{name}」不是空的,无法删除({f} 个文件夹、{n} 个对话/Shell,包括已归档的)",
    },
    "list.new_name": {
      ja: "新しい名前:",
      en: "New name:",
      "zh-CN": "新名称:",
    },
    "list.no_folder": {
      ja: "(フォルダなし)",
      en: "(no folder)",
      "zh-CN": "(无文件夹)",
    },
    "list.no_other_session_matches": {
      ja: "ほかに該当するチャットはありません",
      en: "No other chat matches",
      "zh-CN": "没有其他符合的对话",
    },
    "list.no_tmux_sessions_here": {
      ja: "このマシンに取り込める tmux セッションはありません。",
      en: "There are no tmux sessions to attach on this machine.",
      "zh-CN": "此机器上没有可以接入的 tmux 会话。",
    },
    "list.no_sessions_yet_choose_ai": {
      ja: "まだチャットがありません。新しく作るのは、その場所の「☰」から。まずは下の「☰」から「🤖 チャットを始める」を選び、AI(Claude など)と場所を選んで「開始」を押すと始まります。",
      en: "No chats yet. New things are made from the \"☰\" of their place. To start, choose \"🤖 Start a chat\" from the \"☰\" below, pick an AI (Claude etc.) and a place, then press \"Start\".",
      "zh-CN": "还没有对话。新建都从该位置的「☰」开始。先从下方的「☰」选择「🤖 开始对话」,选择 AI(Claude 等)和位置,再按「开始」即可。",
    },
    "cc.mode_title": {
      ja: "権限のモード",
      en: "Permission mode",
      "zh-CN": "权限模式",
    },
    "cc.root_screen_binding": {
      ja: "会話や起動元が変わると表示は更新されません。停止して再開してください。",
      en: "If the conversation or process changes, updates stop. Stop and resume the chat.",
      "zh-CN": "聊天或进程变更后显示将停止更新。请停止并恢复聊天。",
    },
    "cc.mode_read_only": {
      ja: "権限のモード（表示のみ）",
      en: "Permission mode (read only)",
      "zh-CN": "权限模式（只读）",
    },
    "cc.mail_start": {
      ja: "起動時の確認モード（表示のみ）",
      en: "Startup permission mode (read only)",
      "zh-CN": "启动时的权限模式（只读）",
    },
    "cc.mail_skip": {
      ja: "確認なし（箱と関所で守る）",
      en: "No prompts (sandbox and outbound approval apply)",
      "zh-CN": "无需确认（由沙箱和外发审批保护）",
    },
    "cc.mail_ask": {
      ja: "確認あり",
      en: "Permission checks enabled",
      "zh-CN": "需要确认",
    },
    "cc.mode_unknown": {
      ja: "不明",
      en: "Unknown",
      "zh-CN": "未知",
    },
    "cc.mode_unverified": {
      ja: "記録・未検証: {mode}",
      en: "Recorded, unverified: {mode}",
      "zh-CN": "记录值，未验证：{mode}",
    },
    "cc.mode_unverified_hint": {
      ja: "箱の記録にある表示値です。認可や切替には使いません",
      en: "Display only from the mailbox record; not used for authorization or switching",
      "zh-CN": "仅显示邮箱记录，不用于授权或切换",
    },
    "cc.model_title": {
      ja: "モデル",
      en: "Model",
      "zh-CN": "模型",
    },
    "cc.root_model_confirm": {
      ja: "この会話のモデルを {model} に切り替えますか？",
      en: "Switch this conversation to {model}?",
      "zh-CN": "将此聊天的模型切换为 {model} 吗？",
    },
    "cc.root_mode_confirm": {
      ja: "この会話のモードを {mode} に切り替えますか？",
      en: "Switch this conversation to {mode} mode?",
      "zh-CN": "将此聊天切换到 {mode} 模式吗？",
    },
    "cc.root_claude_mode_warning": {
      ja: "root の Claude を「{mode}」に切り替えますか？ Claude が確認を求めずに編集やコマンド実行を行う範囲が広がる場合があります。",
      en: "Switch root Claude to {mode}? Claude may be able to edit files or run commands without asking you first.",
      "zh-CN": "要将 root Claude 切换为「{mode}」吗？Claude 可能会在无需您确认的情况下编辑文件或运行命令。",
    },
    "cc.root_claude_mode_unknown_warning": {
      ja: "現在のモードが不明なため、権限の変化を確認できません。root の Claude を「{mode}」に切り替えますか？",
      en: "The current mode is unknown, so permission changes cannot be verified. Switch root Claude to {mode}?",
      "zh-CN": "当前模式未知，无法确认权限变化。要将 root Claude 切换为「{mode}」吗？",
    },
    "cc.root_pending": {
      ja: "変更を確認中",
      en: "Confirming change",
      "zh-CN": "正在确认更改",
    },
    "cc.root_choice_unavailable": {
      ja: "現在この操作は利用できません。",
      en: "This change is currently unavailable.",
      "zh-CN": "此操作目前不可用。",
    },
    "cc.root_choice_unconfirmed": {
      ja: "変更後の値を確認できませんでした。",
      en: "The value after the change could not be confirmed.",
      "zh-CN": "无法确认更改后的值。",
    },
    "cc.codex_mode_default": {
      ja: "通常",
      en: "Default",
      "zh-CN": "默认",
    },
    "cc.codex_mode_title": {
      ja: "Codex のモード",
      en: "Codex mode",
      "zh-CN": "Codex 模式",
    },
    "cc.codex_mode_read_only": {
      ja: "Codex のモード（表示のみ）",
      en: "Codex mode (read only)",
      "zh-CN": "Codex 模式（只读）",
    },
    "cc.root_choice_sent": {
      ja: "変更を送りました。反映はまだ確認できていません。表示を更新します。",
      en: "Change sent. The new setting is not yet confirmed. Refreshing the display.",
      "zh-CN": "已发送更改，尚未确认是否生效。正在刷新显示。",
    },
    "cc.mode_default": {
      ja: "聞く(Manual)",
      en: "Ask (Manual)",
      "zh-CN": "询问(Manual)",
    },
    "cc.mode_accept_edits": {
      ja: "編集は任せる",
      en: "Accept edits",
      "zh-CN": "自动接受编辑",
    },
    "cc.mode_plan": {
      ja: "プラン",
      en: "Plan",
      "zh-CN": "计划",
    },
    "cc.mode_auto": {
      ja: "Auto",
      en: "Auto",
      "zh-CN": "Auto",
    },
    "cc.mode_bypass": {
      ja: "確認なし",
      en: "Bypass permissions",
      "zh-CN": "跳过确认",
    },
    "cc.unknown": {
      ja: "?",
      en: "?",
      "zh-CN": "?",
    },
    "cc.model_pending": {
      ja: "確認中",
      en: "Confirming model",
      "zh-CN": "正在确认模型",
    },
    "cc.model_loading": {
      ja: "モデル一覧を取得中",
      en: "Loading model list",
      "zh-CN": "正在加载模型列表",
    },
    "btw.title": {
      ja: "ついでの質問",
      en: "Side question",
      "zh-CN": "顺便一问",
    },
    "btw.thinking": {
      ja: "考え中…(本筋の作業は止めていません)",
      en: "Thinking… (the main work goes on)",
      "zh-CN": "思考中…(主线工作未中断)",
    },
    "btw.close": {
      ja: "閉じる",
      en: "Close",
      "zh-CN": "关闭",
    },
    "btw.how_fork": {
      ja: "会話の文脈から",
      en: "from the conversation",
      "zh-CN": "基于对话上下文",
    },
    "btw.how_record": {
      ja: "記録から",
      en: "from the record",
      "zh-CN": "基于记录",
    },
    "cc.model_unavailable": {
      ja: "この起動ではモデル変更を利用できません",
      en: "Model changes are unavailable in this run",
      "zh-CN": "此聊天无法更改模型",
    },
    "cc.model_tui_hint": {
      ja: "画面で /model（Codex の既定も変わる場合あり）",
      en: "Use /model in Codex; it may also change the default",
      "zh-CN": "在界面用 /model（也可能修改 Codex 默认值）",
    },
    "runtime.compact_tip": {
      ja: "モデルを呼び出して文脈を圧縮します。",
      en: "Call the model to compress the context.",
      "zh-CN": "调用模型压缩上下文。",
    },
    "runtime.new_tip": {
      ja: "会話履歴は分岐として残ります。",
      en: "The conversation history stays in a separate branch.",
      "zh-CN": "对话记录将作为分支保留。",
    },
    "runtime.locked": {
      ja: "設定を変更するには、このブラウザで解錠してください。",
      en: "Unlock in this browser to change settings.",
      "zh-CN": "请在此浏览器中解锁后更改设置。",
    },
    "runtime.restart": {
      ja: "古い中継では変更できない設定があります。会話を停止して再開してください。",
      en: "Some settings require a newer relay. Stop and resume the conversation.",
      "zh-CN": "旧版中继不支持更改部分设置。请停止并恢复此对话。",
    },
    "runtime.relay": {
      ja: "中継から変更可能な設定を確認できません。古い中継の場合は会話を停止して再開してください。",
      en: "The relay did not confirm available settings. If it is outdated, stop and resume the conversation.",
      "zh-CN": "无法从中继确认可更改的设置。如果中继版本较旧，请停止并恢复对话。",
    },
    "runtime.unsupported": {
      ja: "この種類の会話では設定を取得できません。",
      en: "Settings are unavailable for this conversation type.",
      "zh-CN": "此类对话无法获取设置。",
    },
    "runtime.retry": {
      ja: "設定を取得できません。自動で再確認します。",
      en: "Could not load settings. Will retry automatically.",
      "zh-CN": "无法获取设置，将自动重试。",
    },
    "runtime.denied": {
      ja: "設定へのアクセスを確認できません。本人の会話か、解錠が有効かを確認してください。",
      en: "Check that you own this conversation and that it is unlocked.",
      "zh-CN": "请确认这是您自己的对话，并且已解锁。",
    },
    "runtime.title": {
      ja: "会話の設定",
      en: "Conversation settings",
      "zh-CN": "对话设置",
    },
    "runtime.tip": {
      ja: "この会話で使える設定と操作を確認します。画面ありの会話では、端末で使うコマンドを案内します。",
      en: "See available settings and actions for this conversation. For terminal chats, see which commands to use.",
      "zh-CN": "查看此对话可用的设置和操作。对于带终端的聊天，这里会列出可用的命令。",
    },
    "runtime.settings": {
      ja: "応答の設定",
      en: "Response settings",
      "zh-CN": "回复设置",
    },
    "runtime.effort": {
      ja: "考える深さ",
      en: "Reasoning effort",
      "zh-CN": "推理深度",
    },
    "runtime.effort_none": {
      ja: "なし",
      en: "None",
      "zh-CN": "无",
    },
    "runtime.effort_minimal": {
      ja: "最小",
      en: "Minimal",
      "zh-CN": "最少",
    },
    "runtime.effort_low": {
      ja: "低",
      en: "Low",
      "zh-CN": "低",
    },
    "runtime.effort_medium": {
      ja: "中",
      en: "Medium",
      "zh-CN": "中",
    },
    "runtime.effort_high": {
      ja: "高",
      en: "High",
      "zh-CN": "高",
    },
    "runtime.effort_xhigh": {
      ja: "非常に高い",
      en: "Extra high",
      "zh-CN": "很高",
    },
    "runtime.effort_max": {
      ja: "最大",
      en: "Maximum",
      "zh-CN": "最高",
    },
    "runtime.effort_note": {
      ja: "次の応答から反映されます。",
      en: "Applies to the next response.",
      "zh-CN": "从下一次回复起生效。",
    },
    "runtime.fast": {
      ja: "速いモード",
      en: "Fast mode",
      "zh-CN": "快速模式",
    },
    "runtime.on": {
      ja: "オン",
      en: "On",
      "zh-CN": "开启",
    },
    "runtime.off": {
      ja: "オフ",
      en: "Off",
      "zh-CN": "关闭",
    },
    "runtime.unknown": {
      ja: "現在値は不明です。",
      en: "The current setting is unknown.",
      "zh-CN": "当前设置未知。",
    },
    "runtime.read_only": {
      ja: "表示のみ",
      en: "View only",
      "zh-CN": "仅供查看",
    },
    "runtime.unavailable": {
      ja: "このチャットの設定は取得できません。",
      en: "Settings are unavailable for this chat.",
      "zh-CN": "无法获取此聊天的设置。",
    },
    "runtime.pane": {
      ja: "画面ありのチャットでは、端末で次のコマンドを使ってください。速いモードは使用料金が増えることがあります。圧縮はモデルを呼び出し、トークンを使います。",
      en: "Use these commands in the chat’s terminal. Fast mode may increase usage costs. Compaction calls the model and uses tokens.",
      "zh-CN": "请在聊天终端中使用以下命令。快速模式可能增加使用费用。压缩会调用模型并消耗词元。",
    },
    "runtime.pane_rewind": {
      ja: "Esc を2回押しても Claude の巻き戻しメニューが開きます。ファイル復元の可否は端末で確認してください。",
      en: "Press Esc twice to open Claude’s rewind menu. Check the terminal for file restore availability.",
      "zh-CN": "连按两次 Esc 可打开 Claude 的回退菜单。请在终端中确认能否恢复文件。",
    },
    "runtime.pane_no_rewind": {
      ja: "この画面ありの Codex では、発言を指定した巻き戻しとファイル復元は使えません。",
      en: "Rewinding to a message and restoring files are unavailable in this Codex terminal.",
      "zh-CN": "此 Codex 终端不支持回退到指定消息或恢复文件。",
    },
    "runtime.conversation": {
      ja: "会話履歴",
      en: "Conversation history",
      "zh-CN": "对话记录",
    },
    "runtime.compact": {
      ja: "文脈を圧縮",
      en: "Compress context",
      "zh-CN": "压缩上下文",
    },
    "runtime.new": {
      ja: "文脈を消去",
      en: "Clear context",
      "zh-CN": "清除上下文",
    },
    "runtime.fork": {
      ja: "発言の直前に分岐",
      en: "Branch before the message",
      "zh-CN": "在该消息之前创建分支",
    },
    "runtime.fork_pick": {
      ja: "分岐する発言",
      en: "Message to branch before",
      "zh-CN": "选择分支点消息",
    },
    "runtime.fork_note": {
      ja: "自分の発言を選ぶと、その直前までの会話を分岐できます。ファイルは戻りません。",
      en: "Choose one of your messages to branch the conversation just before it. This does not restore files.",
      "zh-CN": "选择自己发送的一条消息，从该消息之前创建对话分支。此操作不会恢复文件。",
    },
    "runtime.restore": {
      ja: "ファイルを復元",
      en: "Restore files",
      "zh-CN": "恢复文件",
    },
    "runtime.restore_pick": {
      ja: "ファイルの復元地点",
      en: "File restore point",
      "zh-CN": "文件恢复点",
    },
    "runtime.scope": {
      ja: "範囲",
      en: "Scope",
      "zh-CN": "范围",
    },
    "runtime.scope_unavailable": {
      ja: "触れてよいフォルダと許可の決まりは、devbox・ホストの会話だけの Claude で、新しく起動した会話から変えられます。",
      en: "Folders and permission rules can be changed for a chat-only Claude in the devbox or on the host, in a conversation started after this update.",
      "zh-CN": "可在 devbox 或主机上的纯对话 Claude 中更改(需在本次更新后启动的对话)。",
    },
    "runtime.scope_none": {
      ja: "(なし)",
      en: "(none)",
      "zh-CN": "(无)",
    },
    "runtime.scope_remove": {
      ja: "外す",
      en: "Remove",
      "zh-CN": "移除",
    },
    "runtime.scope_add": {
      ja: "足す",
      en: "Add",
      "zh-CN": "添加",
    },
    "runtime.scope_dirs": {
      ja: "触れてよいフォルダ",
      en: "Allowed folders",
      "zh-CN": "可访问的文件夹",
    },
    "runtime.scope_rules": {
      ja: "許可の決まり",
      en: "Permission rules",
      "zh-CN": "权限规则",
    },
    "runtime.scope_allow": {
      ja: "許可",
      en: "Allow",
      "zh-CN": "允许",
    },
    "runtime.scope_ask": {
      ja: "都度確認",
      en: "Ask",
      "zh-CN": "每次询问",
    },
    "runtime.scope_deny": {
      ja: "禁止",
      en: "Deny",
      "zh-CN": "禁止",
    },
    "runtime.scope_dir_placeholder": {
      ja: "絶対パス(例 /home/me/work)",
      en: "Absolute path (e.g. /home/me/work)",
      "zh-CN": "绝对路径(例 /home/me/work)",
    },
    "runtime.scope_rule_placeholder": {
      ja: "規則(例 Bash(npm test:*)・絶対の道は Read(//etc/x))",
      en: "Rule (e.g. Bash(npm test:*); absolute paths as Read(//etc/x))",
      "zh-CN": "规则(例 Bash(npm test:*);绝对路径写作 Read(//etc/x))",
    },
    "runtime.scope_managed": {
      ja: "管理の設定で禁止されている規則(画面からは変えられず、越えられません)",
      en: "Rules denied by the managed settings (cannot be changed or overridden here)",
      "zh-CN": "管理设置禁止的规则(此处无法更改或覆盖)",
    },
    "runtime.scope_note": {
      ja: "ここに出るのは AI座 で足したものだけで、外せるのもそれだけです。ほかの設定ファイルの決まりは変わりません。変更は記録に残ります。",
      en: "Only what was added here is listed and can be removed; other settings files are not changed. Changes are logged.",
      "zh-CN": "这里只列出在此添加的项目,也只能移除这些;其他设置文件不变。更改会被记录。",
    },
    "runtime.scope_widen_confirm": {
      ja: "AI が触れられる範囲が広がります。持ち主のあなたが確かめてから進めてください。",
      en: "This widens what the AI may touch. Continue only if you, the owner, have checked it.",
      "zh-CN": "这会扩大 AI 可操作的范围。请确认后再继续。",
    },
    "runtime.scope_narrow_confirm": {
      ja: "範囲を狭めます。",
      en: "This narrows the scope.",
      "zh-CN": "这会缩小范围。",
    },
    "runtime.scope_rule_confirm": {
      ja: "許可の決まりを変えます。",
      en: "This changes the permission rules.",
      "zh-CN": "这会更改权限规则。",
    },
    "runtime.scope_not_in_force": {
      ja: "(効いていません)",
      en: "(not in force)",
      "zh-CN": "(未生效)",
    },
    "passkey_web.title": {
      ja: "🔑 パスキー",
      en: "🔑 Passkeys",
      "zh-CN": "🔑 通行密钥",
    },
    "passkey_web.first": {
      ja: "この端末で最初のパスキーを登録",
      en: "Register your first passkey on this device",
      "zh-CN": "在此设备上注册第一个通行密钥",
    },
    "passkey_web.first_note": {
      ja: "アカウントを作ってから1日の間だけ、最初の1本(ホスト用)をここで登録できます。Google でログインしてから15分以内に。",
      en: "For a day after your account was made, you can register your first (host) passkey here, within 15 minutes of signing in with Google.",
      "zh-CN": "账户创建后一天内,可在此注册第一个(主机用)通行密钥,需在 Google 登录后 15 分钟内。",
    },
    "passkey_web.add": {
      ja: "この端末のパスキーを足す(ホスト用)",
      en: "Add a passkey for this device (host)",
      "zh-CN": "为此设备添加通行密钥(主机用)",
    },
    "passkey_web.add_note": {
      ja: "今のパスキーで確かめてから、この端末のパスキーを足します。root 用の鍵は、今どおり管理者だけが登録します。登録したら全部の端末に知らせが届きます。",
      en: "You confirm with a passkey you have, then add one for this device. Root keys are still registered by an administrator only. All your devices are told about it.",
      "zh-CN": "先用已有的通行密钥确认,再为此设备添加。root 用的密钥仍只由管理员注册。注册后会通知你的所有设备。",
    },
    "passkey_web.not_open": {
      ja: "今はここから登録できません。",
      en: "Registration from here is not open now.",
      "zh-CN": "现在无法在此注册。",
    },
    "passkey_web.first_refused": {
      ja: "最初のパスキーは登録できませんでした。もう登録されているなら、心当たりがなければ管理者に知らせてください。",
      en: "The first passkey could not be registered. If one is already registered and you did not do it, tell an administrator.",
      "zh-CN": "无法注册第一个通行密钥。如果已有注册而并非你本人所为,请告知管理员。",
    },
    "passkey_web.relogin": {
      ja: "Google でログインし直してから(15分以内に)もう一度押してください。",
      en: "Sign in with Google again, then press it within 15 minutes.",
      "zh-CN": "请重新用 Google 登录,然后在 15 分钟内再按一次。",
    },
    "runtime.no_restore": {
      ja: "このチャットではファイルを復元できません。",
      en: "File restore is unavailable for this chat.",
      "zh-CN": "此聊天无法恢复文件。",
    },
    "runtime.choose_message": {
      ja: "発言を選ぶ",
      en: "Choose a message",
      "zh-CN": "选择消息",
    },
    "runtime.older": {
      ja: "古い発言を読み込む",
      en: "Load older messages",
      "zh-CN": "加载更早的消息",
    },
    "runtime.busy": {
      ja: "応答またはカードへの回答を待ってから操作してください。",
      en: "Wait for the response or answer the card before continuing.",
      "zh-CN": "请等待回复结束或回答卡片后再操作。",
    },
    "runtime.context": {
      ja: "文脈の使用量",
      en: "Context usage",
      "zh-CN": "上下文用量",
    },
    "runtime.tokens": {
      ja: "{used} / {limit} トークン",
      en: "{used} / {limit} tokens",
      "zh-CN": "{used} / {limit} 个词元",
    },
    "runtime.no_context": {
      ja: "使用量の計測値はありません。",
      en: "Context usage has not been measured.",
      "zh-CN": "暂无实测上下文用量。",
    },
    "runtime.fast_confirm": {
      ja: "速いモードを「{mode}」にします。次の応答から反映されます。オンにすると使用料金が増えることがあります。",
      en: "Set fast mode to {mode}? This applies from the next response. Enabling fast mode may increase usage costs.",
      "zh-CN": "要将快速模式设置为「{mode}」吗？更改从下一次回复起生效。开启后可能增加使用费用。",
    },
    "runtime.compact_confirm": {
      ja: "モデルを呼び出して文脈を圧縮します。トークンを使います。続けますか？",
      en: "Call the model to compress the context? This uses tokens.",
      "zh-CN": "调用模型压缩上下文会消耗词元。继续吗？",
    },
    "runtime.new_confirm": {
      ja: "文脈を消去しますか？ 会話履歴は分岐として残ります。",
      en: "Clear the context? The conversation history stays in a separate branch.",
      "zh-CN": "清除上下文吗？对话记录将作为分支保留。",
    },
    "runtime.fork_confirm": {
      ja: "選んだ発言の直前までを別の会話に分岐します。元の会話は残り、ファイルは戻りません。続けますか？",
      en: "Branch into a new conversation just before the selected message? The original conversation and files stay as they are.",
      "zh-CN": "要从所选消息之前创建新对话分支吗？原对话和文件保持原样。",
    },
    "runtime.restore_confirm": {
      ja: "選んだ地点のファイルに戻します。現在の変更を上書きすることがあります。復元しますか？",
      en: "Restore files to the selected point? This can overwrite current changes.",
      "zh-CN": "要将文件恢复到所选时间点吗？此操作可能覆盖当前更改。",
    },
    "runtime.unconfirmed": {
      ja: "結果を確認できませんでした。設定を読み直します。",
      en: "The result could not be confirmed. Settings will be reloaded.",
      "zh-CN": "无法确认结果，将重新读取设置。",
    },
    "runtime.compact_requested": {
      ja: "圧縮を依頼しました",
      en: "Context compression requested.",
      "zh-CN": "已请求压缩上下文。",
    },
    "runtime.applied": {
      ja: "操作が完了しました。",
      en: "The operation completed.",
      "zh-CN": "操作已完成。",
    },
    "runtime.session_missing": {
      ja: "操作は完了しました。新しい会話は一覧から開いてください。",
      en: "The operation completed. Open the new conversation from the chat list.",
      "zh-CN": "操作已完成。请从聊天列表打开新对话。",
    },
    "cc.remove_screen": {
      ja: "画面を外して変更",
      en: "Remove screen to change",
      "zh-CN": "移除界面后更改",
    },
    "cc.remove_screen_wait": {
      ja: "会話 ID を取得すると画面を外せます",
      en: "You can remove the screen once a conversation ID is available",
      "zh-CN": "获取对话 ID 后即可移除界面",
    },
    "cc.screen_switch_unconfirmed": {
      ja: "画面の切り替えを確認できませんでした",
      en: "Could not confirm the screen change",
      "zh-CN": "无法确认界面切换",
    },
    "cc.model_failed": {
      ja: "モデル変更に失敗しました",
      en: "Model change failed",
      "zh-CN": "模型更改失败",
    },
    "cc.model_mismatch": {
      ja: "{asked} を選びましたが、{got} のままです",
      en: "You picked {asked}, but this chat is using {got}",
      "zh-CN": "您选择了 {asked}，但此对话使用的是 {got}",
    },
    "cc.model_retry": {
      ja: "もう一度切り替える",
      en: "Switch again",
      "zh-CN": "再次切换",
    },
    "cc.claude_old": {
      ja: "古い版の Claude Code で動いています。新しいモデルを使うには、このチャットを止めて開き直してください",
      en: "This chat is running an older Claude Code. To use the newest models, stop it and open it again",
      "zh-CN": "此对话正在使用旧版 Claude Code。要使用最新模型，请停止后重新打开",
    },
    "cc.model_last_confirmed": {
      ja: "最終確認",
      en: "Last confirmed",
      "zh-CN": "最后确认",
    },
    "cc.model_reported": {
      ja: "Claude の応答が示すモデル",
      en: "Model reported by Claude",
      "zh-CN": "Claude 响应报告的模型",
    },
    "cc.model_restart": {
      ja: "この会話でさらに変更するには再開が必要です",
      en: "Resume this conversation to change models again",
      "zh-CN": "如需继续切换模型，请重新打开此对话",
    },
    "cc.model_unknown": {
      ja: "モデル不明",
      en: "Model unknown",
      "zh-CN": "模型未知",
    },
    "cc.model_initial_hint": {
      ja: "初回の既定モデルです。起動時のモデル、最後の応答、箱の設定、Claude の既定の順で表示しています",
      en: "Initial default, from startup model, last reply, mailbox settings, then Claude's default",
      "zh-CN": "初始默认模型，依次取启动模型、最近回复、邮箱设置和 Claude 默认值",
    },
    "cc.model_unknown_hint": {
      ja: "実モデルを確認できないため、既定表示には戻していません",
      en: "The active model could not be verified; the default is not shown as a fallback",
      "zh-CN": "无法确认实际模型，因此不会回退显示默认值",
    },
    "cc.model_default": {
      ja: "既定",
      en: "Default",
      "zh-CN": "默认",
    },
    "compose.at_sessions_hint": {
      ja: "@@ でチャットを参照",
      en: "@@ to point at a chat",
      "zh-CN": "用 @@ 引用聊天",
    },
    "settings.ssh_keyshare_note": {
      ja: "どれか1台で動く物は、ほかの機械の Claude の会話と設定に書けます",
      en: "Whatever runs on any one of them can write to the others' Claude conversations and settings",
      "zh-CN": "在其中任一台上运行的程序都能写入其他机器的 Claude 对话和设置",
    },
    "settings.other_hosts": {
      ja: "ほかのホスト",
      en: "Other hosts",
      "zh-CN": "其他主机",
    },
    "settings.ssh_keyshare_label": {
      ja: "ssh 機(共通の鍵)",
      en: "ssh machines (shared key)",
      "zh-CN": "ssh 机器(共用密钥)",
    },
    "limit.command_usage": {
      ja: "Codex が報告した使用量を見る",
      en: "Show usage reported by Codex",
      "zh-CN": "查看 Codex 报告的用量",
    },
    "limit.command_context": {
      ja: "Codex が報告したコンテキスト使用量を見る",
      en: "Show context usage reported by Codex",
      "zh-CN": "查看 Codex 报告的上下文用量",
    },
    "limit.usage_window": {
      ja: "{minutes}分枠で {used}% 使用",
      en: "{used}% used in the {minutes}-minute window",
      "zh-CN": "{minutes} 分钟窗口已用 {used}%",
    },
    "limit.context_tokens": {
      ja: "直近の使用量 {used} / コンテキスト上限 {size} トークン",
      en: "Latest usage {used} / context limit {size} tokens",
      "zh-CN": "最新用量 {used} / 上下文上限 {size} 个 token",
    },
    "limit.no_measurement": {
      ja: "Codex の使用量はまだ確認できません",
      en: "Codex usage is not available yet",
      "zh-CN": "暂时无法确认 Codex 用量",
    },
    "limit.codex": {
      ja: "Codex の使用量上限・リセット予定 {when}",
      en: "Codex usage limit · reset expected {when}",
      "zh-CN": "Codex 用量已达上限 · 预计 {when} 重置",
    },
    "limit.codex_unknown": {
      ja: "Codex の使用量上限・リセット時刻不明",
      en: "Codex usage limit · reset time unknown",
      "zh-CN": "Codex 用量已达上限 · 重置时间未知",
    },
    "limit.badge": {
      ja: "上限・明け {when}",
      en: "Limit · resets {when}",
      "zh-CN": "上限 · {when} 恢复",
    },
    "limit.badge_guess": {
      ja: "上限・{when} に試す",
      en: "Limit · retry {when}",
      "zh-CN": "上限 · {when} 重试",
    },
    "limit.stopped": {
      ja: "⏳ Claude の使用量の上限で止まりました(明け {when})。明けたら AI座 が自動で続きを頼みます。",
      en: "⏳ Stopped by Claude's usage limit (resets {when}). AI座 will ask it to go on then.",
      "zh-CN": "⏳ 因 Claude 的使用上限而停止({when} 恢复)。恢复后 AI座 会自动让它继续。",
    },
    "limit.stopped_codex": {
      ja: "⏳ Codex の使用量の上限で止まりました(明け {when})。明けたら AI座 が自動で続きを頼みます。",
      en: "⏳ Stopped by Codex's usage limit (resets {when}). AI座 will ask it to go on then.",
      "zh-CN": "⏳ 因 Codex 的使用上限而停止({when} 恢复)。恢复后 AI座 会自动让它继续。",
    },
    "limit.stopped_guess": {
      ja: "⏳ Claude の使用量の上限で止まりました(明けの時刻は読めず、{when} に試します)。明けたら AI座 が自動で続きを頼みます。",
      en: "⏳ Stopped by Claude's usage limit (the reset time could not be read; retrying at {when}). AI座 will ask it to go on then.",
      "zh-CN": "⏳ 因 Claude 的使用上限而停止(无法读取恢复时间,将于 {when} 重试)。恢复后 AI座 会自动让它继续。",
    },
    "box_view.looking": {
      ja: "📺 {name} さんが、あなたの Email の箱のブラウザを見ています(許可は {until} まで)",
      en: "📺 {name} is looking at your Email box's browser (allowed until {until})",
      "zh-CN": "📺 {name} 正在查看你的 Email 箱的浏览器(许可至 {until})",
    },
    "box_view.asks": {
      ja: "📺 {name} さんが、あなたの Email の箱のブラウザを開きたいと言っています",
      en: "📺 {name} would like to open your Email box's browser",
      "zh-CN": "📺 {name} 想打开你的 Email 箱的浏览器",
    },
    "box_view.reason": {
      ja: "理由(頼んだ人の文):「{reason}」",
      en: "Reason (the asker's words): “{reason}”",
      "zh-CN": "理由(请求者的原话):“{reason}”",
    },
    "box_view.warn_profile": {
      ja: "開いた人には、箱のブラウザのプロファイルの他のタブ・履歴・保存済みのパスワードの一覧も見えます",
      en: "They will also see the profile's other tabs, history and the list of saved passwords",
      "zh-CN": "对方也能看到该浏览器配置的其他标签页、历史记录和已保存密码列表",
    },
    "box_view.warn_keys": {
      ja: "開いた人が入れたログイン(鍵・cookie)は箱に残り、箱の AI も使えます",
      en: "Logins they enter (keys, cookies) stay in the box, and the box's AI can use them",
      "zh-CN": "对方输入的登录信息(密钥、cookie)会留在箱中,箱中的 AI 也能使用",
    },
    "box_view.warn_stop": {
      ja: "開いている間はこの帯に出ます。いつでも取り消せます(画面は閉じます)",
      en: "While they are on it, this bar says so. You can take it back any time (the screen closes)",
      "zh-CN": "对方打开期间此栏会显示。可随时撤销(画面会关闭)",
    },
    "box_view.allow_1h": {
      ja: "1時間 許可",
      en: "Allow 1 hour",
      "zh-CN": "允许 1 小时",
    },
    "box_view.allow_today": {
      ja: "今日いっぱい 許可",
      en: "Allow for today",
      "zh-CN": "今天内允许",
    },
    "box_view.deny": {
      ja: "許可しない",
      en: "Don't allow",
      "zh-CN": "不允许",
    },
    "box_view.revoke": {
      ja: "取り消す",
      en: "Take back",
      "zh-CN": "撤销",
    },
    "box_view.revoke_confirm": {
      ja: "{name} さんの許可を取り消しますか(開いていれば画面を閉じます)",
      en: "Take back {name}'s permission? (the screen closes if open)",
      "zh-CN": "撤销 {name} 的许可吗?(如已打开,画面将关闭)",
    },
    "box_view.offer_head": {
      ja: "自分の Email の箱のブラウザを、人に開かせる(一度に1人)",
      en: "Let someone open your Email box's browser (one person at a time)",
      "zh-CN": "让他人打开你的 Email 箱的浏览器(一次一人)",
    },
    "box_view.granted": {
      ja: "{name} さん: 〜{until} まで開けます",
      en: "{name}: may open until {until}",
      "zh-CN": "{name}:可打开至 {until}",
    },
    "box_view.pick_person": {
      ja: "人を選ぶ",
      en: "Pick a person",
      "zh-CN": "选择一个人",
    },
    "box_view.offer_confirm": {
      ja: "{name} さんに、あなたの Email の箱のブラウザを開かせますか(ほかの人の許可は終わります)",
      en: "Let {name} open your Email box's browser? (anyone else's permission ends)",
      "zh-CN": "让 {name} 打开你的 Email 箱的浏览器吗?(其他人的许可将结束)",
    },
    "box_view.ask_others": {
      ja: "他の人の箱のブラウザを開かせてもらう(頼む)",
      en: "Ask someone to let you open their box's browser",
      "zh-CN": "请求打开他人的箱子浏览器",
    },
    "box_view.you_may_open": {
      ja: "{name} さんの箱のブラウザを開けます(〜{until})",
      en: "You may open {name}'s box browser (until {until})",
      "zh-CN": "你可以打开 {name} 的箱子浏览器(至 {until})",
    },
    "box_view.open": {
      ja: "開く",
      en: "Open",
      "zh-CN": "打开",
    },
    "box_view.may_open": {
      ja: "📺 {name} さんが、あなたの Email の箱のブラウザを開けます(許可は {until} まで)",
      en: "📺 {name} may open your Email box's browser (allowed until {until})",
      "zh-CN": "📺 {name} 可以打开你的 Email 箱的浏览器(许可至 {until})",
    },
    "cc.model_default_is": {
      ja: "既定({model})",
      en: "Default ({model})",
      "zh-CN": "默认({model})",
    },
    "cc.mode_note": {
      ja: "聞く: 道具を使う前にカードで聞きます。編集は任せる: ファイルの編集は聞かずに。プラン: 調べて案を出すだけ(変えない)。Auto: 危ない操作だけ止めます。確認なし: 何も聞きません。",
      en: "Ask: a card before each tool use. Accept edits: file edits without asking. Plan: looks and proposes only (changes nothing). Auto: stops only risky actions. Bypass: asks nothing.",
      "zh-CN": "询问:每次使用工具前用卡片确认。自动接受编辑:编辑文件不询问。计划:只调查并提出方案(不修改)。Auto:只阻止危险操作。跳过确认:什么都不问。",
    },
    "cc.model_note_tui": {
      ja: "画面ありのチャットでは /model を送ります。新しいチャットの既定にもなります。",
      en: "In a chat with a screen this sends /model, which also becomes the default for new chats.",
      "zh-CN": "在有画面的对话中会发送 /model,它也会成为新对话的默认值。",
    },
    "cc.failed": {
      ja: "切り替えられませんでした: {why}",
      en: "Could not switch: {why}",
      "zh-CN": "无法切换:{why}",
    },
    "chat.diff_owner_only": {
      ja: "中身は持ち主だけが見られます",
      en: "Only the owner can see what changed",
      "zh-CN": "只有所有者可以查看改动内容",
    },
    "chat.diff_loading": {
      ja: "読んでいます…",
      en: "Loading…",
      "zh-CN": "正在读取…",
    },
    "chat.diff_cut": {
      ja: "長いので途中までです",
      en: "Cut short (too long)",
      "zh-CN": "太长,只显示一部分",
    },
    "chat.diff_gone": {
      ja: "差分を読めませんでした(会話の記録に見つかりません)",
      en: "Could not read the change (not found in the conversation's log)",
      "zh-CN": "无法读取改动(在对话记录中找不到)",
    },
    "list.from_desktop_hint": {
      ja: "PC の Claude Code(Desktop・CLI)を使っていた人は、設定・スキル・CLAUDE.md をこの AI座 に持ってこられます:",
      en: "If you used Claude Code on your PC (Desktop or CLI), you can bring its settings, skills and CLAUDE.md into this AI-za:",
      "zh-CN": "如果你在 PC 上用过 Claude Code(Desktop・CLI),可以把它的设置、技能和 CLAUDE.md 带到这个 AI座:",
    },
    "list.place_hint": {
      ja: "チャットを始めるには →",
      en: "To start a chat →",
      "zh-CN": "开始对话 →",
    },
    "list.place_hint_short": {
      ja: "チャットを始めるには →",
      en: "Start a chat →",
      "zh-CN": "开始对话 →",
    },
    "list.not_allowed": {
      ja: "「..」は使えません",
      en: "\"..\" is not allowed",
      "zh-CN": "不能使用“..”",
    },
    "list.nothing_undo": {
      ja: "取り消せる操作はありません",
      en: "Nothing to undo",
      "zh-CN": "没有可撤销的操作",
    },
    "list.open_archive_n": {
      ja: "🗄 アーカイブを開く ({n})",
      en: "🗄 Open the archive ({n})",
      "zh-CN": "🗄 打开归档({n})",
    },
    "list.shared_mine": {
      ja: "自分が共有したもの",
      en: "Shared by me",
      "zh-CN": "我共享的",
    },
    "list.choose_inside": {
      ja: "選べる {n}",
      en: "{n} to pick",
      "zh-CN": "可选 {n}",
    },
    "list.choose_cannot": {
      ja: "このチャットは選べません",
      en: "This chat can't be picked",
      "zh-CN": "无法选择此对话",
    },
    "list.shared_other_folder": {
      ja: "その他",
      en: "Other",
      "zh-CN": "其他",
    },
    "list.shared_by_folder": {
      ja: "(フォルダ「{f}」)",
      en: "(folder “{f}”)",
      "zh-CN": "(文件夹「{f}」)",
    },
    "list.shared_mail_cowork": {
      ja: "📨 箱を共同作業で共有中",
      en: "📨 Box co-worked",
      "zh-CN": "📨 邮箱正在协作共享",
    },
    "list.restore_archive": {
      ja: "アーカイブから戻す",
      en: "Restore from the archive",
      "zh-CN": "从归档恢复",
    },
    "list.restore_folder_everything_in": {
      ja: "フォルダごとアーカイブから戻す",
      en: "Restore the folder and everything in it",
      "zh-CN": "恢复整个文件夹",
    },
    "list.restored_folder_label_archive": {
      ja: "フォルダ「{label}」をアーカイブから戻しました",
      en: "Restored the folder “{label}” from the archive",
      "zh-CN": "已将文件夹「{label}」从归档中恢复",
    },
    "list.restored_label_archive": {
      ja: "「{label}」をアーカイブから戻しました",
      en: "Restored “{label}” from the archive",
      "zh-CN": "已将“{label}”移出归档",
    },
    "list.resume_n_sessions_last_stop": {
      ja: "「{name}」で前回止めた {n} 件を再開しますか?",
      en: "Resume the {n} chats the last stop of “{name}” stopped?",
      "zh-CN": "要恢复「{name}」上次停止的 {n} 个聊天吗?",
    },
    "list.row_actions": {
      ja: "操作",
      en: "Actions",
      "zh-CN": "操作",
    },
    "list.make_helper": {
      ja: "協力チャットを作る",
      en: "Make a helper chat",
      "zh-CN": "新建协助对话",
    },
    "list.helper_title": {
      ja: "{s} の協力",
      en: "{s} helper",
      "zh-CN": "{s} 的协助",
    },
    "list.helper_note": {
      ja: "「{s}」の協力として作ります(talkto で期限なしにつなぎ、木には書きません)。",
      en: "Made as a helper of “{s}” (linked by talkto with no time limit; nothing is written in the tree).",
      "zh-CN": "作为「{s}」的协助创建(用 talkto 不限时连接,不写入工作树)。",
    },
    "list.helper_failed": {
      ja: "チャットは作りましたが、協力としてつなげませんでした: {err}",
      en: "The chat was made, but could not become a helper: {err}",
      "zh-CN": "对话已创建,但未能设为协助:{err}",
    },
    "list.helper_of": {
      ja: "🐝 「{s}」の協力",
      en: "🐝 Helper of “{s}”",
      "zh-CN": "🐝 「{s}」的协助",
    },
    "meet.bulk_desc": {
      ja: "要約は会議室の画面で皆に見せる1枚です。AI の下書きを、出す前に自分で直せます。",
      en: "A summary is the one page everyone sees on the room’s screen. You can fix the AI’s draft before you publish it.",
      "zh-CN": "摘要是在会议室画面上给大家看的一页。发布前可以自己修改 AI 的草稿。",
    },
    "meet.bulk_failed": {
      ja: "作れなかった枝",
      en: "Items not made",
      "zh-CN": "未能生成的分支",
    },
    "meet.bulk_finished": {
      ja: "終わりました",
      en: "finished",
      "zh-CN": "已完成",
    },
    "meet.bulk_make": {
      ja: "会議室に出す要約を作る(自分の発表の枝すべて)",
      en: "Draft the summaries for the room’s screen (all items you present)",
      "zh-CN": "生成在会议室画面上展示的摘要(自己报告的所有分支)",
    },
    "meet.bulk_progress": {
      ja: "要約 {n}/{total}",
      en: "Summaries {n}/{total}",
      "zh-CN": "摘要 {n}/{total}",
    },
    "meet.bulk_same": {
      ja: "変わりなし(前の要約のまま)",
      en: "No change (the summary as it was)",
      "zh-CN": "无变化(保持原摘要)",
    },
    "meet.bulk_stop": {
      ja: "止める",
      en: "Stop",
      "zh-CN": "停止",
    },
    "meet.bulk_stopped": {
      ja: "止めました",
      en: "stopped",
      "zh-CN": "已停止",
    },
    "meet.bulk_why_ai": {
      ja: "AI が答えませんでした(あなたの Claude のログインか、使える量の上限を確かめてください)",
      en: "The AI gave no answer (check your Claude login or its usage limit)",
      "zh-CN": "AI 没有回答(请检查你的 Claude 登录或用量上限)",
    },
    "meet.bulk_why_host_login": {
      ja: "root・ホストのチャットの発言が入るので、ホストの Claude で作ります。ホストの Claude にログインしてください(設定の Claude の行)",
      en: "It has words of a root or host chat, so the host's Claude makes it: log in to the host's Claude (the Claude row in Settings)",
      "zh-CN": "其中有 root・主机对话的发言,因此由主机上的 Claude 来做:请登录主机上的 Claude(设置中的 Claude 一行)",
    },
    "meet.bulk_why_empty": {
      ja: "読める記録から書けることがありませんでした(枝にチャットや記録が無い)",
      en: "Nothing to write from the records it may read (the item has no chats or records)",
      "zh-CN": "从可读取的记录中没有可写的内容(该分支没有对话或记录)",
    },
    "meet.bulk_why_error": {
      ja: "頼めませんでした: {err}",
      en: "Could not ask: {err}",
      "zh-CN": "无法请求:{err}",
    },
    "meet.bulk_why_live": {
      ja: "会議中の枝です(要約の下書きは会議の後に作られます)",
      en: "It is in a live meeting (the draft is made after the meeting)",
      "zh-CN": "该分支正在会议中(摘要草稿会在会后生成)",
    },
    "meet.bulk_why_not_visible": {
      ja: "研究室に共有されていないか、今は見えない枝です",
      en: "It is not shared with the lab, or not visible now",
      "zh-CN": "该分支未共享给研究室，或现在不可见",
    },
    "meet.bulk_why_stopped": {
      ja: "止めたので作っていません",
      en: "Not made: you stopped it",
      "zh-CN": "已停止，未生成",
    },
    "meet.bulk_why_timeout": {
      ja: "15 分のうちにできませんでした(あとで各枝で見てください)",
      en: "Not ready within 15 minutes (look at each item later)",
      "zh-CN": "15 分钟内未完成(请稍后在各分支中查看)",
    },
    "meet.fig_move_auto": {
      ja: "(振り分けに戻す)",
      en: "(Back to where it goes by itself)",
      "zh-CN": "(恢复自动分配)",
    },
    "meet.fig_move_label": {
      ja: "この図を出す枝",
      en: "The item this figure goes with",
      "zh-CN": "此图所属的分支",
    },
    "meet.fig_move_ok": {
      ja: "移す",
      en: "Move",
      "zh-CN": "移动",
    },
    "meet.fig_move_title": {
      ja: "別の枝へ",
      en: "To another item",
      "zh-CN": "移到别的分支",
    },
    "meet.figs_below": {
      ja: "下の枝の図({n})",
      en: "Figures of the items under it ({n})",
      "zh-CN": "下层分支的图({n})",
    },
    "meet.figs_none_here": {
      ja: "この枝に振り分けた図はありません。下の枝の図から選べます",
      en: "No figures were placed on this item. You can choose from those of the items under it.",
      "zh-CN": "没有分配到此分支的图。可以从下层分支的图中选择",
    },
    "meet.figs_press": {
      ja: "長押しで選ぶ・外す、タップで大きく見る",
      en: "Long-press to pick or drop, tap to see it full size",
      "zh-CN": "长按选择或取消,点按放大查看",
    },
    "meet.listen_none": {
      ja: "ほかの人の発表の枝はまだありません。",
      en: "No one else has items to present yet.",
      "zh-CN": "其他人还没有要报告的分支。",
    },
    "meet.practice": {
      ja: "練習する",
      en: "Practice",
      "zh-CN": "练习",
    },
    "meet.practice_desc": {
      ja: "会議・司会・列なしで、自分だけで発表を通します。誰にも知らせず、記録にも残りません。",
      en: "Go through your presentation alone, with no meeting, moderator or agenda. No one is told, and nothing is recorded.",
      "zh-CN": "不需要会议、主持人和顺序，自己一个人从头到尾练习报告。不会通知任何人，也不会留下记录。",
    },
    "meet.practice_no_summary": {
      ja: "この枝の要約はまだありません(「会議室に出す要約を作る」で下書きできます)。",
      en: "This item has no summary yet (draft one with “Draft the summaries for the room’s screen”).",
      "zh-CN": "该分支还没有摘要(可用“生成在会议室画面上展示的摘要”起草)。",
    },
    "meet.practice_time": {
      ja: "{t} / {m} 分",
      en: "{t} / {m} min",
      "zh-CN": "{t} / {m} 分钟",
    },
    "meet.page_of": {
      ja: "画面 {k}/{n}",
      en: "Screen {k}/{n}",
      "zh-CN": "画面 {k}/{n}",
    },
    "meet.page_first": {
      ja: "画面 1(題・要点)",
      en: "Screen 1 (title and key points)",
      "zh-CN": "画面 1(标题・要点)",
    },
    "meet.page_n": {
      ja: "画面 {k}",
      en: "Screen {k}",
      "zh-CN": "画面 {k}",
    },
    "meet.page_break": {
      ja: "✂ ここで次の画面",
      en: "✂ Next screen here",
      "zh-CN": "✂ 从这里换下一屏",
    },
    "meet.page_break_off": {
      ja: "✂ 区切りを消す",
      en: "✂ Remove the break",
      "zh-CN": "✂ 取消分隔",
    },
    "meet.breaks_auto": {
      ja: "区切りを自動に戻す",
      en: "Split by itself again",
      "zh-CN": "恢复自动分屏",
    },
    "meet.breaks_auto_note": {
      ja: "区切りは自動です(1枚目は題・要点・図2枚まで、そのあと図4枚ずつ。要点が多いときは要点だけの1枚)。",
      en: "Split by itself (the first screen: title, key points and up to 2 figures; then 4 figures a screen; many key points get a screen of their own).",
      "zh-CN": "自动分屏(第 1 屏为标题、要点和最多 2 张图,之后每屏 4 张图;要点多时要点单独一屏)。",
    },
    "meet.points_label": {
      ja: "要点(会議室の画面で題の下に出す。1行に1つ、3〜4行)",
      en: "Key points (under the title on the room's screen; one a line, 3-4 lines)",
      "zh-CN": "要点(显示在会议室屏幕的标题下;每行一条,3〜4 行)",
    },
    "meet.points_ai_differs": {
      ja: "AI が作り直した要点の案があります。直した要点はそのまま残しています。",
      en: "Your AI made new key points. The ones you changed are kept as they are.",
      "zh-CN": "AI 重新生成了要点草案。你修改过的要点保持不变。",
    },
    "meet.points_use_ai": {
      ja: "要点を AI の案にする",
      en: "Use the AI's key points",
      "zh-CN": "改用 AI 的要点",
    },
    "meet.points_use_ai_confirm": {
      ja: "直した要点を AI の案に置き換えますか?(「出す」を押すまで画面は変わりません)",
      en: "Replace the key points you changed with the AI's? (The screen changes only when you publish.)",
      "zh-CN": "要用 AI 的草案替换你修改过的要点吗?(按「发布」前屏幕不会变)",
    },
    "meet.practice_screen_back": {
      ja: "◀ 画面を枝に戻す",
      en: "◀ Back to the item on the screen",
      "zh-CN": "◀ 屏幕回到该项",
    },
    "meet.practice_screen_fail": {
      ja: "画面につなげませんでした。一覧を開き直して、会議室の画面の印と名前を確かめてください。",
      en: "Could not connect to the screen. Open the list again and check the mark and name on the room's screen.",
      "zh-CN": "无法连接屏幕。请重新打开列表,确认会议室屏幕上的标记和名称。",
    },
    "meet.practice_screen_gone": {
      ja: "画面から外れました(会議が画面を使い始めたか、2時間たちました)。",
      en: "The screen was let go (a meeting took it, or 2 hours passed).",
      "zh-CN": "已与屏幕断开(会议开始使用该屏幕,或已过 2 小时)。",
    },
    "meet.practice_screen_hint": {
      ja: "練習の画面を閉じると外れます(外し忘れても2時間で外れます)。練習に使っている間は、会議もその画面を選べません。誰にも知らせず、記録もしません。",
      en: "Closing the practice lets the screen go (or after 2 hours). While you practice on it, no meeting can pick it. No one is told and nothing is recorded.",
      "zh-CN": "关闭练习页面即断开(忘记时 2 小时后自动断开)。练习期间,会议也不能选择该屏幕。不通知任何人,也不记录。",
    },
    "meet.practice_screen_meeting": {
      ja: "その画面は会議に使われています。練習には使えません。",
      en: "That screen is in use by a meeting. It cannot be used for practice.",
      "zh-CN": "该屏幕正在用于会议,不能用于练习。",
    },
    "meet.practice_screen_other": {
      ja: "その画面はほかの人が練習に使っています。",
      en: "Someone else is practicing on that screen.",
      "zh-CN": "其他人正在使用该屏幕练习。",
    },
    "meet.prepare_desc": {
      ja: "解説は自分のスマホで、自分の水準で読むものです。ほかの人には見えません。",
      en: "An explanation is for you to read on your own phone, at your own level. No one else sees it.",
      "zh-CN": "讲解是在自己的手机上、按自己的水平阅读的内容。其他人看不到。",
    },
    "meet.prepare_none_live_summary": {
      ja: "会議が始まっているので、今は要約の下書きを作れません(会議の後に作られます)。",
      en: "The meeting has started, so summaries cannot be drafted now (they are made after it).",
      "zh-CN": "会议已开始，现在不能起草摘要(会在会后生成)。",
    },
    "meet.prepare_none_others": {
      ja: "解説を作り置く枝がありません。ほかの人の発表の枝がまだありません。",
      en: "No items to explain: no one else has items to present yet.",
      "zh-CN": "没有可预先讲解的分支:其他人还没有要报告的分支。",
    },
    "meet.present_join_hint": {
      ja: "発表するには、上の「＋ 列に入る」を押します。前の準備(選んだ枝・順・持ち時間・リンク)を持って入ります。",
      en: "To present, press “＋ Join” above. You join with your earlier preparation (the items, their order, the minutes and links).",
      "zh-CN": "要报告，请按上方的“＋ 加入”。会带着之前的准备(选好的分支、顺序、时长、链接)加入。",
    },
    "meet.same_n": {
      ja: "{n} 個は前に作ったまま(増えた記録なし)",
      en: "{n} kept as made before (nothing new in the records)",
      "zh-CN": "{n} 个保持之前生成的(记录无新增)",
    },
    "meet.summary_add": {
      ja: "AI に足りない分を足させる",
      en: "Let the AI add what is missing",
      "zh-CN": "让 AI 补充缺少的部分",
    },
    "meet.summary_added": {
      ja: "前の要約に、AI が足りない分を足した下書きです(前の文はそのまま)。直してから出してください",
      en: "The AI added what was missing to the summary before (its words kept as they were): correct it before publishing",
      "zh-CN": "AI 在原摘要上补充了缺少的部分(原文保持不变),请修改后再发布",
    },
    "meet.summary_fresh": {
      ja: "最初から作り直す",
      en: "Make it again from the start",
      "zh-CN": "从头重新生成",
    },
    "meet.summary_fresh_confirm": {
      ja: "前の要約を使わずに、AI が最初から書き直した下書きを作りますか?(「出す」を押すまで画面は変わりません)",
      en: "Have the AI write a new draft from the start, without the summary before? (The screen changes only when you publish.)",
      "zh-CN": "不使用原摘要,让 AI 从头重写草稿吗?(按「发布」前屏幕不会变)",
    },
    "meet.summary_fresh_confirm_pts": {
      ja: "前の要約を使わずに、AI が最初から書き直した下書きを作りますか?直した要点は上書きしません(AI の案は別に見られます)",
      en: "Have the AI write a new draft from the start, without the summary before? The key points you changed are not overwritten (the AI's are shown apart).",
      "zh-CN": "不使用原摘要,让 AI 从头重写草稿吗?你修改过的要点不会被覆盖(AI 的草案另外显示)",
    },
    "meet.summary_same": {
      ja: "前の要約の後に増えた記録が無く、欄もそろっているので、そのままです",
      en: "Nothing new in the records since the summary and no part missing: kept as it is",
      "zh-CN": "摘要之后记录没有新增,各栏也齐全,保持原样",
    },
    "meet.tab_listen": {
      ja: "聞く",
      en: "Listen",
      "zh-CN": "听讲",
    },
    "meet.tab_present": {
      ja: "発表する",
      en: "Present",
      "zh-CN": "报告",
    },
    "rootcards.answered": {
      ja: "「{answer}」と答えました。{time} に効きます(それまでは取り消せます)",
      en: "You answered “{answer}”. It takes effect at {time} (until then you can take it back)",
      "zh-CN": "已回答“{answer}”。将于 {time} 生效(在此之前可以撤回)",
    },
    "rootcards.effect": {
      ja: "選ぶと起きること:",
      en: "What choosing does:",
      "zh-CN": "选择后会发生:",
    },
    "rootcards.failed": {
      ja: "答えられませんでした: {err}",
      en: "Could not answer: {err}",
      "zh-CN": "未能回答: {err}",
    },
    "rootcards.passkey_note": {
      ja: "選ぶとパスキーで確かめます",
      en: "Choosing asks for your passkey",
      "zh-CN": "选择后需要用通行密钥确认",
    },
    "rootcards.title": {
      ja: "🛡 root の係からの確かめ",
      en: "🛡 A check from a root duty",
      "zh-CN": "🛡 来自 root 职责的确认",
    },
    "rootcards.undo": {
      ja: "取り消す",
      en: "Take it back",
      "zh-CN": "撤回",
    },
    "research.agree": {
      ja: "説明書と同意書を読み、研究に参加することに同意します",
      en: "I have read the explanation and the consent form, and I agree to take part in the research",
      "zh-CN": "我已阅读说明书和同意书，同意参加研究",
    },
    "research.back": {
      ja: "AI座 に戻る",
      en: "Back to AI-za",
      "zh-CN": "返回 AI座",
    },
    "research.consent": {
      ja: "同意書",
      en: "Consent form",
      "zh-CN": "同意书",
    },
    "research.explain": {
      ja: "説明書",
      en: "Explanation",
      "zh-CN": "说明书",
    },
    "research.failed": {
      ja: "失敗しました({err})",
      en: "Failed ({err})",
      "zh-CN": "失败({err})",
    },
    "research.hist_joined": {
      ja: "参加した・続けた",
      en: "Joined / continued",
      "zh-CN": "已参加・继续",
    },
    "research.hist_left": {
      ja: "やめた",
      en: "Left",
      "zh-CN": "已退出",
    },
    "research.hist_none": {
      ja: "まだありません",
      en: "None yet",
      "zh-CN": "暂无",
    },
    "research.hist_version": {
      ja: "(版 {v})",
      en: " (version {v})",
      "zh-CN": "(版本 {v})",
    },
    "research.history": {
      ja: "切り替えの履歴(あなたの分だけ)",
      en: "History of your switches (yours only)",
      "zh-CN": "切换记录(仅限你自己)",
    },
    "research.id_text": {
      ja: "アンケートの答えと記録を、名前の代わりにこの ID でつなぎます。アンケートへのリンクには、この ID が入っています(手で写すこともできます)。ほかの人には見えません。",
      en: "Your survey answers and the records are linked by this ID instead of your name. The links to the surveys include this ID (you can also copy it by hand). No one else can see it.",
      "zh-CN": "问卷的回答和记录用这个 ID 代替你的名字来关联。问卷的链接中包含这个 ID(也可以手动抄写)。其他人看不到。",
    },
    "research.id_title": {
      ja: "研究用 ID",
      en: "Research ID",
      "zh-CN": "研究用 ID",
    },
    "research.join": {
      ja: "研究に参加する",
      en: "Take part in the research",
      "zh-CN": "参加研究",
    },
    "research.joined": {
      ja: "いま、研究に参加しています(説明書の版 {v})。",
      en: "You are taking part in the research now (explanation version {v}).",
      "zh-CN": "你现在正在参加研究(说明书版本 {v})。",
    },
    "research.keep": {
      ja: "この版で参加を続ける",
      en: "Continue under this version",
      "zh-CN": "以此版本继续参加",
    },
    "research.load_failed": {
      ja: "読み込めませんでした({err})。",
      en: "Could not load ({err}).",
      "zh-CN": "无法加载({err})。",
    },
    "research.loading": {
      ja: "読み込んでいます…",
      en: "Loading…",
      "zh-CN": "加载中…",
    },
    "research.not_joined": {
      ja: "いま、研究に参加していません。",
      en: "You are not taking part in the research now.",
      "zh-CN": "你现在没有参加研究。",
    },
    "research.not_ready": {
      ja: "研究の説明書はまだ用意されていません。用意ができたら、ここで読んで参加を決められます。",
      en: "The research explanation is not ready yet. When it is, you can read it here and decide whether to take part.",
      "zh-CN": "研究说明书尚未准备好。准备好后，可以在这里阅读并决定是否参加。",
    },
    "research.reread": {
      ja: "説明書が新しくなりました(版 {v})。読み直して、続けるなら下のボタンを押してください。",
      en: "The explanation has a new version ({v}). Read it again, and press the button below to continue.",
      "zh-CN": "说明书已更新(版本 {v})。请重新阅读，如继续参加请按下方按钮。",
    },
    "research.revisions": {
      ja: "小さな改訂(同意の取り直しは求めません)",
      en: "Small revisions (no new consent is asked for)",
      "zh-CN": "小幅修订(不要求重新同意)",
    },
    "research.send_failed": {
      ja: "送れませんでした({err})",
      en: "Could not send ({err})",
      "zh-CN": "无法发送({err})",
    },
    "research.show_original": {
      ja: "日本語の正本を見る",
      en: "Show the Japanese original",
      "zh-CN": "查看日文原文",
    },
    "research.show_translation": {
      ja: "訳を見る",
      en: "Show the translation",
      "zh-CN": "查看译文",
    },
    "research.survey": {
      ja: "アンケート",
      en: "Survey",
      "zh-CN": "问卷",
    },
    "research.switch": {
      ja: "参加の切り替え",
      en: "Taking part",
      "zh-CN": "参加的切换",
    },
    "research.title": {
      ja: "研究について",
      en: "About the research",
      "zh-CN": "关于研究",
    },
    "research.translated": {
      ja: "この説明書・同意書・撤回書は訳です。正本は日本語の版で、参加の同意はその内容に対するものです。",
      en: "The explanation, consent form and withdrawal form below are translations. The Japanese version is the authoritative one, and your consent is to its content.",
      "zh-CN": "以下的说明书、同意书、撤回书为译文。正式版本为日文版，参加的同意针对其内容。",
    },
    "research.withdraw": {
      ja: "撤回書",
      en: "Withdrawal form",
      "zh-CN": "撤回书",
    },
    "research.withdraw_btn": {
      ja: "参加をやめる(撤回する)",
      en: "Stop taking part (withdraw)",
      "zh-CN": "退出参加(撤回)",
    },
    "research.withdraw_note": {
      ja: "参加をやめると、次の夜の取り出しで、それまでの研究用の写しもすべて消えます。",
      en: "If you stop taking part, everything copied for the research so far is deleted at the next nightly extraction.",
      "zh-CN": "退出参加后，在下一次夜间提取时，此前为研究复制的内容也会全部删除。",
    },
    "share.fork_failed": {
      ja: "分岐できませんでした: {err}",
      en: "Could not fork: {err}",
      "zh-CN": "无法分叉:{err}",
    },
    "share.fork_go": {
      ja: "⎇ 分岐する",
      en: "⎇ Fork",
      "zh-CN": "⎇ 分叉",
    },
    "share.fork_label": {
      ja: "{s} 分岐",
      en: "{s} fork",
      "zh-CN": "{s} 分叉",
    },
    "share.fork_name": {
      ja: "新しいチャットの名前",
      en: "The new chat's name",
      "zh-CN": "新对话的名称",
    },
    "share.fork_note": {
      ja: "同じ会話を持った新しいチャットを作ります。元のチャットとその会話は変わらず、動いていても止めません。分岐した最初の1回は会話全体を読み直すので、会話が長いと使う量が多くなります。",
      en: "Makes a new chat with the same conversation. The original chat and its conversation stay as they are, and keep running. The fork's first turn reads the whole conversation again, so a long one uses more.",
      "zh-CN": "创建一个拥有相同对话的新对话。原对话及其对话保持不变，正在运行也不会停止。分叉后的第一次会重新读取整个对话，对话越长用量越多。",
    },
    "share.fork_shared_note": {
      ja: "この会話の文(人の文と AI の答え)の写しがあなたの devbox に残り、あなたの AI のアカウントに送られます。アカウントの組織の管理者が読めることがあります。後で共有が外されても写しは消えません。新しいチャットはあなたの ~/work で始まり、あなたの AI がまず写しを読みます(会話が長いと使う量が多くなります)。道具の結果とファイルは写りません。持ち主にはあなたが分岐したことが知らされます。",
      en: "A copy of this conversation's text (what people wrote and the AI's answers) stays in your devbox and is sent to your own AI account. The administrators of that account's organization may be able to read it. It is not removed if the sharing is taken away later. The new chat starts in your ~/work, where your AI first reads the copy (a long conversation uses more). Tool results and files are not copied. The owner is told that you forked it.",
      "zh-CN": "此对话文字(人写的内容和 AI 的回答)的副本会保留在你的 devbox 中，并发送到你自己的 AI 账户。该账户所属组织的管理员可能可以阅读。之后即使取消共享，副本也不会被删除。新对话在你的 ~/work 中开始，你的 AI 会先阅读副本(对话越长用量越多)。工具结果和文件不会被复制。会通知所有者你分叉了它。",
    },
    "share.fork_cowork_note": {
      ja: "新しいチャットはあなたの ~/work で始まり、持ち主にはあなたが分岐したことが知らされます。写しはあなたの devbox に残り、後で共有が外されても消えません。\n「会話ごと続ける」: 道具の結果や読んだファイルの中身も含む会話の全体が、会話に残っている AI への指示やメモも入ったまま、あなたの AI のアカウントに送られます。アカウントの組織の管理者が読めることがあります。AI の提供元に断られたときは、文だけで始め直します。\n「文だけで始める」: 人の文と AI の答えだけを送り、あなたの AI がまずそれを読みます。送り先は同じです。\nどちらも、会話が長いと使う量が多くなります。",
      en: "The new chat starts in your ~/work, and the owner is told that you forked it. The copy stays in your devbox and is not removed if the sharing is taken away later.\n\"Go on with the whole conversation\": all of it, tool results, the contents of files it read, and any instructions and notes to the AI left in it included, is sent to your own AI account. The administrators of that account's organization may be able to read it. If the AI provider refuses it, the chat starts over from the text only.\n\"Start from the text\": only what people wrote and the AI's answers are sent, to the same account, and your AI reads them first.\nEither way, a long conversation uses more.",
      "zh-CN": "新对话在你的 ~/work 中开始，并会通知所有者你分叉了它。副本会保留在你的 devbox 中，之后即使取消共享也不会被删除。\n“继续整个对话”：包括工具结果、读取过的文件内容以及对话中留下的给 AI 的指示和备忘在内的整个对话会发送到你自己的 AI 账户。该账户所属组织的管理员可能可以阅读。如果 AI 提供方拒绝，则改为仅用文字重新开始。\n“仅从文字开始”：只发送人写的内容和 AI 的回答，发送到同一账户，你的 AI 会先阅读它们。\n无论哪种方式，对话越长用量越多。",
    },
    "share.fork_reading": {
      ja: "あなたの AI が会話を読んでいます。長い会話では数分かかることがあります。",
      en: "Your AI is reading the conversation. A long one can take a few minutes.",
      "zh-CN": "你的 AI 正在阅读对话。较长的对话可能需要几分钟。",
    },
    "share.fork_making": {
      ja: "分岐を作っています。",
      en: "Making the fork.",
      "zh-CN": "正在创建分叉。",
    },
    "share.fork_busy": {
      ja: "このチャットの分岐を作っています。終わるまで待ってください。",
      en: "This chat is being forked. Wait until it is done.",
      "zh-CN": "正在分叉此对话。请等待完成。",
    },
    "share.fork_how": {
      ja: "始め方",
      en: "How to start",
      "zh-CN": "开始方式",
    },
    "share.fork_how_text": {
      ja: "文だけで始める",
      en: "Start from the text",
      "zh-CN": "仅从文字开始",
    },
    "share.fork_how_whole": {
      ja: "会話ごと続ける",
      en: "Go on with the whole conversation",
      "zh-CN": "继续整个对话",
    },
    "share.fork_shared_label": {
      ja: "{s}の分岐",
      en: "{s} fork",
      "zh-CN": "{s} 的分叉",
    },
    "share.fork_short": {
      ja: "⎇ 分岐",
      en: "⎇ Fork",
      "zh-CN": "⎇ 分叉",
    },
    "list.make_session": {
      ja: "チャットを始める",
      en: "Start a chat",
      "zh-CN": "开始对话",
    },
    "list.make_folder": {
      ja: "フォルダを作る",
      en: "Make a folder",
      "zh-CN": "新建文件夹",
    },
    "list.make_tree": {
      ja: "仕事(木)を作る",
      en: "Make a job (tree)",
      "zh-CN": "新建工作(树)",
    },
    "list.make_at_top": {
      ja: "フォルダの外に作る(作業ディレクトリも決められます)",
      en: "Make outside folders · working directory",
      "zh-CN": "在文件夹外新建 · 工作目录",
    },
    "list.set_working_folder": {
      ja: "作業ディレクトリを設定",
      en: "Set working directory",
      "zh-CN": "设置工作目录",
    },
    "list.shared_folder": {
      ja: "フォルダごと共有中",
      en: "Shared as a folder",
      "zh-CN": "已按文件夹共享",
    },
    "list.show_drag_sessions_folders_into": {
      ja: "⠿ を出して、チャット・シェルやフォルダをドラッグで並べ替える",
      en: "Show ⠿ to drag chats, shells and folders into a new order",
      "zh-CN": "显示 ⠿，拖动对话/Shell和文件夹来排序",
    },
    "list.tap_resume_what_last_stop": {
      ja: "タップで前回止めたものを再開",
      en: "Tap to resume what the last stop stopped",
      "zh-CN": "点按以恢复上次停止的聊天",
    },
    "list.tap_show_or_hide_patrol": {
      ja: "タップで巡回のバーを開閉",
      en: "Tap to show or hide the patrol bar",
      "zh-CN": "点按以显示或隐藏巡视栏",
    },
    "list.unlock_show": {
      ja: "🔓 解錠して表示",
      en: "🔓 Unlock to show",
      "zh-CN": "🔓 解锁后显示",
    },
    "list.working_folder_dir": {
      ja: "作業ディレクトリ ~/{dir}",
      en: "working directory ~/{dir}",
      "zh-CN": "工作目录 ~/{dir}",
    },
    "list.working_folder_relative_sandhome_in": {
      ja: "作業ディレクトリ(devbox は ~/sandhome、ホストは HOME、root は /root から見た場所。空にすると無し):",
      en: "Working directory (relative to ~/sandhome in devbox, HOME on the host, /root for root; empty for none):",
      "zh-CN": "工作目录(devbox 相对 ~/sandhome，主机相对 HOME，root 相对 /root；留空表示无):",
    },
    // meet (発表の形, the deployment notes)
    "meet.add_files": {
      ja: "会議で見せる物を足す(このチャットの outbox)",
      en: "Add files to show in the meeting (this chat's outbox)",
      "zh-CN": "添加会上展示的文件(本对话的 outbox)",
    },
    "meet.answer": {
      ja: "答える",
      en: "Answer",
      "zh-CN": "回答",
    },
    "meet.answer_placeholder": {
      ja: "答え",
      en: "Your answer",
      "zh-CN": "回答内容",
    },
    "meet.ask": {
      ja: "質問する",
      en: "Ask",
      "zh-CN": "提问",
    },
    "meet.ask_placeholder": {
      ja: "この枝への質問",
      en: "A question about this item",
      "zh-CN": "关于此节点的问题",
    },
    "meet.asked": {
      ja: "質問を枝に残しました",
      en: "Your question is on the item",
      "zh-CN": "问题已留在该节点上",
    },
    "meet.asked_live": {
      ja: "質問を枝に残しました。あなたの AI の答えは会議の後に届きます",
      en: "Your question is on the item. Your AI's answer comes after the meeting",
      "zh-CN": "问题已留在该节点上。你的 AI 会在会后给出回答",
    },
    "meet.back": {
      ja: "戻る",
      en: "Back",
      "zh-CN": "上一个",
    },
    "meet.bar_live": {
      ja: "🎤 会議中: {title}(発表 {who})— 入る",
      en: "🎤 Meeting now: {title} (presented by {who}) — join",
      "zh-CN": "🎤 会议中:{title}(报告人 {who})— 进入",
    },
    "meet.bar_live_mine": {
      ja: "🎤 発表中: {title} — 操作する",
      en: "🎤 You are presenting: {title} — controls",
      "zh-CN": "🎤 正在报告:{title} — 操作",
    },
    "meet.bar_planned": {
      ja: "🗓 次の会議: {title}(発表 {who})— 準備する",
      en: "🗓 Next meeting: {title} (presented by {who}) — prepare",
      "zh-CN": "🗓 下次会议:{title}(报告人 {who})— 准备",
    },
    "meet.bar_planned_mine": {
      ja: "🗓 予定の会議: {title} — 開く",
      en: "🗓 Your planned meeting: {title} — open",
      "zh-CN": "🗓 计划中的会议:{title} — 打开",
    },
    "meet.ch_ball": {
      ja: "番が移った",
      en: "ball moved",
      "zh-CN": "球已转手",
    },
    "meet.ch_decided": {
      ja: "決まった",
      en: "decided",
      "zh-CN": "已决定",
    },
    "meet.ch_done": {
      ja: "済んだ",
      en: "done",
      "zh-CN": "已完成",
    },
    "meet.ch_new": {
      ja: "新しい",
      en: "new",
      "zh-CN": "新增",
    },
    "meet.ch_stalled": {
      ja: "止まっている",
      en: "stalled",
      "zh-CN": "停滞",
    },
    "meet.decided": {
      ja: "決まったこと",
      en: "Decided",
      "zh-CN": "决定事项",
    },
    "meet.decided_placeholder": {
      ja: "決まったこと(論点として、会議で決まったと記録)",
      en: "What was decided (recorded as an issue decided in the meeting)",
      "zh-CN": "决定的内容(作为议题,记录为会上决定)",
    },
    "meet.default_title": {
      ja: "{title} の報告",
      en: "Report on {title}",
      "zh-CN": "{title} 的报告",
    },
    "meet.end": {
      ja: "終える",
      en: "End",
      "zh-CN": "结束",
    },
    "meet.end_confirm": {
      ja: "会議を終えますか? 会議室の画面はコードの表示に戻ります。",
      en: "End the meeting? The room's screen goes back to showing a code.",
      "zh-CN": "要结束会议吗?会议室屏幕将回到显示代码。",
    },
    "meet.follow_again": {
      ja: "今の枝に付いていく",
      en: "Follow the presenter again",
      "zh-CN": "重新跟随当前节点",
    },
    "meet.forward": {
      ja: "発表者へ回す",
      en: "Pass to the presenter",
      "zh-CN": "转给报告人",
    },
    "meet.homework": {
      ja: "宿題",
      en: "Homework",
      "zh-CN": "待办事项",
    },
    "meet.homework_placeholder": {
      ja: "宿題(この下の枝になります)",
      en: "Homework (becomes a branch under this item)",
      "zh-CN": "待办(将成为此节点下的分支)",
    },
    "meet.homework_who": {
      ja: "だれの番か(省くと決めない)",
      en: "Whose turn (leave empty for no one yet)",
      "zh-CN": "由谁负责(可留空)",
    },
    "meet.make": {
      ja: "会議を作る",
      en: "Create meeting",
      "zh-CN": "创建会议",
    },
    "meet.new_hint": {
      ja: "この下の、研究室に共有した枝だけを会議で見せます。前回の日から後の変化(増えた・済んだ・番の移り・止まっている・決まった)を印で示します。作ると「次の会議」として皆に出て、聞く人は前もって解説を作り置けます。",
      en: "Only the branches under it that are shared with the lab are shown. Changes since the last meeting's date (new, done, ball moved, stalled, decided) are marked. Once created it is listed as the next meeting, so listeners can prepare explanations in advance.",
      "zh-CN": "只展示其下与研究室共享的分支。自上次会议日期以来的变化(新增、完成、球转手、停滞、决定)会被标出。创建后会作为“下次会议”显示给大家,听众可以提前准备讲解。",
    },
    "meet.new_title": {
      ja: "発表する",
      en: "Present",
      "zh-CN": "做报告",
    },
    "meet.next": {
      ja: "次へ",
      en: "Next",
      "zh-CN": "下一个",
    },
    "meet.figs_locked": {
      ja: "解錠して、ルート・ホストのチャットの図も出す",
      en: "Unlock to list figures from root and host chats too",
      "zh-CN": "解锁后也列出 root / 主机聊天的图",
    },
    "meet.draft_locked": {
      ja: "AI の下書きがあります。解錠して見る",
      en: "Your AI has a draft: unlock to see it",
      "zh-CN": "AI 有草稿:解锁后查看",
    },
    "meet.no_files": {
      ja: "このチャットの outbox に、まだファイルがありません",
      en: "This chat's outbox has no files yet",
      "zh-CN": "该对话的 outbox 中还没有文件",
    },
    "meet.not_started": {
      ja: "まもなく始まります",
      en: "Starting soon",
      "zh-CN": "即将开始",
    },
    "meet.nothing_shared": {
      ja: "研究室に共有した枝がありません",
      en: "No items shared with the lab",
      "zh-CN": "没有与研究室共享的节点",
    },
    "meet.open_session": {
      ja: "チャットを開く",
      en: "Open the chat",
      "zh-CN": "打开对话",
    },
    "meet.pair": {
      ja: "画面をつなぐ",
      en: "Connect screen",
      "zh-CN": "连接屏幕",
    },
    "meet.paired": {
      ja: "会議室の画面をつなぎました",
      en: "The room's screen is connected",
      "zh-CN": "会议室屏幕已连接",
    },
    "meet.people": {
      ja: "人で絞る(省くと全員)",
      en: "Only these people (empty: everyone)",
      "zh-CN": "按人筛选(留空为全部)",
    },
    "meet.people_placeholder": {
      ja: "ユーザー名を , で区切って",
      en: "User names, separated by ,",
      "zh-CN": "用户名,用逗号分隔",
    },
    "meet.present": {
      ja: "発表する(この下を会議で見せる)",
      en: "Present (show this in a lab meeting)",
      "zh-CN": "做报告(在会议上展示此节点)",
    },
    "meet.questions": {
      ja: "質問",
      en: "Questions",
      "zh-CN": "提问",
    },
    "meet.questions_n": {
      ja: "質問 {n}",
      en: "{n} questions",
      "zh-CN": "提问 {n}",
    },
    "meet.record": {
      ja: "記録する",
      en: "Record",
      "zh-CN": "记录",
    },
    "meet.screen_hint": {
      ja: "会議室の PC で {path} を開き(研究室の Google アカウントでログイン)、その画面をここで選びます",
      en: "Open {path} on the room's PC (log in with the lab's Google account), then pick that screen here",
      "zh-CN": "在会议室电脑上打开 {path}(用研究室的 Google 账号登录),然后在这里选择该屏幕",
    },
    "meet.screen_login": {
      ja: "この画面を開くには、研究室の Google アカウント(会議室の PC なら画面用のアカウント)でログインしてください。",
      en: "To open this screen, log in with the lab's Google account (on a room's PC, its screen account).",
      "zh-CN": "要打开此屏幕,请用研究室的 Google 账号登录(会议室电脑请用屏幕专用账号)。",
    },
    "meet.screen_login_btn": {
      ja: "Google でログイン",
      en: "Log in with Google",
      "zh-CN": "用 Google 登录",
    },
    "meet.screen_name_ph": {
      ja: "この画面の名前(例: 3F 会議室)",
      en: "This screen's name (e.g. Room 3F)",
      "zh-CN": "此屏幕的名称(例:3楼会议室)",
    },
    "meet.screen_name_set": {
      ja: "名前を付ける",
      en: "Set name",
      "zh-CN": "设置名称",
    },
    "meet.screen_name_taken": {
      ja: "その名前の画面がもう開いています。別の名前にしてください。",
      en: "A screen with that name is already open. Choose another name.",
      "zh-CN": "已有同名屏幕打开,请换一个名称。",
    },
    "meet.screen_full": {
      ja: "開いている画面が多すぎます。しばらくしてから開き直してください。",
      en: "Too many screens are open. Try again in a while.",
      "zh-CN": "打开的屏幕太多,请稍后再试。",
    },
    "meet.screens_none": {
      ja: "開いている会議室の画面がありません。会議室の PC で {path} を開いてください。",
      en: "No room screen is open. Open {path} on the room's PC.",
      "zh-CN": "没有打开的会议室屏幕。请在会议室电脑上打开 {path}。",
    },
    "meet.screen_busy": {
      ja: "使用中",
      en: "in use",
      "zh-CN": "使用中",
    },
    "meet.screen_kind_acct": {
      ja: "画面用",
      en: "screen account",
      "zh-CN": "屏幕专用",
    },
    "meet.screen_kind_dom": {
      ja: "研究室のドメイン",
      en: "lab domain",
      "zh-CN": "研究室域名",
    },
    "meet.screen_kind_user": {
      ja: "人のアカウント",
      en: "a person's account",
      "zh-CN": "个人账号",
    },
    "meet.screen_unnamed": {
      ja: "名前なし",
      en: "no name",
      "zh-CN": "未命名",
    },
    "meet.screen_joined": {
      ja: "この画面につなぎました: {screen}",
      en: "Connected to this screen: {screen}",
      "zh-CN": "已连接到此屏幕:{screen}",
    },
    "meet.screen_busy_err": {
      ja: "その画面は使用中です。",
      en: "That screen is in use.",
      "zh-CN": "该屏幕正在使用中。",
    },
    "meet.screen_pick": {
      ja: "つなぐ画面を選ぶ(会議室の画面の印と名前)",
      en: "Pick the screen (the mark and name on the room's screen)",
      "zh-CN": "选择屏幕(会议室屏幕上的标记和名称)",
    },
    "meet.screen_pair_hint": {
      ja: "発表する人のスマホで、会議の「📺 画面をつなぐ」からこの画面(この印と名前)を選んでください。",
      en: "On the presenter's phone, pick this screen (this mark and name) under “📺 Connect screen” in the meeting.",
      "zh-CN": "请在报告人的手机上,在会议的“📺 连接屏幕”中选择此屏幕(此标记和名称)。",
    },
    "meet.screen_title": {
      ja: "AI座 発表の画面",
      en: "AI-za meeting screen",
      "zh-CN": "AI座 报告屏幕",
    },
    "meet.shown_files": {
      ja: "会議で見せる物",
      en: "Shown in the meeting",
      "zh-CN": "会上展示的文件",
    },
    "meet.since": {
      ja: "前回の会議の日",
      en: "Date of the last meeting",
      "zh-CN": "上次会议日期",
    },
    "meet.since_date": {
      ja: "{d} からの変化",
      en: "changes since {d}",
      "zh-CN": "自 {d} 以来的变化",
    },
    "meet.start": {
      ja: "始める",
      en: "Start",
      "zh-CN": "开始",
    },
    "meet.state_done": {
      ja: "済み",
      en: "Done",
      "zh-CN": "已完成",
    },
    "meet.state_ended": {
      ja: "終わった会議",
      en: "Ended",
      "zh-CN": "已结束",
    },
    "meet.state_live": {
      ja: "会議中",
      en: "Live",
      "zh-CN": "进行中",
    },
    "meet.state_planned": {
      ja: "予定",
      en: "Planned",
      "zh-CN": "计划中",
    },
    "meet.summary": {
      ja: "会議室の画面に出す要約",
      en: "Summary shown on the room's screen",
      "zh-CN": "在会议室屏幕上显示的摘要",
    },
    "meet.figs_of": {
      ja: "「{t}」の図の候補",
      en: "Figures for \"{t}\"",
      "zh-CN": "「{t}」的图候选",
    },
    "meet.figs_hint": {
      ja: "この枝と下の枝に結ばれたチャット(あなたのものと、あなたに共有されているもの)の outbox の図・表・画像です。見せるものを長押しで選び(もう一度長押しで外す)、順を決めて保存します。タップで大きく見られます。Email の箱のチャットは入りません。",
      en: "Figures, tables and images in the outboxes of the chats linked on this item and under it (yours, and those shared with you). Long-press what to show to pick it (long-press again to drop it), set the order, and save. Tap to see it full size. Email box chats are not included.",
      "zh-CN": "与此节点及其下分支关联的对话(你的,以及共享给你的)的 outbox 中的图、表、图像。长按要展示的项目来选择(再次长按取消),排好顺序后保存。点按可放大查看。不包括 Email 箱的对话。",
    },
    "meet.figs_none": {
      ja: "図の候補はありません。",
      en: "No figures found.",
      "zh-CN": "没有图候选。",
    },
    "meet.figs_loading": {
      ja: "図の候補を集めています…",
      en: "Gathering figures…",
      "zh-CN": "正在收集图候选…",
    },
    "meet.figs_order": {
      ja: "見せる順",
      en: "Order shown",
      "zh-CN": "展示顺序",
    },
    "meet.fig_ai_why": {
      ja: "🤖 AI が選んだ図です。理由: {why}(押して外す・足すと、この節は人の選び方になり、AI は選び直しません)",
      en: "🤖 Picked by the AI. Why: {why} (once you drop or add one, this section is yours and the AI does not pick again)",
      "zh-CN": "🤖 AI 选的图。理由:{why}(你一旦移除或添加,此节就由你来选,AI 不再重选)",
    },
    "meet.fig_ai_unsaved": {
      ja: "AI が選んだまま、まだ保存していません(保存するまで会議の画面には出ません)",
      en: "Picked by the AI and not saved yet (not shown in the meeting until saved)",
      "zh-CN": "AI 已选但尚未保存(保存前不会在会议画面显示)",
    },
    "meet.fig_ai_unsaved_n": {
      ja: "AI が図を選んだまま、まだ保存していない項目が {n} つあります",
      en: "{n} items have figures picked by the AI and not saved yet",
      "zh-CN": "有 {n} 个项目的图由 AI 选出但尚未保存",
    },
    "meet.fig_ai_save_all": {
      ja: "選んだ図をまとめて保存",
      en: "Save all the picked figures",
      "zh-CN": "全部保存所选的图",
    },
    "meet.fig_ai_saved_all": {
      ja: "{n} つの項目の図を保存しました",
      en: "Saved the figures of {n} items",
      "zh-CN": "已保存 {n} 个项目的图",
    },
    "meet.figs_save": {
      ja: "選んだ図を保存",
      en: "Save chosen figures",
      "zh-CN": "保存所选的图",
    },
    "meet.figs_saved": {
      ja: "図を {n} 枚、この枝に付けました",
      en: "{n} figures put on this item",
      "zh-CN": "已为此节点附上 {n} 张图",
    },
    "meet.figs_back": {
      ja: "押すと戻る",
      en: "press to go back",
      "zh-CN": "点击返回",
    },
    "meet.summary_publish": {
      ja: "要約を出す",
      en: "Publish summary",
      "zh-CN": "发布摘要",
    },
    "meet.title": {
      ja: "会議の題",
      en: "Meeting title",
      "zh-CN": "会议标题",
    },
    "meet.to_presenter": {
      ja: "発表者へ回す(押さなければ、会議の後にあなたの AI が答えます)",
      en: "Pass to the presenter (otherwise your AI answers after the meeting)",
      "zh-CN": "转给报告人(不勾选则会后由你的 AI 回答)",
    },
    "meet.unpair": {
      ja: "画面を外す",
      en: "Disconnect screens",
      "zh-CN": "断开屏幕",
    },
    "meet.unshow": {
      ja: "外す",
      en: "Remove",
      "zh-CN": "移除",
    },
    "meet.explain_after": {
      ja: "会議中なので、会議の後に作ります",
      en: "A meeting is live: it will be made after the meeting",
      "zh-CN": "会议进行中,将在会后生成",
    },
    "meet.explain_queued": {
      ja: "作り置きます(少しかかります)",
      en: "Preparing it (takes a little while)",
      "zh-CN": "正在准备(需要一点时间)",
    },
    "meet.kind_detail": {
      ja: "詳しく",
      en: "In detail",
      "zh-CN": "详细",
    },
    "meet.kind_english": {
      ja: "英語で",
      en: "In English",
      "zh-CN": "用英语",
    },
    "meet.kind_explain": {
      ja: "解説して",
      en: "Explain",
      "zh-CN": "讲解",
    },
    "meet.kind_newcomer": {
      ja: "新しい人向け",
      en: "For newcomers",
      "zh-CN": "面向新成员",
    },
    "meet.live_no_ai": {
      ja: "会議中は、作り置いた解説だけを出します",
      en: "During the meeting only prepared explanations are shown",
      "zh-CN": "会议中只显示已准备好的讲解",
    },
    "meet.part_did": {
      ja: "何をした:",
      en: "Did:",
      "zh-CN": "做了什么:",
    },
    "meet.part_found": {
      ja: "分かったこと:",
      en: "Found:",
      "zh-CN": "发现:",
    },
    "meet.part_open": {
      ja: "未解決:",
      en: "Open:",
      "zh-CN": "未解决:",
    },
    "meet.part_why": {
      ja: "なぜ:",
      en: "Why:",
      "zh-CN": "为什么:",
    },
    "meet.prepare_all": {
      ja: "自分向けの解説を作り置く(人の発表の枝すべて)",
      en: "Prepare explanations for yourself (all items others present)",
      "zh-CN": "预先生成给自己看的讲解(他人报告的所有分支)",
    },
    "meet.prepare_none_nodes": {
      ja: "解説を作る枝がありません。発表の順番にまだ見せる枝が入っていません。木の枝のメニュー ☰ の「🎤 発表する」から足してください。",
      en: "No items to explain: no one in the agenda has items to show yet. Add them from a tree item's menu ☰ → 🎤 Present.",
      "zh-CN": "没有可讲解的节点:报告顺序里还没有要展示的节点。请从树节点的菜单 ☰ →「🎤 做报告」添加。",
    },
    "meet.prepare_none_shown": {
      ja: "解説を作る枝がありません。見せる枝が研究室に共有されていないか、会議の「人」の絞り込みに当たっていません。",
      en: "No items to explain: the items to show are not shared with the lab, or none matches the meeting's people.",
      "zh-CN": "没有可讲解的节点:要展示的节点未共享给研究室,或不符合会议的人员筛选。",
    },
    "meet.prepare_none_live": {
      ja: "会議が始まっているので、作り置きはできません(枝ごとの解説は会議の後に作られます)。",
      en: "The meeting has started, so nothing is prepared now (explanations of items are made after it).",
      "zh-CN": "会议已开始,现在不能预先准备(各节点的讲解会在会后生成)。",
    },
    "meet.prepare_queued": {
      ja: "{n} 本の枝の解説を作り置きます",
      en: "Preparing explanations of {n} items",
      "zh-CN": "将为 {n} 个节点准备讲解",
    },
    "meet.summary_draft": {
      ja: "AI に下書きさせる",
      en: "Let the AI draft it",
      "zh-CN": "让 AI 起草",
    },
    "meet.summary_drafting": {
      ja: "下書きを作っています…",
      en: "Drafting…",
      "zh-CN": "正在起草…",
    },
    "meet.summary_from_ai": {
      ja: "AI の下書きです。直してから出してください",
      en: "This is the AI's draft: correct it before publishing",
      "zh-CN": "这是 AI 的草稿,请修改后再发布",
    },
    "meet.your_ai": {
      ja: "あなたの AI の解説(あなたにだけ)",
      en: "Your AI's explanation (only you see it)",
      "zh-CN": "你的 AI 的讲解(仅你可见)",
    },
    "meet.your_ai_hint": {
      ja: "{d} に、あなたが見てよい記録だけから作りました",
      en: "Made at {d}, only from records you may see",
      "zh-CN": "于 {d} 仅根据你可以查看的记录生成",
    },
    "meet.add_link": {
      ja: "リンクを足す",
      en: "Add link",
      "zh-CN": "添加链接",
    },
    "meet.add_to_mine": {
      ja: "「{title}」の自分の発表に足す",
      en: "Add to my part in “{title}”",
      "zh-CN": "加入我在“{title}”中的报告",
    },
    "meet.agenda": {
      ja: "発表の順番",
      en: "Agenda",
      "zh-CN": "报告顺序",
    },
    "meet.agenda_empty": {
      ja: "まだ誰も入っていません",
      en: "No one has joined yet",
      "zh-CN": "还没有人加入",
    },
    "meet.agenda_over": {
      ja: "発表は全部終わりました",
      en: "All presentations are done",
      "zh-CN": "所有报告已结束",
    },
    "meet.ask_maker": {
      ja: "記録で足りなければ: {who} さんの AI に聞く",
      en: "Not enough in the records: ask {who}'s AI",
      "zh-CN": "记录不够时:询问 {who} 的 AI",
    },
    "meet.bar_your_turn": {
      ja: "🎤 あなたの番です: {title} — 始める",
      en: "🎤 Your turn: {title} — begin",
      "zh-CN": "🎤 轮到你了:{title} — 开始",
    },
    "meet.begin": {
      ja: "始める",
      en: "Begin",
      "zh-CN": "开始",
    },
    "meet.entry_done": {
      ja: "済み",
      en: "done",
      "zh-CN": "已完成",
    },
    "meet.entry_now": {
      ja: "発表中",
      en: "now",
      "zh-CN": "报告中",
    },
    "meet.entry_skipped": {
      ja: "飛ばした",
      en: "skipped",
      "zh-CN": "已跳过",
    },
    "meet.entry_waiting": {
      ja: "順番待ち",
      en: "waiting",
      "zh-CN": "等待中",
    },
    "meet.extend": {
      ja: "5 分延ばす",
      en: "+5 min",
      "zh-CN": "延长 5 分钟",
    },
    "meet.finish": {
      ja: "終わる(最後の人)",
      en: "Finish (last presenter)",
      "zh-CN": "结束(最后一位)",
    },
    "meet.give": {
      ja: "{who} さんに返す",
      en: "Give back to {who}",
      "zh-CN": "交还给 {who}",
    },
    "meet.go_back": {
      ja: "前の人に戻す",
      en: "Back to the previous",
      "zh-CN": "回到上一位",
    },
    "meet.hand_over": {
      ja: "終わる → 次の {who} さんへ",
      en: "Done → next: {who}",
      "zh-CN": "结束 → 下一位 {who}",
    },
    "meet.join": {
      ja: "発表の列に入る",
      en: "Join the agenda",
      "zh-CN": "加入报告顺序",
    },
    "meet.join_hint": {
      ja: "予定の会議の列に、この枝を持って入れます",
      en: "Join a planned meeting's agenda with this item",
      "zh-CN": "可以带着此节点加入计划中的会议",
    },
    "meet.join_nodes_hint": {
      ja: "見せる枝は、木の枝のメニュー ☰ の「🎤 発表する」から足せます",
      en: "Add items to show from a tree item's menu ☰ → 🎤 Present",
      "zh-CN": "要展示的节点可以从树节点的菜单 ☰ →「🎤 做报告」添加",
    },
    "meet.join_with": {
      ja: "「{title}」の列に、この枝を持って入る",
      en: "Join “{title}” with this item",
      "zh-CN": "带着此节点加入“{title}”",
    },
    "meet.leave_hint": {
      ja: "抜けても準備は残ります。入り直すと戻ります。",
      en: "Your preparation is kept if you leave; joining again brings it back.",
      "zh-CN": "退出后准备内容会保留,重新加入即可恢复。",
    },
    "meet.leave": {
      ja: "列から抜ける",
      en: "Leave the agenda",
      "zh-CN": "退出报告顺序",
    },
    "meet.link_hint": {
      ja: "🖼 は会議室の画面の中に、↗ は画面の中に出せないサイトなので会議室の PC の別のタブで開きます",
      en: "🖼 shows inside the room's screen; ↗ refuses to be embedded and opens in another tab of the room's PC",
      "zh-CN": "🖼 在会议室屏幕内显示;↗ 拒绝嵌入,将在会议室电脑的另一个标签页打开",
    },
    "meet.link_title": {
      ja: "リンクの名前",
      en: "Link name",
      "zh-CN": "链接名称",
    },
    "meet.links": {
      ja: "リンク(デモのページ・動画・外のサイト)",
      en: "Links (demo pages, videos, other sites)",
      "zh-CN": "链接(演示页面、视频、外部网站)",
    },
    "meet.maker_is": {
      ja: "作った人 {who}",
      en: "made by {who}",
      "zh-CN": "作者 {who}",
    },
    "meet.makers_ai": {
      ja: "{who} さんの AI(代理)",
      en: "{who}'s AI (proxy)",
      "zh-CN": "{who} 的 AI(代答)",
    },
    "meet.minutes": {
      ja: "持ち時間(分)",
      en: "Time (minutes)",
      "zh-CN": "时长(分钟)",
    },
    "meet.minutes_n": {
      ja: "{n} 分",
      en: "{n} min",
      "zh-CN": "{n} 分钟",
    },
    "meet.mode_material": {
      ja: "資料",
      en: "Material",
      "zh-CN": "资料",
    },
    "meet.mode_share": {
      ja: "画面共有",
      en: "Screen share",
      "zh-CN": "屏幕共享",
    },
    "meet.mode_tree": {
      ja: "木",
      en: "Tree",
      "zh-CN": "树",
    },
    "meet.mode_wait": {
      ja: "順番待ち",
      en: "Waiting",
      "zh-CN": "等待",
    },
    "meet.moderator_is": {
      ja: "司会 {who}",
      en: "Moderator: {who}",
      "zh-CN": "主持人 {who}",
    },
    "meet.prep_trees": {
      ja: "使う木(開いて枝をチェック)",
      en: "Trees used (open them and check items)",
      "zh-CN": "使用的树(展开后勾选节点)",
    },
    "meet.prep_no_trees": {
      ja: "まだ木がありません。下の「＋ 木を足す」から選んでください。",
      en: "No trees yet. Choose one with ＋ Add a tree below.",
      "zh-CN": "还没有树。请从下方的「＋ 添加树」选择。",
    },
    "meet.prep_add_tree": {
      ja: "木を足す(研究室に共有した木)",
      en: "Add a tree (shared with the lab)",
      "zh-CN": "添加树(已共享给研究室的树)",
    },
    "meet.prep_no_more_trees": {
      ja: "ほかに研究室に共有した木はありません。",
      en: "No other trees shared with the lab.",
      "zh-CN": "没有其他共享给研究室的树。",
    },
    "meet.prep_remove_tree": {
      ja: "木を外す",
      en: "Remove tree",
      "zh-CN": "移除树",
    },
    "meet.prep_remove_tree_confirm": {
      ja: "この木を外すと、選んだ {n} 個の枝も発表内容から外れます。",
      en: "Removing this tree also takes its {n} checked items out of what you present.",
      "zh-CN": "移除这棵树后,已选的 {n} 个节点也会从发表内容中移除。",
    },
    "meet.prep_order": {
      ja: "発表内容",
      en: "What you present",
      "zh-CN": "发表内容",
    },
    "meet.prep_order_empty": {
      ja: "左(スマホでは上)の木で枝をチェックすると、ここに並びます。",
      en: "Check items in the trees and they line up here.",
      "zh-CN": "在树中勾选节点后,会排列在这里。",
    },
    "meet.prep_order_hint": {
      ja: "行を開くと、その枝の図の候補と要約をここで編集できます。順は右の ⠿ をつまんで動かします。研究室に共有していない枝は出ません。",
      en: "Open a row to edit its figures and summary here. Reorder by dragging the ⠿ at the right. Items not shared with the lab are not shown.",
      "zh-CN": "展开一行即可在这里编辑该节点的候选图和摘要。拖动右侧的 ⠿ 调整顺序。未共享给研究室的节点不会显示。",
    },
    "meet.grip_tip": {
      ja: "つまんで動かして並べ替え(キーボードは ↑↓)",
      en: "Drag to reorder (or ↑↓ keys)",
      "zh-CN": "拖动以调整顺序(或用 ↑↓ 键)",
    },
    "meet.prep_count": {
      ja: "{n}/{max} 個",
      en: "{n}/{max}",
      "zh-CN": "{n}/{max} 个",
    },
    "meet.prep_max": {
      ja: "選べる枝は {n} 個までです(下の枝は選んだ枝と一緒に出ます)。",
      en: "Up to {n} items (the items under a chosen one are shown with it).",
      "zh-CN": "最多可选 {n} 个节点(所选节点下面的节点会一起显示)。",
    },
    "meet.prep_unsaved": {
      ja: "保存していない変更があります。閉じてよいですか?",
      en: "There are unsaved changes. Close anyway?",
      "zh-CN": "有未保存的更改。确定关闭吗?",
    },
    "meet.prep_saved": {
      ja: "発表内容を保存しました({n} 個)",
      en: "Saved what you present ({n} items)",
      "zh-CN": "已保存发表内容({n} 个)",
    },
    "meet.my_items": {
      ja: "自分の発表の持ち物",
      en: "My presentation",
      "zh-CN": "我的报告内容",
    },
    "meet.my_nodes": {
      ja: "見せる枝(この順に)",
      en: "Items to show (in this order)",
      "zh-CN": "要展示的节点(按此顺序)",
    },
    "meet.nodes_n": {
      ja: "枝 {n}",
      en: "{n} items",
      "zh-CN": "节点 {n}",
    },
    "meet.or_new": {
      ja: "または新しい会議を作る",
      en: "Or create a new meeting",
      "zh-CN": "或创建新会议",
    },
    "meet.save_items": {
      ja: "持ち物を保存",
      en: "Save",
      "zh-CN": "保存",
    },
    "meet.screen_next": {
      ja: "次 {who}",
      en: "Next: {who}",
      "zh-CN": "下一位 {who}",
    },
    "meet.screen_now": {
      ja: "発表 {who}",
      en: "Now: {who}",
      "zh-CN": "报告 {who}",
    },
    "meet.screen_practice": {
      ja: "{who} さんの発表の練習",
      en: "{who} practicing a presentation",
      "zh-CN": "{who} 的报告练习",
    },
    "meet.screen_practice_code": {
      ja: "この画面: {name}",
      en: "This screen: {name}",
      "zh-CN": "此屏幕:{name}",
    },
    "meet.screen_open_tab": {
      ja: "このサイトは枠の中に出せません。押すと別のタブで開きます",
      en: "This site cannot be shown in a frame. Press to open it in another tab",
      "zh-CN": "此网站无法在框架中显示。点击在另一个标签页打开",
    },
    "meet.screen_share_elsewhere": {
      ja: "画面共有中です(オンライン会議室の画面共有を見てください)",
      en: "A screen is being shared (see the online meeting room's screen share)",
      "zh-CN": "正在共享屏幕(请查看在线会议室的屏幕共享)",
    },
    "meet.screen_share_waiting": {
      ja: "画面共有を待っています…",
      en: "Waiting for the shared screen…",
      "zh-CN": "正在等待屏幕共享…",
    },
    "meet.screen_wait_next": {
      ja: "次は {who} さん",
      en: "Next: {who}",
      "zh-CN": "下一位:{who}",
    },
    "meet.share_placeholder": {
      ja: "例: 最後にデモを画面共有で",
      en: "e.g. a demo by screen share at the end",
      "zh-CN": "例:最后用屏幕共享做演示",
    },
    "meet.share_plan": {
      ja: "画面共有の予定",
      en: "Screen-share plan",
      "zh-CN": "屏幕共享计划",
    },
    "meet.share_plan_is": {
      ja: "画面共有の予定: {s}",
      en: "Screen-share plan: {s}",
      "zh-CN": "屏幕共享计划:{s}",
    },
    "meet.skip": {
      ja: "飛ばす",
      en: "Skip",
      "zh-CN": "跳过",
    },
    "meet.take": {
      ja: "操作を取り戻す",
      en: "Take the controls",
      "zh-CN": "收回操作",
    },
    "meet.time_left": {
      ja: "残り {t}",
      en: "{t} left",
      "zh-CN": "剩余 {t}",
    },
    "meet.to_maker": {
      ja: "{who} さんの AI に聞く(その枝の {who} さんのチャットから答え、{who} さんに届き、取り消せます)",
      en: "Ask {who}'s AI (answers from {who}'s chats on this item; {who} is told and can withdraw it)",
      "zh-CN": "询问 {who} 的 AI(根据 {who} 在此节点的对话回答,会通知 {who},可撤回)",
    },
    "meet.to_maker_person": {
      ja: "記録から答えられなかったので、{who} さん本人に回っています",
      en: "The records did not say: passed to {who} in person",
      "zh-CN": "记录中无法回答,已转给 {who} 本人",
    },
    "meet.turn_of": {
      ja: "{who} さんの番です(始めるのを待っています)",
      en: "{who}'s turn (waiting to begin)",
      "zh-CN": "轮到 {who}(等待开始)",
    },
    "meet.withdraw": {
      ja: "取り消す",
      en: "Withdraw",
      "zh-CN": "撤回",
    },
    "meet.withdrawn": {
      ja: "(作った人が取り消しました)",
      en: "(withdrawn by its maker)",
      "zh-CN": "(作者已撤回)",
    },
    "meet.your_turn": {
      ja: "あなたの番です。始めると会議室の画面があなたの枝になります",
      en: "Your turn. Begin, and the room's screen shows your items",
      "zh-CN": "轮到你了。开始后会议室屏幕将显示你的节点",
    },
    "meet.bm_copied": {
      ja: "コピーしました。BM の部屋の「共有 → Web ページ」に貼ってください",
      en: "Copied. Paste it in the BM room under Share → Web page",
      "zh-CN": "已复制。请在 BM 房间的「共享 → 网页」中粘贴",
    },
    "meet.bm_copy": {
      ja: "コピー",
      en: "Copy",
      "zh-CN": "复制",
    },
    "meet.bm_hint": {
      ja: "BM の部屋に入れる人は誰でもこのアドレスで会議室の画面と同じものを見られます(研究室に共有した枝だけ、質問の文は出ません)。会議が終わると使えなくなります。",
      en: "Anyone in the BM room sees with it what the room's screen shows (items shared with the lab only, no question text). It stops working when the meeting ends.",
      "zh-CN": "能进入 BM 房间的人都可以通过此地址看到与会议室屏幕相同的内容(只有与研究室共享的节点,不显示提问内容)。会议结束后失效。",
    },
    "meet.bm_make": {
      ja: "オンライン会議室に置くアドレス",
      en: "Address for the online meeting room",
      "zh-CN": "放到在线会议室的地址",
    },
    "meet.bm_off": {
      ja: "このアドレスを止める",
      en: "Stop this address",
      "zh-CN": "停用此地址",
    },
    "meet.share_pc_only": {
      ja: "画面共有は、PC のブラウザで AI座 のこの会議を開いて押します(スマホのブラウザは画面を送れません)。会議室の PC と同じ構内のネットワークにつないでください。",
      en: "Screen sharing: open this meeting in AI-za in a PC's browser and press it there (a phone's browser cannot send its screen). On the same campus network as the room's PC",
      "zh-CN": "屏幕共享:请在电脑浏览器中打开 AI座 的此会议并点击(手机浏览器无法发送屏幕)。需与会议室电脑在同一校园网络",
    },
    "meet.share_start": {
      ja: "この画面を会議室に出す",
      en: "Show this screen in the room",
      "zh-CN": "将此屏幕投到会议室",
    },
    "meet.share_stop": {
      ja: "画面共有を止める",
      en: "Stop sharing",
      "zh-CN": "停止屏幕共享",
    },
    // outbox
    "outbox.empty_folder": {
      ja: "(空のディレクトリです)",
      en: "(empty directory)",
      "zh-CN": "(空目录)",
    },
    "outbox.no_session_given": {
      ja: "チャットが指定されていません。",
      en: "No chat given.",
      "zh-CN": "未指定对话。",
    },
    // page
    "page.sent_to_desk": {
      ja: "予期しないエラーを窓口に送りました",
      en: "The unexpected error was sent to the desk.",
      "zh-CN": "已将意外错误发送到窗口。",
    },
    "index.new_msg_title": {
      ja: "下の新しい発言へ",
      en: "Down to the new messages",
      "zh-CN": "到下方的新消息",
    },
    "share.share_title": {
      ja: "選んだ相手と、選んだ権限でこのチャットを共有する",
      en: "Share this chat with the chosen people and access",
      "zh-CN": "以所选权限与所选对象共享此对话",
    },
    "share.unshare_title": {
      ja: "この相手との共有をやめる",
      en: "Stop sharing with them",
      "zh-CN": "停止与此对象共享",
    },
    "speak.top_more_head": {
      ja: "音声",
      en: "Voice",
      "zh-CN": "语音",
    },
    "page.top_more_tip": {
      ja: "ほかのボタン: 音声・ドキュメント・鍵など、バーに並べきれないものをまとめたメニューです。押すと開き、もう一度押すか外を押すと閉じます。鍵が開いている間は点が付きます。",
      en: "More buttons: voice, documents, the lock and other things that do not fit on the bar. Press to open; press again or tap outside to close. A dot shows while the lock is open.",
      "zh-CN": "更多按钮：语音、文档、锁等放不下在栏上的项目。按下打开，再按一次或点外面关闭。锁打开期间会显示一个点。",
    },
    "page.top_more": {
      ja: "ほかのボタン",
      en: "More buttons",
      "zh-CN": "更多按钮",
    },
    "page.tips_btn": {
      ja: "説明を見る",
      en: "Show explanations",
      "zh-CN": "查看说明",
    },
    "page.tips_on": {
      ja: "説明を見る: 押した所の説明が出ます(操作はしません)。もう一度 ⓘ で終わります",
      en: "Explanations: tap anything to see what it does (nothing is done). Tap ⓘ again to end.",
      "zh-CN": "查看说明:点按任意处显示说明(不执行操作)。再点 ⓘ 结束。",
    },
    "page.new_version_tap_reload": {
      ja: "AI座 が新しくなりました。ここを押すと読み直します",
      en: "AI-za has been updated. Tap here to reload.",
      "zh-CN": "AI座 已更新。点此重新加载。",
    },
    "page.discard_what_you_wrote": {
      ja: "書いた内容を捨てますか？",
      en: "Discard what you wrote?",
      "zh-CN": "要丢弃已写的内容吗？",
    },
    "page.keep_writing": {
      ja: "戻って続ける",
      en: "Keep writing",
      "zh-CN": "返回继续",
    },
    "page.discard": {
      ja: "捨てる",
      en: "Discard",
      "zh-CN": "丢弃",
    },
    "page.chat_stopped_updating_too_log": {
      ja: "チャットの更新も止まっています。ログインし直すと、この画面に戻ります(書きかけの文は残します)。",
      en: "The chat has stopped updating too. Log in again to come back to this screen (unsent text is kept).",
      "zh-CN": "聊天也已停止更新。重新登录后会回到此画面(未发送的文字会保留)。",
    },
    "page.google_login_expired": {
      ja: "Google のログインが切れました",
      en: "Your Google login has expired",
      "zh-CN": "Google 登录已过期",
    },
    // search
    "search.ai_thinking": {
      ja: "AI(思考)",
      en: "AI (thinking)",
      "zh-CN": "AI(思考)",
    },
    "search.log_out_who": {
      ja: "{who} をログアウトさせますか？",
      en: "Log out {who}?",
      "zh-CN": "要退出 {who} 吗?",
    },
    "search.n_sessions_host_root_mailbox": {
      ja: "🔒 {n}個のチャットとシェル(ホスト・ルート・mailbox)は解錠すると検索できます",
      en: "🔒 {n} chats and shells (host, root, mailbox) can be searched after unlocking",
      "zh-CN": "🔒 {n} 个对话/Shell(主机、root、mailbox)解锁后可搜索",
    },
    "search.newest_first_older_ones_omitted": {
      ja: "(新しい順に表示、これより古いものは省略)",
      en: " (newest first; older ones omitted)",
      "zh-CN": "(按新到旧显示,更早的已省略)",
    },
    "chat.message_actions": {
      ja: "この発言の操作",
      en: "Actions for this message",
      "zh-CN": "此发言的操作",
    },
    "chat.redact_item": {
      ja: "このメッセージを削除…",
      en: "Delete this message…",
      "zh-CN": "删除此消息…",
    },
    "chat.redact_message": {
      ja: "このメッセージを削除",
      en: "Delete this message",
      "zh-CN": "删除此消息",
    },
    "chat.redact_ok": {
      ja: "削除",
      en: "Delete",
      "zh-CN": "删除",
    },
    "chat.redact_confirm": {
      ja: "この発言を「(利用者の依頼で削除)」に置き換えます(会話・記録・Claude Code の会話記録。Claude Code の分は、チャットが止まっていれば今、動いていれば次に再開する前に)。行は残ります。消せないもの: Anthropic に送った分、届いた通知、ほかの人が既に見た画面、道具に渡した ID の欄など。共有から分岐したチャットでは、短い発言が、AI が記録を読んだ結果の中に残ることがあります。",
      en: "Replaces this message with “(利用者の依頼で削除)” (the chat, its records and Claude Code's log -- now if the chat is stopped, else before it is resumed). The row stays. Not reachable: what was sent to Anthropic, notifications already delivered, screens others have already seen, ids and the like given to tools. In a chat forked from a shared one, a short message may remain in what the AI read of the record.",
      "zh-CN": "将这条发言替换为“(利用者の依頼で削除)”(聊天、记录和 Claude Code 的对话记录;对话已停止则立即,否则在下次恢复之前)。行会保留。无法删除: 已发送给 Anthropic 的内容、已送达的通知、他人已看到的画面、传给工具的 ID 栏等。在从共享分叉的对话中，较短的发言可能会留在 AI 读取记录的结果中。",
    },
    "chat.redact_done": {
      ja: "消しました",
      en: "Deleted",
      "zh-CN": "已删除",
    },
    "chat.redact_done_waiting": {
      ja: "消しました。Claude Code の会話記録は、チャットを止めて再開する前に置き換えます",
      en: "Deleted. Claude Code's log is replaced before the chat is resumed",
      "zh-CN": "已删除。Claude Code 的对话记录将在对话恢复之前替换",
    },
    "chat.redact_more_title": {
      ja: "ほかに触れた所",
      en: "Where it was mentioned",
      "zh-CN": "提到它的地方",
    },
    "chat.redact_more_hint": {
      ja: "この発言より後で、その語が出てくる行です。消す行を選んでください(AI の返事・道具の出力・状態の行も)。語を足して探し直せます。",
      en: "Lines after this message that contain its words. Choose the lines to delete (AI replies, tool output and status lines too). Add words to search again.",
      "zh-CN": "这条发言之后包含其词语的行。请选择要删除的行(包括 AI 回复、工具输出和状态行)。可以添加词语重新查找。",
    },
    "chat.redact_words_placeholder": {
      ja: "足す語(空白で区切る)",
      en: "More words (separated by spaces)",
      "zh-CN": "追加的词(用空格分隔)",
    },
    "chat.redact_find": {
      ja: "探し直す",
      en: "Search again",
      "zh-CN": "重新查找",
    },
    "chat.redact_none": {
      ja: "当たる行はありません",
      en: "No lines found",
      "zh-CN": "没有找到相关的行",
    },
    "chat.redact_selected": {
      ja: "選んだ行を消す",
      en: "Delete the chosen lines",
      "zh-CN": "删除所选的行",
    },
    "tree.flow_all_trees": {
      ja: "すべての木",
      en: "All trees",
      "zh-CN": "所有树",
    },
    "tree.flow_counts": {
      ja: "済んだ {done}・新しい {new}・止まっている {stuck}",
      en: "{done} done · {new} new · {stuck} stuck",
      "zh-CN": "完成 {done} · 新增 {new} · 停滞 {stuck}",
    },
    "tree.flow_empty": {
      ja: "この週に動いた木はありません",
      en: "No tree moved this week",
      "zh-CN": "本周没有树有变化",
    },
    "tree.flow_ev_ball": {
      ja: "番 → {who}",
      en: "turn → {who}",
      "zh-CN": "轮到 → {who}",
    },
    "tree.flow_ev_desc": {
      ja: "説明を書き直した",
      en: "description rewritten",
      "zh-CN": "改写了说明",
    },
    "tree.flow_ev_done": {
      ja: "済んだ",
      en: "done",
      "zh-CN": "完成",
    },
    "tree.flow_ev_new": {
      ja: "枝ができた",
      en: "branch made",
      "zh-CN": "新建分支",
    },
    "tree.flow_ev_note": {
      ja: "ノート",
      en: "note",
      "zh-CN": "笔记",
    },
    "tree.flow_ev_reopen": {
      ja: "開き直した",
      en: "reopened",
      "zh-CN": "重新打开",
    },
    "tree.flow_fold": {
      ja: "ほか {n} 件({parent} の下の自動の枝)",
      en: "{n} more (automatic branches under {parent})",
      "zh-CN": "另外 {n} 项({parent} 下的自动分支)",
    },
    "tree.flow_next": {
      ja: "次の週 →",
      en: "Next week →",
      "zh-CN": "下一周 →",
    },
    "tree.flow_open_session": {
      ja: "担当のチャットを開く",
      en: "Open the chat that holds it",
      "zh-CN": "打开负责的聊天",
    },
    "tree.flow_partial": {
      ja: "出来事が多いため、この週の古い分は一部しか出ていません",
      en: "Too many events: only part of this week's earlier ones are shown",
      "zh-CN": "事件过多:本周较早的部分只显示了一部分",
    },
    "tree.flow_prev": {
      ja: "← 前の週",
      en: "← Previous week",
      "zh-CN": "← 上一周",
    },
    "tree.flow_stuck_list": {
      ja: "止まっている枝(3日以上動きなし)",
      en: "Stuck branches (no move for 3+ days)",
      "zh-CN": "停滞的分支(3 天以上无变化)",
    },
    "tree.flow_this_tree": {
      ja: "この週の流れ",
      en: "This week's flow",
      "zh-CN": "本周动态",
    },
    "tree.flow_this_week": {
      ja: "今週",
      en: "This week",
      "zh-CN": "本周",
    },
    "tree.redact_text": {
      ja: "この文を消す",
      en: "Delete this text",
      "zh-CN": "删除这段文字",
    },
    "tree.redact_text_confirm": {
      ja: "この文を「(利用者の依頼で削除)」に置き換えます(木の項目・履歴・そのチャットの状態)。",
      en: "Replaces this text with “(利用者の依頼で削除)” (the item, its history and the chat's status).",
      "zh-CN": "将这段文字替换为“(利用者の依頼で削除)”(项目、历史和该对话的状态)。",
    },
    "issue.candidates_n": {
      ja: "論点の候補 {n}",
      en: "Issue candidates {n}",
      "zh-CN": "论点候选 {n}",
    },
    "issue.candidates_title": {
      ja: "論点の候補",
      en: "Issue candidates",
      "zh-CN": "论点候选",
    },
    "issue.candidates_hint": {
      ja: "あなたの AI が、あなたの番(要判断)のチャットから「決めないと進まないこと」を選びました(あなたにだけ見えます。1日に数件まで)。論点にするものを選んでください。",
      en: "Your AI picked what has to be decided to go on, from chats waiting on you (only you see these; a few a day). Choose which become issues.",
      "zh-CN": "你的 AI 从等待你判断的对话中选出了“不决定就无法推进的事”(只有你能看到,每天几件)。请选择要作为论点的。",
    },
    "issue.candidates_locked": {
      ja: "解錠して、ルート・ホストのチャットからの候補 {n} 件も見る",
      en: "Unlock to see {n} more from root and host chats",
      "zh-CN": "解锁后查看来自 root·主机对话的 {n} 个候选",
    },
    "issue.candidate_adopt": {
      ja: "論点にする",
      en: "Make it an issue",
      "zh-CN": "作为论点",
    },
    "issue.candidate_dismiss": {
      ja: "いらない",
      en: "Not needed",
      "zh-CN": "不需要",
    },
    "issue.stage_raise": {
      ja: "提起",
      en: "Raised",
      "zh-CN": "提出",
    },
    "issue.stage_gather": {
      ja: "意見を集める",
      en: "Gathering opinions",
      "zh-CN": "收集意见",
    },
    "issue.stage_options": {
      ja: "案",
      en: "Options",
      "zh-CN": "方案",
    },
    "issue.stage_decided": {
      ja: "決定",
      en: "Decided",
      "zh-CN": "已决定",
    },
    "issue.stage_review": {
      ja: "見直し",
      en: "Under review",
      "zh-CN": "重新审视",
    },
    "issue.waiting_n_of_m": {
      ja: "意見待ち {n}/{m}",
      en: "Opinions awaited {n}/{m}",
      "zh-CN": "等待意见 {n}/{m}",
    },
    "issue.due": {
      ja: "期限 {d}",
      en: "Due {d}",
      "zh-CN": "期限 {d}",
    },
    "issue.superseded": {
      ja: "置き換え済み",
      en: "Superseded",
      "zh-CN": "已被取代",
    },
    "issue.ai_recorded": {
      ja: "AI が記録",
      en: "Recorded by AI",
      "zh-CN": "AI 记录",
    },
    "issue.open": {
      ja: "論点を開く",
      en: "Open the issue",
      "zh-CN": "打开论点",
    },
    "issue.new": {
      ja: "論点を作る",
      en: "New issue",
      "zh-CN": "新建论点",
    },
    "issue.new_title": {
      ja: "決めること(題)",
      en: "What to decide (title)",
      "zh-CN": "要决定的事(标题)",
    },
    "issue.decider_placeholder": {
      ja: "決める人",
      en: "Who decides",
      "zh-CN": "决定人",
    },
    "issue.make": {
      ja: "作る",
      en: "Create",
      "zh-CN": "创建",
    },
    "issue.sec_head": {
      ja: "論点",
      en: "Issue",
      "zh-CN": "论点",
    },
    "issue.decider": {
      ja: "決める人",
      en: "Decides",
      "zh-CN": "决定人",
    },
    "issue.advisors": {
      ja: "意見を求める人",
      en: "Asked for opinions",
      "zh-CN": "征求意见的人",
    },
    "issue.informed": {
      ja: "知らせる人",
      en: "Informed",
      "zh-CN": "通知的人",
    },
    "issue.superseded_open": {
      ja: "置き換えた論点を開く",
      en: "Open the issue that supersedes it",
      "zh-CN": "打开取代它的论点",
    },
    "issue.supersedes_open": {
      ja: "前の論点を開く",
      en: "Open the issue it supersedes",
      "zh-CN": "打开之前的论点",
    },
    "issue.sec_opinions": {
      ja: "意見",
      en: "Opinions",
      "zh-CN": "意见",
    },
    "issue.from_draft": {
      ja: "(AI の下書きを本人が出した)",
      en: "(their AI's draft, sent by them)",
      "zh-CN": "(本人发出的 AI 草稿)",
    },
    "issue.your_draft": {
      ja: "あなたの AI の下書き(あなたにだけ見えています)",
      en: "Your AI's draft (only you see it)",
      "zh-CN": "你的 AI 的草稿(只有你能看到)",
    },
    "issue.draft_publish": {
      ja: "この下書きを出す",
      en: "Send this draft",
      "zh-CN": "发出这个草稿",
    },
    "issue.draft_discard": {
      ja: "捨てる",
      en: "Discard",
      "zh-CN": "丢弃",
    },
    "issue.opinion_placeholder": {
      ja: "あなたの意見",
      en: "Your opinion",
      "zh-CN": "你的意见",
    },
    "issue.opinion_send": {
      ja: "意見を出す",
      en: "Send opinion",
      "zh-CN": "发出意见",
    },
    "issue.decline": {
      ja: "意見を出さない",
      en: "Give no opinion",
      "zh-CN": "不发表意见",
    },
    "issue.ask_placeholder": {
      ja: "意見を頼む人(空白・, で区切る)",
      en: "Ask for opinions (names, separated)",
      "zh-CN": "征求意见的人(用空格或逗号分隔)",
    },
    "issue.ask": {
      ja: "意見を頼む",
      en: "Ask",
      "zh-CN": "征求意见",
    },
    "issue.asked": {
      ja: "意見を頼みました(相手には知らせとリンクだけ)",
      en: "Asked (they get a notice and a link only)",
      "zh-CN": "已征求意见(对方只收到通知和链接)",
    },
    "issue.sec_options": {
      ja: "案",
      en: "Options",
      "zh-CN": "方案",
    },
    "issue.option_title": {
      ja: "案",
      en: "Option",
      "zh-CN": "方案",
    },
    "issue.option_pros": {
      ja: "良い点",
      en: "Pros",
      "zh-CN": "优点",
    },
    "issue.option_cons": {
      ja: "悪い点",
      en: "Cons",
      "zh-CN": "缺点",
    },
    "issue.option_add": {
      ja: "案を足す",
      en: "Add option",
      "zh-CN": "添加方案",
    },
    "issue.sec_decision": {
      ja: "決定",
      en: "Decision",
      "zh-CN": "决定",
    },
    "issue.reason": {
      ja: "理由",
      en: "Reason",
      "zh-CN": "理由",
    },
    "issue.no_reason": {
      ja: "(無し)",
      en: "(none)",
      "zh-CN": "(无)",
    },
    "issue.alternatives": {
      ja: "ほかの案",
      en: "Alternatives",
      "zh-CN": "其他方案",
    },
    "issue.check_ai": {
      ja: "AI が記録(決める人が直せる)",
      en: "Recorded by AI (the decider can correct it)",
      "zh-CN": "AI 记录(决定人可以修改)",
    },
    "issue.check_corrected": {
      ja: "決める人が直した",
      en: "Corrected by the decider",
      "zh-CN": "决定人已修改",
    },
    "issue.check_withdrawn": {
      ja: "取り消された",
      en: "Withdrawn",
      "zh-CN": "已撤销",
    },
    "issue.check_human": {
      ja: "人が決めた",
      en: "Decided by a person",
      "zh-CN": "由人决定",
    },
    "issue.where_session": {
      ja: "チャットで",
      en: "in a chat",
      "zh-CN": "在对话中",
    },
    "issue.where_meeting": {
      ja: "会議で",
      en: "in a meeting",
      "zh-CN": "在会议中",
    },
    "issue.where_discord": {
      ja: "Discord で",
      en: "on Discord",
      "zh-CN": "在 Discord 上",
    },
    "issue.where_slack": {
      ja: "Slack で",
      en: "on Slack",
      "zh-CN": "在 Slack 上",
    },
    "issue.why_please": {
      ja: "理由が記録されていません。なぜそう決めたかを一言足してください。",
      en: "No reason is recorded. Please add a word on why.",
      "zh-CN": "没有记录理由。请补充一句为什么这样决定。",
    },
    "issue.decision_text": {
      ja: "決めたこと",
      en: "What was decided",
      "zh-CN": "决定的内容",
    },
    "issue.correct": {
      ja: "直す",
      en: "Correct",
      "zh-CN": "修改",
    },
    "issue.withdraw": {
      ja: "取り消す",
      en: "Withdraw",
      "zh-CN": "撤销",
    },
    "issue.withdraw_confirm": {
      ja: "この決定を取り消して、案の段階に戻しますか?(記録は残ります)",
      en: "Withdraw this decision and go back to options? (The record stays.)",
      "zh-CN": "撤销这个决定并回到方案阶段吗?(记录会保留)",
    },
    "issue.decide": {
      ja: "決める",
      en: "Decide",
      "zh-CN": "决定",
    },
    "issue.reason_kind_premise": {
      ja: "前提が変わった",
      en: "The premise changed",
      "zh-CN": "前提变了",
    },
    "issue.reason_kind_mistake": {
      ja: "誤りだった",
      en: "It was a mistake",
      "zh-CN": "是个错误",
    },
    "issue.reason_kind_other": {
      ja: "ほか",
      en: "Other",
      "zh-CN": "其他",
    },
    "issue.revise": {
      ja: "見直しにする",
      en: "Review it",
      "zh-CN": "重新审视",
    },
    "issue.supersede": {
      ja: "置き換える論点を作る",
      en: "Supersede with a new issue",
      "zh-CN": "新建取代它的论点",
    },
    "issue.sec_history": {
      ja: "履歴",
      en: "History",
      "zh-CN": "历史",
    },
    "issue.op_raise": {
      ja: "論点を作った",
      en: "raised it",
      "zh-CN": "提出了论点",
    },
    "issue.op_ask": {
      ja: "意見を頼んだ",
      en: "asked for opinions",
      "zh-CN": "征求了意见",
    },
    "issue.op_decline": {
      ja: "意見を出さないことにした",
      en: "chose to give no opinion",
      "zh-CN": "选择不发表意见",
    },
    "issue.op_opinion": {
      ja: "意見を出した",
      en: "gave an opinion",
      "zh-CN": "发表了意见",
    },
    "issue.op_option": {
      ja: "案を書いた",
      en: "wrote an option",
      "zh-CN": "写了方案",
    },
    "issue.op_decide": {
      ja: "決定を記録した",
      en: "recorded the decision",
      "zh-CN": "记录了决定",
    },
    "issue.op_correct": {
      ja: "決定を直した",
      en: "corrected the decision",
      "zh-CN": "修改了决定",
    },
    "issue.op_withdraw": {
      ja: "決定を取り消した",
      en: "withdrew the decision",
      "zh-CN": "撤销了决定",
    },
    "issue.op_revise": {
      ja: "見直しにした",
      en: "put it under review",
      "zh-CN": "开始重新审视",
    },
    "issue.op_supersede": {
      ja: "置き換えた",
      en: "superseded it",
      "zh-CN": "取代了它",
    },
    "issue.op_issue_update": {
      ja: "論点を直した",
      en: "edited the issue",
      "zh-CN": "编辑了论点",
    },
    "issue.op_redact": {
      ja: "文を消した",
      en: "deleted text",
      "zh-CN": "删除了文字",
    },
    "search.mode_state": {
      ja: "状態",
      en: "State",
      "zh-CN": "状态",
    },
    "search.machine_is": {
      ja: "マシン: {m}",
      en: "Machine: {m}",
      "zh-CN": "机器: {m}",
    },
    "search.machine_off": {
      ja: "マシンで絞るのをやめる",
      en: "Show every machine's chats",
      "zh-CN": "显示所有机器的对话",
    },
    "search.machine_none": {
      ja: "このマシンのチャットはまだありません",
      en: "No chats on this machine yet",
      "zh-CN": "这台机器上还没有对话",
    },
    "search.machine_start": {
      ja: "このマシンで始める",
      en: "Start one on this machine",
      "zh-CN": "在这台机器上开始",
    },
    "search.machine_on": {
      ja: "動いている",
      en: "Running",
      "zh-CN": "运行中",
    },
    "tips.state_machine": {
      ja: "このマシンのチャットだけを出しています。押すと外して、全部のマシンに戻します。",
      en: "Only this machine's chats are shown. Press to take it off and show every machine's.",
      "zh-CN": "只显示这台机器的对话。点按可取消,显示所有机器。",
    },
    "search.days_any": {
      ja: "問わない",
      en: "Any",
      "zh-CN": "不限",
    },
    "search.days_1": {
      ja: "1日",
      en: "1 day",
      "zh-CN": "1天",
    },
    "search.days_3": {
      ja: "3日",
      en: "3 days",
      "zh-CN": "3天",
    },
    "search.days_7": {
      ja: "1週間",
      en: "1 week",
      "zh-CN": "1周",
    },
    "common.people_turn": {
      ja: "人の番",
      en: "People's turn",
      "zh-CN": "人的轮次",
    },
    "index.turn_yours": {
      ja: "あなたの番",
      en: "Your turn",
      "zh-CN": "轮到你",
    },
    "index.turn_everyones": {
      ja: "皆の番",
      en: "Everyone's turn",
      "zh-CN": "大家的轮次",
    },
    "search.state_since": {
      ja: "いつから",
      en: "Idle since",
      "zh-CN": "多久未动",
    },
    "usage.tab_week": {
      ja: "週の流れ",
      en: "Weekly flow",
      "zh-CN": "每周动态",
    },
    "usage.tab_machines": {
      ja: "マシン",
      en: "Machines",
      "zh-CN": "机器",
    },
    "usage.tab_ai": {
      ja: "AI利用量",
      en: "AI usage",
      "zh-CN": "AI 用量",
    },
    "common.people_new": {
      ja: "新着あり",
      en: "New",
      "zh-CN": "有新内容",
    },
    "search.mode_name": {
      ja: "名前",
      en: "Names",
      "zh-CN": "名称",
    },
    "search.mode_work": {
      ja: "仕事",
      en: "Work",
      "zh-CN": "工作",
    },
    "search.work_placeholder": {
      ja: "例: 印刷の設定を直したセッションは？",
      en: "e.g. which session fixed the print settings?",
      "zh-CN": "例如:修好打印设置的是哪个会话?",
    },
    "search.work_recent": {
      ja: "最近終わった仕事",
      en: "Work finished recently",
      "zh-CN": "最近完成的工作",
    },
    "search.work_building": {
      ja: "まだ読んでいないチャットが {n}個あります(読めしだい足します)",
      en: "{n} chats are still being read (added as they are)",
      "zh-CN": "还有 {n} 个对话正在读取(读完即加入)",
    },
    "search.mode_full": {
      ja: "全文",
      en: "Full text",
      "zh-CN": "全文",
    },
    "search.name_placeholder": {
      ja: "木の項目・チャット・シェル・フォルダの名前(空白で区切るとすべてを含むもの)",
      en: "Names of tree items, chats and shells, folders (spaces: all words)",
      "zh-CN": "树的项目・对话/Shell・文件夹的名称(用空格分隔表示须全部包含)",
    },
    "search.sec_tree": {
      ja: "木の項目",
      en: "Tree items",
      "zh-CN": "树的项目",
    },
    "search.sec_sessions": {
      ja: "チャットとシェル",
      en: "Chats and shells",
      "zh-CN": "对话/Shell",
    },
    "search.sec_folders": {
      ja: "フォルダ",
      en: "Folders",
      "zh-CN": "文件夹",
    },
    "search.owner": {
      ja: "[{owner}さん] ",
      en: "[{owner}] ",
      "zh-CN": "[{owner}] ",
    },
    "search.search_failed_err": {
      ja: "検索できませんでした: {err}",
      en: "Search failed: {err}",
      "zh-CN": "搜索失败:{err}",
    },
    "search.searching": {
      ja: "検索中…",
      en: "Searching…",
      "zh-CN": "搜索中…",
    },
    "search.session_no_longer_exists": {
      ja: "このチャットはもうありません",
      en: "This chat no longer exists",
      "zh-CN": "此对话已不存在",
    },
    "search.system": {
      ja: "システム",
      en: "System",
      "zh-CN": "系统",
    },
    // sessionops
    "sessionops.conversation_already_running_in_another": {
      ja: "この会話は別のチャットで動いているので、そちらを開きます",
      en: "This conversation is already running in another chat; opening that one",
      "zh-CN": "此对话已在另一个对话中运行，正在打开那个对话",
    },
    "sessionops.could_not_resume_err": {
      ja: "再開できませんでした: {err}",
      en: "Could not resume: {err}",
      "zh-CN": "无法继续:{err}",
    },
    "sessionops.could_not_stop_err": {
      ja: "止められませんでした: {err}",
      en: "Could not stop: {err}",
      "zh-CN": "无法停止:{err}",
    },
    "sessionops.ended": {
      ja: "終了しています",
      en: "Ended",
      "zh-CN": "已结束",
    },
    "sessionops.no_resume_no_folder": {
      ja: "作業フォルダを選ばずに始めたので再開できません(この機械では会話の置き場所を探せません)。続きをするには、始める画面で作業フォルダを選び「続きから」で会話を選んでください",
      en: "Can't resume: it was started without choosing a working folder (on this machine the conversation can't be found). To continue, start one with a working folder and pick the conversation under \u201cContinue from\u201d",
      "zh-CN": "无法继续:启动时没有选择工作文件夹(在这台机器上找不到对话的位置)。要继续,请在开始界面选择工作文件夹,并在“继续”中选择对话",
    },
    "sessionops.no_resume_no_conv": {
      ja: "再開できる会話の記録がありません(AI の会話が始まる前に止まったか、記録が見つかりません)",
      en: "Can't resume: there is no conversation to continue (it stopped before the AI's conversation began, or its record is gone)",
      "zh-CN": "无法继续:没有可继续的对话记录(在 AI 对话开始前就停止了,或记录已找不到)",
    },
    "sessionops.no_resume_shell": {
      ja: "シェルは再開できません(中で claude を動かしていれば、その会話は再開できます)",
      en: "A shell can't be resumed (if claude was run in it, that conversation can be)",
      "zh-CN": "Shell 无法继续(如果在其中运行过 claude,该对话可以继续)",
    },
    "sessionops.windows_login": {
      ja: "Windows 用の Codex にログインしますか？通常の Codex とは別に、このホストに個人の認証情報を保存します。共用 PC の管理者は実行内容を閲覧・変更できます。ログイン後、もう一度機械を選んで会話を開始してください。",
      en: "Log in to Codex for Windows? Your personal login is stored separately on this host. Administrators of shared PCs can view and change what runs. After login, select the machine again to start a conversation.",
      "zh-CN": "登录 Windows 专用 Codex 吗？个人登录信息将单独保存在本主机上。共享电脑的管理员可以查看和修改执行内容。登录后，请重新选择机器并开始会话。",
    },
    "sessionops.resume_label": {
      ja: "「{label}」を続きから再開しますか？",
      en: "Resume “{label}”?",
      "zh-CN": "要继续「{label}」吗?",
    },
    "sessionops.stop_session_if_claude_running": {
      ja: "このチャットを止めますか？(Claude が動いていれば Ctrl+C を2回送り、会話を残してから終わらせます)",
      en: "Stop this chat? (If Claude is running, it gets Ctrl+C twice so the conversation is saved first)",
      "zh-CN": "要停止此对话吗?(如果 Claude 正在运行,会先发送两次 Ctrl+C 保存对话后再结束)",
    },
    // settings
    "settings.devbox_container": {
      ja: "devbox コンテナ",
      en: "the devbox container",
      "zh-CN": "devbox 容器",
    },
    "settings.host_outside_sandbox": {
      ja: "このホスト(箱の外・あなた自身)",
      en: "this host (outside the sandbox, as you)",
      "zh-CN": "本主机(沙箱外,以你本人身份)",
    },
    "settings.log_claude_code_out_where": {
      ja: "{where}のClaude Codeをログアウトします。よろしいですか?",
      en: "Log Claude Code out of {where}?",
      "zh-CN": "要将 {where} 的 Claude Code 退出登录吗?",
    },
    "settings.log_codex_out_where": {
      ja: "{where}のCodexをログアウトします。よろしいですか?",
      en: "Log Codex out of {where}?",
      "zh-CN": "要将 {where} 的 Codex 退出登录吗?",
    },
    "settings.logout_failed_err": {
      ja: "ログアウトに失敗しました: {err}",
      en: "Logout failed: {err}",
      "zh-CN": "退出登录失败:{err}",
    },
    "settings.mail_seat": {
      ja: "席: {s}",
      en: "seat: {s}",
      "zh-CN": "席位: {s}",
    },
    "settings.mail_until": {
      ja: "{d} まで",
      en: "until {d}",
      "zh-CN": "至 {d}",
    },
    "settings.mailbox_expired": {
      ja: "ログインの期限が切れています。mailbox の Claude が動きません",
      en: "The login has run out: the Email box's Claude does not run",
      "zh-CN": "登录已过期,Email 箱的 Claude 无法运行",
    },
    "settings.mailbox_logged_out": {
      ja: "ログインしていません。mailbox の Claude が動きません",
      en: "Not logged in: the Email box's Claude does not run",
      "zh-CN": "未登录,Email 箱的 Claude 无法运行",
    },
    "settings.mailbox_place": {
      ja: "mailbox",
      en: "Email box",
      "zh-CN": "Email 箱",
    },
    "settings.mailbox_relogin_hint": {
      ja: "mailbox の Claude(箱の中で動く仕組みも)は、このアカウント(あなた自身のログイン)で動きます。ログインし直すには「ログイン」を押し、開いたチャットの URL をブラウザで開いて、出たコードをチャットに貼ります",
      en: "The Email box's Claude (and what runs in the box) runs on this account (your own login). To log in again, press Log in, open the URL in the chat that opens, and paste the code it gives into the chat.",
      "zh-CN": "Email 箱的 Claude(以及箱中运行的机制)使用此账号(你自己的登录)运行。要重新登录,按「登录」,在打开的聊天中用浏览器打开 URL,把得到的代码粘贴到聊天中",
    },
    "settings.shared_account_windows": {
      ja: "この機械では AI座 の全員の Claude が同じ Windows のアカウントで動きます。この機械に入れる人は、あなたのログイン情報を読めます。",
      en: "On this machine everyone's Claude in AI-za runs as the same Windows account. Anyone who can get into this machine can read your login.",
      "zh-CN": "在这台机器上,AI座 所有人的 Claude 都以同一个 Windows 账户运行。能进入这台机器的人可以读取您的登录信息。",
    },
    "settings.shared_account_linux": {
      ja: "この機械では AI座 の全員の Claude が同じ Linux のアカウントで動きます。この機械に入れる人は、あなたのログイン情報を読めます。",
      en: "On this machine everyone's Claude in AI-za runs as the same Linux account. Anyone who can get into this machine can read your login.",
      "zh-CN": "在这台机器上,AI座 所有人的 Claude 都以同一个 Linux 账户运行。能进入这台机器的人可以读取您的登录信息。",
    },
    "settings.shared_account_desktop": {
      ja: "画面ありのチャット(-desktop)は、この機械の共用のアカウントにログイン情報を置きます。この機械に入れる人は、それを読めます。",
      en: "Desktop chats (-desktop) keep their login in this machine's shared account. Anyone who can get into this machine can read it.",
      "zh-CN": "桌面对话(-desktop)将登录信息保存在这台机器的共用账户中。能进入这台机器的人可以读取它。",
    },
    "settings.keys_on_host": {
      ja: "ログイン情報はホストに置いています",
      en: "The login is kept on the host",
      "zh-CN": "登录密钥保存在主机上",
    },
    "settings.keys_no_watch": {
      ja: "⚠ この機械の見張りが動いていません(どのプロセスがログイン情報を開いたか分かりません)",
      en: "⚠ The watch on this machine is not running (which process opens the login is not known)",
      "zh-CN": "⚠ 此机器上的监视未运行(无法得知哪个进程打开了密钥)",
    },
    "settings.keys_missed": {
      ja: "⚠ {time} に、この機械の見張りの記録に読めなかった部分がありました(その間にどのプロセスがログイン情報を開いたか分かりません)",
      en: "⚠ At {time} a part of this machine's watch records could not be read (which process opened the login in that time is not known)",
      "zh-CN": "⚠ {time},此机器的监视记录有一部分无法读取(无法得知其间哪个进程打开了密钥)",
    },
    "settings.keys_alert": {
      ja: "⚠ {time} に、あなたの Claude 以外のプロセス({img})がログイン情報に触れました。{rotated}",
      en: "⚠ At {time} a process other than your Claude ({img}) touched the login. {rotated}",
      "zh-CN": "⚠ {time},您的 Claude 以外的进程({img})接触了密钥。{rotated}",
    },
    "settings.keys_rotated": {
      ja: "ログイン情報を無効にしました(更新用のトークンを新しくしました)。",
      en: "The login was invalidated (its refresh token was replaced).",
      "zh-CN": "已使该密钥失效(已更换刷新令牌)。",
    },
    "settings.keys_product_told": {
      ja: "知らせだけの決まりの製品なので、ログイン情報は無効にしていません(置き場所はだれでも書けるので、その製品でない物の可能性があります)。",
      en: "It is a product that is only reported, so the login was not invalidated (anyone can write to its folder, so it may be something else).",
      "zh-CN": "该产品属于仅通知的产品,因此未使登录信息失效(其所在文件夹任何人都可写入,因此也可能是其他程序)。",
    },
    "settings.keys_notify_only": {
      ja: "この機械は期限つきで知らせだけの設定なので、ログイン情報は無効にしていません。",
      en: "This machine is set to notify only for a limited time, so the login was not invalidated.",
      "zh-CN": "此机器已设为限期内仅通知,因此未使登录信息失效。",
    },
    "settings.no_access": {
      ja: "権限なし",
      en: "No access",
      "zh-CN": "无权限",
    },
    "settings.root_on_host": {
      ja: "このホストの root",
      en: "root on this host",
      "zh-CN": "本主机的 root",
    },
    // share
    "share.archive_go_next": {
      ja: "アーカイブして次へ",
      en: "Archive and go to the next",
      "zh-CN": "归档并转到下一个",
    },
    "share.archive_short": {
      ja: "🗄 アーカイブ",
      en: "🗄 Archive",
      "zh-CN": "🗄 归档",
    },
    "share.could_not_share_err": {
      ja: "共有に失敗しました: {err}",
      en: "Could not share: {err}",
      "zh-CN": "共享失败:{err}",
    },
    "share.could_not_stop_sharing_err": {
      ja: "共有を解除できませんでした: {err}",
      en: "Could not stop sharing: {err}",
      "zh-CN": "取消共享失败:{err}",
    },
    "share.delete_chat_log_go_next": {
      ja: "会話ログを削除して次へ",
      en: "Delete the chat log and go to the next",
      "zh-CN": "删除聊天记录并转到下一个",
    },
    "share.delete_short": {
      ja: "🗑 削除",
      en: "🗑 Delete",
      "zh-CN": "🗑 删除",
    },
    "share.desk_short": {
      ja: "📮 窓口",
      en: "📮 Desk",
      "zh-CN": "📮 窗口",
    },
    "share.download_failed": {
      ja: "ダウンロードに失敗しました",
      en: "Download failed",
      "zh-CN": "下载失败",
    },
    "share.every_session_in_shared_including": {
      ja: "中のチャットとシェルすべて(下のフォルダ、あとから入れたものも)が共有されます。root のシェルは閲覧のみ。mailbox は名前を指定した相手にだけ届き、「全員」には届きません。閲覧のみ: 会話のログだけが見えます。",
      en: "Every chat or shell in it is shared (including folders under it and anything added later). Root shells are read-only; mailbox chats and shells reach only named people, never everyone. Read-only: only the conversation log can be seen.",
      "zh-CN": "其中所有对话/Shell都会被共享(包括子文件夹及之后放入的)。root 终端仅可查看；mailbox 只共享给指定的人，不共享给所有人。仅查看：只能看到聊天记录。",
    },
    "share.mailbox_sessions_can_shared_only": {
      ja: "mailbox は、名前を指定した相手にだけ共有できます。閲覧のみは会話のログだけ、共同作業(Claude・Codex)は送る・止めるまでできます(画面の無いチャットは文を送ることだけ)。Codex を抜けた後のシェルには相手は打ち込めません(相手はあなたのパスキーなしで入るためです。外へ送る許可のカードに答えられるのはあなただけです)。",
      en: "mailbox chats can be shared only with a named user. Read-only shows the conversation log; co-working (Claude, Codex) also lets them send and stop (in a chat with no screen, only send text); once Codex has exited they cannot type into the shell (without your passkey; only you can answer the cards that allow sending out).",
      "zh-CN": "mailbox 只能共享给指定的用户。只读只能看聊天记录,协作(Claude、Codex)还可以发送和停止(没有画面的对话只能发送文字);退出 Codex 后对方不能在 shell 中输入(对方无需你的通行密钥;只有你能回答允许对外发送的卡片)。",
    },
    "share.mail_chat_cowork_title": {
      ja: "Email のチャットを共同作業で共有",
      en: "Co-work an Email chat",
      "zh-CN": "以协作方式共享 Email 对话",
    },
    "share.mail_chat_cowork_ok": {
      ja: "わかったうえで共有する",
      en: "I understand, share it",
      "zh-CN": "我已了解，共享",
    },
    "share.mail_chat_cowork_warning": {
      ja: "⚠️ {user} さんが送る文で、あなたの Email の箱の AI が動きます。\n・{user} さんは、AI を通じてあなたのメールや箱のファイルの中身を読めることがあります。相手の番では箱を読む道具を止めますが、AI がすでに読んだ物は答えに出ることがあり、完全には防げません。\n・このチャットのこれまでの会話は、全部 {user} さんに見えます。ほかのチャットから依頼として届いた仕事の説明やノートも含みます。\n・{user} さんの文は会話に残ります。次にあなたが文を送った時に、AI が {user} さんの文にも従ってメールを読み、その中身を答えに書くことがあります。\n・メールなどを外へ送る操作には、あなたの許可のカードが要ります。{user} さんは答えられません。\n・カレンダーの編集やほかのチャットへの連絡など、許可のカードが出ない操作もあります。\n・{user} さんが文を送ると、その番が終わってあなたがこのチャットに次の文を送るまで、箱のほかのチャットの AI も箱の中身を読めません。\n信頼できる相手とだけ共有してください。",
      en: "⚠️ What {user} sends will drive the AI in your Email box.\n- Through the AI, {user} may be able to read your mail and the files in your box. Tools that read the box are stopped during their turn, but what the AI has already read can appear in its answers; this cannot be fully prevented.\n- {user} will see the whole conversation of this chat so far, including the descriptions and notes of work your other chats asked of it.\n- What {user} sends stays in the conversation. When you send your next message, the AI may also follow what {user} wrote, read your mail and put what it says in its answer.\n- Sending mail or anything else out needs your own permission card, which {user} cannot answer.\n- Some actions show no permission card, such as editing your calendar or messaging your other chats.\n- After {user} sends a message, the AI in your box's other chats cannot read the box either, until that turn ends and you send the next message in this chat.\nShare only with someone you trust.",
      "zh-CN": "⚠️ {user} 发送的文字会驱动你 Email 箱中的 AI。\n・{user} 可能通过 AI 读到你的邮件和箱内文件的内容。对方的回合中会停用读取箱内内容的工具,但 AI 已经读过的内容可能出现在回答里,无法完全防止。\n・此对话到目前为止的全部内容,{user} 都能看到,包括其他对话委托过来的工作的说明和笔记。\n・{user} 发送的文字会留在对话中。你下一次发送文字时,AI 可能也会按照 {user} 的文字去读你的邮件,并把内容写进回答。\n・对外发送邮件等操作需要你本人的许可卡片,{user} 不能回答。\n・编辑日历、联系其他对话等部分操作不会出现许可卡片。\n・{user} 发送文字后,在该回合结束并且你在此对话中发送下一条文字之前,箱内其他对话的 AI 也不能读取箱内内容。\n请只与信任的人共享。",
    },
    "share.mail_chat_screen_title": {
      ja: "共有中のチャットに画面を着ける",
      en: "Attach a screen to a shared chat",
      "zh-CN": "为共享中的对话接上屏幕",
    },
    "share.mail_chat_screen_ok": {
      ja: "わかったうえで画面を着ける",
      en: "I understand, attach it",
      "zh-CN": "我已了解，接上屏幕",
    },
    "share.names_sep": {
      ja: "、",
      en: ", ",
      "zh-CN": "、",
    },
    "share.mail_chat_screen_warning": {
      ja: "⚠️ このチャットは共同作業で共有中です: {users}\n画面を着けると、この人たちは文を送るだけでなく、次のこともできるようになります。\n・画面をそのまま見る\n・キーで操作する\n・チャットを止める\n・ファイルを添付する\n今まで見るだけだった人も、名前がここにあれば同じことができるようになります。\n共有している間は、画面を外せません。\nさせたくない時は、やめて、先に共有を外してください。",
      en: "⚠️ This chat is shared for co-working with: {users}\nWith a screen, they can do more than send text:\n- see the screen as it is\n- operate it with keys\n- stop the chat\n- attach files\nSomeone who could only read until now can do the same if their name is here.\nThe screen cannot be detached while the chat is shared.\nIf you do not want that, cancel and take the share off first.",
      "zh-CN": "⚠️ 此对话正以协作方式共享给: {users}\n接上屏幕后,这些人除了发送文字,还可以:\n・直接看到屏幕\n・用按键操作\n・停止对话\n・添加文件附件\n此前只能查看的人,如果名字在这里,也可以做同样的事。\n共享期间不能去掉屏幕。\n如果不希望这样,请取消,并先取消共享。",
    },
    "share.guest_turn_on": {
      ja: "📨 次のチャットが共有の相手の番のままなので、箱のどのチャットの AI も箱の中身を読めません。そのチャットであなたが文を送ると戻ります(止まっていれば再開してから):",
      en: "📨 These chats are still in a co-worker's turn, so no chat's AI can read the Email box. Send a message there yourself to end it (resume the chat first if it has ended):",
      "zh-CN": "📨 以下对话仍处于共享对方的回合,因此邮件箱内所有对话的 AI 都不能读取箱内内容。你在该对话中发送文字后即可恢复(若已停止,请先重新打开):",
    },
    "share.move_into_box": {
      ja: "📨 {box}へ移す",
      en: "📨 Move into {box}",
      "zh-CN": "📨 移到{box}",
    },
    "share.move_short": {
      ja: "📨 {box}へ",
      en: "📨 To {box}",
      "zh-CN": "📨 移到{box}",
    },
    "share.move_session_into_box_conversation": {
      ja: "このチャットを{box}へ移しますか？会話を{box}にコピーして{box}の ~/work/ の下のディレクトリで続け、ここは止めてアーカイブします。{box}からこちらへは戻せません。",
      en: "Move this chat into {box}? The conversation is copied there and goes on in a directory under {box}'s ~/work/; this one is stopped and archived. It cannot come back from {box}.",
      "zh-CN": "把此对话移到{box}吗？对话会复制到{box},在{box}的 ~/work/ 下的目录中继续;这里会停止并归档。之后不能从{box}移回。",
    },
    "share.not_shared_anyone_yet": {
      ja: "まだ誰とも共有していません",
      en: "Not shared with anyone yet",
      "zh-CN": "尚未与任何人共享",
    },
    "share.open_session": {
      ja: "このチャットを開く",
      en: "Open this chat",
      "zh-CN": "打开此对话",
    },
    "chat.ask_note_prefix": {
      ja: "注: ",
      en: "note: ",
      "zh-CN": "注:",
    },
    "chat.ask_none_picked": {
      ja: "(選択なし)",
      en: "(none selected)",
      "zh-CN": "(未选择)",
    },
    "chat.ask_answer_card_first": {
      ja: "カードの問いに答えてから送ってください",
      en: "Answer the card's questions, then send",
      "zh-CN": "请先回答卡片上的问题再发送",
    },
    "chat.ask_text_to_card": {
      ja: "文をカードの「その他」に入れました。残りの問いに答えて送ってください",
      en: "Your text went into the card's \"Other\". Answer the remaining questions and send",
      "zh-CN": "文字已放入卡片的“其他”。请回答其余问题后发送",
    },
    "share.read_only_they_see_only": {
      ja: "共同作業(標準): 相手もこのチャットに送る・画面を見る・止めることができます。全員への共同作業は devbox のチャットだけで、host・root・ssh のチャットは全員には閲覧のみ。閲覧のみ: 会話のログだけが見えます(talkto で送った・届いた文も含む。画面を見ること・送ること・止めることはできません)。全員 = このサーバーの AI座 の利用者すべて。共有した相手が頼めば、相手の Email の箱の AI もこのログを読みます(相手が許可したときだけ。読んだ記録が残ります)。",
      en: "Co-work (the default): they can also send to this chat, see its screen and stop it. Co-working with everyone is for devbox chats only; a host, root or ssh chat is read-only for everyone. Read-only: they see only the conversation log (talkto messages sent and received included; no screen, sending or stopping). Everyone = every AI-za user on this server. If they ask, their Email box's AI can read this log too (only when they allow it; the read is recorded).",
      "zh-CN": "协作(默认):对方也可以向此对话发送、查看画面和停止。与所有人协作仅限 devbox 的对话;host、root、ssh 的对话对所有人只读。只读:对方只能看到聊天记录(包括用 talkto 发出和收到的文字;不能看画面、发送或停止)。所有人 = 本服务器上 AI座 的全部用户。共享对象请求时,对方 Email 箱的 AI 也会读取此记录(仅在对方允许时;读取会被记录)。",
    },
    "share.rename_short": {
      ja: "🏷️ 名前",
      en: "🏷️ Rename",
      "zh-CN": "🏷️ 改名",
    },
    "share.save_conversation_log": {
      ja: "💾 会話ログを保存",
      en: "💾 Save the conversation log",
      "zh-CN": "💾 保存对话记录",
    },
    "share.open_short": {
      ja: "👥 共有…",
      en: "👥 Share…",
      "zh-CN": "👥 共享…",
    },
    "share.save_short": {
      ja: "💾 保存",
      en: "💾 Save",
      "zh-CN": "💾 保存",
    },
    "share.send_desk_bug_request": {
      ja: "📮 窓口に送る(不具合・要望)",
      en: "📮 Send to the desk (bug / request)",
      "zh-CN": "📮 提交给窗口(故障・需求)",
    },
    "share.note_short": {
      ja: "一緒に作業する・見せる",
      en: "work on it together, or show it to others",
      "zh-CN": "一起工作，或给别人看",
    },
    "share.note_mail_short": {
      ja: "名前を指定した人とだけ",
      en: "only with a person named",
      "zh-CN": "只与指定的人",
    },
    "share.warn_short": {
      ja: "⚠️ 一緒に作業する人は、あなたの権限で動かせます",
      en: "⚠️ Co-workers act with your rights",
      "zh-CN": "⚠️ 协作者以你的权限执行",
    },
    "share.tree_tip": {
      ja: "全員: AI座 の全員がこの木を見られます。名前を指定した人: 編集もできます(下の枝も同じ)。",
      en: "Everyone: everyone in AI座 can see this tree. A person named: can edit it too (and the branches below).",
      "zh-CN": "所有人：AI座 的所有人都能查看这棵树。指定的人：也可以编辑（下面的分支也一样）。",
    },
    "share.folder_note": {
      ja: "中のチャットとシェル全部(後から入る物も)",
      en: "every chat or shell in it, now and later",
      "zh-CN": "其中所有对话/Shell（包括以后加入的）",
    },
    "share.tree_note": {
      ja: "全員は見るだけ・名前の人は編集も",
      en: "everyone sees it, a person named edits too",
      "zh-CN": "所有人可看，指定的人也可编辑",
    },
    "share.can_edit": {
      ja: "編集もできる",
      en: "can edit too",
      "zh-CN": "也可编辑",
    },
    "share.section_caption": {
      ja: "共有",
      en: "Sharing",
      "zh-CN": "共享",
    },
    "share.ties_people": {
      ja: "接続 {n}",
      en: "Connections {n}",
      "zh-CN": "连接 {n}",
    },
    "share.ties_none_yet": {
      ja: "まだいません(下のボタンで足せます)",
      en: "No one yet (add one with the buttons below)",
      "zh-CN": "还没有(可用下方按钮添加)",
    },
    "share.tie_peer": {
      ja: "🔗 連携",
      en: "🔗 Link",
      "zh-CN": "🔗 联动",
    },
    "share.tie_helper": {
      ja: "🐝 協力",
      en: "🐝 Helper",
      "zh-CN": "🐝 协助",
    },
    "share.tie_lead": {
      ja: "🧭 担当",
      en: "🧭 Lead",
      "zh-CN": "🧭 负责",
    },
    "share.tie_cohelper": {
      ja: "🐝 同じ担当の協力",
      en: "🐝 Helper of the same lead",
      "zh-CN": "🐝 同一负责的协助",
    },
    "share.tie_child": {
      ja: "⤵ 子",
      en: "⤵ Child",
      "zh-CN": "⤵ 子",
    },
    "share.tie_parent": {
      ja: "⤴ 親",
      en: "⤴ Parent",
      "zh-CN": "⤴ 父",
    },
    "share.add_tie": {
      ja: "接続",
      en: "Connect",
      "zh-CN": "连接",
    },
    "share.add_tie_tip": {
      ja: "＋ 接続: 📋 一覧から相手を選ぶ(選んだ後に 🔗 連携か 🐝 協力かを聞きます)か、🐝 協力チャットを作ります",
      en: "+ Connect: 📋 pick a chat in the list (then it asks 🔗 link or 🐝 helper), or make a 🐝 helper chat",
      "zh-CN": "+ 连接:📋 从列表中选择对话(选后询问 🔗 联动或 🐝 协助),或新建 🐝 协助对话",
    },
    "share.add_tie_who": {
      ja: "相手のチャット",
      en: "The chat",
      "zh-CN": "对象对话",
    },
    "share.add_tie_text": {
      ja: "相手のチャットを一覧から選ぶか、新しく協力チャットを作ります。",
      en: "Pick the other chat in the list, or make a new helper chat.",
      "zh-CN": "从列表中选择对象对话,或新建协助对话。",
    },
    "share.add_tie_how": {
      ja: "「{s}」とどうつなぐ?",
      en: "How to connect to “{s}”?",
      "zh-CN": "如何与「{s}」连接?",
    },
    "share.add_tie_connect": {
      ja: "つなぐ",
      en: "Connect",
      "zh-CN": "连接",
    },
    "share.add_tie_helper": {
      ja: "🐝 協力にする(こちらが担当)",
      en: "🐝 Make it a helper (this one leads)",
      "zh-CN": "🐝 设为协助(这边负责)",
    },
    "share.add_tie_until": {
      ja: "期限(🔗 連携のとき)",
      en: "Time limit (🔗 link only)",
      "zh-CN": "期限(仅 🔗 联动)",
    },
    "share.add_tie_ok": {
      ja: "つなぐ",
      en: "Connect",
      "zh-CN": "连接",
    },
    "share.add_tie_from_list": {
      ja: "一覧から選ぶ",
      en: "Pick in the list",
      "zh-CN": "从列表中选择",
    },
    "share.home_tie_tip": {
      ja: "このチャットと連携する相手を選びます。自分の devbox・ホスト・root のチャットだけです",
      en: "Pick a chat to connect to this one. Only your own devbox, host and root chats",
      "zh-CN": "选择要与此对话连接的对象。仅限您自己的 devbox、主机和 root 对话",
    },
    "share.home_tie_screen": {
      ja: "画面なしのチャットだけが連携できます",
      en: "Only a chat without a screen can be connected",
      "zh-CN": "仅无画面的对话可以连接",
    },
    "share.home_tie_when": {
      ja: "root へは解錠中だけ",
      en: "to root only while unlocked",
      "zh-CN": "仅在解锁期间可发往 root",
    },
    "share.home_tie_confirm": {
      ja: "自宅の PC のチャット「{home}」と、「{s}」の連携を許可しますか?\n\n許可すると、解錠していない間も、AI どうしの文が確認なしで両方向に届きます。自宅の PC の AI が「{s}」に文を送るとき、許可のカードは出ません。確認ありのモードでも、自宅の PC の AI が聞かずに読める物(作業フォルダの中など)は、文に入って「{s}」に届くことがあります。\n「{s}」の AI が悪い指示の入った文章を読むと、その指示が自宅の PC まで届くおそれがあります。\n連携は、自宅の PC のチャットのモードによらず続きます。モードが自動などの確認なしのとき(後で替えたときも)は、「{s}」の AI の文で、解錠していない間も、自宅の PC であなたが触れる物を聞かずに読み書きすることがあります。\n届いた文は「{s}」に残り、あとでそのチャットを共有すると見えます。\n{more}\n許可や質問のカードには、解錠したあなただけが答えられます。\n連携はいつでも切れます。どちらかのチャットを止めるかアーカイブすると、許可も消えます。",
      en: "Allow “{home}”, a chat on your home PC, and “{s}” to talk?\n\nThe AIs' messages then go both ways without asking you, even while you are not unlocked. No permission card is shown when the AI on your home PC writes to “{s}”. Even in a mode that asks, what the AI on your home PC can read without asking (such as files in its working folder) can end up in a message and reach “{s}”.\nIf the AI in “{s}” reads text with harmful instructions in it, those instructions could reach your home PC.\nThe connection goes on whatever mode the home PC chat is in. In a mode that does not ask, such as Auto (also if you switch to it later), messages from the AI in “{s}” can make it read and write anything you can access on your home PC without asking, even while you are not unlocked.\nMessages that arrive stay in “{s}”, and can be seen if you share that chat later.\n{more}\nOnly you, once unlocked, can answer permission and question cards.\nYou can disconnect at any time. Stopping or archiving either chat also ends the permission.",
      "zh-CN": "允许家用电脑上的对话“{home}”与“{s}”相互通信吗?\n\n允许后，即使未解锁，AI 之间的消息也会双向送达，不再逐条确认。家用电脑上的 AI 向“{s}”发送消息时，不会显示许可卡片。即使在需要确认的模式下，家用电脑上的 AI 无需询问即可读取的内容(如工作文件夹中的文件)也可能写入消息并送达“{s}”。\n如果“{s}”的 AI 读到含有恶意指示的内容，这些指示可能会传到您的家用电脑。\n无论家用电脑上的对话处于何种模式，连接都会继续。在 Auto 等无需确认的模式下(包括之后切换时)，即使未解锁，它也可能根据“{s}”的 AI 的消息，不经询问地读写您在家用电脑上可访问的内容。\n送达的消息会留在“{s}”中，之后共享该对话时可以看到。\n{more}\n只有解锁后的您本人才能回答许可和提问卡片。\n可随时断开。停止或归档任一对话后，许可也会失效。",
    },
    "share.home_tie_dev": {
      ja: "devbox を選ぶと、同じ devbox のほかのチャットやプログラムも、この連携で文を送れ、届いた文を読めます。",
      en: "With a devbox chat, other chats and programs in the same devbox can also send messages over this connection and read the ones that arrive.",
      "zh-CN": "选择 devbox 后，同一 devbox 中的其他对话和程序也能通过此连接发送消息，并读取送达的消息。",
    },
    "share.home_tie_root": {
      ja: "root のチャットへは、root で解錠している間だけ届きます。",
      en: "Messages reach a root chat only while you are unlocked for root.",
      "zh-CN": "仅在您以 root 解锁期间，消息才会送达 root 对话。",
    },
    "share.home_tie_allow": {
      ja: "許可する",
      en: "Allow",
      "zh-CN": "允许",
    },
    "share.add_tie_pick": {
      ja: "「{s}」とつなぐチャットをタップ",
      en: "Tap the chat to connect to “{s}”",
      "zh-CN": "点选要与「{s}」连接的对话",
    },
    "share.add_tie_done": {
      ja: "「{s}」とつなぎました",
      en: "Connected to “{s}”",
      "zh-CN": "已与「{s}」连接",
    },
    "share.add_tie_no_one": {
      ja: "つなげるチャットがありません",
      en: "No chat to connect",
      "zh-CN": "没有可连接的对话",
    },
    "share.why_itself": {
      ja: "つなぐ元のチャットです",
      en: "This is the chat you are connecting from",
      "zh-CN": "这是发起连接的对话",
    },
    "share.why_tied": {
      ja: "すでにつながっています({role})",
      en: "Already connected ({role})",
      "zh-CN": "已连接({role})",
    },
    "share.why_archived": {
      ja: "アーカイブ中です。戻してから選んでください",
      en: "It is archived. Restore it first",
      "zh-CN": "已归档。请先恢复再选择",
    },
    "share.why_home_taken": {
      ja: "自宅の PC との連携がもうあります。1つのチャットの相手は1つまでです",
      en: "Already has a home PC connection. Each chat can have only one",
      "zh-CN": "已有与家用电脑的连接。每个对话只能有一个连接对象",
    },
    "share.why_home_stopped": {
      ja: "自宅の PC のチャットが止まっています。再開してから選んでください",
      en: "The home PC chat is stopped. Resume it first",
      "zh-CN": "家用电脑上的对话已停止。请先恢复运行再选择",
    },
    "share.why_not_mine": {
      ja: "ほかの人のチャット同士はつなげません。自分のチャットを選んでください",
      en: "Pick a chat of your own",
      "zh-CN": "他人的对话之间无法连接。请选择自己的对话",
    },
    "share.why_devbox_only": {
      ja: "ほかの人のチャットとつなげるのは、自分の devbox のチャットだけです",
      en: "Only your devbox chats can be connected to another person's chat",
      "zh-CN": "只有自己的 devbox 对话才能与他人的对话连接",
    },
    "share.why_others": {
      ja: "ほかの人のチャットは、共同作業できる物を、自分の devbox のチャットからだけつなげます",
      en: "Another person's chat can be connected only if you co-work in it, and only from your devbox chat",
      "zh-CN": "他人的对话须可协作,且只能从自己的 devbox 对话连接",
    },
    "share.why_unnamed": {
      ja: "先に「AIに聞く」の会話に名前を付けてください",
      en: "Name the Ask AI conversation first",
      "zh-CN": "请先为「问 AI」对话命名",
    },
    "share.why_home_peer": {
      ja: "つなげるのは、自分の devbox・ホスト・root の動いているチャットだけです",
      en: "Only your own running devbox, host and root chats can be connected",
      "zh-CN": "只能连接自己正在运行的 devbox、主机和 root 对话",
    },
    "share.tie_pen": {
      ja: "このつながりの操作",
      en: "This tie's actions",
      "zh-CN": "此关联的操作",
    },
    "share.tie_remove": {
      ja: "外す",
      en: "Remove",
      "zh-CN": "移除",
    },
    "share.tie_remove_confirm": {
      ja: "「{s}」とのつながりを外しますか?",
      en: "Remove the tie with “{s}”?",
      "zh-CN": "要移除与“{s}”的关联吗?",
    },
    "share.tie_extend": {
      ja: "期限を延ばす",
      en: "Extend the time limit",
      "zh-CN": "延长期限",
    },
    "share.ties_others": {
      ja: "{owner} のチャット",
      en: "{owner}'s chat",
      "zh-CN": "{owner} 的对话",
    },
    // tips-begin: ⓘ 説明を見る (tips.js): what it is, what a press does, when
    "tips.about": {
      ja: "AI座 の印。押すと、AI座 が何をする所かの短い説明が開きます。",
      en: "The AI座 mark. Press for a short explanation of what AI座 is.",
      "zh-CN": "AI座 的标志。点按会打开关于 AI座 是什么的简短说明。",
    },
    "tips.archive": {
      ja: "🗄 アーカイブ: 一覧から下のアーカイブへしまいます。動いていれば動いたまま。取り消す・Ctrl+Z・⤴️ で戻せます。",
      en: "🗄 Archive: moves it from the list into the archive below; a running one keeps running. Undo, Ctrl+Z or ⤴️ brings it back.",
      "zh-CN": "🗄 归档:从列表移到下方的归档;正在运行的会继续运行。可用撤销、Ctrl+Z 或 ⤴️ 恢复。",
    },
    "tips.archive_toggle": {
      ja: "▶ 🗄 アーカイブ: 押すと開く(▼)・閉じる(▶)。しまったチャット・シェルとフォルダの一覧です。括弧の数はしまった数。開くだけならアーカイブのまま見られます。",
      en: "Open or close the archive: the chats, shells and folders put away. The number is how many. Opening one only to look keeps it archived.",
      "zh-CN": "打开或关闭归档:已收起的对话/Shell和文件夹。括号中是数量。只打开查看时仍保持归档。",
    },
    "tips.archived_folder_more": {
      ja: "メニュー ☰: アーカイブしたこのフォルダの操作(中のものとまとめて戻す)のメニューを開きます。",
      en: "The menu ☰ opens this archived folder's menu: restore it with what is in it.",
      "zh-CN": "菜单 ☰:打开此已归档文件夹的操作菜单:连同其中内容一起恢复。",
    },
    "tips.archived_more": {
      ja: "メニュー ☰: アーカイブしたこのチャットの操作(アーカイブから戻す・戻してつなぐ・削除など)のメニューを開きます。",
      en: "The menu ☰ opens this archived chat's menu: restore from the archive, restore and link, delete ...",
      "zh-CN": "菜单 ☰:打开此已归档对话的操作菜单:从归档恢复、恢复并连接、删除等。",
    },
    "tips.arrange": {
      ja: "↕ 並べ替え: 押すと ⠿ が出て、チャット・シェル・フォルダ・枝をドラッグで動かせます。長押しでいくつか選んでまとめて動かせます。もう一度押すか「終わる」で終わります。",
      en: "↕ Arrange: shows ⠿ so chats and shells, folders and branches can be dragged; a long press picks several to move together. Press again or “Done” to end.",
      "zh-CN": "↕ 排序:显示 ⠿,可以拖动对话/Shell、文件夹和分支;长按可选中多个一起移动。再点一次或点“结束”即结束。",
    },
    "tips.arrange_done": {
      ja: "並べ替えを終わる: ⠿ と選んだ印を消して、ふだんの一覧に戻ります。",
      en: "End arranging: hides ⠿ and the picks, back to the usual list.",
      "zh-CN": "结束排序:隐藏 ⠿ 和选择标记,回到平常的列表。",
    },
    "tips.b_board": {
      ja: "📋 黒板: 座の Windows マシンを、だれがどのチャットで使っているか(自動で書かれる)。",
      en: "📋 Blackboard: who uses which of the lab's Windows machines, with which chat (written automatically).",
      "zh-CN": "📋 黑板:谁在用哪个对话使用座里的哪台 Windows 机器(自动记录)。",
    },
    "tips.b_entry_state": {
      ja: "この使い方の今: 使用中・30分動きなし・眠っている・終わった(理由と時刻)。",
      en: "This use now: in use, idle for 30 minutes, asleep, or ended (why and when).",
      "zh-CN": "此次使用的当前状态:使用中、30 分钟无活动、休眠、已结束(原因和时间)。",
    },
    "tips.b_machine": {
      ja: "このマシンの名前。押すと、このマシンで動いているチャットとシェルを見ます。",
      en: "This machine's name. Press to see the chats and shells running on it.",
      "zh-CN": "此机器的名称。点按查看在其上运行的对话/Shell。",
    },
    "tips.b_note": {
      ja: "📝 すること: 黒板の自分の行に、何をしているかを書き添えます。",
      en: "📝 What you do: adds what you are doing to your line on the board.",
      "zh-CN": "📝 要做的事:在黑板上自己的行中补充正在做什么。",
    },
    "tips.b_open": {
      ja: "このマシンを使っているあなたのチャットです。押すとそのチャットを開きます。",
      en: "Your chat using this machine. Press to open it.",
      "zh-CN": "正在使用此机器的你的对话。点按打开其聊天。",
    },
    "tips.b_pick": {
      ja: "マシンの名前。押すと、そのマシンのチャットだけを、探すの「状態」に出します。",
      en: "A machine's name. Press to see only its chats, in Search's State.",
      "zh-CN": "机器的名称。点按后,在搜索的“状态”中只显示这台机器的对话。",
    },
    "tips.b_reload": {
      ja: "⟳ 読み直す: 黒板を最新にします。",
      en: "⟳ Reload: brings the blackboard up to date.",
      "zh-CN": "⟳ 重新加载:把黑板更新到最新。",
    },
    "tips.b_remove": {
      ja: "外す: 手で書いた行を黒板から外します。",
      en: "Remove: takes the line you wrote by hand off the board.",
      "zh-CN": "移除:从黑板上移除手写的行。",
    },
    "tips.b_state": {
      ja: "このマシンの今: 空き・使用中・眠っている(開くと起きる)・つながらない。",
      en: "This machine now: free, in use, asleep (opening a chat wakes it), or unreachable.",
      "zh-CN": "此机器当前状态:空闲、使用中、休眠(打开聊天即唤醒)、无法连接。",
    },
    "tips.b_use": {
      ja: "＋ 使う: このマシンを使っていることを黒板に手で書きます(何をするかを聞きます)。済んだら「外す」。",
      en: "＋ Use: writes on the board, by hand, that you are using this machine (asks what for). “Remove” when done.",
      "zh-CN": "＋ 使用:在黑板上手写你正在使用此机器(会询问用途)。用完后点“移除”。",
    },
    "tips.badge_check": {
      ja: "あなたの番(要確認): AI ができた物を見てほしいと言っています。開いて見て、「確認した」か返事を送ると AI の番に戻ります。",
      en: "Your turn (check): the AI asks you to look at what it made. Open it, then press “checked” or reply to give the turn back to the AI.",
      "zh-CN": "轮到你(待确认):AI 请你看看它做好的东西。打开查看后,点“已确认”或回复,就轮回 AI。",
    },
    "tips.badge_decide": {
      ja: "あなたの番(要判断): AI が止まって、あなたが決めるのを待っています。開いて答えを送ると AI の番に戻ります。",
      en: "Your turn (decide): the AI has stopped and is waiting for you to decide. Open it and send your answer to give the turn back to the AI.",
      "zh-CN": "轮到你(待决定):AI 已停下,等你做决定。打开后发送回答,就轮回 AI。",
    },
    "tips.badge_done": {
      ja: "済み: AI が頼まれた仕事が終わったと言いました。開いて見ると、この印は消えます。",
      en: "Done: the AI says the work asked of it is finished. Opening the chat clears this mark.",
      "zh-CN": "已完成:AI 表示交代的工作已完成。打开聊天后此标记会消失。",
    },
    "tips.badge_hand": {
      ja: "あなたの番(要手伝い): 作業が止まっていて、人の手(ログイン・物の操作・権限など)が要ります。開いて何が要るかを見てください。",
      en: "Your turn (help): the work is stuck and needs a person's hand (a login, something physical, a permission ...). Open it to see what is needed.",
      "zh-CN": "轮到你(需协助):工作卡住了,需要人来帮忙(登录、实物操作、权限等)。打开看看需要什么。",
    },
    "tips.badge_in_folder": {
      ja: "このフォルダの中の、あなたの番のチャットの数です。フォルダを開くと、どれかが見えます。",
      en: "How many chats in this folder it is your turn for. Open the folder to see which.",
      "zh-CN": "此文件夹中轮到你的对话数。打开文件夹即可看到是哪些。",
    },
    "tips.badge_snooze": {
      ja: "寝かせ: AI が日付まで何か(人・外の返事)を待っています。その日になると AI座 がチャットを起こします。",
      en: "Snoozed: the AI is waiting for something (a person, an outside reply) until the date. On that day AI座 wakes the chat.",
      "zh-CN": "搁置:AI 在等待某件事(某人或外部的回复)直到该日期。到那天 AI座 会唤醒此对话。",
    },
    "tips.badge_snooze_due": {
      ja: "寝かせの期限が来ました: AI座 がチャットを起こすところです。起きなければ開いて様子を見てください。",
      en: "The snooze is due: AI座 is waking the chat. If it does not wake, open it and see.",
      "zh-CN": "搁置的期限已到:AI座 正在唤醒此对话。如果没有醒来,请打开看看。",
    },
    "tips.ball_ai": {
      ja: "🤖 AI の番: 担当のチャットの AI が作業中です。押すとそのチャットを開きます。",
      en: "🤖 The AI's turn: the leading chat's AI is working on it. Press to open that chat.",
      "zh-CN": "🤖 轮到 AI:负责对话的 AI 正在工作。点按打开该对话。",
    },
    "tips.ball_done": {
      ja: "✓ 済み: この枝の仕事は終わりました。メニュー ☰ の ↺ で開き直せます。",
      en: "✓ Done: this branch's work is finished. ↺ in the menu ☰ reopens it.",
      "zh-CN": "✓ 已完成:此分支的工作已结束。可用菜单 ☰ 中的 ↺ 重新打开。",
    },
    "tips.ball_entry": {
      ja: "このチャットの番の知らせ: 名前・AI が言ったこと・時刻。押すとチャットを開きます。右のボタンで番を動かせます。",
      en: "This chat's turn: its name, what the AI said, and when. Press to open the chat; the buttons on the right move the turn.",
      "zh-CN": "此对话的轮次通知:名称、AI 所说的话和时间。点按打开聊天;右侧按钮可推进轮次。",
    },
    "tips.ball_ext": {
      ja: "✉ 外の返事待ち: メールなど、外からの返事を待っています。来れば番が動きます。",
      en: "✉ Waiting for an outside reply (an email ...). When it comes, the turn moves on.",
      "zh-CN": "✉ 等待外部回复(邮件等)。回复到达后轮次会继续。",
    },
    "tips.ball_group_toggle": {
      ja: "押すとこの番の項目を開く(▼)・閉じる(▶)。括弧の数字は項目数です。",
      en: "Press to expand (▼) or collapse (▶) this group. The number in parentheses is the item count.",
      "zh-CN": "点按展开(▼)或收起(▶)这一组。括号中的数字是条目数。",
    },
    "tips.ball_handoff_close": {
      ja: "✓ 閉じる: 済んだ引き継ぎの知らせを消します。",
      en: "✓ Close: clears the notice of a finished handoff.",
      "zh-CN": "✓ 关闭:清除已完成交接的通知。",
    },
    "tips.ball_other": {
      ja: "この枝の番(誰が動く番か)です。押すと担当のチャットを開きます。",
      en: "This branch's turn (whose move it is). Press to open the chat that leads it.",
      "zh-CN": "此分支的轮次(轮到谁行动)。点按打开负责的对话。",
    },
    "tips.ball_person": {
      ja: "🙋 あなたの番(か名前の人の番): 人が見る・決める・手伝うのを待っています。押すと担当のチャットを開きます。",
      en: "🙋 Your turn (or the named person's): waiting for a person to check, decide or help. Press to open the chat that leads it.",
      "zh-CN": "🙋 轮到你(或所写的人):在等人确认、决定或协助。点按打开负责的对话。",
    },
    "tips.ball_sleep": {
      ja: "💤 寝かせ: 日付まで何か(人・外の返事)を待っています。その日に AI座 が担当のチャットを起こします。",
      en: "💤 Snoozed: waiting for something (a person, an outside reply) until the date; that day AI座 wakes the leading chat.",
      "zh-CN": "💤 搁置:在等待某事(某人或外部回复)直到该日期;到那天 AI座 会唤醒负责的对话。",
    },
    "tips.c_agent_back": {
      ja: "← 一覧: サブエージェントの一覧に戻ります。",
      en: "← List: back to the list of subagents.",
      "zh-CN": "← 列表:回到子代理列表。",
    },
    "tips.c_agent_row": {
      ja: "サブエージェントの1つ(種類と、頼んだこと)。押すと、そのやりとりを開きます。",
      en: "One subagent (its kind and what it was asked). Press to open its exchange.",
      "zh-CN": "一个子代理(类型和所委托的事)。点按打开其交互。",
    },
    "tips.c_agents": {
      ja: "🤖 サブエージェント: このチャットの Claude が動かしている手伝いの AI(サブエージェント)の一覧を開きます。",
      en: "🤖 Subagents: lists the helper AIs (subagents) this chat's Claude runs.",
      "zh-CN": "🤖 子代理:列出此对话的 Claude 运行的辅助 AI(子代理)。",
    },
    "tips.c_agents_empty": {
      ja: "サブエージェントの一覧の知らせです(読み込み中か、まだ無い)。",
      en: "A note on the subagents' list (loading, or none yet).",
      "zh-CN": "子代理列表的提示(正在加载或尚无)。",
    },
    "tips.c_as_file": {
      ja: "📄 長い入力だったので、AI には先頭とファイルにして渡しました(会話には全文が残ります)。",
      en: "📄 A long input: the AI got its beginning and the rest as a file (the chat keeps the whole text).",
      "zh-CN": "📄 输入较长:AI 收到了开头部分和文件形式的全文(聊天中保留全文)。",
    },
    "tips.c_ask_all": {
      ja: "📄 全部を見る: 外へ出す前の中身を、全部のページで見ます。",
      en: "📄 See everything: shows all of what is about to go out, on a page of its own.",
      "zh-CN": "📄 查看全部:在单独页面中查看要发出的全部内容。",
    },
    "tips.c_ask_allow": {
      ja: "許可: AI がこの操作をするのを一度だけ許します。",
      en: "Allow: lets the AI do this once.",
      "zh-CN": "允许:允许 AI 执行此操作一次。",
    },
    "tips.c_ask_deny": {
      ja: "許可しない: この操作を断ります。横の欄に理由を書けば AI に伝わります。",
      en: "Deny: refuses this. A reason written in the field beside it is passed to the AI.",
      "zh-CN": "拒绝:拒绝此操作。在旁边栏中写的理由会传达给 AI。",
    },
    "tips.c_ask_dismiss": {
      ja: "答えずにチャットで書く: このカードを閉じて、ふつうに入力欄から書きます。",
      en: "Dismiss and write in the chat: closes this card so you can write from the input as usual.",
      "zh-CN": "不回答,在聊天中写:关闭此卡片,照常从输入栏书写。",
    },
    "tips.c_ask_opt": {
      ja: "AI の問いへの答えの1つ。押すと選ぶ(いくつも選べる問いでは、もう一度で外す)。",
      en: "One answer to the AI's question. Press to choose it (where several can be chosen, again to drop it).",
      "zh-CN": "AI 问题的一个答案。点按选择(可多选的问题再点一次取消)。",
    },
    "tips.c_ask_other": {
      ja: "選択肢に無い答えを書く欄です。Enter で送ります。",
      en: "Write an answer that is not among the choices. Enter sends it.",
      "zh-CN": "填写选项中没有的答案。按 Enter 发送。",
    },
    "tips.c_ask_resend": {
      ja: "送り直す: 届かなかった答えをもう一度送ります。",
      en: "Resend: sends the answer that did not arrive again.",
      "zh-CN": "重新发送:再次发送未送达的答案。",
    },
    "tips.c_ask_send": {
      ja: "送る: 選んだ答え(と書き足したこと)を AI に送ります。",
      en: "Send: sends your chosen answers (and what you wrote) to the AI.",
      "zh-CN": "发送:把选择的答案(及补充内容)发送给 AI。",
    },
    "tips.c_ask_session": {
      ja: "このチャット中は許可: このチャットの間、同じ操作をいちいち聞かずに許します。",
      en: "Allow for this chat: allows the same thing without asking again while this chat lasts.",
      "zh-CN": "本对话中允许:在本对话期间允许同样的操作,不再逐一询问。",
    },
    "tips.c_ask_term": {
      ja: "端末で答える: 🖥️ 画面を開いて、端末の画面で直接答えます。",
      en: "Answer on the terminal: open 🖥️ Screen and answer on the terminal itself.",
      "zh-CN": "在终端回答:打开 🖥️ 画面,直接在终端画面中回答。",
    },
    "tips.c_ask_why": {
      ja: "断る理由(書かなくてもよい)。書くと AI に伝わります。",
      en: "Why you refuse (optional). What you write is passed to the AI.",
      "zh-CN": "拒绝的理由(可不填)。填写后会传达给 AI。",
    },
    "tips.c_attachment": {
      ja: "AI が渡したファイル・フォルダ。押すと新しいタブで開きます。",
      en: "A file or folder the AI handed over. Press to open it in a new tab.",
      "zh-CN": "AI 提供的文件或文件夹。点按在新标签页中打开。",
    },
    "tips.c_audio": {
      ja: "読み上げ・音声モード: AI の返事の読み上げと、声で話す音声モードを入り切りするメニューを開きます。読み上げ中は青、音声モード中は赤。",
      en: "Read aloud and voice mode: opens a menu to turn reading the AI's replies aloud, and voice mode, on and off. Blue while reading aloud, red in voice mode.",
      "zh-CN": "朗读与语音模式:打开菜单,开关朗读 AI 回复和语音模式。朗读时为蓝色,语音模式时为红色。",
    },
    "tips.c_back": {
      ja: "← 一覧へ: チャットを閉じて一覧に戻ります(閉じても止まりません)。右へ払っても戻れます。",
      en: "← To the list: closes the chat and goes back to the list (the chat keeps running). Swiping right does the same.",
      "zh-CN": "← 返回列表:关闭聊天回到列表(对话不会停止)。向右滑动也可返回。",
    },
    "tips.c_copy": {
      ja: "⧉ コピー: このコードの欄の中身をクリップボードにコピーします。",
      en: "⧉ Copy: copies this code block to the clipboard.",
      "zh-CN": "⧉ 复制:把此代码块复制到剪贴板。",
    },
    "tips.c_dot_alive": {
      ja: "緑の点: このチャットは動いています。押すと、確かめてから止めます(Claude は会話を残して止まり、後で再開できます)。",
      en: "Green dot: this chat is running. Press to stop it after a confirmation (Claude stops with its conversation saved, to be resumed later).",
      "zh-CN": "绿点:此对话正在运行。点按后确认即可停止(Claude 会保存对话后停止,之后可以恢复)。",
    },
    "tips.c_drive": {
      ja: "運転中: 画面を見ずに使うときの音声モード(読み上げを短く、操作を声だけで)。",
      en: "Driving: voice mode for use without looking at the screen (shorter reading, voice-only control).",
      "zh-CN": "驾驶中:不看屏幕使用时的语音模式(朗读更简短,仅用声音操作)。",
    },
    "tips.c_filter": {
      ja: "巡回するチャットを選びます: 全部・動いているもの・あなたの番など。前・次はこの中を回ります。",
      en: "Which chats to patrol: all, running ones, your turn ... Previous and Next go through these.",
      "zh-CN": "选择要巡览的对话:全部、正在运行的、轮到你的等。上一个/下一个在其中切换。",
    },
    "tips.c_folder": {
      ja: "このチャットが一覧のどのフォルダにあるかです。",
      en: "Which folder of the list this chat is in.",
      "zh-CN": "此对话在列表中的哪个文件夹。",
    },
    "tips.c_fork_link": {
      ja: "⎇ 分岐: 同じ会話から作ったチャット(または元のチャット)です。押すとそこへ移ります。",
      en: "⎇ Fork: a chat made from the same conversation (or the original). Press to go there.",
      "zh-CN": "⎇ 分支:从同一对话创建的对话(或原对话)。点按前往。",
    },
    "tips.c_history_top": {
      ja: "これより前の発言は、上へスクロールすると読み込みます。",
      en: "Earlier messages load when you scroll up.",
      "zh-CN": "向上滚动即可加载更早的发言。",
    },
    "tips.c_image": {
      ja: "AI が渡した画像です。押すと新しいタブで大きく開きます。",
      en: "An image the AI handed over. Press to open it full size in a new tab.",
      "zh-CN": "AI 提供的图片。点按在新标签页中以原尺寸打开。",
    },
    "tips.c_label": {
      ja: "チャットの名前。押すと、下の巡回の帯(前・次のチャットへ移る)を出す・しまう。",
      en: "The chat's name. Press to show or hide the patrol bar below (moving to the previous or next chat).",
      "zh-CN": "对话名称。点按显示或隐藏下方的巡览栏(切换到上一个或下一个对话)。",
    },
    "tips.c_live": {
      ja: "● 今の画面に戻る: 前の画面を見ているとき、最新の画面に戻ります。",
      en: "● Back to now: while you look at an earlier screen, returns to the latest one.",
      "zh-CN": "● 回到当前:查看之前的画面时,回到最新画面。",
    },
    "tips.c_new": {
      ja: "↓ 新着: 上を読んでいる間に新しい発言が来ました。押すと下の新しい発言へ移ります。",
      en: "↓ New: new messages came while you were reading above. Press to jump down to them.",
      "zh-CN": "↓ 新消息:你在阅读上方内容时有新发言。点按跳到下方的新发言。",
    },
    "tips.c_next": {
      ja: "次 ›: 一覧で次のチャットへ移ります(右の選び方で絞ったものの中で)。",
      en: "Next ›: moves to the next chat in the list (among those the selector lets through).",
      "zh-CN": "下一个 ›:切换到列表中的下一个对话(在筛选范围内)。",
    },
    "tips.c_nosubmit": {
      ja: "⏎なし: 「送る」で文字だけ送り、Enter はまだ押していない発言です(端末の入力欄に残っています)。",
      en: "⏎ none: sent with “Send”, the text only; Enter was not pressed (it is still in the terminal's input).",
      "zh-CN": "⏎ 无:用“发送”只发送了文字,还没有按 Enter(仍在终端输入栏中)。",
    },
    "tips.c_out_btn": {
      ja: "外へ出す前の確かめ: 出してよいか、やめるかを決めます。",
      en: "The check before something goes out: send it or stop it.",
      "zh-CN": "发出前的确认:决定发出还是取消。",
    },
    "tips.c_owner": {
      ja: "ほかの人のチャットで、あなたに共有されたものです(閲覧のみか共同作業)。",
      en: "Someone else's chat, shared with you (read-only or co-work).",
      "zh-CN": "别人的对话,已共享给你(仅查看或协作)。",
    },
    "tips.c_pen": {
      ja: "メニュー ☰: このチャットのパネルを開きます。接続・協力チャットを作る・保存・分岐・窓口・名前を変更・アーカイブ・削除・共有があります。",
      en: "Menu ☰: opens this chat's panel: its connections, make a helper chat, save, fork, the desk, rename, archive, delete and sharing.",
      "zh-CN": "菜单 ☰:打开此对话的面板:连接、创建协助对话、保存、分支、窗口、重命名、归档、删除和共享。",
    },
    "tips.c_pos": {
      ja: "巡回の中で今いる位置と、全部の数です。",
      en: "Where you are in the patrol, and how many there are.",
      "zh-CN": "当前在巡览中的位置和总数。",
    },
    "tips.c_prev": {
      ja: "‹ 前: 一覧で1つ前のチャットへ移ります(右の選び方で絞ったものの中で)。",
      en: "‹ Previous: moves to the previous chat in the list (among those the selector on the right lets through).",
      "zh-CN": "‹ 上一个:切换到列表中的上一个对话(在右侧筛选范围内)。",
    },
    "tips.c_redact": {
      ja: "この発言を消す: 発言を「(利用者の依頼で削除)」に置き換え、記録からも消します。戻せないので確かめが出ます。後の行で触れたものも選んで消せます。",
      en: "Delete this message: replaces it with “(deleted at the user's request)” in the chat and its records. It cannot be undone, so you are asked first; later lines that mention it can be picked and deleted too.",
      "zh-CN": "删除此发言:替换为“(应用户要求删除)”,并从记录中删除。无法恢复,所以会先确认;之后提及它的行也可以选择删除。",
    },
    "tips.c_redact_cand": {
      ja: "消す候補の行。押すと選ぶ・外す(選んだものは枠と ✓)。「選んだ行を消す」で消します。",
      en: "A line that could be deleted. Press to pick or drop it (picked ones have a frame and ✓); “Delete the picked lines” deletes them.",
      "zh-CN": "可删除的候选行。点按选择或取消(已选的有框和 ✓);用“删除所选行”删除。",
    },
    "tips.c_redact_find": {
      ja: "探し直す: 書いた言葉も含めて、消す候補の行をもう一度探します。",
      en: "Search again: looks for lines to delete again, with the words you wrote.",
      "zh-CN": "重新查找:连同你写的词,再次查找要删除的候选行。",
    },
    "tips.c_redact_words": {
      ja: "ほかに探す言葉(空白で区切る)。「探し直す」で候補を出し直します。",
      en: "More words to look for (separated by spaces). “Search again” lists the candidates again.",
      "zh-CN": "要额外查找的词(用空格分隔)。用“重新查找”重新列出候选。",
    },
    "tips.c_run": {
      ja: "実行: 書いた文字を送って Enter を押します(空なら Enter だけ)。AI に頼むときはふつうこちら。",
      en: "Run: sends the text and presses Enter (empty: Enter alone). This is the usual way to ask the AI.",
      "zh-CN": "执行:发送文字并按 Enter(为空时只按 Enter)。向 AI 请求时通常用这个。",
    },
    "tips.c_screen": {
      ja: "🖥️ 画面: 端末の今の画面を、そのまま見せる欄を開閉します(Claude の選ぶメニューなど、会話に出ないものが見えます)。",
      en: "🖥️ Screen: opens or closes a pane with the terminal's screen as it is now (shows what the chat cannot, such as Claude's choice menus).",
      "zh-CN": "🖥️ 画面:打开或关闭显示终端当前画面的面板(可看到聊天中不显示的内容,如 Claude 的选择菜单)。",
    },
    "tips.c_send": {
      ja: "送る: 書いた文字だけを送り、Enter は押しません(端末の入力欄に残ります)。",
      en: "Send: sends only the text, without Enter (it stays in the terminal's input).",
      "zh-CN": "发送:只发送文字,不按 Enter(留在终端输入栏中)。",
    },
    "tips.c_status_later": {
      ja: "後で: この知らせをたたみます(あなたの番のまま)。",
      en: "Later: folds this notice (it stays your turn).",
      "zh-CN": "稍后:折叠此通知(仍轮到你)。",
    },
    "tips.c_status_ok": {
      ja: "✓ 確認した: 見た・確かめたことを AI に返し、番を AI に戻します。",
      en: "✓ Checked: tells the AI you have looked and gives the turn back to it.",
      "zh-CN": "✓ 已确认:告诉 AI 你已查看,轮次回到 AI。",
    },
    "tips.c_status_what": {
      ja: "AI があなたに頼んでいること(要確認・要判断・要手伝い)。たたんでいるときは押すと開きます。",
      en: "What the AI asks of you (check, decide, help). When folded, press to open it.",
      "zh-CN": "AI 请你做的事(待确认、待决定、需协助)。折叠时点按展开。",
    },
    "tips.c_take": {
      ja: "🤛 引き取る: このチャットが持っている枝を、あなたの新しいチャットで受け持ちます。",
      en: "🤛 Take it on: holds the branch this chat has with a new chat of your own.",
      "zh-CN": "🤛 接手:用你自己的新对话负责此对话持有的分支。",
    },
    "tips.c_talk": {
      ja: "talkto で届いた・送った文(相手・枝・頭の部分)。押すと全文を開く・閉じる。",
      en: "A talkto message received or sent (who, the branch, its beginning). Press to open or close the whole text.",
      "zh-CN": "通过 talkto 收到或发送的文字(对方、分支、开头部分)。点按展开或折叠全文。",
    },
    "tips.c_text": {
      ja: "ここに AI(や端末)への文を書きます。Enter は「実行」と同じ、Shift+Enter で改行です。ファイルを貼ったり落としたりすると添付になります。",
      en: "Write to the AI (or the terminal) here. Enter is the same as “Run”; Shift+Enter makes a new line. Pasting or dropping a file attaches it.",
      "zh-CN": "在此写给 AI(或终端)的文字。Enter 与“执行”相同,Shift+Enter 换行。粘贴或拖入文件即作为附件。",
    },
    "tips.c_thought": {
      ja: "AI の考え(思考)です。薄く短くたたんであり、押すと全文を開きます。",
      en: "The AI's thinking, dimmed and folded short. Press to open the whole of it.",
      "zh-CN": "AI 的思考,以淡色折叠显示。点按展开全文。",
    },
    "tips.c_toolgroup": {
      ja: "AI が使った道具(コマンド・ファイルの読み書きなど)の行をたたんだものです。押すと開く・閉じる。",
      en: "The AI's tool lines (commands, reading and writing files ...) folded together. Press to open or close.",
      "zh-CN": "AI 使用工具(命令、读写文件等)的行已折叠。点按展开或折叠。",
    },
    "tips.c_unlock": {
      ja: "🔓 解錠する: パスキーで解錠して、このホスト・root のチャットとシェルの新しい発言をまた読めるようにします。",
      en: "🔓 Unlock: unlocks with your passkey so this host or root chat or shell's new messages can be read again.",
      "zh-CN": "🔓 解锁:用通行密钥解锁,以便再次读取此主机或 root 对话/Shell的新消息。",
    },
    "tips.c_voice_off": {
      ja: "✕ 音声モードを終わります。",
      en: "✕ Ends voice mode.",
      "zh-CN": "✕ 结束语音模式。",
    },
    "tips.delete": {
      ja: "🗑 削除: 会話の記録ごと消します。元に戻せないので、確かめが出ます。",
      en: "🗑 Delete: removes it with its conversation record. It cannot be undone, so you are asked first.",
      "zh-CN": "🗑 删除:连同对话记录一起删除。无法恢复,所以会先确认。",
    },
    "tips.dot_alive": {
      ja: "緑の点: 動いています(ほかの人のものや鍵の掛かったものは、ここでは止められません)。",
      en: "Green dot: this one is running (someone else's, or a locked one, cannot be stopped from here).",
      "zh-CN": "绿点:这里正在运行(别人的或已上锁的对话/Shell无法在这里停止)。",
    },
    "tips.dot_resumable": {
      ja: "灰色の点: このチャットは止まっています。押すと、確かめてから前の会話の続きで再開します。",
      en: "Grey dot: this chat is stopped. Press to resume it from where its conversation left off, after a confirmation.",
      "zh-CN": "灰点:此对话已停止。点按后确认即可从上次的对话继续恢复。",
    },
    "tips.dot_stopped": {
      ja: "灰色の点: 止まっています(ここからは再開できません。開いて送ると動くものもあります)。",
      en: "Grey dot: this one is stopped (it cannot be resumed from here; some start again when you open them and send).",
      "zh-CN": "灰点:这里已停止(无法在这里恢复;有些打开后发送消息即可再次运行)。",
    },
    "tips.drag": {
      ja: "⠿ をつまんでドラッグすると、ほかの場所やフォルダの中へ動かせます。焦点を当てて ↑↓ でも1行ずつ動きます(↕ の間だけ出ます)。",
      en: "Drag ⠿ to move it elsewhere or into a folder. With the focus on it, ↑↓ moves it one row (shown only while ↕ is on).",
      "zh-CN": "拖动 ⠿ 可移到别处或文件夹中。聚焦后按 ↑↓ 也可逐行移动(仅在 ↕ 打开时显示)。",
    },
    "tips.ext_act": {
      ja: "{what}: このチャットを置いた拡張(新着など)の操作です。",
      en: "{what}: an action of the extension this chat belongs to (such as New).",
      "zh-CN": "{what}:此对话所属扩展(如新消息)的操作。",
    },
    "tips.done_trees_toggle": {
      ja: "済んだ木を開く・閉じる。開け閉めは、このブラウザが覚えます。",
      en: "Open or close the finished trees. This browser remembers which.",
      "zh-CN": "打开或关闭已完成的树。此浏览器会记住开关状态。",
    },
    "tips.ext_archive_toggle": {
      ja: "拡張(新着など)のフォルダのアーカイブを開く・閉じる。そのフォルダのしまったチャットです。",
      en: "Open or close the archive of an extension's folder (such as New): its chats put away.",
      "zh-CN": "打开或关闭扩展(如新消息)文件夹的归档:其中已收起的对话。",
    },
    "tips.f_all": {
      ja: "全部: 一覧のチャット・シェル・フォルダ・仕事の木をすべて出します。",
      en: "All: shows every chat or shell, folder and work tree of the list.",
      "zh-CN": "全部:显示列表中所有对话/Shell、文件夹和工作树。",
    },
    "tips.f_search": {
      ja: "探す: 名前(枝・チャット・シェル・フォルダ)か、会話の中身(全文)で探します。見つけたものを押すとそこを開きます。",
      en: "Search: by name (branches, chats and shells, folders) or through the conversations' text (full text). Press a result to open it.",
      "zh-CN": "搜索:按名称(分支、对话/Shell、文件夹)或聊天内容(全文)搜索。点按结果即可打开。",
    },
    "tips.f_you": {
      ja: "あなたの番: 要確認・要判断・要手伝いのチャットと、あなたの番の枝だけを出します。選んでいるときにもう一度押すと、自分の分・全員の分を切り替えます。",
      en: "Your turn: only chats waiting for you to check, decide or help, and branches it is your turn for. Pressed again while chosen, it switches between yours and everyone's.",
      "zh-CN": "轮到你:只显示待确认、待决定、需协助的对话和轮到你的分支。选中时再点一次,在自己的和所有人的之间切换。",
    },
    "tips.fdot_alive": {
      ja: "緑の点: このフォルダの中に動いているチャットとシェルがあります。",
      en: "Green dot: chats and shells in this folder are running.",
      "zh-CN": "绿点:此文件夹中有正在运行的对话/Shell。",
    },
    "tips.fdot_resumable": {
      ja: "灰色の点: このフォルダの中は全部止まっています。押すと、前に止めたものをまとめて再開します。",
      en: "Grey dot: everything in this folder is stopped. Press to resume what was stopped last time, all together.",
      "zh-CN": "灰点:此文件夹中的聊天都已停止。点按即可一起恢复上次停止的聊天。",
    },
    "tips.fdot_stopped": {
      ja: "灰色の点: このフォルダの中に動いているチャットとシェルはありません。",
      en: "Grey dot: nothing in this folder is running.",
      "zh-CN": "灰点:此文件夹中没有正在运行的对话/Shell。",
    },
    "tips.folder_archive": {
      ja: "フォルダごとアーカイブ: このフォルダと中のチャットとシェルを、下のアーカイブへしまいます。戻すと一緒にしまったものも戻ります(取り消す・Ctrl+Z も)。",
      en: "Archive the folder: puts it and the chats and shells in it into the archive below. Restoring brings them all back (Undo and Ctrl+Z work too).",
      "zh-CN": "归档整个文件夹:把它和其中的对话/Shell放入下方的归档。恢复时会一起恢复(也可撤销或 Ctrl+Z)。",
    },
    "tips.folder_count": {
      ja: "このフォルダの中(下のフォルダも)のチャットとシェルの数です。",
      en: "How many chats and shells are in this folder (folders inside it included).",
      "zh-CN": "此文件夹(包括子文件夹)中的对话/Shell数。",
    },
    "tips.folder_delete": {
      ja: "空のフォルダを消す: 中に何も無いフォルダだけ消せます。",
      en: "Delete the empty folder: only a folder with nothing in it can be deleted.",
      "zh-CN": "删除空文件夹:只能删除里面没有东西的文件夹。",
    },
    "tips.folder_more": {
      ja: "メニュー ☰: このフォルダの操作(中にチャット・フォルダ・仕事の木を作る、名前・作業ディレクトリ・共有・アーカイブなど)のメニューを開きます。",
      en: "The menu ☰ opens this folder's menu: make a chat, a folder or a work tree in it; its name, working directory, sharing, archive ...",
      "zh-CN": "菜单 ☰:打开此文件夹的操作菜单:在其中创建对话、文件夹或工作树;名称、工作目录、共享、归档等。",
    },
    "tips.folder_name": {
      ja: "フォルダ: チャット・シェルや仕事の木をまとめる入れ物です。押すと開く・閉じる。右のメニュー ☰ に、中に作る・名前・共有などの操作があります。",
      en: "A folder: holds chats and shells and work trees. Press to open or close it; the menu ☰ on its right makes things in it and has its name, sharing and more.",
      "zh-CN": "文件夹:用来整理对话/Shell和工作树。点按打开或关闭;右侧的菜单 ☰ 可在其中创建,也有名称、共享等操作。",
    },
    "tips.folder_share": {
      ja: "フォルダごと共有: 中のチャットとシェルを全部、選んだ人に見せます(閲覧のみか共同作業)。後から共有を解除できます。",
      en: "Share the whole folder: shows every chat or shell in it to the people you choose (read-only or co-work). It can be unshared later.",
      "zh-CN": "共享整个文件夹:把其中所有对话/Shell给选定的人看(仅查看或协作)。之后可以取消共享。",
    },
    "tips.folder_shared": {
      ja: "このフォルダは、フォルダごとほかの人に共有しています(メニュー ☰ の「フォルダごと共有」で変えられます)。",
      en: "This folder is shared with others as a whole (change it from the menu ☰ “Share the folder”).",
      "zh-CN": "此文件夹已整个共享给他人(可在菜单 ☰ 的“共享整个文件夹”中更改)。",
    },
    "tips.folder_toggle": {
      ja: "フォルダの印と ▶/▼。押すとフォルダを開く・閉じる(開いているかはこのブラウザに残ります)。",
      en: "The folder's mark and ▶/▼. Press to open or close it (this browser remembers which are open).",
      "zh-CN": "文件夹的图标和 ▶/▼。点按打开或关闭(此浏览器会记住哪些是打开的)。",
    },
    "tips.folder_workdir": {
      ja: "作業ディレクトリを設定: このフォルダの中で作るチャットとシェルが始まるディレクトリを、~/sandhome の下で決めます。中のフォルダにも効きます。",
      en: "Set the working directory: where chats and shells made in this folder start, under ~/sandhome. Folders inside it follow it too.",
      "zh-CN": "设置工作目录:决定在此文件夹中创建的对话/Shell从 ~/sandhome 下的哪个目录开始。对其中的子文件夹也有效。",
    },
    "tips.folder_workdir_mark": {
      ja: "このフォルダの作業ディレクトリ: 中で作るチャットとシェルはここで始まります(メニュー ☰ から変えられます)。",
      en: "This folder's working directory: chats and shells made in it start here (change it from the menu ☰).",
      "zh-CN": "此文件夹的工作目录:在其中创建的对话/Shell从这里开始(可从菜单 ☰ 更改)。",
    },
    "tips.issue_cand": {
      ja: "論点の候補: あなたの AI が、決めることになりそうだと見つけたものです。押すと一覧を開き、論点にするか選べます。",
      en: "Issue candidates: things your AI found that may need a decision. Press to list them and choose which become issues.",
      "zh-CN": "议题候选:你的 AI 发现的可能需要决定的事项。点按打开列表,选择是否设为议题。",
    },
    "tips.issue_status": {
      ja: "このチャットが結ばれた GitHub の issue の状態(プロジェクトの列か Closed)です。",
      en: "The state of the GitHub issue this chat is tied to (its project column, or Closed).",
      "zh-CN": "此对话所关联 GitHub issue 的状态(项目的列或 Closed)。",
    },
    "tips.k_attach": {
      ja: "📎 ファイルを添付: ファイルを選んでチャットに渡し、その置き場所を入力欄に書き足します。送ると AI が読めます(貼り付け・ドロップでも同じ)。",
      en: "📎 Attach a file: pick files to hand to the chat; where each was put is added to the input, and once sent the AI can read them (pasting or dropping works too).",
      "zh-CN": "📎 附加文件:选择文件交给对话,其存放位置会添加到输入栏;发送后 AI 即可读取(粘贴或拖入也一样)。",
    },
    "tips.k_key": {
      ja: "{k} キーを端末に送ります(Ctrl・⇧・Alt を付けていれば一緒に)。Claude のメニューを選ぶ・やめるなど、文字でない操作に使います。",
      en: "Sends the {k} key to the terminal (with Ctrl, ⇧ or Alt if added). For what is not text: moving in Claude's menus, cancelling and so on.",
      "zh-CN": "向终端发送 {k} 键(若加了 Ctrl、⇧、Alt 则一起发送)。用于非文字操作:在 Claude 的菜单中选择、取消等。",
    },
    "tips.k_mod": {
      ja: "{k} を付ける: 次に押すキー(下の文字のキーも)と一緒に {k} を送ります。付いている間は色が変わり、もう一度押すと外れます。Ctrl+C で止めるときなどに。",
      en: "Add {k}: sends {k} together with the next key you press (the letter keys below too). It is coloured while on; press again to drop it. For Ctrl+C to interrupt, and so on.",
      "zh-CN": "加上 {k}:与下一个按键(包括下方的字母键)一起发送 {k}。开启时颜色会变,再点一次取消。用于 Ctrl+C 中断等。",
    },
    "tips.locked_unlock": {
      ja: "🔓 解錠して表示: 鍵の掛かった(ホスト・root の)チャットとシェルの名前を見るため、パスキーで解錠します。解錠は時間が来ると閉まります。",
      en: "🔓 Unlock to show: unlocks with your passkey to see the names of locked (host or root) chats and shells. The unlock closes when its time is up.",
      "zh-CN": "🔓 解锁以显示:用通行密钥解锁,以查看已上锁(主机或 root)对话/Shell的名称。解锁到时会自动关闭。",
    },
    "tips.make_folder": {
      ja: "フォルダを作る: ここに新しいフォルダを作ります(名前を聞きます)。チャットとシェルをまとめるのに使います。",
      en: "Make a folder: makes a new folder here (asks its name). Use it to group chats and shells.",
      "zh-CN": "创建文件夹:在此处新建文件夹(会询问名称)。用于整理对话/Shell。",
    },
    "tips.make_helper": {
      ja: "🐝 協力チャットを作る: このチャットの手伝いをする新しいチャットを作ります。担当と協力は期限なしで talkto で送り合えます。",
      en: "🐝 Make a helper chat: makes a new chat that helps this one. The lead and its helper can talkto each other with no time limit.",
      "zh-CN": "🐝 创建协助对话:新建一个帮助此对话的对话。负责对话和协助对话可以无期限地用 talkto 互相发送。",
    },
    "tips.make_session": {
      ja: "🤖 チャットを始める: 始める画面を開きます。置く場所はここ(このフォルダか枝)で、始める前に何でも変えられます。",
      en: "🤖 Start a chat: opens the start screen, placed here (this folder or branch); everything can still be changed before starting.",
      "zh-CN": "🤖 开始对话:打开开始画面,放在此处(此文件夹或分支);开始前都可以修改。",
    },
    "tips.make_tree": {
      ja: "仕事(木)を作る: ここに新しい仕事の木を作ります。仕事を枝に分けて、チャットに担当させられます。",
      en: "Make a work tree: makes a new work tree here. Split the work into branches and have chats take them.",
      "zh-CN": "创建工作(树):在此处新建工作树。可以把工作分成分支,交给对话负责。",
    },
    "tips.p_archive": {
      ja: "🗄 アーカイブ: このチャットをアーカイブして次のチャットへ移ります。取り消す・Ctrl+Z で戻せます。",
      en: "🗄 Archive: archives this chat and moves on to the next. Undo or Ctrl+Z brings it back.",
      "zh-CN": "🗄 归档:归档此对话并转到下一个对话。可撤销或 Ctrl+Z 恢复。",
    },
    "tips.p_delete": {
      ja: "🗑 削除: このチャットを会話ログごと消して次へ移ります。戻せないので確かめが出ます。",
      en: "🗑 Delete: removes this chat with its log and moves on. It cannot be undone, so you are asked first.",
      "zh-CN": "🗑 删除:连同对话记录删除此对话并转到下一个。无法恢复,所以会先确认。",
    },
    "tips.p_desk": {
      ja: "📮 窓口に送る: 不具合・要望を、このチャットへのリンク付きで窓口(AI座 を直す人)に送ります。",
      en: "📮 Send to the desk: sends a problem or a wish, with a link to this chat, to the desk (those who fix AI座).",
      "zh-CN": "📮 发送到窗口:把问题或需求连同此对话的链接发送给窗口(维护 AI座 的人)。",
    },
    "tips.p_folder": {
      ja: "📁 フォルダ: このチャットのフォルダを一覧で開いて見せます。",
      en: "📁 Folder: shows this chat's folder, opened, in the list.",
      "zh-CN": "📁 文件夹:在列表中打开并显示此对话所在的文件夹。",
    },
    "tips.p_fork": {
      ja: "⎇ 分岐: 同じ会話を持った新しいチャットを作ります。元の会話は変わりません。最初の1回は会話全体を読み直すので、長い会話では使う量が多くなります。",
      en: "⎇ Fork: makes a new chat with the same conversation; the original is unchanged. The first turn rereads the whole conversation, so a long one uses more.",
      "zh-CN": "⎇ 分支:用同一对话创建新对话;原对话不变。第一次会重读整个对话,长对话消耗较多。",
    },
    "tips.p_mode": {
      ja: "権限: 共同作業(送る・止めるもできる。初めはこちら)か、閲覧のみ(会話の記録だけ見られる)。全員と共同作業できるのは devbox のチャットだけで、ほかは閲覧のみになります。",
      en: "How: co-work (they can also send and stop; chosen first) or read-only (they see the chat's record only). Co-working with everyone is for devbox chats only; otherwise it is read-only.",
      "zh-CN": "权限:协作(还可以发送和停止;默认)或仅查看(只能看聊天记录)。与所有人协作仅限 devbox 的对话,其他为仅查看。",
    },
    "tips.p_move_mail": {
      ja: "📨 mailbox へ移す: この会話を mailbox(メールを読む箱)の新しいチャットで続けます。元はアーカイブされます。",
      en: "📨 Move to the mailbox: continues this conversation in a new chat in the mailbox (the box that reads mail); the original is archived.",
      "zh-CN": "📨 移到 mailbox:在 mailbox(读邮件的箱子)的新对话中继续此对话;原对话会被归档。",
    },
    "tips.p_save": {
      ja: "💾 会話ログを保存: このチャットの会話の記録をファイルにして落とします。",
      en: "💾 Save the log: downloads this chat's conversation record as a file.",
      "zh-CN": "💾 保存对话记录:把此对话的聊天记录下载为文件。",
    },
    "tips.p_share": {
      ja: "共有する: 選んだ相手に、選んだ権限でこのチャットを見せます。後で「外す」で解除できます。",
      en: "Share: shows this chat to the chosen person, as chosen. “Remove” undoes it later.",
      "zh-CN": "共享:按所选权限把此对话给所选对象看。之后可用“移除”取消。",
    },
    "tips.p_share_row": {
      ja: "このチャットを共有している相手と、その権限(閲覧のみ・共同作業)です。",
      en: "Who this chat is shared with, and how (read-only or co-work).",
      "zh-CN": "此对话的共享对象及其权限(仅查看或协作)。",
    },
    "tips.p_target": {
      ja: "共有する相手: 全員(この AI座 の人みんな)か、名前で指定した人か。",
      en: "Who to share with: everyone (everyone on this AI座) or a person by name.",
      "zh-CN": "共享对象:所有人(此 AI座 的全部用户)或指定姓名的人。",
    },
    "tips.p_tie_add": {
      ja: "＋ 接続: 話せる相手を足す入口です。📋 一覧から選ぶ(選んだ後に 🔗 連携か 🐝 協力かを聞きます)か、🐝 協力を作る(新しい協力チャット)かの2つです。",
      en: "+ Connect: the way to add a chat this one can talk to. 📋 Pick in the list (then it asks 🔗 link or 🐝 helper), or 🐝 make a helper (a new helper chat).",
      "zh-CN": "+ 连接:添加可对话对话的入口。📋 从列表中选择(选后询问 🔗 联动或 🐝 协助),或 🐝 新建协助对话。",
    },
    "tips.p_tie_extend": {
      ja: "⏱ 期限を延ばす: この行の相手の 🔗 連携が自動で切れるまでの時間を延ばします(最大24時間、または切らない)。",
      en: "⏱ Extend: lengthens how long this row's 🔗 link lasts before it ends by itself (up to 24 hours, or never).",
      "zh-CN": "⏱ 延长期限:延长此行 🔗 联动自动断开前的时间(最多 24 小时,或不断开)。",
    },
    "tips.p_tie_cut": {
      ja: "✂ このつながりを外します(押すと確かめます)。",
      en: "✂ Removes this tie (asks first).",
      "zh-CN": "✂ 移除此关联(先确认)。",
    },
    "tips.p_tie_pen": {
      ja: "この行のメニュー ☰: この接続の操作(✂ 外す、🔗 連携なら ⏱ 期限を延ばす)を下に出します。もう一度押すと閉じます。",
      en: "This row's menu ☰: shows this connection's actions below (✂ remove, and ⏱ extend for a 🔗 link). Press again to close.",
      "zh-CN": "此行的菜单 ☰:在下方显示此连接的操作(✂ 移除,🔗 联动还有 ⏱ 延长期限)。再按一次关闭。",
    },
    "tips.p_tie_remove": {
      ja: "✂ 外す: この接続を外します(確かめてから)。連携なら連携から外れ、協力なら協力から外れます。チャット自体は止まりも消えもしません。",
      en: "✂ Remove: takes this connection off (after asking). A link member leaves the link, a helper leaves the team; the chats themselves are neither stopped nor deleted.",
      "zh-CN": "✂ 移除:移除此连接(会先确认)。联动则退出联动,协助则退出协助。对话本身不会停止或删除。",
    },
    "tips.p_tie_session": {
      ja: "話せる相手の1行: 置き場の印(🛠️ 🏠 🔒 📫 💻、一覧と同じ)・名前・役(🔗 連携と残り時間、🐝 協力、🧭 担当、⤵︎ 子、⤴︎ 親)。どちらからも talkto で届きます。押すとそのチャットを開きます。",
      en: "One chat it can talk to: its place mark (🛠️ 🏠 🔒 📫 💻, as in the list), its name, the role (🔗 link with the time left, 🐝 helper, 🧭 lead, ⤵︎ child, ⤴︎ parent). talkto reaches either way. Press to open it.",
      "zh-CN": "一个可对话的对话:位置标记(🛠️ 🏠 🔒 📫 💻,与列表相同)、名称、角色(🔗 联动及剩余时间、🐝 协助、🧭 负责、⤵︎ 子、⤴︎ 父)。双向都可用 talkto。点按打开其聊天。",
    },
    "tips.p_ties": {
      ja: "接続: このチャットが talkto で話せるチャットの数です(連携・協力・子を1つにまとめ、役で分けたもの。AI から見た talkto --list と同じ)。最初はたたんだ1行で、▸ か文字を押すと一覧が開きます(開いた・閉じたはこの端末で覚えます)。右の ＋ 接続 で、開かなくてもつなげます。",
      en: "Connections: how many chats this one reaches by talkto (links, helpers and children, as one list by role; the same as talkto --list for the AI). Folded at first: ▸ or the words open the list (this device remembers open or closed). + Connect at its right connects one without opening it.",
      "zh-CN": "连接:此对话可用 talkto 对话的对话数(把联动、协助、子对话合为一个列表,按角色区分;与 AI 看到的 talkto --list 相同)。起初折叠,按 ▸ 或文字展开列表(本设备会记住展开或折叠)。右侧的 + 连接 不展开也能连接。",
    },
    "tips.p_tree_held": {
      ja: "担当した枝: このチャットが前に受け持った枝の一覧を開閉します(開いた・閉じたはこの端末で覚えます)。行を押すと木のその枝へ移ります。",
      en: "Branches held: opens or closes the list of branches this chat held before (this device remembers open or closed). A row goes to that branch in the tree.",
      "zh-CN": "负责过的分支:展开或折叠此对话以前负责过的分支列表(本设备会记住展开或折叠)。按某行跳到树中的该分支。",
    },
    "tips.p_tree_jump": {
      ja: "🌳 このチャットが担当している枝です。押すと仕事の木のその枝へ移ります。",
      en: "🌳 The branch this chat leads. Press to go to it in the work tree.",
      "zh-CN": "🌳 此对话负责的分支。点按跳到工作树中的该分支。",
    },
    "tips.p_unshare": {
      ja: "外す: この人への共有を解除します(また共有し直せます)。",
      en: "Remove: stops sharing with this person (it can be shared again).",
      "zh-CN": "移除:取消对此人的共享(之后可以再次共享)。",
    },
    "tips.p_username": {
      ja: "共有する人のユーザー名を書きます。",
      en: "The user name of the person to share with.",
      "zh-CN": "填写要共享的人的用户名。",
    },
    "tips.place_dev": {
      ja: "頭の 🛠️ は devbox(あなたの作業箱)で動くチャットとシェルの印です。",
      en: "The 🛠️ in front means it runs in your devbox (your work box).",
      "zh-CN": "名称前的 🛠️ 表示它在 devbox(你的工作箱)里运行。",
    },
    "tips.place_feed": {
      ja: "頭の 📥 は、拡張(新着など)が作ったチャットの印です。",
      en: "The 📥 in front means an extension (such as New) made it.",
      "zh-CN": "名称前的 📥 表示它是由扩展(如新消息)创建的。",
    },
    "tips.place_hint": {
      ja: "チャットを始める案内です。押すと右の ☰ と同じ、フォルダの外に作るメニューが開きます(いちばん上の「🤖 チャットを始める」から)。",
      en: "How to start a chat. Press to open the same menu as the ☰ on its right, making outside any folder (“🤖 Start a chat” at its top).",
      "zh-CN": "开始对话的提示。点按会打开与右侧 ☰ 相同的菜单:在文件夹之外创建(最上面的「🤖 开始对话」)。",
    },
    "tips.place_host": {
      ja: "頭の 🏠 は箱の外、ホストで動くチャットとシェルの印です(開くにはパスキーの解錠が要ります)。",
      en: "The 🏠 in front means it runs on the host, outside the boxes (opening it needs the passkey unlock).",
      "zh-CN": "名称前的 🏠 表示它在箱子外的主机上运行(打开需要用通行密钥解锁)。",
    },
    "tips.place_mail": {
      ja: "頭の 📫 は mailbox(メールを読む箱)で動くチャットの印です。",
      en: "The 📫 in front means it runs in the mailbox (the box that reads mail).",
      "zh-CN": "名称前的 📫 表示它在 mailbox(读邮件的箱子)里运行。",
    },
    "tips.place_root": {
      ja: "頭の 🔒 は root で動くチャットとシェルの印です(開くにはパスキーの解錠が要ります)。",
      en: "The 🔒 in front means it runs as root (opening it needs the passkey unlock).",
      "zh-CN": "名称前的 🔒 表示它以 root 运行(打开需要用通行密钥解锁)。",
    },
    "tips.place_ssh": {
      ja: "頭の 💻 は座の別のマシン(ssh)で動くチャットとシェルの印です。",
      en: "The 💻 in front means it runs on another of the lab's machines (ssh).",
      "zh-CN": "名称前的 💻 表示它在座里的另一台机器(ssh)上运行。",
    },
    "tips.pop_cancel": {
      ja: "キャンセル: 何もせずに閉じます。",
      en: "Cancel: closes without doing anything.",
      "zh-CN": "取消:不做任何操作直接关闭。",
    },
    "tips.pop_close": {
      ja: "✕ 閉じる: 何もせずに閉じます(Esc・外を押すのも同じ)。",
      en: "✕ Close: closes without doing anything (Esc or a tap outside does the same).",
      "zh-CN": "✕ 关闭:不做任何操作直接关闭(按 Esc 或点外面也一样)。",
    },
    "tips.pop_danger": {
      ja: "書いてある操作を進めます。元に戻せないものです。",
      en: "Goes ahead with what it says. It cannot be undone.",
      "zh-CN": "执行所述操作。此操作无法恢复。",
    },
    "tips.pop_ok": {
      ja: "書いてある操作を進めます(Enter でも)。",
      en: "Goes ahead with what it says (Enter too).",
      "zh-CN": "执行所述操作(按 Enter 也可)。",
    },
    "tips.rename": {
      ja: "名前を変更: 一覧やチャットに出る名前を変えます(何度でも変えられます)。",
      en: "Rename: changes the name shown in the list and the chat (any number of times).",
      "zh-CN": "重命名:更改在列表和聊天中显示的名称(可以随时再改)。",
    },
    "tips.restore": {
      ja: "⤴️ アーカイブから戻す: 一覧に戻します(止まっているものは止まったまま)。",
      en: "⤴️ Restore from the archive: back to the list (a stopped one stays stopped).",
      "zh-CN": "⤴️ 从归档恢复:恢复到列表(已停止的保持停止)。",
    },
    "tips.row_more": {
      ja: "メニュー ☰: このチャットの操作(協力チャットを作る・名前を変更・接続・アーカイブ・削除など)のメニューを開きます。",
      en: "The menu ☰ opens this chat’s menu: make a helper chat, rename, connect, archive, delete ...",
      "zh-CN": "菜单 ☰:打开此对话的操作菜单:创建协助对话、重命名、连接、归档、删除等。",
    },
    "tips.s_auth_status": {
      ja: "この場所でのログインの状態(ログイン中のアカウント・期限、または未ログイン)です。",
      en: "The login state in this place (the account and its expiry, or not logged in).",
      "zh-CN": "此位置的登录状态(已登录的账户及期限,或未登录)。",
    },
    "tips.s_engine": {
      ja: "読み上げに使う声: 端末の声(この端末の機能)か、Google の声(サーバーを通る、自然な声)。",
      en: "Which voice reads aloud: the device's own, or Google's (through the server, more natural).",
      "zh-CN": "朗读使用的声音:设备自带的声音,或 Google 的声音(经服务器,更自然)。",
    },
    "tips.s_base": {
      ja: "地の色: 画面の地と線の灰色の組を選びます(shadcn/ui のテーマ)。このブラウザに覚えます。",
      en: "Base colour: the greys of the page's ground and lines (shadcn/ui's themes). Kept in this browser.",
      "zh-CN": "底色:选择页面底色和线条的灰色组(shadcn/ui 的主题)。保存在此浏览器中。",
    },
    "tips.s_accent": {
      ja: "強調の色: 主なボタンや選んだ印の色を選びます(shadcn/ui のテーマ)。このブラウザに覚えます。",
      en: "Accent colour: the colour of the main buttons and what is chosen (shadcn/ui's themes). Kept in this browser.",
      "zh-CN": "强调色:选择主要按钮和选中标记的颜色(shadcn/ui 的主题)。保存在此浏览器中。",
    },
    "tips.s_theme": {
      ja: "明暗: 画面を暗い・明るい・端末に合わせるから選びます。このブラウザに覚えます。",
      en: "Light or dark: dark, light, or as the device is set. Kept in this browser.",
      "zh-CN": "明暗:选择深色、浅色或跟随设备。保存在此浏览器中。",
    },
    "tips.s_lang": {
      ja: "表示言語: 画面の言葉を日本語・English・简体中文から選びます。選ぶとページを読み直します(ほかの端末にも効きます)。",
      en: "Display language: Japanese, English or Simplified Chinese. Choosing reloads the page (your other devices follow).",
      "zh-CN": "显示语言:从日语、English、简体中文中选择。选择后页面会重新加载(其他设备也会生效)。",
    },
    "tips.s_login": {
      ja: "ログイン: この場所の {tool} にログインするためのチャットを開きます。出てくる URL を開いて承認し、言われたとおりにします。",
      en: "Log in: opens a chat to log in to {tool} in this place. Open the URL it shows, approve, and follow what it says.",
      "zh-CN": "登录:打开用于在此位置登录 {tool} 的聊天。打开显示的 URL 并授权,然后按提示操作。",
    },
    "tips.s_login_list": {
      ja: "全員のログイン一覧: 研究室の全員の Claude・Codex のログインの状態を見ます(管理する人だけ)。",
      en: "Everyone's logins: the Claude and Codex login state of everyone in the lab (administrators only).",
      "zh-CN": "所有人的登录列表:查看研究室所有人的 Claude、Codex 登录状态(仅管理员)。",
    },
    "tips.s_logout": {
      ja: "ログアウト: この場所の {tool} のログインを消します(また「ログイン」で入れます)。",
      en: "Log out: removes the {tool} login in this place (“Log in” gets it back).",
      "zh-CN": "登出:删除此位置的 {tool} 登录(可再用“登录”恢复)。",
    },
    "tips.s_logout_aiza": {
      ja: "ログアウト: この端末で AI座 からログアウトします。チャットは止まりません。",
      en: "Log out: logs this device out of AI座. Chats keep running.",
      "zh-CN": "登出:在此设备上登出 AI座。对话不会停止。",
    },
    "tips.s_notify": {
      ja: "この端末に通知する: あなたの番になったときなどに、この端末に通知を出します。ブラウザの許可が要ります。",
      en: "Notify this device: shows notifications on this device, such as when it becomes your turn. The browser must allow it.",
      "zh-CN": "在此设备上通知:在轮到你时等,在此设备上显示通知。需要浏览器允许。",
    },
    "tips.s_rate": {
      ja: "読み上げる速さです(この言語の分)。",
      en: "How fast it reads (for this language).",
      "zh-CN": "朗读速度(此语言)。",
    },
    "tips.s_refresh": {
      ja: "ログイン状態を再確認: このカードの AI のログイン状態を、場所ごとに確かめ直します。",
      en: "Recheck sign-in status: checks where you are signed in to the tool shown in this card.",
      "zh-CN": "重新检查登录状态:再次确认此卡片中的工具在哪些位置已登录。",
    },
    "tips.s_research": {
      ja: "研究について: AI座 の研究の説明と、参加するかどうかの切り替えのページを開きます。",
      en: "About the research: opens the page that explains AI座's research and lets you join or leave it.",
      "zh-CN": "关于研究:打开说明 AI座 研究并可切换是否参与的页面。",
    },
    "tips.s_sink": {
      ja: "読み上げの音を出すスピーカーです(Google の声のときだけ選べます)。",
      en: "The speaker the reading plays on (only for Google's voices).",
      "zh-CN": "播放朗读的扬声器(仅 Google 声音时可选)。",
    },
    "tips.mv_make": {
      ja: "Desktop の Claude Code から上げてもらう、1回きり・30分の受け取り口を作り、貼る頼み文を出します。作り直すと前の口は使えなくなります。",
      en: "Makes a one-use, 30-minute receiver for the Desktop Claude Code to upload to, and shows the request to paste. Making another ends the one before.",
      "zh-CN": "创建一个仅用一次、30 分钟有效的接收口,让 Desktop 的 Claude Code 上传,并显示要粘贴的请求文。重新创建会使之前的失效。",
    },
    "tips.mv_file": {
      ja: "Desktop の Claude が作った movein.tar.gz を、手で選んで上げます(受け取り口に上げられなかったとき)。上げた物は入れる前にここで見られます。",
      en: "Uploads the movein.tar.gz the Desktop Claude made, picked by hand (when it could not upload to the receiver). You see it here before anything goes in.",
      "zh-CN": "手动选择 Desktop 的 Claude 生成的 movein.tar.gz 上传(无法上传到接收口时)。放入前可在这里查看。",
    },
    "tips.mv_check": {
      ja: "届いた物があるかを確かめ直します。",
      en: "Checks again whether something has arrived.",
      "zh-CN": "重新查看是否有内容到达。",
    },
    "tips.mv_copy": {
      ja: "頼み文をコピーします。Desktop の Claude Code に貼ってください(メールやチャットで届いた文は貼らない)。",
      en: "Copies the request. Paste it into the Desktop Claude Code (never one that came by mail or chat).",
      "zh-CN": "复制请求文。请粘贴到 Desktop 的 Claude Code(不要粘贴通过邮件或聊天收到的文)。",
    },
    "tips.mv_prompt": {
      ja: "Desktop の Claude Code に貼る頼み文です。受け取り口の鍵が入っているので、人に渡さないでください。",
      en: "The request to paste into the Desktop Claude Code. It holds the receiver's key: don't give it to anyone.",
      "zh-CN": "要粘贴到 Desktop 的 Claude Code 的请求文。其中含有接收口的密钥,不要交给他人。",
    },
    "tips.mv_diff": {
      ja: "届いたファイルの中身(今の物があれば違い)を見ます。1 MB を超える物・文字でない物は大きさと SHA-256 だけです。",
      en: "Shows what is in the file that arrived (or how it differs from the one there now). Over 1 MB or not text: size and SHA-256 only.",
      "zh-CN": "查看到达文件的内容(如已有则显示差异)。超过 1 MB 或非文本的只显示大小和 SHA-256。",
    },
    "tips.mv_file_pick": {
      ja: "入れるファイルを選びます。新しい物・違う物が初めから選んであります。スキル・コマンド・CLAUDE.md などは devbox の Claude への指示になります。",
      en: "Picks a file to put in. New and differing ones are picked at first. Skills, commands, CLAUDE.md and the like become instructions to the devbox's Claude.",
      "zh-CN": "选择要放入的文件。新的和不同的默认已选。技能、命令、CLAUDE.md 等会成为 devbox 中 Claude 的指示。",
    },
    "tips.mv_key_pick": {
      ja: "入れる settings.json の鍵を選びます。⚠ の付いた鍵は分かる物だけを。選んだ鍵は今の値を丸ごと置き換えます。「入れない」「知らない鍵」は選べません。",
      en: "Picks a settings.json key to put in. Pick ⚠ keys only when you understand them. A picked key replaces its value now as a whole. \"Not put in\" and unknown keys can't be picked.",
      "zh-CN": "选择要放入的 settings.json 键。带 ⚠ 的只选你理解的。所选键会整体替换当前值。「不放入」和未知的键不能选。",
    },
    "tips.mv_install": {
      ja: "選んだ物を devbox の ~/.claude に入れます。前の物は ~/.claude/backups/ に控え、届いた物はその後すぐ消えます。",
      en: "Puts what is picked into the devbox's ~/.claude. What was there is kept in ~/.claude/backups/, and what arrived is gone right after.",
      "zh-CN": "把所选内容放入 devbox 的 ~/.claude。原有内容备份到 ~/.claude/backups/,到达的内容随即删除。",
    },
    "tips.mv_discard": {
      ja: "届いた物を入れずに捨てます(SHA-256 の8桁が合わないときなど)。元に戻せません。",
      en: "Discards what arrived without putting anything in (when the 8 digits of SHA-256 don't match, say). It can't be undone.",
      "zh-CN": "不放入而丢弃到达的内容(例如 SHA-256 的 8 位不一致时)。无法撤销。",
    },
    "tips.s_fold": {
      ja: "この節を開く・閉じる(開閉はこのブラウザに覚えます)。",
      en: "Opens or closes this section (kept in this browser).",
      "zh-CN": "展开或收起此部分(记在此浏览器中)。",
    },
    "tips.mv_dropped": {
      ja: "受け取らなかった物と、その理由の一覧を開きます(リンク・頼んでいない物・同期されたスキルなど)。",
      en: "Opens the list of what was left out and why (links, what wasn't asked for, synced skills and so on).",
      "zh-CN": "打开未接收的内容及原因列表(链接、未请求的内容、同步的技能等)。",
    },
    "tips.mv_sync_name": {
      ja: "同期する PC に付ける名前です。複数の PC があるときに設定の一覧で見分けられる名前を入れてください。",
      en: "A name for the PC you want to sync. Use a name that helps you tell it apart from your other PCs in Settings.",
      "zh-CN": "为要同步的电脑取名。请使用在设置列表中能与其他电脑区分的名称。",
    },
    "tips.home_name": {
      ja: "この PC を AI座 の中で呼ぶ名前です。見えるのはあなただけです。",
      en: "What to call this PC here. Only you see it.",
      "zh-CN": "这台电脑在此处的名称。只有您能看到。",
    },
    "tips.home_add": {
      ja: "自宅の PC で動かす台本を作り、ダウンロードします。押しただけでは PC とはつながりません。",
      en: "Makes the script to run on the PC at home and downloads it. This alone connects nothing.",
      "zh-CN": "生成并下载在家里电脑上运行的脚本。仅按此按钮不会建立连接。",
    },
    "tips.home_text": {
      ja: "台本を動かした PC の画面に、最後に出る文を貼る欄です。",
      en: "Paste here the text the script prints at the end on the PC.",
      "zh-CN": "将脚本最后在电脑上显示的文字粘贴到这里。",
    },
    "tips.home_register": {
      ja: "貼った文を調べ、どのアカウントで何に届くかを見せます。そこで認めると登録します。",
      en: "Reads the pasted text and shows which account it is and what will be reachable. It registers once you agree.",
      "zh-CN": "检查粘贴的文字，显示对应账户及可访问的范围。您同意后才会登记。",
    },
    "tips.home_script": {
      ja: "同じ登録の台本を、もう一度ダウンロードします。",
      en: "Downloads the script of the same registration again.",
      "zh-CN": "再次下载同一登记的脚本。",
    },
    "tips.home_check": {
      ja: "PC に届くか、登録した PC のままか、Claude にログイン済みかを調べます。",
      en: "Checks that the PC answers, is still the one registered, and is logged in to Claude.",
      "zh-CN": "检查电脑能否连接、是否仍是登记的那台、是否已登录 Claude。",
    },
    "tips.home_login": {
      ja: "この PC の Claude に、あなたのアカウントでログインするチャットを開きます。",
      en: "Opens a chat that logs this PC's Claude in to your account.",
      "zh-CN": "打开聊天，用您的账户登录该电脑上的 Claude。",
    },
    "tips.home_end": {
      ja: "この PC への道をすぐに閉じ、鍵を消します。この PC のチャットは終わります。",
      en: "Closes the way to this PC at once and deletes its key. The chats on it end.",
      "zh-CN": "立即关闭通往该电脑的通道并删除密钥。该电脑上的聊天将结束。",
    },
    "tips.apps_port_open": {
      ja: "この番号のページを開きます。",
      en: "Opens the page of this port.",
      "zh-CN": "打开此端口的页面。",
    },
    "tips.apps_port_close": {
      ja: "この番号をほかの人に見せるのをやめます。すぐに効きます。あなたは引き続き開けます。",
      en: "Stops showing this port to others, at once. You can still open it.",
      "zh-CN": "立即停止向他人开放此端口。您自己仍可打开。",
    },
    "tips.home_unlock": {
      ja: "パスキーで解錠して、PC の名前とつながりを見ます。",
      en: "Unlock with your passkey to see the PCs' names and connections.",
      "zh-CN": "用通行密钥解锁，查看电脑名称和连接状态。",
    },
    "tips.mv_sync_add": {
      ja: "名前を付けた PC を同期する機器として登録し、その PC で使う設定手順と鍵を表示します。同期は PC で台本を動かしたときに始まります。",
      en: "Registers the named PC for sync and shows its setup steps and key. Sync starts when you run the script on that PC.",
      "zh-CN": "登记已命名的电脑以进行同步，并显示在那台电脑上使用的设置步骤和密钥。在电脑上运行脚本时才开始同步。",
    },
    "tips.s_passkey_web_first": {
      ja: "この端末で最初のパスキー(ホスト用)を作ります。アカウントを作ってから1日の間、Google でログインして15分以内だけ使えます。",
      en: "Makes your first passkey (host) on this device. Only for a day after your account was made, within 15 minutes of signing in with Google.",
      "zh-CN": "在此设备上创建第一个通行密钥(主机用)。仅限账户创建后一天内、Google 登录后 15 分钟内。",
    },
    "tips.s_passkey_web_add": {
      ja: "今のパスキーで確かめてから、この端末のパスキー(ホスト用)を足します。登録すると全部の端末に知らせが届きます。",
      en: "Confirms with a passkey you have, then adds one for this device (host). All your devices are told.",
      "zh-CN": "先用已有的通行密钥确认,再为此设备添加通行密钥(主机用)。注册后会通知你的所有设备。",
    },
    "tips.s_box_view_request": {
      ja: "申請ページを別のタブで開きます。相手を選んで箱のブラウザを使わせてもらうよう頼み、許可が出たらそのページの「開く」から入れます。",
      en: "Opens a page in a new tab where you can ask to use someone else's Email box browser. Pick a person and send the request. When they allow it, use Open on that page.",
      "zh-CN": "在新标签页打开申请使用他人 Email 箱浏览器的页面。选择对方并发送请求。对方同意后，可在该页点击“打开”。",
    },
    "tips.s_try": {
      ja: "試す: 今の速さと声で、短い文を読み上げます。",
      en: "Try: reads a short sentence with the current speed and voice.",
      "zh-CN": "试听:用当前速度和声音朗读一句短文。",
    },
    "tips.s_voice": {
      ja: "この言語を読み上げる声です。「試す」で聞けます。",
      en: "The voice that reads this language. “Try” plays it.",
      "zh-CN": "朗读此语言的声音。可用“试听”试听。",
    },
    "tips.search_full": {
      ja: "全文で探す: 自分の会話の中身から探します(空白で区切ると、すべてを含むもの)。見つけた発言を押すと、そこを開きます。",
      en: "Full text: searches your chats' contents (words separated by spaces must all be there). Press a hit to open the chat at that message.",
      "zh-CN": "全文搜索:在自己的聊天内容中搜索(用空格分隔表示全部包含)。点按结果即在该条发言处打开聊天。",
    },
    "tips.search_go": {
      ja: "検索: 欄の言葉で探します。",
      en: "Search: looks for the words in the field.",
      "zh-CN": "搜索:按输入栏中的词搜索。",
    },
    "tips.search_input": {
      ja: "探す言葉を打つ欄です。Enter か「検索」で探します。",
      en: "Type what to search for. Enter or “Search” runs it.",
      "zh-CN": "输入要搜索的词。按 Enter 或“搜索”执行。",
    },
    "tips.search_name": {
      ja: "名前で探す: 枝・チャット・シェル・フォルダの名前から、打つそばから絞ります。",
      en: "Search by name: narrows branches, chats, shells and folders by name as you type.",
      "zh-CN": "按名称搜索:输入时即按分支、对话/Shell和文件夹的名称筛选。",
    },
    "tips.session_meta": {
      ja: "作った時刻と、動く場所・作業ディレクトリ・共有した人・連携の相手と残り時間・作ったチャットなどです。",
      en: "When it was made, and where it runs, its working directory, who shared it, its linked chat and the time left, who made it ...",
      "zh-CN": "创建时间,以及运行位置、工作目录、共享者、连接的对话及剩余时间、由谁创建等。",
    },
    "tips.session_name": {
      ja: "チャットの名前。押すと開きます(Ctrl・中ボタンで別のタブに)。",
      en: "The chat's name. Press to open it (Ctrl or the middle button: in another tab).",
      "zh-CN": "对话的名称。点按打开聊天(Ctrl 或鼠标中键:在新标签页中打开)。",
    },
    "tips.shared_toggle": {
      ja: "▶ 🧑‍🤝‍🧑 共有されたもの: 押すと開く(▼)・閉じる(▶)。ほかの人があなたに共有したチャットを持ち主ごとに、あなたが人に共有しているものを「📁 自分が共有したもの」に見ます。括弧の数は両方を合わせた数。",
      en: "Open or close Shared with me: chats others have shared with you, by owner, and yours you share with others under “📁 Shared by me”. The number counts both.",
      "zh-CN": "打开或关闭“共享给我的”:别人共享给你的对话按所有者分组,你共享给别人的在“📁 我共享的”中。括号中是两者合计。",
    },
    "tips.shared_mine": {
      ja: "📁 自分が共有したもの: あなたが人に共有しているチャットです(1件ずつの共有と、共有中のフォルダに入っているもの)。押すと開く・閉じる。各行の ☰ の共有の欄から外せます。",
      en: "📁 Shared by me: your chats you share with others (one by one, or in a shared folder). Press to open or close. Take a share off in the row's ☰ sharing section.",
      "zh-CN": "📁 我共享的:你共享给别人的对话(单个共享,或在共享文件夹中的)。点按展开或折叠。可在行的 ☰ 的共享栏中取消。",
    },
    "tips.shared_to": {
      ja: "共有の相手と権限: 名前か全員、閲覧のみか共同作業。フォルダで共有しているものはそのフォルダの名前も出ます。",
      en: "Shared with whom and how: a name or everyone, read-only or co-working; a share by a folder names the folder.",
      "zh-CN": "共享对象与权限:姓名或所有人,只读或协作;通过文件夹共享的会注明文件夹名。",
    },
    "tips.shared_mail_cowork": {
      ja: "📨 箱を共同作業で共有中: 新着の箱のチャットを人と共同作業で共有しています。相手の番では箱の中身は読めませんが、要らなくなったら ☰ の共有の欄から外してください。",
      en: "📨 Box co-worked: an Email box chat shared for co-working. In their turn the box's contents cannot be read; take the share off in ☰ when it is no longer needed.",
      "zh-CN": "📨 邮箱正在协作共享:新邮件箱的对话以协作方式共享给他人。对方的回合中无法读取箱内内容;不再需要时请在 ☰ 的共享栏中取消。",
    },
    "tips.st_child": {
      ja: "この下のディレクトリを開きます(選ぶとそこへ入ります)。",
      en: "Opens a directory under this one (choosing it goes in).",
      "zh-CN": "打开此目录下的子目录(选择即进入)。",
    },
    "tips.st_close": {
      ja: "✕ 閉じる: 何も作らずに始める画面を閉じます(戻るボタンも同じ)。",
      en: "✕ Close: closes the start screen without making anything (Back does the same).",
      "zh-CN": "✕ 关闭:不创建任何内容,关闭开始画面(返回键也一样)。",
    },
    "tips.st_create": {
      ja: "始める: 選んだもので新しいチャットを作り、開きます。",
      en: "Start: makes the new chat as chosen and opens it.",
      "zh-CN": "开始:按所选内容创建新对话并打开其聊天。",
    },
    "tips.st_crumb": {
      ja: "作業ディレクトリ: チャットが始まる場所です。下で1段ずつ選びます。",
      en: "The working directory: where the chat starts. Pick it one level at a time below.",
      "zh-CN": "工作目录:对话开始的位置。在下方逐级选择。",
    },
    "tips.st_drive": {
      ja: "ドライブ・フォルダを選びます(Windows のマシン)。",
      en: "Choose a drive or folder (Windows machines).",
      "zh-CN": "选择驱动器或文件夹(Windows 机器)。",
    },
    "tips.st_kind": {
      ja: "何を動かすか: Claude・Codex・Shell(コマンドだけ)・Agent。",
      en: "What to run: Claude, Codex, Shell (commands only) or Agent.",
      "zh-CN": "运行什么:Claude、Codex、Shell(仅命令)或 Agent。",
    },
    "tips.st_label": {
      ja: "新しいチャットの名前(書かなくてもよい)。後で 🏷️ で変えられます。",
      en: "The new chat's name (optional). 🏷️ changes it later.",
      "zh-CN": "新对话的名称(可不填)。之后可用 🏷️ 更改。",
    },
    "tips.st_link": {
      ja: "結びつける: 始めるチャットを、上に書いた枝(やチャット)に結びます。外すと結ばずに始めます。",
      en: "Tie it: ties the new chat to the branch (or chat) named above. Untick to start without tying.",
      "zh-CN": "关联:把新对话关联到上面所写的分支(或对话)。取消勾选则不关联直接开始。",
    },
    "tips.st_machine": {
      ja: "どのマシンで始めるかを選びます。",
      en: "Which machine to start on.",
      "zh-CN": "选择在哪台机器上开始。",
    },
    "tips.st_new_dir": {
      ja: "＋ ここに新しいディレクトリを作ります(名前を聞きます)。",
      en: "＋ Makes a new directory here (asks its name).",
      "zh-CN": "＋ 在此新建目录(会询问名称)。",
    },
    "tips.st_place": {
      ja: "📍 置く場所: 新しいチャットを入れるフォルダか、受け持つ仕事の木の枝です。",
      en: "📍 Where to put it: the folder the new chat goes in, or the work tree branch it takes on.",
      "zh-CN": "📍 放置位置:新对话放入的文件夹,或它负责的工作树分支。",
    },
    "tips.st_preset": {
      ja: "このマシンで始めるものを選びます。",
      en: "What to start on this machine.",
      "zh-CN": "选择在此机器上启动的内容。",
    },
    "tips.st_resume": {
      ja: "⏱ 続きから: 新規か、このディレクトリで前にした Claude の会話の続きかを選びます。",
      en: "⏱ Continue: start new, or continue an earlier Claude conversation in this directory.",
      "zh-CN": "⏱ 继续:新建,或继续此目录中以前的 Claude 对话。",
    },
    "tips.st_skip": {
      ja: "AI の操作をいちいち確認しない: 入れておくと AI はコマンドやファイルの変更を聞かずに進めます。外すと、そのたびに許可のカードが出ます。",
      en: "Don't confirm each AI action: on, the AI runs commands and changes files without asking; off, a permission card comes up each time.",
      "zh-CN": "不逐一确认 AI 的操作:开启时 AI 不询问即执行命令和修改文件;关闭时每次都会出现许可卡片。",
    },
    "tips.st_up": {
      ja: "↑ 上のディレクトリへ移ります。",
      en: "↑ Moves up one directory.",
      "zh-CN": "↑ 移到上一级目录。",
    },
    "tips.st_where": {
      ja: "どこで動かすか: devbox(あなたの作業箱)・mailbox・ホスト(箱の外、パスキーが要る)・座のマシンなど。",
      en: "Where to run it: your devbox (work box), the mailbox, the host (outside the boxes, needs the passkey), a lab machine ...",
      "zh-CN": "在哪里运行:devbox(你的工作箱)、mailbox、主机(箱子外,需要通行密钥)、座里的机器等。",
    },
    "tips.tab_ext": {
      ja: "{name}: 拡張のタブです。押すとその画面に移ります。",
      en: "{name}: an extension's tab. Press to go to its screen.",
      "zh-CN": "{name}:扩展的标签页。点按即进入该画面。",
    },
    "tips.tab_settings": {
      ja: "設定のタブ: 表示言語・AI のログイン・読み上げと音声・通知・アカウントを見て変えます。",
      en: "The Settings tab: the display language, AI logins, reading aloud and voice, notifications, the account.",
      "zh-CN": "设置标签页:查看和更改显示语言、AI 登录、朗读与语音、通知、账户。",
    },
    "tips.tab_work": {
      ja: "仕事のタブ: チャット・シェル・フォルダ・仕事の木を見ます(木・番ごと・週・利用の4つの見方)。数は、あなたの番のチャットとシェルの数です。",
      en: "The Work tab: chats and shells, folders and work trees, seen four ways (tree, by turn, week, usage). The number is how many chats and shells it is your turn for.",
      "zh-CN": "工作标签页:查看对话/Shell、文件夹和工作树(树、按轮次、周、用量四种视图)。数字是轮到你的对话/Shell数。",
    },
    "tips.tips": {
      ja: "ⓘ 説明を見る: 押している間は、ボタンや印を押すと操作はせずに、その説明だけが下に出ます。もう一度押すか Esc で終わります。",
      en: "ⓘ Explain: while it is on, pressing a button or a mark only shows what it is, below, and does nothing. Press it again or Esc to end.",
      "zh-CN": "ⓘ 查看说明:开启期间,点按按钮或标记只会在下方显示说明,不执行操作。再点一次或按 Esc 结束。",
    },
    "tips.tm_chain": {
      ja: "⛓ 止めているものを見る: この仕事の下の開いている枝を、何が何を待っているかの鎖で見せます。",
      en: "⛓ See what holds it up: shows the open branches under it as chains of what waits for what.",
      "zh-CN": "⛓ 查看阻碍:以“谁在等谁”的链条显示其下未完成的分支。",
    },
    "tips.tm_child": {
      ja: "🌳 枝を作る: この下に枝を足します。題を書くか、GitHub の issue と結びます。",
      en: "🌳 Make a branch: adds a branch under this one, by a title or tied to a GitHub issue.",
      "zh-CN": "🌳 创建分支:在此下添加分支,写标题或关联 GitHub issue。",
    },
    "tips.tm_done": {
      ja: "✓ 済みにする: この枝(と下の枝)を済みにして閉じます。8 秒は取り消す・Ctrl+Z で戻せ、後でも ↺ で開き直せます。",
      en: "✓ Mark done: closes this branch (and those under it) as done. Undo or Ctrl+Z for 8 seconds; ↺ reopens it later.",
      "zh-CN": "✓ 标记完成:将此分支(及其下级)标记为完成并关闭。8 秒内可撤销或 Ctrl+Z,之后也可用 ↺ 重新打开。",
    },
    "tips.tm_field": {
      ja: "ここに書いて Enter で決めます(Esc でやめる)。",
      en: "Type here and press Enter to apply (Esc cancels).",
      "zh-CN": "在此输入后按 Enter 确定(Esc 取消)。",
    },
    "tips.tm_folder": {
      ja: "📁 置くフォルダ: この木(根)を一覧のどのフォルダに出すかを選びます(人ごとの置き場所)。",
      en: "📁 Folder to put it in: which folder of the list this tree (its root) shows in (each person's own).",
      "zh-CN": "📁 放入的文件夹:选择这棵树(根)显示在列表的哪个文件夹中(每人各自设置)。",
    },
    "tips.tm_held": {
      ja: "🕘 受け持ったチャット: この枝を受け持ったチャットの記録です。開く・直しを頼むができます。",
      en: "🕘 Chats that held it: the record of chats that held this branch; open one or ask it to fix something.",
      "zh-CN": "🕘 负责过的对话:负责过此分支的对话记录;可以打开或请它修改。",
    },
    "tips.tm_issue": {
      ja: "⚖️ 論点を開く: この論点の画面(意見・決まったこと)を開きます。",
      en: "⚖️ Open the issue: opens its screen (opinions, what was decided).",
      "zh-CN": "⚖️ 打开议题:打开该议题画面(意见、决定)。",
    },
    "tips.tm_meet": {
      ja: "🎤 発表する: この枝を研究室の会議の発表の順番に入れます。",
      en: "🎤 Present: puts this branch into the lab meeting's presentation order.",
      "zh-CN": "🎤 做报告:把此分支加入研究室会议的报告顺序。",
    },
    "tips.tm_newissue": {
      ja: "⚖️ 論点を作る: 決めること(論点)をこの下に作ります。題と決める人を書き、意見を集めて決めます。",
      en: "⚖️ Make an issue: makes something to decide (an issue) under this branch; write its title and who decides, then gather opinions.",
      "zh-CN": "⚖️ 创建议题:在此下创建要决定的事项(议题);写标题和决定人,然后收集意见。",
    },
    "tips.tm_ref": {
      ja: "💬 参照: この枝のチャットの会話を、写しとして読めるようにします(元のチャットには書き込みません)。",
      en: "💬 Reference: lets you read this branch's chat's conversation as a copy (nothing is written to it).",
      "zh-CN": "💬 参考:以副本形式阅读此分支对话的对话(不会写入原对话)。",
    },
    "tips.tm_rename": {
      ja: "🏷️ 名前を変更: この枝の題を変えます(作った人と書ける人)。",
      en: "🏷️ Rename: changes this branch's title (its maker and those who can write).",
      "zh-CN": "🏷️ 重命名:更改此分支的标题(创建者和可编辑的人)。",
    },
    "tips.tm_reopen": {
      ja: "↺ 開き直す: 済んだ枝をもう一度開きます(閉じた枝を開くのは人のこの操作だけです)。",
      en: "↺ Reopen: opens a finished branch again (only a person's press reopens a closed branch).",
      "zh-CN": "↺ 重新打开:再次打开已完成的分支(只有人的这个操作能重新打开已关闭的分支)。",
    },
    "tips.tm_resync": {
      ja: "↻ GitHub から読み直す: 結んだリポジトリの issue を読み直し、枝を合わせます。",
      en: "↻ Read GitHub again: reads the tied repository's issues again and updates the branches.",
      "zh-CN": "↻ 从 GitHub 重新读取:重新读取关联仓库的 issue 并更新分支。",
    },
    "tips.tm_share": {
      ja: "🧑‍🤝‍🧑 共有: この木を見られる人(自分だけ・研究室)と、書ける人を選びます(根で決め、下の枝も同じ)。",
      en: "🧑‍🤝‍🧑 Share: choose who can see this tree (only you, or the lab) and who can write (set at the root; the branches follow).",
      "zh-CN": "🧑‍🤝‍🧑 共享:选择谁能看这棵树(仅自己或研究室)以及谁能编辑(在根上设置,下级分支相同)。",
    },
    "tips.tm_source": {
      ja: "📜 元のチャット: この枝の仕事を前にしたチャットです(過去の仕事から木を組み立てたときに付く)。押すと名前が出て、あなたのチャットなら「開く」でそのチャットへ。結んではいないので、そのチャットの番は動きません。",
      en: "📜 The chat it came from: the chat that did this work before (set when a tree is put together from past work). Press to see its name; if it is yours, Open goes to its chat. It is not tied, so that chat's turn does not move.",
      "zh-CN": "📜 原来的对话:之前做这项工作的对话(从过去的工作组装树时附上)。点按显示名称;若是你的对话,可用“打开”进入其聊天。并未关联,所以该对话的轮次不会变。",
    },
    "tips.tm_start": {
      ja: "🤖 チャットを始める: この枝の仕事をするチャットを始める画面を開きます。始めたチャットがこの枝の担当になります(もう担当がいれば下に枝を作って)。",
      en: "🤖 Start a chat: opens the start screen for a chat that works on this branch. It becomes the lead (or, if there is one, takes a new branch under it).",
      "zh-CN": "🤖 开始对话:打开开始画面,创建处理此分支的对话。它会成为负责(若已有负责,则在下面新建分支)。",
    },
    "tips.tm_take": {
      ja: "🤛 引き取る: ほかの人が持っているこの枝を、あなたの新しいチャットで受け持ちます。↩ で取り消せます。",
      en: "🤛 Take it on: holds this branch someone else has with a new chat of your own. ↩ undoes it.",
      "zh-CN": "🤛 接手:用你自己的新对话负责别人持有的这个分支。可用 ↩ 撤销。",
    },
    "tips.tm_unhelp": {
      ja: "🐝 協力をやめる: このチャットを担当の手伝いから外します。talkto の接続も切れます。",
      en: "🐝 Stop helping: removes this chat from helping the lead; their talkto connection ends too.",
      "zh-CN": "🐝 停止协助:让此对话不再协助负责对话;talkto 的连接也会断开。",
    },
    "tips.tm_unlead": {
      ja: "🧭 担当を外す: このチャットをこの枝の担当から外します(確かめてから)。チャットはフォルダに戻ります。",
      en: "🧭 Take the lead off: removes the chat as this branch's lead (after a confirmation); the chat goes back to its folder.",
      "zh-CN": "🧭 取消负责:让该对话不再负责此分支(确认后);对话回到其文件夹。",
    },
    "tips.tm_untake": {
      ja: "↩ 引き取りを取り消す: 引き取る前に戻します(担当・番も)。",
      en: "↩ Undo taking it on: back to how it was before (its lead and turn too).",
      "zh-CN": "↩ 撤销接手:恢复到接手之前(负责和轮次也一并恢复)。",
    },
    "tips.tm_when": {
      ja: "この枝を作った・最後に動いた時刻です。",
      en: "When this branch was made and last moved.",
      "zh-CN": "此分支的创建时间和最后变动时间。",
    },
    "tips.tmux_attach": {
      ja: "選んでいるマシンの tmux セッションを探します。選ぶと AI座 のシェルとして取り込めます。閲覧専用のものはチャットで見られます。",
      en: "Finds tmux sessions on the selected machine. Pick one to attach it to AI座. Read-only sessions can be viewed in a chat.",
      "zh-CN": "查找所选机器上的 tmux 会话。选择一个即可接入 AI座。只读会话可以在聊天中查看。",
    },
    "tips.todo_badge": {
      ja: "あなたの番(と、期限の来た寝かせ)のチャットの数です。🙋 番ごとで一覧できます。",
      en: "How many chats it is your turn for (and snoozes that are due). 🙋 By turn lists them.",
      "zh-CN": "轮到你的(以及搁置已到期的)对话数。可在 🙋 按轮次中查看。",
    },
    "tips.top_more": {
      ja: "☰ フォルダの外(一覧のいちばん上)に作るメニューを開きます: チャット・フォルダ・仕事の木。作業ディレクトリも決められます。",
      en: "☰ opens the menu for making things outside any folder (at the top of the list): a chat, a folder, a work tree. The working directory can be set here too.",
      "zh-CN": "☰ 打开在文件夹之外(列表最上层)创建的菜单:对话、文件夹、工作树。也可以设置工作目录。",
    },
    "tips.top_workdir": {
      ja: "作業ディレクトリを設定: フォルダの外で作るチャットとシェル(と、自分のディレクトリが無いフォルダ)が始まるディレクトリを、~/sandhome の下で決めます。",
      en: "Set the working directory: where chats and shells made outside any folder (and folders without their own) start, under ~/sandhome.",
      "zh-CN": "设置工作目录:决定在文件夹之外创建的对话/Shell(以及没有自己目录的文件夹)从 ~/sandhome 下的哪个目录开始。",
    },
    "tips.tree_arrange": {
      ja: "↕ 並べ替え: ⠿ を出して、枝の順番や親をドラッグで変えます。もう一度押すと終わります。",
      en: "↕ Arrange: shows ⠿ so branches can be dragged to change their order or parent. Press again to end.",
      "zh-CN": "↕ 排序:显示 ⠿,可拖动分支改变顺序或父节点。再点一次结束。",
    },
    "tips.tree_back": {
      ja: "← 木に戻る: 🌳 木の見方に戻ります。",
      en: "← Back to the tree: returns to the 🌳 Tree view.",
      "zh-CN": "← 返回树:回到 🌳 树视图。",
    },
    "tips.tree_cost": {
      ja: "この枝の担当のチャットが使った費用の見込みです(API の定価で数えたもの)。",
      en: "An estimate of what the leading chat used (counted at the API's list prices).",
      "zh-CN": "此分支负责对话的费用估算(按 API 标价计算)。",
    },
    "tips.tree_count": {
      ja: "下の枝の数え: 済んだ数/全部、それぞれの番の数(🙋 あなた・🤖 AI・💤 寝かせ・✉ 待ち)と、使った費用の見込み。",
      en: "The branches under it: done / all, how many are at each turn (🙋 you, 🤖 AI, 💤 snoozed, ✉ waiting), and an estimate of the cost.",
      "zh-CN": "下级分支的统计:已完成/全部、各轮次的数量(🙋 你、🤖 AI、💤 搁置、✉ 等待)以及费用估算。",
    },
    "tips.tree_date": {
      ja: "この枝を作った日です({d})。",
      en: "The day this branch was made ({d}).",
      "zh-CN": "创建此分支的日期({d})。",
    },
    "tips.tree_desk": {
      ja: "📮 窓口に届いた不具合・要望から作った枝です(送った場所と時刻)。",
      en: "📮 A branch made from a report sent to the desk (where it came from and when).",
      "zh-CN": "📮 由发送到窗口的问题或需求创建的分支(来源和时间)。",
    },
    "tips.tree_discord": {
      ja: "Discord で話す: この枝の話し合いの場(Discord のスレッド)を開きます。",
      en: "Talk on Discord: opens this branch's discussion (a Discord thread).",
      "zh-CN": "在 Discord 上讨论:打开此分支的讨论区(Discord 话题)。",
    },
    "tips.tree_done_branches": {
      ja: "済んだ枝の数です。押すと済んだ枝も出します。",
      en: "How many branches are finished. Press to show them too.",
      "zh-CN": "已完成分支的数量。点按也显示它们。",
    },
    "tips.tree_done_fold": {
      ja: "済んだもの(枝・引き継ぎ)をたたんだ行です。押すと開く・閉じる。",
      en: "A row folding finished things (branches, handoffs). Press to open or close.",
      "zh-CN": "折叠已完成内容(分支、交接)的行。点按展开或折叠。",
    },
    "tips.tree_filter": {
      ja: "{what}: 木に出す枝を絞ります(全部・あなたの番・3日以上止まっている)。",
      en: "{what}: narrows the branches shown (all, your turn, stalled for 3 days or more).",
      "zh-CN": "{what}:筛选显示的分支(全部、轮到你、停滞 3 天以上)。",
    },
    "tips.tree_grip": {
      ja: "⠿ をつまんでドラッグすると、枝の順番や親を変えられます(↕ の間だけ出ます)。焦点を当てて ↑↓ でも兄弟の中で1つ動きます。",
      en: "Drag ⠿ to change a branch's order or its parent (shown only while ↕ is on). With the focus on it, ↑↓ moves it one place among its siblings.",
      "zh-CN": "拖动 ⠿ 可改变分支的顺序或父节点(仅在 ↕ 打开时显示)。聚焦后按 ↑↓ 可在同级中移动一位。",
    },
    "tips.tree_handoff": {
      ja: "→ この枝の仕事を引き継いだチャットの名前です。",
      en: "→ The name of the chat this branch's work was handed to.",
      "zh-CN": "→ 接手此分支工作的对话名称。",
    },
    "tips.tree_handoffs": {
      ja: "🔁 済んだ引き継ぎをまとめたものです。押すと開く・閉じる。",
      en: "🔁 The finished handoffs, folded together. Press to open or close.",
      "zh-CN": "🔁 已完成的交接汇总。点按展开或折叠。",
    },
    "tips.tree_held_last": {
      ja: "🕘 この枝を最後に受け持ったチャットです。メニュー ☰ の 🕘 で開いたり、直しを頼んだりできます。",
      en: "🕘 The chat that last held this branch. 🕘 in the menu ☰ opens it or asks it to fix something.",
      "zh-CN": "🕘 最后负责此分支的对话。可在菜单 ☰ 的 🕘 中打开它或请它修改。",
    },
    "tips.tree_holder": {
      ja: "この枝を今持っている人・チャットです。",
      en: "Who or which chat holds this branch now.",
      "zh-CN": "现在持有此分支的人或对话。",
    },
    "tips.tree_issue": {
      ja: "⚖️ 論点: 決めることと、決める人・期限・意見の集まり具合です。押すと論点の画面を開きます。",
      en: "⚖️ An issue: what is to be decided, who decides, the due date and how the opinions stand. Press to open it.",
      "zh-CN": "⚖️ 议题:要决定的事项、决定人、期限和意见收集情况。点按打开议题画面。",
    },
    "tips.tree_issue_link": {
      ja: "この枝の GitHub の issue。押すと新しいタブで開きます。",
      en: "This branch's GitHub issue. Press to open it in a new tab.",
      "zh-CN": "此分支的 GitHub issue。点按在新标签页中打开。",
    },
    "tips.tree_later": {
      ja: "🗓 予定 N 件: だれも受け持っていない開いた枝(担当がいない・作ったチャットが済みやアーカイブ・14日動きが無い)をまとめた行です。押すと開いて見え、もう一度押すとたたみます。枝は閉じていません。だれかが link すれば普通の枝に戻ります。",
      en: "🗓 N planned: the open branches no one holds (no lead, the chat that made them finished or archived, or 14 days still), folded into one row. Press to show them, again to fold. They are not closed; when someone links one it is an ordinary branch again.",
      "zh-CN": "🗓 计划 N 项:把无人负责的未完成分支(没有负责对话、创建它的对话已完成或归档、或 14 天无变化)收在一行。点按展开查看,再点按收起。这些分支并未关闭;有人 link 后就恢复为普通分支。",
    },
    "tips.tree_leaf": {
      ja: "この枝の下に枝はありません(開閉するものがありません)。",
      en: "This branch has no branches under it (nothing to fold).",
      "zh-CN": "此分支下没有分支(没有可展开的)。",
    },
    "tips.tree_lock": {
      ja: "🔒: この木はだれとも共有していません(あなただけに見えます)。根のメニュー ☰ の「共有」で見せる人を選べます。",
      en: "🔒: this tree is shared with no one (only you see it). Choose who sees it with “Share” in the root's menu ☰.",
      "zh-CN": "🔒:这棵树没有共享给任何人(只有你能看到)。可在根的菜单 ☰ 的“共享”中选择给谁看。",
    },
    "tips.tree_owner": {
      ja: "この枝を作った人です(あなたのものでない枝)。",
      en: "Who made this branch (not yours).",
      "zh-CN": "创建此分支的人(不是你的分支)。",
    },
    "tips.tree_path": {
      ja: "この枝が木のどこにあるか(上の枝の題)です。",
      en: "Where this branch is in its tree (the titles above it).",
      "zh-CN": "此分支在树中的位置(上级分支的标题)。",
    },
    "tips.tree_pen": {
      ja: "メニュー ☰: この枝の操作のメニューを開きます。チャットを作る・枝を作る・済みにする・共有・名前を変更などがあります。",
      en: "Menu ☰: opens this branch's menu: make a chat, make a branch, mark done, share, rename and more.",
      "zh-CN": "菜单 ☰:打开此分支的操作菜单:创建对话、创建分支、标记完成、共享、重命名等。",
    },
    "tips.tree_planned": {
      ja: "予定の枝(薄い字): それを作ったチャットの予定で、まだだれも手を付けていません。そのチャット(やほかのチャット)が link すると担当が付き、普通の濃さになります。",
      en: "A planned branch (faint): a plan of the chat that made it, not yet taken on. When that chat (or another) links it, it gets a lead and shows as usual.",
      "zh-CN": "计划分支(浅色字):创建它的对话的计划,尚无人着手。该对话(或其他对话)link 后就有了负责对话,恢复正常显示。",
    },
    "tips.tree_repo": {
      ja: "この枝が結ばれている GitHub のリポジトリです。メニュー ☰ の ↻ で読み直せます。",
      en: "The GitHub repository this branch is tied to. ↻ in the menu ☰ reads it again.",
      "zh-CN": "此分支关联的 GitHub 仓库。可用菜单 ☰ 中的 ↻ 重新读取。",
    },
    "tips.rel_tog": {
      ja: "› このチャットの協力・子・連携を開く(一段下げて下に並べる)/閉じる。",
      en: "› Open (or close) this chat's helpers, children and links, a step in under it.",
      "zh-CN": "› 展开(或收起)这个对话的协助、子对话和连接,缩进一级显示在下方。",
    },
    "tips.tree_role_helper": {
      ja: "🐝 協力: 担当の手伝いをするチャットです。担当と期限なしで talkto で送り合えます。",
      en: "🐝 Helper: a chat helping the lead; the two can talkto each other with no time limit.",
      "zh-CN": "🐝 协助:协助负责对话的对话;双方可以无期限地用 talkto 互相发送。",
    },
    "tips.tree_role_lead": {
      ja: "🧭 担当: この枝の仕事を受け持つチャットです(🐝 の数は手伝いのチャット)。押すと手伝いを開く・閉じる。",
      en: "🧭 Lead: the chat in charge of this branch (🐝 counts its helpers). Press to show or hide the helpers.",
      "zh-CN": "🧭 负责:负责此分支工作的对话(🐝 是协助对话数)。点按显示或隐藏协助。",
    },
    "tips.tree_role_spawn": {
      ja: "⤵︎ 子: 担当の AI が作らせた子のチャットです(担当の手伝い)。",
      en: "⤵︎ Child: a chat the leading AI had made (a helper of the lead).",
      "zh-CN": "⤵︎ 子:负责的 AI 创建的子对话(负责对话的协助)。",
    },
    "tips.tree_root_tog": {
      ja: "木の根の 🌳 と開閉の印。押すと、閉じる → 開く → 済んだ枝も出す、の順に変わります(このブラウザに残ります)。",
      en: "The tree's root 🌳 and its fold mark. Each press goes closed → open → finished branches shown too (this browser remembers it).",
      "zh-CN": "树根的 🌳 和展开标记。每点一次按 关闭 → 展开 → 也显示已完成分支 的顺序切换(此浏览器会记住)。",
    },
    "tips.tree_row": {
      ja: "仕事の木の枝(1つの仕事)。操作は右のメニュー ☰ から。",
      en: "A branch of a work tree (one job). Its actions are in the menu ☰ on the right.",
      "zh-CN": "工作树的分支(一项工作)。操作在右侧的菜单 ☰ 中。",
    },
    "tips.tree_row_fold": {
      ja: "仕事の木の枝。押すと下の枝を開く・閉じる。操作は右のメニュー ☰ から。",
      en: "A branch of a work tree. Press to open or close the branches under it; its actions are in the menu ☰ on the right.",
      "zh-CN": "工作树的分支。点按展开或折叠下级分支;操作在右侧的菜单 ☰ 中。",
    },
    "tips.tree_said_done": {
      ja: "担当のチャットは済みと言って止まりました。中身を確かめて、メニュー ☰ の ✓ 済みにしてください。",
      en: "The leading chat said it was done and stopped. Check the work, then mark it ✓ done from the menu ☰.",
      "zh-CN": "负责的对话表示已完成并停止。请确认内容后,在菜单 ☰ 中标记 ✓ 完成。",
    },
    "tips.tree_session_now": {
      ja: "この枝を持っているチャットの今の状態です。",
      en: "What the chat holding this branch is doing now.",
      "zh-CN": "持有此分支的对话的当前状态。",
    },
    "tips.tree_show_in_tree": {
      ja: "🌳 木で見る: この枝を 🌳 木の見方で、祖先を開いて見せます。",
      en: "🌳 Show in the tree: shows this branch in the 🌳 Tree view, its ancestors opened.",
      "zh-CN": "🌳 在树中查看:在 🌳 树视图中显示此分支,并展开其上级。",
    },
    "tips.tree_stale": {
      ja: "この枝の番が、この日数動いていません。担当のチャットを開いて様子を見るか、番を動かしてください。",
      en: "This branch's turn has not moved for this many days. Open its chat to see, or move the turn.",
      "zh-CN": "此分支的轮次已有这么多天没有变化。请打开其对话查看,或推进轮次。",
    },
    "tips.tree_team": {
      ja: "🧭 担当と 🐝 協力: この枝を受け持つチャットと、その手伝いのチャットです。",
      en: "🧭 Lead and 🐝 helpers: the chat that leads this branch and the chats helping it.",
      "zh-CN": "🧭 负责与 🐝 协助:负责此分支的对话及协助它的对话。",
    },
    "tips.tree_title": {
      ja: "枝の題(木の1つの仕事)。操作は右のメニュー ☰ から。チャットを結ぶと、押してそのチャットを開けます。",
      en: "The branch's title (one job in the tree). Its actions are in the menu ☰ on the right; once a chat is tied to it, pressing opens that chat.",
      "zh-CN": "分支的标题(树中的一项工作)。操作在右侧的菜单 ☰ 中;关联对话后,点按即可打开该聊天。",
    },
    "tips.tree_title_fold": {
      ja: "枝の題。押すと、下の枝を開く・閉じる。操作は右のメニュー ☰ から。",
      en: "The branch's title. Press to open or close the branches under it; its actions are in the menu ☰ on the right.",
      "zh-CN": "分支的标题。点按展开或折叠下面的分支;操作在右侧的菜单 ☰ 中。",
    },
    "tips.tree_title_issue": {
      ja: "枝の題。押すと、この枝の GitHub の issue を新しいタブで開きます。",
      en: "The branch's title. Press to open its GitHub issue in a new tab.",
      "zh-CN": "分支的标题。点按在新标签页中打开其 GitHub issue。",
    },
    "tips.tree_title_session": {
      ja: "枝の題。押すと、この枝を担当しているチャットを開きます。",
      en: "The branch's title. Press to open the chat that leads it.",
      "zh-CN": "分支的标题。点按打开负责此分支的对话的聊天。",
    },
    "tips.tree_tog": {
      ja: "開閉の印(▶ 閉じている・▼ 開いている・▽ 済んだ枝も出している)。押すと順に変わります。",
      en: "The fold mark (▶ closed, ▼ open, ▽ finished branches shown too). Each press moves to the next.",
      "zh-CN": "展开标记(▶ 已折叠、▼ 已展开、▽ 也显示已完成分支)。每点一次切换到下一个。",
    },
    "tips.tree_translate": {
      ja: "訳と原文を切り替えます(題を別の言葉で書いた人がいるとき)。",
      en: "Switches between the translation and the original (when the title was written in another language).",
      "zh-CN": "在译文和原文之间切换(标题用其他语言写成时)。",
    },
    "tips.unlock_badge": {
      ja: "🔓 鍵が開いています: このブラウザで root・ホストのパスキーの解錠が効いている間に出ます。押すと今すぐ鍵を閉めます。",
      en: "🔓 Unlocked: shows while this browser's passkey unlock for root or the host is open. Press to lock it now.",
      "zh-CN": "🔓 已解锁:在此浏览器对 root 或主机的通行密钥解锁有效期间显示。点按立即上锁。",
    },
    "tips.usage_fold": {
      ja: "利用のまとまり。押すと開け閉めします(開けたものはこのブラウザが覚えます)。",
      en: "A part of the usage page. Tap to open or close it (this browser remembers which are open).",
      "zh-CN": "用量页面的一部分。点按展开或收起(本浏览器会记住哪些是展开的)。",
    },
    "tips.usage_person": {
      ja: "その人が送った数・作ったチャット・トークン・費用の見込みです。",
      en: "What that person sent, the chats they made, tokens and an estimated cost.",
      "zh-CN": "该人员的发送数、创建的对话、token 数和费用估算。",
    },
    "tips.search_mode_state": {
      ja: "状態: 今の番ごと(あなたの番・待ち・済み未確認)を、動いていない期間で絞って見せます。",
      en: "State: your turns, waits and unchecked finishes, filtered by how long they have been idle.",
      "zh-CN": "状态:按未动的时长筛选,显示轮次、等待和未确认的完成项。",
    },
    "tips.search_mode_name": {
      ja: "名前: 枝・チャット・シェル・フォルダを名前で探します。",
      en: "Names: finds branches, chats, shells and folders by name.",
      "zh-CN": "名称:按名称查找分支、对话、Shell 和文件夹。",
    },
    "tips.search_mode_work": {
      ja: "仕事: したことからチャットを探します。話し言葉のままで、近い順に1本1行で並びます。空なら最近終わった仕事です。",
      en: "Work: finds chats by what was done in them. Ask as you would say it; nearest first, one row per chat. Empty: work finished recently.",
      "zh-CN": "工作:按做过的事查找对话。可直接用口语提问,按相近程度排列,每个对话一行。留空则显示最近完成的工作。",
    },
    "tips.search_mode_full": {
      ja: "全文: 会話の中身を探します。見つけたものを押すとそこを開きます。",
      en: "Full text: searches the conversations' text. Press a result to open it.",
      "zh-CN": "全文:搜索聊天内容。点按结果即可打开。",
    },
    "tips.state_since": {
      ja: "いつから: 動いていない期間で絞ります(問わない・1日・3日・1週間)。",
      en: "Idle since: keeps only what has not moved for that long (any, 1 day, 3 days, 1 week).",
      "zh-CN": "多久未动:只显示未动超过该时长的项目(不限、1天、3天、1周)。",
    },
    "tips.turn_me": {
      ja: "あなたの番: 自分が持っている枝を出します。",
      en: "Your turn: the branches you hold.",
      "zh-CN": "轮到你:显示你负责的分支。",
    },
    "tips.turn_all": {
      ja: "皆の番: だれか人が持っている枝をすべて出します。",
      en: "Everyone's turn: every branch a person holds.",
      "zh-CN": "大家的轮次:显示所有人手上的分支。",
    },
    "tips.usage_tab_week": {
      ja: "週の流れ: 1週間に何が動いたかを木ごとに見ます。",
      en: "Weekly flow: what moved in a week, tree by tree.",
      "zh-CN": "每周动态:按树查看一周内的动态。",
    },
    "tips.usage_tab_machines": {
      ja: "マシン: マシンの黒板(だれが何に使っているか)を見ます。",
      en: "Machines: the blackboard of who uses which machine.",
      "zh-CN": "机器:查看机器黑板(谁在用哪台)。",
    },
    "tips.usage_tab_ai": {
      ja: "AI利用量: AI の使った量を週・木・人ごとに見ます。",
      en: "AI usage: how much AI was used, by week, tree and person.",
      "zh-CN": "AI 用量:按周、树和人查看 AI 的使用量。",
    },
    "tips.people_dot": {
      ja: "新着あり: 人の番に、まだ見ていない会議や論点の候補があります(会議が開催中の間は消えません)。",
      en: "New: 人の番 has a meeting or issue candidate you have not seen (it stays while a meeting is live).",
      "zh-CN": "有新内容:人的轮次里有未看过的会议或议题候选(会议进行中不会消失)。",
    },
    "tips.usage_span": {
      ja: "{what}: 利用を数える期間を選びます。",
      en: "{what}: chooses the period the usage is counted over.",
      "zh-CN": "{what}:选择统计用量的期间。",
    },
    "tips.usage_tree": {
      ja: "その木で、送った数・トークン・費用の見込み。押すと人ごと・枝ごとを開きます。",
      en: "For that tree: messages sent, tokens and an estimated cost. Press to open it by person and by branch.",
      "zh-CN": "该树的发送数、token 数和费用估算。点按按人和分支展开。",
    },
    "tips.usage_week": {
      ja: "その週(月曜から)です。右の棒は、その週に送った数です。",
      en: "The week (from Monday). The bar on its right is how many were sent that week.",
      "zh-CN": "该周(从周一开始)。右侧的条是该周发送的数量。",
    },
    "tips.usage_week_bar": {
      ja: "その週に送った数(全員)です。右は多く送った人。",
      en: "How many were sent that week (everyone). On the right, who sent the most.",
      "zh-CN": "该周发送的数量(所有人)。右侧是发送较多的人。",
    },
    "tips.view_ball": {
      ja: "🙋 番ごと: 開いている枝とチャットを、誰の番か(あなた・AI・寝かせ・済み)で分けて見ます。",
      en: "🙋 By turn: open branches and chats grouped by whose turn it is (yours, the AI's, snoozed, done).",
      "zh-CN": "🙋 按轮次:按轮到谁(你、AI、搁置、已完成)分组查看未完成的分支和对话。",
    },
    "tips.view_tree": {
      ja: "🌳 木: チャット・シェル・フォルダ・仕事の木を、置いた場所のまま並べて見ます(ふだんの一覧)。",
      en: "🌳 Tree: chats and shells, folders and work trees, where they were put (the usual list).",
      "zh-CN": "🌳 树:按放置的位置查看对话/Shell、文件夹和工作树(平常的列表)。",
    },
    "tips.view_usage": {
      ja: "📊 利用: 仕事ごと・週ごとに、送った数・トークン・費用を見ます。",
      en: "📊 Usage: messages sent, tokens and cost, by work and by week.",
      "zh-CN": "📊 用量:按工作和按周查看发送数、token 数和费用。",
    },
    "tips.voice_top": {
      ja: "読み上げ・音声モード: AI の返事を読み上げる・声で話しかける音声モードを入れたり切ったりするメニューを開きます。",
      en: "Read aloud and voice mode: opens a menu to turn reading the AI's replies aloud, and voice mode (speaking to it), on and off.",
      "zh-CN": "朗读与语音模式:打开菜单,开关朗读 AI 回复,以及用声音对话的语音模式。",
    },
    // tips-end
    "ask.btn": {
      ja: "AIに聞く",
      en: "Ask AI",
      "zh-CN": "向 AI 提问",
    },
    "ask.btn_title": {
      ja: "AIに聞く（本人だけに見える）",
      en: "Ask AI (only you can see it)",
      "zh-CN": "向 AI 提问（仅自己可见）",
    },
    "ask.placeholder": {
      ja: "AIに聞きたいことを書いて Enter",
      en: "Write a question for AI, then press Enter",
      "zh-CN": "输入想问 AI 的问题，然后按 Enter",
    },
    "ask.send": {
      ja: "AIに聞く",
      en: "Ask AI",
      "zh-CN": "向 AI 提问",
    },
    "ask.recent": {
      ja: "最近の未命名の質問（7日以内）",
      en: "Recent unnamed questions (last 7 days)",
      "zh-CN": "最近未命名的问题（7 天内）",
    },
    "ask.name_btn": {
      ja: "名前を付けて一覧へ",
      en: "Name it, into the list",
      "zh-CN": "命名并放入列表",
    },
    "ask.name_title": {
      ja: "名前を付けて一覧へ",
      en: "Name it, into the list",
      "zh-CN": "命名并放入列表",
    },
    "ask.name_for_tie": {
      ja: "接続する前に、名前を付けて一覧へ",
      en: "Name it into the list before connecting",
      "zh-CN": "连接前请先命名并放入列表",
    },
    "ask.named": {
      ja: "「{s}」を一覧に出しました",
      en: "“{s}” is in the list now",
      "zh-CN": "「{s}」已放入列表",
    },
    "tips.ask_btn": {
      ja: "「AIに聞く」を押すと入力欄が開きます。答えは出たそばから流れます。本人だけに見え、名前を付けるまで一覧には出ません。",
      en: "Ask AI opens a field for a question. The answer streams as it comes. Only you can see it, and it stays out of the list until named.",
      "zh-CN": "点击「向 AI 提问」打开输入栏，回答会边生成边显示。仅自己可见，命名前不进入列表。",
    },
    "tips.ask_send": {
      ja: "「AIに聞く」を押すと、入力した質問をAIに送ります。",
      en: "Ask AI sends the question you entered to AI.",
      "zh-CN": "点击「向 AI 提问」将输入的问题发送给 AI。",
    },
    "tips.ask_recent": {
      ja: "最近の未命名の質問です。押すと続きを開きます。7日たつとアーカイブします。",
      en: "Recent unnamed questions. Select one to continue. Questions are archived after 7 days.",
      "zh-CN": "最近未命名的问题。点击即可继续，7 天后归档。",
    },
    "tips.ask_name": {
      ja: "名前を付けると、いつものチャットとして一覧に出ます(状態の行・木の案内もそこから)。",
      en: "Named, it becomes an ordinary chat in the list (with its state line and the tree from then on).",
      "zh-CN": "命名后作为普通对话出现在列表中(此后有状态行和树)。",
    },
    "ui.pick_band": {
      ja: "{what}を選んでいます · {n} 件",
      en: "Picking {what} · {n}",
      "zh-CN": "正在选择{what} · {n} 项",
    },
    "ui.pick_end": {
      ja: "終わる",
      en: "Done",
      "zh-CN": "完成",
    },
    "ui.pick_figs": {
      ja: "発表で見せる図",
      en: "figures to show",
      "zh-CN": "展示的图",
    },
    "ui.pick_sessions": {
      ja: "まとめて扱うチャットとシェル(⠿ で動かす・メニューで全部に)",
      en: "chats and shells to handle together (⠿ moves them, the menu acts on all)",
      "zh-CN": "一起处理的对话/Shell(⠿ 移动,菜单对全部操作)",
    },
    "tree.pick_items": {
      ja: "まとめて扱う項目(⠿ で動かす・✎ で全部に)",
      en: "items to handle together (⠿ moves them, ✎ acts on all)",
      "zh-CN": "一起处理的项目(⠿ 移动,✎ 对全部操作)",
    },
    "tree.many_items": {
      ja: "{n} 件の項目",
      en: "{n} items",
      "zh-CN": "{n} 个项目",
    },
    "tree.many_done": {
      ja: "{n} 件に「{what}」をしました",
      en: "{what}: done for {n} items",
      "zh-CN": "已对 {n} 个项目执行「{what}」",
    },
    "tree.many_done_failed": {
      ja: "{n} 件に「{what}」をしました(失敗 {m} 件。選んだまま残しています)",
      en: "{what}: done for {n} items ({m} failed, still picked)",
      "zh-CN": "已对 {n} 个项目执行「{what}」(失败 {m} 个,仍保持选中)",
    },
    "tree.many_undone": {
      ja: "{n} 件の「{what}」を取り消しました",
      en: "{what}: taken back for {n} items",
      "zh-CN": "已撤销 {n} 个项目的「{what}」",
    },
    "tree.many_done_skipped": {
      ja: "開いた子が残る {n} 件は飛ばしました",
      en: "{n} with open branches left were skipped",
      "zh-CN": "跳过了仍有未完成子项的 {n} 个",
    },
    "tree.many_move": {
      ja: "移す",
      en: "Move",
      "zh-CN": "移动",
    },
    "tree.many_move_title": {
      ja: "{n} 件の項目を移す",
      en: "Move {n} items",
      "zh-CN": "移动 {n} 个项目",
    },
    "tree.many_move_to": {
      ja: "移す先(その下の最後へ、選んだ順に)",
      en: "Into (at the end, in their order)",
      "zh-CN": "移到(放在其下最后,按顺序)",
    },
    "tree.many_move_nowhere": {
      ja: "移せる先がありません",
      en: "There is nowhere to move them",
      "zh-CN": "没有可移动到的位置",
    },
    "tree.many_remove": {
      ja: "消す",
      en: "Delete",
      "zh-CN": "删除",
    },
    "tree.many_remove_confirm": {
      ja: "{n} 件の項目を消しますか?(自分の項目で、選んでいない子の無い物だけ消えます。元に戻せません)",
      en: "Delete {n} items? (Only your own, with no unpicked branches under them. This cannot be undone.)",
      "zh-CN": "删除 {n} 个项目?(只删除自己的、其下没有未选子项的项目。无法撤销)",
    },
    "tree.only_one_item": {
      ja: "1件のときだけ(複数を選んでいる間は使えません)",
      en: "One item only (not while several are picked)",
      "zh-CN": "仅限单个项目(选中多个时不可用)",
    },
    "tree.view_from_here": {
      ja: "この枝から見る",
      en: "View from this branch",
      "zh-CN": "从此分支查看",
    },
    "tree.view_up": {
      ja: "一つ上へ",
      en: "Up one level",
      "zh-CN": "上一级",
    },
    "tree.view_whole": {
      ja: "全体",
      en: "All",
      "zh-CN": "全部",
    },
    "tree.date_today": {
      ja: "今日",
      en: "today",
      "zh-CN": "今天",
    },
    "tree.date_yesterday": {
      ja: "昨日",
      en: "yesterday",
      "zh-CN": "昨天",
    },
    "tree.date_days_ago": {
      ja: "{n}日前",
      en: "{n}d ago",
      "zh-CN": "{n}天前",
    },
    "tree.made_at": {
      ja: "できた: {at}",
      en: "Made: {at}",
      "zh-CN": "创建: {at}",
    },
    "tree.done_at": {
      ja: "済んだ: {at}",
      en: "Done: {at}",
      "zh-CN": "完成: {at}",
    },
    "share.share": {
      ja: "共有する",
      en: "Share",
      "zh-CN": "共享",
    },
    "share.sharing_co_work_lets_them": {
      ja: "⚠️ 共同作業で共有すると、相手はあなたと同じ権限でコマンドを実行できます。",
      en: "⚠️ Sharing for co-work lets them run commands with your permissions.",
      "zh-CN": "⚠️ 以协作方式共享后,对方可以用你的权限执行命令。",
    },
    "share.specific_user": {
      ja: "ユーザーを指定",
      en: "A specific user",
      "zh-CN": "指定用户",
    },
    // speak
    "speak.ai_za_read_aloud": {
      ja: "AI座 読み上げ",
      en: "AI-za read-aloud",
      "zh-CN": "AI座 朗读",
    },
    "speak.also_read_out_other_sessions": {
      ja: "ほかのチャットの返事も、名前と一言の要約で読み上げます。押すたびにオン/オフが切り替わります。いくつものチャットの動きを耳で追いたいときに。",
      en: "Also reads out other chats' replies, as the name and a one-line summary. Each press turns it on or off. For following several chats by ear.",
      "zh-CN": "也朗读其他对话的回复：名称和一句话摘要。每按一次切换开/关。适合用耳朵跟进多个对话。",
    },
    "speak.chinese": {
      ja: "中国語",
      en: "Chinese",
      "zh-CN": "中文",
    },
    "speak.code_omitted": {
      ja: "(コード省略)",
      en: "(code omitted)",
      "zh-CN": "(省略代码)",
    },
    "speak.device_voice": {
      ja: "端末の声",
      en: "Device voice",
      "zh-CN": "设备语音",
    },
    "speak.english": {
      ja: "英語",
      en: "English",
      "zh-CN": "英语",
    },
    "speak.google_voice_via_server": {
      ja: "Google の声(サーバー経由)",
      en: "Google voice (via the server)",
      "zh-CN": "Google 语音(经服务器)",
    },
    "speak.google_voices_unavailable_device_voice": {
      ja: "Google の声を使えません(端末の声で読みます)",
      en: "Google voices unavailable (the device voice reads instead)",
      "zh-CN": "无法使用 Google 语音(改用设备语音)",
    },
    "speak.how_replies_read": {
      ja: "この速さと声で読み上げます。",
      en: "This is how replies will be read.",
      "zh-CN": "将以此语速和声音朗读。",
    },
    "speak.japanese": {
      ja: "日本語",
      en: "Japanese",
      "zh-CN": "日语",
    },
    "speak.loading_google_voices": {
      ja: "Google の声を読み込み中…",
      en: "Loading Google voices…",
      "zh-CN": "正在加载 Google 语音…",
    },
    "speak.on_device_pick_output_in": {
      ja: "この端末では出力先は端末の設定で選びます",
      en: "On this device, pick the output in the device's settings",
      "zh-CN": "此设备请在系统设置中选择输出",
    },
    "speak.online": {
      ja: " (オンライン)",
      en: " (online)",
      "zh-CN": " (在线)",
    },
    "speak.other_sessions_replies_read_out": {
      ja: "ほかのチャットの返事も読み上げます",
      en: "Other chats' replies will be read out too",
      "zh-CN": "也会朗读其他对话的回复",
    },
    "speak.others_too_off": {
      ja: "🔇 ほかのチャットも読む オフ",
      en: "🔇 Others too: off",
      "zh-CN": "🔇 也读其他：关",
    },
    "speak.others_too_on": {
      ja: "🔊 ほかのチャットも読む オン",
      en: "🔊 Others too: on",
      "zh-CN": "🔊 也读其他：开",
    },
    "speak.output": {
      ja: "出力先",
      en: "Output",
      "zh-CN": "输出",
    },
    "speak.read_aloud_off": {
      ja: "🔇 読み上げ オフ",
      en: "🔇 Read aloud: off",
      "zh-CN": "🔇 朗读: 关",
    },
    "speak.read_aloud_on": {
      ja: "読み上げをオンにしました",
      en: "Read aloud is on",
      "zh-CN": "已开启朗读",
    },
    "speak.read_aloud_on_2": {
      ja: "🔊 読み上げ オン",
      en: "🔊 Read aloud: on",
      "zh-CN": "🔊 朗读: 开",
    },
    "speak.read_aloud_paused": {
      ja: "⏸ 読み上げ 一時停止中",
      en: "⏸ Read aloud: paused",
      "zh-CN": "⏸ 朗读: 已暂停",
    },
    "speak.read_aloud_paused_tap_message": {
      ja: "読み上げを一時停止中: 吹き出しをタップでそこから再開",
      en: "Read aloud paused: tap a message to resume from there",
      "zh-CN": "朗读已暂停: 点按消息从该处继续",
    },
    "speak.locked_replied": {
      ja: "鍵のかかったチャットに返事がありました。読むには解錠してください",
      en: "A locked chat replied. Unlock to hear it.",
      "zh-CN": "已锁定的聊天有回复。解锁后可收听。",
    },
    "speak.replied": {
      ja: "返事がありました",
      en: "replied",
      "zh-CN": "有回复",
    },
    "speak.replied_email": {
      ja: "Email のチャットに返事が来ました",
      en: "An Email chat replied.",
      "zh-CN": "Email 聊天有回复。",
    },
    "speak.replied_home": {
      ja: "自宅の PC のチャットに返事が来ました",
      en: "A chat on your home PC replied.",
      "zh-CN": "家里电脑上的聊天有回复。",
    },
    "speak.replied_host": {
      ja: "ホストのチャットに返事が来ました",
      en: "A host chat replied.",
      "zh-CN": "主机聊天有回复。",
    },
    "speak.replied_locked": {
      ja: "鍵のかかるチャットに返事が来ました",
      en: "A chat behind the passkey replied.",
      "zh-CN": "需要解锁的聊天有回复。",
    },
    "speak.replied_root": {
      ja: "root のチャットに返事が来ました",
      en: "A root chat replied.",
      "zh-CN": "root 聊天有回复。",
    },
    "speak.settings_tip": {
      ja: "設定タブの「読み上げと音声」へ移ります(速さ・声・出力を選ぶ所)。何も変えずに戻れます。",
      en: "Goes to Settings → Read-aloud and voice (speed, voice, output). Nothing changes until you choose there.",
      "zh-CN": "前往设置的“朗读和语音”（速度、声音、输出）。不选择就不会改变任何东西。",
    },
    "speak.settings": {
      ja: "⚙ 設定",
      en: "⚙ Settings",
      "zh-CN": "⚙ 设置",
    },
    "speak.show_names": {
      ja: "(名前を出す…)",
      en: "(Show names…)",
      "zh-CN": "(显示名称…)",
    },
    "speak.speaker": {
      ja: "スピーカー",
      en: "Speaker",
      "zh-CN": "扬声器",
    },
    "speak.speed": {
      ja: "速さ",
      en: "Speed",
      "zh-CN": "语速",
    },
    "speak.tap_turn_read_aloud_on": {
      ja: "読み上げ: 開いているチャットの AI の返事を声で読み上げます。押すたびにオン/オフが切り替わります。チャットを開いているときだけ出ます。",
      en: "Read aloud: reads the open chat's AI replies out loud. Each press turns it on or off. Shown only while a chat is open.",
      "zh-CN": "朗读：朗读当前聊天中 AI 的回复。每按一次切换开/关。仅在打开聊天时显示。",
    },
    "speak.tap_turn_voice_mode_on": {
      ja: "音声モード: 話しかけて頼み、返事を声で聞くモードです。押すたびにオン/オフが切り替わります。手が離せないとき(運転中など)に使います。",
      en: "Voice mode: speak your requests and hear the replies. Each press turns it on or off. For when your hands are busy (driving and so on).",
      "zh-CN": "语音模式：用说话提出请求，用声音听回复。每按一次切换开/关。适合双手不便时（如开车）。",
    },
    "speak.try": {
      ja: "試す",
      en: "Try",
      "zh-CN": "试听",
    },
    "speak.voice_mode_off": {
      ja: "🎙 音声モード オフ",
      en: "🎙 Voice mode: off",
      "zh-CN": "🎙 语音模式: 关",
    },
    "speak.voice_mode_on": {
      ja: "🎙 音声モード オン",
      en: "🎙 Voice mode: on",
      "zh-CN": "🎙 语音模式: 开",
    },
    // todo
    "todo.ai_working": {
      ja: "AI 作業中",
      en: "AI working",
      "zh-CN": "AI 工作中",
    },
    "todo.checked": {
      ja: "確認した",
      en: "Checked",
      "zh-CN": "已查看",
    },
    "todo.could_not_read_date": {
      ja: "日付が読めませんでした",
      en: "Could not read the date",
      "zh-CN": "无法识别日期",
    },
    "todo.do_now": {
      ja: "今やる",
      en: "Do it now",
      "zh-CN": "现在处理",
    },
    "todo.done_check_close": {
      ja: "片付いた — 確かめて閉じてください",
      en: "Done — check and close it",
      "zh-CN": "已完成 — 请确认后关闭",
    },
    "todo.done_not_checked_yet": {
      ja: "済み(未確認)",
      en: "Done (not checked yet)",
      "zh-CN": "已完成（未查看）",
    },
    "todo.handed_off": {
      ja: "引き継ぎ中",
      en: "Handed off",
      "zh-CN": "已交接",
    },
    "todo.in_3_days": {
      ja: "3日後",
      en: "In 3 days",
      "zh-CN": "3 天后",
    },
    "todo.marked_label_done": {
      ja: "「{label}」を済みにしました",
      en: "Marked “{label}” done",
      "zh-CN": "已将「{label}」标为完成",
    },
    "todo.marked_label_seen": {
      ja: "「{label}」を確認済みにしました",
      en: "Marked “{label}” seen",
      "zh-CN": "已将「{label}」标为已确认",
    },
    "todo.next_monday": {
      ja: "来週の月曜",
      en: "Next Monday",
      "zh-CN": "下周一",
    },
    "todo.nothing_do_right_now": {
      ja: "今やることはありません",
      en: "Nothing to do right now",
      "zh-CN": "现在没有待办",
    },
    "todo.other_session_gone": {
      ja: "相手のチャットはもうありません",
      en: "The other chat is gone",
      "zh-CN": "对方的对话已不存在",
    },
    "todo.other_side_done": {
      ja: "相手は済み",
      en: "The other side is done",
      "zh-CN": "对方已完成",
    },
    "todo.other_side_waiting": {
      ja: "相手が寝かせ中",
      en: "The other side is waiting",
      "zh-CN": "对方在等待",
    },
    "todo.other_side_working": {
      ja: "相手が作業中",
      en: "The other side is working",
      "zh-CN": "对方正在处理",
    },
    "todo.others_turn": {
      ja: "ほかの人の番",
      en: "Someone else's turn",
      "zh-CN": "轮到别人",
    },
    "todo.restored_label": {
      ja: "「{label}」を元に戻しました",
      en: "Restored “{label}”",
      "zh-CN": "已恢复「{label}」",
    },
    "todo.snoozed_label": {
      ja: "「{label}」を寝かせました",
      en: "Snoozed “{label}”",
      "zh-CN": "已暂缓“{label}”",
    },
    "todo.snooze": {
      ja: "寝かせる",
      en: "Snooze",
      "zh-CN": "搁置",
    },
    "todo.or_pick_date_time": {
      ja: "または日時を選ぶ",
      en: "Or pick a date and time",
      "zh-CN": "或选择日期和时间",
    },
    "todo.snooze_until_when": {
      ja: "いつまで寝かせますか",
      en: "Snooze until when?",
      "zh-CN": "搁置到什么时候？",
    },
    "todo.snoozes_now_due": {
      ja: "期限が来た寝かせ",
      en: "Snoozes now due",
      "zh-CN": "到期的搁置",
    },
    "todo.stopped_no_status_given": {
      ja: "止まりました(状態の申告なし)",
      en: "Stopped (no status given)",
      "zh-CN": "已停止（未说明状态）",
    },
    "todo.stopped_now_open_continue": {
      ja: "止めてあります(開くと続きから)",
      en: "Stopped for now (open to continue)",
      "zh-CN": "已暂停（打开即可继续）",
    },
    "todo.tomorrow": {
      ja: "明日",
      en: "Tomorrow",
      "zh-CN": "明天",
    },
    "todo.waiting_on_there": {
      ja: "接続の相手が要判断",
      en: "A connected chat needs your decision",
      "zh-CN": "连接的聊天需要你决定",
    },
    // tree
    "todo.your_turn_in_the_tree": {
      ja: "あなたの番(木の項目)",
      en: "Your turn (items of the tree)",
      "zh-CN": "轮到你(树的项目)",
    },
    "tree.12_weeks": {
      ja: "12 週",
      en: "12 weeks",
      "zh-CN": "12 周",
    },
    "tree.1_week": {
      ja: "1 週",
      en: "1 week",
      "zh-CN": "1 周",
    },
    "tree.4_weeks": {
      ja: "4 週",
      en: "4 weeks",
      "zh-CN": "4 周",
    },
    "tree.add": {
      ja: "足す",
      en: "Add",
      "zh-CN": "添加",
    },
    "tree.archived": {
      ja: "アーカイブ済み",
      en: "archived",
      "zh-CN": "已归档",
    },
    "tree.back_tree": {
      ja: "木に戻る",
      en: "Back to the tree",
      "zh-CN": "返回树",
    },
    "tree.cannot_see_branch_no_longer": {
      ja: "この枝は見られません(共有が外されたか、消されました)",
      en: "You cannot see this branch (no longer shared with you, or removed)",
      "zh-CN": "无法查看此分支(已取消共享或已删除)",
    },
    "tree.chat_line_n": {
      ja: "会話 {n} 行目",
      en: "chat line {n}",
      "zh-CN": "对话第 {n} 行",
    },
    "tree.claude_log_line_n": {
      ja: "Claude の記録 {n} 行目",
      en: "Claude log line {n}",
      "zh-CN": "Claude 记录第 {n} 行",
    },
    "tree.copy": {
      ja: "コピーする",
      en: "Copy",
      "zh-CN": "复制",
    },
    "tree.counted_per_week_sent_messages": {
      ja: "週ごとに数えています。送った数は人が送ったメッセージ、トークンと額は Claude・Codex の分で、API の単価での見積もりです。トークンは {d} からの増え方を週に分け、それより前の分は「全部」にだけ入ります。",
      en: "Counted per week. \"Sent\" is messages people sent; tokens and cost include Claude and Codex, estimated at API list prices. Tokens are split into weeks by how they grew since {d}; what came before is only in \"All\".",
      "zh-CN": "按周统计。\"发送\"是人发送的消息数;令牌和金额包含 Claude 与 Codex,按 API 标价估算。令牌按 {d} 以来的增长分到各周,之前的部分只计入\"全部\"。",
    },
    "tree.usage_total_split": {
      ja: "合計 ≈{total} (Claude {claude} + Codex {codex}) · {tokens} tok (Claude {claude_tokens} + Codex {codex_tokens})。API 単価の見積もりです。",
      en: "Total ≈{total} (Claude {claude} + Codex {codex}) · {tokens} tokens (Claude {claude_tokens} + Codex {codex_tokens}). Estimated at API list prices.",
      "zh-CN": "合计 ≈{total} (Claude {claude} + Codex {codex}) · {tokens} 令牌 (Claude {claude_tokens} + Codex {codex_tokens})。按 API 标价估算。",
    },
    "usage.root_screen_not_counted": {
      ja: "root の画面付き Codex は未集計",
      en: "Root Codex with a screen is not counted",
      "zh-CN": "root 的屏幕版 Codex 未统计",
    },
    "tree.d_n_done": {
      ja: "{d}/{n} 済み",
      en: "{d}/{n} done",
      "zh-CN": "{d}/{n} 已完成",
    },
    "tree.desc": {
      ja: "説明",
      en: "Description",
      "zh-CN": "说明",
    },
    "tree.desc_chars_left": {
      ja: "あと {n} 字",
      en: "{n} characters left",
      "zh-CN": "还可输入 {n} 字",
    },
    "tree.desc_edit": {
      ja: "説明を書き直す",
      en: "Edit the description",
      "zh-CN": "修改说明",
    },
    "tree.desc_fold": {
      ja: "説明をたたむ",
      en: "Fold the description",
      "zh-CN": "收起说明",
    },
    "tree.desc_leak_key": {
      ja: "鍵・トークンの形の語があります(鍵は書かない)",
      en: "Something looks like a key or token (do not write keys)",
      "zh-CN": "有看起来像密钥或令牌的内容(不要写密钥)",
    },
    "tree.desc_leak_mail": {
      ja: "メールアドレスの形の語があります(メールアドレスは書かない)",
      en: "Something looks like an email address (do not write addresses)",
      "zh-CN": "有看起来像邮箱地址的内容(不要写邮箱地址)",
    },
    "tree.desc_leak_name": {
      ja: "名前に見える語があります(人の名前は書かない)",
      en: "Something looks like a name (do not write people's names)",
      "zh-CN": "有看起来像人名的词(不要写人名)",
    },
    "tree.desc_not_yours": {
      ja: "説明を書き直せるのは、書いた人と木の持ち主だけです",
      en: "Only whoever wrote the description, or the tree's owner, can edit it",
      "zh-CN": "只有写说明的人或树的所有者可以修改",
    },
    "tree.desc_placeholder": {
      ja: "説明(任意): 何を・なぜ・済みの条件",
      en: "Description (optional): what, why, when it is done",
      "zh-CN": "说明(可选):做什么、为什么、完成的条件",
    },
    "tree.desc_too_long": {
      ja: "説明は {n} 字までです",
      en: "A description is up to {n} characters",
      "zh-CN": "说明最多 {n} 字",
    },
    "tree.desc_unfold": {
      ja: "説明をすべて見る",
      en: "Show the whole description",
      "zh-CN": "展开说明",
    },
    "tree.desc_write": {
      ja: "説明を書く",
      en: "Write a description",
      "zh-CN": "写说明",
    },
    "tree.drag_change_order_siblings_or": {
      ja: "⠿ をドラッグして、兄弟の順番や親を変える",
      en: "Drag ⠿ to change the order of siblings or the parent",
      "zh-CN": "拖动 ⠿ 来调整同级顺序或父项",
    },
    "tree.estimate": {
      ja: "見積もり",
      en: "Estimate",
      "zh-CN": "估算",
    },
    "tree.estimate_at_api_list_prices": {
      ja: "API の単価での見積もり(定額の契約の請求額ではありません)",
      en: "An estimate at API list prices (not what a subscription is billed)",
      "zh-CN": "按 API 标价估算(不是订阅的实际账单)",
    },
    "tree.finished_n": {
      ja: "終了済み {n} 件",
      en: "Finished ({n})",
      "zh-CN": "已完成({n})",
    },
    "tree.first_message": {
      ja: "仕事の木「{path}」のチャットです(分けるときは aiza-tree split --desc「説明」「題」)。指示を待ってください。",
      en: "This is the chat of \"{path}\" in AI-za's work tree (to split it: aiza-tree split --desc \"description\" \"title\"). Wait for instructions.",
      "zh-CN": "这是 AI座 工作树「{path}」的聊天(拆分时用 aiza-tree split --desc「说明」「题」)。请等待指示。",
    },
    "tree.fold": {
      ja: "(畳む)",
      en: " (fold)",
      "zh-CN": "(收起)",
    },
    "tree.chat_now_on": {
      ja: "このチャットは今「{t}」を作業中(押すとそこへ)",
      en: "This chat is working on \"{t}\" now (tap to go)",
      "zh-CN": "此聊天现在在做「{t}」(点按前往)",
    },
    "tree.show_done_here": {
      ja: "すぐ下の済んだ枝も出す(消すときは下の段も全部)",
      en: "Show finished branches right under this (off: all levels below too)",
      "zh-CN": "显示紧接其下的已完成分支(关闭时下面各层一起关闭)",
    },
    "tree.state_ai": {
      ja: "AI の番",
      en: "AI's turn",
      "zh-CN": "AI 的回合",
    },
    "tree.change_state": {
      ja: "状態を変える",
      en: "Change state",
      "zh-CN": "更改状态",
    },
    "tree.guessed": {
      ja: "(推測)",
      en: " (guessed)",
      "zh-CN": "(推测)",
    },
    "tree.issues_become_branches_under_parent": {
      ja: "その Issue が、親子のとおりにこの下の枝になります",
      en: "Its issues become the branches under this, parent and child as they are",
      "zh-CN": "其 Issue 会按父子关系成为此项下的分支",
    },
    "tree.left_behind_session_moved_on": {
      ja: "置き去り(担当のチャットはほかへ移った)",
      en: "Left behind (its chat moved on)",
      "zh-CN": "已搁置(负责的对话已转去别处)",
    },
    "tree.link": {
      ja: "結ぶ",
      en: "Link it",
      "zh-CN": "关联",
    },
    "tree.link_github": {
      ja: "GitHub と結ぶ",
      en: "Link to GitHub",
      "zh-CN": "连接 GitHub",
    },
    "tree.m_sent_k": {
      ja: "送{m}・{k}",
      en: "{m} sent · {k}",
      "zh-CN": "发送 {m} · {k}",
    },
    "tree.m_sent_k_c": {
      ja: "送{m}・{k}・{c}",
      en: "{m} sent · {k} · {c}",
      "zh-CN": "发送 {m} · {k} · {c}",
    },
    "tree.make_at_top": {
      ja: "いちばん上に作る",
      en: "Make it at the top",
      "zh-CN": "在最上层创建",
    },
    "tree.make_under_p": {
      ja: "{p} の下に作る",
      en: "Make it under {p}",
      "zh-CN": "在 {p} 下创建",
    },
    "tree.messages_sent_per_week": {
      ja: "週ごとの送った数",
      en: "Messages sent per week",
      "zh-CN": "每周发送数",
    },
    "tree.n_later": {
      ja: "予定 {n} 件",
      en: "{n} planned",
      "zh-CN": "计划 {n} 项",
    },
    "tree.n_finished_handoffs": {
      ja: "済みの引き継ぎ {n} 件",
      en: "{n} finished handoffs",
      "zh-CN": "{n} 个已完成的交接",
    },
    "tree.new_title": {
      ja: "新しい題",
      en: "New title",
      "zh-CN": "新标题",
    },
    "tree.no_tree_yet_start_one": {
      ja: "木はまだありません。チャットで aiza-tree split「題」か、＋ で始められます",
      en: "No tree yet. Start one with aiza-tree split \"title\" in a chat, or with ＋",
      "zh-CN": "还没有树。可在对话中用 aiza-tree split「标题」或 ＋ 开始",
    },
    "tree.nobody_holds_yet": {
      ja: "まだ誰も持っていない",
      en: "Nobody holds it yet",
      "zh-CN": "尚无人负责",
    },
    "tree.none_back_guessing": {
      ja: "決めない(推測に戻す)",
      en: "None (back to guessing)",
      "zh-CN": "不指定(恢复推测)",
    },
    "tree.not_counted_yet": {
      ja: "まだ数えていません",
      en: "Not counted yet",
      "zh-CN": "尚未统计",
    },
    "tree.nothing_holds_up": {
      ja: "止めているものはありません",
      en: "Nothing holds it up",
      "zh-CN": "没有阻碍",
    },
    "tree.now_c": {
      ja: "今: {c}",
      en: "Now: {c}",
      "zh-CN": "当前: {c}",
    },
    "tree.only_roots_creator_u_can": {
      ja: "根を作った人({u})だけが変えられます",
      en: "Only the root's creator ({u}) can change them",
      "zh-CN": "只有根的创建者({u})可以更改",
    },
    "tree.orig": {
      ja: "原文",
      en: "Orig",
      "zh-CN": "原文",
    },
    "tree.other_what_left_before_split": {
      ja: "その他(分ける前の作業の残り)",
      en: "Other (what was left before the split)",
      "zh-CN": "其他(拆分前剩下的工作)",
    },
    "tree.other_work_label": {
      ja: "その他 — 「{label}」の作業",
      en: "Other — the work of 「{label}」",
      "zh-CN": "其他 —「{label}」的工作",
    },
    "tree.paste_into_chat_ai_can": {
      ja: "チャットの入力欄に貼ると、AI がそのチャットを読めます",
      en: "Paste it into a chat and the AI can read that chat",
      "zh-CN": "粘贴到聊天输入框,AI 就能读取该对话",
    },
    "tree.paste_reference_into_chat": {
      ja: "この参照をチャットの入力欄に貼ってください",
      en: "Paste this reference into a chat",
      "zh-CN": "请把此引用粘贴到聊天输入框",
    },
    "tree.person": {
      ja: "人ごと",
      en: "By person",
      "zh-CN": "按人",
    },
    "tree.read_again_github": {
      ja: "GitHub から読み直す",
      en: "Read again from GitHub",
      "zh-CN": "从 GitHub 重新读取",
    },
    "tree.reference_copied_paste_into_chat": {
      ja: "参照をコピーしました。チャットの入力欄に貼ると、AI がそのチャットを読めます",
      en: "Reference copied. Paste it into a chat and the AI can read that chat",
      "zh-CN": "已复制引用。粘贴到聊天输入框,AI 就能读取该对话",
    },
    "tree.reference_session_copy": {
      ja: "このチャットを参照(コピー)",
      en: "Reference this chat (copy)",
      "zh-CN": "引用此对话(复制)",
    },
    "tree.make_theme": {
      ja: "テーマにする",
      en: "Make it a theme",
      "zh-CN": "设为主题",
    },
    "tree.unmake_theme": {
      ja: "テーマから外す",
      en: "No longer a theme",
      "zh-CN": "取消主题",
    },
    "tree.rename": {
      ja: "名前を変更",
      en: "Rename",
      "zh-CN": "重命名",
    },
    "tree.spawn_helper": {
      ja: "子",
      en: "child",
      "zh-CN": "子",
    },
    "tree.held_branches": {
      ja: "担当した枝 {n}",
      en: "Branches held {n}",
      "zh-CN": "负责过的分支 {n}",
    },
    "tree.marked_done_title": {
      ja: "「{title}」を済みにしました",
      en: "Marked “{title}” done",
      "zh-CN": "已将“{title}”标为完成",
    },
    "tree.reopen": {
      ja: "開き直す",
      en: "Reopen",
      "zh-CN": "重新打开",
    },
    "tree.repository_owner_name": {
      ja: "リポジトリ(owner/name)",
      en: "Repository (owner/name)",
      "zh-CN": "仓库(owner/name)",
    },
    "tree.root_into_confirm": {
      ja: "木「{a}」を「{b}」の下の枝にします。",
      en: "Make the tree \"{a}\" a branch under \"{b}\"?",
      "zh-CN": "把树“{a}”变成“{b}”下面的分支。",
    },
    "tree.root_not_found": {
      ja: "根が見つかりません",
      en: "The root was not found",
      "zh-CN": "找不到根",
    },
    "tree.see_what_holds_up": {
      ja: "止めているものを見る",
      en: "See what holds it up",
      "zh-CN": "查看阻碍",
    },
    "tree.sent": {
      ja: "送った",
      en: "Sent",
      "zh-CN": "发送",
    },
    "tree.session_folder_2": {
      ja: "置くフォルダ…",
      en: "Folder to put it in…",
      "zh-CN": "放入的文件夹…",
    },
    "tree.session_gone": {
      ja: "担当のチャットはもうない",
      en: "its chat is gone",
      "zh-CN": "负责的对话已不在",
    },
    "tree.untake_confirm": {
      ja: "「{title}」の引き取りを取り消しますか?作ったチャットは止めてアーカイブします。",
      en: "Undo taking on \"{title}\"? The chat made is stopped and archived.",
      "zh-CN": "撤销接手「{title}」?所建的对话将被停止并归档。",
    },
    "tree.session_made_stopped_archived_item": {
      ja: "作ったチャットは止めてアーカイブし、担当を元に戻します",
      en: "The chat made is stopped and archived, and the item goes back to its former holder",
      "zh-CN": "停止并归档所建的对话,负责人改回原来的",
    },
    "tree.session_said_done_stopped_check": {
      ja: "担当は済みと言って止まった。確かめて ✓ 済みに",
      en: "its chat said done and stopped — check it, then ✓ mark it done",
      "zh-CN": "负责的聊天说已完成并停止了——确认后 ✓ 标为完成",
    },
    "tree.sessions_not_in_tree": {
      ja: "木に結びついていないチャット",
      en: "Chats not in the tree",
      "zh-CN": "未关联工作树的对话",
    },
    "tree.settings_p_every_branch_below": {
      ja: "「{p}」の設定です。この下の枝はみなこれに合わせます",
      en: "Settings of “{p}”; every branch below follows them",
      "zh-CN": "这是「{p}」的设置,其下的分支都跟随它",
    },
    "tree.sharing_set_at_root": {
      ja: "共有(根で設定)",
      en: "Sharing (set at the root)",
      "zh-CN": "共享(在根上设置)",
    },
    "tree.show_in_tree": {
      ja: "木で見る",
      en: "Show in the tree",
      "zh-CN": "在树中查看",
    },
    "tree.show_original": {
      ja: "原文を見る",
      en: "Show the original",
      "zh-CN": "看原文",
    },
    "tree.show_translation": {
      ja: "訳を見る",
      en: "Show the translation",
      "zh-CN": "看译文",
    },
    "tree.start_links_item": {
      ja: "🔗 仕事の木「{path}」のチャットになります",
      en: "🔗 It becomes the chat of \"{path}\" in the work tree",
      "zh-CN": "🔗 将成为工作树「{path}」的对话",
    },
    "tree.start_under_item": {
      ja: "🔗 仕事の木「{path}」の下に、このチャットの枝を作って結びます",
      en: "🔗 An item for this chat is made under \"{path}\" in the work tree",
      "zh-CN": "🔗 将在工作树「{path}」下为此对话新建项目并关联",
    },
    "tree.stuck_n_days": {
      ja: "{n} 日止まっている",
      en: "stuck {n} days",
      "zh-CN": "已停滞 {n} 天",
    },
    "tree.take_note": {
      ja: "🤛 {who} さんの「{title}」を、このチャットで引き取ります",
      en: "🤛 This chat takes on {who}'s \"{title}\"",
      "zh-CN": "🤛 由此对话接手 {who} 的「{title}」",
    },
    "tree.take_on_new_session_own": {
      ja: "引き取る(自分の環境に新しいチャットを作る)",
      en: "Take it on (a new chat of your own)",
      "zh-CN": "接手(在自己的环境中新建对话)",
    },
    "tree.talk_on_discord": {
      ja: "Discord で話す",
      en: "Talk on Discord",
      "zh-CN": "在 Discord 上讨论",
    },
    "tree.title": {
      ja: "題で足す",
      en: "By title",
      "zh-CN": "按标题添加",
    },
    "tree.title_child": {
      ja: "子の題",
      en: "Title of the child",
      "zh-CN": "子项标题",
    },
    "tree.title_job": {
      ja: "仕事の題",
      en: "Title of the job",
      "zh-CN": "工作标题",
    },
    "tree.tokens": {
      ja: "トークン",
      en: "Tokens",
      "zh-CN": "令牌",
    },
    "tree.translation_short": {
      ja: "訳",
      en: "Tr",
      "zh-CN": "译",
    },
    "tree.undo": {
      ja: "取り消す",
      en: "Undo",
      "zh-CN": "撤销",
    },
    "tree.undo_taking_on": {
      ja: "引き取りを取り消す",
      en: "Undo taking it on",
      "zh-CN": "撤销接手",
    },
    "tree.updated_n": {
      ja: "{n} 件を直しました",
      en: "Updated {n}",
      "zh-CN": "已更新 {n} 项",
    },
    "tree.waiting_on_others": {
      ja: "外の返事待ち",
      en: "Waiting on others",
      "zh-CN": "等待外部回复",
    },
    "tree.what_holds_up_p": {
      ja: "「{p}」を止めているもの",
      en: "What holds up “{p}”",
      "zh-CN": "阻碍「{p}」的项目",
    },
    "tree.where_session_holding_work_now": {
      ja: "この作業を持っているチャットの今",
      en: "where the chat holding this work is now",
      "zh-CN": "负责这项工作的对话的现状",
    },
    "tree.which_folder_make_under": {
      ja: "どのフォルダの下に作りますか",
      en: "Which folder to make it under",
      "zh-CN": "在哪个文件夹下创建",
    },
    "tree.lead_changed": {
      ja: "担当が変わったので、登録していません。もう一度やり直してください",
      en: "The lead changed, so nothing was registered. Try again",
      "zh-CN": "负责人已变更,未登记。请重试",
    },
    "tree.helping_others_lead_not_yet": {
      ja: "ほかの人の担当を手伝う(協力)は、まだできません",
      en: "Helping someone else's lead is not possible yet",
      "zh-CN": "还不能协助别人的负责聊天",
    },
    "tree.drop_move_here": {
      ja: "ここへ移す",
      en: "Move here",
      "zh-CN": "移到这里",
    },
    "tree.drop_no_here": {
      ja: "ここには入れられません",
      en: "Cannot go here",
      "zh-CN": "不能放到这里",
    },
    "tree.drop_no_done": {
      ja: "済みの枝には入れられません",
      en: "Not into a finished item",
      "zh-CN": "不能放入已完成的项目",
    },
    "tree.drop_no_write": {
      ja: "書けない木です",
      en: "You cannot edit this tree",
      "zh-CN": "你不能编辑这棵树",
    },
    "tree.drop_no_others_lead": {
      ja: "ほかの人の担当への協力はまだできません",
      en: "Helping someone else's lead: not yet",
      "zh-CN": "还不能协助别人的负责聊天",
    },
    "tree.drop_no_already": {
      ja: "もうここにいます",
      en: "Already here",
      "zh-CN": "已经在这里",
    },
    "tree.drop_no_under_itself": {
      ja: "自分の枝の下へは移せません",
      en: "Not under its own item",
      "zh-CN": "不能移到自己的项目下面",
    },
    "tree.help_lead_confirm": {
      ja: "「{s}」を、担当「{lead}」の協力にします。2つを talkto でつなぎ(期限なし)、協力は木に書きません。",
      en: "\"{s}\" will help the lead \"{lead}\": the two are linked by talkto (no time limit), and the helper writes nothing in the tree.",
      "zh-CN": "让「{s}」协助负责聊天「{lead}」：两者用 talkto 连接（不限时），协助者不写入工作树。",
    },
    "tree.someones_session": {
      ja: "{who} さんのチャット",
      en: "{who}'s chat",
      "zh-CN": "{who} 的对话",
    },
    "tree.lead_and_helpers": {
      ja: "🧭 担当と 🐝 協力",
      en: "🧭 Lead and 🐝 helpers",
      "zh-CN": "🧭 负责与 🐝 协助",
    },
    "tree.lead": {
      ja: "担当",
      en: "Lead",
      "zh-CN": "负责",
    },
    "tree.helper": {
      ja: "協力",
      en: "Helper",
      "zh-CN": "协助",
    },
    "tree.joined_title": {
      ja: "この枝に加わったチャット(🐝 協力・🔍 見直し)。✓ は済みの報告で、枝を閉じるのは担当です",
      en: "Chats that joined this branch (🐝 helping, 🔍 reviewing). ✓: reported done; its lead closes the branch",
      "zh-CN": "加入此分支的对话(🐝 协助、🔍 审阅)。✓ 表示已报告完成,由负责的对话关闭分支",
    },
    "tree.source_session": {
      ja: "元のチャット",
      en: "The chat it came from",
      "zh-CN": "原来的对话",
    },
    "tree.held_sessions": {
      ja: "受け持ったチャット({n})",
      en: "Chats that held this ({n})",
      "zh-CN": "当时的对话({n})",
    },
    "tree.held_now": {
      ja: "今",
      en: "now",
      "zh-CN": "现在",
    },
    "tree.held_gone": {
      ja: "削除済み",
      en: "deleted",
      "zh-CN": "已删除",
    },
    "tree.held_archived": {
      ja: "アーカイブ済み",
      en: "archived",
      "zh-CN": "已归档",
    },
    "tree.held_stopped": {
      ja: "止まっている",
      en: "stopped",
      "zh-CN": "已停止",
    },
    "tree.held_fix": {
      ja: "直しを頼む",
      en: "Ask to fix",
      "zh-CN": "请求修改",
    },
    "tree.held_fix_placeholder": {
      ja: "直してほしいこと",
      en: "What to fix",
      "zh-CN": "需要修改的内容",
    },
    "tree.held_fix_busy_confirm": {
      ja: "「{s}」は今「{items}」を担当しています。頼むと、そちらは置いたまま(⏸)になります。頼みますか?",
      en: "\"{s}\" is working on \"{items}\" now. Asking leaves that one paused (⏸). Ask anyway?",
      "zh-CN": "「{s}」正在负责「{items}」。请求后那边会暂停(⏸)。仍要请求吗?",
    },
    "tree.held_fix_sent": {
      ja: "頼みました(この枝に結び直しました)",
      en: "Asked (tied to this branch again)",
      "zh-CN": "已请求(已重新关联到此分支)",
    },
    "tree.held_fix_sent_resumed": {
      ja: "再開して頼みました(この枝に結び直しました)",
      en: "Resumed and asked (tied to this branch again)",
      "zh-CN": "已恢复并请求(已重新关联到此分支)",
    },
    "tree.held_last_title": {
      ja: "この枝を最後に受け持ったチャット(メニュー ☰ の 🕘 で開く・直しを頼む)",
      en: "The chat that held this last (menu ☰ 🕘 to open it or ask it to fix)",
      "zh-CN": "最后负责此分支的对话(菜单 ☰ 的 🕘 可打开或请求修改)",
    },
    "tree.stop_helping": {
      ja: "「{s}」の協力をやめる",
      en: "Stop \"{s}\" helping",
      "zh-CN": "让「{s}」停止协助",
    },
    "tree.shared_with_no_one": {
      ja: "だれとも共有していない木",
      en: "A tree shared with no one",
      "zh-CN": "未与任何人共享的树",
    },
    "tree.take_lead_off": {
      ja: "担当を外す",
      en: "Take the lead off",
      "zh-CN": "取消负责聊天",
    },
    "tree.leads_let_go_to_help": {
      ja: "{list}は担当です。担当を外して、協力にしますか？(talkto でつなぎ、協力は木に書きません)",
      en: "These are leads: {list}. Take them off and make them helpers? (linked by talkto; a helper writes nothing in the tree)",
      "zh-CN": "以下聊天是负责聊天：{list}。要取消负责，改为协助吗？（用 talkto 连接，协助者不写入工作树）",
    },
    "tree.lead_of_items": {
      ja: "「{s}」(「{items}」)",
      en: "\"{s}\" (\"{items}\")",
      "zh-CN": "「{s}」（「{items}」）",
    },
    "tree.lead_helpers_stay": {
      ja: "「{s}」の協力 {n} 件は外れず、「{s}」に付いたまま残ります。",
      en: "The helpers of \"{s}\" ({n}) stay with it.",
      "zh-CN": "「{s}」的 {n} 个协助聊天不会解除，仍跟随「{s}」。",
    },
    "tree.helper_no_helpers": {
      ja: "協力のチャットには、協力を付けられません(先にその協力を外してください)",
      en: "A helper chat cannot have helpers (take off its helping first)",
      "zh-CN": "协助聊天不能再添加协助者（请先解除它的协助）",
    },
    "tree.lead_restored": {
      ja: "外した担当は元に戻しました。",
      en: "The lead taken off was put back.",
      "zh-CN": "已恢复取消的负责。",
    },
    "tree.lead_not_restored": {
      ja: "「{s}」の担当を元に戻せませんでした: {items}",
      en: "Could not put \"{s}\" back as lead of: {items}",
      "zh-CN": "无法将「{s}」恢复为负责聊天：{items}",
    },
    "tree.lead_lets_go_to_help": {
      ja: "「{s}」は「{items}」の担当です。担当を外して、協力にしますか？(talkto でつなぎ、協力は木に書きません)",
      en: "\"{s}\" is the lead of \"{items}\". Take it off and make it a helper? (linked by talkto; a helper writes nothing in the tree)",
      "zh-CN": "「{s}」是「{items}」的负责聊天。要取消负责，改为协助吗？（用 talkto 连接，协助者不写入工作树）",
    },
    "tree.make_lead_confirm": {
      ja: "「{s}」を「{item}」の担当にします。",
      en: "\"{s}\" becomes the lead of \"{item}\".",
      "zh-CN": "让「{s}」成为「{item}」的负责聊天。",
    },
    "tree.make_branch": {
      ja: "枝を作る",
      en: "Make a branch",
      "zh-CN": "新建分支",
    },
    "tree.make_child_lead_confirm": {
      ja: "「{item}」の下に「{s}」の枝を作り、その担当にします。",
      en: "A new item for \"{s}\" goes under \"{item}\", with it as the lead.",
      "zh-CN": "在「{item}」下为「{s}」建一个项目，并由它负责。",
    },
    "tree.release_lead_confirm": {
      ja: "「{s}」を「{items}」の担当から外し、フォルダに戻します。",
      en: "\"{s}\" stops being the lead of \"{items}\" and goes back to its folder.",
      "zh-CN": "取消「{s}」对「{items}」的负责，放回文件夹。",
    },
    "tree.release_helper_confirm": {
      ja: "「{s}」の協力をやめます(talkto のつながりは残ります)。",
      en: "\"{s}\" stops helping (its talkto link stays).",
      "zh-CN": "让「{s}」停止协助（talkto 连接保留）。",
    },
    "tree.work_cannot_see": {
      ja: "見えない仕事",
      en: "Work you cannot see",
      "zh-CN": "看不到的工作",
    },
    "tree.work_tree": {
      ja: "仕事の木ごと",
      en: "By work tree",
      "zh-CN": "按工作树",
    },
    "tree.write_owner_name": {
      ja: "owner/name の形で書いてください",
      en: "Write it as owner/name",
      "zh-CN": "请写成 owner/name 的形式",
    },
    // voice
    "voice.allow_microphone": {
      ja: "マイクを許可してください",
      en: "Allow the microphone.",
      "zh-CN": "请允许麦克风。",
    },
    "voice.bye": {
      ja: "終わります",
      en: "Bye.",
      "zh-CN": "结束。",
    },
    "voice.change_failed": {
      ja: "変更失敗",
      en: "Change failed.",
      "zh-CN": "更改失败。",
    },
    "voice.dictating_into_l_say_send": {
      ja: "✍️ 入力中(「{l}」)— 「送信」で送る・「取り消し」で消す・「入力終わり」でやめる",
      en: "✍️ Dictating into “{l}” — say 送信 to send, 取り消し to clear, 入力終わり to stop",
      "zh-CN": "✍️ 正在输入(「{l}」)— 说“送信”发送,“取り消し”清除,“入力終わり”结束",
    },
    "voice.do_n": {
      ja: "やること、{n}件",
      en: "To-do, {n}.",
      "zh-CN": "待办,{n} 项。",
    },
    "voice.empty": {
      ja: "空です",
      en: "Empty.",
      "zh-CN": "是空的。",
    },
    "voice.interrupt_failed": {
      ja: "中断失敗",
      en: "Interrupt failed.",
      "zh-CN": "中断失败。",
    },
    "voice.listening": {
      ja: "🎙 聞いています",
      en: "🎙 Listening",
      "zh-CN": "🎙 正在听",
    },
    "voice.no_reply_yet": {
      ja: "返事なし",
      en: "No reply yet.",
      "zh-CN": "还没有回复。",
    },
    "voice.nothing": {
      ja: "あなたの番なし",
      en: "Nothing for you.",
      "zh-CN": "没有轮到你的。",
    },
    "voice.open_session": {
      ja: "チャットを開いて",
      en: "Open a chat.",
      "zh-CN": "请打开对话。",
    },
    "voice.send_failed": {
      ja: "送信に失敗しました",
      en: "Send failed.",
      "zh-CN": "发送失败。",
    },
    "voice.send_what": {
      ja: "何を送りますか",
      en: "Send what?",
      "zh-CN": "发送什么?",
    },
    "voice.send_x_l": {
      ja: "「{l}」へ「{x}」。送りますか",
      en: "Send “{x}” to “{l}”?",
      "zh-CN": "向「{l}」发送「{x}」?",
    },
    "voice.stop_failed": {
      ja: "止められませんでした",
      en: "Stop failed.",
      "zh-CN": "停止失败。",
    },
    "voice.stop_l": {
      ja: "「{l}」を止めますか",
      en: "Stop “{l}”?",
      "zh-CN": "停止「{l}」?",
    },
    "voice.unlock": {
      ja: "解錠してください",
      en: "Please unlock.",
      "zh-CN": "请解锁。",
    },
    "voice.use_chrome_or_edge_voice": {
      ja: "音声認識は Chrome か Edge で",
      en: "Use Chrome or Edge for voice.",
      "zh-CN": "语音识别请用 Chrome 或 Edge。",
    },
    "voice.which_date": {
      ja: "日付は？",
      en: "Which date?",
      "zh-CN": "哪天?",
    },
    "voice.which_session": {
      ja: "どのチャット？",
      en: "Which chat?",
      "zh-CN": "哪个对话?",
    },
    "voice.yes_or_no": {
      ja: "はい か いいえ で",
      en: "Yes or no.",
      "zh-CN": "是或否。",
    },
    "weekly.title": {
      ja: "毎週の起こし",
      en: "Weekly wake-up",
      "zh-CN": "每周唤醒",
    },
    "weekly.help": {
      ja: "新しい非共有の devbox Claude「会話だけ」が対象です。AI自身のタイマーは追加しません。停止中の遅れは復帰時に1回にまとめます。夏時間で無い時刻はその週を飛ばし、重なる時刻は最初の1回です。",
      en: "For a new, unshared devbox Claude chat (conversation only). No timer is added to the AI itself. Wake-ups missed while it was stopped are combined into one when it resumes. A time skipped by daylight saving is skipped that week; a repeated time fires only the first time.",
      "zh-CN": "仅适用于新的、未共享的 devbox Claude「仅对话」聊天。不会为 AI 本身添加定时器。停止期间错过的唤醒在恢复时合并为一次。因夏令时而不存在的时刻，该周跳过；重复出现的时刻只在第一次触发。",
    },
    "weekly.mon": {
      ja: "月",
      en: "Mon",
      "zh-CN": "周一",
    },
    "weekly.tue": {
      ja: "火",
      en: "Tue",
      "zh-CN": "周二",
    },
    "weekly.wed": {
      ja: "水",
      en: "Wed",
      "zh-CN": "周三",
    },
    "weekly.thu": {
      ja: "木",
      en: "Thu",
      "zh-CN": "周四",
    },
    "weekly.fri": {
      ja: "金",
      en: "Fri",
      "zh-CN": "周五",
    },
    "weekly.sat": {
      ja: "土",
      en: "Sat",
      "zh-CN": "周六",
    },
    "weekly.sun": {
      ja: "日",
      en: "Sun",
      "zh-CN": "周日",
    },
    "weekly.weekday": {
      ja: "曜日",
      en: "Day of the week",
      "zh-CN": "星期",
    },
    "weekly.time": {
      ja: "時刻",
      en: "Time",
      "zh-CN": "时间",
    },
    "weekly.zone": {
      ja: "タイムゾーン",
      en: "Time zone",
      "zh-CN": "时区",
    },
    "notice.register_replace": {
      ja: "登録・置き換え",
      en: "Register or replace",
      "zh-CN": "注册或替换",
    },
    "weekly.next": {
      ja: "次回 {at}",
      en: "Next: {at}",
      "zh-CN": "下次：{at}",
    },
    "notice.revoked": {
      ja: "解除済み",
      en: "Removed",
      "zh-CN": "已解除",
    },
    "notice.revoke": {
      ja: "解除",
      en: "Remove",
      "zh-CN": "解除",
    },
    "weekly.revoke_done": {
      ja: "解除しました",
      en: "Removed",
      "zh-CN": "已解除",
    },
    "weekly.accepted": {
      ja: "受付済み",
      en: "Accepted",
      "zh-CN": "已受理",
    },
    "weekly.sent": {
      ja: "入力済み",
      en: "Entered",
      "zh-CN": "已输入",
    },
    "weekly.unconfirmed": {
      ja: "結果不明（自動再送しません）",
      en: "Result unknown (not resent automatically)",
      "zh-CN": "结果不明（不会自动重发）",
    },
    "weekly.rejected": {
      ja: "入力せず終了",
      en: "Ended without entering",
      "zh-CN": "未输入即结束",
    },
    "weekly.registered": {
      ja: "登録しました",
      en: "Registered",
      "zh-CN": "已注册",
    },
    "notice.bridge": {
      ja: "外部の会話",
      en: "External chat",
      "zh-CN": "外部对话",
    },
    "notice.events": {
      ja: "開発イベント",
      en: "Development events",
      "zh-CN": "开发事件",
    },
    "notice.bridge_help": {
      ja: "登録した送信者の固定スレッドの新規本文だけを、この会話へ渡します。本人の指示・承認・カード回答にはなりません。編集・削除・添付・履歴取得・自動返信は行いません。",
      en: "Only new message text from the registered sender in the fixed thread is passed to this chat. It does not count as your instruction, approval or card answer. No edits, deletions, attachments, history or automatic replies.",
      "zh-CN": "仅将已登记发送者在固定话题中的新消息正文传入本对话。它不视为你的指示、批准或卡片回答。不处理编辑、删除、附件、历史记录，也不自动回复。",
    },
    "notice.events_help": {
      ja: "登録した開発サービスからのイベントで、この会話へ固定の通知を入れます。外部の自由な本文は渡しません。本人の入力・承認にはなりません。",
      en: "Events from the registered development service put a fixed notice into this chat. No free-form external text is passed. It does not count as your input or approval.",
      "zh-CN": "已登记开发服务的事件会在本对话中放入固定通知。不传递外部自由文本。它不视为你的输入或批准。",
    },
    "notice.scope": {
      ja: "新しい非共有の devbox Claude「会話だけ」が対象です。登録後も、受信先と送信元の管理設定が必要です。",
      en: "For a new, unshared devbox Claude chat (conversation only). After registering, the receiving and sending sides still need to be set up by an administrator.",
      "zh-CN": "仅适用于新的、未共享的 devbox Claude「仅对话」聊天。注册后，接收端和发送端仍需管理员设置。",
    },
    "notice.checking": {
      ja: "利用できるか確認しています…",
      en: "Checking availability…",
      "zh-CN": "正在确认是否可用…",
    },
    "notice.check": {
      ja: "登録を確認",
      en: "Check registration",
      "zh-CN": "查看注册",
    },
    "notice.new": {
      ja: "新しく登録・置き換え",
      en: "Register or replace",
      "zh-CN": "新注册或替换",
    },
    "notice.service": {
      ja: "サービス",
      en: "Service",
      "zh-CN": "服务",
    },
    "notice.service_ph": {
      ja: "管理側が登録したサービスID",
      en: "Service ID registered by the administrator",
      "zh-CN": "管理员登记的服务 ID",
    },
    "notice.workspace_id": {
      ja: "ワークスペース / サーバーID",
      en: "Workspace / server ID",
      "zh-CN": "工作区 / 服务器 ID",
    },
    "notice.org_id": {
      ja: "組織ID",
      en: "Organization ID",
      "zh-CN": "组织 ID",
    },
    "notice.install_id": {
      ja: "インストールID",
      en: "Installation ID",
      "zh-CN": "安装 ID",
    },
    "notice.channel_id": {
      ja: "チャンネルID（Discordは親チャンネル）",
      en: "Channel ID (parent channel for Discord)",
      "zh-CN": "频道 ID（Discord 为父频道）",
    },
    "notice.thread_id": {
      ja: "固定スレッドID（Slackはthread_ts）",
      en: "Fixed thread ID (thread_ts for Slack)",
      "zh-CN": "固定话题 ID（Slack 为 thread_ts）",
    },
    "notice.sender_id": {
      ja: "固定送信者ID",
      en: "Fixed sender ID",
      "zh-CN": "固定发送者 ID",
    },
    "notice.work_scope_label": {
      ja: "この本文を使ってよい作業範囲",
      en: "What this text may be used for",
      "zh-CN": "该正文可用于的工作范围",
    },
    "notice.repo_id": {
      ja: "リポジトリID",
      en: "Repository ID",
      "zh-CN": "仓库 ID",
    },
    "notice.allowed_label": {
      ja: "受け取る種類,action（1行に1組）",
      en: "Types to receive: type,action (one pair per line)",
      "zh-CN": "接收类型：类型,action（每行一组）",
    },
    "notice.secret_bridge": {
      ja: "署名鍵（Slack Signing Secret / Discord中継のwhsec_鍵）",
      en: "Signing key (Slack Signing Secret / whsec_ key of the Discord relay)",
      "zh-CN": "签名密钥（Slack Signing Secret / Discord 中继的 whsec_ 密钥）",
    },
    "notice.secret_events": {
      ja: "署名鍵（whsec_形式）",
      en: "Signing key (whsec_ format)",
      "zh-CN": "签名密钥（whsec_ 格式）",
    },
    "notice.secret_note": {
      ja: "署名鍵はここに保存・再表示しません。送信すると入力欄から消えます。Bot tokenは入力しないでください。",
      en: "The signing key is not stored or shown again here. It is cleared from the field when sent. Do not enter a bot token.",
      "zh-CN": "签名密钥不会在此保存或再次显示。发送后会从输入框清除。请勿输入 Bot token。",
    },
    "notice.consent": {
      ja: " 上の固定対象の新規本文を、記入した作業範囲に限ってこの会話へ渡すことに同意します。本人の指示・承認・カード回答として扱わないことを確認しました。",
      en: " I agree to pass new text from the fixed target above to this chat, only for the work entered. I understand it is not treated as my instruction, approval or card answer.",
      "zh-CN": " 我同意仅在填写的工作范围内，将上述固定对象的新正文传入本对话。我确认它不会被当作我的指示、批准或卡片回答。",
    },
    "notice.unavailable": {
      ja: "利用できません。この機能はまだ有効になっていません。",
      en: "Not available. This feature is not enabled yet.",
      "zh-CN": "不可用。该功能尚未启用。",
    },
    "notice.none": {
      ja: "登録はありません。",
      en: "Nothing is registered.",
      "zh-CN": "没有注册。",
    },
    "notice.active": {
      ja: "登録中",
      en: "Registered",
      "zh-CN": "已注册",
    },
    "notice.org": {
      ja: "組織",
      en: "Organization",
      "zh-CN": "组织",
    },
    "notice.channel": {
      ja: "チャンネル",
      en: "Channel",
      "zh-CN": "频道",
    },
    "notice.thread": {
      ja: "スレッド",
      en: "Thread",
      "zh-CN": "话题",
    },
    "notice.sender": {
      ja: "送信者",
      en: "Sender",
      "zh-CN": "发送者",
    },
    "notice.work_scope": {
      ja: "作業範囲",
      en: "Work scope",
      "zh-CN": "工作范围",
    },
    "notice.installation": {
      ja: "インストール",
      en: "Installation",
      "zh-CN": "安装",
    },
    "notice.repository": {
      ja: "リポジトリ",
      en: "Repository",
      "zh-CN": "仓库",
    },
    "notice.types": {
      ja: "種類/action",
      en: "Type/action",
      "zh-CN": "类型/action",
    },
    "notice.registration_id": {
      ja: "登録ID",
      en: "Registration ID",
      "zh-CN": "注册 ID",
    },
    "notice.list_sep": {
      ja: "、",
      en: ", ",
      "zh-CN": "、",
    },
    "notice.revoke_done": {
      ja: "解除しました。",
      en: "Removed.",
      "zh-CN": "已解除。",
    },
    "notice.revoke_unknown": {
      ja: "解除結果を確認できません。自動再送はしません。「登録を確認」で確かめてください。",
      en: "Could not confirm the removal. It is not resent automatically. Check with “Check registration”.",
      "zh-CN": "无法确认解除结果。不会自动重发。请用「查看注册」确认。",
    },
    "notice.ready": {
      ja: "登録内容を確認できます。受信先の管理設定は別途必要です。",
      en: "You can check the registration. The receiving side still needs to be set up separately.",
      "zh-CN": "可以查看注册内容。接收端仍需另行设置。",
    },
    "notice.bad_types": {
      ja: "種類,actionを1行に1組、64組以内で入力してください。",
      en: "Enter type,action pairs, one per line, at most 64.",
      "zh-CN": "请按「类型,action」每行一组填写，最多 64 组。",
    },
    "notice.registering": {
      ja: "登録しています…",
      en: "Registering…",
      "zh-CN": "正在注册…",
    },
    "notice.registered": {
      ja: "登録しました。以前の登録は解除されます。受信先の管理設定を確認してください。",
      en: "Registered. The previous registration is removed. Check the settings on the receiving side.",
      "zh-CN": "已注册。之前的注册会被解除。请确认接收端的设置。",
    },
    "notice.register_unknown": {
      ja: "登録結果を確認できません。鍵は消去しました。自動再送はしません。「登録を確認」で確かめてください。",
      en: "Could not confirm the registration. The key was cleared. It is not resent automatically. Check with “Check registration”.",
      "zh-CN": "无法确认注册结果。密钥已清除。不会自动重发。请用「查看注册」确认。",
    },
    "notice.cannot_reach": {
      ja: "利用できません。管理側に接続できないか、この会話が対象外です。",
      en: "Not available. The administration side cannot be reached, or this chat is not eligible.",
      "zh-CN": "不可用。无法连接管理端，或本对话不在适用范围。",
    },
    "weekly.tip": {
      ja: "この会話を毎週決まった曜日と時刻に起こす予定を登録・解除します。",
      en: "Set or remove a weekly day and time to wake this chat.",
      "zh-CN": "设置或解除每周固定时间唤醒本对话的计划。",
    },
    "notice.events_tip": {
      ja: "開発ツールの通知でこの会話を起こす条件を登録・解除します。",
      en: "Set or remove what notices from development tools wake this chat.",
      "zh-CN": "设置或解除由开发工具通知唤醒本对话的条件。",
    },
    "notice.bridge_tip": {
      ja: "指定したスレッドの投稿をこの会話に取り込む設定を管理します。",
      en: "Manage bringing posts from a chosen thread into this chat.",
      "zh-CN": "管理将指定话题的帖子引入本对话的设置。",
    },
    "settings.windows_logout_scope": {
      ja: "Windows 用（保存したログイン情報だけを削除。発行済みトークンは失効しません）",
      en: "Windows (deletes only the saved login; issued tokens stay valid)",
      "zh-CN": "Windows 用（仅删除已保存的登录信息；已签发的令牌不会失效）",
    },
    "settings.windows_codex_note": {
      ja: "対応する Windows 機のみ。自分の Codex ログインを対象機で共通に使います。認証情報はこのホストに個人別に保存し、Windows には渡しません。共用PCの管理者は実行内容を閲覧・変更できます。会話は同時に1つまで。停止後は新規開始してください。",
      en: "Supported Windows machines only. Your own Codex login is used on all of them. Credentials are stored per person on this host and are not handed to Windows. Administrators of a shared PC can see and change what runs. One chat at a time; after stopping, start a new one.",
      "zh-CN": "仅限支持的 Windows 机器。你自己的 Codex 登录在这些机器上通用。认证信息按个人保存在本主机，不会交给 Windows。共用电脑的管理员可以查看和更改执行内容。同时只能有一个对话；停止后请新建。",
    },
    "docref.links": {
      ja: "文書へのリンク",
      en: "Links to documents",
      "zh-CN": "文档链接",
    },
    "docref.make_procedure": {
      ja: "手順にする？",
      en: "Write it up as a procedure?",
      "zh-CN": "要写成步骤文档吗？",
    },
    "docref.help": {
      ja: "手順は tooldoc、研究室の情報は labdoc に記録し、保存した節をリンクします。自動転記はしません。",
      en: "Record procedures in tooldoc and lab information in labdoc, then link the saved section here. Nothing is copied automatically.",
      "zh-CN": "步骤记在 tooldoc，实验室信息记在 labdoc，然后在此链接保存的章节。不会自动转录。",
    },
    "docref.note_hint": {
      ja: "短い気づきは AI に tooldoc note <topic> \"一行\" と頼めます。研究室と非公開 GitHub の履歴に残ります。個人情報や秘密は書かないでください。",
      en: "For a short note, ask the AI to run tooldoc note <topic> \"one line\". It stays in the lab's and the private GitHub history. Do not write personal information or secrets.",
      "zh-CN": "简短的发现可以让 AI 执行 tooldoc note <topic> \"一行\"。内容会留在实验室和私有 GitHub 的历史中。请勿写入个人信息或机密。",
    },
    "docref.remove": {
      ja: "外す",
      en: "Remove",
      "zh-CN": "移除",
    },
    "docref.visible": {
      ja: "節名はこの枝を見られる全員に表示されます。本文の閲覧には文書側の権限が必要です。",
      en: "Section names are shown to everyone who can see this branch. Reading the text needs permission on the document side.",
      "zh-CN": "章节名会显示给所有能看到此分支的人。阅读正文需要文档侧的权限。",
    },
    "docref.kind": {
      ja: "文書の種類",
      en: "Kind of document",
      "zh-CN": "文档类型",
    },
    "docref.tooldoc": {
      ja: "手順（tooldoc）",
      en: "Procedures (tooldoc)",
      "zh-CN": "步骤（tooldoc）",
    },
    "docref.labdoc": {
      ja: "研究室（labdoc）",
      en: "Lab (labdoc)",
      "zh-CN": "实验室（labdoc）",
    },
    "docref.add": {
      ja: "節へのリンクを追加",
      en: "Add a link to a section",
      "zh-CN": "添加章节链接",
    },
    "docref.bad_id": {
      ja: "例のように節を指定してください（topic#section）。",
      en: "Give the section as in the example (topic#section).",
      "zh-CN": "请按示例指定章节（topic#section）。",
    },
    "docref.full": {
      ja: "登録済みか、上限の12件に達しています。",
      en: "Already added, or the limit of 12 is reached.",
      "zh-CN": "已添加，或已达到上限 12 条。",
    },
  }); /* i18n-end */
})();
