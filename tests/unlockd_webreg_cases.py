"""Web registration of a host passkey (the deployment notes, 2026-12-15; 監査 の直し), aiza-unlockd's side,
with a software key: who may open the first-key window; the first key's token only with the window and no
passkey; an added key's token only in the answer of an assertion begun for that purpose -- an ordinary
unlock gives none and records nothing, so a stolen cookie cannot come after the owner's unlock and take
one; the save checks the window and the approving key again, and two first keys leave one. Run by
test_unlockd with the daemon's own Python (fido2)."""
import tempfile
import threading
import unittest
from pathlib import Path

import unlockd_cases as U
from unlockd_card_cases import Key

D = U.D
ME, MY_UID, OTHER_UID = U.ME, U.MY_UID, U.OTHER_UID


class WebRegistrationTest(unittest.TestCase):
    def setUp(self):
        self.clock = U.Clock()
        self.tmp = Path(tempfile.mkdtemp(prefix="aiza-test-webreg-"))
        names = ("time", "_audit", "_revoke_access", "_grant_access", "_peer_sudo_user", "_start_unit",
                 "FIRST_KEY_PATH", "FIRST_KEY_OWNER_UID", "CRED_DIR", "_root_policy_ok")
        self.saved = {k: getattr(D, k) for k in names}
        D.time = self.clock
        self.audit = []
        D._audit = lambda event, user, outcome, **f: self.audit.append((event, user, outcome, f.get("reason")))
        D._revoke_access = lambda user: True
        D._grant_access = lambda user: None
        D._peer_sudo_user = lambda pid: None
        D._start_unit = lambda user: None
        D._root_policy_ok = lambda c, policy=None: True
        D.FIRST_KEY_PATH = self.tmp / "first-key-windows.json"
        D.FIRST_KEY_OWNER_UID = MY_UID
        D.CRED_DIR = self.tmp / "passkeys"
        D.CRED_DIR.mkdir()
        for st in (D._reg_tokens, D._reg_states, D._assert_states, D._unlocks):
            st.clear()

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(D, k, v)

    def enrol(self, tier="host"):
        k = Key(tier=tier, now=self.clock.now)
        store = D._load_creds(ME)
        store["credentials"].append(k.record)
        D._save_creds(ME, store)
        return k

    def unlock(self, key, unlock_key, purpose=None):
        req = {"user": ME, "tier": "host", "unlock_key": unlock_key, **({"purpose": purpose} if purpose else {})}
        b = D.verb_begin_assertion(MY_UID, 1, req)
        self.assertTrue(b["ok"], b)
        return D.verb_finish_assertion(MY_UID, 1, {"user": ME, "credential": key.sign(b["options"]), "unlock_key": unlock_key})

    def finish_reg(self, token):
        D._reg_states[token] = object()
        return D.verb_finish_registration(MY_UID, 1, {"user": ME, "token": token, "credential": {}})

    def test_only_root_opens_the_first_key_window(self):
        with self.assertRaises(PermissionError):
            D.verb_open_first_key_window(MY_UID, 1, {"user": ME})
        with self.assertRaises(D.BadRequest):
            D.verb_open_first_key_window(0, 1, {"user": ME, "hours": 100})
        got = D.verb_open_first_key_window(0, 1, {"user": ME})
        self.assertEqual(got["until"], int(self.clock.now + 24 * 3600))
        self.assertEqual(oct(D.FIRST_KEY_PATH.stat().st_mode & 0o777), "0o600")
        self.assertTrue(D.verb_web_registration_status(MY_UID, 1, {"user": ME})["first_key"])

    def test_first_key_only_with_the_window_and_no_passkey(self):
        mint = lambda: D.verb_mint_web_registration_token(MY_UID, 1, {"user": ME, "mode": "first"})
        self.assertFalse(mint()["ok"])                                   # no window
        D.verb_open_first_key_window(0, 1, {"user": ME, "hours": 1})
        got = mint()
        self.assertTrue(got["ok"])
        self.assertEqual((got["tier"], D._reg_tokens[got["token"]]["via"]), ("host", "web-first"))
        self.clock.now += 3601
        self.assertFalse(mint()["ok"])                                   # past the deadline
        self.clock.now -= 3601
        self.enrol()
        self.assertFalse(mint()["ok"])                                   # already has one
        (D.CRED_DIR / f"{ME}.json").write_text("{broken")
        self.assertFalse(mint()["ok"])                                   # unreadable is not "none"
        with self.assertRaises(PermissionError):
            D.verb_mint_web_registration_token(OTHER_UID, 1, {"user": ME, "mode": "first"})
        with self.assertRaises(D.BadRequest):                            # no other way to ask for one
            D.verb_mint_web_registration_token(MY_UID, 1, {"user": ME, "mode": "reauth", "unlock_key": "k"})

    def test_an_added_key_token_only_in_its_own_assertions_answer(self):
        key = self.enrol()
        plain = self.unlock(key, "owner-browser")                        # the owner's ordinary unlock
        self.assertTrue(plain["ok"])
        self.assertNotIn("registration_token", plain)
        self.assertEqual(D._reg_tokens, {})                              # nothing kept for later
        # a stolen cookie (the same browser key) right after: no way to a token without a passkey of its own
        with self.assertRaises(D.BadRequest):
            D.verb_mint_web_registration_token(MY_UID, 1, {"user": ME, "mode": "reauth", "unlock_key": "owner-browser"})
        b = D.verb_begin_assertion(MY_UID, 1, {"user": ME, "tier": "host", "purpose": "web-registration", "unlock_key": "owner-browser"})
        self.assertFalse(D.verb_finish_assertion(MY_UID, 1, {"user": ME, "credential": Key(tier="host").sign(b["options"]),
                                                              "unlock_key": "owner-browser"})["ok"])   # not their key
        self.assertEqual(D._reg_tokens, {})
        with self.assertRaises(D.BadRequest):
            D.verb_begin_assertion(MY_UID, 1, {"user": ME, "tier": "host", "purpose": "other"})
        got = self.unlock(key, "owner-browser", purpose="web-registration")
        token = got["registration_token"]
        rec = D._reg_tokens[token]
        self.assertEqual((rec["tier"], rec["via"], rec["approved_by"], rec["unlock_key"]),
                         ("host", "web-reauth", key.record["id"], "owner-browser"))

    def test_the_save_checks_the_window_and_the_approving_key_again(self):
        key = self.enrol()
        token = self.unlock(key, "k1", purpose="web-registration")["registration_token"]
        D._unlocks.pop(ME)                                               # the window closed
        self.assertFalse(self.finish_reg(token)["ok"])
        token = self.unlock(key, "k1", purpose="web-registration")["registration_token"]
        self.unlock(key, "k1")                                           # a newer unlock with the same browser: new generation
        self.assertFalse(self.finish_reg(token)["ok"])
        token = self.unlock(key, "k1", purpose="web-registration")["registration_token"]
        D._save_creds(ME, {"user": ME, "credentials": [Key(tier="host").record]})   # the approving key revoked
        self.assertFalse(self.finish_reg(token)["ok"])
        self.assertIn(("finish-registration", ME, "denied", "window-or-approving-key-gone"), self.audit)

    def registration_server(self):
        keys = iter([Key(tier="host"), Key(tier="host")])

        class Fido:   # register_complete as the authenticator would answer, one new key per call
            def register_complete(self, state, credential):
                k = next(keys)
                from fido2.webauthn import AttestedCredentialData
                import base64

                class Ad:
                    flags = 0x45
                    counter = 0
                    credential_data = AttestedCredentialData(base64.b64decode(k.record["attested_credential_data"]))

                    def is_user_verified(self):
                        return True
                return Ad()
        return Fido()

    def test_added_key_uses_its_own_browser_despite_another_open_window(self):
        key = self.enrol()
        token = self.unlock(key, "browser-one", purpose="web-registration")["registration_token"]
        self.assertTrue(self.unlock(key, "browser-two")["ok"])
        self.addCleanup(setattr, D, "_fido_server", D._fido_server)
        D._fido_server = self.registration_server()
        self.assertTrue(self.finish_reg(token)["ok"])
        self.assertEqual(len(D._load_creds(ME)["credentials"]), 2)
        self.assertFalse(self.finish_reg(token)["ok"])

    def test_two_first_keys_leave_one(self):
        D.verb_open_first_key_window(0, 1, {"user": ME})
        t1 = D.verb_mint_web_registration_token(MY_UID, 1, {"user": ME, "mode": "first"})["token"]
        t2 = D.verb_mint_web_registration_token(MY_UID, 1, {"user": ME, "mode": "first"})["token"]
        saved_server = D._fido_server
        D._fido_server = self.registration_server()
        try:
            out = []
            ts = [threading.Thread(target=lambda t=t: out.append(self.finish_reg(t))) for t in (t1, t2)]
            for th in ts:
                th.start()
            for th in ts:
                th.join(10)
        finally:
            D._fido_server = saved_server
        self.assertEqual(sorted(o["ok"] for o in out), [False, True])
        self.assertEqual(len(D._load_creds(ME)["credentials"]), 1)
        self.assertFalse(D.verb_web_registration_status(MY_UID, 1, {"user": ME})["first_key"])


if __name__ == "__main__":
    unittest.main()
