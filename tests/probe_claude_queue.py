#!/usr/bin/python3 -I
"""probe_claude_queue.py <claude> -- by hand, when a Claude version may give waiting lines back in another way
. Not a unit test: it runs that Claude (haiku, made-up prompts, only the user's settings
file, don't-ask mode) through this repository's aiza-box-chat-filter, as the Email box's 会話だけ does, in a
fresh temporary directory. About 20 seconds; prints counts and kinds, never text.

  interrupt: three texts wait behind a tool, then an interrupt     -> joined, passes
  plain:     three texts given at once, no interrupt               -> joined, passes
  injected:  as interrupt, one of them not recorded as sent        -> the filter stops
  large:     an Edit in a 6 MB file, whose result holds the file   -> a line over LINE_MAX, passes
PASS: each did so, and a joined line (large: a line over 4 MB) was really seen.
"""
import hashlib
import json
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

FILTER = Path(__file__).resolve().parents[1] / "bin" / "aiza-box-chat-filter"
FLAGS = ["-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
         "--include-partial-messages", "--replay-user-messages", "--permission-prompt-tool", "stdio",
         "--model", "haiku", "--setting-sources", "user", "--permission-mode", "dontAsk", "--allowedTools", "Bash(sleep *)", "Read", "Edit"]
BUSY = "Do exactly this: run the foreground Bash `sleep 20`, then reply with the word done."
WAIT = ["Probe A\n\n two lines \n", "  Probe B", "Probe C: reply with the word ok."]
CASES = {"interrupt": [(0, BUSY), (7, WAIT[0]), (.2, WAIT[1]), (.2, WAIT[2]), (.5, None), (9, "")],
         "plain": [(0, WAIT[0]), (0, WAIT[1]), (0, WAIT[2]), (15, "")],
         "injected": [(0, BUSY), (7, WAIT[0]), (.2, "!" + WAIT[1]), (.2, WAIT[2]), (.5, None), (9, "")],
         "large": [(0, "Read big.txt with limit 2, then use the Edit tool to change 'HEAD marker' to 'HEAD changed' in it. "
                       "Then say ok."), (22, "")]}


def run(claude, steps, d):
    sent = Path(d) / "sent"
    sent.write_text("")
    cwd = Path(d) / "work"
    cwd.mkdir()
    (cwd / "big.txt").write_text("HEAD marker\n" + "".join(f'line {n} "isReplay":true\n' for n in range(240000)))
    p = subprocess.Popen([claude, *FLAGS], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=cwd)
    f = subprocess.Popen([sys.executable, "-I", str(FILTER), str(sent)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, start_new_session=True)

    def feed():
        for n, (delay, text) in enumerate(steps):
            time.sleep(delay)
            if text == "":
                break
            obj = {"type": "control_request", "request_id": f"aiza-{n}", "request": {"subtype": "interrupt"}}
            if text is not None:
                recorded = not text.startswith("!")
                text = text.removeprefix("!")
                if recorded:
                    with sent.open("a") as out:
                        out.write(hashlib.sha256(text.encode()).hexdigest() + "\n")
                obj = {"type": "user", "session_id": "", "parent_tool_use_id": None, "message": {"role": "user", "content": text}}
            try:
                p.stdin.write((json.dumps(obj) + "\n").encode())
                p.stdin.flush()
            except OSError:
                return
        p.stdin.close()
    threading.Thread(target=feed, daemon=True).start()
    joined = large = 0
    for raw in p.stdout:
        o = json.loads(raw)
        large += len(raw) > 4 << 20
        if o.get("type") == "user" and o.get("isReplay"):
            joined += "\n".join(WAIT[1:]) in str((o.get("message") or {}).get("content"))
        try:
            f.stdin.write(raw)
            f.stdin.flush()
        except OSError:
            pass
    p.wait()
    try:
        f.stdin.close()
    except OSError:
        pass
    stops = [o for o in map(json.loads, f.stdout) if o.get("type") == "aiza_filter_stop"]
    f.wait()
    return large or joined, stops


def main(argv):
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    results = {}

    def one(name):
        with tempfile.TemporaryDirectory() as d:
            results[name] = run(argv[0], CASES[name], d)
    threads = [threading.Thread(target=one, args=(n,)) for n in CASES]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    ok = len(results) == len(CASES)
    for name, (joined, stops) in results.items():
        good = joined == 1 and bool(stops) == (name == "injected")
        ok = ok and good
        print("ok  " if good else "FAIL", name, "seen:", joined, "stopped:", stops)
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
