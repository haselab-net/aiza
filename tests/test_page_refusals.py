"""What the page does not offer or stops at, in headless Chrome against the stand-in backend: 🔑 a passkey from the
web (the deployment notes) refused at each step, the early permission of a form taken back, and ⎇ in a message's ⋯
only where a fork can be made.

    python3 -m unittest discover -s tests -v
"""
import unittest
from concurrent.futures import ThreadPoolExecutor

import test_page_share as S
from page_harness import sessions
from page_run import posted
from test_page_chat import FIRST, OUT, PERMISSION, UNLOCK_403, card
from test_page_flow import CHROME

S0, S1, S2, SH = S.S0, S.S1, S.S2, S.SH
TOKEN, BEGIN, FINISH = (f"POST /unlock/{x}" for x in ("web-registration-token", "begin-assertion", "finish-assertion"))
STATUS = "GET /unlock/web-registration"
FIRST_OPEN = {STATUS: [{"every": True, "body": {"first_key": True}}]}
BEGUN = {"body": {"ok": True, "options": {"challenge": "AAAA", "allowCredentials": []}}}
DONE = {"ok": True, "expires_at": 9999999999, "tier": "host"}
# Going to the registration page is written down and stopped there; what the page itself asks at load is not counted.
SETTINGS = ("navigation.addEventListener('navigate', (e) => { const u = new URL(e.destination.url);"
            " if (u.pathname.includes('/passkey/')) { out.went = u.pathname + u.search + u.hash; e.preventDefault(); } });"
            " window.__popManual = true", 1500)
READ = ("const b = (c) => document.querySelector('#passkey-web-card .passkey-web-' + c);"
        " out.first = !!b('first'); out.add = !!b('add')", 100)


def press(which, before=""):
    return [SETTINGS, READ,
            (f"{before}; document.querySelector('#passkey-web-card .passkey-web-{which}').click()", 1500),
            (f"out.again = !document.querySelector('#passkey-web-card .passkey-web-{which}').disabled;"
             " out.toasts = window.__alerts", 100)]


NO_KEY = "Object.defineProperty(navigator, 'credentials', { value: { get: async () => { throw new Error('やめました'); } } })"
PASSKEY = {
    # the answer to each step -> no token is asked further, none is used
    "first: not open": ({STATUS: [{"every": True, "body": {"first_key": False}}]}, [SETTINGS, READ]),
    "first: the state unknown": ({STATUS: [{"every": True, "status": 502, "body": {}}]}, [SETTINGS, READ]),
    "first: not said plainly": ({STATUS: [{"every": True, "body": {"first_key": "yes"}}]}, [SETTINGS, READ]),
    "first: an old login": ({**FIRST_OPEN, TOKEN: [{"status": 403, "body": {"error": "login_stale"}}]}, press("first")),
    "first: refused": ({**FIRST_OPEN, TOKEN: [{"body": {"ok": False, "error": "x", "token": "BAD"}}]}, press("first")),
    "first: no token": ({**FIRST_OPEN, TOKEN: [{"body": {"ok": True}}]}, press("first")),
    "first: given": ({**FIRST_OPEN, TOKEN: [{"body": {"ok": True, "token": "to/k"}}]}, press("first")),
    "add: not begun": ({BEGIN: [{"every": True, "body": {"ok": False, "error": "始められません"}}]}, press("add")),
    "add: the passkey refused": ({BEGIN: [{**BEGUN, "every": True}]}, press("add", NO_KEY)),
    "add: the check failed": ({BEGIN: [{**BEGUN, "every": True}],
                               FINISH: [{"every": True, "body": {"ok": False, "error": "違う鍵", "registration_token": "BAD"}}]}, press("add")),
    "add: only an unlock": ({BEGIN: [{**BEGUN, "every": True}], FINISH: [{"every": True, "body": DONE}]}, press("add")),
    "add: given": ({BEGIN: [{**BEGUN, "every": True}],
                    FINISH: [{"every": True, "body": {**DONE, "registration_token": "to/k"}}]}, press("add")),
}

