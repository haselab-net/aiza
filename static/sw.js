// Minimal service worker: exists mainly so the browser considers this a
// installable PWA (required by most browsers alongside the manifest) and so
// we have a place to receive Web Push events. No offline caching -- this is
// a live control panel, not a static site.

// The page's base ("" or a demo seat's "/r/<seat>", the deployment notes): the
// scope this worker was registered for, without its last "/".
const BASE = new URL(self.registration.scope).pathname.replace(/\/$/, "");

// A notification's "resets 9:30am (UTC)" in this device's zone
// (the deployment notes). Next to this file; a page without it shows the text as is.
try { importScripts("localtime.js"); } catch (e) { /* older deployment */ }
function localTime(text) {
  try { return self.aizaLocalTime ? self.aizaLocalTime.localize(text) : text; } catch (e) { return text; }
}

self.addEventListener("install", (event) => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("push", (event) => {
  let payload = { session_id: null, message: "New activity" };
  try {
    payload = event.data.json();
  } catch (e) {
    // ignore malformed payloads
  }
  // Taking back a push about a turn that is no longer the user's, or was
  // already looked at (the deployment notes): close it, show nothing. Chrome may
  // then put up its own "updated in the background" notice now and then;
  // the user would rather have that than a stale one.
  if (typeof payload.close === "string") {
    event.waitUntil(
      self.registration.getNotifications({ tag: payload.close })
        .then((ns) => ns.forEach((n) => n.close()))
    );
    return;
  }
  // A push not tied to a session (POST /notify, the deployment notes) carries its
  // own title and a same-site path to open on tap.
  const url = sameSitePath(payload.url);
  event.waitUntil(
    self.registration.showNotification(payload.title || "AI座", {
      body: localTime(payload.message) || "New activity",
      icon: BASE + "/agents/icons/aiza-192.png",
      data: { session_id: payload.session_id, url },
      tag: payload.session_id || (url ? `aiza-url:${url}` : "aiza"),
    })
  );
});

// Only a path on this site ("/email/"), never another origin.
function sameSitePath(u) {
  if (typeof u !== "string" || !u.startsWith("/") || u.startsWith("//")) return null;
  try {
    const abs = new URL(u, self.location.origin);
    return abs.origin === self.location.origin ? abs.pathname + abs.search + abs.hash : null;
  } catch (e) {
    return null;
  }
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  // When the user opened it (the deployment notes: the research record's notify / opened).
  // Never in the way: a failed post changes nothing about the tap.
  const id = event.notification.data?.session_id;
  const sessionId = typeof id === "string" && /^[a-f0-9]{8,32}$/.test(id) ? id : null;
  if (sessionId) {
    event.waitUntil(fetch(`${BASE}/api/notify-opened`, {
      method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId }),
    }).catch(() => {}));
  }
  const target = event.notification.data && sameSitePath(event.notification.data.url);
  if (target) {
    event.waitUntil((async () => {
      const clientsArr = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      // /work#open=<path> (the backend's app_link): in an AI座 page already open, that page opens it (app.js open-path)
      const m = /#open=(.+)$/.exec(target);
      const appOpen = m && clientsArr.find((c) => { const p = new URL(c.url).pathname; return p.startsWith(BASE + "/") && /^\/(work(\/[a-z]+)?|inbox|settings)\/?$|^\/agents\/$/.test(p.slice(BASE.length)); });
      if (appOpen) {
        try { await appOpen.focus(); } catch (e) { /* still ask it to open */ }
        appOpen.postMessage({ type: "open-path", path: decodeURIComponent(m[1]) });
        return;
      }
      const open = clientsArr.find((c) => { const u = new URL(c.url); return u.pathname + u.search + u.hash === target; });
      if (open) { try { return await open.focus(); } catch (e) { /* fall through to a new window */ } }
      return self.clients.openWindow(target);
    })());
    return;
  }
  // The tabs' addresses (the deployment notes, 2026-11-25): a session over 仕事.
  const url = sessionId ? `${BASE}/work#${sessionId}` : `${BASE}/work`;
  const inBase = (c) => { const p = new URL(c.url).pathname; return p.startsWith(BASE + "/") ? p.slice(BASE.length) : null; };
  const isApp = (c) => { const p = inBase(c); return p !== null && (/^\/(work(\/[a-z]+)?|inbox|settings)\/?$/.test(p) || p === "/agents/"); };
  event.waitUntil((async () => {
    const clientsArr = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    // Only the app handles open-session. Helper pages also share this scope.
    const app = clientsArr.find(isApp);
    if (!app) return self.clients.openWindow(url);
    try { await app.focus(); } catch (e) { /* not focusable: still try to open the session */ }
    if (!sessionId) return;
    // The page opens the session itself on this message (app.js). Not
    // WindowClient.navigate() alone: iOS Safari has no navigate(), and the
    // old code called it unguarded, so a tap there did nothing at all
    // (2026-10-04). navigate() is still tried afterwards for a page that
    // predates the message listener; for one that has it, the resulting
    // hashchange finds the session already open and does nothing.
    app.postMessage({ type: "open-session", session_id: sessionId });
    if (typeof app.navigate === "function") {
      // Over the tab it is on (only the #<id> changes).
      const here = new URL(app.url).pathname;
      try { await app.navigate(`${here}#${sessionId}`); } catch (e) { /* message above already handled it */ }
    }
  })());
});
