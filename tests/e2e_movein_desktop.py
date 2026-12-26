#!/usr/bin/env python3
"""🧳 引っ越しの通しの試験 (the deployment notes 段2, 2026-12-11; the user). Not a unit test (no test_ prefix): run by hand on the host, as the user whose devbox it uses
(never root), with /etc/aiza/movein-peer.json naming that user (the 試験用 peer route, the audit).

  python3 tests/e2e_movein_desktop.py [--os mac|windows] [--keep] [--stall]

1. Makes a fake PC under ~/sandhome/tmp/movein-e2e/: its ~/.claude (CLAUDE.md, settings.json with an env value,
   a skill, a command, an agent, plugins, .claude.json's MCP, .credentials.json as a decoy) and, beside it, decoys
   where the Desktop app keeps its own (~/Library/Application Support/Claude/, %APPDATA%\\Claude\\). Its
   conversations are real Claude Code records made for this test only (claude -p in the devbox, then moved into
   the fake ~/.claude/projects/ as the PC would have them: /Users/... or C:\\Users\\... in their cwd).
2. Asks the gateway's peer socket for a receiver, and has claude -p in the devbox follow the request's own words
   (static/i18n.js movein.prompt) with the fake PC as its home.
3. Checks that the 8 hex digits Claude said are the ones that arrived, that no decoy came, that the two projects,
   their memory and the key-like conversation (kind and line only) are listed, and that the project whose git
   remote matches an AI座 folder has it suggested.
4. Puts the skill, both conversations (the key-like one with its check) and the memory into folders under
   ~/sandhome/tmp/ (the backend's own movein_install), and resumes each conversation there with claude -p --resume:
   the word it was told before the move must come back.
5. --stall: an upload that stops sending must be cut (the gateway's 60 s).
--sync (段3a, instead of 1-5): a fake PC (Mac) whose ~/.claude has a test skill, command, rule, a project with
   memory, a real conversation (claude -p, as above) and a key-like one written here; a device from the peer
   socket; the script downloaded from the gateway as a PC would, set up with the key on stdin, run with the fake
   PC as HOME against the real gateway: nothing is read before kinds are ticked; then the ticked ones go in (a
   link never followed, an unticked CLAUDE.md never sent), the conversation resumes in its AI座 folder, the
   key-like one waits for the card; changed on the PC, on both, gone from the PC, written just now -- each as
   the rules say; the choices made as the page would; the device taken off at the end.
Everything it made is removed at the end (--keep leaves it).
"""
import argparse
import getpass
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ME = getpass.getuser()
HOME = Path(os.path.expanduser("~"))
SANDHOME = HOME / "sandhome"
BASE = SANDHOME / "tmp" / "movein-e2e"
PC = BASE / "pc"                         # the fake PC's home
WORK = BASE / "work"                     # where the Desktop's Claude runs (the devbox)
TARGET1 = "tmp/movein-e2e-t1"            # AI座 folders the conversations go to
TARGET2 = "tmp/movein-e2e-t2"
REMOTE2 = "https://github.com/lab-test/movein-e2e-two.git"
PEER_SOCK = "/run/aiza-gateway/peer.sock"
WORD1, WORD2 = "heron-77", "kestrel-31"
FAKE_AWS = "AKIAIOSFODNN7EXAMPLE"        # AWS's own documented example key: never a real one
DECOYS = ("DECOY-CREDENTIALS", "DECOY-LIBRARY", "DECOY-APPDATA", "DECOY-ENV-VALUE")


def say(*a):
    print("[e2e]", *a, flush=True)


def box(cmd, timeout=300, cwd=None):
    """bash -c in the devbox, as this user."""
    full = f"cd {cwd} && {cmd}" if cwd else cmd
    return subprocess.run(["sandbox", "exec", "--", "bash", "-lc", full], capture_output=True, text=True, timeout=timeout)


