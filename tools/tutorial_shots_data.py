"""The made-up world of the tutorial's pictures (tools/tutorial-shots), in the
three languages. Everything here is invented: no real person, title,
conversation or machine. Add to it what a new picture needs."""

LANGS = ("ja", "en", "zh-CN")
ME = "user-a"
OTHER = "user-b"
HOST = "server.example"

# key -> (ja, en, zh-CN)
WORDS = {
    "me": ("利用者A", "User A", "用户A"),
    "other": ("利用者B", "User B", "用户B"),
    "f_research": ("研究", "Research", "研究"),
    "f_lab": ("研究室の仕事", "Lab duties", "实验室事务"),
    "n_conf": ("学会の準備", "Conference preparation", "会议准备"),
    "n_talk": ("発表練習", "Practice talk", "报告演练"),
    "n_qa": ("質疑の準備", "Prepare for Q&A", "问答准备"),
    "n_data": ("実験データの整理", "Organize experiment data", "整理实验数据"),
    "s_fig": ("図3を直す", "Fix Figure 3", "修改图3"),
    "s_train": ("学習の実行", "Training run", "运行训练"),
    "s_slides": ("スライドを作る", "Make the slides", "制作幻灯片"),
    "s_order": ("物品の一覧", "Supply list", "物品清单"),
    "s_notes": ("原稿を書く", "Write the notes", "撰写讲稿"),
    "s_screen": ("モデルの設定", "Model settings", "模型设置"),
    "s_sh": ("動作の確認", "Try it out", "运行检查"),
    "s_login": ("Claude ログイン", "Claude login", "Claude 登录"),
    "s_old": ("要旨の下書き", "Abstract draft", "摘要草稿"),
    "s_shared": ("測定の手順", "Measurement steps", "测量步骤"),
    "n_old": ("前の学会", "Last conference", "上次会议"),
    "n_poster": ("ポスターを作る", "Make the poster", "制作海报"),
    "d_talk": ("何を: 10分の発表のスライドと原稿を作る。\nなぜ: 発表練習の日までに通しで話せるようにするため。\n済みの条件: 時間内に話し終えられる。",
               "What: slides and notes for a 10-minute talk.\nWhy: to rehearse the whole talk on practice day.\nDone when: it fits in the time.",
               "做什么：制作10分钟报告的幻灯片和讲稿。\n为什么：以便在演练日完整讲一遍。\n完成条件：能在规定时间内讲完。"),
    "u_talk": ("学会の発表のスライドを作ってください。", "Please make the slides for the conference talk.", "请制作会议报告的幻灯片。"),
    "a_talk": ("構成の案ができました。先に発表時間を決めてください。",
               "I have an outline. Please choose the talk length first.", "提纲已经拟好。请先决定报告时长。"),
    "q_head": ("発表時間", "Talk length", "报告时长"),
    "q_text": ("発表は何分にしますか？", "How long should the talk be?", "报告多长时间？"),
    "q_1": ("10分", "10 minutes", "10分钟"),
    "q_1d": ("結果を中心に、スライド8枚", "Focus on the results, 8 slides", "以结果为主，8页幻灯片"),
    "q_2": ("15分", "15 minutes", "15分钟"),
    "q_2d": ("背景と方法も説明、スライド12枚", "Background and method too, 12 slides", "也说明背景和方法，12页幻灯片"),
    "t_fig": ("図を確かめてください", "Please check the figure", "请确认图表"),
    "t_slides": ("発表時間を決めてください", "Please choose the talk length", "请决定报告时长"),
    "u_meas": ("測定の手順を表にまとめてください。", "Please put the measurement steps in a table.", "请把测量步骤整理成表格。"),
    "a_meas": ("手順を5つに分けて、表にまとめました。", "I split the steps into five and put them in a table.", "已把步骤分成5步并整理成表格。"),
    "u1": ("図3の凡例が線に重なっています。直してください。",
           "The legend in Figure 3 overlaps the lines. Please fix it.",
           "图3的图例挡住了曲线，请修改一下。"),
    "a1": ("凡例をグラフの外(右側)に移しました。\n\n- 文字の大きさを本文にそろえました\n- fig3.png を書き出し直しました",
           "I moved the legend outside the plot, to the right.\n\n- Matched the font size to the body text\n- Exported fig3.png again",
           "已将图例移到图的右侧外面。\n\n- 字号与正文一致\n- 重新导出了 fig3.png"),
    "u2": ("線の色ももう少し見分けやすくしてください。",
           "Please also make the line colors easier to tell apart.",
           "曲线的颜色也请改得更容易区分。"),
    "a2": ("色覚の違いがあっても見分けられる配色に変え、線の種類も実線と破線に分けました。確かめてください。",
           "I switched to a colorblind-safe palette and used solid and dashed lines. Please check it.",
           "已改用色觉差异者也能区分的配色，并分成实线和虚线。请确认。"),
}


