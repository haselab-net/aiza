// icons.js -- the page's marks as Lucide icons (2026-12-16, the user). Made by tools/icon-table/gen_js.py from
// tools/icon-table/map.py: do not edit by hand. Icons: Lucide 1.92.0 (ISC: LICENSE-lucide, in static/vendor or beside this file).
// bee-side: drawn for this page (tools/icon-table/own/).
//
// Replaced when drawn, never afterwards (no watching the DOM): code that draws a word passes it through
// label() (Preact), setLabel()/labelNodes() (DOM) or labelHTML() (an HTML string), and an icon of its own
// is ic(ICON.<meaning>). Call an icon by its meaning, never by its Lucide name: one icon may serve two
// meanings (ICON.stopSession and ICON.stopMany are both circle-stop), each keeps its own name.
// The emoji stays in the icon's span as hidden text, so the text (textContent, copying) is what it was.
// Not for what a person wrote (a chat, a title, a note), nor in input, textarea, option, code or pre.
(function () {
  "use strict";
  // ICON.<meaning> = the Lucide icon; the comment: the emoji it replaces and what it is used for.
  const ICON = Object.freeze({
    menu: "menu",              // ☰ チャット・枝・行のメニューを開く
    done: "check",             // ✓ 済んだ・確かめた・成功
    ai: "bot",                 // 🤖 AI・AI の番・チャットを始める
    foldClosed: "chevron-right", // ▶ 開閉(閉じている)・開く・次へ(開閉)
    open: "circle-play",       // ▶ 開閉(閉じている)・開く・次へ(開く・次へ)
    helper: "bee-side",        // 🐝 協力(🐝 協力チャット)
    workTree: "tree-deciduous", // 🌳 仕事の木・木のタブ・担当の枝
    add: "plus",               // ＋ 足す・接続・使う
    folder: "folder",          // 📁 フォルダ・入れる
    needsDecision: "hand",     // 🙋 あなたの番・要判断
    next: "arrow-right",       // → 文中の矢印・次の週
    snoozed: "moon",           // 💤 寝かせ
    link: "link",              // 🔗 連携・リンク
    lead: "crown",             // 🧭 担当
    waiting: "hourglass",      // ⏳ 待ち・止まっている・期限・解錠待ち
    archive: "archive",        // 🗄 アーカイブ
    foldOpen: "chevron-down",  // ▼ 開閉(開いている)
    shared: "users",           // 🧑‍🤝‍🧑 全員・共有されたもの
    close: "x",                // ✕ 閉じる・終わる
    fork: "split",             // ⎇ 分岐(ここで分岐)
    locked: "lock",            // 🔒 鍵が閉まっている・置き場 root
    warning: "triangle-alert", // ⚠ 注意
    issue: "scale",            // ⚖ 論点
    file: "file-text",         // 📄 ファイル・説明・全部を見る
    back: "arrow-left",        // ← 前へ・一覧へ戻る
    meeting: "mic",            // 🎤 会議・発表
    voiceButton: "mic",        // 🎙 読み上げ・音声モードのボタン(利用者 12/24)
    send: "arrow-up",          // ↑ 送る・上へ(キー)
    desk: "message-square-warning", // 📮 窓口に送る
    parent: "corner-left-up",  // ⤴ 親
    screen: "monitor",         // 🖥 画面を着ける・端末の画面
    unlock: "lock-open",       // 🔓 解錠する・root の解錠中
    child: "corner-right-down", // ⤵ 子
    openOutside: "external-link", // ↗ 外へ開く・誰々へ
    boxBrowser: "tv",          // 📺 箱のブラウザ・画面を見ている
    cut: "scissors",           // ✂ 区切り・外す
    attach: "paperclip",       // 📎 ファイルを添付
    toNewest: "arrow-down",    // ↓ 新着へ・カードへ
    arrange: "arrow-up-down",  // ↕ 並べ替え
    extend: "timer",           // ⏱ 期限を延ばす・残り時間
    heldBy: "history",         // 🕘 受け持ったチャット(履歴)
    reference: "message-square", // 💬 参照・会話
    note: "notebook-pen",      // 📝 ノート・md の添付
    takeOn: "hand-grab",       // 🤛 引き取る
    pick: "chevrons-up-down",  // ▾ 選ぶ(下に開く)
    windowsDesktop: "app-window", // 🪟 Windows のデスクトップ
    reopen: "rotate-ccw",      // ↺ 開き直し
    delivered: "mail",         // 📨 届いた・共同作業で共有中
    leadFolded: "chevron-last", // › たたんでいる(担当の行)
    rename: "tag",             // 🏷 名前を変える
    outsideReply: "mail-question-mark", // ✉ 外の返事待ち
    foldClosedSmall: "square-chevron-right", // ▸ 開閉(閉じている、会議の画面)
    hostPlace: "house",        // 🏠 置き場: ホスト・家の枝(木の home_of の印)
    homeBranch: "house",       // 🏠 置き場: ホスト・家の枝(木の home_of の印)(2つ目の意味)
    shell: "terminal",         // 🐚 シェル
    weekFlow: "calendar-range", // 📅 週の流れ
    image: "presentation",     // 🖼 画像・会議室の画面に出す
    roomScreen: "presentation", // 🖼 画像・会議室の画面に出す(2つ目の意味)
    handoffs: "handshake",     // 🔁 済んだ引き継ぎ
    allItems: "layout-list",   // 🗂 全部(タブ)・自分の項目
    sshPlace: "laptop",        // 💻 置き場: ssh の機械
    noScreen: "monitor-off",   // 💻 ☰「画面を外す」(利用者 12/24)
    enterKey: "corner-down-left", // ⏎ Enter キー・⏎なし
    shiftKey: "arrow-big-up",  // ⇧ Shift キー
    delete: "trash-2",         // 🗑 削除
    pickFromList: "clipboard-list", // 📋 一覧から選ぶ・黒板
    undoTake: "undo-2",        // ↩ 引き取りを取り消す
    person: "user",            // 👤 人の番・人
    needsCheck: "eye",         // 👀 要確認
    needsHand: "hand-heart",   // ✋ 要手伝い
    selected: "circle-dot",    // ● 選んでいる・今に戻る
    mailPlace: "mailbox",      // 📫 置き場: Email
    devPlace: "pencil-ruler",  // 🛠 置き場: devbox(箱)
    search: "search",          // 🔍 探す
    moveIn: "luggage",         // 🧳 Desktop から引っ越す
    nextMeeting: "calendar-clock", // 🗓 次の会議・予定の会議
    blockers: "puzzle",        // ⛓ 止めているものを見る(鎖)
    reload: "refresh-cw",      // ↻ 読み直す
    paused: "pause",           // ⏸ 一時停止・置いたまま
    passkey: "key-round",      // 🔑 パスキー・解錠中
    stopSession: "circle-stop", // ■ 止める・終える(セッション)
    interrupt: "square",       // ■ 応答を止める(入力欄の丸いボタン、12/16 利用者)
    endMeeting: "circle-stop", // ■ 止める・終える(会議)
    stopScreenShare: "circle-stop", // ■ 止める・終える(画面共有)
    settings: "settings",      // ⚙ 設定・AI が動いている
    inBox: "package",          // 📦 箱の中・移した
    usage: "chart-column",     // 📊 利用(数え)
    workTab: "list-checks",    // ✅ 仕事の木(タブの印)
    previous: "chevron-left",  // ◀ 戻す・前へ
    save: "save",              // 💾 保存
    sourceChat: "scroll-text", // 📜 元のチャット
    voiceMode: "audio-lines",  // 🎙 音声モード
    dueNow: "alarm-clock-check", // ⏰ 期限が来た・今やる
    permission: "shield",      // 🛡 許可のモード・root の確かめ
    unselected: "circle",      // ○ 選んでいない・誰も持っていない
    shareMany: "users",        // 👥 まとめて共有
    branchMade: "sprout",      // 🌱 枝ができた
    madeByExtension: "mail",   // 📥 拡張が作った
    place: "map-pin",          // 📍 置く場所
    showDone: "check-check",   // ▽ 済んだ枝も出す
    edit: "pencil",            // ✎ 説明を書く・全部に
    speakOff: "volume-x",      // 🔇 読み上げ オフ
    speakOn: "volume-2",       // 🔊 読み上げ オン
    closeDrawer: "panel-left-close", // ◧ 引き出しを閉じる
    homeKey: "house",          // 🏡 Home キー
    backspaceKey: "delete",    // ⌫ Backspace キー
    listen: "headphones",      // 🎧 聞く・bm を作る
    checked: "square-check",   // ☑ 選んだ
    unchecked: "square",       // ☐ 選んでいない
    deploy: "rocket",          // 🚀 配備(窓口のタブ)
    current: "star",           // ★ 今の版
    failed: "circle-x",        // ✗ 失敗
    model3d: "boxes",          // 🧊 3D モデルの添付
    toolDenied: "octagon-x",   // ⛔ 道具を断った
    toastError: "octagon-x",   // 誤りの知らせの頭(shadcn の sonner.tsx の error、12/16)
    toolUsed: "hammer",        // 🔧 道具を使った
    btw: "message-circle-more", // 💭 ちなみに(btw)
    model: "sparkles",         // ✧ モデルを選ぶ
    dictating: "pen-line",     // ✍ 入力中(音声)
    adoptPane: "log-in",       // ⇥ 今の tmux を使う
    stopMany: "circle-stop",   // ⏹ まとめて止める
    stateMany: "bookmark",     // 🔖 まとめて状態を変える
    folderOpen: "folder-open", // 📂 開いたフォルダ
    homework: "pin",           // 📌 宿題
    moveHere: "corner-down-right", // ↳ ここへ動かす
    leadOpen: "circle-chevron-down", // ⌄ 開いている(担当の行)
    askBack: "badge-question-mark", // ❓ 聞き返し(音声)
    heard: "ear",              // 👂 聞こえた(音声)
    grip: "grip-vertical",     // ⠿ つまんで動かす
    sharedTurn: "users",       // 🤝 共有の番(todo の段)
    othersTurn: "user-round",  // 🧑 ほかの人の番(todo の段)
    watching: "eye",           // 👁 新着の見張り(拡張の印)
    tutorial: "book",          // 📘 チュートリアル
    camera: "camera",          // 📷 3D のカメラ
    reading: "book-open",      // 📖 サイトの読み物
    female: "venus",           // ♀ 女声
    male: "mars",              // ♂ 男声
    explain: "info",           // ⓘ 説明を見る
    more: "ellipsis",          // ⋯ ほかの操作のメニュー
  });
  // Each emoji of the page's words -> its meaning (label() splits a word on these).
  const MARK = {
    "☰": "menu",
    "✓": "done",
    "🤖": "ai",
    "▶": "foldClosed",
    "🐝": "helper",
    "🌳": "workTree",
    "＋": "add",
    "📁": "folder",
    "🙋": "needsDecision",
    "→": "next",
    "💤": "snoozed",
    "🔗": "link",
    "🧭": "lead",
    "⏳": "waiting",
    "🗄": "archive",
    "▼": "foldOpen",
    "🧑‍🤝‍🧑": "shared",
    "✕": "close",
    "⎇": "fork",
    "🔒": "locked",
    "⚠": "warning",
    "⚖": "issue",
    "📄": "file",
    "←": "back",
    "🎤": "meeting",
    "↑": "send",
    "📮": "desk",
    "⤴": "parent",
    "🖥": "screen",
    "🔓": "unlock",
    "⤵": "child",
    "↗": "openOutside",
    "📺": "boxBrowser",
    "✂": "cut",
    "📎": "attach",
    "↓": "toNewest",
    "↕": "arrange",
    "⏱": "extend",
    "🕘": "heldBy",
    "💬": "reference",
    "📝": "note",
    "🤛": "takeOn",
    "▾": "pick",
    "🪟": "windowsDesktop",
    "↺": "reopen",
    "📨": "delivered",
    "›": "leadFolded",
    "🏷": "rename",
    "✉": "outsideReply",
    "▸": "foldClosedSmall",
    "🏠": "hostPlace",
    "🐚": "shell",
    "📅": "weekFlow",
    "🖼": "image",
    "🔁": "handoffs",
    "🗂": "allItems",
    "💻": "sshPlace",
    "⏎": "enterKey",
    "⇧": "shiftKey",
    "🗑": "delete",
    "📋": "pickFromList",
    "↩": "undoTake",
    "👤": "person",
    "👀": "needsCheck",
    "✋": "needsHand",
    "●": "selected",
    "📫": "mailPlace",
    "🛠": "devPlace",
    "🔍": "search",
    "🧳": "moveIn",
    "🗓": "nextMeeting",
    "⛓": "blockers",
    "↻": "reload",
    "⏸": "paused",
    "🔑": "passkey",
    "■": "stopSession",
    "⚙": "settings",
    "📦": "inBox",
    "📊": "usage",
    "✅": "workTab",
    "◀": "previous",
    "💾": "save",
    "📜": "sourceChat",
    "🎙": "voiceMode",
    "⏰": "dueNow",
    "🛡": "permission",
    "○": "unselected",
    "👥": "shareMany",
    "🌱": "branchMade",
    "📥": "madeByExtension",
    "📍": "place",
    "▽": "showDone",
    "✎": "edit",
    "🔇": "speakOff",
    "🔊": "speakOn",
    "◧": "closeDrawer",
    "🏡": "homeKey",
    "⌫": "backspaceKey",
    "🎧": "listen",
    "☑": "checked",
    "☐": "unchecked",
    "🚀": "deploy",
    "★": "current",
    "✗": "failed",
    "🧊": "model3d",
    "⛔": "toolDenied",
    "🔧": "toolUsed",
    "💭": "btw",
    "✧": "model",
    "✍": "dictating",
    "⇥": "adoptPane",
    "⏹": "stopMany",
    "🔖": "stateMany",
    "📂": "folderOpen",
    "📌": "homework",
    "↳": "moveHere",
    "⌄": "leadOpen",
    "❓": "askBack",
    "👂": "heard",
    "⠿": "grip",
    "🤝": "sharedTurn",
    "🧑": "othersTurn",
    "👁": "watching",
    "📘": "tutorial",
    "📷": "camera",
    "📖": "reading",
    "♀": "female",
    "♂": "male",
    "ⓘ": "explain",
    "⋯": "more",
  };
  // Lucide's drawing of each icon used (inside a 24x24 viewBox).
  const SVG = {
    "alarm-clock-check": "<circle cx=\"12\" cy=\"13\" r=\"8\"/><path d=\"M5 3 2 6\"/><path d=\"m22 6-3-3\"/><path d=\"M6.38 18.7 4 21\"/><path d=\"M17.64 18.67 20 21\"/><path d=\"m9 13 2 2 4-4\"/>",
    "app-window": "<rect x=\"2\" y=\"4\" width=\"20\" height=\"16\" rx=\"2\"/><path d=\"M14 4v4\"/><path d=\"M18 4v4\"/><path d=\"M2 8h20\"/>",
    "archive": "<rect width=\"20\" height=\"5\" x=\"2\" y=\"3\" rx=\"1\"/><path d=\"M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8\"/><path d=\"M10 12h4\"/>",
    "arrow-big-up": "<path d=\"M9 19a1 1 0 0 0 1 1h4a1 1 0 0 0 1-1v-6a1 1 0 0 1 1-1h3.293a.707.707 0 0 0 .5-1.207l-7.086-7.086a1 1 0 0 0-1.414 0l-7.086 7.086a.707.707 0 0 0 .5 1.207H8a1 1 0 0 1 1 1z\"/>",
    "arrow-down": "<path d=\"M12 5v14\"/><path d=\"m19 12-7 7-7-7\"/>",
    "arrow-left": "<path d=\"m12 19-7-7 7-7\"/><path d=\"M19 12H5\"/>",
    "arrow-right": "<path d=\"M5 12h14\"/><path d=\"m12 5 7 7-7 7\"/>",
    "arrow-up": "<path d=\"m5 12 7-7 7 7\"/><path d=\"M12 19V5\"/>",
    "arrow-up-down": "<path d=\"m21 16-4 4-4-4\"/><path d=\"M17 20V4\"/><path d=\"m3 8 4-4 4 4\"/><path d=\"M7 4v16\"/>",
    "audio-lines": "<path d=\"M2 10v3\"/><path d=\"M6 6v11\"/><path d=\"M10 3v18\"/><path d=\"M14 8v7\"/><path d=\"M18 5v13\"/><path d=\"M22 10v3\"/>",
    "badge-question-mark": "<path d=\"M3.85 8.62a4 4 0 0 1 4.78-4.77 4 4 0 0 1 6.74 0 4 4 0 0 1 4.78 4.78 4 4 0 0 1 0 6.74 4 4 0 0 1-4.77 4.78 4 4 0 0 1-6.75 0 4 4 0 0 1-4.78-4.77 4 4 0 0 1 0-6.76\"/><path d=\"M9 9.5a3 2.5 0 0 1 6 0c0 2-2 2-3 3.5\"/><path d=\"M12 17h.01\"/>",
    "bee-side": "<circle cx=\"7\" cy=\"14\" r=\"4.5\"/><circle cx=\"6.4\" cy=\"13.7\" r=\"1.7\" fill=\"currentColor\" stroke=\"none\"/><path d=\"M5 10C5 8.2 4 7 2 7\"/><path d=\"M7.7 9.5C7.9 6.5 7 4.5 4.8 4\"/><path d=\"M10.8 11.5C12 10.7 13 10.5 14.5 10.5c3.5 0 5.5 2.4 5.5 4.9S17.8 20 14.5 20c-2.5 0-4.2-.8-5-2.3\"/><path d=\"M14.7 10.5V20\"/><path d=\"M12 10.3C9.5 7 10.5 3 13 3s2.8 4 1.5 7.3\"/><path d=\"M15.5 10.3C16 7 19 4.5 20.5 6s-.5 4.2-3 4.8\"/><path d=\"M19.8 13.8 22.7 16l-3.4 1.5\" fill=\"currentColor\" stroke-width=\"1\"/>",
    "book": "<path d=\"M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H19a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H6.5a1 1 0 0 1 0-5H20\"/>",
    "book-open": "<path d=\"M12 5v16\"/><path d=\"M20.001 19A2 2 0 0 0 22 17V5a2 2 0 0 0-1.999-2L16 3.002A5 5 0 0 0 12 5a5 5 0 0 0-4-2H4a2 2 0 0 0-2 2v12a2 2 0 0 0 1.999 2H8a5 5 0 0 1 4 2 5 5 0 0 1 4-2z\"/>",
    "bookmark": "<path d=\"M17 3a2 2 0 0 1 2 2v15a1 1 0 0 1-1.496.868l-4.512-2.578a2 2 0 0 0-1.984 0l-4.512 2.578A1 1 0 0 1 5 20V5a2 2 0 0 1 2-2z\"/>",
    "bot": "<path d=\"M12 8V4H8\"/><rect width=\"16\" height=\"12\" x=\"4\" y=\"8\" rx=\"2\"/><path d=\"M2 14h2\"/><path d=\"M20 14h2\"/><path d=\"M15 13v2\"/><path d=\"M9 13v2\"/>",
    "boxes": "<path d=\"M2.97 12.92A2 2 0 0 0 2 14.63v3.24a2 2 0 0 0 .97 1.71l3 1.8a2 2 0 0 0 2.06 0L12 19v-5.5l-5-3z\"/><path d=\"m7 16.5-4.74-2.85\"/><path d=\"m7 16.5 5-3\"/><path d=\"M7 16.5v5.17\"/><path d=\"M12 13.5V19l3.97 2.38a2 2 0 0 0 2.06 0l3-1.8a2 2 0 0 0 .97-1.71v-3.24a2 2 0 0 0-.97-1.71L17 10.5z\"/><path d=\"m17 16.5-5-3\"/><path d=\"m17 16.5 4.74-2.85\"/><path d=\"M17 16.5v5.17\"/><path d=\"M7.97 4.42A2 2 0 0 0 7 6.13v4.37l5 3 5-3V6.13a2 2 0 0 0-.97-1.71l-3-1.8a2 2 0 0 0-2.06 0z\"/><path d=\"M12 8 7.26 5.15\"/><path d=\"m12 8 4.74-2.85\"/><path d=\"M12 13.5V8\"/>",
    "calendar-clock": "<path d=\"M16 2v3\"/><path d=\"M17 15.5v1.7l1 .625\"/><path d=\"M21 8.936V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h3.935\"/><path d=\"M3 9h9.873\"/><path d=\"M8 2v3\"/><circle cx=\"17\" cy=\"17\" r=\"5\"/>",
    "calendar-range": "<rect x=\"3\" y=\"3\" width=\"18\" height=\"18\" rx=\"2\"/><path d=\"M16 2v3\"/><path d=\"M3 9h18\"/><path d=\"M8 2v3\"/><path d=\"M17 13h-6\"/><path d=\"M13 17H7\"/><path d=\"M7 13h.01\"/><path d=\"M17 17h.01\"/>",
    "camera": "<path d=\"M13.997 4a2 2 0 0 1 1.76 1.05l.486.9A2 2 0 0 0 18.003 7H20a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2h1.997a2 2 0 0 0 1.759-1.048l.489-.904A2 2 0 0 1 10.004 4z\"/><circle cx=\"12\" cy=\"13\" r=\"3\"/>",
    "chart-column": "<path d=\"M3 3v16a2 2 0 0 0 2 2h16\"/><path d=\"M18 17V9\"/><path d=\"M13 17V5\"/><path d=\"M8 17v-3\"/>",
    "check": "<path d=\"M20 6 9 17l-5-5\"/>",
    "check-check": "<path d=\"M18 6 7 17l-5-5\"/><path d=\"m22 10-7.5 7.5L13 16\"/>",
    "chevron-down": "<path d=\"m6 9 6 6 6-6\"/>",
    "chevron-last": "<path d=\"m7 18 6-6-6-6\"/><path d=\"M17 6v12\"/>",
    "chevron-left": "<path d=\"m15 18-6-6 6-6\"/>",
    "chevron-right": "<path d=\"m9 18 6-6-6-6\"/>",
    "chevrons-up-down": "<path d=\"m7 15 5 5 5-5\"/><path d=\"m7 9 5-5 5 5\"/>",
    "circle": "<circle cx=\"12\" cy=\"12\" r=\"10\"/>",
    "circle-chevron-down": "<circle cx=\"12\" cy=\"12\" r=\"10\"/><path d=\"m16 10-4 4-4-4\"/>",
    "circle-dot": "<circle cx=\"12\" cy=\"12\" r=\"1\"/><circle cx=\"12\" cy=\"12\" r=\"10\"/>",
    "circle-play": "<path d=\"M9 9.003a1 1 0 0 1 1.517-.859l4.997 2.997a1 1 0 0 1 0 1.718l-4.997 2.997A1 1 0 0 1 9 14.996z\"/><circle cx=\"12\" cy=\"12\" r=\"10\"/>",
    "circle-stop": "<circle cx=\"12\" cy=\"12\" r=\"10\"/><rect x=\"9\" y=\"9\" width=\"6\" height=\"6\" rx=\"1\"/>",
    "circle-x": "<circle cx=\"12\" cy=\"12\" r=\"10\"/><path d=\"m15 9-6 6\"/><path d=\"m9 9 6 6\"/>",
    "clipboard-list": "<rect width=\"8\" height=\"4\" x=\"8\" y=\"2\" rx=\"1\" ry=\"1\"/><path d=\"M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2\"/><path d=\"M12 11h4\"/><path d=\"M12 16h4\"/><path d=\"M8 11h.01\"/><path d=\"M8 16h.01\"/>",
    "corner-down-left": "<path d=\"M20 4v7a4 4 0 0 1-4 4H4\"/><path d=\"m9 10-5 5 5 5\"/>",
    "corner-down-right": "<path d=\"m15 10 5 5-5 5\"/><path d=\"M4 4v7a4 4 0 0 0 4 4h12\"/>",
    "corner-left-up": "<path d=\"M14 9 9 4 4 9\"/><path d=\"M20 20h-7a4 4 0 0 1-4-4V4\"/>",
    "corner-right-down": "<path d=\"m10 15 5 5 5-5\"/><path d=\"M4 4h7a4 4 0 0 1 4 4v12\"/>",
    "crown": "<path d=\"M11.562 3.266a.5.5 0 0 1 .876 0L15.39 8.87a1 1 0 0 0 1.516.294L21.183 5.5a.5.5 0 0 1 .798.519l-2.834 10.246a1 1 0 0 1-.956.734H5.81a1 1 0 0 1-.957-.734L2.02 6.02a.5.5 0 0 1 .798-.519l4.276 3.664a1 1 0 0 0 1.516-.294z\"/><path d=\"M5 21h14\"/>",
    "delete": "<path d=\"M10 5a2 2 0 0 0-1.344.519l-6.328 5.74a1 1 0 0 0 0 1.481l6.328 5.741A2 2 0 0 0 10 19h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2z\"/><path d=\"m12 9 6 6\"/><path d=\"m18 9-6 6\"/>",
    "ear": "<path d=\"M6 8.5a6.5 6.5 0 1 1 13 0c0 6-6 6-6 10a3.5 3.5 0 1 1-7 0\"/><path d=\"M15 8.5a2.5 2.5 0 0 0-5 0v1a2 2 0 1 1 0 4\"/>",
    "ellipsis": "<circle cx=\"12\" cy=\"12\" r=\"1\"/><circle cx=\"19\" cy=\"12\" r=\"1\"/><circle cx=\"5\" cy=\"12\" r=\"1\"/>",
    "external-link": "<path d=\"M15 3h6v6\"/><path d=\"M10 14 21 3\"/><path d=\"M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6\"/>",
    "eye": "<path d=\"M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0\"/><circle cx=\"12\" cy=\"12\" r=\"3\"/>",
    "file-text": "<path d=\"M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z\"/><path d=\"M14 2v5a1 1 0 0 0 1 1h5\"/><path d=\"M10 9H8\"/><path d=\"M16 13H8\"/><path d=\"M16 17H8\"/>",
    "folder": "<path d=\"M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z\"/>",
    "folder-open": "<path d=\"m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2\"/>",
    "grip-vertical": "<circle cx=\"9\" cy=\"12\" r=\"1\"/><circle cx=\"9\" cy=\"5\" r=\"1\"/><circle cx=\"9\" cy=\"19\" r=\"1\"/><circle cx=\"15\" cy=\"12\" r=\"1\"/><circle cx=\"15\" cy=\"5\" r=\"1\"/><circle cx=\"15\" cy=\"19\" r=\"1\"/>",
    "hammer": "<path d=\"m15 12-9.373 9.373a1 1 0 0 1-3.001-3L12 9\"/><path d=\"m18 15 4-4\"/><path d=\"m21.5 11.5-1.914-1.914A2 2 0 0 1 19 8.172v-.344a2 2 0 0 0-.586-1.414l-1.657-1.657A6 6 0 0 0 12.516 3H9l1.243 1.243A6 6 0 0 1 12 8.485V10l2 2h1.172a2 2 0 0 1 1.414.586L18.5 14.5\"/>",
    "hand": "<path d=\"M18 11V6a2 2 0 0 0-2-2 2 2 0 0 0-2 2\"/><path d=\"M14 10V4a2 2 0 0 0-2-2 2 2 0 0 0-2 2v2\"/><path d=\"M10 10.5V6a2 2 0 0 0-2-2 2 2 0 0 0-2 2v8\"/><path d=\"M18 8a2 2 0 1 1 4 0v6a8 8 0 0 1-8 8h-2c-2.8 0-4.5-.86-5.99-2.34l-3.6-3.6a2 2 0 0 1 2.83-2.82L7 15\"/>",
    "hand-grab": "<path d=\"M18 11.5V9a2 2 0 0 0-2-2 2 2 0 0 0-2 2v1.4\"/><path d=\"M14 10V8a2 2 0 0 0-2-2 2 2 0 0 0-2 2v2\"/><path d=\"M10 9.9V9a2 2 0 0 0-2-2 2 2 0 0 0-2 2v5\"/><path d=\"M6 14a2 2 0 0 0-2-2 2 2 0 0 0-2 2\"/><path d=\"M18 11a2 2 0 1 1 4 0v3a8 8 0 0 1-8 8h-4a8 8 0 0 1-8-8 2 2 0 1 1 4 0\"/>",
    "hand-heart": "<path d=\"M11 14h2a2 2 0 0 0 0-4h-3c-.6 0-1.1.2-1.4.6L3 16\"/><path d=\"m14.45 13.39 5.05-4.694C20.196 8 21 6.85 21 5.75a2.75 2.75 0 0 0-4.797-1.837.276.276 0 0 1-.406 0A2.75 2.75 0 0 0 11 5.75c0 1.2.802 2.248 1.5 2.946L16 11.95\"/><path d=\"m2 15 6 6\"/><path d=\"m7 20 1.6-1.4c.3-.4.8-.6 1.4-.6h4c1.1 0 2.1-.4 2.8-1.2l4.6-4.4a1 1 0 0 0-2.75-2.91\"/>",
    "handshake": "<path d=\"m11 17 2 2a1 1 0 1 0 3-3\"/><path d=\"m14 14 2.5 2.5a1 1 0 1 0 3-3l-3.88-3.88a3 3 0 0 0-4.24 0l-.88.88a1 1 0 1 1-3-3l2.81-2.81a5.79 5.79 0 0 1 7.06-.87l.47.28a2 2 0 0 0 1.42.25L21 4\"/><path d=\"m21 3 1 11h-2\"/><path d=\"M3 3 2 14l6.5 6.5a1 1 0 1 0 3-3\"/><path d=\"M3 4h8\"/>",
    "headphones": "<path d=\"M3 14h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-7a9 9 0 0 1 18 0v7a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3\"/>",
    "history": "<path d=\"M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8\"/><path d=\"M3 3v5h5\"/><path d=\"M12 7v5l4 2\"/>",
    "hourglass": "<path d=\"M5 22h14\"/><path d=\"M5 2h14\"/><path d=\"M17 22v-4.172a2 2 0 0 0-.586-1.414L12 12l-4.414 4.414A2 2 0 0 0 7 17.828V22\"/><path d=\"M7 2v4.172a2 2 0 0 0 .586 1.414L12 12l4.414-4.414A2 2 0 0 0 17 6.172V2\"/>",
    "house": "<path d=\"M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8\"/><path d=\"M3 10a2 2 0 0 1 .709-1.528l7-6a2 2 0 0 1 2.582 0l7 6A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z\"/>",
    "info": "<circle cx=\"12\" cy=\"12\" r=\"10\"/><path d=\"M12 16v-4\"/><path d=\"M12 8h.01\"/>",
    "key-round": "<path d=\"M2.586 17.414A2 2 0 0 0 2 18.828V21a1 1 0 0 0 1 1h3a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h1a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h.172a2 2 0 0 0 1.414-.586l.814-.814a6.5 6.5 0 1 0-4-4z\"/><circle cx=\"16.5\" cy=\"7.5\" r=\".5\" fill=\"currentColor\"/>",
    "laptop": "<path d=\"M18 5a2 2 0 0 1 2 2v8.526a2 2 0 0 0 .212.897l1.068 2.127a1 1 0 0 1-.9 1.45H3.62a1 1 0 0 1-.9-1.45l1.068-2.127A2 2 0 0 0 4 15.526V7a2 2 0 0 1 2-2z\"/><path d=\"M20.054 15.987H3.946\"/>",
    "layout-list": "<rect width=\"7\" height=\"7\" x=\"3\" y=\"3\" rx=\"1\"/><rect width=\"7\" height=\"7\" x=\"3\" y=\"14\" rx=\"1\"/><path d=\"M14 4h7\"/><path d=\"M14 9h7\"/><path d=\"M14 15h7\"/><path d=\"M14 20h7\"/>",
    "link": "<path d=\"m11 6 1.5-1.5a5 5 0 0 1 8.415 3.51A5 5 0 0 1 19.5 11.5L18 13\"/><path d=\"m13 18-1.5 1.5a5 5 0 0 1-8.415-3.51A5 5 0 0 1 4.5 12.5L6 11\"/><path d=\"m9 15 6-6\"/>",
    "list-checks": "<path d=\"M13 5h8\"/><path d=\"M13 12h8\"/><path d=\"M13 19h8\"/><path d=\"m3 17 2 2 4-4\"/><path d=\"m3 7 2 2 4-4\"/>",
    "lock": "<rect width=\"18\" height=\"11\" x=\"3\" y=\"11\" rx=\"2\" ry=\"2\"/><path d=\"M7 11V7a5 5 0 0 1 10 0v4\"/>",
    "lock-open": "<rect width=\"18\" height=\"11\" x=\"3\" y=\"11\" rx=\"2\" ry=\"2\"/><path d=\"M7 11V7a5 5 0 0 1 9.9-1\"/>",
    "log-in": "<path d=\"m10 17 5-5-5-5\"/><path d=\"M15 12H3\"/><path d=\"M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4\"/>",
    "luggage": "<path d=\"M6 20a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2\"/><path d=\"M8 18V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v14\"/><path d=\"M10 20h4\"/><circle cx=\"16\" cy=\"20\" r=\"2\"/><circle cx=\"8\" cy=\"20\" r=\"2\"/>",
    "mail": "<path d=\"m22 7-8.991 5.727a2 2 0 0 1-2.009 0L2 7\"/><rect x=\"2\" y=\"4\" width=\"20\" height=\"16\" rx=\"2\"/>",
    "mail-question-mark": "<path d=\"M22 10.35V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12.3\"/><path d=\"m22 7-8.97 5.7a2 2 0 0 1-2.06 0L2 7\"/><path d=\"M20 18.5c.5-1 2-1 2-2.5a2 2 0 0 0-2-2 2.5 2.5 0 0 0-2 1\"/><path d=\"M20 22h.01\"/>",
    "mailbox": "<path d=\"M22 17a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9.5C2 7 4 5 6.5 5H18c2.2 0 4 1.8 4 4z\"/><polyline points=\"15,9 18,9 18,11\"/><path d=\"M6.5 5C9 5 11 7 11 9.5V17a2 2 0 0 1-2 2\"/><line x1=\"6\" x2=\"7\" y1=\"10\" y2=\"10\"/>",
    "map-pin": "<path d=\"M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0\"/><circle cx=\"12\" cy=\"10\" r=\"3\"/>",
    "mars": "<path d=\"M16 3h5v5\"/><path d=\"m21 3-6.75 6.75\"/><circle cx=\"10\" cy=\"14\" r=\"6\"/>",
    "menu": "<path d=\"M4 5h16\"/><path d=\"M4 12h16\"/><path d=\"M4 19h16\"/>",
    "message-circle-more": "<path d=\"M2.992 16.342a2 2 0 0 1 .094 1.167l-1.065 3.29a1 1 0 0 0 1.236 1.168l3.413-.998a2 2 0 0 1 1.099.092 10 10 0 1 0-4.777-4.719\"/><path d=\"M8 12h.01\"/><path d=\"M12 12h.01\"/><path d=\"M16 12h.01\"/>",
    "message-square": "<path d=\"M22 17a2 2 0 0 1-2 2H6.828a2 2 0 0 0-1.414.586l-2.202 2.202A.71.71 0 0 1 2 21.286V5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2z\"/>",
    "message-square-warning": "<path d=\"M22 17a2 2 0 0 1-2 2H6.828a2 2 0 0 0-1.414.586l-2.202 2.202A.71.71 0 0 1 2 21.286V5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2z\"/><path d=\"M12 15h.01\"/><path d=\"M12 7v4\"/>",
    "mic": "<path d=\"M12 19v3\"/><path d=\"M19 10v2a7 7 0 0 1-14 0v-2\"/><rect x=\"9\" y=\"2\" width=\"6\" height=\"13\" rx=\"3\"/>",
    "monitor": "<rect width=\"20\" height=\"14\" x=\"2\" y=\"3\" rx=\"2\"/><line x1=\"8\" x2=\"16\" y1=\"21\" y2=\"21\"/><line x1=\"12\" x2=\"12\" y1=\"17\" y2=\"21\"/>",
    "monitor-off": "<path d=\"M12 17v4\"/><path d=\"M17 17H4a2 2 0 0 1-2-2V5a2 2 0 0 1 1.184-1.826\"/><path d=\"m2 2 20 20\"/><path d=\"M8 21h8\"/><path d=\"M8.656 3H20a2 2 0 0 1 2 2v10a2 2 0 0 1-.293 1.042\"/>",
    "moon": "<path d=\"M20.985 12.486a9 9 0 1 1-9.473-9.472c.405-.022.617.46.402.803a6 6 0 0 0 8.268 8.268c.344-.215.825-.004.803.401\"/>",
    "notebook-pen": "<path d=\"M13.4 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-7.4\"/><path d=\"M2 6h4\"/><path d=\"M2 10h4\"/><path d=\"M2 14h4\"/><path d=\"M2 18h4\"/><path d=\"M21.378 5.626a1 1 0 1 0-3.004-3.004l-5.01 5.012a2 2 0 0 0-.506.854l-.837 2.87a.5.5 0 0 0 .62.62l2.87-.837a2 2 0 0 0 .854-.506z\"/>",
    "octagon-x": "<path d=\"m15 9-6 6\"/><path d=\"M2.586 16.726A2 2 0 0 1 2 15.312V8.688a2 2 0 0 1 .586-1.414l4.688-4.688A2 2 0 0 1 8.688 2h6.624a2 2 0 0 1 1.414.586l4.688 4.688A2 2 0 0 1 22 8.688v6.624a2 2 0 0 1-.586 1.414l-4.688 4.688a2 2 0 0 1-1.414.586H8.688a2 2 0 0 1-1.414-.586z\"/><path d=\"m9 9 6 6\"/>",
    "package": "<path d=\"M11 21.73a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73z\"/><path d=\"M12 22V12\"/><polyline points=\"3.29 7 12 12 20.71 7\"/><path d=\"m7.5 4.27 9 5.15\"/>",
    "panel-left-close": "<rect width=\"18\" height=\"18\" x=\"3\" y=\"3\" rx=\"2\"/><path d=\"M9 3v18\"/><path d=\"m16 15-3-3 3-3\"/>",
    "paperclip": "<path d=\"m16 6-8.414 8.586a2 2 0 0 0 2.829 2.829l8.414-8.586a4 4 0 1 0-5.657-5.657l-8.379 8.551a6 6 0 1 0 8.485 8.485l8.379-8.551\"/>",
    "pause": "<rect x=\"14\" y=\"3\" width=\"5\" height=\"18\" rx=\"1\"/><rect x=\"5\" y=\"3\" width=\"5\" height=\"18\" rx=\"1\"/>",
    "pen-line": "<path d=\"M13 21h8\"/><path d=\"M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z\"/>",
    "pencil": "<path d=\"M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z\"/><path d=\"m15 5 4 4\"/>",
    "pencil-ruler": "<path d=\"M13 7 8.7 2.7a2.41 2.41 0 0 0-3.4 0L2.7 5.3a2.41 2.41 0 0 0 0 3.4L7 13\"/><path d=\"m8 6 2-2\"/><path d=\"m18 16 2-2\"/><path d=\"m17 11 4.3 4.3c.94.94.94 2.46 0 3.4l-2.6 2.6c-.94.94-2.46.94-3.4 0L11 17\"/><path d=\"M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z\"/><path d=\"m15 5 4 4\"/>",
    "pin": "<path d=\"M12 17v5\"/><path d=\"M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z\"/>",
    "plus": "<path d=\"M5 12h14\"/><path d=\"M12 5v14\"/>",
    "presentation": "<path d=\"M2 3h20\"/><path d=\"M21 3v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V3\"/><path d=\"m7 21 5-5 5 5\"/>",
    "puzzle": "<path d=\"M15.39 4.39a1 1 0 0 0 1.68-.474 2.5 2.5 0 1 1 3.014 3.015 1 1 0 0 0-.474 1.68l1.683 1.682a2.414 2.414 0 0 1 0 3.414L19.61 15.39a1 1 0 0 1-1.68-.474 2.5 2.5 0 1 0-3.014 3.015 1 1 0 0 1 .474 1.68l-1.683 1.682a2.414 2.414 0 0 1-3.414 0L8.61 19.61a1 1 0 0 0-1.68.474 2.5 2.5 0 1 1-3.014-3.015 1 1 0 0 0 .474-1.68l-1.683-1.682a2.414 2.414 0 0 1 0-3.414L4.39 8.61a1 1 0 0 1 1.68.474 2.5 2.5 0 1 0 3.014-3.015 1 1 0 0 1-.474-1.68l1.683-1.682a2.414 2.414 0 0 1 3.414 0z\"/>",
    "refresh-cw": "<path d=\"M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8\"/><path d=\"M21 3v5h-5\"/><path d=\"M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16\"/><path d=\"M8 16H3v5\"/>",
    "rocket": "<path d=\"M12 15v5s3.03-.55 4-2c1.08-1.62 0-5 0-5\"/><path d=\"M4.5 16.5c-1.5 1.26-2 5-2 5s3.74-.5 5-2c.71-.84.7-2.13-.09-2.91a2.18 2.18 0 0 0-2.91-.09\"/><path d=\"M9 12a22 22 0 0 1 2-3.95A12.88 12.88 0 0 1 22 2c0 2.72-.78 7.5-6 11a22.4 22.4 0 0 1-4 2z\"/><path d=\"M9 12H4s.55-3.03 2-4c1.62-1.08 5 .05 5 .05\"/>",
    "rotate-ccw": "<path d=\"M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8\"/><path d=\"M3 3v5h5\"/>",
    "save": "<path d=\"M15.2 3a2 2 0 0 1 1.4.6l3.8 3.8a2 2 0 0 1 .6 1.4V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z\"/><path d=\"M17 21v-7a1 1 0 0 0-1-1H8a1 1 0 0 0-1 1v7\"/><path d=\"M7 3v4a1 1 0 0 0 1 1h7\"/>",
    "scale": "<path d=\"M12 3v18\"/><path d=\"m19 8 3 8a5 5 0 0 1-6 0zV7\"/><path d=\"M3 7h1a17 17 0 0 0 8-2 17 17 0 0 0 8 2h1\"/><path d=\"m5 8 3 8a5 5 0 0 1-6 0zV7\"/><path d=\"M7 21h10\"/>",
    "scissors": "<circle cx=\"6\" cy=\"6\" r=\"3\"/><path d=\"M8.12 8.12 12 12\"/><path d=\"M20 4 8.12 15.88\"/><circle cx=\"6\" cy=\"18\" r=\"3\"/><path d=\"M14.8 14.8 20 20\"/>",
    "scroll-text": "<path d=\"M15 12h-5\"/><path d=\"M15 8h-5\"/><path d=\"M19 17V5a2 2 0 0 0-2-2H4\"/><path d=\"M8 21h12a2 2 0 0 0 2-2v-1a1 1 0 0 0-1-1H11a1 1 0 0 0-1 1v1a2 2 0 1 1-4 0V5a2 2 0 1 0-4 0v2a1 1 0 0 0 1 1h3\"/>",
    "search": "<path d=\"m21 21-4.34-4.34\"/><circle cx=\"11\" cy=\"11\" r=\"8\"/>",
    "settings": "<path d=\"M9.671 4.136a2.34 2.34 0 0 1 4.659 0 2.34 2.34 0 0 0 3.319 1.915 2.34 2.34 0 0 1 2.33 4.033 2.34 2.34 0 0 0 0 3.831 2.34 2.34 0 0 1-2.33 4.033 2.34 2.34 0 0 0-3.319 1.915 2.34 2.34 0 0 1-4.659 0 2.34 2.34 0 0 0-3.32-1.915 2.34 2.34 0 0 1-2.33-4.033 2.34 2.34 0 0 0 0-3.831A2.34 2.34 0 0 1 6.35 6.051a2.34 2.34 0 0 0 3.319-1.915\"/><circle cx=\"12\" cy=\"12\" r=\"3\"/>",
    "shield": "<path d=\"M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z\"/>",
    "sparkles": "<path d=\"M11.017 2.814a1 1 0 0 1 1.966 0l1.051 5.558a2 2 0 0 0 1.594 1.594l5.558 1.051a1 1 0 0 1 0 1.966l-5.558 1.051a2 2 0 0 0-1.594 1.594l-1.051 5.558a1 1 0 0 1-1.966 0l-1.051-5.558a2 2 0 0 0-1.594-1.594l-5.558-1.051a1 1 0 0 1 0-1.966l5.558-1.051a2 2 0 0 0 1.594-1.594z\"/><path d=\"M20 2v4\"/><path d=\"M22 4h-4\"/><circle cx=\"4\" cy=\"20\" r=\"2\"/>",
    "split": "<path d=\"M16 3h5v5\"/><path d=\"M8 3H3v5\"/><path d=\"M12 22v-8.3a4 4 0 0 0-1.172-2.872L3 3\"/><path d=\"m15 9 6-6\"/>",
    "sprout": "<path d=\"M14 9.536V7a4 4 0 0 1 4-4h1.5a.5.5 0 0 1 .5.5V5a4 4 0 0 1-4 4 4 4 0 0 0-4 4c0 2 1 3 1 5a5 5 0 0 1-1 3\"/><path d=\"M4 9a5 5 0 0 1 8 4 5 5 0 0 1-8-4\"/><path d=\"M5 21h14\"/>",
    "square": "<rect width=\"18\" height=\"18\" x=\"3\" y=\"3\" rx=\"2\"/>",
    "square-check": "<rect width=\"18\" height=\"18\" x=\"3\" y=\"3\" rx=\"2\"/><path d=\"m16 9-5.5 5.5L8 12\"/>",
    "square-chevron-right": "<rect width=\"18\" height=\"18\" x=\"3\" y=\"3\" rx=\"2\"/><path d=\"m10 8 4 4-4 4\"/>",
    "star": "<path d=\"M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.12 2.12 0 0 0 1.595 1.16l5.166.756a.53.53 0 0 1 .294.904l-3.736 3.638a2.12 2.12 0 0 0-.611 1.878l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.12 2.12 0 0 0-1.973 0L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.12 2.12 0 0 0-.611-1.879L2.16 9.795a.53.53 0 0 1 .294-.906l5.165-.755a2.12 2.12 0 0 0 1.597-1.16z\"/>",
    "tag": "<path d=\"M12.586 2.586A2 2 0 0 0 11.172 2H4a2 2 0 0 0-2 2v7.172a2 2 0 0 0 .586 1.414l8.704 8.704a2.426 2.426 0 0 0 3.42 0l6.58-6.58a2.426 2.426 0 0 0 0-3.42z\"/><circle cx=\"7.5\" cy=\"7.5\" r=\".5\" fill=\"currentColor\"/>",
    "terminal": "<path d=\"M12 19h8\"/><path d=\"m4 17 6-6-6-6\"/>",
    "timer": "<line x1=\"10\" x2=\"14\" y1=\"2\" y2=\"2\"/><line x1=\"12\" x2=\"15\" y1=\"14\" y2=\"11\"/><circle cx=\"12\" cy=\"14\" r=\"8\"/>",
    "trash-2": "<path d=\"M10 11v6\"/><path d=\"M14 11v6\"/><path d=\"M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6\"/><path d=\"M3 6h18\"/><path d=\"M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2\"/>",
    "tree-deciduous": "<path d=\"M8 19a4 4 0 0 1-2.24-7.32A3.5 3.5 0 0 1 9 6.03V6a3 3 0 1 1 6 0v.04a3.5 3.5 0 0 1 3.24 5.65A4 4 0 0 1 16 19Z\"/><path d=\"M12 19v3\"/>",
    "triangle-alert": "<path d=\"m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3\"/><path d=\"M12 9v4\"/><path d=\"M12 17h.01\"/>",
    "tv": "<path d=\"m17 2-5 5-5-5\"/><rect width=\"20\" height=\"15\" x=\"2\" y=\"7\" rx=\"2\"/>",
    "undo-2": "<path d=\"M9 14 4 9l5-5\"/><path d=\"M4 9h10.5a5.5 5.5 0 0 1 5.5 5.5 5.5 5.5 0 0 1-5.5 5.5H11\"/>",
    "user": "<path d=\"M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2\"/><circle cx=\"12\" cy=\"7\" r=\"4\"/>",
    "user-round": "<circle cx=\"12\" cy=\"8\" r=\"5\"/><path d=\"M20 21a8 8 0 0 0-16 0\"/>",
    "users": "<path d=\"M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2\"/><path d=\"M16 3.128a4 4 0 0 1 0 7.744\"/><path d=\"M22 21v-2a4 4 0 0 0-3-3.87\"/><circle cx=\"9\" cy=\"7\" r=\"4\"/>",
    "venus": "<path d=\"M12 15v7\"/><path d=\"M9 19h6\"/><circle cx=\"12\" cy=\"9\" r=\"6\"/>",
    "volume-2": "<path d=\"M11 4.702a.705.705 0 0 0-1.203-.498L6.413 7.587A1.4 1.4 0 0 1 5.416 8H3a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2.416a1.4 1.4 0 0 1 .997.413l3.383 3.384A.705.705 0 0 0 11 19.298z\"/><path d=\"M16 9a5 5 0 0 1 0 6\"/><path d=\"M19.364 18.364a9 9 0 0 0 0-12.728\"/>",
    "volume-x": "<path d=\"M11 4.702a.7.7 0 0 0-1.203-.498L6.413 7.587A1.4 1.4 0 0 1 5.416 8H3a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2.416a1.4 1.4 0 0 1 .997.413l3.383 3.384A.7.7 0 0 0 11 19.298z\"/><path d=\"m16.5 14.5 5-5\"/><path d=\"m16.5 9.5 5 5\"/>",
    "x": "<path d=\"M18 6 6 18\"/><path d=\"m6 6 12 12\"/>",
  };
  const RE = new RegExp("(?:🧑‍🤝‍🧑|☰|✓|🤖|▶|🐝|🌳|＋|📁|🙋|→|💤|🔗|🧭|⏳|🗄|▼|✕|⎇|🔒|⚠|⚖|📄|←|🎤|↑|📮|⤴|🖥|🔓|⤵|↗|📺|✂|📎|↓|↕|⏱|🕘|💬|📝|🤛|▾|🪟|↺|📨|›|🏷|✉|▸|🏠|🐚|📅|🖼|🔁|🗂|💻|⏎|⇧|🗑|📋|↩|👤|👀|✋|●|📫|🛠|🔍|🧳|🗓|⛓|↻|⏸|🔑|■|⚙|📦|📊|✅|◀|💾|📜|🎙|⏰|🛡|○|👥|🌱|📥|📍|▽|✎|🔇|🔊|◧|🏡|⌫|🎧|☑|☐|🚀|★|✗|🧊|⛔|🔧|💭|✧|✍|⇥|⏹|🔖|📂|📌|↳|⌄|❓|👂|⠿|🤝|🧑|👁|📘|📷|📖|♀|♂|ⓘ|⋯)[\uFE0E\uFE0F]?", "gu");
  const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ESC[c]);

  // The inside of an icon's span: the drawing, then the emoji as hidden text.
  function icInner(name, ch) {
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" ' +
      'stroke-linejoin="round" focusable="false">' + (SVG[name] || "") + "</svg>" +
      (ch ? '<span class="ic-t">' + esc(ch) + "</span>" : "");
  }
  // cls: the place's own class beside .ic (its size).
  function icHTML(name, ch, cls) {
    return '<span class="ic' + (cls ? " " + cls : "") + '" aria-hidden="true">' + icInner(name, ch) + "</span>";
  }
  function ic(name, ch) {
    const s = document.createElement("span");
    s.className = "ic"; s.setAttribute("aria-hidden", "true");
    s.innerHTML = icInner(name, ch);
    return s;
  }
  // A word cut into [text, mark, text, mark, ...]: each mark { ch, name }.
  function split(text) {
    const out = [];
    let at = 0;
    for (const m of String(text).matchAll(RE)) {
      out.push(text.slice(at, m.index), { ch: m[0], name: ICON[MARK[m[0].replace("\uFE0F", "")]] });
      at = m.index + m[0].length;
    }
    out.push(String(text).slice(at));
    return out;
  }
  function labelNodes(text) {
    const f = document.createDocumentFragment();
    for (const p of split(text == null ? "" : text)) {
      if (typeof p === "string") { if (p) f.append(p); }
      else f.append(ic(p.name, p.ch));
    }
    return f;
  }
  function setLabel(el, text) {
    if (/^(OPTION|TEXTAREA|INPUT|TITLE|CODE|PRE)$/.test(el.tagName)) el.textContent = text;
    else el.replaceChildren(labelNodes(text));
  }
  function labelHTML(text) {
    return split(text == null ? "" : text).map((p) => typeof p === "string" ? esc(p) : icHTML(p.name, p.ch)).join("");
  }
  // Preact: the word as children (strings and icon spans), for html`<b>${label(word)}</b>`.
  function label(text) {
    if (typeof text !== "string") return text;   // a part already (a vnode, null): as it is
    const h = window.preact.h;
    const parts = split(text == null ? "" : text);
    if (parts.length === 1) return parts[0];
    return parts.map((p, i) => typeof p === "string" ? p :
      h("span", { key: "ic" + i, class: "ic", "aria-hidden": "true", dangerouslySetInnerHTML: { __html: icInner(p.name, p.ch) } }));
  }
  // Preact: one icon by its meaning, html`${icv(ICON.homeBranch, "🏠")}`.
  function icv(name, ch, key, cls) {
    return window.preact.h("span", { key, class: cls ? "ic " + cls : "ic", "aria-hidden": "true", dangerouslySetInnerHTML: { __html: icInner(name, ch) } });
  }
  // The page's own markup (index.html), once, as it is first drawn (after aizaI18n.apply): its words
  // and the marks written in it. Not a watch: what code draws later goes through the calls above.
  const SKIP = "script,style,textarea,input,select,option,code,pre,.ic,[data-raw]";
  function paintStatic(root) {
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode: (n) => (RE.lastIndex = 0, RE.test(n.data)) && !n.parentElement.closest(SKIP)
        ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT,
    });
    const found = [];
    while (w.nextNode()) found.push(w.currentNode);
    for (const n of found) n.replaceWith(labelNodes(n.data));
    // A button's mark that is no character of a word: <span data-ic="<meaning>">, its class kept.
    for (const el of root.querySelectorAll("[data-ic]")) {
      const s = ic(ICON[el.dataset.ic]);
      s.classList.add(...el.classList);
      el.replaceWith(s);
    }
  }
  // The pages of their own (outbox-browse, md-view, the extensions' pages) have no tw.css: the icon's
  // shape comes with this file, at the head's start and with no weight (:where), so a page's own wins.
  if (document.head && !document.getElementById("aiza-icons-css")) {
    const css = document.createElement("style");
    css.id = "aiza-icons-css";
    // In a layer of its own, first, so the lowest: outside a layer it out-ranked every layered rule of
    // tw.css whatever their weight (12/16: the round button's mark kept 1.1em).
    css.textContent = "@layer aiza-icons{:where(.ic){display:inline-block;width:1.1em;height:1.1em;vertical-align:-0.2em;flex:none;position:relative}" +
      ":where(.ic>svg){display:block;width:100%;height:100%}" +
      ":where(.ic-t){position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap;border:0}}";
    document.head.prepend(css);
  }
  window.aizaIcons = { ICON, ic, icv, icHTML, label, labelNodes, labelHTML, setLabel, split, paintStatic };
})();
