"""POST /notify (the deployment notes): a push not tied to a session, from this
user's own devbox or Email box only, with a same-site url and a rate limit.

    python3 -m unittest discover -s tests -v
"""
import json
import unittest

from test_shared_search import B


class NotifyApiTest(unittest.TestCase):
    def setUp(self):
        self.saved = {n: getattr(B, n) for n in ("container_ip", "box_ip", "MAILBOX", "NOTIFY_RATE")}
        self.started = []
        B.container_ip = lambda start=True: self.started.append(start) or "172.17.0.5"
        B.box_ip = lambda name: {"mail": "172.17.0.9"}[name]
        B.MAILBOX = {"container_name": "mail"}
        B._notify_peers.clear()
        B._notify_sent.clear()

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        B._notify_peers.clear()
        B._notify_sent.clear()

    def test_peers(self):
        self.assertEqual(B.notify_peer_kind("172.17.0.5"), "devbox")
        self.assertEqual(B.notify_peer_kind("172.17.0.9"), "mail")
        self.assertIsNone(B.notify_peer_kind("172.17.0.7"))

    def test_an_old_address_is_looked_up_again(self):
        # the leak review (2026-11-25): our devbox stopped, its address went to another user's box
        self.assertEqual(B.notify_peer_kind("172.17.0.5"), "devbox")
        asked = []
        B.container_ip = lambda start=True: asked.append(start) or "10.89.0.20"   # ours now has another address
        self.assertEqual(B.notify_peer_kind("172.17.0.5"), "devbox")      # still fresh: no new lookup
        self.assertEqual(asked, [])
        for e in B._notify_peers.values():
            e["ts"] -= B.NOTIFY_PEER_REFRESH_SEC + 1
        self.assertIsNone(B.notify_peer_kind("172.17.0.5"))              # stale: looked up, no longer ours
        self.assertEqual(asked, [False])                                  # looked up without starting the devbox
        self.assertEqual(B.notify_peer_kind("10.89.0.20"), "devbox")

    def test_a_stopped_devbox_is_not_started_by_a_lookup(self):
        self.assertIsNone(B.notify_peer_kind("172.17.0.7"))
        self.assertEqual(self.started, [False])

    def test_no_mailbox_configured(self):
        B.MAILBOX = None
        self.assertIsNone(B.notify_peer_kind("172.17.0.9"))
        self.assertEqual(B.notify_peer_kind("172.17.0.5"), "devbox")

    def test_payload(self):
        # R5 without exceptions (2026-12-05): the box sends a kind; its title and message are never shown
        p = B.notify_payload({"kind": "wait", "title": "待ち成立: 件名", "message": "要約の文", "url": "/email/#mail%3A1"})
        self.assertEqual((p["title"], p["message"], p["session_id"]), ("AI座", "新着: 待っていたものが来ました", None))
        self.assertNotIn("件名", json.dumps(p, ensure_ascii=False))
        self.assertNotIn("要約", json.dumps(p, ensure_ascii=False))
        self.assertEqual(B.notify_payload({"title": "待ち", "message": "成立しました"})["message"], B.NOTIFY_OTHER)   # an old box
        self.assertEqual(B.notify_payload({"kind": "nope"})["message"], B.NOTIFY_OTHER)
        for k in ("stopped", "not_given", "unread_source", "denied", "not_woken"):
            self.assertTrue(B.notify_payload({"kind": k})["message"].startswith("新着: "))
        for bad in ({"url": "//evil.example/"}, {"url": "https://evil.example/"}, {"url": "/\\evil"}, {"url": "/" + "x" * 600},
                    {"kind": 1}, {"url": 1}, []):
            with self.assertRaises(ValueError, msg=bad):
                B.notify_payload(bad)

    def post(self, sid, body, peer="172.17.0.9", length=None):
        """POST /sessions/<sid>/notify from `peer`, through the handler itself."""
        import io
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        h = B.NotifyOnlyHandler.__new__(B.NotifyOnlyHandler)
        h.client_address, h.path = (peer, 1), f"/sessions/{sid}/notify"
        h.headers, h.rfile, h.wfile = {"Content-Length": str(len(raw) if length is None else length)}, io.BytesIO(raw), io.BytesIO()
        h.requestline, h.request_version, h.command, h.close_connection = "POST", "HTTP/1.1", "POST", False
        h.log_message = lambda *a: None
        h.do_POST()
        return int(h.wfile.getvalue().split()[1])

    def session_notify(self):
        from unittest import mock
        pushed, hooks = [], []
        kinds = {"aaaaaaaaaa01": "devbox", "aaaaaaaaaa09": "mail", "aaaaaaaaaa05": "root"}
        for k, v in {"send_push_notification": lambda sid, m, **kw: pushed.append((sid, m)),
                     "task_hook": lambda sid, p: hooks.append((sid, p["hook_event_name"])),
                     "spawn_kind_of": kinds.get}.items():
            p = mock.patch.object(B, k, v)
            p.start()
            self.addCleanup(p.stop)
        return pushed, hooks

    def test_a_sessions_notice_is_in_our_words(self):
        pushed, hooks = self.session_notify()
        for body in ({"message": "件名の文"}, {"hook_event_name": "件名の文"}, {"message": {"a": "件名の文"}}, {}):
            self.assertEqual(self.post("aaaaaaaaaa09", body), 200)
        self.assertEqual([m for _, m in pushed], ["チャットからお知らせがあります(チャットで見てください)"] * 4)
        self.assertEqual(self.post("aaaaaaaaaa09", {"hook_event_name": "Stop"}), 200)
        self.assertEqual(self.post("aaaaaaaaaa01", {"hook_event_name": "Notification"}, peer="172.17.0.5"), 200)
        self.assertEqual(hooks, [("aaaaaaaaaa09", "Stop"), ("aaaaaaaaaa01", "Notification")])

    def test_a_sessions_notice_is_from_its_own_container(self):
        pushed, hooks = self.session_notify()
        for sid, peer in (("aaaaaaaaaa01", "172.17.0.9"), ("aaaaaaaaaa09", "172.17.0.5"), ("aaaaaaaaaa05", "172.17.0.5"),
                          ("aaaaaaaaaa0f", "172.17.0.5"), ("nope", "172.17.0.5")):
            for body in ({"message": "x"}, {"hook_event_name": "Stop"}):
                self.assertEqual(self.post(sid, body, peer), 404, (sid, peer))
        self.assertEqual((pushed, hooks), ([], []))

    def test_a_sessions_notice_is_bounded(self):
        pushed, _ = self.session_notify()
        B.NOTIFY_RATE = (2, 600)
        self.assertEqual([self.post("aaaaaaaaaa09", {}) for _ in range(3)], [200, 200, 429])
        self.assertEqual(self.post("aaaaaaaaaa09", {"hook_event_name": "Stop"}), 200)      # a hook is no push yet
        self.assertEqual(len(pushed), 2)
        self.assertEqual(self.post("aaaaaaaaaa09", b"{}", length=(1 << 20) + 1), 413)
        self.assertEqual([self.post("aaaaaaaaaa09", b"{}", length=x) for x in (-1, "x")], [400, 400])
        self.assertEqual([self.post("aaaaaaaaaa09", x) for x in (b"[]", b"{", b'"x"')], [400] * 3)

    def test_rate(self):
        B.NOTIFY_RATE = (3, 600)
        self.assertEqual([B.notify_rate_ok() for _ in range(4)], [True, True, True, False])


if __name__ == "__main__":
    unittest.main()
