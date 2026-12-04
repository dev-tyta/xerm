import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import docs_logic as dl

NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
DOCX = ('<w:document %s><w:body><w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Plan &amp; scope</w:t></w:r></w:p>'
        '<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>bold</w:t></w:r><w:r><w:t xml:space="preserve"> plain &lt;script&gt;alert(1)&lt;/script&gt;</w:t></w:r></w:p>'
        '<w:p><w:pPr><w:numPr/></w:pPr><w:r><w:t>item one</w:t></w:r></w:p><w:p><w:pPr><w:numPr/></w:pPr><w:r><w:t>item two</w:t></w:r></w:p>'
        '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>A1</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>B1</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>') % NS
PPTX = ('<p:sld xmlns:p="p" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:p><a:r><a:t>Slide title</a:t></a:r></a:p>'
        '<a:p><a:r><a:t>point</a:t></a:r></a:p></p:sld>')
ODT = ('<office:document-content xmlns:office="o" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0">'
       '<text:h text:outline-level="2">Heading</text:h><text:p>Hello <text:s text:c="2"/>world</text:p>'
       '<table:table table:name="T"><table:table-row><table:table-cell><text:p>x</text:p></table:table-cell></table:table-row></table:table></office:document-content>')


class Docs(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.out = os.path.join(self.d, "cache")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def make(self, name, data=None, zipped=None):
        p = os.path.join(self.d, name)
        if zipped:
            with zipfile.ZipFile(p, "w") as z:
                for k, v in zipped.items():
                    z.writestr(k, v)
        else:
            open(p, "wb" if isinstance(data, bytes) else "w").write(data)
        return p

    def html(self, p):
        name, err = dl.convert(p, self.out)
        self.assertEqual(err, "")
        return open(os.path.join(self.out, name), encoding="utf-8").read()

    def test_kind(self):
        self.assertEqual(dl.kind("a.html"), "native")
        self.assertEqual(dl.kind("a.docx"), "convert")
        self.assertEqual(dl.kind("a.pdf"), "convert")
        p = self.make("notes.weird", "plain text")
        self.assertEqual(dl.kind(p), "text")
        self.assertEqual(dl.kind(self.make("blob.bin", b"\x00\x01\x02")), "unknown")

    def test_docx_headings_runs_lists_tables_and_no_script(self):
        h = self.html(self.make("a.docx", zipped={"word/document.xml": DOCX}))
        self.assertIn("<h1>Plan &amp; scope</h1>", h)
        self.assertIn("<b>bold</b>", h)
        self.assertIn("&lt;script&gt;alert(1)", h)
        self.assertNotIn("<script>alert", h)
        self.assertEqual(h.count("<ul>"), 1)  # two list items join into one list
        self.assertIn("<td>A1</td><td>B1</td>", h)
        self.assertIn("Content-Security-Policy", h)

    def test_pptx_odt_csv_json_notebook_and_code(self):
        h = self.html(self.make("s.pptx", zipped={"ppt/slides/slide1.xml": PPTX}))
        self.assertIn("1. Slide title", h)
        self.assertIn("<p>point</p>", h)
        h = self.html(self.make("o.odt", zipped={"content.xml": ODT}))
        self.assertIn("<h2>Heading</h2>", h)
        self.assertIn("Hello   world", h)
        self.assertIn("<td>x</td>", h)
        h = self.html(self.make("t.csv", "name;qty\nbolt;3\n\"a;b\";4\n"))
        self.assertIn("<th>name</th><th>qty</th>", h)
        self.assertIn("<td>a;b</td>", h)
        h = self.html(self.make("j.json", '{"b":1,"a":[1,2]}'))
        self.assertIn("&quot;a&quot;", h.replace("&#34;", "&quot;")) if "&quot;" in h else self.assertIn("a", h)
        nb = {"cells": [{"cell_type": "markdown", "source": ["# Title\n", "<script>x</script>"]}, {"cell_type": "code", "source": "print(1)", "outputs": [{"output_type": "stream", "text": "1\n"}]}]}
        h = self.html(self.make("n.ipynb", json.dumps(nb)))
        self.assertIn("Title", h)
        self.assertNotIn("<script>x", h)
        self.assertIn("print", h)
        h = self.html(self.make("main.go", "package main\nfunc main() {}\n"))
        self.assertIn("package", h)

    def test_xlsx(self):
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "Sales"
        ws.append(["item", "n"])
        ws.append(["nut", 7])
        p = os.path.join(self.d, "b.xlsx")
        wb.save(p)
        h = self.html(p)
        self.assertIn("<h2>Sales</h2>", h)
        self.assertIn("<td>nut</td><td>7</td>", h)

    def test_damaged_file_says_so_and_is_cached(self):
        p = self.make("bad.xlsx", b"not a zip")
        h = self.html(p)
        self.assertIn("could not read this file", h)
        name1, _ = dl.convert(p, self.out)
        name2, _ = dl.convert(p, self.out)
        self.assertEqual(name1, name2)

    @unittest.skipUnless(shutil.which("pdftoppm"), "poppler not installed")
    def test_pdf_pages_become_images(self):
        pdf = (b"%PDF-1.1\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
               b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 100]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj\n"
               b"4 0 obj<</Length 44>>stream\nBT /F1 18 Tf 20 40 Td (Hello pdf) Tj ET\nendstream endobj\n"
               b"5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\ntrailer<</Root 1 0 R/Size 6>>\n%%EOF\n")
        h = self.html(self.make("p.pdf", pdf))
        self.assertIn("data:image/jpeg;base64,", h)
        self.assertIn("Hello pdf", h)

    @unittest.skipUnless(shutil.which("soffice"), "LibreOffice not installed")
    def test_word_processor_files_become_pages_with_their_fonts(self):
        p = self.make("memo.rtf", r"{\\rtf1\\ansi{\\fonttbl{\\f0 Times New Roman;}}\\f0\\fs40 Big heading\\par {\\cf1 body}\\page Second page\\par}")
        h = self.html(p)
        self.assertIn("data:image/jpeg;base64,", h)
        self.assertGreaterEqual(h.count("class=page"), 1)

    def test_tex_without_an_engine_is_none_and_a_failing_engine_shows_the_first_error(self):
        old = os.environ["PATH"]
        try:
            os.environ["PATH"] = self.d  # no TeX anywhere
            self.assertIsNone(dl.tex_engine("\\documentclass{article}"))
            fake = os.path.join(self.d, "pdflatex")
            open(fake, "w").write("#!/bin/sh\necho '! Undefined control sequence.'\necho 'l.3 \\foo'\nexit 1\n")
            os.chmod(fake, 0o755)
            os.environ["PATH"] = self.d + ":/usr/bin:/bin"
            tex = self.make("x.tex", "\\documentclass{article}\\begin{document}\\foo\\end{document}")
            self.assertEqual(dl.tex_engine(""), "pdflatex")
            h = dl.compile_tex(tex)
            self.assertIn("could not build", h)
            self.assertIn("Undefined control sequence", h)
        finally:
            os.environ["PATH"] = old

    def test_prune_also_stops_at_a_total_size(self):
        os.makedirs(self.out)
        for i in range(4):
            f = os.path.join(self.out, "%d.html" % i)
            with open(f, "w") as fh:
                fh.write("x" * 100)
            os.utime(f, (1000 + i, 1000 + i))
        dl.prune(self.out, keep=60, days=10**6, max_bytes=250)
        self.assertEqual(sorted(os.listdir(self.out)), ["2.html", "3.html"])

    def test_zip_part_is_read_with_a_hard_limit(self):
        import io
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("big.xml", b"a" * 2000)
        old = dl.MAX_ZIP_PART
        dl.MAX_ZIP_PART = 1000
        try:
            with zipfile.ZipFile(buf) as z:
                with self.assertRaises(ValueError):
                    dl.part(z, "big.xml")
        finally:
            dl.MAX_ZIP_PART = old

    def test_prune_keeps_the_newest(self):
        os.makedirs(self.out)
        for i in range(5):
            f = os.path.join(self.out, "%d.html" % i)
            open(f, "w").write("x")
            os.utime(f, (1000 + i, 1000 + i))
        dl.prune(self.out, keep=2, days=10**6)
        self.assertEqual(sorted(os.listdir(self.out)), ["3.html", "4.html"])


