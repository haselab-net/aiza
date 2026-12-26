"""Real gateway-to-wrapper control traffic, with nonroot synthetic identities."""
import contextlib
import getpass
import http.client
from http.server import ThreadingHTTPServer
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import shlex
import signal
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
THIS = Path(__file__).resolve()
USER = getpass.getuser()
SID = "aaaaaaaaaa01"
THREAD = "019a0000-0000-7000-8000-000000000001"
MODEL = "fixture-old"
NEW_MODEL = "fixture-new"
WINDOW = "a" * 48
HOST = "root-fixture.test"


def load_script(name):
    path = str(ROOT / "bin" / name)
    loader = importlib.machinery.SourceFileLoader("isolated_" + name.replace("-", "_"), path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def run_unlockd(root, unlock_key, account):
    tempfile.tempdir = str(root)
    from unlockd_cases import load_daemon

    daemon = load_daemon()
    now = time.time()
    daemon._unlocks[account] = {unlock_key: daemon.UnlockWindow(now, now + 70, "root", WINDOW)}
    daemon._ROOT_CODEX_RELAY_DIR = root / "relay"
    daemon._ROOT_CODEX_RELAY_UID = os.geteuid()
    daemon._revoke_access = lambda _user: True
    daemon._audit = lambda *a, **kw: None

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            daemon._handle_conn(self.request)

    with socketserver.ThreadingUnixStreamServer(str(root / "unlock.sock"), Handler) as server:
        server.daemon_threads = True
        server.serve_forever()


def run_relay(root, unlockd_pid, account):
    relay = load_script("aiza-chat-relay")
    relay.CODEX_CHAT = str(root / "codex-wrapper")
    relay.in_users_window = lambda user: user == account

    def fixture_directory(parent, name, mode=0o711):
        try:
            os.mkdir(name, mode, dir_fd=parent)
        except FileExistsError:
            pass
        fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        if os.fstat(fd).st_uid != os.geteuid():
            os.close(fd)
            raise PermissionError("wrong fixture directory owner")
        return fd

    def fixture_window(user, *, generation=None):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(1)
            client.connect(str(root / "unlock.sock"))
            pid, uid, _ = relay.struct.unpack("3i", client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if pid != unlockd_pid or uid != os.geteuid():
                return False
            with client.makefile("rwb") as stream:
                req = {"verb": "status", "user": user, "tier": "root"}
                if generation is not None:
                    req.update(verb="authz", generation=generation)
                stream.write((json.dumps(req) + "\n").encode())
                stream.flush()
                status = json.loads(stream.readline())
        if status.get("ok") is not True or status.get("expires_at", 0) <= time.time():
            return False
        if generation is not None:
            return status.get("generation") == generation
        return status.get("unlocked") is True and status.get("tier") == "root"

    def fixture_peer_uid(conn):
        pid, uid, _ = relay.struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        return 0 if pid == unlockd_pid and uid == os.geteuid() else uid

    session_dir = relay.session_dir
    relay.session_dir = lambda user, sid: session_dir(user, sid, base=str(root / "relay"))
    relay.root_dir = fixture_directory
    relay.window_open = fixture_window
    relay.peer_uid = fixture_peer_uid
    if (root / "claude-shim").exists():
        cmd = str(root / "claude-shim")
        relay.CLAUDE_MODE_COMMANDS = (cmd,)
        relay.CLAUDE_MODE_OWNER_UID = os.geteuid()
        return relay.main([account, SID, "--", cmd, "--permission-mode", "auto", "-p",
                           "--input-format", "stream-json", "--output-format", "stream-json",
                           "--verbose", "--include-partial-messages", "--replay-user-messages",
                           "--permission-prompt-tool", "stdio"])
    return relay.main([account, SID, "--", relay.CODEX_CHAT])


def run_wrapper(root):
    from codex_root_control_input import CONTROL_FD_ENV, _RootControlReceiver

    wrapper = load_script("aiza-codex-chat")
    wrapper.CODEX = str(root / "synthetic-app-server")

    def fixture_receiver(handler):
        fd = int(os.environ.pop(CONTROL_FD_ENV))
        os.set_inheritable(fd, False)
        dispatcher = socket.socket(fileno=fd)
        return _RootControlReceiver(dispatcher, handler, os.getppid(), os.geteuid())

    wrapper.load_root_control_helper = lambda: SimpleNamespace(start_root_control_receiver=fixture_receiver)
    sys.argv = [wrapper.__file__]
    return wrapper.main()


def run_app_server(root):
    model = MODEL
    with (root / "rpc.jsonl").open("a", buffering=1) as trace:
        for line in sys.stdin:
            req = json.loads(line)
            method = req["method"]
            args = req.get("params", {})
            trace.write(json.dumps({"method": method, "params": args}) + "\n")
            if "id" not in req:
                continue
            if method == "thread/start":
                result = {"thread": {"id": THREAD}, "model": model}
            elif method == "model/list":
                # The first HTTP request may reach the relay before wrapper startup completes.
                time.sleep(0.1)
                result = {"data": [{"model": MODEL}, {"model": NEW_MODEL}]}
            elif method == "thread/settings/update":
                if args.get("threadId") != THREAD:
                    print(json.dumps({"id": req["id"], "error": {"code": -32602, "message": "wrong thread"}}),
                          flush=True)
                    continue
                model = args.get("model", model)
                observed = {key: args[key] for key in ("model", "collaborationMode") if key in args}
                print(json.dumps({"method": "thread/settings/updated", "params": {
                    "threadId": THREAD, "threadSettings": observed}}), flush=True)
                result = {}
            elif method == "thread/read":
                # The real result shape used by the wrapper omits effective mode.
                result = {"thread": {"id": THREAD, "model": model}}
            else:
                result = {}
            print(json.dumps({"id": req["id"], "result": result}), flush=True)
    return 0


@unittest.skipIf(os.geteuid() == 0, "nonroot isolated root-Codex fixture only")
class RootChatHttpFixture:
    engine = "codex"

    def setUp(self):
        from test_codex_display import B
        from test_gateway_login import load_gateway

        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.stack, self.B, self.G = stack, B, load_gateway()
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="aiza-rc-")))
        self.relay_dir = self.root / "relay" / USER / SID
        (self.root / "relay").mkdir(mode=0o700)
        self.chat_state = {"off": 0, "gen": 1, "pending": {}}
        self.tail = None
        self.meta = {"id": SID, "preset": "root-shell", "launch": self.engine, "tmux_location": "root", "alive": True}
        secret = self.root / "cookie-secret"
        secret.write_bytes(b"s" * 32)
        backend_path = str(self.root / "backend.sock")
        stack.enter_context(patch.multiple(
            self.G, COOKIE_SECRET_FILE=str(secret), SESSION_STORE_PATH=self.root / "browser.json",
            SESSION_STORE_LOCK_PATH=self.root / "browser.lock",
            backend_socket_path_for=lambda user: backend_path if user == USER else self.fail("wrong owner backend")))
        stack.callback(self.close_gateway_pool, backend_path)
        self.cookie, _ = self.G.make_session_cookie(USER)
        chain = self.G.check_and_rotate_session(self.cookie)[3]
        self.unlock_key = self.G.unlock_key_for(chain)
        self.gateway = self.serve(ThreadingHTTPServer(("127.0.0.1", 0), self.G.Handler))

        stack.enter_context(patch.multiple(
            B, ROOT_CHAT_DIR=self.root / "relay", UNLOCKD_SOCK_PATH=str(self.root / "unlock.sock"),
            load_meta=lambda sid: self.meta if sid == SID else None, spawn_kind_of=lambda _sid: "root",
            chat_is=lambda sid: sid == SID, chat_ssh=lambda _sid: None, _codex_conv_of=lambda _sid: THREAD,
            _chat_state=lambda _sid: self.chat_state, _chat_state_save=lambda _sid: None,
            _codex_control_views={}, _codex_control_pending=set(), _codex_control_epoch=0,
            _codex_display_waiters={}, _codex_control_waiters={}))
        self.serve(B.UnixHTTPServer(backend_path, B.Handler))
        self.manager = self.launch("unlockd", self.unlock_key, USER)
        self.wait_listening(self.root / "unlock.sock", self.manager)
        stack.callback(self.join_tail)
        if self.engine == "claude":
            self.shim("claude-shim", "claude")
        self.shim("codex-wrapper", "wrapper")
        self.shim("synthetic-app-server", "appserver")
        self.relay = self.launch("relay", str(self.manager.pid), USER)
        self.wait_listening(self.relay_dir / "out.sock", self.relay)
        self.tail = threading.Thread(target=B._tail_chat_root, args=(SID,), daemon=True)
        self.tail.start()
        stack.callback(self.meta.update, stopped=True)

    def close_gateway_pool(self, backend_path):
        with self.G._pool_lock:
            for _, connection in self.G._pool.pop(backend_path, []):
                connection.close()

    def join_tail(self):
        if self.tail is not None:
            self.tail.join(4)

    def serve(self, server):
        self.stack.callback(server.server_close)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.stack.callback(server.shutdown)
        return server

    def shim(self, name, role):
        target = self.root / name
        argv = [sys.executable, str(THIS), "--fixture", role, str(self.root)]
        target.write_text("#!/bin/sh\nexec " + shlex.join(argv) + '\n')
        target.chmod(0o700)

    def launch(self, role, *args):
        output = self.stack.enter_context((self.root / (role + ".log")).open("wb"))
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.root), "USER": USER, "LOGNAME": USER,
               "PYTHONPATH": os.pathsep.join(str(ROOT / name) for name in ("tests", "lib")),
               "PYTHONDONTWRITEBYTECODE": "1"}
        process = subprocess.Popen([sys.executable, str(THIS), "--fixture", role, str(self.root), *args],
                                   cwd=self.root, env=env, stdout=output, stderr=output, start_new_session=True)
        process.fixture_stopped = False
        self.stack.callback(self.stop_process, process)
        return process

    @staticmethod
    def stop_process(process):
        if process.fixture_stopped:
            return
        process.fixture_stopped = True
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=2)

    def wait_listening(self, path, process):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and process.poll() is None:
            with socket.socket(socket.AF_UNIX) as conn:
                try:
                    conn.connect(str(path))
                except OSError:
                    time.sleep(0.01)
                else:
                    return
        self.fail(f"fixture failed to start {path.name}: {self.fixture_logs()}")

    def fixture_logs(self):
        paths = sorted(self.root.glob("*.log"))
        error_path = self.relay_dir / "err"
        if error_path.exists():
            paths.append(error_path)
        return {p.name: p.read_text(errors="replace")[-2000:] for p in paths}

    def http(self, method="GET", body=None, *, cookie=None, path=None):
        headers = {"Cookie": f"{self.G.SESSION_COOKIE}={cookie or self.cookie}", "Host": HOST,
                   "Origin": f"https://{HOST}", "Content-Type": "application/json", "Connection": "close"}
        connection = http.client.HTTPConnection("127.0.0.1", self.gateway.server_port, timeout=18)
        try:
            connection.request(method, self.G.BASE_PATH + (path or f"/api/sessions/{SID}/codex-display"),
                               json.dumps(body) if body is not None else None, headers)
            response = connection.getresponse()
            return response.status, response.getheader("Cache-Control"), json.loads(response.read())
        finally:
            connection.close()

    def rpc(self):
        return [json.loads(line) for line in (self.root / "rpc.jsonl").read_text().splitlines()]


