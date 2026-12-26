"""🧳 Desktop からの引っ越し in the backend (the deployment notes, 段1; the 漏洩対策 audit): a tar.gz
read without unpacking -- links, ..-paths, absolute and unrequested ones, the synced skills, caches, look-alike names
and what looks like a secret left out (the secret's file not kept at all); the limits; MCP's env and headers dropped;
settings.json's keys sorted into what goes in by default and what only when picked (never disableAllHooks nor an
unknown key); what is picked put into ~/sandhome/.claude through no link, what was there first into backups/.

    python3 -m unittest tests.test_movein -v
"""
import hashlib
import io
import json
import os
import tarfile
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from test_shared_search import B


def tgz(members):
    """members: [(name, bytes | None for a dir | ("link", target), mode)]"""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for m in members:
            name, data = m[0], m[1]
            mode = m[2] if len(m) > 2 else 0o644
            ti = tarfile.TarInfo(name)
            ti.mode = mode
            if data is None:
                ti.type = tarfile.DIRTYPE
                tf.addfile(ti)
            elif isinstance(data, tuple):
                ti.type = tarfile.SYMTYPE if data[0] == "link" else tarfile.LNKTYPE
                ti.linkname = data[1]
                tf.addfile(ti)
            else:
                ti.size = len(data)
                tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


SETTINGS = {"model": "opus", "theme": "dark", "hooks": {"Stop": []}, "permissions": {"allow": ["Bash(*)"]},
            "env": {"FOO": "<伏せた>"}, "disableAllHooks": True, "someNewKey": 1, "enabledPlugins": {"x@y": True}}


class MoveInTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.saved = {n: getattr(B, n) for n in ("MOVEIN_DIR", "SANDHOME")}
        B.MOVEIN_DIR = root / "state" / "movein"
        B.SANDHOME = root / "sandhome"
        B.SANDHOME.mkdir()
        (B.SANDHOME / ".claude").mkdir()
        self.claude = B.SANDHOME / ".claude"

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        self.tmp.cleanup()

    def receive(self, members, **kw):
        return B.movein_receive(tgz(members), **kw)

    def test_what_passes_and_what_is_left_out(self):
        r = self.receive([
            ("./", None), ("./CLAUDE.md", "私の決まり".encode()), ("./skills/", None),
            ("./skills/mine/SKILL.md", b"---\nname: mine\n---\n"), ("./skills/mine/run.sh", b"echo hi\n", 0o755),
            ("./skills/synced/abc/SKILL.md", b"x"), ("./skills/.trash/x/SKILL.md", b"x"),
            ("./skills/mine/__pycache__/a.pyc", b"x"), ("./commands/go.md", b"go"),
            ("./projects/p/1.jsonl", b"{}"), ("../escape.md", b"x"), ("/etc/passwd", b"x"),
            ("./skills/link", ("link", "/etc/passwd")), ("./skills/hard", ("hard", "CLAUDE.md")),
            ("./.credentials.json", b"{}"), ("./agents/a.md", b"token = abcdefghijklmnopqrstuvwx\n"),
            ("./settings.json", json.dumps(SETTINGS).encode()),
            ("./mcp.json", json.dumps({"gh": {"command": "npx", "args": ["x", "ghp_" + "a" * 36], "env": {"T": "secret"},
                                              "headers": {"A": "b"}}}).encode()),
            ("./plugins.json", json.dumps([{"name": "p", "marketplace": "m", "source": "owner/repo", "junk": 1}]).encode()),
            ("./manifest.json", b'{"from": "desktop", "os": "mac"}'),
        ], rid="0" * 32, sha="f" * 64)
        self.assertEqual(r["id"], "0" * 32)
        s = B.movein_summary()
        self.assertRegex(s["sha256_8"], r"^[0-9a-f]{8}$")           # counted here from the bytes
        paths = {f["path"]: f for f in s["files"]}
        self.assertEqual(sorted(paths), ["CLAUDE.md", "commands/go.md", "skills/mine/SKILL.md", "skills/mine/run.sh"])
        self.assertTrue(paths["skills/mine/run.sh"]["exec"])
        self.assertEqual(paths["CLAUDE.md"]["status"], "new")
        why = {d["path"]: d["why"] for d in s["dropped"]}
        for p in ("skills/synced/abc/SKILL.md", "projects/p/1.jsonl", "../escape.md", "/etc/passwd", ".credentials.json"):
            self.assertIn(p, why)
        self.assertIn("skills/link", why)
        self.assertIn("skills/hard", why)
        self.assertEqual([f["path"] for f in s["flagged"]], ["agents/a.md"])
        self.assertFalse((B.MOVEIN_DIR / ("0" * 32) / "files" / "agents" / "a.md").exists())   # not kept
        self.assertEqual(s["mcp"], {"gh": {"command": "npx", "args": ["x", "<伏せた>"]}})       # env, headers gone
        self.assertEqual(s["plugins"], [{"name": "p", "marketplace": "m", "source": "owner/repo"}])
        kinds = {x["key"]: (x["kind"], x["default"]) for x in s["settings"]}
        self.assertEqual(kinds["model"], ("safe", True))
        self.assertEqual(kinds["hooks"], ("runs", False))
        self.assertEqual(kinds["permissions"], ("permissions", False))
        self.assertEqual(kinds["env"], ("env", False))
        self.assertEqual(kinds["enabledPlugins"], ("outside", False))
        self.assertEqual(kinds["disableAllHooks"], ("never", False))
        self.assertEqual(kinds["someNewKey"], ("unknown", False))

    def test_install_only_what_is_picked_and_the_old_kept(self):
        (self.claude / "CLAUDE.md").write_text("前の決まり")
        (self.claude / "settings.json").write_text(json.dumps({"skipDangerousModePermissionPrompt": True, "model": "sonnet"}))
        self.receive([("CLAUDE.md", "新しい決まり".encode()), ("skills/mine/SKILL.md", b"s"),
                      ("settings.json", json.dumps(SETTINGS).encode())], rid="1" * 32)
        s = B.movein_summary()
        self.assertEqual({f["path"]: f["status"] for f in s["files"]}["CLAUDE.md"], "differs")
        self.assertIn("前の決まり", B.movein_diff("CLAUDE.md")["diff"])
        self.assertEqual(B.movein_diff("CLAUDE.md")["more"], 0)
        r = B.movein_install("1" * 32, ["CLAUDE.md", "skills/mine/SKILL.md", "../x", "settings.json"],
                             ["model", "hooks", "disableAllHooks", "someNewKey"])
        self.assertEqual(r["files"], 2)                                  # settings.json: by key only
        self.assertEqual(r["settings"], ["model", "hooks"])               # never and unknown: not put
        self.assertEqual((self.claude / "CLAUDE.md").read_text(), "新しい決まり")
        cur = json.loads((self.claude / "settings.json").read_text())
        self.assertEqual(cur["model"], "opus")
        self.assertTrue(cur["skipDangerousModePermissionPrompt"])        # kept
        self.assertNotIn("disableAllHooks", cur)
        bdir = self.claude / "backups" / r["backup"]
        self.assertEqual((bdir / "CLAUDE.md").read_text(), "前の決まり")
        self.assertEqual(oct((self.claude / "skills" / "mine" / "SKILL.md").stat().st_mode & 0o777), "0o600")
        with self.assertRaises(LookupError):
            B.movein_install("2" * 32, ["CLAUDE.md"], [])                 # not the one waiting

    def test_never_through_a_link(self):
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        os.symlink(outside, self.claude / "skills")
        self.receive([("skills/mine/SKILL.md", b"s")], rid="3" * 32)
        with self.assertRaises(OSError):
            B.movein_install("3" * 32, ["skills/mine/SKILL.md"], [])
        self.assertEqual(list(outside.iterdir()), [])

    def test_limits_and_look_alikes(self):
        saved = {n: getattr(B, n) for n in ("MOVEIN_MAX_FILES", "MOVEIN_MAX_TOTAL", "MOVEIN_MAX_FILE")}
        B.MOVEIN_MAX_FILES, B.MOVEIN_MAX_TOTAL, B.MOVEIN_MAX_FILE = 2000, 50 * 1024 * 1024, 1024 * 1024
        self.addCleanup(lambda: [setattr(B, n, v) for n, v in saved.items()])
        with self.assertRaises(ValueError):
            B.movein_receive(b"not a tar")
        with self.assertRaises(ValueError):
            B.movein_receive(tgz([(f"skills/s/{i}.md", b"x") for i in range(B.MOVEIN_MAX_FILES + 1)]))
        big = tgz([(f"skills/s/{i}.md", b"\0" * (1024 * 1024 - 1)) for i in range(60)])   # 60 MB unpacked, small packed
        with self.assertRaises(ValueError):
            B.movein_receive(big)
        self.receive([("skills/A/SKILL.md", b"a"), ("skills/a/SKILL.md", b"b"), ("skills/n/café.md", b"c"),
                      ("skills/n/café.md", b"d")])
        s = B.movein_summary()
        self.assertEqual(s["files"], [])
        self.assertEqual(len(s["dropped"]), 4)

    def test_audit_lows(self):
        # L-c: skills and the like only as folders
        self.receive([("skills", b"a file"), ("CLAUDE.md", b"c")], rid="6" * 32)
        s = B.movein_summary()
        self.assertEqual([f["path"] for f in s["files"]], ["CLAUDE.md"])
        self.assertIn("skills", {d["path"] for d in s["dropped"]})
        # L-a: a FIFO where CLAUDE.md is in ~/.claude never stops the list (nor the backup)
        os.mkfifo(self.claude / "CLAUDE.md")
        self.assertEqual(B.movein_summary()["files"][0]["status"], "new")
        # L-d: put in, and what waited is gone at once
        os.unlink(self.claude / "CLAUDE.md")
        B.movein_install("6" * 32, ["CLAUDE.md"], [])
        self.assertIsNone(B.movein_summary())
        self.assertEqual(list(B.MOVEIN_DIR.iterdir()), [])
        # what is cut from a long one is said (the re-audit)
        self.receive([("skills/long/SKILL.md", "\n".join(f"l{i}" for i in range(1000)).encode())], rid="7" * 32)
        self.assertGreater(B.movein_diff("skills/long/SKILL.md")["more"], 0)
        # L-b: what the headers say, the left-out too, has a ceiling; past it the whole is refused
        saved = B.MOVEIN_MAX_DECLARED
        B.MOVEIN_MAX_DECLARED = 3 * 1024 * 1024
        try:
            with self.assertRaises(ValueError):
                B.movein_receive(tgz([(f"skills/s/{i}.md", b"\0" * (B.MOVEIN_MAX_FILE + 1)) for i in range(3)]))
        finally:
            B.MOVEIN_MAX_DECLARED = saved

    def test_taken_in_by_a_file_and_a_cut_leaves_nothing(self):
        data = tgz([("CLAUDE.md", b"c"), ("skills/a/SKILL.md", b"s")])
        path, sha = B.movein_take_in(io.BytesIO(data), len(data), "8" * 32)
        self.assertEqual(sha, hashlib.sha256(data).hexdigest())
        self.assertEqual(oct(path.stat().st_mode & 0o777), "0o600")
        r = B.movein_receive(path, "8" * 32, sha, "file")
        self.assertEqual((r["files"], r["sha256"]), (2, sha))
        self.assertEqual(B.movein_summary()["source"], "file")
        path.unlink()                                                          # (the route's, after reading)
        with self.assertRaises(ValueError):
            B.movein_take_in(io.BytesIO(data[:10]), len(data), "9" * 32)        # cut
        self.assertFalse((B.MOVEIN_DIR / (".in-" + "9" * 32)).exists())
        with self.assertRaises(ValueError):
            B.movein_receive(tgz([("CLAUDE.md", b"c")])[:30], "a" * 32)       # a broken one: no .part left
        self.assertEqual(sorted(p.name for p in B.MOVEIN_DIR.iterdir()), ["8" * 32])
        # what a crash left, two hours on: gone
        old = B.MOVEIN_DIR / (".part-" + "b" * 32)
        old.mkdir()
        os.utime(old, (1, 1))
        B.movein_staging()
        self.assertFalse(old.exists())
        self.assertTrue(B.movein_disk_ok(1))
        self.assertFalse(B.movein_disk_ok(10 ** 15))

    def test_the_audit_of_1gb(self):
        # L1: settings.json and the like 1 MB at most
        big = json.dumps({"model": "x" * (B.MOVEIN_MAX_TOP + 10)}).encode()
        self.receive([("settings.json", big), ("CLAUDE.md", b"c")], rid="e" * 32)
        s = B.movein_summary()
        self.assertEqual(s["settings"], [])
        self.assertIn("settings.json", {d["path"] for d in s["dropped"]})
        # M2: the list by size and sha256; a large or binary one's difference: sizes and sha256 only
        (self.claude / "CLAUDE.md").write_bytes(b"c")
        self.assertEqual(B.movein_summary()["files"][0]["status"], "same")
        (self.claude / "CLAUDE.md").write_bytes(b"d")
        self.assertEqual(B.movein_summary()["files"][0]["status"], "differs")
        self.receive([("skills/b/x.bin", b"\0\1\2"), ("skills/b/long.md", b"y" * (B.MOVEIN_DIFF_MAX + 1))], rid="f" * 32)
        d = B.movein_diff("skills/b/x.bin")
        self.assertTrue(d["big"])
        self.assertEqual(d["sha256"], hashlib.sha256(b"\0\1\2").hexdigest())
        self.assertIsNone(d["cur_size"])
        self.assertTrue(B.movein_diff("skills/b/long.md")["big"])
        # L2: no room, nothing put in
        with unittest.mock.patch.object(B, "MOVEIN_DISK_SPARE", 10 ** 15):
            with self.assertRaises(ValueError):
                B.movein_install("f" * 32, ["skills/b/x.bin"], [])
        self.assertFalse((self.claude / "skills").exists())
        # L2: backups past their size cap: the oldest go, never the newest
        for i, n in enumerate(("movein-20260101-000000", "movein-20260102-000000", "movein-20260103-000000")):
            p = self.claude / "backups" / n
            p.mkdir(parents=True)
            (p / "f").write_bytes(b"z" * 1000)
        with unittest.mock.patch.object(B, "MOVEIN_BACKUPS_MAX", 1500):
            fd = B._movein_claude_fd()
            try:
                B._movein_prune_backups(fd)
            finally:
                os.close(fd)
        self.assertEqual(sorted(p.name for p in (self.claude / "backups").iterdir()), ["movein-20260103-000000"])

    def test_one_waits_at_a_time_and_discard(self):
        self.receive([("CLAUDE.md", b"a")], rid="4" * 32)
        self.receive([("CLAUDE.md", b"b")], rid="5" * 32)
        self.assertEqual(B.movein_summary()["id"], "5" * 32)
        self.assertTrue(B.movein_discard("5" * 32))
        self.assertIsNone(B.movein_summary())



