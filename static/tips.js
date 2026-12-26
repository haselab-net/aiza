// tips.js — what ⓘ 説明を見る says for each thing on the page (2026-12-05, the user).
// One table, not a title on each: a title stays the short words a mouse's hover shows, and the
// explanation here says 1) what it is 2) what a press does (and whether it can be undone) 3) when to use
// it or when it shows -- in one to three sentences, in aiza-model's words (あなたの番・要確認・枝 ...).
// RULES: [CSS selector, "tips.<key>" or (el) => text]. aizaTips.of(el) walks from the pressed thing up:
// the first rule that matches, else its own data-tip or title (page.js shows it while ⓘ is on). A
// selector matches the thing itself, so a mark inside a row has its own words before the row's.
// tests/tips_audit.js, with tests/test_page_tips_all.py, keeps every shown button and mark explained.
"use strict";
(function () {
  const t = (k, v) => window.aizaI18n.t(k, v);
  const has = (el, cls) => el.classList.contains(cls);
  const text = (el) => (el.textContent || "").trim();
  // the place mark at the head of a session's name (form.js PLACE_ICON), in its words
  const PLACE = { "📫": "tips.place_mail", "🔒": "tips.place_root", "🏠": "tips.place_host", "💻": "tips.place_ssh", "🛠️": "tips.place_dev", "📥": "tips.place_feed" };
  const placeOf = (s) => { for (const k of Object.keys(PLACE)) if (s.startsWith(k)) return t(PLACE[k]); return ""; };
  const sessionDot = (el) => {
    if (has(el, "resumable")) return t("tips.dot_resumable");
    return t(has(el, "alive") ? "tips.dot_alive" : "tips.dot_stopped");
  };
  // a branch's pen menu, by the mark at the head of its words (tree.js treeMenuItems)
  const TMENU = [["🤖", "tips.tm_start"], ["🌳", "tips.tm_child"], ["⛓", "tips.tm_chain"], ["🤛", "tips.tm_take"],
    ["↩", "tips.tm_untake"], ["💬", "tips.tm_ref"], ["🕘", "tips.tm_held"], ["📜", "tips.tm_source"], ["🧭", "tips.tm_unlead"], ["🐝", "tips.tm_unhelp"], ["📁", "tips.tm_folder"],
    ["🎤", "tips.tm_meet"], ["✓", "tips.tm_done"], ["↺", "tips.tm_reopen"], ["↻", "tips.tm_resync"], ["🧑‍🤝‍🧑", "tips.tm_share"], ["🏷️", "tips.tm_rename"]];
  // the key row's labels, as the keys are called
  const KEY_NAME = { "⌫": "Backspace", Del: "Delete", Ins: "Insert", "⇧Tab": "Shift+Tab", "🏡": "Home", Spc: "Space", "⏎": "Enter", PgU: "PageUp", PgD: "PageDown" };
  const RULES = [
    // ---- the top bar and the tabs
    ["#about-btn", "tips.about"],
    ["#tips-btn, #chat-tips-btn", "tips.tips"],
    ["#voice-btn", "tips.voice_top"],
    [".tab[data-tab=work]", "tips.tab_work"],
    ["#todo-badge", "tips.todo_badge"],
    [".tab[data-tab=settings]", "tips.tab_settings"],
    ["#ext-slot-tabs .tab, #ext-slot-tabs a", (el) => t("tips.tab_ext", { name: text(el) })],
    ["#work-views a[data-view=tree]", "tips.view_tree"],
    ["#work-views a[data-view=ball]", "tips.view_ball"],
    ["#work-views a[data-view=usage]", "tips.view_usage"],
    [".unlock-badge", "tips.unlock_badge"],
    // ---- the list's top: what to show, ↕, 探す
    [".view-tab[data-f=all]", "tips.f_all"],
    [".view-tab[data-f=you]", "tips.f_you"],
    [".view-tab[data-f=week]", "tips.flow_switch"],
    // ---- 📅 週の流れ (tree.js renderWeek)
    [":is(#todo-modal, #state-results) .wf-step", (el) => t(el.parentElement && el.parentElement.classList.contains("wf-only") ? "tips.wf_all_trees" : el === el.parentElement.firstElementChild ? "tips.wf_prev" : "tips.wf_next")],
    [":is(#todo-modal, #state-results) .wf-week", "tips.wf_week"],
    [":is(#todo-modal, #state-results) .wf-tree > summary, :is(#todo-modal, #state-results) .wf-tree > summary *", "tips.wf_tree"],
    [":is(#todo-modal, #state-results) .wf-stuck > summary, :is(#todo-modal, #state-results) .wf-stuck > summary *", "tips.wf_stuck"],
    [":is(#todo-modal, #state-results) .wf-dayset > summary, :is(#todo-modal, #state-results) .wf-dayset > summary *", "tips.wf_day"],
    [":is(#todo-modal, #state-results) .wf-fold > summary, :is(#todo-modal, #state-results) .wf-fold > summary *", "tips.wf_fold"],
    [":is(#todo-modal, #state-results) .wf-title", "tips.wf_title"],
    [":is(#todo-modal, #state-results) .wf-open", "tips.wf_open"],
    [":is(#todo-modal, #state-results) .wf-time, :is(#todo-modal, #state-results) .wf-ico, :is(#todo-modal, #state-results) .wf-what, :is(#todo-modal, #state-results) .wf-text", "tips.wf_event"],
    ["#work-views a[data-view=search]", "tips.f_search"],
    ["#list-arrange-btn", "tips.arrange"],
    ["#ask-btn", "tips.ask_btn"],
    ["#ask-panel .ask-send", "tips.ask_send"],
    ["#ask-panel .ask-row", "tips.ask_recent"],
    ["#ask-name-btn", "tips.ask_name"],
    ["#arrange-done", "tips.arrange_done"],
    [".search-modes [data-mode=name]", "tips.search_name"],
    [".search-modes [data-mode=full]", "tips.search_full"],
    ["#search-input", "tips.search_input"],
    ["#search-form button[type=submit]", "tips.search_go"],
    [".locked-unlock", "tips.locked_unlock"],
    // ---- the chat: its top bar
    ["#back-btn", "tips.c_back"],
    ["#chat-dot", (el) => t(has(el, "resumable") ? "tips.dot_resumable" : has(el, "alive") ? "tips.c_dot_alive" : "tips.dot_stopped")],
    ["#chat-label", "tips.c_label"],
    ["#chat-owner-badge", "tips.c_owner"],
    ["#audio-btn", "tips.c_audio"],
    ["#screen-btn", "tips.c_screen"],
    ["#share-btn", "tips.c_pen"],
    // the patrol bar
    ["#patrol-prev", "tips.c_prev"],
    ["#patrol-next", "tips.c_next"],
    ["#patrol-pos", "tips.c_pos"],
    ["#patrol-filter", "tips.c_filter"],
    ["#patrol-folder", "tips.c_folder"],
    // the screen and the subagents
    ["#screen-live-btn", "tips.c_live"],
    ["#agents-btn", "tips.c_agents"],
    [".agent-row", "tips.c_agent_row"],
    [".agent-detail-header button", "tips.c_agent_back"],
    ["#unlock-notice-btn", "tips.c_unlock"],
    // the messages
    ["#new-msg-btn", "tips.c_new"],
    [".history-top", "tips.c_history_top"],
    [".bubble-more", "tips.c_redact"],
    [".md-copy", "tips.c_copy"],
    [".nosubmit", "tips.c_nosubmit"],
    [".as-file", "tips.c_as_file"],
    [".toolgroup > summary", "tips.c_toolgroup"],
    [".talk-fold > summary", "tips.c_talk"],
    [".attachment-card", "tips.c_attachment"],
    [".fork-head a, .fork-mark a", "tips.c_fork_link"],
    [".take-btn", () => t("tips.c_take")],
    [".status-card-ok", "tips.c_status_ok"],
    [".status-card-later", "tips.c_status_later"],
    [".status-card-what", "tips.c_status_what"],
    // a card: the AI's question or a permission it asks
    [".ask-send", "tips.c_ask_send"],
    [".ask-go", "tips.c_ask_allow"],
    [".ask-no", "tips.c_ask_deny"],
    [".ask-opt", (el) => (text(el) === t("chat.allow_session") ? t("tips.c_ask_session") : text(el).startsWith("📄") ? t("tips.c_ask_all") : t("tips.c_ask_opt"))],
    [".ask-other", (el) => t(el.closest(".ask-row") && el.closest(".ask-row").querySelector(".ask-no") ? "tips.c_ask_why" : "tips.c_ask_other")],
    [".ask-dismiss", "tips.c_ask_dismiss"],
    [".ask-term", "tips.c_ask_term"],
    [".ask-resend", "tips.c_ask_resend"],
    [".out-btns button", "tips.c_out_btn"],
    ["#messages .bubble img", "tips.c_image"],
    [".agents-empty", "tips.c_agents_empty"],
    // the input
    ["#text", "tips.c_text"],
    ["#send-btn", "tips.c_send"],
    ["#run-btn", "tips.c_run"],
    // the key row: what the terminal is sent (keys.js)
    ["#key-modrow .mod", (el) => t("tips.k_mod", { k: text(el) })],
    ["#key-modrow button, #key-grid button", (el) => {
      if (text(el) === "📎") return t("tips.k_attach");
      if (el.classList.contains("chord")) return "";   // its own title says what it does
      return t("tips.k_key", { k: KEY_NAME[text(el)] || text(el) });
    }],
    [".bubble.thought", "tips.c_thought"],
    // the voice bar
    ["#voice-bar .drive", "tips.c_drive"],
    ["#voice-bar .off", "tips.c_voice_off"],
    // ---- a session's pen: the chat's panel and the list's row's (share.js drawSessionMenu; data-act in both)
    ['[data-act="ties-add-btn"]', "tips.p_tie_add"],
    [".share-ties .tie-pen", "tips.p_tie_pen"],
    [".share-ties .tie-cut", "tips.p_tie_cut"],
    [".share-ties .tie-acts button", (el) => t(text(el).startsWith("⏱") ? "tips.p_tie_extend" : "tips.p_tie_remove")],
    ['[data-act="tree-held-btn"]', "tips.p_tree_held"],
    [".share-ties .ties-head", "tips.p_ties"],
    ['[data-act="tree-jump-btn"]', "tips.p_tree_jump"],
    [".share-ties .tie-branch", "tips.p_tree_jump"],
    [".share-ties .theld-jump", "tips.p_tree_jump"],
    [".share-ties button", "tips.p_tie_session"],
    ['[data-act="share-download-btn"]', "tips.p_save"],
    ['[data-act="move-mail-btn"]', "tips.p_move_mail"],
    ['[data-act="folder-jump-btn"]', "tips.p_folder"],
    ['[data-act="fork-btn"]', "tips.p_fork"],
    ['[data-act="desk-report-btn"]', "tips.p_desk"],
    ['[data-act="patrol-rename"]', "tips.rename"],
    ['[data-act="patrol-archive"]', "tips.p_archive"],
    ['[data-act="patrol-unarchive"]', "tips.restore"],
    ['[data-act="patrol-delete"]', "tips.p_delete"],
    [".share-acts .ext-act", (el) => t("tips.ext_act", { what: text(el) })],
    [".unshare-btn", "tips.p_unshare"],
    [".share-row", "tips.p_share_row"],
    ['[data-act="share-target"]', "tips.p_target"],
    ['[data-act="share-username"]', "tips.p_username"],
    ['[data-act="share-mode"]', "tips.p_mode"],
    ['[data-act="share-add-btn"]', "tips.p_share"],
    // ---- 🖥 マシン: the machines' blackboard (links.js)
    ["#board-modal .reload", "tips.b_reload"],
    ["#board-modal .mpick", "tips.b_pick"],
    ["#board-modal a.name", "tips.b_machine"],
    ["#board-modal .use", "tips.b_use"],
    ["#board-modal a.open", "tips.b_open"],
    ["#board-modal .entry button", (el) => (text(el) === "📝" ? t("tips.b_note") : t("tips.b_remove"))],
    ["#board-modal h3", "tips.b_board"],
    ["#board-modal .sleep, #board-modal .busy, #board-modal .free, #board-modal .off", "tips.b_state"],
    ["#board-modal .st", "tips.b_entry_state"],
    // ---- the questions and notes (pops.js)
    [".aiza-pop .close", "tips.pop_close"],
    [".pop-cancel", "tips.pop_cancel"],
    [".pop-danger", "tips.pop_danger"],
    [".pop-ok", "tips.pop_ok"],
    [".redact-cand", "tips.c_redact_cand"],
    [".redact-words", "tips.c_redact_words"],
    [".aiza-pop-redact .pop-choice", "tips.c_redact_find"],
    [".aiza-pop input, .aiza-pop textarea", "tips.tm_field"],
    // ---- 設定
    ["#lang-select", "tips.s_lang"],
    ["#theme-select", "tips.s_theme"],
    ["#base-select", "tips.s_base"],
    ["#accent-select", "tips.s_accent"],
    [".auth-refresh", "tips.s_refresh"],
    [".auth-login, .codex-auth-login", (el) => t("tips.s_login", { tool: el.classList.contains("codex-auth-login") ? "Codex" : "Claude Code" })],
    [".auth-logout, .codex-auth-logout", (el) => t("tips.s_logout", { tool: el.classList.contains("codex-auth-logout") ? "Codex" : "Claude Code" })],
    [".auth-status-text", "tips.s_auth_status"],
    ["#login-list-btn", "tips.s_login_list"],
    [".speak-pop select", (el) => {
      const l = el.closest("label"), w = l ? (l.firstChild && l.firstChild.textContent || "").trim() : "";
      if (w === t("common.read_aloud")) return t("tips.s_engine");
      if (w === t("speak.speed")) return t("tips.s_rate");
      if (w === t("speak.output")) return t("tips.s_sink");
      return t("tips.s_voice");
    }],
    [".speak-pop button", (el) => (text(el) === t("speak.try") ? t("tips.s_try") : "")],
    ["#notify-on", "tips.s_notify"],
    // 🧳 Desktop から引っ越す (movein.js, the deployment notes)
    [".movein-make", "tips.mv_make"],
    [".movein-file", "tips.mv_file"],
    [".movein-check", "tips.mv_check"],
    [".movein-copy", "tips.mv_copy"],
    [".movein-prompt", "tips.mv_prompt"],
    [".movein-diff-btn", "tips.mv_diff"],
    [".movein-files .movein-row input, .movein-files .movein-row", "tips.mv_file_pick"],
    [".movein-keys .movein-row input, .movein-keys .movein-row", "tips.mv_key_pick"],
    [".movein-install", "tips.mv_install"],
    [".movein-discard", "tips.mv_discard"],
    [".movein-dropped summary", "tips.mv_dropped"],
    [".set-card > h3.fold-head, .set-card > h3.fold-head *", "tips.s_fold"],
    ["#movein-card .movein-sync-name", "tips.mv_sync_name"],
    ["#movein-card .movein-sync-add", "tips.mv_sync_add"],
    // ほかの人に見せているページ (appsports.js)
    [".apps-port-open", "tips.apps_port_open"],
    [".apps-port-close", "tips.apps_port_close"],
    // 自宅の PC (homepc.js, the deployment notes)
    [".home-pc-name", "tips.home_name"],
    [".home-pc-add", "tips.home_add"],
    [".home-pc-text", "tips.home_text"],
    [".home-pc-register", "tips.home_register"],
    [".home-pc-script", "tips.home_script"],
    [".home-pc-check", "tips.home_check"],
    [".home-pc-login", "tips.home_login"],
    [".home-pc-end", "tips.home_end"],
    [".home-pc-unlock", "tips.home_unlock"],
    [".passkey-web-first", "tips.s_passkey_web_first"],
    [".passkey-web-add", "tips.s_passkey_web_add"],
    ["#box-view-card a[href$='/agents/box-view']", "tips.s_box_view_request"],
    ["a[href$='/agents/research']", "tips.s_research"],
    ["#logout-btn", "tips.s_logout_aiza"],
    // ---- the start screen
    ["#start-modal .close", "tips.st_close"],
    ["#start-link", "tips.st_link"],
    ["#start-place", "tips.st_place"],
    ["#start-place-row .nsb-icon", "tips.st_place"],
    ["#kind", "tips.st_kind"],
    ["#place", "tips.st_where"],
    ["#preset", "tips.st_preset"],
    ["#label", "tips.st_label"],
    ["#create-btn", "tips.st_create"],
    ["#cwd-crumb, #shell-cwd-crumb, #ssh-cwd-crumb", "tips.st_crumb"],
    ["#claude-opts .nsb-icon, #shell-cwd-opts .nsb-icon, #ssh-cwd-opts .nsb-icon", (el) => (text(el) === "⏱" ? t("tips.st_resume") : t("tips.st_crumb"))],
    ["#cwd-up, #shell-cwd-up, #ssh-cwd-up", "tips.st_up"],
    ["#cwd-new, #shell-cwd-new, #ssh-cwd-new", "tips.st_new_dir"],
    ["#cwd-child, #shell-cwd-child", "tips.st_child"],
    ["#ssh-cwd-child", "tips.st_drive"],
    ["#resume, #ssh-resume", "tips.st_resume"],
    ["#skip-permissions", "tips.st_skip"],
    ['#start-mode label[for="start-mode-desktop"]', "form.screen_runs_in_desktop_session"],
    ['#start-mode label[for="start-mode-background"]', "form.no_screen_runs_in_session"],
    ["#machine-select", "tips.st_machine"],
    // ---- 仕事's tree (tree.js): a branch's row and its marks
    [".later-fold .tog, .later-fold .tvis", "tips.tree_later"],
    [".tnode .tgrip", "tips.tree_grip"],
    [".tnode .flock", "tips.tree_lock"],
    [".tnode .ticon, .tnode .tog", (el) => {
      if (el.disabled) return t("tips.tree_leaf");
      return t(el.closest(".tnode") && el.closest(".tnode").querySelector(".ticon") ? "tips.tree_root_tog" : "tips.tree_tog");
    }],
    [".tnode .tmore.pen", "tips.tree_pen"],
    [".tnode .tmore", "tips.tree_show_in_tree"],
    [".tnode .tdate", (el) => t("tips.tree_date", { d: el.getAttribute("title") || "" })],
    [".tnode .tdiscord", "tips.tree_discord"],
    [".tnode.tplanned > .tmain > .tt", "tips.tree_planned"],
    [".tnode a.tt.tlink", "tips.tree_title_session"],
    [".tnode a.tt", "tips.tree_title_issue"],
    [".tnode .tt", (el) => t(el.closest(".tcan") ? "tips.tree_title_fold" : "tips.tree_title")],
    [".tnode .tball.k-person", "tips.ball_person"],
    [".tnode .tball.k-ai", "tips.ball_ai"],
    [".tnode .tball.k-sleep", "tips.ball_sleep"],
    [".tnode .tball.k-ext", "tips.ball_ext"],
    [".tnode .tball.k-done", "tips.ball_done"],
    [".tnode .tball", "tips.ball_other"],
    [".tnode .tsum", (el) => t(/\d+\/\d+/.test(text(el)) ? "tips.tree_count" : text(el).startsWith("≈") ? "tips.tree_cost" : text(el).startsWith("🌳") ? "tips.tree_path" : "tips.tree_holder")],
    [".tnode .tstale", (el) => t(/\d/.test(text(el)) ? "tips.tree_stale" : "tips.tree_said_done")],
    [".tnode .tteam", "tips.tree_team"],
    [".tnode .ttr", "tips.tree_translate"],
    [".tnode .tissue", "tips.tree_issue"],
    [".tnode .tvis", (el) => {
      const s = text(el);
      if (s.startsWith("🕘")) return t("tips.tree_held_last");
      if (s.startsWith("📮")) return t("tips.tree_desk");
      if (s.startsWith("→")) return t("tips.tree_handoff");
      if (s.startsWith("GitHub")) return t("tips.tree_repo");
      if (s.endsWith("↗")) return t("tips.tree_issue_link");
      if (s.startsWith("✓")) return t("tips.tree_done_branches");
      if (s.includes("🔁")) return t("tips.tree_handoffs");
      if (el.getAttribute("title")) return t("tips.tree_session_now");
      return t("tips.tree_owner");
    }],
    [".tnode.done-fold, .tnode.done-branches, .tnode.handoff-fold", "tips.tree_done_fold"],
    [".rel-tog", "tips.rel_tog"],
    [".trole", (el) => t(text(el).startsWith("🧭") ? "tips.tree_role_lead" : text(el).startsWith("⤵") ? "tips.tree_role_spawn" : "tips.tree_role_helper")],
    [".tnode.tcan", "tips.tree_row_fold"],
    [".tnode", "tips.tree_row"],
    // its pen's menu: by the mark its words start with
    [".tmenu > button", (el) => {
      const s = text(el);
      if (s === "⚖️ " + t("issue.new")) return t("tips.tm_newissue");
      if (s === "⚖️ " + t("issue.open")) return t("tips.tm_issue");
      for (const [m, k] of TMENU) if (s.startsWith(m)) return t(k);
      return t("tips.ext_act", { what: s });
    }],
    [".tmenu-when", "tips.tm_when"],
    // the tree's bar: what to show and ↕, the 利用 spans
    [":is(#todo-modal, #state-results) .tree-bar button, .tree-bar button", (el) => {
      if (el.getAttribute("title")) return t("tips.tree_arrange");
      const usage = el.parentElement.nextElementSibling && el.parentElement.nextElementSibling.classList.contains("note");
      return t(usage ? "tips.usage_span" : "tips.tree_filter", { what: text(el) });
    }],
    // 探す / 利用 / 人の番: the second row's tabs and the idle-since choice (2026-12-18)
    ["#search-bar .search-modes .tab-item", (el) => t({ state: "tips.search_mode_state", name: "tips.search_mode_name", work: "tips.search_mode_work", full: "tips.search_mode_full" }[el.dataset.mode])],
    ["#state-machine button", "tips.state_machine"],
    ["#state-days, #state-opts label", "tips.state_since"],
    ["#turn-scope-row .tab-item", (el) => t({ me: "tips.turn_me", all: "tips.turn_all" }[el.dataset.scope])],
    [".usage-tabs .tab-item", (el) => t({ week: "tips.usage_tab_week", machines: "tips.usage_tab_machines", ai: "tips.usage_tab_ai" }[el.dataset.k])],
    ["#people-dot", "tips.people_dot"],
    [".usage-span .tab-item", (el) => t("tips.usage_span", { what: text(el) })],   // 利用's spans, a tab row
    [".tarrange-row button", "tips.arrange_done"],
    ["#child-slot input, .tmenu input", "tips.tm_field"],
    // 番ごと (todo.js): group folds and session entries
    [":is(#todo-modal, #state-results) button.group.fold-row", "tips.ball_group_toggle"],
    [":is(#todo-modal, #state-results) .item a.body", "tips.ball_entry"],
    [":is(#todo-modal, #state-results) .item .who", "tips.ball_entry"],
    [":is(#todo-modal, #state-results) .item .check", "tips.ball_handoff_close"],
    [":is(#todo-modal, #state-results) .item", "tips.ball_entry"],
    [":is(#todo-modal, #state-results) .tree-back, .tree-back", "tips.tree_back"],
    // 利用
    [":is(#todo-modal, #state-results) .usage-fold > summary, :is(#todo-modal, #state-results) .usage-fold > summary *", "tips.usage_fold"],
    [".usage-weeks .wd", "tips.usage_week"],
    [".usage-weeks .wb", "tips.usage_week_bar"],
    [".usage-trees summary", "tips.usage_tree"],
    [".usage-people .ur", "tips.usage_person"],
    // 論点の候補 and 発表
    ["#issue-cand-btn", "tips.issue_cand"],
    // ---- a folder's row (before a session's: a folder's row is a .session-row too)
    [".folder-row .ficon, .folder-row .ftog", "tips.folder_toggle"],
    [".folder-row .workdir", "tips.folder_workdir_mark"],
    [".folder-row .meta", (el) => (text(el) === "🧑‍🤝‍🧑" ? t("tips.folder_shared") : t("tips.folder_count"))],
    [".folder-row .label", "tips.folder_name"],
    [".folder-row", "tips.folder_name"],
    // ---- a session's row
    [".session-row .drag-handle", "tips.drag"],
    [".folder-row .dot", (el) => t(has(el, "resumable") ? "tips.fdot_resumable" : has(el, "alive") ? "tips.fdot_alive" : "tips.fdot_stopped")],
    [".session-row .dot", sessionDot],
    [".waiting-badge.need-check", "tips.badge_check"],
    [".waiting-badge.need-hand", "tips.badge_hand"],
    [".folder-row .waiting-badge", "tips.badge_in_folder"],
    [".waiting-badge", "tips.badge_decide"],
    [".task-badge.due", "tips.badge_snooze_due"],
    [".task-badge", (el) => t(text(el).startsWith("💤") ? "tips.badge_snooze" : "tips.badge_done")],
    [".issue-status", "tips.issue_status"],
    [".session-row a.label", (el) => {
      const s = text(el);
      return [t("tips.session_name"), placeOf(s)].filter(Boolean).join(" ");
    }],
    [".session-row .meta", "tips.session_meta"],
    // its ⋯ and what is in it
    ["#top-place-row .row-more", "tips.top_more"],
    ["#archived-list .folder-row > .row-more", "tips.archived_folder_more"],
    [".folder-row > .row-more", "tips.folder_more"],
    ["#archived-list .row-more, .ext-archived-list .row-more", "tips.archived_more"],
    [".row-more", "tips.row_more"],
    [".row-acts .make-session-btn", "tips.make_session"],
    [".row-acts .make-folder-btn", "tips.make_folder"],
    [".row-acts .make-tree-btn", "tips.make_tree"],
    ["#top-place-row .workdir-btn", "tips.top_workdir"],
    ["#top-place-row .adopt-pane-btn", "tips.tmux_attach"],
    [".row-acts .workdir-btn", "tips.folder_workdir"],
    [".folder-row .row-acts .share-btn", "tips.folder_share"],
    [".folder-row .row-acts .archive-btn", "tips.folder_archive"],
    [".folder-row .row-acts .delete-btn", "tips.folder_delete"],
    [".row-acts .make-helper-btn", "tips.make_helper"],
    [".row-acts .edit-btn", "tips.rename"],
    ["#archived-list .row-acts .archive-btn, .ext-archived-list .row-acts .archive-btn", "tips.restore"],
    [".row-acts .archive-btn", "tips.archive"],
    [".row-acts .delete-btn", "tips.delete"],
    [".row-acts .ext-act", (el) => t("tips.ext_act", { what: text(el) })],
    // the list's bottom
    [".place-hint", "tips.place_hint"],
    ["#archive-toggle-btn", "tips.archive_toggle"],
    [".done-trees-toggle", "tips.done_trees_toggle"],
    [".ext-archive-toggle-btn", "tips.ext_archive_toggle"],
    ["#shared-toggle-btn", "tips.shared_toggle"],
    ["#shared-list .shared-mine", "tips.shared_mine"],
    ["#shared-list .shared-mail-cowork", "tips.shared_mail_cowork"],
    ["#shared-list .shared-to", "tips.shared_to"],
  ];
  // its own words: the table's, else its data-tip or title
  function own(n) {
    for (const [sel, w] of RULES) {
      if (!n.matches(sel)) continue;
      const s = typeof w === "function" ? w(n) : t(w);
      if (s) return s;
    }
    return n.dataset.tip || n.getAttribute("title") || "";
  }
  // what a press there explains: the nearest that has words
  function of(el) {
    for (let n = el; n && n.nodeType === 1 && n !== document.body; n = n.parentElement) {
      const s = own(n);
      if (s) return s;
    }
    return "";
  }
  // The dotted frame (style.css body.tips-on [title]) on what the table explains too.
  const css = document.createElement("style");
  css.textContent = `body.tips-on :is(${RULES.map((r) => r[0]).join(", ")}), body.tips-on [data-tip] { outline: 1px dashed var(--color-ring); outline-offset: 1px; }`;
  document.head.appendChild(css);
  window.aizaTips = { of, own, rules: RULES };
})();
