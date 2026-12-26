"""他の人に Email の箱のブラウザの画面を開かせる (the deployment notes, 2026-12-11): the owner's backend's checks."""
import tempfile
import time
import unittest
from pathlib import Path

from test_shared_search import load_backend

B = load_backend()


class BoxViewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._o = (B.MAILBOX, B.BOX_VIEW_STATE, B.box_view_grants, B._bv_box, B.box_ip, B.push_payload)
        self._o2 = (B.box_view_person_ok, B._peer_call)
        self.pushes, self.peer = [], []
        B.box_view_person_ok = lambda u: u in ("guestu", "guest2")
        B._peer_call = lambda req, timeout=30: (self.peer.append(req), {"ok": True})[1]
        B.MAILBOX = {"container_name": "mail", "dir": self.tmp / "mailbox"}
        B.BOX_VIEW_STATE = self.tmp / "box-view.json"
        me = B.getpass.getuser()
        self.g = {"viewer": "guestu", "owner": me, "box": "mail", "expires_ts": time.time() + 3600, "id": "g1"}
        B.box_view_grants = lambda now=None: [dict(self.g)]
        self.ran = []
        tok = "0123456789abcdef0123456789abcdef"

        class R:
            stdout = f"shared  https://aiza.example.com/sandbox-box/mail/port9012/{tok}/  cdp 127.0.0.1:9222\n"
        B._bv_box = lambda script, timeout=90: (self.ran.append(script), R)[1]
        B.box_ip = lambda name: "10.89.0.9"
        B.push_payload = lambda p, **k: self.pushes.append(p.get("message"))
        B._box_view_port.clear()
        B._box_view_seen_at.clear()

    def tearDown(self):
        B.MAILBOX, B.BOX_VIEW_STATE, B.box_view_grants, B._bv_box, B.box_ip, B.push_payload = self._o
        B.box_view_person_ok, B._peer_call = self._o2
        B._box_view_port.clear()

    def test_the_url_is_read_hard(self):
        self.assertEqual(B._bv_read_url("x /sandbox-box/mail/port9011/" + "a" * 32 + "/ y"), (9011, "a" * 32))
        self.assertIsNone(B._bv_read_url("/sandbox-box/other/port9011/" + "a" * 32 + "/"))
        self.assertIsNone(B._bv_read_url("/sandbox-box/mail/port9100/" + "a" * 32 + "/"))
        self.assertIsNone(B._bv_read_url("/sandbox-box/mail/port9011/short/"))

    def test_start_ip_done(self):
        code, obj = B.box_view_from_gateway("guestu", {"action": "start", "box": "mail"})
        self.assertEqual((code, obj["port"]), (200, 9012))
        self.assertIn("accounts.google.com", self.ran[-1])
        code, obj = B.box_view_from_gateway("guestu", {"action": "ip", "box": "mail", "port": 9012})
        self.assertEqual(code, 200)
        self.assertEqual(obj["user"], "guest:guestu")
        self.assertEqual(B.box_view_from_gateway("guestu", {"action": "ip", "box": "mail", "port": 9013})[0], 403)
        st = B.box_view_status()["viewers"]
        self.assertEqual(len(st), 1)
        self.assertTrue(st[0]["looking"])
        self.assertEqual(B.box_view_from_gateway("guestu", {"action": "done", "box": "mail"})[0], 200)
        self.assertIn("stop --shared", self.ran[-1])
        # finished: the same grant opens no more
        self.assertEqual(B.box_view_from_gateway("guestu", {"action": "start", "box": "mail"})[0], 403)
        self.assertEqual(B.box_view_status()["viewers"], [])

    def test_seen_is_written_at_most_each_30s(self):
        B.box_view_from_gateway("guestu", {"action": "start", "box": "mail"})
        saves = []
        o = B._bv_save
        B._bv_save = lambda d: (saves.append(1), o(d))
        try:
            for _ in range(5):
                self.assertEqual(B.box_view_from_gateway("guestu", {"action": "ip", "box": "mail", "port": 9012})[0], 200)
        finally:
            B._bv_save = o
        self.assertEqual(len(saves), 1)

    def test_others_are_refused(self):
        self.assertEqual(B.box_view_from_gateway("someone", {"action": "start", "box": "mail"})[0], 403)
        self.assertEqual(B.box_view_from_gateway("guestu", {"action": "start", "box": "other"})[0], 404)
        self.assertEqual(B.box_view_from_gateway(B.getpass.getuser(), {"action": "start", "box": "mail"})[0], 400)
        self.g["expires_ts"] = time.time() - 1
        B.box_view_grants = lambda now=None: []
        self.assertEqual(B.box_view_from_gateway("guestu", {"action": "start", "box": "mail"})[0], 403)


