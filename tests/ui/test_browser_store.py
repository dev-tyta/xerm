import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
sys.path.insert(0, os.path.dirname(__file__))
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
        res = bs.import_chrome(chrome, key=b"k" * 16, vault_key=False)
        self.assertEqual((res[0]["name"], res[0]["history"], res[0]["cookies"]), ("Your Chrome", 1, 0))
        self.assertEqual(bs.profiles()[0]["id"], "your-chrome")
        self.assertEqual(bs.history_count("your-chrome"), 1)

    def test_settings_are_clamped_and_unknown_keys_ignored(self):
        self.assertEqual(bs.settings()["live_tabs"], 4)
        bs.save_settings({"live_tabs": 99, "idle_minutes": 0, "search": "Nope", "meetings": "chrome", "junk": 1})
        s = bs.settings()
        self.assertEqual((s["live_tabs"], s["idle_minutes"], s["search"], s["meetings"]), (12, 1, "DuckDuckGo", "chrome"))
        self.assertNotIn("junk", s)

    def test_avatar_is_copied_from_chrome_once(self):
        chrome = tempfile.mkdtemp()
        os.makedirs(os.path.join(chrome, "Default"))
        open(os.path.join(chrome, "Default", "Google Profile Picture.png"), "wb").write(b"PNG")
        p = {"id": "me", "chrome": "Default"}
        got = bs.avatar(p, chrome)
        self.assertTrue(got.startswith(bs.profile_dir("me")) and open(got, "rb").read() == b"PNG")
        self.assertEqual(bs.avatar({"id": "none"}, chrome), "")

    def test_logins_are_encrypted_and_found_by_site(self):
        from cryptography.fernet import Fernet
        key = Fernet.generate_key()
        bs.save_logins("p", [{"origin": "https://accounts.example.com/login", "user": "ada", "password": "S3CRET-pw"},
                             {"origin": "https://other.org", "user": "bob", "password": "x"}], key)
        raw = open(os.path.join(bs.profile_dir("p"), "logins.enc"), "rb").read()
        self.assertNotIn(b"S3CRET", raw)
        self.assertNotIn(b"ada", raw)
        self.assertEqual(oct(os.stat(os.path.join(bs.profile_dir("p"), "logins.enc")).st_mode & 0o777), "0o600")
        self.assertEqual(bs.logins_for("p", "www.example.com", key), [])  # a different site, same registrable domain is not matched blindly
        self.assertEqual(bs.logins_for("p", "accounts.example.com", key), [("ada", "S3CRET-pw")])
        self.assertEqual(bs.logins_for("p", "example.com", key), [("ada", "S3CRET-pw")])
        self.assertEqual(bs.logins_for("p", "evil-example.com", key), [])
        self.assertEqual(bs.logins_for("p", "x.org", b"wrong"), [])

    def test_recent_is_newest_first_and_filtered(self):
        bs.add_history("p", [("https://a.example", "Alpha", 1, 100), ("https://b.example", "Beta", 1, 300), ("https://c.example", "Gamma alpha", 1, 200)])
        self.assertEqual([u for _t, u, _l in bs.recent("p")], ["https://b.example", "https://c.example", "https://a.example"])
        self.assertEqual([u for _t, u, _l in bs.recent("p", "alpha")], ["https://c.example", "https://a.example"])
        self.assertEqual(len(bs.recent("p", "", 2)), 2)

    def test_icon_path_stays_inside_the_profile(self):
        p = bs.icon_path("p", "../../etc/Passwd.example.com")
        self.assertTrue(p.startswith(os.path.join(bs.profile_dir("p"), "icons")) and "/../" not in p)
        self.assertTrue(p.endswith(".png"))
        self.assertTrue(bs.icon_path("p", "").endswith("unknown.png"))

    def test_import_logins_only_touches_logins(self):
        import sqlite3
        from cryptography.fernet import Fernet
        from xerm_ui import browser_import as bi
        from test_browser_import import encrypt
        chrome = tempfile.mkdtemp()
        d = os.path.join(chrome, "Default")
        os.makedirs(d)
        key = bi.chrome_key()
        c = sqlite3.connect(os.path.join(d, "Login Data"))
        c.execute("create table logins (origin_url text, username_value text, password_value blob, blacklisted_by_user int)")
        c.execute("insert into logins values ('https://a.example/login','ada',?,0)", (encrypt("pw-1", key, with_hash=False),))
        c.commit()
        c.close()
        bs.save_profiles([{"id": "me", "name": "Me", "email": "", "chrome": "Default"}])
        vault = Fernet.generate_key()
        self.assertEqual(bs.import_logins(chrome, vault_key=vault), {"me": 1})
        self.assertEqual(bs.logins_for("me", "a.example", vault), [("ada", "pw-1")])
        self.assertEqual(bs.history_count("me"), 0)
        with self.assertRaises(RuntimeError):
            bs.import_logins(chrome, vault_key=b"")

    def test_a_login_can_be_added_and_updated(self):
        from cryptography.fernet import Fernet
        key = Fernet.generate_key()
        self.assertTrue(bs.add_login("p", "https://app.example.com/login?next=1", "ada", "one", key))
        self.assertFalse(bs.add_login("p", "https://app.example.com/login", "ada", "one", key))  # nothing changed
        self.assertTrue(bs.add_login("p", "https://app.example.com/", "ada", "two", key))       # a changed password updates it
        self.assertTrue(bs.add_login("p", "https://app.example.com/", "bob", "x", key))
        self.assertEqual(sorted(bs.logins_for("p", "app.example.com", key)), [("ada", "two"), ("bob", "x")])

    def test_tab_groups_round_trip_and_bad_colours_are_replaced(self):
        bs.save_groups("p", {"Work": {"color": "#6fcf97", "collapsed": True}, "Odd": {"color": "javascript:1", "collapsed": False}})
        got = bs.get_groups("p")
        self.assertEqual(list(got), ["Work", "Odd"])
        self.assertEqual(got["Work"], {"color": "#6fcf97", "collapsed": True})
        self.assertEqual(got["Odd"]["color"], bs.GROUP_COLORS[0])
        bs.save_tabs("p", [("A", "https://a.example", "Work"), ("B", "https://b.example")])
        self.assertEqual(bs.get_tabs("p"), [("A", "https://a.example", "Work"), ("B", "https://b.example")])
        self.assertEqual(bs.get_groups("nobody"), {})


if __name__ == "__main__":
    unittest.main()
