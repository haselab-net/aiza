"""The meeting's link check (the deployment notes) asks only addresses on the internet: every address of
the name, the one it connects to, and each page it is sent on to.

    python3 -m unittest discover -s tests -v
"""
import socket
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from test_shared_search import B

PUBLIC = "93.184.216.34"


class Site(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.server.asked.append((self.headers.get("Host"), self.path))
        to = self.server.to.get(self.path)
        self.send_response(302 if to else 200)
        if to:
            self.send_header("Location", to)
        for k, v in self.server.heads.items():
            self.send_header(k, v)
        self.send_header("Content-Length", "0")
        self.end_headers()


class LinkCheckTest(unittest.TestCase):
    def setUp(self):
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        self.srv.asked, self.srv.to, self.srv.heads = [], {}, {}
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.port = self.srv.server_port
        self.names = {"pub.example": [PUBLIC], "in.example": ["127.0.0.1"], "cgnat.example": ["100.64.0.5"],
                      "mixed.example": [PUBLIC, "10.0.0.1"], "mapped.example": ["::ffff:127.0.0.1"]}
        self.looked, self.dialed = [], []

        def look(host, port, *a, **k):
            self.looked.append(host)
            got = self.names.get(host, [host])
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port)) for a in got]

        def dial(addr, *a, **k):
            self.dialed.append(addr[0])
            sock = socket.socket()                                 # the internet, for this test
            sock.settimeout(5)
            sock.connect(("127.0.0.1", self.port))
            return sock
        for obj, name, fn in ((B.socket, "getaddrinfo", look), (B.socket, "create_connection", dial)):
            p = mock.patch.object(obj, name, fn)
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def test_a_public_page(self):
        self.assertEqual(B.meet_link_check("http://pub.example/a?b=1"), {"embed": True})
        self.assertEqual(self.srv.asked, [("pub.example", "/a?b=1")])
        self.srv.heads = {"X-Frame-Options": "DENY"}
        self.assertEqual(B.meet_link_check("http://pub.example/")["reason"], "x-frame-options")

    def test_names_that_are_not_public(self):
        for h in ("in.example", "cgnat.example", "mixed.example", "mapped.example", "127.0.0.1", "169.254.169.254"):
            self.assertEqual(B.meet_link_check(f"http://{h}/"), {"embed": False, "reason": "not public"}, h)
        self.assertEqual((self.srv.asked, self.dialed), ([], []))

    def test_each_page_it_is_sent_on_to_is_checked(self):
        self.srv.to = {"/in": f"http://127.0.0.1:{self.port}/secret", "/ok": "/next", "/loop": "/loop",
                       "/other": "ftp://pub.example/"}
        self.assertEqual(B.meet_link_check("http://pub.example/in"), {"embed": False, "reason": "not public"})
        self.assertNotIn("/secret", [p for _, p in self.srv.asked])
        self.assertEqual(B.meet_link_check("http://pub.example/ok"), {"embed": True})
        self.assertFalse(B.meet_link_check("http://pub.example/loop")["embed"])
        self.assertFalse(B.meet_link_check("http://pub.example/other")["embed"])

    def test_it_connects_to_the_address_it_checked(self):
        self.assertTrue(B.meet_link_check("http://pub.example/")["embed"])
        self.assertEqual((self.looked, self.dialed), (["pub.example"], [PUBLIC]))


if __name__ == "__main__":
    unittest.main()
