"""aiza-unlockd's root cards (the deployment notes) and aiza-root-card, with a software key: only aiza-gateway's
uid or root may call the card verbs; the answer is a root-tier passkey enrolled a day ago, user-verified;
an unlock's challenge and a card's never pass for each other; a new begin replaces the old; the challenge
carries H(card|option|content) and a changed card is refused; one answer, taken back within the hold, and
aiza-root-card's status tells it only once the hold is over. Run by tests/test_unlockd.py with fido2.

    /opt/aiza/venv/bin/python3 -m unittest unlockd_card_cases -v    (in tests/)
"""
import base64
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fido2.cose import ES256
from fido2.utils import websafe_decode, websafe_encode
from fido2.webauthn import AttestedCredentialData

import unlockd_cases as U

D = U.D
ME, MY_UID, OTHER_UID = U.ME, U.MY_UID, U.OTHER_UID
GATEWAY = "nobody"   # stands for aiza-gateway's user; OTHER_UID is its uid
CARD_CLI = U.ROOT / "bin" / "aiza-root-card"


def load_cli():
    loader = importlib.machinery.SourceFileLoader("aiza_root_card_under_test", str(CARD_CLI))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


CLI = load_cli()


def sha(b):
    return bytes.fromhex(hashlib.sha256(b).hexdigest())   # (tests/test_ext_contract.py keeps the bare word out of core tests)


class Key:
    def __init__(self, tier="root", age=2 * 86400, now=0):
        self.priv = ec.generate_private_key(ec.SECP256R1())
        self.cid = os.urandom(16)
        acd = AttestedCredentialData.create(b"\0" * 16, self.cid, ES256.from_cryptography_key(self.priv.public_key()))
        self.count = 0
        made = D.time.strftime("%Y-%m-%dT%H:%M:%SZ", D.time.gmtime(now - age))
        self.record = {"id": websafe_encode(self.cid), "attested_credential_data": base64.b64encode(bytes(acd)).decode(),
                       "sign_count": 0, "created_at": made, "tier": tier, "backup_eligible": False, "transports": ["usb"]}

    def sign(self, options, uv=True):
        pk = options["publicKey"]
        ch = pk["challenge"]
        ch = ch if isinstance(ch, bytes) else websafe_decode(ch)
        cd = json.dumps({"type": "webauthn.get", "challenge": websafe_encode(ch), "origin": "https://example.org",
                         "crossOrigin": False}).encode()
        self.count += 1
        ad = sha(b"example.org") + bytes([0x01 | (0x04 if uv else 0)]) + struct.pack(">I", self.count)
        sig = self.priv.sign(ad + sha(cd), ec.ECDSA(hashes.SHA256()))
        return {"id": websafe_encode(self.cid), "rawId": websafe_encode(self.cid), "type": "public-key",
                "response": {"clientDataJSON": websafe_encode(cd), "authenticatorData": websafe_encode(ad),
                             "signature": websafe_encode(sig)}}