class MoveInRouteTest(unittest.TestCase):
    """POST /movein/receive through the backend's own handler: the gateway's mark only, streamed into a file."""
    import test_share_read as _sr

    def setUp(self):
        self._sr.ShareReadTest.setUp(self)
        self.dirs = tempfile.TemporaryDirectory()
        root = Path(self.dirs.name)
        self.keep = {n: getattr(B, n) for n in ("MOVEIN_DIR", "SANDHOME")}
        B.MOVEIN_DIR, B.SANDHOME = root / "movein", root / "home"
        (root / "home" / ".claude").mkdir(parents=True)

    def tearDown(self):
        for n, v in self.keep.items():
            setattr(B, n, v)
        self.dirs.cleanup()
        self._sr.ShareReadTest.tearDown(self)

    def post(self, path, body, headers):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=30)
        c.request("POST", path, body=body, headers=headers)
        r = c.getresponse()
        out = r.status, json.loads(r.read() or b"{}")
        c.close()
        return out

    def test_only_the_gateways_mark_and_streamed(self):
        data = tgz([("CLAUDE.md", b"c"), ("skills/a/SKILL.md", b"s")])
        rid = "c" * 32
        self.assertEqual(self.post(f"/movein/receive?id={rid}", data, {"Content-Type": "application/gzip"})[0], 404)
        st, r = self.post(f"/movein/receive?id={rid}", data, {"Content-Type": "application/gzip", "X-Aiza-Movein-Receive": "1",
                                                               "X-Aiza-Movein-Source": "file"})
        self.assertEqual(st, 200, r)
        self.assertEqual((r["files"], r["sha256"]), (2, hashlib.sha256(data).hexdigest()))
        self.assertEqual(sorted(p.name for p in B.MOVEIN_DIR.iterdir()), [rid])      # the .in- file gone
        self.assertIn(self.post("/movein/upload", data, {"Content-Type": "application/gzip"})[0], (400, 404))   # gone: the gateway streams
        with unittest.mock.patch.object(B, "movein_disk_ok", lambda n: False):
            st, _ = self.post(f"/movein/receive?id={'d' * 32}", data, {"X-Aiza-Movein-Receive": "1"})
        self.assertEqual(st, 507)

    def get(self, path, headers=None):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=30)
        c.request("GET", path, headers=headers or {})
        r = c.getresponse()
        out = r.status, r.read()
        c.close()
        return out

    def test_sync_routes(self):
        """段3: manifest, apply, forget and down-file only with the gateway's mark; letting a file go down asks for
        the host window (403 unlock_required, as every passkey route)."""
        dev = "e" * 32
        keep = {n: getattr(B, n) for n in ("MOVEIN_SYNC", "MOVEIN_SYNC_DIR", "require_unlock_if_outside_sandbox")}
        B.MOVEIN_SYNC, B.MOVEIN_SYNC_DIR = Path(self.dirs.name) / "sync.json", Path(self.dirs.name) / "sync"
        try:
            for path in (f"/movein/sync/manifest?dev={dev}", f"/movein/sync/apply?dev={dev}&id={'1' * 32}",
                         f"/movein/sync/forget?dev={dev}"):
                self.assertEqual(self.post(path, b"V\t1\nQ\n", {"Content-Type": "text/plain"})[0], 404, path)
            st, r = self.post(f"/movein/sync/manifest?dev={dev}", b"V\t1\nQ\n",
                              {"Content-Type": "text/plain", "X-Aiza-Movein-Sync": dev})
            self.assertEqual((st, r["kinds"]), (200, []))
            self.assertEqual(self.get(f"/movein/sync/down-file?dev={dev}&path=CLAUDE.md&sha={'0' * 64}")[0], 404)
            B.movein_sync_settings(dev, ["rules"], {}, down=["rules"])
            B.movein_sync_manifest(dev, "V\t1\n")
            (B.SANDHOME / ".claude" / "rules").mkdir()
            (B.SANDHOME / ".claude" / "rules" / "n.md").write_bytes(b"n\n")
            B.movein_sync_manifest(dev, "V\t1\n")

            def locked(loc):
                raise B.UnlockRequired("locked", "host")
            B.require_unlock_if_outside_sandbox = locked
            body = json.dumps({"dev": dev, "path": "rules/n.md", "sha": hashlib.sha256(b"n\n").hexdigest(), "choice": "ok"}).encode()
            st, r = self.post("/movein/sync/down-decide", body, {"Content-Type": "application/json"})
            self.assertEqual((st, r.get("unlock_required"), r.get("tier")), (403, True, "host"))
        finally:
            for n, v in keep.items():
                setattr(B, n, v)


if __name__ == "__main__":
    unittest.main()
