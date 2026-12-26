"""自宅の PC (the deployment notes): what this user's backend keeps of the PCs they registered, and the forms that
go to and come from them. No request handling and no gate here (bin/aiza-backend has those).

  ~/.aiza-home/          0700, files 0600, written whole (temporary file, fsync, rename), links refused
    machines.json        the slots' state, below
    key-N, key-N.pub     the key this backend enters PC N with
    known_hosts-N        PC N's own host key, from its registration
    ssh_config           made from machines.json: nothing in it is read back
    ties.json            which of its chats may talk with which chat here, as the owner allowed (the deployment notes)
    ties_no_card.json    the ids of those allowed under the notice that no card is shown for its AI's texts. A file
                         of its own: ties.json is refused whole by a version that does not know a field in it

A slot goes pending -> active -> revoking -> revoked and never back; a revoked one is replaced by a new
registration. Anything that is not in the exact form counts as not usable.
"""
import base64
import binascii
import contextlib
import hashlib
import json
import os
import re
import secrets
import stat
import subprocess
import threading
import time

SLOTS = ("1", "2", "3")
STATES = ("pending", "active", "revoking", "revoked")
TEXT_HEAD = "AIZAHOME1"
TEXT_MAX = 4096
LABEL_MAX = 40
MARK = b"@@AIZA_HOME_PARAMS@@"
FILES = ("talkto", "aiza-task-hook", "aiza-ask-hook", "aiza-agent", "settings.json")
PATHS = ("tmux", "bash", "claude", "python")
# Where the script puts them: nothing of the account's name is in them (a space or Japanese there does not
# get through Windows' ssh). The script on Windows gives exactly these.
WINDOWS_BIN = "/c/ProgramData/aiza-home/bin"
WINDOWS_PATHS = {"tmux": "/usr/bin/tmux", "bash": "/usr/bin/bash", "claude": WINDOWS_BIN + "/claude",
                 "python": "/c/ProgramData/aiza-home/python/python.exe"}
WINDOWS_AGENT = "C:/ProgramData/aiza-home/bin/aiza-agent"       # as that Python, a Windows program, reads it
_PATH_RE = re.compile(r"/[A-Za-z0-9._/-]{1,200}")
_REG_RE = re.compile(r"[0-9a-f]{32}")
_ACCOUNT_BAD = set("\"'`\\/[]:;,+*?<>=|%${}")
_PENDING = {"state", "reg", "label", "os", "port", "created", "changed"}
_ACTIVE = _PENDING | {"account", "admin", "sshd_port", "host_key", "paths"}
_REVOKED = {"state", "reg", "port", "created", "changed"}      # nothing of the PC or its account is kept
_REVOKE = {"stop", "mux", "key", "root"}


class Refused(ValueError):
    """Its message is for the person at the page."""


def _is_int(v, lo, hi):
    return type(v) is int and lo <= v <= hi


def ssh_key_ok(v):
    """`ssh-ed25519 <base64>` alone: no options before it, no comment after it."""
    m = re.fullmatch(r"ssh-ed25519 ([A-Za-z0-9+/]{68})", v) if isinstance(v, str) else None
    if not m:
        return False
    raw = base64.b64decode(m.group(1))
    return raw[:19] == b"\x00\x00\x00\x0bssh-ed25519" + b"\x00\x00\x00\x20" and len(raw) == 51


def account_ok(v):
    return (isinstance(v, str) and 1 <= len(v) <= 104 and v == v.strip() and v[0] not in "-!"      # "!": "all but", to its sshd
            and v.isprintable() and not set(v) & _ACCOUNT_BAD)


def paths_ok(v):
    return (isinstance(v, dict) and set(v) == set(PATHS)
            and all(isinstance(p, str) and _PATH_RE.fullmatch(p) and ".." not in p for p in v.values()))


def label_ok(v):
    return isinstance(v, str) and 1 <= len(v) <= LABEL_MAX and v == v.strip() and v.isprintable()


def _once(pairs):
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("a key twice")
    return out


# ---- the registration text ----------------------------------------------