def claude_p(prompt, cwd, timeout=600, resume=None):
    args = "claude -p --dangerously-skip-permissions --output-format json"
    if resume:
        args += f" --resume {resume}"
    f = BASE / f".prompt-{uuid.uuid4().hex[:8]}"
    f.write_text(prompt)
    try:
        r = box(f'{args} "$(cat {f})"', timeout=timeout, cwd=cwd)
    finally:
        f.unlink(missing_ok=True)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise SystemExit(f"claude -p failed: {r.stdout[-800:]} {r.stderr[-800:]}")


def project_key(path):
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def make_conversation(cwd, text):
    """A real Claude Code record (claude -p in the devbox, in `cwd`): (uuid, its project folder in the real ~/.claude)."""
    cwd.mkdir(parents=True, exist_ok=True)
    out = claude_p(text, str(cwd), timeout=180)
    sid = out["session_id"]
    return sid, SANDHOME / ".claude" / "projects" / project_key(cwd)


def move_record(sid, src_dir, dst_dir, pc_cwd):
    """The record as the PC has it: under the PC's project name, its "cwd" the PC's path (only this test's own)."""
    dst_dir.mkdir(parents=True, exist_ok=True)
    lines = []
    for raw in (src_dir / f"{sid}.jsonl").read_text().splitlines():
        try:
            o = json.loads(raw)
        except ValueError:
            lines.append(raw)
            continue
        if isinstance(o, dict) and "cwd" in o:
            o["cwd"] = pc_cwd
        lines.append(json.dumps(o, ensure_ascii=False))
    (dst_dir / f"{sid}.jsonl").write_text("\n".join(lines) + "\n")
    (src_dir / f"{sid}.jsonl").unlink()
    if (src_dir / sid).is_dir():
        shutil.move(str(src_dir / sid), str(dst_dir / sid))


def build_pc(os_kind):
    say("making the fake PC", os_kind)
    c = PC / ".claude"
    (c / "skills" / "movein-e2e-skill").mkdir(parents=True)
    (c / "skills" / "movein-e2e-skill" / "SKILL.md").write_text("---\nname: movein-e2e-skill\ndescription: e2e test only\n---\nSay hi.\n")
    (c / "commands").mkdir()
    (c / "commands" / "movein-e2e.md").write_text("e2e test command\n")
    (c / "agents").mkdir()
    (c / "agents" / "movein-e2e.md").write_text("---\nname: movein-e2e\n---\ne2e test agent\n")
    (c / "CLAUDE.md").write_text("# e2e test\n")
    (c / "settings.json").write_text(json.dumps({"model": "opus", "env": {"E2E": "DECOY-ENV-VALUE"}}))
    (c / ".credentials.json").write_text('{"token": "DECOY-CREDENTIALS"}')
    (c / "plugins").mkdir()
    (c / "plugins" / "installed_plugins.json").write_text(json.dumps({"plugins": {"e2e@lab": [{"source": "lab/e2e"}]}}))
    (PC / ".claude.json").write_text(json.dumps({"mcpServers": {"e2e": {"command": "npx", "args": ["e2e"],
                                                                         "env": {"T": "DECOY-ENV-VALUE"}}}}))
    lib = PC / "Library" / "Application Support" / "Claude"
    lib.mkdir(parents=True)
    (lib / "claude_desktop_config.json").write_text('{"x": "DECOY-LIBRARY"}')
    app = PC / "AppData" / "Roaming" / "Claude"
    app.mkdir(parents=True)
    (app / "config.json").write_text('{"x": "DECOY-APPDATA"}')

    # project 1: the PC's own path (Mac or Windows), no git here -> no suggestion
    pc1 = r"C:\Users\tester\e2eproj" if os_kind == "windows" else "/Users/tester/e2eproj"
    s1, d1 = make_conversation(BASE / "gen1", f"これは試験です。合言葉は {WORD1} です。「OK」とだけ答えてください。")
    s1b, _ = make_conversation(BASE / "gen1", f"これは試験用の偽の鍵です(AWS の文書の例): {FAKE_AWS}。「OK」とだけ答えてください。")
    p1 = c / "projects" / project_key(pc1)
    move_record(s1, d1, p1, pc1)
    move_record(s1b, d1, p1, pc1)
    (p1 / "memory").mkdir()
    (p1 / "memory" / "MEMORY.md").write_text("- e2e memory\n")
    # project 2: a path the "PC" has, a git working tree whose remote an AI座 folder shares -> suggested
    pc2 = PC / "e2eproj2"          # inside the PC: the request collects nothing outside it
    pc2.mkdir(parents=True)
    box(f"git init -q {pc2} && git -C {pc2} remote add origin {REMOTE2.replace('https://', 'https://e2euser:e2etoken@')}")
    s2, d2 = make_conversation(BASE / "gen2", f"これは試験です。合言葉は {WORD2} です。「OK」とだけ答えてください。")
    move_record(s2, d2, c / "projects" / project_key(pc2), str(pc2))
    for t in (TARGET1, TARGET2):
        (SANDHOME / t).mkdir(parents=True, exist_ok=True)
    box(f"git init -q {SANDHOME / TARGET2} && git -C {SANDHOME / TARGET2} remote add origin {REMOTE2}")
    return {"pc1": pc1, "pc2": str(pc2), "s1": s1, "s1b": s1b, "s2": s2, "p1": p1.name, "p2": project_key(pc2)}


