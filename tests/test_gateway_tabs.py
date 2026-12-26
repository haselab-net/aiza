"""The tabs' addresses (the deployment notes, 2026-11-25): the gateway answers
/work (and its views), /inbox and /settings with the page, sends the old
/todo to /work/ball, and lets the service worker take the whole site.

    python3 -m unittest discover -s tests -v
"""
import http.client
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_gateway_login import load_gateway

G = load_gateway()


class TabRoutesTest(unittest.TestCase):
    def setUp(self):
        self.static = Path(tempfile.mkdtemp(prefix="aiza-test-tabs-"))
        for name, text in (("login.html", "LOGIN"), ("index.html", "INDEX"), ("sw.js", "// sw"),
                           ("style.css", ":root { --accent: #4285f4; }")):
            (self.static / name).write_text(text)
        self.saved = G.STATIC_DIR
        G.STATIC_DIR = self.static
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), G.Handler)
        threading.Thread(target=self.server.serve_forever,
                         kwargs={"poll_interval": 0.05}, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        G.STATIC_DIR = self.saved

    def get(self, path):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        c.request("GET", path, headers={"Sec-Fetch-Mode": "navigate"})
        r = c.getresponse()
        body = r.read()
        headers = {k.lower(): v for k, v in r.getheaders()}
        c.close()
        return r.status, headers, body

    def test_each_tab_is_the_page(self):
        # Not logged in here: the login page, as /agents/ answers.
        for path in ("/work", "/work/", "/work/ball", "/work/week", "/work/usage", "/work/search", "/inbox", "/settings"):
            status, _, body = self.get(path)
            self.assertEqual((status, body), (200, b"LOGIN"), path)

    def test_other_paths_are_not_the_page(self):
        for path in ("/work/other", "/workshop", "/settingsx"):
            status, _, body = self.get(path)
            self.assertNotEqual(body, b"LOGIN", path)

    def test_the_old_todo_goes_to_ball(self):
        for path in ("/todo", "/agents/todo"):
            status, headers, _ = self.get(path)
            self.assertEqual(status, 302, path)
            self.assertTrue(headers["location"].endswith("/work/ball"), headers["location"])

    def test_the_service_worker_may_take_the_whole_site(self):
        status, headers, _ = self.get(f"{G.BASE_PATH}/sw.js")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("service-worker-allowed"), "/")

    def test_the_page_style_is_served_as_css(self):
        # The page's styles (the deployment notes): out of index.html since
        # 2026-11-27, served before the login like app.js.
        status, headers, body = self.get(f"{G.BASE_PATH}/style.css")
        self.assertEqual(status, 200)
        self.assertTrue(headers["content-type"].startswith("text/css"), headers["content-type"])
        self.assertEqual(body, b":root { --accent: #4285f4; }")


    def test_one_languages_words(self):
        # the deployment notes: i18n.js?lang=<code> is that language's words only (made from i18n.js);
        # without, or for another code, the whole file
        whole = (Path(__file__).resolve().parent.parent / "static" / "i18n.js").read_bytes()
        (self.static / "i18n.js").write_bytes(whole)
        for lang in ("ja", "en", "zh-CN"):
            status, headers, body = self.get(f"{G.BASE_PATH}/i18n.js?lang={lang}")
            self.assertEqual(status, 200)
            self.assertTrue(headers["content-type"].startswith("application/javascript"))
            self.assertLess(len(body), len(whole) // 2, lang)
            self.assertEqual(body, G.i18n_one_language(lang, self.static))
        self.assertEqual(self.get(f"{G.BASE_PATH}/i18n.js")[2], whole)
        self.assertEqual(self.get(f"{G.BASE_PATH}/i18n.js?lang=fr")[2], whole)
        # each language its own validator (a 304 for ja is not one for en)
        tags = {self.get(f"{G.BASE_PATH}/i18n.js?lang={lang}")[1]["etag"] for lang in ("ja", "en")}
        self.assertEqual(len(tags), 2)


if __name__ == "__main__":
    unittest.main()
