"""ext/digest, the backend part (ext/digest/README.md): the Email box's
new-mail digest (email-digest/) and aiza.

  - the built-in folder "📨 新着まとめ" and the session group "digest"
  - GET /tasks/digest: the digest's counts, one line of the to-do list
  - POST /sessions on the notify-only listener, from the Email box only:
    the digest page starts (or continues) a session for one of its items
"""
import pwd
import getpass
import json
import os
import re
import shlex
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import subprocess

api = None

GROUP = "digest"
FOLDER = {"id": "digest", "name": "📨 新着まとめ"}
WAIT_FOLDER = {"id": "digest-wait", "parent": "digest", "name": "待ち"}
MAIL_PRESET = "mail-tui"


def register(a):
    global api
    api = a
    api.folder(FOLDER, undeletable=True,
               unshareable_reason="Digest is not shared by folder (Email: share each one by itself)")
    api.folder(WAIT_FOLDER, undeletable=True,
               unshareable_reason="Email: share each session individually")
    # 📥 (2026-12-01, the user): the core marks them and keeps their
    # titles (from mails' subjects) from lower kinds (the deployment notes).
    api.session_group(GROUP, paused=paused, infer=infer_group, folder=FOLDER["id"],
                      mark={"icon": "📥", "name": "新着", "hide_title": True,
                            # older sessions' titles began so (the page put it on); 📥 says it now
                            "title_prefix": "digest: "})
    api.get(("tasks", "digest"), route_counts)
    api.get(("digest", "power"), route_power)
    api.post(("digest", "power"), route_power)
    api.post(("digest", "on"), route_on)
    api.get(("digest", "setup"), route_setup_status)
    api.post(("digest", "setup"), route_setup)
    # The box's Claude starts the Google login the same way (setup.mjs login):
    # it only gets the approval URL; the token is written into the box's own
    # directory by the login the member approves. No passkey: see ext/digest/README.md.
    api.peer_post(("digest", "setup", "login"), "mail", route_box_login, unlock_exempt=True)
    # No passkey for what this route starts: see ext/digest/README.md.
    api.peer_post(("sessions",), "mail", route_box_session, unlock_exempt=True)
    # A watch a box session left (digest/watch.mjs) was hit: wake that session.
    api.peer_post(("digest", "watch", "wake"), "mail", route_watch_wake, unlock_exempt=True)
    # 「既決にしてアーカイブ」(the chat ⋯ of a digest session, 2026-12-02): its items 既決, then archived.
    api.post(("digest", "decide"), route_decide)
    api.get(("digest", "merge-cands"), route_merge_cands)
    api.post(("digest", "merge"), route_merge)
    api.post(("digest", "continue"), route_continue)
    api.static(js=["digest-setup.js", "digest.js"], css=["digest.css"])
    # a waiting item’s session to the waiting folder and back (below); the to-do list's polls do it too
    if hasattr(type(api), "every"):
        api.every(WAIT_EVERY, wait_tick)


def infer_group(meta):
    """For sessions from before the group was recorded: an Email session in
    the digest folder under a "digest: " label (how the digest page has
    always named them)."""
    return (meta.get("preset") in api.mail_presets and str(meta.get("label", "")).startswith("digest: ")
            and str(meta.get("cwd") or "").rstrip("/").endswith("/digest"))


# ---- the 新着まとめ line of the to-do list (the deployment notes) ----------------------
# The box's own server's GET /counts (unread / undecided / fired waits, and
# the digest items that have a session, with their titles). Called straight
# at the box's bridge IP with the same signed X-Aiza-* headers the pages get;
# the nginx route would need the login and the host passkey. The waits stay
# the digest's own (it reads mail to decide them); this only shows numbers.
COUNTS_PORT = 9100
COUNTS_TTL = 60
_counts_cache = {"at": 0.0, "value": None}


def has_digest():
    """This user's Email box holds the new-mail digest: ~/mailbox/digest/start.sh,
    the box's own copy of the code or the entry point to the shared copy
    (email-digest/digest/entries.mjs; server.mjs is only in a copy)."""
    try:
        return bool(api.mailbox) and (api.mailbox["dir"] / "digest" / "start.sh").is_file()
    except OSError:
        return False


def digest_counts():
    if paused():
        return None
    mailbox = api.mailbox
    if not mailbox:
        return None
    now = time.time()
    if now - _counts_cache["at"] < COUNTS_TTL:
        return _counts_cache["value"]
    value = None
    try:
        ip = api.box_ip(mailbox["container_name"])
        sig = api.sign_requester(getpass.getuser())
        # Both names, as nginx sends them: a digest server started before the
        # rename (2026-11-23) reads only X-Aigw-* and answered 403 meanwhile.
        heads = {"User": sig["user"], "Exp": str(sig["exp"]), "Sig": sig["sig"]}
        req = urllib.request.Request(f"http://{ip}:{COUNTS_PORT}/counts", headers={
            f"X-{p}-{k}": v for p in ("Aiza", "Aigw") for k, v in heads.items()})
        with urllib.request.urlopen(req, timeout=5) as r:
            d = json.loads(r.read(200000))
        if isinstance(d, dict):
            items = d.get("items") if isinstance(d.get("items"), dict) else {}
            value = {k: int(d.get(k) or 0) for k in ("unread", "undecided", "fired")}
            value["items"] = {
                str(i)[:100]: {"title": str(v.get("title") or "")[:80], "url": str(v.get("url") or ""),
                               "session": str(v.get("session") or ""), "claude": str(v.get("claude") or ""),
                               "archived": v.get("archived") is True, "wait": v.get("wait") is True,
                               "done": v.get("status") == "既決"}
                for i, v in list(items.items())[:200] if isinstance(v, dict)
                and str(v.get("url") or "").startswith("/email/")}
            _sync_waits(value["items"])
            _sync_archived(value["items"])
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as e:
        api.log(f"digest counts: {e}")
    _counts_cache.update(at=now, value=value)
    return value


