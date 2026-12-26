// One session's screen size, and stopping or resuming it (aiza).
//
// One of the page's own scripts (the deployment notes): one global scope
// with the others, loaded after voice.js and before app.js, in this order:
// form, settings, keys, api, links, search, sessionops, compose. What runs
// here at load uses only this file and the earlier ones. Moved out of
// app.js 2026-11-24 as it was; the indentation is app.js's.
"use strict";

  // This file's own element of the page (only it uses it; from form.js, 2026-11-24).
  const skipPermissionsEl = document.getElementById("skip-permissions");

  // How many monospace columns the screen panel can actually show without
  // horizontal scrolling, measured against its real font/size rather than
  // assumed -- a fixed 220-column pane is what a fullscreen TUI (claude-tui)
  // lays its own borders/menus out against, and none of that fits a phone
  // screen at a readable size.
  //
  // Measured with a real, off-screen <pre> styled exactly like #screen-pane,
  // not Canvas measureText -- Canvas's font shorthand parser does not
  // reliably resolve the "ui-monospace" CSS Fonts 4 generic the same way
  // layout does on every engine, and a silent fallback there measures a
  // different (in practice, narrower) font than #screen-pane actually
  // renders with, which is exactly what produced a pane roughly 2x wider
  // than the phone's real screen.
  function computeScreenCols() {
    const probe = document.createElement("pre");
    probe.className = "screen-measure";   // style.css: the screen's font, unseen
    const sample = "0".repeat(100);
    probe.textContent = sample;
    document.body.appendChild(probe);
    const charWidth = probe.getBoundingClientRect().width / sample.length;
    document.body.removeChild(probe);

    const rootPx = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
    const horizontalPadding = 1.6 * rootPx; // #screen-pane's 0.8rem left + right
    const available = document.documentElement.clientWidth - horizontalPadding;
    return Math.max(20, Math.floor(available / charWidth));
  }

  // How many monospace rows the screen panel can actually show at once,
  // sent as the tmux pane's own height (2026-08-31)
  // so a fullscreen TUI (claude-tui, or `claude` run by hand)
  // lays itself out against a *real* terminal size instead of the flat 300
  // rows every session used to get regardless of any screen looking at it
  // -- which left a large dead gap between the actual conversation and a
  // footer/composer a fullscreen program pins to the true bottom of
  // whatever height it is told the terminal has. Unlike computeScreenCols,
  // no off-screen <pre> measurement is needed: line-height is already an
  // exact multiple of font-size by CSS definition, not something a font's
  // metrics can make narrower than assumed the way character width can.
  //
  // Deliberately asks for SCREEN_OVERFLOW_BUFFER_ROWS more than what
  // #screen-pane's own max-height can actually display at once
  // (2026-09-01, at the user's request) -- a
  // pane sized to *exactly* fill the panel never overflows it, so the
  // panel never gets a scrollbar/scroll position to drag on at all, and
  // the gesture meant to reach history mode from there (dragging/wheeling
  // up while already at the top) turned out not to fire reliably on every
  // device/browser. A few rows of permanent, always-present overflow is a
  // far smaller version of the exact defect this whole feature fixed (a
  // fullscreen program padding unused rows with blank lines) -- accepted
  // deliberately this time, in exchange for scrolling to reach history
  // always working through the one, always-reliable native path (the
  // "scroll" listener above, confirmed to work whenever real overflow
  // exists) instead of a gesture that does not.
  const SCREEN_OVERFLOW_BUFFER_ROWS = 5;
  function computeScreenRows() {
    const rootPx = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
    const lineHeightPx = 0.7 * 1.25 * rootPx; // #screen-pane's font-size * line-height
    const verticalPadding = 1.2 * rootPx; // #screen-pane's 0.6rem top + bottom
    const available = document.documentElement.clientHeight * 0.45 - verticalPadding; // max-height: 45vh
    return Math.max(10, Math.floor(available / lineHeightPx)) + SCREEN_OVERFLOW_BUFFER_ROWS;
  }

  const createBtn = document.getElementById("create-btn");

  // A login is a separate action. Never attach a folder, task, or initial message to it.
  async function offerWindowsLogin(preset, ctx) {
    const current = () => ui.start.ctx() === ctx && presetEl.value === preset;
    if (!current() || !await ui.confirm(t("sessionops.windows_login"), { ok: t("common.log_in") }) || !current()) return;
    const meta = await withUnlockRetry(() => api("/codex-auth/login", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scope: "windows" }),
    })).catch((e) => {
      ui.toast(t("common.could_not_start_login_err", { err: e.message }), { error: true });
      return null;
    });
    if (!meta || !current()) return;
    ui.start.close(true);
    await refreshSessions();
    chatNow.open(meta);
  }

  createBtn.addEventListener("click", async () => {
    // A cold remote tmux server (first session after it
    // was last idle) can now take up to a
    // few minutes to actually start (aiza-backend polls rather than failing
    // fast), so without this a second tap while the first was still in
    // flight created a second, duplicate session -- confirmed 2026-08-14 as
    // exactly why "the first tap did nothing, the second one worked, then a
    // failure showed up later" was actually two sessions racing, not one
    // session failing. 処理中 from the press to the end, presses in between
    // doing nothing (ui.busy, the deployment notes; until 2026-12-10 the
    // button was off and said 起動中…).
    await ui.busy(createBtn, async () => {
      let preset = ({
        "claude-tui": "claude-chat", "codex-tui": "codex-chat",
        "claude-host": "claude-chat-host", "claude-root": "claude-chat-root",
      })[presetEl.value] || presetEl.value;
      const label = document.getElementById("label").value;
      const body = { preset, label, cols: computeScreenCols(), rows: computeScreenRows() };
      // The backend rejects these outright for the plain shells rather than
      // ignoring them, so only send them for the presets they apply to.
      const form = presetForm(preset);
      if ((form.picker === "claude" || form.picker === "mail") && form.resume) {
        body.cwd = currentCwd;
        body.resume = resumeEl.value;
      } else if (form.picker === "mail") {
        body.cwd = currentCwd;          // the Email shell/Codex: a folder, no resume
      } else if (form.picker === "ssh") {
        // resume is only meaningful once a drive/folder was actually chosen
        // (see create_session's own check) -- an empty currentSshCwd sends
        // resume: "", same as never picking one from #ssh-resume.
        body.cwd = currentSshCwd;
        body.resume = sshResumeEl.value;
      } else if (form.picker === "shell") {
        // No resume for these (FORM_PRESETS) -- just
        // the working directory, already in whatever shape create_session
        // expects for this preset's scope (sandhome-relative for "shell",
        // an absolute path for "host-shell"/"root-shell").
        body.cwd = shellCwdByPreset[preset];
      }
      // The desktop variant uses the same machine and filesystem, so the
      // working directory and conversation stay valid.
      preset = body.preset = ui.start.launchPreset(preset);
      // Only the claude-tui presets honor this (see aiza-backend's
      // CLAUDE_TUI_PRESETS/create_session) -- the headless "claude" preset
      // hardcodes it unconditionally already, and the plain shells have no
      // such flag at all.
      if (form.skip || preset.startsWith("claude-tui-")) {
        body.skip_permissions = (preset === "codex-chat" || preset === "codex-tui")
          ? true : skipPermissionsEl.checked;
      }
      if (form.skip === "home") {
        const mode = document.getElementById("home-mode").value;
        body.skip_permissions = mode === "skip";
        if (mode !== "skip") body.home_mode = mode;
        body.screen = document.getElementById("home-screen").checked;
      }
      // Made from a folder's ＋ (the deployment notes): the backend picks the
      // directory from the folder, unless a conversation to resume was
      // chosen (that one's own folder stands).
      // In no folder: the top's 作業ディレクトリ, when it has one ("" = the top).
      const folderWd = folderEffectiveWorkdir(newSessionFolder);
      if (newSessionFolder || folderWd) {
        body.folder = newSessionFolder || "";
        // ... and the picker shows it (form.js applyFolderWd); a directory picked there by hand stands.
        if (folderWd && !body.resume && !(ui.start.cwdChosen && ui.start.cwdChosen())) delete body.cwd;
      }
      // What the start screen was opened from (the deployment notes 段3): a tree
      // item, an issue, someone's item to take on -- unless 結びつける was cleared.
      const ctx = ui.start.ctx(), linked = ui.start.linked();
      if (linked && ctx.prepare) ctx.prepare(body);
      // withUnlockRetry: picking "host-shell"/"root-shell" (or any other
      // host/root preset) while the 15-minute window is closed pops the
      // passkey prompt right here, then creates this same session once it
      // succeeds -- the user never has to press 開始 a second time.
      const meta = await withUnlockRetry(() => (linked && ctx.create ? ctx.create(body) : api("/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }))).catch(async (e) => {
        if (e.devboxCodexConsentSession) return offerRequiredDevboxConsent(e);
        if (e.windowsLoginRequired && preset.startsWith("codex-win-")) {
          await offerWindowsLogin(preset, ctx);
          return null;
        }
        ui.toast(t("common.could_not_create_session_err", { err: e.message }), { error: true });
        return null;
      });
      if (!meta) return;
      if (linked && ctx.after) await ctx.after(meta);
      ui.start.close(true);   // the chat takes its place (and its history entry)
      document.getElementById("label").value = "";
      resumeEl.value = "";
      sshResumeEl.value = "";
      setNewSessionFolder(null);
      await refreshSessions();
      chatNow.open(meta);
    }).catch(() => {});
  });

  // ← is a link to the list (its href kept on the selected machine's list);
  // a plain click closes the chat without reloading the page.
  const backLinkEl = document.getElementById("back-btn");
  backLinkEl.addEventListener("click", (e) => {
    if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    ui.drawer.toggle();
  });
  const syncBackHref = () => {
    backLinkEl.href = `${appPath()}${location.search}${listHash() ? "#" + listHash() : ""}`;
  };
  backLinkEl.addEventListener("pointerdown", syncBackHref);
  backLinkEl.addEventListener("focus", syncBackHref);
  backLinkEl.addEventListener("contextmenu", syncBackHref);
  // See tapToLeave. Capture phase, so the tap does nothing else on the way.
  viewChat.addEventListener("click", (e) => {
    if (!tapToLeave) return;
    e.preventDefault();
    e.stopPropagation();
    chatNow.close();
  }, true);

  // The chat header's status dot: on one's own ended, resumable session a
  // tap offers to resume it (same as the list row's grey dot); its
  // long-press force-stop does nothing once the session has ended.
  // The open chat holds the response from launch. Only the unlocked,
  // stopped owner's list supplies a fresh Email Codex selection.
  ui.refreshMailResume = (rows) => {
    const m = chatNow.meta;
    if (!m || chatNow.owner || !isMailCodexSession(m)) return;
    const row = rows.find(x => x.id === m.id && !x.owner);
    const same = row && row.created_ts === m.created_ts && isMailCodexSession(row);
    if (same && row.alive === false && row.stopped) {
      m.alive = false;
      chatDotEl.className = "dot stopped";
    }
    if (m.alive !== false) return;
    m.mail_codex_lifecycle = !!(same && !row.read_only && row.stopped && row.mail_codex_lifecycle);
    if (same && row.alive === false && row.stopped && !row.locked && canResumeEnded(row, true))
      m.mail_codex_resume = row.mail_codex_resume;
    else delete m.mail_codex_resume;
    updateChatResumeBtn();
  };
  function chatDotResumable() {
    const m = chatNow.meta;
    // a co-worker's too (共同作業; read-only stays as it is): the owner's backend resumes it
    return !!m && m.alive === false && (!chatNow.owner || currentShareMode === "write") && canResumeEnded(m, !chatNow.owner);
  }
  function updateChatResumeBtn() {
    const m = chatNow.meta;
    const ended = !!m && m.alive === false;
    const resumable = chatDotResumable();
    chatDotEl.classList.toggle("resumable", resumable);
    chatDotEl.title = resumable ? t("common.tap_resume") : ended ? (resumeBlockedReason(m) || t("sessionops.ended")) : t("common.tap_stop");
  }
  chatDotEl.addEventListener("click", () => {
    if (chatDotResumable()) { resumeEndedSession(chatNow.owner ? { ...chatNow.meta, owner: chatNow.owner } : chatNow.meta); return; }
    if (chatNow.meta && chatNow.meta.alive === false && !chatNow.owner) { const why = resumeBlockedReason(chatNow.meta); if (why) ui.toast(why); return; }
    if (chatNow.meta && chatNow.meta.alive !== false && currentShareMode !== "read" && !chatNow.meta.send_only) {
      stopSessionConfirmed(chatNow.id, chatNow.owner, true);
    }
  });

  // Stopping a running session: an ordinary tap on its green status dot and
  // a confirm (2026-10-09, user request -- it used to be a long-press, now
  // that the grey dot's tap resumes, a tap is consistent). The backend first
  // sends Claude Code Ctrl+C twice so it exits with its conversation saved
  // for a later resume, then ends the session (aiza-backend's
  // _graceful_claude_exit).
  async function stopSessionConfirmed(sessionId, owner, fromChat) {
    if (!(await ui.confirm(t("sessionops.stop_session_if_claude_running"), { danger: true }))) return;
    try {
      const own = !owner && lastSessions.find(x => x.id === sessionId && !x.owner);
      if (own && isMailCodexSession(own) && own.mail_codex_lifecycle)
        await mailCodexState(sessionId, "stop");
      else await withUnlockRetry(() => api(sessionPath(sessionId, "/stop", owner), { method: "POST" }));
    } catch (e) {
      ui.toast(t("sessionops.could_not_stop_err", { err: e.message }), { error: true });
      return;
    }
    if (fromChat && chatNow.id === sessionId && chatNow.owner === (owner || null)) {
      chatNow.meta.alive = false;
      chatDotEl.className = "dot stopped";
      updateChatResumeBtn();
    }
    await refreshSessions();
  }

  // Which ended sessions get ↻: the presets create_session accepts `resume`
  // for (aiza-backend: CWD_PRESETS, the Email preset, and a drives-capable
  // ssh machine's Claude once a folder was chosen), and only once the
  // conversation id is known. The backend re-checks all of it (the log must
  // still exist in that folder), so this only decides whether to offer it.
  function mailCodexState(sid, action) {
    return api(sessionPath(sid, "/mail-codex-state"), {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action }),
    });
  }
  function isMailCodexSession(s) {
    return s.preset === "mail-shell" && s.launch === "codex" && s.tmux_location === "host";
  }

  function canResumeEnded(s, manual = false) {
    if (s.send_only) return false;      // an Email 会話だけ chat's co-worker only sends text
    if (isMailCodexSession(s)) return manual && !s.owner && !s.read_only && (s.mail_codex_lifecycle || (!s.locked && !!s.mail_codex_resume?.generation));
    // Codex run in a shell: its own conversation (codex_resume_id).
    const k = sessionKind(s);
    if (k.ai === "codex" && (k.localShell || s.preset === "codex-tui" || s.preset === "codex-chat")) return !!s.codex_resume_id;
    if (!s.claude_session_id) return false;
    // the agent: ↻ opens the same session again (the backend, no process between turns)
    if (s.preset === "agent") return true;
    if (FORM_PRESETS[s.preset] && FORM_PRESETS[s.preset].resume && FORM_PRESETS[s.preset].picker !== "ssh") return true;
    // A shell (incl. root) where `claude` was run by hand: the backend
    // records the folder that conversation ran in as claude_cwd (null when
    // it never ran), and on ↻ opens the same shell there and types
    // `claude --resume <id>` (the deployment notes).
    if (k.localShell) return !!(s.claude_cwd || s.claude_ran);     // claude_ran: a locked row's, with no folder
    // A drives-capable machine's Claude: with no folder chosen too -- the backend finds the folder the
    // conversation's own log ran in (ssh_conversation_cwd; a member got no ↻ and no reason, 2026-12-07)
    if (!s.preset.startsWith("claude-tui-")) return false;
    return !!s.cwd || presetForm(s.preset).picker === "ssh";
  }

  // Why a stopped session offers no ↻ (null when it does): the grey dot says it on hover and on a tap,
  // instead of doing nothing (2026-12-14). Mirrors canResumeEnded's branches.
  function resumeBlockedReason(s) {
    if (!s || s.alive !== false || canResumeEnded(s, true)) return null;
    if (isMailCodexSession(s)) return t("common.cant_resume");
    const k = sessionKind(s);
    if (k.ai === "codex" && !s.codex_resume_id) return t("sessionops.no_resume_no_conv");
    if (k.localShell && !k.ai && !s.claude_session_id) return t("sessionops.no_resume_shell");
    if (String(s.preset || "").startsWith("claude-tui-") && !s.cwd && s.claude_session_id) return t("sessionops.no_resume_no_folder");
    if (!s.claude_session_id && !s.codex_resume_id) return t("sessionops.no_resume_no_conv");
    return t("common.cant_resume");
  }
  ui.resumeBlockedReason = resumeBlockedReason;

  function devboxCodexNeedsConsent(s) {
    return !s.owner && (s.preset === "codex-chat" || s.preset === "codex-tui") && s.skip_permissions !== true;
  }

  async function offerRequiredDevboxConsent(error, session) {
    const sid = error.devboxCodexConsentSession;
    if (!sid || session?.owner || (session?.id && session.id !== sid)) throw error;
    return resumeDevboxWithConsent({id: sid});
  }

  async function resumeDevboxWithConsent(s) {
    const path = sessionPath(s.id, "/codex-devbox-consent");
    const request = (body) => api(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const prepared = await request({action: "prepare"});
    const agreed = await ui.confirm(t("sessionops.codex_devbox_consent", {label: prepared.label, sid: prepared.sid})
                                     + (prepared.coworked ? "\n" + t("sessionops.codex_devbox_coworked") : ""),
                                   {ok: t("sessionops.codex_devbox_continue")});
    if (!agreed) {
      await request({action: "cancel", nonce: prepared.nonce}).catch(() => {});
      return null;
    }
    // Never retry a consumed consent, including when the response is lost.
    return request({action: "commit", nonce: prepared.nonce});
  }

  let resumingSession = false;
  async function resumeEndedSession(s, confirmed) {
    if (resumingSession) return;
    const mailCodex = isMailCodexSession(s);
    if (mailCodex && !canResumeEnded(s, !confirmed)) return;
    const label = mailCodex && s.mail_codex_resume ? `${s.label} (${s.mail_codex_resume.resume})` : s.label;
    if (!confirmed && !(await ui.confirm(t("sessionops.resume_label", { label })))) return;
    resumingSession = true;
    try {
      if (devboxCodexNeedsConsent(s)) {
        try {
          const meta = await resumeDevboxWithConsent(s);
          if (meta) { await refreshSessions(); chatNow.open(meta); }
        } catch (e) { ui.toast(t("sessionops.could_not_resume_err", {err: e.message}), {error: true}); }
        return;
      }
      if (mailCodex && s.mail_codex_lifecycle) {
        try {
          await mailCodexState(s.id, "resume");
          const fresh = (await refreshSessions()).find(x => x.id === s.id && !x.owner);
          if (fresh && fresh.alive && !fresh.locked) chatNow.open(fresh);
        } catch (e) { ui.toast(t("sessionops.could_not_resume_err", { err: e.message }), { error: true }); }
        return;
      }
      // A co-worker's ↻: the owner's backend resumes it from the session's own record (…/resume).
      const req = s.owner
        ? () => api(sessionPath(s.id, "/resume", s.owner), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ cols: computeScreenCols(), rows: computeScreenRows() }),
          }).then((m) => m && { ...m, owner: s.owner, share_mode: "write" })
        : () => api(mailCodex ? sessionPath(s.id, "/mail-codex-resume") : "/sessions", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(mailCodex ? {
              ...s.mail_codex_resume, cols: computeScreenCols(), rows: computeScreenRows(),
            } : resumeBody(s)),
          });
      // Same passkey handling as 開始 (Email and host/root presets).
      const meta = await withUnlockRetry(req).catch(async (e) => {
        if (e.devboxCodexConsentSession) {
          try { return await offerRequiredDevboxConsent(e, s); }
          catch (failure) { ui.toast(t("sessionops.could_not_resume_err", {err: failure.message}), {error: true}); return null; }
        }
        // Already running elsewhere (e.g. resumed by the server while this
        // page still showed the stopped one): go there instead.
        if (e.runningSession) {
          const list = await refreshSessions().catch(() => lastSessions);
          // One's own row, as resumeToSend looks (aiza-verbs B33): the backend's
          // ConversationRunning counts only the user's own sessions
          const other = (list || []).find((x) => x.id === e.runningSession && !x.owner);
          if (other) {
            showUndoToast(t("sessionops.conversation_already_running_in_another"), false);
            chatNow.open(other);
            return null;
          }
        }
        ui.toast(t("sessionops.could_not_resume_err", { err: e.message }), { error: true });
        return null;
      });
      if (!meta) return;
      await refreshSessions();
      chatNow.open(meta);
    } finally {
      resumingSession = false;
    }
  }

  // A send to a stopped session (compose.js's sendResuming, 2026-11-27):
  // resumed as ↻ would, without asking (the send was the ask), and opened
  // if its chat is still the one shown. Someone else's (co-worked): their
  // backend does it (…/resume, by the chat's place). The id it runs under now; throws,
  // with why for the user, when it is not resumed (then nothing is sent).
  async function resumeToSend(sid, owner, here, delivery = {}) {
    const m = (here() && chatNow.meta) || lastSessions.find((x) => x.id === sid && (x.owner || null) === (owner || null));
    if (owner) return resumeSharedToSend(sid, owner, m, here);
    if (m && isMailCodexSession(m)) {
      if (resumingSession || m.owner || m.read_only) throw new Error(t("compose.stopped_cannot_resume"));
      resumingSession = true;
      try {
        const row = (await refreshSessions()).find(x => x.id === sid && !x.owner);
        if (!row || !isMailCodexSession(row) || row.created_ts !== m.created_ts ||
            !row.stopped || row.alive !== false || !canResumeEnded(row, true))
          throw new Error(t("compose.stopped_cannot_resume"));
        if (!row.mail_codex_lifecycle) throw new Error(t("compose.mail_codex_resume_first"));
        if (m.mail_codex_resume && row.mail_codex_resume && row.mail_codex_resume.resume !== m.mail_codex_resume.resume)
          throw new Error(t("compose.stopped_cannot_resume"));
        showUndoToast(t("compose.resuming_then_sending"), false);
        const result = await mailCodexState(sid, "resume");
        if (!result?.mail_run) throw new Error(t("compose.stopped_cannot_resume"));
        const fresh = (await refreshSessions()).find(x => x.id === sid && !x.owner);
        if (!fresh?.alive || !isMailCodexSession(fresh)) throw new Error(t("compose.stopped_cannot_resume"));
        delivery.mail_run = result.mail_run;
        if (here() && !fresh.locked) chatNow.open(fresh);
        return sid;
      } finally { resumingSession = false; }
    }
    if (m && devboxCodexNeedsConsent(m)) {
      if (resumingSession) throw new Error(t("compose.stopped_cannot_resume"));
      resumingSession = true;
      try {
        const meta = await resumeDevboxWithConsent(m);
        if (!meta) throw new Error(t("compose.stopped_cannot_resume"));
        await refreshSessions();
        if (here()) chatNow.open(meta);
        return meta.id;
      } finally { resumingSession = false; }
    }
    if (!m || !canResumeEnded(m)) throw new Error(t("compose.stopped_cannot_resume"));
    showUndoToast(t("compose.resuming_then_sending"), false);
    let meta;
    try {
      meta = await withUnlockRetry(() => api("/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(resumeBody(m)),
      }));
    } catch (e) {
      if (e.devboxCodexConsentSession) {
        meta = await offerRequiredDevboxConsent(e, m);
        if (!meta) throw new Error(t("compose.stopped_cannot_resume"));
      } else {
        if (!e.runningSession) throw new Error(t("compose.could_not_resume_err", { err: e.message }));
        meta = { id: e.runningSession };
      }   // already running elsewhere: that one takes it
    }
    const wasHere = here();
    const list = await refreshSessions().catch(() => lastSessions);
    const full = (list || lastSessions).find((x) => x.id === meta.id && !x.owner) || (meta.preset ? meta : null);
    if (wasHere && here() && full) chatNow.open(full);
    return meta.id;
  }

  async function resumeSharedToSend(sid, owner, m, here) {
    if (resumingSession || (m && (m.read_only || m.share_mode === "read")))
      throw new Error(t("compose.stopped_cannot_resume"));
    resumingSession = true;
    try {
      showUndoToast(t("compose.resuming_then_sending"), false);
      let meta;
      try {
        meta = await api(sessionPath(sid, "/resume", owner), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ cols: computeScreenCols(), rows: computeScreenRows(), for_send: true }),
        });
      } catch (e) {
        // already running (someone else resumed it a moment ago): that one takes it
        if (!e.runningSession) throw new Error(t("compose.could_not_resume_err", { err: e.message }));
        meta = { id: e.runningSession };
      }
      const wasHere = here();
      const list = await refreshSessions().catch(() => lastSessions);
      const full = (list || lastSessions).find((x) => x.id === meta.id && x.owner === owner) ||
        (meta.preset ? { ...meta, owner, share_mode: "write" } : null);
      if (wasHere && here() && full) chatNow.open(full);
      return meta.id;
    } finally {
      resumingSession = false;
    }
  }

  function resumeBody(s) {
    const body = {
      preset: s.preset,
      label: s.label,
      cwd: s.claude_cwd || s.cwd || "",
      resume: (s.launch === "codex" || s.preset === "codex-tui" || s.preset === "codex-chat") && s.codex_resume_id
        ? s.codex_resume_id : s.claude_session_id,
      // The backend resumes this same session (same id, its history goes
      // on); only if that cannot be done safely does it copy the history
      // into a new one and delete this (the deployment notes).
      replace_session: s.id,
      cols: computeScreenCols(),
      rows: computeScreenRows(),
    };
    // The same permission option as it started with (2026-11-15, the user): Claude/Codex in a TUI preset,
    // or run in a shell by its launcher (claude-root, codex-root, ...).
    const kind = sessionKind(s);
    if (kind.tui || kind.launch || s.preset === "codex-chat" || s.preset === "codex-tui") {
      body.skip_permissions = s.skip_permissions !== false;
    }
    return body;
  }

  // Force-stopping a still-*running* session -- aborting a hung shell, or a
  // claude turn the user doesn't want to wait out -- is not something the
  // automatic dead-pane/remain-on-exit detection (aiza-backend) can ever
  // replace: there is nothing to detect until a session already stops on
  // its own. It used to be a dedicated, always-visible 停止 button;
  // replaced 2026-08-16 (at the user's request, now that natural exits are
  // caught automatically) with a long-press on the status dot + a
  // confirm() dialog, so ending a still-running session takes a deliberate
  // gesture rather than an ordinary tap that sits among harmless buttons.
