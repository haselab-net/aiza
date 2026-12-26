"""Private administrative store. Inconsistent database/head requires operator review."""
import base64
import contextlib
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import stat
import time
from aiza_gate_receipt import DOMAIN, packed, private_read, validate_event, verify, remaining


class Store:
    def __init__(self, directory, config):
        self.root = Path(directory)
        self.c = config
        st = self.root.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o700:
            raise ValueError('unsafe store directory')

    @contextlib.contextmanager
    def lock(self, deadline=None, *, create=True):
        fd = os.open(self.root / 'lock', os.O_RDWR | (os.O_CREAT if create else 0) | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            st = os.fstat(fd)
            if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid()
                    or stat.S_IMODE(st.st_mode) != 0o600 or st.st_nlink != 1):
                raise ValueError('unsafe lock')
            while True:
                if deadline is not None:
                    remaining(deadline)
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    time.sleep(min(0.01, remaining(deadline)) if deadline else 0.01)
            yield
        finally:
            os.close(fd)

    @contextlib.contextmanager
    def db(self, deadline=None, *, readonly=False):
        private_read(self.root / 'records.sqlite', os.getuid(), {0o600})
        if readonly:
            if any(self.root.glob('records.sqlite-*')):
                raise ValueError('unexpected journal')
            with contextlib.closing(sqlite3.connect(
                    (self.root / 'records.sqlite').as_uri() + '?mode=ro', uri=True)) as db:
                yield db
            return
        db = sqlite3.connect(self.root / 'records.sqlite', timeout=min(1, remaining(deadline)) if deadline else 1)
        if deadline is not None:
            db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
        db.execute('PRAGMA synchronous=FULL')
        db.execute('PRAGMA journal_mode=DELETE')
        try:
            with db:
                yield db
        finally:
            db.close()

    def head(self, value):
        p = self.root / 'head.tmp'
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        with os.fdopen(fd, 'wb') as f:
            f.write(packed(value)); f.flush(); os.fsync(f.fileno())
        os.replace(p, self.root / 'head.json')
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def check_key(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        path = self.root / 'signing.key'
        if path.lstat().st_nlink != 1 or not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError('unsafe signing file')
        key = Ed25519PrivateKey.from_private_bytes(private_read(path, os.getuid(), {0o600}))
        expected = self.c['public_keys'][self.c['key_generation']]
        if key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw) != base64.b64decode(expected, validate=True):
            raise ValueError('wrong key generation')

    def initialize(self):
        with self.lock():
            if set(os.listdir(self.root)) != {'lock', 'signing.key'}:
                raise FileExistsError('initialization requires pristine state')
            self.check_key()
            fd = os.open(self.root / 'records.sqlite', os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
            with self.db() as db:
                db.execute('CREATE TABLE records (seq INTEGER PRIMARY KEY, event_id TEXT UNIQUE NOT NULL, receipt BLOB NOT NULL)')
            fd = os.open(self.root / 'head.json', os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600)
            with os.fdopen(fd, 'wb') as out:
                out.write(packed({'seq': 0, 'digest': '0' * 64}))
                out.flush()
                os.fsync(out.fileno())
            fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)

    def check(self, db, deadline=None):
        head = json.loads(private_read(self.root / 'head.json', os.getuid(), {0o600}))
        seq, digest = 0, '0' * 64
        for number, event_id, raw in db.execute('SELECT seq,event_id,receipt FROM records ORDER BY seq'):
            if deadline is not None:
                remaining(deadline)
            receipt = json.loads(raw)
            r = receipt['record']
            new_digest = verify(receipt, self.c['public_keys'])
            if number != seq + 1 or r['seq'] != number or r['previous'] != digest or r['event']['event_id'] != event_id:
                raise ValueError('record discontinuity')
            if self.c['peers'].get(str(r['peer_uid'])) != r['series']:
                raise ValueError('unregistered record principal')
            seq, digest = number, new_digest
        if head != {'seq': seq, 'digest': digest}:
            raise ValueError('missing/rolled back records or head')
        return head

    def transition(self, db, uid, series, event, deadline):
        last = None
        history = []
        for (raw,) in db.execute('SELECT receipt FROM records ORDER BY seq'):
            remaining(deadline)
            r = json.loads(raw)['record']
            e = r['event']
            if (r['peer_uid'] == uid and r['series'] == series and e['session'] == event['session']
                    and e['operation_id'] == event['operation_id'] and e['phase'] != 'report'):
                last = e
                history.append(e)
        if event['phase'] == 'report':
            return
        if last is not None and last['hash'] != event['hash']:
            raise ValueError('changed operation digest')
        if event['phase'] == 'start':
            if last is None:
                if event['attempt'] != '1':
                    raise ValueError('initial attempt gap')
            elif last['approval'] != event['approval']:
                if last['phase'] != 'end' or last['ending'] != 'fallback' or event['attempt'] != '1':
                    raise ValueError('approval change without fallback')
            elif (last['phase'] != 'end' or last['ending'] != 'retry'
                  or int(event['attempt']) != int(last['attempt']) + 1
                  or event['policy'] != last['policy'] or event['trial_id'] == last['trial_id']):
                raise ValueError('attempt consumed or retry not recorded')
        else:
            if last is None or last['phase'] != 'start':
                raise ValueError('end without active attempt')
            for field in ('approval', 'attempt', 'trial_id', 'policy'):
                if event[field] != last[field]:
                    raise ValueError('end binding')
            if event['ending'] == 'retry' and int(event['retry_left']) > 3 - int(event['attempt']):
                raise ValueError('retry budget increased')
            if event['ending'] == 'retry' and int(event['attempt']) > 1:
                previous_end = history[-2]
                if int(event['retry_left']) > int(previous_end['retry_left']) - 1:
                    raise ValueError('retry budget exhausted')
            if event['ending'] == 'fallback' and event['policy'] != 'single':
                raise ValueError('fallback policy')

    def append(self, uid, event, deadline=None):
        deadline = deadline if deadline is not None else time.monotonic() + 5
        remaining(deadline)
        validate_event(event)
        series = self.c['peers'].get(str(uid))
        if not isinstance(series, str) or not series or len(series) > 128:
            raise ValueError('unregistered peer')
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        with self.lock(deadline), self.db(deadline) as db:
            head = self.check(db, deadline)
            existing = db.execute('SELECT receipt FROM records WHERE event_id=?', (event['event_id'],)).fetchone()
            if existing:
                prior = json.loads(existing[0])
                if (event['phase'] == 'end' and prior['record']['event'] == event
                        and prior['record']['peer_uid'] == uid and prior['record']['series'] == series):
                    remaining(deadline)
                    return prior  # recover only a durable END, never a new permission to send
                raise ValueError('duplicate event')
            self.transition(db, uid, series, event, deadline)
            generation = self.c['key_generation']
            key = Ed25519PrivateKey.from_private_bytes(private_read(self.root / 'signing.key', os.getuid(), {0o600}))
            record = {'v': 2, 'series': series, 'seq': head['seq'] + 1,
                      'previous': head['digest'], 'event': event, 'key_generation': generation,
                      'peer_uid': uid, 'received_ns': time.time_ns(), 'source': 'peer-report-not-consent'}
            receipt = {'record': record, 'signature': base64.b64encode(key.sign(DOMAIN + packed(record))).decode('ascii')}
            digest = verify(receipt, self.c['public_keys'])
            remaining(deadline)
            db.execute('INSERT INTO records VALUES (?,?,?)', (record['seq'], event['event_id'], packed(receipt)))
            db.commit()
            # Complete the protected head even if a syscall passed the deadline. Never erase a late commit.
            self.head({'seq': record['seq'], 'digest': digest})
            remaining(deadline)  # late durable records remain consumed, but return no permission
            return receipt