# Whether an item's session is put away (archived): AI-za's meta is the truth (2026-12-04, the user). The box keeps its own view
# (items.json's session.archived) for its page; where it differs from the meta, the box is told
# (POST /session-deleted or /session-restored, the item's id and that session's id), in the
# background. A session that is gone counts as put away.
def meta_archived(sid):
    m = api.load_meta(sid) if isinstance(sid, str) and api.session_id_re.match(sid) else None
    return m is None or bool(m.get("archived"))


def _sync_archived(items):
    todo = [(i, v["session"], meta_archived(v["session"])) for i, v in items.items()
            if v.get("session") and v.get("archived") != meta_archived(v["session"])]
    if not todo:
        return

    def run():
        for iid, sid, arch in todo:
            try:
                code = box_post("/session-deleted" if arch else "/session-restored", {"id": iid, "session": sid})
            except (OSError, ValueError, RuntimeError) as e:
                code = str(e)
            if code != 200:
                api.log(f"digest archived sync: {code}")
        _counts_cache["at"] = 0.0
    threading.Thread(target=run, daemon=True).start()


def counts_for_page(c):
    """digest_counts() for the to-do list: the items whose session is not put away (the meta)."""
    if not c or not isinstance(c.get("items"), dict):
        return c
    return dict(c, items={i: {k: x for k, x in v.items() if k not in ("archived", "wait", "done")}
                          for i, v in c["items"].items() if not meta_archived(v.get("session"))})


# ---- Move waiting sessions without breaking links. Only a decision archives. ----
# "filed" distinguishes a new waiting folder entry from the old auto-archive
# "put". Return to the parent immediately and give the box first chance to wake.
WAIT_MARK = "digest_wait"
WAIT_EVERY = 30
WAIT_RESTORE_GRACE = 180
WAIT_RESUME = ("新着まとめの項目 {id} の待ちが解けました。node ~/digest/item.mjs {id} で今の状態を読み、"
               "続きを進めてください。")
WAIT_ITEM_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@+-]{0,99}$")   # put in its message only so
_wait_lock = threading.Lock()


_migrated = False


def _file_wait(sid, meta, mark):
    legacy = meta.get("archived") and mark.get("put") and not mark.get("filed")
    if legacy and not api.clear_mail_archive_marks(sid):
        return mark
    api.file_in_builtin(sid, WAIT_FOLDER["id"])
    if legacy:
        api.archive_session(sid, False)
    updated = dict(mark, filed=True)
    _wait_mark_set(sid, updated)
    return updated


def _migrate_waits():
    # /counts only includes the latest 200 items. Include older stopped sessions.
    global _migrated
    if _migrated:
        return
    with _wait_lock:
        for d in api.iter_session_dirs():
            if not api.session_id_re.fullmatch(d.name):
                continue
            m = api.load_meta(d.name)
            mark = (m or {}).get(WAIT_MARK)
            if (isinstance(mark, dict) and mark.get("put") and not mark.get("off")
                    and not mark.get("filed") and m.get("archived") and api.group_of(m) == GROUP
                    and not m.get("owner") and not m.get("read_only")):
                _file_wait(d.name, m, mark)
        _migrated = True


def wait_tick():
    if api.mailbox and not paused() and has_digest():
        _migrate_waits()
        _counts_cache["at"] = 0.0
        digest_counts()


def _wait_mark_set(sid, mark):
    meta = api.load_meta(sid)
    if meta is None:
        return
    if mark is None:
        if WAIT_MARK not in meta:
            return
        meta.pop(WAIT_MARK, None)
    else:
        meta[WAIT_MARK] = mark
    # the core's to-do list (todo.js) leaves a held one out unless it is working or a card waits
    if mark is not None and not mark.get("off"):
        meta["todo_hold"] = True
    else:
        meta.pop("todo_hold", None)
    api.save_meta(sid, meta)


def _wait_session(v, alive):
    """(the id, its meta) of the session an item's work is in now: the one running its conversation, else
    the item's own; None when it is not a digest session of this user's own."""
    sid = v.get("session")
    if not isinstance(sid, str) or not api.session_id_re.match(sid):
        return None, None
    meta = api.load_meta(sid)
    if meta is None or api.group_of(meta) != GROUP or meta.get("owner") or meta.get("read_only"):
        return None, None
    conv = meta.get("claude_session_id")
    run = next((m for m in alive if m.get("id") == sid or (conv and m.get("claude_session_id") == conv)), None)
    if run is not None and run.get("id") != sid:
        rmeta = api.load_meta(run["id"])
        if rmeta is not None and api.group_of(rmeta) == GROUP and not rmeta.get("owner") and not rmeta.get("read_only"):
            return run["id"], rmeta
    return sid, meta


