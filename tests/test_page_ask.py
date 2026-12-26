"""💬 聞く (aiza-quick-ask-1207), in headless Chrome against the stand-in backend: the bar's
button opens a field at once (ask.js, read when first pressed) with the recent unnamed ones;
Enter sends a new conversation and opens it in the chat; its 「名前を付けて一覧へ」 names it;
the unnamed ones are not in the list; the list keeps one warm.

    python3 -m unittest discover -s tests -v
"""
import unittest

import test_page_failures as F   # (not its class itself: unittest would run it here again)
import test_page_folders as P
from page_harness import T0, sessions
from page_run import STEPS, posted, run_page, steps_js
from test_page_flow import CHROME

ASK = "aaaaaaaaaa0e"
OLD = "aaaaaaaaaa0f"
LIST = sessions({"rev": 0}) + [
    {"id": ASK, "label": "こんにちは", "alive": True, "stopped": False, "created_ts": T0 - 5, "preset": "ask",
     "tmux_location": "container"},
    {"id": OLD, "label": "前の問い", "alive": True, "stopped": False, "created_ts": T0 - 86400, "preset": "ask",
     "tmux_location": "container"}]
SETTINGS = {"folders": {"folders": [{"id": "ordinary", "name": "通常"}]}, "faults": {
    "GET /sessions": [{"every": True, "body": {"sessions": LIST}}],
    "GET /ask": [{"every": True, "body": {"items": [{"id": OLD, "label": "前の問い", "created_ts": T0 - 86400}]}}],
    "POST /ask": [{"status": 201, "body": dict(LIST[-2], id=ASK)}],
    f"POST /ask/{ASK}/name": [{"body": dict(LIST[-2], preset="claude-tui", label="メモ")}],
    f"POST /ask/{OLD}/name": [{"body": dict(LIST[0], label="付けた名前の相手")}],   # under another id
}}

LEAD = "aaaaaaaaaa02"
TREE = dict(SETTINGS, faults=dict(SETTINGS["faults"], **{"GET /tree": [{"every": True, "body": {
    "user": "u", "tr_pending": 0, "lang": "ja", "lab_users": [], "teams": [],
    "nodes": [{"id": "n1", "title": "仕事", "owner": "u", "state": "open", "created_ts": T0, "links": {"session": LEAD}}]}}]}))

