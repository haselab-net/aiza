"""Administrative receipt of gate reports; never proof of the person's consent."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import stat
import struct
import time
import uuid

CONFIG = Path('/etc/aiza/gate-receipt.json')
DOMAIN = b'aiza-gate-receipt-v2\0'
TRANSITION_FIELDS = {'phase', 'approval', 'attempt', 'trial_id', 'ending', 'policy', 'retry_left'}

def report_fields():
    return dict(phase='report', approval='', attempt='0', trial_id='', ending='', policy='', retry_left='0')

def remaining(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError('receipt deadline')
    return left

OPS = {'turn', 'out-card', 'out-check', 'out-done', 'out-cancel'}


def packed(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
                      allow_nan=False).encode('ascii')


def private_read(path, owner, modes):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    with os.fdopen(fd, 'rb') as f:
        s = os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_uid != owner or stat.S_IMODE(s.st_mode) not in modes:
            raise ValueError('unsafe administrative file')
        return f.read(65537)


def config():
    try:
        raw = private_read(CONFIG, 0, {0o644, 0o640, 0o600})
    except FileNotFoundError:
        return None
    c = json.loads(raw)
    if c.get('enabled') is False:
        return None
    if c.get('enabled') is not True:
        raise ValueError('unknown receipt configuration')
    return c


def validate_event(e):
    if set(e) != {'event_id', 'session', 'operation_id', 'operation', 'hash', 'result'} | TRANSITION_FIELDS:
        raise ValueError('event fields')
    if not all(isinstance(v, str) for v in e.values()):
        raise ValueError('event types')
    if not re.fullmatch('[0-9a-f]{32}', e['event_id']):
        raise ValueError('event id')
    if not re.fullmatch('[A-Za-z0-9_-]{1,128}', e['session']):
        raise ValueError('session')
    if e['operation'] not in OPS or e['result'] not in {'accepted', 'rejected'}:
        raise ValueError('event enum')
    if e['operation'] == 'turn':
        if e['operation_id'] or e['hash']:
            raise ValueError('turn fields')
    elif not re.fullmatch('o[0-9a-f]{12}', e['operation_id']):
        raise ValueError('operation id')
    if e['hash'] and not re.fullmatch('[0-9a-f]{64}', e['hash']):
        raise ValueError('content digest')
    if e['operation'] in {'out-check', 'out-done'} and not e['hash']:
        raise ValueError('missing digest')

    if e['phase'] == 'report':
        if any(e[k] != v for k, v in report_fields().items()):
            raise ValueError('report transition fields')
    else:
        if e['phase'] not in {'start', 'end'} or e['result'] != 'accepted':
            raise ValueError('transition phase')
        if not re.fullmatch('[0-9a-f]{64}', e['approval']) or not re.fullmatch('[0-9a-f]{32}', e['trial_id']):
            raise ValueError('approval/trial identity')
        if e['attempt'] not in {'1', '2', '3', '4'} or e['policy'] not in {'single', 'retryable'}:
            raise ValueError('trial policy')
        if e['retry_left'] not in {'0', '1', '2'}:
            raise ValueError('retry budget')
        if e['phase'] == 'start' and (e['operation'] not in {'out-check', 'out-card'} or e['ending'] or e['retry_left'] != '0'):
            raise ValueError('trial start')
        if e['phase'] == 'end' and (e['operation'] != 'out-done' or e['ending'] not in {'retry', 'complete', 'fallback'}):
            raise ValueError('trial end')
        if e['ending'] == 'retry' and (e['policy'] != 'retryable' or int(e['attempt']) >= 4):
            raise ValueError('retry prohibited')
        if e['ending'] != 'retry' and e['retry_left'] != '0':
            raise ValueError('retry budget outside retry')
        if not re.fullmatch('[0-9a-f]{64}', e['hash']):
            raise ValueError('transition digest')


def verify(receipt, public_keys):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    if set(receipt) != {'record', 'signature'}:
        raise ValueError('receipt fields')
    r = receipt['record']
    if set(r) != {'v', 'series', 'seq', 'previous', 'event', 'key_generation', 'peer_uid', 'received_ns', 'source'}:
        raise ValueError('record fields')
    if r['v'] != 2 or r['source'] != 'peer-report-not-consent':
        raise ValueError('record version/source')
    if type(r['seq']) is not int or r['seq'] < 1 or type(r['peer_uid']) is not int or type(r['received_ns']) is not int:
        raise ValueError('record numbers')
    if not re.fullmatch('[0-9a-f]{64}', r['previous']):
        raise ValueError('previous digest')
    validate_event(r['event'])
    key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_keys[r['key_generation']], validate=True))
    key.verify(base64.b64decode(receipt['signature'], validate=True), DOMAIN + packed(r))
    return hashlib.sha256(packed(receipt)).hexdigest()


def receive_line(conn, deadline=None):
    deadline = deadline if deadline is not None else time.monotonic() + 5
    data = bytearray()
    while len(data) <= 16384:
        conn.settimeout(remaining(deadline))
        b = conn.recv(1)
        if b == b'\n':
            return json.loads(data)
        if not b:
            break
        data.extend(b)
    raise ValueError('incomplete/oversized receipt message')


def submit(c, event):
    validate_event(event)
    uid = os.getuid()
    series = c['peers'][str(uid)]
    deadline = time.monotonic() + 5
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(remaining(deadline))
        s.connect(c['socket'])
        _, server_uid, _ = struct.unpack('3i', s.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if server_uid != c['service_uid']:
            raise ValueError('unexpected receipt service')
        s.settimeout(remaining(deadline))
        s.sendall(packed(event) + b'\n')
        response = receive_line(s, deadline)
    if response.get('ok') is not True:
        raise ValueError('receipt not durable')
    receipt = response['receipt']
    verify(receipt, c['public_keys'])
    r = receipt['record']
    if r['event'] != event or r['peer_uid'] != uid or r['series'] != series:
        raise ValueError('receipt binding')
    remaining(deadline)
    return receipt


def record_result(session, req, result):
    c = config()
    if c is None:
        return None
    event = {**report_fields(), 'event_id': uuid.uuid4().hex, 'session': session,
             'operation_id': req.get('id', ''), 'operation': req.get('op', ''),
             'hash': req.get('hash', ''), 'result': 'accepted' if result.get('ok') is True else 'rejected'}
    if event['operation'] == 'turn':
        event['operation_id'] = event['hash'] = ''
    return submit(c, event)
