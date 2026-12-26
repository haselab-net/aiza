"""Management backend routes. Must run after normal request-context setup."""
import os
import socket
import struct
import threading
from types import SimpleNamespace
from external_notice import Ingress, Store, Rejected, unique_json

_instances = {}
_lock = threading.Lock()
_bridge_instances = {}


def root_unix_peer(handler):
    try:
        conn = handler.connection
        if conn.family != socket.AF_UNIX:
            return False
        _, uid, _ = struct.unpack('3i', conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i')))
        return uid == 0
    except (AttributeError, OSError, ValueError):
        return False


def ingress(core):
    if os.environ.get('AIZA_ENABLE_WEBHOOKS') != '1':
        raise Rejected('disabled')
    path = core.STATE_DIR / 'external-webhooks'
    with _lock:
        if str(path) not in _instances:
            path.mkdir(mode=0o700, exist_ok=True)
            managed = SimpleNamespace(**{name: getattr(core, name) for name in (
                'managed_notice_register', 'managed_notice_registration',
                'managed_notice_revoke', 'managed_notice_accept', 'managed_notice_deliver')})
            _instances[str(path)] = Ingress(Store(path), managed, enabled=True)
        return _instances[str(path)]


def bridge_ingress(core):
    if os.environ.get('AIZA_ENABLE_BRIDGE') != '1':
        raise Rejected('bridge disabled')
    notice = ingress(core)
    from external_bridge import SlackBridge
    key = str(core.STATE_DIR)
    with _lock:
        if key not in _bridge_instances:
            _bridge_instances[key] = SlackBridge(notice.store, notice.managed, enabled=True)
        return _bridge_instances[key]


def body(handler, maximum):
    for name in ('Content-Length', 'Content-Type', 'webhook-id', 'webhook-timestamp', 'webhook-signature', 'X-Slack-Signature', 'X-Slack-Request-Timestamp', 'X-Aiza-Via'):
        if len(handler.headers.get_all(name, [])) > 1:
            raise Rejected('duplicate header')
    length = handler.headers.get('Content-Length', '')
    if not length.isascii() or not length.isdecimal() or len(length) > 6 or not 0 < int(length) <= maximum or handler.headers.get('Transfer-Encoding'):
        handler.close_connection = True
        raise Rejected('invalid size')
    if handler.headers.get('Content-Type', '').split(';')[0].strip().lower() != 'application/json':
        raise Rejected('content type')
    raw = handler.rfile.read(int(length))
    handler._body_consumed = True
    if len(raw) != int(length):
        raise Rejected('truncated body')
    return raw


def handle(core, handler, parts, on_behalf_of):
    admin = len(parts) == 3 and parts[0] == 'sessions' and parts[2] in ('webhooks','bridge')
    receive = len(parts) == 2 and parts[0] in ('managed-webhook-receive','managed-bridge-receive')
    if not admin and not receive:
        return False
    def reply(code, value):
        handler._json_no_store(code, value)
        return True
    if receive:
        return reply(403, {'error':'dedicated listener only'})
    owner_check = getattr(core, 'managed_notice_owner_page', None)
    if owner_check is None or not owner_check(handler, parts[2], on_behalf_of, getattr(core._REQ, 'root_cli', False)):
        return reply(403, {'error':'forbidden'})
    try:
        bridge = parts[2] == 'bridge'
        sid = parts[1]
        _, err = core.resolve_session_access(sid, None)
        if err:
            return reply(*err)
        data = unique_json(body(handler, 40*1024))
        action = data.get('action')
        available = os.environ.get('AIZA_ENABLE_WEBHOOKS') == '1' and (not bridge or os.environ.get('AIZA_ENABLE_BRIDGE') == '1')
        if not available:
            if data == {'action':'list'}:
                return reply(200, {'available':False, 'registrations':[]})
            return reply(503, {'error':'integration not enabled'})
        app = bridge_ingress(core) if bridge else ingress(core)
        if action == 'register' and set(data) == {'action','scope','secret'}:
            result = app.register(sid, data['scope'], data['secret'])
            return reply(200, result)
        rows = core._notice_ledger().listing(sid)['registrations']
        rows = [r for r in rows if r['source'] == ('bridge' if bridge else 'webhook')]
        if action == 'revoke' and set(data) == {'action','id'}:
            if not any(r['id'] == data['id'] for r in rows):
                raise Rejected('unknown registration')
            app.revoke(data['id'])
            return reply(200, {'ok':True})
        if action == 'list' and set(data) == {'action'}:
            return reply(200, {'available':True, 'registrations': rows})
        raise Rejected('invalid request')
    except (ValueError, KeyError, TypeError):
        return reply(400, {'error':'request rejected'})
    except Exception:
        return reply(503, {'error':'unavailable'})
