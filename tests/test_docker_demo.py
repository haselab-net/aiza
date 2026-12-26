"""The Docker demo's pieces that do not need Docker (docker/README.md):
the demo login extension, the `sandbox` stand-in, and the two gateway
settings the demo relies on. docker/test.sh builds and runs the image itself.

    python3 -m unittest discover -s tests -v
"""
import http.client
import json
import os
import pwd
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from test_gateway_login import G, load_gateway

ROOT = Path(__file__).resolve().parent.parent
DEMO_EXT = ROOT / "docker" / "ext"
SANDBOX = ROOT / "docker" / "sandbox"
ME = pwd.getpwuid(os.getuid()).pw_name


class DemoLoginTest(unittest.TestCase):
    def setUp(self):
        self.store = Path(tempfile.mkdtemp(prefix="aiza-test-demo-")) / "sessions.json"
        self.secret = self.store.parent / "cookie_secret"
        self.secret.write_bytes(b"test-secret")
        self.saved = (G.SESSION_STORE_PATH, G.SESSION_STORE_LOCK_PATH, G.COOKIE_SECRET_FILE)
        G.SESSION_STORE_PATH, G.SESSION_STORE_LOCK_PATH = self.store, self.store.with_name(".lock")
        G.COOKIE_SECRET_FILE = str(self.secret)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), G.Handler)
        threading.Thread(target=self.server.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        G.SESSION_STORE_PATH, G.SESSION_STORE_LOCK_PATH, G.COOKIE_SECRET_FILE = self.saved
        G.load_extensions(G.EXT_DIR)

    def get(self, path, cookie=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=5)
        headers = {"Cookie": cookie} if cookie else {}
        if host:
            headers["Host"] = host
        c.request("GET", path, headers=headers)
        r = c.getresponse()
        body = r.read()
        c.close()
        return r, body

    def test_without_demo_user_nothing_is_registered(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AIZA_DEMO_USER", None)
            self.assertEqual(G.load_extensions(DEMO_EXT), ["demo"])
        self.assertEqual(G._EXT["GET"], [])
        r, _ = self.get("/agents/demo-login")
        self.assertEqual(r.status, 404)

    def test_demo_login_gives_a_working_session(self):
        with mock.patch.dict(os.environ, {"AIZA_DEMO_USER": ME}):
            G.load_extensions(DEMO_EXT)
        r, body = self.get("/agents/demo-login")
        self.assertEqual(r.status, 302)
        self.assertEqual(r.getheader("Location"), "/agents/")
        self.assertEqual(r.getheader("Content-Length"), "0")   # curl must not wait for a body
        cookie = r.getheader("Set-Cookie").split(";")[0]
        r, body = self.get("/agents/api/me", cookie)
        self.assertEqual((r.status, json.loads(body)), (200, {"username": ME}))

    def test_only_loopback_names_get_a_login(self):
        with mock.patch.dict(os.environ, {"AIZA_DEMO_USER": ME}):
            os.environ.pop("AIZA_DEMO_HOSTS", None)
            G.load_extensions(DEMO_EXT)
        for host in ("localhost:8878", "127.0.0.1", "[::1]:8878", "LOCALHOST"):
            r, _ = self.get("/agents/demo-login", host=host)
            self.assertEqual(r.status, 302, host)
        for host in ("evil.example", "evil.example:8878", "127.0.0.1.evil.example", "[::2]:8878"):
            r, _ = self.get("/agents/demo-login", host=host)
            self.assertEqual(r.status, 403, host)
            self.assertIsNone(r.getheader("Set-Cookie"), host)

    def test_demo_hosts_adds_names(self):
        with mock.patch.dict(os.environ, {"AIZA_DEMO_USER": ME, "AIZA_DEMO_HOSTS": "box.lan, other"}):
            G.load_extensions(DEMO_EXT)
        self.assertEqual(self.get("/agents/demo-login", host="box.lan:8878")[0].status, 302)
        self.assertEqual(self.get("/agents/demo-login", host="evil.example")[0].status, 403)

    def test_unknown_demo_user_fails_the_load(self):
        with mock.patch.dict(os.environ, {"AIZA_DEMO_USER": "no-such-user-aiza-demo"}):
            self.assertEqual(G.load_extensions(DEMO_EXT), [])


class GatewayHostTest(unittest.TestCase):
    def test_default_is_loopback(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AIZA_GATEWAY_HOST", None)
            self.assertEqual(load_gateway().GATEWAY_HOST, "127.0.0.1")

    def test_env_overrides(self):
        with mock.patch.dict(os.environ, {"AIZA_GATEWAY_HOST": "0.0.0.0"}):
            self.assertEqual(load_gateway().GATEWAY_HOST, "0.0.0.0")


class SandboxStandInTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="aiza-test-sbx-"))

    def run_sandbox(self, *args):
        env = {"HOME": str(self.home), "PATH": os.environ["PATH"]}
        return subprocess.run(["sh", str(SANDBOX), *args], capture_output=True, text=True, env=env, timeout=10)

    def test_exec_runs_here_with_sandhome_and_its_own_tmux_dir(self):
        r = self.run_sandbox("--stdin", "exec", "--", "sh", "-c", 'echo "$HOME|$PWD|$TMUX_TMPDIR"')
        self.assertEqual(r.returncode, 0, r.stderr)
        home, cwd, tmux = r.stdout.strip().split("|")
        self.assertEqual(home, str(self.home / "sandhome"))
        self.assertEqual(os.path.realpath(cwd), os.path.realpath(home))
        self.assertEqual(tmux, f"/tmp/aiza-sandbox-{os.getuid()}")

    def test_exec_passes_stdin_and_exit_status(self):
        env = {"HOME": str(self.home), "PATH": os.environ["PATH"]}
        r = subprocess.run(["sh", str(SANDBOX), "--stdin", "exec", "--", "sh", "-c", "cat; exit 3"],
                           input="abc", capture_output=True, text=True, env=env, timeout=10)
        self.assertEqual((r.returncode, r.stdout), (3, "abc"))

    def test_ip_is_loopback(self):
        self.assertEqual(self.run_sandbox("ip").stdout.strip(), "127.0.0.1")
        self.assertEqual(self.run_sandbox("ip", "--box", "x").stdout.strip(), "127.0.0.1")

    def test_anything_else_fails(self):
        r = self.run_sandbox("new", "x")
        self.assertEqual(r.returncode, 2)
        self.assertIn("not available", r.stderr)


if __name__ == "__main__":
    unittest.main()


class HostIsSandboxTest(unittest.TestCase):
    """The Docker version's backend (AIZA_HOST_IS_SANDBOX=1, docker/entrypoint.sh): "host" -- the
    Email box's sessions, its Claude login -- is this same container, so no passkey window for it;
    "root" still needs one, and without the setting "host" does too (2026-11-29)."""

    def test_host_needs_no_window_only_in_the_docker_version(self):
        from test_shared_search import B
        saved = B.HOST_IS_SANDBOX
        self.addCleanup(setattr, B, "HOST_IS_SANDBOX", saved)
        B.HOST_IS_SANDBOX = False
        self.assertTrue(B._location_requires_unlock("host"))
        B.HOST_IS_SANDBOX = True
        self.assertFalse(B._location_requires_unlock("host"))
        self.assertTrue(B._location_requires_unlock("root"))
        self.assertFalse(B._location_requires_unlock("container"))

    def test_only_the_docker_entrypoint_sets_it(self):
        root = Path(__file__).resolve().parent.parent
        self.assertIn("AIZA_HOST_IS_SANDBOX=1", (root / "docker/entrypoint.sh").read_text())
        for p in [root / "bin/aiza-backend", *(root / "systemd").glob("*")]:
            if p.is_file():
                self.assertNotIn("AIZA_HOST_IS_SANDBOX=1", p.read_text(errors="replace"), p)


class MailWithoutRelayTest(unittest.TestCase):
    """The Email box's Claude where its relay is not installed: the Docker version
    starts it with a screen, through its own `sandbox`; anywhere else it is refused (2026-12-26: docker/test.sh's
    Email session was a 400)."""

    def setUp(self):
        import test_kind_place as K
        self.B = B = K.B
        K.KindPlaceTest.setUp(self)
        self.addCleanup(K.KindPlaceTest.tearDown, self)
        (self.mail / "work").mkdir()
        preset = {"command": ["sandbox", "--claude", "--fg", "box", "mail", str(self.mail)], "location": "host", "width": 100}
        p = mock.patch.multiple(B, MAIL_PRESETS={"mail-tui"}, TMUX_PRESETS={**B.TMUX_PRESETS, "mail-tui": preset},
                                PRESETS={**B.PRESETS, "mail-tui": preset}, HOST_IS_SANDBOX=True,
                                BOX_CHAT="/nonexistent/relay", BOX_CHAT_FILTER="/nonexistent/filter",
                                CHAT_RECORD=self.root / "records", _chat_rec=None,
                                resolve_mail_workdir=lambda cwd: str(self.mail / cwd) if cwd else None,
                                list_sessions=lambda on_behalf_of=None: [])
        p.start()
        self.addCleanup(p.stop)

    def test_with_a_screen_through_the_docker_versions_sandbox(self):
        meta = self.B.create_session("mail-tui", "x", cwd="work")
        self.assertFalse(meta.get("chat"))
        self.assertFalse(self.B.chat_is(meta["id"]))
        a = next(a for _, a in self.calls if a[0] == "respawn-pane")
        cmd = a[a.index("--") + 1:]
        self.assertNotIn("--chat", cmd)
        # what the pane runs, with a `claude` that says where it is and what it was given
        bin_ = self.root / "bin"
        bin_.mkdir()
        (bin_ / "sandbox").symlink_to(SANDBOX)
        (bin_ / "claude").write_text('#!/bin/sh\necho "claude|$PWD|$HOME|$*"\n')
        (bin_ / "claude").chmod(0o755)
        r = subprocess.run(cmd[cmd.index("sandbox"):], capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL,
                           env={"HOME": str(self.root), "PATH": f"{bin_}:{os.environ['PATH']}"})
        self.assertEqual(r.returncode, 0, r.stderr)
        name, cwd, home, args = r.stdout.strip().split("|")
        self.assertEqual((name, os.path.realpath(cwd), os.path.realpath(home)),
                         ("claude", os.path.realpath(self.mail / "work"), os.path.realpath(self.mail)))
        self.assertIn(f"--session-id {meta['claude_session_id']}", args)

    def test_one_that_asks_for_a_chat_is_told_there_is_none_here(self):
        # an extension that asks for 会話だけ first starts with a screen on these words
        self.B._ext_chat_next()
        with self.assertRaisesRegex(ValueError, "まだこのホストに入っていません"):
            self.B.create_session("mail-tui", "x", cwd="work")
        self.assertFalse(self.B.create_session("mail-tui", "x", cwd="work").get("chat"))

    def test_refused_anywhere_else(self):
        with mock.patch.object(self.B, "HOST_IS_SANDBOX", False):
            with self.assertRaisesRegex(ValueError, "会話だけの中継が使えません"):
                self.B.create_session("mail-tui", "x", cwd="work")
        self.assertEqual(self.calls, [])

    def test_a_relay_that_is_there_is_used(self):
        with mock.patch.multiple(self.B, BOX_CHAT=__file__, BOX_CHAT_FILTER=__file__):
            self.assertEqual(self.B._new_chat_preset("mail-tui"), ("mail-tui", True))