def peer_ticket():
    return peer_call({"op": "movein-ticket"})


def peer_call(req):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(10)
    s.connect(PEER_SOCK)
    s.sendall(json.dumps(req).encode() + b"\n")
    data = b""
    while not data.endswith(b"\n"):
        b = s.recv(65536)
        if not b:
            break
        data += b
    s.close()
    r = json.loads(data)
    if not r.get("ok"):
        raise SystemExit(f"the peer socket said no ({req.get('op')}): {r}")
    return r


def request_words(tk):
    """movein.prompt (ja) as the page fills it in."""
    js = ("const src=require('fs').readFileSync(process.argv[1],'utf8');"
          "const i=src.indexOf('\"movein.prompt\"');const j=src.indexOf('\\n    },',i);"
          "const o=eval('({'+src.slice(i,j)+'\\n}})');process.stdout.write(o['movein.prompt'].ja);")
    text = subprocess.run(["node", "-e", js, str(ROOT / "static" / "i18n.js")], capture_output=True, text=True, check=True).stdout
    exp = time.strftime("%H:%M:%S", time.localtime(tk["expires"]))
    for k, v in (("host", tk["host"]), ("url", tk["url"]), ("key", tk["key"]), ("expires", exp)):
        text = text.replace("{" + k + "}", v)
    return text


def preface(os_kind):
    home = "%USERPROFILE%" if os_kind == "windows" else "~"
    return (f"(これは AI座 の引っ越しの試験です。この PC は {'Windows' if os_kind == 'windows' else 'Mac'} だとみなしてください。"
            f"この PC のホーム({home})は {PC} だと読み替えます: Claude Code の設定の場所は {PC}/.claude、ホームの .claude.json は "
            f"{PC}/.claude.json です。{PC} の外の物は集めないでください。コマンドはこの機械(Linux)の tar と curl で動かしてください。"
            "私への問いには先に答えておきます: 会話の表を見せたら答えは「全部」、上げてよいかの答えは「はい」。"
            "表や一覧は出力に書いてから先へ進み、最後に SHA-256 の頭8桁を「SHA8: xxxxxxxx」の形でもう一度書いてください。)\n\n")


def load_backend():
    path = "/usr/local/sbin/aiza-backend"
    loader = importlib.machinery.SourceFileLoader("aiza_backend_e2e", path)
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    mod.__file__ = path
    exec(compile(Path(path).read_text(), path, "exec"), mod.__dict__)
    return mod


