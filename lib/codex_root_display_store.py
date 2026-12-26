"""Protected in-memory records for owner-bound root Codex display status."""
import re
import threading
import time

_SESSION = re.compile(r"^[a-f0-9]{8,32}$")
_PANE = re.compile(r"^%[0-9]+$")
_THREAD = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_MODEL = re.compile(r"^[a-z][a-z0-9.\-]{0,48}(\[1m\])?$")
_TTL = 8.0
_LOCK = threading.RLock()
_ROWS = {}


def register(owner_uid, sid, generation, pane_id, pane_tty, pane_pid, pane_starttime, *, expected_thread=None):
    if expected_thread is not None and (not isinstance(expected_thread, str) or not _THREAD.fullmatch(expected_thread)):
        return False
    if (type(owner_uid) is not int or owner_uid <= 0 or not isinstance(sid, str) or not _SESSION.fullmatch(sid)
            or not isinstance(generation, str) or not re.fullmatch(r"[0-9a-f]{48}", generation)
            or not isinstance(pane_id, str) or not _PANE.fullmatch(pane_id)
            or not isinstance(pane_tty, str) or not pane_tty.startswith("/dev/")
            or type(pane_pid) is not int or pane_pid <= 1 or type(pane_starttime) is not int or pane_starttime <= 0):
        return False
    with _LOCK:
        _ROWS[(owner_uid, sid)] = {"registration": object(), "expected_thread": expected_thread,
                                  "generation": generation, "pane": pane_id, "tty": pane_tty,
                                  "pane_pid": pane_pid, "pane_starttime": pane_starttime,
                                  "updated": time.monotonic(), "status": None}
    return True


def binding(owner_uid, sid):
    with _LOCK:
        row = _ROWS.get((owner_uid, sid))
        return dict(row) if row is not None else None


def report(peer_uid, owner_uid, sid, pane_id, pid, starttime, thread, model, mode, *, registration=None):
    if peer_uid != 0 or type(owner_uid) is not int or not isinstance(sid, str):
        return False
    if (not isinstance(thread, str) or not _THREAD.fullmatch(thread)
            or model is not None and (not isinstance(model, str) or not _MODEL.fullmatch(model))
            or mode not in (None, "default", "plan")
            or type(pid) is not int or pid <= 1 or type(starttime) is not int or starttime <= 0):
        return False
    key = (owner_uid, sid)
    with _LOCK:
        row = _ROWS.get(key)
        if row is None or row["pane"] != pane_id:
            return False
        if registration is not None and row["registration"] is not registration:
            return False
        previous = row["status"]
        if row["expected_thread"] not in (None, thread):
            return False
        if previous and (previous["pid"], previous["starttime"], previous["thread"]) != (pid, starttime, thread):
            return False
        row["status"] = {"pid": pid, "starttime": starttime, "thread": thread,
                         "model": model, "mode": mode}
        row["updated"] = time.monotonic()
    return True


def read(owner_uid, sid, generation, *, registration=None):
    with _LOCK:
        row = _ROWS.get((owner_uid, sid))
        if (row is None or (registration is not None and row["registration"] is not registration)
                or row["generation"] != generation or row["status"] is None
                or time.monotonic() - row["updated"] > _TTL):
            return None
        status = row["status"]
        return {"model": status["model"], "mode": status["mode"]}


def clear_owner(owner_uid):
    with _LOCK:
        for key in [key for key in _ROWS if key[0] == owner_uid]:
            _ROWS.pop(key, None)


def clear_all():
    with _LOCK:
        _ROWS.clear()


def clear_session(owner_uid, sid, *, registration):
    with _LOCK:
        row = _ROWS.get((owner_uid, sid))
        if row is not None and row["registration"] is registration:
            _ROWS.pop((owner_uid, sid))
