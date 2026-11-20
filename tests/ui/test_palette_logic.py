import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import palette_logic as pl

ITEMS = [{"title": "Board", "hint": "page"}, {"title": "Browser", "hint": "page"}, {"title": "Theme: Daylight", "hint": "appearance", "keywords": "light"},
         {"title": "Connect VPN: Germany", "hint": "vpn"}, {"title": "Hours", "hint": "page"}, {"title": "Close idle sessions"}]


class Palette(unittest.TestCase):
    def test_prefix_beats_scattered_letters(self):
        self.assertEqual(pl.rank("bo", ITEMS)[0]["title"], "Board")
        self.assertEqual([i["title"] for i in pl.rank("br", ITEMS)][:1], ["Browser"])

    def test_word_start_and_keywords_and_hints_match(self):
        self.assertEqual(pl.rank("germ", ITEMS)[0]["title"], "Connect VPN: Germany")
        self.assertEqual(pl.rank("light", ITEMS)[0]["title"], "Theme: Daylight")
        self.assertIn("Connect VPN: Germany", [i["title"] for i in pl.rank("vpn", ITEMS)])

    def test_nothing_matches_gibberish_and_empty_lists_everything(self):
        self.assertEqual(pl.rank("zzqx", ITEMS), [])
        self.assertEqual(len(pl.rank("", ITEMS)), len(ITEMS))

    def test_in_order_letters_match_loosely(self):
        self.assertEqual(pl.rank("cis", ITEMS)[0]["title"], "Close idle sessions")
        self.assertEqual(pl.score("xyz", "abc"), 0)


if __name__ == "__main__":
    unittest.main()