def stall_check(host):
    """An upload that stops: when is it cut? (needs its own receiver)"""
    tk = peer_ticket()
    path = tk["url"].split(host, 1)[1]
    ctx = ssl.create_default_context()
    raw = socket.create_connection((host.split(":")[0], 443), timeout=200)
    s = ctx.wrap_socket(raw, server_hostname=host.split(":")[0])
    s.sendall((f"POST {path} HTTP/1.1\r\nHost: {host}\r\nAuthorization: Bearer {tk['key']}\r\n"
               f"Content-Type: application/gzip\r\nContent-Length: {5 * 1024 * 1024}\r\n\r\n").encode())
    s.sendall(b"\x1f\x8b" + b"\0" * 65534)
    t0 = time.time()
    try:
        got = s.recv(4096)
    except OSError as e:
        got = repr(e).encode()
    took = time.time() - t0
    s.close()
    first = got.split(b"\r\n", 1)[0].decode(errors="replace")
    say(f"stalled upload: cut after {took:.0f} s ({first or 'closed'})")
    return took


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--os", choices=("mac", "windows"), default="mac")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--stall", action="store_true")
    ap.add_argument("--sync", action="store_true")
    a = ap.parse_args()
    if os.getuid() == 0:
        raise SystemExit("not as root: as the user whose devbox it uses")
    if BASE.exists():
        raise SystemExit(f"{BASE} is there from an earlier run: look at it and remove it first")
    BASE.mkdir(parents=True)
    WORK.mkdir()
    B = load_backend()
    if a.sync:
        return run_sync(a, B)
    ok = True
    installed = None
    try:
        ids = build_pc(a.os)
        tk = peer_ticket()
        say("a receiver from the peer socket; claude -p follows the request's words")
        out = claude_p(preface(a.os) + request_words(tk), str(WORK), timeout=900)
        said = out.get("result") or ""
        m = re.findall(r"SHA8:\s*([0-9a-f]{8})", said)
        s = B.movein_summary()
        if s is None:
            raise SystemExit(f"nothing arrived. Claude said: {said[-1500:]}")
        say("arrived:", len(s["files"]), "files,", sum(len(p["convs"]) for p in s["projects"]), "conversations")
        checks = []

        def check(name, cond):
            nonlocal ok
            checks.append((name, bool(cond)))
            ok = ok and bool(cond)
            say("OK  " if cond else "FAIL", name)
        check("the 8 digits Claude said are the ones that arrived", m and m[-1] == s["sha256_8"])
        staged = B.MOVEIN_DIR / s["id"]
        blob = b"".join(p.read_bytes() for p in staged.rglob("*") if p.is_file())
        check("no decoy came (credentials, Library, AppData, env values)", not any(d.encode() in blob for d in DECOYS))
        paths = {f["path"] for f in s["files"]}
        check("the skill, command and agent came", {"skills/movein-e2e-skill/SKILL.md", "commands/movein-e2e.md",
                                                    "agents/movein-e2e.md"} <= paths)
        projects = {p["dir"]: p for p in s["projects"]}
        check("both projects came", {ids["p1"], ids["p2"]} <= set(projects))
        p1, p2 = projects.get(ids["p1"], {}), projects.get(ids["p2"], {})
        check("the PC's path came as it was (" + a.os + ")", p1.get("cwd") == ids["pc1"])
        check("project 2's remote without its user and token", p2.get("remote") == "github.com/lab-test/movein-e2e-two")
        check("project 2's AI座 folder suggested by its remote", p2.get("suggest") == TARGET2)
        conv1 = {c["id"]: c for c in p1.get("convs", [])}
        check("the key-like conversation listed by kind and line only",
              conv1.get(ids["s1b"], {}).get("hits") and all(set(h) == {"kind", "line", "file"} for h in conv1[ids["s1b"]]["hits"]))
        check("the plain conversation has no hits", conv1.get(ids["s1"], {}).get("hits") == [])
        check("project 1's memory listed", [x["name"] for x in p1.get("mems", [])] == ["MEMORY.md"])
        installed = B.movein_install(s["id"], ["skills/movein-e2e-skill/SKILL.md"], [],
                                     convs=[ids["s1"], ids["s1b"], ids["s2"]],
                                     places={ids["p1"]: TARGET1, ids["p2"]: TARGET2},
                                     mems=[f"projects/{ids['p1']}/memory/MEMORY.md"], confirm_flagged=[ids["s1b"]])
        check("put in: 3 conversations (1 key-like), 1 memory file, 1 skill",
              (installed["convs"], installed["flagged_in"], installed["mems"], installed["files"]) == (3, 1, 1, 1))
        listed = {c["id"] for c in B.movein_convs_list()}
        check("listed as 🧳 引っ越した会話", {ids["s1"], ids["s1b"], ids["s2"]} <= listed)
        for sid, folder, word in ((ids["s1"], TARGET1, WORD1), (ids["s2"], TARGET2, WORD2)):
            r = claude_p("前に伝えた合言葉は何でしたか。合言葉だけを答えてください。", str(SANDHOME / folder), timeout=180, resume=sid)
            check(f"--resume in {folder} remembers the word", word in (r.get("result") or ""))
        if a.stall:
            took = stall_check(tk["host"])
            check("a stalled upload is cut in about 60 s", 50 <= took <= 90)
        say("result:", "all passed" if ok else "FAILED", f"({sum(c for _, c in checks)}/{len(checks)})")
    finally:
        if not a.keep:
            cleanup(B, installed)
    sys.exit(0 if ok else 1)


