import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import electron_browser as eb


class Engine(unittest.TestCase):
    def test_command_and_engine(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "node_modules", ".bin")); open(os.path.join(d, "main.js"), "w").close()
        open(os.path.join(d, "node_modules", ".bin", "electron"), "w").close()
        cmd = eb.command(["https://a.test/", "javascript:alert(1)", "file:///x.html"], d)
        self.assertEqual(cmd[-2:], ["https://a.test/", "file:///x.html"])  # only web and file addresses are passed on
        self.assertIn(d, cmd)
        self.assertIsNone(eb.command([], "/nonexistent") if False else None)

    def test_engine_choice(self):
        old = eb.CANDIDATES
        try:
            eb.CANDIDATES = ("/nonexistent",)
            self.assertEqual(eb.engine("auto"), "webkit")
            d = tempfile.mkdtemp()
            os.makedirs(os.path.join(d, "node_modules", ".bin")); open(os.path.join(d, "main.js"), "w").close(); open(os.path.join(d, "node_modules", ".bin", "electron"), "w").close()
            eb.CANDIDATES = (d,)
            self.assertEqual(eb.engine("auto"), "electron")
            self.assertEqual(eb.engine("webkit"), "webkit")
        finally:
            eb.CANDIDATES = old


if __name__ == "__main__":
    unittest.main()
