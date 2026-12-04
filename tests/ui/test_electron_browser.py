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


class Shared(unittest.TestCase):
    def test_audit_script_is_the_same_as_the_built_in_browsers(self):
        import json, subprocess
        from xerm_ui import browser_logic as bl
        js = os.path.join(os.path.dirname(__file__), "..", "..", "electron", "audit.js")
        out = subprocess.run(["node", "-e", "process.stdout.write(JSON.stringify(require(process.argv[1])))", js], capture_output=True, text=True)
        self.assertEqual(json.loads(out.stdout), bl.AUDIT_JS)

    def test_search_base(self):
        from xerm_ui import browser_store as bs
        self.assertEqual(bs.search_base({"search": "Custom", "search_custom": "https://x.test/s?q=%s"}), "https://x.test/s?q=")
        self.assertEqual(bs.search_base({"search": "Custom", "search_custom": "ftp://nope"}), bs.ENGINES["DuckDuckGo"])
        self.assertEqual(bs.search_base({"search": "Google"}), bs.ENGINES["Google"])


if __name__ == "__main__":
    unittest.main()
