"""Read fixed Codex display fields only from the rollout held by one TUI process."""
import json
import os
import re
import stat
from pathlib import Path

_THREAD = re.compile(r"^[0-9a-f-]{36}$")
_MODEL = re.compile(r"^[a-z][a-z0-9.\-]{0,48}(\[1m\])?$")


def _event(raw):
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    if not isinstance(value, dict) or value.get("type") != "turn_context":
        return None
    payload = value.get("payload")
    if not isinstance(payload, dict):
        return None
    model = payload.get("model")
    if not isinstance(model, str) or not _MODEL.fullmatch(model):
        model = None
    collaboration = payload.get("collaboration_mode") or payload.get("collaborationMode")
    mode = collaboration.get("mode") if isinstance(collaboration, dict) else None
    if mode not in ("default", "plan"):
        mode = None
    return model, mode


def rollout_snapshot(codex_home):
    """Record only inode/size append offsets; this never selects a thread."""
    root = Path(codex_home).resolve() / "sessions"
    snapshot = {}
    try:
        for base, _dirs, files in os.walk(root):
            for name in files:
                if not name.endswith(".jsonl"):
                    continue
                path = Path(base) / name
                try:
                    st = path.stat(follow_symlinks=False)
                    if stat.S_ISREG(st.st_mode):
                        snapshot[(st.st_dev, st.st_ino)] = st.st_size
                except OSError:
                    continue
    except OSError:
        pass
    return snapshot


def observe_process_rollout(pid, starttime, *, expected_thread=None, baseline=None):
    """Return (thread, model, mode, fd identity) only for a rollout open by pid.

    No directory scan is used to pick a conversation. The process must hold an
    FD to the file, and the thread id must come from that same file's
    session_meta. Resumes are accepted only for the explicit expected thread
    and only when this process has appended a turn_context after launch.
    """
    if type(pid) is not int or pid <= 1 or type(starttime) is not int:
        return None
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            raw_stat = f.read().split()
        if int(raw_stat[21]) != starttime:
            return None
        fds = os.listdir(f"/proc/{pid}/fd")
    except (OSError, ValueError, IndexError):
        return None
    found = {}
    code_home = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex")).resolve()
    sessions_root = str(code_home / "sessions") + os.sep
    for name in fds:
        fdpath = f"/proc/{pid}/fd/{name}"
        try:
            path = os.readlink(fdpath)
            if not path.endswith(".jsonl") or not os.path.realpath(path).startswith(sessions_root):
                continue
            st = os.stat(fdpath)
            if not stat.S_ISREG(st.st_mode):
                continue
            key = (st.st_dev, st.st_ino)
            if key in found:
                continue
            with open(fdpath, "rb") as f:
                first = f.readline(65537)
                meta = json.loads(first)
                payload = meta.get("payload") if isinstance(meta, dict) else None
                thread = payload.get("id") if isinstance(payload, dict) else None
                if meta.get("type") != "session_meta" or not isinstance(thread, str) or not _THREAD.fullmatch(thread):
                    continue
                if expected_thread is not None and thread != expected_thread:
                    continue
                offset = (baseline or {}).get(key, 0)
                if st.st_size <= offset:
                    continue
                model = mode = None
                f.seek(offset)
                if offset:
                    f.seek(offset - 1)
                    boundary = f.read(1)
                    f.seek(offset)
                    if boundary != b"\n":
                        f.readline()  # ignore any partial record present at launch
                while True:
                    line = f.readline(1024 * 1024)
                    if not line:
                        break
                    # Avoid decoding message/tool transcript rows entirely.
                    if b'"turn_context"' not in line:
                        continue
                    event = _event(line)
                    if event is not None:
                        model, mode = event
                if model is not None or mode is not None:
                    found[key] = (thread, model, mode, st.st_dev, st.st_ino)
        except (OSError, ValueError, TypeError, IndexError):
            continue
    return next(iter(found.values())) if len(found) == 1 else None
