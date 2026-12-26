"""Per-uid Codex controller. Only the exec-server protocol crosses SSH."""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import socket
import struct
import time
import re
import runpy
import stat
import subprocess
import sys
import tempfile
import threading

CLI = "/usr/local/bin/codex"
RELAY = "/opt/sandbox-shared/tools/bin/aiza-codex-chat"
MACHINES = Path("/etc/aiza/ssh_machines.json")
SSH = Path("/opt/aiza-ssh/config")
TARGETS = Path("/etc/aiza/windows-codex.json")
VERSION = "0.179.0"
LOGIN = "codex-login-windows"
PREFIX = "codex-win-"
CONFIG = b'cli_auth_credentials_store="file"\n[features]\nmulti_agent=false\n'
REMOTE = 'exec "/c/Program Files/OpenAI-Codex-' + VERSION + '/bin/codex.exe" exec-server --listen stdio'


def check(ok):
    if not ok:
        raise ValueError("Windows Codex の設定またはログインを確認できません")


ROOT = Path("/var/lib/aiza-windows-codex")
INSIDE = Path("/run/controller")
GATE = "/run/check.sock"


def managed(path):
    # Outside bwrap the backend and launcher both require uid 0. Inside
    # the one-UID namespace host root appears as the overflow uid. The
    # backend validates the real owners and binding anew on every permit.
    owner = 65534 if __file__ == "/run/relay.py" else 0
    for p in reversed(path.parents):
        st = p.lstat()
        check(stat.S_ISDIR(st.st_mode) and st.st_uid == owner and not st.st_mode & 0o022)
    st = path.lstat()
    check(stat.S_ISREG(st.st_mode) and st.st_uid == owner and not st.st_mode & 0o022)
    with os.fdopen(os.open(path, os.O_NOFOLLOW | os.O_RDONLY), 'rb') as f:
        raw = f.read(1048577)
        check(len(raw) <= 1048576 and all(
            (s.st_dev,s.st_ino,s.st_size,s.st_ctime_ns) == (st.st_dev,st.st_ino,st.st_size,st.st_ctime_ns)
            for s in (os.fstat(f.fileno()), path.lstat())))
        return raw


def targets():
    try:
        machines = json.loads(managed(MACHINES))
        cfg = json.loads(managed(TARGETS))["machines"]
        return {m: u for m, u in cfg.items()
                if re.fullmatch('[a-z][a-z0-9-]{0,48}', m)
                and isinstance(u, str) and re.fullmatch('[A-Za-z][A-Za-z0-9_-]{0,39}', u)
                and machines.get(m, {}).get('drives') is True
                and not any(machines[m].get(k) for k in ('ssh_host', 'tmux_socket', 'per_user'))}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {}


def binding(machine):
    user = targets().get(machine)
    check(user)
    return hashlib.sha256(json.dumps([machine, user, os.getuid()]).encode()
                          + managed(SSH) + managed(MACHINES) + managed(TARGETS)).hexdigest()


