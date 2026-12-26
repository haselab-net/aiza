// One session's chat (the chat page): the events drawn as bubbles (markdown, tables,
// code, links, attachments, questions, tools), the screen, the agents pane, the
// history paging, jumping to a message, and opening / closing a session.
//
// One of the page's own scripts (the deployment notes): one global scope
// with the others, loaded after page.js and before app.js. What runs here at
// load uses only this file and the earlier ones. Moved out of app.js
// 2026-11-24; the indentation is app.js's.
"use strict";

  // This file's own elements of the page (only it uses them; from page.js, 2026-11-24).
  const { ICON: chatIcon, ic: chatIc, icHTML: chatIcHTML, labelNodes: chatLabelNodes, setLabel: setChatLabel } = window.aizaIcons;
  ui.drawChatLabel = (meta) => {
    chatLabelEl.replaceChildren(chatLabelNodes(typeIcon(meta) + screenBadge(meta)), meta.label);
  };
  const composerEl = document.getElementById("composer");
  const chatOwnerBadgeEl = document.getElementById("chat-owner-badge");
  const keyToolbarEl = document.getElementById("key-toolbar");
  const screenBtn = document.getElementById("screen-btn");
  const screenWrapEl = document.getElementById("screen-wrap");
  const screenPaneEl = document.getElementById("screen-pane");
  const screenLiveBtnEl = document.getElementById("screen-live-btn");
  const agentsBtn = document.getElementById("agents-btn");
  const agentsPaneEl = document.getElementById("agents-pane");

  // The open session (the deployment notes: a variable is assigned only in
  // the file that declares it): set by openSession / closeSession here; the
  // other files read them, and change them through this file's functions.
  let currentSessionId = null;
  let currentPreset = null;
  // The full meta object for the currently-open session, kept alongside the
  // individual current* fields above (which predate this) specifically so
  // updateUnlockNotice() can read tmux_location/alive without plumbing them
  // through as separate globals of their own. null while on the session list.
  let currentSessionMeta = null;
  // Username of the session's owner when it's someone else's session opened
  // via sharing; null for a session that is the current
  // user's own. sessionPath()/sessionApiUrl() key off this to route every
  // per-session call through /shared/<owner>/... instead of the normal
  // /sessions/... path.
  let currentOwner = null;
  // What the other scripts read about the open session (the deployment notes,
  // 2026-11-24): this one entry instead of the variables themselves. Only read
  // there; the session is opened and closed through open() / close().
  let composerResponding = false;
  function setComposerResponding(value) {
    composerResponding = value;
    ui.drawComposerAction();
  }
  const chatNow = {
    // (send_only: a co-worker of an Email 会話だけ chat only sends text -- no ⏹)
    get responding() { return composerResponding && !openAskCard() && !currentSessionMeta?.send_only; },
    get id() { return currentSessionId; },
    get preset() { return currentPreset; },
    get meta() { return currentSessionMeta; },
    get owner() { return currentOwner; },
    open: (...a) => openSession(...a),
    close: () => closeSession(),
  };
  // Set just before opening a "claude-login*" session from the auth page's
  // ログイン button, so closeSession() knows to return there instead of the
  // session list (the chat view's own edge-swipe-right-to-go-back gesture,
  // aiza's usual entry point, is unaffected -- it always goes through this
  // same closeSession()).
  let sessionOpenedFromAuth = false;
  // Set once the open login session (claude-login* / codex-login*) has ended:
  // there is nothing left to do in it, so any tap in the chat view goes back
  // (2026-10-17, user request).
  let tapToLeave = false;
  const isLoginPreset = (p) => /^(claude|codex)-login/.test(String(p || ""));
  let currentEventSource = null;
  // The bubble currently showing an "attach"-preset session's still-changing
  // tail line (see the live_tail case in renderEvent) -- updated in place on
  // each new live_tail event instead of appending a fresh bubble every poll.
  // Reset to null on any other event type, so the *next* live_tail starts a
  // new bubble rather than resuming a now-stale one.
  let liveBubbleEl = null;
  // The open chat's events ended with the passkey window: how to go on once it is open again, or null.
  // (2026-12-26, the desk: a chat left open over the window's end took texts, and showed neither them nor
  // the answers till the page was read again -- a tap on it in the list left it as it was, too.)
  let eventsShut = null;
  // The open session's live events stop (also when the login is lost, page.js).
  function stopSessionEvents() {
    eventsShut = null;
    if (currentEventSource) currentEventSource.close();
    currentEventSource = null;
  }
  // The settings page's ログイン opens its login session: closing it goes back there.
  function openSessionFromAuth(meta) {
    sessionOpenedFromAuth = true;
    openSession(meta);
  }

  // Auto-scroll only while the reader is already at (or near) the bottom
  // (2026-10-05, at the user's request). Scrolled up to read something, new output no longer
  // yanks the view down -- the "↓ 新着" button appears instead and takes
  // them there on tap. Must be read BEFORE appending, since the append
  // itself changes scrollHeight.
  const NEAR_BOTTOM_PX = 80;
  const newMsgBtnEl = document.getElementById("new-msg-btn");
  function chatNearBottom() {
    return messagesEl.scrollHeight - messagesEl.scrollTop - messagesEl.clientHeight < NEAR_BOTTOM_PX;
  }
  function scrollChatToBottom() {
    messagesEl.scrollTop = messagesEl.scrollHeight;
    hideNewMsgBtn();
  }
  // follow: chatNearBottom() as measured before the append.
  function afterChatAppend(follow) {
    if (follow) scrollChatToBottom();
    else if (chatNearBottom()) hideNewMsgBtn(); // live output can shrink in place without a scroll
    else showNewMsgBtn(cardBtnTarget && cardBtnTarget.isConnected && !cardBtnTarget.classList.contains("done") ? cardBtnTarget : null);
  }

  // A card's explanation before the card (the deployment notes, 2026-11-30, the
  // user). Opened at the bottom, a long
  // explanation left only its tail above the card; now, when Claude's last
  // words before an open card (past its tool lines) and the card do not fit
  // on the screen together, the chat is shown from the head of those words,
  // and the ↓ button reads 「↓ カードへ」 and goes to the card.
  let cardBtnTarget = null;
  function showNewMsgBtn(card) {
    if (!currentSessionId || ui.get().page !== "chat") return;
    if (!newMsgBtnEl.classList.contains("visible")) {
      changedMessages.observe(messagesEl, {childList:true, subtree:true, characterData:true, attributes:true, attributeFilter:["class", "hidden", "open"]});
      resizedMessages?.observe(messagesEl);
    }
    cardBtnTarget = card;
    setChatLabel(newMsgBtnEl, card ? t("chat.to_card") : t("common.new"));
    newMsgBtnEl.classList.add("visible");
  }
  function hideNewMsgBtn() {
    changedMessages.disconnect();
    resizedMessages?.disconnect();
    cardBtnTarget = null;
    newMsgBtnEl.classList.remove("visible");
    setChatLabel(newMsgBtnEl, t("common.new"));
  }
  function openAskCard() {
    return [...messagesEl.querySelectorAll(".bubble.ask:not(.done):not(.sent)")].pop() || null;
  }
  // The chat box's words to the open question card, as its その他 (the card's
  // takeText); false when no question card here takes them (compose.js).
  function askTakeText(text) {
    const card = openAskCard();
    return !!(card && typeof card.takeText === "function" && card.takeText(text));
  }
  // Whether the open question card holds a half-made answer; null with no such card (todo.js reportChatView).
  ui.askDraft = () => {
    const cards = [...messagesEl.querySelectorAll(".bubble.ask:not(.done):not(.sent)")].filter((c) => c.hasDraft);
    return cards.length ? cards.some((c) => c.hasDraft()) : null;
  };
  function askExplanation(card) {
    for (let el = card.previousElementSibling; el; el = el.previousElementSibling) {
      const c = el.classList;
      if (c.contains("toolline") || c.contains("toolgroup") || c.contains("thought") || c.contains("thinking")) continue;
      return c.contains("bubble") && c.contains("agent") && !c.contains("live") ? el : null;
    }
    return null;
  }
  function cardInView(card) {
    const box = messagesEl.getBoundingClientRect(), r = card.getBoundingClientRect();
    return r.top < box.bottom - 48 && r.bottom > box.top;
  }
  // true: shown from the explanation's head (it and the card are taller than the chat).
  function showCardExplained(card) {
    const head = card && askExplanation(card);
    if (!head) return false;
    const top = head.getBoundingClientRect().top, bottom = card.getBoundingClientRect().bottom;
    if (bottom - top <= messagesEl.clientHeight) return false;
    messagesEl.scrollTop += top - messagesEl.getBoundingClientRect().top - 8;
    showNewMsgBtn(card);
    return true;
  }
  newMsgBtnEl.addEventListener("click", () => {
    const card = cardBtnTarget;
    if (!card || !card.isConnected) { scrollChatToBottom(); return; }
    card.scrollIntoView({ block: card.offsetHeight <= messagesEl.clientHeight ? "end" : "start" });
    hideNewMsgBtn();
  });
  // A folded bubble or a taller viewport can expose the end without firing scroll.
  function checkNewMessagePosition() {
    if (!newMsgBtnEl.classList.contains("visible") || !messagesEl.clientHeight) return;
    if (chatNearBottom() || (cardBtnTarget && (!cardBtnTarget.isConnected || cardInView(cardBtnTarget)))) hideNewMsgBtn();
  }
  const changedMessages = new MutationObserver(checkNewMessagePosition);
  const resizedMessages = window.ResizeObserver ? new ResizeObserver(checkNewMessagePosition) : null;
  messagesEl.addEventListener("scroll", checkNewMessagePosition);
  messagesEl.addEventListener("transitionend", checkNewMessagePosition);

  function addThinkingIndicator() {
    removeThinkingIndicator();
    const div = document.createElement("div");
    div.className = "bubble agent thinking";
    div.id = "thinking-indicator";
    div.textContent = t("chat.thinking");
    const follow = chatNearBottom();
    bottomInsert(div);
    if (follow) scrollChatToBottom();
  }

  function removeThinkingIndicator() {
    const el = document.getElementById("thinking-indicator");
    if (el) el.remove();
  }

  // Fills an element with text, turning bare http(s) URLs into real links.
  // Built from text nodes, anchors and <strong> rather than innerHTML, so
  // pane output still can't inject markup. URL-linking was added for the
  // `claude auth login` flow, whose whole point is a URL the user has to
  // open from the phone, but it applies to any output -- an agent printing
  // a dev-server or PR link included. **bold** is Claude Code's own most
  // common markdown emphasis in its replies (headings, code fences, lists
  // etc. are left as plain text -- this is deliberately just the one marker
  // that shows up constantly and reads badly as literal asterisks, not a
  // markdown renderer).
  const INLINE_RE = /(https?:\/\/[^\s<>"'`、。，．（）［］｛｝「」『』【】〔〕〈〉《》“”‘’！？：；]+)|\*\*([^\n*]+?)\*\*/g;

  // The URL pattern above is greedy, so prose like "(see https://x/y)" or
  // 「https://x/y」 used to link "https://x/y)" and the page failed to open
  // (2026-10-07, at the user's request). If the URL is preceded by an opening
  // bracket or quote, it ends at the first matching closer. Otherwise trailing
  // sentence punctuation and closers with no opener inside the URL are dropped
  // (so a Wikipedia-style ".../Foo_(bar)" keeps its ")"). Japanese
  // punctuation never belongs to a URL typed in prose, so INLINE_RE already
  // stops there ("https://x/y、次は").
  const URL_PAIRS = {
    "(": ")", "[": "]", "{": "}", "<": ">", "\"": "\"", "'": "'", "`": "`",
    "（": "）", "［": "］", "｛": "｝", "「": "」", "『": "』", "【": "】",
    "〔": "〕", "〈": "〉", "《": "》", "“": "”", "‘": "’",
  };
  const URL_CLOSERS = { ")": "(", "]": "[", "}": "{" };
  const URL_TRAILING_RE = /[.,;:!?*]+$/;

  function trimUrl(url, before) {
    const closer = URL_PAIRS[before];
    if (closer) {
      // Skip closers balanced by an opener inside the URL itself.
      let depth = 0;
      for (let i = 0; i < url.length; i++) {
        if (url[i] === closer && depth === 0) { url = url.slice(0, i); break; }
        if (closer !== before && url[i] === before) depth++;
        else if (url[i] === closer) depth--;
      }
    }
    for (;;) {
      const t = url.replace(URL_TRAILING_RE, "");
      const last = t.slice(-1);
      const opener = URL_CLOSERS[last];
      if (opener && t.split(opener).length < t.split(last).length) {
        url = t.slice(0, -1);
      } else if (t === url) {
        return url;
      } else {
        url = t;
      }
    }
  }

  // Markdown tables (2026-10-05, at the user's request) are the one
  // block-level construct rendered for real: a "| a | b |" header line
  // immediately followed by a "|---|:--:|" separator line, then every
  // following line that still contains a "|". Built with DOM calls like the
  // rest of this function -- never innerHTML -- and each cell goes through
  // the same inline link/bold handling.
  const TABLE_SEP_RE = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;

  function splitTableRow(line) {
    let t = line.trim();
    if (t.startsWith("|")) t = t.slice(1);
    if (t.endsWith("|") && !t.endsWith("\\|")) t = t.slice(0, -1);
    return t.split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
  }

  function buildTable(headerLine, sepLine, bodyLines) {
    const header = splitTableRow(headerLine);
    const aligns = splitTableRow(sepLine).map((c) =>
      c.startsWith(":") && c.endsWith(":") ? "center" : c.endsWith(":") ? "right" : "");
    const wrap = document.createElement("div");
    wrap.className = "md-table-wrap";
    const table = document.createElement("table");
    table.className = "md-table";
    const addRow = (parent, cells, tag) => {
      const tr = document.createElement("tr");
      for (let i = 0; i < header.length; i++) {
        const cell = document.createElement(tag);
        if (aligns[i]) cell.style.textAlign = aligns[i];
        appendInline(cell, cells[i] ?? "");
        tr.appendChild(cell);
      }
      parent.appendChild(tr);
    };
    const thead = document.createElement("thead");
    addRow(thead, header, "th");
    table.appendChild(thead);
    const tbody = document.createElement("tbody");
    for (const line of bodyLines) addRow(tbody, splitTableRow(line), "td");
    table.appendChild(tbody);
    wrap.appendChild(table);
    return wrap;
  }

  // Fenced code blocks (2026-10-31, at the user's request). They are laid out as a
  // terminal would: no wrapping (the block scrolls sideways instead of the
  // bubble's pre-wrap folding long lines), and every non-ASCII character in
  // a fixed cell -- 2ch for East Asian wide/fullwidth characters and emoji,
  // 1ch for the rest (box drawing, arrows). The CJK fallback font's own
  // glyph widths are not exactly 2ch, so without the cells a line with
  // Japanese in it drifts against one without.
  const FENCE_RE = /^\s*(```|~~~)/;
  const WIDE_RE = /[ᄀ-ᅟ⺀-〾ぁ-㏿㐀-䶿一-鿿ꀀ-꓏가-힣豈-﫿︰-﹏＀-｠￠-￦\u{1F300}-\u{1F64F}\u{1F900}-\u{1F9FF}\u{20000}-\u{3FFFD}]/u;

  function buildCodeBlock(lines) {
    const pre = document.createElement("pre");
    pre.className = "md-code";
    let ascii = "";
    const flushAscii = () => {
      if (ascii) pre.appendChild(document.createTextNode(ascii));
      ascii = "";
    };
    lines.forEach((line, n) => {
      if (n) ascii += "\n";
      for (const ch of line) {
        if (ch <= "\x7e") { ascii += ch; continue; }
        flushAscii();
        const cell = document.createElement("span");
        cell.className = WIDE_RE.test(ch) ? "cw2" : "cw1";
        cell.textContent = ch;
        pre.appendChild(cell);
      }
    });
    flushAscii();
    // Copy button (2026-11-20, the user).
    // It sits on a wrapper so it stays put while the block scrolls sideways.
    const wrap = document.createElement("div");
    wrap.className = "md-code-wrap";
    wrap.appendChild(pre);
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "md-copy";
    btn.textContent = "⧉";
    btn.title = btn.ariaLabel = t("common.copy");
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      copyCodeText(pre.textContent, btn);
    });
    wrap.appendChild(btn);
    return wrap;
  }

  function copyCodeText(text, btn) {
    const done = (ok) => {
      btn.replaceChildren(chatIc(ok ? chatIcon.done : chatIcon.failed, ok ? "✓" : "✗"));
      btn.classList.toggle("ok", ok);
      setTimeout(() => { btn.textContent = "⧉"; btn.classList.remove("ok"); }, 1500);
    };
    const fallback = () => {
      // Without the Clipboard API (not a secure context, or refused): the
      // old way through a hidden text area.
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.className = "copy-source";   // style.css: unseen
      document.body.appendChild(ta);
      ta.select();
      let ok = false;
      try { ok = document.execCommand("copy"); } catch { ok = false; }
      ta.remove();
      done(ok);
    };
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(() => done(true), fallback);
    else fallback();
  }

  function setTextWithLinks(el, text) {
    el.textContent = "";
    const lines = text.split("\n");
    let plain = [];
    const flushPlain = () => {
      if (plain.length) appendInline(el, plain.join("\n"));
      plain = [];
    };
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      const fence = line.match(FENCE_RE);
      if (fence) {
        // An unclosed fence (a reply still streaming in) runs to the end.
        flushPlain();
        const body = [];
        let j = i + 1;
        while (j < lines.length && !lines[j].trimStart().startsWith(fence[1])) body.push(lines[j++]);
        el.appendChild(buildCodeBlock(body));
        i = j;
        // Like a table, the block is its own break.
        if (i + 1 < lines.length && lines[i + 1].trim() === "") i++;
        continue;
      }
      // GFM's own rule: the separator must have exactly as many cells as
      // the header (which also keeps a lone "--" line from counting).
      if (line.includes("|") && i + 1 < lines.length && TABLE_SEP_RE.test(lines[i + 1])
          && splitTableRow(line).length >= 2
          && splitTableRow(lines[i + 1]).length === splitTableRow(line).length) {
        // The newline that ended the text before the table is the table's
        // own block break now -- keeping it would add an empty line.
        flushPlain();
        const body = [];
        let j = i + 2;
        while (j < lines.length && lines[j].includes("|") && lines[j].trim() !== "") body.push(lines[j++]);
        el.appendChild(buildTable(line, lines[i + 1], body));
        i = j - 1;
        // Same for the line break right after it.
        if (i + 1 < lines.length && lines[i + 1].trim() === "") i++;
        continue;
      }
      plain.push(line);
    }
    flushPlain();
  }

  function appendInline(el, text) {
    let last = 0;
    for (const m of text.matchAll(INLINE_RE)) {
      if (m.index > last) el.appendChild(document.createTextNode(text.slice(last, m.index)));
      if (m[1]) {
        const url = trimUrl(m[1], text[m.index - 1]);
        const a = document.createElement("a");
        a.href = url;
        a.textContent = url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        el.appendChild(a);
        last = m.index + url.length;
        continue;
      }
      const strong = document.createElement("strong");
      strong.textContent = m[2];
      el.appendChild(strong);
      last = m.index + m[0].length;
    }
    if (last < text.length) el.appendChild(document.createTextNode(text.slice(last)));
  }

  // ---- the live screen panel --------------------------------------------
  //
  // The chat log is append-only: it can show a menu appearing, but not the
  // cursor moving *within* it, because that is an in-place redraw of rows
  // that were already committed as a bubble. That made Claude Code's
  // selection menus unusable from a phone — arrow keys were delivered and
  // the cursor did move, but nothing on screen said so. This panel shows the
  // pane exactly as tmux renders it, refreshed on every change, so a menu is
  // always readable and answerable. The chat log is left alone: it stays the
  // transcript, this is the current state.

  let screenVisible = false;
  let latestScreen = "";
  // Whether the pane is showing the live tail (kept in sync with every SSE
  // "screen" push) or a one-shot full-scrollback fetch the user scrolled up
  // into (2026-08-31) -- while the latter,
  // applyScreen must not overwrite what's on screen out from under the user
  // just because the live pane changed somewhere below what they're reading.
  let screenAtLive = true;
  let screenHistoryLoading = false;
  // How many _screen_backlog lines have been pulled into view so far, and
  // whether the backend says there are more further back -- same shape as
  // the chat log's oldestLoadedSeq/hasMoreHistory
  // (2026-09-01). Reset whenever screenAtLive goes
  // true, since the next pull starts a fresh walk from the live end again.
  let screenHistoryLoaded = 0;
  let screenHistoryHasMore = true;

  // The single place screenAtLive ever changes, so the button that is the
  // *guaranteed* way back to live (see its own CSS/HTML comments) can never
  // drift out of sync with it -- 2026-09-01: the bug this fixes was exactly
  // that drift, not the flag itself. Before this, three call sites each set
  // `screenAtLive = true` directly and none of them touched the button
  // (which did not exist yet), so there was no way back to live once
  // loadScreenHistory set it false other than fully closing and reopening
  // the panel (setScreenVisible's own reset) -- reported by the user as
  // menu-navigation and post-send screen updates silently stopping until
  // they closed and reopened the panel every time.
  function setScreenAtLive(on) {
    screenAtLive = on;
    screenLiveBtnEl.classList.toggle("visible", !on);
    if (on) {
      screenHistoryLoaded = 0;
      screenHistoryHasMore = true;
      screenPaneEl.textContent = latestScreen;
      screenPaneEl.scrollTop = screenPaneEl.scrollHeight;
    }
  }
  screenLiveBtnEl.addEventListener("click", () => setScreenAtLive(true));

  function applyScreen(text) {
    latestScreen = text;
    if (!screenVisible || !screenAtLive) return;
    // Keep the bottom pinned unless the user has scrolled up to read.
    const atBottom =
      screenPaneEl.scrollHeight - screenPaneEl.scrollTop - screenPaneEl.clientHeight < 24;
    screenPaneEl.textContent = text;
    if (atBottom) screenPaneEl.scrollTop = screenPaneEl.scrollHeight;
  }

  // Scrolling to the very top of the live tail pages backward through
  // _screen_backlog -- the lines aiza-backend itself has recorded
  // scrolling off this pane over time (GET .../screen?before=N,
  // screen_history_page) -- and prepends each page above what is already
  // shown, same "don't jump" shape as the chat log's own loadOlderHistory.
  // 2026-09-01: replaces the
  // previous day's one-shot `?full=1` (raw `capture-pane -S -`), which
  // only ever worked for a plain, non-fullscreen pane -- tmux keeps no
  // scrollback at all for the alternate screen a fullscreen program
  // (claude-tui, or `claude` run by hand) draws in, so that approach came
  // back identical to the live tail there, however far the user pulled.
  // This backlog is built by aiza-backend's own poll loop instead, so it
  // works the same way for both kinds of pane.
  async function loadScreenHistory() {
    if (screenHistoryLoading || (!screenAtLive && !screenHistoryHasMore) || !currentSessionId) return;
    screenHistoryLoading = true;
    const still = ui.ticket("session");
    try {
      const r = await api(sessionPath(
        currentSessionId, `/screen?before=${screenHistoryLoaded}`, currentOwner));
      if (!screenVisible || !still()) return;
      screenHistoryHasMore = r.has_more;
      if (!r.text) return;  // nothing (further) to show -- has_more above still applies
      const prevScrollHeight = screenPaneEl.scrollHeight;
      const prevScrollTop = screenPaneEl.scrollTop;
      // #screen-pane's current text is already exactly what belongs below
      // this new page -- the live tail if this is the first pull (setScreenAtLive(false)
      // below only flips the flag/button, it never touches the DOM), or a
      // previously-loaded older page if this is a further pull while
      // already browsing history.
      screenPaneEl.textContent = `${r.text}\n${screenPaneEl.textContent}`;
      screenHistoryLoaded += r.text.split("\n").length;
      setScreenAtLive(false);
      // Same "don't jump" anchor as the chat log's loadOlderHistory.
      screenPaneEl.scrollTop = prevScrollTop + (screenPaneEl.scrollHeight - prevScrollHeight);
    } catch (e) {
      // Scrolling up again retries; nothing to surface for a background fetch.
    } finally {
      screenHistoryLoading = false;
    }
  }

  // The primary trigger for reaching/leaving history mode. computeScreenRows
  // deliberately keeps #screen-pane's content SCREEN_OVERFLOW_BUFFER_ROWS
  // taller than the panel can show at once
  // (2026-09-01), so real, always-present overflow -- and
  // therefore a working "scroll" event -- normally exists to drag into.
  // Before that buffer existed (2026-08-31 through early 2026-09-01), a
  // pane sized to fill the panel *exactly* never overflowed it at all, so
  // this listener alone was not enough -- see the touch/wheel fallback
  // below, kept for the one case the buffer does not cover (a session
  // with barely any content yet, e.g. a freshly opened plain shell, where
  // even the padded height does not reach the panel's own max-height).
  screenPaneEl.addEventListener("scroll", () => {
    if (screenPaneEl.scrollTop < 24) {
      loadScreenHistory();
      return;
    }
    if (!screenAtLive &&
        screenPaneEl.scrollHeight - screenPaneEl.scrollTop - screenPaneEl.clientHeight < 24) {
      setScreenAtLive(true);
    }
  });

  // Fallback for when there is truly nothing to scroll into yet (see the
  // "scroll" listener's own comment) -- a hand-rolled drag gesture, same
  // shape as the header's own pull-to-refresh, which needs the identical trick for the identical reason
  // (nothing there ever overflows either). Armed only when already at
  // scrollTop 0, so a panel that *is* legitimately scrollable still drags
  // normally on the way there (the "scroll" listener above takes over
  // once it arrives). Not preventDefault'd, same reasoning as the
  // header's version.
  (function () {
    const PULL_THRESHOLD = 50;
    let startY = null;
    let pulling = false;
    screenPaneEl.addEventListener("touchstart", (e) => {
      if (e.touches.length !== 1 || screenPaneEl.scrollTop > 0) { startY = null; return; }
      startY = e.touches[0].clientY;
      pulling = false;
    }, { passive: true });
    screenPaneEl.addEventListener("touchmove", (e) => {
      if (startY === null || e.touches.length !== 1) return;
      pulling = e.touches[0].clientY - startY > PULL_THRESHOLD;
    }, { passive: true });
    screenPaneEl.addEventListener("touchend", () => {
      if (pulling && screenAtLive) loadScreenHistory();
      startY = null;
      pulling = false;
    });
  })();
  // A mouse wheel is a real device event independent of whether the
  // element has anything to scroll (unlike touch, which produces no
  // "scroll" event at all over non-overflowing content) -- so this alone
  // already covers a desktop browser without needing a drag gesture.
  screenPaneEl.addEventListener("wheel", (e) => {
    if (screenAtLive && e.deltaY < 0 && screenPaneEl.scrollTop <= 0) loadScreenHistory();
  }, { passive: true });

  function setScreenVisible(on) {
    screenVisible = on;
    screenWrapEl.classList.toggle("visible", on);
    screenBtn.classList.toggle("active", on);
    screenBtn.setAttribute("aria-pressed", on ? "true" : "false");
    // agentsBtn now floats inside #screen-wrap (2026-08-28), so it's
    // unreachable once this closes -- force the agents pane closed with it
    // rather than leaving it open with no way to close it.
    if (!on) { setAgentsVisible(false); return; }
    setScreenAtLive(true);
    // A session may have been idle since before this client connected, in
    // which case no "screen" event has arrived yet — fetch the current one.
    if (!currentSessionId) return;
    // The pane's size was only ever set once, at creation -- a session
    // opened again later on a differently-sized device (or adopted from one
    // that was never sized for this screen at all) can be too wide, or too
    // short/tall, for a fullscreen TUI to lay itself out readably. Re-
    // applying the current screen's own size every time this panel opens
    // (not just at creation) is what the user actually asked for
    // (2026-08-15 -- extended to height
    // 2026-08-31) -- cheap and idempotent,
    // so no harm in doing it unconditionally rather than only for sessions
    // known to need it.
    api(sessionPath(currentSessionId, "/resize", currentOwner), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cols: computeScreenCols(), rows: computeScreenRows() }),
    }).catch(() => {});
    refreshScreen();
  }
  // The pane as it is now. The panel otherwise only follows the stream's
  // "screen" pushes, which are not replayed: a page that slept or lost its
  // stream kept an old screen (2026-11-29: a question already answered still
  // showed). So also when the stream (re)opens, the page wakes, or a card
  // is answered.
  function refreshScreen() {
    if (!screenVisible || !currentSessionId) return;
    const still = ui.ticket("session");   // (the deployment notes) not another session's screen
    api(sessionPath(currentSessionId, "/screen", currentOwner))
      .then((r) => { if (screenVisible && still() && typeof r.text === "string") applyScreen(r.text); })
      .catch(() => {});
  }
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") refreshScreen(); });

  screenBtn.addEventListener("click", () => setScreenVisible(!screenVisible));

  // ---- Claude Code's own subagent (Task-tool) logs ------------------------
  //
  // A session's chat log only ever shows the *parent* conversation's own
  // text -- a subagent Claude Code spawned via the Agent/Task tool does its
  // own work out of view (see list_subagents/get_subagent_log in
  // aiza-backend). This panel lists whatever subagents the current
  // conversation has spawned and, tapped, shows that one's own transcript.
  // Same on-demand "ask fresh, no persistent stream" shape as the screen
  // panel, just polled on an interval instead of pushed via SSE, since a
  // subagent list/log changes far less often than a pane's screen.

  let agentsVisible = false;
  let agentsPollTimer = null;
  let currentAgentId = null;         // null while showing the list, not a detail
  let currentAgentDescription = "";

  function stopAgentsPoll() {
    if (agentsPollTimer) {
      clearInterval(agentsPollTimer);
      agentsPollTimer = null;
    }
  }

  function renderAgentsList(subagents) {
    if (!subagents.length) {
      agentsPaneEl.innerHTML = `<div class="agents-empty">${t("chat.no_subagents_yet")}</div>`;
      return;
    }
    agentsPaneEl.innerHTML = "";
    for (const a of subagents) {
      const row = document.createElement("button");
      row.className = "agent-row";
      const type = document.createElement("span");
      type.className = "agent-type";
      type.textContent = `[${a.agent_type || "?"}]`;
      row.appendChild(type);
      row.appendChild(document.createTextNode(a.description || a.agent_id));
      row.addEventListener("click", () => showAgentDetail(a.agent_id, a.description || a.agent_id));
      agentsPaneEl.appendChild(row);
    }
  }

  function renderAgentDetail(description, text) {
    agentsPaneEl.innerHTML = "";
    const header = document.createElement("div");
    header.className = "agent-detail-header";
    const back = document.createElement("button");
    back.textContent = t("chat.list");
    back.addEventListener("click", () => {
      currentAgentId = null;
      agentsPaneEl.innerHTML = `<div class="agents-empty">${t("common.loading")}</div>`;
      refreshAgentsList();
    });
    header.appendChild(back);
    header.appendChild(document.createTextNode(description));
    agentsPaneEl.appendChild(header);
    const body = document.createElement("div");
    body.className = "agent-detail-body";
    setTextWithLinks(body, text || t("chat.nothing_here_yet"));
    agentsPaneEl.appendChild(body);
  }

  function refreshAgentsList() {
    if (!currentSessionId) return;
    const still = ui.ticket("session");
    api(sessionPath(currentSessionId, "/subagents", currentOwner))
      .then((r) => { if (agentsVisible && still() && currentAgentId === null) renderAgentsList(r.subagents); })
      .catch(() => {});
  }

  function refreshAgentDetail() {
    if (!currentSessionId || currentAgentId === null) return;
    const agentId = currentAgentId;
    const still = ui.ticket("session");
    api(sessionPath(currentSessionId, `/subagents/${agentId}`, currentOwner))
      .then((r) => {
        if (agentsVisible && still() && currentAgentId === agentId) renderAgentDetail(currentAgentDescription, r.text);
      })
      .catch(() => {});
  }

  function showAgentDetail(agentId, description) {
    currentAgentId = agentId;
    currentAgentDescription = description;
    agentsPaneEl.innerHTML = `<div class="agents-empty">${t("common.loading")}</div>`;
    refreshAgentDetail();
  }

  function setAgentsVisible(on) {
    agentsVisible = on;
    agentsPaneEl.classList.toggle("visible", on);
    agentsBtn.classList.toggle("active", on);
    agentsBtn.setAttribute("aria-pressed", on ? "true" : "false");
    stopAgentsPoll();
    if (!on) return;
    currentAgentId = null;
    agentsPaneEl.innerHTML = `<div class="agents-empty">${t("common.loading")}</div>`;
    refreshAgentsList();
    agentsPollTimer = setInterval(() => {
      if (currentAgentId === null) refreshAgentsList();
      else refreshAgentDetail();
    }, 4000);
  }

  agentsBtn.addEventListener("click", () => setAgentsVisible(!agentsVisible));

  // ---- outbox attachments (images, 3D models, anything else) --------------
  //
  // Every file a session drops in $AIZA_OUTBOX arrives as one "attachment"
  // event with a "kind" the backend detected from the extension
  // (outbox_attachment_kind in aiza-backend) -- this is the one place that
  // decides how each kind actually renders. A GLB a session generates
  // (media-cli's generators) has nothing a plain <img> can show it with,
  // which was the whole reason "kind" exists at all (2026-08-15, at the
  // user's request).
  // `filename` is what actually gets fetched -- this is a backend-made
  // immutable copy (`_frozen_...`), not the name the session's tool used.
  // `displayName` (falls back to `filename` for old events with no
  // source_filename) is what a human should see: the clean original name.
  // `mtl` (the deployment notes, 2026-09-22) is only ever set alongside a
  // kind="model3d" .obj: the same-stem .mtl aiza-backend paired it with,
  // itself unfrozen (see _scan_outbox_for_attachments's own comment on
  // why an OBJ+MTL pair is served by its real names instead).
  function renderAttachment(div, sessionId, filename, kind, displayName, mtl) {
    const url = sessionApiUrl(sessionId, `/files/${encodeURIComponent(filename)}`, currentOwner);
    const label = displayName || filename;
    if (kind === "image") {
      const img = document.createElement("img");
      // Native lazy loading, and set *before* src: history replay on session
      // open appends every past attachment top-to-bottom while the view is
      // pinned to the bottom, so without this every image -- oldest first --
      // competed for the browser's limited concurrent connections and the
      // newest (the one actually on screen) could end up starved out
      // entirely on sessions with many images. `loading` has to be set
      // before `src` -- the browser decides eager-vs-lazy at the moment the
      // src is assigned, not retroactively (2026-08-19, user report).
      img.loading = "lazy";
      img.decoding = "async";
      img.src = url;
      // Tap to view full-size: same "open a new tab" shape as the model3d
      // card below, rather than a same-page lightbox -- a plain image URL
      // as the whole document already gets the browser's own native
      // pinch-zoom/pan/scroll for free, no custom viewer code needed
      // (2026-08-19, at the user's request).
      // a link to it (the deployment notes): long-press and a new tab are the browser's own
      div.appendChild(imgLink(url, img));
      return;
    }
    if (kind === "folder") {
      // A directory a session dropped in outbox/ (the deployment notes) --
      // unlike every other kind here, `filename` is a directory name, not
      // something GET .../files/<filename> can serve. Opens a dedicated
      // page (own tab, same "give it the whole screen" reasoning as
      // model3d below) that walks it one level at a time via
      // GET .../outbox-dirs, rather than a same-page modal.
      // a link to its page (the deployment notes), in a tab of its own as before
      const btn = document.createElement("a");
      btn.className = "attachment-card";
      btn.target = "_blank"; btn.rel = "noopener";
      const params = new URLSearchParams({ session: sessionId, dir: filename, name: label });
      if (currentOwner) params.set("owner", currentOwner);
      btn.href = `${window.aizaBase}/agents/outbox-browse.html?${params}`;
      btn.innerHTML = `<span class="attachment-icon"><span class="dir-icon"></span></span><span class="attachment-name"></span>`;
      btn.querySelector(".attachment-name").textContent = label;
      div.appendChild(btn);
      return;
    }
    if (kind === "model3d") {
      const btn = document.createElement("button");
      btn.className = "attachment-card";
      btn.innerHTML = `<span class="attachment-icon">${chatIcHTML(chatIcon.model3d, "🧊")}</span><span class="attachment-name"></span>`;
      btn.querySelector(".attachment-name").textContent = label;
      // A new tab, not a same-page modal: opening a 3D model this way gives
      // an orbit/zoom-capable viewer the whole screen instead of fighting
      // the chat view's own scroll/swipe. The actual viewer page is an
      // extension's concern (aizaExt model3d) -- the published core has no
      // dedicated 3D viewer of its own, so absent that, the plain file just
      // opens as the browser's own default handling for whatever this
      // attachment's mime type is.
      btn.addEventListener("click", () => {
        // An .obj needs the viewer's separate three.js path, and its mtl
        // (if aiza-backend found and paired one) alongside it -- everything
        // else (glb/gltf) keeps the plain two-arg call it always had.
        let taken;
        if (filename.toLowerCase().endsWith(".obj")) {
          const mtlUrl = mtl ? sessionApiUrl(sessionId, `/files/${encodeURIComponent(mtl)}`, currentOwner) : null;
          taken = window.aizaExt.model3d(url, label, { type: "obj", mtl: mtlUrl });
        } else {
          taken = window.aizaExt.model3d(url, label);
        }
        if (!taken) window.open(url, "_blank");
      });
      div.appendChild(btn);
      return;
    }
    // Fallback for anything else outbox_attachment_kind doesn't recognize
    // (e.g. a batch media job's zip) -- a plain download link, better than
    // silently showing nothing.
    const a = document.createElement("a");
    a.href = url;
    // An .md opens readable (the deployment notes): the viewer page, with the raw
    // text and the download one tap away there.
    const md = /\.(md|markdown)$/i.test(label) || /\.(md|markdown)$/i.test(filename);
    if (md) {
      const p = new URLSearchParams({ session: sessionId, file: filename, name: label });
      if (currentOwner) p.set("owner", currentOwner);
      a.href = `${window.aizaBase}/agents/md-view.html?${p}`;
    }
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.className = "attachment-card";
    a.innerHTML = `<span class="attachment-icon">${md ? chatIcHTML(chatIcon.note, "📝") : chatIcHTML(chatIcon.file, "📄")}</span><span class="attachment-name"></span>`;
    a.querySelector(".attachment-name").textContent = label;
    div.appendChild(a);
  }

  // Claude's thinking (agent_thinking, 2026-10-13): dimmed and folded to a
  // few lines so it doesn't crowd out the replies; a tap unfolds it.
  function renderThought(div, text) {
    div.className = "bubble agent thought";
    div.title = t("chat.thinking_tap_all");
    setTextWithLinks(div, text);
    div.prepend(chatIc(chatIcon.btw));
    speechSource.set(div, text); // read only when tapped (resumeSpeaking)
    div.addEventListener("click", (e) => {
      if (e.target.closest("a")) return;
      div.classList.toggle("open");
    });
  }

  // A question or permission prompt from aiza-ask-hook ("ask"), answered
  // here with buttons; "ask_done" closes it (answered here, on the
  // terminal, or given up). Either may come first when older history is
  // paged in, so both are remembered by id.
  const askEls = new Map();
  const askDone = new Map();
  // Answers aiza has but the hook has not yet handed to Claude ("ask_sent",
  // the deployment notes, 2026-11-29, the user):
  // shown as 届いた・Claude 待ち, the buttons off, until "ask_done".
  const askSent = new Map();
  function askShowSent(div, ev) {
    if (div.classList.contains("done")) return;
    div.classList.add("sent");
    unpinAsk(div);
    for (const el of div.querySelectorAll("button, input")) el.disabled = true;
    for (const n of div.querySelectorAll(".ask-locked, .ask-sending")) n.remove();
    const clear = askPendClear.get(ev.ask_id);
    if (clear) clear();
    let note = div.querySelector(".ask-note");
    if (!note) { note = document.createElement("div"); note.className = "ask-note"; div.appendChild(note); }
    note.textContent = ev.text ? `${t("chat.ask_sent_waiting")}: ${ev.text}` : t("chat.ask_sent_waiting");
  }
  // Each history page can contain the closing event before we load its card.
  let askEndedThrough = 0;
  function endSessionCards(ev) {
    askEndedThrough = Math.max(askEndedThrough, Number(ev.seq) || 0);
    for (const [id, div] of askEls) {
      if (!div.independentGate && !div.classList.contains("done") &&
          (!ev.seq || !div.askSeq || div.askSeq <= ev.seq)) {
        closeAsk({ ask_id: id, how: "stopped" });
      }
    }
  }
  function markAskOrphan(ev) {
    if (!askDone.has(ev.ask_id)) closeAsk({ ask_id: ev.ask_id, how: ev.how || "orphan" });
  }
  function markAskSent(ev) {
    if (askDone.has(ev.ask_id)) return;
    askSent.set(ev.ask_id, ev);
    const div = askEls.get(ev.ask_id);
    if (div) askShowSent(div, ev);
  }
  function askShowDone(div, done) {
    div.classList.remove("sent");
    div.classList.add("done", "ask-inactive");
    div.setAttribute("aria-disabled", "true");
    div.takeText = null;
    for (const q of div.querySelectorAll(".missing")) q.classList.remove("missing");
    unpinAsk(div);
    div.classList.toggle("unused", done.how === "unused");
    setTimeout(updateStatusCard, 0);
    for (const el of div.querySelectorAll("button, input")) el.disabled = true;
    for (const n of div.querySelectorAll(".ask-locked, .ask-sending")) n.remove();
    let note = div.querySelector(".ask-note");
    if (!note) { note = document.createElement("div"); note.className = "ask-note"; div.appendChild(note); }
    // by_name: a write share's partner answered (the server's name for them, 2026-12-11)
    const how = {
      phone: done.by_name ? t("chat.answered_by", { name: done.by_name }) : t("chat.answered"),
      terminal: t("chat.answered_on_terminal"),
      timeout: t("chat.timed_out_answer_on_terminal"),
      unused: t("chat.ask_unused"),
      stopped: t("chat.ask_stopped"),
      unverified: t("chat.ask_unverified"),
      orphan: t("chat.can_no_longer_answered"),
      to_text: t("chat.ask_to_text"),
      gone: t("chat.can_no_longer_answered"),
    }[done.how] || t("chat.closed");
    note.textContent = done.text && ["phone", "terminal", "unused"].includes(done.how)
      ? `${how}: ${done.text}` : how;
  }
  const askPendClear = new Map();
  // A question's half-made answer (picks and words), in this tab's sessionStorage until the card is
  // over: a card drawn again has it back, and when the card became words unanswered it goes to the box.
  const askDrafts = new Map();        // ask id -> { key, get, set, clear, toBox }
  const askGoing = new Set();         // draft keys whose answer is on its way: send() sees to them, in any view
  const askDraftKey = (sessionId, owner, askId) => `aiza-ask-draft:${owner || ""}:${sessionId}:${askId}`;
  const askDraftRead = (key) => {
    try { const v = JSON.parse(ui.copies.get(key)); return Array.isArray(v) ? v : null; } catch (e) { return null; }
  };
  const askDraftDrop = (key) => ui.copies.drop(key);
  const askPendKey = (sessionId, owner, askId) => `aiza-ask-pending:${owner || ""}:${sessionId}:${askId}`;
  // [[question, picks, words], ...] as words
  const askDraftWords = (rows) => rows
    .filter((r) => Array.isArray(r) && typeof r[0] === "string" && Array.isArray(r[1]) && (r[1].length || r[2]))
    .map(([q, picks, note]) => `${q}: ${picks.join(", ")}${picks.length && note ? ` — ${t("chat.ask_note_prefix")}` : ""}${note || ""}`).join("\n");
  function askDraftToBox(sessionId, owner, key, rows) {
    const text = rows ? askDraftWords(rows) : "";
    if (!text && ui.copies.waits(key)) return;          // not readable yet: copiesOpen's sweep sees to it
    if (text) ui.toBox(sessionId, owner, text);
    askDraftDrop(key);
    if (text) ui.toast(t("chat.ask_draft_to_box"));
  }
  // A chat opened: a half-made answer whose card is not among the events read (it became words long
  // ago) goes to the box too, unless the events say the card ended another way.
  function sweepAskDrafts(sessionId, owner) {
    const head = askDraftKey(sessionId, owner, "");
    let keys = [];
    try { keys = Object.keys(sessionStorage).filter((k) => k.startsWith(head)); } catch (e) { /* private mode */ }
    for (const key of keys) {
      const id = key.slice(head.length);
      const done = askDone.get(id);
      if ((!done && (askEls.has(id) || askOpenIds.has(id))) || askGoing.has(key)) continue;
      if (done && done.how !== "to_text") askDraftDrop(key);
      else askDraftToBox(sessionId, owner, key, askDraftRead(key));
    }
    for (const id of askDone.keys()) if (!askEls.has(id)) ui.copies.drop(askPendKey(sessionId, owner, id));
    askSwept = head;
  }
  let askOpenIds = new Set();         // cards still open, also ones above what is loaded (events/page's open_asks)
  let askSwept = null;                // the chat (its draft keys' head) whose first page has been swept
  window.addEventListener("aiza-window-open", () => {
    const again = eventsShut;
    eventsShut = null;
    if (again) again();
  });
  // The passkey window is known to be open: what was kept of this chat and waited for that comes back.
  window.addEventListener("aiza-copies-open", () => {
    ui.boxCopiesOpen();                 // first: words from a card go after them
    for (const div of askEls.values()) div.copiesOpen?.();
    if (currentSessionId && askSwept === askDraftKey(currentSessionId, currentOwner, "")) sweepAskDrafts(currentSessionId, currentOwner);
  });
  // A card over that is not drawn here: what was kept of it goes the same way.
  function dropUndrawnAsk(ev) {
    if (!currentSessionId || renderingHistory) return;      // (a page of history: sweepAskDrafts)
    ui.copies.drop(askPendKey(currentSessionId, currentOwner, ev.ask_id));
    const key = askDraftKey(currentSessionId, currentOwner, ev.ask_id);
    if (askGoing.has(key)) return;
    if (ev.how === "to_text") askDraftToBox(currentSessionId, currentOwner, key, askDraftRead(key));
    else askDraftDrop(key);
  }
  function askDraftOver(ev) {
    const d = askDrafts.get(ev.ask_id);
    if (!d || askGoing.has(d.key)) return;
    if (ev.how === "to_text") d.toBox();
    else d.clear();
  }
  const ASK_SEND_WAIT = 20000;
  function closeAsk(ev) {
    askSent.delete(ev.ask_id);
    askDone.set(ev.ask_id, ev);
    const clear = askPendClear.get(ev.ask_id);
    if (clear) clear();
    const div = askEls.get(ev.ask_id);
    if (div) askShowDone(div, ev);
    else dropUndrawnAsk(ev);
    askDraftOver(ev);
  }
  function renderAsk(div, sessionId, ev) {
    div.className = "bubble ask";
    div.askSeq = ev.seq;
    div.independentGate = !!ev.gate_out;
    askEls.set(ev.ask_id, div);
    if (ev.chat) {
      // A 会話だけ chat's own question or request (the deployment notes): the box's AI asks, and the
      // answer goes back to it only -- not one of aiza's own gates (漏洩対策 2026-12-09).
      const from = document.createElement("div");
      from.className = "ask-from-box";
      from.textContent = t("chat.ask_from_box");
      div.appendChild(from);
    }
    // A write share's partner answers too (2026-12-11, the user; 漏洩対策): a question
    // anywhere, a tool's permission and a plan's approval where the server says so (partner_permit: the
    // owner's devbox); never an outward action's card. The server checks it all again.
    const pm = currentSessionMeta || {};
    const mine = !ev.unverified && (!currentOwner || (currentShareMode === "write" && !ev.gate_out && !pm.send_only
      && (ev.kind === "question" || !!pm.partner_permit)));
    const owner = currentOwner;
    // An answer pressed but not known to have arrived stays in this tab's
    // sessionStorage until the card closes (the deployment notes, 2026-11-29,
    // the user). A page read
    // again shows it on the card with 送り直す.
    const pendKey = askPendKey(sessionId, owner, ev.ask_id);
    const pend = {
      get() { try { const v = ui.copies.get(pendKey); return v ? JSON.parse(v) : null; } catch (e) { return null; } },
      set(answer) { ui.copies.keep(pendKey, JSON.stringify({ answer, ts: Date.now() })); },
      clear: () => ui.copies.drop(pendKey),
    };
    askPendClear.set(ev.ask_id, pend.clear);
    const draftKey = askDraftKey(sessionId, owner, ev.ask_id);
    const draft = {
      key: draftKey,
      get: () => askDraftRead(draftKey),
      set(rows) {
        if (rows.some((r) => r[1].length || r[2])) ui.copies.keep(draftKey, JSON.stringify(rows));
        else if (!ui.copies.waits(draftKey)) ui.copies.drop(draftKey);
      },
      clear: () => askDraftDrop(draftKey),
      toBox() {
        const rows = draft.rows ? draft.rows() : draft.get();
        draft.rows = null;
        askDraftToBox(sessionId, owner, draftKey, rows);
      },
    };
    if (ev.kind === "question" && !ev.gate_out) askDrafts.set(ev.ask_id, draft);
    // An answer pressed, and the card had become words first: an ordinary message (never dropped).
    const sendLate = async (answer) => {
      pend.clear();
      setNote();
      if (!answer.answers) { draft.toBox(); return; }
      draft.rows = null;
      const text = Object.entries(answer.answers).map(([q, a]) => `${q}: ${a}`).join("\n");
      const sent = await ui.sendCardAnswer(sessionId, owner, text);
      draft.clear();            // only now: sent, or kept with the box
      if (sent) ui.toast(t("chat.ask_late_as_text"));
    };
    const turned = () => (askDone.get(ev.ask_id) || {}).how === "to_text";
    const setNote = (cls, text, resend) => {
      for (const n of div.querySelectorAll(".ask-locked, .ask-sending")) n.remove();
      if (!text) return;
      const note = document.createElement("div");
      note.className = cls;
      note.textContent = text;
      if (resend) {
        const b = document.createElement("button");
        b.type = "button"; b.className = "ask-resend"; b.textContent = t("chat.ask_resend");
        b.addEventListener("click", () => send(resend));
        note.appendChild(b);
      }
      div.appendChild(note);
    };
    // One try of the POST, given up after ASK_SEND_WAIT: a fetch from a page
    // the phone froze can hang without an answer or an error.
    const postOnce = (answer) => {
      const ctl = new AbortController();
      const timer = setTimeout(() => ctl.abort(), ASK_SEND_WAIT);
      return api(sessionPath(sessionId, "/ask", owner), {
        method: "POST", headers: { "Content-Type": "application/json" },
        // The card's hash as aiza gave it: the answer is for exactly what
        // this card shows (漏洩対策).
        body: JSON.stringify({ ask_id: ev.ask_id, answer, card_hash: ev.card_hash }),
        signal: ctl.signal,
      }).finally(() => clearTimeout(timer));
    };
    const active = () => mine && currentSessionId === sessionId && owner === currentOwner &&
      askEls.get(ev.ask_id) === div && div.isConnected && !div.matches(".done, .sent");
    const send = async (answer) => {
      if (!active() || div.querySelector(".ask-sending")) return;
      for (const el of div.querySelectorAll("button, input")) el.disabled = true;
      pend.set(answer);
      askGoing.add(draftKey);           // to the end of this send, the late message included
      setNote("ask-sending", t("chat.ask_sending"));
      try {
        // Unlock and the HTTP response may finish after a close or a session switch.
        const r = await withUnlockRetry(() => active() ? postOnce(answer) : null);
        if (!r && turned()) { await sendLate(answer); return; }
        if (r && !active()) { draft.clear(); pend.clear(); }      // taken; this view of the card is gone
        if (!active() || !r) return;
        askGoing.delete(draftKey);
        pend.clear();
        setNote();
        // waiting: aiza has it, Claude not yet (the hook says when, "ask_done")
        if (r.waiting) markAskSent({ ask_id: ev.ask_id, text: r.text });
        else closeAsk({ ask_id: ev.ask_id, how: "phone", text: r.text });
      } catch (e) {
        if (e.askToText || turned()) {
          closeAsk({ ask_id: ev.ask_id, how: "to_text" });
          await sendLate(answer);
          return;
        }
        if (!active()) return;
        askGoing.delete(draftKey);
        if (e.httpStatus === 410 || String(e.message).includes("もう答えられません")) {
          pend.clear();
          setNote();
          closeAsk({ ask_id: ev.ask_id, how: "gone" });
          return;
        }
        for (const el of div.querySelectorAll("button, input")) el.disabled = !mine;
        if (e.unlockFailed || e.unlockRequired) {
          // A session that needs the passkey (root, Email) while it is closed
          // and the passkey was refused: the card stays as it was, says so,
          // and the next tap asks for the passkey again (the deployment notes,
          // 2026-11-29, the user).
          pend.clear();
          setNote("ask-locked", t("chat.ask_not_sent_locked"));
        } else if (e.name === "AbortError" || e instanceof TypeError || !e.message || /^5\d\d$/.test(e.message)) {
          // no answer in time, no connection, or the server's own trouble:
          // not known to have arrived -- said on the card, kept for 送り直す
          setNote("ask-locked", t("chat.ask_not_delivered"), answer);
        } else { pend.clear(); setNote(); ui.toast(e.message, { error: true }); }
      } finally {
        askGoing.delete(draftKey);
        const done = askDone.get(ev.ask_id);      // over another way meanwhile (closeAsk left it to this send)
        if (done && done.how !== "to_text") { draft.clear(); pend.clear(); }
      }
    };
    const seeEverything = (out) => {
      const b = mkBtn(t("chat.see_everything"), "ask-opt", () => showOutPage(sessionId, out));
      b.prepend(chatIc(chatIcon.file, "📄"), " ");
      return b;
    };
    const mkBtn = (label, cls, fn) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = cls || ""; b.textContent = label;
      b.addEventListener("click", fn);
      return b;
    };
    const row = () => { const r = document.createElement("div"); r.className = "ask-row"; div.appendChild(r); return r; };
    // Old log entries have no host card or hash. Keep only bounded, inert
    // labels from them. Never construct actions or links from that data.
    if (ev.unverified) {
      const head = (label) => {
        const el = document.createElement("div");
        el.className = "ask-q";
        el.textContent = label;
        div.appendChild(el);
      };
      const label = (r, text) => {
        const b = document.createElement("button");
        b.type = "button"; b.className = "ask-opt"; b.disabled = true;
        b.textContent = text;
        r.appendChild(b);
      };
      if (ev.kind === "question") {
        const questions = Array.isArray(ev.questions) ? ev.questions.slice(0, 4) : [];
        if (!questions.length) head(t("chat.ask_unverified_question"));
        for (const q of questions) {
          head(typeof q?.question === "string" ? q.question.slice(0, 400) : t("chat.ask_unverified_question"));
          const r = row();
          for (const o of Array.isArray(q?.options) ? q.options.slice(0, 8) : []) {
            if (typeof o?.label === "string") label(r, o.label.slice(0, 120));
          }
        }
      } else {
        head(t("chat.allow_tool_run", { tool: typeof ev.tool === "string" ? ev.tool.slice(0, 80) : "?" }));
        if (typeof ev.summary === "string") {
          const code = document.createElement("code");
          code.className = "ask-sum";
          code.textContent = ev.summary.slice(0, 500);
          div.appendChild(code);
        }
        const r = row();
        label(r, t("common.allow"));
        if (ev.can_session === true) label(r, t("chat.allow_session"));
        label(r, t("chat.deny"));
      }
      pend.clear();
      askShowDone(div, askDone.get(ev.ask_id) || { how: "unverified" });
      if (askDone.has(ev.ask_id)) askDraftOver(askDone.get(ev.ask_id));
      return;
    }
    if (ev.kind === "question") {
      // Choose (or write) for every question, then one 送る for the whole
      // card; nothing goes before it (the user, 2026-11-15). A single
      // one-answer question no longer goes on a tap (2026-12-04, the user).
      const parts = [];
      for (const q of ev.questions || []) {
        const head = document.createElement("div");
        head.className = "ask-q";
        head.textContent = q.header ? `${q.header} — ${q.question}` : q.question;
        // one or any number, in sight (2026-12-04): ○/◉ or ☐/☑ before each
        // option (style.css); no word by the question (the user)
        div.appendChild(head);
        const r = row();
        r.classList.add(q.multiSelect ? "ask-check" : "ask-radio");
        const picked = new Set();
        const showPicked = () => { for (const x of r.querySelectorAll(".ask-opt")) x.classList.toggle("on", picked.has(x.textContent)); };
        for (const o of q.options || []) {
          const b = mkBtn(o.label, "ask-opt", () => {
            if (q.multiSelect) {
              picked.has(o.label) ? picked.delete(o.label) : picked.add(o.label);
            } else {
              const was = picked.has(o.label);
              picked.clear();
              if (!was) picked.add(o.label);
            }
            showPicked();
            update();
          });
          if (o.description) b.title = o.description;
          r.appendChild(b);
        }
        // What each option means, in sight (2026-11-30, the user): a title alone is
        // never seen on a phone.
        // An option's preview (a mock-up, code) under its words (2026-12-05).
        const described = (q.options || []).filter((o) => o.description || o.preview);
        if (described.length) {
          const list = document.createElement("dl");
          list.className = "ask-descs";
          for (const o of described) {
            const k = document.createElement("dt"), v = document.createElement("dd");
            k.textContent = o.label;
            v.textContent = o.description || "";
            if (o.preview) {
              const pre = document.createElement("pre");
              pre.className = "ask-preview";
              pre.textContent = String(o.preview);
              v.appendChild(pre);
            }
            list.append(k, v);
          }
          div.appendChild(list);
        }
        const other = document.createElement("input");
        other.type = "text"; other.className = "ask-other"; other.placeholder = t("chat.other_type_press_enter");
        other.addEventListener("input", () => update());
        // the early form card (the deployment notes form-plan): a choice only, no words
        if (!ev.gate_out) div.appendChild(other);
        parts.push({ q, picked, other, head, showPicked });
      }
      if (ev.gate_out && mine) row().appendChild(seeEverything(ev.gate_out));
      // Both what is picked and the words (2026-12-04): 「A, B — 注: …」;
      // only words, the words; only picks, the picks. A multi-select question
      // picked none is an answer too (2026-12-05, the user): 「(選択なし)」. One-pick questions still need a pick or words.
      const value = (p) => {
        const picks = [...p.picked].join(", "), note = p.other.value.trim();
        if (picks && note) return `${picks} — ${t("chat.ask_note_prefix")}${note}`;
        return picks || note || (p.q.multiSelect ? t("chat.ask_none_picked") : "");
      };
      const goRow = row(); goRow.classList.add("ask-aux");
      const go = mkBtn(t("common.send"), "ask-go ask-send", () => {
        let missing = false;
        for (const p of parts) { const m = !value(p); p.head.classList.toggle("missing", m); missing = missing || m; }
        if (missing) return;
        const answers = {};
        for (const p of parts) answers[p.q.question] = value(p);
        send({ answers });
      });
      goRow.appendChild(go);
      // A phone keyboard's Enter often only confirms the IME: Enter in a box
      // sends only when every question has an answer.
      for (const p of parts) p.other.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !ui.imeEnter(e)) { e.preventDefault(); go.click(); }
      });
      function update() {
        for (const p of parts) if (value(p)) p.head.classList.remove("missing");
        go.classList.toggle("ready", parts.every(value));
        if (!mine || ev.gate_out || div.matches(".done, .sent")) return;
        draft.set(draftRows());
        ui.askDraftChanged?.();
      }
      const draftRows = () => parts.map((p) => [p.q.question, [...p.picked], p.other.value.trim()]);
      const fillDraft = () => {
        for (const [i, row] of (draft.get() || []).entries()) {
          const p = parts[i];
          if (!p || !Array.isArray(row) || row[0] !== p.q.question) continue;
          for (const l of Array.isArray(row[1]) ? row[1] : []) if ((p.q.options || []).some((o) => o.label === l)) p.picked.add(l);
          p.other.value = typeof row[2] === "string" ? row[2] : "";
          p.showPicked();
          ui.askDraftChanged?.();
        }
      };
      if (mine && !ev.gate_out) {
        fillDraft();
        draft.rows = draftRows;
        div.hasDraft = () => parts.some((p) => p.picked.size || p.other.value.trim());
        div.fillDraft = () => { if (!div.hasDraft()) { fillDraft(); update(); } };
      }
      // Words written in the chat's own box while this card is open are its
      // その他 (2026-12-05, the user): until then the box's send went past the card, and the
      // backend took it as 「答えずにチャットで書く」 (ask_dismiss_for_chat),
      // which Claude Code reports as a rejected tool use. Into the first
      // question that has no answer yet (or the last), with what is picked;
      // sent at once when every question then has one.
      // An empty box's 実行 is the card's 送る (2026-12-06, the user wrote only in
      // その他 and pressed the box's button: its bare Enter closed the card the
      // same way).
      div.takeText = (text) => {
        if (!mine || div.classList.contains("done") || div.classList.contains("sent")) return false;
        if (!text.trim()) {
          if (go.disabled) return false;
          if (parts.every(value)) go.click();
          else {
            for (const x of parts) x.head.classList.toggle("missing", !value(x));
            div.scrollIntoView({ block: "nearest" });
            ui.toast(t("chat.ask_answer_card_first"));
          }
          return true;
        }
        const p = parts.find((x) => !x.picked.size && !x.other.value.trim()) || parts[parts.length - 1];
        if (!p || p.other.disabled) return false;
        const had = p.other.value.trim();
        p.other.value = had ? `${had} ${text.trim()}` : text.trim();
        update();
        if (parts.every(value)) go.click();
        else {
          for (const x of parts) x.head.classList.toggle("missing", !value(x));
          div.scrollIntoView({ block: "nearest" });
          ui.toast(t("chat.ask_text_to_card"));
        }
        return true;
      };
      // At once, not only after a tap (2026-12-05, the user):
      // a card of multi-select questions only is ready with nothing picked.
      update();
    } else {
      const head = document.createElement("div");
      head.className = "ask-q";
      head.textContent = t("chat.allow_tool_run", { tool: ev.tool });
      div.appendChild(head);
      const code = document.createElement("code");
      code.className = "ask-sum";
      code.textContent = ev.summary || "";
      div.appendChild(code);
      // A request longer than the summary (a Codex edit's patch): all of it, on demand.
      if (typeof ev.detail === "string" && ev.detail) {
        const full = document.createElement("pre");
        full.className = "ask-detail";
        full.hidden = true;
        full.textContent = ev.detail;
        const see = mkBtn("📄 " + t("chat.see_everything"), "ask-opt", () => { full.hidden = !full.hidden; });
        row().appendChild(see);
        div.appendChild(full);
      }
      // An outward action from the Email box (the deployment notes): everything it
      // would do -- recipients, the whole text, attachments -- on a page.
      if (ev.gate_out && mine) row().appendChild(seeEverything(ev.gate_out));
      const r = row();
      // detail_shown: this page showed the whole request (a card with a detail is not allowed without it)
      const shown = (typeof ev.detail === "string" && ev.detail) ? { detail_shown: true } : {};
      r.appendChild(mkBtn(t("common.allow"), "ask-go", () => send(Object.assign({ behavior: "allow" }, shown))));
      if (ev.can_session) r.appendChild(mkBtn(t("chat.allow_session"), "ask-opt", () => send(Object.assign({ behavior: "allow", session: true }, shown))));
      const why = document.createElement("input");
      why.type = "text"; why.className = "ask-other"; why.placeholder = t("chat.reason_denying_optional");
      r.appendChild(mkBtn(t("chat.deny"), "ask-no", () => send({ behavior: "deny", message: why.value.trim() })));
      div.appendChild(why);
    }
    const foot = row(); foot.classList.add("ask-aux");
    // 「答えずにチャットで書く」 (2026-11-27, the user): as Esc on the terminal
    // -- the card closes, the agent stops, and the box is ready for the
    // message. Not on an outward action's card (the deployment notes): 拒否 is that.
    if (!ev.gate_out) foot.appendChild(mkBtn(t("chat.dismiss_write_in_chat"), "ask-term ask-dismiss", async () => {
      await send({ dismiss: true });
      const box = document.getElementById("text");
      if (box && div.classList.contains("done")) box.focus();
    }));
    if (ev.gate_out) { /* answered here only: the terminal has no say over it */ }
    else if (ev.chat) { /* 会話だけ: no terminal; the answer goes to the AI only */ }
    else if (!ev.terminal) foot.appendChild(mkBtn(t("chat.answer_on_terminal"), "ask-term", () => send({ terminal: true })));
    else { const n = document.createElement("span"); n.className = "ask-hint"; n.textContent = t("chat.can_also_answer_on_terminal"); foot.appendChild(n); }
    if (!mine) { div.classList.add("ask-readonly"); for (const el of div.querySelectorAll("button, input")) el.disabled = true; }
    const done = askDone.get(ev.ask_id);
    if (done) { askShowDone(div, done); pend.clear(); askDraftOver(done); }
    else if (!ev.gate_out && (pm.stopped || pm.alive === false || (ev.seq && ev.seq <= askEndedThrough))) {
      closeAsk({ ask_id: ev.ask_id, how: "stopped" });
    } else if (ev.orphan) markAskOrphan(ev);
    else if (askSent.has(ev.ask_id)) askShowSent(div, askSent.get(ev.ask_id));
    else if (mine) {
      const showKept = () => { const kept = pend.get(); if (kept) setNote("ask-locked", t("chat.ask_not_delivered_before"), kept.answer); };
      showKept();
      div.copiesOpen = () => {
        if (!active() || div.querySelector(".ask-sending, .ask-locked")) return;
        div.fillDraft?.();
        showKept();
      };
    }
  }

  // The full content of an outward action (the deployment notes, 2026-11-20, the
  // user). From
  // aiza's memory (or the box, checked against the card's hash); every
  // value is shown as text, nothing from it is rendered as HTML.
  async function showOutPage(sessionId, oid) {
    const still = ui.ticket();
    let d;
    try {
      d = await withUnlockRetry(() => api(`/sessions/${encodeURIComponent(sessionId)}/out/${encodeURIComponent(oid)}`));
    } catch (e) { ui.toast(e.message, { error: true }); return; }
    if (!still() || currentSessionId !== sessionId) return;
    const box = document.createElement("div");
    box.className = "out-page";
    const inner = document.createElement("div");
    inner.className = "out-inner";
    box.appendChild(inner);
    const add = (label, text, cls) => {
      const h = document.createElement("div"); h.className = "out-k"; h.textContent = label; inner.appendChild(h);
      const v = document.createElement(cls === "pre" ? "pre" : "div"); v.className = "out-v"; v.textContent = text; inner.appendChild(v);
    };
    // the files kept with the action (a post's or workflow's attachments, a form's files), each a download of the kept copy
    const outFiles = (files, withSelector) => {
      if (!(files || []).length) return;
      const h = document.createElement("div"); h.className = "out-k"; h.textContent = t("common.attachments"); inner.appendChild(h);
      const list = document.createElement("div"); list.className = "out-v"; inner.appendChild(list);
      files.forEach((x, i) => {
        const link = document.createElement("a");
        link.href = `${window.aizaBase}/agents/api/sessions/${encodeURIComponent(sessionId)}/out/${encodeURIComponent(oid)}/att/${i}`;
        link.textContent = `${x.name}(${x.size} ${t("chat.bytes")}, sha256 ${String(x.sha256 || "").slice(0, 16)})`;
        link.setAttribute("download", x.name);
        list.appendChild(link);
        if (withSelector) list.appendChild(document.createTextNode(` → ${x.selector}`));
        list.appendChild(document.createElement("br"));
      });
    };
    const title = document.createElement("h3");
    title.textContent = `${d.tool}(${d.id})`;
    inner.appendChild(title);
    const state = d.used ? (d.done ? (d.done.ok ? t("chat.done") : t("chat.failed")) : t("common.running_2"))
      : d.answer === "allow" ? t("chat.allowed") : d.answer === "deny" ? t("chat.not_allowed") : d.answer === "cancel" ? t("chat.withdrawn") : t("chat.waiting_answer");
    add(t("common.state"), state);
    if (d.error) add(t("chat.content"), d.error);
    const a = d.action || {};
    if (d.mail) {
      const m = d.mail;
      add(t("chat.to"), (m.to || []).join("\n") || "-", "pre");
      if ((m.cc || []).length) add("Cc", m.cc.join("\n"), "pre");
      if ((m.bcc || []).length) add("Bcc", m.bcc.join("\n"), "pre");
      add(t("chat.from"), m.from || t("chat.default"));
      if (m.reply_to) add(t("chat.reply_to_header"), m.reply_to);
      if (m.sender) add("Sender", m.sender);
      const raw = Object.entries(m.heads_raw || {}).map(([k, v]) => `${k}: ${v}`).join("\n");
      if (raw) add(t("chat.address_headers_as_written"), raw, "pre");
      add(t("chat.subject"), m.subject || "");
      add(t("common.kind"), m.reply ? t("chat.reply") : t("chat.new_mail"));
      add(t("common.text"), m.text || (m.html_only ? t("chat.html_only_mail_shown_html") + "\n" + m.html_only : ""), "pre");
      const h = document.createElement("div"); h.className = "out-k"; h.textContent = t("common.attachments"); inner.appendChild(h);
      const list = document.createElement("div"); list.className = "out-v"; inner.appendChild(list);
      if (!(m.attachments || []).length) list.textContent = t("common.none");
      (m.attachments || []).forEach((x, i) => {
        const link = document.createElement("a");
        link.href = `${window.aizaBase}/agents/api/sessions/${encodeURIComponent(sessionId)}/out/${encodeURIComponent(oid)}/att/${i}`;
        link.textContent = `${x.name}(${x.size} ${t("chat.bytes")}、${x.type})`;
        link.setAttribute("download", x.name);
        list.appendChild(link); list.appendChild(document.createElement("br"));
      });
    } else if (d.kind === "trash") {
      add(t("chat.threads_move_trash"), (a.threads || []).map((x) => `${x.subject || t("chat.no_subject")} — ${x.from || "?"} — ${x.date || ""}(${x.count} ${t("common.messages")}、${x.id})`).join("\n"), "pre");
    } else if (d.kind === "slack-reaction") {
      add(t("chat.post"), a.message_url, "pre");
      add(t("chat.slack_reaction"), ":" + a.emoji + ":", "pre");
    } else if (d.kind === "slack" || d.kind === "discord" || d.kind === "slackflow") {
      add(t("chat.post"), `${a.channel_url}\n${a.channel ? t("chat.channel_name_declared", { x: a.channel }) : ""}`, "pre");
      if (a.thread_ts) add(t("chat.reply_in_thread"), a.thread_ts, "pre");
      if (d.kind === "slackflow") {
        add(t("chat.slackflow_workflow"), a.workflow || "", "pre");
        add(t("chat.values_fill_in"), (a.fields || []).map((f) => `${f.label}: ${f.value}`).join("\n"), "pre");
      } else add(t("common.text"), a.text || "", "pre");
      outFiles(a.attachments);
    } else if (d.kind === "form" && a.tab) {
      // aiza-out form --tab: the tab as it was filled in; hidden and password values only as a hash
      add(t("chat.sent"), `${a.url || ""}\n${t("chat.form_tab_as_is", { tab: a.tab, title: a.title || "" })}`, "pre");
      add(t("chat.form_fields_now"), (a.fields || []).map((f) => {
        const head = `${f.label || f.name || f.id || "?"}${f.name && f.label ? ` [${f.name}]` : ""} (${f.type}${f.disabled ? ", disabled" : ""})`;
        return `${head}: ${"value" in f ? f.value : t("chat.form_value_hidden", { n: f.value_len, h: String(f.value_sha256 || "").slice(0, 16) })}`;
      }).join("\n"), "pre");
      const b = a.button || {};
      add(t("chat.submit_button"), `${b.text || b.name || b.id || ""} (${a.submit || ""})`);
    } else if (d.kind === "form-plan") {
      let host = ""; try { host = new URL(a.url).hostname; } catch (e) { /* shown as written */ }
      add(t("chat.form_plan_domain"), host);
      add(t("chat.sent"), a.url || "");
      add(t("chat.form_plan_purpose"), a.purpose || "", "pre");
      if (a.fields) add(t("chat.values_fill_in"), a.fields.map((f) => `${f.label || f.selector}: ${f.value}`).join("\n"), "pre");
      if (d.mode) add(t("chat.form_plan_mode"), String(d.mode) + (d.revoked ? ` — ${t("chat.form_plan_revoked")}: ${d.revoked}` : d.expired ? ` — ${t("chat.form_plan_expired")}` : ""));
    } else if (d.kind === "form") {
      if (d.via_plan) add(t("chat.form_via_plan"), `${d.via_plan}(${d.mode})`);
      add(t("chat.sent"), a.url || "");
      add(t("chat.values_fill_in"), (a.fields || []).map((f) => `${f.label || f.selector}: ${f.value}`).join("\n"), "pre");
      add(t("chat.submit_button"), a.submit || "");
      outFiles(a.files, true);
    }
    add(t("common.hash"), d.hash);
    const btns = document.createElement("div"); btns.className = "out-btns"; inner.appendChild(btns);
    const close = () => box.remove();
    const mk = (label, cls, fn) => { const b = document.createElement("button"); b.type = "button"; b.className = cls; b.textContent = label; b.addEventListener("click", fn); btns.appendChild(b); return b; };
    if (!d.answer && !d.used && !d.error) {
      const answer = async (allow) => {
        for (const b of btns.querySelectorAll("button")) b.disabled = true;
        try {
          await withUnlockRetry(() => api(`/sessions/${encodeURIComponent(sessionId)}/out/${encodeURIComponent(oid)}`, {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ allow }) }));
          close();
        } catch (e) { for (const b of btns.querySelectorAll("button")) b.disabled = false; ui.toast(e.message, { error: true }); }
      };
      // the early card is answered by its choice on the card, not here
      if (d.kind !== "form-plan") {
        mk(t("common.allow"), "ask-go", () => answer(true));
        mk(t("chat.do_not_allow"), "ask-no", () => answer(false));
      }
    }
    if (d.kind === "form-plan" && d.answer === "allow" && (d.mode === 2 || d.mode === 3) && !d.used && !d.revoked && !d.expired) {
      mk(t("chat.form_plan_revoke"), "ask-no", async () => {
        try {
          await withUnlockRetry(() => api(`/sessions/${encodeURIComponent(sessionId)}/out/${encodeURIComponent(oid)}`, {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ revoke: true }) }));
          close();
        } catch (e) { ui.toast(e.message, { error: true }); }
      });
    }
    mk(t("common.close"), "", close);
    box.addEventListener("click", (e) => { if (e.target === box) close(); });
    document.body.appendChild(box);
  }

  // One line per tool call ("tool", from Claude's own conversation log):
  // a run of them folds into one line showing the latest and how many more
  // (tap to see all), so the replies stay readable.
  // "denied": Claude Code's auto mode refused it (the deployment notes): its own
  // line, never folded away, with the reason's category.
  function renderTool(div, ev) {
    if (typeof ev.denied === "string") {
      div.className = "toolline denied";
      const why = ev.denied ? t("chat.tool_denied_why", { reason: ev.denied }) : "";
      div.append(chatIc(chatIcon.toolDenied, "⛔"), ` ${t("chat.tool_denied")}: ${ev.text}${why}`);
      div.title = div.textContent;
      return;
    }
    div.className = "toolline";
    div.append(chatIc(chatIcon.toolUsed, "🔧"), ` ${ev.text}`);
  }
  // Claude's edit of a file (tool_diff, 2026-12-11; Desktop's Changes): one folded line with the file
  // and +/−; opened, what changed is fetched from the conversation's log (GET /sessions/<id>/diff, the
  // owner's only: a shared one sees the line, not what was in the file).
  function renderDiff(div, sessionId, ev) {
    div.className = "tool-diff";
    const d = document.createElement("details");
    const sum = document.createElement("summary");
    const name = document.createElement("span");
    name.className = "td-file";
    name.textContent = "± " + (ev.file || "?");
    const add = document.createElement("span");
    add.className = "td-add"; add.textContent = " +" + (ev.add || 0);
    const del = document.createElement("span");
    del.className = "td-del"; del.textContent = " −" + (ev.del || 0);
    sum.append(name, add, del);
    d.appendChild(sum);
    const body = document.createElement("div");
    body.className = "td-body";
    d.appendChild(body);
    div.appendChild(d);
    if (currentOwner) { d.classList.add("td-locked"); sum.title = t("chat.diff_owner_only"); return; }
    let loaded = false;
    d.addEventListener("toggle", () => {
      if (!d.open || loaded) return;
      loaded = true;
      body.textContent = t("chat.diff_loading");
      api(`/sessions/${encodeURIComponent(sessionId)}/diff?tu=${encodeURIComponent(ev.tu || "")}`).then((r) => {
        body.replaceChildren();
        if (r.path) { const p = document.createElement("div"); p.className = "td-path"; p.textContent = r.path; body.appendChild(p); }
        for (const h of r.hunks || []) {
          const pre = document.createElement("pre");
          pre.className = "td-hunk";
          const head = document.createElement("span"); head.className = "td-head"; head.textContent = h.head + "\n";
          pre.appendChild(head);
          for (const ln of h.lines || []) {
            const sp = document.createElement("span");
            sp.className = ln.startsWith("+") ? "td-l-add" : ln.startsWith("-") ? "td-l-del" : "td-l-ctx";
            sp.textContent = ln + "\n";
            pre.appendChild(sp);
          }
          body.appendChild(pre);
        }
        if (r.cut) { const c = document.createElement("div"); c.className = "td-cut"; c.textContent = t("chat.diff_cut"); body.appendChild(c); }
      }).catch(() => { loaded = false; body.textContent = t("chat.diff_gone"); });
    });
  }
  function toolJoin(div) {
    const prev = div.previousElementSibling;
    if (!prev || !div.classList.contains("toolline") || div.classList.contains("denied")
        || prev.classList.contains("denied")) return;
    let group = null;
    if (prev.classList.contains("toolgroup")) {
      group = prev;
    } else if (prev.classList.contains("toolline")) {
      group = document.createElement("details");
      group.className = "toolgroup";
      group.appendChild(document.createElement("summary"));
      const body = document.createElement("div");
      body.className = "tg-body";
      group.appendChild(body);
      prev.replaceWith(group);
      body.appendChild(prev);
    } else {
      return;
    }
    group.querySelector(".tg-body").appendChild(div);
    const lines = group.querySelectorAll(".toolline");
    // the last line as it is drawn (its 🔧 an icon), then how many more
    group.querySelector("summary").replaceChildren(...[...lines[lines.length - 1].childNodes].map((n) => n.cloneNode(true)),
      "  " + t("chat.n_more", { n: lines.length - 1 }));
  }

  function renderEvent(sessionId, ev) {
    // Ephemeral, and not a conversation event: it carries no seq, is never
    // written to events.jsonl, and must not disturb the chat log — including
    // the thinking indicator, which every other event clears.
    if (ev.type === "screen") {
      applyScreen(ev.text);
      return;
    }
    // A message that waited in Claude's queue, written again where Claude
    // really took it (aiza-backend _take_pending_user, 2026-11-11): the
    // first copy goes, so a reply never reads as the answer to it.
    if (ev.type === "user_taken") {
      // Claude took a queued message where it stands (nothing in between);
      // also sent when the stream (re)opens, for any taken while away.
      takeQueued(ev.taken);
      return;
    }
    if (typeof ev.moved_from === "number") {
      movedSeqs.add(ev.moved_from);
      takeQueued(ev.moved_from);
      const old = messagesEl.querySelector(`[data-seq="${ev.moved_from}"]`);
      if (old) old.remove();
    }
    if (typeof ev.seq === "number" && movedSeqs.has(ev.seq)) return;

    // Headless preset turns only ever produce a single final agent_output
    // (no incremental streaming), so the wait between
    // a user_message and the reply can be several seconds with nothing else
    // happening; any new event means "no longer just waiting".
    removeThinkingIndicator();

    if (ev.type === "live_tail") {
      // Update the still-in-progress tail line in place -- see
      // _watch_attached_session in aiza-backend. Any *other* event type
      // (including a settled agent_output for the same session) means this
      // particular live bubble is done changing, so the next live_tail
      // should start a fresh one instead of resuming this one.
      const follow = chatNearBottom();
      if (!liveBubbleEl) {
        liveBubbleEl = document.createElement("div");
        liveBubbleEl.className = "bubble agent live";
        chatInsert(liveBubbleEl);
      }
      setTextWithLinks(liveBubbleEl, window.aizaLocalTime.localize(ev.text));
      afterChatAppend(follow);
      return;
    }
    // The live bubble was only ever a preview of not-yet-settled content --
    // whatever real event just arrived (agent_output, typically) supersedes
    // it, sometimes with byte-identical text (a no-output command like `cd`
    // settles to exactly what the live bubble already showed). Dropping
    // just the reference and leaving the element in #messages produced two
    // visibly duplicate bubbles; removing it here is what "supersedes"
    // needs to actually mean.
    if (liveBubbleEl) {
      liveBubbleEl.remove();
      liveBubbleEl = null;
    }

    if (ev.type === "session_ended") endSessionCards(ev);
    if (ev.type === "ask_orphan") { markAskOrphan(ev); return; }
    if (ev.type === "ask_done" || ev.type === "ask_sent") {
      if (ev.type === "ask_done") closeAsk(ev); else markAskSent(ev);
      // The terminal's menu closes now: the screen panel shows it so even
      // if its live pushes were missed (a page that slept, the deployment notes).
      if (sessionId === currentSessionId) setTimeout(refreshScreen, 1500);
      return;
    }
    const div = buildBubble(sessionId, ev);
    if (!div) return;
    // Replaying a previous run must not mark the current run as stopped.
    // A login can finish before the first page arrives. Its exit is also
    // the instruction to return to Settings, even on that first page.
    if (ev.type === "session_ended" && sessionId === currentSessionId &&
        (!renderingHistory || isLoginPreset(currentPreset))) {
      chatDotEl.className = "dot stopped";
      // A dead session's pane has nothing further to arrive -- see
      // updateUnlockNotice()'s own alive check.
      if (currentSessionMeta) currentSessionMeta.alive = false;
      updateUnlockNotice();
      updateChatResumeBtn();
      if (currentSessionMeta?.preset === "mail-shell" && currentSessionMeta.launch === "codex") refreshSessions().catch(() => null);
      // A claude-login pane ends exactly when `claude auth login` is done,
      // success or failure -- i.e. this is the moment the auth panel's
      // answer changed, and the user should not have to press ⟳ to find out.
      if (isLoginPreset(currentPreset)) {
        refreshAuthStatus();
        div.textContent += "\n" + t("chat.tap_anywhere_go_back");
        tapToLeave = true;
        composerEl.style.display = "none";
        keyToolbarEl.classList.remove("visible");
      }
    }
    // One's own message always scrolls down (it was just sent from the
    // composer below); a relayed/shared one (ev.from) follows the rule.
    const follow = chatNearBottom() || (ev.type === "user_message" && !ev.from);
    if (ev.type === "user_message" && ev.queued && !renderingHistory) {
      // Shown at once, then Claude's output still going on its previous turn
      // goes above it until Claude takes it (2026-11-11, the user).
      div.classList.add("queued");
      const wait = chatIc(chatIcon.waiting);
      wait.classList.add("queue-mark");
      div.append(wait);
      div.title = t("chat.waiting_claude_take");
      div.dataset.queuedAt = String(Date.now());
      bottomInsert(div);
      queuedUserEls.push(div);
    } else if (ev.type === "user_message" && !ev.moved_from) {
      bottomInsert(div);
    } else {
      chatInsert(div);
    }
    toolJoin(div);
    afterChatAppend(follow);
    // A card that comes while following: its explanation from the head (the deployment notes).
    if (ev.type === "ask" && follow && !renderingHistory && sessionId === currentSessionId) showCardExplained(div);
    return div;
  }

  // Messages sent while Claude was busy that Claude has not taken yet
  // (renderEvent, live only): the oldest is where new output goes in.
  const queuedUserEls = [];
  let renderingHistory = false;
  const QUEUED_GIVE_UP_MS = 10 * 60 * 1000;  // never told it was taken: stop holding the bottom
  // 回答待ちのカードはいつも一番下 (2026-12-03, the user): a card waiting for an answer stays at the bottom, the
  // ones waiting in the order they came; whatever comes after (replies, one's messages, talkto lines,
  // the thinking line) goes in above them. Answered (sent or done), refused or given up, a card stays
  // where it is then and is in the flow again.
  const pinnedAskEls = [];
  const askWaiting = (el) => el.classList.contains("ask") && !el.classList.contains("done") && !el.classList.contains("sent");
  function prunePinned() {
    for (let i = pinnedAskEls.length - 1; i >= 0; i--) {
      if (!pinnedAskEls[i].isConnected || !askWaiting(pinnedAskEls[i])) pinnedAskEls.splice(i, 1);
    }
  }
  // answered: where the flow is then -- above the cards still waiting, below what has come so far
  function unpinAsk(div) {
    const i = pinnedAskEls.indexOf(div);
    if (i < 0) return;
    pinnedAskEls.splice(i, 1);
    prunePinned();
    if (pinnedAskEls.length && div.parentNode === messagesEl
        && (pinnedAskEls[0].compareDocumentPosition(div) & Node.DOCUMENT_POSITION_FOLLOWING)) {
      messagesEl.insertBefore(div, pinnedAskEls[0]);
    }
  }
  function bottomInsert(el) {
    prunePinned();
    if (pinnedAskEls.length) messagesEl.insertBefore(el, pinnedAskEls[0]);
    else messagesEl.appendChild(el);
  }
  function chatInsert(el) {
    if (askWaiting(el)) {
      prunePinned();
      messagesEl.appendChild(el);
      pinnedAskEls.push(el);
      return;
    }
    while (queuedUserEls.length && (!queuedUserEls[0].isConnected
           || Date.now() - Number(queuedUserEls[0].dataset.queuedAt) > QUEUED_GIVE_UP_MS)) {
      queuedUserEls.shift().classList.remove("queued");
    }
    if (queuedUserEls.length) messagesEl.insertBefore(el, queuedUserEls[0]);
    else bottomInsert(el);
  }
  function takeQueued(seq) {
    // Claude reads the queue in order: this one and any sent before it.
    while (queuedUserEls.length && !(Number(queuedUserEls[0].dataset.seq) > seq)) {
      queuedUserEls.shift().classList.remove("queued");
    }
  }

  // ---- chat history paging ------------------------------------------------
  //
  // A long-running session's events.jsonl can run to thousands of lines --
  // replaying all of it through SSE on every open (the old behavior) made
  // the initial render slow: thousands of DOM nodes and scrollTop-forced
  // reflows, not network transfer, dominated the wait (2026-08-28, at the
  // user's request). Now only the last HISTORY_PAGE_LIMIT events are loaded
  // up front (via GET .../events/page, plain JSON, not SSE); the SSE stream
  // then opens with ?since=<newest loaded seq> so it never replays what was
  // already fetched. Scrolling to the top of #messages fetches the next
  // page further back on demand, same shape as any other lazy-loaded chat
  // history.

  const HISTORY_PAGE_LIMIT = 50;
  let oldestLoadedSeq = null;   // seq of the oldest event currently rendered
  const movedSeqs = new Set();  // first copies of queued messages (renderEvent)
  // tool_diff lines already shown, by tool_use_id: a re-read conversation once added its old edits again
  // (2026-12-11); those copies stay in the log and are shown once (buildBubble)
  const diffTus = new Set();
  let hasMoreHistory = false;
  let loadingHistory = false;
  const historyTopEl = document.createElement("div");
  historyTopEl.className = "history-top";

  function setHistoryTopText(text) {
    historyTopEl.textContent = text;
    historyTopEl.style.display = text ? "" : "none";
  }

  // One event's bubble, for the live tail (renderEvent, which adds what an
  // event does to the open session) and for older history pages alike;
  // null for what draws nothing (live_tail, screen, ask_done and unknown
  // types are handled by the callers or skipped).
  // ---- 発言を消す (the deployment notes, 2026-11-29, the user's decision) -------------
  // A message's ⋯ (the owner's sessions; in a shared one, the messages one
  // wrote oneself -- the owner's backend checks): 「この発言を消す」 replaces it
  // with 「(利用者の依頼で削除)」 in the chat and its records; then the lines
  // after it that mention it are offered, to look at and choose.
  const REDACTED = "(利用者の依頼で削除)";
  // A message's ⋯ is a menu (2026-12-18, the user): ⎇ ここで分岐 (the deployment notes:
  // this message and the replies to it go to a new chat of one's own, ui.forkAt) and 消す…, whichever the
  // message allows; the backends check again. Its ⋯ shows only when one of them is usable.
  function messageMenu(div, sessionId, ev) {
    const m = currentSessionMeta;
    if (typeof ev.seq !== "number") return;
    const canRedact = !!ev.text && ev.text !== REDACTED && !(currentOwner && !ev.from);
    const canFork = !!m && !isTalkFrom(ev.from) && (currentOwner ? !!m.fork_ok : !!ui.forkable && ui.forkable(m));
    if (!canRedact && !canFork) return;
    const b = document.createElement("button");
    b.type = "button";
    b.className = "bubble-more";   // its ⋯ is drawn by the style: the bubble's text stays the message
    b.title = t("chat.message_actions");
    b.setAttribute("aria-label", t("chat.message_actions"));
    b.setAttribute("aria-haspopup", "menu");
    // the menu is made at the first tap, outside the bubble (the chat's text styles do not reach it; the top layer)
    let acts = null;
    const build = () => {
      acts = document.createElement("div");
      acts.className = "row-acts session-menu menu bubble-menu";
      acts.hidden = true;
      acts._btn = b;
      const bar = document.createElement("div");
      bar.className = "share-save share-acts";
      acts.appendChild(bar);
      const item = (label, cls, fn) => {
        const x = document.createElement("button");
        x.type = "button";
        if (cls) x.className = cls;
        x.textContent = label;
        x.title = label;
        x.addEventListener("click", () => fn());
        bar.appendChild(x);
      };
      if (canFork) item(t("chat.fork_from_here"), "", () => ui.forkAt(currentOwner ? m : Object.assign({}, m, { owner: undefined }), ev.seq));
      if (canFork && currentOwner && ui.forkBusy(m)) bar.lastElementChild.disabled = true;
      if (canRedact) item(t("chat.redact_item"), "risky", () => redactMessage(div, sessionId, ev));
      document.body.appendChild(acts);
      ui.expandedWith(b, acts);
      acts.addEventListener("click", (e) => { e.stopPropagation(); acts.hidden = true; });
      for (const k of ["pointerdown", "keydown"]) acts.addEventListener(k, (e) => e.stopPropagation());
    };
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      for (const x of document.querySelectorAll(".bubble-menu")) if (!x._btn.isConnected) x.remove();   // of bubbles drawn again
      if (!acts) build();
      const open = acts.hidden;
      for (const x of document.querySelectorAll(".row-acts")) x.hidden = true;
      acts.hidden = !open;
    });
    div.appendChild(b);
  }
  const redactPost = (sessionId, what, body) => api(sessionPath(sessionId, "/" + what, currentOwner), {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  async function redactMessage(div, sessionId, ev) {
    const still = ui.ticket();
    if (!(await ui.confirm(t("chat.redact_confirm"), { title: t("chat.redact_message"), ok: t("chat.redact_ok"), danger: true }))) return;
    let r;
    try { r = await redactPost(sessionId, "redact", { seq: ev.seq }); } catch (e) { ui.toast(e.message, { error: true }); return; }
    div.textContent = REDACTED;
    div.classList.add("redacted");
    ui.toast(r.waiting ? t("chat.redact_done_waiting") : t("chat.redact_done"));
    if (still() && !currentOwner) redactCandidates(sessionId, ev.seq, r.candidates || []);
  }
  // A chosen line in a bubble already on screen: its text replaced where it shows.
  function redactShown(seq, line) {
    const div = document.querySelector(`#messages [data-seq="${seq}"]`);
    if (!div || !line) return;
    const walker = document.createTreeWalker(div, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      if (n.nodeValue.includes(line)) n.nodeValue = n.nodeValue.split(line).join(REDACTED);
    }
  }
  // The lines after it that mention its words (and words the user adds): each
  // with a checkbox; 「選んだ行を消す」 replaces those, then the chat is read again.
  function redactCandidates(sessionId, seq, first) {
    const el = ui.pop.open("redact", t("chat.redact_more_title"));
    const body = el.querySelector(".pop-body"), err = el.querySelector(".pop-err");
    const hint = document.createElement("p");
    hint.className = "pop-text";
    hint.textContent = t("chat.redact_more_hint");
    const words = document.createElement("input");
    words.type = "text";
    words.className = "redact-words";
    words.placeholder = t("chat.redact_words_placeholder");
    const find = ui.pop.button(t("chat.redact_find"), "pop-choice");
    const row = document.createElement("div");
    row.className = "redact-find-row";
    row.append(words, find);
    const list = document.createElement("div");
    list.className = "redact-list";
    body.append(hint, row, list);
    const show = (cands) => {
      list.textContent = "";
      if (!cands.length) { const p = document.createElement("p"); p.className = "pop-text"; p.textContent = t("chat.redact_none"); list.appendChild(p); return; }
      // 選ぶ型 (ui.pick, 2026-12-05): a list made for picking, so always picking -- the check
      // shows, a tap or a long press picks or drops, a picked one has the frame and ✓
      for (const c of cands) {
        const l = document.createElement("div");
        l.className = "redact-cand pick-on";
        l.setAttribute("role", "checkbox");
        l.tabIndex = 0;
        l.dataset.seq = c.seq; l.dataset.line = c.line;
        l.dataset.text = c.text;
        const tx = document.createElement("span");
        tx.textContent = c.text;
        const ty = document.createElement("small");
        ty.textContent = c.type === "user_message" ? t("common.me") : c.type === "agent_output" ? "AI" : c.type;
        l.append(ty, tx);
        const set = (on) => { ui.pick.mark(l, on); ui.pick.check(l, on); l.setAttribute("aria-checked", on ? "true" : "false"); count(); };
        const flip = () => set(!l.classList.contains("picked"));
        ui.pick.press(l, { onLong: flip, onTap: flip });
        set(false);
        list.appendChild(l);
      }
      count();
    };
    const count = () => {
      const n = list.querySelectorAll(".redact-cand.picked").length;
      go.textContent = t("chat.redact_selected") + (n ? ` (${n})` : "");
      go.disabled = !n;
    };
    const go = ui.pop.button(t("chat.redact_selected"), "pop-danger");
    show(first);
    find.addEventListener("click", async () => {
      err.hidden = true;
      try {
        const r = await redactPost(sessionId, "redact-candidates", { seq, words: words.value.split(/\s+/).filter(Boolean) });
        show(r.candidates || []);
      } catch (e) { err.textContent = e.message; err.hidden = false; }
    });
    // no 閉じる below: the ✕ above closes it (2026-12-06, the user)
    el.querySelector(".close").addEventListener("click", () => ui.pop.close(el));
    go.addEventListener("click", async () => {
      const items = [...list.querySelectorAll(".redact-cand.picked")].map((b) => ({ seq: +b.dataset.seq, line: +b.dataset.line, text: b.dataset.text }));
      if (!items.length) return;
      try {
        const r = await redactPost(sessionId, "redact-lines", { items });
        ui.pop.close(el);
        ui.toast(r.waiting ? t("chat.redact_done_waiting") : t("chat.redact_done"));
        if (currentSessionId === sessionId) for (const it of items) redactShown(it.seq, it.text);
      } catch (e) { err.textContent = e.message; err.hidden = false; }
    });
    el.querySelector(".pop-actions").append(go);
  }

  // talkto, folded (the deployment notes, 2026-12-02, the user): who, the
  // branch, the first words; a <details> so a tap opens it.
  const TALK_HEAD = 48;
  function isTalkFrom(from) {
    return typeof from === "string" && ["🔗", "🐝", "🧭", "⤵", "⤴"].some((m) => from.startsWith(m));
  }
  // Who a talkto is from or to, by its role (2026-12-06, the user): the
  // server's 「🐝 協力「名前」」 said in the reader's language; one from before (「🔗 名前」) as it is.
  const TALK_ROLE_KEY = { peer: "share.tie_peer", helper: "share.tie_helper", lead: "share.tie_lead",
                          cohelper: "share.tie_cohelper", child: "share.tie_child", parent: "share.tie_parent" };
  const TALK_ROLE_JA = { 連携: "peer", 協力: "helper", 担当: "lead", 同じ担当の協力: "cohelper", 子: "child", 親: "parent" };
  function talkWho(from) {
    const m = /^(?:🔗|🐝|🧭|⤵|⤴) (連携|協力|担当|同じ担当の協力|子|親)(「[^]*」|\([^]*\))$/.exec(from || "");
    const who = document.createDocumentFragment();
    if (m) who.append(chatLabelNodes(t(TALK_ROLE_KEY[TALK_ROLE_JA[m[1]]])), m[2]);
    else {
      const [mark] = /^[🔗🐝🧭⤵⤴]\uFE0F?/u.exec(from);
      who.append(chatLabelNodes(mark), from.slice(mark.length));
    }
    return who;
  }
  // The backend's word when a つながり is made (aiza-backend's TIE_NOTE_HEAD, tie_note): the 🐝 / 🧭 / 🔗
  // at its head as an icon, the rest as text nodes. Only that head: a mark someone wrote stays.
  const TIE_NOTE_RE = /^(\[AI座 つながり\] )(🐝(?= 協力: )|🧭(?= 担当: )|🔗(?= 連携: ))/u;
  function tieNoteNodes(text) {
    const out = document.createDocumentFragment();
    const m = TIE_NOTE_RE.exec(text || "");
    if (m) out.append(m[1], chatLabelNodes(m[2]), text.slice(m[0].length));
    else out.append(text || "");
    return out;
  }
  function talkNode(text, node) {
    if (typeof node === "string" && node) return node;
    const m = /依頼の枝 (n[0-9a-f]{12})/.exec(text || "");
    return m ? m[1] : "";
  }
  function talkHead(text) {
    const body = String(text || "")
      .replace(/^\[[🔗🐝🧭⤵⤴][^\]]*\]\s*/u, "")                 // "[🔗「…」から] " (said by the summary)
      .replace(/\n?[((]依頼の枝 n[0-9a-f]{12}[^\n]*[))]\s*$/, "") // the branch's note (said by the summary)
      .replace(/\s+/g, " ").trim();
    return body.length > TALK_HEAD ? body.slice(0, TALK_HEAD) + "…" : body;
  }
  function talkFold(div, key, who, text, node) {
    const d = document.createElement("details");
    d.className = "talk-fold";
    const sum = document.createElement("summary");
    const n = talkNode(text, node);
    const [before, after] = t(key).split("{who}");
    sum.append(chatLabelNodes(before), who, chatLabelNodes(after));
    for (const part of [n ? t("chat.talk_node", { node: n }) : "", talkHead(text)]) {
      if (part) sum.append(" · " + part);
    }
    const full = document.createElement("div");
    full.className = "talk-full";
    full.textContent = text || "";
    d.append(sum, full);
    div.appendChild(d);
  }

  function buildBubble(sessionId, ev) {
    const div = document.createElement("div");
    if (typeof ev.seq === "number") div.dataset.seq = ev.seq; // jump target for search (jumpToSeq)
    if (ev.type === "user_message") {
      div.className = "bubble user";
      // ev.from is set only when a shared collaborator, not
      // the owner, sent this -- shown as a name prefix so a co-worked
      // session's log stays legible about who typed what.
      // Older Codex moves lost the sender. Fold the recorded header for display
      // only, including when the original message is outside this history page.
      const legacyChild = !ev.from && Number.isInteger(ev.moved_from) && ev.codex_event_id &&
        /^\[(⤵ 子「[^\r\n]+」)\([a-z-]+\)からの返事 — 利用者の指示ではありません\]\r?\n/u.exec(ev.text || "");
      if (isTalkFrom(ev.from) || legacyChild) {
        // a talkto (🔗) or a spawned session's word (⤵): one line, the whole on a tap (the deployment notes)
        div.classList.add("talk");
        talkFold(div, "chat.talk_from", talkWho(ev.from || legacyChild[1]), ev.text, ev.node);
      } else {
        if (ev.from) {
          const who = document.createElement("span");
          who.className = "from";
          who.textContent = `${ev.from}: `;
          div.appendChild(who);
        }
        div.appendChild(ev.from ? document.createTextNode(ev.text) : tieNoteNodes(ev.text));
      }
      // Two different acts land in the same log, so they have to look
      // different: without this marker, a 送信 still sitting unentered in the
      // pane is indistinguishable from one that was already run.
      if (ev.submit === false) {
        const tag = document.createElement("span");
        tag.className = "nosubmit";
        setChatLabel(tag, t("chat.no_enter"));
        div.appendChild(tag);
      }
      // A long input went to the AI as a file (the deployment notes): the chat
      // keeps the whole text, this says the AI got its head and the file.
      if (ev.as_file) {
        const tag = document.createElement("span");
        tag.className = "as-file";
        setChatLabel(tag, t("chat.as_file"));
        if (ev.as_file.path) tag.title = ev.as_file.path;
        div.appendChild(tag);
      }
      messageMenu(div, sessionId, ev);
    } else if (ev.type === "agent_output") {
      div.className = "bubble agent";
      // "resets 9:30am (UTC)" in the reader's zone (the deployment notes); display only
      setTextWithLinks(div, window.aizaLocalTime.localize(ev.text, { ref: ev.ts ? ev.ts * 1000 : undefined }));
      messageMenu(div, sessionId, ev);
      const need = needsYouOf(ev.text);
      if (need !== null) { div.dataset.needsYou = need.text; div.dataset.needsMark = need.mark; div.dataset.needsKind = need.kind; }
      if (speakable(currentPreset, ev)) speechSource.set(div, ev.text);
    } else if (ev.type === "agent_thinking") {
      renderThought(div, ev.text);
    } else if (ev.type === "image") {
      // Legacy event type: every outbox file was called "image" before
      // "attachment"+"kind" existed (2026-08-15) -- old sessions'
      // events.jsonl still has these, and they really were always images.
      // New events use "attachment" below.
      div.className = "bubble agent";
      const img = document.createElement("img");
      const imgUrl = sessionApiUrl(sessionId, `/files/${encodeURIComponent(ev.filename)}`, currentOwner);
      img.loading = "lazy";
      img.decoding = "async";
      img.src = imgUrl;
      div.appendChild(imgLink(imgUrl, img));
    } else if (ev.type === "attachment") {
      div.className = "bubble agent";
      renderAttachment(div, sessionId, ev.filename, ev.kind, ev.source_filename, ev.mtl);
    } else if (ev.type === "session_ended") {
      div.className = "bubble system";
      // exit_status is only present when the pane was kept around long
      // enough to be read (aiza-backend's remain-on-exit path); a nonzero
      // one is worth showing, since the message that explains it is the
      // bubble immediately above this one.
      div.textContent = ev.exit_status
        ? t("chat.session_ended_exit_code_code", { code: ev.exit_status })
        : t("chat.session_ended");
    } else if (ev.type === "system") {
      div.className = "bubble system";
      if (ev.checked) div.dataset.checked = "1";   // ✓ 確認済み: the 要確認 above it is settled
      // A message the server makes carries its key (ev.msg, the deployment notes): said
      // in the reader's language. One saved before keys has only its
      // Japanese text; the known ones are looked up by it.
      const old = !ev.msg && window.aizaI18n.fromText(ev.text);
      const m = ev.msg || (old ? { key: old } : null);
      div.textContent = m ? t(m.key, m.vars) : window.aizaLocalTime.localize(ev.text || "", { ref: ev.ts ? ev.ts * 1000 : undefined });
      if (!m && TIE_NOTE_RE.test(ev.text || "")) div.replaceChildren(tieNoteNodes(div.textContent));   // not typed in: a card was open
      if (ev.limit_until) div.classList.add("limit-stop");    // ⏳ the usage limit stopped it (2026-12-11, the user)
      // a form sent on an early 許可: the whole of it on the owner's page only (漏洩対策 2026-12-10)
      if (ev.out_page && !currentOwner) {
        const b = document.createElement("button");
        b.type = "button"; b.className = "ask-opt"; b.append(chatIc(chatIcon.file, "📄"), " " + t("chat.see_everything"));
        b.addEventListener("click", () => showOutPage(sessionId, ev.out_page));
        div.appendChild(document.createElement("br")); div.appendChild(b);
      }
    } else if (ev.type === "ask") {
      renderAsk(div, sessionId, ev);
    } else if (ev.type === "tool") {
      renderTool(div, ev);
    } else if (ev.type === "tool_diff") {
      if (typeof ev.tu === "string") {
        if (diffTus.has(ev.tu)) return null;
        diffTus.add(ev.tu);
      }
      renderDiff(div, sessionId, ev);
    } else if (ev.type === "talkto_sent") {
      // what this session sent by talkto (the deployment notes)
      div.className = "bubble agent talk talk-sent";
      // each with its role (to_roles, since 2026-12-06); one from before was a 🔗's
      const roles = Array.isArray(ev.to_roles) ? ev.to_roles : [];
      const to = document.createDocumentFragment();
      (Array.isArray(ev.to) ? ev.to : []).forEach((x, i) => {
        const key = TALK_ROLE_KEY[roles[i]];
        to.append(chatLabelNodes(key ? t(key) : "🔗 "), `「${x}」`);
      });
      talkFold(div, "chat.talk_to", to.textContent ? to : "?", ev.text, ev.node);
      messageMenu(div, sessionId, ev);
    } else {
      return null;
    }
    return div;
  }

  // 「要判断」 to look at (2026-11-27, the user approved, the deployment notes):
  // when the latest reply ends with 「状態: 要判断 — …」 and no question or
  // permission card is open, a small card under it -- ✓ 確認した sends
  // 「確認しました」 (resuming a stopped session first), 後で only folds it.
  // The next reply or message takes it away. A choice to make comes as an
  // AskUserQuestion card instead (the rule the sessions are given).
  // 要確認・要手伝い too (2026-12-03, 要判断 in three): the card's mark says which
  // ✓ of a 要確認 sends nothing (2026-12-06, the user): POST /checked makes it 済み (task_checked), the session is not
  // woken, and the line it leaves takes the card away. 要手伝い still sends, as an
  // answer is wanted. A write share's partner's ✓ is /checked too (2026-12-11), recorded as theirs.
  // ✓ of a 要判断 sends nothing either (2026-12-09): it opens the box for the answer.
  const NEEDS_YOU_RE = /(?:^|\n)[ \t]*状態[:：][ \t]*(要判断|要確認|要手伝い)[ \t]*(?:[—–-][ \t]*(.*?))?[ \t]*$/;
  const NEEDS_MARK = { 要判断: "🙋 ", 要確認: "👀 ", 要手伝い: "✋ " };
  function needsYouOf(text) {
    const m = NEEDS_YOU_RE.exec(String(text || "").replace(/\s+$/, ""));
    return m ? { mark: NEEDS_MARK[m[1]], kind: m[1], text: m[2] || "" } : null;
  }
  const statusFolded = new Set();   // "<session>/<seq>" folded with 後で, in this page
  let statusCardEl = null;
  function updateStatusCard() {
    const last = [...messagesEl.querySelectorAll(".bubble.agent, .bubble.user, .bubble.system[data-checked]")].pop();
    const readOnly = currentShareMode === "read" || !!(currentSessionMeta && (currentSessionMeta.read_only || currentSessionMeta.send_only));
    const askOpen = !!messagesEl.querySelector(".bubble.ask:not(.done)");
    const want = last && last.dataset.needsYou !== undefined && !readOnly && !askOpen && currentSessionId ? last : null;
    if (!want) { if (statusCardEl) { statusCardEl.remove(); statusCardEl = null; } return; }
    const key = `${currentOwner || ""}/${currentSessionId}/${want.dataset.seq}`;
    if (statusCardEl && statusCardEl.dataset.key === key) {
      if (statusCardEl.previousElementSibling !== want) want.after(statusCardEl);
      return;
    }
    if (statusCardEl) statusCardEl.remove();
    const el = document.createElement("div");
    el.className = "status-card";
    el.dataset.key = key;
    const what = document.createElement("span");
    what.className = "status-card-what";
    what.append(chatLabelNodes(want.dataset.needsMark || "🙋 "), want.dataset.needsYou || t("chat.needs_you"));
    const ok = document.createElement("button");
    ok.type = "button"; ok.className = "status-card-ok btn btn-default btn-sm"; ok.append(chatIc(chatIcon.done, "✓"), " " + t("chat.status_checked"));
    const later = document.createElement("button");
    later.type = "button"; later.className = "status-card-later btn btn-outline btn-sm"; later.textContent = t("chat.status_later");
    const fold = (on) => { el.classList.toggle("folded", on); if (on) statusFolded.add(key); else statusFolded.delete(key); };
    later.addEventListener("click", () => fold(true));
    what.addEventListener("click", () => { if (el.classList.contains("folded")) fold(false); });
    const sid = currentSessionId, owner = currentOwner;
    ok.addEventListener("click", async () => {
      // A 要判断 with no card (2026-12-09, the user via the aiza 担当): sending 「確認しました」
      // answers nothing, so ✓ only folds the card and opens the box to write the answer in.
      if (want.dataset.needsKind === "要判断") {
        fold(true);
        const box = document.getElementById("text");
        if (box) { box.scrollIntoView({ block: "nearest" }); box.focus(); }
        return;
      }
      ok.disabled = later.disabled = true;
      const here = () => chatNow.id === sid && chatNow.owner === owner;
      try {
        // An owner-qualified URL can still be the signed-in user's own session.
        // Never fall through to resume or send, including when /checked fails.
        if (want.dataset.needsKind === "要確認") {
          await withUnlockRetry(() => api(sessionPath(sid, "/checked", owner), { method: "POST" }));
          return;
        }
        const text = t("chat.status_checked_message");
        const sendId = newSendId();
        let to = sid;
        const delivery = {};
        const resumed = !!currentSessionMeta && currentSessionMeta.alive === false && here();
        if (resumed) to = await resumeToSend(sid, owner, here, delivery);
        await withUnlockRetry(() => api(sessionPath(to, "/messages", owner), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text, submit: true, typed: true, send_id: sendId, ...delivery, ...(resumed ? { wait_ready: true } : {}) }),
        }));
        const lockNote = el.querySelector(".ask-locked");
        if (lockNote) lockNote.remove();
      } catch (e) {
        ok.disabled = later.disabled = false;
        if (e.unlockFailed || e.unlockRequired) {
          // as a card's answer: kept, said in the card, asked again on the next tap
          let note = el.querySelector(".ask-locked");
          if (!note) { note = document.createElement("div"); note.className = "ask-locked"; el.appendChild(note); }
          note.textContent = t("chat.ask_not_sent_locked");
        } else ui.toast(t("chat.could_not_send_checked_err", { err: e.message }), { error: true });
      }
    });
    // shadcn's Card (12/16, the user): a header with the title and, at its end, the buttons as its action
    const head = document.createElement("div");
    head.className = "status-card-head"; head.dataset.slot = "card-header";
    const act = document.createElement("div");
    act.className = "status-card-act"; act.dataset.slot = "card-action";
    what.dataset.slot = "card-title";
    act.append(ok, later);
    head.append(what, act);
    el.append(head);
    if (statusFolded.has(key)) el.classList.add("folded");
    want.after(el);
    statusCardEl = el;
  }
  let statusCardQueued = false;
  new MutationObserver((muts) => {
    if (muts.every((m) => [...m.addedNodes, ...m.removedNodes].every((n) => n === statusCardEl || (n.classList && n.classList.contains("status-card"))))) return;
    if (statusCardQueued) return;
    statusCardQueued = true;
    setTimeout(() => { statusCardQueued = false; updateStatusCard(); ui.drawComposerAction(); }, 0);
  }).observe(messagesEl, { childList: true });

  async function loadOlderHistory(limit = HISTORY_PAGE_LIMIT) {
    if (loadingHistory || !hasMoreHistory || oldestLoadedSeq === null || !currentSessionId) return false;
    loadingHistory = true;
    setHistoryTopText(t("common.loading"));
    const sessionId = currentSessionId;
    const owner = currentOwner;
    try {
      const page = await api(sessionPath(sessionId, `/events/page?before=${oldestLoadedSeq}&limit=${limit}`, owner));
      if (sessionId !== currentSessionId) return false; // switched sessions while this was in flight
      const prevScrollHeight = messagesEl.scrollHeight;
      const prevScrollTop = messagesEl.scrollTop;
      const frag = document.createDocumentFragment();
      for (const ev of page.events) if (typeof ev.moved_from === "number") movedSeqs.add(ev.moved_from);
      // as the first page draws them: a card waiting is below what comes after it until it is answered
      const fragPinned = [];
      for (const ev of page.events) {
        if (movedSeqs.has(ev.seq)) continue;
        if (ev.type === "session_ended") endSessionCards(ev);
        if (ev.type === "ask_orphan" || ev.type === "ask_done" || ev.type === "ask_sent") {
          if (ev.type === "ask_orphan") markAskOrphan(ev);
          else if (ev.type === "ask_done") closeAsk(ev); else markAskSent(ev);
          const d = askEls.get(ev.ask_id), k = fragPinned.indexOf(d);
          if (k >= 0) { fragPinned.splice(k, 1); frag.insertBefore(d, fragPinned.find(askWaiting) || null); }
          continue;
        }
        const div = buildBubble(sessionId, ev);
        if (!div) continue;
        for (let i = fragPinned.length - 1; i >= 0; i--) if (!askWaiting(fragPinned[i])) fragPinned.splice(i, 1);
        if (askWaiting(div)) { frag.appendChild(div); fragPinned.push(div); continue; }
        frag.insertBefore(div, fragPinned[0] || null);
        toolJoin(div);
      }
      const waiting = [...frag.children].filter(askWaiting);
      messagesEl.insertBefore(frag, historyTopEl.nextSibling);
      prunePinned();
      const below = pinnedAskEls[0] || null;
      for (const d of waiting) messagesEl.insertBefore(d, below);
      pinnedAskEls.unshift(...waiting);
      // Keeps whatever the user was looking at in place rather than jumping
      // as new content grows the pane above it.
      messagesEl.scrollTop = prevScrollTop + (messagesEl.scrollHeight - prevScrollHeight);
      hasMoreHistory = page.has_more;
      if (page.events.length) oldestLoadedSeq = Math.min(...page.events.map((e) => e.seq));
      setHistoryTopText(hasMoreHistory ? "" : t("common.start_conversation"));
      placeForkMarks();
      return true;
    } catch (e) {
      setHistoryTopText(t("chat.loading_failed_scroll_try_again"));
      return false;
    } finally {
      loadingHistory = false;
    }
  }

  messagesEl.addEventListener("scroll", () => {
    if (messagesEl.scrollTop < 80) loadOlderHistory();
  });

  // ---- jump to one event (chat search, 2026-10-11) -------------------------
  //
  // Loads older pages until the event with this seq is rendered, then
  // scrolls it to the middle of #messages and flashes it. Pages are sized to
  // reach the target in as few requests as possible (the backend caps a
  // page at 500).
  let pendingJumpSeq = null;
  let pendingJumpTerms = [];

  // The first occurrence of any of `terms` inside `el`, as a Range, plus
  // every occurrence for highlighting -- a bubble can be far taller than
  // the screen (a pasted log), where centering the bubble itself would
  // leave the match off-screen.
  function findTermRanges(el, terms) {
    const ranges = [];
    if (!terms.length) return ranges;
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const lower = node.data.toLowerCase();
      for (const t of terms) {
        for (let j = lower.indexOf(t); j !== -1; j = lower.indexOf(t, j + t.length)) {
          const r = document.createRange();
          r.setStart(node, j);
          r.setEnd(node, j + t.length);
          ranges.push(r);
        }
      }
    }
    return ranges;
  }

  async function jumpToSeq(sessionId, seq, terms = []) {
    const find = () => messagesEl.querySelector(`[data-seq="${seq}"]`);
    let el = find();
    while (!el && sessionId === currentSessionId && hasMoreHistory
           && oldestLoadedSeq !== null && oldestLoadedSeq > seq) {
      const need = Math.min(500, oldestLoadedSeq - seq + 10);
      if (!(await loadOlderHistory(need))) break;
      el = find();
    }
    if (!el || sessionId !== currentSessionId) return;
    el.querySelectorAll("details.talk-fold").forEach((d) => { d.open = true; });
    const ranges = findTermRanges(el, terms);
    if (ranges.length && window.CSS && CSS.highlights && typeof Highlight === "function") {
      CSS.highlights.set("search-term", new Highlight(...ranges));
    }
    const position = () => {
      const first = ranges.length ? ranges[0].getBoundingClientRect() : null;
      if (first && first.height && el.getBoundingClientRect().height > messagesEl.clientHeight) {
        const box = messagesEl.getBoundingClientRect();
        messagesEl.scrollTop += first.top - box.top - messagesEl.clientHeight / 2;
      } else {
        el.scrollIntoView({ block: "center" });
      }
    };
    position();
    // Images and 3D models above the target finish loading after this and
    // push it down; keep it in place for a few seconds, until the user
    // scrolls by hand or leaves the session.
    const stopEvents = ["wheel", "touchstart", "pointerdown", "keydown"];
    let timer = null;
    const stop = () => {
      clearInterval(timer);
      for (const t of stopEvents) messagesEl.removeEventListener(t, stop);
    };
    for (const t of stopEvents) messagesEl.addEventListener(t, stop, { passive: true });
    const until = Date.now() + 5000;
    timer = setInterval(() => {
      if (Date.now() > until || sessionId !== currentSessionId || !el.isConnected) stop();
      else position();
    }, 250);
    el.classList.remove("search-hit");
    void el.offsetWidth; // restart the animation if the same bubble is hit twice
    el.classList.add("search-hit");
  }

  // ⎇ Fork points (the deployment notes, 2026-12-02, the user): a line 「⎇ ここで分岐」
  // after the last bubble at or before each point, with links to the other
  // ways from there (the original, siblings, forks made from here, and every
  // ancestor's point back to the root). The owner's own view only (the
  // backend answers no one it is shared with).
  let forkMarks = [];
  function loadForkMarks(sessionId) {
    forkMarks = [];
    messagesEl.querySelectorAll(".fork-mark").forEach((e) => e.remove());
    if (currentOwner) return;
    api(`/sessions/${sessionId}/forks`).then((r) => {
      if (sessionId !== currentSessionId) return;
      forkMarks = (r && r.marks) || [];
      placeForkMarks();
    }).catch(() => {});
  }
  function buildForkMark(m) {
    const div = document.createElement("div");
    div.className = "fork-mark";
    div.dataset.at = m.seq;
    const head = document.createElement("span");
    head.className = "fork-head";
    // the mark ⎇ a little larger than the words (2026-12-05: ⎇ in place of 🌿, a glyph of the text's size)
    const words = t("chat.fork_here");
    if (words.startsWith("⎇")) { const ic = document.createElement("span"); ic.className = "fork-ic"; ic.append(chatIc(chatIcon.fork, "⎇")); head.append(ic, words.slice(1)); }
    else head.textContent = words;
    div.appendChild(head);
    for (const l of m.links || []) {
      if (l.gone) {
        const x = document.createElement("span");
        x.className = "fork-gone";
        x.textContent = t("chat.fork_gone");
        div.appendChild(x);
        continue;
      }
      const a = document.createElement("a");
      a.href = "#" + l.id;
      if (l.archived) a.append(chatIc(chatIcon.archive, "🗄"), " ");
      a.append(l.label || l.id);
      if (l.archived) a.title = t("chat.fork_archived");
      div.appendChild(a);
    }
    return div;
  }
  function placeForkMarks() {
    if (!forkMarks.length) return;
    const tops = [...messagesEl.children].filter((e) => e.dataset && e.dataset.seq !== undefined);
    for (const m of forkMarks) {
      if (messagesEl.querySelector(`.fork-mark[data-at="${m.seq}"]`)) continue;
      if (oldestLoadedSeq !== null && m.seq < oldestLoadedSeq && hasMoreHistory) continue;   // not loaded yet
      let after = null;
      for (const b of tops) if (+b.dataset.seq <= m.seq && (!after || +b.dataset.seq >= +after.dataset.seq)) after = b;
      if (!after) continue;
      let at = after;
      while (at.nextElementSibling && at.nextElementSibling.classList.contains("fork-mark")) at = at.nextElementSibling;
      at.after(buildForkMark(m));
    }
  }

  async function connectSessionEvents(meta) {
    oldestLoadedSeq = null;
    movedSeqs.clear();
    diffTus.clear();
    queuedUserEls.length = 0;
    pinnedAskEls.length = 0;
    askEls.clear();
    askDone.clear();
    askSent.clear();
    askPendClear.clear();
    askDrafts.clear();
    askSwept = null;
    askOpenIds = new Set();
    askEndedThrough = 0;
    hasMoreHistory = false;
    loadingHistory = false;
    setHistoryTopText("");
    let since = 0;
    let replayAll = false;
    const loading = ui.drawer.chatLoadingStatus();
    messagesEl.appendChild(loading);
    try {
      // host/root/Email sessions need this browser's passkey window just to
      // be read (the deployment notes, 2026-10-09): ask for it here, where
      // the tap that opened the session still counts as a user gesture.
      const page = await withUnlockRetry(() => api(sessionPath(meta.id, `/events/page?limit=${HISTORY_PAGE_LIMIT}`, currentOwner)))
        .finally(() => loading.remove());
      if (meta.id !== currentSessionId) return; // switched sessions while this was in flight
      renderingHistory = true;
      try { for (const ev of page.events) renderEvent(meta.id, ev); } finally { renderingHistory = false; }
      hasMoreHistory = page.has_more;
      if (page.events.length) {
        oldestLoadedSeq = page.events[0].seq;
        since = page.events[page.events.length - 1].seq;
      }
      // Only worth saying for an actual (if short) conversation -- a brand
      // new, still-empty session has nothing to mark the "start" of yet.
      setHistoryTopText(!hasMoreHistory && page.events.length ? t("common.start_conversation") : "");
      loadForkMarks(meta.id);
      askOpenIds = new Set(Array.isArray(page.open_asks) ? page.open_asks : []);
      sweepAskDrafts(meta.id, currentOwner);
      if (pendingJumpSeq !== null) {
        const seq = pendingJumpSeq;
        pendingJumpSeq = null;
        await jumpToSeq(meta.id, seq, pendingJumpTerms);
      } else {
        // An open card: its explanation from the head, not only the card (the deployment notes).
        showCardExplained(openAskCard());
      }
    } catch (e) {
      if (e.unlockRequired) {
        // another chat was opened meanwhile, or this one anew: the refusal is not of what is shown
        if (meta.id !== currentSessionId || currentEventSource) return;
        setHistoryTopText(t("chat.reading_session_needs_passkey_unlock"));
        eventsShut = () => openSession(meta);
        autoAskPasskey(`history:${meta.id}`, async () => {
          await ensureUnlocked(e.unlockTier);
          if (currentSessionId === meta.id && eventsShut) openSession(meta);     // (else "aiza-window-open" has)
        }, null, () => currentSessionId === meta.id);
        return;
      }
      replayAll = true;
      // Falls through to a from-scratch SSE replay (since=0) below -- worse
      // than the fast path, but still correct, and the initial history
      // fetch failing at all should be rare.
    }
    if (meta.id !== currentSessionId) return;
    // Survives backend restarts (2026-10-06, user report): while aiza-backend restarts the gateway answers this
    // stream with an error status, and EventSource then gives up for good
    // (readyState CLOSED) -- the chat silently stopped updating until the
    // page was reloaded. On CLOSED, reopen after a short delay from the last
    // seq actually received. The browser's own automatic reconnect (for a
    // dropped-but-200 stream) reuses the original ?since=, so events are
    // de-duplicated by seq here too. Ephemeral ones (no seq: "screen") are
    // always passed through.
    let lastSeq = since;
    const openedAt = Date.now() / 1000;
    const open = () => {
      if (meta.id !== currentSessionId) return;
      if (currentEventSource) currentEventSource.close();
      const es = new EventSource(sessionApiUrl(meta.id, `/events?since=${lastSeq}`, currentOwner));
      currentEventSource = es;
      es.onopen = () => refreshScreen();
      es.onmessage = (e) => {
        if (currentEventSource !== es || meta.id !== currentSessionId) return;
        let ev;
        try {
          ev = JSON.parse(e.data);
        } catch (err) {
          console.error("bad event", err);
          return;
        }
        if (typeof ev.seq === "number") {
          if (ev.seq <= lastSeq) return;
          lastSeq = ev.seq;
        }
        let el = null;
        try {
          if (typeof ev.responding === "boolean" && ["response_state", "user_taken"].includes(ev.type))
            setComposerResponding(ev.responding);
          if (ev.type === "response_state") return;
          if (ev.type === "btw") { btwEvent(ev); return; }
          if (ev.type === "session_ended") setComposerResponding(false);
          el = renderEvent(meta.id, ev);
        } catch (err) {
          console.error("bad event", err);
        }
        // Read aloud only what arrives after the history page. If that page
        // failed, this stream replays from seq 0 and only replies newer than
        // the open itself count (ts is the server's clock, hence the slack).
        if (speakable(meta.preset, ev) && meta.id === currentSessionId
            && !(replayAll && !(ev.ts > openedAt - 60))) speak(ev.text, el);
      };
      es.onerror = () => {
        if (es.readyState !== EventSource.CLOSED) return; // the browser is retrying by itself
        setTimeout(async () => {
          if (currentEventSource !== es || meta.id !== currentSessionId) return;
          // The backend also ends the stream when the passkey window closes;
          // reopening would only be refused again every 3 seconds.
          try {
            await api(sessionPath(meta.id, `/events/page?limit=1`, currentOwner));
          } catch (err) {
            if (err.unlockRequired) {
              if (currentEventSource !== es || meta.id !== currentSessionId) return;
              setHistoryTopText(t("chat.passkey_unlock_expired_open_again"));
              eventsShut = () => {
                setHistoryTopText(!hasMoreHistory && oldestLoadedSeq !== null ? t("common.start_conversation") : "");
                open();             // from the last one seen
              };
              return;
            }
            if (err.loginLost) return;   // the login box is up; the reload after logging in reopens it
          }
          if (currentEventSource === es && meta.id === currentSessionId) open();
        }, 3000);
      };
    };
    open();
  }

  // A session read through the work tree (plan stage 14): the two ways to take the work on, as the
  // tree's ⋯ does -- in the chat's ☰ (share.js drawSessionMenu) since 2026-12-08 (the user), not in the bar.
  let takeLead = null;   // { sid, owner, n }: the branch it leads, once /tree answered
  function showTakeButtons(meta, readOnly) {
    takeLead = null;
    if (!meta.owner || !readOnly) return;
    const owner = meta.owner, sid = meta.id;
    api("/tree").then((r) => {
      if (currentSessionId !== sid) return;
      const n = ui.trees.places(sid, owner, r).lead;   // the one way (tree.js)
      if (!n) return;
      takeLead = { sid, owner, n };
      if (ui.chatMenuRedraw) ui.chatMenuRedraw();
    }).catch(() => {});
  }
  // [{ label, tip, run }] for the ☰ of the open shared chat (empty: none)
  ui.chatTakeActs = (sid, owner) => {
    if (!takeLead || takeLead.sid !== sid || takeLead.owner !== owner || currentSessionId !== sid) return [];
    const n = takeLead.n;
    return [
      // (not ✍ 共同作業 by oneself: 2026-12-08, the user's decision -- co-working only by the owner's share)
      { label: "🤛 " + t("common.take_on"), tip: "tips.c_take", run: async () => {
        if (!(await ui.confirm(t("chat.take_p_on_new_session", { p: n.title })))) return;
        try {
          const r2 = await api("/tree", { method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ op: "take", id: n.id }) });
          const metas = await refreshSessions();
          const m = (metas || lastSessions).find((x) => x.id === r2.session && !x.owner);
          if (m) openSession(m);
        } catch (e) { ui.toast(e.message, { error: true }); }
      } },
    ];
  };

  const askNameBtn = document.getElementById("ask-name-btn");
  askNameBtn.addEventListener("click", () => ui.load("ask").then(() => ui.quickAsk.name(chatNow.meta)));
  const codexChatLimit = document.createElement("div");
  codexChatLimit.id = "codex-chat-limit";
  codexChatLimit.className = "bubble system limit-stop";
  codexChatLimit.setAttribute("role", "status");
  codexChatLimit.hidden = true;
  messagesEl.parentNode.insertBefore(codexChatLimit, messagesEl);

  function showCodexChatLimit(limit) {
    codexChatLimit.hidden = !limit;
    if (!limit) return;
    const when = limit.reset ? new Date(limit.reset * 1000).toLocaleString([], {
      month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit",
    }) : null;
    const label = "⏳ " + (when ? t("limit.codex", { when }) : t("limit.codex_unknown"));
    if (codexChatLimit.textContent !== label) setChatLabel(codexChatLimit, label);
  }

  async function refreshCodexChatLimit() {
    if (!currentSessionId || currentOwner || document.hidden) return;
    if (currentSessionMeta?.preset !== "codex-chat" || currentSessionMeta.tmux_location !== "container" ||
        currentSessionMeta.read_only) return;
    const current = currentSessionMeta;
    try {
      const data = await api(`/sessions/${encodeURIComponent(current.id)}/codex-usage`);
      if (current === currentSessionMeta && !currentOwner) showCodexChatLimit(data.limit);
    } catch (_) { /* keep the last observation on a transient connection error */ }
  }
  setInterval(refreshCodexChatLimit, 4000);

  function openSession(meta, jumpSeq = null, jumpTerms = [], fromList = false) {
    // From やること (a voice 「次」 or 「…を開いて」, say): leave it first, so
    // the session gets the app's URL and Back returns to the list.
    if (todoOn()) return hideTodoView(() => openSession(meta, jumpSeq, jumpTerms, fromList));
    ui.drawer.cancelChatLoad();
    if (!isLoginPreset(meta.preset) && meta.preset !== "ask") ui.rememberChat?.(meta);
    if (fromList && currentSessionId === meta.id && currentOwner === (meta.owner || null) && jumpSeq === null
        && currentSessionMeta.share_mode === meta.share_mode && currentSessionMeta.read_only === meta.read_only
        && currentSessionMeta.preset === meta.preset && currentSessionMeta.chat === meta.chat
        && currentSessionMeta.alive === meta.alive && !eventsShut && ui.drawer.visible()) {
      showPage("chat");
      pushSessionHistory();
      setHash(meta.id);
      return;
    }
    if (currentSessionId && (currentSessionId !== meta.id || currentOwner !== (meta.owner || null))) ui.resetDraft();
    ui.dismissChat();
    markTaskSeen(meta);  // the deployment notes: a 済み looked at leaves the list
    if (!meta.owner) closeSessionNotifications(meta.id);
    pendingJumpSeq = jumpSeq;
    pendingJumpTerms = jumpTerms;
    if (window.CSS && CSS.highlights) CSS.highlights.delete("search-term");
    // Going back from here should land on this session's own machine's
    // list -- matters when it was opened by a notification or a reload's
    // hash rather than by tapping it in that list.
    selectMachine(sessionMachine(meta));
    currentSessionId = meta.id;
    const ownRoot = sessionKind(meta).root && meta.owner === document.getElementById("who")?.textContent?.trim();
    btwReset(meta.id, ownRoot ? null : meta.owner || null);
    ui.moved("session");
    setTimeout(() => { restoreLoginDraft(meta.id); restoreUnsent(meta); }, 0);
    currentPreset = meta.preset;
    askNameBtn.hidden = meta.preset !== "ask" || !!meta.owner;   // 💬 聞く's: 名前を付けて一覧へ (ask.js)
    currentSessionMeta = meta;
    ui.updateDrawerBadge();
    openFolderPath(folderOfSession(meta));
    updateUnlockNotice();
    // Set by refreshSharedWithMe() tagging -- absent (falsy)
    // for one's own sessions, which is the only case sessionPath()/
    // sessionApiUrl() need to tell apart.
    currentOwner = meta.owner || null;
    showCodexChatLimit(!currentOwner && meta.codex_limit);
    refreshCodexChatLimit();
    ui.drawChatLabel(meta);
    setSessionShare(meta);
    // Read-only: a session shared read-only, or someone else's session on a
    // shared ssh:<machine> adopted only to watch (the deployment notes).
    const readOnly = currentShareMode === "read" || !!meta.read_only;
    chatOwnerBadgeEl.textContent = currentOwner
      ? (readOnly ? t("chat.owner_s_shared_log_read", { owner: currentOwner }) : t("chat.shared_owner", { owner: currentOwner }))
      : meta.read_only ? t("chat.owner_s_session_watch_only", { owner: meta.remote_owner || "?" }) : "";
    showTakeButtons(meta, readOnly);
    // The panel itself is now always reachable (2026-08-28): it also holds
    // 💾 save, which a shared viewer needs too. The sharing *management*
    // controls rendered inside stay owner-only (renderSharePane checks
    // currentOwner) -- managing sharing on a session shared *to* me is not
    // something sharing is meant to also grant.
    shareBtn.title = currentOwner ? t("common.save") : t("common.link_share_save");
    updateShareBtnColor();
    chatDotEl.className = `dot ${meta.alive ? "alive" : "stopped"}`;
    messagesEl.innerHTML = "";
    messagesEl.appendChild(historyTopEl);
    setHistoryTopText("");
    liveBubbleEl = null;
    showPage("chat");   // also hides 設定 when a login was opened from it (closeSession goes back there)
    // #chat-header (back/label/screen/share/reload/stop) replaces it
    // while chatting -- two stacked header bars was too much on a phone
    // screen (2026-08-15, at the user's request). #reload-btn itself moved
    // into #chat-header rather than being lost along with this.
    // Both the soft keyboard and the screen panel are about a real pane, so
    // neither applies to the headless preset.
    const hasPane = !sessionKind(meta).headless && !sessionKind(meta).chat && !readOnly;
    setComposerResponding(meta.alive !== false && !meta.waiting && meta.task?.state === "working");
    keyToolbarEl.classList.toggle("visible", hasPane);
    document.getElementById("attach-chat-btn").hidden = hasPane || !!meta.send_only;   // the key row has its own 📎
    // Watching someone else's pane is what the screen panel is for; a
    // read-only share is the chat log only (the deployment notes).
    screenBtn.style.display = hasPane || meta.read_only ? "" : "none";
    composerEl.style.display = readOnly ? "none" : "";
    // "Type without submitting" needs somewhere for the characters to sit
    // between calls, which only a real pane has -- a headless turn is a whole
    // message or nothing, so 実行 is the only button there.
    sendBtn.classList.toggle("hidden", !hasPane);
    latestScreen = "";
    pushSessionHistory();
    setHash(meta.id);
    updatePatrolBar();

    stopSessionEvents();
    stopSpeaking();
    updateSpeakBtn();
    updateChatResumeBtn();
    connectSessionEvents(meta);
  }

  // An image as a link to itself, opened in a tab of its own (2026-08-19: the browser's pinch-zoom) -- a real
  // link (the deployment notes), so long-press and a new tab are the browser's own.
  function imgLink(url, img) {
    const a = document.createElement("a");
    a.href = url; a.target = "_blank"; a.rel = "noopener"; a.className = "img-link";
    a.appendChild(img);
    return a;
  }

  // /btw ついでの質問 (the deployment notes, 2026-12-14): the answers in their own cards above the composer, never in
  // the chat's history; the owner's only. Plain text (textContent): an answer never makes markup.
  const btwCardsEl = document.getElementById("btw-cards");
  let btwFor = null;

  function btwReset(sid, owner) {
    btwFor = owner ? null : sid;
    btwCardsEl.replaceChildren();
    btwCardsEl.hidden = true;
    if (!btwFor) return;
    api(sessionPath(sid, "/btw", null)).then((r) => {
      if (btwFor !== sid) return;
      for (const item of r.items || []) btwShow(item);
    }).catch(() => {});
  }

  function btwShow(item) {
    if (!item || !item.id || !btwFor) return;
    let card = btwCardsEl.querySelector(`[data-btw="${CSS.escape(item.id)}"]`);
    if (!card) {
      card = document.createElement("div");
      card.className = "btw-card";
      card.dataset.btw = item.id;
      btwCardsEl.appendChild(card);
    }
    const head = document.createElement("div");
    head.className = "btw-head";
    const title = document.createElement("span");
    title.className = "btw-title";
    title.append(chatIc(chatIcon.btw, "💭"), " " + t("btw.title") + (item.how === "fork" || item.how === "record" ? `(${t(item.how === "fork" ? "btw.how_fork" : "btw.how_record")})` : ""));
    const close = document.createElement("button");
    close.type = "button";
    close.className = "btw-close";
    close.textContent = "×";
    close.title = t("btw.close");
    close.addEventListener("click", () => {
      card.remove();
      syncBtwCards();
      api(sessionPath(btwFor, "/btw/close", null), { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: item.id }) }).catch(() => {});
    });
    head.append(title, close);
    const q = document.createElement("div");
    q.className = "btw-q";
    q.textContent = item.q || "";
    const a = document.createElement("div");
    a.className = "btw-a" + (item.state === "failed" ? " btw-failed" : "");
    a.textContent = item.state === "thinking" ? t("btw.thinking") : (item.a || "");
    card.replaceChildren(head, q, a);
    syncBtwCards();
  }

  // compose.js's own answer to the /btw it sent (the same item the stream brings)
  document.addEventListener("aiza-btw", (e) => btwEvent(e.detail || {}));

  function btwEvent(ev) {
    if (!btwFor || currentSessionId !== btwFor) return;
    if (ev.closed) {
      btwCardsEl.querySelector(`[data-btw="${CSS.escape(ev.closed)}"]`)?.remove();
      syncBtwCards();
    } else btwShow(ev.item);
  }

  // The list can cover a live chat without closing its stream. Dismiss its
  // transient UI on either navigation path, never answer or delete a card.
  function syncBtwCards() {
    btwCardsEl.hidden = ui.get().page !== "chat" || !btwCardsEl.children.length;
  }
  ui.dismissChat = (leavingChat = ui.get().page === "chat") => {
    tapToLeave = false;
    hideNewMsgBtn();
    btwCardsEl.hidden = true;
    setShareVisible(false);
    setScreenVisible(false);
    setAgentsVisible(false);
    closeSpeakPop();
    closeAudioMenu();
    ui.dismissRowMenus();
    ui.dismissChatPops(leavingChat);
    ui.dismissComposer();
    for (const box of document.querySelectorAll(".out-page")) box.remove();
  };
  ui.subscribe((st, prev) => {
    if (prev.page === "chat" && st.page !== "chat") ui.dismissChat(true);
    if (st.page === "chat" && prev.page !== "chat") syncBtwCards();
  });

  function closeSession() {
    ui.dismissChat();
    ui.resetDraft();
    const wentBack = popSessionHistory();
    stopSessionEvents();
    stopSpeaking();
    currentSessionId = null;
    btwReset(null, null);
    currentOwner = null;
    ui.moved("session");
    setSessionShare(null);
    currentSessionMeta = null;
    showCodexChatLimit(null);
    updateUnlockNotice();
    keyToolbarEl.classList.remove("visible");
    // Back to the tab it was opened over (the deployment notes): 設定 for a
    // login opened there -- openAuthView() also does the refreshAuthStatus()
    // that case needs ("coming back from a claude-login session is exactly
    // when this changed, and there is no event to tell us it did") --, 仕事
    // in the view it was in, or an extension's tab.
    const fromSettings = ui.get().tab === "settings";
    sessionOpenedFromAuth = false;
    ui.tabs.back();
    if (!fromSettings) refreshAuthStatus();
    refreshSessions();
    // A finished conversation is itself resumable, and an agent may have
    // created directories -- so both pickers are re-read on the way back.
    refreshWorkdirs(false);
    // Closed by ← (or a swipe): the history.back() above lands after this,
    // on the page shown here, and its hashchange (if any) is done already.
    if (wentBack) backPopped();
  }
