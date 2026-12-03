import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import browser_theme as bt, style


class Themes(unittest.TestCase):
    def test_every_text_role_is_legible_on_every_surface(self):
        for name, t in bt.THEMES.items():
            for role in ("text", "dim", "faint", "accent", "danger", "ok", "warn", "private"):
                for surf in ("bg", "panel", "raised"):
                    self.assertGreaterEqual(bt.contrast(t[role], t[surf]), 4.5, "%s %s on %s" % (name, role, surf))
            self.assertGreaterEqual(bt.contrast(t["on_accent"], t["accent"]), 4.5, name)

    def test_system_follows_the_desktop(self):
        old = os.environ.get("XERM_SCHEME")
        try:
            os.environ["XERM_SCHEME"] = "light"
            self.assertEqual(bt.get("system")["scheme"], "light")
            css = style.css_for("system").decode()
            self.assertIn(bt.THEMES["daylight"]["bg"], css)          # the window colour is the light one
            self.assertNotIn("#0f1216", css)                         # no leftover dark literal
            os.environ["XERM_SCHEME"] = "dark"
            self.assertEqual(bt.get("system")["scheme"], "dark")
        finally:
            os.environ.pop("XERM_SCHEME", None) if old is None else os.environ.__setitem__("XERM_SCHEME", old)

    def test_no_text_below_11px_and_default_13(self):
        sizes = [float(x) for x in re.findall(r"font-size: ([0-9.]+)px", style.CSS.decode())]
        self.assertGreaterEqual(min(sizes), 11)
        self.assertIn("font-size: 13px", style.CSS.decode())

    def test_unknown_theme_falls_back(self):
        self.assertEqual(bt.get("nope")["label"], bt.THEMES["xerm"]["label"])


if __name__ == "__main__":
    unittest.main()
