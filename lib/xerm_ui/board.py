import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Pango

from . import model


def _label(text, css=None, xalign=0.0, ellipsize=False):
    l = Gtk.Label(label=text, xalign=xalign)
    if css:
        l.get_style_context().add_class(css)
    if ellipsize:
        l.set_ellipsize(Pango.EllipsizeMode.END)
    return l


class Board(Gtk.ScrolledWindow):
    """Live board: grouped rows, status as glyph + word (never colour alone)."""

    def __init__(self, on_open):
        super().__init__()
        self.on_open = on_open
        self.list = Gtk.ListBox()
        self.list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.list.set_activate_on_single_click(False)
        self.list.connect("row-activated", self._activated)
        self.add(self.list)
        self._sig = None
        self.empty = _label("No agents yet. Start Claude Code in a project and it appears here.", "dim")

    def _activated(self, _lb, row):
        sid = getattr(row, "sid", None)
        if sid:
            self.on_open(sid)

    def update(self, reply):
        sessions = reply.get("sessions") or []
        sig = [(v["sid"], v["status"], v.get("now_secs", 0) // 5, len(v.get("tasks") or [])) for v in sessions]
        if sig == self._sig:
            return
        self._sig = sig
        sel = getattr(self.list.get_selected_row(), "sid", None)
        for c in self.list.get_children():
            self.list.remove(c)
        if not sessions:
            self.list.add(self.empty)
        for title, rows in model.group_sessions(sessions):
            h = Gtk.ListBoxRow(selectable=False, activatable=False)
            h.add(_label("%s · %d" % (title, len(rows)), "group"))
            self.list.add(h)
            for v in rows:
                self.list.add(self._row(v))
        for c in self.list.get_children():
            if getattr(c, "sid", None) == sel and sel:
                self.list.select_row(c)
        self.list.show_all()

    def _row(self, v):
        row = Gtk.ListBoxRow()
        row.get_style_context().add_class("agent")
        row.sid = v["sid"]
        box = Gtk.Box(spacing=12)
        st = v["status"]
        g = _label(model.glyph(st), "st-" + st)
        box.pack_start(g, False, False, 0)
        mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        top = Gtk.Box(spacing=8)
        top.pack_start(_label(v.get("project") or "?", "proj"), False, False, 0)
        if v.get("branch"):
            top.pack_start(_label(v["branch"], "faint"), False, False, 0)
        mid.pack_start(top, False, False, 0)
        mid.pack_start(_label(model.status_text(v), "st-" + st, ellipsize=True), False, False, 0)
        chips = Gtk.Box(spacing=4)
        for c in model.chips(v)[:6]:
            chips.pack_start(_label(c, "chip"), False, False, 0)
        mid.pack_start(chips, False, False, 0)
        box.pack_start(mid, True, True, 0)
        done, total = model.plan_progress(v)
        if total:
            pb = Gtk.ProgressBar(fraction=done / total, valign=Gtk.Align.CENTER)
            pb.set_tooltip_text("%d of %d plan steps done" % (done, total))
            box.pack_end(pb, False, False, 0)
        box.pack_end(_label(model.age_text(v.get("age")), "faint", xalign=1.0), False, False, 8)
        row.add(box)
        return row
