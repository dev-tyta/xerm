import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from . import close_logic as cl
from . import settings_logic as sl
from .board import label


class SettingsDialog(Gtk.Dialog):
    def _appearance(self, page):
        """Theme for the whole window and the new tab page background. Both apply the moment you choose."""
        from . import browser_store as bs
        from . import browser_theme as bt
        s = bs.settings()
        app = self.get_transient_for().get_application() if self.get_transient_for() else None
        grid = Gtk.Grid(row_spacing=8, column_spacing=14)
        theme = Gtk.ComboBoxText()
        for key, t in bt.THEMES.items():
            theme.append(key, t["label"])
        theme.set_active_id(s["theme"])
        theme.connect("changed", lambda w: app and app.apply_theme(w.get_active_id()))
        bg = Gtk.ComboBoxText()
        for key, text in bs.HOME_BGS.items():
            bg.append(key, text)
        bg.set_active_id(s["home_bg"])

        def reload_homes():
            web = self.get_transient_for().stack.get_child_by_name("browser") if self.get_transient_for() else None
            if web is not None and hasattr(web, "reload_homes"):
                web.reload_homes()

        def set_bg(w):
            cur = bs.settings()
            cur["home_bg"] = w.get_active_id()
            bs.save_settings(cur)
            reload_homes()
        bg.connect("changed", set_bg)
        pick = Gtk.Button(label="Choose image\u2026")

        def choose(_b):
            dlg = Gtk.FileChooserNative(title="Choose a picture for the new tab page", transient_for=self, action=Gtk.FileChooserAction.OPEN)
            flt = Gtk.FileFilter()
            flt.set_name("Pictures")
            flt.add_mime_type("image/*")
            dlg.add_filter(flt)
            if dlg.run() == Gtk.ResponseType.ACCEPT:
                cur = bs.settings()
                cur["home_bg"], cur["home_image"] = "image", dlg.get_filename()
                bs.save_settings(cur)
                bg.set_active_id("image")
                reload_homes()
        pick.connect("clicked", choose)
        for r, (text, w) in enumerate((("Theme", theme), ("New tab background", bg), ("", pick))):
            if text:
                grid.attach(label(text, "dim"), 0, r, 1, 1)
            grid.attach(w, 1, r, 1, 1)
        page.pack_start(grid, False, False, 0)
        note = label("The theme colours the whole window, its terminals and the browser. Animated backgrounds pause when the page is hidden.", "faint")
        note.set_line_wrap(True)
        note.set_max_width_chars(60)
        page.pack_start(note, False, False, 4)

    """The settings window: who you are, what xerm tells you, how sessions are looked after. Every control
    saves as soon as you change it; there is nothing to confirm."""

    def __init__(self, parent, client, on_accounts):
        super().__init__(title="Settings", transient_for=parent, modal=True)
        self.client, self.on_accounts = client, on_accounts
        self.set_default_size(560, 640)
        self.add_button("Close", Gtk.ResponseType.CLOSE)
        self._loading = True
        self.hours = {}
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        for m in ("start", "end", "top", "bottom"):
            getattr(page, "set_margin_" + m)(22)
        scroll.add(page)
        self.get_content_area().pack_start(scroll, True, True, 0)

        page.pack_start(label("Profile", "section"), False, False, 6)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        card.get_style_context().add_class("card")
        for m in ("start", "end", "top", "bottom"):
            getattr(card, "set_margin_" + m)(0)
        self.who = label("Reading…", "proj")
        self.who_detail = label("", "faint")
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for m in ("start", "end", "top", "bottom"):
            getattr(inner, "set_margin_" + m)(14)
        inner.pack_start(self.who, False, False, 0)
        inner.pack_start(self.who_detail, False, False, 0)
        manage = Gtk.Button(label="Manage accounts…")
        manage.set_halign(Gtk.Align.START)
        manage.set_margin_top(8)
        manage.connect("clicked", lambda _b: (self.response(Gtk.ResponseType.CLOSE), self.on_accounts()))
        inner.pack_start(manage, False, False, 0)
        card.pack_start(inner, False, False, 0)
        page.pack_start(card, False, False, 0)

        page.pack_start(label("Appearance", "section"), False, False, 10)
        self._appearance(page)

        page.pack_start(label("Notifications", "section"), False, False, 10)
        self.n_need = self._switch(page, "An agent needs me", "A desktop notification when an agent waits for your approval or input",
                                   lambda on: self._save("notify.setting", {"needs_you": on}))
        self.n_done = self._switch(page, "An agent finishes", "A notification when an agent that was working is done, once all its background agents are too",
                                   lambda on: self._save("notify.setting", {"done": on}))

        page.pack_start(label("Sessions", "section"), False, False, 10)
        self.reap = Gtk.ComboBoxText()
        for cid, text in cl.REAP_CHOICES:
            self.reap.append(cid, text)
        self.reap.connect("changed", lambda c: None if self._loading else self._save("reap.setting", {"idle_minutes": int(c.get_active_id() or 0)}))
        self._row(page, "Close idle sessions after", "A finished session nobody has open is closed to free its memory. Never one that is working or waiting.", self.reap)
        self.bulk = self._switch(page, "Approve all button", "Lets you approve several waiting prompts at once. Dangerous ones always need their own click.",
                                 lambda on: self._save("approve.setting", {"bulk": on}))
        self.style = self._switch(page, "Caveman and ponytail style", "Every session xerm starts is told to answer tersely and make the smallest change that works",
                                  lambda on: self._save("style.setting", {"enabled": on}))

        page.pack_start(label("Working hours", "section"), False, False, 10)
        box = Gtk.Box(spacing=8)
        self.h_start = Gtk.SpinButton.new_with_range(0, 23, 1)
        self.h_end = Gtk.SpinButton.new_with_range(1, 24, 1)
        for sp in (self.h_start, self.h_end):
            sp.connect("value-changed", self._hours_changed)
        box.pack_start(self.h_start, False, False, 0)
        box.pack_start(label("to", "dim"), False, False, 0)
        box.pack_start(self.h_end, False, False, 0)
        self._row(page, "Your hours", "Agent time outside these is counted as outside your hours in Hours and reports", box)

        page.pack_start(label("WakaTime", "section"), False, False, 10)
        self.waka = label("", "dim")
        self.waka.set_line_wrap(True)
        page.pack_start(self.waka, False, False, 4)
        self.msg = label("", "faint")
        page.pack_start(self.msg, False, False, 8)
        self.show_all()
        threading.Thread(target=self._load, daemon=True).start()

    def _row(self, page, title, sub, widget):
        r = Gtk.Box(spacing=12)
        r.set_margin_top(6)
        r.set_margin_bottom(6)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text.pack_start(label(title, ""), False, False, 0)
        s = label(sub, "faint")
        s.set_line_wrap(True)
        s.set_max_width_chars(60)
        text.pack_start(s, False, False, 0)
        r.pack_start(text, True, True, 0)
        widget.set_valign(Gtk.Align.CENTER)
        r.pack_end(widget, False, False, 0)
        page.pack_start(r, False, False, 0)

    def _switch(self, page, title, sub, on_change):
        sw = Gtk.Switch()
        sw.connect("notify::active", lambda w, _p: None if self._loading else on_change(w.get_active()))
        self._row(page, title, sub, sw)
        return sw

    def _load(self):
        try:
            res = self.client.call("settings.get", None) or {}
        except RuntimeError as e:
            GLib.idle_add(lambda: (self.msg.set_text(str(e)), False)[1])
            return
        GLib.idle_add(self._fill, res)

    def _fill(self, res):
        self._loading = True
        name, detail = sl.profile_lines(res)
        self.who.set_text(name)
        self.who_detail.set_text(detail)
        n = res.get("notify") or {}
        self.n_need.set_active(bool(n.get("needs_you")))
        self.n_done.set_active(bool(n.get("done")))
        self.reap.set_active_id(cl.reap_active_id(res.get("reap_minutes", 120)))
        self.bulk.set_active(bool(res.get("bulk")))
        self.style.set_active(bool(res.get("style")))
        self.hours = res.get("hours") or {}
        self.h_start.set_value(self.hours.get("start_hour", 9))
        self.h_end.set_value(self.hours.get("end_hour", 18))
        self.waka.set_text(sl.waka_text(res.get("waka")))
        self._loading = False
        return False

    def _save(self, op, args):
        def work():
            try:
                self.client.call(op, args)
                GLib.idle_add(lambda: (self.msg.set_text("Saved"), False)[1])
            except RuntimeError as e:
                GLib.idle_add(lambda: (self.msg.set_text(str(e)), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def _hours_changed(self, _sp):
        if self._loading:
            return
        s = sl.hours_args(self.hours, self.h_start.get_value_as_int(), self.h_end.get_value_as_int())
        self.hours = s
        if s["end_hour"] != self.h_end.get_value_as_int():
            self._loading = True
            self.h_end.set_value(s["end_hour"])
            self._loading = False
        self._save("hours.settings", s)
