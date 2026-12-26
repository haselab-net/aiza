"""The page's start (the deployment notes, 2026-12-06, the user):
- a reload on #<session> opens that session before the whole list (GET /sessions?id=), the list
  coming behind it; one not found that way (shared with one, gone) goes through the list as before;
- i18n-pick.js asks for the words of the language this browser shows (a demo seat's own choice).
How much lighter it is: tests/page_load_measure.py.

    cd tests && python3 -m unittest test_page_load
"""
import json
import subprocess
import unittest
from pathlib import Path

import test_page_failures as F
from test_page_flow import CHROME

S0 = F.S0
STATIC = Path(__file__).resolve().parent.parent / "static"


def api_order(out):
    return [(m, p) for m, p, _b in out["log"]]


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class SessionFirstTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = F.PageFailureTest.run_case({}, [("out.label = document.getElementById('chat-label').textContent;"
                                                    " out.rows = document.querySelectorAll('#sessions .session-row').length", 1500)])
        cls.shared = F.PageFailureTest.run_case({f"GET /sessions?id={S0}": [{"body": {"sessions": []}}]},
                                                [("out.label = document.getElementById('chat-label').textContent", 1500)])

    def test_the_session_before_the_list(self):
        out = self.out
        self.assertEqual(out["errors"], [])
        log = api_order(out)
        one = log.index(("GET", f"/sessions?id={S0}"))
        page = next(i for i, x in enumerate(log) if x[1].startswith(f"/sessions/{S0}/events/page"))
        whole = log.index(("GET", "/sessions"))
        self.assertLess(one, page)
        self.assertLess(page, whole)                      # its chat asked for before the whole list
        self.assertTrue(out["label"])
        self.assertGreater(out["rows"], 0)                # and the list came behind it

    def test_not_found_by_id_goes_through_the_list(self):
        out = self.shared
        self.assertEqual(out["errors"], [])
        log = api_order(out)
        whole = log.index(("GET", "/sessions"))
        page = next(i for i, x in enumerate(log) if x[1].startswith(f"/sessions/{S0}/events/page"))
        self.assertLess(whole, page)
        self.assertTrue(out["label"])



# From the end of the page's markup until the chat shows (or 3 s): was the list ever in sight?
HIDDEN = r"""
(function () {
  window.alert = () => {}; window.confirm = () => true; window.prompt = () => null;   // the stand-in hands toasts to alert
  try { Object.defineProperty(navigator.credentials, "get", { value: async () => ({ toJSON: () => ({ id: "fake" }) }) }); } catch (e) {}
  const out = { atStart: document.documentElement.classList.contains("opening-session"), listSeen: false };
  const list = document.getElementById("view-list");
  const seen = () => getComputedStyle(list).display !== "none" && getComputedStyle(list).visibility !== "hidden";
  const chat = () => document.querySelector("#messages .bubble.agent, #messages .bubble.user");
  const t0 = performance.now();
  (function look() {
    if (seen() && !chat()) out.listSeen = true;
    if (chat() || performance.now() - t0 > 3000) {
      out.chat = !!chat(); out.after = document.documentElement.classList.contains("opening-session"); out.listNow = seen();
      fetch("/agents/api/__measured", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(out) });
      return;
    }
    setTimeout(look, 16);
  })();
})();
"""


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class NoListOnReloadTest(unittest.TestCase):
    """2026-12-06, the user."""

    def test_the_list_is_not_seen_before_the_chat(self):
        import page_load_measure as M
        out = M.once(HIDDEN)
        self.assertTrue(out["atStart"])
        self.assertTrue(out["chat"])
        self.assertFalse(out["listSeen"])
        self.assertFalse(out["after"])

    def test_a_session_not_there_shows_the_list(self):
        import page_load_measure as M
        out = M.once(HIDDEN, hash_="0123456789ab")
        self.assertTrue(out["atStart"])
        self.assertFalse(out["chat"])
        self.assertFalse(out["after"])
        self.assertTrue(out["listNow"])

    def test_the_list_itself_is_never_hidden(self):
        import page_load_measure as M
        out = M.once(HIDDEN, hash_="machine=local")
        self.assertFalse(out["atStart"])
        self.assertTrue(out["listNow"])


PICK = """
const [path, stored, legacy] = process.argv.slice(1);
const store = JSON.parse(stored);
global.location = { pathname: path };
global.localStorage = { getItem: (k) => (k in store ? store[k] : null) };
let written = "";
global.document = { write: (s) => { written += s; } };
require(process.argv[4]);
console.log(written);
"""


class PickTest(unittest.TestCase):
    def pick(self, path, store):
        r = subprocess.run(["node", "-e", PICK, path, json.dumps(store), "", str(STATIC / "i18n-pick.js")],
                           capture_output=True, text=True, check=True)
        return r.stdout.strip()

    def test_the_language_this_browser_shows(self):
        seat = "/r/" + "a" * 24
        cases = [("/agents/", {}, '/agents/i18n.js?lang=ja"'),
                 ("/agents/", {"aiza-lang": "en"}, '/agents/i18n.js?lang=en"'),
                 ("/work", {"aiza-lang": "zh-CN"}, '/agents/i18n.js?lang=zh-CN"'),
                 ("/agents/", {"aiza-lang": "fr"}, '/agents/i18n.js?lang=ja"'),
                 ("/agents/", {"aigw-lang": "en"}, '/agents/i18n.js?lang=en"'),            # aigw-legacy
                 (seat + "/agents/", {f"seat:{'a' * 24}:aiza-lang": "en", "aiza-lang": "zh-CN"},
                  f'{seat}/agents/i18n.js?lang=en"')]                                     # a demo seat's own
        for path, store, want in cases:
            with self.subTest(path=path, store=store):
                got = self.pick(path, store)
                self.assertTrue(got.startswith('<script src="'), got)
                self.assertIn(want, got)