class BoxViewAskTest(BoxViewTest):
    """全員に、持ち主の許可で (2026-12-11): ask, the owner's answer, one grant at a time, revoke."""

    # the root-file tests above are not this class's
    test_the_url_is_read_hard = test_start_ip_done = test_seen_is_written_at_most_each_30s = test_others_are_refused = None

    def setUp(self):
        super().setUp()
        B.box_view_grants = lambda now=None: []        # no root grant: only the owner's own

    def ask(self, who="guestu", reason="発注のため"):
        return B.box_view_from_gateway(who, {"action": "ask", "reason": reason})

    def test_ask_then_allow_then_open(self):
        self.assertEqual(self.ask(), (200, {"ok": True, "state": "waiting"}))
        self.assertEqual(len(self.pushes), 1)
        self.assertNotIn("発注", self.pushes[0])                  # the reason is not in the push
        self.assertEqual(self.ask(), (200, {"ok": True, "state": "waiting"}))
        self.assertEqual(len(self.pushes), 1)                     # waiting: no second card or push
        st = B.box_view_status()
        self.assertEqual([(a["viewer"], a["reason"]) for a in st["asks"]], [("guestu", "発注のため")])
        self.assertEqual(B.box_view_from_gateway("guestu", {"action": "start", "box": "mail"})[0], 403)
        B.box_view_allow("guestu", "1h", "asked")
        self.assertEqual(B.box_view_status()["asks"], [])
        self.assertEqual(B.box_view_from_gateway("guestu", {"action": "mine"})[1]["state"], "allowed")
        self.assertEqual(B.box_view_from_gateway("guestu", {"action": "start", "box": "mail"})[0], 200)

    def test_one_grant_at_a_time(self):
        B.box_view_allow("guestu", "today", "offered")
        B.box_view_from_gateway("guestu", {"action": "start", "box": "mail"})
        self.ran.clear()
        B.box_view_allow("guest2", "1h", "offered")
        self.assertTrue(any("stop --shared" in r for r in self.ran))         # guestu's open screen closed
        self.assertIsNone(B.box_view_grant("guestu"))
        self.assertIsNotNone(B.box_view_grant("guest2"))
        self.assertEqual(B.box_view_from_gateway("guestu", {"action": "ip", "box": "mail", "port": 9012})[0], 403)

    def test_revoke_closes_the_screen(self):
        B.box_view_allow("guestu", "1h", "offered")
        B.box_view_from_gateway("guestu", {"action": "start", "box": "mail"})
        self.ran.clear()
        B.box_view_revoke("guestu")
        self.assertTrue(any("stop --shared" in r for r in self.ran))
        self.assertEqual(B.box_view_from_gateway("guestu", {"action": "start", "box": "mail"})[0], 403)

    def test_three_asks_a_day_the_refused_counted(self):
        o = B.BOX_VIEW_ASKS_PER_HOUR
        B.BOX_VIEW_ASKS_PER_HOUR = 1000
        self.addCleanup(setattr, B, "BOX_VIEW_ASKS_PER_HOUR", o)
        for _ in range(B.BOX_VIEW_ASKS_PER_DAY):
            self.assertEqual(self.ask()[0], 200)
            B.box_view_deny("guestu")
        self.assertEqual(B.box_view_from_gateway("guestu", {"action": "mine"})[1]["state"], "denied")
        self.assertEqual(self.ask()[0], 429)

    def test_the_reason_is_cleaned(self):
        self.ask(reason="a\u202eb\x00c\nd\u200b" + "x" * 200)
        r = B.box_view_status()["asks"][0]["reason"]
        self.assertTrue(r.startswith("abc d"))
        self.assertEqual(len(r), B.BOX_VIEW_REASON_MAX)

    def test_who_may_not_be_asked_for(self):
        B.box_view_person_ok = self._o2[0]
        for u in ("root", B.getpass.getuser(), "demo3", "nosuchuser_zz"):
            self.assertFalse(B.box_view_person_ok(u), u)
            self.assertEqual(B.box_view_from_gateway(u, {"action": "ask", "reason": ""})[0], 400 if u == B.getpass.getuser() else 403)


class BoxViewGatewayTest(unittest.TestCase):
    """The gateway's side: the reason is cleaned before it leaves; root, a demo seat's or a role's user is no one."""

    @classmethod
    def setUpClass(cls):
        from test_gateway_login import load_gateway
        cls.G = load_gateway()

    def test_reason(self):
        r = self.G.box_view_clean_reason("x\u202ey\u2066z\x1b[31m\r\nw" + "あ" * 300)
        self.assertTrue(r.startswith("xyz[31m w"))
        self.assertEqual(len(r), 80)
        self.assertEqual(self.G.box_view_clean_reason(None), "")

    def test_people(self):
        G = self.G
        o = G._role_users
        G._role_users = lambda: {B.getpass.getuser(): {}}
        try:
            for u in ("root", "demo1", B.getpass.getuser(), "../x", "nosuchuser_zz"):
                self.assertFalse(G.box_view_person_ok(u), u)
        finally:
            G._role_users = o


if __name__ == "__main__":
    unittest.main()
