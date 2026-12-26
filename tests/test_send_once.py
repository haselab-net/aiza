"""A send goes in once (2026-12-01, the user).

The page gives each send a 送る印 (send_id), the same on its retries; POST
/messages types a text in once per id (a second one answers ok, duplicate),
a retry that comes while the first is still on it waits for it, and a first
that did not go in lets the next one try. The gateway never sends a request
again after the backend took it and did not answer in time; a message to a
just-resumed session gets the longer wait.

    python3 -m unittest discover -s tests -v
"""
import socket
import socketserver
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from test_send_stopped import B, SendToStoppedTest, RUN, STOPPED
from test_gateway_login import load_gateway

G = load_gateway()


class SendOnceTest(unittest.TestCase):
    def setUp(self):
        B._send_ids.clear()          # what an earlier test sent is not this one's
        SendToStoppedTest.setUp(self)

    tearDown = SendToStoppedTest.tearDown
    make = SendToStoppedTest.make
    events = SendToStoppedTest.events
    post = SendToStoppedTest.post

    def test_the_same_send_twice_goes_in_once(self):
        self.assertEqual(self.post(RUN, {"text": "作りもの", "send_id": "a1b2c3d4e5"}), (202, {"ok": True}))
        code, body = self.post(RUN, {"text": "作りもの", "send_id": "a1b2c3d4e5"})
        self.assertEqual((code, body.get("duplicate")), (202, True))
        self.assertEqual([s[:2] for s in self.sent], [(RUN, "作りもの")])

    def test_two_sends_of_the_same_text_both_go_in(self):
        self.post(RUN, {"text": "作りもの", "send_id": "a1b2c3d4e5"})
        self.post(RUN, {"text": "作りもの", "send_id": "f6e5d4c3b2"})
        self.post(RUN, {"text": "作りもの"})          # no id (an older page): as before
        self.post(RUN, {"text": "作りもの"})
        self.assertEqual(len(self.sent), 4)

    def test_a_send_that_did_not_go_in_can_be_tried_again_with_its_id(self):
        self.assertEqual(self.post(STOPPED, {"text": "作りもの", "send_id": "a1b2c3d4e5"})[0], 409)
        self.ready = False
        self.assertEqual(self.post(RUN, {"text": "作りもの", "send_id": "a1b2c3d4e5", "wait_ready": True})[0], 503)
        self.ready = True
        self.assertEqual(self.post(RUN, {"text": "作りもの", "send_id": "a1b2c3d4e5", "wait_ready": True}), (202, {"ok": True}))
        self.assertEqual(len(self.sent), 1)

    def test_a_retry_while_the_first_is_still_on_it_waits_and_types_nothing(self):
        def slow(sid, text, submit=True, from_user=None, **kw):
            time.sleep(0.6)
            self.sent.append((sid, text, from_user))
        B.send_message = slow
        got = []
        ts = [threading.Thread(target=lambda: got.append(self.post(RUN, {"text": "作りもの", "send_id": "a1b2c3d4e5"})))
              for _ in range(2)]
        for t in ts:
            t.start()
            time.sleep(0.1)
        for t in ts:
            t.join()
        self.assertEqual(sorted(c for c, _ in got), [202, 202])
        self.assertEqual(sum(1 for _, b in got if b.get("duplicate")), 1)
        self.assertEqual(len(self.sent), 1)

    def test_a_bad_id_is_not_checked(self):
        self.assertIsNone(B.send_id_claim(RUN, "x"))
        self.assertIsNone(B.send_id_claim(RUN, {"a": 1}))


class SlowBackend(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, path, seen, delay):
        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                seen.append(self.path)
                time.sleep(delay)
                self.send_response(202)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")
        super().__init__(path, H)


class GatewayNoResendTest(unittest.TestCase):
    def test_a_request_the_backend_took_is_not_sent_again_after_a_timeout(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "b.sock")
            seen = []
            srv = SlowBackend(path, seen, 1.0)
            threading.Thread(target=srv.serve_forever,
                             kwargs={"poll_interval": 0.05}, daemon=True).start()
            try:
                with self.assertRaises((socket.timeout, TimeoutError)):
                    G.backend_request(path, "POST", "/sessions/x/messages", body=b"{}", timeout=0.3)
                time.sleep(1.2)
                self.assertEqual(seen, ["/sessions/x/messages"])
            finally:
                srv.shutdown()
                srv.server_close()
