"""index.html is sent with ?v=<version> on its own scripts and style (aiza-gateway versioned_index)."""
import pathlib
import re
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import page_harness as h  # noqa: E402

STATIC = pathlib.Path(__file__).resolve().parent.parent / "static"


class VersionedIndexTest(unittest.TestCase):
    def test_every_own_script_and_style_has_a_version(self):
        g = h._load_gateway()
        old = g.STATIC_DIR
        g.STATIC_DIR = STATIC
        try:
            tag, out = g.versioned_index()
            self.assertEqual(g.versioned_index()[0], tag)    # the same files, the same tag
        finally:
            g.STATIC_DIR = old
        src = (STATIC / "index.html").read_bytes()
        names = re.findall(rb'(?:src|href)="/agents/([A-Za-z0-9_/.-]+\.(?:js|css))"', src)
        self.assertTrue(names)
        for n in names:
            if (STATIC / n.decode()).is_file():
                self.assertRegex(out.decode(), re.escape('/agents/' + n.decode()) + r'\?v=[0-9a-f]{10}"')
        self.assertNotIn(b"?v=?v=", out)


if __name__ == "__main__":
    unittest.main()
