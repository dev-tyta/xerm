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

    def test_lru_keeps_the_newest_and_never_drops_protected(self):
        tabs = [("a", 1, False), ("b", 2, True), ("c", 3, False), ("d", 4, False), ("e", 5, True)]
        self.assertEqual(bl.lru_to_suspend(tabs, 3), ["a", "c"])
        self.assertEqual(bl.lru_to_suspend(tabs, 9), [])
        self.assertEqual(bl.lru_to_suspend([("x", 1, True)], 0), [])

    def test_cycle_wraps_both_ways(self):
        self.assertEqual(bl.cycle(["a", "b", "c"], "c", 1), "a")
        self.assertEqual(bl.cycle(["a", "b", "c"], "a", -1), "c")
        self.assertEqual(bl.cycle(["a"], "zz", 1), "a")
        self.assertIsNone(bl.cycle([], None, 1))

    def test_meeting_links(self):
        for u in ("https://meet.google.com/abc-defg-hij", "https://meet.google.com/abc-defg-hij?authuser=2", "https://meet.google.com/new", "https://meet.google.com/", "https://meet.google.com/landing",
                  "https://us02web.zoom.us/j/123456", "https://teams.microsoft.com/l/meetup-join/xyz", "https://zoom.us/", "https://teams.microsoft.com/v2/", "https://meet.jit.si/", "https://whereby.com/", "https://acme.webex.com/"):
            self.assertTrue(bl.is_meeting(u), u)
        for u in ("https://www.google.com/", "https://notmeet.google.com.evil.com/", "https://zoom.us/pricing", ""):
            self.assertFalse(bl.is_meeting(u), u)

    def test_more_call_hosts_and_streaming_need_chrome(self):
        for u in ("https://meet.jit.si/myroom", "https://whereby.com/room", "https://acme.webex.com/meet/jo", "https://app.zoom.us/wc/123/join",
                  "https://www.netflix.com/watch/123", "https://open.spotify.com/track/1"):
            self.assertTrue(bl.needs_chrome(u), u)
        for u in ("https://www.netflix.com/", "https://zoom.us/pricing", "https://www.webex.com/pricing", "https://example.com/j/1"):
            self.assertFalse(bl.needs_chrome(u), u)

    def test_typing_a_call_site_in_the_address_bar_is_caught(self):
        for typed in ("meet.google.com", "zoom.us", "teams.microsoft.com", "meet.jit.si/standup"):
            self.assertTrue(bl.needs_chrome(bl.normalize(typed)), typed)

    def test_chrome_command(self):
        self.assertEqual(bl.chrome_command("https://m", "Profile 2"), ["google-chrome", "--app=https://m", "--profile-directory=Profile 2"])
        self.assertEqual(bl.chrome_command("https://m"), ["google-chrome", "--app=https://m"])


class MemoryLevel(unittest.TestCase):
    def test_levels(self):
        from xerm_ui import browser_logic as bl
        self.assertEqual(bl.memory_level(4000, 2), 0)
        self.assertEqual(bl.memory_level(1200, 2), 1)
        self.assertEqual(bl.memory_level(4000, 30), 1)
        self.assertEqual(bl.memory_level(600, 2), 2)
        self.assertEqual(bl.memory_level(4000, 70), 2)
        self.assertEqual(len(bl.read_memory()), 2)



if __name__ == "__main__":
    unittest.main()
