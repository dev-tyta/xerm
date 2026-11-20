import os
import threading
import time

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from . import browser_logic as bl
from . import browser_store as bs
from .board import label

_WK = None
_PRESSURE = False


def _webkit():
    """WebKit and Soup, loaded the first time the Browser page is opened (they are the heavy part of the window)."""
    global _WK
    if _WK is None:
        gi.require_version("WebKit2", "4.1")
        gi.require_version("Soup", "3.0")
        from gi.repository import Soup, WebKit2
        _WK = (WebKit2, Soup)
    return _WK


class Tab:
    """One tab: its address and title always, its web view only while it is loaded (a suspended tab keeps just the address)."""

    def __init__(self, url="", title=""):
        self.url, self.title, self.web, self.last_used = url, title, None, time.time()
        self.state = None  # the page's history and scroll, kept while the tab is unloaded
        self.row = self.label = None


class BrowserView(Gtk.Box):
    """The browser tab of xerm. Vertical tabs, one profile per Chrome identity (separate logins), history and
    bookmarks brought over from Chrome, WebRTC for calls, and tabs nobody is using unloaded to save memory."""

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.profile = bs.profiles()[0]["id"]
        self.ctx, self.tabs, self.cur, self.closed = None, [], None, []
        self._granted = {}
        bar = Gtk.Box(spacing=3)
        for m in ("start", "end", "top", "bottom"):
            getattr(bar, "set_margin_" + m)(3)
        self.profile_box = Gtk.ComboBoxText()
        self.profile_box.connect("changed", self._profile_changed)
        bar.pack_start(self.profile_box, False, False, 0)
        self.back = self._tool("go-previous-symbolic", "Back", lambda _b: self.cur and self.cur.web and self.cur.web.go_back())
        self.fwd = self._tool("go-next-symbolic", "Forward", lambda _b: self.cur and self.cur.web and self.cur.web.go_forward())
        self.reload = self._tool("view-refresh-symbolic", "Reload", self._reload)
        for b in (self.back, self.fwd, self.reload):
            bar.pack_start(b, False, False, 0)
        self.addr = Gtk.Entry(placeholder_text="Search or enter an address")
        self.addr.connect("activate", lambda e: self._go(e.get_text()))
        self.addr.connect("changed", self._suggest)
        self.addr.connect("key-press-event", self._addr_key)
        bar.pack_start(self.addr, True, True, 0)
        self.star = self._tool("non-starred-symbolic", "Bookmark this page", self._bookmark)
        bar.pack_start(self.star, False, False, 0)
        imp = Gtk.Button(label="Import")
        imp.set_tooltip_text("Bring your Chrome profiles over: history, bookmarks, logins and the pages you had open")
        imp.connect("clicked", self._import)
        bar.pack_end(imp, False, False, 0)
        self.pack_start(bar, False, False, 0)
        body = Gtk.Box()
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        side.set_size_request(138, -1)
        side.get_style_context().add_class("tabbar")
        self.list = Gtk.ListBox()
        self.list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.list.connect("row-selected", self._row_selected)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.add(self.list)
        side.pack_start(sw, True, True, 0)
        new = Gtk.Button(label="+ New tab")
        new.connect("clicked", lambda _b: self.new_tab(focus=True))
        side.pack_end(new, False, False, 0)
        body.pack_start(side, False, False, 0)
        self.stack = Gtk.Stack()
        self.empty = label("Open a tab, or import your Chrome profiles.", "dim")
        self.empty.set_margin_top(24)
        self.stack.add_named(self.empty, "empty")
        body.pack_start(self.stack, True, True, 0)
        self.pack_start(body, True, True, 0)
        self.msg = label("", "faint")
        self.msg.set_margin_start(6)
        self.pack_end(self.msg, False, False, 0)
        self.pop = None
        self._fill_profiles()
        self._restore()
        GLib.timeout_add_seconds(60, self._sweep)
        self.connect("realize", lambda w: w.get_toplevel().connect("key-press-event", self._key))

    def _tool(self, icon, tip, cb):
        b = Gtk.Button()
        b.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU))
        b.set_tooltip_text(tip)
        b.set_relief(Gtk.ReliefStyle.NONE)
        b.get_style_context().add_class("compact")
        b.connect("clicked", cb)
        return b

    # --- engine --------------------------------------------------------------------------------------------
    def _context(self):
        """The web engine for this profile: its own cookies and storage on disk, so logins last and profiles never mix."""
        if self.ctx is not None:
            return self.ctx
        WebKit2, Soup = _webkit()
        global _PRESSURE
        if not _PRESSURE:  # a page engine that grows past this is asked to release memory, then restarted
            _PRESSURE = True
            try:
                ms = WebKit2.MemoryPressureSettings.new()
                ms.set_memory_limit(900)
                ms.set_conservative_threshold(0.5)
                ms.set_strict_threshold(0.7)
                WebKit2.WebContext.set_memory_pressure_settings(ms)
            except Exception:
                pass
        d = bs.profile_dir(self.profile)
        wdm = WebKit2.WebsiteDataManager(base_data_directory=os.path.join(d, "data"), base_cache_directory=os.path.join(d, "cache"))
        wdm.get_cookie_manager().set_persistent_storage(os.path.join(d, "cookies.sqlite"), WebKit2.CookiePersistentStorage.SQLITE)
        self.ctx = WebKit2.WebContext.new_with_website_data_manager(wdm)
        self.ctx.connect("download-started", self._download)
        staged = bs.take_staged_cookies(self.profile)
        if staged:
            self._give_cookies(wdm.get_cookie_manager(), staged)
        return self.ctx

    def _give_cookies(self, cm, cookies):
        WebKit2, Soup = _webkit()
        now = time.time()
        for c in cookies:
            ck = Soup.Cookie.new(c["name"], c["value"], c["host"], c["path"], int(c["expires"] - now) if c["expires"] else -1)
            ck.set_secure(bool(c["secure"]))
            ck.set_http_only(bool(c["httponly"]))
            cm.add_cookie(ck, None, None, None)

    def _download(self, _ctx, dl):
        def decide(d, name):
            home = os.path.expanduser("~/Downloads")
            os.makedirs(home, exist_ok=True)
            base, ext = os.path.splitext(os.path.basename(name) or "download")
            dest, n = os.path.join(home, base + ext), 1
            while os.path.exists(dest):
                dest, n = os.path.join(home, "%s (%d)%s" % (base, n, ext)), n + 1
            d.set_destination(GLib.filename_to_uri(dest, None))
            self._say("Downloading to " + dest)
            return True
        dl.connect("decide-destination", decide)

    def _make_web(self, tab, related=None, shown=True):
        WebKit2, _Soup = _webkit()
        web = WebKit2.WebView.new_with_related_view(related) if related is not None else WebKit2.WebView.new_with_context(self._context())
        s = web.get_settings()
        s.set_enable_javascript(True)
        s.set_enable_webrtc(True)
        s.set_enable_media_stream(True)
        s.set_enable_mediasource(True)
        s.set_enable_webgl(True)
        s.set_media_playback_requires_user_gesture(False)
        s.set_javascript_can_open_windows_automatically(False)
        web.connect("notify::title", lambda w, _p: self._changed(tab))
        web.connect("notify::uri", lambda w, _p: self._changed(tab))
        web.connect("load-changed", lambda w, ev: self._loaded(tab, ev, WebKit2))
        web.connect("create", self._create)
        web.connect("close", lambda w: self._closed_by_page(w))
        web.connect("permission-request", self._permission)
        web.connect("decide-policy", self._policy, WebKit2)
        tab.web = web
        if shown:
            web.show()
            self.stack.add_named(web, str(id(tab)))
        return web

    # --- tabs ----------------------------------------------------------------------------------------------
    def new_tab(self, url="", title="", focus=False, select=True):
        tab = Tab(url, title)
        row = Gtk.ListBoxRow()
        tab.row, row.tab = row, tab
        box = Gtk.Box(spacing=2)
        box.set_margin_start(5)
        lab = label(bl.tab_title(title, url, 20), "tab", ellipsize=True)
        box.pack_start(lab, True, True, 0)
        close = Gtk.Button()
        img = Gtk.Image.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        img.set_pixel_size(10)
        close.set_image(img)
        close.set_relief(Gtk.ReliefStyle.NONE)
        close.get_style_context().add_class("compact")
        close.connect("clicked", lambda _b, t=tab: self.close_tab(t))
        box.pack_end(close, False, False, 0)
        row.add(box)
        row.connect("button-press-event", lambda _r, ev, t=tab: ev.button == 2 and (self.close_tab(t), True)[1])  # middle click closes
        row.show_all()
        tab.label = lab
        self.tabs.append(tab)
        self.list.add(row)
        if select:
            self.list.select_row(row)
        if focus:
            self.addr.grab_focus()
        return tab

    def _row_selected(self, _lb, row):
        if row is None:
            self.cur = None
            self.stack.set_visible_child_name("empty")
            return
        tab = row.tab
        self.cur, tab.last_used = tab, time.time()
        if tab.web is None and tab.url:
            self._wake(tab)
        self._enforce()
        if tab.web is not None:
            self.stack.set_visible_child(tab.web)
        else:
            self.stack.set_visible_child_name("empty")
        self.addr.set_text(tab.url)
        self._nav_state()

    def _wake(self, tab):
        """Reload an unloaded tab where it was: its history and scroll position come back, not just its address."""
        web = self._make_web(tab)
        if tab.state is not None:
            try:
                web.restore_session_state(tab.state)
                item = web.get_back_forward_list().get_current_item()
                if item is not None:
                    web.go_to_back_forward_list_item(item)
                    return
            except Exception:
                pass
        web.load_uri(tab.url)

    def _suspend(self, tab):
        w = tab.web
        if w is None:
            return
        try:
            tab.state = w.get_session_state()
        except Exception:
            tab.state = None
        self.stack.remove(w)
        w.destroy()
        tab.web = None
        tab.label.set_markup("<span alpha='55%%'>%s</span>" % GLib.markup_escape_text(bl.tab_title(tab.title, tab.url, 20)))

    def _busy(self, tab):
        w = tab.web
        return bool(w and (w.is_playing_audio() or w.get_camera_capture_state() != 0 or w.get_microphone_capture_state() != 0 or w.get_display_capture_state() != 0))

    def _enforce(self):
        """At most LIVE tabs keep a page engine (150 MB to 1 GB each); the least recently used are unloaded and wake
        instantly with their history. The open tab and any call or playing audio are never unloaded."""
        live = [(t, t.last_used, t is self.cur or self._busy(t)) for t in self.tabs if t.web is not None]
        for t in bl.lru_to_suspend(live, self.LIVE):
            self._suspend(t)

    LIVE = 4

    def close_tab(self, tab):
        if bl.may_open_in_tab(tab.url):
            self.closed.append((tab.title, tab.url))
            del self.closed[:-20]
        i = self.tabs.index(tab)
        self.tabs.remove(tab)
        if tab.web is not None:
            self.stack.remove(tab.web)
            tab.web.destroy()
        self.list.remove(tab.row)
        if self.cur is tab:
            self.cur = None
            if self.tabs:  # the tab you were last on, like Chrome, not whichever happens to sit next to it
                self.list.select_row(max(self.tabs, key=lambda t: t.last_used).row)
        self._save()

    def _go(self, text):
        url = bl.normalize(text)
        if not url:
            self._say("That is not an address xerm opens here.")
            return
        if bl.is_meeting(url) and self._meeting(url):
            return
        if self.cur is None:
            self.new_tab()
        tab = self.cur
        tab.url = url
        if tab.web is None:
            self._make_web(tab)
            self.stack.set_visible_child(tab.web)
        tab.web.load_uri(url)
        tab.web.grab_focus()

    def _reload(self, _b):
        if self.cur and self.cur.web:
            self.cur.web.reload()

    def _changed(self, tab):
        if tab.web is None or tab.label is None:  # (a sign-in popup is not a tab)
            return
        tab.url, tab.title = tab.web.get_uri() or tab.url, tab.web.get_title() or tab.title  # a page still loading has no title yet
        tab.label.set_text(bl.tab_title(tab.title, tab.url))
        tab.label.set_tooltip_text("%s\n%s" % (tab.title, tab.url))
        if tab is self.cur:
            if not self.addr.has_focus():
                self.addr.set_text(tab.url)
            self._nav_state()

    def _loaded(self, tab, ev, WebKit2):
        if ev == WebKit2.LoadEvent.FINISHED and tab.web is not None:
            tab.url, tab.title = tab.web.get_uri() or tab.url, tab.web.get_title() or ""
            if bl.may_open_in_tab(tab.url):
                bs.visit(self.profile, tab.url, tab.title)
            self._save()

    def _nav_state(self):
        w = self.cur.web if self.cur else None
        self.back.set_sensitive(bool(w and w.can_go_back()))
        self.fwd.set_sensitive(bool(w and w.can_go_forward()))
        marked = bool(self.cur and any(u == self.cur.url for _t, u, _f in bs.bookmarks(self.profile)))
        self.star.set_image(Gtk.Image.new_from_icon_name("starred-symbolic" if marked else "non-starred-symbolic", Gtk.IconSize.MENU))

    def _create(self, parent, nav):
        """A page asked for a new window. A link opens as a tab. A script's window.open (a sign-in popup, 'Continue
        with Google') opens as a small window that stays connected to the page, so the sign-in can hand back its result."""
        WebKit2, _ = _webkit()
        uri = nav.get_request().get_uri() if hasattr(nav, "get_request") else ""
        if uri and bl.is_meeting(uri) and self._meeting(uri):
            return None
        link = nav.get_navigation_type() == WebKit2.NavigationType.LINK_CLICKED
        if link:
            tab = self.new_tab(select=True)
            web = self._make_web(tab, related=parent)
            self.stack.set_visible_child(web)
            return web
        tab = Tab()
        web = self._make_web(tab, related=parent, shown=False)
        win = Gtk.Window(title="Sign in")
        win.set_transient_for(self.get_toplevel())
        win.set_default_size(520, 680)
        win.add(web)
        web.show()
        win.connect("destroy", lambda _w: setattr(tab, "web", None))
        web.popup_window = win
        win.show_all()
        return web

    def _closed_by_page(self, web):
        """window.close(): a sign-in popup finishing, or a page closing its own tab."""
        win = getattr(web, "popup_window", None)
        if win is not None:
            win.destroy()
            return
        for t in list(self.tabs):
            if t.web is web:
                self.close_tab(t)
                return

    def _meeting(self, uri):
        """Calls need WebRTC, which this web engine does not have: the link opens in Chrome as a bare app window on
        the matching Chrome profile, where the user is already signed in."""
        import subprocess
        prof = next((p.get("chrome", "") for p in bs.profiles() if p["id"] == self.profile), "")
        try:
            subprocess.Popen(bl.chrome_command(uri, prof), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            self._say("Could not start Chrome for the call: %s" % e)
            return False
        self._say("Opened the call in Chrome.")
        return True

    def _policy(self, _w, decision, dtype, WebKit2):
        if dtype == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri() or ""
            if uri and bl.is_meeting(uri) and self._meeting(uri):
                decision.ignore()
                return True
            if uri and not bl.may_open_in_tab(uri) and not uri.startswith(("about:", "blob:", "data:")):
                decision.ignore()  # file:, javascript: and app links never navigate the tab
                return True
        return False

    def _permission(self, web, req):
        """Camera, microphone and screen sharing are asked about, once per site, and remembered while xerm runs."""
        WebKit2, _ = _webkit()
        if isinstance(req, WebKit2.UserMediaPermissionRequest):
            host = bl.host_of(web.get_uri())
            what = []
            if WebKit2.UserMediaPermissionRequest.is_for_video_device(req):
                what.append("camera")
            if WebKit2.UserMediaPermissionRequest.is_for_audio_device(req):
                what.append("microphone")
            what = " and ".join(what) or "screen"
            key = (host, what)
            if key not in self._granted:
                dlg = Gtk.MessageDialog(transient_for=self.get_toplevel(), message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.NONE,
                                        text="Allow %s to use your %s?" % (host or "this page", what))
                dlg.add_buttons("Block", Gtk.ResponseType.NO, "Allow", Gtk.ResponseType.YES)
                self._granted[key] = dlg.run() == Gtk.ResponseType.YES
                dlg.destroy()
            (req.allow if self._granted[key] else req.deny)()
            return True
        return False

    def _sweep(self):
        """Unload tabs nobody has used for a while (never the open one, never one with a call or music playing)."""
        for tab in self.tabs:
            if tab.web is not None and bl.should_suspend(time.time() - tab.last_used, tab is self.cur, self._busy(tab), limit=600):
                self._suspend(tab)
        return True

    # --- address bar -----------------------------------------------------------------------------------------
    def _suggest(self, entry):
        if not entry.has_focus():
            return
        text = entry.get_text()
        items = bs.suggest(self.profile, text) if len(text) >= 2 and not text.startswith(("http://", "https://")) else []
        if self.pop is not None:
            self.pop.destroy()
            self.pop = None
        if not items:
            return
        self.pop = Gtk.Popover.new(entry)
        self.pop.set_modal(False)
        self.pop.set_position(Gtk.PositionType.BOTTOM)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for title, url, marked in items:
            b = Gtk.Button()
            b.set_relief(Gtk.ReliefStyle.NONE)
            inner = Gtk.Box(spacing=8)
            inner.pack_start(label(("★ " if marked else "") + bl.tab_title(title, url, 48), "", ellipsize=True), False, False, 0)
            inner.pack_start(label(url, "faint", ellipsize=True), True, True, 0)
            b.add(inner)
            b.connect("clicked", lambda _b, u=url: (self._hide_pop(), self._go(u)))
            box.pack_start(b, False, False, 0)
        box.show_all()
        self.pop.add(box)
        self.pop.show()

    def _hide_pop(self):
        if self.pop is not None:
            self.pop.destroy()
            self.pop = None

    def _addr_key(self, _w, ev):
        from gi.repository import Gdk
        if ev.keyval == Gdk.KEY_Escape:
            self._hide_pop()
        return False

    def _bookmark(self, _b):
        if not self.cur or not bl.may_open_in_tab(self.cur.url):
            return
        marks = bs.bookmarks(self.profile)
        if any(u == self.cur.url for _t, u, _f in marks):
            marks = [m for m in marks if m[1] != self.cur.url]
        else:
            marks.append((self.cur.title or self.cur.url, self.cur.url, "xerm"))
        bs.save_bookmarks(self.profile, marks)
        self._nav_state()

    # --- profiles, restore, import --------------------------------------------------------------------------
    def _fill_profiles(self):
        self._quiet = True
        self.profile_box.remove_all()
        for p in bs.profiles():
            self.profile_box.append(p["id"], p["name"] + (" · " + p["email"] if p.get("email") else ""))
        self.profile_box.set_active_id(self.profile if any(p["id"] == self.profile for p in bs.profiles()) else bs.profiles()[0]["id"])
        self._quiet = False

    def _profile_changed(self, combo):
        pid = combo.get_active_id()
        if getattr(self, "_quiet", False) or not pid or pid == self.profile:
            return
        self._save()
        for t in list(self.tabs):
            self.close_tab(t)
        self.profile, self.ctx = pid, None  # the new profile gets its own engine, cookies and tabs
        self._restore()

    def _restore(self):
        tabs = bs.get_tabs(self.profile)
        for title, url in tabs[:12]:  # opened as suspended tabs: nothing loads until you choose one
            self.new_tab(url, title, select=False)
        # nothing is selected, so nothing loads (a page engine process costs 150-300 MB): pick a tab to wake it

    def _save(self):
        bs.save_tabs(self.profile, [(t.title, t.url) for t in self.tabs if bl.may_open_in_tab(t.url)])

    def _import(self, btn):
        btn.set_sensitive(False)
        self._say("Reading Chrome… (your desktop may ask to unlock the keyring)")

        def work():
            try:
                res, err = bs.import_chrome(progress=lambda s: GLib.idle_add(self._say, s)), ""
            except Exception as e:  # a missing Chrome folder, a locked keyring
                res, err = None, str(e)
            GLib.idle_add(self._imported, btn, res, err)
        threading.Thread(target=work, daemon=True).start()

    def _imported(self, btn, res, err):
        btn.set_sensitive(True)
        if err:
            self._say("Import failed: " + err)
            return False
        total = lambda k: sum(r[k] for r in res)
        self._say("Imported %d profile%s: %d pages of history, %d bookmarks, %d logins, %d open tabs." % (
            len(res), "" if len(res) == 1 else "s", total("history"), total("bookmarks"), total("cookies"), total("tabs")))
        self.ctx = None
        self._fill_profiles()
        for t in list(self.tabs):
            self.close_tab(t)
        self.profile = self.profile_box.get_active_id() or self.profile
        self._restore()
        return False

    def _say(self, text):
        self.msg.set_text(text)
        return False

    def _key(self, _w, ev):
        """Browser shortcuts. They are caught at the window, so they work while a page has the keyboard."""
        from gi.repository import Gdk
        if not self.get_mapped():
            return False
        ctrl, shift, alt = (bool(ev.state & m) for m in (Gdk.ModifierType.CONTROL_MASK, Gdk.ModifierType.SHIFT_MASK, Gdk.ModifierType.MOD1_MASK))
        k = Gdk.keyval_name(ev.keyval) or ""
        if ctrl and not alt and k.lower() == "l":
            self.addr.grab_focus()
            return True
        if ctrl and not alt and k.lower() == "t" and not shift:
            self.new_tab(focus=True)
            return True
        if ctrl and k.lower() == "t" and shift and self.closed:
            title, url = self.closed.pop()
            self.new_tab(url, title)
            return True
        if ctrl and k.lower() == "w" and self.cur:
            self.close_tab(self.cur)
            return True
        if (ctrl and k.lower() == "r") or k == "F5":
            self._reload(None)
            return True
        if alt and k in ("Left", "Right") and self.cur and self.cur.web:
            (self.cur.web.go_back if k == "Left" else self.cur.web.go_forward)()
            return True
        if ctrl and k in ("Tab", "ISO_Left_Tab", "Page_Down", "Page_Up") and self.tabs:
            step = -1 if (k in ("ISO_Left_Tab", "Page_Up") or shift) else 1
            self.list.select_row(bl.cycle(self.tabs, self.cur, step).row)
            return True
        if (ctrl or alt) and k in "123456789" and len(k) == 1 and self.tabs:
            i = int(k) - 1
            self.list.select_row(self.tabs[min(i, len(self.tabs) - 1) if k != "9" else -1].row)
            return True
        return False
