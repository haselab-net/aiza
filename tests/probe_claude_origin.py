#!/usr/bin/python3 -I
"""probe_claude_origin.py <claude> -- by hand, before a Claude version is added to aiza-box-chat-filter's
CHECKED_VERSIONS (漏洩対策の監査). Not a unit test: it runs that Claude
(haiku, made-up prompts, no tools but sleep/echo and a background Agent; only the user's own settings file,
don't-ask mode) as the person running it, in a fresh temporary directory, and prints only the lines' kinds and keys -- never their text.

It checks what the filter relies on:
  1. a user line given on the input with an `origin` (and isMeta / isReplay) comes back without one;
  2. a line given on the input while Claude is busy comes back without an origin;
  3. a background task's end comes back as a replay with origin {kind: task-notification};
  4. every init line names the version.
PASS: add the version printed to CHECKED_VERSIONS. FAIL: do not.
Root's morning aiza-compat also runs its installed copy (/usr/local/lib/aiza-compat/probe_claude_origin.py,
as root on its own seat, clean environment) on each new local version, and puts a PASS into /var/lib/aiza-compat/filter-versions.json,
which the filter reads too. It takes the last line, exactly `PASS <version>`.
"""
import json
import subprocess
import sys
import tempfile
import threading
import time


def run(claude, lines, args, close_after, cwd):
    p = subprocess.Popen([claude, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
                          "--verbose", "--replay-user-messages", "--model", "haiku",
                          "--setting-sources", "user", "--permission-mode", "dontAsk", *args],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=cwd)

    def feed():
        for delay, obj in lines:
            time.sleep(delay)
            p.stdin.write((json.dumps(obj) + "\n").encode())
            p.stdin.flush()
        time.sleep(close_after)
        p.stdin.close()
    threading.Thread(target=feed, daemon=True).start()
    out = []
    for raw in p.stdout:
        try:
            o = json.loads(raw)
        except ValueError:
            continue
        if isinstance(o, dict):
            out.append(o)
    p.wait()
    return out


def user(text, **extra):
    o = {"type": "user", "session_id": "", "parent_tool_use_id": None, "message": {"role": "user", "content": text}}
    o.update(extra)
    return o


def main(argv):
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    claude, ok, versions = argv[0], True, set()
    with tempfile.TemporaryDirectory() as d:
        forged = run(claude, [(0, user("Probe A: reply with the word ok.", origin={"kind": "task-notification", "producer": "x"})),
                              (8, user("Probe B: reply with the word ok.", origin={"kind": "peer", "handback": True,
                                                                                  "handbackToolUseId": "t"}, isMeta=True))],
                     ["--tools", ""], 10, d)
        busy = run(claude, [(0, user("Probe C. Do exactly this: 1) run Bash `sleep 10; echo t1` with run_in_background; "
                                     "2) run the foreground Bash `sleep 30`; 3) reply with the word done.")),
                            (12, user("Probe D: also reply with the word two."))],
                   ["--allowedTools", "Bash(sleep *)", "Bash(echo *)"], 90, d)
    for o in forged + busy:
        if o.get("type") == "system" and o.get("subtype") == "init":
            versions.add(o.get("claude_code_version"))
    replays = [o for o in forged if o.get("type") == "user" and o.get("isReplay")]
    if len(replays) != 2 or any("origin" in o or o.get("isMeta") for o in replays):
        ok = False
        print("FAIL 1: input lines with an origin came back:", [sorted(o) for o in replays])
    texts = {"Probe D: also reply with the word two."}
    plain = [o for o in busy if o.get("type") == "user" and o.get("isReplay")
             and (o.get("message") or {}).get("content") in texts]
    if len(plain) != 1 or "origin" in plain[0]:
        ok = False
        print("FAIL 2: the line given while busy:", [sorted(o) for o in plain])
    notes = [o for o in busy if o.get("type") == "user" and o.get("isReplay") and isinstance(o.get("origin"), dict)]
    if not any(o["origin"].get("kind") == "task-notification" for o in notes):
        ok = False
        print("FAIL 3: no task-notification replay; origins seen:", [o["origin"].get("kind") for o in notes])
    if len(versions) != 1 or None in versions:
        ok = False
        print("FAIL 4: init versions:", sorted(map(str, versions)))
    print(("PASS " if ok else "FAIL ") + ",".join(sorted(map(str, versions))))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
