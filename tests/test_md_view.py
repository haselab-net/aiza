"""The outbox .md viewer (the deployment notes, 2026-11-28, the user): md-render.js's tree for the usual Markdown, raw HTML
kept as text, only safe links, no innerHTML in the viewer's scripts, the
gateway's routes for the page and its files, and the chat / folder links
that open it.

    python3 -m unittest discover -s tests -v
"""
import http.client
import json
import shutil
import subprocess
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_gateway_login import load_gateway

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "static"
NODE = shutil.which("node")
G = load_gateway()

SAMPLE = """# 見出し

本文 **強い** *斜め* ~~消し~~ `code` <script>alert(1)</script> <img src=x onerror=alert(1)>

- a
- b
  - c
- [x] done

| 項目 | 値 |
|:--|--:|
| 温度 | 23 |

```js
let x = "<b>";
```

> 引用

[js](javascript:alert(1)) [tab](java\tscript:alert(1)) [data](data:text/html,x) [proto](//evil.example/x)
[web](https://example.com) [mail](mailto:a@example.com) [rel](sub/b.md) [top](#見出し)
![pic](img/a.png) ![far](https://example.com/i.png) ![d](data:image/png;base64,AAAA)
snake_case_word
"""


def render(text):
    """parse() in node, and what toDom would make of each link and image
    (urlKind), as JSON."""
    js = r"""
const M = require(process.argv[1]);
const tree = M.parse(process.argv[2]);
const links = [];
(function walk(ns) { for (const n of ns) {
  if (n.t === "a" || n.t === "img") links.push([n.t, n.url, M.urlKind(n.url)]);
  for (const k of ["kids", "items", "head", "rows"]) if (Array.isArray(n[k])) walk(n[k].flat(2));
} })(tree);
console.log(JSON.stringify({ tree, links }));
"""
    r = subprocess.run([NODE, "-e", js, str(STATIC / "md-render.js"), text], capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


@unittest.skipUnless(NODE, "node is needed")
class MarkdownTreeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = render(SAMPLE)
        cls.kinds = [n["t"] for n in cls.out["tree"]]

    def test_the_blocks(self):
        self.assertEqual(self.kinds, ["h", "p", "list", "table", "code", "quote", "p"])
        table = self.out["tree"][3]
        self.assertEqual(table["align"], ["left", "right"])
        lst = self.out["tree"][2]
        self.assertEqual([it["check"] for it in lst["items"]], [None, None, True])
        self.assertEqual(lst["items"][1]["kids"][1]["t"], "list")   # nested
        self.assertEqual(self.out["tree"][4], {"t": "code", "lang": "js", "text": 'let x = "<b>";'})

    def test_raw_html_stays_text(self):
        p = self.out["tree"][1]["kids"]
        self.assertEqual([n["t"] for n in p if n["t"] != "text"], ["strong", "em", "del", "code"])
        text = "".join(n.get("text", "") for n in p if n["t"] == "text")
        self.assertIn("<script>alert(1)</script>", text)
        self.assertIn("<img src=x onerror=alert(1)>", text)

    def test_only_safe_links(self):
        kinds = {url: kind for _, url, kind in self.out["links"]}
        self.assertIsNone(kinds["javascript:alert(1)"])
        self.assertIsNone(kinds["java\tscript:alert(1)"])
        self.assertIsNone(kinds["data:text/html,x"])
        self.assertIsNone(kinds["//evil.example/x"])
        self.assertIsNone(kinds["data:image/png;base64,AAAA"])
        self.assertEqual(kinds["https://example.com"], "web")
        self.assertEqual(kinds["mailto:a@example.com"], "web")
        self.assertEqual(kinds["sub/b.md"], "path")
        self.assertEqual(kinds["img/a.png"], "path")
        self.assertEqual(kinds["#見出し"], "anchor")

    def test_a_word_with_underscores_is_text(self):
        last = self.out["tree"][-1]["kids"]
        self.assertTrue(any("snake_case_word" in n.get("text", "") for n in last))


# A small stand-in for the DOM: elements as {tag, attrs, kids}, enough for
# toDom and md-view.js.
FAKE_DOM = r"""
function mk(tag) {
  const e = { tag, kids: [], attrs: {}, style: {}, hidden: false, textContent: "", className: "",
    appendChild(k) { this.kids.push(k); return k; }, append(...ks) { this.kids.push(...ks); },
    setAttribute(k, v) { this.attrs[k] = String(v); }, addEventListener() {}, scrollIntoView() { globalThis.__scrolled = this.id; } };
  return e;
}
const doc = { createElement: mk, createTextNode: (t) => ({ text: t }), createDocumentFragment: () => mk("#frag") };
function walk(n, f) { f(n); for (const k of n.kids || []) walk(k, f); }
"""


def to_dom(text):
    """toDom of `text` with the fake DOM: [[tag, id, href], ...] of the headings and links."""
    js = FAKE_DOM + r"""
const M = require(process.argv[1]);
const out = [];
walk(M.toDom(M.parse(process.argv[2]), { doc }), (n) => {
  if (/^h[1-6]$/.test(n.tag) || n.tag === "a") out.push([n.tag, n.id || null, n.href || null]);
});
console.log(JSON.stringify(out));
"""
    r = subprocess.run([NODE, "-e", js, str(STATIC / "md-render.js"), text], capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


def viewer(query, hash_=""):
    """md-view.js run with the fake DOM for ?query: the URLs it fetched and the error it showed."""
    js = FAKE_DOM + r"""
const [render, view, query, hash] = process.argv.slice(1);
const els = {};
globalThis.window = globalThis;
globalThis.document = Object.assign(doc, { getElementById: (id) => els[id] || (els[id] = Object.assign(mk("div"), { id })), title: "" });
globalThis.location = { search: query, hash };
globalThis.aizaBase = "";
globalThis.aizaI18n = { apply() {} };
globalThis.t = (k) => k;
const fetched = [];
globalThis.fetch = (u) => { fetched.push(u); return Promise.resolve({ ok: true, arrayBuffer: async () => new TextEncoder().encode("# md-out\n\nx").buffer }); };
globalThis.aizaMarkdown = require(render);
require(view);
setTimeout(() => console.log(JSON.stringify({ fetched, error: els["md-error"] && !els["md-error"].hidden ? els["md-error"].textContent : null,
                                              scrolled: globalThis.__scrolled || null })), 50);
"""
    r = subprocess.run([NODE, "-e", js, str(STATIC / "md-render.js"), str(STATIC / "md-view.js"), query, hash_],
                       capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


@unittest.skipUnless(NODE, "node is needed")
class AuditTest(unittest.TestCase):
    """The leak audit (2026-11-29)."""

    def test_m2_heading_ids_never_take_the_pages_own(self):
        got = to_dom("# md-out\n\n## md-src\n\n# md-out\n\n# \n\n[go](#md-out) [b](#%E8%A6%8B)\n")
        heads = [x[1] for x in got if x[0] != "a"]
        self.assertEqual(heads, ["md-h-md-out", "md-h-md-src", "md-h-md-out-1", "md-h-h"])
        links = [x[2] for x in got if x[0] == "a"]
        self.assertEqual(links, ["#md-h-md-out", "#md-h-見"])

    def test_m1_only_a_session_id_and_an_owners_name(self):
        ok = viewer("?session=0123456789ab&file=a.md")
        self.assertEqual(ok["fetched"], ["/agents/api/sessions/0123456789ab/files/a.md"])
        self.assertIsNone(ok["error"])
        shared = viewer("?session=0123456789ab&owner=alice&path=d/a.md")
        self.assertEqual(shared["fetched"], ["/agents/api/shared/alice/sessions/0123456789ab/outbox-files/d/a.md"])
        for bad in ("?session=../tree%3F&file=a.md", "?session=0123456789ab%2F..%2F..%2Ftree&file=a.md",
                    "?session=0123456789abcdef&file=a.md", "?session=0123456789AB&file=a.md",
                    "?session=0123456789ab&owner=..%2F..%2Ftree&file=a.md", "?session=0123456789ab&owner=&file=a.md"):
            out = viewer(bad)
            self.assertEqual(out["fetched"], [], bad)        # not even the viewer's own session of that id
            self.assertEqual(out["error"], "mdview.no_file", bad)

    def test_m2_the_hash_scrolls_only_to_a_heading(self):
        self.assertEqual(viewer("?session=0123456789ab&file=a.md", "#md-h-md-out")["scrolled"], "md-h-md-out")
        self.assertIsNone(viewer("?session=0123456789ab&file=a.md", "#md-raw")["scrolled"])


class ViewerScriptsTest(unittest.TestCase):
    def test_no_innerhtml_and_nothing_from_outside(self):
        for name in ("md-render.js", "md-view.js", "md-view.html"):
            text = (STATIC / name).read_text()
            self.assertNotIn("innerHTML", text, name)
            self.assertNotIn("insertAdjacentHTML", text, name)
            self.assertNotRegex(text, r"src=\"https?://|href=\"https?://", name)

    def test_images_and_links_stay_in_the_outbox(self):
        # md-view.js resolves a relative path against the file's folder and
        # gives up on one that climbs above the outbox or is absolute.
        js = (STATIC / "md-view.js").read_text()
        self.assertIn('if (p === "..") { if (!out.length) return null;', js)
        self.assertIn('clean.startsWith("/")', js)

    def test_the_chat_and_the_folder_list_open_it(self):
        self.assertIn("/agents/md-view.html?", (STATIC / "chat.js").read_text())
        self.assertIn("/agents/md-view.html?", (STATIC / "outbox-browse.html").read_text())


class ViewerRoutesTest(unittest.TestCase):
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

    def get(self, path):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        c.request("GET", path)
        r = c.getresponse()
        r.read()
        headers = {k.lower(): v for k, v in r.getheaders()}
        c.close()
        return r.status, headers

    def test_the_page_and_its_files(self):
        for path, kind in (("/agents/md-view.html", "text/html"), ("/agents/md-render.js", "application/javascript"),
                           ("/agents/md-view.js", "application/javascript"), ("/agents/md-view.css", "text/css")):
            status, headers = self.get(path)
            self.assertEqual(status, 200, path)
            self.assertTrue(headers["content-type"].startswith(kind), (path, headers["content-type"]))
        _, headers = self.get("/agents/md-view.html")
        csp = headers.get("content-security-policy-report-only") or ""   # outside a seat the whole policy only reports; the enforced header holds the frame rule
        self.assertIn("script-src 'self'", csp)



class CodeCellsTest(unittest.TestCase):
    """A code block lines up as the chat's does (2026-12-04): the same cells
    (1ch / 2ch, by the same list of wide characters) and the same font."""

    def test_the_same_wide_list_and_cells_as_the_chat(self):
        import re
        static = Path(__file__).resolve().parent.parent / "static"
        pick = lambda f: re.search(r"const WIDE_RE = (/.*?/u);", (static / f).read_text()).group(1)
        self.assertEqual(pick("md-render.js"), pick("chat.js"))
        css = (static / "md-view.css").read_text()
        self.assertIn(".md-doc pre code .cw1 { width: 1ch; }", css)
        self.assertIn(".md-doc pre code .cw2 { width: 2ch; }", css)
        self.assertIn("font-family: ui-monospace, monospace;", css)

if __name__ == "__main__":
    unittest.main()
