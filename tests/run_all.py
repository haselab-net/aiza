#!/usr/bin/env python3
"""The whole suite, its files run side by side (2026-12-24): the same tests as
`python3 -m unittest discover -s tests`, and other folders' own scripts, in less time.

    testlock python3 tests/run_all.py            all of tests/
        --sh DIR                                 and DIR/test.sh beside them (.tryflow.toml's full does)
    python3 tests/run_all.py --list              the files, their lanes and the number of tests; runs nothing
    python3 tests/run_all.py test_a.py …         only these files

Each test file is a process of its own, with its own TMPDIR. A file goes in one of three lanes:
    page   starts a browser (it reaches page_harness or heavy_lock by its imports), and each --sh script: PAGE at once
    plain  the rest: PLAIN at once
    alone  measures short times, or a thing of the machine that all share (ALONE below): nothing beside it, last
A new file needs no entry anywhere. What is checked, so that no test is lost:
  - the files' tests add up to what one discovery of the folder finds (each file's own discovery, a second count);
  - every test found was started; only a class or a file that skipped itself as a whole may have tests not started.
Any failure, a file that ended without its result, or a count that differs: exit 1.
The heavy-test lock is taken once, here; the files' own takes see TESTLOCK_HELD.
"""
import argparse
import collections
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
PAGE = 2
PLAIN = 3
# A file is not started while less than this is free, as long as another one is running (others use this machine too)
MIN_FREE_MB = 3000
FILE_LIMIT = 1800          # seconds for one file; longer: it hangs
SH = "/test.sh"            # a unit whose name ends so is a folder's own script, not a file of tests/
ALONE = set()
ALSO_PAGE = {"test_ext_suites.py"}      # browsers in what it loads from ext/*/tests
# Seconds, for the order only: the long ones first, so that none is left for the end; not listed: after them.
# A --sh script counts as 100
LONG = {
    "test_card_matrix.py": 386, "test_out_flow.py": 231, "test_page_ask_text.py": 162, "test_page_agent.py": 155,
    "test_ext_suites.py": 117, "test_page_runtime_controls.py": 100, "test_shell_claude_watcher.py": 96,
    "test_gate_receipt.py": 68, "test_page_codex_model.py": 64, "test_out_gate.py": 62, "test_page_chat.py": 57,
    "test_page_list.py": 49, "test_page_share.py": 34, "test_page_compose_controls.py": 34, "test_ask_hook.py": 33,
    "test_page_root_codex_controls.py": 32, "test_tree_node_handoff.py": 32, "test_chat_headless.py": 32,
    "test_out_discord_draft.py": 31, "test_page_folders.py": 29, "test_page_form.py": 29, "test_page_tree.py": 29,
    "test_movein.py": 28, "test_page_drawer.py": 28, "test_page_tree_views.py": 27, "test_page_failures.py": 27,
    "test_talkto_cli.py": 27, "test_page_flow.py": 23, "test_sync_script.py": 23, "test_page_meet.py": 20,
    "test_talkto_root_relay.py": 20, "test_root_codex_arb.py": 20, "test_stop_resume_order.py": 20,
    "test_ask_remote.py": 18, "test_codex_headless.py": 18, "test_tree_rules.py": 16, "test_codex_chat.py": 15,
    "test_codex_rollout.py": 14, "test_shell_claude_checkpoint.py": 13, "test_page_app.py": 13,
    "test_box_origin.py": 12, "test_tasks.py": 12, "test_codex_tool_progress.py": 12, "test_codex_ask.py": 12,
}


# ---- one file, in a process of its own -------------------------------------

def flat(suite):
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            yield from flat(t)
        else:
            yield t


def discover(pattern="test*.py"):
    return unittest.TestLoader().discover(TESTS, pattern=pattern)


class Result(unittest.TextTestResult):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.started, self.times, self._t = [], collections.Counter(), 0

    def startTest(self, test):
        self.started.append(test.id())
        self._t = time.monotonic()
        super().startTest(test)

    def stopTest(self, test):
        self.times[type(test).__name__] += time.monotonic() - self._t
        super().stopTest(test)


def not_started(planned, started, skipped):
    """The planned tests that were not started and whose class or module did not skip itself as a whole."""
    left = collections.Counter(planned) - collections.Counter(started)
    whole = {m.group(1) for s in skipped for m in [re.fullmatch(r"setUp(?:Class|Module) \((.+)\)", s)] if m}
    return sorted(t for t in left.elements() if not any(t.startswith(w + ".") for w in whole))


