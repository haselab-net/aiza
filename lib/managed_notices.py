"""Host-private notification ledger. Never import records from session directories.

The backend serializes lifecycle changes and delivery with its wake lock. Unknown
outcomes are terminal: a claim is durable before any process is started.
"""
import datetime as dt
import json
import fcntl
import os
import re
import secrets
import stat
import threading
from contextlib import contextmanager
from pathlib import Path
from zoneinfo import ZoneInfo

TEXT = {
    'weekly': 'AI座の定期通知です。利用者が登録した週次の仕事を確認してください。この通知は本人の入力・承認ではありません。登録されていない自己反復やタイマーの追加はしないでください。',
    'webhook': 'AI座の連携通知です。登録された外部イベントを確認してください。この通知は本人の入力・承認ではありません。',
    'bridge': 'AI座の連携通知です。登録された連携先の更新を確認してください。この通知は本人の入力・承認ではありません。',
}


def next_weekly(spec, after):
    """Strictly after `after`. DST gap: skip; fold: first occurrence only."""
    day, clock, zone = spec['weekday'], spec['time'], spec['timezone']
    if type(day) is not int or not 0 <= day <= 6:
        raise ValueError('曜日は月曜0から日曜6です')
    if not isinstance(clock, str) or len(clock) != 5:
        raise ValueError('時刻は HH:MM です')
    try:
        hour, minute = map(int, clock.split(':'))
        if clock != f'{hour:02d}:{minute:02d}':
            raise ValueError()
        dt.time(hour, minute)
        tz = ZoneInfo(zone)
    except (ValueError, TypeError, KeyError):
        raise ValueError('時刻またはタイムゾーンが不正です') from None
    date = dt.datetime.fromtimestamp(after, tz).date()
    for offset in range(22):
        d = date + dt.timedelta(days=offset)
        if d.weekday() != day:
            continue
        local = dt.datetime.combine(d, dt.time(hour, minute), tzinfo=tz)
        ts = local.timestamp()
        if dt.datetime.fromtimestamp(ts, tz).replace(tzinfo=None) != local.replace(tzinfo=None):
            continue
        if ts > after:
            return ts
    raise ValueError('次の日時を計算できません')


