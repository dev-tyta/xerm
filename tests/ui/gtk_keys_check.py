"""Headless GTK check (run under Xvfb): digits typed while the terminal has focus must reach the
terminal, not switch screens. Exits 0 on success, 1 on failure."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk
from xerm_ui import app as xapp

out = os.path.join(tempfile.mkdtemp(), "typed")
result = {"ok": False}


def key(win, keyval, widget):
    ev = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
    ev.window = widget.get_window()
    ev.keyval = keyval
    ev.send_event = True
    ev.time = Gdk.CURRENT_TIME
    keymap = Gdk.Keymap.get_for_display(Gdk.Display.get_default())
    ok, keys = keymap.get_entries_for_keyval(keyval)
    ev.hardware_keycode = keys[0].keycode if ok and keys else 0
    ev.set_device(Gdk.Display.get_default().get_default_seat().get_keyboard())
    Gtk.main_do_event(ev)


class A(xapp.App):
    def do_activate(self):
        super().do_activate()
        w = self.win
        w.buttons["agent"].set_active(True)
        w.agent._attach({"mode": "attach", "argv": ["sh", "-c", "IFS= read x; printf '%%s' \"$x\" > '%s'; sleep 2" % out]})
        GLib.timeout_add(800, lambda: self.step(w))

    def step(self, w):
        term = w.agent._term
        term.grab_focus()
        before = w.stack.get_visible_child_name()
        for kv in (Gdk.KEY_1, Gdk.KEY_2, Gdk.KEY_3, Gdk.KEY_4, Gdk.KEY_slash, Gdk.KEY_Return):
            key(w, kv, term)
        GLib.timeout_add(1200, lambda: self.done(w, before))
        return False

    def done(self, w, before):
        typed = open(out).read() if os.path.exists(out) else None
        stayed = w.stack.get_visible_child_name() == before == "agent"
        print("typed=%r stayed_on_agent=%s" % (typed, stayed))
        result["ok"] = typed == "1234/" and stayed
        self.quit()
        return False


a = A(os.path.join(tempfile.mkdtemp(), "none.sock"))
a.run(["xerm-ui"])
sys.exit(0 if result["ok"] else 1)
