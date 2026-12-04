import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
from xerm_ui import a11y

HAVE_DISPLAY = Gtk.init_check()[0]


@unittest.skipUnless(HAVE_DISPLAY, "needs a display (run under xvfb-run)")
class Names(unittest.TestCase):
    def test_icon_buttons_and_search_fields_get_names(self):
        box = Gtk.Box()
        icon = Gtk.Button.new_from_icon_name("edit-copy-symbolic", Gtk.IconSize.MENU)
        icon.set_tooltip_text("Copy the report")
        text = Gtk.Button(label="Save")
        text.set_tooltip_text("ignored")
        entry = Gtk.SearchEntry(placeholder_text="Search every conversation")
        for w in (icon, text, entry):
            box.add(w)
        self.assertEqual(a11y.name_controls(box), 2)
        self.assertEqual(icon.get_accessible().get_name(), "Copy the report")
        self.assertEqual(entry.get_accessible().get_name(), "Search every conversation")
        self.assertEqual(a11y.name_controls(box), 0)  # already named: left alone


if __name__ == "__main__":
    unittest.main()