def _sync_waits(items, now=None):
    now = time.time() if now is None else now
    if not _wait_lock.acquire(blocking=False):
        return                      # another tick is on it
    try:
        alive = None
        for iid, v in items.items():
            if not v.get("session") or iid.startswith("misc:"):
                continue
            if alive is None:
                alive = [m for m in api.list_sessions() if m.get("alive")]
            sid, meta = _wait_session(v, alive)
            if sid is None:
                continue
            mark = meta.get(WAIT_MARK) if isinstance(meta.get(WAIT_MARK), dict) else None
            if mark is not None and mark.get("item") != iid:
                continue            # another item's wait (merged items share a session): that one's
            if v.get("wait") and not v.get("done"):
                if mark is None or mark.get("off"):
                    if meta.get("archived"):
                        continue  # independent, manual archive
                    mark = {"item": iid, "since": now}
                if not mark.get("filed"):
                    mark = _file_wait(sid, meta, mark)
                if mark.get("put") or meta.get("archived") or api.session_busy(sid):
                    continue
                if meta.get("alive") and not meta.get("stopped"):
                    api.stop_later(sid)
                _wait_mark_set(sid, dict(mark, put=now))
                continue
            if mark is None:
                continue
            if not mark.get("off"):
                api.file_in_builtin(sid, FOLDER["id"])
                if not v.get("done"):
                    api.cancel_stop_later(sid)
                if meta.get("archived") and mark.get("put") and not mark.get("filed") and not v.get("done"):
                    if not api.clear_mail_archive_marks(sid):
                        continue
                    api.archive_session(sid, False)
                    meta = api.load_meta(sid) or meta
            if not mark.get("put") or mark.get("woken") or meta.get("archived") or v.get("done"):
                _wait_mark_set(sid, None)
                continue
            if not mark.get("off"):
                _wait_mark_set(sid, dict(mark, off=now))
                continue
            if now - mark["off"] < WAIT_RESTORE_GRACE:
                continue
            _wait_mark_set(sid, None)
            msg = WAIT_RESUME.format(id=iid) if WAIT_ITEM_ID_RE.match(iid) else ""
            code, out = wake_digest_session(sid, msg, meta, by="wait over")
            api.log(f"digest wait: session {sid} brought back, its item's wait is over ({code})")
    except (OSError, ValueError, RuntimeError) as e:
        api.log(f"digest wait: {e!r}")
    finally:
        _wait_lock.release()


def box_post(path, payload):
    """POST to the box's own server (as digest_counts asks it: the bridge IP,
    the signed X-Aiza-* headers) -> its HTTP status."""
    ip = api.box_ip(api.mailbox["container_name"])
    sig = api.sign_requester(getpass.getuser())
    heads = {"User": sig["user"], "Exp": str(sig["exp"]), "Sig": sig["sig"]}
    req = urllib.request.Request(f"http://{ip}:{COUNTS_PORT}{path}", method="POST",
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json",
                                          **{f"X-{p}-{k}": v for p in ("Aiza", "Aigw") for k, v in heads.items()}})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def _box_request(path, payload=None):
    """The box's own server (as box_post), GET or POST -> (status, the JSON answer or None)."""
    ip = api.box_ip(api.mailbox["container_name"])
    sig = api.sign_requester(getpass.getuser())
    heads = {"User": sig["user"], "Exp": str(sig["exp"]), "Sig": sig["sig"]}
    req = urllib.request.Request(f"http://{ip}:{COUNTS_PORT}{path}", method="GET" if payload is None else "POST",
                                 data=None if payload is None else json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json",
                                          **{f"X-{p}-{k}": v for p in ("Aiza", "Aigw") for k, v in heads.items()}})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            code, raw = r.status, r.read(400000)
    except urllib.error.HTTPError as e:
        return e.code, None
    try:
        return code, json.loads(raw)
    except ValueError:
        return code, None


def _session_item(sid):
    """(the digest item a digest session of this user works on, or None; an error answer, or None)."""
    if not api.mailbox or not has_digest():
        return None, (404, {"error": "no new-mail digest here"})
    if not isinstance(sid, str) or not api.session_id_re.match(sid):
        return None, (400, {"error": "session: an id"})
    meta = api.load_meta(sid)
    if not meta or api.group_of(meta) != GROUP:
        return None, (404, {"error": "not a session of the new-mail digest"})
    _counts_cache["at"] = 0.0
    counts = digest_counts()
    if counts is None:
        return None, (502, {"error": "the Email box did not answer"})
    claude = meta.get("claude_session_id") or ""
    ids = [i for i, v in counts.get("items", {}).items()
           if not i.startswith("misc:") and (v.get("session") == sid or (claude and v.get("claude") == claude))]
    if not ids:
        return None, (404, {"error": "no new-mail item of this session"})
    return ids[0], None


def route_merge_cands(req, parts, qs, body):
    """「同じ件にまとめる」 (2026-12-04, the user) in a digest session's ⋯: the
    items of the same box it may be merged into, the same matter first (the
    box ranks them by the items' keywords, which never leave it). Only the
    ids, titles, times and statuses pass, as the to-do list's titles do."""
    item, err = _session_item(qs.get("session", [""])[0])
    if err:
        return err
    try:
        code, d = _box_request("/merge-cands?id=" + urllib.parse.quote(item, safe=""))
    except (OSError, ValueError, RuntimeError) as e:
        api.log(f"digest merge-cands: {e}")
        return 502, {"error": "the Email box did not answer"}
    if code != 200 or not isinstance(d, dict) or not isinstance(d.get("items"), list):
        return 502, {"error": "the Email box refused"}
    out = [{"id": str(x.get("id") or "")[:100], "title": str(x.get("title") or "")[:80],
            "time": str(x.get("time") or "")[:16], "status": str(x.get("status") or "")[:8], "same": x.get("same") is True}
           for x in d["items"][:40] if isinstance(x, dict) and x.get("id")]
    return 200, {"items": out}


def route_merge(req, parts, qs, body):
    """{"session": id, "to": item id}: the session's item merged into `to` in
    the box (both its own items; the box checks it). The page then stops and
    archives the session, as for 既決にしてアーカイブ."""
    sid = body.get("session") if isinstance(body, dict) else None
    to = body.get("to") if isinstance(body, dict) else None
    if not isinstance(to, str) or not 0 < len(to) <= 100:
        return 400, {"error": "to: an item id"}
    item, err = _session_item(sid)
    if err:
        return err
    try:
        code, d = _box_request("/merge", {"from": item, "to": to})
    except (OSError, ValueError, RuntimeError) as e:
        api.log(f"digest merge: {e}")
        return 502, {"error": "the Email box did not answer"}
    _counts_cache["at"] = 0.0
    if code != 200:
        return (code if code in (400, 404) else 502), {"error": "the Email box refused"}
    return 200, {"ok": True}


