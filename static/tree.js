// The work tree's view (the deployment notes): the tree and its ⋯ menu and
// panels (Preact components TreeView / TreeRow / TreeMenu), dragging (⠿),
// the 人と AI / 週のまとめ / 利用 / ⛓ views, and the tree's own state.
//
// One of the page's plain scripts (no build step): index.html loads them in
// order, and they share one global scope, so a function or a top-level
// let/const here is seen by name from the others. Loaded before app.js;
// nothing here runs app.js's code while loading (only when called), so the
// order among the page's files does not matter for it. Split out of app.js
// 2026-11-24 (the deployment notes).
"use strict";
// The marks of the tree's own words as Lucide icons, called by meaning (icons.js, 2026-12-16).
const TIco = window.aizaIcons;
const treeClosed = new Set();
let treeMenuScrollHooked = false;
let treeArrange = false; // ↕: rows carry ⠿ to drag them among their siblings or under another; ended by ↕ again or the band's 終わる, as the list (U6)
let treeFrom = null;    // 『この枝から見る』: the branch the tree is drawn from (null: all of it)
let treeFocus = null;   // the node to scroll to and mark once (from a session's 🌳)
// まとめて扱う (the deployment notes まとめて扱う, 2026-12-10, the user via the aiza 担当): while ↕
// is on, a long press on one's own item starts picking, then a tap picks or drops (the band below: how many,
// 終わる). A picked item's ✎ is 「N 件の項目」 for all of them (treeManyItems); another item's ✎ is that one alone,
// and the picking ends. Ends with ↕ too.
const treePicked = new Set();
let treeBand = null;
function treePicking() { return !!treeBand && ui.pick.active() === treeBand; }
function treePickable(n) {
  const me = treeData && treeData.user;
  return !!n && !!me && (n.owner === me || (n.members || []).includes(me));
}
function treePickFlip(id) {
  if (!treePicking()) {
    treePicked.clear();
    treeBand = ui.pick.band({ what: t("tree.pick_items"), count: () => treePicked.size,
                              onEnd: () => { treeBand = null; treePicked.clear(); treeRerender(); } });
  }
  treePicked.has(id) ? treePicked.delete(id) : treePicked.add(id);
  treeBand.update();
  treeRerender();
}
// A search result's tree row (search.js) while picking: the tree's row (its look; its tap picks, true)
function treePickLook(row, id) {
  const on = treePicking() && treePickable(treeNodeById(id));
  row.classList.toggle("pick-on", on);
  if (on) ui.pick.check(row, treePicked.has(id));
  else { const c = row.querySelector(":scope > .pick-check"); if (c) c.remove(); }
  ui.pick.mark(row, treePicking() && treePicked.has(id));
}
function treePickTap(id) {
  if (!treePicking()) return false;
  if (treePickable(treeNodeById(id))) treePickFlip(id);
  return true;
}
// The ✎ of a picked item, others picked too: for all of them
function treePickedMany(n) { return treePicking() && treePicked.size > 1 && treePicked.has(n.id); }
// After an action on the picked: what failed stays picked; nothing failed, the picking ends.
function treePickedLeft(failed) {
  if (!treePicking()) return;
  treePicked.clear();
  for (const id of failed) treePicked.add(id);
  if (!failed.length) treeBand.end(); else { treeBand.update(); treeRerender(); }
}
// One press on a row: a long one picks (only while ↕), a tap while picking picks or drops
function treeRowPress(el) {
  if (!el || el._treePick) return;
  el._treePick = true;
  ui.pick.press(el, {
    onLong: () => {
      const n = treeNodeById(el.dataset.id);
      if (!treeArrange || !treePickable(n)) return false;
      treePickFlip(n.id);
      return true;
    },
    onTap: (e) => {
      if (!treePicking() || (e.target.closest && e.target.closest(".tbtns, .tgrip, .tog, .tmenu"))) return;
      e.preventDefault();
      const n = treeNodeById(el.dataset.id);
      if (treePickable(n)) treePickFlip(n.id);
    },
  });
}
// A link to one node, /agents/#tree=<id> (2026-11-21, the user): jumped to once the tree is loaded.
let treePendingJump = null;
// The tree's data, its filter and the 週のまとめ / 利用 views' (declared here,
// where they change; the to-do page reads them).
let treeData = null, treeFilter = "all", treeLoading = false, treeAt = 0;
let treeTurnScope = "me";
let weekData = null, weekAt = 0;
let usageData = null, usageAt = 0, usageSpan = 4;
// /agents/#tree=<id>: to that node once the tree is read again (app.js's applyHash).
function jumpToTree(id) {
  treePendingJump = id;
  treeAt = 0;
  loadTree();
}
try { for (const id of JSON.parse(localStorage.getItem("aiza-tree-closed") || "[]")) treeClosed.add(id); } catch (e) {}
// No open/close kept in this browser yet (a first look): the trees start closed, their roots each
// closed once the tree is read (2026-12-08, the user via the aiza 担当). Kept from then on as before.
let treeFirstLook = false;
try { treeFirstLook = localStorage.getItem("aiza-tree-closed") === null; } catch (e) {}
// Open items whose finished branches are shown too (▾); an open item
// without it (▿) hides them behind one 「✓ 済みの枝 n 件」 row (2026-11-20,
// the user).
const treeShowDone = new Set();
try { for (const id of JSON.parse(localStorage.getItem("aiza-tree-show-done") || "[]")) treeShowDone.add(id); } catch (e) {}
// Lead items in a closed item whose helpers are shown under the lead's row
// (its title, 2026-11-27, the user).
const treePeekOpen = new Set();
try { for (const id of JSON.parse(localStorage.getItem("aiza-tree-peek-open") || "[]")) treePeekOpen.add(id); } catch (e) {}
function treeSaveOpen() {
  try {
    localStorage.setItem("aiza-tree-closed", JSON.stringify([...treeClosed]));
    localStorage.setItem("aiza-tree-show-done", JSON.stringify([...treeShowDone]));
    localStorage.setItem("aiza-tree-peek-open", JSON.stringify([...treePeekOpen]));
  } catch (e) {}
}
// Parents whose finished handoff branches are shown (folded by default,
// 2026-11-18, the user).
const treeHandoffsShown = new Set();
// 「予定 N 件」 opened, per parent (aiza-tree-grow G4): only for this page's life.
const treeLaterShown = new Set();
let treeDoneShown = false;
try { treeDoneShown = localStorage.getItem("aiza-tree-done-shown") === "1"; } catch (e) {}
let treeTrRetries = 0;
// Returns a promise of the read (the one already going, if any): the 論点の場 draws again after it.
let treeLoadingPromise = null;
function loadTree() {
  if (treeLoading) return treeLoadingPromise;
  treeLoading = true;
  treeAt = Date.now();
  return (treeLoadingPromise = treeRead().then((r) => {
    treeData = r;
    if (treeFirstLook && Array.isArray(r.nodes)) {
      treeFirstLook = false;
      const ids = new Set(r.nodes.map((n) => n.id));
      for (const n of r.nodes) if (!(n.parent && ids.has(n.parent))) treeClosed.add(n.id);
      treeSaveOpen();
    }
    // Translations being made (plan stage 13): read again shortly.
    if (r.tr_pending && treeTrRetries++ < 6) setTimeout(() => { treeAt = 0; if ((ui.pages.refreshOn && ui.pages.refreshOn())) loadTree(); }, 10000);
    else if (!r.tr_pending) treeTrRetries = 0;
  }).catch((e) => { treeData = { unavailable: e.message, nodes: [] }; })
    .finally(() => {
      treeLoading = false; updateChatTreeBtn();
      const jump = treePendingJump;
      treePendingJump = null;
      if (jump && ((treeData && treeData.nodes) || []).some((n) => n.id === jump)) jumpToTreeNode(jump);
      else {
        if (jump) ui.toast(t("tree.cannot_see_branch_no_longer"), { error: true });
        if ((ui.pages.refreshOn && ui.pages.refreshOn())) renderTodo();   // 番ごと shows the tree's items too (段5)
      }
      // 仕事's tree: where each root goes may have changed (the list's folders).
      if (ui.trees.loaded) ui.trees.loaded();
      issueCandidatesRefresh();
      if (ui.meet) ui.meet.refresh();
    }));
}
// The tree is sent whole once, then only what changed since the version held here (2026-12-22, the user): "v" names what was sent; ?have=<v> answers base, changed, gone and, if it moved, order.
function treeRead() {
  const old = treeData && treeData.v && Array.isArray(treeData.nodes) ? treeData : null;
  return api("/tree" + (old ? "?have=" + encodeURIComponent(old.v) : "")).then((r) => {
    if (!r.base) return r;
    if (!old || r.base !== old.v) return api("/tree");
    return treeMerge(old, r);
  }).then(treeUsage);
}
// usage comes once per session ({session: cost}): put on each branch of this user's that the session is on
function treeUsage(d) {
  for (const n of d.nodes || []) {
    const sid = n.links && n.links.session;
    if (sid && d.usage && d.usage[sid] != null && (n.session_owner || n.owner) === d.user) n.usage = { cost: d.usage[sid] };
    else delete n.usage;
  }
  return d;
}
function treeMerge(old, r) {
  const gone = new Set(r.gone), had = new Set(old.nodes.map((n) => n.id));
  const byId = new Map(old.nodes.filter((n) => !gone.has(n.id)).map((n) => [n.id, n]));
  for (const n of r.changed) {
    // a whole 説明 read before stays while its text is the same (h)
    const d = (byId.get(n.id) || {}).desc;
    if (n.desc && n.desc.more && d && !d.more && d.h === n.desc.h) n.desc = d;
    byId.set(n.id, n);
  }
  const ids = r.order || [...old.nodes.filter((n) => !gone.has(n.id)).map((n) => n.id),
                          ...r.changed.filter((n) => !had.has(n.id)).map((n) => n.id)];
  const out = Object.assign({}, r, { nodes: ids.map((id) => byId.get(id)).filter(Boolean) });
  out.usage = Object.assign({}, old.usage, r.usage);
  for (const k of r.usage_gone || []) delete out.usage[k];
  for (const k of ["base", "changed", "gone", "order", "usage_gone"]) delete out[k];
  return out;
}
// 説明 the list sent cut (desc.more: a finished branch's none of it, another's its head): read whole when a
// row shows it, opens it or edits it; the rows asked for in one draw go in one read.
const treeDescWanted = new Set();
let treeDescReading = null;
function treeWantDesc(id) {
  treeDescWanted.add(id);
  if (!treeDescReading) treeDescReading = new Promise((done, fail) => setTimeout(() => {
    const ids = [...treeDescWanted];
    treeDescWanted.clear();
    treeDescReading = null;
    const read = [];
    for (let i = 0; i < ids.length; i += 200) read.push(api("/tree/desc?ids=" + ids.slice(i, i + 200).join(",")));
    Promise.all(read).then((rs) => {
      const got = Object.assign({}, ...rs.map((r) => r.desc || {}));
      let n_ = 0;
      for (const n of (treeData && treeData.nodes) || []) {
        if (got[n.id] && n.desc && n.desc.more) { n.desc = Object.assign({}, got[n.id], { h: n.desc.h }); n_++; }
      }
      if (n_) treeRerender();
      done();
    }).catch(fail);
  }, 0));
  return treeDescReading;
}
// From a session to its place in the tree (2026-11-20, the user): the node the session took
// on last, among those this viewer may see.
// A session's places in the tree -- the one answer for every caller
// (2026-12-04, the user's GO on aiza-states (3); there were three ways):
// leads = the items it holds, the one it took on last first (lead), closed
// or not; helping = the items whose 担当 it helps (🤝, the team); held = the
// branches it held before (an item's 当時のセッション, newest first; a
// その他's as its parent's).
function treeSessionPlaces(sid, whose, data) {
  const d = data || treeData;
  const out = { lead: null, leads: [], helping: [], held: [] };
  if (!d || !d.nodes || !sid) return out;
  const byId = new Map(d.nodes.map((n) => [n.id, n]));
  for (const n of d.nodes) {
    if (n.links && n.links.session === sid && (n.session_owner || n.owner) === whose) out.leads.push(n);
    if ((n.helpers || []).some((h) => !h.gone && h.session === sid && h.owner === whose)) out.helping.push(n);
    for (const e of n.held || []) {
      if (e.session === sid && e.owner === whose) out.held.push({ n: n.rest ? byId.get(n.parent) || n : n, e });
    }
  }
  const ts = (n) => n.linked_ts || n.created_ts || 0;
  out.leads.sort((a, b) => ts(b) - ts(a) || (b.created_ts || 0) - (a.created_ts || 0));
  out.lead = out.leads[0] || null;
  out.held.sort((a, b) => (b.e.from || 0) - (a.e.from || 0));
  return out;
}
// The chat ⋯'s つながり (share.js tiesBox, 2026-12-05) has the session's
// branches: drawn again when the tree arrives.
function updateChatTreeBtn() {
  if (ui.chatTies) ui.chatTies();
}
// 🕘 The branches this session held (2026-12-04, the user): from the items' 当時のセッション, newest first; a tap
// goes there.
// sid, whose: the session's whose ✎ it is (the list's row's or the chat's; until 2026-12-06 the chat's
// open one alone, and the list's pen showed none)
function treeSessionHeldList(box, sid, whose) {
  if (treeData && !treeData.held_full) treeLoadHeld(false).then(() => { if (box.isConnected) treeSessionHeldList(box, sid, whose); });
  const p = sid && treeData ? treeSessionPlaces(sid, whose || treeData.user) : null;
  box.replaceChildren();
  if (!p || !p.held.length) return;
  const fmt = (ts) => ts ? new Date(ts * 1000).toLocaleString([], { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "…";
  for (const { n, e } of p.held) {
    const words = ` ${n.title} · ${fmt(e.from)}〜${e.to ? fmt(e.to) : t("tree.held_now")}`;
    const b = ui.jumpLink(ui.treeHref(n.id), (HELD_ROLE[e.role] || "·") + words, { className: "theld-jump" });   // a jump
    b.replaceChildren(TIco.labelNodes(HELD_ROLE[e.role] || "·"), words);   // the role's mark as an icon, not the title
    box.appendChild(b);
  }
}
function jumpToTreeNode(id) {
  const byId = new Map(((treeData && treeData.nodes) || []).map((n) => [n.id, n]));
  let n = byId.get(id), root = n;
  if (!n) return;
  // Open every fold on the way: its ancestors, their finished branches,
  // a finished handoff row, and 終了済み.
  for (let p = byId.get(n.parent), i = 0; p && i < 1000; p = byId.get(p.parent), i++) {
    treeClosed.delete(p.id); treeShowDone.add(p.id); root = p;
  }
  if (n.links && n.links.handoff) treeHandoffsShown.add(n.parent || "");
  if (root.state === "done") treeDoneShown = true;
  treeSaveOpen();
  try { localStorage.setItem("aiza-tree-mode", "tree"); } catch (e) {}
  treeFilter = "all"; treeFocus = id;
  // 仕事's tree (the deployment notes 段5): its folder opened, the node in sight.
  if (chatNow.id && !ui.drawer.visible()) ui.drawer.show();
  if (ui.trees.reveal) ui.trees.reveal(treePlaceOf(root));
  // reached by a jump (#tree=, the deployment notes): its entry keeps that address
  const at = location.hash.startsWith("#tree=") ? { url: location.href, st: history.state } : null;
  ui.tabs.show("work", "tree");
  if (at && location.href !== at.url) history.replaceState(at.st, "", at.url);
  treeRerender();
}
// The session a node is linked to, when this viewer can open it: their
// own, or one shared with them (a devbox session of a tree they may see
// is shared read-only, plan stage 14).
function treeSessionHref(n, me) {
  const sid = n.links && n.links.session;
  if (!sid) return null;
  const whose = n.session_owner || n.owner;
  if (whose === me) return n.session_gone ? null : `${window.aizaBase}/agents/#${encodeURIComponent(sid)}`;
  return lastSessions.some((s) => s.id === sid && s.owner === whose) ? `${window.aizaBase}/agents/#${encodeURIComponent(sid)}` : null;
}
// Plan stage 13: a shared node's title or status line in another language
// comes translated (n.tr); 「訳」 next to it shows the original instead.
const treeShowOrig = new Set();
// A branch's 説明 shown whole (2026-12-15, the user): folded to two lines until tapped.
const treeDescOpen = new Set();
// Who may write a branch's 説明 (the store decides; this only hides what it would refuse):
// the first time whoever may write the branch, then who wrote it last, or the tree's owner.
function treeCanDesc(n, c) {
  const me = c.me;
  let root = n;
  for (let i = 0; root && root.parent && c.byId.has(root.parent) && i < 1000; i++) root = c.byId.get(root.parent);
  if (root && root.owner === me) return true;
  if (n.desc && (n.desc.text || n.desc.more)) return n.desc.by === me;
  return n.owner === me || (n.members || []).includes(me);
}
// A 説明 is up to 10 000 characters (2026-12-15, 木だけ読めば; 600 before), as the store's DESC_MAX.
const TREE_DESC_MAX = 10000;
// The store says why it refused a 説明 in Japanese; the same words in the page's language.
function treeDescError(msg) {
  const m = String(msg || "");
  if (m.includes("メールアドレス")) return t("tree.desc_leak_mail");
  if (m.includes("鍵")) return t("tree.desc_leak_key");
  if (m.includes("名前に見える")) return t("tree.desc_leak_name");
  if (m.includes("字までです")) return t("tree.desc_too_long", { n: TREE_DESC_MAX });
  if (m.includes("書き直せる")) return t("tree.desc_not_yours");
  return m;
}
// A 説明's field: a textarea with the count of what is left.
function treeDescField(box, value) {
  const el = document.createElement("textarea");
  el.className = "tdesc-in";
  el.rows = 4; el.maxLength = TREE_DESC_MAX; el.value = value || "";
  el.placeholder = t("tree.desc_placeholder");
  el.setAttribute("aria-label", t("tree.desc"));
  const left = document.createElement("span");
  left.className = "tdesc-left";
  const count = () => { left.textContent = t("tree.desc_chars_left", { n: TREE_DESC_MAX - el.value.length }); };
  el.addEventListener("input", count);
  el.addEventListener("click", (e) => e.stopPropagation());
  count();
  box.append(el, left);
  return el;
}
function treeTitleEl(n, tag) {
  const el = document.createElement(tag);
  const text = treeTitleText(n);
  if (treeHomeMarked(n)) el.replaceChildren(TIco.ic(TIco.ICON.homeBranch, "🏠"), text.slice(2));
  else el.textContent = text;
  return el;
}
// The title with its 🏠 (a session's home, treeTitleText) as an icon, for Preact.
function treeTitleShown(n) {
  const text = treeTitleText(n);
  return treeHomeMarked(n) ? [TIco.icv(TIco.ICON.homeBranch, "🏠", "home"), text.slice(2)] : text;
}
function treeRestSession(n) {
  const sid = n.links && n.links.session;
  return sid ? lastSessions.find((s) => s.id === sid) || null : null;
}
// Where that session is now, so whether the leftover is finished can be
// told (the user).
function treeRestState(n) {
  const s = treeRestSession(n);
  if (!s) return { text: t("tree.session_gone"), finished: false };
  const where = s.archived ? t("tree.archived") : s.alive ? t("common.running") : t("common.stopped_2");
  const tk = s.task || {};
  const st = { you: t("common.turn"), done: t("common.done"), snooze: t("common.snoozed"), working: t("common.working") }[tk.state] || "";
  const text = [where, st && st + (tk.text ? `: ${tk.text}` : "")].filter(Boolean).join(" · ");
  return { text, finished: tk.state === "done" && !s.alive };
}
function treeTrBadge(n) {
  if (!(n.tr && (n.tr.title || n.tr.ball))) return null;
  const b = document.createElement("button");
  b.type = "button"; b.className = "ttr";
  b.textContent = treeShowOrig.has(n.id) ? t("tree.orig") : t("tree.translation_short");
  b.title = treeShowOrig.has(n.id) ? t("tree.show_translation") : t("tree.show_original");
  b.addEventListener("click", (e) => {
    e.preventDefault(); e.stopPropagation();
    treeShowOrig.has(n.id) ? treeShowOrig.delete(n.id) : treeShowOrig.add(n.id);
    renderTodo();
  });
  return b;
}
function ballText(n) {
  const b = n.ball || {};
  return n.tr && n.tr.ball && !treeShowOrig.has(n.id) ? n.tr.ball : b.text;
}
async function treeOp(body) {
  let ok = false;
  try {
    await api("/tree", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    ok = true;
  } catch (e) { ui.toast(e.message, { error: true }); }
  loadTree();
  return ok;
}
// 🤝 The sessions helping an item's 🧭 担当 (the deployment notes; the store
// hands them on the item its 担当 holds now). Gone ones are left out.
function treeHelpers(n) {
  return (n.helpers || []).filter((h) => !h.gone);
}
// ...those of this user's whose rows the list shows now (not archived, not
// hidden as stopped): a 🤝 協力 label never stands without its row
// (2026-11-28, the user).
function treeShownHelpers(n, me) {
  return treeHelpers(n).filter((h) => h.owner === me && (!ui.trees.sessionVisible || ui.trees.sessionVisible(h.session)));
}
const BALL = { person: "🙋", ai: "🤖", sleep: "💤", ext: "✉", done: "✓" };
// ▶ (A): a node no running session holds is taken by the new session itself
// (an issue's node starts the issue's session, in its worktree, so the
// GitHub sync keeps the link); a node already held gets a child instead.
// Either way the title offered is the node's own.
function treeHeldBy(n) {
  // A split-up node's own work is its その他 child.
  const rest = ((treeData && treeData.nodes) || []).find((x) => x.parent === n.id && x.rest);
  const sid = ((rest || n).links || {}).session;
  return sid ? lastSessions.find((s) => s.id === sid && s.alive && !s.archived) : null;
}
// ---- 論点 (the deployment notes, 2026-11-30) -----------------------------------
const ISSUE_STAGE = { raise: "issue.stage_raise", gather: "issue.stage_gather", options: "issue.stage_options", decided: "issue.stage_decided", review: "issue.stage_review" };
const ISSUE_CHECK = { ai: "issue.check_ai", corrected: "issue.check_corrected", withdrawn: "issue.check_withdrawn", human: "issue.check_human" };
const ISSUE_WHERE = { session: "issue.where_session", meeting: "issue.where_meeting", discord: "issue.where_discord", slack: "issue.where_slack" };
const ISSUE_REASON_KIND = { premise: "issue.reason_kind_premise", mistake: "issue.reason_kind_mistake", other: "issue.reason_kind_other" };
const ISSUE_OPS = { raise: "issue.op_raise", ask: "issue.op_ask", decline: "issue.op_decline", opinion: "issue.op_opinion", option: "issue.op_option",
  decide: "issue.op_decide", correct: "issue.op_correct", withdraw: "issue.op_withdraw", revise: "issue.op_revise", supersede: "issue.op_supersede",
  issue_update: "issue.op_issue_update", redact: "issue.op_redact" };
// The people whose opinion is still asked for on a node.
function issueWaiting(n) {
  return (n && n.asks || []).filter((a) => a.state === "waiting").map((a) => a.who);
}
async function issueOp(body) {
  try {
    const r = await api("/tree", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(Object.assign({ op: "issue" }, body)) });
    await loadTree();
    return r;
  } catch (e) { ui.toast(e.message, { error: true }); return null; }
}
// 論点の候補: this user's own AI's (a few a day). 論点にする makes the issue
// (under the session's item when it came from a session); いらない drops it.
// Those from root's or the host's chats come once their passkey window is open;
// until then only how many (issueCandShut: {n, tier}).
let issueCandidates = [], issueCandShut = null;
async function issueCandidatesRefresh() {
  const b = document.getElementById("issue-cand-btn");
  if (!b) return;
  try {
    const r = await api("/issue-candidates");
    issueCandidates = r.candidates || [];
    issueCandShut = r.locked || null;
  } catch (e) { issueCandidates = []; issueCandShut = null; }
  const many = issueCandidates.length + (issueCandShut ? issueCandShut.n : 0);
  b.hidden = !many;
  if (ui.peopleDot) ui.peopleDot.set("cand", issueCandidates.map((c) => c.id || c.title), false);
  TIco.setLabel(b, "⚖️ " + t("issue.candidates_n", { n: many }));
  if (!b._wired) { b._wired = true; b.addEventListener("click", openIssueCandidates); }
}
function openIssueCandidates() {
  const el = ui.pop.open("issue", "⚖️ " + t("issue.candidates_title"));
  el.querySelector(".close").addEventListener("click", () => ui.pop.close(el));
  const body = el.querySelector(".pop-body");
  const hint = document.createElement("p");
  hint.className = "pop-text";
  hint.textContent = t("issue.candidates_hint");
  body.appendChild(hint);
  if (issueCandShut) {
    const b = ui.pop.button("🔓 " + t("issue.candidates_locked", { n: issueCandShut.n }), "pop-choice");
    b.addEventListener("click", async () => {
      try { await ensureUnlocked(issueCandShut.tier); } catch (e) { ui.toast(e.message, { error: true }); return; }
      await issueCandidatesRefresh();
      ui.pop.close(el);
      openIssueCandidates();
    });
    body.appendChild(b);
  }
  for (const c of issueCandidates) {
    const row = document.createElement("div");
    row.className = "issue-cand";
    const h = document.createElement("div"); h.className = "issue-op"; h.textContent = c.title;
    const w = document.createElement("div"); w.className = "issue-src"; w.textContent = c.why;
    row.append(h, w);
    if (c.source && c.source.kind === "session") {
      const s = lastSessions.find((x) => x.id === c.source.ref && !x.owner);
      const a = document.createElement("div"); a.className = "issue-src"; a.replaceChildren(TIco.ic(TIco.ICON.reference, "💬"), " " + (s ? s.label : c.source.ref));
      row.appendChild(a);
    }
    const act = (label, action, cls) => {
      const b = ui.pop.button(label, cls);
      b.addEventListener("click", async () => {
        try {
          const r = await withUnlockRetry(() => api("/issue-candidates", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: c.id, action }) }));
          ui.pop.close(el);
          await loadTree();
          if (r && r.node) openIssue(r.node.id);
        } catch (e) { ui.toast(e.message, { error: true }); }
      });
      row.appendChild(b);
    };
    act(t("issue.candidate_adopt"), "adopt", "pop-ok");
    act(t("issue.candidate_dismiss"), "dismiss", "pop-choice");
    body.appendChild(row);
  }
}
// 論点の場: one dialog -- the explanation, the opinions (by person), the
// options, the decision and its record, the history. Every member writes;
// the decider decides, corrects, withdraws. Drawn again after each change.
let issueOpenEl = null;
async function openIssue(id) {
  const n = treeNodeById(id);
  if (!n || n.kind !== "issue") return;
  if (issueOpenEl) ui.pop.close(issueOpenEl);
  const el = issueOpenEl = ui.pop.open("issue", "⚖️ " + n.title);
  el.querySelector(".close").addEventListener("click", () => ui.pop.close(el));
  const body = el.querySelector(".pop-body");
  const me = treeData.user, iss = n.issue, asks = n.asks || [];
  const again = () => { ui.pop.close(el); openIssue(id); };
  const sec = (title) => { const h = document.createElement("h4"); h.className = "issue-sec"; h.textContent = title; body.appendChild(h); const b = document.createElement("div"); b.className = "issue-box"; body.appendChild(b); return b; };
  const line = (box, text, cls) => { const p = document.createElement("div"); if (cls) p.className = cls; p.textContent = text; box.appendChild(p); return p; };
  const area = (box, ph, v) => { const x = document.createElement("textarea"); x.rows = 3; x.placeholder = ph; x.value = v || ""; box.appendChild(x); return x; };
  const btn = (box, text, fn, cls) => { const b = ui.pop.button(text, cls || "pop-choice"); b.addEventListener("click", fn); box.appendChild(b); return b; };
  const fmt = (ts) => ts ? new Date(ts * 1000).toLocaleString([], { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "";
  const src = (list) => (list || []).map((x) => x.kind + ":" + x.ref).join(" ");
  // the head: stage, who decides, who is asked, who is told, due
  const head = sec(t("issue.sec_head"));
  line(head, `${t(ISSUE_STAGE[iss.stage] || "issue.stage_raise")} · ${t("issue.decider")}: ${iss.decider} · ${t("issue.advisors")}: ${(iss.advisors || []).join(", ") || "-"}`
    + ` · ${t("issue.informed")}: ${(iss.informed || []).join(", ") || "-"}` + (iss.due ? ` · ${t("issue.due", { d: new Date(iss.due * 1000).toLocaleDateString() })}` : ""));
  if (iss.superseded_by) btn(head, t("issue.superseded_open"), () => openIssue(iss.superseded_by));
  if (iss.supersedes) btn(head, t("issue.supersedes_open"), () => openIssue(iss.supersedes));
  if (iss.text) line(head, iss.text, "issue-text");
  // opinions, and who is still asked
  const op = sec(t("issue.sec_opinions"));
  for (const o of iss.opinions || []) {
    line(op, `${o.who}${o.drafted_by_ai ? " " + t("issue.from_draft") : ""}: ${o.text}`, "issue-op");
    if (o.sources && o.sources.length) line(op, src(o.sources), "issue-src");
  }
  const waiting = issueWaiting(n);
  if (asks.length) line(op, t("issue.waiting_n_of_m", { n: waiting.length, m: asks.length }) + (waiting.length ? ": " + waiting.join(", ") : ""), "issue-src");
  // this user's own AI's drafts: to them alone, out with one press
  let drafts = [], shut = null;
  try {
    const r = await api("/issue-drafts");
    drafts = (r.drafts || {})[id] || [];
    shut = (r.locked || {})[id] || null;
  } catch (e) { drafts = []; }
  if (shut) {
    // drafted from root's or the host's chats too: shown once their window is open
    btn(op, "🔓 " + t("meet.draft_locked"), async () => {
      try { await ensureUnlocked(shut.tier); } catch (e) { ui.toast(e.message, { error: true }); return; }
      again();
    });
  }
  for (const d of drafts) {
    const box = document.createElement("div");
    box.className = "issue-draft";
    op.appendChild(box);
    line(box, t("issue.your_draft"), "issue-src");
    const ta = area(box, "", d.text);
    line(box, src(d.sources), "issue-src");
    btn(box, t("issue.draft_publish"), async () => {
      try { await withUnlockRetry(() => api("/issue-drafts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ issue: id, draft: d.id, action: "publish", text: ta.value }) })); await loadTree(); again(); }
      catch (e) { ui.toast(e.message, { error: true }); }
    }, "pop-ok");
    btn(box, t("issue.draft_discard"), async () => {
      try { await withUnlockRetry(() => api("/issue-drafts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ issue: id, draft: d.id, action: "discard" }) })); again(); }
      catch (e) { ui.toast(e.message, { error: true }); }
    });
  }
  const mine = area(op, t("issue.opinion_placeholder"), ((iss.opinions || []).find((o) => o.who === me) || {}).text);
  btn(op, t("issue.opinion_send"), async () => { if (mine.value.trim() && await issueOp({ action: "opinion", id, text: mine.value.trim() })) again(); }, "pop-ok");
  if (waiting.includes(me)) btn(op, t("issue.decline"), async () => { if (await issueOp({ action: "decline", id })) again(); });
  const ask = treeInput(op, t("issue.ask_placeholder"), "");
  btn(op, t("issue.ask"), async () => {
    const who = ask.value.split(/[\s,、]+/).filter(Boolean);
    if (who.length && await issueOp({ action: "ask", id, who })) { ui.toast(t("issue.asked")); again(); }
  });
  // options
  const opt = sec(t("issue.sec_options"));
  for (const o of iss.options || []) {
    line(opt, `${o.title}` + (o.pros ? `  ＋ ${o.pros}` : "") + (o.cons ? `  − ${o.cons}` : ""), "issue-op");
    if (o.sources && o.sources.length) line(opt, src(o.sources), "issue-src");
  }
  const ot = treeInput(opt, t("issue.option_title"), ""), op_ = treeInput(opt, t("issue.option_pros"), ""), oc = treeInput(opt, t("issue.option_cons"), "");
  btn(opt, t("issue.option_add"), async () => { if (ot.value.trim() && await issueOp({ action: "option", id, title: ot.value.trim(), pros: op_.value, cons: oc.value })) again(); });
  // the decision and its record
  const dec = sec(t("issue.sec_decision"));
  const d = iss.decision;
  const isDecider = iss.decider === me;
  if (d) {
    line(dec, d.text, "issue-op");
    line(dec, `${t("issue.reason")}: ${d.reason || t("issue.no_reason")}` + (d.alternatives ? ` · ${t("issue.alternatives")}: ${d.alternatives}` : ""));
    line(dec, `${t(ISSUE_CHECK[d.check] || "issue.check_human")} · ${d.by} · ${fmt(d.ts)}` + (d.where ? ` · ${t(ISSUE_WHERE[d.where] || "issue.where_session")}` : ""), "issue-src");
    if (d.sources && d.sources.length) line(dec, src(d.sources), "issue-src");
    if (isDecider && d.check !== "withdrawn") {
      if (!d.reason) line(dec, t("issue.why_please"), "issue-ask-why");
      const dt = area(dec, t("issue.decision_text"), d.text), dr = area(dec, t("issue.reason"), d.reason), da = treeInput(dec, t("issue.alternatives"), d.alternatives || "");
      btn(dec, t("issue.correct"), async () => { if (await issueOp({ action: "correct", id, text: dt.value, reason: dr.value, alternatives: da.value })) again(); }, "pop-ok");
      if (d.check === "ai") btn(dec, t("issue.withdraw"), async () => { if (await ui.confirm(t("issue.withdraw_confirm")) && await issueOp({ action: "withdraw", id })) again(); }, "pop-danger");
    }
  }
  if ((!d || d.check === "withdrawn") && isDecider) {
    const dt = area(dec, t("issue.decision_text"), ""), dr = area(dec, t("issue.reason"), ""), da = treeInput(dec, t("issue.alternatives"), "");
    btn(dec, t("issue.decide"), async () => { if (dt.value.trim() && await issueOp({ action: "decide", id, text: dt.value.trim(), reason: dr.value, alternatives: da.value })) again(); }, "pop-ok");
  }
  if (d && d.check !== "withdrawn" && !iss.superseded_by) {
    const kind = document.createElement("select");
    for (const k of ["premise", "mistake", "other"]) { const o = document.createElement("option"); o.value = k; o.textContent = t(ISSUE_REASON_KIND[k]); kind.appendChild(o); }
    dec.appendChild(kind);
    btn(dec, t("issue.revise"), async () => { if (await issueOp({ action: "revise", id, reason_kind: kind.value })) again(); });
    btn(dec, t("issue.supersede"), async () => {
      const r = await issueOp({ action: "supersede", id, reason_kind: kind.value });
      if (r && r.node) openIssue(r.node.id);
    });
  }
  // history: who did what when (the store's rows for this node)
  const hist = sec(t("issue.sec_history"));
  try {
    const h = (await api("/tree", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ op: "history", id }) })).history || [];
    for (const e of h.slice(-30).reverse()) line(hist, `${fmt(e.ts)} ${e.user} ${ISSUE_OPS[e.op] ? t(ISSUE_OPS[e.op]) : e.op}${String(e.via || "").startsWith("session:") ? " (AI)" : ""}`, "issue-src");
  } catch (e) { line(hist, e.message, "issue-src"); }
}
// 🕘 当時のセッション (2026-11-29, the user via the aiza 担当): the sessions that held a
// branch -- its その他's too -- newest first, also after they moved on or
// were archived (the store's held).
// The list brings only the sessions holding a branch now (and the last of a 要判断's) with their count
// (n.held_n): the rest is read when a panel that lists the past opens (2026-12-16, 木のデータを軽く).
let treeHeldLoading = null;
let treeHeld = null;   // {v, held: {node id: entries}}: what /tree/held sent last
function treeLoadHeld(redraw) {
  if (!treeData || !Array.isArray(treeData.nodes) || treeData.held_full) return Promise.resolve();
  if (treeHeldLoading) return treeHeldLoading;
  const d = treeData;
  const have = treeHeld && treeHeld.v;
  return (treeHeldLoading = api("/tree/held" + (have ? "?have=" + encodeURIComponent(have) : "")).then((r) => {
    if (r && r.base) {
      const m = Object.assign({}, treeHeld.held, r.changed);
      for (const id of r.gone) delete m[id];
      treeHeld = { v: r.v, held: m };
    } else treeHeld = { v: r && r.v, held: (r && r.held) || {} };
    const m = treeHeld.held;
    for (const n of d.nodes) if (m[n.id]) n.held = m[n.id];
    d.held_full = true;
    if (redraw && d === treeData) updateChatTreeBtn();
  }).catch(() => {}).finally(() => { treeHeldLoading = null; }));
}
const treeHeldCount = (n) => {
  const rest = ((treeData && treeData.nodes) || []).find((x) => x.parent === n.id && x.rest);
  const c = (x) => (x ? (x.held_n != null ? x.held_n : (x.held || []).length) : 0);
  return c(n) + c(rest);
};
function treeHeldList(n) {
  const rest = ((treeData && treeData.nodes) || []).find((x) => x.parent === n.id && x.rest);
  const es = (n.held || []).concat((rest && rest.held) || []);
  return es.slice().sort((a, b) => (b.from || 0) - (a.from || 0));
}
// The one a 要判断 row names when no session of the viewer's holds it now.
function treeHeldLast(n, me) {
  const held = treeHeldList(n).filter((e) => e.role !== "helper");
  const e = held[0];
  if (!e || e.owner !== me) return null;
  const sid = n.links && n.links.session;
  return e.to == null && sid === e.session && !e.archived && !e.gone ? null : e;
}
const HELD_ROLE = { lead: "🧭", handoff: "✉", helper: "🐝", review: "🔍" };
function treeHeldName(e, me) {
  return e.owner === me ? (e.label || e.session) : t("tree.someones_session", { who: e.owner });
}
// 直しを頼む: the text goes to that session as a request on this branch; it
// holds the branch again (🤖). Archived: restored without asking (D3, as a
// send anywhere); working on another item: sent when the user says so (that
// one is left ⏸).
async function treeHeldFix(n, e, text) {
  const body = { op: "fix", id: n.id, session: e.session, text };
  for (let i = 0; i < 3; i++) {
    let r;
    try {
      r = await api("/tree", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    } catch (err) { ui.toast(err.message, { error: true }); return false; }
    if (r.need === "archived") {
      body.unarchive = true;
      continue;
    }
    if (r.need === "busy") {
      if (!(await ui.confirm(t("tree.held_fix_busy_confirm", { s: r.label, items: (r.items || []).join("・") })))) return false;
      body.force = true;
      continue;
    }
    ui.toast(r.resumed ? t("tree.held_fix_sent_resumed") : t("tree.held_fix_sent"));
    loadTree();
    if (typeof refreshSessions === "function") refreshSessions();
    return true;
  }
  return false;
}
function treeHeldPanel(n, held, me, box, close) {
  const fmt = (ts) => ts ? new Date(ts * 1000).toLocaleString([], { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "?";
  for (const e of held) {
    const row = document.createElement("div");
    row.className = "theld";
    const flags = [e.gone && t("tree.held_gone"), e.archived && t("tree.held_archived"), e.stopped && t("tree.held_stopped")].filter(Boolean);
    const b = e.ball || {};
    // the role's and the ball's marks as icons; the names and the status line as they are
    treeNote(row, "").replaceChildren(TIco.labelNodes(HELD_ROLE[e.role] || ""),
      ` ${treeHeldName(e, me)}${flags.length ? " (" + flags.join("・") + ")" : ""}` + ` · ${fmt(e.from)}〜${e.to == null ? t("tree.held_now") : fmt(e.to)}`,
      ...(b.kind ? [" · ", TIco.labelNodes(BALL[b.kind] || ""), ` ${b.text || ""}`] : []));
    // この文を消す (the deployment notes): the status line shown, wherever the tree kept it
    if (b.text && b.text !== "(利用者の依頼で削除)" && (e.owner === me || n.owner === me)) {
      treeAct(row, t("tree.redact_text"), async () => {
        if (!(await ui.confirm(t("tree.redact_text_confirm"), { danger: true }))) return;
        const holder = (n.held || []).includes(e) ? n : ((treeData && treeData.nodes) || []).find((x) => x.parent === n.id && x.rest) || n;
        try {
          await api("/tree", { method: "POST", headers: { "Content-Type": "application/json" },
                               body: JSON.stringify({ op: "redact", id: holder.id, text: b.text }) });
          close();
          loadTree();
        } catch (err) { ui.toast(err.message, { error: true }); }
      });
    }
    if (e.owner === me && !e.gone) {
      row.appendChild(ui.jumpLink(ui.sessionHref({ id: e.session }), t("common.open"), { before: close }));   // a jump (the deployment notes)
      const field = treeInput(row, t("tree.held_fix_placeholder"), "");
      treeAct(row, t("tree.held_fix"), async () => {
        const v = field.value.trim();
        if (!v) { field.focus(); return; }
        if (await treeHeldFix(n, e, v)) close();
      }, field);
    }
    box.appendChild(row);
  }
}
// The pieces the ⋯ items that open under themselves are made of.
function treeSelect(box, label, options) {
  const el = document.createElement("select");
  el.setAttribute("aria-label", label);
  for (const [value, text] of options) {
    const o = document.createElement("option");
    o.value = value; o.textContent = text; el.appendChild(o);
  }
  box.appendChild(el);
  return el;
}
function treeInput(box, label, value) {
  const el = document.createElement("input");
  el.type = "text"; el.value = value || "";
  if (label) { el.placeholder = label; el.setAttribute("aria-label", label); }
  el.autocomplete = "off";
  box.appendChild(el);
  return el;
}
function treeNote(box, text) {
  const el = document.createElement("span");
  el.textContent = text;
  box.appendChild(el);
  return el;
}
// The panel's button; Enter in `field` presses it too.
function treeAct(box, label, fn, field) {
  const b = document.createElement("button");
  b.textContent = label;
  b.addEventListener("click", (e) => { e.stopPropagation(); fn(); });
  box.appendChild(b);
  if (field) field.addEventListener("keydown", (e) => { if (e.key === "Enter" && !ui.imeEnter(e)) { e.preventDefault(); fn(); } });
  return b;
}
// The session folders a session can go in (not archived, not built-in), by path.
function treeFolderChoices() {
  const by = new Map(folderDoc.folders.map((f) => [f.id, f]));
  const hidden = (f) => { for (let x = f, i = 0; x && i < 1000; x = by.get(x.parent), i++) if (x.archived) return true; return false; };
  const pathOf = (f) => { const out = []; for (let x = f, i = 0; x && i < 1000; x = by.get(x.parent), i++) out.unshift(x.name); return out.join(" / "); };
  return folderDoc.folders.filter((f) => !hidden(f) && !(window.aizaExt && window.aizaExt.folder(f.id)))
    .map((f) => ({ f, p: pathOf(f) })).sort((a, b) => a.p.localeCompare(b.p));
}
// 📁 on a root: which session folder its ▶ sessions start in -- one there
// is, a new one (often a subfolder of a top-level one), or none (guess).
// The list names a folder by its id only (2026-12-16); its path is read from the page's own folder list.
function treeFolderPathOf(id) {
  const by = new Map(folderDoc.folders.map((f) => [f.id, f]));
  const out = [];
  for (let x = by.get(id), i = 0; x && i < 1000; x = by.get(x.parent), i++) out.unshift(x.name);
  return out.join(" / ");
}
function treeFolderPanel(n, box, close) {
  const by = new Map(folderDoc.folders.map((f) => [f.id, f]));
  const list = treeFolderChoices();
  const cur = n.folder ? (n.folder.path != null ? n.folder.path : treeFolderPathOf(n.folder.id)) + (n.folder.how === "guess" ? t("tree.guessed") : "") : t("common.none");
  treeNote(box, t("tree.now_c", { c: cur }));
  const pick = treeSelect(box, t("common.folder"), [["", t("tree.none_back_guessing")]]
    .concat(list.map((x) => [x.f.id, x.p])).concat([["+new", "＋ " + t("common.make_new_folder")]]));
  if (n.folder && n.folder.how !== "guess" && by.has(n.folder.id)) pick.value = n.folder.id;
  const par = treeSelect(box, t("tree.which_folder_make_under"), [["", t("tree.make_at_top")]]
    .concat(list.map((x) => [x.f.id, t("tree.make_under_p", { p: x.p })])));
  const name = treeInput(box, t("common.folder_name"), n.title);
  const sync = () => { par.hidden = name.hidden = pick.value !== "+new"; };
  pick.addEventListener("change", sync);
  sync();
  treeAct(box, t("common.set"), async () => {
    let ops;
    if (pick.value === "+new") {
      const nm = name.value.trim();
      if (!nm) return;
      const f = { id: newFolderId(), name: nm.slice(0, 100), parent: par.value || null, archived: false, last_stopped: [] };
      ops = [{ op: "put", folder: f }, { op: "tree_root", node: n.id, folder: f.id }];
    } else ops = [{ op: "tree_root", node: n.id, folder: pick.value }];
    close();
    await saveFolders(ops);
    loadTree();
  }, name);
}
// What a tree item gives the start screen (the deployment notes 段3, 2026-11-25):
// its title, its tree's session folder (and so the 作業フォルダ), and, on
// 開始, the first message and the link. A node no running session holds is
// taken by the new session itself (an issue's node starts the issue's
// session, in its worktree, so the GitHub sync keeps the link); a node
// already held gets a child named after the session instead.
function treeStartCtx(n) {
  const own = !treeHeldBy(n);
  // The session folder this tree's sessions go in (chosen on its root's ⋯,
  // else guessed from where its sessions are).
  const fo = n.folder && folderDoc.folders.some((f) => f.id === n.folder.id) ? n.folder : null;
  const parentOf = (x) => x && x.parent ? ((treeData && treeData.nodes) || []).find((y) => y.id === x.parent) : null;
  const up = parentOf(n);
  const path = (up ? up.title + " / " : "") + n.title;
  let label = n.title;
  return {
    node: n.id,
    title: n.title,
    folder: fo ? fo.id : null,
    note: own ? t("tree.start_links_item", { path }) : t("tree.start_under_item", { path }),
    prepare(body) {
      label = (String(body.label || "").trim() || n.title).slice(0, 80);
      body.label = label;
      // The first message names where the job sits (the node's parent too, so
      // a node whose title is no job, 「その他」, still says whose rest it is),
      // and carries no task: the AI waits for the user (2026-11-18). One short line
      // (2026-11-25, the user).
      body.initial_message = t("tree.first_message", { path: own ? path : `${path} / ${label}` });
      // The issue's own session (its worktree): Claude in the devbox only.
      const issue = own && (body.preset === "claude-tui" || body.preset === "claude-chat") ? (n.links || {}).issue : null;
      if (issue) { body.issue = issue; body.preset = "claude-tui"; }
    },
    async after(meta) {
      try {
        const req = own
          ? { op: "update", id: n.id, links: Object.assign({}, n.links || {}, { session: meta.id }) }
          : { op: "add", parent: n.id, title: label, visibility: n.visibility, links: { session: meta.id } };
        await api("/tree", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(req) });
      } catch (e) { ui.toast(e.message, { error: true }); }
    },
  };
}
// 🤛 Someone's item taken on in a new session of one's own (plan stage 14):
// the start screen too, the session made by the tree's take (POST /tree
// {op: "take"}, which links it and tells it what it takes on).
function treeTakeCtx(n) {
  return {
    title: n.title,
    note: t("tree.take_note", { title: n.title, who: n.session_owner || n.owner }),
    async create(body) {
      const r = await api("/tree", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ op: "take", id: n.id, preset: body.preset, label: body.label, cwd: body.cwd,
                               skip_permissions: body.skip_permissions, home_mode: body.home_mode, screen: body.screen,
                               folder: body.folder }) });
      const all = await refreshSessions().catch(() => lastSessions);
      return (all || lastSessions).find((x) => x.id === r.session) || { id: r.session };
    },
  };
}
// 🔗 (B): one of this user's sessions goes under this node -- its own node
// moves there, or a child named after it is made.
// 🧭 Every open item a session of the viewer's holds lets it go, and it
// helps no one: it is back in its folder (a drag out of the tree, or before
// it helps someone, 2026-11-27, the user).
async function treeRelease(sid) {
  const me = treeData && treeData.user;
  const c = treeContext(treeData);
  for (const n of (treeData.nodes || [])) {
    if (!(n.links && n.links.session === sid) || (n.session_owner || n.owner) !== me || c.isDone(n)) continue;
    const links = Object.assign({}, n.links);
    delete links.session;
    try {
      await api("/tree", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ op: "update", id: n.id, links, ball: null }) });
    } catch (e) { ui.toast(e.message, { error: true }); return false; }
  }
  if ((treeData.nodes || []).some((n) => treeHelpers(n).some((h) => h.session === sid && h.owner === me))) {
    try {
      await api("/tree", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ op: "unhelp", session: sid }) });
    } catch (e) { ui.toast(e.message, { error: true }); return false; }
  }
  return true;
}
// 🤝 Before sessions sids become helpers of the 担当 leadSid (the drag, ＋接続, まとめて 協力にする): one
// that holds items of its own lets them go first, when the user says so (one question for all of them).
// null: nothing is to be done (no, or it cannot be; nothing changed). Else {asked, released(sid),
// restore(sid)}: restore gives what that one let go back, for a registration that failed and for 元に戻す.
// still: asked again after the question (the drag's 担当 may have changed meanwhile).
async function treeFreeToHelp(sids, leadSid, { still } = {}) {
  const saved = new Map();
  const nameOf = (sid) => (lastSessions.find((x) => x.id === sid && !x.owner) || {}).label || sid;
  const restore = async (sid) => {
    const was = saved.get(sid);
    if (!was) return true;
    const post = (body) => api("/tree", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    let ok = true;
    try {
      // the oldest link first: the one it took on last stays its current one
      for (const n of was.nodes) await post({ op: "update", id: n.id, links: n.links, ball: n.ball });
      if (was.helped) await post({ op: "help", lead: was.helped, session: sid, keep_branch: true });
    } catch (e) {
      ok = false;
      ui.toast(t("tree.lead_not_restored", { s: nameOf(sid), items: was.nodes.map((n) => n.title).join("・") }), { error: true });
    }
    await loadTree();
    return ok;
  };
  const free = { asked: false, released: (sid) => saved.has(sid), restore };
  await loadTree();
  const me = treeData.user;
  if (!me) return free;
  const teams = () => [...(treeData.teams || []), ...(treeData.nodes || []).filter((n) => n.links && n.links.session)
    .map((n) => ({ lead: { owner: n.session_owner || n.owner, session: n.links.session }, helpers: treeHelpers(n) }))];
  const leadOf = (sid) => {
    const team = teams().find((x) => (x.helpers || []).some((h) => h.session === sid && h.owner === me));
    return team && team.lead.owner === me ? team.lead.session : null;
  };
  const openOf = (sid) => {
    const c = treeContext(treeData);
    return (treeData.nodes || []).filter((x) => x.links && x.links.session === sid && (x.session_owner || x.owner) === me && !c.isDone(x));
  };
  const holding = () => sids.filter((sid) => leadOf(sid) !== leadSid).map((sid) => ({ sid, nodes: openOf(sid) })).filter((x) => x.nodes.length);
  // the store's "a helper has no helpers", said before anything is let go of
  const leadIsHelper = () => !openOf(leadSid).length && teams().some((x) => (x.helpers || []).some((h) => h.session === leadSid && h.owner === me));
  let holds = holding();
  if (!holds.length) return free;
  const refuse = () => { ui.toast(t("tree.helper_no_helpers"), { error: true }); return null; };
  if (leadIsHelper()) return refuse();
  const titles = (x) => x.nodes.map((n) => n.title).join("・");
  const words = [holds.length === 1 ? t("tree.lead_lets_go_to_help", { s: nameOf(holds[0].sid), items: titles(holds[0]) })
    : t("tree.leads_let_go_to_help", { list: holds.map((x) => t("tree.lead_of_items", { s: nameOf(x.sid), items: titles(x) })).join("、") })];
  // its own helpers are not let go with its items (the store keeps a team by its 担当)
  for (const { sid } of holds) {
    const mine = new Set(teams().filter((x) => x.lead.owner === me && x.lead.session === sid)
      .flatMap((x) => (x.helpers || []).filter((h) => !h.gone).map((h) => `${h.owner}/${h.session}`)));
    if (mine.size) words.push(t("tree.lead_helpers_stay", { s: nameOf(sid), n: mine.size }));
  }
  if (!(await ui.confirm(words.join(" ")))) return null;
  if (still) { if (!(await still())) return null; }
  else await loadTree();
  if (leadIsHelper()) return refuse();
  holds = holding();
  for (const { sid, nodes } of holds) {
    saved.set(sid, { helped: leadOf(sid), nodes: [...nodes].sort((a, b) => (a.linked_ts || 0) - (b.linked_ts || 0))
      .map((n) => ({ id: n.id, title: n.title, links: Object.assign({}, n.links), ball: n.ball || null })) });
    if (!(await treeRelease(sid))) {
      for (const id of saved.keys()) await restore(id);
      return null;
    }
  }
  free.asked = true;
  return free;
}
// 🤝 Session s helps the 担当 of item n (dropped onto the item or onto the
// 担当's own row, 2026-11-27, the user).
// One that is a 担当 itself lets its items go first, when the user says so.
async function treeHelpLead(n, s) {
  const me = treeData.user;
  if ((n.session_owner || n.owner) !== me) { ui.toast(t("tree.helping_others_lead_not_yet")); return; }
  // an unnamed 💬 聞く one, the helper or the 担当: named first, or nothing is registered
  s = await ui.namedFirst(s);
  if (!s) return;
  let leadId = n.links.session;
  const lead = ui.names.raw(leadId);
  if (lead && lead.preset === "ask") {
    const named = await ui.namedFirst(lead);
    if (!named) return;
    leadId = named.id;
  }
  // the 担当 as it is now (naming may give another id): asked again before anything is let go of
  const stillLead = async () => {
    await loadTree();
    const cur = treeNodeById(n.id);
    if (cur && cur.links && cur.links.session === leadId) return true;
    ui.toast(t("tree.lead_changed"), { error: true });
    return false;
  };
  if (leadId !== n.links.session) {
    if (!(await stillLead())) return;
    n = treeNodeById(n.id);
  }
  if (n.links.session === s.id || treeHelpers(n).some((h) => h.session === s.id && h.owner === me)) return;
  const free = await treeFreeToHelp([s.id], leadId, { still: stillLead });
  if (!free) return;
  if (!free.asked && !(await ui.confirm(t("tree.help_lead_confirm", { s: s.label, lead: n.session_label || n.title })))) return;
  try {
    await api("/tree", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ op: "help", id: n.id, session: s.id }) });
  } catch (e) {
    const back = free.released(s.id) && await free.restore(s.id);
    ui.toast(back ? `${e.message} ${t("tree.lead_restored")}` : e.message, { error: true });
  }
  if (typeof refreshSessions === "function") refreshSessions();
}
// What a session let go on a tree's item (or on a 担当's row, lead=true)
// would do, for the drag to show before the drop (2026-11-27, the user).
// {ok, label}; the same rules as treeLinkSession / treeHelpLead.
function treeDropVerdict(n, s, lead) {
  const no = (k) => ({ ok: false, label: "✕ " + t(k) });
  if (!n || !s || !treeData) return no("tree.drop_no_here");
  const me = treeData.user, c = treeContext(treeData);
  const writable = n.owner === me || (n.members || []).includes(me);
  if (c.isDone(n)) return no("tree.drop_no_done");
  if (!writable) return no("tree.drop_no_write");
  if (lead) {
    if (!(n.links && n.links.session)) return no("tree.drop_no_here");
    if ((n.session_owner || n.owner) !== me) return no("tree.drop_no_others_lead");
    if (n.links.session === s.id || treeHelpers(n).some((h) => h.session === s.id && h.owner === me)) return no("tree.drop_no_already");
    return { ok: true, label: "🐝 " + t("tree.helper") };
  }
  let own = (treeData.nodes || []).filter((x) => x.owner === me && x.links && x.links.session === s.id
      && x.state !== "done" && !(x.ball && x.ball.kind === "done"))
    .sort((a, b) => a.created_ts - b.created_ts)[0];
  if (own && own.rest) own = (treeData.nodes || []).find((x) => x.id === own.parent);
  const leadSid = n.links && n.links.session;
  if (!own && leadSid && leadSid !== s.id && !n.rest) {
    if ((n.session_owner || n.owner) !== me) return no("tree.drop_no_others_lead");
    if (treeHelpers(n).some((h) => h.session === s.id && h.owner === me)) return no("tree.drop_no_already");
    return { ok: true, label: "🐝 " + t("tree.helper") };
  }
  if (own) {
    if (own.id === n.id) return no("tree.drop_no_already");
    for (let x = n, i = 0; x && i < 1000; x = x.parent && c.byId.get(x.parent), i++) if (x.id === own.id) return no("tree.drop_no_under_itself");
    return { ok: true, label: "↳ " + t("tree.drop_move_here") };
  }
  return { ok: true, label: "🧭 " + t("tree.lead") };
}
async function treeLinkSession(n, s) {
  s = await ui.namedFirst(s);   // an unnamed 💬 聞く one: named first
  if (!s) return;
  // Only an item the session still has open (2026-11-27: the oldest one,
  // long done, was moved under the drop target, which then counted as
  // done and vanished).
  let own = (treeData.nodes || []).filter((x) => x.owner === treeData.user && x.links && x.links.session === s.id
      && x.state !== "done" && !(x.ball && x.ball.kind === "done"))
    .sort((a, b) => a.created_ts - b.created_ts)[0];
  if (own && own.rest) own = (treeData.nodes || []).find((x) => x.id === own.parent);
  // 🤝 Onto an item with a 担当: a session holding no item of its own helps
  // that 担当 (the deployment notes; linked to it by talkto). One that holds an
  // item is a 担当 itself: its item moves under this one, as before.
  const lead = n.links && n.links.session;
  if (!own && lead && lead !== s.id && !n.rest && (n.owner === treeData.user || (n.members || []).includes(treeData.user))) {
    await treeHelpLead(n, s);
    return;
  }
  if (own) {
    if (own.id === n.id) return;
    await treeOp({ op: "update", id: own.id, parent: n.id });
  } else if (!(n.links && n.links.session) && !n.rest && !(treeData.nodes || []).some((x) => x.parent === n.id && x.rest)
      && (n.owner === treeData.user || (n.members || []).includes(treeData.user))) {
    // 🤖 AI のセッションを作る → 既存 on a node no session works on: that session works on it.
    // Asked first, as everything but a plain move (2026-11-27, the user).
    if (!(await ui.confirm(t("tree.make_lead_confirm", { s: s.label, item: n.title })))) return;
    await treeOp({ op: "update", id: n.id, links: Object.assign({}, n.links || {}, { session: s.id }) });
  } else {
    if (!(await ui.confirm(t("tree.make_child_lead_confirm", { s: s.label, item: n.title })))) return;
    await treeOp({ op: "add", parent: n.id, title: s.label, visibility: n.visibility, links: { session: s.id } });
  }
}
// 🧑‍🤝‍🧑 Who sees a tree and who changes it, in one panel (2026-11-23, the
// user). Seeing: the owner and the writers, or the whole lab.
// Writers (who also see it): picked from the lab's users (the list comes
// with the tree); the box narrows the list and Enter adds the one it names.
// A tree's sharing, in the session's 共有の欄 (share.js drawShareSection, 2026-12-06, the user):
// everyone (AI座 の全員) sees it; a person named may also edit it (members) -- the two this tree has.
function treeSharePanel(n, box) {
  const users = (treeData && treeData.lab_users) || [];
  const me = treeData.user;
  const draw = (x) => {
    box.querySelectorAll(":scope > .share-sec").forEach((e) => e.remove());
    const op = async (body) => { await treeOp(Object.assign({ op: "update", id: x.id }, body)); draw(treeNodeById(x.id) || x); };
    ui.shareSection(box, {
      entries: [...(x.visibility === "lab" ? [{ u: "*", m: "read" }] : []), ...[...(x.members || [])].sort().map((u) => ({ u, m: "write" }))],
      note: t("share.tree_note"), tip: t("share.tree_tip"),
      words: { write: t("share.can_edit") },
      readOk: (everyone) => everyone, writeOk: (everyone) => !everyone,
      people: users.filter((u) => u.user !== x.owner && u.user !== me),
      add: (username, mode) => (username === "*" ? op({ visibility: "lab" })
        : op({ members: [...new Set([...(x.members || []), username])].sort() })),
      remove: (username) => (username === "*" ? op({ visibility: "self" })
        : op({ members: (x.members || []).filter((u) => u !== username) })),
    });
  };
  draw(n);
}
// ↕ Arranging the tree (2026-11-23, the user). Each of one's own rows has ⠿;
// dragged (mouse, finger or pen), it carries its branches along:
//  - onto the top or bottom part of a row: just before / after it, among
//    its siblings (after an open row with its children showing: its
//    first child);
//  - onto the middle of a row that can take it: its last child.
// Siblings sort by `order` (a number between its neighbours'), else by
// when made; その他 stays last.
function treeKey(n) { return n.order != null ? n.order : n.created_ts; }
let treeDrag = null;
function wireTreeDrag(grip) {
  grip.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || treeDrag || !treeArrange) return;
    e.preventDefault();
    const row = grip.parentNode, out = row.closest(".tree");
    const nodes = (treeData && treeData.nodes) || [];
    const byId = new Map(nodes.map((x) => [x.id, x]));
    const id = row.dataset.id;
    const below = (x) => { for (let p = x, i = 0; p && i < 1000; p = byId.get(p.parent), i++) if (p.id === id) return true; return false; };
    // The shared and archive sections keep each of their trees in its own box,
    // as before they moved between the ordinary rows.
    const list = row.closest("#shared-archive-group") ? null : row.closest("#sessions");
    const rows = Array.from((list || out).querySelectorAll(list ? ":scope > .wtree .tnode[data-id]" : ".tnode[data-id]"));
    const carried = rows.filter((r) => r !== row && below(byId.get(r.dataset.id)));
    for (const r of carried) r.style.display = "none";
    const scroller = (() => { for (let el = out.parentElement; el; el = el.parentElement) { const o = getComputedStyle(el).overflowY; if ((o === "auto" || o === "scroll") && el.scrollHeight > el.clientHeight) return el; } return document.scrollingElement; })();
    // A root can also go onto a folder row of 仕事's tree (the deployment notes 段4,
    // 2026-11-26, the user): its folder.
    const node0 = byId.get(id);
    const folderRows = node0 && !(node0.parent && byId.has(node0.parent))
      ? Array.from(document.querySelectorAll("#sessions > .session-row[data-folder-id], #archived-list .session-row[data-folder-id]")) : [];
    treeDrag = { pointerId: e.pointerId, row, id, byId, below, rows: rows.filter((r) => r !== row && !carried.includes(r)), carried, folderRows,
                 startY: e.clientY + scroller.scrollTop, lastY: e.clientY, scroller, drop: null, moved: false,
                 edge: dragEdgeScroll(scroller, () => { if (treeDrag) treeDragMoved(); }) };
    row.classList.add("dragging");
    grip.setPointerCapture(e.pointerId);
  });
  grip.addEventListener("pointermove", (e) => {
    const st = treeDrag;
    if (!st || st.pointerId !== e.pointerId) return;
    st.lastY = e.clientY;
    treeDragMoved();
    st.edge.move(e.clientY);      // near the edges, scroll (page.js's dragEdgeScroll)
  });
  const stop = (e) => { if (treeDrag && treeDrag.pointerId === e.pointerId) endTreeDrag(); };
  grip.addEventListener("pointerup", stop);
  grip.addEventListener("pointercancel", stop);
  grip.addEventListener("lostpointercapture", stop);
  grip.addEventListener("click", (e) => e.stopPropagation());
  // ↑/↓ on a focused ⠿: one place among its siblings, as the meeting's order
  // does (2026-12-05, aiza-model#ui-ops U5: the same keys wherever ↕ arranges).
  grip.tabIndex = 0;
  grip.addEventListener("keydown", (e) => {
    const d = e.key === "ArrowUp" ? -1 : e.key === "ArrowDown" ? 1 : 0;
    if (!d || !treeArrange || treeDrag) return;
    e.preventDefault();
    e.stopPropagation();
    treeKeyMove(grip.parentNode.dataset.id, d);
  });
}
async function treeKeyMove(id, d) {
  const nodes = (treeData && treeData.nodes) || [];
  const byId = new Map(nodes.map((x) => [x.id, x]));
  const n = byId.get(id), me = treeData.user;
  if (!n || !(n.owner === me || (n.members || []).includes(me))) return;
  const p = n.parent && byId.has(n.parent) ? n.parent : null;
  const k = nodes.filter((x) => (x.parent && byId.has(x.parent) ? x.parent : null) === p && !x.rest).sort((a, b) => treeKey(a) - treeKey(b));
  const i = k.findIndex((x) => x.id === id), j = i + d;
  if (i < 0 || j < 0 || j >= k.length) return;
  const rest = k.filter((x) => x.id !== id);
  // its new neighbours: before rest[j-1]..rest[j] once it is out of the row
  const prev = rest[j - 1], next = rest[j];
  const order = prev && next ? (treeKey(prev) + treeKey(next)) / 2 : prev ? treeKey(prev) + 1 : treeKey(next) - 1;
  await treeOp({ op: "update", id, order });
  setTimeout(() => { const g = document.querySelector(`.tnode[data-id="${CSS.escape(id)}"] .tgrip`); if (g) g.focus(); }, 50);
}
function treeCanTake(x, st) {
  const me = treeData.user;
  return !x.rest && !st.below(x) && (x.owner === me || (x.members || []).includes(me));
}
function treeDragMoved() {
  const st = treeDrag;
  const dy = st.lastY + st.scroller.scrollTop - st.startY;
  if (Math.abs(dy) > 4) st.moved = true;
  st.row.style.transform = `translateY(${dy}px)`;
  let drop = null;
  for (const r of st.rows) {
    const b = r.getBoundingClientRect();
    if (!b.height || st.lastY < b.top || st.lastY >= b.bottom) continue;
    const x = st.byId.get(r.dataset.id), f = (st.lastY - b.top) / b.height;
    drop = f > 0.3 && f < 0.7 && treeCanTake(x, st) ? { row: r, how: "into" } : { row: r, how: f < 0.5 ? "before" : "after" };
    break;
  }
  if (!drop) {
    for (const r of st.folderRows) {
      const b = r.getBoundingClientRect();
      if (b.height && st.lastY >= b.top && st.lastY < b.bottom && !window.aizaExt.folder(r.dataset.folderId)) { drop = { row: r, how: "into", folder: r.dataset.folderId }; break; }
    }
  }
  for (const r of st.rows.concat(st.folderRows)) r.classList.remove("drop-before", "drop-after", "drop-into");
  if (drop) drop.row.classList.add("drop-" + drop.how);
  st.drop = drop;
}
async function endTreeDrag() {
  const st = treeDrag;
  treeDrag = null;
  if (st.edge) st.edge.stop();
  st.row.style.transform = "";
  st.row.classList.remove("dragging");
  for (const r of st.carried) r.style.display = "";
  for (const r of st.rows.concat(st.folderRows)) r.classList.remove("drop-before", "drop-after", "drop-into");
  if (!st.moved || !st.drop) return;
  if (st.drop.folder) {   // a root onto a folder: that folder is where it goes
    saveFolders([{ op: "tree_root", node: st.id, folder: st.drop.folder }]).then(() => loadTree());
    return;
  }
  const me0 = treeData.user, n0 = st.byId.get(st.id);
  if (!(n0.owner === me0 || (n0.members || []).includes(me0))) return;   // someone else's tree: only its folder
  const n = st.byId.get(st.id);
  const target = st.byId.get(st.drop.row.dataset.id);
  const kidsOf = (p) => ((treeData && treeData.nodes) || [])
    .filter((x) => (x.parent && st.byId.has(x.parent) ? x.parent : null) === p && x.id !== st.id && !x.rest)
    .sort((a, b) => treeKey(a) - treeKey(b));
  let parent, prev, next;
  const open = st.drop.how === "after" && st.rows.some((r) => r.dataset.id !== st.id && st.byId.get(r.dataset.id).parent === target.id && r.style.display !== "none");
  if (st.drop.how === "into") {
    parent = target.id; const k = kidsOf(parent); prev = k[k.length - 1]; next = null;
  } else if (open) {
    if (target.id !== n.parent && !treeCanTake(target, st)) return;
    parent = target.id; const k = kidsOf(parent); prev = null; next = k[0];
  } else {
    parent = target.parent && st.byId.has(target.parent) ? target.parent : null;
    const cur0 = n.parent && st.byId.has(n.parent) ? n.parent : null;
    if (parent && parent !== cur0 && !treeCanTake(st.byId.get(parent), st)) return;
    if (target.rest) return;
    const k = kidsOf(parent), i = k.findIndex((x) => x.id === target.id);
    if (st.drop.how === "before") { prev = k[i - 1]; next = target; } else { prev = target; next = k[i + 1]; }
  }
  // one of the picked (the deployment notes まとめて扱う): all of them, under that parent there, in their order
  if (treePicking() && treePicked.size > 1 && treePicked.has(st.id)) {
    const c = treeContext(treeData);
    const ids = treePickedIds(c);
    if (parent && ids.some((id) => id === parent || c.byId.get(parent) && (() => { for (let x = c.byId.get(parent), i = 0; x && i < 1000; x = x.parent ? c.byId.get(x.parent) : null, i++) if (x.id === id) return true; return false; })())) return;
    await treeMoveManyTo(c, ids, parent, prev && !treePicked.has(prev.id) ? prev : null, next && !treePicked.has(next.id) ? next : null);
    return;
  }
  const order = prev && next ? (treeKey(prev) + treeKey(next)) / 2
    : prev ? treeKey(prev) + 1 : next ? treeKey(next) - 1 : Date.now() / 1000;
  const cur = n.parent && st.byId.has(n.parent) ? n.parent : null;
  const body = { op: "update", id: st.id, order };
  if (parent !== cur) body.parent = parent;
  // A whole tree into another: asked first, and out of its folder after.
  if (!cur && parent) {
    if (!(await ui.confirm(t("tree.root_into_confirm", { a: treeTitleText(n), b: treeTitleText(st.byId.get(parent)) })))) return;
    api("/tree", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then(() => saveFolders([{ op: "tree_root", node: st.id, folder: "" }]))
      .catch((e) => ui.toast(e.message, { error: true })).then(() => loadTree());
    return;
  }
  treeOp(body);
}
function treeIndex() {
  const nodes = treeData.nodes || [];
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const kids = new Map();
  for (const n of nodes) {
    const p = n.parent && byId.has(n.parent) ? n.parent : null;
    if (!kids.has(p)) kids.set(p, []);
    kids.get(p).push(n);
  }
  return { nodes, byId, kids };
}
function treeLeafRow(n, me, extra) {
  const row = document.createElement("div");
  row.className = "tnode";
  row.style.setProperty("--d", 0);
  row.appendChild(document.createElement("span"));
  const main = document.createElement("div");
  main.className = "tmain";
  const href = treeSessionHref(n, me);
  const title = treeTitleEl(n, href ? "a" : "span");
  title.className = "tt" + (href ? " tlink" : "");
  if (href) title.href = href;
  main.appendChild(title);
  const trb = treeTrBadge(n);
  if (trb) main.appendChild(trb);
  if (extra) main.insertAdjacentHTML("beforeend", extra);
  row.appendChild(main);
  // 🌳 to this node in the tree (2026-11-20, the user).
  const end = document.createElement("span");
  if (treeData && (treeData.nodes || []).some((x) => x.id === n.id)) {
    const go = ui.jumpLink(ui.treeHref(n.id), "🌳", { className: "tmore", title: t("tree.show_in_tree") });   // a jump
    go.replaceChildren(TIco.ic(TIco.ICON.workTree, "🌳"));
    end.className = "tbtns";
    end.appendChild(go);
  }
  row.appendChild(end);
  return row;
}
// 要判断 in three (2026-12-03): a person's ball says which -- ✋ 要手伝い, 🙋 要判断, 👀 要確認 --
// from the ball's `need` (everyone's, since the user's decision the same day), else from the
// session's state when this viewer sees it (a ball from before).
const TREE_NEED_MARK = { hand: "✋", decide: "🙋", check: "👀" };
function personMark(n) {
  const sid = n.links && n.links.session;
  const owner = n.session_owner || n.owner;
  const s = sid && treeData ? lastSessions.find((x) => x.id === sid && (x.owner || treeData.user) === owner) : null;
  return TREE_NEED_MARK[(n.ball || {}).need] || (s && s.task && s.task.state === "you" && TREE_NEED_MARK[s.task.need]) || "🙋";
}
// A session stopped at the usage limit (its 待ち "⏳ 上限で止まった(明け …)", the backend's limit_show;
// 2026-12-14, the user): ⏳ instead of 💤, its own time in the text.
function treeLimitBall(b) {
  return !!b && b.kind === "sleep" && typeof b.text === "string" && b.text.startsWith("⏳");
}
const holderOf = (n, me) => {
  const b = n.ball || {};
  if (treeLimitBall(b) && n.state !== "done") return b.text;
  if (n.left && n.state !== "done") return "⏸ " + t("tree.left_behind_session_moved_on");
  if (b.kind === "person") return personMark(n) + " " + (b.who === me ? t("common.you") : (b.who || "?"));
  return { ai: "🤖 AI", sleep: "💤 " + t("common.waiting_snoozed"), ext: "✉ " + t("tree.waiting_on_others") }[b.kind] || t("tree.nobody_holds_yet");
};
// A parent's own open work, with no その他 child for it (2026-11-22: その他
// is made only when the parent's session goes on working on it): it counts
// as one more open item, like a leaf.
const ownOpen = (n, k) => !!(k && k.length && !k.some((c) => c.rest) && n.links && n.links.session
  && n.state !== "done" && n.ball && n.ball.kind !== "done");
// ⏳ 止まり is a branch's ball not moving for a while, and only that -- not its session's
// state (2026-12-15, the user's decision). A snoozed branch (💤 with a deadline) is not
// stuck before its deadline; after it, counted from the deadline if nothing moved.
function treeBallStillSince(b, now) {
  if (!b || !b.since || b.kind === "done") return null;
  if (b.kind === "sleep" && b.until) return now < b.until ? null : Math.max(b.since, b.until);
  return b.since;
}
const stuckDays = (n) => {
  const now = Date.now() / 1000, from = n.state !== "done" ? treeBallStillSince(n.ball, now) : null;
  return from ? Math.floor((now - from) / 86400) : 0;
};
const pathOf = (n, byId, stop) => {
  const out = [];
  for (let p = byId.get(n.parent); p && p.id !== stop; p = byId.get(p.parent)) out.unshift(p.title);
  return out;
};
// 🙋 番ごと's part from the work tree (the deployment notes 段5, 2026-11-25:
// the to-do list and 人と AI as one): the open leaves no session of this
// user holds (those are in the list already), by whose turn it is --
// mine, waiting on others outside, someone else's, nobody's yet. A DOM
// box per group, made by todo.js's list.
// 試しの木 (aiza-tree-store trial_of): a root marked trial and everything under it
function treeIsTrial(n) {
  for (let x = n, k = 0; x && k < 100; x = x.parent ? treeNodeById(x.parent) : null, k++) if (x.trial) return true;
  return false;
}
function treeTurns() {
  if (!treeData || treeData.unavailable) return null;
  const me = treeData.user;
  const { nodes, byId, kids } = treeIndex();
  const out = { you: [], ext: [], others: [], none: [] };
  for (const n of nodes) {
    const nk = kids.get(n.id) || [];
    if (treeIsTrial(n)) continue;               // a trial tree is nobody's turn
    if (nk.length ? !ownOpen(n, nk) : (n.state === "done" || (n.ball && n.ball.kind === "done"))) continue;
    // 論点: an opinion asked of this user is their turn, whoever holds the ball (the deployment notes)
    const waiting = issueWaiting(n);
    if (waiting.includes(me)) { out.you.push(n); continue; }
    if (waiting.length) { out.others.push(n); continue; }
    if (n.links && n.links.session && (n.session_owner || n.owner) === me) continue;   // its session is in the list
    const b = n.ball || {};
    const k = b.kind === "person" ? (b.who === me ? "you" : "others") : b.kind === "ext" ? "ext"
      : b.kind === "ai" || b.kind === "sleep" ? null : "none";
    if (k) out[k].push(n);
  }
  for (const k of Object.keys(out)) out[k].sort((a, b) => stuckDays(b) - stuckDays(a));
  return { out, byId, me };
}
function treeTurnRows(list, byId, me, withWho) {
  const box = document.createElement("div");
  box.className = "tree";
  for (const n of list) {
    const path = pathOf(n, byId, null);
    const d = stuckDays(n);
    const b = n.ball || {};
    box.appendChild(treeLeafRow(n, me, (withWho && b.who ? `<span class="tsum">${TIco.icHTML(TIco.ICON.needsDecision, "🙋")} ${escapeHtml(b.who)}</span>` : "")
      + (path.length ? `<span class="tsum">${TIco.icHTML(TIco.ICON.workTree, "🌳")} ${escapeHtml(path.join(" / "))}</span>` : "")
      + (d >= 3 ? `<span class="tstale">${escapeHtml(t("tree.stuck_n_days", { n: d }))}</span>` : "")));
  }
  return box;
}
// C: what holds a job up -- each open leaf below it, with the way down.
function renderChain(box) {
  const me = treeData.user;
  const { byId, kids } = treeIndex();
  const top = byId.get(todoNow().chain);
  // Back to 仕事's tree, where ⛓ was opened (the deployment notes 段5): a jump (the deployment notes)
  const back = ui.jumpLink(`${window.aizaBase}/work`, "← " + t("tree.back_tree"), { className: "tree-back", before: () => setTodo({ chain: null }) });
  TIco.setLabel(back, "← " + t("tree.back_tree"));
  box.appendChild(back);
  if (!top) { setTimeout(() => setTodo({ chain: null }), 0); return; }   // not during this draw
  box.insertAdjacentHTML("beforeend", `<div class="group">${TIco.icHTML(TIco.ICON.blockers, "⛓")} ${escapeHtml(t("tree.what_holds_up_p", { p: top.title }))}</div>`);
  const leaves = [];
  (function walk(n) {
    const k = kids.get(n.id) || [];
    if (!k.length) { if (n.id !== top.id && n.state !== "done" && !(n.ball && n.ball.kind === "done")) leaves.push(n); return; }
    if (ownOpen(n, k)) leaves.push(n);
    for (const c of k) if (c.state !== "done") walk(c);
  })(top);
  if (!leaves.length) { box.insertAdjacentHTML("beforeend", `<div class="empty">${escapeHtml(t("tree.nothing_holds_up"))}</div>`); return; }
  const out = document.createElement("div"); out.className = "tree";
  for (const n of leaves.sort((a, b) => stuckDays(b) - stuckDays(a))) {
    const chain = [top.title, ...pathOf(n, byId, top.id)].join(" ← ");
    const d = stuckDays(n);
    out.appendChild(treeLeafRow(n, me, `<span class="tball k-${escapeHtml((n.ball || {}).kind || "none")}">${TIco.labelHTML(holderOf(n, me))}</span>`
      + `<span class="tsum">${escapeHtml(chain)} ←</span>`
      + (d >= 3 ? `<span class="tstale">${escapeHtml(t("tree.stuck_n_days", { n: d }))}</span>` : "")));
  }
  box.appendChild(out);
}
// 📅 週の流れ (2026-12-15, the user's decision): what happened in one week, to look back on --
// in the tree's page (🌳 木's 今 / 週の流れ), per tree: its counts in its head, opened, its days with
// their events in time order; the small branches aiza made by itself as 「ほか N 件」 under their
// parent. ← 前の週 goes back. /work/week?tree=<root>&back=<weeks> (a tree's ⋯ 「この週の流れ」).
let weekFlowBack = 0, weekFlowTree = null, weekFlowRead = false;
const weekFlowOpen = new Set();
// the ⏳ and day sections opened (by "<tree>|<date or stuck>"); closed at first (2026-12-15, the user)
const weekFlowSecOpen = new Set();
// A <details> whose icon carries the small ▶ / ▼, as a folder row's does (.ficon .ftog; 2026-12-15, the
// user), its open kept in `keep` under `key`.
function weekFlowDetails(cls, key, keep, icon, label) {
  const det = document.createElement("details");
  det.className = cls;
  det.open = keep.has(key);
  const sum = document.createElement("summary");
  const ico = document.createElement("span");
  ico.className = "wf-ficon";
  TIco.setLabel(ico, icon);
  const tog = document.createElement("span");
  tog.className = "wf-ftog";
  tog.setAttribute("aria-hidden", "true");
  TIco.setLabel(tog, det.open ? "▼" : "▶");
  ico.appendChild(tog);
  sum.appendChild(ico);
  if (typeof label === "string") sum.append(label); else for (const x of label) sum.append(x);
  det.appendChild(sum);
  det.addEventListener("toggle", () => { det.open ? keep.add(key) : keep.delete(key); TIco.setLabel(tog, det.open ? "▼" : "▶"); });
  return det;
}
function weekFlowFromUrl() {
  const q = new URLSearchParams(location.search);
  const b = parseInt(q.get("back") || "0", 10);
  weekFlowBack = b > 0 ? Math.min(b, 52) : 0;
  weekFlowTree = q.get("tree") || null;
}
function weekFlowUrl() {
  const q = new URLSearchParams();
  if (weekFlowTree) q.set("tree", weekFlowTree);
  if (weekFlowBack) q.set("back", String(weekFlowBack));
  const s = q.toString();
  return `${window.aizaBase}/work/week${s ? "?" + s : ""}`;
}
// To one week (and tree): read again, the address kept in step (replaced: ← and → are not Back's).
function weekFlowGo(back, tree) {
  weekFlowBack = Math.max(0, back);
  if (tree !== undefined) weekFlowTree = tree;
  weekData = null;
  try { history.replaceState(history.state, "", weekFlowUrl()); } catch (e) {}
  if (todoIs("tree", "usage")) renderTodo();
}
// A tree's ⋯ 「📅 この週の流れ」.
function showWeekFlow(rootId) {
  weekFlowBack = 0; weekFlowTree = rootId; weekFlowRead = true; weekData = null;
  weekFlowOpen.add(rootId);
  try { localStorage.setItem(USAGE_TAB_KEY, "week"); } catch (e) {}
  ui.tabs.show("work", "usage");
  try { history.replaceState(history.state, "", weekFlowUrl()); } catch (e) {}
  if (todoIs("tree", "usage")) renderTodo();
}
const WEEK_FLOW_WHAT = { new: "tree.flow_ev_new", done: "tree.flow_ev_done", reopen: "tree.flow_ev_reopen", note: "tree.flow_ev_note", desc: "tree.flow_ev_desc" };
const WEEK_FLOW_ICON = { new: "🌱", done: "✓", reopen: "↺", ball: "🙋", note: "📝", desc: "📄" };
function weekFlowBall(b, me) {
  if (!b) return "";
  if (b.kind === "person") return (TREE_NEED_MARK[b.need] || "🙋") + " " + (b.who === me ? t("common.you") : (b.who || "?"));
  return { ai: "🤖 AI", sleep: "💤 " + t("common.waiting_snoozed"), ext: "✉ " + t("tree.waiting_on_others") }[b.kind] || "";
}
function weekFlowRow(ev, me, byId) {
  const row = document.createElement("div");
  row.className = "wf-ev wf-" + ev.kind;
  const tm = document.createElement("span");
  tm.className = "wf-time";
  const d = new Date(ev.ts * 1000);
  tm.textContent = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  row.appendChild(tm);
  const ico = document.createElement("span");
  ico.className = "wf-ico";
  TIco.setLabel(ico, WEEK_FLOW_ICON[ev.kind] || "•");
  row.appendChild(ico);
  const main = document.createElement("div");
  main.className = "wf-main";
  const n = byId.get(ev.id);
  const title = n ? treeTitleEl(n, "a") : document.createElement("a");
  if (!n) title.textContent = ev.title || ev.id;
  title.href = ui.treeHref(ev.id);
  title.className = "wf-title jump";
  title.title = t("tree.show_in_tree");
  main.appendChild(title);
  const what = document.createElement("span");
  what.className = "wf-what";
  TIco.setLabel(what, ev.kind === "ball" ? t("tree.flow_ev_ball", { who: weekFlowBall(ev.ball, me) }) : (WEEK_FLOW_WHAT[ev.kind] ? t(WEEK_FLOW_WHAT[ev.kind]) : ""));
  main.appendChild(what);
  if (ev.text && (ev.kind === "note" || ev.kind === "desc")) {
    const tx = document.createElement("div");
    tx.className = "wf-text";
    tx.textContent = ev.text;
    main.appendChild(tx);
  }
  row.appendChild(main);
  // ▶ the session that holds the branch now (its 担当), when this viewer may open it
  const href = n ? treeSessionHref(n, me) : null;
  if (href) {
    const go = ui.jumpLink(href, "▶", { className: "wf-open", title: t("tree.flow_open_session") });
  go.replaceChildren(TIco.ic(TIco.ICON.open, "▶"));
    row.appendChild(go);
  }
  return row;
}
function weekFlowDay(date) {
  const [y, m, d] = date.split("-").map(Number);
  const dt = new Date(y, m - 1, d);
  return `${m}/${d} (${dt.toLocaleDateString(document.documentElement.lang || undefined, { weekday: "short" })})`;
}
function renderWeek(box) {
  if (!weekFlowRead) { weekFlowFromUrl(); weekFlowRead = true; }
  const key = weekFlowBack + "|" + (weekFlowTree || "");
  if (!weekData || weekData.key !== key || Date.now() - weekAt > 60000) {
    weekAt = Date.now();
    const q = `/tree/week?flow=1&back=${weekFlowBack}` + (weekFlowTree ? `&tree=${encodeURIComponent(weekFlowTree)}` : "");
    const asked = key;
    api(q).then((r) => { if (asked !== weekFlowBack + "|" + (weekFlowTree || "")) return; weekData = Object.assign(r, { key: asked }); if (todoIs("tree", "usage")) renderTodo(); })
      .catch((e) => { weekData = { unavailable: e.message, key: asked }; });
    if (!weekData || weekData.key !== key) {
      box.insertAdjacentHTML("beforeend", `<div class="empty">${t("common.loading")}</div>`);
      return;
    }
  }
  // 表示するもの and the week stay put; only what is under them scrolls (2026-12-15, the user)
  if (weekData.unavailable) { box.insertAdjacentHTML("beforeend", `<div class="empty">${escapeHtml(t("common.host_no_work_tree"))}</div>`); return; }
  const me = weekData.user || (treeData ? treeData.user : null);
  const byId = new Map(((treeData && treeData.nodes) || []).map((n) => [n.id, n]));
  // ← 前の週 | the week | 次の週 →
  const nav = document.createElement("div");
  nav.className = "wf-nav";
  const btn = (label, fn, off) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "btn btn-outline btn-sm wf-step"; b.textContent = label; b.disabled = !!off;
    b.addEventListener("click", fn);
    return b;
  };
  nav.appendChild(btn(t("tree.flow_prev"), () => weekFlowGo(weekFlowBack + 1)));
  const lbl = document.createElement("span");
  lbl.className = "wf-week min-w-0 truncate max-sm:text-sm";   // one line at 390 (Tailwind: theme steps)
  const f = new Date(weekData.since * 1000), u = new Date((weekData.back ? weekData.until - 1 : weekData.until) * 1000);
  lbl.textContent = (weekData.back ? "" : t("tree.flow_this_week") + " ") + `${f.getMonth() + 1}/${f.getDate()} – ${u.getMonth() + 1}/${u.getDate()}`;
  nav.appendChild(lbl);
  nav.appendChild(btn(t("tree.flow_next"), () => weekFlowGo(weekFlowBack - 1), !weekFlowBack));
  box.appendChild(nav);
  if (weekFlowTree) {
    const one = document.createElement("div");
    one.className = "wf-only";
    const n = byId.get(weekFlowTree);
    one.append(TIco.ic(TIco.ICON.workTree, "🌳"), " " + (n ? n.title : (weekData.trees[0] || {}).title || weekFlowTree) + " ");
    one.appendChild(btn(t("tree.flow_all_trees"), () => weekFlowGo(weekFlowBack, null)));
    box.appendChild(one);
  }
  if (weekData.partial) box.insertAdjacentHTML("beforeend", `<div class="note">${escapeHtml(t("tree.flow_partial"))}</div>`);
  const trees = weekData.trees || [];
  if (!trees.length) { box.insertAdjacentHTML("beforeend", `<div class="empty">${escapeHtml(t("tree.flow_empty"))}</div>`); return; }
  for (const tr of trees) {
    const tt = document.createElement("span");
    tt.className = "wf-tt";
    tt.textContent = tr.title || tr.id;
    const cnt = document.createElement("span");
    cnt.className = "wf-counts";
    cnt.textContent = t("tree.flow_counts", { done: tr.done, new: tr.new, stuck: tr.stuck });
    if (trees.length === 1) weekFlowOpen.add(tr.id);
    const det = weekFlowDetails("wf-tree", tr.id, weekFlowOpen, "🌳", [tt, cnt]);
    const body = document.createElement("div");
    body.className = "wf-body";
    // ⏳ the stuck branches first (2026-12-15, the user's decision)
    if ((tr.stuck_ids || []).length) {
      const sec = weekFlowDetails("wf-sec wf-stuck", tr.id + "|stuck", weekFlowSecOpen, "⏳", `${t("tree.flow_stuck_list")} (${tr.stuck_ids.length})`);
      const list = document.createElement("div");
      list.className = "tree";
      for (const x of tr.stuck_ids) {
        const n = byId.get(x.id);
        list.appendChild(treeLeafRow(n || { id: x.id, title: x.title, links: { session: x.session } }, me, n ? `<span class="tsum">${TIco.labelHTML(holderOf(n, me))}</span>` : ""));
      }
      sec.appendChild(list);
      body.appendChild(sec);
    }
    for (const day of tr.days || []) {
      const count = day.events.reduce((k, ev) => k + (ev.kind === "fold" ? ev.events.length : 1), 0);
      const sec = weekFlowDetails("wf-sec wf-dayset", tr.id + "|" + day.date, weekFlowSecOpen, "📅", `${weekFlowDay(day.date)} (${count})`);
      for (const ev of day.events) {
        if (ev.kind !== "fold") { sec.appendChild(weekFlowRow(ev, me, byId)); continue; }
        const fd = weekFlowDetails("wf-fold", tr.id + "|" + day.date + "|" + ev.parent, weekFlowSecOpen, "🔁", t("tree.flow_fold", { n: ev.n, parent: ev.title || "" }));
        for (const x of ev.events) fd.appendChild(weekFlowRow(x, me, byId));
        sec.appendChild(fd);
      }
      body.appendChild(sec);
    }
    det.appendChild(body);
    box.appendChild(det);
  }
}

