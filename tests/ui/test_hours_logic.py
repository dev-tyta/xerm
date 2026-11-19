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


if __name__ == "__main__":
    unittest.main()
