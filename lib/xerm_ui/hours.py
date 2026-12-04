import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from . import hours_logic as hl
from .board import label


def _theme():
    """The window's palette, so the charts are light in light mode and dark in dark mode."""
    from . import browser_store as bs, browser_theme as bt
    return bt.get(bs.settings()["theme"])


def _rgb(hexs):
    c = Gdk.RGBA()
    c.parse(hexs)
    return c.red, c.green, c.blue


class Chart(Gtk.DrawingArea):
    """Stacked bars per weekday, as in the Hours mockup. Bars grow in once, the hovered bar lifts and the
    rest dim, and a tooltip names the day and project under the pointer."""

    def __init__(self):
        super().__init__()
        self.set_size_request(-1, 250)
        self.week, self.cmap, self.hit = None, {}, None
        self.progress, self._anim, self._sig = 1.0, 0, None
        self.hover = 0.0  # 0..1 eased dimming of the non-hovered bars
        self._hover_to = 0.0
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("motion-notify-event", self._motion)
        self.connect("leave-notify-event", self._leave)
        self.connect("draw", self._draw)

    def set_data(self, week, cmap):
        sig = [(d["total"], tuple(sorted(d["projects"].items()))) for d in week["days"]]
        self.week, self.cmap = week, cmap
        if sig != self._sig:
            self._sig = sig
            self.progress = 0.0
            self._start_anim()
        self.queue_draw()

    def _start_anim(self):
        if self._anim:
            return
        self._anim = GLib.timeout_add(16, self._step)

    def _step(self):
        busy = False
        if self.progress < 1.0:
            self.progress = min(1.0, self.progress + 0.06)
            busy = True
        if abs(self.hover - self._hover_to) > 0.01:
            self.hover += (self._hover_to - self.hover) * 0.3
            busy = True
        else:
            self.hover = self._hover_to
        self.queue_draw()
        if not busy:
            self._anim = 0
        return busy

    def _motion(self, w, ev):
        if not self.week:
            return False
        al = self.get_allocation()
        hit = hl.hit_test(self.week, al.width, al.height, ev.x, ev.y)
        if hit != self.hit:
            self.hit = hit
            self.set_tooltip_text(hl.tooltip(self.week, hit) or None)
            self._hover_to = 1.0 if hit and hit[1] else 0.0
            self._start_anim()
            self.queue_draw()
        return False

    def _leave(self, w, ev):
        self.hit, self._hover_to = None, 0.0
        self.set_tooltip_text(None)
        self._start_anim()
        self.queue_draw()
        return False

    def _draw(self, w, cr):
        al = self.get_allocation()
        W, H = al.width, al.height
        th = _theme()
        cr.set_source_rgb(*_rgb(th["panel"]))
        cr.paint()
        if not self.week:
            return
        cr.select_font_face("Inter")
        cr.set_font_size(11.5)
        ease = hl.ease_out(self.progress)
        hovered_day = self.hit[0] if self.hit else None
        for i, proj, x, y, bw, h in hl.bar_rects(self.week, W, H):
            base = H - hl.BOTTOM
            top = base - (base - y) * ease
            hh = (base - top) - (base - (y + h)) * ease
            hh = max(h * ease, 0)
            yy = base - ((base - y) * ease)
            on = self.hit == (i, proj)
            dim = self.hover * (0.55 if not on else 0.0)
            r, g, b = _rgb(self.cmap.get(proj, "#6ea8ff"))
            if on:
                r, g, b = min(r + 0.12, 1), min(g + 0.12, 1), min(b + 0.12, 1)
            cr.set_source_rgba(r, g, b, 1.0 - dim)
            cr.rectangle(x, yy, bw, max(hh - 1, 1))
            cr.fill()
        for i, d in enumerate(self.week["days"]):
            slot = W / 7.0
            bw = min(64.0, slot * 0.5)
            x = i * slot + (slot - bw) / 2
            cr.set_source_rgb(*_rgb(th["text"] if hovered_day == i else th["dim"]))
            lab = hl.DAYS[i]
            ext = cr.text_extents(lab)
            cr.move_to(x + (bw - ext.width) / 2, H - 8)
            cr.show_text(lab)
            if d["total"] and ease > 0.95:
                txt = hl.hours_label(d["total"])
                ext = cr.text_extents(txt)
                peak = max([dd["total"] for dd in self.week["days"]] + [60])
                ytop = H - hl.BOTTOM - (H - hl.TOP - hl.BOTTOM) * d["total"] / float(peak)
                cr.move_to(x + (bw - ext.width) / 2, ytop - 8)
                cr.show_text(txt)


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
        lo, hi = hl.timeline_range(self.today, self.hands, self.settings)
        X = lambda m: W * (min(max(m, lo), hi) - lo) / float(hi - lo)
        th = _theme()
        cr.set_source_rgb(*_rgb(th["panel"]))
        cr.paint()
        cr.set_source_rgb(*_rgb(th["raised"]))
        cr.rectangle(X(self.settings["start_hour"] * 60), 0, X(self.settings["end_hour"] * 60) - X(self.settings["start_hour"] * 60), H - 18)
        cr.fill()
        row = 0
        for proj, ivs in sorted(self.today.items()):
            for s, e in ivs:
                cr.set_source_rgb(*_rgb(self.cmap.get(proj, "#6ea8ff")))
                cr.rectangle(X(s), 10, max(X(e) - X(s), 3), 14)
                cr.fill()
        cr.set_source_rgb(*_rgb(th["faint"]))
        for s, e in self.hands:
            cr.rectangle(X(s), 34, max(X(e) - X(s), 3), 10)
            cr.fill()
        nm = hl.now_minute()
        if lo <= nm <= hi:  # the "now" line: shows at a glance how current the data is
            cr.set_source_rgb(*_rgb(th["accent"]))
            cr.set_line_width(1.5)
            cr.move_to(X(nm) + 0.5, 2)
            cr.line_to(X(nm) + 0.5, H - 18)
            cr.stroke()
        cr.set_source_rgb(*_rgb(th["dim"]))
        cr.set_font_size(11)
        step = 3 if hi - lo <= 18 * 60 else 4
        for h in range(lo // 60, 25, step):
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
        from .pagehead import page_header
        head, self.title, self.sub = page_header("Hours", "")
        export = Gtk.Button(label="Export")
        export.set_image(Gtk.Image.new_from_icon_name("document-save-symbolic", Gtk.IconSize.MENU))
        export.set_always_show_image(True)
        export.set_valign(Gtk.Align.CENTER)
        export.set_tooltip_text("Copy a summary of the week, or save it as a spreadsheet (CSV)")
        export.connect("clicked", self._export_menu)
        head.pack_end(export, False, False, 0)
        page.pack_start(head, False, False, 0)
        self.stats = Gtk.FlowBox()  # the week in five plain numbers, wrapping instead of widening the window
        self.stats.set_selection_mode(Gtk.SelectionMode.NONE)
        self.stats.set_max_children_per_line(5)
        self.stats.set_column_spacing(12)
        self.stats.set_row_spacing(8)
        self.stats.set_homogeneous(True)
        page.pack_start(self.stats, False, False, 4)
        self._week = None
        self._hands = 0
        self.chart = Chart()
        card = Gtk.Box()
        card.get_style_context().add_class("card")
        card.pack_start(self.chart, True, True, 0)
        page.pack_start(card, False, False, 12)
        self.legend = Gtk.FlowBox()  # wraps onto more lines instead of widening the window
        self.legend.set_selection_mode(Gtk.SelectionMode.NONE)
        self.legend.set_max_children_per_line(12)
        self.legend.set_column_spacing(14)
        self.legend.set_homogeneous(False)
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
        page.pack_start(self._waka_card(), False, False, 6)
        self.add(page)
        self.refresh()
        self.refresh_waka()
        GLib.timeout_add_seconds(10, lambda: (self.refresh() if self.get_mapped() else None) or True)
        self.connect("map", lambda _w: (self.refresh(), self.refresh_waka()))  # fresh data the moment you open the screen

    # --- WakaTime key / token and the private leaderboard ---------------------------------------
    def _waka_card(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.pack_start(label("WakaTime", "sect"), False, False, 0)
        self.waka_status = label("", "dim")
        box.pack_start(self.waka_status, False, False, 0)
        form = Gtk.Box(spacing=8)
        self.key_entry = Gtk.Entry(placeholder_text="API key (waka_…)", visibility=False)
        self.tok_entry = Gtk.Entry(placeholder_text="OAuth token (for private leaderboards)", visibility=False)
        save = Gtk.Button(label="Save")
        save.get_style_context().add_class("suggested")
        save.connect("clicked", self._save_waka)
        form.pack_start(self.key_entry, True, True, 0)
        form.pack_start(self.tok_entry, True, True, 0)
        form.pack_start(save, False, False, 0)
        box.pack_start(form, False, False, 0)
        hint = label("The key is on wakatime.com/settings/api-key. Private leaderboards need an OAuth token "
                     "from your own app at wakatime.com/apps (scope read_private_leaderboards); WakaTime does not "
                     "accept API keys there. Both are stored only in a private file on this computer.", "faint")
        hint.set_line_wrap(True)
        hint.set_max_width_chars(110)
        box.pack_start(hint, False, False, 0)
        self.lb_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.pack_start(self.lb_box, False, False, 6)
        return box

    def _save_waka(self, _b):
        args = {}
        if self.key_entry.get_text().strip():
            args["api_key"] = self.key_entry.get_text().strip()
        if self.tok_entry.get_text().strip():
            args["token"] = self.tok_entry.get_text().strip()
        if not args:
            return

        def work():
            try:
                self.client.call("waka.set", args)
                err = ""
            except RuntimeError as e:
                err = str(e)
            GLib.idle_add(self._saved, err)
        threading.Thread(target=work, daemon=True).start()

    def _saved(self, err):
        if err:
            self.waka_status.set_text(err)
        else:
            self.key_entry.set_text("")
            self.tok_entry.set_text("")
            self.refresh_waka()
            self.refresh()
        return False

    def refresh_waka(self):
        def work():
            try:
                st = self.client.call("waka.status", None) or {}
                lb = self.client.call("hours.leaderboard", None) or {}
            except RuntimeError as e:
                st, lb = {}, {"error": str(e)}
            GLib.idle_add(self._render_waka, st, lb)
        threading.Thread(target=work, daemon=True).start()

    def _render_waka(self, st, lb):
        have = "API key saved" if st.get("has_key") else "No API key yet"
        tok = "OAuth token saved" if st.get("has_token") else "no OAuth token"
        self.waka_status.set_text("%s \u00b7 %s" % (have, tok))
        for c in self.lb_box.get_children():
            self.lb_box.remove(c)
        if lb.get("error"):
            self.lb_box.pack_start(label("Leaderboard unavailable: %s" % lb["error"], "dim"), False, False, 0)
        elif lb.get("needs_token"):
            self.lb_box.pack_start(label("Add an OAuth token above to see your group's private leaderboard.", "dim"), False, False, 0)
        for board in lb.get("boards") or []:
            self.lb_box.pack_start(label(board.get("name", "Leaderboard"), "sect"), False, False, 0)
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            card.get_style_context().add_class("card")
            for rank, name, total, daily in hl.leaderboard_rows(board):
                row = Gtk.Box(spacing=12)
                row.set_margin_top(7)
                row.set_margin_bottom(7)
                r = label("#%d" % rank, "dim")
                r.set_size_request(40, -1)
                row.pack_start(r, False, False, 12)
                row.pack_start(label(name, "proj"), True, True, 0)
                row.pack_start(label(total, "dim", xalign=1.0), False, False, 12)
                d = label("%s / day" % daily, "faint", xalign=1.0)
                d.set_size_request(110, -1)
                row.pack_start(d, False, False, 12)
                card.pack_start(row, False, False, 0)
            self.lb_box.pack_start(card, False, False, 0)
        self.lb_box.show_all()
        return False

    def refresh(self):
        def work():
            try:
                res, err = self.client.call("hours.week", None), ""
            except RuntimeError as e:
                res, err = None, str(e)
            GLib.idle_add(self._render, res, err)
        threading.Thread(target=work, daemon=True).start()

    def _export_menu(self, btn):
        from . import ctxmenu
        if not self._week:
            return
        items = [("Copy Summary", lambda: (ctxmenu.copy_text(hl.summary_text(self._week, self._hands)), self._say("Copied the week's summary."))),
                 ("Save as CSV\u2026", self._save_csv)]
        ctxmenu.popup_at(btn, items)

    def _say(self, text):
        self.sub.set_text(text)
        GLib.timeout_add_seconds(4, lambda: (self.sub.set_text(hl.subtitle(self._settings, self._hands)), False)[1])

    def _save_csv(self):
        import time
        dlg = Gtk.FileChooserDialog(title="Save Hours as CSV", transient_for=self.get_toplevel(), action=Gtk.FileChooserAction.SAVE)
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
        dlg.set_do_overwrite_confirmation(True)
        dlg.set_current_name(time.strftime("xerm-hours-%Y-%m-%d.csv"))
        if dlg.run() == Gtk.ResponseType.OK:
            try:
                open(dlg.get_filename(), "w", newline="").write(hl.csv_text(self._week))
                self._say("Saved %s" % dlg.get_filename())
            except OSError as e:
                self._say("Could not save: %s" % e.strerror)
        dlg.destroy()

    def _render(self, res, err):
        if err or not res:
            self.title.set_text("Hours are not available")
            self.sub.set_text(err or "")
            return False
        week, settings = hl.clean_week(res["week"]), res["settings"]
        self._week, self._settings, self._hands = week, settings, week.get("hands_minutes", 0)
        for c in self.stats.get_children():
            self.stats.remove(c)
        for name, value in hl.stats(week, self._hands):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            card.get_style_context().add_class("card")
            for m in ("top", "bottom"):
                getattr(card, "set_margin_" + m)(0)
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            inner.set_margin_top(10); inner.set_margin_bottom(10); inner.set_margin_start(14); inner.set_margin_end(14)
            inner.pack_start(label(name, "dim", True), False, False, 0)
            inner.pack_start(label(value, "proj", True), False, False, 0)
            card.pack_start(inner, True, True, 0)
            self.stats.add(card)
        self.stats.show_all()
        cmap = hl.colors(week["projects"])
        self.title.set_text(hl.headline(week))
        self.sub.set_text(hl.subtitle(settings, week["hands_minutes"]))
        self.chart.set_data(week, cmap)
        self.timeline.set_data(hl.clean_today(res.get("today")), res.get("hands") or [], cmap, settings)
        for c in self.legend.get_children():
            self.legend.remove(c)
        shown, more = hl.legend_names(cmap, week["projects"])
        for p in shown:
            col = cmap[p]
            item = Gtk.Box(spacing=5)
            dot = Gtk.Label(label="■")
            dot.override_color(Gtk.StateFlags.NORMAL, _rgba(col))
            item.pack_start(dot, False, False, 0)
            name = label(p, "dim", ellipsize=True)
            name.set_max_width_chars(22)
            item.pack_start(name, False, False, 0)
            item.show_all()
            self.legend.add(item)
        if more:
            tail = label("+%d more (see the table)" % more, "faint")
            tail.show()
            self.legend.add(tail)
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