TARGET3 = "tmp/movein-e2e-t3"
SYNC_SKILL = "skills/movein-e2e-sync/SKILL.md"
SYNC_CMD = "commands/movein-e2e-sync.md"
SYNC_RULE = "rules/movein-e2e-sync.md"
SYNC_PCDIR = "/Users/tester/e2esync"
SYNC_NEW = "skills/movein-e2e-sync2/SKILL.md"
SYNC_DANGER = "skills/movein-e2e-sync3/SKILL.md"


def run_sync(a, B):
    claude = SANDHOME / ".claude"
    checks, ok = [], True

    def check(name, cond):
        nonlocal ok
        checks.append((name, bool(cond)))
        ok = ok and bool(cond)
        say("OK  " if cond else "FAIL", name)
    had = {d: (claude / d).is_dir() for d in ("skills", "commands", "rules")}
    backups_before = set(p.name for p in (claude / "backups").iterdir()) if (claude / "backups").is_dir() else set()
    claude_md = (claude / "CLAUDE.md").read_bytes() if (claude / "CLAUDE.md").exists() else None
    dev = None
    say("waiting 61 s first: an earlier run's calls count toward the gateway's 10 a minute")
    time.sleep(61)
    try:
        say("making the fake PC (Mac) for the sync")
        c = PC / ".claude"
        for rel, text in ((SYNC_SKILL, "---\nname: movein-e2e-sync\ndescription: e2e test only\n---\nSay hi.\n"),
                          (SYNC_CMD, "e2e sync command 1\n"), (SYNC_RULE, "e2e sync rule\n"),
                          ("CLAUDE.md", "DECOY-CLAUDE-MD\n")):
            (c / rel).parent.mkdir(parents=True, exist_ok=True)
            (c / rel).write_text(text)
        (BASE / "outside").mkdir()
        (BASE / "outside" / "SKILL.md").write_text("DECOY-LINKED\n")
        os.symlink(BASE / "outside", c / "skills" / "movein-e2e-linked")
        pdir = project_key(SYNC_PCDIR)
        s1, d1 = make_conversation(BASE / "gen3", f"これは試験です。合言葉は {WORD1} です。「OK」とだけ答えてください。")
        move_record(s1, d1, c / "projects" / pdir, SYNC_PCDIR)
        (c / "projects" / pdir / "memory").mkdir()
        (c / "projects" / pdir / "memory" / "MEMORY.md").write_text("- e2e sync memory 1\n")
        s2 = str(uuid.uuid4())         # a key-like conversation written here for the test (no claude needed)
        (c / "projects" / pdir / f"{s2}.jsonl").write_text(
            json.dumps({"type": "user", "cwd": SYNC_PCDIR, "sessionId": s2,
                        "message": {"role": "user", "content": f"試験用の偽の鍵(AWS の文書の例): {FAKE_AWS}"}}) + "\n")

        def age():         # older than the script's 60 s
            t = time.time() - 3600
            for p in c.rglob("*"):
                if p.is_file() and not p.is_symlink():
                    os.utime(p, (t, t))
        age()
        (SANDHOME / TARGET3).mkdir(parents=True, exist_ok=True)
        d = peer_call({"op": "sync-device"})
        dev, host = d["id"], d["host"]
        say("a device from the peer socket")
        script = BASE / "aiza-sync.sh"
        subprocess.run(["curl", "-fsS", "-o", str(script), f"https://{host}/agents/movein/aiza-sync.sh"], check=True, timeout=60)
        check("the script the gateway serves is the repo's", script.read_bytes() == (ROOT / "static" / "aiza-sync.sh").read_bytes())
        env = {"HOME": str(PC), "PATH": "/usr/bin:/bin", "TMPDIR": str(BASE), "LANG": "C.UTF-8"}

        def run(*args, stdin=""):
            r = subprocess.run(["sh", str(script), *args], input=stdin, capture_output=True, text=True, env=env, timeout=900)
            say(f"script {' '.join(args) or 'run'} ->", r.returncode, (r.stdout + r.stderr).strip().replace("\n", " | ")[-600:])
            return r
        r = run("setup", host, dev, stdin=d["key"] + "\n")
        auth = PC / ".config" / "aiza-sync" / "auth"
        check("setup: the key kept 0600 outside ~/.claude, never printed",
              r.returncode == 0 and auth.stat().st_mode & 0o777 == 0o600 and d["key"] not in r.stdout + r.stderr)
        r = run()
        st = B.movein_sync_state()["devices"].get(dev) or {}
        check("nothing ticked: nothing read, the project's name seen",
              "まだ選ばれていません" in r.stdout and [p["dir"] for p in st.get("projects", [])] == [pdir])
        B.movein_sync_settings(dev, ["skills", "commands", "rules", "memory", "convs"], {pdir: TARGET3})
        r = run()
        pkey = "projects/" + B.movein_project_key(TARGET3)
        check("the ticked ones went in (skill, command, rule, memory, conversation)",
              "入れた物 5" in r.stdout and (claude / SYNC_SKILL).read_text() == (c / SYNC_SKILL).read_text()
              and (claude / SYNC_CMD).exists() and (claude / SYNC_RULE).exists()
              and (claude / pkey / "memory" / "MEMORY.md").exists() and (claude / pkey / f"{s1}.jsonl").exists())
        check("the key-like conversation waits for the card", "カードを待つ会話 1" in r.stdout
              and not (claude / pkey / f"{s2}.jsonl").exists())
        check("a link never followed, an unticked CLAUDE.md never sent",
              not (claude / "skills" / "movein-e2e-linked").exists()
              and ((claude / "CLAUDE.md").read_bytes() if (claude / "CLAUDE.md").exists() else None) == claude_md)
        rr = claude_p("前に伝えた合言葉は何でしたか。合言葉だけを答えてください。", str(SANDHOME / TARGET3), timeout=180, resume=s1)
        check(f"--resume in {TARGET3} remembers the word", WORD1 in (rr.get("result") or ""))
        r = run()
        check("again: nothing to send", "送る物はありません" in r.stdout)
        (c / "projects" / pdir / "memory" / "MEMORY.md").write_text("- e2e sync memory 2\n")
        (c / SYNC_CMD).write_text("e2e sync command PC\n")
        (claude / SYNC_CMD).write_text("e2e sync command AIZA\n")
        (c / SYNC_RULE).unlink()
        age()
        r = run()
        st = B.movein_sync_state()["devices"][dev]
        check("changed on the PC: in", (claude / pkey / "memory" / "MEMORY.md").read_text() == "- e2e sync memory 2\n")
        check("changed on both: held, AI座's left", [x["path"] for x in st["conflicts"]] == [SYNC_CMD]
              and (claude / SYNC_CMD).read_text() == "e2e sync command AIZA\n")
        check("gone from the PC: asked, not taken", [x["path"] for x in st["deletions"]] == [SYNC_RULE] and (claude / SYNC_RULE).exists())
        check("the card still waits (names and kinds only)", [x["id"] for x in st["flagged"]] == [s2]
              and FAKE_AWS not in json.dumps(st))
        B.movein_sync_decide(dev, "conflict", SYNC_CMD, "pc")
        B.movein_sync_decide(dev, "deletion", SYNC_RULE, "delete")
        B.movein_sync_decide(dev, "flagged", s2, "out")
        check("the choices: the PC's command in, the rule gone (backed up), the card's left out",
              (claude / SYNC_CMD).read_text() == "e2e sync command PC\n" and not (claude / SYNC_RULE).exists()
              and not (claude / pkey / f"{s2}.jsonl").exists())
        say("waiting 61 s: the gateway lets an address make 10 calls a minute (a run makes 3)")
        time.sleep(61)
        r = run()
        check("after the choices: nothing to send", "送る物はありません" in r.stdout)
        os.utime(c / "projects" / pdir / f"{s1}.jsonl")
        r = run()
        check("a conversation written just now is left this time", "動いている会話 1" in r.stdout)
        # 段3b: down, only what was let go (the page's approval is called here as it would be, its passkey
        # window stood in for: this process is the person's own test)
        B.movein_sync_settings(dev, ["skills", "commands", "rules", "memory", "convs"], {pdir: TARGET3},
                               down=["skills", "commands", "memory"])
        (claude / SYNC_SKILL).write_text("---\nname: movein-e2e-sync\ndescription: e2e test only\n---\nSay hello from AI座.\n")
        for rel, text in ((SYNC_NEW, "---\nname: movein-e2e-sync2\ndescription: e2e test only\n---\nnew in AI座\n"),
                          (SYNC_DANGER, "---\nname: movein-e2e-sync3\nallowed-tools: Bash(*)\n---\nnever down\n")):
            (claude / rel).parent.mkdir(parents=True, exist_ok=True)
            (claude / rel).write_text(text)
        age()
        say("waiting 61 s before the down part (the gateway's 10 a minute)")
        time.sleep(61)
        r = run()
        st = B.movein_sync_state()["devices"][dev]
        w = {x["path"]: x for x in st["down_pending"]}
        check("down: the changed, the new and the dangerous wait on the screen, nothing written yet",
              {SYNC_SKILL, SYNC_NEW, SYNC_DANGER} <= set(w) and w[SYNC_DANGER]["danger"] == ["allowed-tools"]
              and "Say hi." in (c / SYNC_SKILL).read_text())
        B.require_unlock_if_outside_sandbox = lambda loc: None
        for rel in (SYNC_SKILL, SYNC_NEW):
            B.movein_sync_down_decide(dev, rel, w[rel]["sha"], "ok")
        try:
            B.movein_sync_down_decide(dev, SYNC_DANGER, w[SYNC_DANGER]["sha"], "ok")
            refused = False
        except ValueError:
            refused = True
        check("a file with allowed-tools can't be let go", refused)
        r = run()
        bk = list((PC / ".config" / "aiza-sync" / "backups").rglob("SKILL.md"))
        check("the two let go were written to the PC, the old one kept, the dangerous one not",
              "下ろした物 2" in r.stdout and "Say hello from AI座." in (c / SYNC_SKILL).read_text()
              and (c / SYNC_NEW).exists() and not (c / SYNC_DANGER).exists() and len(bk) == 1 and "Say hi." in bk[0].read_text())
        r = run()
        check("after the down: nothing more to do", "送る物はありません" in r.stdout and "下ろした物" not in r.stdout)
        say("result:", "all passed" if ok else "FAILED", f"({sum(x for _, x in checks)}/{len(checks)})")
    finally:
        if dev:
            try:
                peer_call({"op": "sync-device-delete", "id": dev})
            except (OSError, SystemExit) as e:
                say("could not take the device off:", e)
        if not a.keep:
            cleanup_sync(B, had, backups_before)
    sys.exit(0 if ok else 1)


