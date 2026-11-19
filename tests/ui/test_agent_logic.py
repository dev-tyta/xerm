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

    def test_shortcuts_never_steal_keys_from_text_inputs(self):
        class Widget: pass
        class Entry(Widget): pass
        class SearchEntry(Entry): pass
        class Terminal(Widget): pass          # Vte.Terminal
        class MyTerminal(Terminal): pass      # subclasses count too
        class Button(Widget): pass
        for typing in (Entry(), SearchEntry(), Terminal(), MyTerminal()):
            self.assertFalse(al.shortcuts_active(typing), type(typing).__name__)
        self.assertTrue(al.shortcuts_active(Button()))
        self.assertTrue(al.shortcuts_active(None))


class Feed(unittest.TestCase):
    V = {"sid": "s", "cwd": "/p", "status": "working", "prompt": "fix the bug", "text": "Looking at auth.py now.",
         "now": {"summary": "Edit: auth.py"}, "now_secs": 4, "tool_calls": 12, "age": 3,
         "tasks": [{"subject": "read", "status": "completed"}, {"subject": "fix", "status": "in_progress"}, {"subject": "test", "status": "pending"}],
         "files": ["a.py", "b.py"]}

    def test_feed_has_prompt_text_now_tasks_files_meta(self):
        kinds = [k for k, _ in al.feed_lines(self.V)]
        self.assertEqual(kinds, ["prompt", "text", "now", "task", "task", "task", "file", "file", "meta"])
        lines = dict((k, t) for k, t in al.feed_lines(self.V))
        self.assertIn("Edit: auth.py (4s)", lines["now"])
        self.assertIn("12 tool calls", lines["meta"])

    def test_feed_survives_empty_view(self):
        self.assertEqual([k for k, _ in al.feed_lines({})], ["meta"])

    def test_only_finished_sessions_can_resume(self):
        self.assertFalse(al.can_resume(self.V))
        self.assertTrue(al.can_resume(dict(self.V, status="done")))
        self.assertFalse(al.can_resume(dict(self.V, status="done", cwd="")))


class Strip(unittest.TestCase):
    def test_tmux_prepare_sets_status_off_and_window_size_latest(self):
        cmds = al.tmux_prepare_cmds(["tmux", "attach-session", "-t", "=s1"])
        self.assertIn(["tmux", "set-option", "-t", "=s1", "window-size", "latest"], cmds)
        self.assertIn(["tmux", "set-option", "-t", "=s1", "status", "off"], cmds)
        self.assertEqual(al.tmux_prepare_cmds(["bash"]), [])

    def test_live_strip_shows_status_action_context_cost_limit(self):
        v = {"status": "working", "now": {"summary": "Edit: auth.py"}, "now_secs": 12, "context_pct": 41.5, "cost_usd": 3.25, "age": 3}
        s = dict(al.live_strip(v, {"known": True, "five_hour_pct": 48}))
        self.assertIn("Working", s["status"])
        self.assertIn("Edit · auth.py", s["now"])
        self.assertEqual((s["ctx"], s["cost"], s["usage"]), ("context 42%", "$3.25", "5h 48%"))
        self.assertEqual(al.live_strip(None), [])

    def test_live_strip_falls_back_to_context_tokens(self):
        s = dict(al.live_strip({"status": "done", "method": {"context_tokens": 97000}, "age": 5, "text": "All done."}))
        self.assertEqual(s["ctx"], "context 97k tokens")
        self.assertNotIn("cost", s)


class Bulk(unittest.TestCase):
    ITEMS = [{"sid": "a", "class": "normal", "command": "go test"}, {"sid": "b", "class": "destructive", "command": "rm -rf x"}]

    def test_destructive_never_joins_approve_all(self):
        ok, blocked = al.bulk_split(self.ITEMS)
        self.assertEqual([i["sid"] for i in ok], ["a"])
        self.assertEqual([i["sid"] for i in blocked], ["b"])
        self.assertEqual(al.bulk_split(None), ([], []))

    def test_button_text_only_when_something_waits(self):
        self.assertEqual(al.bulk_button_text(self.ITEMS), "Approve all (2)")
        self.assertEqual(al.bulk_button_text([]), "")

    def test_summary_lists_failures(self):
        s = al.bulk_summary([("p1", True, ""), ("p2", False, "the prompt changed")])
        self.assertEqual(s, "Approved 1. Not sent: p2: the prompt changed")
        self.assertEqual(al.bulk_summary([("p", True, "")]), "Approved 1.")
