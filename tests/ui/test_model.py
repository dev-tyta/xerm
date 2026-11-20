import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import model


def view(sid, status, **kw):
    v = {"sid": sid, "agent": "claude", "project": "p-" + sid, "status": status, "age": 5,
         "now": None, "now_secs": 0, "tasks": [], "method": {}}
    v.update(kw)
    return v


class GroupOrder(unittest.TestCase):
    def test_group_order(self):
        rows = [view("a", "done"), view("b", "working"), view("c", "waiting"), view("d", "idle"), view("e", "waiting")]
        groups = model.group_sessions(rows)
        self.assertEqual([g[0] for g in groups], ["Needs you", "Working", "Finished", "Idle"])
        self.assertEqual([v["sid"] for v in groups[0][1]], ["c", "e"])

    def test_empty_groups_are_omitted(self):
        self.assertEqual(model.group_sessions([view("a", "working")])[0][0], "Working")
        self.assertEqual(len(model.group_sessions([view("a", "working")])), 1)

    def test_most_recently_worked_on_comes_first(self):
        g = model.group_sessions([view("old", "done", age=900), view("new", "done", age=5), view("mid", "done", age=60)])
        self.assertEqual([v["sid"] for v in g[0][1]], ["new", "mid", "old"])
        g = model.group_sessions([view("a", "waiting", age=10), view("b", "waiting", age=99)])
        self.assertEqual([v["sid"] for v in g[0][1]], ["a", "b"])

    def test_flat_mode_ignores_status(self):
        s = [view("done-new", "done", age=3), view("work-old", "working", age=500), view("wait-mid", "waiting", age=40)]
        g = model.group_sessions(s, flat=True)
        self.assertEqual([t for t, _ in g], ["Recently worked on"])
        self.assertEqual([v["sid"] for v in g[0][1]], ["done-new", "wait-mid", "work-old"])
        self.assertEqual(model.group_sessions([], flat=True), [])


class RowText(unittest.TestCase):
    def test_row_text_never_color_only(self):
        for st in ("working", "waiting", "done", "idle"):
            t = model.status_text(view("a", st))
            self.assertTrue(t and t[0].isalpha(), st)
            self.assertNotEqual(model.glyph(st), "")
        words = {model.status_text(view("a", s)) for s in ("working", "waiting", "done", "idle")}
        self.assertEqual(len(words), 4)

    def test_waiting_with_pending_tool_names_it(self):
        v = view("a", "waiting", now={"summary": "Bash: rm -rf x", "ts": 1}, now_secs=42)
        self.assertIn("Bash: rm -rf x", model.status_text(v))

    def test_chips_match_mockup_wording(self):
        v = view("a", "working", method={"mode": "plan", "skills": {"tdd": 2, "x": 1}, "mcp": {"fs": {"read": 3}},
                                         "sub_agents": {"Explore": 1}})
        self.assertEqual(model.chips(v), ["plan mode", "2 skills", "1 MCP", "1 sub-agent"])
        self.assertEqual(model.chips(view("a", "idle", method={"mode": "default"})), ["asks first"])
        self.assertEqual(model.chips(view("a", "idle", method={"mode": "bypassPermissions"})), ["auto mode"])

    def test_plan_bar_counts(self):
        v = view("a", "working", tasks=[{"status": "completed"}, {"status": "in_progress"}, {"status": "pending"}])
        self.assertEqual(model.plan_progress(v), (1, 3))
        self.assertEqual(model.plan_progress(view("b", "idle")), (0, 0))

    def test_age_format(self):
        self.assertEqual(model.age_text(5), "5s")
        self.assertEqual(model.age_text(125), "2m")
        self.assertEqual(model.age_text(7300), "2h")


class Usage(unittest.TestCase):
    def test_usage_text_levels(self):
        self.assertEqual(model.usage_text(None), ("", "ok"))
        self.assertEqual(model.usage_text({"known": False}), ("", "ok"))
        txt, lv = model.usage_text({"known": True, "five_hour_pct": 62.4, "five_hour_resets_in": 4800, "eta_seconds": 7200, "rate_per_hour": 10, "seven_day_pct": 41})
        self.assertEqual((txt, lv), ("5h limit 62% \u00b7 resets in 1h 20m \u00b7 full in ~2h 00m \u00b7 7-day 41%", "ok"))
        self.assertTrue(model.usage_text({"known": True, "five_hour_pct": 5, "account": "Work"}, with_account=True)[0].startswith("Work \u00b7 5h limit"))
        self.assertFalse(model.usage_text({"known": True, "five_hour_pct": 5, "account": "Work"})[0].startswith("Work"))
        self.assertEqual(model.usage_text({"known": True, "five_hour_pct": 85})[1], "warn")
        self.assertEqual(model.usage_text({"known": True, "five_hour_pct": 93})[1], "crit")
        self.assertNotIn("full in", model.usage_text({"known": True, "five_hour_pct": 10, "eta_seconds": -1})[0])


if __name__ == "__main__":
    unittest.main()


class Headline(unittest.TestCase):
    def test_headline_counts(self):
        s = [view("a", "waiting"), view("b", "waiting"), view("c", "working"), view("d", "done")]
        self.assertEqual(model.headline(s), "2 agents need you, 1 is working")
        self.assertEqual(model.headline([view("a", "waiting")]), "1 agent needs you")
        self.assertEqual(model.headline([view("a", "waiting"), view("b", "working")]), "1 agent needs you, 1 is working")
        self.assertEqual(model.headline([view("a", "working"), view("b", "working")]), "2 agents are working")
        self.assertEqual(model.headline([view("a", "done")]), "Nothing needs you")
        self.assertEqual(model.headline([]), "No agents yet")

    def test_subtitle(self):
        act = [0] * 66 + [1, 2, 0, 0, 3, 0]  # last 6 slots = last hour
        s = [view("a", "done", activity=act), view("b", "working")]
        self.assertEqual(model.subtitle(s), "1 finished today · 6 tool calls in the last hour")

    def test_background_agents_count_as_working(self):
        v = {"status": "working", "subagents": 2}
        self.assertEqual(model.doing_now(v), ("2 background agents running", ""))
        self.assertEqual(model.doing_now({"status": "working", "subagents": 1})[0], "1 background agent running")
        self.assertEqual(model.doing_now({"status": "working", "subagents": 2, "now": {"summary": "Bash: ls"}}), ("", "Bash \u00b7 ls"))

    def test_doing_now(self):
        w = view("a", "waiting", now={"summary": "Bash: rm -rf x", "ts": 1})
        self.assertEqual(model.doing_now(w), ("Waiting for your approval", "Bash · rm -rf x"))
        k = view("a", "working", now={"summary": "Write: tools/a.py", "ts": 1})
        self.assertEqual(model.doing_now(k), ("", "Write · tools/a.py"))
        d = view("a", "done", text="Updated the page.\nand more")
        self.assertEqual(model.doing_now(d), ("Updated the page.", ""))
        self.assertEqual(model.doing_now(view("a", "idle")), ("No activity yet", ""))

    def test_last_move(self):
        self.assertEqual(model.last_move(view("a", "working", age=3)), "working")
        self.assertEqual(model.last_move(view("a", "done", age=130)), "2m ago")


class OpenCodeChips(unittest.TestCase):
    def test_opencode_rows_name_the_tool_and_model_not_claude_things(self):
        v = {"agent": "opencode", "method": {"model": "deepseek-v4.1-flash-free", "mode": "x"}}
        self.assertEqual(model.chips(v, True), ["OpenCode", "deepseek-v4.1-flash-free", "free"])
