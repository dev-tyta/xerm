import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import git_changes as gc, termtools as tt


class Git(unittest.TestCase):
    def test_parse_status(self):
        out = gc.parse_status("## feat/x...origin/feat/x [ahead 2, behind 1]\n M lib/a.py\nA  new.py\n?? notes.md\nR  old.py -> moved.py\nUU conflict.txt\n D gone.txt\n")
        self.assertEqual((out["branch"], out["ahead"], out["behind"]), ("feat/x", 2, 1))
        self.assertEqual(out["files"], [("M", "lib/a.py"), ("A", "new.py"), ("?", "notes.md"), ("R", "moved.py"), ("U", "conflict.txt"), ("D", "gone.txt")])

    def test_no_repo_is_none(self):
        self.assertIsNone(gc.read(tempfile.mkdtemp()))
        self.assertIsNone(gc.read(""))


class Paste(unittest.TestCase):
    def test_quote_and_uris(self):
        self.assertEqual(tt.quote_paths(["/a b/c.png", "/x"]), "'/a b/c.png' /x")
        self.assertEqual(tt.uris_to_paths(["file:///tmp/a%20b.png", "https://x.test/y"]), ["/tmp/a b.png"])

    def test_prune_keeps_newest(self):
        d = tempfile.mkdtemp()
        for i in range(5):
            p = os.path.join(d, "f%d.png" % i)
            open(p, "w").close()
            os.utime(p, (i, i))
        tt.prune(d, keep=2)
        self.assertEqual(sorted(os.listdir(d)), ["f3.png", "f4.png"])


if __name__ == "__main__":
    unittest.main()
