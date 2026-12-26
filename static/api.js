// Asking the backend (aiza): api(), and the passkey unlock -- asking for it,
// the unlocked badge, the notice in a locked session.
//
// One of the page's own scripts (the deployment notes): one global scope
// with the others, loaded after voice.js and before app.js, in this order:
// form, settings, keys, api, links, search, sessionops, compose. What runs
// here at load uses only this file and the earlier ones. Moved out of
// app.js 2026-11-24 as it was; the indentation is app.js's.
"use strict";

  // This file's own elements of the page (only it uses them; from page.js, 2026-11-24).
  const unlockNoticeEl = document.getElementById("unlock-notice");
  const unlockNoticeBtnEl = document.getElementById("unlock-notice-btn");

  // On failure, surfaces the backend's own {"error": "..."} message (e.g.
  // create_session's "failed to start tmux session: ...") rather than just
  // the bare HTTP status -- callers that alert(e.message) would otherwise
  // show a bare "400" with no indication of what actually went wrong.
  //
  // aiza-backend's require_unlock_if_outside_
  // sandbox() gate answers every denial as 403 {"error": "...",
  // "unlock_required": true, "tier": "host"|"root"} (see aiza-backend's
  // UnlockRequired / Handler._unlock_required). unlock_required is copied
  // onto the thrown Error as e.unlockRequired so withUnlockRetry() below
  // can tell "this needs a passkey" apart from any other 403 (e.g.
  // sharing's "sharing does not include this", which must NOT pop a
  // WebAuthn prompt) using something more specific than the bare HTTP
  // status. "tier" is copied alongside it as
  // e.unlockTier, so ensureUnlocked() knows which tier to ask
  // aiza-unlockd's begin-assertion for instead of guessing.
  // ---- Unexpected errors to the desk by themselves (the deployment notes, 2026-12-05) ----
  // An uncaught exception or rejection, and an API answer the page has no use for: a 4xx outside the expected
  // ones (DESK_EXPECTED: login, the passkey, a rule's refusal, gone, outdated, too much) or a 5xx the backend did
  // not answer itself (no JSON: the gateway, the network). The backend reports its own 5xx. Sent with the route
  // (ids and names left out), the status, the error's kind and function, a short text (the backend takes out
  // anything quoted, numbered or path-like), the last few operations, the page's version, the browser and the
  // open session; never what a chat says. The same mark once in DESK_AGAIN here; the backend keeps one an hour.
  const DESK_EXPECTED = new Set([401, 403, 404, 409, 410, 413, 423, 429]);
  const DESK_AGAIN = 10 * 60e3;
  const deskOps = [];
  const deskSent = new Map();
  const deskRoute = (p) => "/" + String(p || "").split("?")[0].split("/").filter(Boolean).slice(0, 6)
    .map((x) => (/^[a-z][a-z0-9-]{0,23}$/.test(x) && !/^[0-9a-f]{12}$/.test(x) ? x : "<x>")).join("/");
  function deskBrowser() {
    const u = navigator.userAgent || "";
    const m = /(Edg|OPR|Firefox|Chrome|Version)\/(\d+)/.exec(u);
    const name = m ? { Edg: "Edge", OPR: "Opera", Version: "Safari" }[m[1]] || m[1] : "browser";
    const os = /Android/.test(u) ? "Android" : /iPhone|iPad/.test(u) ? "iOS" : /Windows/.test(u) ? "Windows" : /Mac OS/.test(u) ? "macOS" : /Linux/.test(u) ? "Linux" : "";
    return `${name} ${m ? m[2] : ""} ${os}`.replace(/\s+/g, " ").trim().slice(0, 40);
  }
  // the first frame of a stack: fn@file.js:line
  function deskFn(err, file, line) {
    const s = (err && err.stack) || "";
    const m = /at (?:([\w$.<>]+) \()?[^\s()]*\/([\w.-]+\.js):(\d+)/.exec(s) || /^([\w$.<>]*)@[^\s]*\/([\w.-]+\.js):(\d+)/m.exec(s);
    if (m) return `${m[1] || "anon"}@${m[2]}:${m[3]}`.slice(0, 60);
    const f = /\/([\w.-]+\.js)/.exec(file || "");
    return f ? `@${f[1]}:${line || 0}` : "";
  }
  function deskAuto(r) {
    const mark = [r.kind, r.method, r.path, r.status, r.type, r.fn].join("|");
    if (Date.now() - (deskSent.get(mark) || 0) < DESK_AGAIN) return;
    deskSent.set(mark, Date.now());
    const body = { method: "-", path: "-", status: null, fn: "", msg: "", ...r,
      recent: deskOps.slice(-6), version: ui.pageVersion || "", browser: deskBrowser(),
      session: (!r.noSession && typeof chatNow === "object" && chatNow && chatNow.id) || null };
    delete body.noSession;
    fetch(`${window.aizaBase}/agents/api/desk/auto`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then((x) => (x.ok ? x.json() : null))
      .then((j) => { if (j && j.desk) ui.toast(t("page.sent_to_desk")); })
      .catch(() => {});
  }
  ui.deskAuto = deskAuto;
  // A 502-504 nginx answered with no JSON: the gateway or the backend restarting (a deploy, the desk's 🤖
  // GET /<x> 502 of 2026-12-11, 7 s into one) or the network. Reported only if AI座 still does not answer
  // DESK_BLIP_WAIT later; a restart is over by then.
  const DESK_BLIP_WAIT = 20e3;
  function deskAfterBlip(rep) {
    setTimeout(() => {
      fetch(`${window.aizaBase}/agents/api/capabilities`)
        .then((x) => { if (!x.ok) deskAuto(rep); })
        .catch(() => {});   // the network itself gone: not AI座's to report
    }, DESK_BLIP_WAIT);
  }
  window.addEventListener("error", (e) => {
    const msg = String(e.message || "");
    if (!msg || /^Script error\.?$/.test(msg) || /ResizeObserver loop/.test(msg)) return;
    deskAuto({ kind: "page", type: (e.error && e.error.name) || "Error", msg, fn: deskFn(e.error, e.filename, e.lineno) });
  });
  window.addEventListener("unhandledrejection", (e) => {
    const x = e.reason;
    if (!x || x.deskReported || x.unlockRequired || x.unlockFailed || x.loginLost || x.name === "AbortError") return;
    // fetch's own failure (the network gone, the page leaving, the gateway restarting): no bug of the page's
    // (the desk's 🤖 TypeError @api@api.js, 2026-12-09); Chrome, Safari and Firefox each word it their own way
    if (x.name === "TypeError" && /^(Failed to fetch|Load failed|NetworkError when attempting to fetch resource)/.test(String(x.message || ""))) return;
    deskAuto({ kind: "page", type: (x && x.name) || "Rejection", msg: String((x && x.message) || x), fn: deskFn(x) });
  });

  function api(path, opts) {
    const method = ((opts && opts.method) || "GET").toUpperCase();
    deskOps.push(`${method} ${deskRoute(path)}`);
    if (deskOps.length > 12) deskOps.splice(0, deskOps.length - 12);
    const done = fetch(`${window.aizaBase}/agents/api${path}`, opts).then(async (r) => {
      if (!r.ok) {
        const body = await r.json().catch(() => null);
        const err = new Error(body && body.error ? body.error : `${r.status}`);
        err.httpStatus = r.status;
        if (!(body && body.unlock_required) && !DESK_EXPECTED.has(r.status) && (r.status < 500 || !body)) {
          const rep = { kind: "api", method, path: deskRoute(path), status: r.status, type: `HTTP${r.status}`, msg: (body && body.error) || "" };
          if (r.status >= 502 && r.status <= 504 && !body) deskAfterBlip(rep);
          else deskAuto(rep);
          err.deskReported = true;
        }
        if (r.status === 401 && body && body.error === "not logged in") {
          err.loginLost = true;
          loginLost();
        }
        if (body && body.unlock_required) {
          err.unlockRequired = true;
          err.unlockTier = body.tier;
        }
        if (r.status === 502 && body?.control_status === "sent_unconfirmed") err.controlUnconfirmed = true;
        if (method === "POST" && path === "/sessions" && r.status === 409 && body?.windows_login_required === true)
          err.windowsLoginRequired = true;
        if (method === "POST" && path === "/sessions" && r.status === 409 &&
            typeof body?.devbox_codex_consent_session === "string")
          err.devboxCodexConsentSession = body.devbox_codex_consent_session;
        if (body && body.running_session) err.runningSession = body.running_session;
        // POST /messages: stopped (nothing written or sent; the page resumes
        // it and sends again), or just resumed but not up to take it in time.
        if (body && body.stopped) err.stopped = true;
        if (body && body.confirm_required) { err.confirmRequired = body.confirm_required; err.confirmNames = body.names; }    // POST /share, /switch (share.js)
        if (body && body.to_text) err.askToText = true;     // the card became words (chat.js sendLate)
        if (body && body.not_ready) err.notReadyWait = body.wait;
        throw err;
      }
      return r.json();
    });
    // a change started by a press: that button 処理中 till it ends (the deployment notes)
    if (method !== "GET") ui.busyPressed(done);
    return done;
  }

  // ---- Passkey unlock (the design notes, the design notes, the design notes) ------------
  //
  // host/root actions (a host-shell/root-shell session, sending into one,
  // Claude-auth login/logout at scope host/root, "全員" Kill Chrome) are
  // gated behind a 15-minute passkey-authenticated window that aiza-unlockd
  // (root) owns. aiza-backend only relays the WebAuthn ceremony over
  // /unlock/* and never itself decides whether an assertion is valid (see
  // aiza-backend's _unlockd_call/require_unlock_if_outside_sandbox) -- so
  // neither does this file: every response from those routes is examined
  // only for its own "ok" field, never trusted beyond that.

  // WebAuthn's binary fields (challenge, credential ids, signatures, ...)
  // travel over JSON as base64url text (fido2's own `dict(options)`
  // encoding), but navigator.
  // credentials.{create,get}() need real ArrayBuffers, and their result
  // needs to go back the other way. Both conversions are notoriously easy
  // to get subtly wrong (padding, +/ vs -_, sign confusion between which
  // direction is "url" and which is "standard") -- silent WebAuthn failures
  // trace back to exactly this more often than to anything cryptographic.
  function b64urlToBuf(s) {
    const pad = "=".repeat((4 - (s.length % 4)) % 4);
    const base64 = (s + pad).replace(/-/g, "+").replace(/_/g, "/");
    const raw = atob(base64);
    const buf = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) buf[i] = raw.charCodeAt(i);
    return buf.buffer;
  }

  function bufToB64url(buf) {
    const bytes = new Uint8Array(buf);
    let str = "";
    for (const b of bytes) str += String.fromCharCode(b);
    return btoa(str).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  // begin-assertion's wire "options" -> PublicKeyCredentialRequestOptions.
  // Only `challenge` and each allowCredentials[].id are binary; everything
  // else (rpId, userVerification, timeout, ...) is already the right JS
  // shape (fido2's dict() uses the same camelCase field names the Web
  // Authentication API does) and is spread through unchanged.
  //
  // NOTE the unwrap below: fido2 2.2.1's authenticate_begin() returns a
  // *CredentialRequestOptions*, so dict() of it is the outer
  // {"publicKey": {...}} wrapper, NOT the inner
  // PublicKeyCredentialRequestOptions. Unwrapping here (rather than at the
  // call site) keeps `credentials.get({publicKey: requestOptionsFromWire(
  // ...)})` from double-wrapping it. Getting this wrong stays silent until
  // b64urlToBuf(undefined) reaches atob and throws "Cannot read properties
  // of undefined (reading 'length')" -- which is what the registration side
  // of this same pair actually hit on the first real attempt (2026-08-30).
  // The `|| wire` fallback keeps this working if some future fido2 hands
  // back the inner object instead.
  function requestOptionsFromWire(wire) {
    const o = wire.publicKey || wire;
    return {
      ...o,
      challenge: b64urlToBuf(o.challenge),
      allowCredentials: (o.allowCredentials || []).map((c) => ({ ...c, id: b64urlToBuf(c.id) })),
    };
  }

  // The reverse direction: a PublicKeyCredential (assertion) -> the JSON
  // shape aiza-unlockd's fido2 2.2.1 AuthenticationResponse.from_dict()
  // expects, which is WebAuthn L3's own PublicKeyCredential.toJSON() shape
  // (aiza-unlockd's finish-assertion parsing was built
  // against exactly that shape). Preferring the browser's own .toJSON() when it
  // exists means this never has to guess at a field this browser adds later
  // (extension outputs, authenticatorAttachment); the manual fallback below
  // is only for a browser old enough not to have it yet (Safari added it
  // late).
  function credentialToJSON(cred) {
    if (typeof cred.toJSON === "function") return cred.toJSON();
    const r = cred.response;
    return {
      id: cred.id,
      rawId: bufToB64url(cred.rawId),
      type: cred.type,
      authenticatorAttachment: cred.authenticatorAttachment || undefined,
      response: {
        clientDataJSON: bufToB64url(r.clientDataJSON),
        authenticatorData: bufToB64url(r.authenticatorData),
        signature: bufToB64url(r.signature),
        userHandle: r.userHandle ? bufToB64url(r.userHandle) : undefined,
      },
      clientExtensionResults: cred.getClientExtensionResults ? cred.getClientExtensionResults() : {},
    };
  }

  // Runs the WebAuthn assertion ceremony end to end: ask aiza-backend (which
  // asks aiza-unlockd) for a challenge, ask the platform authenticator for a
  // signature, hand that back for verification. Throws a user-showable
  // Error on any failure -- an unsupported browser, no registered
  // credential, a cancelled/failed biometric prompt, or a rejected
  // assertion (bad origin/RP ID/UV/signCount, all checked server-side only
  // -- see aiza-unlockd's verb_finish_assertion).
  //
  // `tier` ("for root, root-tier credentials
  // only; for host, all of them") is passed straight through to
  // begin-assertion, unexamined -- this file does not decide which
  // credentials are eligible for which tier, aiza-unlockd does, both when
  // building allowCredentials (so the right key gets prompted for) and
  // again, authoritatively, when verifying the assertion (see that
  // program's own module docstring for why the second check is the one
  // that actually matters). Defaults to "root" when no caller supplies one
  // (e.g. a future direct call to this function): asking for the stronger
  // tier when unsure is the fail-closed choice, matching aiza-backend's own
  // _tier_for_location() default for an unrecognized location.
  // navigator.credentials.get()/create() only ever allow ONE outstanding
  // call per browsing context -- a second call while the first is still
  // pending throws "OperationError: A request is already pending" instead
  // of anything user-showable. Reported live 2026-09-17: the unlock
  // banner's own click handler already disables its button while in
  // flight, but nothing stopped a *different* concurrent caller (e.g.
  // withUnlockRetry() reacting to some other action's 403 at the same
  // moment) from starting a second ceremony. _unlockInFlight tracks the
  // one actually running so a second caller piggybacks on it instead of
  // racing it -- unless that one is host-tier and this caller needs root
  // (host-tier succeeding would not actually satisfy a root request), in
  // which case this waits for it to settle first, then runs its own.
  let _unlockInFlight = null; // {tier, promise} | null

  async function ensureUnlocked(tier) {
    tier = tier === "host" ? "host" : "root";
    if (_unlockInFlight) {
      if (_unlockInFlight.tier === "root" || _unlockInFlight.tier === tier) {
        return _unlockInFlight.promise;
      }
      try {
        await _unlockInFlight.promise;
      } catch (e) {
        // Its own caller already surfaces this failure; this caller still
        // needs root, so fall through and try its own ceremony below.
      }
    }
    const promise = (async () => {
      if (!window.PublicKeyCredential) {
        throw new Error(t("api.browser_does_not_support_passkeys"));
      }
      const begin = await api("/unlock/begin-assertion", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tier }),
      });
      if (!begin.ok) throw new Error(begin.error || t("common.could_not_start_authentication"));
      let cred;
      try {
        cred = await navigator.credentials.get({ publicKey: requestOptionsFromWire(begin.options) });
      } catch (e) {
        throw new Error(t("api.biometric_authentication_cancelled_or", { err: e.message }));
      }
      const finish = await api("/unlock/finish-assertion", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ credential: credentialToJSON(cred) }),
      });
      if (!finish.ok) throw new Error(finish.error || t("common.authentication_failed"));
      updateUnlockBadge({ unlocked: true, expires_at: finish.expires_at, tier: finish.tier });
      window.dispatchEvent(new Event("aiza-window-open"));   // (also when the page had not yet seen it close)
      return finish.expires_at;
    })();
    _unlockInFlight = { tier, promise };
    try {
      return await promise;
    } finally {
      if (_unlockInFlight && _unlockInFlight.promise === promise) _unlockInFlight = null;
    }
  }

  // Wraps any api() call that might hit aiza-backend's require_unlock_if_
  // outside_sandbox() gate: on a 403 carrying unlock_required, runs the
  // passkey ceremony -- for the tier the 403 itself named (e.unlockTier,
  // see api()'s own comment) -- and retries the
  // *same* action exactly once. Any other failure (including a second
  // unlock_required -- shouldn't happen right after a fresh unlock, but not
  // specially looped on if it does) is rethrown to the caller exactly as if
  // this wrapper weren't there.
  // 送る印 (2026-12-01, the user): one id per send,
  // the same on every try of that send (the passkey retry, the resume after a
  // 409 stopped). The backend types a text in once per id, so a send that
  // reaches it twice (a retry somewhere on the way) goes in only once.
  function newSendId() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 12);
  }

  async function withUnlockRetry(fn) {
    try {
      return await fn();
    } catch (e) {
      if (!e.unlockRequired) throw e;
      try {
        await ensureUnlocked(e.unlockTier);
      } catch (u) {
        // The passkey was refused or failed: nothing was sent (a card's
        // answer stays on the card, the deployment notes).
        u.unlockFailed = true;
        throw u;
      }
      return await fn();
    }
  }

  // ---- persistent "unlocked" indicator ------------------------------------
  //
  // Built entirely here rather than in index.html: this task's working copy
  // is app.js alone, so the badge/lock control is a plain DOM node created
  // and appended at load time instead of a pre-existing element looked up
  // by id, the same way e.g. addSshAuthRow()'s rows are built. Appended
  // into #top-header specifically because that element is already shown on
  // the session list and hidden in the full-screen chat view as a matched
  // pair (see the topHeaderEl.style.display toggles in openSession/
  // closeSession) -- this rides along with that existing visibility
  // instead of needing its own.
  const unlockBadgeEl = document.createElement("button");
  unlockBadgeEl.type = "button";
  unlockBadgeEl.hidden = true;
  // font-size is up from the 0.75rem this used while it rendered a text
  // countdown: the label is now a single glyph, and it is also the tap
  // target for locking, so it needs to stay comfortably tappable on a
  // phone rather than shrinking to the size of the text it replaced.
  unlockBadgeEl.className = "unlock-badge";   // style.css
  // align-self: #top-header stretches its children to the tabs' height
  // (align-items: stretch, 2026-11-25), which made this badge as tall as the
  // header (2026-11-27, the user).
  topHeaderEl.appendChild(unlockBadgeEl);

  let unlockExpiresAt = null; // epoch seconds while unlocked, else null
  let unlockTier = null; // "host"/"root" while unlocked, else null
  // Copies of what the user is writing, in this tab's sessionStorage (chat.js: a card's half-made answer
  // with its question, a pressed one; compose.js: the box's words from a card), under
  // "<what>:<owner>:<session>[:...]". Those of a host, root or Email session are there only while its
  // passkey window is open, and go when it closes (the leak review, 2026-12-24): COPY_TIERS says which.
  const COPY_TIERS = "aiza-copy-tiers";
  const copyOpen = (tier) => unlockStatusKnown && (tier === "root" ? unlockTier === "root" : !!unlockTier)
    && unlockExpiresAt * 1000 > Date.now();
  // null: a session with no window. One this page does not know counts as root's.
  function copyTier(key) {
    const [, owner, sid] = key.split(":");
    const place = ui.placeOf(sid, owner, chatNow.id === sid && (chatNow.owner || "") === owner ? chatNow.meta : null);
    return !place || place === "root" ? "root" : place === "host" || place === "mail" ? "host" : null;
  }
  const copyTiers = () => { try { return JSON.parse(sessionStorage.getItem(COPY_TIERS)) || {}; } catch (e) { return {}; } };
  // There, but its window is not known to be open (a page just read again, before the first answer): not
  // shown and not dropped until that is known ("aiza-copies-open", or dropClosedCopies).
  const copyWaits = (key) => { const tier = copyTiers()[key]; return !!tier && !copyOpen(tier); };
  const copyGet = (key) => { try { return copyWaits(key) ? null : sessionStorage.getItem(key); } catch (e) { return null; } };
  function copyDrop(key) {
    try {
      sessionStorage.removeItem(key);
      const tiers = copyTiers();
      if (key in tiers) { delete tiers[key]; sessionStorage.setItem(COPY_TIERS, JSON.stringify(tiers)); }
    } catch (e) { /* private mode */ }
  }
  // false: not kept (its window is closed, or the browser keeps nothing)
  function copyKeep(key, text) {
    const tier = copyTier(key);
    if (copiesOver || copyWaits(key) || (tier && !copyOpen(tier))) return false;     // (never over one that waits)
    try {
      if (tier) sessionStorage.setItem(COPY_TIERS, JSON.stringify({ ...copyTiers(), [key]: tier }));
      sessionStorage.setItem(key, text);
      return true;
    } catch (e) { return false; }
  }
  // Logging out: none stays, and none is written while the page goes away.
  let copiesOver = false;
  function copiesEnd() {
    copiesOver = true;
    try {
      for (const k of Object.keys(sessionStorage)) if (/^aiza-(ask|box)-/.test(k) || k === COPY_TIERS) sessionStorage.removeItem(k);
    } catch (e) { /* private mode */ }
  }
  ui.copies = { get: copyGet, keep: copyKeep, drop: copyDrop, tiers: copyTiers, waits: copyWaits, end: copiesEnd };
  function dropClosedCopies() {
    if (!unlockStatusKnown) return;
    for (const [key, tier] of Object.entries(copyTiers())) if (!copyOpen(tier)) copyDrop(key);
  }
  let pendingUnlockTier = null; // tier #unlock-notice-btn should ask for, set by updateUnlockNotice()
  // False until the first /unlock/status answer (2026-11-21, the user). A reload opens the session from the URL before that
  // answer arrives, and an unknown window must not count as a closed one.
  let unlockStatusKnown = false;
  // The last status poll got no answer (pollUnlockStatus): the window is shown as last known, no passkey asked.
  let unlockWaiting = false;
  let windowEndTold = false;   // its time ran out while no poll was answered: said once

  // 2026-09-11, at the user's request (see #unlock-notice's own comment in
  // index.html for the full story): reading a session's history/live events
  // was never gated on the unlock window (aiza-backend's
  // require_unlock_if_outside_sandbox is only in the write-side action
  // list), so a host/root session whose window closed just went quiet with
  // no explanation -- the small header badge disappearing was the only
  // sign, easy to miss, and nothing ever prompted a re-unlock. This runs
  // from the same places updateUnlockBadge() already runs (the 5s poll, and
  // immediately after a fresh unlock) so the banner and the badge are
  // always in sync with each other and appear/disappear together.
  function updateUnlockNotice() {
    const location = chatNow.meta && chatNow.meta.tmux_location;
    const tier = location === "root" ? "root" : location === "host" ? "host" : null;
    // No tier needed (container/ssh:/no session open), or the session has
    // already ended -- nothing further can arrive for it either way, so a
    // closed window has nothing to catch up on.
    // A read-only share needs no window (the deployment notes).
    if (!tier || !chatNow.meta.alive || currentShareMode === "read" || !unlockStatusKnown || unlockWaiting) {
      unlockNoticeEl.hidden = true;
      return;
    }
    const satisfied = tier === "root" ? unlockTier === "root" : !!unlockTier;
    pendingUnlockTier = tier;
    unlockNoticeEl.hidden = satisfied;
    if (satisfied) return;
    autoAskPasskey(`notice:${chatNow.id}:${tier}`, () => ensureUnlocked(tier),
      unlockNoticeBtnEl, () => !unlockNoticeEl.hidden);
  }

  // Ask for the passkey without waiting for a button (2026-11-17, the user), wherever a screen needs the window
  // and would otherwise only offer a button: the 🔒 banner in the chat, the
  // locked rows' bar above the list, a locked history. Once per `key` until
  // the window opens again (updateUnlockBadge clears them), and only while
  // this page is the one in front -- a hidden tab asking would pop a prompt
  // over whatever the user is doing; not in front yet, the next call (the 5s
  // poll, the next list refresh) tries again.
  // A browser may refuse a request no tap started, at once and without a
  // prompt (Safari can; seen on Edge for Windows too): then nothing is shown
  // as an error, `btn` says a tap anywhere will do, and the next tap anywhere
  // on the page asks -- once, and a tap, not a key, so typing is never cut
  // off by a prompt. A prompt the user saw and cancelled takes longer than
  // that and is left alone.
  const autoAskedKeys = new Set();
  let autoAskTap = null; // {run, btn, stillNeeded} waiting for the next tap

  function autoAskPasskey(key, run, btn, stillNeeded) {
    if (autoAskedKeys.has(key)) return;
    if (document.visibilityState !== "visible" || !document.hasFocus()) return;
    autoAskedKeys.add(key);
    const started = Date.now();
    run().catch((e) => {
      if (Date.now() - started >= 3000 || !stillNeeded()) return;
      if (btn) {
        if (!btn.dataset.label) btn.dataset.label = btn.textContent;
        window.aizaIcons.setLabel(btn, t("api.unlock_tap_anywhere_ask"));
        btn.title = t("api.browser_did_not_show_passkey", { err: (e && e.message) || "" });
      }
      autoAskTap = { run, btn, stillNeeded };
    });
  }

  function clearAutoAskTap() {
    const w = autoAskTap;
    autoAskTap = null;
    if (w && w.btn && w.btn.dataset.label) {
      window.aizaIcons.setLabel(w.btn, w.btn.dataset.label);
      w.btn.title = "";
      delete w.btn.dataset.label;
    }
    return w;
  }

  document.addEventListener("pointerup", (ev) => {
    if (!autoAskTap) return;
    const w = clearAutoAskTap();
    // A tap on the button itself runs the button's own handler instead.
    if ((w.btn && w.btn.contains(ev.target)) || !w.stillNeeded()) return;
    w.run().catch(() => {});
  }, true);

  async function runUnlockNotice() {
    if (unlockNoticeBtnEl.getAttribute("aria-busy") === "true") return;
    // 処理中 through the passkey (the deployment notes). ensureUnlocked() already calls
    // updateUnlockBadge() -> updateUnlockNotice() on success, so the banner hides itself.
    await ui.busy(unlockNoticeBtnEl, () => ensureUnlocked(pendingUnlockTier || "root")).catch(() => {});
  }

  unlockNoticeBtnEl.addEventListener("click", () => runUnlockNotice());

  function renderUnlockBadge() {
    if (unlockExpiresAt == null) {
      unlockBadgeEl.hidden = true;
      return;
    }
    unlockBadgeEl.hidden = false;
    // Icon only (2026-08-31, at the user's request). The remaining-time
    // countdown this used to render stopped carrying information once
    // _sweeper() began auto-extending every open window:
    // a window that is open at all is simply pushed
    // back to the full UNLOCK_TTL on every 5s sweep, so the number sat at
    // ~15:00 and only ever moved in the last moments before the 2-hour
    // absolute cap. What still matters -- and all this badge now says --
    // is the binary "a window is open, tap to close it".
    //
    // The tier is now the icon itself (2026-08-31, follow-up to the
    // icon-only change above), not just the tooltip: a host-tier window
    // does NOT authorise root, and that distinction is
    // exactly the kind of thing a glance at the header should convey
    // without requiring a tap or a hover a touchscreen doesn't have.
    // 🔓 (open padlock) for root -- the strongest tier, authorises host
    // too. 🔑 (key) for host-only -- open, but not the same as 🔓.
    const label = unlockTier === "root" ? "root/host" : "host";
    unlockBadgeEl.title = t("api.label_unlocked_tap_lock_now", { label });
    unlockBadgeEl.setAttribute("aria-label", t("api.unlock_badge_label", { label }));   // (its name in ⋯; the title is its tip)
    const badge = unlockTier === "root" ? "🔓" : "🔑";
    window.aizaIcons.setLabel(unlockBadgeEl, unlockWaiting ? badge + "⏳" : badge);
    if (unlockWaiting) {
      unlockBadgeEl.title = t("api.unlock_waiting_connection");
    }
  }

  // status is either GET /unlock/status's own reply ({"ok", "unlocked",
  // "expires_at", "tier"}) or null/anything falsy -- both "ok:false"
  // (locked, or aiza-unlockd unreachable) and "no answer at all" render the
  // same way: no badge. Called both by the poll below and by
  // ensureUnlocked() right after a fresh unlock, so the badge appears
  // immediately rather than waiting for the next 5s tick.
  function updateUnlockBadge(status) {
    const usable = copyOpen("host");
    unlockStatusKnown = true;
    const wasOpen = !!unlockTier;
    const wasRoot = unlockTier === "root";
    unlockExpiresAt = status && status.unlocked ? status.expires_at : null;
    unlockTier = status && status.unlocked ? status.tier : null;
    if (wasRoot && unlockTier !== "root") window.dispatchEvent(new Event("aiza-root-locked"));
    // closed, or no longer root's: what is on the page from behind it goes (search.js)
    if ((wasOpen && !unlockTier) || (wasRoot && unlockTier !== "root")) window.dispatchEvent(new Event("aiza-window-closed"));
    windowEndTold = false;
    // Closed again: each screen may ask once more. Not on opening (it used
    // to be): a screen still locked after a passkey that worked -- another
    // tier, or the server not yet agreeing -- then asked again at once, and
    // again after that, without end (2026-11-24, seen in the page tests).
    if (wasOpen && !unlockTier) {
      autoAskedKeys.clear();
      clearAutoAskTap();
    }
    dropClosedCopies();
    if (!usable && copyOpen("host")) {
      window.dispatchEvent(new Event("aiza-copies-open"));
      window.dispatchEvent(new Event("aiza-window-open"));   // the open chat's events go on (chat.js)
    }
    renderUnlockBadge();
    updateUnlockNotice();
  }

  // GET, and always the read-only `status` verb all the way down to
  // aiza-unlockd -- never `touch` -- so that this badge's own polling can
  // never be the thing keeping a window open (a persistent *display* of the
  // remaining time is wanted, not an extension every time someone looks at it).
  // Only aiza-unlockd's own answer ({ok: true, unlocked}) opens or closes the window here. No answer
  // -- the network dropped (on a train, 2026-12-08: one lost poll closed the window on the page and a
  // passkey prompt popped while the window was still open), a 5xx, or unlockd itself not reached -- keeps
  // what was last known, says 「つながりを待っています」 on the badge and asks for no passkey, and the
  // next poll that gets an answer goes on from there. The window's 2-hour cap and its closing stay the
  // server's: a window that closed meanwhile is shown closed at the first answer.
  async function pollUnlockStatus() {
    const r = await api("/unlock/status").catch(() => null);
    if (!(r && r.ok === true && typeof r.unlocked === "boolean")) {
      if (!unlockWaiting) {
        unlockWaiting = true;
        renderUnlockBadge();
      }
      dropClosedCopies();       // past the time last told, with no newer answer
      if (unlockTier && !copyOpen("host") && !windowEndTold) {
        windowEndTold = true;
        window.dispatchEvent(new Event("aiza-window-closed"));
      }
      return;
    }
    unlockWaiting = false;
    updateUnlockBadge(r);
  }

  unlockBadgeEl.addEventListener("click", async () => {
    if (!(await ui.confirm(t("api.lock_root_host_now")))) return;
    await api("/unlock/lock", { method: "POST" }).catch(() => {});
    await pollUnlockStatus();
  });

  function initUnlockUI() {
    pollUnlockStatus();
    // 5s: frequent enough that the badge disappears promptly when the
    // window closes from elsewhere (another tab, `aiza-passkey lock`, the
    // absolute cap), cheap enough to run forever while locked -- `status` is one local
    // Unix-socket round trip inside aiza-backend, no WebAuthn or network of
    // its own involved.
    setInterval(pollUnlockStatus, 5000);
    // No second, faster timer any more: with the countdown gone (see
    // renderUnlockBadge) there is nothing to tick between polls -- the
    // badge only ever changes when the window itself opens or closes, and
    // this poll is what learns that.
  }

  // /sessions/<id><suffix> for one's own session, or
  // /shared/<owner>/sessions/<id><suffix> when viewing someone else's --
  // every per-session call goes through one of these two so opening a
  // shared session doesn't need its own copy of each action.
  function sessionPath(sessionId, suffix, owner) {
    return owner
      ? `/shared/${encodeURIComponent(owner)}/sessions/${sessionId}${suffix}`
      : `/sessions/${sessionId}${suffix}`;
  }

  function sessionApiUrl(sessionId, suffix, owner) {
    return `${window.aizaBase}/agents/api${sessionPath(sessionId, suffix, owner)}`;
  }

  function fmtTime(ts) {
    const d = new Date(ts * 1000);
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }

  // Resumable conversations can be weeks old, so unlike fmtTime the date
  // matters -- it's often the only thing distinguishing two of them.
  function fmtDateTime(ts) {
    const d = new Date(ts * 1000);
    return d.toLocaleString([], { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
  }

  // Where a claude session was started, shown in the list because two
  // conversations with the same preset and label are otherwise
  // indistinguishable. meta.cwd is an absolute path; the part under
  // ~/sandhome is the part that carries information -- or, for a
  // drives-capable ssh machine's Claude preset, a posix
  // MSYS2 path ("/d/Projects"), shown Windows-style via mountPathLabel().
  function cwdSuffix(s) {
    if (!s.cwd) return "";
    if (/^\/[a-z](\/.*)?$/.test(s.cwd)) return ` &middot; ${escapeHtml(mountPathLabel(s.cwd))}`;
    const rel = s.cwd.replace(/^.*\/sandhome(\/|$)/, "");
    return rel ? ` &middot; ${escapeHtml(rel)}` : "";
  }
  // The same, leading the meta line now that the preset's name is gone.
  function cwdPrefix(s) {
    const x = cwdSuffix(s);
    return x ? x.replace(/^ &middot; /, "") + " &middot; " : "";
  }

  // 🔑 パスキー (the deployment notes, 2026-12-15): register a host passkey for this device from the web. The
  // first one while aiza-unlockd says the first-key window is open (no passkey yet, the day after the
  // account was made; a fresh Google login asked by the backend); more after a passkey check here
  // (ensureUnlocked runs the ceremony again; unlockd wants it with this browser's key just now). Then the
  // ordinary registration page with the one-use token. The root tier is never offered here.
  (function passkeyWebCard() {
    const card = document.getElementById("passkey-web-card");
    if (!card) return;
    const el = (tag, text, cls) => {
      const e = document.createElement(tag);
      if (text != null) e.textContent = text;
      if (cls) e.className = cls;
      return e;
    };
    // An added key: its own passkey check, bound to this purpose (監査) -- the token comes in that
    // check's answer and nowhere else.
    async function addToken() {
      if (!window.PublicKeyCredential) throw new Error(t("api.browser_does_not_support_passkeys"));
      const begin = await api("/unlock/begin-assertion", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tier: "host", purpose: "web-registration" }),
      });
      if (!begin.ok) throw new Error(begin.error || t("common.could_not_start_authentication"));
      let cred;
      try {
        cred = await navigator.credentials.get({ publicKey: requestOptionsFromWire(begin.options) });
      } catch (e) {
        throw new Error(t("api.biometric_authentication_cancelled_or", { err: e.message }));
      }
      const finish = await api("/unlock/finish-assertion", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ credential: credentialToJSON(cred) }),
      });
      if (!finish.ok) throw new Error(finish.error || t("common.authentication_failed"));
      updateUnlockBadge({ unlocked: true, expires_at: finish.expires_at, tier: finish.tier });
      if (typeof finish.registration_token !== "string") throw new Error(t("passkey_web.not_open"));
      return finish.registration_token;
    }
    async function go(mode, button) {
      button.disabled = true;
      try {
        let token;
        if (mode === "first") {
          const got = await api("/unlock/web-registration-token", {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mode }),
          });
          if (!got || !got.ok || typeof got.token !== "string") throw new Error(t("passkey_web.first_refused"));
          token = got.token;
        } else token = await addToken();
        const me = ((await api("/me").catch(() => null)) || {}).username || "";
        // the token in the fragment (監査): in no server log, gone from the address bar on arrival
        location.href = window.aizaBase + "/agents/passkey/register?user=" + encodeURIComponent(me)
          + "#token=" + encodeURIComponent(token);
      } catch (e) {
        const msg = e && e.httpStatus === 403 && mode === "first" ? t("passkey_web.relogin") : (e && e.message) || t("passkey_web.not_open");
        ui.toast(msg, { error: true });
        button.disabled = false;
      }
    }
    async function draw() {
      let first = false;
      try { first = ((await api("/unlock/web-registration")) || {}).first_key === true; } catch (e) { first = false; }
      const out = [];
      if (first) {
        out.push(el("div", t("passkey_web.first_note"), "set-note"));
        const b = el("button", t("passkey_web.first"), "auth-btn passkey-web-first btn btn-outline btn-sm");
        b.type = "button";
        b.addEventListener("click", () => go("first", b));
        out.push(b);
      }
      out.push(el("div", t("passkey_web.add_note"), "set-note"));
      const add = el("button", t("passkey_web.add"), "auth-btn passkey-web-add btn btn-outline btn-sm");
      add.type = "button";
      add.addEventListener("click", () => go("add", add));
      out.push(add);
      card.replaceChildren(...out);
    }
    void draw();
    window.addEventListener("aiza-route", () => { if (!document.hidden) void draw(); });
  })();
