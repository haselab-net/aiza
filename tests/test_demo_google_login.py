"""Making a room from the public demo's top page asks for a Google login (the
user, 2026-11-28). Why this test: the
login is what ties a room to a person, so it pins the parts that make it
hold -- state bound to the browser by a cookie, nonce and PKCE (S256) sent and
checked, one fixed redirect URI, the ID token's iss/aud/exp/nonce and
email_verified checked, the per-account limits -- and that the account goes
only to the door's record (never rooms.json, never the room), and that the
owner's link is not put in a response header (the TLS proxy logs those).
Google itself is stubbed (google_account).

    python3 -m unittest discover -s tests -v
"""
import asyncio
import json
import os
import tempfile
import time
import unittest
import urllib.parse
from pathlib import Path

from test_demo_relay_closed import HOST_DIR, _Writer, load

CID = "cid.apps.example"


class GoogleLoginTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        for d in ("cred", "log"):
            (t / d).mkdir()
        (t / "cred" / "relay.secret").write_text("s" * 64)
        (t / "cred" / "google-oauth.json").write_text(json.dumps({"web": {"client_id": CID, "client_secret": "not-a-secret"}}))
        env = {"DOOR_STATE": str(t / "state"), "DOOR_CLOSED": str(t / "closed.json"), "DOOR_HOST": "demo.example",
               "CREDENTIALS_DIRECTORY": str(t / "cred"), "LOGS_DIRECTORY": str(t / "log")}
        self.saved_env = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        self.t = t
        self.door = load("aiza_demo_door_google", HOST_DIR / "aiza-demo-door")
        self.door.vmctl = lambda *a, **kw: type("P", (), {"returncode": 0, "stderr": "", "stdout": ""})()
        self.claims = {}
        self.codes = []

        def account(code, verifier):
            self.codes.append((code, verifier))
            return dict(self.claims)
        self.door.google_account = account

    def tearDown(self):
        for k, v in self.saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def call(self, method, target, headers=()):
        req = f"{method} {target} HTTP/1.1\r\nHost: x\r\n" + "".join(f"{h}\r\n" for h in headers) + "\r\n"

        async def go():
            r = asyncio.StreamReader()
            r.feed_data(req.encode())
            r.feed_eof()
            w = _Writer()
            await self.door.handle(r, w)
            return w.out
        out = asyncio.run(go())
        head, _, body = out.partition(b"\r\n\r\n")
        lines = head.decode().split("\r\n")
        return int(lines[0].split()[1]), lines[1:], body.decode()

    def start(self):
        code, hdr, _ = self.call("GET", "/_auth/google/start")
        self.assertEqual(code, 302)
        loc = next(h for h in hdr if h.startswith("Location: "))[10:]
        cookie = next(h for h in hdr if h.startswith("Set-Cookie: aiza_demo_login="))
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(loc).query))
        return loc, cookie.split(";")[0][len("Set-Cookie: "):], q

    def good_claims(self, q, sub="1001", email="someone@example.com"):
        self.claims = {"iss": "https://accounts.google.com", "aud": CID, "exp": time.time() + 600,
                       "nonce": q["nonce"], "email_verified": True, "email": email, "sub": sub}

    def back(self, q, cookie, addr="198.51.100.7"):
        return self.call("GET", f"/_auth/google?state={q['state']}&code=CODE",
                         [f"Cookie: {cookie}", f"X-Forwarded-For: {addr}"])

    def test_the_start_asks_google_with_state_nonce_pkce_and_the_one_redirect(self):
        loc, cookie, q = self.start()
        self.assertTrue(loc.startswith("https://accounts.google.com/o/oauth2/v2/auth?"))
        self.assertEqual((q["client_id"], q["redirect_uri"], q["scope"], q["response_type"], q["code_challenge_method"]),
                         (CID, "https://demo.example/_auth/google", "openid email", "code", "S256"))
        self.assertTrue(q["state"] and q["nonce"] and q["code_challenge"])
        self.assertEqual(cookie, "aiza_demo_login=" + q["state"])

    def test_a_good_login_makes_a_room_and_only_the_record_knows_the_account(self):
        _, cookie, q = self.start()
        self.good_claims(q)
        code, hdr, body = self.back(q, cookie)
        self.assertEqual(code, 200)
        self.assertIn("/_door/join#", body)
        self.assertFalse(any(h.startswith("Location:") for h in hdr))          # the owner's token not in a header
        verifier = self.codes[0][1]
        self.assertEqual(self.door._b64url(bytes.fromhex(__import__("hashlib").sha256(verifier.encode()).hexdigest())), q["code_challenge"])
        rec = [json.loads(l) for f in (self.t / "log").iterdir() for l in f.read_text().splitlines()]
        self.assertEqual((rec[0]["google_sub"], rec[0]["google_email"]), ("1001", "someone@example.com"))
        state = (self.t / "state" / "rooms.json").read_text()
        self.assertNotIn("someone@example.com", state)
        self.assertNotIn('"1001"', state)
        # nothing kept per login (anyone could fill a store: the leak review); a state
        # is good only with its MAC and within 10 minutes
        body, _, mac = q["state"].rpartition(".")
        forged = body[:-1] + ("1" if body[-1] != "1" else "2") + "." + mac
        self.assertEqual(self.call("GET", f"/_auth/google?state={forged}&code=C", [f"Cookie: aiza_demo_login={forged}"])[0], 400)
        old = self.door.new_state(time.time() - 601)
        self.assertEqual(self.call("GET", f"/_auth/google?state={old}&code=C", [f"Cookie: aiza_demo_login={old}"])[0], 400)
        for _ in range(2000):
            self.door.new_state(time.time())
        self.assertEqual(self.call("GET", "/_auth/google/start")[0], 302)

    def test_the_browser_and_the_token_must_match(self):
        _, cookie, q = self.start()
        self.good_claims(q)
        self.assertEqual(self.back(q, "aiza_demo_login=someone-else")[0], 400)   # another browser
        for bad in ({"nonce": "other"}, {"aud": "another-client"}, {"iss": "https://evil.example"},
                    {"exp": time.time() - 1}, {"email_verified": False}):
            _, cookie, q = self.start()
            self.good_claims(q)
            self.claims.update(bad)
            self.assertEqual(self.back(q, cookie)[0], 403, bad)
        self.assertEqual(json.loads((self.t / "state" / "rooms.json").read_text() if (self.t / "state" / "rooms.json").exists() else '{"rooms":{}}')["rooms"], {})

    def test_an_account_with_an_open_room_is_led_back_to_it(self):
        # The user
        _, cookie, q = self.start()
        self.good_claims(q, sub="2002")
        code, _, body1 = self.back(q, cookie, "198.51.100.1")
        self.assertEqual(code, 200)
        rooms = json.loads((self.t / "state" / "rooms.json").read_text())["rooms"]
        (rid, r), = rooms.items()
        (old_seat, old), = r["seats"].items()
        _, cookie, q = self.start()
        self.good_claims(q, sub="2002")
        code, _, body2 = self.back(q, cookie, "198.51.100.2")                    # another browser, same account
        self.assertEqual(code, 200)
        rooms = json.loads((self.t / "state" / "rooms.json").read_text())["rooms"]
        self.assertEqual(list(rooms), [rid])                                      # no second room
        (new_seat, new), = rooms[rid]["seats"].items()
        self.assertNotEqual(new_seat, old_seat)                                   # the old browser is out
        self.assertEqual((new["user"], new["role"]), (old["user"], "owner"))      # the same person in the room
        self.assertIn(f"/r/{new_seat}/_door/join#", body2)
        events = [json.loads(l)["event"] for f in (self.t / "log").iterdir() for l in f.read_text().splitlines()]
        self.assertEqual(events, ["create", "reconnect"])

    def test_a_room_is_never_handed_over_by_the_address_alone(self):
        # the review (2026-11-28): others share an address (NAT, a venue's Wi-Fi, an IPv6 /64)
        rid, _ = self.door.create_room(0, 0, "", "198.51.100.7")                  # made without an account
        with self.door.locked() as st:
            owner = [k for k, v in st["rooms"][rid]["seats"].items() if v["role"] == "owner"]
        self.assertIsNone(self.door.reconnect_owner({"sub": "4004", "email": "x@example.com"}, "198.51.100.7"))
        with self.door.locked() as st:
            r = st["rooms"][rid]
            self.assertNotIn("acct", r)
            self.assertEqual([k for k, v in r["seats"].items() if v["role"] == "owner"], owner)   # still the maker's
        _, cookie, q = self.start()
        self.good_claims(q, sub="4004")
        code, _, body = self.back(q, cookie, "198.51.100.7")                     # someone else there: a room of their own
        self.assertEqual(code, 200)
        self.assertIn("部屋ができました", body)

    def test_people_at_one_place_each_make_their_own(self):
        # a lab shares one address: when logged in, PUBLIC_PER_ADDR_ROOMS_LOGIN from it, each account its own 3
        for i in range(self.door.PUBLIC_PER_ADDR_ROOMS + 1):
            _, cookie, q = self.start()
            self.good_claims(q, sub=f"50{i:02d}")
            code, _, body = self.back(q, cookie, "198.51.100.77")
            self.assertEqual(code, 200, body)
            with self.door.locked() as st:
                rid = next(iter(st["rooms"]))
            self.door.close_room(rid, "test")

    def test_limits_per_account_too(self):
        _, cookie, q = self.start()
        self.good_claims(q, sub="3003")
        self.assertEqual(self.back(q, cookie, "198.51.100.1")[0], 200)
        with self.door.locked() as st:                                            # its room closed
            rid = next(iter(st["rooms"]))
        self.door.close_room(rid, "test")
        for i in range(2):
            _, cookie, q = self.start()
            self.good_claims(q, sub="3003")
            self.assertEqual(self.back(q, cookie, f"198.51.100.{10 + i}")[0], 200)
            with self.door.locked() as st:
                rid = next(iter(st["rooms"]))
            self.door.close_room(rid, "test")
        _, cookie, q = self.start()
        self.good_claims(q, sub="3003")
        code, _, body = self.back(q, cookie, "198.51.100.20")                   # a 4th in 6 hours, other addresses
        self.assertEqual(code, 429)
        self.assertIn("同じアカウント", body)

    def test_no_room_without_a_login_once_google_is_set_up(self):
        code, _, body = self.call("POST", "/_new", ["X-Door: 1", "Content-Length: 0"])
        self.assertEqual(code, 403)
        code, _, body = self.call("GET", "/")
        self.assertIn("/_auth/google/start", body)
        self.assertIn("180 日", body)

    def test_the_privacy_page_and_the_logo(self):
        code, _, body = self.call("GET", "/privacy")
        self.assertEqual(code, 200)
        for words in ("AI ハーネス", "研究室の外には渡しません", "アンケート", "180 日", "メールの箱"):
            self.assertIn(words, body)
        code, _, body = self.call("GET", "/")
        self.assertIn("<svg", body)
        self.assertIn('href="/privacy"', body)

    def test_the_join_page_says_what_is_written_down(self):
        rid, link = self.door.create_room(1, 1, "admin")
        path = urllib.parse.urlsplit(link).path
        code, _, body = self.call("GET", path)
        self.assertEqual(code, 200)
        self.assertIn("接続元の IP アドレス", body)
        self.assertIn("180 日", body)
        self.assertIn('href="/privacy"', body)


if __name__ == "__main__":
    unittest.main()
