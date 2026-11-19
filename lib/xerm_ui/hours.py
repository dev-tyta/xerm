import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from . import hours_logic as hl
from .board import label


def _rgb(hexs):
    c = Gdk.RGBA()
    c.parse(hexs)
    return c.red, c.green, c.blue


class Chart(Gtk.DrawingArea):
    """Stacked bars per weekday, as in the Hours mockup."""

    def __init__(self):
        super().__init__()
        self.set_size_request(-1, 250)
        self.week, self.cmap = None, {}
        self.connect("draw", self._draw)

    def set_data(self, week, cmap):
        self.week, self.cmap = week, cmap
        self.queue_draw()

    def _draw(self, w, cr):
        al = self.get_allocation()
        W, H = al.width, al.height
        cr.set_source_rgb(*_rgb("#12171c"))
        cr.paint()
        if not self.week:
            return
        days = self.week["days"]
        top, bottom = 34, 26
        peak = max([d["total"] for d in days] + [60])
        slot = W / 7.0
        bw = min(64, slot * 0.5)
        cr.select_font_face("Inter")
        cr.set_font_size(11.5)
        for i, d in enumerate(days):
            x = i * slot + (slot - bw) / 2
            y = H - bottom
            for proj, mins in hl.bar_segments(d, self.cmap):
                h = (H - top - bottom) * mins / peak
                cr.set_source_rgb(*_rgb(self.cmap.get(proj, "#6ea8ff")))
                cr.rectangle(x, y - h + 1, bw, max(h - 1, 1))
                cr.fill()
                y -= h
            cr.set_source_rgb(*_rgb("#9aa7b6"))
            txt = hl.hours_label(d["total"]) if d["total"] else ""
            ext = cr.text_extents(txt)
            cr.move_to(x + (bw - ext.width) / 2, y - 8)
            cr.show_text(txt)
            lab = hl.DAYS[i]
            ext = cr.text_extents(lab)
            cr.move_to(x + (bw - ext.width) / 2, H - 8)
            cr.show_text(lab)


class Timeline(Gtk.DrawingArea):
    """Today's agent intervals (colour) and hands-on activity (grey) over 06:00-24:00."""

    def __init__(self):
        super().__init__()
        self.set_size_request(-1, 90)
        self.today, self.hands, self.cmap, self.settings = {}, [], {}, {"start_hour": 9, "end_hour": 18}
        self.connect("draw", self._draw)

    def set_data(self, today, hands, cmap, settings):
        self.today, self.hands, self.cmap, self.settings = today, hands, cmap, settings
        self.queue_draw()

    def _draw(self, w, cr):
        al = self.get_allocation()
        W, H = al.width, al.height
        lo, hi = 6 * 60, 24 * 60
        X = lambda m: W * (min(max(m, lo), hi) - lo) / float(hi - lo)
        cr.set_source_rgb(*_rgb("#12171c"))
        cr.paint()
        cr.set_source_rgb(*_rgb("#171e26"))
        cr.rectangle(X(self.settings["start_hour"] * 60), 0, X(self.settings["end_hour"] * 60) - X(self.settings["start_hour"] * 60), H - 18)
        cr.fill()
        row = 0
        for proj, ivs in sorted(self.today.items()):
            for s, e in ivs:
                cr.set_source_rgb(*_rgb(self.cmap.get(proj, "#6ea8ff")))
                cr.rectangle(X(s), 10, max(X(e) - X(s), 3), 14)
                cr.fill()
        cr.set_source_rgb(*_rgb("#4b5563"))
        for s, e in self.hands:
            cr.rectangle(X(s), 34, max(X(e) - X(s), 3), 10)
            cr.fill()
        cr.set_source_rgb(*_rgb("#7f8c9b"))
        cr.set_font_size(11)
        for h in range(6, 25, 3):
            cr.move_to(X(h * 60) - (8 if h == 24 else 0), H - 4)
            cr.show_text("%02d" % h)


