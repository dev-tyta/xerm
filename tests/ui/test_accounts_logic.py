import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import accounts_logic as al
from xerm_ui import model


class A(unittest.TestCase):
    def test_status_words(self):
        self.assertEqual(al.status_text({"signed_in": True}), "Signed in")
        self.assertEqual(al.status_text({"signed_in": False, "reason": "sign in again"}), "Sign in again")
        self.assertEqual(al.status_text({"signed_in": False, "reason": "not signed in"}), "Not signed in")

    def test_chip_only_when_several_accounts_in_use(self):
        self.assertFalse(al.show_account_chip([{"account": "Default"}, {"account": ""}]))
        self.assertTrue(al.show_account_chip([{"account": "Default"}, {"account": "Work"}]))
        self.assertEqual(al.account_chip({}), "Default")

    def test_choices_put_the_sessions_own_account_first_and_flag_unsigned(self):
        accts = [{"id": "default", "name": "Default", "signed_in": True}, {"id": "work", "name": "Work", "signed_in": False}]
        self.assertEqual(al.choices(accts, "Work")[0][0], "work")
        self.assertIn("sign in first", al.choices(accts)[1][1])

    def test_warning_text(self):
        self.assertIn("needs you to sign in", al.warn_text({"name": "Work", "signed_in": False}))
        self.assertEqual(al.warn_text({"name": "Work", "signed_in": True}), "")

    def test_model_chips_include_account_when_asked(self):
        v = {"method": {"mode": "default"}, "account": "Work"}
        self.assertEqual(model.chips(v, show_account=True)[0], "Work")
        self.assertNotIn("Work", model.chips(v))


    def test_usage_line(self):
        txt, lv, frac = al.usage_line({"known": True, "five_hour_pct": 48.4, "five_hour_resets_in": 4140, "seven_day_pct": 81})
        self.assertEqual(txt, "5h 48% \u00b7 resets in 1h 09m \u00b7 7-day 81%")
        self.assertEqual(lv, "ok")
        self.assertAlmostEqual(frac, 0.484, places=2)
        self.assertEqual(al.usage_line({"known": True, "five_hour_pct": 92})[1], "crit")
        self.assertIn("No usage", al.usage_line(None)[0])
        self.assertEqual(al.usage_line({"known": True, "five_hour_pct": 250})[2], 1.0)


if __name__ == "__main__":
    unittest.main()


class Switcher(unittest.TestCase):
    A = [{"id": "default", "name": "Default", "active": True, "signed_in": True},
         {"id": "work", "name": "Work", "active": False, "signed_in": True},
         {"id": "old", "name": "Old", "active": False, "signed_in": False}]

    def test_items_show_usage_and_flags(self):
        items = al.switcher_items(self.A, {"Default": {"known": True, "five_hour_pct": 76.2}})
        self.assertEqual(items[0], ("default", "Default 76%", True, True))
        self.assertEqual(items[1][1], "Work")
        self.assertFalse(items[2][3])

    def test_suggestion_only_when_active_is_nearly_out_and_another_has_room(self):
        hot = {"Default": {"known": True, "five_hour_pct": 92}, "Work": {"known": True, "five_hour_pct": 12}}
        s = al.limit_suggestion(self.A, hot)
        self.assertEqual(s["to_id"], "work")
        self.assertIn("92%", s["text"])
        self.assertIn("Work (12% used)", s["text"])
        self.assertIsNone(al.limit_suggestion(self.A, {"Default": {"known": True, "five_hour_pct": 70}}))
        self.assertIsNone(al.limit_suggestion(self.A, {}))
        full = {"Default": {"known": True, "five_hour_pct": 95}, "Work": {"known": True, "five_hour_pct": 85}}
        self.assertIsNone(al.limit_suggestion(self.A, full))  # nowhere better to go
        self.assertIsNone(al.limit_suggestion([dict(self.A[0]), dict(self.A[2])], hot))  # only an unsigned account left


class LimitUsedUp(unittest.TestCase):
    A = [{"id": "d", "name": "Default", "active": True, "signed_in": True}, {"id": "p", "name": "Personal", "signed_in": True}]

    def test_offered_only_when_every_account_is_out_of_room(self):
        use = {"Default": {"known": True, "five_hour_pct": 97, "five_hour_resets_in": 3900}, "Personal": {"known": True, "five_hour_pct": 91}}
        got = al.limit_used_up(self.A, use)
        self.assertIn("Default has used its 5-hour limit. It resets in 1h 05m.", got["text"])
        self.assertIn("OpenCode (free)", got["text"])
        use["Personal"]["five_hour_pct"] = 20  # another account has room: the account switch is the better offer
        self.assertIsNone(al.limit_used_up(self.A, use))
        use = {"Default": {"known": True, "five_hour_pct": 80}}
        self.assertIsNone(al.limit_used_up(self.A, use))
        self.assertIsNone(al.limit_used_up([], use))
