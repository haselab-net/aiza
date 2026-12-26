"""The Tailwind block at the top of static/style.css is what static/tw.css and the page's files make now
(tools/tailwind-build --check): a class added in a script or index.html, or a change to tw.css, without
running tools/tailwind-build, fails here. Needs the pinned CLI (tools/tailwind-get); without it, skipped."""
import os
import subprocess
import unittest
import re
from pathlib import Path

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
STATIC = Path(ROOT) / "static"
VERSION = "v4.3.5"
BIN = os.environ.get("AIZA_TAILWIND_DIR", os.path.expanduser(f"~/opt/tailwindcss/{VERSION}")) + "/tailwindcss"


class TailwindCssTest(unittest.TestCase):
    @unittest.skipUnless(os.path.exists(BIN), f"no Tailwind CLI at {BIN} (sh tools/tailwind-get)")
    def test_block_matches(self):
        r = subprocess.run(["sh", "tools/tailwind-build", "--check"], cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr.strip())

    def test_one_block(self):
        css = open(os.path.join(ROOT, "static", "style.css"), encoding="utf-8").read()
        self.assertEqual(css.count("/* tailwind:begin"), 1)
        self.assertEqual(css.count("/* tailwind:end */"), 1)
        self.assertLess(css.index("/* tailwind:begin"), css.index("/* tailwind:end */"))

    def test_version_pinned_once(self):
        # tools/tailwind-get and this test name the same version
        self.assertIn(f"VERSION={VERSION}", open(os.path.join(ROOT, "tools", "tailwind-get")).read())


if __name__ == "__main__":
    unittest.main()


class ThemeStepsOnlyTest(unittest.TestCase):
    """M10b: the look uses the theme's steps only. No arbitrary values (w-[13px], bg-[#123]) in tw.css or
    in the classes the page writes, no colour written out in tw.css outside its @theme, and style.css's
    hand-written colours may only go down (to none, as its rules move into tw.css)."""

    ARBITRARY = re.compile(r"(?<![\w-])-?[a-z][a-z0-9-]*-\[[^\]\s]+\]")
    COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|oklch|oklab|lab|lch)\(")
    STYLE_COLOURS_MAX = 147   # lower it as style.css empties; never raise it
    STYLE_RULES_MAX = 895    # style.css's hand-written rules (M10c): the same, only down
    STYLE_LENGTHS_MAX = 1244  # its sizes written out (12px, 0.85rem ...): the same, only down
    LENGTH = re.compile(r"(?<![\w.-])-?\d*\.?\d+(?:px|rem|em|vh|vw|vmin|vmax|ch)\b")

    def test_no_arbitrary_values(self):
        found = []
        for p in sorted(STATIC.glob("*.js")) + [STATIC / "index.html", STATIC / "tw.css"]:
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                for m in self.ARBITRARY.finditer(line):
                    found.append(f"{p.name}:{n}: {m.group(0)}")
        self.assertEqual(found, [], "use a step of the theme (tw.css @theme), not an arbitrary value")

    def test_no_colour_outside_the_theme(self):
        text = (STATIC / "tw.css").read_text(encoding="utf-8")
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        text = re.sub(r"@theme[^{]*\{[^}]*\}", "", text)
        # a block of custom properties only: the colour sets (dark, html.light)
        text = re.sub(r"[^{};]*\{(?:\s*(?:/\*.*?\*/\s*)?(?:--[\w-]+|color-scheme)\s*:[^;{}]*;)*\s*\}", "", text, flags=re.S)
        self.assertEqual(self.COLOUR.findall(text), [], "name a colour of the theme (bg-primary, text-muted-foreground ...)")

    def test_style_css_colours_only_go_down(self):
        s = (STATIC / "style.css").read_text(encoding="utf-8")
        rest = s[s.find("/* tailwind:end */"):]
        n = len(self.COLOUR.findall(rest))
        self.assertLessEqual(n, self.STYLE_COLOURS_MAX, "a new colour written out in style.css: put it in tw.css with a theme colour")

    def _hand(self):
        s = (STATIC / "style.css").read_text(encoding="utf-8")
        return re.sub(r"/\*.*?\*/", "", s[s.find("/* tailwind:end */"):], flags=re.S)

    def test_style_css_rules_only_go_down(self):
        n = len(re.findall(r"[^{}]+\{[^{}]*\}", self._hand()))
        self.assertLessEqual(n, self.STYLE_RULES_MAX, "a new rule in style.css: write it in tw.css (@layer components, theme steps) or as classes")

    def test_style_css_lengths_only_go_down(self):
        n = len(self.LENGTH.findall(self._hand()))
        self.assertLessEqual(n, self.STYLE_LENGTHS_MAX, "a size written out in style.css: use a step of the theme in tw.css")

