"""Private, revocable root Codex control input apart from ordinary stdin."""
import json
import os
import re
import selectors
import socket
import struct
import threading
import time

CONTROL_FD_ENV = "AIZA_ROOT_CODEX_CONTROL_FD"
FRAME_MAX = 1024
SIDE_FRAME_MAX = 8192      # /btw: one side question (the deployment notes, 2026-12-14)
SIDE_TEXT_MAX = 1000
MAX_PENDING = 8
MAX_LEASE_NS = 2_000_000_000
DEADLINE = struct.Struct("!Q")
CREDENTIALS = struct.Struct("3i")
FD = struct.Struct("i")
REQUEST_ID = re.compile(r"aiza-root-control-[0-9a-f]{32}")
RUNTIME_ID = re.compile(r"aiza-root-runtime-[0-9a-f]{32}")
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh")
THREAD = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
GENERATION = re.compile(r"[0-9a-f]{48}")
MODEL = re.compile(r"[A-Za-z0-9._\[\]-]{1,60}")


def _private_socket(sock, peer_pid, peer_uid):
    return (sock.family == socket.AF_UNIX
            and sock.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) == socket.SOCK_SEQPACKET
            and CREDENTIALS.unpack(sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED,
                                                   CREDENTIALS.size))[:2] == (peer_pid, peer_uid))


def _registration(dispatcher):
    packet, controls, flags, _ = dispatcher.recvmsg(
        DEADLINE.size, socket.CMSG_SPACE(FD.size), socket.MSG_CMSG_CLOEXEC)
    descriptors = []
    try:
        for level, kind, data in controls:
            if (level, kind) == (socket.SOL_SOCKET, socket.SCM_RIGHTS):
                for (fd,) in struct.iter_unpack("i", data[:len(data) // FD.size * FD.size]):
                    descriptors.append(fd)
        if not packet:
            raise EOFError
        if (len(packet) != DEADLINE.size or len(descriptors) != 1
                or flags & (socket.MSG_TRUNC | socket.MSG_CTRUNC)):
            return None
        until, = DEADLINE.unpack(packet)
        now = time.monotonic_ns()
        if not now < until <= now + MAX_LEASE_NS:
            return None
        channel = socket.socket(fileno=descriptors[0])
        descriptors.clear()
        return channel, until
    finally:
        for fd in descriptors:
            os.close(fd)


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate control field")
    return fields


def _control_frame(packet):
    if not packet.endswith(b"\n") or packet.count(b"\n") != 1:
        return None
    try:
        frame = json.loads(packet, object_pairs_hook=_unique_fields)
    except (UnicodeError, ValueError, RecursionError):
        return None
    if (not isinstance(frame, dict) or set(frame) != {"type", "request_id", "request"}
            or frame["type"] != "control_request" or not isinstance(frame["request_id"], str)):
        return None
    req = frame["request"]
    if (not isinstance(req, dict) or not isinstance(req.get("thread"), str)
            or THREAD.fullmatch(req["thread"]) is None or not isinstance(req.get("control_generation"), str)
            or GENERATION.fullmatch(req["control_generation"]) is None):
        return None
    if RUNTIME_ID.fullmatch(frame["request_id"]):
        if set(req) != {"subtype", "thread", "control_generation", "action", "value"} or req["subtype"] != "root_codex_runtime":
            return None
        action, value = req["action"], req["value"]
        if action != "side" and len(packet) > FRAME_MAX:
            return None             # 漏洩対策: only a side question may be larger
        if (action in ("read", "compact") and value is None
                or action == "effort" and value in EFFORTS
                or action == "fast" and type(value) is bool
                or action == "side" and isinstance(value, str) and 0 < len(value) <= SIDE_TEXT_MAX):
            return frame
        return None
    if len(packet) > FRAME_MAX:
        return None             # only a side question may be larger
    if (REQUEST_ID.fullmatch(frame["request_id"]) is None
            or set(req) != {"subtype", "thread", "control_generation", "field", "value"}
            or req["subtype"] != "set_root_codex_control"):
        return None
    if req["field"] == "mode" and req["value"] in ("default", "plan"):
        return frame
    if req["field"] == "model" and isinstance(req["value"], str) and MODEL.fullmatch(req["value"]):
        return frame
    return None


class _RootControlReceiver:
    def __init__(self, dispatcher, handler, peer_pid, peer_uid):
        if not _private_socket(dispatcher, peer_pid, peer_uid):
            raise PermissionError("unexpected root Codex control dispatcher")
        dispatcher.setblocking(False)
        self.dispatcher, self.handler = dispatcher, handler
        self.peer_pid, self.peer_uid = peer_pid, peer_uid
        self.closed = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name="root-codex-controls")
        self.thread.start()

    def close(self):
        self.closed.set()
        try:
            self.dispatcher.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    @staticmethod
    def _discard(selector, channel):
        selector.unregister(channel)
        channel.close()

    def _register(self, selector):
        try:
            registration = _registration(self.dispatcher)
        except (OSError, ValueError):
            return
        if registration is None:
            return
        channel, until = registration
        try:
            if (len(selector.get_map()) < MAX_PENDING + 1
                    and _private_socket(channel, self.peer_pid, self.peer_uid)):
                channel.setblocking(False)
                selector.register(channel, selectors.EVENT_READ, until)
                return
        except OSError:
            pass
        channel.close()

    def _deliver(self, selector, channel, until):
        try:
            packet, _, flags, _ = channel.recvmsg(SIDE_FRAME_MAX)
        except OSError:
            return
        finally:
            self._discard(selector, channel)
        if flags & (socket.MSG_TRUNC | socket.MSG_CTRUNC):
            return
        frame = _control_frame(packet)
        if frame is not None and not self.closed.is_set() and time.monotonic_ns() < until:
            self.handler(frame)

    def _run(self):
        try:
            with self.dispatcher, selectors.DefaultSelector() as selector:
                selector.register(self.dispatcher, selectors.EVENT_READ)
                try:
                    while not self.closed.is_set():
                        now = time.monotonic_ns()
                        for key in tuple(selector.get_map().values()):
                            if key.data is not None and key.data <= now:
                                self._discard(selector, key.fileobj)
                        for key, _ in selector.select(0.05):
                            if key.fileobj is self.dispatcher:
                                self._register(selector)
                            else:
                                self._deliver(selector, key.fileobj, key.data)
                finally:
                    for key in tuple(selector.get_map().values()):
                        if key.fileobj is not self.dispatcher:
                            key.fileobj.close()
        except (EOFError, OSError):
            pass
        finally:
            self.closed.set()


def start_root_control_receiver(handler):
    """Start only from the root relay's inherited endpoint, then forget its env entry."""
    value = os.environ.pop(CONTROL_FD_ENV, None)
    if os.geteuid() != 0 or value is None or re.fullmatch(r"[0-9]{1,9}", value) is None:
        return None
    fd = int(value)
    if fd < 3:
        return None
    try:
        os.set_inheritable(fd, False)
        dispatcher = socket.socket(fileno=fd)
    except OSError:
        return None
    try:
        return _RootControlReceiver(dispatcher, handler, os.getppid(), 0)
    except (OSError, ValueError):
        dispatcher.close()
        return None
