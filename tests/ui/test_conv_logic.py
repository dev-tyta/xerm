import os, sys, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import conv_logic as cl


class C(unittest.TestCase):
    def test_list_orders_recent_first_and_titles(self):
        rows = cl.list_items([{"sid": "a", "age": 900, "prompt": "old one\nsecond line"}, {"sid": "b", "age": 5, "title": "Fresh", "project": "p"}])
        self.assertEqual([r["sid"] for r in rows], ["b", "a"])
        self.assertEqual(rows[1]["title"], "old one")

    def test_turn_header_and_chips(self):
        now = time.time()
        self.assertTrue(cl.turn_header({"role": "user", "ts": now - 60}, now).startswith("You"))
        self.assertTrue(cl.turn_header({"role": "assistant", "ts": now - 60}, now).startswith("Claude"))
        self.assertEqual(cl.tool_chips({"tools": [{"kind": "read", "label": "read 2 files"}, {"kind": "mcp"}]}), ["read 2 files", "mcp"])

    def test_summary_lines(self):
        s = {"files": [{"path": "/p/a.py", "added": 5, "removed": 3}], "tool_calls": 7, "sub_agents": 1,
             "skills": {"tdd": 2}, "mcp": {"fs": 1}, "open_questions": ["Should I update the docs?"]}
        lines = cl.summary_lines(s)
        self.assertIn(("file", "a.py  +5 −3"), lines)
        self.assertIn(("method", "7 tool calls"), lines)
        self.assertIn(("method", "skill tdd ×2"), lines)
        self.assertIn(("question", "Should I update the docs?"), lines)
        self.assertEqual(cl.summary_lines({})[0], ("meta", "No files changed"))

    def test_hit_items(self):
        h = cl.hit_items([{"sid": "s", "project": "demo", "snippet": "…upload…", "ts": time.time(), "role": "user"}])
        self.assertEqual(h[0]["role"], "You")
        self.assertEqual(cl.hit_items(None), [])


class System(unittest.TestCase):
    def test_background_notices_are_recognised_and_named(self):
        n = {"role": "user", "text": "<task-notification>\n<summary>Background command \"build\" completed</summary></task-notification>"}
        self.assertTrue(cl.is_system(n))
        self.assertIn("completed", cl.system_label(n["text"]))
        self.assertTrue(cl.is_system({"role": "user", "text": "[Request interrupted by user]"}))
        self.assertEqual(cl.system_label("[Request interrupted by user]"), "you interrupted the agent")
        self.assertFalse(cl.is_system({"role": "user", "text": "please fix the build"}))
        self.assertFalse(cl.is_system({"role": "assistant", "text": "<task-notification>"}))


class Markdown(unittest.TestCase):
    def test_markdown_skips_automatic_turns(self):
        turns = [{"role": "user", "text": "Fix it"}, {"role": "assistant", "text": "Done."}, {"role": "user", "text": "<system-reminder>x</system-reminder>"}, {"role": "assistant", "text": " "}]
        md = cl.markdown(turns, "Bug")
        self.assertEqual(md, "# Bug\n\n**You**\n\nFix it\n\n**Agent**\n\nDone.\n")


if __name__ == "__main__":
    unittest.main()