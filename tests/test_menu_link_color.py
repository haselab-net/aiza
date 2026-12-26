"""The ≡ menu's <a> items look as DropdownMenuItem's (not the link's colour); --link is the theme's foreground (+ underline)."""
import re, unittest
from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "static" / "style.css").read_text(encoding="utf-8")


class MenuLinkColor(unittest.TestCase):
    def test_link_is_foreground_not_a_fixed_blue(self):
        self.assertIn("--link:var(--color-foreground)", CSS)   # 12/18: the ground's text colour, not the accent
        self.assertNotIn("#8ab4f8", CSS)

    def test_menu_anchor_items_use_popover_foreground(self):
        m = re.search(r"#top-more-menu a\.jump \{([^}]*)\}", CSS)
        self.assertTrue(m)
        self.assertIn("color: var(--color-popover-foreground)", m.group(1))
        self.assertIn("text-decoration: none", m.group(1))
        # the ≡'s branch / folder / session links: the same colour, underlined (12/18, the user)
        t = re.search(r"a\.tie-branch, \.tie-line a\.tie-row\) \{([^}]*)\}", CSS)
        self.assertTrue(t)
        self.assertIn("color: var(--color-popover-foreground)", t.group(1))
        self.assertIn("text-decoration: underline", t.group(1))

    def test_no_os_scheme_media_for_theme(self):
        # light/dark is the page's setting (html.light), not the OS's
        self.assertNotIn("prefers-color-scheme", CSS)
        md = (Path(__file__).resolve().parent.parent / "static" / "md-view.css").read_text(encoding="utf-8")
        self.assertNotIn("prefers-color-scheme", md)
        self.assertNotIn("--link: #", md)


if __name__ == "__main__":
    unittest.main()
