import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))

from xerm_ui import settings_logic as sl


class SettingsLogic(unittest.TestCase):
    def test_profile_lines(self):
        r = {"profile": {"account": "Personal", "signed_in": True, "profile": {"name": "Testys", "email": "t@x.com", "plan": "Subscription"}}}
        self.assertEqual(sl.profile_lines(r), ("Testys", "t@x.com · Personal · Subscription · Signed in"))
        out = sl.profile_lines({"profile": {"account": "Work", "signed_in": False, "reason": "sign in again", "profile": {}}})
        self.assertEqual(out, ("Work", "Work · Sign in again"))
        self.assertEqual(sl.profile_lines({})[0], "Not signed in")

    def test_hours_args_keep_end_after_start_and_other_fields(self):
        base = {"start_hour": 9, "end_hour": 18, "days": [1, 2], "waka_push": True}
        got = sl.hours_args(base, 20, 18)
        self.assertEqual((got["start_hour"], got["end_hour"]), (20, 21))
        self.assertEqual(got["days"], [1, 2])
        self.assertTrue(got["waka_push"])
        self.assertEqual(sl.hours_args(base, -3, 99)["start_hour"], 0)
        self.assertEqual(sl.hours_args(base, 5, 99)["end_hour"], 24)

    def test_texts(self):
        self.assertEqual(sl.hours_text({"start_hour": 8, "end_hour": 17}), "08:00 – 17:00")
        self.assertEqual(sl.waka_text(True), "Connected")
        self.assertIn("xerm waka", sl.waka_text(False))


if __name__ == "__main__":
    unittest.main()
