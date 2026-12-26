"""Dedicated, private AF_UNIX receiver. No routes on the normal gateway."""
import os
import json
import re
import socket
import socketserver
import stat
import threading
from http.server import BaseHTTPRequestHandler
from external_notice import Rejected, MAX_BODY
from external_notice_routes import ingress, root_unix_peer, body, bridge_ingress


class Receiver(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    def setup(self):
        super().setup()
        self.connection.settimeout(5)
    def log_message(self, *args):
        pass  # no request path, signature, payload or secret logging
    def do_POST(self):
        status = 400
        response = b''
        try:
            match = re.fullmatch(r'/(receive|bridge)/([A-Za-z0-9_-]{1,256})', self.path)
            if not root_unix_peer(self) or not match or self.headers.get('X-Aiza-Via') != 'webhook-relay':
                status = 403
            else:
                raw = body(self, MAX_BODY)
                if match[1] == 'bridge':
                    headers = {k:self.headers.get(k,'') for k in ('x-slack-request-timestamp','x-slack-signature','webhook-id','webhook-timestamp','webhook-signature')}
                    result = self.server.bridge.receive(match[2],raw,headers)
                    response = json.dumps(result).encode()
                else:
                    headers = {k:self.headers.get(k,'') for k in ('webhook-id','webhook-timestamp','webhook-signature')}
                    self.server.ingress.receive(match[2],raw,headers)
                status = 202
        except Rejected:
            pass
        except Exception:
            status = 503
        self.send_response(status)
        self.send_header('Content-Length',str(len(response)))
        self.send_header('Content-Type','application/json')
        self.end_headers()
        self.wfile.write(response)
        self.close_connection = True


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    # Bounded handlers: slow fixed-notice startup cannot monopolize Slack ACKs.
    daemon_threads = True
    def __init__(self,*args,**kwargs):
        self.slots=threading.BoundedSemaphore(16)
        super().__init__(*args,**kwargs)
    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request,address)
        except BaseException:
            self.slots.release()
            raise
    def process_request_thread(self,request,address):
        try:
            super().process_request_thread(request,address)
        finally:
            self.slots.release()
    allow_reuse_address = False
    request_queue_size = 16


def start(core):
    if os.environ.get('AIZA_ENABLE_WEBHOOKS') != '1':
        return None
    app = ingress(core)
    path = f'/proc/self/fd/{app.store.fd}/ingress.sock'
    try:
        old = os.stat('ingress.sock', dir_fd=app.store.fd, follow_symlinks=False)
    except FileNotFoundError:
        old = None
    if old:
        if not stat.S_ISSOCK(old.st_mode) or old.st_uid != os.geteuid() or old.st_mode & 0o077:
            raise Rejected('unsafe receiver socket')
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        probe.settimeout(1)
        try:
            probe.connect(path)
        except ConnectionRefusedError:
            current = os.stat('ingress.sock', dir_fd=app.store.fd, follow_symlinks=False)
            if (old.st_dev,old.st_ino) != (current.st_dev,current.st_ino):
                raise Rejected('receiver changed')
            os.unlink('ingress.sock', dir_fd=app.store.fd)
        else:
            raise Rejected('receiver already active')
        finally:
            probe.close()
    server = Server(path, Receiver)
    os.chmod('ingress.sock', 0o600, dir_fd=app.store.fd, follow_symlinks=False)
    server.ingress = app
    if os.environ.get('AIZA_ENABLE_BRIDGE') == '1':
        server.bridge = bridge_ingress(core)
        def dispatch():
            while True:
                try:
                    worked = server.bridge.dispatch_once()
                except Exception:
                    # Durable unconfirmed claim prevents replay on this loop.
                    worked = False
                if not worked:
                    threading.Event().wait(1)
        threading.Thread(target=dispatch,name='bridge-delivery',daemon=True).start()
    threading.Thread(target=server.serve_forever, name='webhook-receiver', daemon=True).start()
    return server