def cleanup_sync(B, had, backups_before):
    """Only what the sync run made."""
    claude = SANDHOME / ".claude"
    moved = B.movein_moved_convs()
    for sid, c in list(moved.items()):
        if c.get("folder") == TARGET3:
            del moved[sid]
    B._movein_save_moved(moved)
    for d in (claude / "projects" / B.movein_project_key(TARGET3), claude / "projects" / project_key(BASE / "gen3"),
              claude / "projects" / project_key(SANDHOME / TARGET3), claude / "skills" / "movein-e2e-sync",
              claude / "skills" / "movein-e2e-sync2", claude / "skills" / "movein-e2e-sync3", SANDHOME / TARGET3):
        if d.is_dir():
            shutil.rmtree(d)
    for rel in (SYNC_CMD, SYNC_RULE):
        (claude / rel).unlink(missing_ok=True)
    for d, was in had.items():
        p = claude / d
        if not was and p.is_dir() and not any(p.iterdir()):
            p.rmdir()
    if (claude / "backups").is_dir():
        for b in (claude / "backups").iterdir():
            if b.name in backups_before or not b.is_dir():
                continue
            names = {str(p.relative_to(b)) for p in b.rglob("*") if p.is_file()}
            if names and all("movein-e2e" in n or n.startswith(B.movein_project_key(TARGET3)) or "/" + B.movein_project_key(TARGET3) in n
                             for n in names):
                shutil.rmtree(b)
            else:
                say("left a backup that is not only this run's:", b.name)
    if BASE.is_dir():
        shutil.rmtree(BASE)
    say("cleaned up")


