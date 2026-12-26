"""A port for a server the test starts as another process (a server of one's own takes port 0 instead).
From below the range the system hands out by itself (ip_local_port_range): a port it had just given was taken by
another test's connection or server before the process listened on it, once files ran side by side (2026-12-24)."""
import random
import socket


def free_port():
    for _ in range(200):
        p = random.SystemRandom().randrange(20000, 32000)
        with socket.socket() as s:
            try:
                s.bind(("0.0.0.0", p))
            except OSError:
                continue
        return p
    raise RuntimeError("no free port in 20000-31999")
