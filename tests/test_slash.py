"""/ の候補 (the deployment notes, 2026-12-09): what a chat's composer offers after a "/" -- the built-in
commands of Claude Code or Codex, and the skills and commands from the files that AI reads (the
working directory's, the user's, the managed ones, claude.ai's synced ones, the enabled plugins';
Codex's prompts). Only the front matter of a skill is read; a link out of the box is not followed;
a shell gets none; the owner only.

    python3 -m unittest tests.test_slash -v
"""
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from test_shared_search import B


def skill(d, front, body="BODYTEXT " * 2000):
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(f"---\n{front}\n---\n{body}\n" if front is not None else body)
    return d


class SlashTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.root = root
        sandhome = root / "sandhome"
        (sandhome / "work" / "proj").mkdir(parents=True)
        stubs = {
            "SANDHOME": sandhome,
            "SESSIONS_DIR": root / "devbox-tree",
            "MAIL_SESSIONS_DIR": root / "mail-tree",
            "HOST_SESSIONS_DIR": root / "host-tree",
            "session_roots": lambda: [root / "devbox-tree", root / "mail-tree", root / "host-tree"],
            "SLASH_MANAGED_SKILLS": root / "etc-skills",
            "resolve_workdir": lambda rel, base=None: str(sandhome / rel),
            "_unlockd_call": lambda verb, **fields: {"ok": verb == "status", "unlocked": False},
        }
        for d in ("devbox-tree", "mail-tree", "host-tree"):
            (root / d).mkdir()
        self.saved = {n: getattr(B, n) for n in stubs}
        for n, v in stubs.items():
            setattr(B, n, v)
        cd = sandhome / ".claude"
        skill(cd / "skills" / "mine", "name: mine\ndescription: >\n  My own skill,\n  folded.", "SECRETBODY")
        skill(cd / "skills" / "nofront", None, "SECRETBODY no front matter")
        skill(root / "shared-skills" / "lab-notes", "name: lab-notes\ndescription: \"The lab.\"")
        os.symlink(root / "shared-skills", root / "etc-skills")    # as /etc/claude-code/.claude/skills is
        skill(cd / "skills" / "synced" / "bucket1" / "docx", "name: docx\ndescription: Word files.")
        skill(cd / "skills" / "synced" / "bucket1" / "init", "name: init\ndescription: clashes with a built-in")
        (cd / "commands" / "git").mkdir(parents=True)
        (cd / "commands" / "hello.md").write_text("---\ndescription: Say hello\n---\nSECRETBODY")
        (cd / "commands" / "git" / "push.md").write_text("no front SECRETBODY")
        skill(sandhome / "work" / "proj" / ".claude" / "skills" / "projskill", "description: The project's.")
        outside = root / "outside"
        skill(outside / "leak", "name: leak\ndescription: OUTSIDE")
        os.symlink(outside / "leak", cd / "skills" / "leak")
        # an enabled plugin, and one installed outside ~/.claude/plugins
        p = cd / "plugins" / "cache" / "m" / "plug" / "1"
        skill(p / "skills" / "pskill", "name: pskill\ndescription: From a plugin.")
        (cd / "settings.json").write_text(json.dumps({"enabledPlugins": {"plug@m": True, "evil@m": True, "off@m": False}}))
        (cd / "plugins" / "installed_plugins.json").write_text(json.dumps({"plugins": {
            "plug@m": [{"installPath": str(p)}], "evil@m": [{"installPath": str(outside)}]}}))
        (sandhome / ".codex" / "prompts").mkdir(parents=True)
        (sandhome / ".codex" / "prompts" / "fix.md").write_text("---\ndescription: Fix it\n---\nSECRETBODY")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), B.Handler)
        threading.Thread(target=self.server.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        for n, v in self.saved.items():
            setattr(B, n, v)
        self.tmp.cleanup()

    def make(self, sid, preset="claude-tui", tree="devbox-tree", **extra):
        d = self.root / tree / sid
        d.mkdir()
        (d / "meta.json").write_text(json.dumps({"id": sid, "label": "x", "preset": preset, "cwd": "work/proj", **extra}))
        return sid

    def get(self, path, viewer=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.server.server_port}{path}")
        if viewer:
            req.add_header("X-Aiza-On-Behalf-Of", viewer)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_a_claude_chat_gets_the_files_and_the_built_in_ones(self):
        sid = self.make("aaaa00000001")
        st, got = self.get(f"/sessions/{sid}/slash")
        self.assertEqual(st, 200)
        by = {c["name"]: c for c in got["commands"]}
        self.assertEqual(by["projskill"]["src"], "project")
        self.assertEqual(by["projskill"]["desc"], "The project's.")
        self.assertEqual(by["mine"]["desc"], "My own skill, folded.")
        self.assertEqual(by["nofront"]["desc"], "")
        self.assertEqual(by["hello"]["desc"], "Say hello")
        self.assertIn("git:push", by)
        self.assertEqual(by["lab-notes"]["src"], "managed")
        self.assertEqual(by["docx"]["src"], "synced")
        self.assertIn("anthropic-skills:init", by)                 # a synced one named as a built-in
        self.assertEqual(by["init"]["src"], "builtin")
        self.assertEqual(by["plug:pskill"]["src"], "plugin")
        self.assertEqual(by["compact"]["src"], "builtin")
        self.assertNotIn("leak", by)                               # a link out of the box
        self.assertNotIn("synced", by)
        self.assertFalse([c for c in got["commands"] if "OUTSIDE" in c["desc"]])   # nor a plugin installed outside
        self.assertNotIn("SECRETBODY", json.dumps(got))            # never a body
        self.assertNotIn("BODYTEXT", json.dumps(got))

    def test_codex_gets_its_own(self):
        sid = self.make("aaaa00000002", preset="codex-tui")
        names = [c["name"] for c in self.get(f"/sessions/{sid}/slash")[1]["commands"]]
        self.assertIn("prompts:fix", names)
        self.assertIn("approve", names)
        self.assertNotIn("mine", names)
        self.assertNotIn("rewind", names)

    def test_a_shell_gets_none_and_headless_claude_no_built_in_ones(self):
        self.assertEqual(self.get(f"/sessions/{self.make('aaaa00000003', preset='shell')}/slash")[1]["commands"], [])
        names = [c["name"] for c in self.get(f"/sessions/{self.make('aaaa00000004', preset='claude')}/slash")[1]["commands"]]
        self.assertIn("mine", names)
        self.assertNotIn("compact", names)

    def test_the_owners_only(self):
        sid = self.make("aaaa00000005", shared_with=["bob"])
        self.assertEqual(self.get(f"/sessions/{sid}/slash", "bob")[0], 403)
        self.assertEqual(self.get("/sessions/ffffffffffff/slash")[0], 404)

    def test_codex_usage_only_in_the_owners_devbox_chat(self):
        devbox = self.make("aaaa00000011", preset="codex-chat", tmux_location="container", stopped=False,
                           shared_with=["bob"], shared_read=["reader"], codex_limit={"reset": 123})
        host = self.make("aaaa00000012", preset="host-shell", tree="host-tree",
                         tmux_location="host", launch="codex", stopped=True, codex_limit={"reset": 123})
        root = self.make("aaaa00000013", preset="root-shell", tree="host-tree",
                         tmux_location="root", launch="codex", stopped=True)
        mail = self.make("aaaa00000014", preset="mail-shell", tree="mail-tree",
                         tmux_location="host", launch="codex", stopped=True)
        adopted = self.make("aaaa00000015", preset="codex-chat", tmux_location="container",
                            read_only=True, stopped=True)
        unrecorded = self.make("aaaa00000016", preset="codex-chat", tmux_location="container", stopped=True)
        disguised_mail = self.make("aaaa00000017", preset="codex-chat", tree="mail-tree",
                                   tmux_location="container", stopped=True)
        for sid in (devbox, host, root, mail, adopted, unrecorded):
            self.assertIsNotNone(B.load_meta(sid), sid)
        measurement = {"limit": {"reset": None}, "windows": [{"used": 63, "minutes": 300}],
                       "context": {"used": 2345, "size": 10000}}
        memory = {sid: {"codex_usage_binding": ["a" * 32, "usage-thread"],
                        "codex_limit": measurement["limit"], "codex_windows": measurement["windows"],
                        "codex_context": measurement["context"]}
                  for sid in (devbox, host, root, mail, adopted, unrecorded, disguised_mail)}

        def listed(sid, viewer=None):
            code, body = self.get(f"/sessions?id={sid}", viewer)
            self.assertEqual(code, 200)
            return body["sessions"]

        with patch.multiple(B, _chat_mem=memory, chat_is=lambda sid: sid != unrecorded,
                            ensure_watcher=lambda _: None, expire_links=lambda: None,
                            list_tmux_sessions=lambda *a, **k: {devbox}, xlink_sweep=lambda: None, _load_links=lambda: {}, add_issue_statuses=lambda _: None):
            self.assertEqual(self.get(f"/sessions/{devbox}/codex-usage"), (200, measurement))
            self.assertEqual(listed(devbox)[0]["codex_limit"], measurement["limit"])
            for sid in (host, root, mail, adopted, unrecorded, disguised_mail):
                with self.subTest(sid=sid):
                    self.assertEqual(self.get(f"/sessions/{sid}/codex-usage")[0], 404)
                    rows = listed(sid)
                    if sid != disguised_mail:
                        self.assertEqual(len(rows), 1)
                    self.assertTrue(all("codex_limit" not in row for row in rows))
                    self.assertNotIn("local", {row["src"] for row in B.chat_commands(sid)})
            for viewer in ("bob", "reader", "stranger"):
                with self.subTest(viewer=viewer):
                    self.assertEqual(self.get(f"/sessions/{devbox}/codex-usage", viewer)[0], 403)
                    rows = listed(devbox, viewer)
                    self.assertEqual(len(rows), int(viewer != "stranger"))
                    self.assertTrue(all("codex_limit" not in row for row in rows))


if __name__ == "__main__":
    unittest.main()
