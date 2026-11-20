import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import browser_logic as bl


class BrowserLogic(unittest.TestCase):
    def test_address_bar(self):
        self.assertEqual(bl.normalize("example.com/a b"), bl.SEARCH + "example.com/a%20b")
        self.assertEqual(bl.normalize("example.com"), "https://example.com")
        self.assertEqual(bl.normalize("localhost:5173/pipeline"), "http://localhost:5173/pipeline")
        self.assertEqual(bl.normalize("192.168.1.5:8000"), "http://192.168.1.5:8000")
        self.assertEqual(bl.normalize("https://meet.google.com/abc-defg"), "https://meet.google.com/abc-defg")
        self.assertEqual(bl.normalize("how to cook rice"), bl.SEARCH + "how%20to%20cook%20rice")
        self.assertEqual(bl.normalize("  "), "")

    def test_dangerous_schemes_are_refused(self):
        for t in ("javascript:alert(1)", "file:///etc/passwd", "data:text/html,<script>x</script>", "about:blank", "ftp://x.example/f", "view-source:https://x"):
            self.assertEqual(bl.normalize(t), "", t)
        self.assertTrue(bl.may_open_in_tab("https://a.example"))
        self.assertFalse(bl.may_open_in_tab("file:///etc/passwd"))
        self.assertFalse(bl.may_open_in_tab("javascript:1"))
        self.assertFalse(bl.may_open_in_tab(""))

    def test_titles(self):
        self.assertEqual(bl.tab_title("", "https://figma.com/file/1"), "figma.com")
        self.assertEqual(bl.tab_title(None, ""), "New tab")
        self.assertEqual(len(bl.tab_title("x" * 80, "")), 26)
        self.assertEqual(bl.host_of("https://Meet.Google.com/x"), "meet.google.com")

    def test_suspension_never_cuts_a_call_or_the_open_tab(self):
        self.assertTrue(bl.should_suspend(1000, False, False))
        self.assertFalse(bl.should_suspend(1000, True, False))
        self.assertFalse(bl.should_suspend(1000, False, True))
        self.assertFalse(bl.should_suspend(100, False, False))

    def test_user_agent(self):
        self.assertIn("Chrome/", bl.ua_for("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/605.1.15"))


if __name__ == "__main__":
    unittest.main()
