import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))

from xerm_ui import toolbox_logic as tl


class ToolboxLogic(unittest.TestCase):
    def test_seconds(self):
        self.assertEqual(tl.seconds(40), "40 ms")
        self.assertEqual(tl.seconds(6100), "6.1 s")

    def test_hook_line_mentions_failures_and_timeouts_only_when_present(self):
        h = {"runs": 12, "total_ms": 38000, "max_ms": 6100}
        self.assertEqual(tl.hook_line(h), "12 runs · 38.0 s total · slowest 6.1 s")
        self.assertIn("3 failed · 1 timed out", tl.hook_line(dict(h, failed=3, timeouts=1)))
        self.assertTrue(tl.hook_line({"runs": 1, "total_ms": 5, "max_ms": 5}).startswith("1 run ·"))

    def test_mcp_line_and_level(self):
        run = {"kind": "stdio", "source": "user", "running": True, "rss_mb": 180}
        self.assertEqual(tl.mcp_line(run), "local process · user · running, 180 MB")
        self.assertEqual(tl.mcp_level(run), "warn")
        self.assertIn("not running", tl.mcp_line({"kind": "stdio", "source": "user"}))
        self.assertEqual(tl.mcp_line({"kind": "http", "source": "user"}), "remote · user")
        self.assertEqual(tl.mcp_level({"kind": "stdio", "running": True, "rss_mb": 20}), "ok")

    def test_summary(self):
        s = tl.summary({"mcp": [{"rss_mb": 100}, {"rss_mb": 50}], "hooks": [{"flag": "slow"}, {}], "plugins": [{"enabled": True}, {"enabled": False}],
                        "skills_total": 40, "skills_unused": 30})
        self.assertEqual(s, "1 plugin on · 40 skills (30 never used) · 150 MB held by running MCP servers · 1 hook flagged")
        self.assertIn("no slow or failing hooks", tl.summary({}))

    def test_plugin_rows(self):
        p = {"name": "ecc", "account": "default", "enabled": True, "skills": 286, "agents": 1, "commands": 0, "hooks": True, "mcp": True}
        self.assertEqual(tl.plugin_line(p), "default \u00b7 286 skills \u00b7 1 agent \u00b7 hooks \u00b7 MCP")
        self.assertEqual(tl.plugin_name(p), "ecc")
        self.assertIn("switched off", tl.plugin_name(dict(p, enabled=False)))
        self.assertEqual(tl.plugin_level(dict(p, enabled=False)), "faint")

    def test_hook_and_skill_rows(self):
        self.assertEqual(tl.hook_name({"name": "a.sh", "source": "plugin x", "flag": "slow"}), "a.sh  \u00b7  plugin x  \u00b7  slow")
        self.assertEqual(tl.hook_detail({"runs": 0}), "no runs in the recent sessions")
        self.assertEqual(tl.skill_detail({"uses": 3}), "3 uses")
        self.assertEqual(tl.skill_detail({"uses": 3, "last_used": 1000}, now=1000 + 7300), "3 uses \u00b7 last 2h ago")
        self.assertEqual(tl.ago(100, now=130), "just now")
        self.assertEqual(tl.skill_detail({"uses": 0, "installed": True}), "installed, never used")
        self.assertEqual(tl.skill_detail({"uses": 1, "installed": False}), "1 use")


if __name__ == "__main__":
    unittest.main()
