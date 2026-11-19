import os
import sys
import threading
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "lib", "sublime"))

# Stub the Sublime API so the module imports outside the editor.
calls = {"set_timeout": []}
sublime = types.ModuleType("sublime")
sublime.set_timeout = lambda fn, ms=0: calls["set_timeout"].append(fn)
sublime.windows = lambda: []
sublime.status_message = lambda m: None
plugin = types.ModuleType("sublime_plugin")
plugin.WindowCommand = object
sys.modules["sublime"] = sublime
sys.modules["sublime_plugin"] = plugin

import xerm_client  # noqa: E402


class FormatTests(unittest.TestCase):
    def test_format_matches_old_dashboard(self):
        reply = {"counts": {"working": 1, "waiting": 2, "done": 3, "idle": 0}}
        self.assertEqual(xerm_client.format_summary(reply), "Agents: ▶1 ⚠2 ✔3")

    def test_down_daemon_shows_xerm_not_running(self):
        self.assertEqual(xerm_client.format_summary(None), "xerm not running")

    def test_limit_warning_is_appended(self):
        reply = {"counts": {"working": 0, "waiting": 0, "done": 1}, "usage": {"known": True, "five_hour_pct": 83.4, "warnings": [{"kind": "prepare-handoff"}]}}
        self.assertIn("83%", xerm_client.format_summary(reply))

    def test_no_limit_text_without_warning(self):
        reply = {"counts": {"working": 0, "waiting": 0, "done": 1}, "usage": {"known": True, "five_hour_pct": 20, "warnings": []}}
        self.assertNotIn("%", xerm_client.format_summary(reply))


class ClientThreadTests(unittest.TestCase):
    def test_client_never_blocks_ui_thread(self):
        """The socket read runs in a worker thread; results reach Sublime only via set_timeout."""
        main = threading.get_ident()
        seen = {}
        done = threading.Event()

        class FakeConn:
            def sendall(self, b):
                seen["sent"] = b

            def makefile(self, *a, **k):
                seen["thread"] = threading.get_ident()
                import io
                return io.StringIO('{"counts":{"working":1,"waiting":0,"done":0,"idle":0}}\n')

            def close(self):
                pass

        got = []

        def on_reply(r):
            got.append(r)
            done.set()

        sub = xerm_client.Subscriber(on_reply, connect=lambda: FakeConn(), backoff=(0.01,))
        sub.start()
        self.assertTrue(done.wait(2), "no reply delivered")
        sub.stop()
        self.assertNotEqual(seen["thread"], main)
        self.assertIn(b"subscribe", seen["sent"])
        self.assertEqual(got[0]["counts"]["working"], 1)

    def test_paint_goes_through_set_timeout(self):
        calls["set_timeout"].clear()
        xerm_client.on_reply({"counts": {"working": 1, "waiting": 0, "done": 0}})
        self.assertEqual(len(calls["set_timeout"]), 1)


if __name__ == "__main__":
    unittest.main()