CASES = {
    "open, send, name": (SETTINGS, [
        ("", 800),
        (f"out.inList = !!document.querySelector('#sessions [data-session-id={ASK}]');"
         " const b = document.getElementById('ask-btn'); out.label = b.textContent; out.title = b.title; b.click()", 1000),
        ("const p = document.getElementById('ask-panel'); out.open = !p.hidden;"
         " out.focused = document.activeElement === p.querySelector('.ask-input');"
         " const bottom = (sel) => document.querySelector(sel).getBoundingClientRect().bottom;"
         " const top = (sel) => document.querySelector(sel).getBoundingClientRect().top;"
         " const menu = '#top-place-row > .row-more';"
         " const b = document.querySelector('#ask-btn').getBoundingClientRect();"
         " const m = document.querySelector(menu).getBoundingClientRect();"
         " out.menuIcon = document.querySelector(menu).textContent;"
         " out.sameRow = b.right < m.left && Math.abs((b.top + b.bottom) / 2 - (m.top + m.bottom) / 2) < 2;"
         " out.panelBelow = top('#ask-panel') >= bottom('#list-bottom-actions');"
         " const order = ['#sessions > [data-folder-id=ordinary]', '#shared-toggle-btn', '#archive-toggle-btn',"
         " '#sessions > [data-session-id=aaaaaaaaaa02]', '#sessions > .wtree', '#list-bottom-actions'];"
         " out.folderOrder = order.slice(1).every((sel, i) => top(order[i]) < top(sel));"
         " out.looseTree = !!document.querySelector('#sessions > .wtree .tnode');"
         " out.looseChat = !!document.querySelector('#sessions > [data-session-id=aaaaaaaaaa02]');"
         " out.looseHeading = document.querySelector('#sessions').textContent.includes('フォルダに入れていない木');"
         " out.send = p.querySelector('.ask-send').textContent;"
         " out.head = p.querySelector('.ask-recent-head').textContent;"
         " out.recent = [...p.querySelectorAll('.ask-row')].map((b) => b.textContent);"
         " p.querySelector('.ask-input').value = 'こんにちは';"
         " p.querySelector('.ask-input').dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}))", 1500),
        ("out.hash = location.hash; out.panelClosed = document.getElementById('ask-panel').hidden;"
         " out.nameShown = !document.getElementById('ask-name-btn').hidden;"
         " window.prompt = (l, v) => 'メモ'; document.getElementById('ask-name-btn').click()", 1500),
        ("out.hash2 = location.hash", 100),
    ]),
    "a recent one, and an ordinary session has no 名前を付けて": (SETTINGS, [
        ("", 800),
        ("document.getElementById('ask-btn').click()", 1000),
        ("document.querySelector('#ask-panel .ask-row').click()", 1500),
        ("out.hash = location.hash; out.nameShown = !document.getElementById('ask-name-btn').hidden;"
         " history.back()", 1000),
        ("row('aaaaaaaaaa00').click()", 1500),
        ("out.hash2 = location.hash; out.nameShown2 = !document.getElementById('ask-name-btn').hidden", 100),
    ]),
    # 接続 on an unnamed one: named into the list first, then the つながり goes on
    "接続 names it first": (SETTINGS, [
        ("", 800),
        ("document.getElementById('ask-btn').click()", 1000),
        ("document.querySelector('#ask-panel .ask-row').click()", 1500),
        ("document.getElementById('share-btn').click()", 800),
        ("window.__titles = []; window.prompt = (l) => { window.__titles.push(l); return 'メモ'; };"
         " document.getElementById('ties-add-btn').click()", 1500),
        ("out.titles = window.__titles.join('|'); out.next = (document.querySelector('.pick-band') || {}).textContent || ''", 100),
    ]),
    # 木の協力 with an unnamed one: the same, named first; not named, nothing registered
    "木の協力 names it first": (TREE, [
        ("", 800),
        (f"window.prompt = () => null; ui.trees.reload().then(() => ui.trees.helpLead('n1', ui.names.raw('{OLD}')))", 1500),
        (f"window.prompt = () => 'メモ'; ui.trees.helpLead('n1', ui.names.raw('{OLD}'))", 2000),
    ]),
    # the field opens with what it had; the suggested name comes into it, and is taken as it is
    "a name suggested": (dict(SETTINGS, faults=dict(SETTINGS["faults"], **{
            f"POST /ask/{OLD}/title": [{"body": {"title": "前の問いについて"}}]})), [
        ("", 800),
        ("document.getElementById('ask-btn').click()", 1000),
        ("document.querySelector('#ask-panel .ask-row').click()", 1500),
        ("window.__popManual = true; document.getElementById('ask-name-btn').click()", 1500),
        ("out.value = document.querySelector('.aiza-pop input[name=v]').value;"
         " document.querySelector('.aiza-pop .pop-actions button:last-child').click()", 1500),
    ]),
    # an unnamed 担当 named under another id than the item still has: nothing let go of, nothing registered
    "担当 changed by naming": (dict(SETTINGS, faults=dict(SETTINGS["faults"], **{
            "GET /tree": [{"every": True, "body": {"user": "u", "tr_pending": 0, "lang": "ja", "lab_users": [], "teams": [], "nodes": [
                {"id": "n1", "title": "仕事", "owner": "u", "state": "open", "created_ts": T0, "links": {"session": OLD}},
                {"id": "n2", "title": "持っている枝", "owner": "u", "state": "open", "created_ts": T0, "links": {"session": LEAD}}]}}],
            })), [
        ("", 800),
        (f"window.prompt = () => 'メモ'; window.confirm = () => true;"
         f" ui.trees.reload().then(() => ui.trees.helpLead('n1', ui.names.raw('{LEAD}')))", 2500),
    ]),
}