PLAN = {"tool": "aiza-out form-plan", "id": "o1", "kind": "form-plan", "hash": "h" * 64, "answer": "allow", "mode": 2,
        "action": {"kind": "form-plan", "url": "https://forms.example.ac.jp/a", "purpose": "申請"}}
ANSWER = f"POST /sessions/{S0}/out/o1"
REVOKE = "早めの許可を取り消す"
OPEN_PLAN = [(f"location.hash = '#{S0}'", 2000),
             ("[...document.querySelectorAll('.ask .ask-opt')].find((b) => b.textContent === '📄 全文を見る').click()", 800),
             ("out.buttons = [...document.querySelectorAll('.out-page button')].map((b) => b.textContent)", 100)]


def plan(over, answers=None, steps=()):
    return ({FIRST: [card(**PERMISSION)], OUT: [{"body": {**PLAN, **over}}], **({ANSWER: answers} if answers else {})},
            OPEN_PLAN + list(steps))


TAP = ("[...document.querySelectorAll('.out-page button')].find((b) => b.textContent === '" + REVOKE + "').click()", 1500)
LEFT = ("out.open = !!document.querySelector('.out-page'); out.toasts = window.__alerts", 100)
PLANS = {
    "revoked": plan({}, [{"body": {"ok": True}}], [TAP, LEFT]),
    "revoke refused": plan({}, [{"status": 409, "body": {"error": "もう使われています"}}], [TAP, LEFT]),
    "revoke behind the lock": plan({}, [UNLOCK_403, {"body": {"ok": True}}], [TAP, LEFT]),
    "revoke at mode 3": plan({"mode": 3}),
    **{f"nothing to revoke: {k}": plan(v) for k, v in {
        "used": {"used": True}, "revoked": {"revoked": "12:00"}, "expired": {"expired": True}, "mode 1": {"mode": 1},
        "denied": {"answer": "deny"}, "waiting": {"answer": None}, "another kind": {"kind": "slack"}}.items()},
}

CID = "9548bfee-988a-44c8-813e-99bf3a36b0d0"
BASE = [dict(s, claude_session_id=None) for s in sessions({"rev": 0})]
HIST = {"events": [{"seq": 1, "ts": 1, "type": "user_message", "text": "needle"}], "has_more": False}
THEIRS = dict(BASE[0], id=SH, owner="v", label="shared", claude_session_id=CID, preset="claude")
FORK = "ここからチャットを分岐"
# a session's fields -> whether its message's ⋯ has ⎇
FORKS = {
    "one's own Claude": ({"claude_session_id": CID, "preset": "claude"}, True),
    "a host shell with Claude": ({"claude_session_id": CID, "preset": "host-shell", "launch": "claude"}, True),
    "a shell": ({"claude_session_id": CID, "preset": "shell"}, False),
    "a host shell": ({"claude_session_id": CID, "preset": "host-shell"}, False),
    "an extension's group": ({"claude_session_id": CID, "preset": "claude", "group": "feed"}, False),
    "only watched": ({"claude_session_id": CID, "preset": "claude", "read_only": True}, False),
    "no conversation yet": ({"preset": "claude"}, False),
}
SHARED = {"shared, its owner's yes": (dict(THEIRS, fork_ok=True), True), "shared, not said": (dict(THEIRS, fork_ok=False), False)}
MENU = [("const m = document.querySelector('#messages .bubble.user .bubble-more'); out.bubble = !!document.querySelector('#messages .bubble.user');"
         " if (m) m.click()", 400),
        ("out.items = [...document.querySelectorAll('.bubble-menu:not([hidden]) button')].map((b) => b.textContent)", 100)]


def fork_case(meta):
    s0 = dict(BASE[0], **meta)
    return {"gets": {"/sessions": {"sessions": [s0]}, f"/sessions/{S0}/events/page": HIST}}, [(f"location.hash = '#{S0}'", 2500)] + MENU


def shared_case(meta):
    p = f"/shared/v/sessions/{SH}"
    return ({"gets": {"/shared-with-me": {"sessions": [meta]}, f"{p}/events/page": HIST}},
            [(f"window.aizaExt.app.openSessionById('{SH}')", 2500)] + MENU)