// Who used aiza how much (the deployment notes, 2026-11-23, the user). aiza-usage-collect counts
// per week; nodes are named from the viewer's own tree, and one the viewer
// cannot see is only "not shown".
// 利用's sections fold (2026-12-16, the user): closed at first, the mark small on the icon as 週の流れ's,
// and which are open kept in this browser.
const USAGE_OPEN_KEY = "aiza-usage-open";
function usageOpenSet() {
  try { return new Set(JSON.parse(localStorage.getItem(USAGE_OPEN_KEY) || "[]")); } catch (e) { return new Set(); }
}
// opts.openFirst: open until closed here (kept as "!<key>"); opts.sub: a part one step down (AI's).
function usageFold(box, key, icon, label, opts = {}) {
  const keep = usageOpenSet();
  const det = weekFlowDetails("usage-fold" + (opts.sub ? " usage-sub" : ""), key, opts.openFirst ? new Set([key]) : keep, icon, label);
  if (opts.openFirst) det.open = !keep.has("!" + key);
  TIco.setLabel(det.querySelector(".wf-ftog"), det.open ? "▼" : "▶");
  det.dataset.k = key;
  det.querySelector("summary").classList.add("usage-sec");
  det.addEventListener("toggle", () => {
    if (opts.openFirst) { det.open ? keep.delete("!" + key) : keep.add("!" + key); keep.delete(key); }
    try { localStorage.setItem(USAGE_OPEN_KEY, JSON.stringify([...keep])); } catch (e) {}
  });
  box.appendChild(det);
  return det;
}
const USAGE_TAB_KEY = "aiza-usage-tab";
const USAGE_TABS = [["week", "usage.tab_week"], ["machines", "usage.tab_machines"], ["ai", "usage.tab_ai"]];
function usageTab() {
  try { const v = localStorage.getItem(USAGE_TAB_KEY); if (USAGE_TABS.some((x) => x[0] === v)) return v; } catch (e) {}
  return "week";
}
function renderUsage(page) {
  // Two parts side by side, the same kind of head (2026-12-16, the user): 🖥 マシン (the blackboard,
  // links.js; closed at first) and 🤖 AI (open at first) with its spans, notes and parts inside.
  // 📅 週の流れ is a part of 利用 now (2026-12-17, the user): open first, then the machines and the AI.
  // One part at a time under Tabs 週の流れ | マシン | AI利用量 (2026-12-17, the user); the chosen one is kept in this browser.
  const tab = usageTab();
  const tabBar = document.createElement("div");
  tabBar.className = "tabs usage-tabs";
  tabBar.setAttribute("role", "tablist");
  for (const [k, label] of USAGE_TABS) {
    const b = document.createElement("button");
    b.type = "button"; b.setAttribute("role", "tab"); b.dataset.k = k;
    b.className = "tab-item" + (k === tab ? " on" : "");
    b.setAttribute("aria-selected", String(k === tab));
    b.textContent = t(label);
    b.addEventListener("click", () => { try { localStorage.setItem(USAGE_TAB_KEY, k); } catch (e) {} renderTodo(); });
    tabBar.appendChild(b);
  }
  page.appendChild(tabBar);
  const part = (k) => { const d = document.createElement("div"); d.className = "usage-part"; d.dataset.k = k; page.appendChild(d); return d; };
  if (tab === "week") { renderWeek(part("week")); return; }
  if (tab === "machines") { if (ui.boardMount) ui.boardMount(part("machines")); return; }
  const box = part("ai");
  if (!usageData || Date.now() - usageAt > 60000) {
    usageAt = Date.now();
    api("/usage").then((r) => { usageData = r; if (todoIs("tree", "usage")) renderTodo(); })
      .catch((e) => { usageData = { unavailable: e.message }; if (todoIs("tree", "usage")) renderTodo(); });
    if (!usageData) { box.insertAdjacentHTML("beforeend", `<div class="empty">${t("common.loading")}</div>`); return; }
  }
  if (usageData.unavailable) { box.insertAdjacentHTML("beforeend", `<div class="empty">${escapeHtml(t("tree.not_counted_yet"))}</div>`); return; }
  const names = usageData.names || {};
  const nameOf = (u) => names[u] || u;
  const weeks = [...new Set((usageData.rows || []).map((r) => r.week).filter((w) => w !== "before"))].sort();
  const from = usageSpan ? weeks.slice(-usageSpan)[0] : null;
  const rows = (usageData.rows || []).filter((r) => (usageSpan ? r.week !== "before" && r.week >= from : true));
  const fmtTok = (n) => (n >= 1e9 ? (n / 1e9).toFixed(1) + "G" : n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "k" : String(Math.round(n || 0)));
  const fmtCost = (c) => "$" + (c >= 100 ? Math.round(c) : c >= 1 ? c.toFixed(1) : (c || 0).toFixed(4).replace(/0+$/, "").replace(/\.$/, ""));
  const usageKeys = ["msgs", "sessions", "tokens", "cost", "claude_tokens", "claude_cost", "codex_tokens", "codex_cost"];
  const sum = (list) => list.reduce((a, r) => { for (const k of usageKeys) a[k] += r[k] || 0; return a; },
    { msgs: 0, sessions: 0, tokens: 0, cost: 0, claude_tokens: 0, claude_cost: 0, codex_tokens: 0, codex_cost: 0 });
  const groupBy = (list, key) => { const m = new Map(); for (const r of list) { const k = key(r); if (!m.has(k)) m.set(k, []); m.get(k).push(r); } return m; };

  const bar = document.createElement("div");
  bar.className = "usage-span tabs";   /* a tab row (the deployment notes) */
  bar.setAttribute("role", "tablist");
  for (const [n, label] of [[1, t("tree.1_week")], [4, t("tree.4_weeks")], [12, t("tree.12_weeks")], [0, t("common.all_2")]]) {
    const b = document.createElement("button");
    b.textContent = label; b.className = "tab-item" + (usageSpan === n ? " on" : ""); b.setAttribute("role", "tab");
    b.addEventListener("click", () => { usageSpan = n; renderTodo(); });
    bar.appendChild(b);
  }
  box.appendChild(bar);
  box.insertAdjacentHTML("beforeend", `<div class="note">${escapeHtml(t("tree.counted_per_week_sent_messages",
    { d: fmtUntil(usageData.since) }))}</div>`);
  const overall = sum(rows);
  box.insertAdjacentHTML("beforeend", `<div class="note">${escapeHtml(t("tree.usage_total_split", {
    total: fmtCost(overall.cost), claude: fmtCost(overall.claude_cost), codex: fmtCost(overall.codex_cost),
    tokens: fmtTok(overall.tokens), claude_tokens: fmtTok(overall.claude_tokens), codex_tokens: fmtTok(overall.codex_tokens),
  }))}</div>`);

  // People
  const people = [...groupBy(rows, (r) => r.who)].map(([u, list]) => ({ u, ...sum(list) })).sort((a, b) => b.msgs - a.msgs || b.tokens - a.tokens);
  const maxMsgs = Math.max(1, ...people.map((p) => p.msgs));
  const peopleSec = usageFold(box, "people", "🧑‍🤝‍🧑", t("tree.person"), { sub: true });
  const tbl = document.createElement("div"); tbl.className = "usage-people";
  tbl.insertAdjacentHTML("beforeend", `<div class="uh"><span>${escapeHtml(t("common.person"))}</span><span>${escapeHtml(t("tree.sent"))}</span><span>${escapeHtml(t("common.new_sessions"))}</span><span>${escapeHtml(t("tree.tokens"))}</span><span>${escapeHtml(t("tree.estimate"))}</span></div>`);
  for (const p of people) {
    tbl.insertAdjacentHTML("beforeend", `<div class="ur"><span class="un">${escapeHtml(nameOf(p.u))}<i style="width:${Math.round(100 * p.msgs / maxMsgs)}%"></i></span>`
      + `<span>${p.msgs}</span><span>${p.sessions}</span><span>${fmtTok(p.tokens)}</span><span>${fmtCost(p.cost)}</span></div>`);
  }
  peopleSec.appendChild(tbl);

  // Weeks
  const shown = usageSpan ? weeks.slice(-usageSpan) : weeks;
  if (shown.length) {
    const weekSec = usageFold(box, "weeks", "📅", t("tree.messages_sent_per_week"), { sub: true });
    const byWeek = groupBy(rows.filter((r) => r.week !== "before"), (r) => r.week);
    const maxW = Math.max(1, ...shown.map((w) => sum(byWeek.get(w) || []).msgs));
    const wl = document.createElement("div"); wl.className = "usage-weeks";
    for (const w of shown.slice().reverse()) {
      const list = byWeek.get(w) || [];
      const top = [...groupBy(list, (r) => r.who)].map(([u, l]) => [u, sum(l).msgs]).filter((x) => x[1]).sort((a, b) => b[1] - a[1]);
      const tot = sum(list).msgs;
      wl.insertAdjacentHTML("beforeend", `<div class="uw"><span class="wd">${escapeHtml(w.slice(5).replace("-", "/"))}〜</span>`
        + `<span class="wb"><i style="width:${Math.round(100 * tot / maxW)}%"></i><b>${tot}</b></span>`
        + `<span class="wp">${top.slice(0, 4).map(([u, n]) => `${escapeHtml(nameOf(u))} ${n}`).join("・")}${top.length > 4 ? "…" : ""}</span></div>`);
    }
    weekSec.appendChild(wl);
  }

  // Per tree: each node under its root (and the root's own children)
  const byId = new Map(((treeData && treeData.nodes) || []).map((n) => [n.id, n]));
  const chainOf = (id) => { const c = []; let n = byId.get(id), guard = 0; while (n && guard++ < 200) { c.unshift(n); n = n.parent && byId.get(n.parent); } return c; };
  const placed = rows.map((r) => {
    if (!r.node) return { ...r, top: "_none", branch: null };
    const c = r.node !== "private" && byId.has(r.node) ? chainOf(r.node) : null;
    if (!c) return { ...r, top: "_hidden", branch: null };
    return { ...r, top: c[0].id, branch: c[1] ? c[1].id : null };
  });
  const who = (list) => [...groupBy(list, (r) => r.who)].map(([u, l]) => ({ u, ...sum(l) })).sort((a, b) => b.tokens - a.tokens || b.msgs - a.msgs)
    .map((p) => `<span class="up">${escapeHtml(nameOf(p.u))} <small>${escapeHtml(t("tree.m_sent_k", { m: p.msgs, k: fmtTok(p.tokens) }))}</small></span>`).join("");
  const head = (title, s) => `<span class="ut">${escapeHtml(title)}</span><span class="us">${escapeHtml(t("tree.m_sent_k_c", { m: s.msgs, k: fmtTok(s.tokens), c: fmtCost(s.cost) }))}</span>`;
  const treeSec = usageFold(box, "trees", "🌳", t("tree.work_tree"), { sub: true });
  const tops = [...groupBy(placed, (r) => r.top)].map(([k, list]) => ({ k, list, s: sum(list) }))
    .sort((a, b) => (a.k.startsWith("_") - b.k.startsWith("_")) || b.s.tokens - a.s.tokens || b.s.msgs - a.s.msgs);
  const tl = document.createElement("div"); tl.className = "usage-trees";
  for (const g of tops) {
    const title = g.k === "_none" ? t("tree.sessions_not_in_tree") : g.k === "_hidden" ? "🔒 " + t("tree.work_cannot_see") : (byId.get(g.k) || {}).title || g.k;
    const d = document.createElement("details");
    d.innerHTML = `<summary>${head(title, g.s)}</summary><div class="uw2">${who(g.list)}</div>`;
    if (!g.k.startsWith("_")) {
      const br = [...groupBy(g.list.filter((r) => r.branch), (r) => r.branch)].map(([k, list]) => ({ k, list, s: sum(list) }))
        .sort((a, b) => b.s.tokens - a.s.tokens || b.s.msgs - a.s.msgs);
      for (const b of br) {
        d.insertAdjacentHTML("beforeend", `<div class="ub">${head((byId.get(b.k) || {}).title || b.k, b.s)}<div class="uw2">${who(b.list)}</div></div>`);
      }
    }
    tl.appendChild(d);
  }
  treeSec.appendChild(tl);
}

