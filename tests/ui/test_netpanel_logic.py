import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import netpanel_logic as nl


class Net(unittest.TestCase):
    def test_rates(self):
        self.assertEqual(nl.fmt_rate(0), "0 B/s")
        self.assertEqual(nl.fmt_rate(900), "900 B/s")
        self.assertEqual(nl.fmt_rate(341_000), "341 KB/s")
        self.assertEqual(nl.fmt_rate(2_130_000), "2.1 MB/s")
        self.assertEqual(nl.fmt_rate(-5), "0 B/s")

    def test_mbps(self):
        self.assertEqual(nl.fmt_mbps(94.26), "94.3 Mbps")
        self.assertEqual(nl.fmt_mbps(312.4), "312 Mbps")

    def test_live_text_handles_missing_data(self):
        self.assertEqual(nl.live_text(None), "↓ 0 B/s  ↑ 0 B/s")
        self.assertIn("2.1 MB/s", nl.live_text({"rx_bps": 2_100_000, "tx_bps": 4000}))

    def test_phases(self):
        self.assertEqual(nl.phase_text({"phase": "download"}), "Measuring download…")
        self.assertEqual(nl.phase_text({"phase": "done", "err": "no internet"}), "No internet")
        self.assertEqual(nl.phase_text(None), "Not run yet")
        self.assertTrue(nl.running({"phase": "upload"}))
        self.assertFalse(nl.running({"phase": "done"}))


if __name__ == "__main__":
    unittest.main()