def words(lang):
    i = LANGS.index(lang)
    return {k: v[i] for k, v in WORDS.items()}


def world(lang, now):
    """What the stand-in backend answers, for the page shown in `lang` at `now`
    (seconds). -> {"gets": {path: answer}, "folders": the folders document,
    "events": {session id: [events]}}"""
    w = words(lang)

    def session(sid, key, preset, place, age, **task):
        return {"id": sid, "label": w[key], "preset": preset, "tmux_location": place, "alive": True, "stopped": False,
                "waiting": False, "created_ts": now - age, "cwd": "",
                **({"claude_session_id": "made-up"} if preset in ("claude-chat", "claude-tui") else {}),
                **({"task": dict({"ts": now - age // 2, "seen": True}, **task)} if task else {})}

    fig, train, slides, order = ("a1" * 6, "a2" * 6, "a3" * 6, "a4" * 6)
    notes, screen, sh, login, old, shared = ("a5" * 6, "a6" * 6, "a7" * 6, "a8" * 6, "a9" * 6, "b1" * 6)
    sessions = [
        session(fig, "s_fig", "claude-chat", "container", 1800, state="you", need="check", declared=True,
                text=w["t_fig"]),
        session(train, "s_train", "shell", "container", 7200),
        session(slides, "s_slides", "codex-chat", "container", 5400, state="you", need="decide", declared=True,
                text=w["t_slides"]),
        session(order, "s_order", "claude-chat", "container", 86400, state="snooze", until=now + 86400),
        session(notes, "s_notes", "claude-chat", "container", 1500, state="working"),
        dict(session(old, "s_old", "claude-chat", "container", 9 * 86400), archived=True, alive=False, stopped=True),
    ]
    sessions[2]["codex_resume_id"] = "made-up"
    # chats only some pictures open: not in the list of the others
    extra = {
        "screen": session(screen, "s_screen", "claude-tui", "container", 900, state="working"),
        "shell": session(sh, "s_sh", "shell", "container", 900),
        "login": session(login, "s_login", "claude-login", "container", 60),
    }

    def node(nid, parent, key, sid=None, **more):
        n = {"id": nid, "parent": parent, "title": w[key], "owner": ME, "members": [], "visibility": "self",
             "state": "open", "links": {}, "created_ts": now - 3 * 86400}
        if sid:
            label = next(x["label"] for x in sessions if x["id"] == sid)
            n.update(links={"session": sid}, session_owner=ME, linked_ts=now - 3600, session_label=label)
        n.update(more)
        return n

    root, talk = "n0000000000a1", "n0000000000a2"
    nodes = [
        node(root, None, "n_conf"),
        node(talk, root, "n_talk", slides, desc={"text": w["d_talk"]},
             ball={"kind": "person", "who": ME, "need": "decide", "since": now - 2700},
             helpers=[{"session": notes, "owner": ME, "label": w["s_notes"]}]),
        node("n0000000000a3", root, "n_qa"),
        node("n0000000000a4", None, "n_data", fig, ball={"kind": "person", "who": ME, "need": "check", "since": now - 900}),
        node("n0000000000a5", None, "n_old", state="done", done_ts=now - 20 * 86400),
        node("n0000000000a6", "n0000000000a5", "n_poster", state="done", done_ts=now - 20 * 86400),
    ]
    users = [{"user": ME, "name": w["me"]}, {"user": OTHER, "name": w["other"]}]
    no = {"loggedIn": False, "authMethod": "none"}
    yes = {"loggedIn": True, "authMethod": "claude.ai", "email": f"user-a@{HOST}", "subscriptionType": "max"}
    gets = {
        "/me": {"username": ME, "user": ME},
        "/sessions": {"sessions": sessions},
        "/shared-with-me": {"sessions": [dict(session(shared, "s_shared", "claude-chat", "container", 4000),
                                              owner=OTHER, share_mode="read")]},
        "/session-order": {"order": []},
        "/tree": {"user": ME, "nodes": nodes,
                  "teams": [{"lead": {"owner": ME, "session": slides}, "helpers": [{"owner": ME, "session": notes}]}], "tr_pending": 0, "lang": lang.split("-")[0], "v": "shots",
                  "usage": {}, "lab_users": users},
        "/tree/held": {"held": {}},
        "/lab-users": {"users": users, "me": ME},
        "/capabilities": {"root_shell": False, "login_list": False, "windows_codex": [], "windows_codex_login": False,
                          "board": False, "mailbox": None, "ssh_machines": ["gpu-1", "win-1"], "ssh_keyshare": [],
                          "ssh_desktop": {}, "ssh_asleep": [], "ssh_machines_drives": ["win-1"], "home_pc": False,
                          "home_machines": [],
                          "unlock": {"unlocked": False, "expires_at": None, "enrolled": False, "enrolled_root": False,
                                     "tier": None}},
        "/claude-auth": {"container": yes, "host": no, "ssh:gpu-1": no, "ssh:win-1": no},
        "/codex-auth": {"container": {"loggedIn": True, "text": "Logged in using ChatGPT"},
                        "host": {"loggedIn": False, "text": "Not logged in"}},
    }
    # folders: the tree's roots and the chats that are on no branch
    folders = {"folders": [{"id": "research", "name": w["f_research"], "tree_roots": [root, "n0000000000a4"]},
                           {"id": "lab", "name": w["f_lab"]}],
               "assign": {fig: "research", train: "research", slides: "research", order: "lab"}}
    def log(*items):
        return [dict(e, seq=i + 1, ts=now - 600 + 60 * i) for i, e in enumerate(items)]

    def said(key, text=None):
        return {"type": "user_message", "text": text or w[key]}

    def answer(key, text=None):
        return {"type": "agent_output", "text": text or w[key], "ai": True}

    events = {
        fig: log(said("u1"), {"type": "tool", "text": "Read(plot.py)"}, {"type": "tool", "text": "Bash(python3 plot.py)"},
                 answer("a1"), said("u2"),
                 # its last line gives the turn: the card with the button under the answer
                 answer(None, f"{w['a2']}\n\n状態: 要確認 — {w['t_fig']}")),
        slides: log(said("u_talk"), answer("a_talk"),
                    {"type": "ask", "kind": "question", "ask_id": "q1", "questions": [
                        {"header": w["q_head"], "question": w["q_text"], "multiSelect": False, "options": [
                            {"label": w["q_1"], "description": w["q_1d"]},
                            {"label": w["q_2"], "description": w["q_2d"]}]}]}),
        screen: log(said(None, "/model")),
        sh: log(said(None, "ls"), answer(None, "data  fig3.png  plot.py"),
                said(None, "python3 plot.py"), answer(None, "saved: fig3.png")),
        login: log(answer(None, "Opening browser to sign in...\nIf the browser didn't open, visit:\n"
                                "https://claude.example/oauth/authorize?code=true&state=made-up\n\n"
                                "Paste code here if prompted >")),
    }
    gets[f"/sessions/{fig}/runtime-controls"] = {
        "kind": "claude", "pane": False, "effort": "medium", "efforts": ["low", "medium", "high"], "fast": False,
        "can_fast": True, "can_compact": True, "can_new": True, "can_fork": True, "can_restore": False,
        "context": {"used": 62000, "limit": 200000}, "view_id": "made-up"}
    gets[f"/sessions/{screen}/resize"] = {}
    gets[f"/sessions/{fig}/cc"] = {
        "kind": "chat", "mode": "bypassPermissions", "modes": ["default", "acceptEdits", "plan", "auto", "bypassPermissions"],
        "model": "claude-opus-5-6", "models": ["claude-opus-5-6", "claude-sonnet-5-6"]}
    gets[f"/sessions/{screen}/screen"] = {"text": SCREEN}
    events[shared] = log(said("u_meas"), answer("a_meas"))
    ids = {"shared": shared, "fig": fig, "train": train, "slides": slides, "screen": screen, "shell": sh, "login": login}
    return {"gets": gets, "folders": folders, "events": events, "ids": ids, "extra": extra}


def cowork(world):
    """The same with the other person's chat shared for co-work, so that it can be forked."""
    gets = dict(world["gets"])
    shared = dict(gets["/shared-with-me"]["sessions"][0], share_mode="write", fork_ok=True)
    gets["/shared-with-me"] = {"sessions": [shared]}
    return dict(world, gets=gets, at={shared["id"]: f"/shared/{OTHER}"})


def docker(world):
    """The same as the Docker demo (docker/) has it at first: one user, no other machine, folder or tree."""
    gets = dict(world["gets"])
    gets["/sessions"] = {"sessions": []}
    gets["/shared-with-me"] = {"sessions": []}
    gets["/tree"] = dict(gets["/tree"], nodes=[], teams=[])
    gets["/capabilities"] = dict(gets["/capabilities"], ssh_machines=[], ssh_machines_drives=[])
    return dict(world, gets=gets, folders={"folders": [], "assign": {}})


# the terminal of the chat with a screen: a menu like the AI tool's own (in English there too)
SCREEN = """\
> /model

 Select model

   1. Default (recommended)
 \u276f 2. Opus
   3. Sonnet
   4. Haiku

 Enter to confirm \u00b7 Esc to exit
"""
