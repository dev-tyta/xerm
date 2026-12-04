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


class NoteArgs(unittest.TestCase):
    def test_note_args(self):
        from xerm_ui import tasks_logic as tl
        self.assertIsNone(tl.note_args("   ", "fact", ""))
        self.assertEqual(tl.note_args(" hello ", "warning", "/p"), {"agent": "you", "kind": "warning", "project": "/p", "text": "hello"})
        self.assertEqual(tl.note_args("x", "bogus", None)["kind"], "fact")
        self.assertEqual(tl.note_args("x", "todo", None)["project"], "")


class NewTaskSheet(unittest.TestCase):
    def test_primary_action_and_duplicate(self):
        self.assertEqual(tl.primary_action({"state": "queued"}), ("Approve & start", "task.approve"))
        self.assertEqual(tl.primary_action({"state": "draft"}), ("Queue", "task.queue"))
        self.assertIsNone(tl.primary_action({"state": "done"}))
        self.assertEqual(tl.duplicate_args({"title": "Nightly", "prompt": "p", "project": "/x", "schedule": "every 1d at 02:00"})["title"], "Nightly (copy)")

    def test_validation_says_what_is_missing(self):
        self.assertFalse(tl.valid_new("", "x", "", "")[0])
        self.assertFalse(tl.valid_new("t", " ", "", "")[0])
        self.assertFalse(tl.valid_new("t", "p", None, "")[0])
        self.assertTrue(tl.valid_new("t", "p", None, "every 2h")[0])
        self.assertTrue(tl.valid_new("t", "p", "", "")[0])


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


class Recurring(unittest.TestCase):
    TPL = {"state": "draft", "title": "Nightly", "schedule": "every 1d at 02:00", "next_run": 1795000000, "created_at": 1}

    def test_templates_get_their_own_group_and_only_a_discard_action(self):
        g = tl.groups([self.TPL, {"state": "queued", "title": "one-off", "created_at": 2}])
        self.assertEqual([t for t, _ in g], ["Recurring", "Queued"])
        self.assertEqual([op for _l, op in tl.actions(self.TPL)], ["task.cancel"])

    def test_cancelled_templates_disappear(self):
        self.assertNotIn("Recurring", [t for t, _ in tl.groups([dict(self.TPL, state="cancelled")])])

    def test_detail_text_prefers_the_progress_note_of_a_running_task(self):
        self.assertEqual(tl.detail_text({"state": "running", "progress": "halfway", "project": "/p"}), "halfway")
        self.assertEqual(tl.detail_text({"state": "queued", "progress": "old", "project": "/p"}), "/p")

    def test_next_run_text(self):
        self.assertIn("every 1d at 02:00 \u00b7 next run", tl.next_run_text(self.TPL))
        self.assertEqual(tl.next_run_text({"state": "draft"}), "")