class Ledger:
    def __init__(self, directory, owner):
        self.directory, self.owner = Path(directory), owner
        self.lock = threading.RLock()

    @contextmanager
    def transaction(self):
        with self.lock:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            dfd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                fcntl.flock(dfd, fcntl.LOCK_EX)
                st = os.fstat(dfd)
                if st.st_uid != os.getuid() or st.st_mode & 0o077:
                    raise PermissionError('notification directory is not private')
                try:
                    fd = os.open('ledger.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
                except FileNotFoundError:
                    data = {'targets': {}, 'registrations': {}, 'receipts': {}}
                else:
                    with os.fdopen(fd) as f:
                        st = os.fstat(f.fileno())
                        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
                            raise PermissionError('invalid notification ledger')
                        data = json.load(f)
                yield data
                name = '.new-' + secrets.token_hex(12)
                fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dfd)
                try:
                    with os.fdopen(fd, 'w') as f:
                        json.dump(data, f, ensure_ascii=False, allow_nan=False)
                        f.flush()
                        os.fsync(f.fileno())
                    os.rename(name, 'ledger.json', src_dir_fd=dfd, dst_dir_fd=dfd)
                    os.fsync(dfd)
                finally:
                    try:
                        os.unlink(name, dir_fd=dfd)
                    except FileNotFoundError:
                        pass
            finally:
                os.close(dfd)

    def target_created(self, sid, config):
        with self.transaction() as db:
            db['targets'][sid] = dict(config, owner=self.owner, generation=secrets.token_hex(16), active=True)
            for r in db['registrations'].values():
                if r['session'] == sid:
                    r['active'] = False

    def invalidate(self, sid):
        with self.transaction() as db:
            if sid in db['targets']:
                db['targets'][sid]['active'] = False
            for r in db['registrations'].values():
                if r['session'] == sid:
                    r['active'] = False

    def invalidate_all(self):
        with self.transaction() as db:
            for r in db['registrations'].values():
                r['active'] = False

    def register(self, source, sid, spec, now, *, scope_generation=None):
        if source not in TEXT:
            raise ValueError('unknown notification source')
        if source == 'weekly':
            spec = {k: spec[k] for k in ('weekday', 'time', 'timezone')}
            due = next_weekly(spec, now)
        elif source == 'webhook':
            fields = {'service', 'organization', 'installation', 'repository', 'allowed'}
            valid_id = lambda v: isinstance(v, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,256}', v) is not None
            if (not isinstance(spec, dict) or set(spec) != fields
                    or any(not valid_id(spec[k]) for k in fields - {'allowed'})
                    or not isinstance(spec['allowed'], list) or not 1 <= len(spec['allowed']) <= 64
                    or any(not isinstance(pair, list) or len(pair) != 2 or not all(map(valid_id, pair)) for pair in spec['allowed'])
                    or len(json.dumps(spec).encode()) > 36 * 1024):
                raise ValueError('invalid webhook scope')
            spec, due = json.loads(json.dumps(spec)), None
        else:
            fields = {'service', 'organization', 'installation', 'channel', 'thread', 'sender', 'work_scope', 'allow_body'}
            valid_id = lambda v: isinstance(v, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', v) is not None
            scope = spec.get('work_scope') if isinstance(spec, dict) else None
            if (not isinstance(spec, dict) or set(spec) != fields or spec['service'] not in ('slack', 'discord')
                    or any(not valid_id(spec[k]) for k in ('organization', 'installation', 'channel', 'sender'))
                    or not isinstance(spec['thread'], str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', spec['thread'])
                    or spec['allow_body'] is not True or not isinstance(scope, str) or not 1 <= len(scope) <= 2000
                    or any((ord(c) < 32 and c != '\n') or 127 <= ord(c) <= 159
                           or ord(c) in (0x061c, 0x200e, 0x200f) or 0x202a <= ord(c) <= 0x202e
                           or 0x2066 <= ord(c) <= 0x2069 for c in scope)
                    or len(json.dumps(spec, ensure_ascii=False).encode()) > 16 * 1024):
                raise ValueError('invalid bridge scope')
            spec, due = dict(spec), None
        with self.transaction() as db:
            target = db['targets'].get(sid)
            if not target or not target['active'] or target['owner'] != self.owner:
                raise ValueError('この会話は定期通知の対象ではありません。新しい非共有のdevbox会話を作成してください')
            for old in db['registrations'].values():
                if old['session'] == sid and old['source'] == source:
                    old['active'] = False
            rid = secrets.token_hex(16)
            r = dict(id=rid, source=source, session=sid, generation=target['generation'],
                     active=True, spec=spec, next=due, created=now, scope_generation=scope_generation)
            db['registrations'][rid] = r
            return dict(r)

    def revoke(self, rid):
        with self.transaction() as db:
            if rid in db['registrations']:
                db['registrations'][rid]['active'] = False

    def listing(self, sid):
        with self.transaction() as db:
            return {'registrations': [dict(r) for r in db['registrations'].values() if r['session'] == sid],
                    'receipts': [dict(r) for r in db['receipts'].values() if r['session'] == sid][-20:]}

    def accept(self, source, rid, occurrence, now):
        if not isinstance(occurrence, str) or not 1 <= len(occurrence) <= 160:
            raise ValueError('invalid occurrence')
        with self.transaction() as db:
            r = db['registrations'].get(rid)
            if not r or r['source'] != source or not r['active']:
                raise ValueError('registration revoked')
            target = db['targets'].get(r['session'])
            if not target or not target['active'] or target['generation'] != r['generation'] or target['owner'] != self.owner:
                raise ValueError('target revoked')
            for old in db['receipts'].values():
                if (old['registration_id'], old['occurrence_id']) == (rid, occurrence):
                    return dict(old)
            receipt = dict(id=secrets.token_hex(16), registration_id=rid, occurrence_id=occurrence,
                           session=r['session'], generation=r['generation'], source=source,
                           status='accepted', created=now, scope_generation=r.get('scope_generation'))
            db['receipts'][receipt['id']] = receipt
            return dict(receipt)

    def check(self, receipt_id, claim=False):
        with self.transaction() as db:
            q = db['receipts'][receipt_id]
            r = db['registrations'][q['registration_id']]
            t = db['targets'][q['session']]
            if (not r['active'] or not t['active'] or t['owner'] != self.owner
                    or t['generation'] != q['generation'] or r['generation'] != q['generation']
                    or q['status'] != ('accepted' if claim else 'unconfirmed')):
                raise ValueError('notification is no longer valid')
            if claim:
                q['status'] = 'unconfirmed'
            return dict(q), dict(t)

    def reject_pending(self, receipt_id):
        with self.transaction() as db:
            q = db['receipts'].get(receipt_id)
            if q and q['status'] == 'accepted':
                q['status'] = 'rejected'

    def finish(self, receipt_id, status):
        with self.transaction() as db:
            db['receipts'][receipt_id]['status'] = status

    def due(self, now):
        with self.transaction() as db:
            for r in db['registrations'].values():
                if r['active'] and r['source'] == 'weekly' and r['next'] <= now:
                    due = r['next']
                    r['next'] = next_weekly(r['spec'], now)
                    target = db['targets'].get(r['session'])
                    if not target or not target['active'] or target['generation'] != r['generation']:
                        r['active'] = False
                        continue
                    qid = secrets.token_hex(16)
                    db['receipts'][qid] = dict(id=qid, registration_id=r['id'], occurrence_id=str(int(due)),
                        session=r['session'], generation=r['generation'], source='weekly', status='accepted', created=now, scope_generation=r.get('scope_generation'))
            # Only accepted (never attempted) work survives a restart as runnable.
            return [q['id'] for q in db['receipts'].values() if q['source'] == 'weekly' and q['status'] == 'accepted']


def managed_notice_proxy_peer(handler):
    """Pin the Unix peer's lifetime while systemd reports its unit. Fail closed."""
    import select
    import socket
    import struct
    import subprocess
    pidfd = None
    try:
        conn = handler.connection
        if conn.family != socket.AF_UNIX or not 1000 <= os.getuid() <= 1099:
            return False
        pid, uid, _ = struct.unpack('3i', conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i')))
        if uid != 0 or pid <= 0:
            return False
        pidfd = os.pidfd_open(pid, 0)
        poll = select.poll()
        poll.register(pidfd, select.POLLIN)
        if poll.poll(0):
            return False
        result = subprocess.run(['/usr/bin/systemctl', '--no-pager', 'whoami', str(pid)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=2, close_fds=True,
            env={'PATH': '/usr/bin:/bin', 'LANG': 'C', 'LC_ALL': 'C',
                 'SYSTEMD_PAGER': '', 'SYSTEMD_PAGERSECURE': '1', 'SYSTEMD_COLORS': '0'})
        if poll.poll(0) or result.returncode != 0:
            return False
        port = 21000 + os.getuid() - 1000
        return re.fullmatch(rf'aiza-backend-proxy-{port}@[0-9]+-[0-9]+-[0-9]+\.service', result.stdout.strip()) is not None
    except (AttributeError, OSError, ValueError, struct.error, subprocess.SubprocessError):
        return False
    finally:
        if pidfd is not None:
            os.close(pidfd)


def managed_notice_owner_page(handler, kind, on_behalf_of=None, root_cli=False):
    """Cookie/Origin assertion only from the owner's actual systemd proxy unit."""
    headers = handler.headers
    if (kind not in ('weekly', 'webhooks', 'bridge', 'codex-devbox-consent', 'service-power') or on_behalf_of is not None or root_cli
            or headers.get('X-Aiza-Via') or headers.get('X-Aiza-On-Behalf-Of')
            or headers.get('X-Aiza-Root-Cli') or headers.get('X-Aiza-Owner-Page') != kind):
        return False
    if hasattr(headers, 'get_all') and len(headers.get_all('X-Aiza-Owner-Page', [])) != 1:
        return False
    return managed_notice_proxy_peer(handler)