// ---- The tree view in Preact (2026-11-23, the user chose it: the 30 s
// refresh rebuilt the page and closed an open ⋯ → 「React と同じやり方に」).
// The view is drawn from the data each time, but rows are keyed by the
// node's id, so Preact changes only what changed; the open ⋯, its open
// panel (its inputs, the ▶ 既存 list and their scroll) live on through a
// refresh. Preact 10.29.8 + htm 3.1.1, vendored in static/vendor/ (no build
// step, no CDN). Dragging (⠿), the menu's placement and the keyboard
// handling stay plain DOM code; the panels' insides are built by the
// tree* helpers above, once, when a panel opens (DomPanel).
// Every TreeView's open ⋯ (the to-do page's, and one per folder of 仕事's
// tree, the deployment notes 段4): closing closes them all.
const treeMenuClosers = new Set();
function treeMenuClose() { for (const f of treeMenuClosers) f(); }
// The tree is part of the to-do page's one Preact root (TodoPage), and of
// 仕事's tree (the session list's folders, ui.trees.mount): its own redraws
// (open/close, filter...) draw those again, which only changes what differs.
function treeRerender() {
  if ((ui.pages.refreshOn && ui.pages.refreshOn())) renderTodo();
  // opening or closing a branch moves chats between its rows and their lead's ›: draw the list again then
  if (treeMounts.size && treePlanned.holders) {
    const lists = [];
    for (const [box, roots] of treeMounts) if (box.isConnected && !box.closest("[hidden]")) lists.push(roots);
    const before = treePlanned.sig;
    if (treePlan(lists).sig !== before && ui.trees.loaded) { treeRedrawMounted(); ui.trees.loaded(); return; }
  }
  treeRedrawMounted();
}
// ---- 仕事's tree (the deployment notes 段4, 2026-11-25) -------------------------
// The work tree's roots drawn inside the session list's folders: a root goes
// in the session folder its tree's sessions go in (n.folder: picked on its
// ⋯, else guessed), none -- 「フォルダに入れていない木」 at the end -- when
// it has none. Each folder's roots are one bare TreeView in a box the list
// keeps across its redraws (so an open ⋯ stays open).
const treeMounts = new Map();   // box -> the roots it draws
function treePlaceOf(n) {
  const f = n.folder && n.folder.id;
  if (f && folderDoc.folders.some((x) => x.id === f && !x.archived)) return f;
  // Another's tree in no folder of this user's.
  if (treeData && n.owner && n.owner !== treeData.user && !(folderDoc.tree_top || []).includes(n.id)) return TREE_SHARED;
  return null;
}
const TREE_SHARED = "\u0000shared";
// Others' trees for the shared section: owner -> their root ids (not done).
function treeSharedRoots() {
  const out = new Map();
  if (!treeData || treeData.unavailable) return out;
  const c = treeContext(treeData);
  for (const n of c.kids.get(null) || []) {
    if (treePlaceOf(n) !== TREE_SHARED || c.isDone(n) || !c.match(n)) continue;
    if (!out.has(n.owner)) out.set(n.owner, []);
    out.get(n.owner).push(n.id);
  }
  return out;
}
// One's own trees shared with others (the lab, or members), for 📁 自分 of the shared section
// (2026-12-08, the user via the aiza 担当): [{id, folder: its folder in the list | null}] (not done).
function treeMySharedRoots() {
  if (!treeData || treeData.unavailable) return [];
  const c = treeContext(treeData);
  return (c.kids.get(null) || [])
    .filter((n) => n.owner === treeData.user && (n.visibility === "lab" || (n.members || []).length) && !c.isDone(n) && c.match(n))
    .map((n) => ({ id: n.id, folder: treePlaceOf(n) }));
}
function treeRootsIn(folder, done) {
  if (!treeData || treeData.unavailable) return [];
  const c = treeContext(treeData);
  return (c.kids.get(null) || []).filter((n) => treePlaceOf(n) === folder && !!c.isDone(n) === !!done && c.match(n)).map((n) => n.id);
}
function treeDoneRoots() {
  if (!treeData || treeData.unavailable) return [];
  const c = treeContext(treeData);
  // (A finished tree may be in an archived folder: the archive's.)
  return (c.kids.get(null) || []).filter((n) => c.isDone(n)).map((n) => ({
    id: n.id, folder: n.folder && folderDoc.folders.some((x) => x.id === n.folder.id) ? n.folder.id : null }));
}
// This user's sessions an item of the tree holds: drawn on the item, not again as a row.
// Only an open item (not done, in a tree not done) holds its session there: a
// session whose items are all finished (a long-lived session that handed
// many jobs on, 2026-11-26, the user)
// stays in its folder.
// the items not finished, in a tree not finished (as treeLinkedSessions counts them)
function treeOpenItems() {
  if (!treeData || !treeData.nodes || treeData.unavailable) return [];
  const c = treeContext(treeData);
  const rootOf = (n) => { let x = n; for (let i = 0; x && x.parent && c.byId.has(x.parent) && i < 1000; i++) x = c.byId.get(x.parent); return x; };
  return treeData.nodes.filter((n) => !c.isDone(n) && !c.isDone(rootOf(n)));
}
// Where a chat's row stands (2026-12-18, the user).
// A chat's 今の枝 is "seen" when its row is drawn in a tree on screen (the tree and the branches above it open); then
// the chat's row is under that branch and nowhere else. Otherwise a chat that is another's helper or child is in that
// lead's › (list and tree both), and is not drawn at its branch. `lists` = the root sets of the trees the list shows.
let treePlanned = { holders: null, drawn: new Set(), dependent: new Set(), sig: "" };
function treePlan(lists) {
  const out = { holders: new Set(), drawn: new Set(), dependent: new Set(), sig: "" };
  if (!treeData || !treeData.nodes || treeData.unavailable) { treePlanned = out; return out; }
  const c = treeContext(treeData);
  const shown = new Set();
  for (const roots of lists) for (const g of treeLayout(c, roots)) for (const it of g.items) if (it.kind === "node") shown.add(it.n.id);
  for (const n of treeCurNodes(treeData, c).values()) {
    const sid = n.links.session;
    if (shown.has(n.id)) { out.holders.add(sid); out.drawn.add(sid); continue; }
    for (let x = n, i = 0; x && i < 1000; i++, x = x.parent ? c.byId.get(x.parent) : null) if (shown.has(x.id)) { out.drawn.add(sid); break; }
  }
  treePlanned = out;   // ui.rel.kids reads holders: the kids are found with these
  if (ui.rel) {
    const linked = treeLinkedSessions();
    // A lead's row is drawn when its branch is seen, or when it is itself in a lead's › (a helper's helper is in its
    // parent's ›, which is in the grandparent's ›: nested, 2026-12-18, the user). Repeat until nothing is added.
    const done = new Set();
    for (let again = true; again;) {
      again = false;
      for (const s of lastSessions) {
        if (done.has(s.id) || s.owner || !ui.trees.sessionVisible || !ui.trees.sessionVisible(s.id)) continue;
        if (linked.has(s.id) && !out.drawn.has(s.id) && !out.dependent.has(s.id)) continue;   // a lead drawn nowhere has no › to hold them
        done.add(s.id);
        const k = ui.rel.kids(s);
        for (const x of [...k.helpers, ...k.children]) if (!out.dependent.has(x)) { out.dependent.add(x); again = true; }
      }
    }
  }
  out.sig = [...out.holders].sort().join(",") + "|" + [...out.dependent].sort().join(",");
  return out;
}
// Each of the viewer's sessions with the open item it took on last (as TreeView's `cur`), sessions the list shows only.
function treeCurNodes(data, c) {
  const cur = new Map();
  for (const n of (data.nodes || [])) {
    const sid = n.links && n.links.session;
    if (!sid || (n.session_owner || n.owner) !== c.me || c.isDone(n)) continue;
    if (ui.trees.sessionVisible && !ui.trees.sessionVisible(sid)) continue;
    const o = cur.get(sid);
    const at = (x) => [x.linked_ts || x.created_ts || 0, x.created_ts || 0];
    if (!o || at(n)[0] > at(o)[0] || (at(n)[0] === at(o)[0] && at(n)[1] > at(o)[1])) cur.set(sid, n);
  }
  return cur;
}
function treeLinkedSessions() {
  const out = new Set();
  if (!treeData || !treeData.nodes || treeData.unavailable) return out;
  const c = treeContext(treeData);
  const rootOf = (n) => { let x = n; for (let i = 0; x && x.parent && c.byId.has(x.parent) && i < 1000; i++) x = c.byId.get(x.parent); return x; };
  for (const n of treeData.nodes) {
    const sid = n.links && n.links.session;
    if (sid && (n.session_owner || n.owner) === treeData.user && !c.isDone(n) && !c.isDone(rootOf(n))) out.add(sid);
    // 🤝 A helper is with its 担当's item, not in its folder.
    if (!c.isDone(n) && !c.isDone(rootOf(n))) for (const h of treeHelpers(n)) if (h.owner === treeData.user) out.add(h.session);
  }
  return out;
}
// 探す's rows of the tree (2026-12-03, the user): the tree's own ⋯
// and menu for a node, as in 仕事's list, in a box of their own.
function TreeMenuButton({ id }) {
  const [open, setOpen] = PH.useState(false);
  PH.useEffect(() => {
    if (!open) return undefined;
    const shut = (e) => { if (!(e.target.closest && e.target.closest(".tmenu, .tmore"))) setOpen(false); };
    document.addEventListener("click", shut, true);
    return () => document.removeEventListener("click", shut, true);
  }, [open]);
  if (!treeData || treeData.unavailable) return null;
  const c = treeContext(treeData), n = c.byId.get(id);
  if (!n) return null;
  const has = (c.kids.get(n.id) || []).length > 0;
  return html`<span class="tbtns">
    <button class="tmore pen" title=${t("common.actions")} onClick=${(e) => { e.stopPropagation(); setOpen(!open); }} aria-label=${t("common.actions")} aria-haspopup="menu" aria-expanded=${open ? "true" : "false"} dangerouslySetInnerHTML=${{ __html: ui.menuSvg }}></button>
    ${open ? html`<${TreeMenu} n=${n} c=${c} has=${has} list=${true} close=${() => setOpen(false)} />` : null}
  </span>`;
}
function treeMenuInto(box, id) {
  if (html) window.preact.render(html`<${TreeMenuButton} id=${id} />`, box);
}
function treeMount(box, roots) {
  treeMenuHooks();
  treeMounts.set(box, roots);
  if (html && treeData) window.preact.render(html`<${TreeView} data=${treeData} roots=${roots} bare=${true} />`, box);
}
function treeRedrawMounted() {
  for (const [box, roots] of treeMounts) {
    if (!box.isConnected) { treeMounts.delete(box); continue; }
    if (html && treeData) window.preact.render(html`<${TreeView} data=${treeData} roots=${roots} bare=${true} />`, box);
  }
}
// The start screen's 置く場所 (the deployment notes 段4): the folders, each
// with the trees put in it and their open items, then the trees in no
// folder -- {value: "f:<folder>" | "n:<node>", label, depth}. An option
// holds no icon: a folder is its name alone, a tree item begins with ・.
function treePlaceOptions() {
  const out = [];
  const c = treeData && !treeData.unavailable ? treeContext(treeData) : null;
  const items = (n, depth) => {
    if (c.isDone(n)) return;
    out.push({ value: "n:" + n.id, label: "・" + treeTitleText(n), depth, node: true });
    for (const k of c.kids.get(n.id) || []) items(k, depth + 1);
  };
  const roots = (folder, depth) => {
    if (!c) return;
    for (const n of c.kids.get(null) || []) {
      if (treePlaceOf(n) !== folder || c.isDone(n)) continue;
      out.push({ value: "n:" + n.id, label: "・" + treeTitleText(n), depth, node: true });
      for (const k of c.kids.get(n.id) || []) items(k, depth + 1);
    }
  };
  const folders = (pid, depth) => {
    for (const f of folderDoc.folders.filter((x) => (x.parent || null) === pid && !x.archived && !window.aizaExt.folder(x.id))) {
      out.push({ value: "f:" + f.id, label: f.name, depth });
      folders(f.id, depth + 1);
      roots(f.id, depth + 1);
    }
  };
  folders(null, 0);
  roots(null, 0);
  return out;
}
function treeNodeById(id) { return treeData && treeData.nodes ? treeData.nodes.find((n) => n.id === id) || null : null; }
// 会議 (meet.js with meet-pages.js) read when first used (the deployment notes, 2026-12-06): when the tree
// finds a live or planned meeting to show over it, or one is opened or presented. meet.js puts its
// own ui.meet in place of this one (Object.assign onto the same object).
{
  const meetRead = () => ui.load("meet-pages").then(() => ui.load("meet"));
  const stand = {
    async refresh() {
      let ms;
      try { ms = (await api("/meetings")).meetings || []; } catch (e) { return; }
      if (!ms.some((m) => m.state === "live" || m.state === "planned")) {
        const bar = document.getElementById("meet-bar");
        if (bar) bar.hidden = true;
        return;
      }
      // A failed read (the network) is asked again at the next refresh; not an error to report.
      try { await meetRead(); } catch (e) { return; }
      if (ui.meet.refresh !== stand.refresh) return ui.meet.refresh();
    },
    present: (id) => meetRead().then(() => ui.meet.present(id), (e) => ui.toast(e.message, { error: true })),
    open: (id) => meetRead().then(() => ui.meet.open(id), (e) => ui.toast(e.message, { error: true })),
    list: () => [],
  };
  ui.meet = Object.assign(ui.meet || {}, stand);
}
ui.trees = Object.assign(ui.trees || {}, {
  pickLook: treePickLook, pickTap: treePickTap,
  ready: () => !!treeData && !treeData.unavailable,
  rerender: () => treeRerender(),
  load: () => { if (!treeData || Date.now() - treeAt > 20000) loadTree(); },
  rootsIn: treeRootsIn, sharedRoots: treeSharedRoots, mySharedRoots: treeMySharedRoots, doneRoots: treeDoneRoots, linked: treeLinkedSessions, mount: treeMount,
  filter: () => treeFilter, setFilter: (f) => { treeFilter = f; treeRerender(); },
  setTurnScope: (v) => { treeTurnScope = v; },   // 人の番: "me" (one's own) | "all" (anyone's)   // drawn by the setFilter / renderSessionList after it (also run at load)
  // A new tree, in a folder when one is given (＋ 🌳 with a folder selected).
  add: async (title, folder) => {
    try {
      const r = await api("/tree", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ op: "add", title }) });
      if (folder && r && r.node && r.node.id) await saveFolders([{ op: "tree_root", node: r.node.id, folder }]);
    } catch (e) { ui.toast(e.message, { error: true }); }
    loadTree();
  },
  node: (id) => treeNodeById(id),
  // a session's places in the tree, the one way (treeSessionPlaces), and its 🕘 list
  places: (sid, whose, data) => treeSessionPlaces(sid, whose, data),
  ensureHeld: (redraw) => treeLoadHeld(redraw !== false),
  heldList: (box, sid, whose) => treeSessionHeldList(box, sid, whose),
  // The teams this viewer is in ({lead, helpers}, the store's list), whatever their 担当 holds
  teams: () => (treeData && treeData.teams) || [],
  // the helpers of the items a session holds (as the tree draws them under it)
  // (also the item a chat holds as its 予定, links.plan: a 担当 whose branch is only planned still has its helpers, 2026-12-18)
  itemHelpers: (sid) => treeOpenItems().filter((n) => n.links && (n.links.session === sid || n.links.plan === sid))
    .flatMap((n) => treeShownHelpers(n, treeData.user).map((h) => h.session)),
  // one's sessions holding an open item of their own (drawn at that item, so not under another's ›)
  // (only when the row is seen there: a chat whose branch is not seen is in its lead's › instead, treePlan)
  holders: () => treePlanned.holders || new Set(treeOpenItems().filter((n) => n.links && n.links.session && (n.session_owner || n.owner) === treeData.user).map((n) => n.links.session)),
  plan: treePlan,
  // 発表の準備 (meet.js prepPage): the items shared with the lab this viewer sees
  // ...and one's own trial tree (試しの木, 2026-12-04): chosen for 発表の準備 and ▶ 練習, never shown in a meeting
  labNodes: () => (treeData && treeData.nodes ? treeData.nodes.filter((n) => n.visibility === "lab" || (n.owner === treeData.user && treeIsTrial(n))) : []),
  // 発表の形 (meet.js): who is looking, the tree again, a node's session link
  me: () => (treeData && treeData.user) || null,
  reload: () => loadTree(),
  sessionHref: (id) => { const n = treeNodeById(id); return n && treeData ? treeSessionHref(n, treeData.user) : null; },
  // 図の候補 (meet.js): the session linked on a node, whose it is, and whether
  // this viewer may open it (their own, or shared with them)
  sessionOf: (id) => {
    const n = treeNodeById(id);
    const sid = n && n.links && n.links.session;
    if (!sid || !treeData) return null;
    const owner = n.session_owner || n.owner;
    const mine = owner === treeData.user;
    return { sid, owner, mine, may: mine ? !n.session_gone : lastSessions.some((s) => s.id === sid && s.owner === owner) };
  },
  // 図と枝 (meet.js, 2026-12-03): the sessions that held a node before (担当・依頼, from n.held), and when
  heldOf: (id) => {
    const n = treeNodeById(id);
    if (!n || !treeData) return [];
    return (n.held || []).filter((h) => (h.role === "lead" || h.role === "handoff") && h.session && h.owner).map((h) => {
      const mine = h.owner === treeData.user;
      return { sid: h.session, owner: h.owner, mine, may: mine || lastSessions.some((s) => s.id === h.session && s.owner === h.owner) };
    });
  },
  title: (id) => { const n = treeNodeById(id); return n ? treeTitleText(n) : ""; },
  isRoot: (id) => { const n = treeNodeById(id); return !!n && !(n.parent && treeNodeById(n.parent)); },
  selStartCtx: (id) => { const n = treeNodeById(id); return n ? treeSelStartCtx(n) : null; },
  childPanel: (id, box, close) => { const n = treeNodeById(id); if (n && treeData) treeChildPanel(n, treeData.user, box, close); },
  setArrange: (on) => { treeArrange = !!on; if (!on && treeBand) treeBand.end(); treeRerender(); },
  linkSession: async (id, sess) => { const n = treeNodeById(id); if (n) { await treeLinkSession(n, sess); loadTree(); } },
  dropVerdict: (id, sess, lead) => treeDropVerdict(treeNodeById(id), sess, lead),
  freeToHelp: (sids, leadSid) => treeFreeToHelp(sids, leadSid),
  helpLead: async (id, sess) => { const n = treeNodeById(id); if (n && n.links && n.links.session) { await treeHelpLead(n, sess); loadTree(); } },
  release: async (sid) => {
    const me = treeData && treeData.user, c = treeContext(treeData);
    const places = treeSessionPlaces(sid, me);
    const items = places.leads.filter((n) => !c.isDone(n));
    const helping = places.helping.length > 0;
    if (!items.length && !helping) { ui.trees.loaded(); return; }
    const s = lastSessions.find((x) => x.id === sid);
    const q = items.length ? t("tree.release_lead_confirm", { s: s ? s.label : sid, items: items.map((n) => n.title).join("・") })
      : t("tree.release_helper_confirm", { s: s ? s.label : sid });
    if (!(await ui.confirm(q))) { ui.trees.loaded(); return; }
    if (await treeRelease(sid)) { loadTree(); if (typeof refreshSessions === "function") refreshSessions(); }
  },
  stuckDays: (n) => stuckDays(n),
  turns: () => treeTurns(), turnRows: (list, byId, me, withWho) => treeTurnRows(list, byId, me, withWho),
  placeOptions: treePlaceOptions,
  startCtx: (id) => { const n = treeNodeById(id); return n ? treeStartCtx(n) : null; },
  // 探す's 名前 (search.js, 2026-11-29): every item this viewer sees (own and
  // shared trees), with its path, whether it is done and whether its whole
  // tree is (then it is in the archive's finished trees).
  menuInto: (box, id) => treeMenuInto(box, id),
  nameItems: () => {
    if (!treeData || treeData.unavailable) return [];
    const c = treeContext(treeData);
    return (treeData.nodes || []).map((n) => {
      const path = [];
      let root = n;
      for (let p = n.parent && c.byId.get(n.parent), i = 0; p && i < 100; p = p.parent && c.byId.get(p.parent), i++) { path.unshift(treeTitleText(p)); root = p; }
      return { id: n.id, title: treeTitleText(n), path, done: c.isDone(n), rootDone: c.isDone(root),
               owner: n.owner !== treeData.user ? n.owner : null };
    });
  },
  jump: (id) => jumpToTreeNode(id),
});
// Everything the rows need, from the data as it is now.
function treeContext(data) {
  const me = data.user;
  const nodes = data.nodes || [];
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const kids = new Map();
  for (const n of nodes) {
    const p = n.parent && byId.has(n.parent) ? n.parent : null;
    if (!kids.has(p)) kids.set(p, []);
    kids.get(p).push(n);
  }
  // その他 (a split-up node's own work) comes last among its siblings.
  // Otherwise by order (set by dragging in ↕), else by when made.
  for (const list of kids.values()) list.sort((a, b) => (!!a.rest - !!b.rest) || treeKey(a) - treeKey(b));
  const now = Date.now() / 1000;
  // A node with children is done only by its state: a done ball from the
  // session on it says nothing of the work under it (2026-11-20, the user).
  const isDone = (n) => n.state === "done" || (!(kids.get(n.id) || []).length && !!n.ball && n.ball.kind === "done");
  const staleDays = (n) => { const from = !isDone(n) ? treeBallStillSince(n.ball, now) : null; return from ? Math.floor((now - from) / 86400) : 0; };
  const leaves = (n) => { const k = kids.get(n.id) || []; return k.length ? (ownOpen(n, k) ? [n] : []).concat(k.flatMap(leaves)) : [n]; };
  // A person's turn on a branch: its ball, or a chat that joined it asks (監査, 2026-12-24) -- whose they are.
  const personsOf = (n) => (n.ball && n.ball.kind === "person" ? [n.ball.who] : [])
    .concat((n.joined || []).filter((e) => !e.done_ts && e.ball && e.ball.kind === "person").map((e) => e.owner));
  const match = (n) => {
    if (treeFilter === "all") return true;
    const L = (kids.get(n.id) || []).length ? leaves(n) : [n];
    if (treeFilter === "you") return L.some((x) => !isDone(x) && personsOf(x).concat(issueWaiting(x)).some((w) => treeTurnScope === "all" || w === me));
    return true;
  };
  // A chat's 今の枝: of the branches it leads (links.session), the open one it took on last (linked_ts, the
  // aiza-tree link record), as treeSessionPlaces' lead does. Its row stands only there; the chat's other
  // branches carry a small mark (2026-12-18, the user).
  const curOf = new Map();
  for (const n of nodes) {
    const sid = n.links && n.links.session;
    if (!sid || isDone(n)) continue;
    const key = sid + "\n" + (n.session_owner || n.owner);
    const o = curOf.get(key), at = (x) => [x.linked_ts || x.created_ts || 0, x.created_ts || 0];
    if (!o || at(n)[0] > at(o)[0] || (at(n)[0] === at(o)[0] && at(n)[1] > at(o)[1])) curOf.set(key, n);
  }
  const curBranch = (n) => { const sid = n.links && n.links.session; return sid ? curOf.get(sid + "\n" + (n.session_owner || n.owner)) || null : null; };
  return { me, nodes, byId, kids, isDone, staleDays, leaves, match, curBranch, personsOf };
}
// The rows in the order shown, each top-level item and everything under it
// in a frame of its own (2026-11-20, the user).
const pkeyOf = (parent) => parent || "";
function treeLayout(c, roots) {
  const { kids, isDone, match } = c;
  const only = roots ? new Set(roots) : null;
  const groups = [];
  let sink = null;
  const frame = (key, cls) => { sink = { key, cls, items: [] }; groups.push(sink); };
  // The Toggle for finished branches (2026-12-24, the user): ON shows the finished ones right under n, one
  // level at a time; OFF is for n and everything under it. So it stands where n has finished branches of its
  // own (finished handoff leaves fold in their own row), or, with none, while a branch below has it ON.
  const doneOwn = (n) => (kids.get(n.id) || []).some((k) => isDone(k) && match(k)
    && !(k.links && k.links.handoff && !(kids.get(k.id) || []).length));
  const doneOnBelow = (n) => (kids.get(n.id) || []).some((k) => (treeShowDone.has(k.id) && doneOwn(k)) || doneOnBelow(k));
  const doneToggle = (n) => (doneOwn(n) ? (treeShowDone.has(n.id) ? "on" : "off") : doneOnBelow(n) ? "on" : null);
  const walk = (parent, d0) => {
    const all = kids.get(parent) || [];
    // Finished handoff branches (leaves) fold into one row per parent, and
    // only that row holds them (2026-12-05, the user): never in
    // doneRoots or hiddenDone; opened, drawn right after the row.
    const doneHand = all.filter((n) => n.links && n.links.handoff && isDone(n) && !(kids.get(n.id) || []).length);
    const handSet = new Set(doneHand);
    // Open branches no one holds (n.later, from /tree: no lead, its 予定's
    // session finished or gone, or 14 days still) fold into one 「予定 N 件」
    // row per parent, opened to show them (aiza-tree-grow G4, 2026-12-06). They
    // stay open: folding is only how they look.
    const laterKids = parent ? all.filter((n) => n.later && !isDone(n) && !handSet.has(n)) : [];
    const laterSet = new Set(laterKids);
    const showLater = treeLaterShown.has(pkeyOf(parent));
    // Finished kids stay in their sibling order, drawn only while the item's own Toggle is
    // pressed; otherwise hidden (2026-12-18, the user).
    const showDoneKids = !!parent && treeShowDone.has(parent);
    const doneKidSet = new Set(parent && !showDoneKids ? all.filter((n) => isDone(n) && !handSet.has(n)) : []);
    const pkey = parent || "";
    const showHand = treeHandoffsShown.has(pkey);
    // Finished trees (a root that is done) go under one foldable
    // "終了済み" row at the end, closed at first (2026-11-20, the user).
    // (仕事's tree: one folder's roots, the finished ones kept with them --
    // the list's 🗄 アーカイブ holds those.)
    const doneRoots = parent || only ? [] : all.filter((n) => isDone(n) && match(n) && !handSet.has(n));
    const one = (n, inHand, depth = d0) => {
      if (!parent && only && !only.has(n.id)) return;
      if (!match(n)) return;
      if (depth === 0 && !inHand) frame(n.id, isDone(n) ? "done" : "");
      const has = (kids.get(n.id) || []).length > 0;
      const open = !treeClosed.has(n.id);
      // > closed, V open (shadcn's ChevronRight / ChevronDown); finished kids behind their own row.
      const mode = open ? "open" : "closed";
      sink.items.push({ kind: "node", key: n.id, n, depth, has, mode, doneToggle: doneToggle(n) });
      if (has && open) walk(n.id, depth + 1);
    };
    for (const n of all) if (!doneRoots.includes(n) && !handSet.has(n) && !laterSet.has(n) && !doneKidSet.has(n)) one(n);
    const shownLater = laterKids.filter(match);
    if (shownLater.length) {
      sink.items.push({ kind: "later", key: "l:" + pkey, depth: d0, pkey, show: showLater, count: shownLater.length });
      if (showLater) for (const n of shownLater) one(n, false, d0 + 1);   // under its row, with a line as any children (2026-12-24, the user)
    }
    const shownHand = doneHand.filter((n) => match(n) && (parent || !only || only.has(n.id)));
    if (shownHand.length) {
      if (d0 === 0) frame("hand:", "");
      sink.items.push({ kind: "hand", key: "h:" + pkey, depth: d0, pkey, show: showHand, count: shownHand.length });
      if (showHand) for (const n of shownHand) one(n, true);
    }
    if (doneRoots.length) {
      frame("done-fold", "done-fold-group");
      sink.items.push({ kind: "doneFold", key: "df", depth: d0, count: doneRoots.length });
      if (treeDoneShown) for (const n of doneRoots) one(n);
    }
  };
  // 『この枝から見る』 (2026-12-16): only that branch, as a top-level item (a deep tree, entered).
  const from = treeFrom && c.byId.get(treeFrom);
  if (from) {
    const root = treeRootOf(c, from);
    if (only && !only.has(root.id)) return groups;   // another folder's tree: not drawn there
    frame(from.id, isDone(from) ? "done" : "");
    const has = (kids.get(from.id) || []).length > 0, open = !treeClosed.has(from.id);
    const mode = open ? "open" : "closed";
    sink.items.push({ kind: "node", key: from.id, n: from, depth: 0, has, mode, doneToggle: doneToggle(from) });
    if (has && open) walk(from.id, 1);
    return groups;
  }
  walk(null, 0);
  return groups;
}
function treeChevron(mode) {
  return TIco.icv(mode === "open" ? TIco.ICON.foldOpen : TIco.ICON.foldClosed, "", undefined, "tchev");
}
function treeRootOf(c, n) {
  for (let i = 0; i < 1000 && n.parent && c.byId.has(n.parent); i++) n = c.byId.get(n.parent);
  return n;
}
// The way down to the branch the tree is drawn from: ↑ one level, 🌳 全体, then each item above it.
function TreePath({ c }) {
  const from = treeFrom && c.byId.get(treeFrom);
  if (!from) return null;
  const way = [from];
  for (let n = from, i = 0; i < 1000 && n.parent && c.byId.has(n.parent); i++) { n = c.byId.get(n.parent); way.unshift(n); }
  const go = (id) => (e) => { e.stopPropagation(); treeFrom = id; treeRerender(); };
  const up = way.length > 1 ? way[way.length - 2].id : null;
  return html`<nav class="tree-path" aria-label=${t("tree.view_from_here")}>
    <button class="tpath-up" title=${t("tree.view_up")} aria-label=${t("tree.view_up")} onClick=${go(up)}>${TIco.label("↑")}</button>
    <button class="tpath-step" onClick=${go(null)}>${t("tree.view_whole")}</button>
    ${way.map((n, i) => html`<span key=${n.id} class="tpath-sep" aria-hidden="true">›</span>${i === way.length - 1
      ? html`<span class="tpath-step tpath-here" aria-current="location">${treeTitleShown(n)}</span>`
      : html`<button class="tpath-step" onClick=${go(n.id)}>${treeTitleShown(n)}</button>`}`)}
  </nav>`;
}
function treeTitleText(n) {
  if (n.rest && n.title === "その他") {
    // Whose leftover work it is (2026-11-20, the user): the session that held the node before it was split.
    const s = treeRestSession(n);
    return s ? t("tree.other_work_label", { label: s.label || s.id }) : t("tree.other_what_left_before_split");
  }
  const tr = n.tr && n.tr.title;
  // 🏠 a session's home (2026-12-15, aiza-tree home): where its new branches grow
  return (treeHomeMarked(n) ? "🏠 " : "") + (tr && !treeShowOrig.has(n.id) ? tr : n.title);
}
// Whether treeTitleText puts 🏠 before the title (not for その他, which has words of its own).
function treeHomeMarked(n) {
  return !(n.rest && n.title === "その他") && !!n.home_of && n.state !== "done" && !String(n.title).startsWith("🏠");
}
// A box a tree* helper builds into, once, when it is first drawn; Preact
// leaves what the helper put in it alone afterwards.
function DomPanel({ cls, build, after }) {
  const ref = PH.useRef(null);
  PH.useLayoutEffect(() => {
    const box = ref.current;
    build(box);
    if (after) after(box);
  }, []);
  return html`<div class=${cls} ref=${ref} onClick=${(e) => e.stopPropagation()}></div>`;
}
// roots: only these top-level items (仕事's tree: one folder's, the deployment notes
// 段4), drawn bare (no bar: 仕事's tree has its own at its top).
function TreeView({ data, roots, bare }) {
  const [menu, setMenu] = PH.useState(null);     // the node whose ⋯ is open
  const [adding, setAdding] = PH.useState(false); // ＋ 新しい仕事's line
  PH.useEffect(() => {
    const close = () => setMenu(null);
    treeMenuClosers.add(close);
    return () => treeMenuClosers.delete(close);
  });
  // From a session's 🌳: scroll to the node and mark it, once.
  PH.useLayoutEffect(() => {
    if (!treeFocus) return;
    const el = document.querySelector(".tnode.tfocus");
    if (el) { treeFocus = null; setTimeout(() => el.scrollIntoView({ block: "center" }), 0); }
  });
  const c = treeContext(data);
  const groups = treeLayout(c, roots);
  // 仕事's tree: an item's own session as a row right under it (2026-11-26,
  // the user) -- the list's row
  // (list.js, ui.trees.sessionRow), not in its folder any more.
  if (bare && ui.trees.sessionRow) {
    // Each of the viewer's sessions once, under the item it holds now (the
    // one it took on last); under the nearest item shown when a closed
    // branch hides that one (2026-11-27, the user).
    const shown = new Set();
    for (const g of groups) for (const it of g.items) if (it.kind === "node") shown.add(it.n.id);
    const cur = treeCurNodes(data, c);   // sid -> its open item taken on last
    // Hidden in a closed item: its title alone, one deeper than the closed
    // item (not the items between), and the lead session under it with a
    // 🤝 count instead of the helpers' rows; opening it shows them as before
    // (2026-11-27, the user).
    const under = new Map();   // shown item id -> [held item]
    const peek = new Map();    // shown (closed) item id -> [held item inside it]
    for (const n of cur.values()) {
      let x = n;
      for (let i = 0; x && !shown.has(x.id) && i < 1000; i++) x = x.parent ? c.byId.get(x.parent) : null;
      if (!x) continue;
      const m = x === n ? under : peek;
      // a helper or child whose branch is not seen is in its lead's › (treePlan), not drawn here
      if (m === peek && treePlanned.dependent.has(n.links.session)) continue;
      if (!m.has(x.id)) m.set(x.id, []);
      m.get(x.id).push(n);
    }
    const drawnSid = new Set();   // a chat's row once, under its 今の枝 (or the nearest item shown)
    for (const g of groups) {
      g.items = g.items.flatMap((it) => {
        if (it.kind !== "node" || !(under.has(it.n.id) || peek.has(it.n.id))) return [it];
        const out = [it];
        // A lead's helpers and children (aiza-spawn) under it, a step in, only while its row's › (on its
        // description line, list.js ui.rel) is open (2026-12-16, the user);
        // the session's own row only under a closed item, not its branch's title (2026-12-15).
        // what › counts is what it opens: list.js ui.rel.kids, one rule for both (2026-12-16, the user).
        // A lead no longer shown (archived) leaves its item's helpers at the item, as before.
        const lead = (n) => {
          const sid = n.links.session;
          const rel = ui.rel ? ui.rel.kids({ id: sid }) : { helpers: [], children: [] };
          if (ui.trees.sessionVisible && !ui.trees.sessionVisible(sid)) {
            return treeShownHelpers(n, c.me).map((h) => ({ kind: "session", key: "h:" + n.id + ":" + h.session, sid: h.session, depth: it.depth + 1, role: "helper", node: n.id }));
          }
          const open = ui.rel && ui.rel.isOpen(sid);
          const kids = open ? [...rel.helpers.map((k) => [k, "helper"]), ...rel.children.map((k) => [k, "child"])] : [];
          return [{ kind: "session", key: "s:" + n.id, sid, depth: it.depth + 1, role: rel.helpers.length ? "lead" : null, helpers: rel.helpers.length, node: n.id },
            ...kids.map(([k, role]) => ({ kind: "session", key: "h:" + n.id + ":" + k, sid: k, depth: it.depth + 2, role, node: n.id }))];
        };
        const held = [...(under.get(it.n.id) || []), ...(peek.get(it.n.id) || [])];
        // A closed item shows only the top leads: a chat that is another's helper or child (even with a branch
        // of its own in there) is folded into that lead's › (2026-12-18, the user), the list's nesting. A lead
        // that is not shown (archived) leaves its helpers as rows, as before.
        const nested = new Set();
        if (it.mode === "closed" && ui.rel) {
          for (const n of held) {
            const sid = n.links.session;
            if (ui.trees.sessionVisible && !ui.trees.sessionVisible(sid)) continue;
            const r = ui.rel.kids({ id: sid });
            for (const k of [...r.helpers, ...r.children]) nested.add(k);
          }
        }
        for (const n of held) {
          if (nested.has(n.links.session)) continue;
          const block = lead(n);
          if (block.length && drawnSid.has(block[0].sid)) continue;   // already drawn under its 今の枝
          if (block.length) drawnSid.add(block[0].sid);
          out.push(...block);
        }
        return out;
      });
    }
  }
  if (menu && !c.byId.has(menu)) setTimeout(() => setMenu(null), 0);
  const filters = [["all", t("common.all")], ["you", "🙋 " + t("common.turn")]];
  const item = (it) => {
    if (it.kind === "node") return html`<${TreeRow} key=${it.key} it=${it} c=${c} open=${menu === it.n.id} setMenu=${setMenu} list=${!!bare} />`;
    if (it.kind === "session") return html`<${TreeSessionRow} key=${it.key} sid=${it.sid} depth=${it.depth} role=${it.role} helpers=${it.helpers} fold=${it.fold} node=${it.node} />`;
    const st = { "--d": it.depth };
    if (it.kind === "later") {
      const flip = () => { it.show ? treeLaterShown.delete(it.pkey) : treeLaterShown.add(it.pkey); treeRerender(); };
      return html`
        <div key=${it.key} class="tnode later-fold" style=${st}>
          <button class="tog" onClick=${flip}>${TIco.label(it.show ? "▼" : "▶")}</button>
          <span class="tvis" onClick=${flip}>${TIco.label((it.show ? "" : "🗓 ") + t("tree.n_later", { n: it.count }) + (it.show ? t("tree.fold") : ""))}</span>
        </div>`;
    }
    if (it.kind === "hand") {
      const flip = () => { it.show ? treeHandoffsShown.delete(it.pkey) : treeHandoffsShown.add(it.pkey); treeRerender(); };
      return html`
        <div key=${it.key} class="tnode done handoff-fold" style=${st}>
          <button class="tog" onClick=${flip}>${TIco.label(it.show ? "▼" : "▶")}</button>
          <span class="tvis" onClick=${flip}>${TIco.label((it.show ? "" : "🔁 ") + t("tree.n_finished_handoffs", { n: it.count }) + (it.show ? t("tree.fold") : ""))}</span>
        </div>`;
    }
    const flip = () => {
      treeDoneShown = !treeDoneShown;
      try { localStorage.setItem("aiza-tree-done-shown", treeDoneShown ? "1" : ""); } catch (e) {}
      treeRerender();
    };
    return html`
      <div key=${it.key} class="tnode done done-fold" style=${st}>
        <button class="tog" onClick=${flip}>${TIco.label(treeDoneShown ? "▼" : "▶")}</button>
        <span class="tt" onClick=${flip}>${TIco.label("✓ " + t("tree.finished_n", { n: it.count }))}</span>
      </div>`;
  };
  // What is under an item hangs from a thin line at its left, as a sidebar's nested list (2026-12-16, the
  // user), in place of the frames below.
  // An item with what is under it in a frame (2026-11-27, the user): the frames nest a little to the left and
  // share the right edge. The group's own frame is the outermost one.
  const selBox = (it) => it.kind === "node" && !!(ui.sel && ui.sel.is("node", it.n.id));
  const nest = (items) => {
    let i = 0;
    const walk = (d) => {
      const out = [];
      while (i < items.length && items[i].depth >= d) {
        const it = items[i++];
        const kids = i < items.length && items[i].depth > it.depth ? walk(it.depth + 1) : null;
        // The top too (2026-12-16, the user): a root's children hang from
        // the line under its chevron as any branch's do (SidebarMenuSub's border-l).
        if (!kids) out.push(item(it));
        else out.push(html`<div key=${"box:" + it.key} class=${"tbox" + (selBox(it) ? " tsel-box" : "")} style=${{ "--d": it.depth }}>${item(it)}<div class="tkids">${kids}</div></div>`);
      }
      return out;
    };
    return walk(Math.min(...items.map((it) => it.depth)));
  };
  // The selected item's whole frame is lit, not its row only: a root's
  // group, an open branch's box (2026-11-27, the user).
  const group = (g) => {
    const root = g.items.find((x) => x.kind === "node");
    const lit = root && g.items.length > 1 && selBox(root);
    return html`<div key=${g.key} class=${"tgroup" + (g.cls ? " " + g.cls : "") + (lit ? " tsel-box" : "")}>${nest(g.items)}</div>`;
  };
  if (bare) return groups.length || !treeFrom ? html`
    <${TreePath} c=${c} />
    <div class=${"tree grouped" + (treeArrange ? " arrange" : "")}>
      ${groups.map(group)}
    </div>` : null;
  return html`
    <div class="tree-bar">
      ${filters.map(([f, label]) => html`<button key=${f} class=${treeFilter === f ? "on" : ""} onClick=${() => { treeFilter = f; treeRerender(); }}>${TIco.label(label)}</button>`)}
      <button aria-expanded=${adding ? "true" : "false"} onClick=${() => setAdding(!adding)}>${TIco.label("＋ " + t("common.new_job"))}</button>
      <button class=${treeArrange ? "on" : ""} title=${t("tree.drag_change_order_siblings_or")}
        onClick=${() => { treeArrange = !treeArrange; if (!treeArrange && treeBand) treeBand.end(); treeRerender(); }}>${TIco.label("↕ " + t("common.arrange"))}</button>
    </div>
    ${treeArrange ? html`<div class="tarrange-row">
      <span class="what">${t("tree.drag_change_order_siblings_or")}</span>
      <button onClick=${() => { treeArrange = false; if (treeBand) treeBand.end(); treeRerender(); }}>${t("list.arrange_done")}</button>
    </div>` : null}
    ${adding ? html`<${DomPanel} key="tadd" cls="tadd" build=${(box) => {
      // A line under the bar (not the browser's prompt, 2026-11-23).
      const v = treeInput(box, t("tree.title_job"), "");
      treeAct(box, t("tree.add"), () => { if (v.value.trim()) { treeOp({ op: "add", title: v.value.trim(), title_typed: true }); v.value = ""; } }, v);
      v.focus();
    }} />` : null}
    <${TreePath} c=${c} />
    <div class=${"tree grouped" + (treeArrange ? " arrange" : "")}>
      ${groups.length
        ? groups.map(group)
        : html`<div class="empty">${t("tree.no_tree_yet_start_one")}</div>`}
    </div>`;
}
// The list's own row for a session (its dot, its ⋯, its drag), made again
// only when what it shows changes; nothing when it is not shown (stopped,
// archived, filtered out).
// A helper aiza-spawn made (its parent's child, talking to it by its own
// way) is told apart from a 🤝 one (2026-12-04): ⤵ 下の協力.
function treeIsSpawnChild(sid) {
  const s = lastSessions.find((x) => x.id === sid);
  return !!(s && s.spawned_by);
}
function TreeSessionRow({ sid, depth, role, helpers, fold, node }) {
  const ref = PH.useRef(null);
  const sig = ui.trees.sessionSig(sid);
  PH.useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;   // not drawn (its row hidden, below)
    el.textContent = "";
    const row = ui.trees.sessionRow(sid);
    if (!row) return;
    el.appendChild(row);
    // Its role in the item, not a line of its own above it (2026-12-16, the user): a small outline Badge at
    // the title's right; a closed item's lead's badge opens and closes its helpers (› / ⌄).
    // its role an icon before its name (list.js ui.rel.roleMark, 2026-12-16); its helpers open from › at its start
    if (role && ui.rel) ui.rel.roleMark(row, role === "lead" ? "lead" : role === "child" || treeIsSpawnChild(sid) ? "child" : "helper");
    else if (ui.rel && ui.rel.roleRow) ui.rel.roleRow(row, lastSessions.find((x) => x.id === sid));   // a branch's plain chat row: its own role (2026-12-18)
  }, [sig, role]);
  // A team's sessions say which is which (🧭 担当 / 🤝 協力) -- only with
  // the session's own row (none: hidden as stopped, archived, gone).
  if (ui.trees.sessionVisible && !ui.trees.sessionVisible(sid)) return null;
  return html`<div class="tsession-wrap" data-node=${node} data-sid=${sid}>
    <div class="tsession" style=${{ "--d": depth }} ref=${ref}></div></div>`;
}
function TreeRow({ it, c, open, setMenu, list }) {
  const { n, depth, has, mode } = it;
  // A tree's root shows 🌳, its ▶ small at the lower right as a folder's
  // (2026-11-27, the user).
  const root = !n.parent || !c.byId.has(n.parent);
  // ▼ the open ones, ▽ everything (2026-11-27, the user).
  // ▶ as a small chevron (SidebarMenu's, lucide's chevron-right), turned down when open; ▽ (all, finished too)
  // a double one (2026-12-16).
  const sym = treeChevron(mode);
  // A root shared with no one: 🔒 at its 🌳's lower left, instead of saying
  // 座の中 on the shared ones (2026-11-27, the user).
  const unshared = root && n.visibility !== "lab" && !(n.members || []).length;
  const { me, kids, isDone, leaves, staleDays, personsOf } = c;
  const done = isDone(n);
  // The whole row opens and closes it, but not its links and buttons
  // (the user); ▽ → ▼ (finished
  // branches) only from the mark itself (2026-11-20, the user).
  const cycle = (e) => {
    if (e) e.stopPropagation();
    if (mode === "closed") treeClosed.delete(n.id);
    else treeClosed.add(n.id);
    treeSaveOpen(); treeRerender();
  };
  // A tap opens and closes it (2026-11-28: no selected row since the top
  // row's ＋ went into the ⋯).
  const selected = false;
  const rowClick = (e) => {
    if (treePicking()) return;      // a tap picks (treeRowPress)
    if (e.target.closest("a, button, input, select, textarea, .tmenu, .tbtns, .tdesc")) return;
    if (!has) return;
    if (mode === "closed") treeClosed.delete(n.id);
    else treeClosed.add(n.id);
    treeSaveOpen(); treeRerender();
  };
  // The Toggle for finished branches: ON for this item only, OFF for it and everything under it (treeLayout's doneToggle).
  const flipDone = (e) => {
    e.stopPropagation();
    if (it.doneToggle === "on") (function off(x) { treeShowDone.delete(x.id); for (const k of c.kids.get(x.id) || []) off(k); })(n);
    else treeShowDone.add(n.id);
    treeSaveOpen(); treeRerender();
  };
  // A root anyone may put in a folder of their own (its place is per user, 段4).
  const mine = n.owner === me || (n.members || []).includes(me);
  const movable = treeArrange && !n.rest && (mine || !(n.parent && c.byId.has(n.parent)));
  // A node one of this user's sessions works on: its title and its ball
  // both open that session (2026-11-15, the user). An item with branches: its title opens
  // and closes it; a leaf's title opens its session (or its issue).
  const href = treeSessionHref(n, me);
  const im = n.links && n.links.issue && /^([\w.-]+)\/([\w.-]+)#(\d+)$/.exec(n.links.issue);
  const ghref = im ? `https://github.com/${im[1]}/${im[2]}/issues/${im[3]}` : null;
  const tlink = !has && (href || ghref);
  const titleText = treeTitleShown(n);
  const title = tlink && href ? html`<a class="tt tlink" href=${href}>${titleText}</a>`
    : tlink ? html`<a class="tt" href=${ghref} target="_blank" rel="noopener">${titleText}</a>`
    : html`<span class="tt">${titleText}</span>`;
  const bits = [];
  if (has && ghref) bits.push(html`<a class="tvis" href=${ghref} target="_blank" rel="noopener">${n.links.issue} ${TIco.label("↗")}</a>`);
  if (n.rest && !done) {
    const rs = treeRestState(n);
    bits.push(html`<span class="tvis" title=${t("tree.where_session_holding_work_now")}>${rs.text}</span>`);
    if (rs.finished) bits.push(html`<span class="tstale">${t("tree.session_said_done_stopped_check")}</span>`);
  }
  if (n.tr && (n.tr.title || n.tr.ball)) {
    const orig = treeShowOrig.has(n.id);
    bits.push(html`<button type="button" class="ttr" title=${orig ? t("tree.show_translation") : t("tree.show_original")}
      onClick=${(e) => { e.preventDefault(); e.stopPropagation(); orig ? treeShowOrig.delete(n.id) : treeShowOrig.add(n.id); treeRerender(); }}>${orig ? t("tree.orig") : t("tree.translation_short")}</button>`);
  }
  if (n.links && n.links.repo) bits.push(html`<span class="tvis">GitHub ${n.links.repo}</span>`);
  // A shared root's Discord channel / its branch's thread (the deployment notes):
  // the store hands only a checked link, to who sees the node; checked again here.
  // Beside the ⋯ (2026-11-27, the user).
  const discord = n.discord && /^https:\/\/discord\.com\/channels\/\d+\/\d+$/.test(n.discord)
    ? html`<a class="tdiscord" href=${n.discord} target="_blank" rel="noopener" title=${t("tree.talk_on_discord")} aria-label=${t("tree.talk_on_discord")} onClick=${(e) => e.stopPropagation()}><i class="discord-logo" aria-hidden="true"></i></a>`
    : null;
  // A handoff branch's title is what it is about; to whom, beside it (2026-11-22).
  if (n.links && n.links.handoff && n.session_label && n.session_label !== n.title) bits.push(html`<span class="tvis">${TIco.label("→")} ${n.session_label}</span>`);
  // A desk report's session: where it is, as a link only (the deployment notes).
  if (n.links && n.links.ref) {
    const p = n.report_pos || {};
    const at = p.at ? new Date(p.at * 1000).toLocaleString() : "";
    const where = [at, p.events != null ? t("tree.chat_line_n", { n: p.events }) : "", p.conv_line != null ? t("tree.claude_log_line_n", { n: p.conv_line }) : ""].filter(Boolean).join(" · ");
    bits.push(html`<span class="tvis" title=${n.links.ref + (where ? "\n" + where : "")}>${TIco.label("📮")} ${n.links.ref.split("/").slice(0, 3).join(" · ")}${at ? " · " + at : ""}</span>`);
  }
  if (has) {
    const L = leaves(n);
    const cnt = (k) => L.filter((x) => !isDone(x) && (k === "person" ? personsOf(x).length : x.ball && x.ball.kind === k)).length;
    const parts = [t("tree.d_n_done", { d: L.filter(isDone).length, n: L.length })];
    for (const k of ["person", "ai", "sleep", "ext"]) if (cnt(k)) parts.push(`${BALL[k]}${cnt(k)}`);
    const sub = [];
    (function all(x) { sub.push(x); for (const k of kids.get(x.id) || []) all(k); })(n);
    const seen = new Set();
    let cost = 0, any = false;
    for (const x of sub) {
      const sid = x.links && x.links.session;
      if (!x.usage || x.usage.cost == null || seen.has(sid)) continue;
      seen.add(sid); cost += x.usage.cost; any = true;
    }
    if (any) parts.push("≈" + fmtCost(cost));
    bits.push(html`<span class="tsum">${TIco.label(parts.join("  "))}</span>`);
  }
  // A parent shows its own ball too when a session works on it.
  if ((!has && (n.ball || done)) || (has && n.ball && n.links && n.links.session && !done)) {
    const b = n.ball || { kind: "done" };
    const limit = !done && treeLimitBall(b);
    let txt = (!done && b.kind === "person" ? personMark(n) : limit ? "⏳" : BALL[done ? "done" : b.kind]) || "";
    if (!done && n.left) txt = "⏸ " + t("tree.left_behind_session_moved_on") + " · " + txt;
    if (!done && b.kind === "person") txt += " " + (b.who === me ? t("common.you") : b.who || "");
    if (!done && b.kind === "sleep" && b.until && !limit) txt += " " + fmtUntil(b.until);
    if (!done && ballText(n)) txt += " · " + ballText(n);
    const cls = `tball k-${done ? "done" : b.kind}${!done && ballText(n) ? "" : " whole"}`;
    bits.push(href ? html`<a class=${cls} href=${href}>${TIco.label(txt)}${"\u00a0›"}</a>` : html`<span class=${cls}>${TIco.label(txt)}</span>`);
  }
  // A 要判断 whose session has moved on or is archived: who it was, so the
  // ⋯'s 🕘 can ask it to fix (2026-11-29).
  if (!done && n.ball && n.ball.kind === "person") {
    const last = treeHeldLast(n, me);
    if (last) bits.push(html`<span class="tvis" title=${t("tree.held_last_title")}>${TIco.label("🕘")} ${treeHeldName(last, me)}</span>`);
  }
  if (n.kind === "issue" && n.issue) {
    const iss = n.issue, asks = n.asks || [];
    const parts = [t(ISSUE_STAGE[iss.stage] || "issue.stage_raise"), "⚖ " + iss.decider];
    if (asks.length) parts.push(t("issue.waiting_n_of_m", { n: asks.filter((a) => a.state === "waiting").length, m: asks.length }));
    if (iss.due) parts.push(t("issue.due", { d: new Date(iss.due * 1000).toLocaleDateString([], { month: "numeric", day: "numeric" }) }));
    if (iss.superseded_by) parts.push(t("issue.superseded"));
    if (iss.decision && iss.decision.check === "ai") parts.push(t("issue.ai_recorded"));
    bits.push(html`<button type="button" class="tissue" title=${t("issue.open")} onClick=${(e) => { e.stopPropagation(); openIssue(n.id); }}>${TIco.label("⚖️ " + parts.join(" · "))}</button>`);
  }
  if (!has && n.usage && n.usage.cost != null) bits.push(html`<span class="tsum" title=${t("tree.estimate_at_api_list_prices")}>≈${fmtCost(n.usage.cost)}</span>`);
  const days = staleDays(n);
  if (days >= 3) bits.push(html`<span class="tstale">${t("tree.stuck_n_days", { n: days })}</span>`);
  // 🧭 担当 and 🤝 協力 (the deployment notes): who leads it and who helps.
  // A session by its name when it is the viewer's, else by whose it is.
  const helpers = done ? [] : treeHelpers(n);
  if (helpers.length) {
    const lead = (n.session_owner || n.owner) === me ? (n.session_label || n.title) : t("tree.someones_session", { who: n.session_owner || n.owner });
    const names = helpers.map((h) => h.owner === me ? (h.label || h.session) : t("tree.someones_session", { who: h.owner }));
    bits.push(html`<span class="tvis tteam" title=${t("tree.lead_and_helpers")}>${TIco.label("🧭 " + lead + " · 🐝 " + names.join("・"))}</span>`);
  }
  // 加わった人 (2026-12-24, 決まり 5): the chats at work on this branch beside its 担当, each with its state
  // there; ✓ = it reported 済み (the 担当 closes the branch).
  const joined = done ? [] : (n.joined || []);
  if (joined.length) {
    const who = (e) => (e.owner === me ? (e.label || e.session) : t("tree.someones_session", { who: e.owner }));
    bits.push(html`<span class="tvis tteam tjoined" title=${t("tree.joined_title")}>${joined.map((e, i) => html`<span title=${(e.ball && e.ball.text) || ""}>${i ? " · " : ""}${TIco.label(`${HELD_ROLE[e.role] || "🐝"} ${who(e)} ${e.done_ts ? "✓" : BALL[e.ball && e.ball.kind] || "🤖"}`)}</span>`)}</span>`);
  }
  // The chat that holds this branch but works on another now: no row of its own here, a small mark that
  // jumps to its 今の枝 (2026-12-18).
  const curB = !done && c.curBranch ? c.curBranch(n) : null;
  if (curB && curB.id !== n.id && (n.session_owner || n.owner) === me) {
    bits.push(html`<button type="button" class="tvis tholder" title=${t("tree.chat_now_on", { t: curB.title })}
      onClick=${(e) => { e.stopPropagation(); jumpToTreeNode(curB.id); }}>${TIco.label("→ " + (n.session_label || n.title))}</button>`);
  }
  if (n.owner !== me) bits.push(html`<span class="tvis">${n.owner}</span>`);
  // ⠿ is wired once per row element (the drag itself is plain DOM code).
  const gripRef = (el) => { if (el && !el._treeDrag) { el._treeDrag = true; wireTreeDrag(el); } };
  const picking = treePicking() && treePickable(n), picked = treePicking() && treePicked.has(n.id);
  // 説明 (2026-12-15): under the title, two lines until tapped (a tap again folds it).
  const descText = n.desc && n.desc.text;
  const descOpen = treeDescOpen.has(n.id);
  if (n.desc && n.desc.more && (descOpen || !descText)) treeWantDesc(n.id).catch(() => {});
  const flipDesc = () => { descOpen ? treeDescOpen.delete(n.id) : treeDescOpen.add(n.id); treeRerender(); };
  const desc = descText ? html`<div class=${"tdesc" + (descOpen ? " open" : "")} role="button" tabindex="0"
      title=${descOpen ? t("tree.desc_fold") : t("tree.desc_unfold")} aria-expanded=${descOpen ? "true" : "false"}
      onClick=${(e) => { e.stopPropagation(); flipDesc(); }}
      onKeyDown=${(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); flipDesc(); } }}>${descText}</div>` : null;
  return html`
    <div class=${"tnode sidebar-menu-button" + (done ? " done" : "") + (n.id === treeFocus ? " tfocus" : "") + (has ? " tcan" : "") + (selected ? " tsel" : "") + (n.planned ? " tplanned" : "") + (picking ? " pick-on" : "") + (picked ? " picked" : "")}
      data-id=${n.id} data-active=${n.id === treeFocus || selected ? "true" : undefined} style=${{ "--d": depth }} onClick=${rowClick} ref=${treeRowPress} aria-pressed=${treePicking() ? (picked ? "true" : "false") : undefined}>
      ${picking ? html`<span class="pick-check" aria-hidden="true">${TIco.label(picked ? "☑" : "☐")}</span>` : null}
      ${treeArrange ? (movable
        ? html`<span class="tgrip" title=${t("common.drag_move")} ref=${gripRef}>${TIco.label("⠿")}</span>`
        : html`<span class="tgrip"></span>`) : null}
      <button class="tog" disabled=${!has} title=${has ? { closed: t("common.open"), open: t("common.close") }[mode] : ""}
        onClick=${has ? cycle : undefined}>${has ? sym : ""}</button>
      <div class="tmain">${root ? html`<span class="ticon">${TIco.label("🌳")}${unshared ? html`<span class="flock" title=${t("tree.shared_with_no_one")}>${TIco.label("🔒")}</span>` : null}</span>` : null}${title}${bits}${desc}</div>
      <span class="tbtns item-actions">
      ${it.doneToggle && mode === "open" ? html`<button type="button" class="tog done-toggle" aria-pressed=${it.doneToggle === "on" ? "true" : "false"} title=${t("tree.show_done_here")}
        aria-label=${t("tree.show_done_here")} onClick=${flipDone}>${TIco.icv(TIco.ICON.showDone, "▽")}</button>` : null}
        ${n.created_ts ? html`<span class="tdate" title=${treeDateFull(n.created_ts)}>${treeDateShort(n.created_ts)}</span>` : null}
        ${discord}
        <button class="tmore pen" title=${t("common.actions")} onClick=${(e) => { e.stopPropagation(); if (treePicking() && !treePicked.has(n.id)) treeBand.end(); setMenu(open ? null : n.id); }} aria-label=${t("common.actions")} aria-haspopup="menu" aria-expanded=${open ? "true" : "false"} dangerouslySetInnerHTML=${{ __html: ui.menuSvg }}></button>
        ${open ? html`<${TreeMenu} n=${n} c=${c} has=${has} list=${list} close=${() => setMenu(null)} />` : null}
      </span>
    </div>`;
}
// One ⋯ per row; its actions open in a balloon (2026-11-15, the user).
// An item that needs input opens under itself, in place of the browser's
// own prompt/confirm (2026-11-23, the user); one open at a time.
// 枝の状態をどこからでも切り替える (2026-12-17, the user): the state's label on a row (tree, 週の流れ) is a
// button that opens a menu of the states, the same change as the 番ごと page's (a session's /task; an
// item with no session of its own: its ball). an earlier task.
const TREE_STATES = [
  ["you:decide", "🙋", "common.needs"], ["you:check", "👀", "common.need_check"], ["you:hand", "✋", "common.need_hand"],
  ["snooze", "💤", "todo.snooze"], ["ai", "🤖", "tree.state_ai"], ["done", "✓", "common.mark_done"],
];
function treeStateKey(n, done) {
  const b = n.ball || {};
  if (done || b.kind === "done") return "done";
  if (b.kind === "person") return "you:" + (TREE_NEED_MARK[b.need] ? b.need : "decide");
  if (b.kind === "sleep") return "snooze";
  if (b.kind === "ai") return "ai";
  return "";
}
async function treeSetState(n, key, me) {
  const was = !!(treeData && treeData.nodes && n.state === "done");
  let until = null;
  if (key === "snooze") {
    const at9 = (d) => { d.setHours(9, 0, 0, 0); return d; };
    const tomorrow = at9(new Date(Date.now() + 86400000));
    const w = await ui.ask({ title: t("todo.snooze_until_when"), fields: [{ name: "when", type: "choice", value: String(+tomorrow),
      options: [{ value: String(+tomorrow), label: t("todo.tomorrow") }], custom: { type: "datetime", label: t("todo.or_pick_date_time") } }],
      ok: "💤 " + t("todo.snooze") });
    if (!w) return;
    const ms = Number(w.when);
    if (!Number.isFinite(ms) || ms <= Date.now()) { ui.toast(t("todo.could_not_read_date"), { error: true }); return; }
    until = ms / 1000;
  }
  const sid = n.links && n.links.session;
  const s = sid && (n.session_owner || n.owner) === me ? lastSessions.find((x) => x.id === sid && !x.owner) : null;
  try {
    if (s) {
      const body = key === "done" ? { state: "done" } : key === "snooze" ? { state: "snooze", until }
        : key === "ai" ? { state: "working" } : { state: "you", need: key.slice(4) };
      const before = s.task ? JSON.parse(JSON.stringify(s.task)) : null;
      const res = await api(`/sessions/${encodeURIComponent(s.id)}/task`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      s.task = res.task || undefined;
      if (was && key !== "done") await treeOp({ op: "update", id: n.id, state: "open" });
      await loadTree();
      if (key === "done") treeDoneNotice(n, async () => {
        const back = await api(`/sessions/${encodeURIComponent(s.id)}/task`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ restore: before }) });
        s.task = back.task || undefined;
        await loadTree();
      });
    } else if (key === "done") {
      if (!await treeOp({ op: "update", id: n.id, state: "done" })) return;
      treeDoneNotice(n, () => treeOp({ op: "update", id: n.id, state: "open" }));
    } else {
      const ball = key === "snooze" ? { kind: "sleep", until, text: "" } : key === "ai" ? { kind: "ai", text: "" }
        : { kind: "person", who: me, need: key.slice(4), text: "" };
      await treeOp(Object.assign({ op: "update", id: n.id, ball }, was ? { state: "open" } : {}));
    }
  } catch (e) { ui.toast(e.message, { error: true }); }
}
function TreeMenu({ n, c, has, close, list }) {
  const [panel, setPanel] = PH.useState(null);
  const ref = PH.useRef(null);
  // Placed on the screen itself (position: fixed) from the ⋯'s place:
  // below it, or above when that has more room, as high as the screen
  // leaves room for, scrolling inside when longer (2026-11-20 / 11-23, the
  // user). Once, when it opens.
  PH.useLayoutEffect(() => {
    const menu = ref.current, more = menu.previousElementSibling;
    const r = more.getBoundingClientRect();
    const vh = window.visualViewport ? window.visualViewport.height : window.innerHeight;
    const bar = document.getElementById("voice-bar");
    const foot = bar && bar.offsetParent ? bar.getBoundingClientRect().height : 0;
    const below = vh - foot - r.bottom - 8, above = r.top - 8;
    const up = menu.scrollHeight + 8 > below && above > below;
    menu.classList.toggle("up", up);
    const right = Math.max(8, document.documentElement.clientWidth - r.right);
    menu.style.right = right + "px";
    menu.style.maxWidth = (document.documentElement.clientWidth - right - 8) + "px";
    if (up) menu.style.bottom = (window.innerHeight - r.top + 6) + "px";
    else menu.style.top = (r.bottom + 6) + "px";
    menu.style.maxHeight = Math.max(up ? above : below, 120) - 6 + "px";
  }, []);
  const many = treePickedMany(n);
  const items = many ? treeManyItems(c, close, panel, setPanel, () => ref.current)
    : treeMenuItems(n, c, has, close, panel, setPanel, () => ref.current, list);
  // When it was made, and closed (2026-12-05, the user): whole, here (one item's)
  const when = many ? "" : [n.created_ts ? t("tree.made_at", { at: treeDateFull(n.created_ts) }) : "",
                c.isDone(n) && n.done_ts ? t("tree.done_at", { at: treeDateFull(n.done_ts) }) : ""].filter(Boolean).join(" · ");
  return html`<div class="tmenu menu" ref=${ref} onClick=${(e) => e.stopPropagation()}>${when ? html`<p class="tmenu-when">${when}</p>` : null}${items}</div>`;
}
// A branch's day on its row (2026-12-05, the user): 今日・昨日・N日前 (to 6), else 12/3, another year 25/12/3.
function treeDateShort(ts) {
  if (!ts) return "";
  const d = new Date(ts * 1000), now = new Date();
  const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const ago = Math.round((day(now) - day(d)) / 86400000);
  if (ago <= 0) return t("tree.date_today");
  if (ago === 1) return t("tree.date_yesterday");
  if (ago <= 6) return t("tree.date_days_ago", { n: ago });
  const md = `${d.getMonth() + 1}/${d.getDate()}`;
  return d.getFullYear() === now.getFullYear() ? md : `${String(d.getFullYear()).slice(-2)}/${md}`;
}
function treeDateFull(ts) {
  const d = new Date(ts * 1000), p = (x) => String(x).padStart(2, "0");
  return `${d.getFullYear()}/${d.getMonth() + 1}/${d.getDate()} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
// ⋯'s items (its balloon). scroller(): the element a panel opening is
// scrolled into view in.
// 🤖 / 🤛 and 🌳 枝を作る are in the ⋯ in 仕事's list too again (2026-11-28,
// the user).
function treeMenuItems(n, c, has, close, panel, setPanel, scroller, list) {
  const me = c.me;
  const items = [];
  const mk = (key, label, fn) => items.push(html`<button key=${key} onClick=${(e) => { e.stopPropagation(); close(); fn(); }}>${TIco.label(label)}</button>`);
  const mkPanel = (key, label, build) => {
    const on = panel === key;
    items.push(html`<button key=${key} aria-expanded=${on ? "true" : "false"} onClick=${(e) => { e.stopPropagation(); setPanel(on ? null : key); }}>${TIco.label(label)}</button>`);
    if (on) items.push(html`<${DomPanel} key=${key + ":panel"} build=${(box) => build(box, close)} after=${(box) => {
      const f = box.querySelector("input:not([type=radio]), select");
      if (f) f.focus({ preventScroll: true });
      // Into view inside the menu only: a scroll of the tree would close it.
      const menu = scroller && scroller();
      if (!menu) return;
      const over = box.getBoundingClientRect().bottom - menu.getBoundingClientRect().bottom;
      if (over > 0) menu.scrollTop += over + 8;
    }} />`);
  };
  // ▶ one item for a new session or one there is (2026-11-23, the user).
  // ▶: the start screen with this item filled in (the deployment notes 段3). A
  // session there is already is dragged onto the item instead (2026-11-26,
  // the user).
  // 2026-12-02 (the user): 🤖 AI のセッションを作る,
  // the folder's words and icon, whether the session takes this item on or
  // goes under it (treeStartCtx decides as before).
  if (has && n.id !== treeFrom) mk("from", "🔍 " + t("tree.view_from_here"), () => { treeFrom = n.id; treeRerender(); });
  mk("start", "🤖 " + t("list.make_session"), () => { if (ui.madeFromMenu) ui.madeFromMenu(); ui.start.open(treeStartCtx(n)); });
  if (ui.chatWarm) ui.chatWarm();     // a ⋯ with 🤖 in it: a chat started ahead for it
  // What makes something comes first in every ⋯ (the deployment notes,
  // 2026-12-01, the user): ▶ above,
  // then 🌳 枝を作る and ⚖️ 論点を作る.
  // 🌳 枝を作る (＋ 子を足す until 2026-12-02; the folder's 🌳): by a title, or from a GitHub repository (2026-11-23, the
  // user).
  mkPanel("docs", "📖 " + t("docref.links"), (box) => treeDocLinks(box, n, me));
  mkPanel("child", "🌳 " + t("tree.make_branch"), (box, close) => treeChildPanel(n, me, box, close));
  mkPanel("newissue", "⚖️ " + t("issue.new"), (box, close) => {
    const title = treeInput(box, t("issue.new_title"), "");
    const decider = treeInput(box, t("issue.decider_placeholder"), me);
    treeAct(box, t("issue.make"), async () => {
      if (!title.value.trim()) { title.focus(); return; }
      close();
      try {
        const r = await api("/tree", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ op: "issue", action: "new", parent: n.id, title: title.value.trim(), decider: decider.value.trim() || me }) });
        await loadTree();
        if (r && r.node) openIssue(r.node.id);
      } catch (e) { ui.toast(e.message, { error: true }); }
    }, title);
  });
  // ⛓ opens over 仕事's views (the to-do page shows it; the deployment notes 段5).
  if (has) mk("chain", "⛓ " + t("tree.see_what_holds_up"), () => {
    if (!todoOn()) ui.tabs.show("work", "usage");
    setTodo({ view: "tree", chain: n.id });
  });
  const whoseS = n.links && n.links.session ? (n.session_owner || n.owner) : null;
  if (whoseS && whoseS !== me && treeSessionHref(n, me)) {
    // Plan stage 14: take someone's work on in a new session of one's own (undoable). Not ✍ 共同作業
    // by oneself (2026-12-08, the user's decision): co-working is only by the owner's share.
    mk("take", "🤛 " + t("tree.take_on_new_session_own"), () => ui.start.open(treeTakeCtx(n)));
  }
  if (n.taken && n.taken.by === me && n.taken.state === "taken") {
    mkPanel("untake", "↩ " + t("tree.undo_taking_on"), (box, close) => {
      treeNote(box, t("tree.session_made_stopped_archived_item"));
      // Asked first, as stopping and archiving are (36 of aiza-verbs B, 2026-12-05)
      treeAct(box, t("tree.undo"), async () => {
        close();
        if (!(await ui.confirm(t("tree.untake_confirm", { title: n.title }), { danger: true }))) return;
        treeOp({ op: "untake", id: n.id });
      });
    });
  }
  if (treeSessionHref(n, me)) {
    mkPanel("ref", "💬 " + t("tree.reference_session_copy"), (box) => {
      const whose = n.session_owner || n.owner;
      const s = { id: n.links.session, owner: whose === me ? null : whose, label: n.session_label || n.title };
      const token = sessionRefToken(s).trim();
      const field = treeInput(box, "", token);
      field.readOnly = true;
      const note = treeNote(box, t("tree.paste_into_chat_ai_can"));
      treeAct(box, t("tree.copy"), () => {
        (navigator.clipboard ? navigator.clipboard.writeText(token) : Promise.reject())
          .then(() => { note.textContent = t("tree.reference_copied_paste_into_chat"); })
          .catch(() => { field.select(); note.textContent = t("tree.paste_reference_into_chat"); });
      });
    });
  }
  // 📜 元のセッション (aiza-tree-grow G5, 2026-12-06): the session the work was
  // done in, for a branch put together from past work (aiza-tree split
  // --source) -- only shown, never held: as a 🕘 受け持ったセッション's row.
  const src = n.links && n.links.source;
  if (src) mkPanel("source", "📜 " + t("tree.source_session"), (box, close) => {
    const whose = n.source_owner || n.owner;
    const s = whose === me ? lastSessions.find((x) => x.id === src && !x.owner) : null;
    treeNote(box, whose === me ? (s && s.label) || src : t("tree.someones_session", { who: whose }));
    if (whose === me) box.appendChild(ui.jumpLink(ui.sessionHref({ id: src }), t("common.open"), { before: close }));   // a jump
  });
  // 📅 この週の流れ: a tree's root (2026-12-15, 週の流れ)
  if (!n.parent) mk("weekflow", "📅 " + t("tree.flow_this_tree"), () => showWeekFlow(n.id));
  const heldN = treeHeldCount(n);
  if (heldN) mkPanel("held", "🕘 " + t("tree.held_sessions", { n: heldN }), async (box, close) => { await treeLoadHeld(); treeHeldPanel(n, treeHeldList(n), me, box, close); });
  // 🧭 Take the 担当 off the item (2026-11-27, the user): the item stays as it is, the session goes back to its folder.
  if (n.links && n.links.session && (n.owner === me || (n.members || []).includes(me) || (n.session_owner || n.owner) === me)) {
    mk("unlead", "🧭 " + t("tree.take_lead_off"), async () => {
      if (!(await ui.confirm(t("tree.release_lead_confirm", { s: n.session_label || t("tree.someones_session", { who: n.session_owner || n.owner }), items: n.title }), { danger: true }))) return;
      const links = Object.assign({}, n.links);
      delete links.session;
      treeOp({ op: "update", id: n.id, links, ball: null });
    });
  }
  // 🤝 Stop one of the viewer's sessions helping here (its talkto link stays).
  for (const h of treeHelpers(n)) {
    if (h.owner !== me && (n.session_owner || n.owner) !== me) continue;
    const name = h.owner === me ? (h.label || h.session) : t("tree.someones_session", { who: h.owner });
    mk("unhelp:" + h.session, "🐝 " + t("tree.stop_helping", { s: name }), async () => {
      if ((await ui.confirm(t("tree.release_helper_confirm", { s: name }), { danger: true }))) treeOp({ op: "unhelp", session: h.session, owner: h.owner });
    });
  }
  // An extension's actions on the item's session, as in the session's own ⋯ (2026-12-04, the user;
  // list.js ui.sessionExt): one's own session only
  const ownS = n.links && n.links.session && (n.session_owner || n.owner) === me
    ? lastSessions.find((x) => x.id === n.links.session && !x.owner) : null;
  for (const [i, a] of ui.sessionExt.actions(ownS).entries()) {
    mk("ext:" + i, a.label, () => ui.sessionExt.run(a, ownS.archived ? async () => true : () => ui.sessionExt.archive(ownS)));
  }
  if (!n.parent) mkPanel("folder", "📁 " + t("tree.session_folder_2"), (box, close) => treeFolderPanel(n, box, close));
  // 論点 (the deployment notes): its place; or a new one under this item.
  if (n.kind === "issue") mk("issue", "⚖️ " + t("issue.open"), () => openIssue(n.id));
  // 発表の形 (the deployment notes): show what is under it in a lab meeting.
  if (n.visibility === "lab" && ui.meet) mk("meet", "🎤 " + t("meet.present"), () => ui.meet.present(n.id));
  // 状態を変える ›: the same choices as the label on the row
  if (n.owner === me || (n.members || []).includes(me)) mkPanel("state", "🔁 " + t("tree.change_state"), (box, close) => {
    const now = treeStateKey(n, c.isDone(n));
    box.setAttribute("role", "group");
    for (const [key, mark, tk] of TREE_STATES) {
      const b = document.createElement("button");
      b.type = "button"; b.setAttribute("role", "menuitemradio"); b.setAttribute("aria-checked", now === key ? "true" : "false");
      TIco.setLabel(b, mark + " " + t(tk) + (now === key ? "  ✓" : ""));
      b.addEventListener("click", (e) => { e.stopPropagation(); close(); if (now !== key) treeSetState(n, key, me); });
      box.appendChild(b);
    }
  });
  // ✓ has an 8-second 元に戻す, as the 番's ✓ (2026-12-04, #41 of the consistency list)
  mk("done", c.isDone(n) ? "↺ " + t("tree.reopen") : "✓ " + t("common.mark_done"), async () => {
    const wasDone = c.isDone(n);
    if (!await treeOp({ op: "update", id: n.id, state: wasDone ? "open" : "done" })) return;
    if (!wasDone) treeDoneNotice(n, () => treeOp({ op: "update", id: n.id, state: "open" }));
  });
  if (n.owner === me && n.links && n.links.repo) {
    mk("resync", "↻ " + t("tree.read_again_github"), async () => {
      try {
        const r = await api("/tree", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ op: "sync", id: n.id }) });
        showUndoToast(t("tree.updated_n", { n: r.changed }), false);
      } catch (e) { ui.toast(e.message, { error: true }); }
      loadTree();
    });
  }
  // 🧑‍🤝‍🧑 共有, or 共有(根で設定) below a shared root: that opens the
  // root's own settings (2026-11-23, the user).
  if (n.owner === me && n.follows) {
    let root = n;
    for (let i = 0; root && root.parent && i < 1000; i++) root = c.byId.get(root.parent) || null;
    mkPanel("share", "🧑‍🤝‍🧑 " + t("tree.sharing_set_at_root"), (box, close) => {
      if (!root || root === n) { treeNote(box, t("tree.root_not_found")); return; }
      treeNote(box, t("tree.settings_p_every_branch_below", { p: root.title }));
      if (root.owner === me) treeSharePanel(root, box, close);
      else treeNote(box, t("tree.only_roots_creator_u_can", { u: root.owner }));
    });
  } else if (n.owner === me) {
    mkPanel("share", "🧑‍🤝‍🧑 " + t("common.share"), (box, close) => treeSharePanel(n, box, close));
  }
  // 🗂 テーマにする (the deployment notes, 2026-12-10, the user): the branches the 担当's new ones
  // go under (the small model picks one). Not a root, その他, GitHub's or the desk's.
  if (n.parent && !n.rest && !n.desk && !n.report && !(n.links && (n.links.repo || n.links.issue))
      && (n.owner === me || (n.members || []).includes(me))) {
    mk("theme", "🗂 " + t(n.theme ? "tree.unmake_theme" : "tree.make_theme"), () => treeOp({ op: "update", id: n.id, theme: !n.theme }));
  }
  // ✎ 説明 (2026-12-15, the user): what it is, why, when it is done -- written or
  // rewritten by who wrote it or the tree's owner; the old text stays in the tree's history.
  if (!n.rest && treeCanDesc(n, c)) {
    mkPanel("desc", "✎ " + t(n.desc && (n.desc.text || n.desc.more) ? "tree.desc_edit" : "tree.desc_write"), async (box, close) => {
      if (n.desc && n.desc.more) {
        const wait = treeNote(box, t("common.loading"));
        try { await treeWantDesc(n.id); } catch (e) { wait.textContent = e.message; return; }
        n = treeNodeById(n.id) || n;
        if (n.desc && n.desc.more) return;
        wait.remove();
      }
      const v = treeDescField(box, (n.desc && n.desc.text) || "");
      const note = treeNote(box, "");
      treeAct(box, t("common.save"), async () => {
        const text = v.value.trim();
        if (!text) { v.focus(); return; }
        if (n.desc && text === n.desc.text) { close(); return; }
        try {
          await api("/tree", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ op: "desc", id: n.id, text }) });
          close(); treeDescOpen.add(n.id); loadTree();
        } catch (e) { note.textContent = treeDescError(e.message); note.className = "tdesc-err"; }
      });
    });
  }
  // Rename (2026-11-20, the user), at the bottom
  // (2026-11-23). Not その他 (named by the tree) nor a GitHub issue.
  if (!n.rest && !(n.links && n.links.issue) && (n.owner === me || (n.members || []).includes(me))) {
    mkPanel("rename", "🏷️ " + t("tree.rename"), (box, close) => {
      const v = treeInput(box, t("tree.new_title"), n.title);
      treeAct(box, t("common.rename_2"), () => {
        if (!v.value.trim() || v.value.trim() === n.title) return;
        close(); treeOp({ op: "update", id: n.id, title: v.value.trim(), title_typed: true });
      }, v);
    });
  }
  return items;
}
// 「N 件の項目」 (the deployment notes まとめて扱う): the ✎ of a picked item, for all of them, through the store's own
// update / remove (no new way in): ✓ 済み (one with open children left skipped, and said), ↩ 開き直す,
// 移す (to one place; or drag one of them), 🗑 消す (asked with the count). Then 「N 件に〜しました(失敗 M 件)」
// with 取り消す (Ctrl+Z too); what failed stays picked. What is for one item only is pale and says so.
function treePickedIds(c) {
  // in the tree's order (depth first, as drawn)
  const out = [];
  const walk = (p) => { for (const k of c.kids.get(p) || []) { if (treePicked.has(k.id)) out.push(k.id); walk(k.id); } };
  walk(null);
  return out;
}
const TREE_POST = (body) => api("/tree", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
async function treeEachDo(ids, fn) {
  const done = [], failed = [];
  for (const id of ids) {
    try { await fn(id); done.push(id); } catch (e) { failed.push(id); }
  }
  return { done, failed };
}
async function treeManyDone(what, r, undo, more) {
  const failed = r.failed.length;
  let text = failed ? t("tree.many_done_failed", { what, n: r.done.length, m: failed }) : t("tree.many_done", { what, n: r.done.length });
  if (more) text += " " + more;
  if (undo && r.done.length) {
    showUndoToast(text, async () => {
      const back = await treeEachDo(r.done, undo);
      await loadTree();
      showUndoToast(t("tree.many_undone", { what, n: back.done.length }), false);
    });
  } else ui.toast(text, failed ? { error: true } : undefined);
  treePickedLeft(r.failed);
  await loadTree();
}
async function treeDoneMany(c, ids) {
  const what = t("common.mark_done");
  const openKids = (id) => (c.kids.get(id) || []).some((k) => !c.isDone(k) && !treePicked.has(k.id));
  const todo = ids.filter((id) => { const n = c.byId.get(id); return n && !c.isDone(n) && !openKids(id); });
  const skipped = ids.filter((id) => { const n = c.byId.get(id); return n && !c.isDone(n) && openKids(id); });
  // the deepest first: a picked parent is closed after its picked children
  const r = await treeEachDo(todo.slice().reverse(), (id) => TREE_POST({ op: "update", id, state: "done" }));
  r.failed.push(...skipped);
  await treeManyDone(what, r, (id) => TREE_POST({ op: "update", id, state: "open" }),
                     skipped.length ? t("tree.many_done_skipped", { n: skipped.length }) : "");
}
async function treeReopenMany(c, ids) {
  const what = t("tree.reopen");
  const todo = ids.filter((id) => { const n = c.byId.get(id); return n && c.isDone(n); });
  const r = await treeEachDo(todo, (id) => TREE_POST({ op: "update", id, state: "open" }));
  await treeManyDone(what, r, (id) => TREE_POST({ op: "update", id, state: "done" }));
}
// Under one parent, in their order after its last child (or before `next` / after `prev` when given):
// the picked not under another picked one (those come along with it).
async function treeMoveManyTo(c, ids, parent, prev, next) {
  const under = (id) => { for (let p = c.byId.get(id) && c.byId.get(id).parent, i = 0; p && i < 1000; p = c.byId.get(p) && c.byId.get(p).parent, i++) if (ids.includes(p)) return true; return false; };
  const go = ids.filter((id) => !under(id) && id !== parent);
  if (!prev && !next) { const k = (c.kids.get(parent) || []).filter((x) => !x.rest && !go.includes(x.id)); prev = k[k.length - 1]; }
  const lo = prev ? treeKey(prev) : next ? treeKey(next) - go.length - 1 : Date.now() / 1000;
  const hi = next ? treeKey(next) : lo + go.length + 1;
  const was = new Map(go.map((id) => { const n = c.byId.get(id); return [id, { parent: n.parent && c.byId.has(n.parent) ? n.parent : null, order: treeKey(n) }]; }));
  const at = new Map(go.map((id, i) => [id, lo + (hi - lo) * (i + 1) / (go.length + 1)]));
  const r = await treeEachDo(go, (id) => {
    const body = { op: "update", id, order: at.get(id) };
    if (was.get(id).parent !== parent) body.parent = parent;
    return TREE_POST(body);
  });
  await treeManyDone(t("tree.many_move"), r, (id) => TREE_POST({ op: "update", id, parent: was.get(id).parent, order: was.get(id).order }));
}
async function treeMoveMany(c, ids) {
  const me = c.me;
  const picked = new Set(ids);
  const below = (n) => { for (let x = n, i = 0; x && i < 1000; x = x.parent ? c.byId.get(x.parent) : null, i++) if (picked.has(x.id)) return true; return false; };
  const options = [];
  const walk = (p, depth) => {
    for (const k of c.kids.get(p) || []) {
      if (below(k) || k.rest || c.isDone(k)) continue;
      if (k.owner === me || (k.members || []).includes(me)) options.push({ value: k.id, label: "\u00a0".repeat(depth * 2) + "・" + treeTitleText(k) });
      walk(k.id, depth + 1);
    }
  };
  walk(null, 0);
  if (!options.length) { ui.toast(t("tree.many_move_nowhere")); return; }
  const ans = await ui.ask({ title: t("tree.many_move_title", { n: ids.length }),
                             fields: [{ name: "to", type: "select", label: t("tree.many_move_to"), options, value: options[0].value }], ok: t("tree.many_move") });
  if (!ans || !ans.to) return;
  await treeMoveManyTo(c, ids, ans.to);
}
async function treeRemoveMany(c, ids) {
  if (!(await ui.confirm(t("tree.many_remove_confirm", { n: ids.length }), { danger: true }))) return;
  // the deepest first: a picked parent goes after its picked children
  const r = await treeEachDo(ids.slice().reverse(), (id) => TREE_POST({ op: "remove", id }));
  await treeManyDone(t("tree.many_remove"), r, null);
}
function treeManyItems(c, close, panel, setPanel, scroller) {
  const ids = treePickedIds(c);
  const items = [html`<p key="head" class="tmenu-when">${t("tree.many_items", { n: ids.length })}</p>`];
  const mk = (key, label, fn, cls) => items.push(html`<button key=${key} class=${cls || ""} onClick=${(e) => { e.stopPropagation(); close(); fn(); }}>${TIco.label(label)}</button>`);
  mk("done", "✓ " + t("common.mark_done"), () => treeDoneMany(c, ids));
  mk("reopen", "↩ " + t("tree.reopen"), () => treeReopenMany(c, ids));
  mk("move", "📦 " + t("tree.many_move"), () => treeMoveMany(c, ids));
  mk("remove", "🗑 " + t("tree.many_remove"), () => treeRemoveMany(c, ids), "danger");
  // for one item only: pale, and says so
  const one = (key, label) => items.push(html`<button key=${key} class="only-one" aria-disabled="true" title=${t("tree.only_one_item")}
    onClick=${(e) => { e.stopPropagation(); ui.toast(t("tree.only_one_item")); }}>${TIco.label(label)}</button>`);
  one("rename", "🏷️ " + t("tree.rename"));
  one("start", "🤖 " + t("list.make_session"));
  one("theme", "🗂 " + t("tree.make_theme"));
  return items;
}
// ＋ 🤖 AI on a selected item: 🤛 take on someone's work, else ▶ work on it.
function treeSelStartCtx(n) {
  const me = treeData && treeData.user;
  const whoseS = n.links && n.links.session ? (n.session_owner || n.owner) : null;
  return whoseS && whoseS !== me && treeSessionHref(n, me) ? treeTakeCtx(n) : treeStartCtx(n);
}
// 🌳 枝を作る: 題で足す | GitHub につなぐ (the latter while the node is
// one's own and tied to no repository or issue yet).
function treeChildPanel(n, me, box, close) {
  const canGh = n.owner === me && !(n.links && (n.links.repo || n.links.issue));
  const paneT = document.createElement("div"); paneT.className = "tpane";
  const paneG = document.createElement("div"); paneG.className = "tpane";
  let tT, tG;
  if (canGh) {
    const tabs = document.createElement("div");
    tabs.className = "ttabs tabs"; tabs.setAttribute("role", "tablist");
    tT = document.createElement("button"); tT.className = "tab-item"; tT.textContent = t("tree.title");
    tG = document.createElement("button"); tG.className = "tab-item"; tG.textContent = t("tree.link_github");
    tabs.append(tT, tG);
    box.appendChild(tabs);
  }
  box.append(paneT, paneG);
  const v = treeInput(paneT, t("tree.title_child"), "");
  // its 説明, if one is given (2026-12-15: a person may leave it out; an AI's aiza-tree split may not)
  const d = treeDescField(paneT, "");
  const dnote = treeNote(paneT, "");
  treeAct(paneT, t("tree.add"), async () => {
    if (!v.value.trim()) return;
    const body = { op: "add", parent: n.id, title: v.value.trim(), visibility: n.visibility, title_typed: true };
    if (d.value.trim()) body.desc = d.value.trim();
    try {
      await api("/tree", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      close(); loadTree();
    } catch (e) { dnote.textContent = treeDescError(e.message); dnote.className = "tdesc-err"; }
  }, v);
  paneG.hidden = true;
  if (!canGh) return;
  const r = treeInput(paneG, t("tree.repository_owner_name"), "");
  const note = treeNote(paneG, t("tree.issues_become_branches_under_parent"));
  treeAct(paneG, t("tree.link"), () => {
    const repo = r.value.trim();
    if (!/^[\w.-]+\/[\w.-]+$/.test(repo)) { note.textContent = t("tree.write_owner_name"); return; }
    close();
    treeOp({ op: "update", id: n.id, links: Object.assign({}, n.links || {}, { repo }) })
      .then(() => api("/tree", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ op: "sync", id: n.id }) }))
      .catch((e) => ui.toast(e.message, { error: true })).finally(loadTree);
  }, r);
  const show = (g) => {
    tT.classList.toggle("on", !g); tG.classList.toggle("on", g);
    paneT.hidden = g; paneG.hidden = !g;
  };
  tT.addEventListener("click", (e) => { e.stopPropagation(); show(false); });
  tG.addEventListener("click", (e) => { e.stopPropagation(); show(true); });
  show(false);
}
// The balloon stays where it was put on the screen: a click outside it, a
// scroll under it (not inside it), or a change of the width closes it.
// Hooked once.
function treeMenuHooks() {
  if (treeMenuScrollHooked) return;
  treeMenuScrollHooked = true;
  document.addEventListener("click", (e) => {
    if (e.target && e.target.closest && e.target.closest(".tmenu, .tmore")) return;
    treeMenuClose();
  });
  // Not while typing in it (2026-11-23, the user): on a phone the keyboard coming up resizes the
  // window and scrolls the field into view.
  const typingInMenu = () => { const a = document.activeElement; return !!(a && a.closest && a.closest(".tmenu") && a.matches("input, textarea, select")); };
  document.addEventListener("scroll", (e) => {
    if (e.target && e.target.closest && e.target.closest(".tmenu")) return;
    if (typingInMenu()) return;
    treeMenuClose();
  }, true);
  // ...and moved into what the keyboard leaves of the screen (2026-11-23,
  // the user): when the open
  // balloon with the field being typed in reaches outside the visible
  // part, it goes to the top of that part, as tall as it, and the field
  // is scrolled into sight inside it.
  const fitTyping = () => {
    if (!typingInMenu()) return;
    const a = document.activeElement, m = a.closest(".tmenu");
    const vv = window.visualViewport;
    const vt = vv ? vv.offsetTop : 0, vh = vv ? vv.height : window.innerHeight;
    const r = m.getBoundingClientRect();
    if (r.top >= vt && r.bottom <= vt + vh) return a.scrollIntoView({ block: "nearest" });
    m.classList.remove("up");
    m.style.bottom = "";
    m.style.top = (vt + 6) + "px";
    m.style.maxHeight = Math.max(vh - 12, 80) + "px";
    a.scrollIntoView({ block: "nearest" });
  };
  if (window.visualViewport) {
    window.visualViewport.addEventListener("resize", fitTyping);
    window.visualViewport.addEventListener("scroll", fitTyping);
  }
  document.addEventListener("focusin", (e) => {
    if (e.target && e.target.closest && e.target.closest(".tmenu")) setTimeout(fitTyping, 350);
  });
  let menuWidth = window.innerWidth;
  window.addEventListener("resize", () => {
    const w = window.innerWidth;
    if (w === menuWidth || typingInMenu()) { menuWidth = w; return; }
    menuWidth = w;
    treeMenuClose();
  });
}

function treeDoneNotice(n, undo) {
  showUndoToast(t("tree.marked_done_title", { title: n.title }), undo, () => {
    const current = treeNodeById(n.id);
    if (!current) return;
    const d = ui.dialog(t("docref.make_procedure"));
    treeDocLinks(d.body, current, treeData.user);
  });
}

function treeDocLinks(box, n, me) {
  const valid = (id) => typeof id === "string" &&
    /^[A-Za-z][A-Za-z0-9_-]{0,79}#[A-Za-z0-9][A-Za-z0-9_-]{0,79}$/.test(id);
  const editable = n.owner === me || (n.members || []).includes(me);
  const refs = n.doc_refs || [];
  box.replaceChildren();
  treeNote(box, t("docref.help"));
  const hint = document.createElement("p");
  hint.textContent = t("docref.note_hint");
  box.appendChild(hint);
  let busy = false;
  async function save(next) {
    if (busy) return;
    busy = true;
    try {
      if (await treeOp({op:"update", id:n.id, doc_refs:next, previous_refs:refs}))
        treeDocLinks(box, {...n, doc_refs:next}, me);
    } finally { busy = false; }
  }
  for (const ref of refs) {
    if (!valid(ref.id) || !["tooldoc","labdoc"].includes(ref.provider)) continue;
    const row = document.createElement("div");
    box.appendChild(row);
    const a = document.createElement("a");
    a.href = "/agents/docs#" + ref.provider + "=" + encodeURIComponent(ref.id);
    a.target = "_blank"; a.rel = "noopener noreferrer";
    a.textContent = ref.provider + " " + ref.id;
    row.appendChild(a);
    if (editable) treeAct(row, t("docref.remove"), () => save(refs.filter(x => x !== ref)));
  }
  if (!editable) return;
  treeNote(box, t("docref.visible"));
  const provider = document.createElement("select");
  provider.setAttribute("aria-label", t("docref.kind"));
  for (const [value, label] of [["tooldoc",t("docref.tooldoc")],["labdoc",t("docref.labdoc")]]) {
    const opt = document.createElement("option"); opt.value = value; opt.textContent = label;
    provider.appendChild(opt);
  }
  box.appendChild(provider);
  const field = treeInput(box, "topic#section", "");
  treeAct(box, t("docref.add"), () => {
    const id = field.value;
    if (!valid(id)) return ui.toast(t("docref.bad_id"), {error:true});
    if (refs.length >= 12 || refs.some(r => r.provider === provider.value && r.id === id))
      return ui.toast(t("docref.full"), {error:true});
    return save([...refs, {provider:provider.value, id}]);
  }, field);
}