def parse_text(text):
    """What the script printed, as its fields; Refused with what is wrong with it."""
    if not isinstance(text, str) or len(text) > TEXT_MAX * 2:
        raise Refused("登録の文が長すぎます")
    text = "".join(text.split())
    if len(text) > TEXT_MAX:
        raise Refused("登録の文が長すぎます")
    m = re.fullmatch(re.escape(TEXT_HEAD) + r"\.([A-Za-z0-9_-]+)\.([0-9a-f]{8})", text)
    if not m or hashlib.sha256(m.group(1).encode()).hexdigest()[:8] != m.group(2):
        raise Refused("登録の文が途中で切れているようです。PC に出た文を、始めから終わりまで貼ってください")
    try:
        body = m.group(1)
        d = json.loads(base64.b64decode(body + "=" * (-len(body) % 4), altchars=b"-_", validate=True).decode("utf-8"),
                       object_pairs_hook=_once)
    except (ValueError, binascii.Error, RecursionError):
        raise Refused("登録の文を読めません")
    want = {"v", "reg", "slot", "os", "account", "admin", "tunnel_key", "host_key", "sshd_port", "paths"}
    if not isinstance(d, dict) or type(d.get("v")) is not int or d["v"] != 1:
        raise Refused("登録の文の版が違います。台本をもう一度ダウンロードしてください")
    if set(d) != want:
        raise Refused("登録の文の項目が違います。台本をもう一度ダウンロードしてください")
    checks = {
        "reg": isinstance(d["reg"], str) and _REG_RE.fullmatch(d["reg"]),
        "slot": _is_int(d["slot"], 1, len(SLOTS)),
        "os": d["os"] in ("windows", "mac"),
        "account": account_ok(d["account"]),
        "admin": type(d["admin"]) is bool,
        "tunnel_key": ssh_key_ok(d["tunnel_key"]),
        "host_key": ssh_key_ok(d["host_key"]) and d["host_key"] != d["tunnel_key"],
        "sshd_port": _is_int(d["sshd_port"], 1024, 65535),
        "paths": paths_ok(d["paths"]) and (d["os"] != "windows" or d["paths"] == WINDOWS_PATHS),
    }
    bad = [k for k, ok in checks.items() if not ok]
    if bad:
        raise Refused("登録の文の " + "・".join(bad) + " が使えない形です")
    return d


# ---- root's tool ---------------------------------------------------------

TOOL = "/usr/local/sbin/aiza-homepc"
_TOOL_KEYS = {
    "reserve": {"slot", "port", "tunnel_user", "ssh_host", "ssh_port", "ssh_hostkeys", "expires"},
    "add": {"slot", "port"},
    "remove": {"slot", "key", "nft", "closed"},
    "status": {"slots"},
}
_TOOL_SAYS = {
    "full": "使える枠がありません", "not_reserved": "予約がありません。はじめからやり直してください",
    "expired": "予約の期限が切れました。はじめからやり直してください",
    "exists": "この枠には、別の PC の鍵がもう入っています", "key_used": "この PC の鍵は、もう使われています",
    "bad_key": "この PC の鍵の形が違います。台本をもう一度ダウンロードしてください",
    "not_allowed": "この利用者は、まだ自宅の PC を使えません",
    "browser_local": "このホストの設定では、自宅の PC を使えません", "busy": "混み合っています。少し待ってもう一度",
}


class ToolError(RuntimeError):
    def __init__(self, code, reply=None):
        self.code, self.reply = code, reply or {}
        says = _TOOL_SAYS.get(code, "ホスト側の処理に失敗しました")
        msg = self.reply.get("msg")
        if code == "full" and isinstance(msg, str) and 1 <= len(msg) <= 200 and msg.isprintable():
            says = msg                  # two reasons, told apart only in its own words
        super().__init__(says)


