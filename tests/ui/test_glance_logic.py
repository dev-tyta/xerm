import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui.glance import summary


class Glance(unittest.TestCase):
    def test_needs_you_first_and_only_running_agents(self):
        s = [{"sid": "a", "status": "working", "live": True, "age": 5}, {"sid": "b", "status": "waiting", "live": True, "age": 9},
             {"sid": "c", "status": "done", "live": False}, {"sid": "d", "status": "idle", "live": True}]
        needs, work, rows = summary(s)
        self.assertEqual((needs, work, [r["sid"] for r in rows]), (1, 1, ["b", "a"]))
        self.assertEqual(summary(None), (0, 0, []))


if __name__ == "__main__":
    unittest.main()