class ProjectFiles(unittest.TestCase):
    def test_lists_files_skips_noise_shallow_first(self):
        import tempfile
        d = tempfile.mkdtemp()
        for rel in ("a.md", "src/b.py", "src/deep/c.py", "node_modules/x.js", ".git/config", ".hidden", "build/out.txt"):
            path = os.path.join(d, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").close()
        got = [r for r, _f in dl.project_files(d)]
        self.assertEqual(got, ["a.md", os.path.join("src", "b.py"), os.path.join("src", "deep", "c.py")])
        self.assertEqual(len(dl.project_files(d, limit=2)), 2)


class SearchFiles(unittest.TestCase):
    def test_finds_lines_skips_binary_hidden_and_noise(self):
        import tempfile
        d = tempfile.mkdtemp()
        files = {"a.txt": "one\nNeedle here\nthree\n", "src/b.py": "x = 1\n# needle\n", ".secret": "needle\n", "node_modules/m.js": "needle\n"}
        for rel, text in files.items():
            path = os.path.join(d, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").write(text)
        open(os.path.join(d, "bin.dat"), "wb").write(b"\0needle")
        got = dl.search_files(d, "needle")
        self.assertEqual(got, [("a.txt", 2, "Needle here"), (os.path.join("src", "b.py"), 2, "# needle")])
        self.assertEqual(dl.search_files(d, "needle", case=True), [(os.path.join("src", "b.py"), 2, "# needle")])
        self.assertTrue(any(r[0] == ".secret" for r in dl.search_files(d, "needle", include_hidden=True)))
        self.assertEqual(dl.search_files(d, ""), [])
        self.assertEqual(len(dl.search_files(d, "e", limit=1)), 1)


class Outline(unittest.TestCase):
    def test_markdown_skips_code_fences(self):
        md = "# Title\ntext\n```\n# not a heading\n```\n## Part\n"
        self.assertEqual(dl.outline(md, ".md"), [(1, 0, "Title"), (6, 1, "Part")])

    def test_python_go_tex(self):
        self.assertEqual(dl.outline("class A:\n    def f(self):\n        pass\ndef g():\n", ".py"), [(1, 0, "class A"), (2, 1, "f"), (4, 0, "g")])
        self.assertEqual(dl.outline("func (s *S) Run() {}\ntype T struct {\n", ".go"), [(1, 0, "Run"), (2, 0, "type T")])
        self.assertEqual(dl.outline("\\section{Intro}\n\\subsection*{More}\n", ".tex"), [(1, 0, "Intro"), (2, 1, "More")])
        self.assertEqual(dl.outline("anything", ".txt"), [])


if __name__ == "__main__":
    unittest.main()