def route_decide(req, parts, qs, body):
    """「既決にしてアーカイブ」 (2026-12-02, the user):
    {"session": id, "step": "decide" | "archived"}. decide: the digest items
    this session works on become 既決, as the digest's page does it (its
    POST /status, the user's own decision: no ask, so the box also tidies the
    mail away, done-sync.mjs). The page then stops and archives the session
    and says "archived": the box marks the items' session gone (its
    POST /session-deleted, as the page's cleanupSessions does), so neither
    the page nor session-end.mjs stops it again. Only the ids and
    the status pass; no mail is read here."""
    if not api.mailbox or not has_digest():
        return 404, {"error": "no new-mail digest here"}
    sid = body.get("session") if isinstance(body, dict) else None
    step = body.get("step") if isinstance(body, dict) else None
    if not isinstance(sid, str) or not api.session_id_re.match(sid) or step not in ("decide", "archived"):
        return 400, {"error": "session: an id, step: decide or archived"}
    meta = api.load_meta(sid)
    if not meta or api.group_of(meta) != GROUP:
        return 404, {"error": "not a session of the new-mail digest"}
    _counts_cache["at"] = 0.0
    counts = digest_counts()
    if counts is None:
        return 502, {"error": "the Email box did not answer"}
    claude = meta.get("claude_session_id") or ""
    ids = [i for i, v in counts.get("items", {}).items()
           if v.get("session") == sid or (claude and v.get("claude") == claude)]
    if not ids:
        return 404, {"error": "no new-mail item of this session"}
    path, payload = ("/status", lambda i: {"id": i, "status": "既決"}) if step == "decide" else \
        ("/session-deleted", lambda i: {"id": i, "archived": True})
    failed = []
    for i in ids:
        try:
            code = box_post(path, payload(i))
        except (OSError, ValueError, RuntimeError) as e:
            code = str(e)
        if code != 200:
            failed.append(i)
            api.log(f"digest decide {step}: {code}")
    _counts_cache["at"] = 0.0
    if failed:
        return 502, {"error": "the Email box refused", "items": len(ids), "failed": len(failed)}
    return 200, {"items": len(ids)}


# Where no systemd unit runs the digest (aiza's Docker version, docker/README.md):
# $AIZA_DIGEST_CTL is a command run as this user -- `on` starts the digest's page and
# its checks, `status` exits 0 while they run. Unset: the host's sudo mailbox-digest-ctl.
DIGEST_CTL = os.environ.get("AIZA_DIGEST_CTL", "")
# The digest's page from its own origin (2026-11-29, the user): the host's drop-in.
INBOX_URL = os.environ.get("AIZA_INBOX_URL", "") if re.fullmatch(r"https://[a-z0-9.-]+(:\d+)?", os.environ.get("AIZA_INBOX_URL", "")) else ""


def digest_running():
    """mailbox-digest@<this user> is running (systemctl as this user)."""
    if DIGEST_CTL:
        try:
            return subprocess.run([DIGEST_CTL, "status"], capture_output=True, timeout=10).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False
    try:
        r = subprocess.run(["systemctl", "is-active", f"mailbox-digest@{getpass.getuser()}.service"],
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.stdout.strip() == "active"


def route_counts(req, parts, qs, body):
    # "mailbox": the 新着まとめ row is always shown (2026-11-10), even with
    # nothing new or the box not answering -- but only where the box has the
    # digest itself; every user gets an Email box, and the others' rows led
    # nowhere (2026-11-13). "running": whether the digest's services are on.
    # "box": this user has an Email box at all -- the row is shown then too,
    # leading to /email/ and its setup (2026-11-17, the user).
    has = has_digest()
    # "inbox": the origin the digest's page is served from when it is not this
    # host's own (AIZA_INBOX_URL, e.g. https://inbox.<host>; the page frames it there)
    if paused():
        return 200, {"digest": None, "mailbox": has, "box": bool(api.mailbox),
                     "watches": {}, "inbox": INBOX_URL, "running": False}
    return 200, {"digest": counts_for_page(digest_counts()), "mailbox": has, "running": has and digest_running(), "inbox": INBOX_URL,
                 "box": bool(api.mailbox), "watches": box_watches() if has else {}}


# The watches the box's sessions left (digest/watch.mjs, 2026-11-20): the
# to-do list shows each 寝かせ session's under it (「👁 from:jlcpcb.example W2026…」),
# and marks a sleeping box session with none (it wakes only at its date).
# Only the short line watch.mjs made; at most WATCH_SHOW a session.
WATCH_FILE_MAX = 256 * 1024
WATCH_SHORT_MAX = 30
WATCH_SHOW = 3


def box_watches():
    """-> {session id: [short, ...]} of the watches still in force."""
    p = api.mailbox["dir"] / "digest" / "watches.json"
    try:
        fd = os.open(str(p), os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as f:
            raw = f.read(WATCH_FILE_MAX + 1)
        ws = json.loads(raw)["watches"] if len(raw) <= WATCH_FILE_MAX else []
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9 * 3600))
    out = {}
    for w in ws if isinstance(ws, list) else []:
        if not isinstance(w, dict):
            continue
        sid, short, until = w.get("session"), w.get("short"), w.get("until")
        if not (isinstance(sid, str) and api.session_id_re.match(sid) and isinstance(short, str) and short.strip()):
            continue
        if isinstance(until, str) and until < today:
            continue
        lst = out.setdefault(sid, [])
        if len(lst) < WATCH_SHOW:
            lst.append(short.strip()[:WATCH_SHORT_MAX])
    return out


