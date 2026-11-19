import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))


class Css(unittest.TestCase):
    def test_stylesheet_parses_without_errors(self):
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk
        from xerm_ui.style import CSS
        errors = []
        p = Gtk.CssProvider()
        p.connect("parsing-error", lambda pr, sec, err: errors.append((sec.get_start_line() + 1, err.message)))
        p.load_from_data(CSS)
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