class CardTest(unittest.TestCase):
    def setUp(self):
        self.clock = U.Clock()
        self.tmp = Path(tempfile.mkdtemp(prefix="aiza-test-cards-"))
        self.saved = {k: getattr(D, k) for k in ("time", "_audit", "CARD_DIR", "GATEWAY_USER", "CARD_OWNER_UID",
                                                 "_root_policy_ok", "_grant_access", "_peer_sudo_user", "CRED_DIR")}
        D.time = self.clock
        self.audit = []
        D._audit = lambda event, user, outcome, **f: self.audit.append((event, outcome, f.get("reason")))
        D.CARD_DIR = self.tmp / "cards"
        D.CARD_DIR.mkdir(mode=0o700)
        D.CRED_DIR = self.tmp / "passkeys"
        D.CRED_DIR.mkdir(mode=0o700)
        D.GATEWAY_USER = GATEWAY
        D.CARD_OWNER_UID = os.getuid()
        D._root_policy_ok = lambda c, policy=None: True
        D._grant_access = lambda user: None
        D._peer_sudo_user = lambda pid: None
        CLI.CARD_DIR, CLI.OWNER_UID = str(D.CARD_DIR), os.getuid()
        for st in (D._card_states, D._card_begins, D._assert_states, D._unlocks):
            st.clear()
        self.key = self.enrol()

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(D, k, v)
        for st in (D._card_states, D._card_begins, D._assert_states, D._unlocks):
            st.clear()

    def enrol(self, **kw):
        k = Key(now=self.clock.now, **kw)
        store = D._load_creds(ME)
        store["credentials"].append(k.record)
        D._save_creds(ME, store)
        return k

    def cli(self, *argv):
        out = []
        with mock.patch("time.time", self.clock.time), mock.patch("builtins.print", lambda *a, **k: out.append(" ".join(map(str, a)))):
            CLI.main(list(argv))
        return out[-1] if out else None

    def card(self, options="許可,断る"):
        return self.cli("card", "--to", ME, "--text", "テストの確かめ", "--effect", "許可すると X を入れます", "--options", options)

    def begin(self, card, option, uid=None, browser="browser-a"):
        return D.verb_card_begin(OTHER_UID if uid is None else uid, 1, {"user": ME, "card": card, "option": option, "unlock_key": browser})

    def finish(self, card, cred, uid=None, browser="browser-a"):
        return D.verb_card_finish(OTHER_UID if uid is None else uid, 1, {"user": ME, "card": card, "credential": cred, "unlock_key": browser})

    def answer(self, card, option, key=None):
        b = self.begin(card, option)
        self.assertTrue(b["ok"], b)
        return self.finish(card, (key or self.key).sign(b["options"]))

    def test_only_the_gateway_or_root(self):
        c = self.card()
        for call in (lambda u: D.verb_card_list(u, 1, {"user": ME}), lambda u: self.begin(c, 0, u),
                     lambda u: self.finish(c, {}, u)):
            with self.assertRaises(PermissionError):
                call(MY_UID)        # the person's own uid: any process of theirs
        self.assertEqual(len(D.verb_card_list(0, 1, {"user": ME})["cards"]), 1)
        self.assertEqual(len(D.verb_card_list(OTHER_UID, 1, {"user": ME})["cards"]), 1)

    def test_answer_hold_and_status(self):
        c = self.card()
        r = self.answer(c, 1)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["answer"], "断る")
        self.assertEqual(self.cli("status", c), "")                 # still in the hold
        listed = D.verb_card_list(OTHER_UID, 1, {"user": ME})["cards"]
        self.assertEqual((listed[0]["state"], listed[0]["answer"]), ("answered", "断る"))
        self.assertEqual(self.begin(c, 0)["error"], "bad option")       # one answer only
        self.clock.now += D.CARD_HOLD + 1
        self.assertEqual(self.cli("status", c), "断る")
        self.assertEqual(D.verb_card_list(OTHER_UID, 1, {"user": ME})["cards"], [])

    def test_take_back_within_the_hold(self):
        c = self.card()
        self.assertTrue(self.answer(c, 0)["ok"])
        r = self.answer(c, "undo")
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["state"], "open")
        self.clock.now += D.CARD_HOLD + 1
        self.assertEqual(self.cli("status", c), "")
        self.assertTrue(self.answer(c, 0)["ok"])
        self.clock.now += D.CARD_HOLD + 1
        self.assertFalse(self.begin(c, "undo")["ok"])                   # too late to take back
        self.assertEqual(self.cli("status", c), "許可")

    def test_binding_is_in_the_challenge(self):
        c = self.card()
        b = self.begin(c, 1)
        ch = b["options"]["publicKey"]["challenge"]
        ch = ch if isinstance(ch, bytes) else websafe_decode(ch)
        rec = json.loads((D.CARD_DIR / f"{c}.json").read_text())
        self.assertEqual(ch[16:], sha(f"{c}|1|{rec['content']}".encode()))
        self.assertEqual(rec["content"], D.card_content_hash(rec))
        self.assertEqual(rec["content"], CLI.content_hash(rec))

    def test_a_new_begin_replaces_the_old(self):
        c = self.card()
        first = self.begin(c, 0)
        self.begin(c, 1)
        r = self.finish(c, self.key.sign(first["options"]))
        self.assertFalse(r["ok"])
        self.assertEqual(self.cli("status", c), "")

    def test_unlock_and_card_challenges_never_cross(self):
        c = self.card()
        cb = self.begin(c, 0)
        ub = D.verb_begin_assertion(MY_UID, 1, {"user": ME, "tier": "root"})
        self.assertTrue(ub["ok"], ub)
        self.assertFalse(D.verb_finish_assertion(MY_UID, 1, {"user": ME, "credential": self.key.sign(cb["options"])})["ok"])
        self.assertNotIn(ME, D._unlocks)
        self.assertFalse(self.finish(c, self.key.sign(ub["options"]))["ok"])
        self.assertEqual(json.loads((D.CARD_DIR / f"{c}.json").read_text())["state"], "open")

    def test_root_card_stays_with_its_browser_and_never_opens_a_window(self):
        card = self.card()
        options = self.begin(card, 0)["options"]
        self.assertFalse(self.finish(card, self.key.sign(options), browser="browser-b")["ok"])
        self.assertTrue(self.finish(card, self.key.sign(options))["ok"])
        self.assertFalse(D.verb_status(MY_UID, 1, {"user": ME, "unlock_key": "browser-a"})["unlocked"])


    def test_a_changed_card_is_refused(self):
        c = self.card()
        b = self.begin(c, 0)
        p = D.CARD_DIR / f"{c}.json"
        rec = json.loads(p.read_text())
        rec["options"] = ["断る", "許可"]
        p.write_text(json.dumps(rec, ensure_ascii=False))
        r = self.finish(c, self.key.sign(b["options"]))
        self.assertFalse(r["ok"])
        self.assertIn("card-changed-or-gone", [a[2] for a in self.audit])

    def test_keys_that_may_answer(self):
        c = self.card()
        young = Key(now=self.clock.now, age=3600)
        host = Key(now=self.clock.now, tier="host")
        D._save_creds(ME, {"user": ME, "credentials": [young.record, host.record]})
        self.assertFalse(self.begin(c, 0)["ok"])      # neither is a root-tier key a day old
        D._save_creds(ME, {"user": ME, "credentials": [young.record, host.record, self.key.record]})
        b = self.begin(c, 0)
        self.assertEqual([websafe_decode(x["id"]) if isinstance(x["id"], str) else x["id"]
                          for x in b["options"]["publicKey"]["allowCredentials"]], [self.key.cid])
        self.assertFalse(self.finish(c, young.sign(b["options"]))["ok"])

    def test_user_verification_is_needed(self):
        c = self.card()
        b = self.begin(c, 0)
        r = self.finish(c, self.key.sign(b["options"], uv=False))
        self.assertFalse(r["ok"])
        self.assertIn("uv-flag-not-set", [a[2] for a in self.audit])

    def test_begin_rate(self):
        c = self.card()
        for _ in range(D.CARD_BEGIN_RATE[0]):
            self.assertTrue(self.begin(c, 0)["ok"])
        self.assertIn("too many", self.begin(c, 0)["error"])
        self.clock.now += D.CARD_BEGIN_RATE[1] + 1
        self.assertTrue(self.begin(c, 0)["ok"])

    def test_someone_elses_or_ended_cards(self):
        c = self.card()
        with self.assertRaises(D.BadRequest):
            self.begin("../x", 0)
        self.assertFalse(D.verb_card_begin(OTHER_UID, 1, {"user": GATEWAY, "card": c, "option": 0, "unlock_key": "browser-a"})["ok"])
        self.cli("cancel", c)
        self.assertEqual(D.verb_card_list(OTHER_UID, 1, {"user": ME})["cards"], [])
        self.assertFalse(self.begin(c, 0)["ok"])
        c2 = self.card()
        self.clock.now += 8 * 86400                                   # the default 7 days
        self.assertFalse(self.begin(c2, 0)["ok"])

    def test_cli_rules_and_cleaning(self):
        for bad in (["--options", "a"], ["--options", "a,a"], ["--options", "a,b,c,d,e"],
                    ["--text", "x‮y"], ["--ttl", "40d"], ["--to", "root"]):
            argv = {"--to": ME, "--text": "t", "--options": "a,b"}
            argv.update(dict(zip(bad[::2], bad[1::2])))
            with self.assertRaises(SystemExit):
                self.cli("card", *[x for kv in argv.items() for x in kv])
        c = self.card()
        self.cli("cancel", c)
        self.clock.now += (CLI.KEEP_DAYS + 1) * 86400
        self.card()
        self.assertFalse((D.CARD_DIR / f"{c}.json").exists())
        with mock.patch("os.geteuid", lambda: 12345), self.assertRaises(SystemExit):
            CLI.main(["status", c])


