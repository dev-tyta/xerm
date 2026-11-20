"""Headless GTK check: very long top-bar text must not widen the window past its normal size."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import app as xapp

r = {}


class A(xapp.App):
    def do_activate(self):
        super().do_activate()
        w = self.win
        r["before"] = w.get_preferred_width()[0]
        long = "Slowing the PC: " + "post-tool-hook.sh holds 1156 MB; only 2787 MB free " * 12
        w.sysline.set_text(long)
        w.usage.set_text("Personal 5h limit 71% resets in 25m 7-day 91% " * 8)
        w.banner_text.set_text("Personal is close to its limit " * 30)
        GLib.timeout_add(500, self.done)

    def done(self):
        w = self.win
        after = w.get_preferred_width()[0]
        mx = w.get_screen().get_monitor_workarea(0).width
        ok = after <= r["before"] + 60 and after <= mx
        print("size ok=%s before=%d after=%d screen=%d" % (ok, r["before"], after, mx))
        r["ok"] = ok
        self.quit()
        return False


a = A(os.path.join(tempfile.mkdtemp(), "none.sock"))
a.run(["xerm-ui"])
sys.exit(0 if r.get("ok") else 1)
