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


class Details(unittest.TestCase):
    V = {"context_pct": 56.4, "cost_usd": 15.77, "mem_mb": 408, "tool_calls": 238, "subagents": 2, "account": "Personal",
         "method": {"mode": "auto", "model": "claude-sonnet-5-5", "skills": {"a": 1, "b": 5},
                    "mcp": {"tawn": {"x": 2, "y": 1}}, "sub_agents": {"general-purpose": 2},
                    "hooks": {"h%d" % i: i for i in range(1, 9)}}}

    def test_glance_has_the_facts_that_matter(self):
        d = al.details(self.V)
        self.assertEqual(d["glance"], [("Context", "56%"), ("Cost", "$15.77"), ("Memory", "408 MB"), ("Tool calls", "238"),
                                        ("Background agents", "2 running"), ("Account", "Personal"), ("Approach", "auto \u00b7 claude-sonnet-5-5")])

    def test_lists_are_ranked_and_cut_to_five(self):
        s = {x["title"]: x for x in al.details(self.V)["sections"]}
        self.assertEqual(s["Skills"]["top"], ["b \u00d75", "a \u00d71"])
        self.assertEqual(s["MCP"]["top"], ["tawn \u00d73"])
        self.assertEqual(len(s["Hooks"]["top"]), 5)
        self.assertEqual(s["Hooks"]["top"][0], "h8 \u00d78")
        self.assertEqual(len(s["Hooks"]["rest"]), 3)
        self.assertEqual(s["Hooks"]["total"], 8)

    def test_empty_session_still_gives_a_structure(self):
        d = al.details({})
        self.assertEqual(d["glance"], [])
        self.assertEqual([x["title"] for x in d["sections"]], ["Skills", "MCP", "Sub-agents", "Hooks"])


class HandOver(unittest.TestCase):
    def test_only_real_finished_claude_conversations_can_be_handed_over(self):
        ok = {"agent": "claude", "status": "done", "cwd": "/p", "sid": "64369ea6-bfa2-4f5b-a7ce-ba6ef03e1bd4"}
        self.assertTrue(al.can_hand_over(ok))
        self.assertFalse(al.can_hand_over(dict(ok, sid="pane:%0")))
        self.assertFalse(al.can_hand_over(dict(ok, sid="agent1")))
        self.assertFalse(al.can_hand_over(dict(ok, status="working")))
        self.assertFalse(al.can_hand_over(dict(ok, agent="opencode", sid="ses_abc12345")))


class NewSessionChoice(unittest.TestCase):
    def test_empty_sessions_offer_the_other_agent(self):
        v = {"sid": "pane:%0", "live": True, "agent": "claude"}
        self.assertTrue(al.is_empty_session(v))
        self.assertEqual(al.other_agents(v), [("opencode", "OpenCode (free)")])
        self.assertEqual(al.other_agents({"agent": "opencode"}), [("claude", "Claude Code")])
        self.assertTrue(al.is_empty_session({"sid": "x", "live": True, "title": "No transcript yet"}))
        self.assertFalse(al.is_empty_session({"sid": "64369ea6-bfa2-4f5b-a7ce-ba6ef03e1bd4", "live": True, "title": "Real work"}))
        self.assertFalse(al.is_empty_session({"sid": "pane:%0", "live": False}))

class QuickAndSwitch(unittest.TestCase):
    def test_prompts_have_text(self):
        self.assertTrue(all(label and text for label, text in al.QUICK_PROMPTS))

    def test_agent_choices_order_and_neighbour(self):
        reply = {"sessions": [{"sid": "a", "project": "A", "status": "working", "live": True, "age": 5}, {"sid": "b", "project": "B", "status": "waiting", "live": True, "age": 9},
                              {"sid": "c", "project": "C", "status": "done", "live": False, "age": 1}]}
        self.assertEqual([s for s, _ in al.agent_choices(reply, "a")], ["b"])  # a is current, c is not live
        self.assertEqual(al.agent_choices(reply, "x")[0][1], "B \u00b7 needs you")
        self.assertEqual(al.neighbour(reply, "a", 1), "b")
        self.assertEqual(al.neighbour(reply, "b", 1), "a")  # wraps
        self.assertIsNone(al.neighbour({"sessions": []}, "a", 1))
