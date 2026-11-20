import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import hub_logic as hl


class HubLogic(unittest.TestCase):
    def test_ago(self):
        self.assertEqual(hl.ago(0), "never")
        self.assertEqual(hl.ago(1000, now=1005), "just now")
        self.assertEqual(hl.ago(1000, now=1000 + 7300), "2h ago")

    def test_headline_counts_and_flags(self):
        r = {"tools": [{"calls": 3}, {"calls": 1}], "clients": [{}], "memory": {"notes": 1, "projects": 1}, "problems": ["x"]}
        self.assertEqual(hl.headline(r), "4 tool calls since start · 1 client · 1 shared note in 1 project · 1 thing to look at")
        self.assertIn("all good", hl.headline({"problems": []}))

    def test_tool_rows(self):
        self.assertEqual(hl.tool_row({"name": "recall"})[1:], ("not used yet", "faint"))
        ok = hl.tool_row({"name": "recall", "calls": 2, "errors": 0, "avg_ms": 20, "last_ts": 1000}, now=1005)
        self.assertEqual(ok, ("recall", "2 calls · 20 ms avg · last just now", "ok"))
        bad = hl.tool_row({"name": "x", "calls": 3, "errors": 2, "avg_ms": 5, "last_ts": 1000}, now=1005)
        self.assertEqual(bad[2], "warn")
        self.assertIn("2 failed", bad[1])

    def test_call_and_client_rows(self):
        c = {"tool": "recall", "agent": "opencode", "project": "/home/u/app", "ts": 1000, "ms": 12, "ok": True}
        self.assertEqual(hl.call_row(c, now=1005), ("recall · opencode · app", "just now · 12 ms", "ok"))
        bad = hl.call_row(dict(c, ok=False, err="daemon not running"), now=1005)
        self.assertEqual(bad[2], "warn")
        self.assertTrue(bad[1].endswith("failed"))
        self.assertEqual(hl.call_error(dict(c, ok=False, err="daemon not running")), "daemon not running")  # in full, below the call
        self.assertEqual(hl.call_error(c), "")
        self.assertEqual(hl.client_row({"agent": "claude", "project": "/p/x", "calls": 1, "last_ts": 1000}, now=1005), ("claude in x", "1 call · last just now"))


    def test_a_note_is_shown_in_full_with_who_where_and_when(self):
        long = "x" * 900
        text, _m, _c, meta = hl.note_row({"text": long, "kind": "decision", "agent": "opencode", "project": "/p/app", "ts": 1000}, now=1005)
        self.assertEqual(text, long)  # never cut
        self.assertEqual(meta, "decision \u00b7 opencode \u00b7 app \u00b7 just now")
        self.assertIn("everywhere", hl.note_row({"text": "t", "kind": "fact", "agent": "a", "ts": 1}, now=2)[3])


if __name__ == "__main__":
    unittest.main()
