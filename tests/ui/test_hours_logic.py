import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import hours_logic as hl

WEEK = {"agent_minutes": 380, "outside_minutes": 260, "projects": {"a": 300, "b": 80}}


class H(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(hl.hm(125), "2 h 05 m")
        self.assertEqual(hl.hours_label(258), "4.3h")

    def test_compact(self):
        self.assertEqual(hl.compact(630), "10 h 30 m")
        self.assertEqual(hl.compact(30), "30 m")
        self.assertEqual(hl.compact(120), "2 h")
        self.assertEqual(hl.compact(0), "0 m")

    def test_headline(self):
        self.assertEqual(hl.headline({"agent_minutes": 0, "outside_minutes": 0}), "No agent time recorded this week yet")
        self.assertIn("this week", hl.headline(WEEK))
        self.assertIn("outside your hours", hl.headline(WEEK))

    def test_subtitle_mon_to_fri(self):
        s = hl.subtitle({"days": [1, 2, 3, 4, 5], "start_hour": 9, "end_hour": 18}, 90)
        self.assertIn("Mon to Fri, 09:00 to 18:00", s)
        self.assertIn("1 h 30 m", s)

    def test_table_shares_and_order(self):
        self.assertEqual(hl.table(WEEK), [("a", 300, 79), ("b", 80, 21)])

    def test_colors_stable_by_size(self):
        c = hl.colors({"a": 1, "b": 9})
        self.assertEqual(c["b"], hl.PALETTE[0])
        self.assertEqual(c["a"], hl.PALETTE[1])

    def test_segments_biggest_first(self):
        self.assertEqual(hl.bar_segments({"projects": {"x": 10, "y": 50}}, {}), [("y", 50), ("x", 10)])


W2 = {"days": [{"date": "2026-11-16", "projects": {"a": 60, "b": 30}, "total": 90}] + [
    {"date": "2026-11-%02d" % (17 + i), "projects": {}, "total": 0} for i in range(6)]}


class Hover(unittest.TestCase):
    def test_rects_stack_and_scale(self):
        rects = hl.bar_rects(W2, 700, 250)
        self.assertEqual([r[1] for r in rects], ["a", "b"])
        self.assertAlmostEqual(rects[0][5] / rects[1][5], 2.0, places=3)  # 60 vs 30 minutes
        self.assertAlmostEqual(rects[0][3] + rects[0][5], 250 - hl.BOTTOM, places=3)  # biggest sits on the baseline

    def test_hit_test_segment_column_and_outside(self):
        rects = hl.bar_rects(W2, 700, 250)
        _, _, x, y, w, h = rects[0]
        self.assertEqual(hl.hit_test(W2, 700, 250, x + w / 2, y + h / 2), (0, "a"))
        self.assertEqual(hl.hit_test(W2, 700, 250, 50, 30), (0, None))  # same column, empty space above the bar
        self.assertEqual(hl.hit_test(W2, 700, 250, 350, 100), (3, None))
        self.assertIsNone(hl.hit_test(W2, 700, 250, -5, 10))

    def test_tooltips(self):
        self.assertEqual(hl.tooltip(W2, (0, "a")), "Mon 11-16\na: 1 h 00 m")
        self.assertIn("1 h 30 m", hl.tooltip(W2, (0, None)))
        self.assertIn("No agent time", hl.tooltip(W2, (3, None)))
        self.assertEqual(hl.tooltip(W2, None), "")

    def test_leaderboard_rows_sorted(self):
        rows = hl.leaderboard_rows({"rows": [{"rank": 2, "name": "bob", "seconds": 3600, "daily_avg": 600},
                                             {"rank": 1, "name": "Ada", "seconds": 7380, "daily_avg": 1200}]})
        self.assertEqual(rows[0], (1, "Ada", "2 h 3 m", "20 m"))
        self.assertEqual(rows[1][1], "bob")

    def test_ease_out_bounds(self):
        self.assertEqual(hl.ease_out(0), 0)
        self.assertEqual(hl.ease_out(2), 1)
        self.assertGreater(hl.ease_out(0.5), 0.5)


class CleanToday(unittest.TestCase):
    def test_null_projects_and_helper_sessions_are_dropped(self):
        got = hl.clean_today({"xerm": [[540, 650]], "idle": None, "empty": [], "remember-summarizer-cwd-ab": [[1, 2]]})
        self.assertEqual(got, {"xerm": [(540, 650)]})
        self.assertEqual(hl.timeline_range(got, [], {"start_hour": 9}), (360, 1440))
        self.assertEqual(hl.clean_today(None), {})


class TodayLine(unittest.TestCase):
    def test_line(self):
        self.assertEqual(hl.today_line({"a": [[0, 90]], "b": None}, [[10, 40]]), "Today: 1 h 30 m of agent work  \u00b7  30 m hands-on")
        self.assertEqual(hl.today_line({}, []), "Today: no agent work yet")


class Summaries(unittest.TestCase):
    WEEK = {"agent_minutes": 150, "outside_minutes": 30, "projects": {"xerm": 120, "clipxt": 30},
            "days": [{"projects": {}, "total": 0}, {"projects": {"xerm": 120, "clipxt": 30}, "total": 150}]}

    def test_stats_csv_summary(self):
        st = dict(hl.stats(self.WEEK, 45))
        self.assertEqual(st["Agent time"], "2 h 30 m")
        self.assertEqual(st["Busiest day"], "Tue \u00b7 2 h 30 m")
        self.assertEqual(st["Days with agent work"], "1 of 7")
        rows = hl.csv_text(self.WEEK).strip().splitlines()
        self.assertEqual(rows, ["Day,Project,Minutes", "Tue,xerm,120", "Tue,clipxt,30"])
        s = hl.summary_text(self.WEEK, 45)
        self.assertIn("xerm: 2 h (80%)", s)
        self.assertIn("Outside working hours: 30 m", s)


if __name__ == "__main__":
    unittest.main()


class Timeline(unittest.TestCase):
    S = {"start_hour": 9, "end_hour": 18}

    def test_range_defaults_to_six_to_midnight(self):
        self.assertEqual(hl.timeline_range({}, [], self.S), (360, 1440))

    def test_range_grows_for_early_activity_and_rounds_to_the_hour(self):
        self.assertEqual(hl.timeline_range({"p": [[200, 260]]}, [], self.S)[0], 180)   # 03:20 -> 03:00
        self.assertEqual(hl.timeline_range({}, [[130, 150]], self.S)[0], 120)
        self.assertEqual(hl.timeline_range({}, [], {"start_hour": 4}) [0], 240)

    def test_now_minute_is_wall_clock(self):
        import time
        t = time.mktime((2026, 11, 19, 9, 47, 0, 0, 0, -1))
        self.assertEqual(hl.now_minute(t), 9 * 60 + 47)


class CleanWeek(unittest.TestCase):
    def test_helper_sessions_are_dropped_and_totals_follow(self):
        w = {"days": [{"date": "d", "projects": {"xerm": 60, "remember-summarizer-cwd-abc": 30}, "total": 90}],
             "projects": {"xerm": 60, "remember-summarizer-cwd-abc": 30}, "agent_minutes": 90}
        c = hl.clean_week(w)
        self.assertEqual(c["projects"], {"xerm": 60})
        self.assertEqual(c["days"][0]["total"], 60)
        self.assertEqual(c["agent_minutes"], 60)
        self.assertEqual(w["agent_minutes"], 90)  # the original is untouched

    def test_legend_names_biggest_first_with_a_count_of_the_rest(self):
        cmap = {"a": "#1", "b": "#2", "c": "#3"}
        self.assertEqual(hl.legend_names(cmap, {"a": 5, "b": 50, "c": 20}, limit=2), (["b", "c"], 1))