def probe(steps):
    return F.PROBE.replace(STEPS, P.HELPERS + "  const steps = " + steps_js(steps) + ";")


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageAskTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = {k: run_page(probe(st), s, 9000) for k, (s, st) in CASES.items()}

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out)
        self.assertEqual(out["errors"], [])
        return out

    def test_open_send_and_name(self):
        out = self.got("open, send, name")
        self.assertFalse(out["inList"])                                  # unnamed: not in the list
        self.assertTrue(out["open"] and out["focused"])                  # the field at once
        self.assertEqual((out["label"], out["send"]), ("AIに聞く", "AIに聞く"))
        self.assertEqual(out["title"], "AIに聞く（本人だけに見える）")
        self.assert_layout(out)
        self.assertTrue(out["looseTree"] and out["looseChat"])
        self.assertFalse(out["looseHeading"])
        self.assertEqual(out["head"], "最近の未命名の質問（7日以内）")
        self.assertEqual(len(out["recent"]), 1)
        self.assertIn("前の問い", out["recent"][0])
        self.assertEqual(posted(out, "POST /ask"), [{"text": "こんにちは"}])
        self.assertEqual(out["hash"], f"#{ASK}")                          # the chat of it
        self.assertTrue(out["panelClosed"] and out["nameShown"])
        self.assertEqual(posted(out, f"POST /ask/{ASK}/name"), [{"label": "メモ"}])
        self.assertIn(("POST", "/ask/warm", None), [(m, p, b) for m, p, b in out["log"] if p == "/ask/warm"][:1])

    def assert_layout(self, out):
        self.assertTrue(out["sameRow"])
        self.assertTrue(out["panelBelow"])
        self.assertTrue(out["folderOrder"])
        self.assertEqual(out["menuIcon"], "≡")

    def test_order_on_phone_and_desktop(self):
        settings, steps = CASES["open, send, name"]
        for width in (390, 1280):
            with self.subTest(width=width):
                out = run_page(probe(steps), settings, 9000, width=width)
                self.assertNotIn("unfinished", out)
                self.assertNotIn("thrown", out)
                self.assertEqual(out["errors"], [])
                self.assert_layout(out)

    def test_a_recent_one_opens_and_only_it_can_be_named(self):
        out = self.got("a recent one, and an ordinary session has no 名前を付けて")
        self.assertEqual((out["hash"], out["nameShown"]), (f"#{OLD}", True))
        self.assertEqual((out["hash2"], out["nameShown2"]), ("#aaaaaaaaaa00", False))

    def test_tying_an_unnamed_one_names_it_first(self):
        out = self.got("接続 names it first")
        self.assertEqual(posted(out, f"POST /ask/{OLD}/name"), [{"label": "メモ"}])
        self.assertIn("接続する前に", out["titles"])
        self.assertIn(LIST[0]["label"], out["next"])                      # on to choosing, as the answer's id
        self.assertFalse([p for m, p, b in out["log"] if m == "POST" and p.startswith("/sessions/ties")])

    def test_tree_help_with_an_unnamed_one_names_it_first(self):
        out = self.got("木の協力 names it first")
        self.assertEqual(posted(out, f"POST /ask/{OLD}/name"), [{"label": "メモ"}])      # once: the first was not named
        self.assertEqual([b for b in posted(out, "POST /tree") if b.get("op") == "help"],
                         [{"op": "help", "id": "n1", "session": LIST[0]["id"]}])

    def test_the_field_starts_with_a_suggested_name(self):
        out = self.got("a name suggested")
        self.assertEqual(out["value"], "前の問いについて")
        self.assertEqual(posted(out, f"POST /ask/{OLD}/name"), [{"label": "前の問いについて"}])

    def test_a_lead_changed_by_naming_lets_nothing_go(self):
        out = self.got("担当 changed by naming")
        self.assertEqual(posted(out, f"POST /ask/{OLD}/name"), [{"label": "メモ"}])
        self.assertEqual(posted(out, "POST /tree"), [])


if __name__ == "__main__":
    unittest.main()
