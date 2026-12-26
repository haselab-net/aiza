"""🧳 段3a: the PC's sh script (static/aiza-sync.sh) run for real against the backend's sync code, the gateway's
part played by a small server here (its own part is tests/test_gateway_sync.py) and curl by a stand-in that
sends to it. A fake PC's ~/.claude made here only (never a real one, the audit). Checks: setup keeps the key
in ~/.config/aiza-sync (0600) and nowhere on the command line; nothing is read before kinds are ticked; only
the ticked kinds and tied projects are listed; what is wanted goes in; a link is never followed; the second
run sends nothing; a changed file goes in again.

    python3 -m unittest tests.test_sync_script -v
"""
import hashlib
import os
import re
import secrets
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from test_movein_convs import U1, conv
from test_shared_search import B

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "static" / "aiza-sync.sh"
DEV = "b" * 32
KEY = "k" * 40
PD = "-Users-tester-proj"

FAKE_CURL = r'''#!/usr/bin/env python3
import sys, urllib.request
a = sys.argv[1:]
out = code_fmt = url = None
headers, data = {}, None
i = 0
while i < len(a):
    x = a[i]
    if x in ("-o", "-w", "-H", "--data-binary", "--max-time"):
        v = a[i + 1]
        i += 2
        if x == "-o": out = v
        elif x == "-w": code_fmt = v
        elif x == "-H":
            lines = open(v[1:]).read().splitlines() if v.startswith("@") else [v]
            for l in lines:
                k, _, val = l.partition(":")
                headers[k.strip()] = val.strip()
        elif x == "--data-binary": data = open(v[1:], "rb").read()
        continue
    if x.startswith("-"):
        i += 1
        continue
    url = x
    i += 1
with open("ARGS_LOG", "a") as f:
    f.write(" ".join(a) + "\n")
url = url.replace("https://", "http://", 1)
req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
try:
    r = urllib.request.urlopen(req)
    code, body = r.status, r.read()
except urllib.error.HTTPError as e:
    code, body = e.code, e.read()
open(out, "wb").write(body)
if code_fmt: sys.stdout.write(str(code))
'''


class SyncScriptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        names = ("MOVEIN_DIR", "SANDHOME", "MOVEIN_CONVS", "MOVEIN_SYNC", "MOVEIN_SYNC_DIR", "iter_session_dirs",
                 "load_meta", "research_log")
        self.saved = {n: getattr(B, n) for n in names}
        (root / "state").mkdir()
        B.MOVEIN_DIR = root / "state" / "movein"
        B.MOVEIN_CONVS = root / "state" / "movein-convs.json"
        B.MOVEIN_SYNC = root / "state" / "movein-sync.json"
        B.MOVEIN_SYNC_DIR = root / "state" / "movein-sync"
        B.SANDHOME = root / "devbox"
        (B.SANDHOME / ".claude").mkdir(parents=True)
        (B.SANDHOME / "proj").mkdir()
        B.iter_session_dirs = lambda: []
        B.load_meta = lambda sid: None
        B.research_log = lambda *a, **kw: None
        self.box = B.SANDHOME / ".claude"
        # the fake PC
        self.home = root / "pc"
        self.cl = self.home / ".claude"
        (self.cl / "skills" / "a").mkdir(parents=True)
        (self.cl / "skills" / "a" / "SKILL.md").write_text("skill a\n")
        (self.cl / "CLAUDE.md").write_text("pc claude\n")
        (self.cl / "commands").mkdir()
        (self.cl / "commands" / "c.md").write_text("cmd\n")
        (root / "outside").mkdir()
        (root / "outside" / "x.md").write_text("never\n")
        os.symlink(root / "outside", self.cl / "skills" / "linked")
        os.symlink(root / "outside" / "x.md", self.cl / "commands" / "l.md")
        (self.cl / "projects" / PD / "memory").mkdir(parents=True)
        (self.cl / "projects" / PD / f"{U1}.jsonl").write_bytes(conv("hello"))
        os.utime(self.cl / "projects" / PD / f"{U1}.jsonl", (1, 1000))
        (self.cl / "projects" / PD / "memory" / "MEMORY.md").write_text("- m\n")
        (self.cl / "projects" / "-Users-tester-other").mkdir()
        (self.cl / "projects" / "-Users-tester-other" / f"{U1[:-1]}0.jsonl").write_bytes(conv("other"))
        self.bin = root / "bin"
        self.bin.mkdir()
        (self.bin / "curl").write_text(FAKE_CURL.replace("ARGS_LOG", str(root / "curl-args")))
        (self.bin / "curl").chmod(0o755)
        self.args_log = root / "curl-args"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self.handler())
        threading.Thread(target=self.server.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.host = f"127.0.0.1:{self.server.server_port}"
        self.recv = {}
        self.gets = {}
        self.gets_path = lambda p: p          # a test may make the server lie about a path
        self.lists = []

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        for n, v in self.saved.items():
            setattr(B, n, v)
        self.tmp.cleanup()

    def handler(self):
        test = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, code, text):
                b = text.encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                auth = self.headers.get("Authorization") or ""
                m = re.fullmatch(r"/agents/sync/([0-9a-f]{32})/manifest", self.path)
                if m:
                    if m.group(1) != DEV or auth != f"Bearer {KEY}":
                        return self.send(403, "ERR\tno\n")
                    test.lists.append(body.decode())
                    got = B.movein_sync_manifest(DEV, body.decode())
                    out = [f"WANT\t{w}" for w in got["want"]] + [f"SAY\t{x}" for x in got["say"]]
                    out += [f"KIND\t{k}" for k in got.get("kinds") or []] + [f"TIED\t{p}" for p in got.get("tied") or []]
                    if got["want"]:
                        rid, rk = secrets.token_hex(16), secrets.token_urlsafe(32)
                        test.recv[rid] = rk
                        out += [f"RECV\thttps://{test.host}/agents/movein/{rid}", f"KEY\t{rk}"]
                    if got.get("down"):
                        rid, rk = secrets.token_hex(16), secrets.token_urlsafe(32)
                        test.gets[rid] = (rk, got["down"])
                        out += [f"GET\t{i}\t{g['sha']}\t{g['size']}\t{g['old'] or '-'}\t{test.gets_path(g['path'])}"
                                for i, g in enumerate(got["down"])]
                        out += [f"GETURL\thttps://{test.host}/agents/sync/{DEV}/file/{rid}", f"GETKEY\t{rk}"]
                    return self.send(200, "\n".join(out) + "\n")
                m = re.fullmatch(r"/agents/movein/([0-9a-f]{32})", self.path)
                if m and test.recv.pop(m.group(1), None) == auth[7:]:
                    B.movein_receive(body, rid=m.group(1), source="sync", into=B.MOVEIN_SYNC_DIR / DEV / "in")
                    a = B.movein_sync_apply(DEV, m.group(1))
                    return self.send(200, f"OK\t{hashlib.sha256(body).hexdigest()[:8]}\nSAY\t{a['say']}\n")
                self.send(403, "ERR\tno\n")

            def do_GET(self):
                m = re.fullmatch(rf"/agents/sync/{DEV}/file/([0-9a-f]{{32}})/([0-9]+)", self.path)
                auth = self.headers.get("Authorization") or ""
                if not m or m.group(1) not in test.gets or test.gets[m.group(1)][0] != auth[7:]:
                    return self.send(403, "ERR\tno\n")
                g = test.gets[m.group(1)][1][int(m.group(2))]
                body = B.movein_sync_down_file(DEV, g["path"], g["sha"])
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        return H

    def age(self):
        """The fake PC's files older than the script's 60 s (written just now, a file waits for the next run)."""
        for p in self.cl.rglob("*"):
            if p.is_file() and not p.is_symlink():
                os.utime(p, (1000, 1000))

    def run_script(self, *args, stdin=""):
        env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.home), "TMPDIR": self.tmp.name}
        return subprocess.run([os.environ.get("AIZA_SYNC_SH", "sh"), str(SCRIPT), *args], input=stdin, capture_output=True, text=True, env=env, timeout=60)

    def test_setup_then_sync(self):
        r = self.run_script("setup", self.host, DEV, stdin=KEY + "\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        auth = self.home / ".config" / "aiza-sync" / "auth"
        self.assertEqual(auth.stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.home / ".config" / "aiza-sync").stat().st_mode & 0o777, 0o700)
        self.assertNotIn(KEY, r.stdout + r.stderr)
        # nothing ticked: only the projects' names went, nothing read
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("まだ選ばれていません", r.stdout)
        self.assertEqual(len(self.lists), 1)
        self.assertNotIn("F\t", self.lists[0])
        self.assertIn(f"P\t{PD}\t", self.lists[0])
        B.movein_sync_settings(DEV, ["claude_md", "skills", "commands", "convs", "memory"], {PD: "proj"})
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("入れた物 5", r.stdout)
        sent = self.lists[-1]
        self.assertNotIn("linked", sent)                 # a linked folder is never followed
        self.assertNotIn("commands/l.md", sent)          # nor a linked file
        self.assertNotIn("other", "".join(x for x in sent.splitlines() if x.startswith("F")))   # untied project
        self.assertEqual((self.box / "CLAUDE.md").read_text(), "pc claude\n")
        self.assertEqual((self.box / "skills" / "a" / "SKILL.md").read_text(), "skill a\n")
        pkey = "projects/" + B.movein_project_key("proj")
        self.assertEqual((self.box / pkey / f"{U1}.jsonl").read_bytes(), conv("hello"))
        self.assertEqual((self.box / pkey / "memory" / "MEMORY.md").read_text(), "- m\n")
        self.assertFalse((self.box / "skills" / "linked").exists())
        self.assertFalse(self.args_log.read_text().count(KEY))       # never an argument
        # again: nothing to send
        r = self.run_script()
        self.assertIn("送る物はありません", r.stdout)
        # a change on the PC goes in
        (self.cl / "CLAUDE.md").write_text("pc claude 2\n")
        os.utime(self.cl / "CLAUDE.md", (5, 5000))
        r = self.run_script()
        self.assertIn("入れた物 1", r.stdout, r.stdout + r.stderr)
        self.assertEqual((self.box / "CLAUDE.md").read_text(), "pc claude 2\n")

    def test_a_conversation_written_just_now_waits(self):
        self.run_script("setup", self.host, DEV, stdin=KEY + "\n")
        B.movein_sync_settings(DEV, ["convs"], {PD: "proj"})
        os.utime(self.cl / "projects" / PD / f"{U1}.jsonl")          # now
        r = self.run_script()
        self.assertIn("動いている会話 1", r.stdout)
        self.assertFalse((self.box / ("projects/" + B.movein_project_key("proj")) / f"{U1}.jsonl").exists())

    def test_a_bad_receiver_is_refused(self):
        self.run_script("setup", self.host, DEV, stdin=KEY + "\n")
        r = self.run_script("setup", "evil host", DEV, stdin=KEY + "\n")
        self.assertNotEqual(r.returncode, 0)
        r = self.run_script("setup", self.host, DEV, stdin="short\n")
        self.assertNotEqual(r.returncode, 0)


    def test_down_only_what_was_let_go(self):
        self.saved["require_unlock_if_outside_sandbox"] = B.require_unlock_if_outside_sandbox
        B.require_unlock_if_outside_sandbox = lambda loc: None
        self.run_script("setup", self.host, DEV, stdin=KEY + "\n")
        B.movein_sync_settings(DEV, ["skills", "commands", "memory"], {PD: "proj"}, down=["skills", "commands", "memory"])
        self.age()
        self.run_script()
        pkey = "projects/" + B.movein_project_key("proj")
        (self.box / "skills" / "a" / "SKILL.md").write_text("aiza skill a\n")
        (self.box / "skills" / "n").mkdir()
        (self.box / "skills" / "n" / "SKILL.md").write_text("aiza new skill\n")
        (self.box / pkey / "memory" / "note.md").write_text("- aiza note\n")
        (self.box / "commands" / "c.md").write_text("aiza cmd\n")
        r = self.run_script()
        self.assertIn("画面で許すのを待つ物 4", r.stdout, r.stdout + r.stderr)
        self.assertEqual((self.cl / "skills" / "a" / "SKILL.md").read_text(), "skill a\n")     # nothing yet
        h = lambda p: hashlib.sha256((self.box / p).read_bytes()).hexdigest()
        for p in ("skills/a/SKILL.md", "skills/n/SKILL.md", f"{pkey}/memory/note.md", "commands/c.md"):
            B.movein_sync_down_decide(DEV, p, h(p), "ok")
        (self.cl / "commands" / "c.md").write_text("pc changed meanwhile\n")      # the PC's no longer what it was
        os.utime(self.cl / "commands" / "c.md", (5, 5000))
        r = self.run_script()
        self.assertEqual((self.cl / "skills" / "a" / "SKILL.md").read_text(), "aiza skill a\n", r.stdout + r.stderr)
        self.assertEqual((self.cl / "skills" / "n" / "SKILL.md").read_text(), "aiza new skill\n")
        self.assertEqual((self.cl / "projects" / PD / "memory" / "note.md").read_text(), "- aiza note\n")
        self.assertEqual((self.cl / "commands" / "c.md").read_text(), "pc changed meanwhile\n")
        backups = list((self.home / ".config" / "aiza-sync" / "backups").rglob("SKILL.md"))
        self.assertEqual([b.read_text() for b in backups], ["skill a\n"])
        self.assertIn("下ろした物 3", r.stdout, r.stdout + r.stderr)
        self.assertEqual(list(self.cl.rglob(".aiza-sync.*")), [])
        r = self.run_script()
        self.assertNotIn("下ろした物", r.stdout)

    def test_down_never_through_a_link_nor_a_path_not_its_own(self):
        self.saved["require_unlock_if_outside_sandbox"] = B.require_unlock_if_outside_sandbox
        B.require_unlock_if_outside_sandbox = lambda loc: None
        self.run_script("setup", self.host, DEV, stdin=KEY + "\n")
        B.movein_sync_settings(DEV, ["skills"], {}, down=["skills"])
        self.age()
        self.run_script()
        (self.box / "skills" / "linked").mkdir()
        (self.box / "skills" / "linked" / "x.md").write_text("aiza x\n")
        (self.box / "skills" / "z").mkdir()
        (self.box / "skills" / "z" / "SKILL.md").write_text("aiza z\n")
        self.run_script()
        for p in ("skills/linked/x.md", "skills/z/SKILL.md"):
            B.movein_sync_down_decide(DEV, p, hashlib.sha256((self.box / p).read_bytes()).hexdigest(), "ok")
        # the server lies about where z goes: a path the script was never asked about by its kinds
        self.gets_path = lambda p: "settings.json" if p == "skills/z/SKILL.md" else p
        r = self.run_script()
        self.assertEqual((Path(self.tmp.name) / "outside" / "x.md").read_text(), "never\n")   # skills/linked -> outside
        self.assertFalse((self.cl / "settings.json").exists())
        self.assertIn("リンクなので書きません: skills/linked/x.md", r.stdout)
        self.assertIn("下ろした物 0、下ろさなかった物 2", r.stdout)


if __name__ == "__main__":
    unittest.main()