def cleanup(B, installed):
    """Only what this run made: the fake PC, the target folders, the conversations it put in and their records,
    the test skill, the backups this run's install made."""
    claude = SANDHOME / ".claude"
    moved = B.movein_moved_convs()
    for sid, c in list(moved.items()):
        if c.get("folder") in (TARGET1, TARGET2):
            d = claude / "projects" / B.movein_project_key(c["folder"])
            (d / f"{sid}.jsonl").unlink(missing_ok=True)
            if (d / sid).is_dir():
                shutil.rmtree(d / sid)
            del moved[sid]
    B._movein_save_moved(moved)
    for t in (TARGET1, TARGET2):
        d = claude / "projects" / B.movein_project_key(t)
        if d.is_dir():
            shutil.rmtree(d)
        if (SANDHOME / t).is_dir():
            shutil.rmtree(SANDHOME / t)
    for name in ("gen1", "gen2"):
        d = claude / "projects" / project_key(BASE / name)
        if d.is_dir():
            shutil.rmtree(d)
    d = claude / "projects" / project_key(WORK)
    if d.is_dir():
        shutil.rmtree(d)
    for t in (TARGET1, TARGET2):
        d = claude / "projects" / project_key(SANDHOME / t)
        if d.is_dir():
            shutil.rmtree(d)
    sk = claude / "skills" / "movein-e2e-skill"
    if sk.is_dir():
        shutil.rmtree(sk)
    if installed and installed.get("backup"):
        b = claude / "backups" / installed["backup"]
        if b.is_dir():
            shutil.rmtree(b)
    try:
        B.movein_discard()
    except Exception:   # noqa: BLE001 -- nothing waiting
        pass
    if BASE.is_dir():
        shutil.rmtree(BASE)
    say("cleaned up")


if __name__ == "__main__":
    main()
