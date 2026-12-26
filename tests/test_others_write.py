"""An AI with confirmations, on the host or as root, in a folder a place with less may write to:
one line in the chat says so, and the start is the same.

    python3 -m unittest discover -s tests -v
"""
import json
import os
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import test_kind_place as K
from test_kind_place import B


class FolderTest(unittest.TestCase):
    def test_the_hosts(self):
        with mock.patch.object(B, "SANDHOME", Path("/h/u/sandhome")):
            for folder, want in (("/h/u/sandhome", True), ("/h/u/sandhome/a/b", True), ("/h/u/sandhome/../x", False),
                                 ("/h/u", False), ("/h/u/sandhome2", False), (None, False)):
                self.assertIs(B.others_write("host", folder), want, folder)
            self.assertFalse(B.others_write("container", "/h/u/sandhome/a"))
            self.assertFalse(B.others_write("ssh:m", "/h/u/sandhome/a"))

    def test_the_email_boxs(self):
        with mock.patch.object(B, "SANDHOME", Path("/h/u/sandhome")):
            for box, want in (({"dir": Path("/h/u/box")}, True), (None, False)):
                with mock.patch.object(B, "MAILBOX", box):
                    self.assertIs(B.others_write("host", "/h/u/box"), want)
                    self.assertIs(B.others_write("host", "/h/u/box/a"), want)
                    self.assertFalse(B.others_write("host", "/h/u/box2"))
                    self.assertTrue(B.others_write("host", "/h/u/sandhome/a"))

    def test_a_link_into_it(self):
        with mock.patch.object(B, "SANDHOME", Path("/h/u/sandhome")), \
             mock.patch.object(B.os.path, "realpath", lambda p: "/h/u/sandhome/a" if p == "/srv/link" else str(p)):
            self.assertTrue(B.others_write("host", "/srv/link"))

    def test_roots(self):
        #        path: (owner, group, mode)
        tree = {"/": (0, 0, 0o755), "/srv": (0, 0, 0o755), "/srv/own": (0, 0, 0o755), "/srv/team": (0, 50, 0o2775),
                "/srv/team/x": (0, 0, 0o755), "/srv/g0": (0, 0, 0o775), "/srv/read": (0, 50, 0o750),
                "/srv/u": (1001, 1001, 0o700), "/srv/u/x": (0, 0, 0o755), "/tmp": (0, 0, 0o1777), "/tmp/mine": (0, 0, 0o755),
                "/tmp/theirs": (1001, 1001, 0o755), "/srv/shut": (0, 0, 0o700), "/srv/shut/x": (1001, 1001, 0o777)}

        def fake(path):
            if str(path) not in tree:
                raise PermissionError(13, "x")
            uid, gid, mode = tree[str(path)]
            return SimpleNamespace(st_uid=uid, st_gid=gid, st_mode=0o040000 | mode)

        with mock.patch.object(B.os, "stat", fake), mock.patch.object(B.os.path, "realpath", str):
            for folder, want in (("/srv/own", False), ("/srv/team", True), ("/srv/team/x", True), ("/srv/g0", False),
                                 ("/srv/read", False), ("/srv/u", True), ("/srv/u/x", True), ("/tmp", True), ("/tmp/mine", False),
                                 ("/tmp/theirs", True), ("/srv/shut/x", False), ("/srv/own/unknown", False), (None, False)):
                self.assertIs(B.others_write("root", folder), want, folder)


class StartTest(unittest.TestCase):
    typed, respawned = K.KindPlaceTest.typed, K.KindPlaceTest.respawned

    def setUp(self):
        K.KindPlaceTest.setUp(self)
        self.addCleanup(K.KindPlaceTest.tearDown, self)
        self.shared = True
        for name, v in {"others_write": lambda loc, cwd: self.shared and loc in B.OTHERS_WRITE_NOTE,
                        "resolve_host_workdir": lambda c: c, "resolve_root_workdir": lambda c: c, "resolve_workdir": lambda c: c,
                        "_accept_workspace_trust_if_shown": lambda *a, **k: None, "_start_runtime": lambda p, *a: (p, not self.screen),
                        "_register_root_codex_tui_run": lambda *a: None}.items():
            p = mock.patch.object(B, name, v)
            p.start()
            self.addCleanup(p.stop)

    def start(self, preset, skip, **kw):
        """(what the chat says about it, what was started)"""
        self.calls.clear()
        self.screen = bool(kw) or preset in ("claude-tui", "claude-chat")
        meta = B.create_session(preset, "x", cwd="/srv/x", skip_permissions=skip, **kw)
        events = B.session_dir(meta["id"]) / "events.jsonl"
        said = [json.loads(x).get("text") for x in events.read_text().splitlines()] if events.exists() else []
        return ([k for k, v in B.OTHERS_WRITE_NOTE.items() for t in said if t == v],
                str([self.typed(), self.respawned()]).replace(meta["id"], "ID").replace(str(meta.get("claude_session_id")), "CONV"))

    def test_said_once_and_the_start_is_the_same(self):
        screen = {"_attach": B._ATTACH_SCREEN}
        for preset, skip, kw, want in (
                ("claude-host", False, {}, ["host"]), ("claude-host", False, screen, ["host"]),
                ("codex-host", False, screen, ["host"]), ("claude-root", False, screen, ["root"]),
                ("claude-root", True, screen, ["root"]), ("codex-root", False, screen, ["root"]),
                # without confirmations, a bare shell, the devbox
                ("claude-host", True, screen, []), ("host-shell", False, screen, []), ("root-shell", False, screen, []),
                ("claude-tui", False, screen, []), ("claude-chat", False, {}, [])):
            with self.subTest(preset=preset, skip=skip, kw=kw):
                self.shared = True
                said, started = self.start(preset, skip, **kw)
                self.assertEqual(said, want)
                self.shared = False
                self.assertEqual(self.start(preset, skip, **kw), ([], started))


if __name__ == "__main__":
    unittest.main()
