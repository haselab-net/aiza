"""icons.js's table: every ICON.<meaning> a page script uses is in the table, and every
meaning's Lucide name has its drawing (2026-12-16: a rewrite of the table dropped
ICON.interrupt and the stop button drew an empty circle).

    python3 -m unittest discover -s tests -v
"""
import re
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "static"


def tables():
    src = (STATIC / "icons.js").read_text(encoding="utf-8")
    icon = src[src.index("const ICON = Object.freeze({"):]
    icon = icon[:icon.index("});")]
    svg = src[src.index("const SVG = {"):]
    svg = svg[:svg.index("\n  };")]
    meanings = dict(re.findall(r'^\s+(\w+): "([\w-]+)"', icon, re.M))
    drawings = set(re.findall(r'^\s+"([\w-]+)":', svg, re.M))
    return meanings, drawings


class IconNamesTest(unittest.TestCase):
    def test_every_used_meaning_is_in_the_table(self):
        meanings, _ = tables()
        self.assertTrue(meanings)
        missing = []
        for p in sorted(STATIC.glob("*.js")):
            text = p.read_text(encoding="utf-8")
            aliases = set(re.findall(r"\bICON:\s*(\w+)", text)) | {"ICON"}
            for alias in aliases:
                for name in re.findall(r"(?<![\w.])" + re.escape(alias) + r"\.(\w+)", text):
                    if name not in meanings:
                        missing.append(f"{p.name}: {alias}.{name}")
            for name in re.findall(r"aizaIcons\.ICON\.(\w+)", text):
                if name not in meanings:
                    missing.append(f"{p.name}: aizaIcons.ICON.{name}")
        self.assertEqual(sorted(set(missing)), [])

    def test_its_own_shape_is_in_the_lowest_layer(self):
        # outside a layer, the shape icons.js puts in the head out-ranks every layered rule of
        # tw.css (a button's icon size), however weightless its :where
        src = (STATIC / "icons.js").read_text(encoding="utf-8")
        self.assertIn('css.textContent = "@layer aiza-icons{', src)

    def test_every_meaning_has_a_drawing(self):
        meanings, drawings = tables()
        self.assertEqual(sorted(f"{k}: {v}" for k, v in meanings.items() if v not in drawings), [])


if __name__ == "__main__":
    unittest.main()
