"""Fixed, non-sensitive connection diagnostics shared by web and CLI.
No discovery, credentials, arbitrary paths, repairs, or network probes here.
"""
import http.client
import json
import os
import pwd
import re
import socket
import stat
import struct
import threading
import time

REQUEST_TIMEOUT = 20

KEYS = ('gateway', 'backend', 'devbox', 'mailbox', 'ssh')
STATES = ('ok', 'unconfigured', 'unknown', 'failure')
LABELS = dict(zip(KEYS, ('Gateway', 'Backend', '作業箱', '追加の箱', 'SSH連携')))
TEXT = {'ok': '確認済み', 'unconfigured': '未設定', 'unknown': '不明', 'failure': '到達失敗の観測あり'}
HINT = {
    'gateway': '画面が開けない場合は管理者に入口の稼働確認を依頼してください。',
    'backend': '不明には休止中・既存接続なし・権限不足を含みます。通常画面を開いた後に再確認できます。',
    'devbox': '起動は行いません。不明の場合は通常の箱の画面で稼働状態を確認してください。',
    'mailbox': '設定の有無だけを表示します。設定済みでも疎通は未確認です。',
    'ssh': '既存の短時間キャッシュだけです。失敗はその観測時点の値で、現在の故障とは限りません。',
}


def validate(value):
    if type(value) is not dict or set(value) != {'version', 'states'} or type(value['version']) is not int or value['version'] != 1:
        raise ValueError('invalid diagnostic')
    states = value['states']
    if type(states) is not dict or set(states) != set(KEYS) or any(type(v) is not str or v not in STATES for v in states.values()):
        raise ValueError('invalid diagnostic')
    return {'version': 1, 'states': {k: states[k] for k in KEYS}}


def unknown():
    return {'version': 1, 'states': dict.fromkeys(KEYS, 'unknown')}


def collect(container_ip, mailbox, machines, cache, now, ttl):
    result = unknown()
    states = result['states']
    states['backend'] = 'ok'
    # Discard addresses and raw exceptions even from a trusted collector.
    try:
        states['devbox'] = 'ok' if container_ip(start=False) else 'unknown'
    except Exception:
        pass
    states['mailbox'] = 'unknown' if mailbox else 'unconfigured'
    states['ssh'] = 'unconfigured' if not machines else 'unknown'
    recent = [cache.get(m) for m in machines]
    fresh = [x[1] for x in recent if isinstance(x, tuple) and len(x) == 2
             and type(x[0]) in (float, int) and 0 <= now - x[0] < ttl and type(x[1]) is bool]
    if False in fresh:
        states['ssh'] = 'failure'
    elif machines and len(fresh) == len(machines):
        states['ssh'] = 'ok'
    return result


def read_response(response):
    if response.status != 200:
        raise ValueError('diagnostic unavailable')
    raw = response.read(4097)
    if len(raw) > 4096:
        raise ValueError('diagnostic too large')
    return validate(json.loads(raw))


def request_report(conn):
    # Keep an independent handle: getresponse() may clear conn.sock for
    # Connection: close while HTTPResponse still owns the live socket.
    deadline = time.monotonic() + REQUEST_TIMEOUT
    if conn.sock is None:
        if not conn.auto_open:
            raise OSError('diagnostic unavailable')
        conn.connect()
    conn.auto_open = 0
    guard = conn.sock.dup()
    response = None

    def abort():
        try:
            guard.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    timer = threading.Timer(max(0, deadline - time.monotonic()), abort)
    timer.daemon = True
    timer.start()
    try:
        conn.request('GET', '/connection-doctor', headers={'X-Aiza-Unlock-Key': ''})
        response = conn.getresponse()
        result = read_response(response)
        if time.monotonic() >= deadline:
            raise TimeoutError('diagnostic unavailable')
        return result
    finally:
        timer.cancel()
        timer.join()  # do not close/reuse the guard while abort is running
        guard.close()
        if response is not None:
            response.close()


class OwnBackend(http.client.HTTPConnection):
    """Only the effective user's fixed socket; no socket activation/proxy."""
    def __init__(self):
        super().__init__('localhost', timeout=20)

    def connect(self):
        uid = os.geteuid()
        name = pwd.getpwuid(uid).pw_name
        if not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}', name):
            raise OSError('unavailable')
        directory = '/run/aiza-backend'
        dst = os.lstat(directory)
        if not stat.S_ISDIR(dst.st_mode) or dst.st_uid != 0 or (dst.st_mode & 0o022 and not dst.st_mode & stat.S_ISVTX):
            raise OSError('unavailable')
        path = directory + '/' + name + '-backend.sock'
        before = os.lstat(path)
        if not stat.S_ISSOCK(before.st_mode) or before.st_uid != uid or before.st_mode & 0o077:
            raise OSError('unavailable')
        peer = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            peer.settimeout(self.timeout)
            peer.connect(path)
            after = os.lstat(path)
            _, peer_uid, _ = struct.unpack('3i', peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i')))
            if peer_uid != uid or (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino):
                raise OSError('unavailable')
        except Exception:
            peer.close()
            raise
        self.sock = peer


def local_report():
    conn = OwnBackend()
    try:
        return request_report(conn)
    except Exception:
        return unknown()
    finally:
        conn.close()


def render(value):
    states = validate(value)['states']
    rows = ''.join('<tr><th>' + LABELS[k] + '</th><td>' + TEXT[states[k]] + '</td><td>' + HINT[k] + '</td></tr>' for k in KEYS)
    return ('<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            '<title>接続診断</title><h1>接続診断（管理者用・読取専用）</h1>'
            '<p>本人の接続経路だけを表示します。修復・起動・外部への通信は行いません。'
            '不明は障害を意味しません。Backendは既に開いている接続だけを利用します。</p>'
            '<p><a href="doctor">再確認</a> · <a href="doctor.json">JSON</a> · <a href="/settings">設定へ</a></p>'
            '<table><thead><tr><th>経路</th><th>状態</th><th>確認の手がかり</th></tr></thead><tbody>' + rows + '</tbody></table></html>')
