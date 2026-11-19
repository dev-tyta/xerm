import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import tasks_logic as tl


class T(unittest.TestCase):
    def test_start_needs_explicit_approve(self):
        self.assertNotIn("task.approve", [op for _, op in tl.actions({"state": "draft"})])
        self.assertIn("task.approve", [op for _, op in tl.actions({"state": "queued"})])
        self.assertEqual(tl.actions({"state": "done"}), [])

    def test_sort_running_first_newest_first(self):
        s = tl.sort_tasks([{"state": "done", "created_at": 1}, {"state": "draft", "created_at": 1},
                           {"state": "draft", "created_at": 5}, {"state": "running", "created_at": 0}])
        self.assertEqual([t["state"] for t in s], ["running", "draft", "draft", "done"])
        self.assertEqual(s[1]["created_at"], 5)

    def test_capacity_line(self):
        self.assertIn("1 more agent at", tl.capacity_line(1))
        self.assertIn("No room", tl.capacity_line(0))


if __name__ == "__main__":
    unittest.main()


class Page(unittest.TestCase):
    TS = [{"state": "queued", "title": "a", "created_at": 1}, {"state": "draft", "title": "b", "created_at": 2},
          {"state": "draft", "title": "c", "created_at": 3}, {"state": "running", "title": "d", "created_at": 0}]

    def test_headline(self):
        self.assertEqual(tl.headline([]), "No tasks yet")
        self.assertEqual(tl.headline(self.TS), "1 running, 1 waiting for your approval, 2 drafts")
        self.assertEqual(tl.headline([{"state": "done"}]), "Nothing is waiting")

    def test_groups_in_order_without_empty_ones(self):
        g = tl.groups(self.TS)
        self.assertEqual([t for t, _ in g], ["Running", "Queued", "Drafts"])
        self.assertEqual([x["title"] for x in g[2][1]], ["c", "b"])

    def test_discard_wording(self):
        self.assertEqual(tl.action_label("Cancel"), "Discard")
        self.assertEqual(tl.action_label("Queue"), "Queue")
