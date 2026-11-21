import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import capture_logic as cl


class Capture(unittest.TestCase):
    def test_paths_never_overwrite(self):
        h = tempfile.mkdtemp()
        p1 = cl.path_for("shot", 1000, h)
        self.assertTrue(p1.endswith(".png") and "/Pictures/xerm-captures/xerm-shot-" in p1)
        os.makedirs(os.path.dirname(p1)); open(p1, "w").close()
        p2 = cl.path_for("shot", 1000, h)
        self.assertNotEqual(p1, p2)
        self.assertTrue(cl.path_for("rec", 1000, h).endswith(".mp4"))

    def test_commands(self):
        self.assertEqual(cl.screenshot_cmd("area", "/o.png"), ["gnome-screenshot", "-a", "-f", "/o.png"])
        self.assertEqual(cl.screenshot_cmd("screen", "/o.png"), ["gnome-screenshot", "-f", "/o.png"])
        c = cl.record_cmd(10, 20, 801, 601, "/o.mp4")
        self.assertIn("800x600", c)
        self.assertIn(":0+10,20", c)
        self.assertEqual(c[-1], "/o.mp4")
        self.assertIn(str(cl.MAX_RECORD_SECONDS), c)

    def test_audio_sources_and_commands(self):
        listing = "35\teffect_input.laptop_eq.monitor\tPipeWire\n54\talsa_output.pci.analog-stereo.monitor\tPipeWire\n55\talsa_input.pci.analog-stereo\tPipeWire\n"
        self.assertEqual(cl.audio_sources(listing), ("alsa_input.pci.analog-stereo", "alsa_output.pci.analog-stereo.monitor"))
        self.assertEqual(cl.audio_sources(""), (None, None))
        silent = cl.record_cmd(0, 0, 100, 100, "/o.mp4")
        self.assertNotIn("pulse", silent)
        one = cl.record_cmd(0, 0, 100, 100, "/o.mp4", audio=["mic"])
        self.assertIn("pulse", one); self.assertIn("1:a", one); self.assertNotIn("amix", " ".join(one))
        two = cl.record_cmd(0, 0, 100, 100, "/o.mp4", audio=["mic", "mon"])
        self.assertIn("amix", " ".join(two)); self.assertEqual(two[-1], "/o.mp4")

    def test_agent_message(self):
        self.assertIn("/s.png", cl.agent_message("/s.png", "the button is cut off"))
        self.assertIn("the button is cut off", cl.agent_message("/s.png", "the button is cut off"))
        self.assertIn("video", cl.agent_message("/r.mp4"))


if __name__ == "__main__":
    unittest.main()
