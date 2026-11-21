import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import rail_logic as rl

KEYS = ["board", "agent", "tasks", "hub"]


class Rail(unittest.TestCase):
    def test_default_order_and_new_sections_are_appended(self):
        self.assertEqual(rl.arrange(KEYS, [], []), (KEYS, KEYS))
        self.assertEqual(rl.arrange(KEYS, ["hub", "board", "gone"], [])[1], ["hub", "board", "agent", "tasks"])

    def test_hidden_entries_go_but_board_never_does(self):
        shown, seq = rl.arrange(KEYS, [], ["tasks", "board"])
        self.assertEqual(shown, ["board", "agent", "hub"])
        self.assertEqual(seq, KEYS)

    def test_move_clamps(self):
        self.assertEqual(rl.move(KEYS, "hub", -1), ["board", "agent", "hub", "tasks"])
        self.assertEqual(rl.move(KEYS, "board", -5), KEYS)
        self.assertEqual(rl.move(KEYS, "board", 9), ["agent", "tasks", "hub", "board"])
        self.assertEqual(rl.move(KEYS, "nope", 1), KEYS)


class Drop(unittest.TestCase):
    def test_place_moves_among_the_shown_entries(self):
        self.assertEqual(rl.place(["board", "agent", "hub"], ["tasks"], "hub", 0), ["hub", "board", "agent", "tasks"])
        self.assertEqual(rl.place(["board", "agent", "hub"], [], "board", 9), ["agent", "hub", "board"])
        self.assertEqual(rl.place(["board", "agent", "hub"], [], "agent", 1), ["board", "agent", "hub"])


if __name__ == "__main__":
    unittest.main()
