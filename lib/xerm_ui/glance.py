"""Glance: a small always-on-top window that shows how many agents need you or are working, and lets you jump to them.
It reads what the main window already has, so it costs nothing extra."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from .board import label

ICON = {"waiting": "⚠", "working": "●", "done": "✓", "idle": "–"}


def summary(sessions):
    """(needs, working, rows) for the mini window: the agents that need you first, then the working ones; the rest are left out."""
    s = [v for v in sessions or [] if v.get("live") or v.get("status") in ("waiting", "working")]
    order = {"waiting": 0, "working": 1}
    s = sorted((v for v in s if v.get("status") in order), key=lambda v: (order[v["status"]], v.get("age", 0)))
    return sum(1 for v in s if v["status"] == "waiting"), sum(1 for v in s if v["status"] == "working"), s


class Glance(Gtk.Window):
    def __init__(self, app_window):
        super().__init__(title="xerm glance")
        self.app = app_window
        self.set_keep_above(True)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_default_size(300, -1)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.get_style_context().add_class("glance")
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for m in ("start", "end", "top", "bottom"):
            getattr(self.box, "set_margin_" + m)(12)
        top = Gtk.Box(spacing=6)
        self.head = label("", "proj")
        top.pack_start(self.head, True, True, 0)
        open_main = Gtk.Button(label="Open xerm")
        open_main.get_style_context().add_class("ghost")
        open_main.set_tooltip_text("Bring the main xerm window forward")
        open_main.connect("clicked", lambda _b: self.app.present())
        top.pack_end(open_main, False, False, 0)
        self.box.pack_start(top, False, False, 0)
        self.connect("key-press-event", lambda _w, ev: (self.destroy(), True)[1] if ev.keyval == Gdk.KEY_Escape else False)
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.box.pack_start(self.rows, False, False, 0)
        self.add(self.box)
        self._tick()
        self._t = GLib.timeout_add_seconds(2, self._tick)
        self.connect("destroy", lambda *_: GLib.source_remove(self._t))
        self.show_all()

    def _tick(self):
        needs, work, rows = summary((self.app.reply or {}).get("sessions"))
        self.head.set_text("%d need you · %d working" % (needs, work) if rows else "Nothing running")
        for c in self.rows.get_children():
            c.destroy()
        for v in rows[:6]:
            b = Gtk.Button()
            b.set_relief(Gtk.ReliefStyle.NONE)
            row = Gtk.Box(spacing=8)
            row.pack_start(label(ICON.get(v["status"], ""), "ic-" + v["status"]), False, False, 0)
            from . import model
            plain, mono = model.doing_now(v)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            col.pack_start(label(v.get("project") or "?", "proj", True), False, False, 0)
            col.pack_start(label(mono or plain, "faint", True), False, False, 0)
            row.pack_start(col, True, True, 0)
            row.pack_end(label("needs you" if v["status"] == "waiting" else "working", "chip" + (" chip-ask" if v["status"] == "waiting" else "")), False, False, 0)
            b.add(row)
            b.set_tooltip_text("Open %s" % (v.get("project") or "this agent"))
            b.connect("clicked", lambda _b, sid=v["sid"]: (self.app.present(), self.app.open_agent(sid)))
            self.rows.pack_start(b, False, False, 0)
        self.rows.show_all()
        return True
