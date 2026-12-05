import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import browser_pages as bp
from xerm_ui import browser_theme as bt


class Pages(unittest.TestCase):
    def test_classify(self):
        self.assertEqual(bp.classify("Error resolving 'x': Name or service not known"), "dns")
        self.assertEqual(bp.classify("whatever", online=False), "offline")
        self.assertEqual(bp.classify("Connection timed out"), "timeout")
        self.assertEqual(bp.classify("Connection refused"), "refused")
        self.assertEqual(bp.classify("TLS handshake failed"), "tls")
        self.assertEqual(bp.classify("odd"), "other")
        self.assertEqual(bp.classify("odd", dns_ok=False), "dns")

    def test_diagnose_is_bounded_and_uses_the_checks(self):
        d = bp.diagnose("a.example", connect=lambda a, p, t=1: True, resolve=lambda h: "1.2.3.4", resolver=lambda: "9.9.9.9")
        self.assertEqual((d["online"], d["dns"], d["reach"], d["resolver"], d["ip"]), (True, True, True, "9.9.9.9", "1.2.3.4"))
        d = bp.diagnose("a.example", connect=lambda a, p, t=1: False, resolve=lambda h: None, resolver=lambda: "")
        self.assertEqual((d["online"], d["dns"], d["reach"]), (False, False, None))
        import time
        t = time.time()
        d = bp.diagnose("a.example", connect=lambda a, p, t=1: time.sleep(5), resolve=lambda h: None, resolver=lambda: "", budget=0.3)
        self.assertLess(time.time() - t, 1.5)

    def test_dns_failure_names_the_resolver_and_the_checks(self):
        info = bp.build_info("https://clipxt.example.com/", "Error resolving: Name or service not known",
                             {"online": True, "dns": False, "reach": None, "resolver": "192.168.0.1", "ip": ""})
        self.assertEqual(info["kind"], "dns")
        self.assertIn("192.168.0.1", info["lead"])
        self.assertEqual([c[1] for c in info["checks"]], ["ok", "no", "skip"])
        self.assertIn("Failed via 192.168.0.1", info["checks"][1][2])

    def test_a_cancelled_connection_is_explained_as_a_timeout(self):
        self.assertEqual(bp.classify("Operation was cancelled"), "timeout")
        info = bp.build_info("https://clipxt.example.com/", "Operation was cancelled", {"online": True, "dns": True, "reach": False, "ip": "188.114.96.0", "resolver": "192.168.0.1"})
        self.assertEqual(info["kind"], "timeout")
        self.assertIn("188.114.96.0", info["tips"][0])
        self.assertIn("VPN", info["tips"][0])

    def test_offline_wins_over_a_dns_message(self):
        info = bp.build_info("https://a.example/", "Error resolving", {"online": False, "dns": False, "resolver": ""})
        self.assertEqual(info["kind"], "offline")
        self.assertEqual(info["title"], "You're offline")

    def test_error_page_escapes_everything_and_has_the_three_actions(self):
        info = bp.build_info('https://x.example/"><script>alert(1)</script>', "<b>raw</b> Error resolving", {"online": True, "dns": False, "resolver": ""})
        html = bp.error_html("xerm", info)
        self.assertNotIn("<script>alert(1)", html)
        self.assertNotIn("<b>raw</b>", html)
        for word in ("Try again", "Go back", "Open in Chrome", "What xerm checked", "Things to try"):
            self.assertIn(word, html)
        self.assertEqual(html.count("<script>"), 1)  # only xerm's own script
        self.assertNotRegex(html, r"https?://(?!x\.example)[a-z0-9.-]+/[^\"' <]*\.(js|css|png|woff)")  # nothing fetched from the internet

    def test_home_page_lists_pins_and_recent_and_escapes(self):
        html = bp.home_html("xerm", [("Fig<ma>", "https://f.example/a?b=1&c=2")], [("T\"itle", "https://r.example/x", 1000)], {"working": 2, "waiting": 1}, "Brave", now=1050)
        self.assertIn("Search with Brave", html)
        self.assertIn("Fig&lt;ma&gt;", html)
        self.assertIn("https://f.example/a?b=1&amp;c=2", html)
        self.assertIn("2</b> working", html)
        self.assertIn("1</b> needs you", html)
        self.assertIn("just now", html)
        self.assertIn("Pin a site", html)
        self.assertNotIn("<script>alert", html)

    def test_home_page_without_history_or_agents(self):
        html = bp.home_html("daylight", [], [], None)
        self.assertIn("Pages you visit show up here.", html)
        self.assertNotIn('class="agents"', html)
        self.assertIn('color-scheme" content="light"', html)

    def test_home_backgrounds(self):
        self.assertIn("fx-grid", bp.home_html("xerm", [], [], None, bg="grid"))
        self.assertIn("fx-aurora", bp.home_html("xerm", [], [], None, bg="aurora"))
        self.assertNotIn('class="fx', bp.home_html("aurora", [], [], None, bg="none"))
        wall = bp.home_html("xerm", [], [], None, bg="wallpaper", has_image=True)
        self.assertIn('class="wall"', wall)
        self.assertIn("xerm://wallpaper", wall)
        self.assertNotIn('class="wall"', bp.home_html("xerm", [], [], None, bg="wallpaper", has_image=False))  # no image found: plain page

    def test_window_stylesheet_follows_the_theme(self):
        from xerm_ui import style
        for name in bt.THEMES:
            css = style.css_for(name).decode()
            self.assertEqual(css.count("{"), style.CSS.decode().count("{"), name)
            t = bt.THEMES[name]
            if name not in ("xerm", "system"):
                self.assertIn(t["panel"], css, name)
                self.assertIn(t["text"], css, name)
                self.assertNotIn("#151a20", css, name)  # no leftover default panel colour
        fg, bg, cur = style.term_colors("daylight")
        self.assertEqual((fg, bg), (bt.THEMES["daylight"]["text"], bt.THEMES["daylight"]["bg"]))

    def test_every_theme_is_complete_and_readable(self):
        keys = {"scheme", "label", "bg", "panel", "raised", "line", "text", "dim", "faint", "accent", "on_accent", "danger", "ok", "warn", "private"}

        def lum(h):
            r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
            f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
            return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)

        def ratio(a, b):
            x, y = sorted((lum(a), lum(b)), reverse=True)
            return (x + 0.05) / (y + 0.05)
        for name, t in bt.THEMES.items():
            self.assertEqual(set(t) - {"motion"}, keys, name)
            self.assertIn(t.get("motion"), (None, "aurora", "grid"), name)
            self.assertGreaterEqual(ratio(t["text"], t["bg"]), 7, name)
            self.assertGreaterEqual(ratio(t["dim"], t["bg"]), 4.5, name + " dim on bg")
            self.assertGreaterEqual(ratio(t["faint"], t["bg"]), 3.0, name + " faint on bg")
            self.assertGreaterEqual(ratio(t["on_accent"], t["accent"]), 4.5, name + " button")
            self.assertGreaterEqual(ratio(t["danger"], t["bg"]), 3.0, name + " danger")
            if name != "system":  # follows the desktop, so its accent depends on the machine
                self.assertIn(t["accent"].encode(), bt.chrome_css(name))
        self.assertEqual(bt.get("nope"), bt.THEMES["xerm"])
        self.assertEqual(bt.motion_layer("xerm"), ("", ""))
        css, html = bt.motion_layer("aurora")
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("fx-aurora", html)
        self.assertIn("fx-aurora", bp.home_html("aurora", [], [], None))
        self.assertNotIn('class="fx', bp.home_html("xerm", [], [], None))


if __name__ == "__main__":
    unittest.main()