def one(name, out):
    sys.path[0] = os.getcwd()            # as `python3 -m unittest` has it
    suite = discover(name)
    planned = [t.id() for t in flat(suite)]
    r = unittest.TextTestRunner(verbosity=0, resultclass=Result).run(suite)
    skipped = [t.id() for t, _ in r.skipped]
    with open(out, "w") as f:
        json.dump({"planned": len(planned), "ran": r.testsRun, "skipped": len(skipped), "ok": r.wasSuccessful(),
                   "bad": [t.id() if hasattr(t, "id") else str(t) for t, _ in r.failures + r.errors],
                   "lost": not_started(planned, r.started, skipped),
                   "classes": {k: round(v, 1) for k, v in r.times.most_common(8)}}, f)
    return 0 if r.wasSuccessful() else 1


# ---- the plan ---------------------------------------------------------------

def page_files():
    """The files that reach page_harness or heavy_lock through the imports of the modules here, or name a browser."""
    src = {}
    for f in os.listdir(TESTS):
        if f.endswith(".py"):
            with open(os.path.join(TESTS, f), encoding="utf-8") as fh:
                src[f[:-3]] = fh.read()
    uses = {}
    for m, text in src.items():
        names = set()
        for a, b in re.findall(r"^[ \t]*(?:from[ \t]+([\w.]+)[ \t]+import|import[ \t]+([^#;\n]+))", text, re.M):
            names |= {a} if a else {x.split()[0] for x in b.split(",") if x.split()}
        uses[m] = names & src.keys()
    page = {"page_harness", "heavy_lock"} | {m for m, text in src.items() if re.search(r"--headless|google-chrome", text)}
    while more := {m for m in src if m not in page and uses[m] & page}:
        page |= more
    return {m + ".py" for m in page} | ALSO_PAGE


def test_files():
    return sorted(f for f in os.listdir(TESTS) if re.fullmatch(r"test.*\.py", f))


def plan():
    """({file: number of tests}, the number one discovery of the whole folder finds)."""
    files = test_files()
    whole = discover().countTestCases()
    return {f: discover(f).countTestCases() for f in files}, whole


def plan_apart():
    """plan() in a process of its own (it imports every test file), beside the first files."""
    return subprocess.Popen([sys.executable, os.path.abspath(__file__), "--plan"], cwd=ROOT, stdout=subprocess.PIPE, text=True,
                            env=dict(os.environ, TESTLOCK_HELD="1"))     # some take the lock when imported; nothing runs here


def planned(p):
    out = p.communicate()[0]
    if p.returncode:
        sys.exit("run_all: the test files could not be listed")
    return json.loads(out.splitlines()[-1])


# ---- running ----------------------------------------------------------------

def free_mb():
    try:
        with open("/proc/meminfo") as f:
            return int(re.search(r"MemAvailable:\s+(\d+)", f.read()).group(1)) // 1024
    except (OSError, AttributeError):
        return 1 << 30


class Run:
    def __init__(self, lanes, tmp, scripts=()):
        self.lanes, self.tmp, self.scripts = lanes, tmp, scripts
        self.mu = threading.Condition()
        self.running, self.done, self.low, self.procs = 0, {}, free_mb(), set()
        self.stop, self.n = False, 0

    def job(self, name):
        self.n += 1
        d = os.path.join(self.tmp, str(self.n))
        os.makedirs(d, exist_ok=True)
        out, log = d + ".json", d + ".log"
        env = dict(os.environ, TMPDIR=d)
        if name.endswith(SH):
            env.pop("CLAUDECODE", None)      # with it some of its tests take another way
            cmd, cwd = ["sh", "test.sh"], os.path.join(ROOT, name[:-len(SH)])
        else:
            cmd, cwd = [sys.executable, os.path.abspath(__file__), "--one", name, out], ROOT
        return cmd, cwd, env, out, log

    def file(self, name):
        with self.mu:
            while self.running and free_mb() < MIN_FREE_MB and not self.stop:
                self.mu.wait(2)
            if self.stop:
                return
            cmd, cwd, env, out, log = self.job(name)
            self.running += 1
        t0 = time.monotonic()
        with open(log, "w") as f:
            p = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT,
                                 start_new_session=True)
            self.procs.add(p)
            try:
                rc = p.wait(FILE_LIMIT)
            except subprocess.TimeoutExpired:
                rc = 124
            end_group(p)
            self.procs.discard(p)
        res = {"rc": rc, "took": round(time.monotonic() - t0, 1)}
        try:
            with open(out) as f:
                res.update(json.load(f))
        except (OSError, ValueError):
            pass
        with open(log, encoding="utf-8", errors="replace") as f:
            text = f.read()
        with self.mu:
            self.running -= 1
            self.low = min(self.low, free_mb())
            self.done[name] = res
            self.mu.notify_all()
            print(f"=== {name} {'ok' if rc == 0 else f'FAILED rc={rc}'} {res['took']}s\n{text}", end="", flush=True)

    def lane(self, names):
        while True:
            with self.mu:
                if not names or self.stop:
                    return
                name = names.pop(0)
            self.file(name)

    def all(self):
        def go(lanes):
            ts = [threading.Thread(target=self.lane, args=(names,)) for names, n in lanes for _ in range(n)]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
        go([(self.lanes["page"], PAGE), (self.lanes["plain"], PLAIN)])
        go([(self.lanes["alone"], 1)])


