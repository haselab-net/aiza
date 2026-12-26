"""The emoji -> Lucide icon table (/agents/icons.html): served as a page of
its own, its one inline script allowed by the page's CSP hash."""
import http.client
import re
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_gateway_login import load_gateway

G = load_gateway()
STATIC = Path(__file__).resolve().parent.parent / "static"


class IconsPageTest(unittest.TestCase):
    def setUp(self):
        self.saved = G.STATIC_DIR
        G.STATIC_DIR = STATIC
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), G.Handler)
        threading.Thread(target=self.server.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        G.STATIC_DIR = self.saved

    def test_served_with_its_script_hashed(self):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        c.request("GET", "/agents/icons.html")
        r = c.getresponse()
        body = r.read()
        headers = {k.lower(): v for k, v in r.getheaders()}
        c.close()
        self.assertEqual(r.status, 200)
        self.assertTrue(headers["content-type"].startswith("text/html"))
        csp = headers.get("content-security-policy-report-only") or ""   # outside a seat the whole policy only reports; the enforced header holds the frame rule
        self.assertRegex(csp, r"'sha256-[A-Za-z0-9+/=]+'")
        self.assertIn(b"Lucide", body)
        self.assertIn(b"CSS .dir-icon", body)   # a mark that never was an emoji has its row too
        self.assertEqual(len(re.findall(rb"<script", body)), 1)

    def test_every_drawn_mark_has_its_row(self):
        """A mark the page draws itself (an inline <svg>, a data: url) is in the table (2026-12-23, the user): a new one goes into tools/icon-table/map.py's NO_EMOJI, and its count here."""
        found = {}
        for p in sorted(list(STATIC.glob("*.js")) + list(STATIC.glob("*.html"))):
            n = 0 if p.name in ("icons.js", "icons.html") else p.read_text(encoding="utf-8").count("<svg")
            if n:
                found[p.name] = n
        self.assertEqual(found, {})   # all of them through icons.js (the user, 2026-12-24)
        # A style's own shapes: Lucide's, made from map.py between icons:begin and icons:end; the one left is Discord's logo
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        for name in ("style.css", "outbox-browse.html"):
            text = (STATIC / name).read_text(encoding="utf-8")
            made = re.search(r"/\* icons:begin[^\n]*\n(.*?)/\* icons:end \*/", text, re.S)
            self.assertTrue(made, name)
            rest = text[:made.start()] + text[made.end():]
            self.assertEqual(set(re.findall(r"(?m)^\s*([-.\w]+)[^\n]*data:image/svg", rest)),
                             {"--discord-logo"} if name == "style.css" else set(), name)
            used = set(re.findall(r"var\((--ic-[\w-]+)\)", rest))
            self.assertEqual(used - set(re.findall(r"(--ic-[\w-]+):", made.group(1))), set(), name)
        self.assertIn("var(--ic-ellipsis)", css)
        # nor does a style write a character as a mark, by itself or by its \ code (the emoji audit reads no ::before)
        for p in sorted(list(STATIC.glob("*.css")) + list(STATIC.glob("*.html")) + list(STATIC.glob("../ext/*/static/*.css"))):
            if p.name == "icons.html":
                continue
            drawn = [c for c in re.findall(r"""(?<![-\w])content: *("[^"\n]*"|'[^'\n]*')""", p.read_text(encoding="utf-8"))
                     if not c.isascii() or re.search(r"\\[0-9a-fA-F]{4}", c)]
            self.assertEqual(drawn, [], p.name)

    def test_fonts(self):
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        for name in ("Geist-Variable.woff2", "GeistMono-Variable.woff2"):
            self.assertIn(f"url(fonts/{name})", css)
            c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
            c.request("GET", "/agents/fonts/" + name)
            r = c.getresponse()
            body = r.read()
            c.close()
            self.assertEqual(r.status, 200, name)
            self.assertEqual(r.getheader("Content-Type"), "font/woff2")
            self.assertEqual(body[:4], b"wOF2")
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        c.request("GET", "/agents/fonts/LICENSE-geist.txt")
        r = c.getresponse(); r.read(); c.close()
        self.assertNotEqual(r.status, 200)


if __name__ == "__main__":
    unittest.main()
