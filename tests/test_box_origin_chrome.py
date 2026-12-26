"""An app's page in a real Chrome, on its box's own name (a real nginx, the gateway): it tries to act as whoever opened
it on this site, to reach another person's box, to put another login in place of theirs (2026-12-24).

Skipped where there is no nginx (AIZA_TEST_NGINX). Takes the heavy-test lock.

    python3 -m unittest discover -s tests -v
"""
import json
import subprocess
import time
import unittest

import heavy_lock
from test_box_origin import BASE, OTHER, SITE, ME, G
from test_box_origin_nginx import Front
from test_page_flow import CHROME


@unittest.skipUnless(CHROME, "headless Chrome is needed")
class ChromeTest(Front):
    def test_an_apps_page_cannot_act_as_who_opens_it(self):
        heavy_lock.take()
        site, me = f"https://{SITE}", f"https://{self.mine}.{BASE}"
        at = f"/sandbox/port{self.port}/"
        self.open_port(OTHER, self.port)
        theirs = f"https://{self.theirs}.{BASE}"
        evil, _ = G.make_session_cookie(OTHER)
        self.pages[at] = """<!doctype html><script>(async () => {
          const out = {}, wait = (ms) => new Promise((r) => setTimeout(r, ms));
          const fetched = async (u, o) => { try { const r = await fetch(u, { credentials: "include", ...o }); return r.type + r.status; } catch (e) { return "failed"; } };
          document.cookie = %(ck)s + "; Domain=example.test; Path=/; Secure"; document.cookie = "__Host-" + %(ck)s + "; Domain=example.test; Path=/; Secure";
          out.own = await fetched("x");
          out.api = await fetched(%(site)s + "/agents/api/me");
          out.logout = await fetched(%(site)s + "/agents/logout", { method: "POST", mode: "no-cors" });
          out.other = await fetched(%(theirs)s + "%(at)sx", { mode: "no-cors" });
          out.otherpost = await fetched(%(theirs)s + "%(at)sx", { method: "POST", mode: "no-cors" });
          const framed = (u) => new Promise((r) => { const f = document.createElement("iframe"); f.onload = () => { let t; try { t = f.contentDocument ? f.contentDocument.body.textContent.slice(0, 9) : "closed"; } catch (e) { t = "closed"; } r(t); }; f.src = u; document.body.append(f); });
          out.frame = await framed(%(site)s + "/agents/");
          out.ws = await new Promise((r) => { const w = new WebSocket(%(theirs)s.replace("https", "wss") + "%(at)sws"); w.onopen = () => r("open"); w.onerror = () => r("failed"); });
          out.sw = await navigator.serviceWorker.register("%(at)ssw.js", { scope: "/" }).then(() => "took /", () => "refused");
          out.swown = await navigator.serviceWorker.register("%(at)ssw.js").then(() => "took", () => "refused");
          out.cookie = document.cookie;
          await fetch("done", { method: "POST", body: JSON.stringify(out) });
          location = %(site)s + "/agents/api/me?after";
        })();</script><body></body>""" % {"ck": json.dumps(f"aiza_session={evil}"), "site": json.dumps(site), "theirs": json.dumps(theirs), "at": at}
        self.pages[f"{at}sw.js"] = "/* nothing */"
        # the login: a page of this site's sets it, then on to the app by the old address
        # (each login step of the browser goes through the real redirects)
        prof = self.d / "prof"
        name = G.SESSION_COOKIE
        jar = [(SITE, name, self.cookie)]
        self.gateway_seen = []
        orig = G.Handler._route_api_me
        def me_route(h):
            self.gateway_seen.append((h.path, h._current_username(), h.headers.get("Sec-Fetch-Site")))
            return orig(h)
        G.Handler._route_api_me = me_route
        self.addCleanup(setattr, G.Handler, "_route_api_me", orig)
        orig_get = G.Handler.do_GET
        def seed(h):
            if h.path != "/seed":
                return orig_get(h)
            h.send_response(302)
            h.send_header("Set-Cookie", f"{jar[0][1]}={jar[0][2]}; Path=/; Secure; HttpOnly; SameSite=Lax")
            h.send_header("Location", at)
            h.send_header("Content-Length", "0")
            h.end_headers()
        G.Handler.do_GET = seed
        self.addCleanup(setattr, G.Handler, "do_GET", orig_get)
        p = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={prof}", "--ignore-certificate-errors",
                              f"--host-resolver-rules=MAP * 127.0.0.1:{self.tls}", "--remote-debugging-port=0", f"{site}/seed"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(p.wait)
        self.addCleanup(p.terminate)
        end = time.time() + 40
        while time.time() < end and not any("?after" in x[0] for x in self.gateway_seen):
            time.sleep(0.2)
        done = [json.loads(b) for m, u, _, b in self.app_seen if u.endswith("/done")]
        self.assertEqual(len(done), 1, ([x[:2] for x in self.app_seen], self.gateway_seen))
        out = done[0]
        self.assertNotIn(name, out.pop("cookie"))
        self.assertEqual(out, {"own": "basic200", "api": "failed", "logout": "opaque0", "other": "opaque0", "otherpost": "opaque0", "frame": "closed",
                               "ws": "failed", "sw": "refused", "swown": "took"})
        reached = [(m, u, h["Host"]) for m, u, h, _ in self.app_seen]
        self.assertFalse([x for x in reached if x[2] != f"{self.mine}.{BASE}"], reached)         # nothing at the other person's
        after = [x for x in self.gateway_seen if "?after" in x[0]]
        self.assertEqual([x[1] for x in after], [ME])            # still logged in, and as oneself


if __name__ == "__main__":
    unittest.main()
