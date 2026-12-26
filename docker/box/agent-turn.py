#!/usr/bin/env python3
"""agent-turn.py -- one turn of an aiza "agent" session (the public demo,
the deployment notes): the Claude Agent SDK (Python) inside the room's box.

    agent-turn.py [--resume <conversation id>] [--cwd <dir>]  < prompt

The prompt comes on stdin (no length or quoting limits on the command
line). Output: the lines `claude -p --output-format stream-json` writes,
as far as aiza-backend reads them -- the headless "claude" preset and this
go through the same _run_claude_headless_turn (2026-11-27: one code path for
the demo and the regular install):

    {"type": "system", "subtype": "init", "session_id": "..."}
    {"type": "assistant", "message": {"content": [{"type": "tool_use", "name", "input"}]}}
    {"type": "result", "result": "...", "session_id": "...", "is_error": bool,
     "api_error_status": 429 | null, "total_cost_usd": 0.01}
    {"type": "error", "text": "..."}       # this script's own failure (not the CLI's)

The box gives the environment: ANTHROPIC_BASE_URL (the relay),
ANTHROPIC_API_KEY (a per-seat stand-in the relay swaps for the real key),
HTTPS_PROXY (PyPI, npm, GitHub; the seat named). CLAUDE_CODE_ENTRYPOINT is left to the SDK
("sdk-py"): the relay's free tier is for the Agent SDK, not for Claude
Code's own entry ("cli"), and tells them apart by it.
"""
import argparse
import asyncio
import json
import os
import sys

# Nothing but the API: no telemetry, error reports, update checks or other
# traffic (the box has no DNS and one way out, the relay).
QUIET_ENV = {
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "DISABLE_TELEMETRY": "1",
    "DISABLE_ERROR_REPORTING": "1",
    "DISABLE_AUTOUPDATER": "1",
    "DISABLE_BUG_COMMAND": "1",
    "DISABLE_COST_WARNINGS": "1",
}


def emit(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


STATUS_RULE = (
    "あなたは AI座 の公開デモで、来た人の頼みを箱の中で手伝います。\n"
    "返事を終えて番を返すときは、返事の最後の行に状態を1行だけ書いてください。\n"
    "  状態: 要判断 — 〈相手に決めてほしいこと・見てほしいこと〉\n"
    "  状態: 済み — 〈終わったこと〉\n"
    "質問・確認・見てほしい結果があれば「要判断」(画面に「確認した」のボタンが出ます)、頼まれたことが全部終わっていれば「済み」。"
    "40字まで。これからやることを書いただけで番を返さず、やると言ったことはその番で済ませてください。"
    "作業の途中の返事には書かなくてよい。")


# The room's work tree (✅ → 🌳), when the room uses it ($AIZA_TREE, set by
# the backend): aiza-tree and talkto are in the box (2026-11-29, the user).
TREE_RULE = (
    "\nこの部屋は AI座 の仕事の木(✅ →「🌳 木」)を使っています。コマンドの aiza-tree で木を見て・書けます"
    "(`aiza-tree --help`)。仕事に取りかかったら `aiza-tree find <語>` で合う項目を探して `aiza-tree link <ID>`、"
    "無ければ `aiza-tree split --desc \"説明\" \"題\"`(題は20字程度)で枝を作ります。説明は必須で、何を・なぜ・済みの条件"
    "(次の一手は状態の行に書く。人の名前・メールアドレス・鍵は書かない)。済んだら `aiza-tree done`、"
    "番号などは `aiza-tree note <ID> \"…\"` で残せます。部屋のほかのセッションとは `talkto` で話せます。"
    "質問に答えるだけのような短い用件は木に結びつけなくてよい。")


def system_prompt():
    return STATUS_RULE + (TREE_RULE if os.environ.get("AIZA_TREE") else "")


async def run(prompt, resume, cwd):
    from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, ResultMessage,
                                  SystemMessage, ToolUseBlock, query)
    for k, v in QUIET_ENV.items():
        os.environ.setdefault(k, v)
    opts = ClaudeAgentOptions(
        # The box is the boundary (gVisor, no network but the relay): the
        # agent runs its tools without asking, as the headless "claude" does.
        permission_mode="bypassPermissions",
        resume=resume or None,
        cwd=cwd or None,
        # No user/project settings files: nothing in the box steers the run.
        setting_sources=[],
        # The page's status line (the deployment notes): without it every reply is
        # "要判断 (no line)" -- the list's mark, but no card to answer.
        system_prompt=system_prompt(),
        env=dict(QUIET_ENV),
    )
    said_init = False
    async for msg in query(prompt=prompt, options=opts):
        if isinstance(msg, SystemMessage):
            sid = (msg.data or {}).get("session_id") if isinstance(getattr(msg, "data", None), dict) else None
            if sid and not said_init:
                emit({"type": "system", "subtype": "init", "session_id": sid})
                said_init = True
        elif isinstance(msg, AssistantMessage):
            tools = [{"type": "tool_use", "name": b.name, "input": b.input if isinstance(b.input, dict) else {}}
                     for b in msg.content or [] if isinstance(b, ToolUseBlock)]
            if tools:
                emit({"type": "assistant", "message": {"content": tools}})
        elif isinstance(msg, ResultMessage):
            emit({"type": "result", "result": msg.result, "session_id": msg.session_id,
                  "is_error": bool(msg.is_error), "api_error_status": msg.api_error_status,
                  "total_cost_usd": msg.total_cost_usd})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--resume", default="")
    ap.add_argument("--cwd", default="")
    a = ap.parse_args()
    try:
        # Its own process group, with the SDK's claude under it: aiza's stop
        # kills the group (_kill_claude_container_process).
        os.setpgid(0, 0)
    except OSError:
        pass
    prompt = sys.stdin.read()
    if not prompt.strip():
        emit({"type": "error", "text": "empty prompt"})
        return 2
    try:
        asyncio.run(run(prompt, a.resume, a.cwd))
    except Exception as e:  # noqa: BLE001 -- said to the chat, not a trace
        emit({"type": "error", "text": f"{type(e).__name__}: {str(e)[:1500]}"})
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
