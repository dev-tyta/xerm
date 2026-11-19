import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import agent_logic as al


class AgentLogic(unittest.TestCase):
    def test_unmanaged_agent_is_read_only(self):
        self.assertEqual(al.terminal_plan({}, "s1"), {"mode": "readonly", "argv": None})
        self.assertEqual(al.terminal_plan({"s1": {"tmux": ""}}, "s1")["mode"], "readonly")

    def test_managed_agent_attaches_to_its_tmux_session(self):
        p = al.terminal_plan({"s1": {"tmux": "sub-claude-x-1", "pid": 5}}, "s1")
        self.assertEqual(p["mode"], "attach")
        self.assertEqual(p["argv"], ["tmux", "attach-session", "-t", "=sub-claude-x-1"])

    def test_approve_button_only_with_prompt(self):
        self.assertFalse(al.show_approve(None))
        self.assertFalse(al.show_approve({"OK": False}))
        self.assertTrue(al.show_approve({"OK": True, "Class": 0, "Prompt": {"Command": "go test"}}))

    def test_destructive_prompt_labelled_and_not_bulk(self):
        ins = {"OK": True, "Class": 1, "Reason": "recursive or forced delete", "Prompt": {"Command": "rm -rf x"}}
        self.assertTrue(al.is_destructive(ins))
        self.assertIn("recursive", al.approve_label(ins))
        self.assertFalse(al.is_destructive({"OK": True, "Class": 0}))

    def test_send_text_validation(self):
        self.assertFalse(al.can_send("  "))
        self.assertTrue(al.can_send("use branch x"))


if __name__ == "__main__":
    unittest.main()