def run_claude(root):
    print(json.dumps(dict(type="system", subtype="init", permissionMode="auto")), flush=True)
    for line in sys.stdin:
        req = json.loads(line)
        if req.get("type") != "control_request":
            continue
        command = req["request"]
        if command["subtype"] != "set_permission_mode":
            continue
        with (root / "changes").open("a") as out:
            print(command["mode"], file=out)
        if command["mode"] == "acceptEdits":
            print(json.dumps({"type": "control_response", "response": {
                "request_id": req["request_id"], "subtype": "error",
                "error": "synthetic rejection"}}), flush=True)
            continue
        print(json.dumps({"type": "control_response", "response": {
            "request_id": req["request_id"], "subtype": "success",
            "response": {"mode": command["mode"]}}}), flush=True)


class RootClaudeHttpIntegrationTest(RootChatHttpFixture, unittest.TestCase):
    engine = "claude"

    def test_mode_owner_only_and_one_use(self):
        path = f"/api/sessions/{SID}/claude-mode"
        for _ in range(40):
            status, cache, view = self.http(path=path)
            if view.get("mode") == "auto":
                break
            time.sleep(0.05)
        self.assertEqual(status, 200, self.fixture_logs())
        self.assertIn("no-store", cache)
        self.assertEqual(view.get("mode"), "auto", (view, self.fixture_logs()))
        self.assertIn("plan", view["modes"])
        self.assertNotIn("bypassPermissions", view["modes"])
        choice = {"mode": "plan", "view_id": view["view_id"]}
        other, _ = self.G.make_session_cookie(USER)
        self.assertEqual(self.http("POST", choice, path=path, cookie=other)[0], 403)
        status, cache, result = self.http("POST", choice, path=path)
        self.assertEqual(status, 200, (result, self.fixture_logs()))
        self.assertIn("no-store", cache)
        self.assertEqual(result.get("mode"), "plan")
        self.assertEqual(self.http("POST", choice, path=path)[0], 409)
        self.assertEqual(self.http(path=path)[2]["mode"], "plan")
        self.assertEqual((self.root / "changes").read_text().splitlines(), ["plan"])
        view = self.http(path=path)[2]
        rejected = {"mode": "acceptEdits", "view_id": view["view_id"]}
        status, _, result = self.http("POST", rejected, path=path)
        self.assertGreaterEqual(status, 400)
        self.assertNotIn("synthetic rejection", str(result))
        self.assertEqual(self.http("POST", rejected, path=path)[0], 409)
        self.assertEqual((self.root / "changes").read_text().splitlines(), ["plan", "acceptEdits"])


