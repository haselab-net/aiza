"""Bounded per-UID admission. Network I/O never holds the store lock."""
import socket
import struct
import threading
import time
from aiza_gate_receipt import packed, receive_line, remaining

MAX_PEERS = 64
TOTAL_SECONDS = 4.0


class Connections:
    def __init__(self, store, config, total_seconds=TOTAL_SECONDS):
        if not 1 <= len(config['peers']) <= MAX_PEERS:
            raise ValueError('receipt service supports 1..64 registered peers')
        self.store = store
        self.peers = frozenset(int(uid) for uid in config['peers'])
        self.budget = total_seconds
        self.active = set()
        self.lock = threading.Lock()
        self.threads = set()

    def admit(self, conn, uid, accepted_at):
        # One connection per registered UID reserves capacity for every other UID.
        # No unbounded executor queue, no waiting behind a slow connection of another UID.
        with self.lock:
            if uid not in self.peers or uid in self.active:
                conn.close()
                return False
            self.active.add(uid)
            worker = threading.Thread(target=self.handle, args=(conn, uid, accepted_at + self.budget), daemon=True)
            self.threads.add(worker)
            worker.start()
            return True

    def handle(self, conn, uid, deadline):
        try:
            with conn:
                try:
                    event = receive_line(conn, deadline)
                    receipt = self.store.append(uid, event, deadline=deadline)
                    response = {'ok': True, 'receipt': receipt}
                except Exception:
                    response = {'ok': False, 'error': 'receipt_failed'}
                try:
                    conn.settimeout(remaining(deadline))
                    conn.sendall(packed(response) + b'\n')
                except (OSError, TimeoutError):
                    pass  # any durable late record stays consumed; never undo it after timeout
        finally:
            with self.lock:
                self.active.remove(uid)
                self.threads.discard(threading.current_thread())


def serve(listener, store, config, stop=None):
    connections = Connections(store, config)
    listener.settimeout(0.2)
    while stop is None or not stop.is_set():
        try:
            conn, _ = listener.accept()
        except socket.timeout:
            continue
        accepted_at = time.monotonic()
        try:
            _, uid, _ = struct.unpack('3i', conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            connections.admit(conn, uid, accepted_at)
        except Exception:
            conn.close()
