import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
os.environ["XERM_DATA"] = tempfile.mkdtemp()
from xerm_ui import browser_store as bs
from xerm_ui.browser_agent import AgentBridge


class Always(unittest.TestCase):
    def bridge(self, answers):
        b = AgentBridge(lambda: None, None, None)
        b.asked = []
        b._ask = lambda agent: (b.asked.append(agent), answers.pop(0))[1]
        return b

    def test_always_allow_is_remembered_across_runs(self):
        b = self.bridge(["always"])
        self.assertTrue(b._permitted("claude"))
        self.assertEqual(bs.settings()["agents_always"], ["claude"])
        again = self.bridge([])  # a new run of xerm: no question
        self.assertTrue(again._permitted("claude"))
        self.assertEqual(again.asked, [])

    def test_once_and_block_are_per_run_and_other_agents_are_still_asked(self):
        b = self.bridge(["once", "no"])
        self.assertTrue(b._permitted("opencode"))
        self.assertTrue(b._permitted("opencode"))  # not asked twice in one run
        self.assertFalse(b._permitted("gemini"))
        self.assertFalse(b._permitted("gemini"))
        self.assertEqual(b.asked, ["opencode", "gemini"])
        self.assertNotIn("opencode", bs.settings()["agents_always"])

    def test_never_allow_blocks_without_asking_until_removed(self):
        b = self.bridge(["never"])
        self.assertFalse(b._permitted("gemini"))
        self.assertEqual(bs.settings()["agents_never"], ["gemini"])
        again = self.bridge([])
        self.assertFalse(again._permitted("gemini"))
        self.assertEqual(again.asked, [])
        cur = bs.settings()
        cur["agents_never"] = []
        bs.save_settings(cur)
        fresh = self.bridge(["once"])  # removed: asked again
        self.assertTrue(fresh._permitted("gemini"))

    def test_settings_keep_only_sane_agent_names(self):
        bs.save_settings({**bs.settings(), "agents_always": ["claude", "", 5, "x" * 90]})
        self.assertEqual(bs.settings()["agents_always"], ["claude", "x" * 40])


if __name__ == "__main__":
    unittest.main()
