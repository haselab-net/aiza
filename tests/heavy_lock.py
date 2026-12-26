"""One heavy test run at a time for this user (2026-12-06, the user): imported by the page tests' common parts (page_harness) and by each test that starts
Chrome by itself, it takes the user's heavy-test lock -- the same file `testlock` takes, shared by
the host and the devbox (~/sandhome/.cache/testlock/heavy.lock; in the box $HOME is ~/sandhome) --
and keeps it until this process ends. Taken already (`testlock`, tryflow's keeper: TESTLOCK_HELD=1,
or earlier in this process): it does not wait again. AIZA_TEST_NO_LOCK=1 leaves it alone.
A run that took it here is ended after LIMIT seconds (AIZA_TEST_LOCK_LIMIT): one that hangs must not keep the others waiting.

    import heavy_lock; heavy_lock.take()   # waits here while another heavy run goes on
"""
import faulthandler
import fcntl
import os
import sys
import threading
import time

LIMIT = 3600
_fd = None
_mu = threading.Lock()     # page tests start several servers at once, from threads


def lock_path(home=None):
    home = home or os.path.expanduser("~")
    base = os.path.join(home, "sandhome") if os.path.isdir(os.path.join(home, "sandhome")) else home
    d = os.path.join(base, ".cache", "testlock")
    os.makedirs(d, mode=0o700, exist_ok=True)
    return os.path.join(d, "heavy.lock")


def take():
    """Waits for the lock (once per process); True when this process holds it now or did already."""
    with _mu:
        return _take()


def _too_long(limit):
    print(f"heavy_lock: {limit:g} 秒たっても終わらないので、この実行を止めます(鍵を空けるため)", file=sys.stderr, flush=True)
    faulthandler.dump_traceback(file=sys.__stderr__)       # where it hangs
    os._exit(124)


def _take():
    global _fd
    if _fd is not None or os.environ.get("TESTLOCK_HELD") == "1" or os.environ.get("AIZA_TEST_NO_LOCK") == "1":
        return True
    fd = os.open(lock_path(), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.lseek(fd, 0, 0)
        who = os.read(fd, 400).decode("utf-8", "replace").strip()
        t0 = time.time()
        print(f"heavy_lock: 重い試験が動いているので、終わるまで待ちます — {who}", file=sys.stderr, flush=True)
        fcntl.flock(fd, fcntl.LOCK_EX)
        print(f"heavy_lock: 空きました({int(time.time() - t0)} 秒待ちました)", file=sys.stderr, flush=True)
    os.ftruncate(fd, 0)
    os.lseek(fd, 0, 0)
    os.write(fd, f"pid {os.getpid()}・{time.strftime('%m/%d %H:%M')} から・{' '.join(sys.argv)[:200]}\n".encode())
    _fd = fd
    limit = float(os.environ.get("AIZA_TEST_LOCK_LIMIT") or LIMIT)
    t = threading.Timer(limit, _too_long, (limit,))
    t.daemon = True
    t.start()
    os.environ["TESTLOCK_HELD"] = "1"    # what this run starts (a test's own python) does not wait for it
    return True

