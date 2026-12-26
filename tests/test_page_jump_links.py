"""Jumps are links stacked on Back (the deployment notes, 2026-12-09, the user), in headless Chrome against the stand-in backend: the chat's ⋯ 📁 is a
link, its jump is stacked over the chat (Back returns to the chat, Back again to the list, Forward to the folder),
and the chat's own swipe goes Back once, never from the screen's edge (the OS's). The small check below it: the
jumps are <a class="jump" href>, the operations next to them buttons.

    python3 -m unittest discover -s tests -v
"""
import re
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import test_page_folders as PF
from test_page_flow import CHROME

S1 = PF.S1
STATIC = Path(__file__).resolve().parent.parent / "static"
OPEN = (f"location.hash = '#{S1}'", 1500)
NOW = "{ hash: location.hash, chat: window.__aizaSession() || null }"
SWIPE = ("const v = document.getElementById('view-chat');"
         " const tch = (x) => new Touch({ identifier: 1, target: v, clientX: x, clientY: 300 });"
         " v.dispatchEvent(new TouchEvent('touchstart', { touches: [tch(%d)], changedTouches: [tch(%d)], bubbles: true }));"
         " v.dispatchEvent(new TouchEvent('touchend', { touches: [], changedTouches: [tch(%d)], bubbles: true }))")

CASES = {
    "📁 from a chat, Back, Back, Forward": (PF.FS, [
        OPEN,
        ("document.getElementById('share-btn').click(); const b = document.getElementById('folder-jump-btn');"
         " out.tag = b.tagName; out.href = b.getAttribute('href'); b.click()", 1200),
        (f"out.at = {NOW}; const r = document.querySelector('#sessions .folder-row.search-flash'); out.flash = r && r.dataset.folderId;"
         " history.back()", 1500),
        (f"out.back1 = {NOW}; history.back()", 1500),
        (f"out.back2 = {NOW}; history.forward()", 1500),
        (f"out.fwd = {NOW}; history.forward()", 1500),
        (f"out.fwd2 = {NOW}", 100),
    ]),
    "the chat's swipe: one Back": (PF.FS, [
        OPEN,
        (f"out.before = {NOW}; " + SWIPE % (150, 150, 320), 1500),
        (f"out.after = {NOW}; out.len = history.length", 100),
    ]),
    "the chat's swipe from the edge is the OS's": (PF.FS, [
        OPEN,
        (SWIPE % (8, 8, 300), 1500),
        (f"out.after = {NOW}", 100),
    ]),
}


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageJumpLinksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(max_workers=3) as pool:
            cls.results = dict(zip(CASES, pool.map(lambda v: PF.run_case(*v), CASES.values())))

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out)
        self.assertNotIn("missing", out)
        self.assertEqual(out["errors"], [])
        return out

    def test_a_jump_from_a_chat_is_stacked_over_it(self):
        out = self.got("📁 from a chat, Back, Back, Forward")
        self.assertEqual(out["tag"], "A")
        self.assertTrue(out["href"].endswith("/work#folder=fa"), out["href"])
        self.assertEqual(out["at"], {"hash": "#folder=fa", "chat": S1})
        self.assertEqual(out["flash"], "fa")
        self.assertEqual(out["back1"], {"hash": f"#{S1}", "chat": S1})       # Back: the chat again
        self.assertEqual(out["back2"]["chat"], S1)                               # Back again: the list
        self.assertEqual(out["fwd"]["chat"], S1)                              # Forward: the chat
        self.assertEqual(out["fwd2"], {"hash": "#folder=fa", "chat": S1})   # and the folder

    def test_the_chats_swipe_goes_back_once(self):
        out = self.got("the chat's swipe: one Back")
        self.assertEqual(out["before"]["chat"], S1)
        self.assertEqual(out["after"]["chat"], S1)
        self.assertNotEqual(out["after"]["hash"], f"#{S1}")

    def test_a_swipe_from_the_edge_is_left_to_the_os(self):
        self.assertEqual(self.got("the chat's swipe from the edge is the OS's")["after"]["chat"], S1)


class JumpLooksTest(unittest.TestCase):
    """Without a browser: the jumps are links, their look is the link's, the operations beside them buttons."""

    def test_the_jumps_are_links_and_the_operations_buttons(self):
        share = (STATIC / "share.js").read_text()
        self.assertRegex(share, r'ui\.jumpLink\(ui\.folderHref\(fid\)[^\n]*\n[^\n]*className: "tie-branch tie-folder"')
        self.assertNotIn("folderJump", share)          # the ⋯'s 📁 button is gone (2026-12-09, the user)
        for op in ("share-download-btn", "desk-report-btn", "switch-kind-btn", "patrol-delete"):
            self.assertRegex(share, r'<button\$\{actAttr\(ctx, "%s"\)\}' % op, op)
        tree = (STATIC / "tree.js").read_text()
        for cls in ("theld-jump", "tree-back"):
            self.assertRegex(tree, r'ui\.jumpLink\([^\n]*className: "%s"' % cls, cls)
        self.assertNotIn("treeAct(row, t(\"common.open\")", tree)

    def test_a_jump_looks_like_a_link(self):
        css = (STATIC / "style.css").read_text()
        m = re.search(r"^a\.jump \{([^}]*)\}", css, re.M)
        self.assertIsNotNone(m)
        self.assertIn("var(--link)", m.group(1))
        self.assertRegex(css, r"a\.jump:hover, a\.jump:focus-visible \{ text-decoration: underline; \}")
        # a class of its own keeps the link's look: no frame, no text colour (2026-12-10, the user)
        for sel in (r"\.tree-held-list \.theld-jump", r":is\(:is\(#todo-modal, #state-results\), \.wtree\) \.tree-back"):
            m = re.search(r"^%s \{([^}]*)\}" % sel, css, re.M)
            self.assertIsNotNone(m, sel)
            self.assertIn("color: var(--link)", m.group(1), sel)
            self.assertNotIn("border", m.group(1), sel)


if __name__ == "__main__":
    unittest.main()