def end_group(p):
    """What the file left running (a browser, a server) ends with it."""
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    p.wait()


def summary(run, counts, whole):
    """Prints the totals; the reasons it is not a pass, [] for a pass."""
    done, why = run.done, []
    if whole is not None and sum(counts.values()) != whole:
        why.append(f"the files' tests add up to {sum(counts.values())}, one discovery finds {whole}")
    for name, n in counts.items():
        r = done.get(name)
        if r is None or "ran" not in r:
            why.append(f"{name}: no result (rc={r and r['rc']})")
            continue
        if r["planned"] != n:
            why.append(f"{name}: {r['planned']} tests, {n} when listed")
        if r["lost"]:
            why.append(f"{name}: {len(r['lost'])} tests not started: {', '.join(r['lost'][:5])}")
        for b in r["bad"]:
            why.append(f"{name}: {b}")
        if r["rc"] and not r["bad"]:
            why.append(f"{name}: rc={r['rc']}")
    for name in run.scripts:
        if name not in done or done[name]["rc"]:
            why.append(f"{name}: rc={done[name]['rc'] if name in done else None}")
    return why


def main(argv):
    if argv[:1] == ["--one"]:
        return one(argv[1], argv[2])
    if argv == ["--plan"]:
        print(json.dumps(plan()))
        return 0
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("files", nargs="*")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--sh", metavar="DIR", action="append", default=[], help="run DIR/test.sh too")
    ap.add_argument("--json", metavar="FILE", help="write each file's result and time here")
    a = ap.parse_args(argv)
    files = test_files()
    if a.files:
        names = [os.path.basename(f) for f in a.files]
        if unknown := [f for f in names if f not in files]:
            sys.exit(f"run_all: no such test file: {', '.join(unknown)}")
        files = names
    page = page_files()
    lanes = {"page": [], "plain": [], "alone": []}
    for f in files:
        lanes["alone" if f in ALONE else "page" if f in page else "plain"].append(f)
    scripts = [d.rstrip("/") + SH for d in a.sh]
    lanes["page"] += scripts          # it may start browsers of its own
    for names in lanes.values():
        names.sort(key=lambda f: -LONG.get(f, 100 if f.endswith(SH) else 0))
    if a.list:
        counts, whole = planned(plan_apart())
        for lane, names in lanes.items():
            for f in names:
                print(f"{lane:6}{counts.get(f, '-'):>5}  {f}")
        print(f"{sum(counts.values())} tests in {len(counts)} files of tests/ (one discovery: {whole})")
        return 0
    import heavy_lock
    os.environ.setdefault("AIZA_TEST_LOCK_LIMIT", "7200")
    heavy_lock.take()
    os.environ["TESTLOCK_HELD"] = "1"
    if os.nice(0) < 10:
        os.nice(10 - os.nice(0))
    t0 = time.monotonic()
    tmp = tempfile.mkdtemp(prefix="at-")          # short: sockets are made under it
    run = Run(lanes, tmp, scripts)

    def ended(sig, _):
        run.stop = True
        for p in list(run.procs):
            end_group(p)
        shutil.rmtree(tmp, ignore_errors=True)
        os._exit(128 + sig)
    signal.signal(signal.SIGTERM, ended)
    signal.signal(signal.SIGINT, ended)
    listing = plan_apart()
    try:
        run.all()
        counts, whole = planned(listing)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if a.files:
        counts, whole = {f: counts[f] for f in files}, None
    why = summary(run, counts, whole)
    took = time.monotonic() - t0
    if a.json:
        with open(a.json, "w") as f:
            json.dump({"took": round(took, 1), "low_mb": run.low, "files": run.done}, f, indent=1)
    rs = [r for r in run.done.values() if "ran" in r]
    print("\n" + "=" * 70)
    for w in why:
        print("FAIL: " + w)
    slow = sorted(run.done.items(), key=lambda x: -x[1]["took"])[:8]
    print("slowest: " + ", ".join(f"{n} {r['took']:.0f}s" for n, r in slow))
    print(f"Ran {sum(r['ran'] for r in rs)} tests in {took:.3f}s ({len(rs)} files, found {sum(counts.values())}; "
          f"least free memory {run.low} MB)" + "".join(f"; {n} rc={run.done[n]['rc']}" for n in scripts if n in run.done))
    print(f"{'FAILED' if why else 'OK'} (failures={len(why)}, skipped={sum(r['skipped'] for r in rs)})")
    return 1 if why else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
