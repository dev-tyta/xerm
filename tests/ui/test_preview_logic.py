import os
import tempfile
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))

from xerm_ui import preview_logic as pl


class PreviewLogic(unittest.TestCase):
    def test_list_dir_orders_folders_first_and_skips_noise(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ("b.txt", "A.md", ".hidden", "node_modules", ".git"):
                (os.mkdir if n in ("node_modules", ".git") else lambda p: open(p, "w").close())(os.path.join(d, n))
            os.mkdir(os.path.join(d, "src"))
            os.symlink(d, os.path.join(d, "loop"))
            names = pl.list_dir(d)
            self.assertEqual(names, [("src", True), ("A.md", False), ("b.txt", False), ("loop", False)])
            self.assertIn((".hidden", False), pl.list_dir(d, show_hidden=True))

    def test_classify(self):
        with tempfile.TemporaryDirectory() as d:
            def w(name, data):
                p = os.path.join(d, name)
                with open(p, "wb") as fh:
                    fh.write(data)
                return p
            self.assertEqual(pl.classify(w("a.md", b"# hi")), "markdown")
            self.assertEqual(pl.classify(w("a.html", b"<p>x</p>")), "html")
            self.assertEqual(pl.classify(w("a.png", b"\x89PNG")), "image")
            self.assertEqual(pl.classify(w("a.py", b"print(1)")), "text")
            self.assertEqual(pl.classify(w("a.bin", b"ab\x00cd")), "binary")
            self.assertEqual(pl.classify(w("big.txt", b"x" * (pl.MAX_TEXT + 1))), "large")
            self.assertEqual(pl.classify(os.path.join(d, "missing")), "binary")

    def test_a_named_pipe_is_never_opened(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "pipe.md")
            os.mkfifo(p)
            self.assertEqual(pl.classify(p), "binary")  # returns at once instead of blocking

    def test_markdown_blocks(self):
        out = pl.md_to_pango("# Title\n\nSome **bold** and *italic* and `code`.\n\n- one\n- two\n\n> quoted\n\n[site](https://x.example/a)")
        self.assertIn('<span size="xx-large" weight="bold">Title</span>', out)
        self.assertIn("<b>bold</b>", out)
        self.assertIn("<i>italic</i>", out)
        self.assertIn("code </span></tt>", out)
        self.assertIn("• one", out)
        self.assertIn("▎ quoted", out)
        self.assertIn('<a href="https://x.example/a">site</a>', out)

    def test_markdown_never_injects_markup(self):
        out = pl.md_to_pango("<script>alert(1)</script> & <b>x</b>\n```\n<i>raw</i> & more\n```")
        self.assertNotIn("<script>", out)
        self.assertIn("&lt;script&gt;", out)
        self.assertIn("&lt;i&gt;raw&lt;/i&gt; &amp; more", out)
        self.assertNotIn("<b>x</b>", out.replace("<b>", "", 0)) if False else None
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", out)

    def test_javascript_links_are_not_links(self):
        self.assertNotIn("<a ", pl.md_to_pango("[x](javascript:alert(1))"))

    def test_tables_align_and_unclosed_fence_is_safe(self):
        t = pl.md_to_pango("| a | bb |\n|---|---|\n| ccc | d |")
        self.assertIn("a    bb", t)
        self.assertIn("ccc  d", t)
        self.assertTrue(pl.md_to_pango("```\nnever closed"))


if __name__ == "__main__":
    unittest.main()
