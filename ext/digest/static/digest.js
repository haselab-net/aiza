// ext/digest, the page part (ext/digest/README.md): the Email box's new-mail
// digest (新着まとめ) in aiza's page, through window.aizaExt (static/ext.js):
//   - the built-in "📨 Digest" folder's look, and digest sessions in it
//   - the 新着まとめ line on top of the to-do list, and each digest
//     session's item title and 📨 link there
//   - the digest page (/email/) over this page, Back for it, and its links
//     to aiza sessions opened here
(() => {
  "use strict";
  const t = window.t;

  // This file's own words (the deployment notes: the core dictionary has only the core
  // pages'). i18n.js is loaded before this file.
  /* i18n-begin */ window.aizaI18n.define({
    // digest
    "digest.wait_folder": {
      ja: "待ち",
      en: "Waiting",
      "zh-CN": "等待中",
    },
    "digest.fold": {
      ja: "新着まとめ",
      en: "Mail digest",
      "zh-CN": "新邮件摘要",
    },
    "digest.decide_archive": {
      ja: "✅ 既決にしてアーカイブ",
      en: "✅ Decided, archive",
      "zh-CN": "✅ 设为已决并归档",
    },
    "digest.decide_archive_tip": {
      ja: "このセッションの新着の項目を既決にしてから、セッションを止めてアーカイブし、次へ",
      en: "Mark this session's digest items decided, then stop and archive it and go to the next",
      "zh-CN": "先把此会话的新消息条目设为已决,再停止并归档会话,转到下一个",
    },
    "digest.decide_archive_confirm": {
      ja: "このセッションの新着の項目を既決にして(元のメールも片付きます)、セッションを止めてアーカイブしますか？",
      en: "Mark this session's digest items decided (the mails are tidied away too), then stop and archive the session?",
      "zh-CN": "把此会话的新消息条目设为已决(原邮件也会整理),并停止、归档此会话吗?",
    },
    "digest.merge_same": {
      ja: "🔗 同じ件にまとめる",
      en: "🔗 Merge as the same matter",
      "zh-CN": "🔗 合并为同一件事",
    },
    "digest.merge_same_tip": {
      ja: "別の人からの同じ件の項目にまとめる(元のメッセージと会話は相手の項目へ、このセッションは止めてアーカイブ)",
      en: "Merge into the item of the same matter from someone else (its messages and conversation go there; this session is stopped and archived)",
      "zh-CN": "合并到来自他人的同一件事的条目(消息和对话移到那里,此会话停止并归档)",
    },
    "digest.merge_pick": {
      ja: "どの項目と同じ件ですか(★ は手がかりが重なるもの)。このセッションの項目は既決になり、セッションは止めてアーカイブします。",
      en: "Which item is the same matter? (★: shares clues) This session's item becomes decided, and the session is stopped and archived.",
      "zh-CN": "与哪个条目是同一件事?(★ 表示线索重合)此会话的条目设为已决,会话停止并归档。",
    },
    "digest.merge_ok": {
      ja: "まとめる",
      en: "Merge",
      "zh-CN": "合并",
    },
    "digest.merge_none": {
      ja: "まとめられる相手の項目がありません",
      en: "No item to merge into",
      "zh-CN": "没有可合并的条目",
    },
    "digest.digest_archive": {
      ja: "新着まとめのアーカイブ",
      en: "Digest archive",
      "zh-CN": "Digest 归档",
    },
    "digest.close_digest_archive": {
      ja: "📨 新着まとめのアーカイブを閉じる",
      en: "📨 Close the Digest archive",
      "zh-CN": "📨 关闭 Digest 归档",
    },
    "digest.login_again": {
      ja: "ログインし直す",
      en: "Log in again",
      "zh-CN": "重新登录",
    },
    "digest.login_expired": {
      ja: "新着まとめの Claude のログインの期限が切れています。新しいメールをまとめられません",
      en: "The mail digest's Claude login has run out. New mail cannot be summarized.",
      "zh-CN": "新邮件汇总的 Claude 登录已过期,无法汇总新邮件",
    },
    "digest.login_out": {
      ja: "新着まとめの Claude がログインしていません。新しいメールをまとめられません",
      en: "The mail digest's Claude is not logged in. New mail cannot be summarized.",
      "zh-CN": "新邮件汇总的 Claude 未登录,无法汇总新邮件",
    },
    "digest.mail_digest": {
      ja: "📨 新着まとめ",
      en: "📨 Mail digest",
      "zh-CN": "📨 新邮件汇总",
    },
    "digest.new_mail_digest": {
      ja: "新着まとめ",
      en: "New mail digest",
      "zh-CN": "新邮件汇总",
    },
    "digest.no_watch_wakes_only_at": {
      ja: "見張りなし(日時でだけ起きる)",
      en: "No watch (wakes only at its date)",
      "zh-CN": "没有监视(只在设定时间唤醒)",
    },
    "digest.open_digest_archive_n": {
      ja: "📨 新着まとめのアーカイブを開く ({n})",
      en: "📨 Open the Digest archive ({n})",
      "zh-CN": "📨 打开 Digest 归档({n})",
    },
    "digest.open_digest_item": {
      ja: "新着まとめの項目を開く",
      en: "Open the digest item",
      "zh-CN": "打开汇总中的条目",
    },
    "digest.undecided": {
      ja: "未決",
      en: "Undecided",
      "zh-CN": "未决",
    },
    "digest.unread": {
      ja: "未読",
      en: "Unread",
      "zh-CN": "未读",
    },
    "digest.unread_u_undecided_d_waits": {
      ja: "未読 {u}・未決 {d}・成立した待ち {f}",
      en: "Unread {u} · Undecided {d} · Waits fulfilled {f}",
      "zh-CN": "未读 {u}・未决 {d}・已满足的等待 {f}",
    },
    "digest.inbox": {
      ja: "新着",
      en: "Inbox",
      "zh-CN": "新消息",
    },
    "digest.waits_met": {
      ja: "待ち成立",
      en: "Waits met",
      "zh-CN": "等待已满足",
    },
  }); /* i18n-end */

  const app = () => window.aizaExt.app;

  // ---- the 新着まとめ over this page (/email/, 2026-11-08) -------------------
  // Opened here rather than by moving to it, so voice mode keeps running. A
  // plain click on a link to /email/ (the 📨 row of やること) does the same.
  // It has a history entry of its own, so the browser's Back closes it
  // (2026-11-08: Back used to move the page under it, which then looked stuck).
  const emailOverlayEl = document.createElement("div");
  emailOverlayEl.id = "email-overlay";
  emailOverlayEl.className = "ext-overlay";
  emailOverlayEl.hidden = true;
  emailOverlayEl.innerHTML = `<div class="bar"><span></span><button class="close">${window.aizaIcons.icHTML(window.aizaIcons.ICON.close, "✕")}</button></div>`
    + `<div class="digest-login" hidden><span></span><button type="button"></button></div><iframe></iframe>`;
  window.aizaIcons.setLabel(emailOverlayEl.querySelector(".bar span"), t("digest.mail_digest"));
  emailOverlayEl.querySelector("iframe").title = t("digest.new_mail_digest");
  // Mount once, before loading the frame. Moving a live iframe resets its scroll.
  (document.getElementById("list-drawer") || document.body).appendChild(emailOverlayEl);

  let emailPushed = false;
  let emailAfterPop = null;
  function emailShown() { return !emailOverlayEl.hidden; }
  // The one place it is shown or hidden; the page's state follows
  // (app.overlay, the deployment notes).
  function setEmailShown(on) {
    emailOverlayEl.hidden = !on;
    if (on) checkMailLogin();
    if (app() && app().overlay) app().overlay(on ? "digest" : null);
  }
  // True while a popstate belongs to the overlay (its close, or Back while
  // it is open): the page's other popstate listeners leave it alone
  // (aizaExt back). Listener order alone cannot be relied on for that.
  function emailPopPending() { return !!emailAfterPop || (emailPushed && emailShown()); }
  // When the digest is off or not set up yet, /email/ itself is the setup
  // page (nginx's @email_off, ext/digest/static/digest-setup.js; 2026-11-17,
  // the user), so the frame always shows /email/.
  const frameEl = emailOverlayEl.querySelector("iframe");
  // The page's base ("" or a demo seat's "/r/<seat>", the deployment notes): the
  // frame's addresses start with it; links and rows keep the plain "/email/".
  const based = (u) => (typeof u === "string" && u.startsWith("/") && !u.startsWith("//") ? (window.aizaBase || "") + u : u);
  // Where the digest's page comes from (2026-11-29, the user): a host's own
  // https origin for its Email boxes (the backend's AIZA_INBOX_URL, given by /tasks/digest), else this page's own.
  // The frame's addresses are on it; its requests (below) are taken only from it.
  let inboxBase = "";
  let digestOn = false;
  const inboxReady = app().api("/tasks/digest").then((r) => {
    digestOn = !!(r && r.digest);
    if (r && typeof r.inbox === "string" && /^https:\/\/[a-z0-9.-]+(:\d+)?$/.test(r.inbox)) inboxBase = r.inbox;
  }).catch(() => {});
  const framed = (u) => (inboxBase && typeof u === "string" && u.startsWith("/email") ? inboxBase + u : based(u));
  const inboxOrigin = () => (inboxBase ? new URL(inboxBase).origin : location.origin);
  // Since 2026-11-25 the 新着 tab (the deployment notes, /inbox): the same frame
  // under the page's header, a tab's page rather than something over it --
  // no history entry of its own, no ✕ (another tab is how one leaves it).
  let asTab = false;
  function showAsTab() {
    if (asTab && emailShown()) return;
    asTab = true;
    emailOverlayEl.classList.add("as-tab");
    if (!frameEl.getAttribute("src")) inboxReady.then(() => { if (!frameEl.getAttribute("src")) frameEl.setAttribute("src", framed("/email/")); });
    setEmailShown(true);
  }
  function hideAsTab() {
    asTab = false;
    emailOverlayEl.classList.remove("as-tab");
    setEmailShown(false);
  }
  // A link to /email/... (the 📨 row, voice): the 新着 tab, at that page.
  function openInbox(src) {
    if (src && src !== "/email/") inboxReady.then(() => frameEl.setAttribute("src", framed(src)));
    app().showTab("inbox");
  }
  function hideEmailView(then) {
    const wasShown = emailShown();
    setEmailShown(false);
    if (wasShown && emailPushed) {
      emailPushed = false;
      emailAfterPop = then || (() => {});
      history.back();
    } else if (then) then();
  }
  // Capture: runs before the page's other popstate listeners, and keeps
  // them from seeing the overlay's own entry.
  window.addEventListener("popstate", (e) => {
    if (asTab) return;   // a tab: Back is the page's (a session over it)
    if (emailAfterPop) {
      const f = emailAfterPop;
      emailAfterPop = null;
      e.stopImmediatePropagation();
      f();
      return;
    }
    if (emailShown()) {
      setEmailShown(false);
      emailPushed = false;
      e.stopImmediatePropagation();
    }
  }, true);
  emailOverlayEl.querySelector(".close").addEventListener("click", () => hideEmailView());
  // A link in the digest to an aiza session: opened here, not inside the
  // frame (a navigation in the frame becomes a history entry of its own,
  // and Back then walks the frame instead of this page).
  async function sessionById(id) {
    const all = await app().refreshSessions().catch(() => app().sessions());
    return (all || app().sessions()).find((x) => x.id === id) || null;
  }
  async function openFromEmail(id) {
    const meta = await sessionById(id);
    // Over the 新着 tab: the session opens on top, and closing it comes back here.
    if (asTab) { if (meta) app().openSession(meta); return; }
    await new Promise((resolve, reject) => hideEmailView(() => {
      try { if (meta) app().openSession(meta); resolve(); } catch (e) { reject(e); }
    }));
  }
  async function openFromEmailNow(id) {
    const meta = await sessionById(id);
    if (meta) app().openSession(meta);
  }
  // ---- what the digest's page may ask of aiza (client.js `ask`) ----------------
  // The page in the frame -- which may be another origin, and is made by the
  // user's Email box, where a Claude reads outside mail -- never reaches aiza
  // itself: it asks this page, which does only these, only on sessions of the
  // digest group, and asks for the passkey itself (tap: the request came from a
  // press in the page).
  const DIGEST_GROUP = "digest";
  const SPEAK_PREF_RE = /^aiza-speak-(rate|voice|cvoice|engine)(-[a-z]{2})?$/;
  // a mail's subject, cut at 40 (the page put "digest: " before it until 2026-12-02; 📥 shows that now)
  const LABEL_RE = /^[^\n]{1,40}$/u;
  const CONV_RE = /^[0-9a-f-]{8,64}$/;
  // only a session of the digest: its kind, folder and group are the digest's own
  const startOk = (a) => !!a && typeof a.preset === "string" && /^(mail-tui|agent)$/.test(a.preset) && (a.cwd === "digest" || a.cwd === "")
    && a.group === DIGEST_GROUP && typeof a.label === "string" && LABEL_RE.test(a.label)
    && (!a.resume || (typeof a.resume === "string" && CONV_RE.test(a.resume)))
    && (a.initial_message === undefined || (typeof a.initial_message === "string" && a.initial_message.length <= 8000));
  window.aizaDigestInbox = { startOk };     // for the page's tests
  async function digestSessions() {
    const { sessions } = await app().api("/sessions");
    return (sessions || []).filter((x) => x.group === DIGEST_GROUP);
  }
  async function digestSession(sid) {
    if (typeof sid !== "string" || !/^[0-9a-f]{8,32}$/.test(sid)) throw new Error("bad session");
    const s = (await digestSessions()).find((x) => x.id === sid);
    if (!s) throw new Error("not a session of the mail digest");
    return s;
  }
  const inboxPost = (path, body, tap) => {
    const call = () => app().api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return tap ? app().withUnlockRetry(call) : call();
  };
  async function inboxOp(op, a, tap) {
    if (op === "sessions") {
      return { sessions: (await digestSessions()).map((x) => ({ id: x.id, alive: x.alive, archived: !!x.archived, stopped: !!x.stopped,
        claude_session_id: x.claude_session_id || "" })) };
    }
    if (op === "screen") { await digestSession(a.sid); const r = await app().api(`/sessions/${a.sid}/screen`); return { text: String((r && r.text) || "") }; }
    if (op === "send") {
      await digestSession(a.sid);
      if (typeof a.text !== "string" || !a.text.trim() || a.text.length > 8000) throw new Error("bad text");
      return inboxPost(`/sessions/${a.sid}/messages`, { text: a.text, submit: true }, tap);
    }
    if (op === "stop" || op === "archive" || op === "stop-later") { await digestSession(a.sid); return inboxPost(`/sessions/${a.sid}/${op}`, {}, tap); }
    // 「AIで続きから」: the one way to wake a digest session (2026-12-04: running, stopped or put away -- brought back)
    if (op === "continue") {
      await digestSession(a.sid);
      if (a.text !== undefined && (typeof a.text !== "string" || a.text.length > 8000)) throw new Error("bad text");
      return inboxPost("/digest/continue", { session: a.sid, ...(a.text ? { message: a.text } : {}) }, tap);
    }
    if (op === "open") { await digestSession(a.sid); await openFromEmail(a.sid); return { ok: true }; }
    // An unexpected error on the digest's page (the deployment notes): to the desk as an extension's page -- the kind,
    // the route, the status and the function only; never its words (they could be a mail's).
    if (op === "desk_auto") {
      const W = /^[A-Za-z_][A-Za-z0-9_.]{0,59}$/;
      app().deskAuto({
        method: /^(GET|POST)$/.test(a.method) ? a.method : "-",
        path: typeof a.path === "string" && /^\/[A-Za-z0-9_<>./-]{0,120}$/.test(a.path) ? a.path : "-",
        status: Number.isInteger(a.status) && a.status >= 0 && a.status < 600 ? a.status : null,
        type: typeof a.type === "string" && W.test(a.type) ? a.type : "Error",
        fn: typeof a.fn === "string" && /^[A-Za-z0-9_$.<>@/-]{1,60}(:\d{1,6}){0,2}$/.test(a.fn) ? a.fn : "",
      });
      return { ok: true };
    }
    // 読み上げ (2026-12-03, the user): since the page came
    // from its own origin (2026-11-29) it has neither aiza's voice settings (this page's localStorage,
    // the deployment notes) nor aiza's login for Google's voices (/agents/tts). It reads the settings from here,
    // writes its own changes here, and has Google's voices fetched here. Not the output device: its
    // ids are per origin.
    if (op === "speak_prefs") {
      const prefs = {};
      try {
        for (let i = 0; i < localStorage.length; i++) {
          const k = localStorage.key(i);
          if (SPEAK_PREF_RE.test(k) || k === "aiza-lang") prefs[k] = String(localStorage.getItem(k) || "").slice(0, 300);
        }
      } catch (e) { /* none */ }
      return { prefs };
    }
    if (op === "speak_set") {
      if (typeof a.key !== "string" || !SPEAK_PREF_RE.test(a.key) || typeof a.value !== "string" || a.value.length > 300) throw new Error("bad setting");
      try { localStorage.setItem(a.key, a.value); } catch (e) { /* this time only */ }
      return { ok: true };
    }
    if (op === "tts_voices") {
      const r = await fetch((window.aizaBase || "") + "/agents/tts/voices", { credentials: "same-origin" });
      if (!r.ok) throw new Error(String(r.status));
      return { voices: (await r.json()).voices || [] };
    }
    if (op === "tts") {
      if (typeof a.voice !== "string" || !/^[A-Za-z0-9._-]{1,100}$/.test(a.voice) || typeof a.text !== "string" || !a.text.trim() || a.text.length > 2000) {
        throw new Error("bad tts");
      }
      const r = await fetch((window.aizaBase || "") + "/agents/tts", { method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ voice: a.voice, text: a.text }) });
      if (!r.ok) throw new Error(String(r.status));
      return { blob: await r.blob() };
    }
    if (op === "start") {
      if (!startOk(a)) throw new Error("not a session of the mail digest");
      if (a.replace_session) await digestSession(a.replace_session);
      const body = { preset: a.preset, label: a.label, cwd: a.cwd, group: DIGEST_GROUP, cols: 100, rows: 40,
        ...(a.resume ? { resume: a.resume } : {}), ...(a.replace_session ? { replace_session: a.replace_session } : {}),
        ...(a.initial_message ? { initial_message: a.initial_message } : {}),
        // a new one 会話だけ (画面なし) (2026-12-11, the user); one already there keeps what it is
        ...(a.preset === "mail-tui" && !a.replace_session ? { chat: true } : {}) };
      let m;
      try { m = await inboxPost("/sessions", body, tap); }
      catch (e) {   // a host without the Email box's 会話だけ yet: with a screen, as before
        if (!body.chat || !/まだこのホストに入っていません/.test(String((e && e.message) || ""))) throw e;
        delete body.chat;
        m = await inboxPost("/sessions", body, tap);
      }
      return { id: m.id, claude_session_id: m.claude_session_id || "" };
    }
    throw new Error("unknown request");
  }
  window.addEventListener("message", async (ev) => {
    const d = ev.data;
    if (!d || d.aizaInbox !== 1 || typeof d.op !== "string" || ev.source !== frameEl.contentWindow) return;
    await inboxReady;
    if (ev.origin !== inboxOrigin()) return;
    const reply = (o) => { try { ev.source.postMessage({ aizaInbox: 1, id: d.id, ...o }, ev.origin); } catch (e) { /* the frame moved on */ } };
    try { reply({ result: await inboxOp(d.op, d.args || {}, d.tap === true) }); }
    catch (e) { reply({ error: String((e && e.message) || e), unlockRequired: !!(e && e.unlockRequired), runningSession: (e && e.runningSession) || undefined }); }
  });

  // The page's light or dark and its theme's base and accent (2026-12-16): the inbox page is on another origin and has
  // no aiza-theme / aiza-base / aiza-accent of its own, so it is told, when its frame loads and whenever <html>'s .light,
  // data-base or data-accent changes (its THEME_SCRIPT takes the message; "" is the default set).
  const sendTheme = () => {
    try {
      const o = new URL(frameEl.src).origin, h = document.documentElement;
      frameEl.contentWindow.postMessage({ aizaInbox: 1, theme: h.classList.contains("light") ? "light" : "dark",
        base: h.dataset.base || "", accent: h.dataset.accent || "" }, o);
    } catch (e) { /* no frame yet */ }
  };
  frameEl.addEventListener("load", sendTheme);
  new MutationObserver(sendTheme).observe(document.documentElement, { attributes: true, attributeFilter: ["class", "data-base", "data-accent"] });
  emailOverlayEl.querySelector("iframe").addEventListener("load", (e) => {
    // A frame on another origin (the inbox's, the passkey window): its Location is handed out, but reading
    // any of it throws SecurityError (desk-auto, 2026-12-05: three reports from here) -- read inside the try.
    let win, doc, loc;
    try { win = e.target.contentWindow; doc = e.target.contentDocument; loc = win.location; void loc.pathname; } catch (err) { return; }
    // The inbox origin's ticket (aiza-gateway's /agents/inbox-ticket) shows its pages in the frame: the passkey
    // window, and the setup when the box has no digest yet. Taken for "got to /agents", they were put back to
    // /email/, which sent the frame to the ticket again -- a loop behind a hidden tab (2026-12-02, the user).
    if (loc.pathname === (window.aizaBase || "") + "/agents/inbox-ticket") return;
    if (loc.pathname.startsWith((window.aizaBase || "") + "/agents")) {
      // Got there anyway: put the digest back and open the session here.
      // The frame's own move is already a history entry, so the overlay is
      // just hidden (no history.back(), which would walk the frame).
      const id = loc.hash.slice(1);
      loc.replace(framed("/email/"));
      setEmailShown(false);
      emailPushed = false;
      if (/^[0-9a-f]{8,32}$/.test(id)) openFromEmailNow(id);
      return;
    }
    // The digest opens a session with `location.href = "/agents/#<id>"`
    // (「AIを開く」, a script, not a link): stopped before it happens
    // (Navigation API) and opened here.
    const toAgents = (url) => {
      const u = new URL(url, loc.href);
      return u.origin === location.origin && u.pathname.startsWith((window.aizaBase || "") + "/agents")
        && u.pathname !== (window.aizaBase || "") + "/agents/inbox-ticket" ? u : null;   // its reload after the passkey too
    };
    // The setup page's links (?digest-claude: the Email box's Claude login,
    // ?digest-setup) are done here too: caught like the others, they used to
    // only hide the frame, so 「もう一度ログイン」 did nothing (2026-11-29, the
    // user).
    const go = (u) => {
      const id = u.hash.slice(1);
      if (u.searchParams.has("digest-claude")) startMailLogin();
      else if (u.searchParams.has("digest-setup")) openInbox();
      else if (/^[0-9a-f]{8,32}$/.test(id)) openFromEmail(id);
      else hideEmailView();
    };
    if (win.navigation) {
      win.navigation.addEventListener("navigate", (ev) => {
        const u = toAgents(ev.destination.url);
        if (!u || !ev.cancelable) return;
        ev.preventDefault();
        go(u);
      });
    }
    doc.addEventListener("click", (ev) => {
      const a = ev.target.closest && ev.target.closest("a[href]");
      const u = a && toAgents(a.getAttribute("href"));
      if (!u) return;
      ev.preventDefault();
      go(u);
    }, true);
  });

  // ---- the to-do list (the deployment notes) -------------------------------------------
  // The digest's counts (GET /tasks/digest): one line on top, and each
  // digest session's item (its title, and 📨 to the item).
  let todoDigest = null;
  let todoMailbox = false;
  let todoBox = false;
  let todoWatches = null;
  function digestItemFor(s) {
    const items = (todoDigest && todoDigest.items) || {};
    for (const v of Object.values(items)) {
      if (v.session === s.id || (v.claude && v.claude === s.claude_session_id)) return v;
    }
    return null;
  }

  // /agents/?digest-setup: the 新着まとめ (and so its setup) opened right
  // away. /agents/?digest-claude: the setup page's Claude Code login for the
  // Email box -- the same login chat as the settings screen's (a URL to open,
  // then the code pasted back; POST /claude-auth/login, scope "mail"), made
  // and opened here (the passkey asked for when needed).
  const params = new URLSearchParams(location.search);
  for (const k of ["digest-setup", "digest-claude"]) {
    if (!params.has(k)) continue;
    const u = new URL(location.href);
    u.searchParams.delete(k);
    history.replaceState(history.state, "", u.pathname + u.search + u.hash);
    if (k === "digest-setup") setTimeout(() => openInbox(), 0);
    else setTimeout(() => startMailLogin(), 0);
  }
  // 新着まとめの Claude のログイン (2026-12-03, the user via the aiza 担当): when the digest is on and the Email box's
  // Claude is logged out or its login has run out, a line over the page with 「ログインし直す」.
  // Asked when the page is shown, at most every 2 minutes (GET /claude-auth?scope=mail).
  const loginEl = emailOverlayEl.querySelector(".digest-login");
  loginEl.querySelector("button").textContent = t("digest.login_again");
  loginEl.querySelector("button").addEventListener("click", () => { loginAsked = 0; startMailLogin(); });
  let loginAsked = 0;
  async function checkMailLogin() {
    if (Date.now() - loginAsked < 120000) return;
    loginAsked = Date.now();
    await inboxReady;
    if (!digestOn) { loginEl.hidden = true; return; }
    const st = await app().api("/claude-auth?scope=mail").then((r) => r && r.mail).catch(() => null);
    const out = !!st && !st.error && (!st.loggedIn || st.expired);
    loginEl.querySelector("span").textContent = out ? t(st.loggedIn ? "digest.login_expired" : "digest.login_out") : "";
    loginEl.hidden = !out;
  }
  async function startMailLogin() {
    try {
      const meta = await app().withUnlockRetry(() => app().api("/claude-auth/login", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scope: "mail" }),
      }));
      await app().openSessionById(meta.id);
    } catch (e) {
      alert(t("common.could_not_start_login_err", { err: e.message }));
    }
  }

  // 「既決にしてアーカイブ」 in a digest session's chat ⋯ (2026-12-02, the
  // user): its items 既決 the way the digest's page decides them (the
  // backend's POST /digest/decide, which asks the box), then the session
  // stopped (Ctrl+C twice: its log written out, as the page's cleanup does)
  // and archived by the page; then the box is told it is gone.
  const decidePost = (sid, step) => app().withUnlockRetry(() => app().api("/digest/decide", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ session: sid, step }) }));
  function paneActions(s) {
    if (!s || s.owner || s.group !== DIGEST_GROUP) return [];
    return [{
      label: t("digest.decide_archive"), title: t("digest.decide_archive_tip"),
      // 既決 also tidies the mail away at its source (done-sync): asked first, by 🗑 (2026-12-02)
      risky: true, confirm: t("digest.decide_archive_confirm"),
      run: async () => {
        await decidePost(s.id, "decide");
        if (s.alive !== false && !s.stopped) {
          // stopped later, once quiet (2026-12-09, the user)
          await app().withUnlockRetry(() => app().api(`/sessions/${s.id}/stop-later`, { method: "POST" })).catch(() => {});
        }
        return true;
      },
      archived: () => decidePost(s.id, "archived"),
    }, {
      // 「同じ件にまとめる」 (2026-12-04, the user): the item of this session merged into
      // another item of the same box (chosen here, the same matter first: the box ranks
      // them), then this session stopped and archived as above. The box tells the
      // other item's session (its autostart), with the way to read this conversation.
      label: t("digest.merge_same"), title: t("digest.merge_same_tip"),
      run: async () => {
        const r = await app().withUnlockRetry(() => app().api(`/digest/merge-cands?session=${encodeURIComponent(s.id)}`));
        if (!r.items || !r.items.length) { app().toast(t("digest.merge_none")); return false; }
        const v = await app().ask({ title: t("digest.merge_same"), text: t("digest.merge_pick"), ok: t("digest.merge_ok"),
          fields: [{ name: "to", type: "choice", options: r.items.slice(0, 20).map((x) => ({
            value: x.id, label: `${x.same ? "★ " : ""}${x.title || x.id}${x.time ? ` (${x.time.slice(5, 10).replace("-", "/")})` : ""}` })) }] });
        if (!v || !v.to) return false;
        await app().withUnlockRetry(() => app().api("/digest/merge", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ session: s.id, to: v.to }) }));
        if (s.alive !== false && !s.stopped) {
          // stopped later, once quiet (2026-12-09, the user)
          await app().withUnlockRetry(() => app().api(`/sessions/${s.id}/stop-later`, { method: "POST" })).catch(() => {});
        }
        return true;
      },
      archived: () => decidePost(s.id, "archived"),
    }];
  }

  window.aizaExt.register("digest", {
    paneActions,
    // The built-in folder (the backend's api.folder): fixed, not dragged,
    // shown once it has something in it, its archived sessions in a list of
    // their own. Unlike the archive it stays open across reloads and when
    // coming back from one of its sessions (2026-10-25, at the user's
    // request), also under its own older key.
    folders: [{
      id: "digest", label: "📨 " + t("digest.fold"), draggable: false, hideWhenEmpty: true, ownArchive: true,
      archiveOpen: "digest.open_digest_archive_n", archiveClose: "digest.close_digest_archive",
      archiveName: "digest.digest_archive", archiveIcon: "📨",
      openKey: "aiza-digest-open",
    }, {
      id: "digest-wait", label: t("digest.wait_folder"), draggable: false, hideWhenEmpty: true,
    }],
    // The digest page's sessions (group "digest") land in it.
    folderOf: (s) => (s.group === "digest" ? "digest" : null),
    todo: {
      load: () => app().api("/tasks/digest").then((r) => { todoDigest = r.digest; todoMailbox = !!r.mailbox; todoBox = !!r.box; todoWatches = r.watches || null; }).catch(() => {}),
      rows(s) {
        const out = [];
        const di = digestItemFor(s);
        if (di) out.push({ title: di.title || null, href: di.url || null, icon: "📨", tip: t("digest.open_digest_item") });
        // What it waits for (digest/watch.mjs, 2026-11-20): the watches a box
        // session left, or -- sleeping with none -- that only its date wakes it.
        const ws = todoWatches && todoWatches[s.id];
        if (ws && ws.length) out.push({ note: "👁 " + ws.join(" / ") });
        else if (todoWatches && s.preset === "mail-tui" && s.task && s.task.state === "snooze") out.push({ note: "⏰ " + t("digest.no_watch_wakes_only_at") });
        return out;
      },
      // Always there when this user's box has the digest (2026-11-10, the
      // user), with or without news.
      extraRows() {
        const dg = todoDigest;
        // No digest in the box yet: the same row, to start it (2026-11-17).
        if (!dg && !todoMailbox) return todoBox ? [{ href: "/email/", icon: "📨", who: t("digest.new_mail_digest"), msg: t("common.start"), className: "digest" }] : [];
        // The numbers always, also 0 and also when the box did not answer
        // ("?") -- not 開く (2026-11-23, the user).
        const n = (k) => (dg ? dg[k] || 0 : "?");
        const msg = t("digest.unread_u_undecided_d_waits").replace("{u}", n("unread")).replace("{d}", n("undecided")).replace("{f}", n("fired"));
        // The numbers as parts too (2026-11-23, the user): the page sets the
        // words small, next to 一覧 | 🌳 木.
        const parts = [[t("digest.unread"), n("unread")], [t("digest.undecided"), n("undecided")], [t("digest.waits_met"), n("fired")]];
        return [{ href: "/email/", icon: "📨", who: t("digest.new_mail_digest"), msg, parts, className: "digest" }];
      },
    },
    // The extension owns both the settings UI and its API; the host only adopts the card.
    slots: {
      settings(el) {
        const heading = document.createElement("h3");
        heading.dataset.setCard = "digest";
        heading.textContent = t("digest.fold");
        const body = document.createElement("div");
        el.append(heading, body);
        window.aizaDigestSetup.mount(body, { embedded: true });
      },
    },
    // 新着, between 仕事 and 設定 (the deployment notes).
    tabs: [{ id: "inbox", label: t("digest.inbox"), path: "/inbox", show: () => showAsTab(), hide: () => hideAsTab() }],
    links: [{
      match: (url, el) => typeof url === "string" && url.startsWith("/email/") && !(el && emailOverlayEl.contains(el)),
      open: (url) => openInbox(url),
    }],
    back: () => emailPopPending(),
    closeOverlay(then) {
      if (!emailShown() || asTab) return false;   // the 新着 tab is not over anything
      hideEmailView(then);
      return true;
    },
  });
})();