class RootCodexHttpIntegrationTest(RootChatHttpFixture, unittest.TestCase):
    def test_owner_get_offers_startup_choices_and_model_round_trips_to_app_server(self):
        status, cache, view = self.http()
        self.assertEqual(status, 200, (view, self.fixture_logs()))
        self.assertIn("no-store", cache)
        self.assertEqual(view.get("model"), MODEL, (view, self.fixture_logs()))
        self.assertEqual(view.get("models"), [MODEL, NEW_MODEL], (view, self.fixture_logs()))
        self.assertEqual(view.get("modes"), ["default", "plan"])
        self.assertIsNone(view["mode"])
        self.assertFalse(any(row["method"] == "turn/start" for row in self.rpc()))
        self.assertNotIn("generation", view)
        status, cache, changed = self.http("POST", {"view_id": view["view_id"], "model": NEW_MODEL})
        self.assertEqual(status, 200, (changed, self.fixture_logs()))
        self.assertIn("no-store", cache)
        self.assertEqual(changed["model"], NEW_MODEL)
        self.assertNotEqual(changed["view_id"], view["view_id"])
        self.assertEqual(self.http("POST", {"view_id": view["view_id"], "model": NEW_MODEL})[0], 409)
        other_cookie, _ = self.G.make_session_cookie(USER)
        self.assertEqual(self.http(cookie=other_cookie)[0], 403)
        status, _, result = self.http("POST", {"view_id": changed["view_id"], "mode": "plan"})
        self.assertEqual(status, 502, result)
        self.assertEqual(result["control_status"], "sent_unconfirmed")
        self.assertNotIn("view_id", result)
        self.assertIsNone(self.http()[2]["mode"])
        methods = [row["method"] for row in self.rpc()]
        self.assertEqual(methods.count("thread/settings/update"), 2)
        self.assertEqual(methods.count("thread/read"), 1)
        self.assertNotIn("turn/start", methods)
        [model, mode] = [row["params"] for row in self.rpc() if row["method"] == "thread/settings/update"]
        self.assertEqual(model, {"threadId": THREAD, "model": NEW_MODEL})
        self.assertEqual(mode["threadId"], THREAD)
        self.assertEqual(mode["collaborationMode"]["mode"], "plan")


    def test_real_http_lock_rejects_previous_view_before_app_server_write(self):
        status, _, view = self.http()
        self.assertEqual(status, 200, view)
        self.assertIn("view_id", view)
        self.assertEqual(self.http("POST", {}, path="/api/unlock/lock")[0], 200)
        status, _, result = self.http("POST", {"view_id": view["view_id"], "model": NEW_MODEL})
        self.assertEqual(status, 409, result)
        self.assertEqual(self.http()[0], 403)
        self.assertFalse(any(row["method"] == "thread/settings/update" for row in self.rpc()))

    def test_same_thread_restart_refuses_old_view_and_offers_fresh_startup_choices(self):
        status, _, old = self.http()
        self.assertEqual(status, 200, old)
        self.assertIn("view_id", old)
        self.stop_process(self.relay)
        self.relay_dir.rename(self.relay_dir.with_name(SID + "-previous"))
        self.chat_state.update(off=0, gen=self.chat_state["gen"] + 1)
        self.relay = self.launch("relay", str(self.manager.pid), USER)
        self.wait_listening(self.relay_dir / "out.sock", self.relay)
        self.assertEqual(self.http("POST", {"view_id": old["view_id"], "model": NEW_MODEL})[0], 409)
        status, _, new = self.http()
        self.assertEqual(status, 200, (new, self.fixture_logs()))
        self.assertEqual(new.get("models"), [MODEL, NEW_MODEL], (new, self.fixture_logs()))
        self.assertNotEqual(new.get("view_id"), old["view_id"])
        self.assertEqual(self.http("POST", {"view_id": new["view_id"], "model": NEW_MODEL})[0], 200)
        settings = [row for row in self.rpc() if row["method"] == "thread/settings/update"]
        self.assertEqual(len(settings), 1)
        self.assertEqual(settings[0]["params"], {"threadId": THREAD, "model": NEW_MODEL})

    def test_chrome_shows_initial_root_candidates_from_live_gateway(self):
        import page_harness as harness
        import page_run
        import test_page_folders as folders
        from test_page_flow import CHROME

        if not CHROME:
            self.skipTest("headless Chrome is needed")
        sessions = harness.sessions({"rev": 0})
        sessions[0].update(id=SID, preset="root-shell", tmux_location="root", launch="codex", chat=True)
        forwarded = []

        def serve_with_live_controls(*args, **kwargs):
            server = harness.serve(*args, **kwargs)
            base = server.RequestHandlerClass
            fixture = self

            class Handler(base):
                def do_GET(self):
                    if self.path == f"/agents/api/sessions/{SID}/codex-display":
                        status, cache, result = fixture.http()
                        forwarded.append((status, result))
                        self.send_response(status)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Cache-Control", cache or "no-store")
                        wire = json.dumps(result).encode()
                        self.send_header("Content-Length", str(len(wire)))
                        self.end_headers()
                        self.wfile.write(wire)
                        return
                    return super().do_GET()

            server.RequestHandlerClass = Handler
            return server

        routes = {
            "GET /sessions": [{"every": True, "body": {"sessions": sessions}}],
            "GET /unlock/status": [{"every": True, "body": {
                "ok": True, "unlocked": True, "tier": "root", "expires_at": 4102444800}}],
        }
        menu = ".aiza-pop-cc-menu .cc-opt"
        model_button = "document.querySelector('.cc-model')"
        steps = [
            (f"location.hash = '#{SID}'", 0,
             f"window.__aizaSession() === '{SID}' && !{model_button}.disabled"),
            (f"{model_button}.click()", 0, f"document.querySelectorAll('{menu}').length === 2"),
            (f"out.models = [...document.querySelectorAll('{menu}')].map(e => e.textContent);", 0),
        ]
        with patch.object(page_run, "serve", side_effect=serve_with_live_controls):
            result = page_run.run_page(folders.probe(steps), {"faults": routes}, folders.budget(steps), width=390)
        self.assertNotIn("unfinished", result, result)
        self.assertNotIn("thrown", result, result)
        self.assertEqual(result["errors"], [], result)
        self.assertEqual(len(result["models"]), 2)
        self.assertTrue(all(any(model in row for row in result["models"]) for model in (MODEL, NEW_MODEL)))
        self.assertTrue(any(status == 200 and data.get("models") == [MODEL, NEW_MODEL] for status, data in forwarded))
        self.assertFalse(any(row["method"] == "turn/start" for row in self.rpc()))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--fixture"]:
        role, path, *args = sys.argv[2:]
        dispatch = {"claude": run_claude, "unlockd": run_unlockd, "relay": run_relay, "wrapper": run_wrapper, "appserver": run_app_server}
        if role == "relay":
            args[0] = int(args[0])
        sys.exit(dispatch[role](Path(path), *args))
    unittest.main()
