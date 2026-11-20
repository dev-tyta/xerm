import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import browser_pages as bp
from xerm_ui import browser_vpn as bv


class Vpn(unittest.TestCase):
    def test_proxy_follows_the_connection_and_fails_closed(self):
        on = {"state": "on", "port": 19050}
        self.assertEqual(bv.proxy_for(on, True), "socks5://127.0.0.1:19050")
        self.assertIsNone(bv.proxy_for(on, False))                      # profiles that do not use it keep the system settings
        self.assertEqual(bv.proxy_for({"state": "off"}, True), bv.DEAD)  # down: nothing goes out unprotected
        self.assertEqual(bv.proxy_for({"state": "connecting", "port": 19050}, True), bv.DEAD)
        self.assertEqual(bv.proxy_for(None, True), bv.DEAD)
        self.assertIsNone(bv.proxy_for(None, False))

    def test_descriptions(self):
        self.assertEqual(bv.describe({"state": "off"}), "Off")
        self.assertEqual(bv.describe({"state": "on", "name": "Germany"}), "Connected · Germany")
        self.assertIn("Connecting", bv.describe({"state": "connecting", "name": "Japan"}))
        self.assertIn("timed out", bv.describe({"state": "failed", "err": "timed out"}))

    def test_profile_toggle(self):
        self.assertEqual(bv.toggle_profile(["a"], "b", True), ["a", "b"])
        self.assertEqual(bv.toggle_profile(["a", "b"], "a", False), ["b"])
        self.assertEqual(bv.toggle_profile(["a"], "a", True), ["a"])

    def test_locations_group_real_servers_first(self):
        locs = [{"kind": "tor", "id": "tor:us", "name": "United States"}, {"kind": "wg", "id": "wg:x", "name": "x"}]
        self.assertEqual([h for h, _ in bv.group_locations(locs)], ["Your WireGuard servers", "Tor exit countries"])
        self.assertEqual(bv.group_locations([]), [])

    def test_the_error_page_explains_a_vpn_that_is_down(self):
        info = bp.build_info("https://a.example/", "Could not connect to proxy server 127.0.0.1:9", {"online": True})
        self.assertEqual(info["kind"], "vpn")
        self.assertEqual(info["title"], "The VPN isn't connected")


if __name__ == "__main__":
    unittest.main()
