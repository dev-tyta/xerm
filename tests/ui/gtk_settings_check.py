"""Headless GTK check: the settings window builds, fills from settings.get and saves a changed switch."""
import tempfile
import os
os.environ["XERM_DATA"] = tempfile.mkdtemp()
import os, sys, tempfile, threading
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import app as xapp
from xerm_ui.settings import SettingsDialog

calls = []


class FakeClient:
    def call(self, op, args=None, timeout=10):
        calls.append((op, args))
        if op == "settings.get":
            return {"notify": {"needs_you": True, "done": False}, "reap_minutes": 60, "style": True, "bulk": False,
                    "hours": {"start_hour": 8, "end_hour": 17}, "waka": False,
                    "profile": {"account": "Personal", "signed_in": True, "profile": {"name": "Testys", "email": "t@x.com", "plan": "Subscription"}}}
        return {}


result = {"ok": False}


class A(xapp.App):
    def do_activate(self):
        super().do_activate()
        self.dlg = SettingsDialog(self.win, FakeClient(), lambda: None)
        GLib.timeout_add(500, self.step)

    def step(self):
        d = self.dlg
        filled = d.who.get_text() == "Testys" and d.n_need.get_active() and not d.n_done.get_active() and d.reap.get_active_id() == "60" and d.h_start.get_value_as_int() == 8
        from xerm_ui import browser_store as bs
        bs.save_settings({**bs.settings(), "agents_always": ["claude"], "agents_never": ["gemini"]})
        d._fill_agents()
        labels = [c.get_children()[0].get_text() for c in d._agents_box.get_children()]
        filled = filled and any("claude" in l and "always" in l for l in labels) and any("gemini" in l and "blocked" in l for l in labels)
        d._forget_agent("gemini")
        filled = filled and bs.settings()["agents_never"] == [] and bs.settings()["agents_always"] == ["claude"]
        filled = filled and d.waka_on is not None
        d.n_done.set_active(True)  # a user change must be saved
        GLib.timeout_add(400, lambda: self.done(filled))
        return False

    def done(self, filled):
        saved = ("notify.setting", {"done": True}) in calls
        print("settings filled=%s saved=%s" % (filled, saved))
        result["ok"] = filled and saved
        self.dlg.destroy()
        self.quit()
        return False


a = A(os.path.join(tempfile.mkdtemp(), "none.sock"))
a.run(["xerm-ui"])
sys.exit(0 if result["ok"] else 1)
