import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import md_render as mr


@unittest.skipUnless(mr.AVAILABLE, "markdown-it is not installed")
class MdRender(unittest.TestCase):
    def page(self, text, **kw):
        return mr.render_page(text, **kw)

    def test_commonmark_and_github_extras(self):
        p = self.page("# Title\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n~~gone~~ and **bold** and *it*\n\n1. one\n2. two\n\n> quote\n")
        for needle in ("<h1 id=\"title\">Title</h1>", "<table>", "<th>a</th>", "<s>gone</s>", "<strong>bold</strong>", "<em>it</em>", "<ol>", "<blockquote>"):
            self.assertIn(needle, p)

    def test_task_lists(self):
        p = self.page("- [ ] todo\n- [x] done\n")
        self.assertIn('<li class="task"><input type="checkbox" disabled> todo', p)
        self.assertIn('<input type="checkbox" disabled checked> done', p)

    def test_headings_get_unique_anchors(self):
        p = self.page("# Same\n\n## Same\n\n## Other thing!\n")
        self.assertIn('id="same"', p)
        self.assertIn('id="same-1"', p)
        self.assertIn('id="other-thing"', p)

    def test_code_is_highlighted_and_labelled(self):
        p = self.page("```python\ndef f():\n    return 1\n```\n")
        self.assertIn('<span class="lang">python</span>', p)
        self.assertIn('class="k"', p)  # a pygments keyword span
        self.assertIn("<pre><code class=\"hl\">", p)

    def test_unknown_language_and_no_language_are_plain_but_escaped(self):
        p = self.page("```\n<b>x</b> & y\n```\n\n```nosuchlang\n<i>\n```\n")
        self.assertIn("&lt;b&gt;x&lt;/b&gt; &amp; y", p)
        self.assertIn("&lt;i&gt;", p)

    def test_raw_html_and_dangerous_links_never_reach_the_page(self):
        p = self.page("<script>alert(1)</script>\n\n<img src=x onerror=alert(1)>\n\n[x](javascript:alert(1))\n")
        body = p.split("<main>")[1]
        self.assertNotIn("<script>alert", body)
        self.assertNotIn("<img src=x", body)
        self.assertNotIn('href="javascript:', body)

    def test_mermaid_blocks_become_diagrams_only_with_the_renderer(self):
        md = "```mermaid\ngraph TD; A-->B;\n```\n"
        self.assertTrue(mr.has_mermaid(md))
        self.assertFalse(mr.has_mermaid("```python\nx\n```"))
        here = os.path.abspath(__file__)
        with_js = self.page(md, mermaid_js=here)
        self.assertIn('<pre class="mermaid">graph TD; A--&gt;B;\n</pre>', with_js)
        self.assertIn('<script src="file://%s">' % here.replace(" ", "%20"), with_js)
        self.assertIn('securityLevel:"strict"', with_js)
        without = self.page(md)
        self.assertNotIn("<script", without)
        self.assertIn("renderer is not available", without)

    def test_paths_with_hash_and_percent_are_escaped_in_urls(self):
        p = self.page("![a](a.png)\n", base_dir="/h/a#b/x%41")
        self.assertIn('<base href="file:///h/a%23b/x%2541/">', p)

    def test_no_script_at_all_when_there_is_no_diagram(self):
        self.assertNotIn("<script", self.page("# hi\n", mermaid_js=os.path.abspath(__file__)))

    def test_front_matter_is_folded_and_escaped(self):
        p = self.page("---\ntitle: <x>\n---\n# Body\n")
        self.assertIn("<details class=\"front\">", p)
        self.assertIn("title: &lt;x&gt;", p)
        self.assertIn("Body</h1>", p)

    def test_relative_images_resolve_against_the_files_folder(self):
        p = self.page("![a](pics/a.png)\n", base_dir="/home/u/proj docs")
        self.assertIn('<base href="file:///home/u/proj%20docs/">', p)
        self.assertIn('<img src="pics/a.png"', p)


if __name__ == "__main__":
    unittest.main()
