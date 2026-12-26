"""The third-party parts shipped here keep their licences (README 第三者の部品). Why this test: the CSS Tailwind
builds and shadcn/ui's look were shipped with no licence text (2026-12-24).

    python3 -m unittest discover -s tests -p 'test_licenses.py' -v
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "static" / "vendor"
README = (ROOT / "README.md").read_text(encoding="utf-8")


class Licenses(unittest.TestCase):
    def test_the_readme_lists_each_text_and_each_is_there(self):
        named = set(re.findall(r"`([\w/-]+/LICENSE-[\w.-]+)`", README))
        there = {p.relative_to(ROOT).as_posix() for d in ("static", "tests") for p in (ROOT / d).rglob("LICENSE-*")}
        self.assertEqual(named, there)

    def test_each_is_the_whole_text(self):
        for name, words in (("tailwindcss", "Tailwind Labs"), ("shadcn", "shadcn"), ("preact", "Jason Miller")):
            text = (VENDOR / f"LICENSE-{name}").read_text()
            self.assertIn(words, text)
            self.assertIn("Permission is hereby granted", text)
            self.assertIn("WITHOUT WARRANTY OF ANY KIND", text)

    def test_the_built_page_css_says_whose_it_is(self):
        head = (ROOT / "static" / "style.css").read_text()[:1000]
        self.assertIn("LICENSE-tailwindcss", head)
        self.assertIn("LICENSE-shadcn", head)


if __name__ == "__main__":
    unittest.main()
