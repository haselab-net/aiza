"""Trusted Standard Webhooks v1 ingress. No listener is enabled by this module.

Instantiate only in the management process; registry storage must be outside
user/devbox write access. Administration is NOT exposed by the WSGI endpoint.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import sqlite3
import stat
import time
from contextlib import contextmanager

ID = re.compile(r'[A-Za-z0-9_-]{1,256}\Z')
FIELDS = ('service', 'organization', 'installation', 'repository')
MAX_BODY = 65536


class Rejected(ValueError):
    pass


def identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise Rejected('invalid identifier')
    return value


def decode_secret(secret):
    if not isinstance(secret, str) or not secret.startswith('whsec_'):
        raise Rejected('invalid secret')
    try:
        key = base64.b64decode(secret[6:], validate=True)
    except (ValueError, TypeError):
        raise Rejected('invalid secret') from None
    if not 24 <= len(key) <= 64:
        raise Rejected('invalid secret')
    return key


def unique_json(raw):
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise Rejected('duplicate field')
            result[k] = v
        return result
    try:
        result = json.loads(raw, object_pairs_hook=unique)
    except (ValueError, UnicodeError, RecursionError):
        raise Rejected('invalid json') from None
    if not isinstance(result, dict):
        raise Rejected('invalid json')
    return result


def verify(raw, headers, key, now):
    if not isinstance(raw, bytes) or len(raw) > MAX_BODY:
        raise Rejected('invalid body')
    event_id = identifier(headers.get('webhook-id'))
    if len(event_id) > 160:
        raise Rejected('event id too long')
    stamp = headers.get('webhook-timestamp', '')
    if not re.fullmatch(r'[0-9]{1,12}', stamp) or abs(now - int(stamp)) > 300:
        raise Rejected('invalid time')
    signatures = headers.get('webhook-signature', '')
    if not isinstance(signatures, str) or len(signatures) > 4096:
        raise Rejected('invalid signature')
    signed = event_id.encode('ascii') + b'.' + stamp.encode('ascii') + b'.' + raw
    expected = base64.b64encode(hmac.digest(key, signed, 'sha256')).decode('ascii')
    if not any(hmac.compare_digest('v1,' + expected, candidate)
               for candidate in signatures.split(' ') if candidate.isascii()):
        raise Rejected('invalid signature')
    return event_id


class Store:
    """Pin a private management-owned directory; refuse links/unsafe ancestors.

    Production caller runs as root and uses a root-owned directory. Tests use
    their own uid. No caller-controlled path is accepted by the HTTP adapter.
    """
    def __init__(self, directory):
        directory = os.fspath(directory)
        if not os.path.isabs(directory) or '..' in directory.split('/'):
            raise Rejected('unsafe directory')
        fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
        try:
            parts = [p for p in directory.split('/') if p]
            for index, part in enumerate(parts):
                nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = nxt
                info = os.fstat(fd)
                # Sticky /tmp is permitted only as an ancestor; final dir private.
                sticky_parent = index < len(parts)-1 and info.st_uid == 0 and info.st_mode & stat.S_ISVTX
                if info.st_uid not in (0, os.geteuid()) or (info.st_mode & 0o022 and not sticky_parent):
                    raise Rejected('unsafe directory')
            if not parts or os.fstat(fd).st_uid != os.geteuid() or os.fstat(fd).st_mode & 0o077:
                raise Rejected('store must be private')
            dbfd = os.open('webhooks.sqlite', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=fd)
            try:
                info = os.fstat(dbfd)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.geteuid() or info.st_mode & 0o077:
                    raise Rejected('unsafe database')
            finally:
                os.close(dbfd)
            self.fd = fd
            fd = None
        finally:
            if fd is not None:
                os.close(fd)
        with self.transaction() as db:
            db.execute('CREATE TABLE IF NOT EXISTS registrations (id TEXT PRIMARY KEY, scope TEXT NOT NULL, secret BLOB NOT NULL, active INTEGER NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS receipts (source TEXT, event TEXT, digest TEXT NOT NULL, registration TEXT NOT NULL, status TEXT NOT NULL, receipt TEXT, PRIMARY KEY(source,event))')

    def close(self):
        os.close(self.fd)

    @contextmanager
    def transaction(self, *, timeout=5):
        db = sqlite3.connect(f'/proc/self/fd/{self.fd}/webhooks.sqlite', timeout=timeout)
        db.row_factory = sqlite3.Row
        try:
            db.execute('PRAGMA synchronous=FULL')
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()


class Ingress:
    def __init__(self, store, managed, *, enabled=False, clock=time.time):
        self.store, self.managed = store, managed
        self.enabled, self.clock = enabled, clock

    def register(self, session_id, scope, secret):
        """Management route ONLY, after owner browser authentication/CSRF check.

        Common register invalidates prior IDs for this source/session. Scope and
        secret updates must call this again, never edit an existing record.
        """
        identifier(session_id)
        if not isinstance(scope, dict) or set(scope) != set(FIELDS) | {'allowed'}:
            raise Rejected('invalid scope')
        for name in FIELDS:
            identifier(scope[name])
        allowed = scope['allowed']
        if not isinstance(allowed, list) or not 1 <= len(allowed) <= 64:
            raise Rejected('invalid allowlist')
        for pair in allowed:
            if not isinstance(pair, list) or len(pair) != 2:
                raise Rejected('invalid allowlist')
            for value in pair:
                identifier(value)
        key = decode_secret(secret)
        # Canonical copy prevents caller mutation and persists exactly the spec.
        scope_text = json.dumps(scope, sort_keys=True, separators=(',', ':'))
        if len(scope_text.encode()) > 36 * 1024:
            raise Rejected('scope too large')
        spec = unique_json(scope_text)
        with self.store.transaction() as db:
            # Endpoint keys must never be reused, including revoked endpoints.
            if db.execute('SELECT 1 FROM registrations WHERE secret=?', (key,)).fetchone():
                raise Rejected('endpoint key reuse')
            registration = self.managed.managed_notice_register('webhook', session_id, spec=spec)
            rid = identifier(registration['id'])
            if not registration.get('active') or registration.get('source') != 'webhook' or registration.get('session') != session_id or registration.get('spec') != spec:
                raise Rejected('invalid management registration')
            db.execute('INSERT INTO registrations VALUES (?,?,?,1)', (rid, scope_text, key))
        return registration

    def revoke(self, registration_id):
        """Management route ONLY, with the same owner authorization as register."""
        rid = identifier(registration_id)
        # Local receive stops even if common revoke raises/returns ambiguously.
        with self.store.transaction() as db:
            db.execute('UPDATE registrations SET active=0 WHERE id=?', (rid,))
        return self.managed.managed_notice_revoke(rid)

    def _current(self, rid, scope):
        r = self.managed.managed_notice_registration(rid)
        if not isinstance(r, dict) or r.get('id') != rid or not r.get('active') or r.get('source') != 'webhook' or r.get('spec') != scope:
            raise Rejected('inactive registration')
        return r

    def receive(self, registration_id, raw, headers):
        if not self.enabled:
            raise Rejected('disabled')
        rid = identifier(registration_id)
        with self.store.transaction() as db:
            local = db.execute('SELECT * FROM registrations WHERE id=? AND active=1', (rid,)).fetchone()
            if local is None:
                raise Rejected('inactive registration')
            scope = unique_json(local['scope'])
            event_id = verify(raw, headers, local['secret'], self.clock())
            event = unique_json(raw)
            if any(event.get(k) != scope[k] for k in FIELDS) or [event.get('kind'), event.get('action')] not in scope['allowed']:
                raise Rejected('event scope')
            self._current(rid, scope)
            source = json.dumps([scope[k] for k in FIELDS], separators=(',', ':'))
            digest = hashlib.sha256(raw).hexdigest()
            old = db.execute('SELECT * FROM receipts WHERE source=? AND event=?', (source, event_id)).fetchone()
            if old:
                if old['digest'] != digest:
                    raise Rejected('changed duplicate')
                return {'status': old['status'], 'duplicate': True}
            # Durable reservation BEFORE any common accept call. Unknown results
            # are never automatically replayed, even across process restart.
            db.execute('INSERT INTO receipts VALUES (?,?,?,?,?,NULL)', (source, event_id, digest, rid, 'unconfirmed'))
        # Serialize local revoke against dispatch. Common delivery must perform
        # authoritative ownership/generation/link/card checks at actual input.
        with self.store.transaction() as db:
            local = db.execute('SELECT active FROM registrations WHERE id=?', (rid,)).fetchone()
            if not local['active']:
                return {'status': 'rejected', 'duplicate': False}
            self._current(rid, scope)
            receipt = self.managed.managed_notice_accept('webhook', rid, event_id)
            receipt_id = identifier(receipt['id'])
            if receipt.get('registration_id') != rid or receipt.get('occurrence_id') != event_id or receipt.get('source') != 'webhook':
                raise Rejected('invalid receipt')
            status = receipt.get('status')
            if status == 'accepted':
                self.managed.managed_notice_deliver(receipt_id)
                # Delivery API return unspecified: do not infer success.
                status = 'unconfirmed'
            if status not in ('unconfirmed', 'sent', 'rejected'):
                raise Rejected('invalid receipt status')
            db.execute('UPDATE receipts SET status=?,receipt=? WHERE source=? AND event=?', (status, receipt_id, source, event_id))
        return {'status': status, 'duplicate': False}


class WebhookApplication:
    """WSGI ingress mounted only on a management-owned HTTP listener.

    No admin routes. Deployment must supply TLS, request timeouts, connection
    limits and reject duplicate HTTP headers before WSGI normalization.
    """
    def __init__(self, ingress):
        self.ingress = ingress

    def __call__(self, environ, start_response):
        status = '400 Bad Request'
        try:
            if not self.ingress.enabled:
                status = '503 Service Unavailable'
            elif environ.get('REQUEST_METHOD') != 'POST':
                status = '405 Method Not Allowed'
            else:
                path = environ.get('PATH_INFO', '')
                match = re.fullmatch(r'/webhooks/([A-Za-z0-9_-]{1,256})', path)
                length = environ.get('CONTENT_LENGTH', '')
                if not match or not re.fullmatch(r'[0-9]{1,6}', length) or environ.get('HTTP_TRANSFER_ENCODING'):
                    raise Rejected('invalid request')
                size = int(length)
                if not 0 < size <= MAX_BODY:
                    raise Rejected('body size')
                if environ.get('CONTENT_TYPE', '').split(';')[0].strip().lower() != 'application/json':
                    raise Rejected('content type')
                raw = environ['wsgi.input'].read(size)
                if len(raw) != size:
                    raise Rejected('truncated body')
                headers = {name: environ.get('HTTP_' + name.upper().replace('-', '_'), '') for name in ('webhook-id', 'webhook-timestamp', 'webhook-signature')}
                self.ingress.receive(match[1], raw, headers)
                status = '202 Accepted'
        except Rejected:
            pass
        except Exception:
            # No request, secret, traceback or provider payload in HTTP output.
            status = '503 Service Unavailable'
        body = b'accepted\n' if status.startswith('202') else b'unavailable\n'
        start_response(status, [('Content-Type', 'text/plain'), ('Content-Length', str(len(body)))])
        return [body]
