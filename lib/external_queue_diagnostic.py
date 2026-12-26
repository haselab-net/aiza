"""Read-only, aggregate-only diagnostics; never open the live DB with SQLite."""
import os
import sqlite3
from contextlib import closing
import stat

MAX_BYTES = 32 * 1024 * 1024


def unavailable():
    return {'available': False, 'unconfirmed_count': None, 'queued_count': None,
            'oldest_age_seconds': None, 'age_available': False}


def snapshot(path):
    if not isinstance(path, str) or not os.path.isabs(path) or '..' in path.split('/'):
        raise ValueError()
    parts = [p for p in path.split('/') if p]
    if not parts:
        raise ValueError()
    fds = []
    chain = []
    try:
        parent = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
        fds.append(parent)
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            fds.append(child)
            chain.append((parent, part, child))
            parent = child
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        fds.append(fd)
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or not 0 < before.st_size <= MAX_BYTES:
            raise ValueError()
        def unchanged():
            for directory, name, opened in chain + [(parent, parts[-1], fd)]:
                a, b = os.fstat(opened), os.stat(name, dir_fd=directory, follow_symlinks=False)
                if (a.st_dev, a.st_ino, a.st_mode) != (b.st_dev, b.st_ino, b.st_mode):
                    raise ValueError()
            for suffix in ('-journal', '-wal', '-shm'):
                try:
                    os.stat(parts[-1]+suffix, dir_fd=parent, follow_symlinks=False)
                except FileNotFoundError:
                    continue
                raise ValueError()
        unchanged()
        chunks = []
        remaining = before.st_size
        while remaining:
            chunk = os.read(fd, min(remaining, 1024*1024))
            if not chunk:
                raise ValueError()
            chunks.append(chunk)
            remaining -= len(chunk)
        if os.read(fd, 1):
            raise ValueError()
        after = os.fstat(fd)
        if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns):
            raise ValueError()
        unchanged()
        return b''.join(chunks)
    finally:
        for fd in reversed(fds):
            os.close(fd)


def diagnose(path):
    result = unavailable()
    try:
        data = snapshot(path)
        # All SQLite activity is in memory. No creation, journal recovery,
        # WAL checkpoint, lock file or modification of the supplied directory.
        with closing(sqlite3.connect(':memory:')) as db:
            db.deserialize(data)
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA trusted_schema=OFF')
            ticks = [0]
            def bounded():
                ticks[0] += 1
                return ticks[0] > 1000
            db.set_progress_handler(bounded, 1000)
            unknown = queued = tables = 0
            for name in ('receipts', 'bridge_receipts'):
                kind = db.execute('SELECT type FROM sqlite_master WHERE name=?', (name,)).fetchone()
                if kind is None:
                    if name == 'receipts':
                        raise ValueError()
                    continue  # bridge has not been configured
                if kind != ('table',):
                    raise ValueError()
                columns = {row[1] for row in db.execute('PRAGMA table_info('+name+')')}
                if 'status' not in columns:
                    raise ValueError()
                counts = db.execute("SELECT count(CASE WHEN status='unconfirmed' THEN 1 END), count(CASE WHEN status='queued' THEN 1 END) FROM " + name).fetchone()
                unknown += counts[0]
                queued += counts[1]
                tables += 1
            result.update(available=bool(tables), unconfirmed_count=unknown, queued_count=queued)
            # Existing schema stores no acceptance/claim timestamps. Never infer
            # elapsed queue residence from source sequence or file modification.
    except Exception:
        return unavailable()
    return result
