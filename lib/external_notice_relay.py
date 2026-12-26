"""Unpublished WSGI relay: root-managed endpoint map -> fixed local backend.

No TCP destination, owner, session or registration is taken from event content.
Runs separately from the ordinary logged-in gateway. Disabled by default.
"""
import http.client
import json
import os
import pwd
import re
import socket
import stat
import struct
from dataclasses import dataclass
from external_notice import MAX_BODY, Rejected, identifier, unique_json


@dataclass(frozen=True)
class SocketTarget:
    path: str
    uid: int


def _snapshot(info):
    return (info.st_dev, info.st_ino, info.st_uid, info.st_gid,
            info.st_mode, info.st_nlink)


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, target):
        super().__init__('localhost', timeout=20)
        if not isinstance(target, SocketTarget) or type(target.uid) is not int or target.uid < 0:
            raise Rejected('trusted socket target required')
        self.target = target

    def connect(self):
        target = self.target
        path = target.path
        if not isinstance(path, str) or not os.path.isabs(path) or '..' in path.split('/'):
            raise Rejected('unsafe socket path')
        parts = [part for part in path.split('/') if part]
        if len(parts) < 2:
            raise Rejected('unsafe socket path')
        fds = []
        chain = []
        connection = None
        try:
            parent = os.open('/', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            fds.append(parent)
            for index, name in enumerate(parts[:-1]):
                child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                fds.append(child)
                info = os.fstat(child)
                sticky = index < len(parts)-2 and info.st_uid == 0 and bool(info.st_mode & stat.S_ISVTX)
                if info.st_uid not in (0, target.uid) or (info.st_mode & 0o022 and not sticky):
                    raise Rejected('unsafe socket directory')
                if index == len(parts)-2 and (info.st_uid != target.uid or info.st_mode & 0o077):
                    raise Rejected('socket directory must be private')
                chain.append((parent, name, child, _snapshot(info)))
                parent = child
            # O_PATH pins this exact socket inode, rather than just its parent.
            endpoint = os.open(parts[-1], os.O_PATH | os.O_NOFOLLOW, dir_fd=parent)
            fds.append(endpoint)
            info = os.fstat(endpoint)
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid != target.uid or info.st_mode & 0o077 or info.st_nlink != 1:
                raise Rejected('unsafe endpoint')
            chain.append((parent, parts[-1], endpoint, _snapshot(info)))
            def unchanged():
                for directory, name, opened, expected in chain:
                    if (_snapshot(os.fstat(opened)) != expected or
                            _snapshot(os.stat(name, dir_fd=directory, follow_symlinks=False)) != expected):
                        raise Rejected('socket path changed')
            unchanged()
            connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            connection.settimeout(self.timeout)
            connection.connect(f'/proc/self/fd/{endpoint}')
            _, peer_uid, _ = struct.unpack('3i', connection.getsockopt(
                socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i')))
            if peer_uid != target.uid:
                raise Rejected('unexpected socket peer')
            unchanged()
            # HTTPConnection may send headers/body only after connect returns.
            self.sock = connection
            connection = None
        finally:
            if connection is not None:
                connection.close()
            for fd in reversed(fds):
                os.close(fd)


def load_private_config(path):
    """Open a root-owned private file through root-owned, nonwritable parents."""
    if not os.path.isabs(path) or '..' in path.split('/'):
        raise Rejected('unsafe relay config')
    parts = [p for p in path.split('/') if p]
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in parts[:-1]:
            nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nxt
            st = os.fstat(fd)
            if st.st_uid != 0 or st.st_mode & 0o022:
                raise Rejected('unsafe relay directory')
        config_fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(config_fd, 'rb') as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o077 or st.st_nlink != 1 or st.st_size > 65536:
                raise Rejected('unsafe relay config')
            return unique_json(f.read(65537))
    finally:
        os.close(fd)


def load_routes(path):
    return validate_routes(load_private_config(path))


def validate_routes(routes):
    if not isinstance(routes, dict) or len(routes) > 128:
        raise Rejected('invalid relay routes')
    copy = {}
    for endpoint, value in routes.items():
        identifier(endpoint)
        if not isinstance(value, dict) or set(value) not in ({'owner', 'registration_id'}, {'owner', 'registration_id','kind'}):
            raise Rejected('invalid relay route')
        owner = value['owner']
        if not isinstance(owner, str) or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}', owner):
            raise Rejected('invalid owner')
        kind=value.get('kind','webhook')
        if kind not in ('webhook','bridge'):
            raise Rejected('invalid route kind')
        copy[endpoint] = {'owner':owner, 'registration_id':identifier(value['registration_id']), 'kind':kind}
    return copy


def owner_socket(owner):
    account = pwd.getpwnam(owner)
    if account.pw_uid < 1000 or not account.pw_dir.startswith('/home/'):
        raise Rejected('invalid target account')
    return SocketTarget(account.pw_dir + '/.aiza-state/external-webhooks/ingress.sock', account.pw_uid)


class Relay:
    def __init__(self, routes, *, enabled=False, connection=UnixConnection, resolve=owner_socket):
        self.routes = validate_routes(routes)
        self.enabled = enabled
        self.connection = connection
        self.resolve = resolve

    def __call__(self, env, start_response):
        status = '400 Bad Request'
        challenge_body = None
        try:
            if not self.enabled:
                status = '503 Service Unavailable'
            elif env.get('REQUEST_METHOD') != 'POST':
                status = '405 Method Not Allowed'
            else:
                match = re.fullmatch(r'/hooks/([A-Za-z0-9_-]{1,256})', env.get('PATH_INFO',''))
                route = self.routes.get(match[1]) if match else None
                if route is None or env.get('QUERY_STRING'):
                    raise Rejected('unknown endpoint')
                length = env.get('CONTENT_LENGTH', '')
                if not re.fullmatch(r'[0-9]{1,6}', length) or not 0 < int(length) <= MAX_BODY or env.get('HTTP_TRANSFER_ENCODING'):
                    raise Rejected('invalid size')
                if env.get('CONTENT_TYPE','').split(';')[0].strip().lower() != 'application/json':
                    raise Rejected('content type')
                raw = env['wsgi.input'].read(int(length))
                if len(raw) != int(length):
                    raise Rejected('truncated body')
                headers = {'Content-Type':'application/json', 'X-Aiza-Via':'webhook-relay'}
                names = ('x-slack-request-timestamp','x-slack-signature') if route['kind']=='bridge' else ('webhook-id','webhook-timestamp','webhook-signature')
                for name in names:
                    value = env.get('HTTP_'+name.upper().replace('-','_'),'')
                    if not isinstance(value, str) or not value or len(value)>4096 or not value.isascii() or any(ord(c)<32 or ord(c)==127 for c in value):
                        raise Rejected('invalid header')
                    headers[name] = value
                connection = self.connection(self.resolve(route['owner']))
                try:
                    # One request only. Timeout/ambiguous response: never replay.
                    connection.request('POST', ('/bridge/' if route['kind']=='bridge' else '/receive/')+route['registration_id'], body=raw, headers=headers)
                    response = connection.getresponse()
                    status = '202 Accepted' if response.status == 202 else '503 Service Unavailable'
                    if route['kind']=='bridge' and response.status == 202:
                        status='200 OK'
                        result=unique_json(response.read(1024))
                        if 'challenge' in result:
                            challenge=result['challenge']
                            if not isinstance(challenge,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,256}',challenge):
                                raise Rejected('invalid challenge')
                            challenge_body=json.dumps({'challenge':challenge}).encode()
                finally:
                    connection.close()
        except Rejected:
            pass
        except Exception:
            status = '503 Service Unavailable'
        body = (challenge_body or b'accepted\n') if status.startswith(('200','202')) else b'unavailable\n'
        start_response(status, [('Content-Type','application/json' if challenge_body else 'text/plain'), ('Content-Length',str(len(body)))])
        return [body]


def application_from_config(path, *, enabled=False):
    # No environment-controlled default path or lazy listener is created.
    if not enabled:
        return Relay({}, enabled=False)
    if os.geteuid() != 0:
        raise Rejected('management relay requires root')
    return Relay(load_routes(path), enabled=True)
