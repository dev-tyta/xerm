import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui.client import Client


class Retry(unittest.TestCase):
    def make(self, fails):
        c = Client("/nonexistent.sock", lambda r: None, lambda s: None)
        calls = []

        def fake(op, args, timeout):
            calls.append((op, timeout))
            if len(calls) <= fails:
                raise RuntimeError("xerm took too long to answer (the daemon may be busy)")
            return {"ok": True}
        c._call = fake
        return c, calls

    def test_a_slow_read_is_tried_once_more_with_more_time(self):
        c, calls = self.make(1)
        self.assertEqual(c.call("history.list", {}, timeout=10), {"ok": True})
        self.assertEqual(calls, [("history.list", 10), ("history.list", 20)])

    def test_a_write_is_never_repeated(self):
        c, calls = self.make(1)
        with self.assertRaises(RuntimeError):
            c.call("agent.start", {}, timeout=10)
        self.assertEqual(len(calls), 1)

    def test_other_errors_are_not_retried(self):
        c = Client("/nonexistent.sock", lambda r: None, lambda s: None)
        n = []
        c._call = lambda op, args, timeout: (n.append(1), (_ for _ in ()).throw(RuntimeError("daemon not reachable")))[1]
        with self.assertRaises(RuntimeError):
            c.call("history.list", {})
        self.assertEqual(len(n), 1)


if __name__ == "__main__":
    unittest.main()