CASES = {**{k: ({"faults": f}, st) for k, (f, st) in {**PASSKEY, **PLANS}.items()},
         **{"⎇ " + k: fork_case(m) for k, (m, _) in FORKS.items()}, **{"⎇ " + k: shared_case(m) for k, (m, _) in SHARED.items()}}


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageRefusalsTest(unittest.TestCase):
    static = None

    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(max_workers=4) as pool:
            cls.results = dict(zip(CASES, pool.map(lambda v: S.run_case(*v, static=cls.static), CASES.values())))

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out, name)
        self.assertEqual(out["errors"], [], name)
        return out

    def test_the_first_passkey_only_while_it_is_open(self):
        for name in ("not open", "the state unknown", "not said plainly"):
            out = self.got("first: " + name)
            self.assertEqual((out["first"], out["add"]), (False, True), name)
        self.assertTrue(self.got("first: given")["first"])

    def test_a_refused_first_passkey_goes_nowhere(self):
        for name, said in (("an old login", "Google でログインし直して"), ("refused", "最初のパスキーは登録できませんでした"),
                           ("no token", "最初のパスキーは登録できませんでした")):
            out = self.got("first: " + name)
            self.assertNotIn("went", out, name)
            self.assertEqual(posted(out, TOKEN), [{"mode": "first"}], name)
            self.assertTrue(any(said in t for t in out["toasts"]), (name, out["toasts"]))
            self.assertTrue(out["again"], name)

    def test_a_refused_added_passkey_goes_nowhere(self):
        for name, said in (("not begun", "始められません"), ("the passkey refused", "やめました"), ("the check failed", "違う鍵"),
                           ("only an unlock", "今はここから登録できません")):
            out = self.got("add: " + name)
            self.assertNotIn("went", out, name)
            self.assertEqual(posted(out, TOKEN), [], name)
            self.assertIn({"tier": "host", "purpose": "web-registration"}, posted(out, BEGIN), name)
            self.assertTrue(any(said in t for t in out["toasts"]), (name, out["toasts"]))
            self.assertTrue(out["again"], name)
        for name in ("not begun", "the passkey refused"):                  # nothing to check: not asked (the page's own unlock at load may be)
            asked = [(p, b) for m, p, b in self.got("add: " + name)["log"] if m == "POST"]
            begun = asked.index(("/unlock/begin-assertion", {"tier": "host", "purpose": "web-registration"}))
            self.assertNotIn("/unlock/finish-assertion", [p for p, _ in asked[begun:]], name)

    def test_a_given_token_is_in_the_fragment_only(self):
        for name in ("first: given", "add: given"):
            self.assertEqual(self.got(name)["went"], "/agents/passkey/register?user=u#token=to%2Fk", name)

    def test_an_early_permission_is_taken_back(self):
        for name, sent in (("revoked", 1), ("revoke behind the lock", 2)):
            out = self.got(name)
            self.assertEqual(out["buttons"], [REVOKE, "閉じる"])
            self.assertEqual((posted(out, ANSWER), out["open"]), ([{"revoke": True}] * sent, False), name)
        out = self.got("revoke refused")
        self.assertTrue(out["open"])                                       # still there, and says why
        self.assertTrue(any("もう使われています" in t for t in out["toasts"]), out["toasts"])

    def test_the_take_back_only_where_there_is_one(self):
        self.assertIn(REVOKE, self.got("revoke at mode 3")["buttons"])
        for name in (n for n in PLANS if n.startswith("nothing to revoke")):
            out = self.got(name)
            self.assertNotIn(REVOKE, out["buttons"], name)
            if "another kind" not in name:                                 # answered on the card, not here
                self.assertEqual(out["buttons"], ["閉じる"], name)

    def test_the_fork_only_where_one_can_be_made(self):
        for name, (_, offered) in {**FORKS, **SHARED}.items():
            out = self.got("⎇ " + name)
            self.assertTrue(out["bubble"], name)
            self.assertEqual(FORK in out["items"], offered, (name, out["items"]))


if __name__ == "__main__":
    unittest.main()
