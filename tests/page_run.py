"""One page test run: the stand-in backend (page_harness.serve) with the
given settings, the page opened at `start` in headless Chrome for `budget`
ms of virtual time, and what the probe wrote into the page back, with what
the page asked (log) and what it saved (folders, order)."""
import json
import re
import subprocess
import tempfile

from page_harness import serve
from test_page_flow import CHROME

STEPS = "  const steps = __STEPS__;"


# A step is (js, wait ms) or (js, wait ms, until): with until (a JS condition), after its wait
# the next step waits on until too -- checked each 50 ms, at most UNTIL ms more -- so a step
# that reads what a click brings waits for it, not a fixed time only (2026-12-06: under load the
# fixed waits ran out first). Not met: out.thrown names the step, which every got() refuses.
UNTIL = 8000
STEP_NEXT = "    setTimeout(next, wait);\n"
STEP_WAIT = r"""    const until = steps[i - 1][2], t0 = Date.now();
    const go = () => { let ok = false; try { ok = !until || !!until(); } catch (e) { /* not there yet */ }
      if (ok) next();
      else if (Date.now() - t0 > __UNTIL__) { out.thrown = out.thrown || "waited too long after step " + i + ": " + until; next(); }
      else setTimeout(go, 50); };
    setTimeout(go, wait);
""".replace("__UNTIL__", str(UNTIL))


def with_until(probe):
    """A probe whose runner has STEP_NEXT, made to wait on each step's until."""
    assert probe.count(STEP_NEXT) == 1
    return probe.replace(STEP_NEXT, STEP_WAIT)


def steps_js(steps):
    """[(js, wait ms[, until])] as the probes' steps array."""
    return "[" + ",".join(f"[() => {{ {st[0]} }}, {st[1]}" + (f", () => ({st[2]})" if len(st) > 2 else "") + "]"
                          for st in steps) + "]"


def budget(steps, base=4000):
    """Virtual time for the steps: their waits, and UNTIL for each that may wait longer."""
    return base + sum(st[1] + (UNTIL if len(st) > 2 else 0) for st in steps)


def run_page(probe, settings=None, budget=8000, start="/agents/", static=None, height=1400, width=420):
    """static: another copy of the page's files (a check that the tests
    notice it broken)."""
    srv = serve(probe, **(settings or {}), **({"static": static} if static else {}))
    try:
        with tempfile.TemporaryDirectory() as prof:
            r = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={prof}",
                                f"--virtual-time-budget={budget}", f"--window-size={width},{height}",
                                "--dump-dom", f"http://127.0.0.1:{srv.server_address[1]}{start}"],
                               capture_output=True, text=True, timeout=180)
    finally:
        srv.shutdown()
        srv.server_close()
    m = re.search(r'<pre id="probe-out">(.*?)</pre>', r.stdout, re.S)
    out = json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")) \
        if m else {"unfinished": True}
    out["log"], out["folders"] = srv.state["log"], srv.state["folders"]
    return out


def posted(out, method_path):
    """The JSON bodies of every `<METHOD> <path>` the page sent."""
    method, path = method_path.split(" ", 1)
    return [b for m, p, b in out["log"] if m == method and p == path]
