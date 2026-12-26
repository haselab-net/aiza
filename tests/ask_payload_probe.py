#!/usr/bin/env python3
"""Records the shape of Claude Code's AskUserQuestion hook payloads -- key
names and types only, never the text -- for tests/fixtures/claude_ask_payloads.json
(the deployment notes). Run it again when Claude Code changes and compare with the fixture.

  ask_payload_probe.py hook <pre|perm> OUT     as a hook: append the payload's shape to OUT
  ask_payload_probe.py answer DIR              the page: answer every card in DIR/talkto_out.jsonl
                                               with each question's first option (4 minutes)

How (as the user, in the devbox; uses one short Claude turn):
  D=<an empty folder>; mkdir -m 700 $D/fake
  settings.json: {"hooks": {"PreToolUse": [{"matcher": "AskUserQuestion", "hooks": [{"type": "command",
      "command": "python3 <this> hook pre $D/shapes.jsonl"}]}],
      "PermissionRequest": [{"matcher": "", "hooks": [{"type": "command",
      "command": "python3 <this> hook perm $D/shapes.jsonl"}]}]}}
  python3 <this> answer $D/fake &
  AIZA_TALKTO=$D/fake/talkto_out.jsonl claude --dangerously-skip-permissions --settings $D/settings.json \\
      'AskUserQuestion ツールで好きな色(赤・青)を1問だけ聞いて、答えを受け取ったら一言で返して終わり。'
(in a tmux pane: the deployed aiza-ask-hook from the managed settings answers the
PreToolUse from the fake page; the PermissionRequest that follows is recorded too.)
"""
import json
import os
import sys
import time


def shape(v, key=None):
    if isinstance(v, dict):
        # answers are keyed by the question's text: not kept
        return {("<question>" if key == "answers" else k): shape(x, k) for k, x in sorted(v.items())}
    if isinstance(v, list):
        return [shape(v[0])] if v else []
    return type(v).__name__


def hook(mode, out):
    p = json.load(sys.stdin)
    if p.get("tool_name") != "AskUserQuestion":
        return
    with open(out, "a") as f:
        f.write(json.dumps({"mode": mode, "shape": shape(p)}, ensure_ascii=False) + "\n")


def answer(d):
    out, st = os.path.join(d, "talkto_out.jsonl"), os.path.join(d, "talkto_status.jsonl")
    seen, end = set(), time.time() + 240
    while time.time() < end:
        try:
            with open(out) as f:
                rows = [json.loads(x) for x in f if x.strip()]
        except OSError:
            rows = []
        for r in rows:
            if isinstance(r, dict) and isinstance(r.get("ask"), dict) and r.get("id") not in seen:
                seen.add(r["id"])
                a = {"answers": {q["question"]: q["options"][0]["label"] for q in r["ask"].get("questions", [])}}
                with open(st, "a") as f:
                    f.write(json.dumps({"id": r["id"], "status": "answer", "answer": a}, ensure_ascii=False) + "\n")
                print(f"answered terminal={r['ask'].get('terminal')}", flush=True)
        time.sleep(0.5)


if __name__ == "__main__":
    if sys.argv[1:2] == ["hook"]:
        hook(sys.argv[2], sys.argv[3])
    elif sys.argv[1:2] == ["answer"]:
        answer(sys.argv[2])
    else:
        sys.exit(__doc__)
