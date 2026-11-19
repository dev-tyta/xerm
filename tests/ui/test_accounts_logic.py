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


if __name__ == "__main__":
    unittest.main()