# ---- turning the digest on from the page (2026-11-16, the user). The same command a member runs by
# hand: sudo lets every sandbox user run it, for themselves only (SUDO_USER),
# and it checks the box's files itself.
def paused():
    path = "/var/lib/aiza-digest-paused/" + pwd.getpwuid(os.getuid()).pw_name
    try:
        os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return True


_power_lock = threading.Lock()


def _power_command(action):
    args = [DIGEST_CTL] if DIGEST_CTL else ["sudo", "-n", "/usr/local/sbin/mailbox-digest-ctl"]
    try:
        r = subprocess.run(args + [action], stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=120)
        if not r.returncode and r.stdout.strip() in ("on", "off", "partial", "unconfigured"):
            return r.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def route_power(req, parts, qs, body):
    if not api.mailbox:
        return 404, {"error": "no Email box here"}
    action = "power"
    if req.command == "POST":
        if not api.service_power_owner(req):
            return 403, {"error": "owner only"}
        if body == {"action":"close-screen"}:
            if not paused() or not _power_lock.acquire(False):
                return 409, {"error":"not paused or busy"}
            try:
                if not paused() or run_in_box("close")[0]!=200:
                    return 409, {"error":"close failed"}
            finally:
                _power_lock.release()
        elif body not in ({"action": "stop"}, {"action": "resume"}):
            return 400, {"error": "bad action"}
        else:
            action = "off" if body["action"] == "stop" else "resume"
    elif req.command != "GET":
        return 405, {"error": "bad method"}
    if not _power_lock.acquire(False):
        return 409, {"error": "busy"}
    try:
        if action=="resume" and not has_digest():
            return 409, {"error": "not configured"}
        state = _power_command(action)
        if action != "power":
            _counts_cache.update(at=0.0, value=None)
        if state is None:
            return 503, {"error": "state unavailable"}
        if state == "off":
            # Never interrupt independent item conversations, especially a pending approval.
            if any(m.get("alive") and not m.get("stopped") and api.group_of(m)==GROUP
                   and not m.get("owner") for m in api.list_sessions()):
                state = "partial"
        return 200, {"state": state, "available": True, "paused": paused()}
    finally:
        _power_lock.release()


