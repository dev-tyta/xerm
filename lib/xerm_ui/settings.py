import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from . import close_logic as cl
from . import settings_logic as sl
from .board import label


class _Book:
    """What older callers expect of the settings window: page 0 is General, page 1 is Accounts."""

    def __init__(self, dlg):
        self.dlg = dlg

    def set_current_page(self, n):
        self.dlg.show_pane(n if isinstance(n, str) else ("general" if n == 0 else "accounts"))


class SettingsDialog(Gtk.Dialog):
    def _browser(self, page):
        """The browser's own choices (they take effect at once) and which agents may use it."""
        from . import browser_store as bs
        s = bs.settings()
        win = self.get_transient_for()

        def save(key, value):
            cur = bs.settings()
            cur[key] = value
            bs.save_settings(cur)
        from . import electron_browser as eb
        have = eb.app_dir() is not None
        engine = Gtk.ComboBoxText()
        engine.append("auto", "Chromium when installed (recommended)" if have else "Built-in browser")
        engine.append("webkit", "Built-in browser (WebKit)")
        engine.set_active_id(s.get("browser_engine", "auto") if s.get("browser_engine", "auto") in ("auto", "webkit") else "auto")
        engine.connect("changed", lambda w: (save("browser_engine", w.get_active_id()), self.msg.set_text("The browser changes the next time you open xerm.")))
        self._row(page, "Browser engine", "Chromium runs inside xerm and supports Chrome extensions. The built-in browser is lighter on memory." if have else "Chromium is not installed, so the built-in browser is used.", engine)
        if have:
            self._local_switch(page, "Start the browser with xerm", "Keeps it ready so the Browser page opens at once. It uses memory while xerm runs.", "browser_warm", True)
            self._local_switch(page, "Reopen tabs when the browser starts", "Each profile keeps the tabs it had", "restore_tabs", True)
            note = label("The Chromium browser has its own Settings page for profiles, logins, extensions, VPN and history: open the browser, then the menu (\u22ef), then Settings.", "faint")
            note.set_line_wrap(True)
            note.set_max_width_chars(70)
            page.pack_start(note, False, False, 6)
        eng = Gtk.ComboBoxText()
        for name in bs.ENGINES:
            eng.append(name, name)
        eng.set_active_id(s["search"])
        eng.connect("changed", lambda w: save("search", w.get_active_id()))
        self._row(page, "Search engine", "Used when you type words, not an address, into the address bar", eng)
        if have and s.get("browser_engine", "auto") != "webkit":
            self._agents_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            self._row(page, "Agents and the browser", "Agents are asked the first time they use the browser. Remove one to ask again.", self._agents_box)
            self._fill_agents()
            return
        live = Gtk.SpinButton.new_with_range(1, 12, 1)
        live.set_value(s["live_tabs"])
        live.connect("value-changed", lambda w: save("live_tabs", int(w.get_value())))
        self._row(page, "Tabs kept loaded", "More than this and the least used tabs are unloaded to save memory; they wake where they were", live)
        idle = Gtk.SpinButton.new_with_range(1, 240, 5)
        idle.set_value(s["idle_minutes"])
        idle.connect("value-changed", lambda w: save("idle_minutes", int(w.get_value())))
        self._row(page, "Unload idle tabs after (minutes)", "A tab nobody has used for this long is unloaded, unless it is in a call or playing audio", idle)
        calls = Gtk.ComboBoxText()
        calls.append("embed", "Inside xerm")
        calls.append("chrome", "A Chrome window")
        calls.set_active_id(s["meetings"])
        calls.connect("changed", lambda w: save("meetings", w.get_active_id()))
        self._row(page, "Calls open", "Meet, Zoom and Teams run in Chrome; this chooses whether its window sits in an xerm tab", calls)

        def block(on):
            web = win.stack.get_child_by_name("browser") if win is not None else None
            if web is not None and hasattr(web, "set_block_ads"):
                web.set_block_ads(on)
            else:
                save("block_ads", on)
        ads = Gtk.Switch()
        ads.set_active(s["block_ads"])
        ads.connect("notify::active", lambda w, _p: block(w.get_active()))
        self._row(page, "Block ads and trackers", "Third-party ad and tracking requests are blocked; a site's own requests never are", ads)

        self._agents_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._row(page, "Agents and the browser", "Agents are asked the first time they use the browser. Remove one to ask again.", self._agents_box)
        self._fill_agents()

    def _fill_agents(self):
        from . import browser_store as bs
        for c in self._agents_box.get_children():
            c.destroy()
        cur = bs.settings()
        rows = [(a, "always allowed") for a in cur["agents_always"]] + [(a, "blocked") for a in cur["agents_never"]]
        if not rows:
            self._agents_box.pack_start(label("None yet.", "faint"), False, False, 0)
        for a, state in rows:
            r = Gtk.Box(spacing=8)
            r.pack_start(label("%s  \u00b7  %s" % (a, state), ""), True, True, 0)
            b = Gtk.Button(label="Remove")
            b.connect("clicked", lambda _b, n=a: self._forget_agent(n))
            r.pack_end(b, False, False, 0)
            self._agents_box.pack_start(r, False, False, 0)
        self._agents_box.show_all()

    def _forget_agent(self, name):
        from . import browser_store as bs
        cur = bs.settings()
        for k in ("agents_always", "agents_never"):
            cur[k] = [a for a in cur[k] if a != name]
        bs.save_settings(cur)
        win = self.get_transient_for()
        web = win.stack.get_child_by_name("browser") if win is not None else None
        if web is not None and getattr(web, "bridge", None) is not None:
            web.bridge.allowed.pop(name, None)
        self._fill_agents()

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

    PANES = (("general", "General"), ("appearance", "Appearance"), ("notifications", "Notifications"), ("browser", "Browser"), ("accounts", "Accounts"))

    def __init__(self, parent, client, on_accounts, accounts=None):
        super().__init__(title="General", transient_for=parent, modal=True)
        self.client, self.on_accounts = client, on_accounts
        self.set_default_size(780, 640)
        self.add_button("Close", Gtk.ResponseType.CLOSE)
        self._loading = True
        self.hours = {}
        from . import browser_store as bs
        box = self.get_content_area()
        # a fixed row of panes that stays put and always shows where you are (settings.md)
        bar = Gtk.Box(spacing=0)
        bar.set_halign(Gtk.Align.CENTER)
        bar.set_margin_top(12)
        bar.set_margin_bottom(4)
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.titles = dict(self.PANES)
        panes = [(k, n) for k, n in self.PANES if k != "accounts" or accounts is not None]
        from .ui_kit import segmented
        seg, self.pane_btns = segmented(panes, self._pane_chosen)
        bar.pack_start(seg, False, False, 0)
        box.pack_start(bar, False, False, 0)
        box.pack_start(self.stack, True, True, 0)

        def pane(key):
            sw = Gtk.ScrolledWindow()
            sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            for m in ("start", "end", "top", "bottom"):
                getattr(page, "set_margin_" + m)(22)
            sw.add(page)
            self.stack.add_named(sw, key)
            return page
        if accounts is not None:
            self.stack.add_named(accounts, "accounts")
        self.book = _Book(self)  # older callers ask for page 0 (General) or 1 (Accounts)

        page = pane("general")
        page.pack_start(label("Profile", "section"), False, False, 6)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        card.get_style_context().add_class("card")
        self.who = label("Reading\u2026", "proj")
        self.who_detail = label("", "faint")
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for m in ("start", "end", "top", "bottom"):
            getattr(inner, "set_margin_" + m)(14)
        inner.pack_start(self.who, False, False, 0)
        inner.pack_start(self.who_detail, False, False, 0)
        manage = Gtk.Button(label="Manage Accounts\u2026")
        manage.set_halign(Gtk.Align.START)
        manage.set_margin_top(8)
        manage.connect("clicked", lambda _b: self.on_accounts())
        inner.pack_start(manage, False, False, 0)
        card.pack_start(inner, False, False, 0)
        page.pack_start(card, False, False, 0)

        page.pack_start(label("Sessions", "section"), False, False, 14)
        self.reap = Gtk.ComboBoxText()
        for cid, text in cl.REAP_CHOICES:
            self.reap.append(cid, text)
        self.reap.connect("changed", lambda c: None if self._loading else self._save("reap.setting", {"idle_minutes": int(c.get_active_id() or 0)}))
        self._row(page, "Close idle sessions after", "A finished session nobody has open is closed to free its memory. Never one that is working or waiting.", self.reap)
        self.bulk = self._switch(page, "Approve all button", "Lets you approve several waiting prompts at once. Dangerous ones always need their own click.",
                                 lambda on: self._save("approve.setting", {"bulk": on}))
        self.style = self._switch(page, "Caveman and ponytail style", "Every session xerm starts is told to answer tersely and make the smallest change that works",
                                  lambda on: self._save("style.setting", {"enabled": on}))
        self.copysel = self._local_switch(page, "Copy text when you select it in a terminal", "Selecting text in an agent's terminal puts it on the clipboard at once", "term_copy_on_select", True)

        page.pack_start(label("Working hours", "section"), False, False, 14)
        hbox = Gtk.Box(spacing=8)
        self.h_start = Gtk.SpinButton.new_with_range(0, 23, 1)
        self.h_end = Gtk.SpinButton.new_with_range(1, 24, 1)
        for sp in (self.h_start, self.h_end):
            sp.connect("value-changed", self._hours_changed)
        hbox.pack_start(self.h_start, False, False, 0)
        hbox.pack_start(label("to", "dim"), False, False, 0)
        hbox.pack_start(self.h_end, False, False, 0)
        self._row(page, "Your hours", "Agent time outside these is counted as outside your hours in Hours and reports", hbox)

        page.pack_start(label("WakaTime", "section"), False, False, 14)
        self.waka_on = self._switch(page, "Report agent time to WakaTime", "One heartbeat every two minutes per project while an agent is working, in the \u201cai coding\u201d category",
                                    lambda on: self._save("waka.report", {"enabled": on}))
        self.waka = label("", "dim")
        self.waka.set_line_wrap(True)
        page.pack_start(self.waka, False, False, 4)

        page = pane("appearance")
        page.pack_start(label("Appearance", "section"), False, False, 6)
        self._appearance(page)

        page = pane("notifications")
        page.pack_start(label("Notifications", "section"), False, False, 6)
        self.n_need = self._switch(page, "An agent needs me", "A desktop notification when an agent waits for your approval or input",
                                   lambda on: self._save("notify.setting", {"needs_you": on}))
        self.n_done = self._switch(page, "An agent finishes", "A notification when an agent that was working is done, once all its background agents are too",
                                   lambda on: self._save("notify.setting", {"done": on}))

        page = pane("browser")
        page.pack_start(label("Browser", "section"), False, False, 6)
        self._browser(page)

        self.msg = label("", "faint")
        self.get_action_area().pack_start(self.msg, True, True, 8)
        self.get_action_area().reorder_child(self.msg, 0)
        self.show_all()
        last = bs.settings().get("settings_pane") or "general"
        self.show_pane(last if last in self.pane_btns else "general")
        threading.Thread(target=self._load, daemon=True).start()

    def show_pane(self, key):
        b = self.pane_btns.get(key)
        if b is not None:
            b.set_active(True)
            self._pane_chosen(key)

    def _pane_chosen(self, key):
        self.stack.set_visible_child_name(key)
        self.set_title(self.titles.get(key, "Settings"))  # the title names the pane (settings.md)
        from . import browser_store as bs
        cur = bs.settings()
        if cur.get("settings_pane") != key:
            cur["settings_pane"] = key
            bs.save_settings(cur)

    def _local_switch(self, page, title, sub, key, default):
        """A switch kept in xerm's own settings file (not the daemon): it applies at once."""
        from . import browser_store as bs
        sw = Gtk.Switch()
        sw.set_active(bool(bs.settings().get(key, default)))

        def changed(w, _p):
            cur = bs.settings()
            cur[key] = w.get_active()
            bs.save_settings(cur)
        sw.connect("notify::active", changed)
        self._row(page, title, sub, sw)
        return sw

    def _row(self, page, title, sub, widget):
        if page.get_children() and not isinstance(page.get_children()[-1], Gtk.Label):
            sep = Gtk.Separator()
            sep.get_style_context().add_class("rail-sep")
            page.pack_start(sep, False, False, 0)
        r = Gtk.Box(spacing=12)
        r.set_margin_top(10)
        r.set_margin_bottom(10)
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
        self.waka_on.set_active(bool(res.get("waka_report")))
        self.waka_on.set_sensitive(bool(res.get("waka_installed")))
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
