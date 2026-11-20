import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import browser_extras as ex


class Extras(unittest.TestCase):
    def test_block_rules_are_valid_third_party_only_and_leave_sign_in_alone(self):
        rules = json.loads(ex.filter_rules())
        self.assertGreater(len(rules), 30)
        blocks = [r for r in rules if r["action"]["type"] == "block"]
        self.assertTrue(all(r["trigger"]["load-type"] == ["third-party"] for r in blocks))  # a site's own requests are never blocked
        import re
        urls = " ".join(r["trigger"]["url-filter"] for r in blocks)
        for must_work in ("accounts.google.com", "figma.com", "meet.google.com", "github.com", "stripe.com", "zoom.us"):
            self.assertFalse(any(re.search(r["trigger"]["url-filter"], "https://%s/x" % must_work) for r in blocks), must_work)
        self.assertTrue(any(re.search(r["trigger"]["url-filter"], "https://stats.doubleclick.net/x") for r in blocks))
        self.assertIn("css-display-none", json.dumps(rules))
        self.assertIn("doubleclick", urls)

    def test_reader_page_escapes_and_keeps_the_article(self):
        art = {"title": "A <b>title</b>", "site": "x.example", "url": "https://x.example/a?b=1&c=2", "html": "<p>Body</p>", "minutes": 3}
        page = ex.reader_page(art, ":root{--bg:#000}", "dark")
        self.assertIn("A &lt;b&gt;title&lt;/b&gt;", page)
        self.assertIn("<p>Body</p>", page)
        self.assertIn("3 min read", page)
        self.assertIn("b=1&amp;c=2", page)

    def test_task_prompt_includes_what_the_user_selected(self):
        p = ex.task_prompt("Fix the layout bug described here", "Issue 12", "https://g.example/12", "the header overlaps on mobile", "Header overlaps...")
        for s in ("Fix the layout bug", "https://g.example/12", "the header overlaps on mobile", "browser_open"):
            self.assertIn(s, p)
        self.assertIn("Look at this page", ex.task_prompt("", "T", "u", "", ""))


if __name__ == "__main__":
    unittest.main()
