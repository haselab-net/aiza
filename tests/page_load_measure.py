"""How heavy the page's start is (the deployment notes, 2026-12-06): the scripts read before the first
screen, and how long after a reload on #<session> its chat shows, in headless Chrome against the
stand-in backend, in real time (no virtual time). Prints the median of runs.

    cd tests && python3 page_load_measure.py [runs]
"""
import json
import re
import statistics
import subprocess
import sys
import tempfile
import time

import page_harness
from page_harness import serve
from test_page_failures import CHROME, S0

PROBE = r"""
(function () {
  const out = {};
  const seen = () => document.querySelector("#messages .bubble.agent, #messages .bubble.user");
  const done = () => {
    out.shown = Math.round(performance.now());
    const js = performance.getEntriesByType("resource").filter((e) => /\.js(\?|$)/.test(e.name) && e.startTime <= out.shown);
    out.scripts = js.length;
    out.jsBytes = js.reduce((n, e) => n + (e.decodedBodySize || 0), 0);
    out.names = js.map((e) => e.name.replace(/^.*\/agents\//, ""));
    fetch("/agents/api/__measured", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(out) });
  };
  if (seen()) return done();
  const mo = new MutationObserver(() => { if (seen()) { mo.disconnect(); done(); } });
  mo.observe(document.documentElement, { childList: true, subtree: true });
})();
"""


def once(probe=None, hash_=None, faults=None):
    """One load in real time: Chrome stays until the page posts what it measured (to /__measured)."""
    srv = serve(probe or PROBE, faults=faults)
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as prof:
            url = f"http://127.0.0.1:{srv.server_address[1]}/agents/#{hash_ or S0}"
            proc = subprocess.Popen([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={prof}",
                                     "--window-size=420,800", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                deadline = time.time() + 30
                while time.time() < deadline:
                    got = [b for m, p, b in list(srv.state["log"]) if p == "/__measured"]
                    if got:
                        return got[0]
                    time.sleep(0.05)
                return None
            finally:
                proc.kill()
                proc.wait()
    finally:
        srv.shutdown()
        srv.server_close()


def slow_list(ms):
    """The real list (GET /sessions) asks every session's machine whether it runs: here, a wait."""
    orig = page_harness.make_handler

    def make(probe_js, st, static=page_harness.STATIC):
        H = orig(probe_js, st, static)
        get = H.do_GET

        def do_get(self):
            if self.command == "GET" and self.path.split("?")[0] == "/agents/api/sessions" and "id=" not in self.path:
                time.sleep(ms / 1000)
            return get(self)
        H.do_GET = H.do_POST = do_get
        return H
    page_harness.make_handler = make


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    if len(sys.argv) > 2:
        slow_list(int(sys.argv[2]))
    runs = [x for x in (once() for _ in range(n)) if x]
    if not runs:
        sys.exit("no run finished")
    print(json.dumps({"runs": len(runs), "shown_ms_median": statistics.median(r["shown"] for r in runs),
                      "shown_ms_all": [r["shown"] for r in runs], "scripts": runs[0]["scripts"],
                      "js_bytes": runs[0]["jsBytes"], "names": runs[0]["names"]}, ensure_ascii=False))
