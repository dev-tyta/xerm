import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import browser_store as bs


class Store(unittest.TestCase):
    def setUp(self):
        os.environ["XERM_DATA"] = tempfile.mkdtemp()

    def test_history_merges_and_suggests_most_used_first(self):
        bs.add_history("p", [("https://a.example/x", "Alpha page", 2, 100), ("https://b.example", "Beta", 9, 50)])
        bs.add_history("p", [("https://a.example/x", "", 5, 200)])  # a later import: bigger count wins, the title is kept
        self.assertEqual(bs.history_count("p"), 2)
        got = bs.suggest("p", "example")
        self.assertEqual([u for _t, u, _b in got], ["https://b.example", "https://a.example/x"])
        self.assertEqual(bs.suggest("p", "alpha")[0][0], "Alpha page")
        self.assertEqual(bs.suggest("p", ""), [])
        self.assertEqual(bs.suggest("p", "nothing-matches"), [])

    def test_bookmarks_come_first_and_visits_count(self):
        bs.save_bookmarks("p", [("Docs", "https://docs.example", "Bar")])
        bs.add_history("p", [("https://docs.example/other", "Docs other", 1, 1)])
        bs.visit("p", "https://docs.example/other", "Docs other")
        got = bs.suggest("p", "docs")
        self.assertEqual((got[0][1], got[0][2]), ("https://docs.example", True))
        self.assertEqual(got[1][2], False)

    def test_staged_cookies_are_private_and_erased_after_use(self):
        bs.stage_cookies("p", [{"host": ".a", "name": "s", "value": "SECRET"}])
        path = os.path.join(bs.profile_dir("p"), "staged-cookies.json")
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        self.assertEqual(bs.take_staged_cookies("p")[0]["value"], "SECRET")
        self.assertFalse(os.path.exists(path))
        self.assertEqual(bs.take_staged_cookies("p"), [])
        self.assertEqual(os.stat(bs.profile_dir("p")).st_mode & 0o777, 0o700)

    def test_import_from_a_chrome_folder(self):
        import sqlite3
        chrome = tempfile.mkdtemp()
        json.dump({"profile": {"info_cache": {"Default": {"name": "Your Chrome", "user_name": "me@x.com"}}}}, open(os.path.join(chrome, "Local State"), "w"))
        d = os.path.join(chrome, "Default")
        os.makedirs(d)
        c = sqlite3.connect(os.path.join(d, "History"))
        c.execute("create table urls (id integer, url text, title text, visit_count int, last_visit_time int, hidden int)")
        c.execute("insert into urls values (1,'https://a.example','A',1,13300000000000000,0)")
        c.commit()
        c.close()
        res = bs.import_chrome(chrome, key=b"k" * 16)
        self.assertEqual((res[0]["name"], res[0]["history"], res[0]["cookies"]), ("Your Chrome", 1, 0))
        self.assertEqual(bs.profiles()[0]["id"], "your-chrome")
        self.assertEqual(bs.history_count("your-chrome"), 1)


if __name__ == "__main__":
    unittest.main()
