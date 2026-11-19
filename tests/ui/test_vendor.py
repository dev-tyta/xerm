import hashlib
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import vendor


class Vendor(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.environ["XERM_DATA"] = self.d

    def tearDown(self):
        os.environ.pop("XERM_DATA", None)

    def test_only_a_file_with_the_pinned_hash_is_kept_and_used(self):
        data = b"fake mermaid"
        sha = hashlib.sha256(data).hexdigest()
        self.assertIsNone(vendor.have_mermaid(sha))
        p = vendor.ensure_mermaid(fetch=lambda u: data, sha=sha)
        self.assertEqual(p, vendor.mermaid_path())
        self.assertEqual(open(p, "rb").read(), data)
        self.assertEqual(vendor.have_mermaid(sha), p)
        self.assertEqual(vendor.ensure_mermaid(fetch=lambda u: 1 / 0, sha=sha), p)  # already there: no download

    def test_a_wrong_or_failed_download_leaves_nothing_behind(self):
        sha = hashlib.sha256(b"expected").hexdigest()
        self.assertIsNone(vendor.ensure_mermaid(fetch=lambda u: b"tampered", sha=sha))
        self.assertIsNone(vendor.ensure_mermaid(fetch=lambda u: (_ for _ in ()).throw(OSError("offline")), sha=sha))
        self.assertFalse(os.path.exists(vendor.mermaid_path()))

    def test_a_file_changed_after_download_is_rejected(self):
        data = b"ok"
        sha = hashlib.sha256(data).hexdigest()
        p = vendor.ensure_mermaid(fetch=lambda u: data, sha=sha)
        open(p, "wb").write(b"changed")
        self.assertIsNone(vendor.have_mermaid(sha))

    def test_pinned_values_look_right(self):
        self.assertEqual(len(vendor.SHA256), 64)
        self.assertIn(vendor.VERSION, vendor.URL)


if __name__ == "__main__":
    unittest.main()