class BrowserWindowTest(unittest.TestCase):
    def setUp(self):
        self.clock = U.Clock()
        tmp = tempfile.TemporaryDirectory(prefix="aiza-unlock-windows-")
        self.addCleanup(tmp.cleanup)
        self.grant = mock.Mock()
        self.revoke = mock.Mock(return_value=True)
        patches = {"CRED_DIR": Path(tmp.name), "time": self.clock,
                   "_start_unit": self.grant, "_revoke_access": self.revoke,
                   "_root_policy_ok": lambda c, policy=None: True,
                   "_unlocks": {}, "_assert_states": {}, "_card_states": {}}
        for name, value in patches.items():
            patch = mock.patch.object(D, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.host = Key(tier="host", now=self.clock.now)
        self.root = Key(tier="root", now=self.clock.now)
        D._save_creds(ME, {"user": ME, "credentials": [self.host.record, self.root.record]})

    def call(self, verb, browser=None, **fields):
        req = {"user": ME, **fields}
        if browser is not None:
            req["unlock_key"] = browser
        return D._VERBS[verb](MY_UID, 1, req)

    def open(self, browser, key, requested="host"):
        begin = self.call("begin-assertion", browser, tier=requested)
        self.assertTrue(begin["ok"], begin)
        result = self.call("finish-assertion", browser, credential=key.sign(begin["options"]))
        self.assertTrue(result["ok"], result)
        return result

    def test_a_verified_tier_and_lifetime_belong_to_the_browser_that_opened_them(self):
        self.open("a", self.host)
        self.clock.now += 10
        self.assertEqual(self.open("b", self.root)["tier"], "root")  # actual credential tier
        self.assertEqual(self.call("status", "a")["tier"], "host")
        self.assertEqual(self.call("status", "b")["tier"], "root")
        self.assertFalse(self.call("status", "other")["unlocked"])
        self.assertFalse(self.call("touch", "a", tier="root")["ok"])
        before = self.call("status", "b")["expires_at"]
        self.clock.now += 20
        a = self.call("touch", "a", tier="host")
        self.assertGreater(a["expires_at"], before)
        self.assertEqual(self.call("status", "b")["expires_at"], before)
        self.assertFalse(self.call("authz", "b", tier="host", generation=a["generation"])["ok"])
        self.assertTrue(self.call("authz", "a", tier="host", generation=a["generation"])["ok"])
        self.assertEqual(self.call("status")["tier"], "root")  # keyless CLI view
        self.grant.assert_called_once_with(ME)

    def test_requested_tier_selects_the_matching_browser_window(self):
        self.open("root-browser", self.root)
        self.clock.now += 10
        self.open("host-browser", self.host)

        for browser in (None, "root-browser"):
            self.assertTrue(self.call("status", browser, tier="root")["unlocked"])
            self.assertTrue(self.call("touch", browser, tier="root")["ok"])
        self.assertFalse(self.call("status", "host-browser", tier="root")["unlocked"])
        self.assertFalse(self.call("touch", "host-browser", tier="root")["ok"])

        root_generation = D._unlocks[ME]["root-browser"].generation
        host_generation = D._unlocks[ME]["host-browser"].generation
        self.assertFalse(self.call("authz", tier="root", generation=host_generation)["ok"])
        self.assertTrue(self.call("authz", tier="root", generation=root_generation)["ok"])

        self.call("lock")
        self.assertFalse(self.call("status", "root-browser", tier="root")["unlocked"])
        self.assertFalse(self.call("touch", "root-browser", tier="root")["ok"])

        self.open("host-browser", self.host)
        self.clock.now += 10
        self.open("root-browser", self.root)
        self.assertTrue(self.call("status", tier="root")["unlocked"])
        self.assertTrue(self.call("touch", tier="root")["ok"])
        self.assertFalse(self.call("status", "host-browser", tier="root")["unlocked"])

    def test_lock_and_reopen_same_key_invalidates_the_previous_generation(self):
        self.open("a", self.root)
        old = self.call("touch", "a", tier="root")
        self.call("lock")
        self.open("a", self.root)  # same key and clock tick
        new = self.call("touch", "a", tier="root")
        self.assertNotEqual(old["generation"], new["generation"])
        for browser in ("a", None):
            for verb in ("authz", "touch"):
                self.assertFalse(self.call(verb, browser, tier="root", generation=old["generation"])["ok"])
        self.assertFalse(self.call("status", "a", generation=old["generation"])["unlocked"])
        self.assertTrue(self.call("authz", tier="root", generation=new["generation"])["ok"])

    def test_expiry_retracts_root_even_with_another_browsers_host_window(self):
        at = self.clock.now
        self.open("a", self.root)
        self.clock.now += 10
        self.open("b", self.host)
        self.clock.now = at + D.UNLOCK_TTL
        D._sweep_windows()
        self.revoke.assert_called_once_with(ME)
        self.assertFalse(self.call("status", "a")["unlocked"])
        self.assertEqual(self.call("status", "b")["tier"], "host")

    def test_waiting_touch_reads_time_inside_the_lock_and_cannot_revive_expiry(self):
        self.open("a", self.root)
        entering = threading.Event()
        result = {}

        def touch():
            result.update(self.call("touch", "a", tier="root"))

        authenticate_peer = D._require_peer_is_user_or_root
        def peer(uid, user):
            authenticate_peer(uid, user)
            entering.set()

        with mock.patch.object(D, "_require_peer_is_user_or_root", peer):
            with D._lock:
                worker = threading.Thread(target=touch)
                worker.start()
                self.assertTrue(entering.wait(2))
                self.clock.now += D.UNLOCK_TTL
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertFalse(result["ok"])
        self.assertFalse(self.call("status", "a")["unlocked"])

    def test_pending_assertions_are_scoped_to_browser_and_cleared_on_lock(self):
        begin = self.call("begin-assertion", "a", tier="root")
        self.assertFalse(self.call("finish-assertion", "b", credential=self.root.sign(begin["options"]))["ok"])
        self.call("lock")
        self.assertFalse(self.call("finish-assertion", "a", credential=self.root.sign(begin["options"]))["ok"])
        self.grant.assert_not_called()


if __name__ == "__main__":
    unittest.main()
