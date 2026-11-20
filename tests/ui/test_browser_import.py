import hashlib
import json
import os
import sqlite3
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import browser_import as bi


def encrypt(value, key, host="", with_hash=True):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    raw = (hashlib.sha256(host.encode()).digest() if with_hash else b"") + value.encode()
    pad = 16 - len(raw) % 16
    raw += bytes([pad]) * pad
    enc = Cipher(algorithms.AES(key), modes.CBC(b" " * 16)).encryptor()
    return b"v11" + enc.update(raw) + enc.finalize()


class Import(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.p = os.path.join(self.d, "Default")
        os.makedirs(self.p)

    def test_profiles(self):
        json.dump({"profile": {"info_cache": {"Profile 2": {"name": "Work", "user_name": "w@x.com"}, "Default": {"name": "Me", "user_name": "m@x.com"}, "Gone": {"name": "x"}}}},
                  open(os.path.join(self.d, "Local State"), "w"))
        os.makedirs(os.path.join(self.d, "Profile 2"))
        got = bi.list_profiles(self.d)
        self.assertEqual([p["id"] for p in got], ["Default", "Profile 2"])
        self.assertEqual(got[1]["email"], "w@x.com")

    def test_history_is_converted_from_chromes_clock_and_filtered(self):
        c = sqlite3.connect(os.path.join(self.p, "History"))
        c.execute("create table urls (id integer, url text, title text, visit_count int, last_visit_time int, hidden int)")
        t = (1_800_000_000 + bi.WEBKIT_EPOCH) * 1_000_000
        c.execute("insert into urls values (1,'https://a.example/x','A',3,?,0)", (t,))
        c.execute("insert into urls values (2,'chrome://settings','S',1,?,0)", (t,))
        c.execute("insert into urls values (3,'https://hidden.example','H',1,?,1)", (t,))
        c.commit()
        c.close()
        self.assertEqual(bi.read_history(self.p), [("https://a.example/x", "A", 3, 1_800_000_000)])
        self.assertEqual(os.listdir(tempfile.gettempdir()).count("xerm-chrome-"), 0)

    def test_bookmarks_keep_their_folders(self):
        json.dump({"roots": {"bookmark_bar": {"type": "folder", "name": "Bar", "children": [
            {"type": "url", "name": "One", "url": "https://one.example"},
            {"type": "folder", "name": "Work", "children": [{"type": "url", "name": "Two", "url": "https://two.example"}]}]},
            "other": {"type": "folder", "name": "Other", "children": [{"type": "url", "name": "js", "url": "javascript:1"}]}}}, open(os.path.join(self.p, "Bookmarks"), "w"))
        got = bi.read_bookmarks(self.p)
        self.assertEqual(got, [("One", "https://one.example", "Bar"), ("Two", "https://two.example", "Bar/Work")])

    def test_cookies_are_decrypted_and_expired_ones_skipped(self):
        key = bi.chrome_key(b"secret")
        c = sqlite3.connect(os.path.join(self.p, "Cookies"))
        c.execute("create table meta (key text, value text)")
        c.execute("insert into meta values ('version','24')")
        c.execute("create table cookies (host_key text, name text, value text, encrypted_value blob, path text, is_secure int, is_httponly int, expires_utc int, samesite int)")
        future = (2_000_000_000 + bi.WEBKIT_EPOCH) * 1_000_000
        past = (1_000_000_000 + bi.WEBKIT_EPOCH) * 1_000_000
        c.execute("insert into cookies values ('.a.example','sid','',?, '/',1,1,?,0)", (encrypt("TOKEN-1", key, ".a.example"), future))
        c.execute("insert into cookies values ('.a.example','old','',?, '/',1,1,?,0)", (encrypt("x", key, ".a.example"), past))
        c.execute("insert into cookies values ('b.example','plain','visible',x'', '/',0,0,0,1)")
        c.execute("insert into cookies values ('.c.example','bad','',x'763131deadbeef', '/',0,0,0,0)")
        c.commit()
        c.close()
        got = {x["name"]: x for x in bi.read_cookies(self.p, key)}
        self.assertEqual(set(got), {"sid", "plain"})
        self.assertEqual(got["sid"]["value"], "TOKEN-1")  # the host hash in front was removed
        self.assertTrue(got["sid"]["secure"] and got["sid"]["httponly"])
        self.assertEqual(got["plain"]["expires"], 0)

    def test_saved_logins_are_decrypted(self):
        key = bi.chrome_key(b"secret")
        c = sqlite3.connect(os.path.join(self.p, "Login Data"))
        c.execute("create table logins (origin_url text, username_value text, password_value blob, blacklisted_by_user int)")
        c.execute("insert into logins values ('https://a.example/login','ada',?,0)", (encrypt("pw-1", key, with_hash=False),))
        c.execute("insert into logins values ('https://b.example','',?,0)", (encrypt("nouser", key, with_hash=False),))
        c.execute("insert into logins values ('https://c.example','cy',?,1)", (encrypt("never", key, with_hash=False),))
        c.commit()
        c.close()
        self.assertEqual(bi.read_logins(self.p, key), [{"origin": "https://a.example/login", "user": "ada", "password": "pw-1"}])

    def test_open_tabs_from_a_session_file(self):
        def pickle_nav(tab, idx, url, title):
            u = url.encode()
            body = struct.pack("<i", 0) + struct.pack("<iii", tab, idx, len(u)) + u + b"\0" * ((4 - len(u) % 4) % 4)
            t = title.encode("utf-16-le")
            body += struct.pack("<i", len(title)) + t + b"\0" * ((4 - len(t) % 4) % 4) + b"\0" * 8
            return body

        def cmd(c, body):
            return struct.pack("<HB", len(body) + 1, c) + body
        data = b"SNSS" + struct.pack("<i", 3)
        data += cmd(6, pickle_nav(1, 0, "https://old.example/", "Old")) + cmd(6, pickle_nav(1, 1, "https://meet.google.com/abc", "Meet"))
        data += cmd(7, struct.pack("<ii", 1, 1))
        data += cmd(6, pickle_nav(2, 0, "https://closed.example/", "Closed")) + cmd(16, struct.pack("<iq", 2, 0))
        data += cmd(6, pickle_nav(3, 0, "chrome://newtab/", "New"))
        self.assertEqual(bi.parse_session(data), [("Meet", "https://meet.google.com/abc")])
        self.assertEqual(bi.parse_session(b"nope"), [])


if __name__ == "__main__":
    unittest.main()