def route_on(req, parts, qs, body):
    if paused():
        return 409, {"error": "新着まとめは停止中です"}
    if not has_digest():
        return 400, {"error": "この箱にはまだ新着まとめがありません"}
    try:
        r = subprocess.run([DIGEST_CTL, "on"] if DIGEST_CTL else ["sudo", "-n", "/usr/local/sbin/mailbox-digest-ctl", "on"],
                           capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 500, {"error": f"動かせませんでした({type(e).__name__})"}
    if r.returncode:
        return 500, {"error": (r.stderr or r.stdout or "").strip()[-300:] or f"終了コード {r.returncode}"}
    _counts_cache["at"] = 0.0
    return 200, {"ok": True}


# ---- sessions the Email box starts by itself (the deployment notes) -------------
# 2026-11-07, the user through the box's Claude. The box holds no aiza cookie
# and no passkey, so its notify listener takes POST /sessions in the one shape
# the digest page itself sends: a mail-tui session in the digest folder, in the
# digest group, with a first message. No passkey: the caller is the box itself
# (peer kind "mail"), not a browser, and the Claude it starts runs inside that
# same box, which already runs Claude on its own (claude -p); the passkey still
# guards everything a browser does with those sessions afterwards. Bounded so
# a runaway loop cannot fill the host.
BOX_SESSION_LABEL_MAX = 40
BOX_SESSION_MESSAGE_MAX = 500
BOX_SESSION_MAX_ALIVE = 8
BOX_SESSION_RATE = (10, 3600)
_box_session_times = []
_box_session_lock = threading.Lock()


def route_box_session(req, parts, qs, body):
    if paused():
        return 409, {"error": "新着まとめは停止中です"}
    return box_create_digest_session(body)


def box_create_digest_session(body):
    """-> (http code, json). Body: {"preset": "mail-tui", "cwd": "digest",
    "group": "digest", "label", "initial_message", "cols"?, "rows"?,
    "continue"?}.

    "continue" (2026-11-10, ユーザー):
    the aiza id of an earlier digest session for the same thread. Running:
    the message goes to it (200, "continued": "running"). Ended or archived:
    it is resumed in place with its own conversation (201, "continued":
    "resumed"). The conversation is the one that session's meta holds, never
    one the caller names."""
    if not api.mailbox or MAIL_PRESET not in api.mail_presets:
        return 404, {"error": "no Email box here"}
    if not isinstance(body, dict):
        return 400, {"error": "bad body"}
    extra = set(body) - {"preset", "cwd", "group", "label", "initial_message", "cols", "rows", "continue"}
    if extra:
        return 400, {"error": f"not allowed here: {', '.join(sorted(extra))}"}
    if body.get("preset") != MAIL_PRESET or body.get("cwd") != "digest" or body.get("group") != GROUP:
        return 400, {"error": "only preset mail-tui, cwd digest, group digest"}
    label, msg = body.get("label"), body.get("initial_message")
    if not isinstance(label, str) or not label.strip() or len(label) > BOX_SESSION_LABEL_MAX:
        return 400, {"error": f"label: 1-{BOX_SESSION_LABEL_MAX} characters"}
    if not isinstance(msg, str) or not msg.strip() or len(msg) > BOX_SESSION_MESSAGE_MAX:
        return 400, {"error": f"initial_message: 1-{BOX_SESSION_MESSAGE_MAX} characters"}
    size = {}
    for k in ("cols", "rows"):
        v = body.get(k)
        if v is not None:
            if isinstance(v, bool) or not isinstance(v, int) or not 10 <= v <= 400:
                return 400, {"error": f"{k}: 10-400"}
            size[k] = v
    cont, old = body.get("continue"), None
    if cont is not None:
        if not isinstance(cont, str) or not api.session_id_re.match(cont):
            return 400, {"error": "continue: a session id"}
        old = api.load_meta(cont)
        if (not old or old.get("preset") != MAIL_PRESET or api.group_of(old) != GROUP
                or not old.get("claude_session_id") or old.get("read_only")):
            return 404, {"error": "continue: no such digest session"}
    with _box_session_lock:
        n, window = BOX_SESSION_RATE
        now = time.time()
        _box_session_times[:] = [x for x in _box_session_times if now - x < window]
        if len(_box_session_times) >= n:
            return 429, {"error": f"at most {n} per {window} s"}
        if old is not None and _running_of(cont, old) is not None:
            _box_session_times.append(now)
            return wake_digest_session(cont, msg, old, by="box")
        alive = 0
        for d in api.iter_session_dirs():
            m = api.load_meta(d.name)
            if m and m.get("box_created") and not m.get("stopped") and not m.get("archived"):
                alive += 1
        if alive >= BOX_SESSION_MAX_ALIVE:
            return 429, {"error": f"at most {BOX_SESSION_MAX_ALIVE} running at once"}
        _box_session_times.append(now)
    if old is not None:
        # the one way to wake it (below): stopped or put away, resumed in place with its own conversation (D1)
        return wake_digest_session(cont, msg, old, by="box")
    try:
        # 会話だけ (画面なし) (2026-12-11, the user). Where the Email box's 会話だけ is not installed yet, the screen as before.
        api.chat_next()
        try:
            meta = api.create_session(MAIL_PRESET, label.strip(), cwd="digest", group=GROUP, **size)
        except ValueError as e:
            if "まだこのホストに入っていません" not in str(e):
                raise
            api.log(f"[notify] digest session with a screen: {e}")
            meta = api.create_session(MAIL_PRESET, label.strip(), cwd="digest", group=GROUP, **size)
    except (api.UnlockRequired, api.ConversationRunning, ValueError, RuntimeError) as e:
        return (409 if isinstance(e, api.ConversationRunning) else 400), {"error": str(e)}
    fresh = api.load_meta(meta["id"]) or meta
    fresh["box_created"] = True
    api.save_meta(meta["id"], fresh)
    if old is not None and meta["id"] != cont:  # resumed under a new id (see the HTTP path)
        api.succeed_replaced_session(cont, meta["id"])
    api.background(api.send_initial_message, meta["id"], msg)
    if old is None:
        try:
            api.file_new_session(meta, MAIL_PRESET, None)
        except (OSError, ValueError) as e:
            api.log(f"could not file {meta['id']} into a folder: {e}")
    api.log(f"[notify] the Email box {'resumed' if old is not None else 'started'} digest session {meta['id']}")
    out = {"id": meta["id"], "claude_session_id": meta.get("claude_session_id")}
    if old is not None:
        out["continued"] = "resumed"
    return 201, out


# ---- waking a box session for its watch (2026-11-20, the user). A session in the Email box registers a watch with
# digest/watch.mjs; the digest's match step finds a new message that hits it
# and asks for this: the message goes to that session, which is resumed first
# (as a talkto to a stopped session would) when it has stopped. Only the box's
# own sessions (mail-tui), the same 10 an hour as the route above.
def route_watch_wake(req, parts, qs, body):
    if paused():
        return 409, {"error": "新着まとめは停止中です"}
    return box_wake_watch_session(body)


def box_wake_watch_session(body):
    """-> (http code, json). Body: {"session": <aiza id>, "message": str}.
    200 {"id", "how": "running"|"resumed"}; 410 when the session is archived
    or gone (the watch should go too); 409 when it cannot be resumed."""
    if not api.mailbox or MAIL_PRESET not in api.mail_presets:
        return 404, {"error": "no Email box here"}
    if not isinstance(body, dict) or set(body) - {"session", "message"}:
        return 400, {"error": "body: {session, message}"}
    sid, msg = body.get("session"), body.get("message")
    if not isinstance(sid, str) or not api.session_id_re.match(sid):
        return 400, {"error": "session: a session id"}
    if not isinstance(msg, str) or not msg.strip() or len(msg) > BOX_SESSION_MESSAGE_MAX:
        return 400, {"error": f"message: 1-{BOX_SESSION_MESSAGE_MAX} characters"}
    meta = api.load_meta(sid)
    if not meta:
        return 410, {"error": "the session is gone"}
    if meta.get("preset") not in api.mail_presets or meta.get("owner") or meta.get("read_only"):
        return 404, {"error": "not a session of this Email box"}
    with _box_session_lock:
        n, window = BOX_SESSION_RATE
        now = time.time()
        _box_session_times[:] = [x for x in _box_session_times if now - x < window]
        if len(_box_session_times) >= n:
            return 429, {"error": f"at most {n} per {window} s"}
        _box_session_times.append(now)
    # the one way to wake it: an archived one is brought back and resumed (D1: 自動は戻して起こす; till 2026-12-04, 410)
    code, out = wake_digest_session(sid, msg, meta, by="watch")
    if code >= 300:
        return code, out
    return 200, {"id": out["id"], "how": out["continued"]}


# ---- the one way to wake a digest (box) session (2026-12-04, the user) ----
# The page's 「AIで続きから」(POST /digest/continue), the box's autostart (POST /sessions with continue) and a
# watch that hit all come here: running (by its id or its conversation) -> the message goes to it; stopped or
# put away -> brought back (D1) and resumed in place with its own conversation (api.wake_session, the talkto's
# way: the same preset, label, folder and conversation; a new id only when it could not keep it).
def _running_of(sid, meta):
    conv = meta.get("claude_session_id")
    return next((m for m in api.list_sessions() if m.get("alive") and (
        m.get("id") == sid or (conv and m.get("claude_session_id") == conv))), None)


def _send_automatic_notice(sid, msg):
    api.send_initial_message(sid, msg, automatic_notice=True)


def _note_wait_wake(sid):
    with _wait_lock:
        mark = (api.load_meta(sid) or {}).get(WAIT_MARK)
        if isinstance(mark, dict) and not mark.get("woken"):
            _wait_mark_set(sid, dict(mark, woken=True))


def wake_digest_session(sid, msg, meta=None, by="page"):
    if paused():
        return 409, {"error": "新着まとめは停止中です"}
    """-> (code, {"id", "claude_session_id", "continued": "running"|"resumed"}). 200 running, 201 resumed."""
    meta = meta or api.load_meta(sid)
    if not meta:
        return 404, {"error": "no such session"}
    running = _running_of(sid, meta)
    if running is not None:
        rid = running["id"]
        if by != "wait over":
            _note_wait_wake(rid)
        if running.get("archived"):
            api.wake_session(rid, api.load_meta(rid) or running)   # running but put away: brought back (D1)
        if msg:
            api.background(_send_automatic_notice if by != "page" else api.send_initial_message, rid, msg)
        api.log(f"[notify] digest session {rid} reached ({by})")
        return 200, {"id": rid, "claude_session_id": running.get("claude_session_id"), "continued": "running"}
    new = api.wake_session(sid, meta)
    if new is None or new == api.wake_by_root:
        # why, and whether a later try may do: the box writes it down and tries again (autostart.mjs)
        why, again = api.wake_failure() if new is None else ("root のチャットです", False)
        return 409, {"error": "could not resume the session", "why": why, "retry": again}
    if by != "wait over":
        _note_wait_wake(sid)
    if msg:
        api.background(_send_automatic_notice if by != "page" else api.send_initial_message, new, msg)
    api.log(f"[notify] digest session {sid} resumed as {new} ({by})")
    m = api.load_meta(new) or {}
    return 201, {"id": new, "claude_session_id": m.get("claude_session_id") or meta.get("claude_session_id"), "continued": "resumed"}


PAGE_MESSAGE_MAX = 8000      # as the page's own start (digest.js startOk)


def route_continue(req, parts, qs, body):
    if paused():
        return 409, {"error": "新着まとめは停止中です"}
    """POST /digest/continue {"session", "message"?}: the page's 「AIで続きから」(a press there; the passkey
    as for any session started from the page). Only a digest session of this user's own."""
    if not api.mailbox or not has_digest():
        return 404, {"error": "no new-mail digest here"}
    sid = body.get("session") if isinstance(body, dict) else None
    msg = body.get("message") if isinstance(body, dict) else None
    if not isinstance(sid, str) or not api.session_id_re.match(sid) or (
            msg is not None and (not isinstance(msg, str) or len(msg) > PAGE_MESSAGE_MAX)):
        return 400, {"error": "session: an id, message: text"}
    meta = api.load_meta(sid)
    if not meta or api.group_of(meta) != GROUP or meta.get("owner") or meta.get("read_only"):
        return 404, {"error": "not a session of the new-mail digest"}
    where = api.unlock_location(meta)
    if where:
        api.require_unlock(where)          # raises UnlockRequired: the page asks for the passkey and tries again
    return wake_digest_session(sid, (msg or "").strip(), meta, by="page")


# ---- starting the digest from the page (2026-11-17, the user). The steps are the shared copy's
# setup.mjs (email-digest/digest/setup.mjs), the same tool the box's Claude
# runs: here it runs on the host as this user against the box's directory
# (bind-mounted at the same path), except what needs the box's own screen
# (sandbox-desktop), which runs inside the box through `sandbox box`.
SETUP_JS = "/opt/sandbox-shared/email-digest/digest/setup.mjs"
SETUP_NAME_MAX = 40
SETUP_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
GOOGLE_LOGIN = {"gmail": "gmail.py", "calendar": "gcal.py"}
GOOGLE_URL_RE = re.compile(r"https://accounts\.google\.com/\S+")
LOGIN_URL_WAIT = 40
_login = {"proc": None, "which": None, "state": None, "error": ""}
_login_lock = threading.Lock()


def _setup_env():
    d = str(api.mailbox["dir"])
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DIGEST_", "MAILBOX_"))}
    env.update(MAILBOX_HOME=d, DIGEST_DATA=f"{d}/digest", HOME=d)
    return env


def run_setup(*args, timeout=120, stdin=None):
    """setup.mjs <args> --json on the host as this user -> (code, json)."""
    try:
        r = subprocess.run(["node", SETUP_JS, *args, "--json"], capture_output=True, text=True, timeout=timeout, input=stdin,
                           env=_setup_env(), cwd=str(api.mailbox["dir"]), umask=0o077)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 500, {"error": f"準備の道具を動かせませんでした({type(e).__name__})"}
    if r.returncode:
        return 400, {"error": (r.stderr or r.stdout or "").strip()[-300:] or f"終了コード {r.returncode}"}
    try:
        return 200, json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return 500, {"error": "準備の道具の答えが読めませんでした"}


def run_in_box(*args, timeout=120):
    """node setup.mjs <args> inside this user's Email box (its own screen).
    `sandbox box` runs bash there; the command goes in on stdin, quoted."""
    m = api.mailbox
    script = " ".join(shlex.quote(a) for a in ["node", SETUP_JS, *args]) + "\n"
    try:
        r = subprocess.run(["sandbox", "box", m["container_name"], str(m["dir"])], input=script,
                           capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 500, {"error": f"箱で動かせませんでした({type(e).__name__})"}
    out = (r.stdout or "") + (r.stderr or "")
    if r.returncode:
        return 400, {"error": out.strip()[-300:] or f"終了コード {r.returncode}"}
    vnc = re.search(r"https://\S+/sandbox-box/\S+", out)
    return 200, {"ok": True, "screen": vnc.group(0) if vnc else ""}


def start_google_login(which):
    """gmail.py / gcal.py login on the host as this user (the OAuth callback
    can only arrive here), in the background; -> (code, {"url"}). One at a
    time: a login still waiting is stopped first (both wait on one port)."""
    if which not in GOOGLE_LOGIN:
        return 400, {"error": "which: gmail か calendar"}
    tool = api.mailbox["dir"] / GOOGLE_LOGIN[which]
    if not tool.is_file():
        return 400, {"error": "先に「使うものを選ぶ」を済ませてください(入口がまだありません)"}
    with _login_lock:
        old = _login["proc"]
        if old is not None and old.poll() is None:
            old.kill()
        env = _setup_env()
        env.update(PYTHONUNBUFFERED="1", MAILBOX_DIR=str(api.mailbox["dir"]))
        try:
            p = subprocess.Popen(["python3", str(tool), "login"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL, text=True, env=env, cwd=str(api.mailbox["dir"]), umask=0o077)
        except OSError as e:
            return 500, {"error": f"ログインを始められませんでした({type(e).__name__})"}
        _login.update(proc=p, which=which, state="waiting", error="")
    found, lines = threading.Event(), []

    def read():
        for line in p.stdout:
            lines.append(line)
            if GOOGLE_URL_RE.search(line):
                found.set()
        p.wait()
        with _login_lock:
            if _login["proc"] is p:
                _login.update(state="done" if p.returncode == 0 else "failed",
                              error="" if p.returncode == 0 else "".join(lines).strip()[-300:])
        found.set()
    threading.Thread(target=read, daemon=True).start()
    found.wait(LOGIN_URL_WAIT)
    url = next((m.group(0) for m in map(GOOGLE_URL_RE.search, lines) if m), None)
    if not url:
        return 500, {"error": "".join(lines).strip()[-300:] or "承認の URL が出ませんでした"}
    return 200, {"url": url}


def route_setup_status(req, parts, qs, body):
    if paused():
        return 409, {"error": "新着まとめは停止中です"}
    if not api.mailbox:
        return 404, {"error": "no Email box here"}
    code, st = run_setup("status")
    if code != 200:
        return code, st
    with _login_lock:
        st["login"] = {"which": _login["which"], "state": _login["state"], "error": _login["error"]}
    st["running"] = has_digest() and digest_running()
    return 200, st


def route_setup(req, parts, qs, body):
    if paused():
        return 409, {"error": "新着まとめは停止中です"}
    """{"action": "init", "name", "sources": [...]} | {"action": "confirm", "what"}
    | {"action": "login", "which": "gmail"|"calendar", "screen": bool}
    | {"action": "open", "what"} | {"action": "close"} | {"action": "whoami", "what"}
    (the name the box's browser is logged in to that source with, read in the box)"""
    if not api.mailbox:
        return 404, {"error": "no Email box here"}
    if not isinstance(body, dict):
        return 400, {"error": "bad body"}
    a = body.get("action")
    if a == "init":
        name, src = body.get("name"), body.get("sources") or []
        if not isinstance(name, str) or not name.strip() or len(name) > SETUP_NAME_MAX:
            return 400, {"error": f"名前は 1〜{SETUP_NAME_MAX} 文字で"}
        if not isinstance(src, list) or not all(isinstance(x, str) and SETUP_ID_RE.match(x) for x in src):
            return 400, {"error": "sources: 読む先の名前の配列"}
        return run_setup("init", "--name", name.strip(), "--sources", ",".join(src) or "gmail")
    if a == "client":
        # one's own OAuth client, as Google gives it (setup.mjs client; the Docker version)
        text = body.get("json")
        if not isinstance(text, str) or not text.strip() or len(text) > 20000:
            return 400, {"error": "json: Google の OAuth クライアントの JSON"}
        return run_setup("client", stdin=text)
    if a == "confirm":
        what = body.get("what")
        if not isinstance(what, str) or not SETUP_ID_RE.match(what):
            return 400, {"error": "what: 手順の名前"}
        return run_setup("confirm", what)
    if a == "login":
        code, d = start_google_login(body.get("which"))
        if code == 200 and body.get("screen"):
            c2, d2 = run_in_box("show", d["url"])
            d["screen"] = d2.get("screen", "") if c2 == 200 else ""
        return code, d
    if a == "open":
        what = body.get("what")
        if not isinstance(what, str) or not SETUP_ID_RE.match(what):
            return 400, {"error": "what: 読む先の名前"}
        return run_in_box("open", what)
    if a == "close":
        return run_in_box("close")
    if a == "whoami":
        what = body.get("what")
        if not isinstance(what, str) or not SETUP_ID_RE.match(what):
            return 400, {"error": "what: 読む先の名前"}
        return run_in_box("whoami", what)
    return 400, {"error": "action: init・client・confirm・login・open・close・whoami"}


def route_box_login(req, parts, qs, body):
    if paused():
        return 409, {"error": "新着まとめは停止中です"}
    if not api.mailbox:
        return 404, {"error": "no Email box here"}
    if not isinstance(body, dict) or set(body) - {"which"}:
        return 400, {"error": "body: {\"which\": \"gmail\"|\"calendar\"}"}
    return start_google_login(body.get("which"))