def tool(cmd, slot=None, stdin=None, run=subprocess.run):
    """One command of root's tool (it knows whose from SUDO_UID). Its reply, or ToolError."""
    argv = ["sudo", "-n", TOOL, cmd] + ([str(int(slot))] if slot is not None else [])
    try:
        r = run(argv, input=stdin if stdin is not None else "", capture_output=True, text=True,
                timeout=10 if cmd == "status" else 25)
        d = json.loads(r.stdout, object_pairs_hook=_once) if len(r.stdout) < 65536 else None
    except (OSError, ValueError, subprocess.TimeoutExpired, RecursionError):
        raise ToolError("internal")
    if not isinstance(d, dict) or type(d.get("v")) is not int or d["v"] != 1:
        raise ToolError("internal")
    if d.get("ok") is not True or r.returncode != 0:
        code = d.get("code")
        raise ToolError(code if isinstance(code, str) and re.fullmatch(r"[a-z_]{1,32}", code) else "internal", d)
    if set(d) != _TOOL_KEYS[cmd] | {"v", "ok"} or (slot is not None and d["slot"] != int(slot)):
        raise ToolError("internal")
    if cmd == "reserve" and not (
            _is_int(d["slot"], 1, len(SLOTS)) and _is_int(d["port"], 1024, 65535) and _is_int(d["ssh_port"], 1, 65535)
            and re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", str(d["tunnel_user"]))
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", str(d["ssh_host"]))
            and isinstance(d["ssh_hostkeys"], list) and d["ssh_hostkeys"] and all(isinstance(k, str) for k in d["ssh_hostkeys"])):
        raise ToolError("internal")
    if cmd == "add" and not _is_int(d["port"], 1024, 65535):
        raise ToolError("internal")
    return d


# ---- the script ----------------------------------------------------------

def fill_script(template, params):
    """The template with this registration's values in its one place, as base64 (no character of a value
    is ever read as part of the script). Nothing secret is in it."""
    want = {"v", "reg", "slot", "claude_dir", "ssh_host", "ssh_port", "tunnel_user", "ssh_hostkeys", "port",
            "backend_key", "files"}
    if set(params) != want or set(params["files"]) != set(FILES) or template.count(MARK) != 1:
        raise ToolError("internal")
    return template.replace(MARK, base64.b64encode(json.dumps(params, ensure_ascii=True).encode()))


# ---- the store -----------------------------------------------------------

def slot_ok(d):
    """The exact form of one slot of machines.json."""
    if not isinstance(d, dict) or d.get("state") not in STATES:
        return False
    st = d["state"]
    if st == "revoked":
        return (set(d) == _REVOKED and isinstance(d["reg"], str) and bool(_REG_RE.fullmatch(d["reg"]))
                and _is_int(d["port"], 1024, 65535) and _is_int(d["created"], 0, 1 << 40) and _is_int(d["changed"], 0, 1 << 40))
    want = {"pending": [_PENDING], "active": [_ACTIVE]}.get(st, [_PENDING | {"revoke"}, _ACTIVE | {"revoke"}])
    if set(d) not in want:
        return False
    if not (isinstance(d["reg"], str) and _REG_RE.fullmatch(d["reg"]) and label_ok(d["label"])
            and d["os"] in ("windows", "mac") and _is_int(d["port"], 1024, 65535)
            and _is_int(d["created"], 0, 1 << 40) and _is_int(d["changed"], 0, 1 << 40)):
        return False
    if "account" in d and not (account_ok(d["account"]) and type(d["admin"]) is bool and paths_ok(d["paths"])
                               and ssh_key_ok(d["host_key"]) and _is_int(d["sshd_port"], 1024, 65535)):
        return False
    r = d.get("revoke")
    if r is None:
        return True
    return (isinstance(r, dict) and set(r) == _REVOKE and r["stop"] in (None, True, False)
            and all(type(r[k]) is bool for k in ("mux", "key", "root")))


TIE_KINDS = ("devbox", "host", "root")
TIES_MAX = 20
_TIE = {"id", "home", "slot", "reg", "peer", "kind", "home_preset", "peer_preset", "loose", "created"}
_SID_RE = re.compile(r"[a-f0-9]{8,32}")


def tie_ok(d):
    """The exact form of one permission of ties.json."""
    return (isinstance(d, dict) and set(d) == _TIE and all(isinstance(d[k], str) for k in _TIE - {"loose", "created"})
            and bool(re.fullmatch(r"[0-9a-f]{16}", d["id"])) and d["slot"] in SLOTS and bool(_REG_RE.fullmatch(d["reg"]))
            and bool(_SID_RE.fullmatch(d["home"])) and bool(_SID_RE.fullmatch(d["peer"])) and d["home"] != d["peer"]
            and d["kind"] in TIE_KINDS and type(d["loose"]) is bool and _is_int(d["created"], 0, 1 << 40))


