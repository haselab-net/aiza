// pops.js — the questions and notes of a page: AI座's (page.js: ui.confirm, ui.toast, the frame of
// ui.ask) and those of an extension's own page on another origin, which cannot load AI座's scripts
// and keeps a copy of this file (2026-12-05, aiza-model#ui-ops U8: the two had copies that drifted;
// the extension's tests keep its copy equal to this one: change both). No browser confirm/alert.
// It needs nothing else; the words (キャンセル・OK) come from the caller, the look from the
// page's CSS (style.css, or the other page's own).
//   aizaPops.open(kind, title) -> the frame (.aiza-pop > .box: .pop-head with ✕, .pop-body, .pop-err,
//                                 .pop-actions); close(el); button(text, cls)
//   aizaPops.confirm(text, {title, ok, cancel, danger}) -> Promise<true|false>. Esc, ✕ and a tap
//                                 outside are false; OK has the focus (Enter is OK), but a danger one (a red OK) starts on Cancel
//   aizaPops.toast(text, {error, detail, ms}) -> the element: at the bottom, a few seconds (an error
//                                 8); tapped, it opens whole (with its detail) and stays while open
// Where the notes go (2026-12-05, the user): above whatever sits at the bottom of the page
// (AVOID: the chat's input, the bottom bars, anything with data-toast-avoid), and above the on-screen
// keyboard (visualViewport's height and offsetTop), following them as they grow. Swiped sideways or
// up, a note goes away. When the page is scrolled by hand the notes step aside (faint, small, at the
// right); a tap brings them back. While notes are up, --toast-space on <html> is their height, and a
// scroller with data-toast-pad gets that much room at its bottom (its CSS adds the variable to its
// padding) so its last line can be scrolled above them; one that was at its bottom stays there.
"use strict";
(function () {
  let depth = 0;
  // A modal's behaviour, as Radix's Dialog/AlertDialog: the page behind is inert (focus stays in the
  // box), Tab wraps inside it, focus returns to where it came from when closed, Escape closes only
  // the topmost. modal(el, {onEscape}) is called by open() and by an extension page's own pop-ups.
  const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]):not([type=hidden]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
  let uid = 0;
  function topmost(el) {
    const all = document.querySelectorAll(".aiza-pop");
    return all.length ? all[all.length - 1] === el : true;
  }
  function modal(el, o = {}) {
    const box = el.querySelector(".box") || el;
    el._popFrom = document.activeElement;
    el._popInert = [];
    for (const n of document.body.children) {
      if (n === el || n.classList.contains("aiza-toasts") || n.inert || n.tagName === "SCRIPT") continue;
      n.inert = true; el._popInert.push(n);
    }
    el._popKey = (e) => {
      if (!el.isConnected || !topmost(el)) return;
      const esc = el._popEsc || o.onEscape;
      if (e.key === "Escape") { if (esc) { e.preventDefault(); e.stopPropagation(); esc(); } return; }
      if (e.key !== "Tab") return;
      const f = [...box.querySelectorAll(FOCUSABLE)].filter((x) => !x.hidden && x.offsetParent !== null);
      if (!f.length) { e.preventDefault(); return; }
      const first = f[0], last = f[f.length - 1], a = document.activeElement;
      if (e.shiftKey && (a === first || !box.contains(a))) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && (a === last || !box.contains(a))) { e.preventDefault(); first.focus(); }
    };
    document.addEventListener("keydown", el._popKey, true);
  }
  function release(el) {
    if (el._popKey) document.removeEventListener("keydown", el._popKey, true);
    for (const n of el._popInert || []) n.inert = false;
    // the page keeps some of those inert by itself (page.js's list and chat: syncDrawer): it puts them back
    if (el._popInert && el._popInert.length) window.dispatchEvent(new Event("aiza-pops-released"));
    el._popInert = null; el._popKey = null;
    const from = el._popFrom; el._popFrom = null;
    if (from && from.isConnected && typeof from.focus === "function" && !document.querySelector(".aiza-pop")) from.focus();
    else if (from && from.isConnected && typeof from.focus === "function") { const up = [...document.querySelectorAll(".aiza-pop")].pop(); if (up && up.contains(from)) from.focus(); }
  }
  function open(kind, title) {
    const el = document.createElement("div");
    el.className = `aiza-pop aiza-pop-${kind}`;
    el.style.zIndex = String(80 + depth++);
    el.innerHTML = `<div class="box" role="dialog" aria-modal="true"><div class="pop-head"><span></span>`
      + `<button type="button" class="close" aria-label="close">${window.aizaIcons.icHTML(window.aizaIcons.ICON.close, "✕")}</button></div><div class="pop-body"></div>`
      + `<p class="pop-err" hidden></p><div class="pop-actions"></div></div>`;
    window.aizaIcons.setLabel(el.querySelector(".pop-head span"), title || "");   // the words' marks as icons (icons.js)
    const id = `aiza-pop-t${++uid}`;
    el.querySelector(".pop-head span").id = id;
    el.querySelector(".box").setAttribute("aria-labelledby", id);
    // The error line is the fields' description (Input's aria-invalid + aria-describedby, as shadcn's Field):
    // shown, the fields are invalid (the red border and ring in CSS) until typed in again
    const err = el.querySelector(".pop-err");
    err.id = `aiza-pop-e${uid}`;
    err.setAttribute("role", "alert");
    const fields = () => el.querySelectorAll(".pop-body :is(input:not([type=checkbox], [type=radio]), textarea, select)");
    new MutationObserver(() => {
      for (const f of fields()) {
        if (err.hidden || !err.textContent) { f.removeAttribute("aria-invalid"); f.removeAttribute("aria-describedby"); }
        else { f.setAttribute("aria-invalid", "true"); f.setAttribute("aria-describedby", err.id); }
      }
    }).observe(err, { attributes: true, attributeFilter: ["hidden"], childList: true, characterData: true, subtree: true });
    el.addEventListener("input", (e) => { if (e.target.getAttribute && e.target.getAttribute("aria-invalid")) { e.target.removeAttribute("aria-invalid"); e.target.removeAttribute("aria-describedby"); } });
    document.body.appendChild(el);
    // the browser's top layer (popover="manual", as page.js's menus): above a ⋯ menu or tip that is itself in it,
    // which a z-index cannot beat (2026-12-18, the user)
    el.setAttribute("popover", "manual");
    el.style.cssText += ";width:100%;height:100%;max-width:none;max-height:none;margin:0;border:0;color:inherit";
    try { el.showPopover(); } catch (e) { /* no top layer: the z-index keeps it */ }
    modal(el);
    return el;
  }
  function close(el) { if (el.isConnected) { el.remove(); depth = Math.max(0, depth - 1); release(el); } }
  function button(text, cls) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = cls;
    window.aizaIcons.setLabel(b, text);
    return b;
  }
  const confirm = (text, o = {}) => new Promise((resolve) => {
    const el = open("confirm", o.title || "");
    const p = document.createElement("p");
    p.className = "pop-text";
    p.id = `aiza-pop-d${++uid}`;
    el.querySelector(".box").setAttribute("aria-describedby", p.id);
    if (!o.title) el.querySelector(".box").setAttribute("aria-labelledby", p.id);   // no title: the text names it
    p.textContent = text;
    el.querySelector(".pop-body").appendChild(p);
    const done = (v) => { close(el); resolve(v); };
    el._popEsc = () => done(false);
    const no = button(o.cancel || "Cancel", "pop-cancel");
    const ok = button(o.ok || "OK", o.danger ? "pop-danger" : "pop-ok");
    no.addEventListener("click", () => done(false));
    ok.addEventListener("click", () => done(true));
    el.querySelector(".pop-actions").append(no, ok);
    el.querySelector(".close").addEventListener("click", () => done(false));
    el.addEventListener("click", (e) => { if (e.target === el) done(false); });
    // an AlertDialog: a destructive question starts on Cancel (Enter does not do the harm), others on OK
    setTimeout(() => (o.danger ? no : ok).focus(), 0);
  });
  let toastBox = null;
  const AVOID = "#composer, #voice-bar, .pick-band.visible, #link-armed-banner.visible, [data-toast-avoid]";
  const watched = new WeakSet();
  let placeQueued = false;
  function schedulePlace() {
    if (placeQueued) return;
    placeQueued = true;
    requestAnimationFrame(() => { placeQueued = false; place(); });
  }
  const sizes = typeof ResizeObserver === "function" ? new ResizeObserver(schedulePlace) : null;
  function place() {
    if (!toastBox || !toastBox.isConnected) return;
    const vv = window.visualViewport;
    // the bottom of what can be seen: above the keyboard where it covers the page (iOS)
    const seen = vv ? vv.offsetTop + vv.height : window.innerHeight;
    let top = seen;
    for (const el of document.querySelectorAll(AVOID)) {
      if (toastBox.contains(el)) continue;
      if (sizes && !watched.has(el)) { watched.add(el); sizes.observe(el); }
      const r = el.getBoundingClientRect();
      // only what sits in the lower part of the screen and is shown
      if (r.height > 0 && r.width > 0 && r.top > seen * 0.4 && r.top < top) top = r.top;
    }
    toastBox.style.setProperty("--toast-bottom", `${Math.max(0, window.innerHeight - top) + 8}px`);
    pad();
  }
  // the room at the bottom of the scrollers (data-toast-pad) while notes are up
  let space = 0;
  function pad() {
    const h = toastBox && toastBox.isConnected && toastBox.children.length ? Math.ceil(toastBox.getBoundingClientRect().height) + 8 : 0;
    if (h === space) return;
    const grow = h > space;
    const ends = [...document.querySelectorAll("[data-toast-pad]")].map((el) => [el, el.scrollHeight - el.scrollTop - el.clientHeight < 4]);
    space = h;
    document.documentElement.style.setProperty("--toast-space", `${h}px`);
    // one that was at its bottom stays at its bottom (lifting its last line above the notes); when
    // the room goes, the browser keeps a scroller at its bottom by itself, so nothing jumps
    if (grow) for (const [el, atEnd] of ends) if (atEnd) el.scrollTop = el.scrollHeight;
  }
  function aside(on) { if (toastBox) toastBox.classList.toggle("aside", on); }
  function setup() {
    toastBox = document.createElement("div");
    toastBox.className = "aiza-toasts";
    document.body.appendChild(toastBox);
    if (sizes) sizes.observe(toastBox);
    // a note taken away by its caller (el.remove(), the undo's button): the room goes with it
    new MutationObserver(() => place()).observe(toastBox, { childList: true });
    if (setup.done) return;
    setup.done = true;
    const vv = window.visualViewport;
    if (vv) { vv.addEventListener("resize", place); vv.addEventListener("scroll", place); }
    window.addEventListener("resize", place);
    // an input that grows as it is typed in (the chat's, several lines): follow it
    document.addEventListener("input", () => { if (toastBox && toastBox.children.length) setTimeout(place, 0); }, true);
    // scrolled by hand (not by the page itself): step aside
    const byHand = (e) => { if (toastBox && toastBox.children.length && !toastBox.contains(e.target)) aside(true); };
    document.addEventListener("wheel", byHand, { passive: true, capture: true });
    document.addEventListener("touchmove", byHand, { passive: true, capture: true });
  }
  function gone(el) { el.remove(); if (toastBox && !toastBox.children.length) aside(false); place(); }
  // swiped sideways or up: gone. Returns true when the pointer's tap was a swipe (no click then)
  function swipe(el) {
    let start = null, swiped = false;
    el.addEventListener("pointerdown", (e) => { start = { x: e.clientX, y: e.clientY }; swiped = false; });
    el.addEventListener("pointermove", (e) => {
      if (!start) return;
      const dx = e.clientX - start.x, dy = Math.min(0, e.clientY - start.y);
      if (Math.abs(dx) > 8 || dy < -8) { swiped = true; el.style.transform = `translate(${dx}px, ${dy}px)`; el.style.opacity = String(Math.max(0.2, 1 - (Math.abs(dx) - dy) / 200)); }
    });
    const end = (e) => {
      if (!start) return;
      const dx = e.clientX - start.x, dy = e.clientY - start.y;
      start = null;
      if (Math.abs(dx) > 60 || dy < -40) gone(el);
      else { el.style.transform = ""; el.style.opacity = ""; }
    };
    el.addEventListener("pointerup", end);
    el.addEventListener("pointercancel", () => { start = null; el.style.transform = ""; el.style.opacity = ""; });
    return () => { const s = swiped; swiped = false; return s; };
  }
  function toast(text, o = {}) {
    if (!toastBox || !toastBox.isConnected) setup();
    aside(false);
    const el = document.createElement("div");
    el.className = "aiza-toast" + (o.error ? " error" : "");
    el.setAttribute("role", o.error ? "alert" : "status");
    const span = document.createElement("span");
    // the words with their marks as icons (✎ too, as the pen buttons' icon)
    if (window.aizaIcons) window.aizaIcons.setLabel(span, String(text)); else window.aizaI18n.fill(span, text);
    el.appendChild(span);
    // an error's mark before its words, as shadcn's Toaster (sonner.tsx: OctagonXIcon size-4); after them in the
    // DOM (the words stay the note's first span), before them on the screen (tw.css: order)
    if (o.error && window.aizaIcons) el.appendChild(window.aizaIcons.ic(window.aizaIcons.ICON.toastError));
    // A real button for the keyboard (shadcn's Toaster: a note is focusable): Tab reaches it, Enter or
    // Space opens/closes the note as a tap does, Escape puts it away. Seen only as the note's ring
    // (:focus-within). Its name is the note's words.
    const key = document.createElement("button");
    key.type = "button";
    key.className = "toast-key sr-only";
    key.setAttribute("aria-expanded", "false");
    key.setAttribute("aria-label", span.textContent);
    key.addEventListener("click", (e) => { e.stopPropagation(); el.click(); });
    key.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); gone(el); } });
    el.appendChild(key);
    // Keep the explanation readable until a tap, the next tip or leaving ⓘ.
    // A long explanation needs vertical swipes for scrolling.
    if (o.explanation) {
      el.classList.add("explanation");
      el.addEventListener("click", () => {
        if (toastBox.classList.contains("aside")) aside(false);
        else gone(el);
      });
      toastBox.appendChild(el);
      place();
      return el;
    }
    const ms = o.ms || (o.error ? 8000 : 4000);
    let timer = setTimeout(() => gone(el), ms);
    // while pointed at or focused, the note stays (Radix Toast pauses its timer); then a short while
    const hold = () => clearTimeout(timer);
    const release = () => { clearTimeout(timer); if (!el.classList.contains("open") && el.isConnected) timer = setTimeout(() => gone(el), 2000); };
    el.addEventListener("pointerenter", (e) => { if (e.pointerType === "mouse") hold(); });
    el.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") release(); });
    el.addEventListener("focusin", hold);
    el.addEventListener("focusout", (e) => { if (!el.contains(e.relatedTarget)) release(); });
    const wasSwipe = swipe(el);
    el.addEventListener("click", (e) => {
      if (wasSwipe()) return;
      if (toastBox.classList.contains("aside")) { aside(false); return; }   // a tap brings them back first
      if (e.target.closest("button:not(.toast-key)")) return;   // a button in the note (取り消す) does its own thing
      if (el.classList.toggle("open")) {
        key.setAttribute("aria-expanded", "true");
        clearTimeout(timer);
        if (o.detail && !el.querySelector(".detail")) {
          const d = document.createElement("pre");
          d.className = "detail";
          d.textContent = String(o.detail);
          el.appendChild(d);
        }
      } else { key.setAttribute("aria-expanded", "false"); timer = setTimeout(() => gone(el), 2000); }
      place();
    });
    toastBox.appendChild(el);
    place();
    return el;
  }
  window.aizaPops = { open, close, button, confirm, toast, modal, release };
})();