def private():
    uid = os.getuid()
    check(uid and uid == os.geteuid())
    base = ROOT / str(uid)
    for parent in reversed(base.parents):
        st = parent.lstat()
        check(stat.S_ISDIR(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o022)
    st = base.lstat()
    check(stat.S_ISDIR(st.st_mode) and st.st_uid == uid and stat.S_IMODE(st.st_mode) == 0o700)
    return base


def confirm(fd):
    check(os.path.samestat(os.fstat(fd), private().lstat()))


@contextlib.contextmanager
def exclusive():
    base = private()
    fd = os.open(base, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("使用中です。Windows Codex の会話やログインを終了してください") from None
        confirm(fd)
        yield fd
    finally:
        os.close(fd)


def env(home):
    return dict(HOME=str(home), CODEX_HOME=str(home), PATH='/usr/local/bin:/usr/bin:/bin',
                LANG='C.UTF-8', TERM='xterm-256color')


def auth(home):
    with os.fdopen(os.open(home / "auth.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
        st = os.fstat(f.fileno())
        check(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1
              and not st.st_mode & 0o077 and 0 < st.st_size <= 131072)
        data = f.read(131073)
        check(len(data) == st.st_size)
    try:
        obj = json.loads(data)
        check(obj.get('auth_mode') in (None, 'chatgpt') and not obj.get("OPENAI_API_KEY"))
        check(all(isinstance(obj["tokens"][k], str) and obj["tokens"][k]
                  for k in ("access_token", "refresh_token")))
    except (ValueError, KeyError, TypeError, AttributeError):
        check(False)
    return data


def status():
    try:
        auth(private())
        return {"loggedIn": True, "text": "Windows 用のログインあり"}
    except FileNotFoundError:
        return {"loggedIn": False}
    except (OSError, ValueError):
        return {"error": "Windows 用の認証を確認できません"}


def version(home):
    r = subprocess.run([CLI, "--version"], env=env(home), cwd=home, timeout=6,
                       stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdout=subprocess.PIPE)
    check(not r.returncode and r.stdout.strip() == ("codex-cli " + VERSION).encode())


class Login:
    def __init__(self, key, generation):
        self.key, self.generation = key, generation
        self.stack = contextlib.ExitStack()
        try:
            self.fd = self.stack.enter_context(exclusive())
            self.home = Path(self.stack.enter_context(tempfile.TemporaryDirectory(dir=private())))
            with tempfile.TemporaryDirectory(dir=private()) as probe:
                version(Path(probe))
            self.source = os.open(self.home.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=self.fd)
            self.stack.callback(os.close, self.source)
            self.check_source(empty=True)
        except BaseException:
            self.stack.close()
            raise

    def check_source(self, *, empty=False):
        confirm(self.fd)
        st = os.fstat(self.source)
        check(st.st_uid == os.getuid() and stat.S_IMODE(st.st_mode) == 0o700
              and os.path.samestat(st, self.home.lstat()))
        if empty:
            check(not os.listdir(self.source))

    def device_argv(self):
        # Device login unlinks auth.json before writing it. Pin the whole
        # disposable directory for this invocation only, never the live home.
        self.check_source(empty=True)
        return _isolation() + ["--bind", f"/proc/self/fd/{self.source}", str(INSIDE),
                               "--chdir", str(INSIDE), CLI, "login", "--device-auth"]

    def finish(self, authorized):
        self.check_source()
        r = subprocess.run(box(self.home, [CLI, "login", "status"]), cwd="/", env=env(INSIDE),
                           capture_output=True, stdin=subprocess.DEVNULL, timeout=10)
        check(r.returncode == 0 and b'ChatGPT' in r.stdout + r.stderr)
        data = auth(self.home)
        name = "auth.json"
        with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=self.source), "rb") as f:
            check(f.read(131073) == data)
            os.fsync(f.fileno())
            confirm(self.fd)
            check(authorized())
            self.check_source()
            check(os.path.samestat(os.fstat(f.fileno()), os.stat(name, dir_fd=self.source, follow_symlinks=False)))
            os.replace(name, "auth.json", src_dir_fd=self.source, dst_dir_fd=self.fd)
            os.fsync(self.fd)
            confirm(self.fd)
            check(auth(private()) == data)


def logout(authorized):
    with exclusive() as fd:
        confirm(fd)
        check(authorized())
        try:
            st = os.stat("auth.json", dir_fd=fd, follow_symlinks=False)
            check(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == os.getuid())
            os.unlink("auth.json", dir_fd=fd)
        except FileNotFoundError:
            pass
        os.fsync(fd)
        confirm(fd)
        check(not os.path.lexists(private() / "auth.json"))
    return "Windows 用の保存情報を削除しました"


def _isolation():
    # Empty controller home and temporary files per invocation. No host home.
    return ["/usr/bin/bwrap", "--die-with-parent", "--unshare-pid", "--ro-bind", "/", "/",
            "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/run", "--tmpfs", "/tmp", "--tmpfs", "/home", "--tmpfs", "/root"]


def box(store, command):
    return _isolation() + ["--dir", str(INSIDE), "--bind", str(store), "/run/store",
                   "--symlink", "/run/store/auth.json", str(INSIDE / "auth.json"),
                   "--chdir", str(INSIDE), *command]


def authorize():
    start = time.monotonic()
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(3)
        client.connect(GATE)
        check(client.recv(1) == b"1" and time.monotonic() - start < 3)


class Guard:
    """A fresh socket inode for one tmux pane and one backend lifetime."""
    def __init__(self, allowed):
        self.allowed = allowed
        self.server = socket.socket(socket.AF_UNIX)
        self.path = private() / ("guard-" + os.urandom(12).hex())
        self.server.bind(str(self.path))
        self.inode = self.path.lstat().st_ino
        self.server.listen(5)
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                client, _ = self.server.accept()
            except OSError:
                break
            with client:
                try:
                    pid, uid, _ = struct.unpack("3i", client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                    if uid == os.getuid() and self.allowed(pid):
                        client.sendall(b"1")
                except Exception:
                    pass

    def close(self):
        with contextlib.suppress(OSError):
            self.server.shutdown(socket.SHUT_RDWR)
        self.server.close()
        with contextlib.suppress(OSError):
            if self.path.lstat().st_ino == self.inode:
                self.path.unlink()


def launch(machine, stamp, path, inode):
    with exclusive() as fd:
        check(binding(machine) == stamp and Path(path).parent == private() and Path(path).lstat().st_ino == int(inode))
        auth(private())
        os.set_inheritable(fd, True)
        args = ["--sync-fd", str(fd), "--ro-bind", path, GATE,
                "--ro-bind", str(Path(__file__).resolve()), "/run/relay.py"]
        for name, data in [("config.toml", CONFIG), ("environments.toml", environment_file(machine, stamp))]:
            source = os.memfd_create("aiza-policy")
            os.set_inheritable(source, True)
            check(os.write(source, data) == len(data))
            os.lseek(source, 0, 0)
            args += ["--ro-bind-data", str(source), str(INSIDE / name)]
        args.extend(["/usr/bin/python3", "-I", "/run/relay.py", "chat", machine, stamp, inode])
        argv = box(private(), args)
        os.execve(argv[0], argv, env(INSIDE))


def ssh(machine, stamp):
    user = targets().get(machine)
    check(user and binding(machine) == stamp)
    options = ["BatchMode=yes", "StrictHostKeyChecking=yes", "ControlMaster=no", "ControlPath=none",
               "ForwardAgent=no", "ForwardX11=no", "ClearAllForwardings=yes", "PermitLocalCommand=no",
               "IdentitiesOnly=yes", "ConnectTimeout=10", "SendEnv=-*"]
    args = ["/usr/bin/ssh", "-T", "-F", str(SSH), "-l", user]
    for option in options:
        args.extend(["-o", option])
    jump = json.loads(managed(TARGETS))["jump"]
    if jump is None:
        args.extend(["-o", "ProxyCommand=none"])
    else:
        check(re.fullmatch("[a-z][a-z0-9-]{0,48}", jump))
        inner = ["/usr/bin/ssh", "-T", "-F", str(SSH), "-o", "ProxyCommand=none"]
        for option in options:
            inner.extend(["-o", option])
        args += ["-o", "ProxyCommand=" + " ".join(inner + ["-W", "%h:%p", jump])]
    authorize()
    os.execve(args[0], args + [machine, REMOTE], {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})


def selection(machine):
    check(machine in targets())
    return [{"environmentId": "win", "cwd": "C:\\Users\\" + targets()[machine]}]


def verify(result, selected):
    entries = result["thread"]["environments"]
    check(len(entries) == 1 and all(entries[0].get(k) == v for k, v in selected[0].items()))
    check(entries[0]["runtimeWorkspaceRoots"] == [selected[0]["cwd"]])
    check(result["sandbox"]["type"] == "workspaceWrite" and result["approvalPolicy"] == "on-request")


def environment_file(machine, stamp):
    args = ["-I", "/run/relay.py", "ssh", machine, stamp]
    return ('default="win"\ninclude_local=false\n[[environments]]\nid="win"\n'
            'program="/usr/bin/python3"\nargs=' + json.dumps(args) + '\n').encode()


def run(machine, stamp):
    home = INSIDE
    check(home.is_dir())
    if home.is_dir():
        os.umask(0o077)
        os.environ.clear()
        os.environ.update(env(home))
        os.chdir(home)
        auth(Path("/run/store"))
        version(home)
        check(binding(machine) == stamp)
        selected = selection(machine)
        conf = environment_file(machine, stamp)
        authorize()
        base = runpy.run_path(RELAY)["Relay"]

        class Windows(base):
            def call(self, method, params, timeout=120):
                if method != "thread/start":
                    return super().call(method, params, timeout)
                account = super().call("account/read", {"refreshToken": False}).get("account") or {}
                check(account.get("type") == "chatgpt")
                params.pop("cwd", None)
                params.update(environments=selected, ephemeral=True, approvalsReviewer="user")
                params["developerInstructions"] += (
                    "\nWindows target: " + machine + ". Only use the win environment. "
                    "Never use local execution. If session 0 reports 0xC0000142 (-1073741502), "
                    "request explicit approval for that command using require_escalated.")
                result = super().call(method, params, timeout)
                verify(result, selected)
                return result

            def send(self, obj):
                method = obj.get("method")
                if method in ("turn/start", "turn/steer", "thread/start") or "result" in obj:
                    authorize()
                    check(binding(machine) == stamp and (home / "environments.toml").read_bytes() == conf
                          and (home / "config.toml").read_bytes() == CONFIG)
                if method == "turn/start":
                    obj["params"]["environments"] = selected
                super().send(obj)

            def control(self, obj, **kwargs):
                if (obj.get("request") or {}).get("subtype") in ("initialize", "interrupt"):
                    super().control(obj, **kwargs)

            def notification(self, msg):
                p = msg.get("params") or {}
                item = p.get("item") or {}
                if msg.get("method") == "item/completed" and item.get("type") == "agentMessage":
                    if self.thread and p.get("threadId") == self.thread and isinstance(item.get("text"), str):
                        self.emit({"type": "win_message", "text": item["text"]})
                super().notification(msg)

        relay = Windows([])
        try:
            relay.start()
            threading.Thread(target=relay.read_in, args=(sys.stdin,), daemon=True).start()
            return relay.proc.wait()
        finally:
            if relay.proc and relay.proc.poll() is None:
                relay.proc.kill()
                relay.proc.wait()


if __name__ == "__main__":
    try:
        action, machine, stamp, *rest = sys.argv[1:]
        if action == "launch":
            launch(machine, stamp, *rest)
        if action == "ssh":
            ssh(machine, stamp)
        check(action == "chat" and os.stat(GATE).st_ino == int(rest[0]))
        sys.exit(run(machine, stamp))
    except Exception:
        if sys.argv[1:2] == ["chat"]:
            print(json.dumps({"type": "win_message", "text": "Windows Codex を開始できません。接続、版、ログイン、使用中の会話を確認してください。"}), flush=True)
        sys.exit(1)
