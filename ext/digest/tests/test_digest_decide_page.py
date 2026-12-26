"""「既決にしてアーカイブ」 in the chat ⋯ (2026-12-02): seen on a digest session
(not on others), and pressed it decides the items, stops the session, archives
it, goes on to the next and tells the box -- in that order. With the digest
extension loaded by the stand-in.

    python3 -m unittest discover -s tests -v
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

import test_page_share as S  # noqa: E402
from page_harness import sessions  # noqa: E402
from page_run import posted  # noqa: E402
from test_page_flow import CHROME  # noqa: E402

D = "aaaaaaaaaa01"
SESS = sessions({"rev": 0})
SESS[1] = dict(SESS[1], preset="mail-tui", tmux_location="host", group="digest")
SETTINGS = {"ext": ["digest"], "gets": {"/sessions": {"sessions": SESS}},
            "faults": {"POST /digest/decide": [{"every": True, "body": {"items": 1}}]}}
WORDS = "✅ 既決にしてアーカイブ"


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class DigestDecidePageTest(unittest.TestCase):
    def test_a_digest_session_decided_and_archived(self):
        out = S.run_case(SETTINGS, [
            (f"location.hash = '#{D}'", 1500), S.PANE,
            ("out.digest = paneButtons(); document.getElementById('share-btn').click()", 300),
            ("location.hash = '#aaaaaaaaaa02'", 1500), S.PANE,
            ("out.other = paneButtons(); document.getElementById('share-btn').click()", 300),
            (f"location.hash = '#{D}'", 1500), S.PANE,
            ("window.confirm = (m) => { out.asked = m; return false; }; " + f"paneTap('{WORDS}')", 800),   # asked first: no
            ("out.closed = !pane().classList.contains('visible')", 100), S.PANE,
            ("out.after_no = location.hash; window.confirm = (m) => true; " + f"paneTap('{WORDS}')", 2500),
            ("out.hash = location.hash", 100),
        ])
        self.assertEqual(out["errors"], [])
        self.assertIn("既決", out["asked"])
        self.assertEqual(out["after_no"], f"#{D}")
        self.assertTrue(out["closed"])
        self.assertNotIn("missing", out)
        self.assertIn(WORDS, out["digest"])
        self.assertIn("🗄 アーカイブ", out["digest"])     # the plain ones stay
        self.assertIn("🗑 削除", out["digest"])
        self.assertNotIn(WORDS, out["other"])
        steps = [(m, p, b) for m, p, b in out["log"] if m == "POST" and p != f"/sessions/{D}/watching"
                 and (p.startswith("/digest/") or p.startswith(f"/sessions/{D}"))]
        self.assertEqual([(p, (b or {}).get("step")) for _, p, b in steps],
                         [("/digest/decide", "decide"), (f"/sessions/{D}/stop-later", None),
                          (f"/sessions/{D}/archive", None), ("/digest/decide", "archived")])
        self.assertEqual(posted(out, "POST /digest/decide")[0], {"session": D, "step": "decide"})
        self.assertNotEqual(out["hash"], f"#{D}")          # on to the next one

    def test_the_box_refusing_keeps_the_session(self):
        settings = dict(SETTINGS, faults={"POST /digest/decide": [{"every": True, "status": 502, "body": {"error": "the Email box refused"}}]})
        out = S.run_case(settings, [
            (f"location.hash = '#{D}'", 1500), S.PANE,
            ("window.confirm = (m) => true; " + f"paneTap('{WORDS}')", 2000),
            ("out.hash = location.hash", 100),
        ])
        self.assertEqual(out["hash"], f"#{D}")
        self.assertEqual([p for m, p, _ in out["log"] if m == "POST" and p.startswith(f"/sessions/{D}")
                          and p != f"/sessions/{D}/watching"], [])
        self.assertTrue(out["alerts"], out)


ROW = "document.querySelector('.session-row[data-session-id=\"%s\"]')"
# a session's ✎ (share.js drawSessionMenu, drawn when the pen opens): each part as name:words
ROW_ACTS = ("(() => { const r = %s; if (!r) return []; r.querySelector(':scope > .row-more').click();"
            " return [...r.querySelectorAll(':scope > .session-menu button')].map((b) => (b.dataset.act || b.className.split(' ')[0]) + ':' + b.textContent); })()")
EXT = "(() => { const r = %s; r.querySelector(':scope > .row-more').click(); return [...r.querySelectorAll(':scope > .session-menu .ext-act')].find((b) => b.textContent.includes('既決にしてアーカイブ')); })().click()"


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class DigestDecideEverywhereTest(unittest.TestCase):
    """The same action in every ⋯ that shows the session (2026-12-04, the user):
    here the list's row (探す and the tree's session rows are made the same way); asked first, then
    the same steps, archived from the list (no going on to another session)."""

    def test_the_list_rows_menu(self):
        d, o = ROW % D, ROW % "aaaaaaaaaa02"
        out = S.run_case(SETTINGS, [
            ("location.hash = ''", 1500),
            (f"out.digest = {ROW_ACTS % d}; out.other = {ROW_ACTS % o}", 100),
            ("window.confirm = (m) => { out.asked = m; return false; }; "
             + EXT % d, 800),
            ("out.after_no = " + d + " ? 'there' : 'gone'; window.confirm = (m) => true; "
             + EXT % d, 2500),
        ])
        self.assertEqual(out["errors"], [])
        names = [x.split(":")[0] for x in out["digest"]]
        self.assertIn("ext-act:✅ 既決にしてアーカイブ", out["digest"])
        self.assertIn("patrol-archive", names)
        self.assertLess(names.index("patrol-delete"), names.index("ext-act"))  # ≡ order 30239411: 削除 first
        self.assertFalse([x for x in out["other"] if "既決" in x])
        self.assertIn("既決", out["asked"])
        self.assertEqual(out["after_no"], "there")
        steps = [(m, p, b) for m, p, b in out["log"] if m == "POST" and p != f"/sessions/{D}/watching"
                 and (p.startswith("/digest/") or p.startswith(f"/sessions/{D}"))]
        self.assertEqual([(p, (b or {}).get("step")) for _, p, b in steps],
                         [("/digest/decide", "decide"), (f"/sessions/{D}/stop-later", None),
                          (f"/sessions/{D}/archive", None), ("/digest/decide", "archived")])