class HoursView(Gtk.ScrolledWindow):
    def __init__(self, client):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.client = client
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for m in ("start", "end"):
            getattr(page, "set_margin_" + m)(32)
        page.set_margin_top(20)
        page.set_margin_bottom(24)
        self.title, self.sub = label("", "title"), label("", "subtitle")
        page.pack_start(self.title, False, False, 0)
        page.pack_start(self.sub, False, False, 0)
        self.chart = Chart()
        card = Gtk.Box()
        card.get_style_context().add_class("card")
        card.pack_start(self.chart, True, True, 0)
        page.pack_start(card, False, False, 12)
        self.legend = Gtk.Box(spacing=14)
        page.pack_start(self.legend, False, False, 0)
        cols = Gtk.Box(spacing=24, homogeneous=True)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        left.pack_start(label("By project", "sect"), False, False, 0)
        self.table = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.table.get_style_context().add_class("card")
        left.pack_start(self.table, False, False, 0)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        right.pack_start(label("Today", "sect"), False, False, 0)
        tcard = Gtk.Box()
        tcard.get_style_context().add_class("card")
        self.timeline = Timeline()
        tcard.pack_start(self.timeline, True, True, 0)
        right.pack_start(tcard, False, False, 0)
        self.waka = label("", "dim")
        self.waka.set_line_wrap(True)
        note = label("Colored bars are agent work. Grey bars are keyboard and mouse activity. The shaded band is your working hours.", "dim")
        note.set_line_wrap(True)
        note.set_max_width_chars(50)
        right.pack_start(note, False, False, 4)
        right.pack_start(self.waka, False, False, 4)
        cols.pack_start(left, True, True, 0)
        cols.pack_start(right, True, True, 0)
        page.pack_start(cols, False, False, 14)
        self.add(page)
        self.refresh()
        GLib.timeout_add_seconds(20, lambda: (self.refresh() if self.get_mapped() else None) or True)

    def refresh(self):
        def work():
            try:
                res, err = self.client.call("hours.week", None), ""
            except RuntimeError as e:
                res, err = None, str(e)
            GLib.idle_add(self._render, res, err)
        threading.Thread(target=work, daemon=True).start()

    def _render(self, res, err):
        if err or not res:
            self.title.set_text("Hours are not available")
            self.sub.set_text(err or "")
            return False
        week, settings = res["week"], res["settings"]
        cmap = hl.colors(week["projects"])
        self.title.set_text(hl.headline(week))
        self.sub.set_text(hl.subtitle(settings, week["hands_minutes"]))
        self.chart.set_data(week, cmap)
        self.timeline.set_data(res.get("today") or {}, res.get("hands") or [], cmap, settings)
        for c in self.legend.get_children():
            self.legend.remove(c)
        for p, col in cmap.items():
            dot = Gtk.Label(label="■")
            dot.override_color(Gtk.StateFlags.NORMAL, _rgba(col))
            self.legend.pack_start(dot, False, False, 0)
            self.legend.pack_start(label(p, "dim"), False, False, 0)
        for c in self.table.get_children():
            self.table.remove(c)
        head = Gtk.Box(spacing=8)
        head.get_style_context().add_class("thead")
        for txt, w in (("Project", 0), ("Agent time", 110), ("Share", 70)):
            l = label(txt, "th", xalign=0.0 if not w else 1.0)
            head.pack_start(l, not w, not w, 12)
            if w:
                l.set_size_request(w, -1)
        self.table.pack_start(head, False, False, 0)
        for p, m, pct in hl.table(week):
            r = Gtk.Box(spacing=8)
            r.set_margin_top(8)
            r.set_margin_bottom(8)
            r.pack_start(label(p, "proj"), True, True, 12)
            a = label(hl.hm(m), "dim", xalign=1.0)
            a.set_size_request(110, -1)
            s = label("%d%%" % pct, "dim", xalign=1.0)
            s.set_size_request(70, -1)
            r.pack_start(a, False, False, 12)
            r.pack_start(s, False, False, 12)
            self.table.pack_start(r, False, False, 0)
        waka = res.get("waka")
        if waka:
            self.waka.set_text("WakaTime this week: %s" % hl.hm(sum(d["Seconds"] for d in waka) // 60))
        self.show_all()
        return False


def _rgba(hexs):
    c = Gdk.RGBA()
    c.parse(hexs)
    return c
