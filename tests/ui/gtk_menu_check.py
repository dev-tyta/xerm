"""Headless check: the Commands menu has every top-level menu, the Go menu lists the pages, and every command is callable."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib
from xerm_ui import app as xapp, appmenu

result = {"ok": False}


class A(xapp.App):
    def do_activate(self):
        super().do_activate()
        GLib.timeout_add(500, self.step)

    def step(self):
        tree = appmenu.tree(self.win)
        titles = [t for t, _i in tree]
        go = dict(tree)["Go"]
        pages = [i[0] for i in go if i]
        callable_ok = all(callable(i[2]) for _t, items in tree for i in items if i)
        sc = len(appmenu.SHORTCUTS) >= 4 and all(rows for _g, rows in appmenu.SHORTCUTS)
        ok = titles == ["xerm", "File", "Edit", "View", "Go", "Agent", "Help"] and "Board" in pages and "Documents" in pages and callable_ok and sc
        print("menu ok=%s titles=%s pages=%d" % (ok, titles, len(pages)))
        result["ok"] = ok
        self.quit()
        return False


a = A(os.path.join(tempfile.mkdtemp(), "none.sock"))
a.run(["xerm-ui"])
sys.exit(0 if result["ok"] else 1)
