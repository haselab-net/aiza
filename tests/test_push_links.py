"""Where a tap on a push goes (2026-12-05, the user): always AI座's own page. A box's notification (/email/…, another origin's page) becomes
/work#open=<path>, which the page opens through the extension that takes it; the backend's own pushes name the
page's tabs (/work…), never /todo#… (which the page did not answer: #tree:<id>, #week)."""
import re
import unittest
from pathlib import Path

from test_shared_search import B

ROOT = Path(__file__).resolve().parent.parent


class PushLinksTest(unittest.TestCase):
    def test_a_box_notification_opens_in_the_page(self):
        p = B.notify_payload({"kind": "wait", "url": "/email/#mail%3A18a0"})
        self.assertEqual(p["url"], "/work#open=%2Femail%2F%23mail%253A18a0")
        self.assertEqual(B.notify_payload({"kind": "stopped", "url": "/email/"})["url"], "/work#open=%2Femail%2F")
        for own in ("/work", "/work/week", "/work#tree=n0123456789ab", "/inbox", "/settings", "/agents/", "/agents/#0123456789ab"):
            self.assertEqual(B.app_link(own), own, own)

    def test_every_push_the_backend_sends_names_the_page(self):
        src = (ROOT / "bin" / "aiza-backend").read_text(encoding="utf-8")
        urls = re.findall(r'extra=\{[^}]*"url":\s*f?"([^"]*)"', src) + re.findall(r'^\s*url = f?"(/[^"]*)"', src, re.M)
        self.assertTrue(urls)
        for u in urls:
            u = re.sub(r"\{[^}]*\}", "x", u)
            self.assertRegex(u, B.APP_LINK_RE, u)
            self.assertNotIn("/todo", u)

    def test_the_page_and_its_worker_take_open(self):
        app = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn('hashId.startsWith("open=")', app)
        self.assertIn('d.type === "open-path"', app)
        sw = (ROOT / "static" / "sw.js").read_text(encoding="utf-8")
        self.assertIn('type: "open-path"', sw)


if __name__ == "__main__":
    unittest.main()
