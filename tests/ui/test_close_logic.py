import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))

from xerm_ui import close_logic as cl


class CloseLogic(unittest.TestCase):
    def test_idle_button(self):
        self.assertEqual(cl.idle_button_text(None), "")
        self.assertEqual(cl.idle_button_text({"sessions": []}), "")
        self.assertEqual(cl.idle_button_text({"sessions": [{}, {}], "mem_mb": 640}), "Close idle (2 · 640 MB)")
        self.assertEqual(cl.idle_button_text({"sessions": [{}], "mem_mb": 0}), "Close idle (1)")

    def test_only_live_sessions_can_be_closed(self):
        self.assertTrue(cl.can_close({"live": True}))
        self.assertFalse(cl.can_close({"status": "done"}))

    def test_confirmation_wording_warns_for_working_sessions(self):
        self.assertEqual(cl.close_label({"status": "done"}, False), "Close")
        self.assertEqual(cl.close_label({"status": "done"}, True), "Sure?")
        self.assertEqual(cl.close_label({"status": "working"}, True), "Stop it?")

    def test_tooltip_mentions_memory_and_resume(self):
        t = cl.close_tooltip({"mem_mb": 300})
        self.assertIn("300 MB", t)
        self.assertIn("resumed", t)

    def test_reap_choices(self):
        self.assertEqual(cl.reap_active_id(120), "120")
        self.assertEqual(cl.reap_active_id(7), "0")
        self.assertIn("2 hours", cl.reap_tooltip(120))
        self.assertIn("left running", cl.reap_tooltip(0))


if __name__ == "__main__":
    unittest.main()
