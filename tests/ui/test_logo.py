import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import browser_pages as bp
from xerm_ui import logo


class Logo(unittest.TestCase):
    def test_artwork_is_clean_svg_without_text_or_fonts(self):
        for which in ("mark", "lockup", "icon"):
            for scheme in ("dark", "light"):
                s = logo.svg(which, scheme)
                self.assertTrue(s.startswith("<svg"), which)
                self.assertNotIn("<text", s)
                self.assertNotIn("font-family", s)

    def test_dark_and_light_artwork_differ(self):
        self.assertNotEqual(logo.svg("lockup", "dark"), logo.svg("lockup", "light"))
        self.assertIn("#5aa9ff", logo.svg("mark", "dark"))
        self.assertIn("#1760d6", logo.svg("mark", "light"))

    def test_pixbuf_keeps_proportions(self):
        p = logo.pixbuf("lockup", 20)
        self.assertEqual(p.get_height(), 20)
        self.assertAlmostEqual(p.get_width() / 20, 764 / 256, delta=0.1)
        self.assertEqual((logo.pixbuf("mark", 16).get_width(), logo.pixbuf("mark", 16).get_height()), (16, 16))

    def test_pages_carry_the_logo_in_the_right_scheme(self):
        home = bp.home_html("xerm", [], [], None)
        self.assertIn('class="logo"', home)
        self.assertIn(logo.data_uri("lockup", "dark"), home)
        self.assertIn(logo.data_uri("lockup", "light"), bp.home_html("daylight", [], [], None))
        err = bp.error_html("xerm", bp.build_info("https://a.example/", "x", {}))
        self.assertIn(logo.data_uri("lockup", "dark"), err)


if __name__ == "__main__":
    unittest.main()
