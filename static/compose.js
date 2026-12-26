// Writing to a session (aiza): sending, the text kept for its own session
// (unsentFor), the box, the @ reference, attachments.
//
// One of the page's own scripts (the deployment notes): one global scope
// with the others, loaded after voice.js and before app.js, in this order:
// form, settings, keys, api, links, search, sessionops, compose. What runs
// here at load uses only this file and the earlier ones. Moved out of
// app.js 2026-11-24 as it was; the indentation is app.js's.
"use strict";

  // This file's own elements of the page (only it uses them; from page.js, 2026-11-24).
  const { ICON: composeIcon, ic: composeIc, setLabel: composeLabel } = window.aizaIcons;
  const runBtn = document.getElementById("run-btn");

  // submit=false is the 送信 button: the characters, no Enter. The box is
  // still cleared -- the text has left for the pane either way, and what it
  // looks like there is the screen panel's job, not the composer's.
  // submit=true with an empty box is a bare Enter, which is how 実行 answers
  // a selection menu or a "press Enter to continue" without the soft keyboard.
  // What the user made for a session but could not land there because the
  // answer came after they had moved to another session: a failed send's text, an
  // attached file's path. Kept for that session in this page and put back
  // into the box when it is opened again -- never into another session's
  // box, from where the next send would go to the wrong session.
  const unsent = new Map();
  const unsentKey = (sid, owner) => `${owner || ""}/${sid}`;
  function unsentFor(sid, owner, text, before) {
    const k = unsentKey(sid, owner);
    const had = unsent.get(k);
    unsent.set(k, !had ? text : before ? `${text}\n${had}` : `${had}${/\s$/.test(had) ? "" : " "}${text}`);
  }
  // A card's half-made or late answer put in the box (ui.toBox) stays in this tab's sessionStorage
  // until it is sent or the user empties the box: a page the phone reloads, or another chat opened
  // meanwhile, has it back. While a chat has such words its whole box is what is kept.
  const boxKey = (sid, owner) => `aiza-box-draft:${owner || ""}:${sid}`;
  const boxGoing = new Set();         // box keys whose words are being sent
  let boxLeaving = false;             // emptied because the chat is left (ui.resetDraft)
  let boxShown = null;                // the box key whose kept words have been looked at for the box
  const boxGet = (k) => ui.copies.get(k);             // api.js: a host, root or Email chat's only while its window is open
  const boxSet = (k, text) => (text ? ui.copies.keep(k, text) : (ui.copies.drop(k), true));
  // The box changed: what is kept follows it. Empty counts only when the user emptied it (emptied).
  function boxFollow(emptied) {
    if (!chatNow.id || boxLeaving) return;
    const k = boxKey(chatNow.id, chatNow.owner);
    if (boxGet(k) !== null && (textEl.value.trim() || emptied)) boxSet(k, textEl.value.trim() ? textEl.value : "");
  }
  // The words went: only what was written since stays.
  function boxSent(sid, owner, text) {
    const k = boxKey(sid, owner);
    boxGoing.delete(k);
    if (chatNow.id === sid && (chatNow.owner || null) === (owner || null)) boxFollow(true);
    else if (boxGet(k) === text) boxSet(k, "");
  }
  function restoreUnsent(meta) {
    const bk = boxKey(meta.id, meta.owner);
    const kept = boxGoing.has(bk) ? null : boxGet(bk);
    boxShown = ui.copies.waits(bk) ? null : bk;         // waiting for its window: ui.boxCopiesOpen
    if (kept && !textEl.value.includes(kept)) {
      textEl.value = textEl.value ? `${kept}\n${textEl.value}` : kept;
      autoResizeTextarea();
    }
    const k = unsentKey(meta.id, meta.owner);
    const text = unsent.get(k);
    if (text === undefined) return;
    unsent.delete(k);
    textEl.value = textEl.value ? `${text}\n${textEl.value}` : text;
    autoResizeTextarea();
  }

  // The passkey window is known to be open (again): kept words that waited for it go into the box now; ones
  // that were there already are kept as the box has them.
  ui.boxCopiesOpen = () => {
    const k = chatNow.id && boxKey(chatNow.id, chatNow.owner);
    if (!k || boxGet(k) === null || boxGoing.has(k)) return;
    if (boxShown === k) boxSet(k, textEl.value.trim() ? textEl.value : "");
    else restoreUnsent({ id: chatNow.id, owner: chatNow.owner });
  };

  function isCodexUsageCommand(name) {
    const meta = chatNow.meta;
    return !chatNow.owner && (name === "usage" || name === "context") &&
      meta?.preset === "codex-chat" && meta.tmux_location === "container" && !meta.read_only;
  }

  async function readCodexUsage(name, sid) {
    try {
      const data = await api(`/sessions/${encodeURIComponent(sid)}/codex-usage`);
      if (chatNow.id !== sid || chatNow.owner) return;
      const format = (n) => Number(n).toLocaleString();
      const lines = name === "usage"
        ? (data.windows || []).map((w) => t("limit.usage_window", { minutes: format(w.minutes), used: format(w.used) }))
        : data.context ? [t("limit.context_tokens", { used: format(data.context.used), size: format(data.context.size) })] : [];
      ui.toast(lines.length ? lines.join(" · ") : t("limit.no_measurement"));
    } catch (_) {
      if (chatNow.id === sid && !chatNow.owner) ui.toast(t("limit.no_measurement"));
    }
  }

  function sideCommand() {
    const meta = chatNow.meta, k = sessionKind(meta);
    if (!chatNow.id || !rcOwnerIsSelf(meta, chatNow.owner) || meta?.read_only || k.login) return null;
    return k.ai === "codex" ? "side" : k.ai === "claude" ? "btw" : null;
  }

  async function send(submit) {
    const text = textEl.value;
    if (!chatNow.id) return;
    const rootModel = submit && ccIsRootCodexChat() && /^\/model(?:\s+([\s\S]+))?$/.exec(text.trim());
    if (rootModel) {
      if (ccCanOpenRootPicker("model")) {
        textEl.value = ""; autoResizeTextarea(); boxFollow(true);
        void ccOpenRootPicker("model", rootModel[1]?.trim());
      } else if (!ccRootPicker) ui.toast(t("cc.model_unavailable"));
      return;
    }
    if (!text.trim() && !submit) return;
    // Keep the original draft for recovery. The owner's side-question API speaks /btw.
    const cmd = sideCommand();
    const match = submit && /^\/(btw|side)(?:\s+([\s\S]*))?$/.exec(text.trim());
    if (match && (match[1] === "side" ? cmd === "side" : !chatNow.owner || cmd)) {
      const question = match[2] || "";
      if (!question) { slashHide(); textEl.value = text.trim() + " "; textEl.focus(); return; }
      // ついでの質問 (the deployment notes): answered beside the work, never typed into the pane, also while it is
      // working or stopped (no resume); the card shows it (chat.js btwShow)
      const sid = chatNow.id;
      textEl.value = ""; autoResizeTextarea(); boxFollow(true);
      try {
        const r = await withUnlockRetry(() => api(sessionPath(sid, "/messages", null), {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: "/btw " + question, submit: true, typed: true, send_id: newSendId() }),
        }));
        if (chatNow.id === sid && r && r.btw) document.dispatchEvent(new CustomEvent("aiza-btw", { detail: { item: r.btw } }));
      } catch (e) {
        if (chatNow.id === sid && !textEl.value) { textEl.value = text; autoResizeTextarea(); }
        ui.toast(t("compose.sending_failed_err", { err: e.message }), { error: true });
      }
      return;
    }
    const command = text.trim().slice(1);
    if (submit && text.trim().startsWith("/") && isCodexUsageCommand(command)) {
      textEl.value = "";
      autoResizeTextarea();
      boxFollow(true);
      return readCodexUsage(command, chatNow.id);
    }
    const sid = chatNow.id, owner = chatNow.owner;
    const label = (chatNow.meta && chatNow.meta.label) || sid;
    const here = () => chatNow.id === sid && chatNow.owner === owner;   // the box is still that session's
    const sendId = newSendId();
    // An open question card takes the words as its その他 (chat.js askTakeText,
    // 2026-12-05): sent past it, they closed it as 「答えずにチャットで書く」.
    // An empty 実行 is the card's 送る (2026-12-06).
    if ((text.trim() || submit) && askTakeText(text)) { textEl.value = ""; autoResizeTextarea(); boxFollow(true); return; }
    textEl.value = "";
    autoResizeTextarea();
    if (text.trim()) boxGoing.add(boxKey(sid, owner));
    // A pane still takes a bare Enter. A chat has no pending terminal input.
    if (!text.trim() && sessionKind(chatNow.meta).chat) return;
    // Stopped: resumed first, and the text goes in once it can take it
    // (2026-11-27, the user). The server
    // says so too (409 stopped) when this page did not know yet.
    if (chatNow.meta && chatNow.meta.alive === false && !chatNow.meta.pty_login && !HEADLESS_PRESETS.includes(chatNow.preset)) {
      return sendResuming(sid, owner, label, text, submit, here, sendId);
    }
    // Immediate feedback: a headless turn can take several seconds and
    // produces no output at all until it's fully done, which otherwise
    // looks exactly like nothing is happening.
    if (HEADLESS_PRESETS.includes(chatNow.preset)) {
      if (!text.trim()) return;
      addThinkingIndicator();
    }
    try {
      // withUnlockRetry: a host/root session's first message after the
      // 15-minute window has closed pops the passkey prompt right here,
      // then re-sends this same text automatically once it succeeds
      // (the design notes).
      await withUnlockRetry(() => api(sessionPath(sid, "/messages", owner), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        // typed: from this page's own box (the send gate counts only these).
        body: JSON.stringify({ text, submit: !!submit, typed: true, send_id: sendId }),
      }));
      if (text.trim()) boxSent(sid, owner, text);
    } catch (e) {
      if (e.stopped) return sendResuming(sid, owner, label, text, submit, here, sendId);
      putBack(sid, owner, label, text, here, e.message);
    }
  }

  // The box was already cleared (so a *successful* send doesn't flash the
  // old text back before the reply arrives) -- without this, a POST failure
  // (a network blip on the phone, aiza-backend-proxy's socket-activation
  // cold start, a transient 502/504) silently dropped the message with zero
  // indication (2026-08-17). The text
  // goes back where the user was, prepended (2026-08-29): by the time the
  // failure is known they may have started typing something new.
  function putBack(sid, owner, label, text, here, why) {
    if (!text) { ui.toast(t("compose.sending_failed_err", { err: why }), { error: true }); return; }
    boxGoing.delete(boxKey(sid, owner));
    if (!here()) {
      // Moved to another session meanwhile: the text waits for its own.
      if (!(boxGet(boxKey(sid, owner)) || "").includes(text)) unsentFor(sid, owner, text, true);
      ui.toast(t("compose.sending_label_failed_err", { label, err: why }) + "\n"
        + t("compose.open_session_unsent_text_back"), { error: true });
      return;
    }
    textEl.value = textEl.value ? `${text}\n${textEl.value}` : text;
    autoResizeTextarea();
    ui.toast(t("compose.sending_failed_err", { err: why }) + "\n" + t("common.try_again"), { error: true });
  }

  // An answer pressed as its card became words (chat.js): sent as an ordinary message, once the pane
  // takes input (wait_ready: the card's menu may still be up in the terminal). Not "typed": the
  // question's words in it are the AI's. Not sent, it goes to that chat's box.
  ui.sendCardAnswer = async (sid, owner, text) => {
    const here = () => chatNow.id === sid && (chatNow.owner || null) === (owner || null);
    const label = (here() && chatNow.meta && chatNow.meta.label) || sid;
    if (here() && openAskCard()) { ui.toBox(sid, owner, text); return false; }   // the next card is up: no typing past it
    try {
      await withUnlockRetry(() => api(sessionPath(sid, "/messages", owner), {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, submit: true, wait_ready: true, send_id: newSendId() }),
      }));
      return true;
    } catch (e) {
      if (!here()) boxAdd(sid, owner, text);
      putBack(sid, owner, label, text, here, e.message);
      if (here()) boxSet(boxKey(sid, owner), textEl.value);
      return false;
    }
  };
  // Words for that chat's box, after what is written there; kept for it when another chat is open.
  const boxAdd = (sid, owner, text) => {
    const k = boxKey(sid, owner), had = boxGet(k);
    return boxSet(k, had ? `${had}\n${text}` : text);
  };
  ui.toBox = (sid, owner, text) => {
    if (chatNow.id !== sid || (chatNow.owner || null) !== (owner || null)) {
      if (!boxAdd(sid, owner, text)) unsentFor(sid, owner, text, false);
      return;
    }
    // the chat's history can be here before what was kept is back in the box: that first, not written over
    if (boxShown !== boxKey(sid, owner)) restoreUnsent({ id: sid, owner });
    textEl.value = textEl.value.trim() ? `${textEl.value}\n${text}` : text;
    autoResizeTextarea();
    boxSet(boxKey(sid, owner), textEl.value);
  };

  // A send to a stopped session: resume it as ↻ would (resumeBody, same
  // passkey handling), then send with wait_ready -- the server types it in
  // only once the resumed pane takes input. If it cannot be resumed, or does
  // not come up in time, nothing is sent and the text goes back to the box
  // with why; it is never dropped.
  async function sendResuming(sid, owner, label, text, submit, here, sendId = newSendId()) {
    if (!text.trim()) {
      // a bare Enter or nothing: not worth resuming for
      ui.toast(t("compose.session_is_stopped"));
      return;
    }
    let nid;
    const delivery = {};
    try {
      nid = await resumeToSend(sid, owner, here, delivery);
    } catch (e) {
      putBack(sid, owner, label, text, here, e.message);
      return;
    }
    const hereNow = () => chatNow.id === nid && (chatNow.owner || null) === (owner || null);
    const was = boxKey(sid, owner), now = boxKey(nid, owner || null);
    if (was !== now) {                  // resumed under another id: the kept words go with it
      const kept = boxGet(was);
      if (kept !== null && boxSet(now, kept)) boxSet(was, "");
      boxGoing.delete(was);
      boxGoing.add(now);
    }
    try {
      await withUnlockRetry(() => api(sessionPath(nid, "/messages", owner), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, submit: !!submit, typed: true, wait_ready: true, send_id: sendId, ...delivery }),
      }));
      boxSent(nid, owner || null, text);
    } catch (e) {
      const why = e.notReadyWait ? t("compose.resumed_not_ready", { s: e.notReadyWait }) : e.message;
      putBack(nid, owner || null, label, text, hereNow, why);
    }
  }

  // Grows the composer with its content instead of scrolling a long draft
  // inside a fixed-height box (2026-08-16, at the user's request) -- CSS's
  // own max-height still caps it (see #composer textarea), past which this
  // just leaves the browser's normal internal scrollbar to take over.
  // Resetting to "auto" before reading scrollHeight is required, not just
  // stylistic: scrollHeight otherwise reports the *current* (possibly
  // still-large, from before text was deleted) height's content, so a
  // shrinking edit would never shrink the box back down.
  ui.resetDraft = () => {
    boxLeaving = true;                  // what is kept of it waits for this chat
    boxShown = null;
    try {
      textEl.value = "";
      textEl.dispatchEvent(new Event("input", { bubbles: true }));
    } finally { boxLeaving = false; }
  };
  function autoResizeTextarea() {
    ui.drawComposerAction();
    textEl.style.height = "auto";
    textEl.style.height = `${textEl.scrollHeight}px`;
    boxFollow(false);
  }
  textEl.addEventListener("input", () => { autoResizeTextarea(); boxFollow(true); });
  // "@" in the box (plan stage 14): pick a session to point the agent at.
  // What goes in is a reference the agent reads with `aiza-session show`;
  // what it may read is decided by the backend, not here.
  const refPick = document.createElement("div");
  refPick.id = "ref-pick"; refPick.hidden = true;

  document.getElementById("composer").appendChild(refPick);
  function sessionRefToken(s) {
    const ref = s.owner ? `${s.owner}/${s.id}` : s.id;
    const how = refKind(s) ? `${ref} --tail` : ref;     // one behind the window has no summary
    return `[AI座参照 s:${ref} 「${s.label || s.id}」 — aiza-session show ${how} で読める] `;
  }
  // "email", "root", "host" or "home" for a session behind the window (another person's: as their backend says), else null
  function refKind(s) {
    if (s.locked_kind !== undefined) return s.locked_kind;
    const k = sessionKind(s);
    return k.atHome ? "home" : k.place === "mail" ? "email" : k.place === "root" || k.place === "host" ? k.place : null;
  }
  function refCandidates(q) {
    // A mailbox session by what it is (sessionKind, and the backend's mail mark on
    // another person's row), not by its preset's name (aiza-verbs B35)
    const mail = (s) => !!s && (s.mail === true || sessionKind(s).place === "mail");
    const hereMail = mail(chatNow.meta || { preset: chatNow.preset });
    // The backend refuses root's and the host's to a chat in a box, and root's to the host's: not offered
    // (2026-12-24, the user; _sref_refusal)
    const here = sessionKind(chatNow.meta || { preset: chatNow.preset }).place;
    const shut = (s) => { const k = mail(s) ? null : refKind(s); return !!k && !(k !== "home" && here === "root") && !(k === "host" && here === "host"); };
    q = q.toLowerCase();
    return lastSessions.filter((s) => !s.archived && !shut(s) && !(s.id === chatNow.id && (s.owner || null) === (chatNow.owner || null))
      && !(mail(s) && (s.owner || !hereMail))
      && (!q || (s.label || "").toLowerCase().includes(q) || (s.owner || "").toLowerCase().includes(q)))
      .slice(0, 8);
  }
  // @ also offers the files of the chat's working folder (2026-12-11, 担当; Desktop's and the CLI's @):
  // GET /sessions/<id>/files, the owner's own chats in the devbox only; "@path " goes in, which Claude reads.
  let atFiles = { key: "", list: [] }, atTimer = null;
  function atFilesFor(q, then) {
    const sid = chatNow.id;
    if (!sid || chatNow.owner) { atFiles = { key: "", list: [] }; return; }
    const key = sid + "\n" + q;
    // a locked answer (host's or root's window closed) is asked again after a while, once it may be open
    if (atFiles.key === key && !(atFiles.locked && Date.now() - atFiles.at > 5000)) return;
    clearTimeout(atTimer);
    const gen = atGen;
    atTimer = setTimeout(() => {
      api(`/sessions/${encodeURIComponent(sid)}/files?q=${encodeURIComponent(q)}`).then((r) => {
        if (gen !== atGen) return;                 // the window closed meanwhile: not shown
        atFiles = { key, list: (r && !r.locked && r.files) || [], locked: !!(r && r.locked), at: Date.now() };
        then();
      }).catch(() => { if (gen === atGen) { atFiles = { key, list: [] }; then(); } });
    }, 150);
  }
  // root's @ (2026-12-15): when the root window closes, the names go at once, and an answer still on its
  // way is dropped (atGen)
  let atGen = 0;
  window.addEventListener("aiza-root-locked", () => {
    atGen++;
    clearTimeout(atTimer);
    const had = atFiles.list.length;
    atFiles = { key: "", list: [] };
    if (had && !refPick.hidden) refPick.hidden = true;
  });
  function refPut(start, caret, token) {
    textEl.value = textEl.value.slice(0, start) + token + textEl.value.slice(caret);
    const at = start + token.length;
    textEl.setSelectionRange(at, at);
    refPick.hidden = true;
    textEl.focus();
    autoResizeTextarea();
  }
  // "@" is the files first, as in Desktop (2026-12-11, the user); the sessions come with "@@", or under "@"
  // only when the chat has no files to offer (a Codex chat, a shell, someone else's).
  function refPickUpdate() {
    const caret = textEl.selectionStart;
    const before = textEl.value.slice(0, caret);
    const mm = /(?:^|\s)@@([^\s@]*)$/.exec(before);
    const m = mm || /(?:^|\s)@([^\s@]*)$/.exec(before);
    if (!m) { refPick.hidden = true; return; }
    const start = caret - m[1].length - (mm ? 2 : 1);
    let files = [];
    if (!mm) {
      const key = (chatNow.id || "") + "\n" + m[1];
      atFilesFor(m[1], () => refPickUpdate());
      files = atFiles.key === key ? atFiles.list.slice(0, 8) : [];
    }
    // no files to ask for (someone else's chat, none open): as good as asked, with none
    const filesAsked = !mm && (!chatNow.id || !!chatNow.owner || atFiles.key === chatNow.id + "\n" + m[1]);
    const list = mm || (filesAsked && !files.length) ? refCandidates(m[1]) : [];
    if (!list.length && !files.length) { refPick.hidden = true; return; }
    refPick.replaceChildren();
    for (const f of files) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "ref-file";
      const folder = f.endsWith("/");
      b.append(composeIc(folder ? composeIcon.folder : composeIcon.file, folder ? "📁" : "📄"), " " + f);
      b.addEventListener("mousedown", (e) => e.preventDefault());
      b.addEventListener("click", () => refPut(start, caret, "@" + f + (f.endsWith("/") ? "" : " ")));
      refPick.appendChild(b);
    }
    if (!mm && files.length) {
      const hint = document.createElement("div");
      hint.className = "ref-hint";
      hint.textContent = t("compose.at_sessions_hint");
      refPick.appendChild(hint);
    }
    for (const s of list) {
      const b = document.createElement("button");
      b.type = "button";
      b.append(composeIc(composeIcon.ai, "🤖"), " " + (s.owner ? `${s.owner}: ` : "") + (s.label || s.id));
      b.addEventListener("mousedown", (e) => e.preventDefault());
      b.addEventListener("click", () => refPut(start, caret, sessionRefToken(s)));
      refPick.appendChild(b);
    }
    refPick.hidden = false;
  }
  textEl.addEventListener("input", refPickUpdate);
  textEl.addEventListener("blur", () => setTimeout(() => { refPick.hidden = true; }, 150));

  // "/" at a line's head (the deployment notes, 2026-12-09, the user): the commands and skills this chat's AI takes
  // (GET /sessions/<id>/slash: the built-in ones of Claude Code or Codex, the skills and commands it reads;
  // none for a shell), by what is typed after the "/". ↑↓ move, Tab or Enter puts it in the box (Enter on
  // one typed whole sends as ever), Esc closes. One's own chats only (the names are the owner's).
  const slashPick = document.createElement("div");
  slashPick.id = "slash-pick"; slashPick.hidden = true;
  slashPick.setAttribute("role", "listbox");
  document.getElementById("composer").appendChild(slashPick);
  let slashList = null, slashFor = null, slashAsking = null, slashLoadedAt = 0, slashAt = 0, slashShown = [], slashTok = null;
  function slashToken() {
    const caret = textEl.selectionStart;
    if (caret !== textEl.selectionEnd) return null;
    const head = textEl.value.lastIndexOf("\n", caret - 1) + 1;
    const m = /^\/([^\s/]*)$/.exec(textEl.value.slice(head, caret).trimStart());
    return m ? { start: caret - m[0].length, end: caret, q: m[1].toLowerCase() } : null;
  }
  function slashLoad() {
    const sid = chatNow.id;
    if (!sid || chatNow.owner) return null;
    if (slashFor === sid && slashList && (!isCodexUsageCommand("usage") || Date.now() - slashLoadedAt < 5000)) return slashList;
    if (slashAsking !== sid) {
      const still = ui.ticket();
      slashAsking = sid;
      api(`/sessions/${encodeURIComponent(sid)}/slash`).then((r) => {
        if (chatNow.id !== sid) return;
        slashFor = sid; slashLoadedAt = Date.now(); slashList = (r && r.commands) || [];
        if (still()) slashUpdate();
      }).catch(() => { slashFor = sid; slashLoadedAt = Date.now(); slashList = []; }).finally(() => { if (slashAsking === sid) slashAsking = null; });
    }
    return null;
  }
  ui.dismissComposer = () => {
    atGen++;
    clearTimeout(atTimer);
    refPick.hidden = true;
    slashHide();
    ccCloseRootPicker();
    ccCloseMenu();
    rcClose(false);
  };
  function slashHide() { slashPick.hidden = true; slashShown = []; slashTok = null; }
  function slashUpdate() {
    const tok = slashToken();
    if (!tok) return slashHide();
    // Local commands work even before /slash returns and with no CLI suggestions.
    const cmd = sideCommand();
    let list = slashLoad() || [];
    if (cmd) {
      const names = cmd === "side" ? ["side", "btw"] : ["btw"];
      list = list.filter((c) => !names.includes(c.name));
      if (!textEl.value.slice(0, tok.start).trim()) {
        list = names.map((name) => ({name, desc: t("btw.title")})).concat(list);
      }
    }
    if (!list.length) return slashHide();
    const q = tok.q;
    const starts = list.filter((c) => c.name.toLowerCase().startsWith(q));
    const inside = q ? list.filter((c) => !c.name.toLowerCase().startsWith(q) && c.name.toLowerCase().includes(q)) : [];
    slashShown = starts.concat(inside).slice(0, 60);
    if (!slashShown.length) return slashHide();
    slashTok = tok;
    slashAt = 0;
    slashDraw();
    slashPick.hidden = false;
  }
  function slashDraw() {
    slashPick.replaceChildren();
    slashShown.forEach((c, i) => {
      const b = document.createElement("button");
      b.type = "button";
      b.setAttribute("role", "option");
      b.className = i === slashAt ? "on" : "";
      const n = document.createElement("span");
      n.className = "slash-name";
      n.textContent = "/" + c.name;
      const d = document.createElement("span");
      d.className = "slash-desc";
      d.textContent = c.src === "local" && isCodexUsageCommand(c.name)
        ? (c.name === "usage" ? t("limit.command_usage") : t("limit.command_context"))
        : (c.desc || "");
      b.append(n, d);
      b.title = c.desc || "";
      b.addEventListener("mousedown", (e) => e.preventDefault());
      b.addEventListener("click", () => slashChoose(c));
      slashPick.appendChild(b);
    });
    const cur = slashPick.children[slashAt];
    if (cur) cur.scrollIntoView({ block: "nearest" });
  }
  function slashChoose(c) {
    const tok = slashTok || slashToken();
    if (!tok) return slashHide();
    const put = `/${c.name} `;
    textEl.value = textEl.value.slice(0, tok.start) + put + textEl.value.slice(tok.end);
    const at = tok.start + put.length;
    textEl.setSelectionRange(at, at);
    slashHide();
    textEl.focus();
    autoResizeTextarea();
  }
  textEl.addEventListener("input", slashUpdate);
  textEl.addEventListener("click", slashUpdate);
  textEl.addEventListener("blur", () => setTimeout(slashHide, 150));
  textEl.addEventListener("keydown", (e) => {
    if (slashPick.hidden || !slashShown.length || ui.imeEnter(e)) return;
    const stop = () => { e.preventDefault(); e.stopImmediatePropagation(); };
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      stop();
      slashAt = (slashAt + (e.key === "ArrowDown" ? 1 : -1) + slashShown.length) % slashShown.length;
      slashDraw();
    } else if (e.key === "Escape") {
      stop();
      slashHide();
    } else if (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey)) {
      const tok = slashTok || slashToken();
      // the whole name typed: Enter sends it as before (the AI runs it)
      if (e.key === "Enter" && tok && slashShown.some((c) => c.name.toLowerCase() === tok.q)) { slashHide(); return; }
      stop();
      slashChoose(slashShown[slashAt]);
    }
  }, true);

  // ---- Image attachments (2026-09-08) -------------------------------------
  //
  // Claude Code (or whatever else is in the pane) has no notion of "a chat
  // attachment" -- only file paths in its prompt. So this uploads the file,
  // then inserts the path POST /attach hands back as literal text into the
  // composer: sending it from there on is just an ordinary message, same as
  // if the user had typed that path themselves.
  //
  // Kept in sync with aiza-backend's MAX_INBOX_BYTES -- this is only a fast
  // client-side rejection so a large pick fails immediately instead of after
  // a slow upload; the backend enforces the real limit regardless.
  const MAX_ATTACH_BYTES = 100 * 1024 * 1024;

  function fileToBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result.slice(reader.result.indexOf(",") + 1));
      reader.onerror = () => reject(reader.error || new Error("failed to read the file"));
      reader.readAsDataURL(file);
    });
  }

  // Any file type since 2026-10-07 (user request) -- the session only ever
  // gets a path, so what the file is doesn't matter to anything here.
  // Returns null when attached, else what went wrong (shown by attachFiles).
  async function attachFile(file) {
    if (!chatNow.id) return null;
    if (file.size > MAX_ATTACH_BYTES) {
      return t("compose.file_too_large_limit_mb", { mb: Math.floor(MAX_ATTACH_BYTES / (1024 * 1024)) });
    }
    let path;
    const sid = chatNow.id, owner = chatNow.owner;
    const here = () => chatNow.id === sid && chatNow.owner === owner;
    try {
      const data_base64 = await fileToBase64(file);
      // withUnlockRetry: same as send() below -- a host/root session's
      // window can have closed since it was opened, and this action is
      // gated exactly like a message into that same session.
      ({ path } = await withUnlockRetry(() => api(sessionPath(sid, "/attach", owner), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filename: file.name || (file.type.startsWith("image/") ? "image.png" : "upload"), data_base64 }),
      })));
    } catch (e) {
      return t("compose.could_not_attach_file_err", { err: e.message });
    }
    if (!here()) { unsentFor(sid, owner, `${path} `, false); return null; }   // its path waits for its own session
    const sep = textEl.value && !/[\s]$/.test(textEl.value) ? " " : "";
    textEl.value = `${textEl.value}${sep}${path} `;
    autoResizeTextarea();
    textEl.focus();
    return null;
  }

  // Several at once (2026-11-27, the user):
  // one after another (each can be up to 100MB, so not all in memory at
  // once), their paths in the order picked. Each file is judged on its own
  // as before; only the ones that failed are told, in one alert.
  async function attachFiles(files) {
    const failed = [];
    for (const file of files) {
      const err = await attachFile(file);
      if (err) failed.push([file, err]);
    }
    if (!failed.length) return;
    if (files.length === 1) { ui.toast(failed[0][1], { error: true }); return; }   // the same words as before
    ui.toast(t("compose.some_files_not_attached", {
      list: failed.map(([f, err]) => `${f.name || "upload"}: ${err}`).join("\n"),
    }), { error: true });
  }

  document.getElementById("attach-chat-btn").addEventListener("click", () => attachFileInputEl.click());
  // Files dropped on the chat (2026-12-10: 📎 から選ぶ・貼る・落とす, every kind of chat)
  const viewChatDropEl = document.getElementById("view-chat");
  viewChatDropEl.addEventListener("dragover", (e) => {
    if (!chatNow.id || !e.dataTransfer || ![...e.dataTransfer.types].includes("Files")) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
  });
  viewChatDropEl.addEventListener("drop", (e) => {
    const files = e.dataTransfer ? Array.from(e.dataTransfer.files || []) : [];
    if (!chatNow.id || !files.length) return;
    e.preventDefault();
    attachFiles(files);
  });

  attachFileInputEl.addEventListener("change", () => {
    const files = Array.from(attachFileInputEl.files || []);
    attachFileInputEl.value = ""; // so picking the same file again still fires "change"
    if (files.length) attachFiles(files);
  });

  // Clipboard-paste is the other half of "両方で" (2026-09-08): works in
  // every preset, headless "claude" chat included, since the composer
  // itself (unlike #key-toolbar) is never hidden. Every pasted file, not
  // only the first (2026-11-27, with the picker's multiple choice).
  textEl.addEventListener("paste", (e) => {
    const items = e.clipboardData && e.clipboardData.items;
    if (!items) return;
    // Any pasted file (not just images, 2026-10-07); plain text pastes
    // have kind "string" and fall through to the normal paste.
    const files = Array.from(items).filter((it) => it.kind === "file")
      .map((it) => it.getAsFile()).filter(Boolean);
    if (!files.length) return;
    e.preventDefault();
    attachFiles(files);
  });

  sendBtn.addEventListener("click", () => send(false));
  ui.drawComposerAction = () => {
    const kind = sessionKind(chatNow.meta);
    const stop = chatNow.responding && !textEl.value && !!kind.ai && !kind.headless && !kind.login;
    const key = stop ? "index.interrupt_title" : "index.submit_title";
    runBtn.classList.toggle("interrupt", stop);
    const icon = stop ? "■" : "↑";
    if (runBtn.firstElementChild.textContent !== icon) {
      runBtn.firstElementChild.replaceChildren(composeIc(stop ? composeIcon.interrupt : composeIcon.send, icon));
    }
    runBtn.dataset.i18nTitle = runBtn.dataset.i18nAriaLabel = key;
    runBtn.title = t(key);
    runBtn.setAttribute("aria-label", runBtn.title);
    rcSync();
  };
  runBtn.addEventListener("click", async () => {
    if (!chatNow.id) return;
    if (textEl.value || !runBtn.classList.contains("interrupt")) return send(true);
    const chat = sessionKind(chatNow.meta).chat;
    const path = sessionPath(chatNow.id, chat ? "/interrupt" : "/keys", chatNow.owner);
    const opts = { method: "POST" };
    if (!chat) {
      opts.headers = { "Content-Type": "application/json" };
      opts.body = JSON.stringify({ key: "Escape", ctrl: false, alt: false, shift: false });
    }
    try {
      await withUnlockRetry(() => api(path, opts));
    } catch (e) { ui.toast(e.message, { error: true }); }
  });
  // The phone keyboard's own return key is the everyday case, so it means 実行.
  // The Enter that confirms an IME conversion (kanji) is not a send
  // (2026-10-26, Mac Chrome sent on confirm): ui.imeEnter (page.js), the one
  // guard every Enter uses (2026-12-04).
  textEl.addEventListener("keydown", (e) => {
    if (ui.imeEnter(e)) return;
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send(true);
    }
  });

  // モード・モデルの切り替え (2026-12-11, 担当; Desktop's mode selector and model picker): two small
  // buttons above the box showing the open chat's mode and model, each a menu. Claude and supported Codex chats, the
  // owner's only (GET/POST /sessions/<id>/cc). 会話だけ: the AI's own switch; 画面あり: Shift+Tab until the
  // screen says it, and /model (which also makes it the default of new chats, said in the menu).
  const ccBar = document.createElement("div");
  ccBar.id = "cc-bar"; ccBar.hidden = true;
  const ccModeBtn = document.createElement("button"), ccModelBtn = document.createElement("button");
  const ccRemoveScreenBtn = document.createElement("button");
  ccModeBtn.type = ccModelBtn.type = "button";
  ccModeBtn.className = "cc-btn cc-mode"; ccModelBtn.className = "cc-btn cc-model";
  ccRemoveScreenBtn.type = "button"; ccRemoveScreenBtn.className = "cc-btn cc-remove-screen";
  ccRemoveScreenBtn.textContent = t("cc.remove_screen");
  const ccModelStatus = document.createElement("span");
  ccModelStatus.className = "cc-model-status";
  ccModelStatus.setAttribute("role", "status");
  // Claude took another model than the one picked: the same choice once more, from here
  const ccRetryBtn = document.createElement("button");
  ccRetryBtn.type = "button"; ccRetryBtn.className = "cc-btn cc-model-retry"; ccRetryBtn.hidden = true;
  ccRetryBtn.textContent = t("cc.model_retry");
  const rcButton = document.createElement("button");
  rcButton.type = "button";
  rcButton.id = "runtime-controls-btn";
  rcButton.className = "cc-btn";
  rcButton.hidden = true;
  rcButton.title = t("runtime.tip");
  rcButton.setAttribute("aria-haspopup", "dialog");
  rcButton.setAttribute("aria-expanded", "false");
  rcButton.append(composeIc(composeIcon.settings, "⚙"), " " + t("runtime.title"));
  ccBar.append(ccModeBtn, ccModelBtn, ccRemoveScreenBtn, ccModelStatus, ccRetryBtn, rcButton);
  { const c = document.getElementById("composer"); c.parentNode.insertBefore(ccBar, c); }
  let ccFor = null, ccNow = null, ccAt = 0, ccBusy = false, ccRead = 0;
  let ccContextFor = null, ccDisplayPending = null;
  let ccClaudeMode = null, ccClaudePending = null, ccClaudeAt = 0;
  let ccMenuEl = null, ccRootPicker = null;
  const ccConsumedViews = new Set();
  // Provisional HTTP budget agreed with the backend for authorization,
  // managed writer admission, settings reply and readback.
  const CC_ROOT_POST_WAIT = 35000;
  const CC_MODE_WORD = { default: () => t("cc.mode_default"), acceptEdits: () => t("cc.mode_accept_edits"),
    plan: () => t("cc.mode_plan"), auto: () => t("cc.mode_auto"), bypassPermissions: () => t("cc.mode_bypass") };
  const ccModeWord = (m) => (CC_MODE_WORD[m] ? CC_MODE_WORD[m]() : t("cc.unknown"));
  const CC_CLAUDE_ROOT_MODES = ["default", "plan", "acceptEdits", "auto"];
  const ccRootModeWord = (m) => m === "default" ? t("cc.codex_mode_default") : ccModeWord(m);
  function ccContextKey() {
    const m = chatNow.meta || {};
    return [chatNow.id || "", chatNow.owner || "", m.preset || "", m.tmux_location || "",
      m.launch || "", m.chat ? "chat" : "screen", m.codex_resume_id || "", m.claude_session_id || "",
      m.read_only ? "read-only" : "", m.share_mode || "", m.remote_owner || "",
      m.stopped || m.alive === false ? "stopped" : "",
      ccObservedRootScreen() ? "observed-screen" : "",
      (ccIsRootCodexChat() || ccUsesProtectedClaudeMode()) && ccRootBlocked() ? "controls-blocked" : ""].join("\0");
  }
  function ccOwnerIsSelf(owner = chatNow.owner) {
    if (!owner) return true;
    const who = document.getElementById("who")?.textContent?.trim();
    return !!who && owner === who;
  }
  function ccIsRootCodexChat() {
    if (!chatNow.id) return false;
    const k = sessionKind(chatNow.meta);
    return k.ai === "codex" && !k.login && k.place === "root" && k.chat;
  }
  function ccUsesProtectedClaudeMode() {
    if (!chatNow.id || !ccOwnerIsSelf()) return false;
    const k = sessionKind(chatNow.meta);
    return k.ai === "claude" && !k.login && k.place === "root" && k.chat;
  }
  function ccClaudeModeState(raw, allowView = true) {
    if (raw?.kind !== "claude-mode" || !(raw.mode === null || CC_CLAUDE_ROOT_MODES.includes(raw.mode)) ||
        !Array.isArray(raw.modes)) return null;
    const view = allowView && !ccRootBlocked() && typeof raw.view_id === "string" && raw.view_id.trim() &&
      !ccConsumedViews.has(raw.view_id) ? raw.view_id : null;
    return { mode: raw.mode, modes: view ? CC_CLAUDE_ROOT_MODES.filter((mode) => raw.modes.includes(mode)) : [], view };
  }
  function ccClaudeWidensMode(from, to) {
    if (from === null || from === "plan") return true;
    return to === "acceptEdits" || to === "auto";
  }
  function ccObservedRootScreen() {
    const m = chatNow.meta;
    if (!chatNow.id || m?.preset !== "root-shell" || m.launch !== "codex" ||
        m.tmux_location !== "root" || sessionKind(m).chat || !ccOwnerIsSelf()) return false;
    const listed = lastSessions.find((row) => row.id === chatNow.id && (!row.owner || row.owner === chatNow.owner));
    return listed?.codex_display_source === "root-tui-observer" && !listed.stopped &&
      listed.alive !== false && !listed.read_only && !ccRootBlocked();
  }
  function ccUsesProtectedCodexDisplay() {
    return (ccIsRootCodexChat() && ccOwnerIsSelf()) || ccObservedRootScreen();
  }
  function ccRootBlocked() {
    const listed = lastSessions.find((row) => row.id === chatNow.id && !row.owner);
    return [chatNow.meta, listed].some((meta) => meta && (meta.alive === false || meta.stopped ||
      meta.read_only || meta.share_mode || meta.remote_owner));
  }
  function ccMayOperateRoot() {
    return ccIsRootCodexChat() && ccOwnerIsSelf() && !ccRootBlocked();
  }
  function ccSameOptions(a, b) {
    return a.length === b.length && a.every((value, index) => value === b[index]);
  }
  function ccCodexDisplayUnknown() {
    return { kind: "codex-display", model: null, mode: null,
      model_unknown: true, mode_read_only: true, model_read_only: true, modes: [], models: [] };
  }
  function ccCodexDisplayState(raw) {
    if (!raw || raw.kind !== "codex-display" ||
        !(raw.model === null || typeof raw.model === "string") ||
        !(raw.mode === null || raw.mode === "default" || raw.mode === "plan")) return ccCodexDisplayUnknown();
    const model = typeof raw.model === "string" && raw.model.trim() ? raw.model : null;
    const view = ccMayOperateRoot() && typeof raw.view_id === "string" && raw.view_id.trim() &&
      !ccConsumedViews.has(raw.view_id) ? raw.view_id : null;
    const models = view && Array.isArray(raw.models) ? [...new Set(raw.models.filter(
      (id) => typeof id === "string" && id && id.trim() === id && !/[\x00-\x1f\x7f]/.test(id)))] : [];
    const modes = view && Array.isArray(raw.modes) ? ["default", "plan"].filter((mode) => raw.modes.includes(mode)) : [];
    return { kind: "codex-display", model, mode: raw.mode, view,
      model_last_confirmed: raw.model_last_confirmed === true, model_unknown: model === null, mode_read_only: !modes.length, model_read_only: !models.length, modes, models };
  }
  // A model's short name (2026-12-11, the user): claude-opus-5-5 → "Opus 5.5"; a mark like [1m] apart.
  function ccModelName(id) {
    const m = /^(?:claude-)?([a-z]+)((?:-\d{1,2})*)(?:-\d{8})?(\[[^\]]*\])?$/.exec(String(id || ""));
    if (!m) return { name: String(id || ""), mark: "" };
    const fam = m[1] === "default" ? t("cc.model_default") : m[1][0].toUpperCase() + m[1].slice(1);
    return { name: fam + (m[2] ? " " + m[2].slice(1).replace(/-/g, ".") : ""), mark: m[3] || "" };
  }
  // "default" with what it is now (2026-12-11, the user)
  function ccModelLabel(el, id, dflt, names) {
    const actual = id === "default" && dflt && dflt !== "default" ? dflt : id;
    const { name: shortName, mark } = ccModelName(actual);
    const name = (id !== "default" && names && typeof names[id] === "string" && names[id]) || shortName;
    el.replaceChildren(id === "default" && dflt && dflt !== "default" ? t("cc.model_default_is", { model: name }) : name);
    if (mark) { const sm = document.createElement("small"); sm.className = "cc-mark"; sm.textContent = " " + mark; el.appendChild(sm); }
  }
  function ccCanRemoveScreen() {
    if (ccNow?.kind !== "codex-tui" || ccFor !== chatNow.id || chatNow.owner ||
        chatNow.meta?.preset !== "codex-tui") return false;
    const meta = lastSessions.find((s) => s.id === ccFor && !s.owner) || chatNow.meta;
    return meta?.preset === "codex-tui" && !!meta.codex_resume_id && !meta.read_only;
  }
  // Startup setting only. Mailbox observations remain separate and never
  // enable mode changes or serve as authorization.
  function ccMailSetting() {
    const meta = chatNow.meta;
    if (!chatNow.id || meta?.preset !== "mail-tui" || !meta.chat ||
        meta.launch === "codex" || !ccOwnerIsSelf()) return null;
    return meta.skip_permissions === true ? "cc.mail_skip" :
      meta.skip_permissions === false ? "cc.mail_ask" : "cc.mode_unknown";
  }
  function ccDraw() {
    const mail = ccMailSetting();
    const claude = ccUsesProtectedClaudeMode();
    const legacy = ccFor === chatNow.id && ccNow?.kind ? ccNow : null;
    const st = legacy || (claude ? { kind: "claude-mode" } : mail ? { kind: "chat" } : null);
    rcButton.hidden = !rcEligible();
    if (!st) {
      ccBar.hidden = rcButton.hidden;
      ccModeBtn.hidden = ccModelBtn.hidden = ccRemoveScreenBtn.hidden = ccModelStatus.hidden = ccRetryBtn.hidden = true;
      ccModeBtn.disabled = ccModelBtn.disabled = true;
      return;
    }
    ccBar.hidden = false;
    ccRemoveScreenBtn.hidden = st.kind !== "codex-tui";
    const noThread = !ccRemoveScreenBtn.hidden && !ccCanRemoveScreen();
    ccRemoveScreenBtn.disabled = noThread;
    ccRemoveScreenBtn.title = noThread ? t("cc.remove_screen_wait") : "";
    const root = st.kind === "codex-display";
    const rootBlocked = (root || claude) && (!!ccRootPicker || ccRootBlocked() || (root && !ccMayOperateRoot()));
    const mode = claude ? ccClaudeMode?.mode : st.mode;
    const canPickMode = mail ? false : claude ? !ccRootBlocked() && !!ccClaudeMode?.modes.length :
      !st.mode_read_only && !!st.modes?.length;
    ccModeBtn.hidden = !(mail || claude || st.mode_read_only || mode || canPickMode);
    const modeWord = mail && !mode ? t(mail) : claude ? (mode ? ccModeWord(mode) : t("cc.mode_unknown")) :
      st.mode_unverified ? t("cc.mode_unverified", { mode: ccModeWord(mode) }) :
      ((root || st.mode_read_only) && !mode ? t("cc.mode_unknown") : root ? ccRootModeWord(mode) : ccModeWord(mode));
    composeLabel(ccModeBtn, "🛡 " + modeWord + (canPickMode ? " ▾" : ""));
    ccModeBtn.title = mail && !mode ? t("cc.mail_start") : claude ? t(canPickMode ? "cc.mode_title" : "cc.mode_read_only") :
      root ? t(st.mode_read_only ? "cc.codex_mode_read_only" : "cc.codex_mode_title") : t(st.mode_unverified ? "cc.mode_unverified_hint" :
      (st.mode_read_only ? "cc.mode_read_only" : "cc.mode_title"));
    const claudePending = claude && !!ccClaudeMode?.pending;
    ccModeBtn.disabled = ccBusy || rootBlocked || claudePending || st.mode_change === "pending" || !canPickMode;
    ccModelBtn.hidden = !legacy || (st.kind !== "codex-display" &&
      !!st.mode_read_only && !st.model && !st.models?.length && !st.model_change);
    ccModelBtn.replaceChildren(composeIc(composeIcon.model, "✧"));
    const nm = document.createElement("span");
    const pending = st.model_change === "pending" || st.mode_change === "pending" || (st.model_change && ccBusy);
    const restart = st.model_change === "restart";
    const unavailable = st.model_change === "unavailable";
    const loading = st.model_change === "loading";
    if (st.model_unknown || (st.model_change && !st.model)) nm.textContent = t("cc.model_unknown");
    else ccModelLabel(nm, st.model || "default", st.default_model, st.model_names);
    ccModelBtn.disabled = (root && (st.model_read_only || rootBlocked)) || (claude && !!ccRootPicker) || ccBusy || pending || restart || unavailable || loading || !(st.models || []).length;
    if (st.model_initial || st.model_unknown || (st.model_change && !st.model)) {
      const info = document.createElement("small"); info.className = "cc-mark"; window.aizaIcons.setLabel(info, " ⓘ");
      nm.appendChild(info);
    }
    if (st.model_last_confirmed && st.model) nm.append(" · " + t("cc.model_last_confirmed"));
    ccModelBtn.append(nm);
    if (!ccModelBtn.disabled) ccModelBtn.append(" ", composeIc(composeIcon.pick, "▾"));
    ccModelBtn.title = st.model_initial ? t("cc.model_initial_hint") :
      (st.model_unknown || (st.model_change && !st.model)) ? t("cc.model_unknown_hint") :
      t(st.model_change && st.model ? "cc.model_reported" : "cc.model_title");
    const screenHint = ccObservedRootScreen() ? t("cc.root_screen_binding") : "";
    if (screenHint) ccModelBtn.title = ccModeBtn.title = screenHint;
    const missingScreen = screenHint && !st.model && !mode;
    const mismatch = !pending && typeof st.model_mismatch?.asked === "string" && typeof st.model_mismatch.got === "string" ? st.model_mismatch : null;
    const word = (id) => { const { name, mark } = ccModelName(id); return mark ? `${name} ${mark}` : name; };
    const old = st.claude_old === true;
    ccRetryBtn.hidden = !mismatch;
    ccRetryBtn.disabled = ccModelBtn.disabled;
    ccModelStatus.hidden = !mismatch && !old && !missingScreen && !noThread && !pending && !claudePending && !restart && !unavailable && !loading && st.model_change !== "failed"
      && st.mode_change !== "failed";
    const status = claudePending ? t("cc.root_pending") : pending ? t(root ? "cc.root_pending" : "cc.model_pending") : restart ? t("cc.model_restart") :
      unavailable ? t("cc.model_unavailable") + (st.model_hint === "tui" ? " · " + t("cc.model_tui_hint") : "") :
      loading ? t("cc.model_loading") :
      st.model_change === "failed" || st.mode_change === "failed" ? t("cc.model_failed") : "";
    ccModelStatus.textContent = [mismatch ? t("cc.model_mismatch", { asked: word(mismatch.asked), got: word(mismatch.got) }) : "",
      old ? t("cc.claude_old") : "", status, missingScreen ? screenHint : "", noThread ? t("cc.remove_screen_wait") : ""].filter(Boolean).join(" · ");
  }
  ccRemoveScreenBtn.addEventListener("click", () => {
    const sid = chatNow.id;
    if (!sid || !ccCanRemoveScreen()) return;
    const still = ui.ticket("session");
    ui.busy(ccRemoveScreenBtn, async () => {
      const meta = await withUnlockRetry(() => api(`/sessions/${encodeURIComponent(sid)}/switch`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ to: "chat" })
      }));
      if (!meta?.id || meta.preset !== "codex-chat") throw new Error(t("cc.screen_switch_unconfirmed"));
      await window.aizaExt.app.refreshSessions().catch(() => {});
      if (still()) chatNow.open(meta);
    }, { say: false }).catch((e) => {
      ui.toast(t("cc.failed", { why: e.message }), { error: true });
    });
  });
  function ccLoad() {
    const sid = chatNow.id;
    if (!sid || !ccOwnerIsSelf()) { ccFor = null; ccNow = null; ccDraw(); return; }
    ccAt = Date.now();
    const context = ccContextKey();
    const owner = chatNow.owner;
    const displayOnly = ccUsesProtectedCodexDisplay();
    const path = displayOnly ? sessionPath(sid, "/codex-display", null) : `/sessions/${encodeURIComponent(sid)}/cc`;
    if (displayOnly && (document.hidden || ccRootPicker || ccDisplayPending?.context === context)) return;
    const read = ++ccRead;
    const poll = displayOnly ? { context, controller: new AbortController() } : null;
    if (poll) {
      ccDisplayPending = poll;
      // Preserve the current observation only during a bounded refresh of the same view.
      if (ccFor !== sid || ccNow?.kind !== "codex-display" || context !== ccContextFor) {
        ccFor = sid; ccNow = ccCodexDisplayUnknown(); ccDraw();
      }
      poll.timer = setTimeout(() => poll.controller.abort(), 5000);
    }
    api(path, poll ? { signal: poll.controller.signal, cache: "no-store" } : undefined).then((r) => {
      if (chatNow.id !== sid || chatNow.owner !== owner || ccContextKey() !== context || read !== ccRead) return;
      const next = displayOnly ? ccCodexDisplayState(r) : r;
      if (displayOnly && ccNow?.kind === "codex-display" &&
          next.model === ccNow.model && next.mode === ccNow.mode &&
          next.model_last_confirmed === ccNow.model_last_confirmed &&
          ccSameOptions(next.models, ccNow.models) && ccSameOptions(next.modes, ccNow.modes)) return;
      ccFor = sid;
      ccNow = next;
      ccDraw();
    }).catch(() => {
      // This is a display-only poll. In particular, a 403 must not start a
      // passkey ceremony; discard the previous observation and say unknown.
      if (chatNow.id === sid && chatNow.owner === owner && ccContextKey() === context && read === ccRead) {
        ccFor = sid; ccNow = displayOnly ? ccCodexDisplayUnknown() : null; ccDraw();
      }
    }).finally(() => {
      if (poll) clearTimeout(poll.timer);
      if (ccDisplayPending === poll) ccDisplayPending = null;
    });
  }
  async function ccLoadClaudeMode() {
    if (!ccUsesProtectedClaudeMode() || document.hidden || ccRootPicker || ccClaudePending) return;
    ccClaudeAt = Date.now();
    const sid = chatNow.id, context = ccContextKey(), still = ui.ticket();
    const controller = new AbortController();
    const poll = ccClaudePending = { controller };
    const current = () => ccClaudePending === poll && still() && ccContextKey() === context;
    const timer = setTimeout(() => controller.abort(), 5000);
    try {
      const raw = await api(sessionPath(sid, "/claude-mode", null), { signal: controller.signal, cache: "no-store" });
      if (!current()) return;
      const next = ccClaudeModeState(raw);
      if (next && ccClaudeMode && next.mode === ccClaudeMode.mode &&
          ccSameOptions(next.modes, ccClaudeMode.modes)) return;
      ccClaudeMode = next;
      ccDraw();
    } catch (_) {
      if (current()) { ccClaudeMode = null; ccDraw(); }
    } finally {
      clearTimeout(timer);
      if (ccClaudePending === poll) ccClaudePending = null;
    }
  }
  function ccClearProtectedDisplay() {
    ccCloseRootPicker();
    const hadClaudeMode = ccClaudeMode !== null || !!ccClaudePending;
    ccClaudePending?.controller.abort();
    ccClaudePending = null;
    ccClaudeMode = null;
    if (ccNow?.kind !== "codex-display" && !ccDisplayPending && !ccNow?.model_last_confirmed) {
      if (hadClaudeMode) ccDraw();
      return;
    }
    ++ccRead;
    ccDisplayPending?.controller.abort();
    ccDisplayPending = null;
    ccNow = ccCodexDisplayUnknown();
    ccDraw();
  }
  window.addEventListener("aiza-root-locked", ccClearProtectedDisplay);
  function ccContextChanged() {
    const sid = ccOwnerIsSelf() ? chatNow.id : null;
    const context = ccContextKey();
    rcSync();
    if (ccRootPicker && !ccRootPicker.current()) ccClearProtectedDisplay();
    if (context !== ccContextFor) {
      ccCloseMenu();
      ccClearProtectedDisplay();
      ccContextFor = context;
      ++ccRead; ccFor = null; ccNow = null; ccDraw();
      if (sid) { ccLoad(); void ccLoadClaudeMode(); }
    }
  }
  window.addEventListener("aiza-route", ccContextChanged);
  setInterval(() => {
    ccContextChanged();
    if (Date.now() - ccClaudeAt > 1000) void ccLoadClaudeMode();
    const sid = ccOwnerIsSelf() ? chatNow.id : null;
    if (sid && !ccBusy && !document.hidden && Date.now() - ccAt >
      (ccUsesProtectedCodexDisplay() || ccNow?.model_change ? 1000 : 10000)) ccLoad();
  }, 1000);
  document.addEventListener("visibilitychange", () => {
    if (ccNow?.kind !== "codex-display" && !ccUsesProtectedClaudeMode()) return;
    if (document.hidden) ccClearProtectedDisplay();
    else if (ccUsesProtectedClaudeMode()) void ccLoadClaudeMode();
    else ccLoad();
  });
  function ccCloseMenu() {
    if (ccMenuEl) window.aizaPops.close(ccMenuEl);
    ccMenuEl = null;
  }
  function ccMenu(title, items, cur, note, pick, model, dflt, dismiss = () => {}) {
    if (ccMenuEl || rcPanel) return;
    const el = ccMenuEl = window.aizaPops.open("cc-menu", title);
    const still = ui.ticket();
    const body = el.querySelector(".pop-body");
    const exit = () => { ccCloseMenu(); dismiss(); };
    for (const [val, word] of items) {
      const b = window.aizaPops.button((val === cur ? "● " : "○ ") + (model ? "" : word), "cc-opt" + (val === cur ? " on" : ""));
      if (model) {
        const nm = document.createElement("span"); ccModelLabel(nm, val, dflt, ccNow?.model_names); b.appendChild(nm);
        if (val !== "default") { const id = document.createElement("small"); id.className = "cc-id"; id.textContent = val; b.appendChild(id); }
      }
      b.addEventListener("click", () => {
        if (ccMenuEl !== el) return;
        if (!still() || val === cur) exit();
        else { ccCloseMenu(); pick(val); }
      });
      body.appendChild(b);
    }
    if (note) { const p = document.createElement("p"); p.className = "cc-note"; p.textContent = note; body.appendChild(p); }
    el.querySelector(".close").addEventListener("click", exit);
    el.addEventListener("click", (e) => { if (e.target === el) exit(); });
    el.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); exit(); } });
    (body.querySelector(".on") || body.querySelector(".cc-opt"))?.focus();
  }
  function ccCanOpenRootPicker(field, claude = false) {
    if (document.hidden || ccBusy || ccMenuEl || ccRootPicker || rcPanel) return false;
    if (claude) return ccUsesProtectedClaudeMode() && !ccRootBlocked() && !!ccClaudeMode?.modes.length;
    return ccMayOperateRoot() && ccFor === chatNow.id && ccNow?.kind === "codex-display" && !ccNow[field + "_read_only"];
  }
  function ccCloseRootPicker() {
    const op = ccRootPicker;
    if (!op) return;
    ccRootPicker = null;
    ccCloseMenu();
    op.controller.abort();
    op.postController?.abort();
    if (op.cancelConfirmation?.isConnected) op.cancelConfirmation.click();
  }
  async function ccOpenRootPicker(field, selection, claude = false) {
    if (!ccCanOpenRootPicker(field, claude)) return;
    const sid = chatNow.id, context = ccContextKey(), still = ui.ticket();
    const controller = new AbortController();
    const op = { controller, claude, current: () => ccRootPicker === op && still() && !document.hidden &&
      (claude ? ccUsesProtectedClaudeMode() && !ccRootBlocked() : ccMayOperateRoot()) && ccContextKey() === context };
    ccRootPicker = op;
    if (claude) {
      ccClaudePending?.controller.abort();
      ccClaudePending = null;
    } else {
      ++ccRead;
      ccDisplayPending?.controller.abort();
      ccDisplayPending = null;
    }
    ccDraw();
    const path = sessionPath(sid, claude ? "/claude-mode" : "/codex-display", null);
    const timer = setTimeout(() => controller.abort(), 5000);
    let menuOpen = false;
    try {
      const raw = await api(path, { signal: controller.signal, cache: "no-store" });
      if (!op.current()) return;
      const next = claude ? ccClaudeModeState(raw) : ccCodexDisplayState(raw);
      if (claude) ccClaudeMode = next;
      else ccNow = next;
      ccDraw();
      const choices = field === "model" ? next?.models : next?.modes;
      if (!next?.view || !choices.length || (selection && !choices.includes(selection))) {
        ui.toast(t("cc.root_choice_unavailable"), { error: true });
        return;
      }
      if (selection) {
        if (selection !== next[field]) await ccApplyRootChoice(op, path, next, field, selection);
        return;
      }
      const model = field === "model";
      ccMenu(t(model ? "cc.model_title" : claude ? "cc.mode_title" : "cc.codex_mode_title"),
        choices.map((value) => [value, model ? value : claude ? ccModeWord(value) : ccRootModeWord(value)]), next[field], "",
        (value) => void ccApplyRootChoice(op, path, next, field, value), model, null, () => {
          ccCloseRootPicker(); ccDraw();
        });
      menuOpen = true;
    } catch (e) {
      if (op.current()) {
        if (claude) ccClaudeMode = null;
        else ccNow = ccCodexDisplayUnknown();
        ui.toast(t("cc.failed", { why: e.message }), { error: true });
      }
    } finally {
      clearTimeout(timer);
      if (!menuOpen && ccRootPicker === op) { ccCloseRootPicker(); ccDraw(); }
    }
  }
  async function ccApplyRootChoice(op, path, state, field, value) {
    const model = field === "model";
    let postTimer, readAgain = false;
    try {
      if (!op.current() || ccConsumedViews.has(state.view)) return;
      const before = new Set(document.querySelectorAll(".aiza-pop-confirm"));
      const wider = op.claude && ccClaudeWidensMode(state.mode, value);
      const modeWord = op.claude ? ccModeWord(value) : ccRootModeWord(value);
      const prompt = model ? t("cc.root_model_confirm", { model: value })
        : t(op.claude && state.mode === null ? "cc.root_claude_mode_unknown_warning"
          : wider ? "cc.root_claude_mode_warning" : "cc.root_mode_confirm", { mode: modeWord });
      const answer = ui.confirm(prompt, {
        title: t(model ? "cc.model_title" : op.claude ? "cc.mode_title" : "cc.codex_mode_title"), danger: wider,
      });
      const dialog = [...document.querySelectorAll(".aiza-pop-confirm")].find((el) => !before.has(el));
      op.cancelConfirmation = dialog?.querySelector(".pop-cancel");
      if (!await answer || !op.current() || ccConsumedViews.has(state.view)) return;
      op.cancelConfirmation = null;
      ccConsumedViews.add(state.view);
      if (op.claude) ccClaudeMode = { ...state, mode: null, pending: true };
      else ccNow = { ...state, [field]: null, [field + "_change"]: "pending" };
      ccDraw();
      const post = op.postController = new AbortController();
      const interrupted = new Promise((_, reject) => {
        post.signal.addEventListener("abort", () => reject(new Error(t("cc.root_choice_unconfirmed"))), { once: true });
      });
      postTimer = setTimeout(() => post.abort(), CC_ROOT_POST_WAIT);
      // A browser timeout cannot tell whether the server already applied the
      // setting. Keep the view consumed and recover only through a fresh read.
      const result = await Promise.race([interrupted, api(path, {
        method: "POST", headers: { "Content-Type": "application/json" }, signal: post.signal,
        body: JSON.stringify({ view_id: state.view, [field]: value }),
      })]);
      if (!op.current()) return;
      if (op.claude) {
        const confirmed = ccClaudeModeState(result, false);
        if (confirmed?.mode !== value) throw new Error(t("cc.root_choice_unconfirmed"));
        ccClaudeMode = confirmed;
        readAgain = true;
      } else {
        const confirmed = ccCodexDisplayState(result);
        if (!confirmed.view || confirmed[field] !== value) throw new Error(t("cc.root_choice_unconfirmed"));
        ccNow = confirmed;
      }
    } catch (e) {
      if (!op.current()) return;
      if (op.claude) ccClaudeMode = null;
      else ccNow = ccCodexDisplayUnknown();
      readAgain = true;
      if (e.controlUnconfirmed) ui.toast(t("cc.root_choice_sent"));
      else ui.toast(t("cc.failed", { why: e.message }), { error: true });
    } finally {
      clearTimeout(postTimer);
      if (!op.current()) op.postController?.abort();
      op.postController = null;
      if (ccRootPicker === op) {
        ccAt = Date.now();
        ccCloseRootPicker(); ccDraw();
        if (readAgain) {
          if (op.claude) void ccLoadClaudeMode();
          else ccLoad();
        }
      }
    }
  }
  async function ccSet(what) {
    const sid = chatNow.id;
    if (!sid || chatNow.owner || ccUsesProtectedCodexDisplay() || ccNow?.kind === "codex-display" ||
        ("mode" in what && ccUsesProtectedClaudeMode())) return;
    const still = ui.ticket(), context = ccContextKey();
    const current = () => still() && ccContextKey() === context;
    ccBusy = true; ccModeBtn.disabled = true; ++ccRead;
    ccDraw();
    try {
      const r = await api(`/sessions/${encodeURIComponent(sid)}/cc`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(what) });
      if (current()) { ccNow = r; ccDraw(); }
    } catch (e) {
      if (current()) ui.toast(t("cc.failed", { why: e.message }), { error: true });
    } finally {
      ccBusy = false;
      ccDraw();
      if (current()) setTimeout(ccLoad, ccNow?.model_change ? 0 : 2500);
    }
  }
  ccModeBtn.addEventListener("click", () => {
    if (ccModeBtn.disabled) return;
    if (ccUsesProtectedClaudeMode()) { void ccOpenRootPicker("mode", undefined, true); return; }
    const st = ccNow; if (!st) return;
    if (st.kind === "codex-display") { void ccOpenRootPicker("mode"); return; }
    if (!st.modes || !st.modes.length) return;
    ccMenu(t("cc.mode_title"), st.modes.map((m) => [m, ccModeWord(m)]), st.mode,
      t("cc.mode_note"), (m) => ccSet({ mode: m }));
  });
  ccRetryBtn.addEventListener("click", () => {
    const asked = ccNow?.model_mismatch?.asked;
    if (asked && !ccRetryBtn.disabled && ccFor === chatNow.id) void ccSet({ model: asked });
  });
  ccModelBtn.addEventListener("click", () => {
    const st = ccNow; if (!st || ccModelBtn.disabled) return;
    if (st.kind === "codex-display") { void ccOpenRootPicker("model"); return; }
    const list = (st.models || []).map((m) => [m, m]);
    if (st.model && !st.models.includes(st.model)) list.unshift([st.model, st.model]);
    ccMenu(t("cc.model_title"), list, st.model_change ? st.model : st.model || "default",
      st.kind === "tui" ? t("cc.model_note_tui") : "", (m) => ccSet({ model: m }), true, st.default_model);
  });

  // 会話の設定. Each read and action belongs to this opening of the session.
  let rcPanel = null;
  const rcUsedViews = new Set();
  // Root reads can ask for settings and context separately. Compaction can wait
  // up to 30s in the backend, in addition to resolving the request and response.
  const RC_READ_WAIT = 25000;
  const RC_POST_WAIT = 45000;

  function rcKind() {
    const meta = chatNow.meta;
    return meta?.preset === "mail-chat" ? { ai: "claude", chat: true, place: "mail" } : sessionKind(meta);
  }

  function rcOwnerIsSelf(meta, owner = meta?.owner) {
    return !owner || (sessionKind(meta).place === "root" && ccOwnerIsSelf(owner));
  }

  function rcListedMeta() {
    return lastSessions.find((row) => row.id === chatNow.id && rcOwnerIsSelf(row));
  }

  function rcContext() {
    const meta = chatNow.meta;
    const listed = rcListedMeta();
    return [ccContextKey(), meta?.created_ts, meta?.codex_thread_id, listed?.created_ts ?? meta?.created_ts,
      listed?.codex_thread_id ?? meta?.codex_thread_id, listed?.codex_resume_id ?? meta?.codex_resume_id,
      listed?.claude_session_id ?? meta?.claude_session_id].join("\0");
  }

  function rcEligible() {
    const kind = rcKind();
    const blocked = [chatNow.meta, rcListedMeta()].some((meta) => meta && (meta.alive === false ||
      meta.stopped || meta.read_only || meta.share_mode || meta.remote_owner));
    return pageNow() === "chat" && !!chatNow.id && rcOwnerIsSelf(chatNow.meta, chatNow.owner) &&
      !!kind.ai && !kind.login && !kind.headless && !blocked;
  }

  function rcWindow() {
    if (rcKind().place === "mail") return "";
    const location = chatNow.meta?.tmux_location;
    if (location !== "host" && location !== "root") return "";
    const active = (location === "root" ? unlockTier === "root" : !!unlockTier) && unlockExpiresAt * 1000 > Date.now();
    // Renewal changes the deadline, not the conversation. The server
    // binds every operation to the browser key and unlock generation.
    return active ? unlockTier : "locked";
  }

  function rcSync() {
    rcButton.hidden = !rcEligible();
    if (ccModeBtn.hidden && ccModelBtn.hidden && ccRemoveScreenBtn.hidden && ccModelStatus.hidden) {
      ccBar.hidden = rcButton.hidden;
    }
    if (!rcPanel) return;
    const panel = rcPanel;
    if (!panel.attached()) { rcClose(false); return; }
    if (panel.kind.chat && (document.hidden || panel.unlock !== rcWindow())) {
      if (panel.busy || panel.cancel) { rcClose(false); return; }
      panel.request?.abort();
      panel.state = null;
      panel.failure = null;
      panel.turnButtons = [];
      panel.el.querySelector(".pop-body").replaceChildren();
      panel.nextRead = 0;
      panel.unlock = rcWindow();
      if (document.hidden) return;
    }
    const responding = rcResponding();
    const settled = panel.responding && !responding;
    panel.responding = responding;
    if (settled) panel.nextRead = panel.state?.view ? Date.now() + 500 : 0;
    for (const el of panel.el.querySelectorAll("[data-runtime-action]")) el.disabled = panel.busy || responding;
    for (const update of panel.turnButtons) update(responding);
    panel.el.querySelector(".runtime-busy")?.toggleAttribute("hidden", !responding && panel.state?.reason !== "busy");
    if (!panel.loading && !panel.busy && panel.kind.chat && !document.hidden &&
        Date.now() >= panel.nextRead) void rcLoad(panel, true);
  }

  function rcResponding() {
    return chatNow.responding || !!openAskCard();
  }

  function rcPlace() {
    if (!rcPanel) return;
    const rect = rcButton.getBoundingClientRect();
    rcPanel.el.style.setProperty("--runtime-bottom", `${Math.max(12, innerHeight - rect.top + 6)}px`);
    // Under the button, but never past the left edge (2026-12-15, the user)
    const box = rcPanel.el.querySelector(".box");
    const width = (box && box.offsetWidth) || Math.min(448, innerWidth - 24);
    const right = Math.min(Math.max(12, innerWidth - rect.right), Math.max(12, innerWidth - width - 12));
    rcPanel.el.style.setProperty("--runtime-right", `${right}px`);
  }

  function rcClose(restoreFocus = true) {
    const panel = rcPanel;
    if (!panel) return;
    rcPanel = null;
    document.removeEventListener("keydown", panel.escape);
    rcButton.setAttribute("aria-expanded", "false");
    panel.cancel?.click();
    panel.request?.abort();
    window.aizaPops.close(panel.el);
    if (restoreFocus && !rcButton.hidden) rcButton.focus();
  }

  function rcParse(raw, kind) {
    if (raw?.kind !== kind.ai || typeof raw.pane !== "boolean" || raw.pane !== !kind.chat) return null;
    const efforts = Array.isArray(raw.efforts) ? [...new Set(raw.efforts.filter(
      (value) => typeof value === "string" && value.length <= 40 && /^[a-z0-9_-]+$/i.test(value)))] : [];
    const context = raw.context;
    const validContext = Number.isSafeInteger(context?.used) && context.used >= 0 &&
      Number.isSafeInteger(context.limit) && context.limit > 0;
    const view = !raw.pane && rcWindow() !== "locked" && typeof raw.view_id === "string" && raw.view_id.trim() &&
      !rcUsedViews.has(raw.view_id) ? raw.view_id : null;
    const reason = ["busy", "restart", "relay", "unsupported"].includes(raw.reason) ? raw.reason : null;
    return { pane: raw.pane, view, efforts, reason,
      effort: typeof raw.effort === "string" ? raw.effort : null, fast: typeof raw.fast === "boolean" ? raw.fast : null,
      canFast: raw.can_fast === true, canCompact: raw.can_compact === true, canNew: raw.can_new === true,
      canFork: raw.can_fork === true, canRestore: raw.can_restore === true,
      restoreSeqs: new Set(Array.isArray(raw.restore_seqs) ? raw.restore_seqs.filter(rcValidSeq) : []),
      context: validContext ? context : null, scope: rcScopeParse(raw) };
  }

  // ⚙ 段3 範囲 (C・D): the lists the server read back, what AI座 added (the only ones that can go), the managed deny
  const RC_SCOPE_LISTS = ["allow", "ask", "deny"];
  const RC_SCOPE_WORDS = { allow: "runtime.scope_allow", ask: "runtime.scope_ask", deny: "runtime.scope_deny" };
  function rcScopeParse(raw) {
    if (raw?.can_scope !== true || typeof raw.scope !== "object" || !raw.scope) return null;
    const strings = (v, n) => Array.isArray(v) ? v.filter((x) => typeof x === "string" && x.length <= 300).slice(0, n) : [];
    const side = (o) => ({ dirs: strings(o?.dirs, 100), ...Object.fromEntries(RC_SCOPE_LISTS.map((k) => [k, strings(o?.[k], 200)])) });
    // Only AI座's own additions come as words, with which of them are in force (段3 直し 低b)
    return { mine: side(raw.scope.mine), inForce: side(raw.scope.in_force), managedDeny: strings(raw.scope.managed_deny, 50) };
  }

  function rcScopeWidens(action, value) {
    return action === "dir_add" || (action === "rule_add" && value.list === "allow") ||
      (action === "rule_remove" && (value.list === "ask" || value.list === "deny"));
  }

  function rcScope(panel, body, state, actions) {
    const scope = rcSection(body, "runtime.scope");
    if (!state.scope || !state.view) { rcParagraph(scope, "runtime.scope_unavailable"); return; }
    const { mine, inForce, managedDeny } = state.scope;
    const list = (parent, items, active, toValue, removeAction) => {
      if (!items.length) { rcParagraph(parent, "runtime.scope_none"); return; }
      const ul = document.createElement("ul");
      ul.className = "runtime-scope-list";
      for (const item of items) {
        const li = document.createElement("li");
        const code = document.createElement("code");
        code.textContent = item;
        li.appendChild(code);
        if (!active.includes(item)) {
          const off = document.createElement("span");
          off.className = "runtime-scope-off";
          off.textContent = t("runtime.scope_not_in_force");
          li.appendChild(off);
        }
        const b = window.aizaPops.button(t("runtime.scope_remove"), "pop-choice runtime-scope-remove");
        b.dataset.runtimeAction = removeAction;
        b.addEventListener("click", () => { if (!b.disabled) void rcSubmit(panel, state, removeAction, toValue(item)); });
        li.appendChild(b);
        ul.appendChild(li);
      }
      parent.appendChild(ul);
    };
    const adder = (parent, placeholder, onAdd, select) => {
      const row = document.createElement("div");
      row.className = "runtime-scope-add";
      const input = document.createElement("input");
      input.type = "text";
      input.maxLength = 256;
      input.placeholder = t(placeholder);
      input.setAttribute("aria-label", t(placeholder));
      input.dataset.picker = placeholder;
      const b = window.aizaPops.button(t("runtime.scope_add"), "pop-choice");
      b.dataset.runtimeAction = "scope_add";
      b.addEventListener("click", () => { const v = input.value.trim(); if (v && !b.disabled) void onAdd(v, select?.value); });
      if (select) row.appendChild(select);
      row.append(input, b);
      parent.appendChild(row);
    };
    rcParagraph(scope, "runtime.scope_dirs", "runtime-label");
    list(scope, mine.dirs, inForce.dirs, (d) => d, "dir_remove");
    adder(scope, "runtime.scope_dir_placeholder", (v) => rcSubmit(panel, state, "dir_add", v));
    rcParagraph(scope, "runtime.scope_rules", "runtime-label");
    for (const k of RC_SCOPE_LISTS) {
      const label = rcParagraph(scope, RC_SCOPE_WORDS[k], "runtime-sublabel");
      label.dataset.scopeList = k;
      list(scope, mine[k], inForce[k], (r) => ({ list: k, rule: r }), "rule_remove");
    }
    const select = document.createElement("select");
    select.dataset.picker = "runtime.scope_list";
    select.setAttribute("aria-label", t("runtime.scope_rules"));
    for (const k of RC_SCOPE_LISTS) {
      const o = document.createElement("option");
      o.value = k; o.textContent = t(RC_SCOPE_WORDS[k]);
      select.appendChild(o);
    }
    select.value = "deny";
    adder(scope, "runtime.scope_rule_placeholder", (v, k) => rcSubmit(panel, state, "rule_add", { list: k, rule: v }), select);
    rcParagraph(scope, "runtime.scope_managed").append(` · ${managedDeny.length}`);
    rcParagraph(scope, "runtime.scope_note");
  }

  function rcValidSeq(seq) {
    return Number.isSafeInteger(seq) && seq > 0;
  }

  function rcTurns() {
    const rows = new Map();
    for (const bubble of messagesEl.querySelectorAll(".bubble.user[data-seq]:not(.talk):not(.redacted):not(.queued)")) {
      const seq = Number(bubble.dataset.seq);
      if (!rcValidSeq(seq) || bubble.querySelector(".from, .nosubmit")) continue;
      const text = [...bubble.childNodes].filter((node) => node.nodeType === Node.TEXT_NODE)
        .map((node) => node.textContent).join("").trim().replace(/\s+/g, " ");
      if (text) rows.set(seq, text.length > 110 ? text.slice(0, 110) + "…" : text);
    }
    return [...rows].sort(([a], [b]) => b - a);
  }

  const rcActionNames = { effort: "runtime.effort", fast: "runtime.fast", compact: "runtime.compact",
    new: "runtime.new", fork: "runtime.fork", restore: "runtime.restore", context: "runtime.context",
    scope_dirs: "runtime.scope_dirs", scope_rules: "runtime.scope_rules",
    dir_add: "runtime.scope_dirs", dir_remove: "runtime.scope_dirs", rule_add: "runtime.scope_rules",
    rule_remove: "runtime.scope_rules" };
  const rcConfirmText = { fast: "runtime.fast_confirm", compact: "runtime.compact_confirm",
    new: "runtime.new_confirm", fork: "runtime.fork_confirm", restore: "runtime.restore_confirm",
    dir_add: "runtime.scope_widen_confirm", dir_remove: "runtime.scope_narrow_confirm",
    rule_add: "runtime.scope_rule_confirm", rule_remove: "runtime.scope_rule_confirm" };

  function rcEffortWord(value) {
    const levels = { none: "runtime.effort_none", minimal: "runtime.effort_minimal",
      low: "runtime.effort_low", medium: "runtime.effort_medium", high: "runtime.effort_high",
      xhigh: "runtime.effort_xhigh", max: "runtime.effort_max" };
    return Object.hasOwn(levels, value) ? t(levels[value]) : value;
  }

  function rcParagraph(parent, key, cls = "runtime-note") {
    const p = document.createElement("p");
    p.textContent = t(key);
    p.className = cls;
    parent.appendChild(p);
    return p;
  }

  function rcSection(parent, key) {
    const section = document.createElement("section");
    const heading = document.createElement("h3");
    heading.textContent = t(key);
    section.appendChild(heading);
    parent.appendChild(section);
    return section;
  }

  function rcTurnPicker(panel, body, state, action, turns) {
    const select = document.createElement("select");
    const label = document.createElement("label");
    label.className = "pop-field";
    const title = document.createElement("span");
    select.dataset.picker = action;
    title.textContent = t(action === "restore" ? "runtime.restore_pick" : "runtime.fork_pick");
    label.append(title, select);
    select.add(new Option(t("runtime.choose_message"), ""));
    for (const [seq, text] of turns) select.add(new Option(text, String(seq)));
    select.disabled = !turns.length;
    body.appendChild(label);
    const submit = window.aizaPops.button(t(rcActionNames[action]), "pop-choice runtime-apply");
    const update = (responding = rcResponding()) => { submit.disabled = !select.value || panel.busy || responding; };
    select.addEventListener("change", () => update());
    submit.addEventListener("click", () => {
      if (!submit.disabled) void rcSubmit(panel, state, action, Number(select.value));
    });
    body.appendChild(submit);
    update();
    // Operation state is also checked in rcSubmit, including after confirmation.
    panel.turnButtons.push(update);
  }

  function rcProgress(bar, { used, limit }) {
    const format = new Intl.NumberFormat(window.aizaI18n.lang());
    const word = t("runtime.tokens", { used: format.format(used), limit: format.format(limit) });
    bar.max = limit;
    bar.value = Math.min(used, limit);
    bar.setAttribute("aria-label", word);
    bar.previousElementSibling.textContent = word;
  }

  function rcUsage(body, state) {
    const usage = rcSection(body, "runtime.context");
    if (state?.context) {
      const bar = document.createElement("progress");
      const numbers = document.createElement("p");
      numbers.className = "runtime-note";
      usage.append(numbers, bar);
      rcProgress(bar, state.context);
    } else rcParagraph(usage, "runtime.no_context");
    return usage;
  }

  function rcDraw(panel) {
    if (!panel.current()) return;
    const body = panel.el.querySelector(".pop-body");
    const state = panel.state;
    body.replaceChildren();
    panel.turnButtons = [];
    if (panel.loading) {
      rcParagraph(body, "common.loading").setAttribute("role", "status");
      return;
    }
    const mail = ccMailSetting();
    if (mail) rcParagraph(rcSection(body, "cc.mail_start"), mail, "runtime-note mail-start-mode");
    if (!state && panel.kind.chat) {
      rcParagraph(body, panel.failure || "runtime.unavailable").setAttribute("role", "status");
      return;
    }
    if (state?.pane || !panel.kind.chat) {
      const claude = panel.kind.ai === "claude";
      const preferences = rcSection(body, "runtime.settings");
      rcParagraph(preferences, "runtime.pane");
      const commands = rcSection(body, "runtime.conversation");
      const entries = claude
        ? [["effort", "/effort"], ["fast", "/fast"], ["compact", "/compact"], ["new", "/clear"],
            ["fork", "/rewind"], ["context", "/context"], ["scope_dirs", "/add-dir"], ["scope_rules", "/permissions"]]
        : [["effort", "/model"], ["fast", "/fast"], ["compact", "/compact"], ["new", "/new"], ["context", "/status"]];
      const list = document.createElement("dl");
      list.className = "runtime-commands";
      for (const [name, command] of entries) {
        const term = document.createElement("dt"), desc = document.createElement("dd");
        const code = document.createElement("code");
        term.textContent = t(rcActionNames[name]);
        code.textContent = command;
        if (name === "compact" || name === "new") code.title = t(name === "compact" ? "runtime.compact_tip" : "runtime.new_tip");
        desc.appendChild(code);
        list.append(term, desc);
      }
      commands.appendChild(list);
      rcParagraph(commands, claude ? "runtime.pane_rewind" : "runtime.pane_no_rewind");
      rcUsage(body, state);
    } else {
      const settings = rcSection(body, "runtime.settings");
      rcParagraph(settings, "runtime.busy", "runtime-note runtime-busy");
      if (state.reason !== "busy" && (state.reason || !state.view)) {
        rcParagraph(settings, state.reason === "restart" ? "runtime.restart" :
          state.reason === "unsupported" ? "runtime.unsupported" : "runtime.relay").setAttribute("role", "status");
      }
      const actions = (parent, items) => {
        const row = document.createElement("div");
        row.className = "runtime-actions";
        for (const [action, value, text, active] of items) {
          const button = window.aizaPops.button(text, "pop-choice" + (active ? " on" : ""));
          button.dataset.runtimeAction = action;
          if (action === "compact" || action === "new") button.title = t(action === "compact" ? "runtime.compact_tip" : "runtime.new_tip");
          if (typeof active === "boolean") button.setAttribute("aria-pressed", String(active));
          button.addEventListener("click", () => {
            if (!button.disabled && !active) void rcSubmit(panel, state, action, value);
          });
          row.appendChild(button);
        }
        parent.appendChild(row);
      };
      rcParagraph(settings, "runtime.effort", "runtime-label");
      if (state.view && state.efforts.length) {
        actions(settings, state.efforts.map((value) => ["effort", value, rcEffortWord(value), value === state.effort]));
        rcParagraph(settings, "runtime.effort_note");
      } else rcParagraph(settings, state.effort ? "runtime.read_only" : "runtime.unavailable").append(
        state.effort ? ` · ${rcEffortWord(state.effort)}` : "");
      rcParagraph(settings, "runtime.fast", "runtime-label");
      const fastKey = state.fast === null ? "runtime.unknown" : state.fast ? "runtime.on" : "runtime.off";
      if (state.view && state.canFast) {
        if (state.fast === null) rcParagraph(settings, fastKey);
        actions(settings, [true, false].map((value) => ["fast", value,
          t(value ? "runtime.on" : "runtime.off"), state.fast === value]));
      } else rcParagraph(settings, fastKey);
      if (panel.kind.ai === "claude") rcScope(panel, body, state);
      const usage = rcUsage(body, state);
      const choices = [];
      if (state.view && state.canCompact) choices.push(["compact", null, t("runtime.compact")]);
      if (state.view && state.canNew) choices.push(["new", null, t("runtime.new")]);
      if (choices.length) actions(usage, choices);
      const conversation = rcSection(body, "runtime.conversation");
      const turns = rcTurns();
      if (state.view && state.canFork) {
        rcParagraph(conversation, "runtime.fork_note");
        rcTurnPicker(panel, conversation, state, "fork", turns);
      }
      if (state.view && state.canRestore && state.restoreSeqs.size) {
        rcTurnPicker(panel, conversation, state, "restore", turns.filter(([seq]) => state.restoreSeqs.has(seq)));
      } else rcParagraph(conversation, "runtime.no_restore");
      if (state.view && (state.canFork || state.canRestore) && hasMoreHistory) {
        const more = window.aizaPops.button(t("runtime.older"), "pop-choice runtime-older");
        more.addEventListener("click", async () => {
          more.disabled = true;
          const loaded = await loadOlderHistory();
          if (!panel.current() || state !== panel.state) return;
          if (loaded) rcDraw(panel);
          else more.disabled = false;
        });
        conversation.appendChild(more);
      }

    }
    rcSync();
  }

  async function rcRequest(panel, options, wait) {
    const request = panel.request = new AbortController();
    const timeout = setTimeout(() => request.abort(), wait);
    const interrupted = new Promise((_, reject) => {
      request.signal.addEventListener("abort", () => reject(new Error(t("runtime.unconfirmed"))), { once: true });
    });
    try {
      return await Promise.race([interrupted, api(panel.path, { ...options, signal: request.signal })]);
    } finally {
      clearTimeout(timeout);
      if (panel.request === request) panel.request = null;
    }
  }

  async function rcLoad(panel, background = false) {
    if (panel.loading || panel.busy || !panel.current()) return;
    panel.loading = true;
    if (!background) rcDraw(panel);
    let next = null, failure = null;
    try {
      if (rcWindow() === "locked") failure = "runtime.locked";
      else next = rcParse(await rcRequest(panel, { cache: "no-store" }, RC_READ_WAIT), panel.kind);
    } catch (error) {
      failure = error.unlockRequired ? "runtime.locked" : error.httpStatus === 403 ? "runtime.denied" :
        error.httpStatus === 404 ? "runtime.unsupported" : error.httpStatus === 409 ? "runtime.busy" : "runtime.retry";
    } finally {
      panel.loading = false;
    }
    if (!panel.current() || panel.busy) return;
    panel.nextRead = Date.now() + (next?.reason === "busy" || failure ? 5000 : 15000);
    // Refresh the one-use ticket without disturbing focus or an open picker.
    const shape = (s) => s && JSON.stringify({ ...s, view: !!s.view, context: !!s.context,
      restoreSeqs: [...s.restoreSeqs] });
    if (background && next && panel.failure === failure && shape(next) === shape(panel.state)) {
      panel.state.view = next.view;
      panel.state.context = next.context;
      if (next.context) rcProgress(panel.el.querySelector("progress"), next.context);
      return;
    }
    const box = panel.el.querySelector(".box");
    const top = box.scrollTop;
    const selections = new Map([...box.querySelectorAll("select")].map(el => [el.dataset.picker, el.value]));
    const focus = document.activeElement;
    const key = box.contains(focus) && (focus.dataset.picker || focus.dataset.runtimeAction);
    panel.state = next;
    panel.failure = failure;
    rcDraw(panel);
    if (background) {
      for (const el of box.querySelectorAll("select")) {
        const value = selections.get(el.dataset.picker);
        if (value && [...el.options].some(o => o.value === value)) el.value = value;
      }
      rcSync();
      if (key) {
        const same = [...box.querySelectorAll("button, select")].find(el =>
          el.dataset.picker === key || (el.dataset.runtimeAction === key && el.textContent === focus.textContent));
        (same || box.querySelector(".close")).focus({ preventScroll: true });
      }
      box.scrollTop = top;
    }
  }

  async function rcSubmit(panel, state, action, value) {
    const current = () => panel.current() && panel.state === state && !rcUsedViews.has(state.view) && !rcResponding();
    if (!current() || panel.busy || !state.view) return;
    // Cancel a background GET before opening the confirmation or posting.
    if (panel.loading) panel.request?.abort();
    panel.busy = true;
    rcSync();
    let sent = false;
    try {
      if (action !== "effort") {
        const mode = action === "fast" ? t(value ? "runtime.on" : "runtime.off") : "";
        const selected = action === "fork" || action === "restore"
          ? rcTurns().find(([seq]) => seq === value)?.[1] : "";
        if ((action === "fork" || action === "restore") && !selected) return;
        const scoped = action.startsWith("dir_") || action.startsWith("rule_");
        const widens = scoped && rcScopeWidens(action, value);
        const what = scoped ? (typeof value === "string" ? value
          : `${t(RC_SCOPE_WORDS[value.list])}: ${value.rule}`) : "";
        const prompt = scoped ? t(widens ? "runtime.scope_widen_confirm" : "runtime.scope_narrow_confirm")
          + `\n\n${t(action.endsWith("_add") ? "runtime.scope_add" : "runtime.scope_remove")}: ${what}`
          : t(rcConfirmText[action], { mode });
        const answer = ui.confirm(selected ? `${prompt}\n\n${selected}` : prompt, {
          title: t(rcActionNames[action]), danger: action === "restore" || widens,
        });
        panel.cancel = [...document.querySelectorAll(".aiza-pop-confirm .pop-cancel")].at(-1);
        const confirmed = await answer;
        panel.cancel = null;
        if (!confirmed || !current()) return;
      }
      rcUsedViews.add(state.view);
      sent = true;
      const result = await rcRequest(panel, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ view_id: state.view, action, value,
          ...(rcScopeWidens(action, value || {}) && (action.startsWith("dir_") || action.startsWith("rule_")) ? { confirm: true } : {}) }),
      }, RC_POST_WAIT);
      if (!panel.current()) return;
      if (result?.ok !== true) throw new Error(t("runtime.unconfirmed"));
      const id = result.session_id;
      if (id !== undefined && (typeof id !== "string" || !/^[0-9a-f]{8,32}$/.test(id))) {
        throw new Error(t("runtime.unconfirmed"));
      }
      if (id) {
        const sessions = await window.aizaExt.app.refreshSessions().catch(() => []);
        if (!panel.current()) return;
        const target = sessions?.find((meta) => meta.id === id && rcOwnerIsSelf(meta) &&
          !meta.share_mode && !meta.read_only && !meta.remote_owner);
        if (target) { rcClose(false); chatNow.open({ ...target, owner: null }); return; }
        ui.toast(t("runtime.session_missing"));
      } else {
        const compactRequested = action === "compact" && (panel.kind.ai === "codex" || panel.kind.place !== "root");
        ui.toast(t(compactRequested ? "runtime.compact_requested" : "runtime.applied"));
      }
    } catch (e) {
      if (panel.current()) ui.toast(e.message || t("runtime.unconfirmed"), { error: true });
    } finally {
      if (panel.current()) {
        panel.busy = false;
        if (sent) void rcLoad(panel);   // Fresh view after any attempted POST, including unknown results.
        else rcSync();
      }
    }
  }

  rcButton.addEventListener("click", () => {
    if (!rcEligible() || document.hidden || ccMenuEl || ccRootPicker || ccBusy || rcPanel) return;
    const sid = chatNow.id, context = rcContext(), still = ui.ticket();
    const el = window.aizaPops.open("runtime-controls", t("runtime.title"));
    const panel = rcPanel = { el, kind: rcKind(), turnButtons: [], unlock: rcWindow(),
      path: sessionPath(sid, "/runtime-controls", null),
      attached: () => rcPanel === panel && still() && rcEligible() && rcContext() === context,
      current: () => panel.attached() && !document.hidden && rcWindow() === panel.unlock,
    };
    rcButton.setAttribute("aria-expanded", "true");
    const title = el.querySelector(".pop-head span");
    title.id = "runtime-controls-title";
    el.querySelector(".box").setAttribute("aria-labelledby", title.id);
    const close = el.querySelector(".close");
    close.setAttribute("aria-label", t("common.close"));
    const dismiss = () => { if (!panel.cancel) rcClose(); };
    close.addEventListener("click", dismiss);
    el.addEventListener("click", (e) => { if (e.target === el) dismiss(); });
    panel.escape = (e) => {
      if (e.key === "Escape" && !e.defaultPrevented && !panel.cancel) { e.preventDefault(); dismiss(); }
    };
    document.addEventListener("keydown", panel.escape);
    rcPlace();
    close.focus();
    void rcLoad(panel);
  });
  window.addEventListener("resize", rcPlace);
  if (window.ResizeObserver) new ResizeObserver(() => rcPlace()).observe(document.getElementById("composer") || document.body);
  window.addEventListener("aiza-root-locked", () => {
    if (chatNow.meta?.tmux_location === "root") rcClose(false);
  });
  window.addEventListener("aiza-route", rcSync);
  ui.subscribe(rcSync);
  document.addEventListener("visibilitychange", rcSync);