class Store:
    def __init__(self, base):
        self.dir = str(base)
        self.lock = threading.RLock()

    def path(self, name):
        return os.path.join(self.dir, name)

    def _dir(self, make=False):
        if make:
            with contextlib.suppress(FileExistsError):
                os.mkdir(self.dir, 0o700)
        st = os.lstat(self.dir)
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) & 0o077:
            raise PermissionError(f"{self.dir} is not this user's own 0700 folder")

    def _read(self, name, limit=1 << 20):
        self._dir()
        fd = os.open(self.path(name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077 or st.st_nlink != 1:
                raise PermissionError(f"{name} is not this user's own 0600 file")
            data = f.read(limit + 1)
        if len(data) > limit:
            raise ValueError(f"{name} is too long")
        return data

    def _write(self, name, data):
        self._dir(make=True)
        tmp = self.path(f".{name}.{secrets.token_hex(6)}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.rename(tmp, self.path(name))
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise
        self._sync_dir()

    def _sync_dir(self):
        fd = os.open(self.dir, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def slots(self):
        """{"1": slot} of the ones in the exact form. OSError/ValueError when the file cannot be read as a
        whole; {} when there is none."""
        with self.lock:
            try:
                raw = self._read("machines.json")
            except FileNotFoundError:
                return {}
            d = json.loads(raw.decode("utf-8"), object_pairs_hook=_once)
            if (not isinstance(d, dict) or set(d) != {"v", "slots"} or type(d["v"]) is not int or d["v"] != 1
                    or not isinstance(d["slots"], dict)):
                raise ValueError("machines.json is not in its form")
            return {n: s for n, s in d["slots"].items() if n in SLOTS and slot_ok(s)}

    def put(self, n, slot):
        """Slot n in its new state; only along the way pending -> active -> revoking -> revoked."""
        n = str(n)
        if n not in SLOTS or not slot_ok(slot):
            raise ValueError("bad slot")
        with self.lock:
            slots = self.slots()
            old = slots.get(n)
            was, new = (old or {}).get("state"), slot["state"]
            same = old is not None and old["reg"] == slot["reg"]
            if not (new == "pending" and was in (None, "pending", "revoked") if not same else
                    (was, new) in {("pending", "pending"), ("pending", "active"), ("active", "active"),
                                   ("pending", "revoking"), ("active", "revoking"), ("revoking", "revoking"),
                                   ("revoking", "revoked"), ("revoked", "revoked")}):
                raise ValueError(f"no way from {was} to {new}")
            slots[n] = dict(slot, changed=int(time.time()))
            self._write("machines.json", (json.dumps({"v": 1, "slots": slots}, ensure_ascii=False, indent=1) + "\n").encode())
            self._write("ssh_config", ssh_config(self.dir, slots).encode())
            return slots[n]

    def forget(self, n):
        """Slot n's entry gone, when it is not in its form (a good one is not touched)."""
        with self.lock:
            slots = self.slots()
            if str(n) in slots:
                return
            self._write("machines.json", (json.dumps({"v": 1, "slots": slots}, ensure_ascii=False, indent=1) + "\n").encode())
            self._write("ssh_config", ssh_config(self.dir, slots).encode())

    def reset(self):
        """The two written files gone, for a machines.json that cannot be read."""
        with self.lock:
            for name in ("machines.json", "ssh_config"):
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(self.path(name))
            self._sync_dir()

    def ties(self):
        """The permissions to talk (the deployment notes). OSError/ValueError when the file is not wholly in its form:
        the caller takes that as none."""
        with self.lock:
            try:
                raw = self._read("ties.json")
            except FileNotFoundError:
                return []
            d = json.loads(raw.decode("utf-8"), object_pairs_hook=_once)
            if (not isinstance(d, dict) or set(d) != {"v", "ties"} or type(d["v"]) is not int or d["v"] != 1
                    or not isinstance(d["ties"], list) or len(d["ties"]) > TIES_MAX or not all(map(tie_ok, d["ties"]))):
                raise ValueError("ties.json is not in its form")
            return d["ties"]

    def put_ties(self, ties):
        if len(ties) > TIES_MAX or not all(map(tie_ok, ties)):
            raise ValueError("bad ties")
        with self.lock:
            self._write("ties.json", (json.dumps({"v": 1, "ties": ties}, ensure_ascii=False, indent=1) + "\n").encode())

    def ties_no_card(self):
        """The ids allowed so; none when it cannot be read or is not wholly in its form (then a card is shown)."""
        try:
            with self.lock:
                d = json.loads(self._read("ties_no_card.json").decode("utf-8"), object_pairs_hook=_once)
        except (OSError, ValueError, RecursionError):
            return set()
        if (not isinstance(d, dict) or set(d) != {"v", "ids"} or type(d["v"]) is not int or d["v"] != 1
                or not isinstance(d["ids"], list) or len(d["ids"]) > TIES_MAX
                or not all(isinstance(x, str) and re.fullmatch(r"[0-9a-f]{16}", x) for x in d["ids"])):
            return set()
        return set(d["ids"])

    def add_tie_no_card(self, tie_id):
        """This one of ties.json too; those no longer there go."""
        with self.lock:
            ids = sorted((self.ties_no_card() | {tie_id}) & {t["id"] for t in self.ties()})
            self._write("ties_no_card.json", (json.dumps({"v": 1, "ids": ids}, indent=1) + "\n").encode())

    def make_key(self, n, run=subprocess.run):
        """A new key for slot n; its public half."""
        with self.lock:
            self._dir(make=True)
            self.drop_key(n)
            tmp = self.path(f".key-{n}.{secrets.token_hex(6)}")
            try:
                r = run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "", "-f", tmp],
                        capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
                if r.returncode != 0:
                    raise OSError("ssh-keygen failed")
                with open(tmp + ".pub") as f:
                    pub = " ".join(f.read().split()[:2])
                if not ssh_key_ok(pub):
                    raise OSError("ssh-keygen gave no ed25519 key")
                os.chmod(tmp, 0o600)
                os.chmod(tmp + ".pub", 0o600)
                os.rename(tmp, self.path(f"key-{n}"))
                os.rename(tmp + ".pub", self.path(f"key-{n}.pub"))
                self._sync_dir()
            finally:
                for p in (tmp, tmp + ".pub"):
                    with contextlib.suppress(OSError):
                        os.unlink(p)
            return pub

    def public_key(self, n):
        pub = " ".join(self._read(f"key-{n}.pub", 4096).decode().split()[:2])
        if not ssh_key_ok(pub):
            raise ValueError("bad public key")
        return pub

    def has_key(self, n):
        return os.path.lexists(self.path(f"key-{n}"))

    def drop_key(self, n):
        """True when no private key of slot n is left."""
        for name in (f"key-{n}", f"key-{n}.pub", f"known_hosts-{n}"):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(self.path(name))
        with contextlib.suppress(OSError):
            self._sync_dir()
        return not self.has_key(n)

    def pin_host(self, n, host_key):
        if not ssh_key_ok(host_key):
            raise ValueError("bad host key")
        self._write(f"known_hosts-{n}", f"home{n} {host_key}\n".encode())


def ssh_config(folder, slots):
    """The whole ssh config of this user's home PCs. Every line that keeps the way narrow is said outright:
    the key alone, that PC's own host key alone, nothing forwarded either way, no command run here."""
    if any(c in str(folder) for c in '"\n%'):
        raise ValueError("bad folder")
    out = ["# made by aiza from machines.json (the deployment notes); written again at every change"]
    for n in SLOTS:
        s = slots.get(n)
        if not s or s["state"] not in ("active", "revoking") or "account" not in s:
            continue
        out += [f"Host home{n}", "  HostName 127.0.0.1", f"  Port {s['port']}", f"  User \"{s['account']}\"",
                f"  HostKeyAlias home{n}",
                f"  IdentityFile \"{folder}/key-{n}\"", "  IdentitiesOnly yes", "  IdentityAgent none",
                "  CertificateFile none", "  PreferredAuthentications publickey", "  PasswordAuthentication no",
                "  KbdInteractiveAuthentication no", "  GSSAPIAuthentication no", "  HostbasedAuthentication no",
                "  BatchMode yes",
                f"  UserKnownHostsFile \"{folder}/known_hosts-{n}\"", "  GlobalKnownHostsFile none",
                "  StrictHostKeyChecking yes", "  UpdateHostKeys no", "  VerifyHostKeyDNS no", "  CheckHostIP no",
                "  HostKeyAlgorithms ssh-ed25519",
                "  ForwardAgent no", "  ForwardX11 no", "  ForwardX11Trusted no", "  ClearAllForwardings yes",
                "  Tunnel no", "  PermitLocalCommand no", "  ProxyCommand none", "  ProxyJump none",
                "  ServerAliveInterval 15", "  ServerAliveCountMax 3"]
    return "\n".join(out) + "\n"
