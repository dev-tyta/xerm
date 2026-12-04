import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from . import palette_logic as pl
from .board import label


class Palette(Gtk.Window):
    """Ctrl+Shift+P: type what you want to do or where to go. Pages, browser tabs, agents, themes, VPN, settings, an address."""

    def __init__(self, parent, items, open_url, placeholder="Go to a page, tab or agent, or run an action"):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.items, self.open_url = items, open_url
        self.set_transient_for(parent)
        self.set_modal(True)
        self.set_decorated(False)
        self.set_default_size(580, -1)
        self.set_position(Gtk.WindowPosition.CENTER_ON_PARENT)
        self.get_style_context().add_class("palette")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for m in ("start", "end", "top", "bottom"):
            getattr(box, "set_margin_" + m)(10)
        self.entry = Gtk.SearchEntry(placeholder_text=placeholder)
        self.entry.connect("search-changed", lambda _e: self._fill())
        self.entry.connect("activate", lambda _e: self._run())
        self.entry.connect("key-press-event", self._key)
        box.pack_start(self.entry, False, False, 0)
        self.list = Gtk.ListBox()
        self.list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.list.connect("row-activated", lambda _l, r: self._run(r))
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_min_content_height(280)
        sw.add(self.list)
        box.pack_start(sw, True, True, 0)
        self.add(box)
        self.connect("focus-out-event", lambda *_a: GLib.idle_add(self.destroy))
        self._fill()
        self.show_all()
        self.entry.grab_focus()

    def _fill(self):
        for r in self.list.get_children():
            r.destroy()
        q = self.entry.get_text()
        shown = pl.rank(q, self.items)
        t = q.strip()
        if t and ("." in t or t.startswith(("http", "localhost"))) and " " not in t:
            shown = [{"title": "Open %s in the browser" % t, "hint": "address", "run": lambda u=t: self.open_url(u)}] + shown
        for it in shown:
            row = Gtk.ListBoxRow()
            row.item = it
            b = Gtk.Box(spacing=10)
            b.set_margin_top(5)
            b.set_margin_bottom(5)
            b.set_margin_start(8)
            b.pack_start(label(it["title"], "", ellipsize=True), True, True, 0)
            b.pack_end(label(it.get("hint", ""), "faint"), False, False, 8)
            row.add(b)
            self.list.add(row)
        self.list.show_all()
        first = self.list.get_row_at_index(0)
        if first:
            self.list.select_row(first)

    def _key(self, _w, ev):
        rows = self.list.get_children()
        cur = self.list.get_selected_row()
        i = rows.index(cur) if cur in rows else -1
        if ev.keyval == Gdk.KEY_Escape:
            self.destroy()
            return True
        if ev.keyval in (Gdk.KEY_Down, Gdk.KEY_Tab) and rows:
            self.list.select_row(rows[min(i + 1, len(rows) - 1)])
            return True
        if ev.keyval in (Gdk.KEY_Up, Gdk.KEY_ISO_Left_Tab) and rows:
            self.list.select_row(rows[max(i - 1, 0)])
            return True
        return False

    def _run(self, row=None):
        row = row or self.list.get_selected_row()
        if row is None:
            return
        run = row.item["run"]
        self.destroy()
        GLib.idle_add(lambda: (run(), False)[1])
