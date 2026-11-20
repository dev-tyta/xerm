import os
import re
import subprocess
import threading
import time

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk

from . import browser_logic as bl
from . import browser_pages as bp
from . import browser_theme as bt
from . import browser_vpn as bv
from . import browser_agents as ba
from . import browser_extras as ex
from . import browser_store as bs
from .board import label

_WK = None
HOME = "xerm://home"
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


def fit(text, css="", chars=40, expand_ok=True):
    """A label that can never make its container wider than `chars` characters: it is cut with an ellipsis instead.
    (A GTK label asks for its whole text as its width unless told otherwise; one long address then fills the screen.)"""
    l = label(text, css, ellipsize=True)
    l.set_max_width_chars(chars)
    l.set_width_chars(min(chars, 6))
    l.set_single_line_mode(True)
    return l


def urlparse_safe(url):
    """(host, port) of an address, or None."""
    from urllib.parse import urlparse
    try:
        u = urlparse(url or "")
        return (u.hostname, u.port) if u.hostname and u.port else None
    except ValueError:
        return None


def avatar_icon(path, name, size=20):
    """A round picture for a profile: its Google photo, or a coloured disc with the first letter."""
    import cairo
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    cr = cairo.Context(surf)
    cr.arc(size / 2, size / 2, size / 2, 0, 6.2832)
    cr.clip()
    try:
        Gdk.cairo_set_source_pixbuf(cr, GdkPixbuf.Pixbuf.new_from_file_at_scale(path, size, size, False), 0, 0)
        cr.paint()
    except Exception:
        h = sum(map(ord, name)) * 47
        cr.set_source_rgb(0.25 + (h % 5) * 0.1, 0.35 + (h // 5 % 5) * 0.08, 0.55 + (h // 25 % 4) * 0.1)
        cr.paint()
        cr.set_source_rgb(1, 1, 1)
        cr.select_font_face("sans-serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(size * 0.55)
        ch = (name[:1] or "?").upper()
        ext = cr.text_extents(ch)
        cr.move_to((size - ext.width) / 2 - ext.x_bearing, (size - ext.height) / 2 - ext.y_bearing)
        cr.show_text(ch)
    return Gdk.pixbuf_get_from_surface(surf, 0, 0, size, size)


class Tab:
    """One tab: its address and title always, its web view only while it is loaded (a suspended tab keeps just the address)."""

    def __init__(self, url="", title=""):
        self.url, self.title, self.web, self.last_used = url, title, None, time.time()
        self.state = None  # the page's history and scroll, kept while the tab is unloaded
        self.row = self.label = self.spin = self.embed = self.icon = self.close = None
        self.loading = False
        self.profile = ""
        self.error_uri = None
        self.agent = None  # key of the agent working in this tab
        self.group = ""    # name of the tab group it belongs to
        self.cancels = 0
        self.doc = False   # a document you opened: agents never see or drive it
        self.netlog = []
        self.viewport = None


class Holder(Gtk.Bin):
    """Holds a page view. It asks for almost no size of its own (a web view otherwise asks for as much width as it last had,
    so it could never shrink), and when a device width is set it asks for exactly that, so the page is laid out at it."""
    __gtype_name__ = "XermHolder"

    def __init__(self):
        super().__init__()
        self.set_has_window(False)
        self.want = None  # device width, or None to fill

    def do_get_preferred_width(self):
        w = self.want or 1
        return (1, w)

    def do_get_preferred_height(self):
        return (1, 1)

    def do_size_allocate(self, alloc):
        self.set_allocation(alloc)
        child = self.get_child()
        if child is not None and child.get_visible():
            child.size_allocate(alloc)


class State:
    """One profile's tabs. Every profile keeps its own tab list, current tab and web engine, so switching profile only
    changes which list is shown: nothing is closed, and each profile's pages keep their own logins."""

    def __init__(self, pid):
        self.pid, self.tabs, self.cur, self.ctx, self.closed, self.restored = pid, [], None, None, [], False
        self.groups = {}   # name -> {"color", "collapsed"}, in the order they were made
        self.headers = {}  # name -> the header row in the tab list
        self.list = Gtk.ListBox()
        self.list.set_selection_mode(Gtk.SelectionMode.SINGLE)


def _delegate(name):
    return property(lambda self: getattr(self.st, name), lambda self, v: setattr(self.st, name, v))


class BrowserView(Gtk.Box):
    """The browser tab of xerm. Vertical tabs, one profile per Chrome identity (separate logins), history and
    bookmarks brought over from Chrome, WebRTC for calls, and tabs nobody is using unloaded to save memory."""

    def __init__(self, client=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.client = client  # the daemon connection (VPN); None in tests
        self._vpn = {"state": "off"}
        self._vpn_locs = []
        self.get_style_context().add_class("br")
        self._theme_css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self._theme_css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        self._theme_css.load_from_data(bt.chrome_css(bs.settings()["theme"]))
        self.profile = bs.profiles()[0]["id"]
        self.states = {}
        self.st = None
        self._file_roots = set()
        self._dls = []
        self._ucms = []
        self._ad_filter = None
        self._mem_text = ""
        self._granted = {}
        bar = self.toolbar = Gtk.Box(spacing=3)
        for m in ("start", "end", "top", "bottom"):
            getattr(bar, "set_margin_" + m)(3)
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
        self.zoom_btn = Gtk.Button(label="100%")
        self.zoom_btn.set_relief(Gtk.ReliefStyle.NONE)
        self.zoom_btn.get_style_context().add_class("compact")
        self.zoom_btn.set_tooltip_text("Zoom for this site. Click to reset.")
        self.zoom_btn.connect("clicked", lambda _b: self._zoom(0))
        self.zoom_btn.set_no_show_all(True)
        bar.pack_start(self.zoom_btn, False, False, 0)
        self.dl_btn = Gtk.MenuButton()
        self.dl_btn.set_image(Gtk.Image.new_from_icon_name("folder-download-symbolic", Gtk.IconSize.MENU))
        self.dl_btn.set_relief(Gtk.ReliefStyle.NONE)
        self.dl_btn.get_style_context().add_class("compact")
        self.dl_btn.set_tooltip_text("Downloads")
        self.dl_btn.set_no_show_all(True)
        self.dl_btn.set_popover(self._downloads_popover())
        bar.pack_start(self.dl_btn, False, False, 0)
        self.shield = Gtk.MenuButton()
        self.shield.set_image(Gtk.Image.new_from_icon_name("security-low-symbolic", Gtk.IconSize.MENU))
        self.shield.set_relief(Gtk.ReliefStyle.NONE)
        self.shield.get_style_context().add_class("compact")
        self.shield.set_tooltip_text("VPN: off")
        self.shield.set_popover(self._vpn_popover())
        bar.pack_start(self.shield, False, False, 0)
        self.hist = Gtk.MenuButton()
        self.hist.set_image(Gtk.Image.new_from_icon_name("document-open-recent-symbolic", Gtk.IconSize.MENU))
        self.hist.set_relief(Gtk.ReliefStyle.NONE)
        self.hist.set_tooltip_text("History")
        self.hist.get_style_context().add_class("compact")
        self.hist.set_popover(self._history_popover())
        bar.pack_start(self.hist, False, False, 0)
        self.gear = Gtk.MenuButton()
        self.gear.set_image(Gtk.Image.new_from_icon_name("preferences-system-symbolic", Gtk.IconSize.MENU))
        self.gear.set_relief(Gtk.ReliefStyle.NONE)
        self.gear.set_tooltip_text("Browser settings")
        self.gear.get_style_context().add_class("compact")
        self.gear.set_popover(self._settings_popover())
        bar.pack_start(self.gear, False, False, 0)
        self.who = Gtk.MenuButton()
        self.who.set_relief(Gtk.ReliefStyle.NONE)
        self.who.get_style_context().add_class("compact")
        bar.pack_start(self.who, False, False, 0)
        self.privbtn = Gtk.Button()
        self.privbtn.set_relief(Gtk.ReliefStyle.NONE)
        self.privbtn.get_style_context().add_class("compact")
        self.privbtn.connect("clicked", lambda _b: self.toggle_private())
        self._private_ui()
        bar.pack_start(self.privbtn, False, False, 0)
        self.pack_start(bar, False, False, 0)
        self.find_bar = Gtk.Box(spacing=6)  # find in page (Ctrl+F)
        self.find_bar.get_style_context().add_class("fillbar")
        self.find_entry = Gtk.SearchEntry(placeholder_text="Find in page")
        self.find_count = label("", "dim")
        fprev = self._tool("go-up-symbolic", "Previous match (Shift+Enter)", lambda _b: self._find_step(-1))
        fnext = self._tool("go-down-symbolic", "Next match (Enter)", lambda _b: self._find_step(1))
        fclose = self._tool("window-close-symbolic", "Close (Esc)", lambda _b: self._find_close())
        for w_ in (self.find_entry,):
            self.find_bar.pack_start(w_, False, False, 0)
        self.find_bar.pack_start(self.find_count, False, False, 4)
        for w_ in (fprev, fnext):
            self.find_bar.pack_start(w_, False, False, 0)
        self.find_bar.pack_end(fclose, False, False, 0)
        self.find_entry.set_size_request(260, -1)
        self.find_entry.connect("search-changed", lambda e: self._find_run(e.get_text()))
        self.find_entry.connect("activate", lambda _e: self._find_step(1))
        self.find_entry.connect("key-press-event", lambda _e, ev: (self._find_close(), True)[1] if ev.keyval == Gdk.KEY_Escape else (self._find_step(-1), True)[1] if ev.keyval == Gdk.KEY_Return and ev.state & Gdk.ModifierType.SHIFT_MASK else False)
        self.find_bar.set_no_show_all(True)
        self.pack_start(self.find_bar, False, False, 0)
        self.fillbar = Gtk.Box(spacing=6)  # offers saved logins for the page's sign-in form
        self.fillbar.get_style_context().add_class("fillbar")
        self.fillbar.set_no_show_all(True)
        self.pack_start(self.fillbar, False, False, 0)
        self.load = Gtk.ProgressBar()  # a thin line under the toolbar that fills while the page loads
        self.load.get_style_context().add_class("load")
        self.load.set_no_show_all(True)
        self.pack_start(self.load, False, False, 0)
        body = Gtk.Box()
        side = self.side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        side.set_size_request(138, -1)
        side.get_style_context().add_class("tabbar")
        self.lists = Gtk.Stack()  # one tab list per profile
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.add(self.lists)
        self._use(self.profile)
        side.pack_start(sw, True, True, 0)
        foot = Gtk.Box(spacing=2)
        new = self.newtab = Gtk.Button(label="+ New tab")
        new.connect("clicked", lambda _b: self.new_tab(focus=True))
        foot.pack_start(new, True, True, 0)
        self.fold = Gtk.Button()
        self.fold.set_relief(Gtk.ReliefStyle.NONE)
        self.fold.get_style_context().add_class("compact")
        self.fold.connect("clicked", lambda _b: self.set_collapsed(not self.collapsed))
        foot.pack_end(self.fold, False, False, 0)
        side.pack_end(foot, False, False, 0)
        body.pack_start(side, False, False, 0)
        self.stack = Gtk.Stack()
        self.empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)  # shown while no tab is open
        self.empty.set_halign(Gtk.Align.CENTER)
        self.empty.set_valign(Gtk.Align.CENTER)
        self.stack.add_named(self.empty, "empty")
        self.overlay = Gtk.Overlay()  # sign-in cards and prompts sit on top of the page, inside xerm
        self.overlay.add(self.stack)
        self._cards = []
        body.pack_start(self.overlay, True, True, 0)
        self.pack_start(body, True, True, 0)
        # what agents are doing in this browser: a bar while they work, and the list of every step
        self.bridge = None
        self.agent_bar = Gtk.Box(spacing=8)
        self.agent_bar.get_style_context().add_class("fillbar")
        self.agent_text = fit("", "", 110)
        self.agent_bar.pack_start(label("\u25cf", "agentdot"), False, False, 0)
        self.agent_bar.pack_start(self.agent_text, True, True, 0)
        self.steps_btn = Gtk.ToggleButton(label="Steps")
        self.steps_btn.get_style_context().add_class("compact")
        self.steps_btn.connect("toggled", lambda b: self.steps.set_reveal_child(b.get_active()))
        self.pause_btn = Gtk.Button(label="Pause agents")
        self.pause_btn.get_style_context().add_class("compact")
        self.pause_btn.connect("clicked", lambda _b: self.bridge and self.bridge.set_paused(not self.bridge.paused))
        copy = Gtk.Button(label="Copy log")
        copy.get_style_context().add_class("compact")
        copy.connect("clicked", lambda _b: self._copy_steps())
        for b_ in (copy, self.pause_btn, self.steps_btn):
            self.agent_bar.pack_end(b_, False, False, 0)
        self.agent_bar.set_no_show_all(True)
        self.steps_list = Gtk.ListBox()
        self.steps_list.set_selection_mode(Gtk.SelectionMode.NONE)
        ssw = Gtk.ScrolledWindow()
        ssw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        ssw.set_min_content_height(110)
        ssw.set_max_content_height(220)
        ssw.add(self.steps_list)
        self.steps_scroll = ssw
        self.steps = Gtk.Revealer()
        self.steps.add(ssw)
        self.steps.set_reveal_child(False)
        self.msg = fit("", "faint", 120)
        self.msg.set_margin_start(6)
        self.pack_end(self.msg, False, False, 0)
        self.pack_end(self.steps, False, False, 0)
        self.pack_start(self.agent_bar, False, False, 0)
        self.reorder_child(self.agent_bar, 2)  # under the toolbar and its progress line, above the page
        self.pop = None
        self._fill_profiles()
        self.collapsed = bs.settings()["tabs_collapsed"]
        if bs.settings()["block_ads"]:
            self._load_ad_filter()
        self._restore()
        self._refresh_empty()
        self.set_collapsed(self.collapsed)
        GLib.timeout_add_seconds(60, self._sweep)
        GLib.timeout_add_seconds(5, self._pressure_tick)
        if self.client is not None:
            GLib.timeout_add_seconds(6, self._vpn_refresh)
        self.connect("realize", lambda w: w.get_toplevel().connect("key-press-event", self._key))

    tabs, cur, ctx, closed = _delegate("tabs"), _delegate("cur"), _delegate("ctx"), _delegate("closed")

    @property
    def list(self):
        return self.st.list

    def _use(self, pid):
        """Make `pid` the shown profile, creating its (empty) tab list the first time."""
        if pid not in self.states:
            st = State(pid)
            st.list.connect("row-selected", lambda _lb, row, st=st: st is self.st and self._row_selected(row))
            st.list.set_sort_func(lambda a, b, st=st: self._sort_rows(st, a, b))
            st.list.set_filter_func(lambda row, st=st: self._row_visible(st, row))
            st.list.connect("button-press-event", lambda lb, ev, st=st: self._list_press(st, lb, ev))
            st.list.show()
            self.lists.add_named(st.list, pid)
            self.states[pid] = st
        self.profile, self.st = pid, self.states[pid]
        self.lists.set_visible_child_name(pid)

    # --- tab groups --------------------------------------------------------------------------------------------
    def _sort_rows(self, st, a, b):
        """Ungrouped tabs first, then each group (header, then its tabs) in the order the groups were made."""
        def key(row):
            name = getattr(row, "head", None)
            if name is not None:
                return (list(st.groups).index(name) if name in st.groups else 999, -1)
            tab = getattr(row, "tab", None)
            if tab is None or not tab.group or tab.group not in st.groups:
                return (-1, st.tabs.index(tab) if tab in st.tabs else 0)
            return (list(st.groups).index(tab.group), st.tabs.index(tab))
        ka, kb = key(a), key(b)
        return (ka > kb) - (ka < kb)

    def _row_visible(self, st, row):
        tab = getattr(row, "tab", None)
        return not (tab is not None and tab.group in st.groups and st.groups[tab.group]["collapsed"])

    def _refresh_groups(self, save=True):
        """Create or drop group header rows, redraw tab colours, re-sort, and remember."""
        st = self.st
        used = {t.group for t in st.tabs if t.group in st.groups}
        for name in list(st.headers):
            if name not in used or name not in st.groups:
                st.list.remove(st.headers.pop(name))
        for name in st.groups:
            if name in used and name not in st.headers:
                st.headers[name] = self._make_header(st, name)
                st.list.add(st.headers[name])
        for name in list(st.groups):
            if name not in used and not any(t.group == name for t in st.tabs):
                del st.groups[name]  # a group with no tabs disappears
        for name, row in st.headers.items():
            n = sum(1 for t in st.tabs if t.group == name)
            g = st.groups[name]
            row.head_label.set_markup("<span foreground='%s'>\u25cf</span>  %s  <span alpha='55%%'>%d</span>" % (g["color"], GLib.markup_escape_text(name), n))
            row.chev.set_from_icon_name("pan-end-symbolic" if g["collapsed"] else "pan-down-symbolic", Gtk.IconSize.MENU)
        for t in st.tabs:
            if t.row is not None and t.icon is not None:
                col = st.groups[t.group]["color"] if t.group in st.groups else None
                t.row.set_name("tab-g-" + col[1:] if col else "")
                self._tint_row(t.row, col)
        st.list.invalidate_sort()
        st.list.invalidate_filter()
        if save:
            self._save()

    def _tint_row(self, row, col):
        """A coloured stripe on the left edge of a grouped tab."""
        prov = getattr(row, "_tint", None)
        if prov is None:
            prov = row._tint = Gtk.CssProvider()
            row.get_style_context().add_provider(prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        prov.load_from_data((("row { box-shadow: inset 3px 0 0 %s; }" % col) if col else "row { box-shadow: none; }").encode())

    def _make_header(self, st, name):
        row = Gtk.ListBoxRow()
        row.head = name
        row.set_selectable(False)
        row.set_activatable(False)
        box = Gtk.Box(spacing=4)
        box.set_margin_start(4)
        row.head_label = label("", "dim", ellipsize=True)
        box.pack_start(row.head_label, True, True, 0)
        row.chev = Gtk.Image.new_from_icon_name("pan-down-symbolic", Gtk.IconSize.MENU)
        box.pack_end(row.chev, False, False, 4)
        ev = Gtk.EventBox()
        ev.add(box)
        row.add(ev)
        row.show_all()
        ev.connect("button-press-event", lambda _w, e, n=name: self._header_press(n, e))
        return row

    def _header_press(self, name, ev):
        if ev.button == 3:
            return self._header_menu(ev, name)
        if ev.button == 1:
            g = self.st.groups.get(name)
            if g is not None:
                g["collapsed"] = not g["collapsed"]
                self._refresh_groups()
        return True

    def _header_menu(self, ev, name):
        from . import ctxmenu
        g = self.st.groups.get(name, {})
        members = [t for t in self.tabs if t.group == name]
        return ctxmenu.show(ev, [
            ("Expand group" if g.get("collapsed") else "Collapse group", lambda: self._header_press(name, type("E", (), {"button": 1})())),
            ("Rename group\u2026", lambda: self._group_dialog(None, rename=name)),
            None,
            ("Ungroup the tabs", lambda: self._ungroup(name)),
            ("Close the group", lambda: [self.close_tab(t) for t in members])])

    def set_tab_group(self, tab, name):
        if name and name not in self.st.groups:
            self.st.groups[name] = {"color": bs.GROUP_COLORS[len(self.st.groups) % len(bs.GROUP_COLORS)], "collapsed": False}
        tab.group = name or ""
        self._refresh_groups()

    def _ungroup(self, name):
        for t in self.tabs:
            if t.group == name:
                t.group = ""
        self.st.groups.pop(name, None)
        self._refresh_groups()

    def group_by_site(self, tab):
        """Put every open tab of this tab's site in a group named after the site."""
        host = bl.host_of(tab.url).split(":")[0].removeprefix("www.")
        if not host:
            return
        for t in self.tabs:
            if bl.host_of(t.url).split(":")[0].removeprefix("www.") == host:
                self.set_tab_group(t, host)

    def _group_dialog(self, tab, rename=None):
        """A card to name a new group (and pick its colour), or to rename one."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        name = Gtk.Entry(placeholder_text="Group name", text=rename or "")
        box.pack_start(name, False, False, 0)
        picked = {"c": (self.st.groups.get(rename) or {}).get("color") or bs.GROUP_COLORS[len(self.st.groups) % len(bs.GROUP_COLORS)]}
        sw = Gtk.Box(spacing=4)
        for col in bs.GROUP_COLORS:
            b = Gtk.Button(label="\u25cf" if col == picked["c"] else " ")
            b.get_style_context().add_class("compact")
            prov = Gtk.CssProvider()
            prov.load_from_data(("button { background-image: none; background-color: %s; color: #000; min-width: 22px; border-radius: 11px; }" % col).encode())
            b.get_style_context().add_provider(prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

            def choose(_b, c=col, btns=sw):
                picked["c"] = c
                for x in btns.get_children():
                    x.set_label(" ")
                _b.set_label("\u25cf")
            b.connect("clicked", choose)
            sw.pack_start(b, False, False, 0)
        box.pack_start(sw, False, False, 0)
        row = Gtk.Box(spacing=6)
        ok, no = Gtk.Button(label="Rename" if rename else "Create group"), Gtk.Button(label="Cancel")
        row.pack_end(ok, False, False, 0)
        row.pack_end(no, False, False, 0)
        box.pack_start(row, False, False, 0)
        card = self._card("Rename group" if rename else "New tab group", box, 340)
        no.connect("clicked", lambda _b: self._drop_card(card))

        def go(_b):
            text = name.get_text().strip()[:30]
            self._drop_card(card)
            if not text:
                return
            if rename:
                if rename in self.st.groups:
                    g = self.st.groups.pop(rename)
                    g["color"] = picked["c"]
                    self.st.groups[text] = g
                    for t in self.tabs:
                        if t.group == rename:
                            t.group = text
                    if rename in self.st.headers:
                        self.st.list.remove(self.st.headers.pop(rename))
                    self._refresh_groups()
            else:
                self.st.groups[text] = {"color": picked["c"], "collapsed": False}
                self.set_tab_group(tab, text)
        ok.connect("clicked", go)
        name.connect("activate", go)
        name.grab_focus()

    def _list_press(self, st, lb, ev):
        if ev.type != Gdk.EventType.BUTTON_PRESS or ev.button != 3 or st is not self.st:
            return False
        row = lb.get_row_at_y(int(ev.y))
        if row is None:
            return self._blank_menu(ev)
        lb.select_row(row)
        return self._tab_menu(ev, row)

    def agent_tabs(self):
        """The tabs an agent may see and drive: everything except documents you opened."""
        return [t for t in self.tabs if not t.doc]

    def agent_cur(self):
        """The tab an agent acts on: the one you are on, or, while you read a document, the last tab that is not one."""
        if self.cur is not None and not self.cur.doc:
            return self.cur
        mine = [t for t in self.agent_tabs() if t.web is not None]
        return max(mine, key=lambda t: t.last_used) if mine else None

    def _all_tabs(self):
        return [t for st in self.states.values() for t in st.tabs]

    collapsed = False

    def _site_icon(self, pid, url):
        """The site's icon from the cache, or a coloured letter until the site's own icon arrives."""
        if bl.is_internal(url) or not url:  # xerm's own pages carry the xerm logo
            from . import logo
            pb = logo.pixbuf("mark", 16, bt.get(bs.settings()["theme"])["scheme"])
            if pb is not None:
                return pb
        host = bl.host_of(url)
        path = bs.icon_path(pid, host) if host else ""
        try:
            return GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 16, 16, True)
        except Exception:
            return avatar_icon("", (host or "new").removeprefix("www."), 16)

    ICON_JS = r"""(() => { const abs = (u) => { try { return new URL(u, location.href).href; } catch (e) { return ''; } };
      const links = Array.from(document.querySelectorAll('link[rel~=icon],link[rel=apple-touch-icon],link[rel=apple-touch-icon-precomposed]')).map((l) => ({
        u: abs(l.href), s: parseInt(((l.sizes && l.sizes.value) || '').split('x')[0]) || 0, svg: /svg/.test(l.type || '') || /\.svg/.test(l.href)}));
      links.sort((a, b) => (b.svg - a.svg) || (b.s - a.s));
      const out = links.map((l) => l.u); out.push(abs('/favicon.ico'));
      const og = document.querySelector('meta[property="og:image"],meta[name="twitter:image"]'); if (og) out.push(abs(og.content));
      const logo = document.querySelector('header img[src], nav img[src], a[href="/"] img[src], img[class*=logo i], img[alt*=logo i], img[id*=logo i]');
      if (logo) out.push(abs(logo.currentSrc || logo.src));
      return JSON.stringify(out.filter(Boolean)); })()"""

    def _icon_fallback(self, tab):
        """The engine does not always hand over a site's icon (a slow or odd site, or none declared). A few seconds after the
        page loads, if no icon is saved for the site, read the page's own icon links (and its logo) and fetch the best one."""
        host = bl.host_of(tab.url).split(":")[0]
        if not host or not bl.may_open_in_tab(tab.url) or tab.web is None:
            return

        def later():
            if tab.web is None or os.path.exists(bs.icon_path(tab.profile or self.profile, host)):
                return False
            pid = tab.profile or self.profile

            def got(w, res, _d):
                try:
                    import json
                    links = json.loads(w.evaluate_javascript_finish(res).to_string())
                except Exception:
                    return
                import threading
                threading.Thread(target=self._fetch_icon, args=(pid, host, links, tab), daemon=True).start()
            tab.web.evaluate_javascript(self.ICON_JS, -1, None, None, None, got, None)
            return False
        GLib.timeout_add_seconds(3, later)

    def _fetch_icon(self, pid, host, links, tab):
        import urllib.request
        for url in links[:6]:
            if not url.startswith(("http://", "https://")):
                continue
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 xerm"})
                data = urllib.request.urlopen(req, timeout=6).read(600000)
                loader = GdkPixbuf.PixbufLoader()
                loader.write(data)
                loader.close()
                pb = loader.get_pixbuf()
                if pb is None or min(pb.get_width(), pb.get_height()) < 12:  # a 1-pixel tracking image is not an icon
                    continue
                pb.scale_simple(32, 32, GdkPixbuf.InterpType.BILINEAR).savev(bs.icon_path(pid, host), "png", [], [])
                GLib.idle_add(lambda: (tab.icon is not None and tab.icon.set_from_pixbuf(self._site_icon(pid, tab.url)), False)[1])
                return
            except Exception:
                continue

    def _favicon(self, tab):
        w = tab.web
        surf = w.get_favicon() if w is not None else None
        if surf is None or tab.icon is None:
            return
        try:
            pb = Gdk.pixbuf_get_from_surface(surf, 0, 0, surf.get_width(), surf.get_height())
            small = pb.scale_simple(16, 16, GdkPixbuf.InterpType.BILINEAR)
            tab.icon.set_from_pixbuf(small)
            host = bl.host_of(tab.url)
            if host:
                pb.scale_simple(32, 32, GdkPixbuf.InterpType.BILINEAR).savev(bs.icon_path(tab.profile or self.profile, host), "png", [], [])
        except Exception:
            pass

    def set_collapsed(self, on):
        """Collapse the tab list to icons only, or expand it again."""
        self.collapsed = bool(on)
        self.side.set_size_request(40 if on else 138, -1)
        for t in self._all_tabs():
            t.label.set_visible(not on)
            t.close.set_visible(not on)
        self.newtab.set_label("+" if on else "+ New tab")
        self.fold.set_image(Gtk.Image.new_from_icon_name("go-next-symbolic" if on else "go-previous-symbolic", Gtk.IconSize.MENU))
        self.fold.set_tooltip_text("Show tab names" if on else "Show icons only")
        cur = bs.settings()
        cur["tabs_collapsed"] = self.collapsed
        bs.save_settings(cur)

    def set_theme(self, name):
        """Re-colour the browser's toolbar and tabs, and the pages xerm draws, from a theme."""
        s = bs.settings()
        s["theme"] = name if name in bt.THEMES else bt.DEFAULT
        bs.save_settings(s)
        self._theme_css.load_from_data(bt.chrome_css(s["theme"]))
        for t in self._all_tabs():
            if t.web is not None and bl.is_internal(t.web.get_uri() or ""):
                t.web.reload()

    # --- what agents are doing here ---------------------------------------------------------------------------
    def bind_bridge(self, bridge):
        """Follow the agent bridge: show a bar while an agent works, and every step it took."""
        self.bridge = bridge
        self.agent_strip = ba.Strip(self, bridge)  # one avatar per agent; click for what it is doing and looking at
        self.agent_strip.set_no_show_all(True)
        self.toolbar.pack_start(self.agent_strip, False, False, 0)
        self.toolbar.reorder_child(self.agent_strip, 4)
        bridge.listeners.append(lambda: GLib.idle_add(self._agent_changed))
        self._agent_hide_id = 0

    def _agent_changed(self):
        b = self.bridge
        if b is None or not b.log:
            return False
        last = b.log[-1]
        who = last["agent"]
        running = last["state"] == "running"
        self.agent_text.set_text("%s %s \u00b7 %s%s" % (who, "is working in the browser" if running else "last step", last["summary"],
                                                          "" if running else "  (%s)" % ("failed" if last["state"] == "error" else "%d ms" % last["ms"])))
        self.pause_btn.set_label("Resume agents" if b.paused else "Pause agents")
        self.agent_bar.show_all()
        self.agent_bar.set_visible(True)
        if last["state"] == "error":
            self.steps_btn.set_active(True)  # a failed step opens the list so the problem is seen
        self._fill_steps()
        if self._agent_hide_id:
            GLib.source_remove(self._agent_hide_id)
        self._agent_hide_id = GLib.timeout_add_seconds(90, self._agent_idle)
        return False

    def _agent_idle(self):
        self._agent_hide_id = 0
        if self.bridge is not None and not self.bridge.paused and not self.bridge.active(within=80):
            self.agent_bar.hide()
        return False

    def show_tab(self, tab):
        """Go to a tab (an agent's, for instance), whichever profile it is in."""
        for pid, st in self.states.items():
            if tab in st.tabs:
                if pid != self.profile:
                    self._switch_profile(pid)
                self.list.select_row(tab.row)
                return

    def tab_snapshot(self, tab, cb, width=340):
        """A picture of a tab as it looks now, even when the browser page is not on screen. cb(pixbuf), or cb(None) when the tab is unloaded."""
        w = tab.web
        if w is None:
            return cb(None)
        WebKit2, _ = _webkit()

        def finished(web, res, _d):
            try:
                surf = web.get_snapshot_finish(res)
                pb = Gdk.pixbuf_get_from_surface(surf, 0, 0, surf.get_width(), surf.get_height())
                cb(pb.scale_simple(width, max(1, round(pb.get_height() * width / pb.get_width())), GdkPixbuf.InterpType.BILINEAR))
            except Exception:
                cb(None)
        w.get_snapshot(WebKit2.SnapshotRegion.VISIBLE, WebKit2.SnapshotOptions.NONE, None, finished, None)

    def _fill_steps(self):
        for r in self.steps_list.get_children():
            r.destroy()
        for e in self.bridge.log[-80:]:
            row = Gtk.Box(spacing=8)
            mark = {"running": "\u2026", "ok": "\u2713", "error": "\u2715"}[e["state"]]
            row.pack_start(label(time.strftime("%H:%M:%S", time.localtime(e["t"])), "faint"), False, False, 0)
            row.pack_start(label(mark, "agent-" + e["state"]), False, False, 0)
            row.pack_start(fit(e["summary"], "", 70), True, True, 0)
            row.pack_end(label("%d ms" % e["ms"] if e["state"] != "running" else "", "faint"), False, False, 0)
            row.set_tooltip_text("%s\n%s" % (e["agent"], e["result"] or "running\u2026"))
            self.steps_list.add(row)
        self.steps_list.show_all()
        adj = self.steps_scroll.get_vadjustment()
        GLib.idle_add(lambda: (adj.set_value(adj.get_upper()), False)[1])

    def _copy_steps(self):
        from . import ctxmenu
        ctxmenu.copy_text("\n".join("%s  %-8s %s  [%s] %s" % (time.strftime("%H:%M:%S", time.localtime(e["t"])), e["agent"], e["summary"], e["state"], e["result"]) for e in self.bridge.log))
        self._say("Copied the agent steps.")

    # --- ads, reading view, saved logins, tasks, memory --------------------------------------------------------------
    def _load_ad_filter(self, then=None):
        """Compile the ad and tracker block list once (the engine keeps it on disk) and apply it to every page view."""
        WebKit2, _ = _webkit()
        d = os.path.join(bs.root(), "filters")
        os.makedirs(d, mode=0o700, exist_ok=True)
        store = WebKit2.UserContentFilterStore.new(d)

        def saved(st, res, _d):
            try:
                self._ad_filter = st.save_finish(res)
            except Exception:
                return
            for u in self._ucms:
                u.add_filter(self._ad_filter)
            self.reload_homes()
        store.save("xerm-ads", GLib.Bytes.new(ex.filter_rules().encode()), None, saved, None)

    def set_block_ads(self, on):
        cur = bs.settings()
        cur["block_ads"] = bool(on)
        bs.save_settings(cur)
        if on:
            if self._ad_filter is None:
                self._load_ad_filter()
            else:
                for u in self._ucms:
                    u.add_filter(self._ad_filter)
        else:
            for u in self._ucms:
                u.remove_all_filters()
        self._say("Ads and trackers %s for new page loads." % ("blocked" if on else "allowed"))

    def reader_view(self):
        """Show the open page as a clean article in xerm's theme."""
        tab = self.cur
        if tab is None or tab.web is None or not bl.may_open_in_tab(tab.url):
            return

        def got(w, res, _d):
            import json
            try:
                art = json.loads(w.evaluate_javascript_finish(res).to_string())
            except Exception:
                return
            if art.get("error"):
                return self._say("Reader view: " + art["error"])
            th = bs.settings()["theme"]
            page = ex.reader_page(art, bt.page_vars(th), bt.get(th)["scheme"])
            tab.error_uri = None
            w.load_alternate_html(page, art["url"], None)
        tab.web.evaluate_javascript(ex.READER_JS, -1, None, None, None, got, None)

    def _offer_save_login(self, tab, m):
        if self.private:  # a private window never remembers a password
            return
        """You signed in on a page: offer to keep the login (once per site and account)."""
        from urllib.parse import urlparse
        href = m.get("h") if isinstance(m.get("h"), str) else ""
        host = (urlparse(href).hostname or "").lower()
        user, pw = str(m.get("user", "")), str(m.get("pw", ""))
        cur = bs.settings()
        if not host or not user or not pw or host in cur["login_never"] or not bl.may_open_in_tab(href):
            return
        key = self._vault()
        if not key:
            return
        if any(u == user and p == pw for u, p in bs.logins_for(self.profile, host, key)):
            return  # already saved, unchanged
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        msg = fit("Save the password for %s on %s?" % (user, host), "dim", 48)
        msg.set_line_wrap(True)
        msg.set_single_line_mode(False)
        msg.set_max_width_chars(44)
        box.pack_start(msg, False, False, 0)
        row = Gtk.Box(spacing=6)
        save, never, no = Gtk.Button(label="Save"), Gtk.Button(label="Never for this site"), Gtk.Button(label="Not now")
        for b in (save, never, no):
            row.pack_end(b, False, False, 0)
        box.pack_start(row, False, False, 0)
        card = self._card("Save this login", box, 380)

        def do_save(_b):
            self._drop_card(card)
            origin = "%s://%s/" % (urlparse(href).scheme, urlparse(href).netloc)
            bs.add_login(self.profile, origin, user, pw, key)
            self._say("Saved the login for %s." % host)

        def do_never(_b):
            self._drop_card(card)
            c = bs.settings()
            c["login_never"] = c["login_never"] + [host]
            bs.save_settings(c)
        save.connect("clicked", do_save)
        never.connect("clicked", do_never)
        no.connect("clicked", lambda _b: self._drop_card(card))

    def send_to_task(self, tab):
        """Turn the open page (and any selected text) into a task for an agent."""
        if self.client is None or tab.web is None:
            return
        import threading
        sel = Gtk.Clipboard.get(Gdk.SELECTION_PRIMARY).wait_for_text() or ""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        instr = Gtk.TextView()
        instr.set_wrap_mode(Gtk.WrapMode.WORD)
        instr.get_buffer().set_text("Review this page and fix what is wrong.")
        sw = Gtk.ScrolledWindow()
        sw.set_min_content_height(80)
        sw.set_min_content_width(340)
        sw.add(instr)
        box.pack_start(label("What should the agent do?", "dim"), False, False, 0)
        box.pack_start(sw, False, False, 0)
        proj = Gtk.ComboBoxText.new_with_entry()
        proj.get_child().set_placeholder_text("Project folder")
        box.pack_start(label("Project", "dim"), False, False, 0)
        box.pack_start(proj, False, False, 0)
        row = Gtk.Box(spacing=6)
        add, cancel = Gtk.Button(label="Queue task"), Gtk.Button(label="Cancel")
        row.pack_end(add, False, False, 0)
        row.pack_end(cancel, False, False, 0)
        box.pack_start(row, False, False, 0)
        card = self._card("Send to an agent", box, 400)
        cancel.connect("clicked", lambda _b: self._drop_card(card))

        def projects():
            try:
                rep = self.client.call("status", None, timeout=8)
            except RuntimeError:
                rep = {}
            dirs = []
            for v in (rep or {}).get("sessions") or []:
                if v.get("cwd") and v["cwd"] not in dirs and os.path.isabs(v["cwd"]):
                    dirs.append(v["cwd"])
            GLib.idle_add(lambda: ([proj.append_text(d) for d in dirs], dirs and proj.set_active(0), False)[2])
        threading.Thread(target=projects, daemon=True).start()
        page_text = {"t": ""}
        tab.web.evaluate_javascript("document.body ? document.body.innerText.slice(0, 5000) : ''", -1, None, None, None,
                                    lambda w, r, _d: page_text.__setitem__("t", w.evaluate_javascript_finish(r).to_string() or ""), None)

        def submit(_b):
            buf = instr.get_buffer()
            text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
            folder = (proj.get_active_text() or "").strip()
            if not os.path.isabs(folder) or not os.path.isdir(folder):
                self._say("Choose a project folder (an existing absolute path).")
                return
            task = {"title": ("Page: " + (tab.title or tab.url))[:80], "project": folder,
                    "prompt": ex.task_prompt(text, tab.title, tab.url, sel, page_text["t"])}
            self._drop_card(card)

            def work():
                try:
                    self.client.call("task.add", task, timeout=10)
                    GLib.idle_add(self._say, "Task queued for %s. Find it on the Tasks page." % os.path.basename(folder))
                except RuntimeError as e:
                    GLib.idle_add(self._say, "Could not queue the task: %s" % e)
            threading.Thread(target=work, daemon=True).start()
        add.connect("clicked", submit)

    def _engine_memory(self):
        """Memory the page engines of this window use (this WebKit does not say which tab owns which process)."""
        me, total, n = os.getpid(), 0, 0
        try:
            for pid in os.listdir("/proc"):
                if not pid.isdigit():
                    continue
                try:
                    st = open("/proc/%s/stat" % pid).read()
                    comm = st[st.index("(") + 1:st.rindex(")")]
                    ppid = int(st[st.rindex(")") + 2:].split()[1])
                    if ppid == me and comm.startswith("WebKit"):
                        total += int([l for l in open("/proc/%s/status" % pid) if l.startswith("VmRSS")][0].split()[1]) // 1024
                        n += comm == "WebKitWebProces"
                except (OSError, ValueError, IndexError):
                    continue
        except OSError:
            pass
        return total, n

    def _update_memory(self):
        mb, n = self._engine_memory()
        loaded = sum(1 for t in self._all_tabs() if t.web is not None)
        self._mem_text = "Page engines use %d MB for %d loaded tab%s" % (mb, loaded, "" if loaded == 1 else "s")
        self.newtab.set_tooltip_text(self._mem_text)
        for t in self._all_tabs():
            if t.row is not None:
                t.row.set_tooltip_text("%s\n%s\n%s" % (t.title, t.url, (self._mem_text if t.web is not None else "Unloaded: uses no memory")))
        return True

    def dev_info(self):
        """{port: {"title", "errors"}} for the tabs showing a local dev server."""
        out = {}
        for t in self._all_tabs():
            u = urlparse_safe(t.url)
            if u and u[0] in ("localhost", "127.0.0.1"):
                out[u[1]] = {"title": t.title, "errors": getattr(t, "err_count", 0)}
        return out

    def poll_dev_errors(self):
        """Count the console errors of loaded local dev tabs (the page log, not cleared)."""
        for t in self._all_tabs():
            u = urlparse_safe(t.url)
            if u and u[0] in ("localhost", "127.0.0.1") and t.web is not None:
                t.web.evaluate_javascript("(window.__xermLog || []).filter(function (e) { return e.k !== 'warn'; }).length", -1, None, None, None,
                                          lambda w, res, _d, tab=t: setattr(tab, "err_count", self._js_int(w, res)), None)

    @staticmethod
    def _js_int(w, res):
        try:
            return int(w.evaluate_javascript_finish(res).to_double())
        except Exception:
            return 0

    def show_url(self, url):
        """Show a tab that is already on this address, or open one."""
        from urllib.parse import urlparse
        want = urlparse(url)
        for t in self._all_tabs():
            u = urlparse(t.url)
            if u.hostname == want.hostname and u.port == want.port:
                return self.show_tab(t)
        self.open_url(url)

    def reload_homes(self):
        """The new tab pages pick up a changed background or pins."""
        for t in self._all_tabs():
            if t.web is not None and bl.is_internal(t.web.get_uri() or ""):
                t.web.reload()

    # --- VPN ----------------------------------------------------------------------------------------------------
    def _apply_proxy(self, wdm, pid):
        """Send a profile's traffic through the VPN's local proxy (or fail closed while it is down); other profiles keep the
        system's settings."""
        WebKit2, _ = _webkit()
        uri = bv.proxy_for(self._vpn, pid in bs.settings()["vpn_profiles"])
        try:
            if uri is None:
                wdm.set_network_proxy_settings(WebKit2.NetworkProxyMode.DEFAULT, None)
            else:
                wdm.set_network_proxy_settings(WebKit2.NetworkProxyMode.CUSTOM, WebKit2.NetworkProxySettings.new(uri, None))
        except Exception:
            pass

    def _reapply_proxies(self):
        for pid, st in self.states.items():
            if st.ctx is not None:
                self._apply_proxy(st.ctx.get_website_data_manager(), pid)
        if bs.settings()["vpn_profiles"] or self._vpn.get("state") != "off":
            self.reload_failed_pages()

    def reload_failed_pages(self):
        """After the VPN comes up, pages that failed because it was down try again."""
        for t in self._all_tabs():
            if t.web is not None and t.error_uri and self._vpn.get("state") == "on":
                u, t.error_uri = t.error_uri, None
                t.web.load_uri(u)

    def _vpn_call(self, op, args=None, then=None):
        import threading
        if self.client is None:
            return

        def work():
            try:
                res, err = self.client.call(op, args, timeout=100 if op == "vpn.nord" else 40 if op in ("vpn.check", "vpn.connect") else 10), ""
            except RuntimeError as e:
                res, err = None, str(e)
            GLib.idle_add(lambda: (then(res, err) if then else None, False)[1])
        threading.Thread(target=work, daemon=True).start()

    def _vpn_refresh(self, *_a):
        """Ask the daemon where the VPN stands; polls every 2 s while connecting, 6 s otherwise."""
        def got(res, err):
            if res and res != self._vpn:
                self._vpn = res
                self._vpn_show()
                self._reapply_proxies()
        self._vpn_call("vpn.status", None, got)
        return True

    def _vpn_show(self):
        icon = {"on": "security-high-symbolic", "connecting": "security-medium-symbolic"}.get(self._vpn.get("state"), "security-low-symbolic")
        self.shield.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU))
        self.shield.set_tooltip_text("VPN: " + bv.describe(self._vpn))
        ctx = self.shield.get_style_context()
        (ctx.add_class if self._vpn.get("state") == "on" else ctx.remove_class)("vpn-on")
        if hasattr(self, "_vpn_head"):
            self._vpn_head.set_text(bv.describe(self._vpn))
            tor, wp = self._vpn.get("has_tor", True), self._vpn.get("has_wireproxy", True)
            need = []
            if not tor:
                need.append("Tor is not installed: run  sudo apt install tor  then  sudo systemctl disable --now tor")
            if not wp:
                need.append("wireproxy is missing (needed for WireGuard and NordVPN): run  scripts/get-wireproxy.sh")
            self._vpn_need.set_text("\n".join(need))
            self._vpn_need.set_visible(bool(need))
            self._vpn_disc.set_sensitive(self._vpn.get("state") in ("on", "connecting"))

    def _vpn_popover(self):
        pop = Gtk.Popover()
        pop.get_style_context().add_class("br-pop")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for m in ("start", "end", "top", "bottom"):
            getattr(box, "set_margin_" + m)(10)
        box.set_size_request(320, -1)
        self._vpn_head = fit("Off", "", 44)
        box.pack_start(self._vpn_head, False, False, 0)
        self._vpn_need = fit("", "faint", 60)
        self._vpn_need.set_line_wrap(True)
        self._vpn_need.set_single_line_mode(False)
        self._vpn_need.set_max_width_chars(44)
        self._vpn_need.set_no_show_all(True)
        box.pack_start(self._vpn_need, False, False, 0)
        use = Gtk.CheckButton(label="Use the VPN in this profile")
        use.set_tooltip_text("This profile's traffic goes through the VPN. If the VPN is down, nothing loads, so nothing leaks.")
        box.pack_start(use, False, False, 0)
        self._vpn_use = use

        def toggled(w):
            if self._quiet_vpn:
                return
            cur = bs.settings()
            cur["vpn_profiles"] = bv.toggle_profile(cur["vpn_profiles"], self.profile, w.get_active())
            bs.save_settings(cur)
            self._reapply_proxies()
        self._quiet_vpn = False
        use.connect("toggled", toggled)
        self._vpn_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_min_content_height(220)
        sw.set_max_content_height(300)
        sw.add(self._vpn_list)
        box.pack_start(sw, True, True, 0)
        row = Gtk.Box(spacing=6)
        self._vpn_disc = Gtk.Button(label="Disconnect")
        self._vpn_disc.connect("clicked", lambda _b: self._vpn_call("vpn.disconnect", None, lambda r, e: self._vpn_refresh()))
        add = Gtk.Button(label="Add WireGuard file\u2026")
        add.connect("clicked", lambda _b: self._vpn_add())
        nord = Gtk.Button(label="Add NordVPN locations\u2026")
        nord.set_tooltip_text("Uses your NordVPN access token once to create a WireGuard location for each country")
        nord.connect("clicked", lambda _b: self._vpn_nord())
        chk = Gtk.Button(label="Where am I?")
        chk.connect("clicked", lambda _b: self._vpn_check())
        row.pack_start(self._vpn_disc, False, False, 0)
        row.pack_start(add, False, False, 0)
        row.pack_start(chk, False, False, 0)
        box.pack_start(row, False, False, 0)
        box.pack_start(nord, False, False, 0)
        self._vpn_where = fit("", "faint", 50)
        box.pack_start(self._vpn_where, False, False, 0)
        help_ = fit("Free: Tor needs nothing but a package. For real VPN speed add a WireGuard file from Proton VPN Free, Windscribe Free or your own server.", "faint", 60)
        help_.set_line_wrap(True)
        help_.set_single_line_mode(False)
        help_.set_max_width_chars(44)
        box.pack_start(help_, False, False, 0)
        box.show_all()
        pop.add(box)
        pop.connect("show", lambda _p: self._vpn_opened())
        return pop

    def _vpn_opened(self):
        self._quiet_vpn = True
        self._vpn_use.set_active(self.profile in bs.settings()["vpn_profiles"])
        self._quiet_vpn = False
        self._vpn_refresh()

        def got(res, err):
            self._vpn_locs = res or []
            self._vpn_fill()
        self._vpn_call("vpn.locations", None, got)

    def _vpn_fill(self):
        for c in self._vpn_list.get_children():
            c.destroy()
        for heading, locs in bv.group_locations(self._vpn_locs):
            self._vpn_list.pack_start(label(heading, "faint"), False, False, 4)
            for loc in locs:
                b = Gtk.Button()
                b.set_relief(Gtk.ReliefStyle.NONE)
                inner = Gtk.Box(spacing=8)
                inner.pack_start(fit(loc["name"], "", 30), True, True, 0)
                if loc["id"] == self._vpn.get("location") and self._vpn.get("state") in ("on", "connecting"):
                    inner.pack_end(label("\u25cf", "dim"), False, False, 0)
                b.add(inner)
                b.connect("clicked", lambda _b, lid=loc["id"]: self._vpn_connect(lid))
                self._vpn_list.pack_start(b, False, False, 0)
        self._vpn_list.show_all()

    def _vpn_connect(self, lid):
        def got(res, err):
            if err:
                self._say("VPN: " + err)
            self._vpn_refresh()
        self._vpn_head.set_text("Connecting\u2026")
        self._vpn_call("vpn.connect", {"id": lid}, got)
        GLib.timeout_add_seconds(2, self._vpn_poll_connecting)

    def _vpn_poll_connecting(self):
        self._vpn_refresh()
        return self._vpn.get("state") == "connecting"

    def _vpn_add(self):
        dlg = Gtk.FileChooserNative(title="Choose a WireGuard configuration (.conf)", transient_for=self.get_toplevel(), action=Gtk.FileChooserAction.OPEN)
        if dlg.run() == Gtk.ResponseType.ACCEPT:
            def got(res, err):
                self._say("Added %s." % res["name"] if res else "Could not add it: %s" % err)
                self._vpn_opened()
            self._vpn_call("vpn.add", {"path": dlg.get_filename()}, got)

    def _vpn_nord(self):
        """Ask for a NordVPN access token (used once, never stored) and create a WireGuard location per country."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        how = fit("Get a token in your Nord Account: NordVPN, then Access token, then Generate. Paste it here. xerm uses it once to fetch your WireGuard key and a server for each country; it does not keep the token.", "dim", 52)
        how.set_line_wrap(True)
        how.set_single_line_mode(False)
        how.set_max_width_chars(46)
        box.pack_start(how, False, False, 0)
        tok = Gtk.Entry(placeholder_text="Access token", visibility=False)
        box.pack_start(tok, False, False, 0)
        row = Gtk.Box(spacing=6)
        go, no = Gtk.Button(label="Add locations"), Gtk.Button(label="Cancel")
        row.pack_end(go, False, False, 0)
        row.pack_end(no, False, False, 0)
        box.pack_start(row, False, False, 0)
        card = self._card("NordVPN", box, 400)
        no.connect("clicked", lambda _b: self._drop_card(card))

        def submit(_b):
            token = tok.get_text().strip()
            self._drop_card(card)
            self._say("Asking NordVPN for your WireGuard servers\u2026")

            def got(res, err):
                self._say("Added %d NordVPN locations. Pick one in the shield menu." % res["added"] if res else "NordVPN: %s" % err)
                self._vpn_opened()
            self._vpn_call("vpn.nord", {"token": token}, got)
        go.connect("clicked", submit)
        tok.connect("activate", submit)
        tok.grab_focus()

    def _vpn_check(self):
        self._vpn_where.set_text("Asking where this connection comes out\u2026")

        def got(res, err):
            self._vpn_where.set_text(("%s \u00b7 %s %s" % (res.get("ip", "?"), res.get("city", ""), res.get("country", ""))).strip() if res else "Could not check: %s" % err)
        self._vpn_call("vpn.check", None, got)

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
                ms.set_strict_threshold(0.8)  # (set first: the conservative one must stay below it)
                ms.set_conservative_threshold(0.6)
                WebKit2.WebContext.set_memory_pressure_settings(ms)
            except Exception:
                pass
        if self.private:  # nothing reaches the disk: cookies, storage and cache live in memory and end with the window
            wdm = WebKit2.WebsiteDataManager.new_ephemeral()
            self.ctx = WebKit2.WebContext.new_with_website_data_manager(wdm)
            self.ctx.register_uri_scheme("xerm", self._scheme, None)
            self._apply_proxy(wdm, getattr(self, "_back", bs.profiles()[0]["id"]))
            self.ctx.connect("download-started", self._download)
            return self.ctx
        d = bs.profile_dir(self.profile)
        wdm = WebKit2.WebsiteDataManager(base_data_directory=os.path.join(d, "data"), base_cache_directory=os.path.join(d, "cache"))
        wdm.get_cookie_manager().set_persistent_storage(os.path.join(d, "cookies.sqlite"), WebKit2.CookiePersistentStorage.SQLITE)
        self.ctx = WebKit2.WebContext.new_with_website_data_manager(wdm)
        self.ctx.register_uri_scheme("xerm", self._scheme, None)
        try:
            self.ctx.set_cache_model(WebKit2.CacheModel.DOCUMENT_BROWSER)  # a smaller in-memory cache than the default browser model
        except Exception:
            pass
        self._apply_proxy(wdm, self.profile)
        try:  # without a database folder the engine does not fetch site icons
            self.ctx.set_favicon_database_directory(os.path.join(d, "favicons"))
        except Exception:
            pass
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
        rec = {"dl": dl, "name": "download", "dest": "", "state": "running", "progress": 0.0}
        self._dls.insert(0, rec)

        def decide(d, name):
            home = os.path.expanduser("~/Downloads")
            os.makedirs(home, exist_ok=True)
            fname = bl.download_name(home, os.path.basename(name) or "download", os.path.exists)
            rec["name"], rec["dest"] = fname, os.path.join(home, fname)
            d.set_destination(GLib.filename_to_uri(rec["dest"], None))
            self.dl_btn.show()
            self._dl_refresh()
            return True

        def progress(d, _n):
            rec["progress"] = d.get_estimated_progress()
            self._dl_refresh(throttle=True)

        def finished(_d):
            rec["state"], rec["progress"] = "done", 1.0
            self._dl_refresh()
            self._say("Downloaded %s" % rec["name"])

        def failed(_d, err):
            rec["state"] = "cancelled" if "cancel" in str(err).lower() else "failed"
            self._dl_refresh()
        dl.connect("decide-destination", decide)
        dl.connect("received-data", progress)
        dl.connect("finished", finished)
        dl.connect("failed", failed)

    def _downloads_popover(self):
        pop = Gtk.Popover()
        pop.get_style_context().add_class("br-pop")
        self._dl_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for m in ("start", "end", "top", "bottom"):
            getattr(self._dl_box, "set_margin_" + m)(10)
        self._dl_box.set_size_request(340, -1)
        pop.add(self._dl_box)
        pop.connect("show", lambda _p: self._dl_refresh())
        self._dl_t = 0
        return pop

    def _dl_refresh(self, throttle=False):
        """Redraw the downloads list (progress updates come often, so they are redrawn at most twice a second)."""
        now = time.time()
        if throttle and now - self._dl_t < 0.5:
            return
        self._dl_t = now
        for c in self._dl_box.get_children():
            c.destroy()
        if not self._dls:
            self._dl_box.pack_start(label("No downloads yet.", "faint"), False, False, 0)
        for rec in self._dls[:10]:
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            top = Gtk.Box(spacing=6)
            top.pack_start(fit(rec["name"], "", 30), True, True, 0)
            if rec["state"] == "running":
                b = Gtk.Button(label="Cancel")
                b.connect("clicked", lambda _b, r=rec: r["dl"].cancel())
                top.pack_end(b, False, False, 0)
            elif rec["state"] == "done":
                b = Gtk.Button(label="Show in folder")
                b.connect("clicked", lambda _b, r=rec: subprocess.Popen(["xdg-open", os.path.dirname(r["dest"])], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
                o = Gtk.Button(label="Open")
                o.connect("clicked", lambda _b, r=rec: subprocess.Popen(["xdg-open", r["dest"]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
                top.pack_end(b, False, False, 0)
                top.pack_end(o, False, False, 0)
            row.pack_start(top, False, False, 0)
            if rec["state"] == "running":
                pb = Gtk.ProgressBar()
                pb.set_fraction(rec["progress"])
                row.pack_start(pb, False, False, 0)
            else:
                row.pack_start(label({"done": "Finished", "failed": "Failed", "cancelled": "Cancelled"}.get(rec["state"], ""), "faint"), False, False, 0)
            self._dl_box.pack_start(row, False, False, 0)
        if self._dls:
            clear = Gtk.Button(label="Clear list")
            clear.connect("clicked", lambda _b: (self._dls.clear(), self.dl_btn.hide(), self._dl_refresh()))
            self._dl_box.pack_start(clear, False, False, 0)
        self._dl_box.show_all()
        busy = any(r["state"] == "running" for r in self._dls)
        self.dl_btn.set_tooltip_text("Downloading\u2026" if busy else "Downloads")

    def _make_web(self, tab, related=None, shown=True):
        WebKit2, _Soup = _webkit()
        if tab.web is not None:  # a tab holds one page view; replace, never stack a second under the same name
            self._drop_web(tab.web)
            tab.web = None
        if related is not None:
            web = WebKit2.WebView.new_with_related_view(related)
        else:  # pages xerm draws (new tab, error page) talk back through a script message; web pages are checked in _message
            ucm = WebKit2.UserContentManager()
            ucm.register_script_message_handler("xerm")
            ucm.connect("script-message-received::xerm", lambda _m, v, t=tab: self._message(t, v))
            # Some sites set overscroll-behavior on page elements; in this WebKit that can stop the mouse wheel from scrolling the
            # page at all (clipxt did). A user style sheet with !important beats the site's own, so wheel scrolling always works.
            ucm.add_style_sheet(WebKit2.UserStyleSheet.new(bl.SCROLL_FIX_CSS, WebKit2.UserContentInjectedFrames.TOP_FRAME, WebKit2.UserStyleLevel.USER, None, None))
            self._ucms.append(ucm)
            if self._ad_filter is not None:
                ucm.add_filter(self._ad_filter)
            ucm.add_script(WebKit2.UserScript.new(ex.SUBMIT_WATCH_JS, WebKit2.UserContentInjectedFrames.TOP_FRAME, WebKit2.UserScriptInjectionTime.END, None, None))
            ucm.add_script(WebKit2.UserScript.new(bl.LOG_JS, WebKit2.UserContentInjectedFrames.TOP_FRAME, WebKit2.UserScriptInjectionTime.START, None, None))
            ucm.add_script(WebKit2.UserScript.new(bl.FIELD_WATCH_JS, WebKit2.UserContentInjectedFrames.TOP_FRAME, WebKit2.UserScriptInjectionTime.END, None, None))
            web = WebKit2.WebView(web_context=self._context(), user_content_manager=ucm)
        s = web.get_settings()
        s.set_enable_javascript(True)
        s.set_enable_webrtc(True)
        s.set_enable_media_stream(True)
        s.set_enable_mediasource(True)
        s.set_enable_webgl(True)
        s.set_media_playback_requires_user_gesture(False)
        s.set_javascript_can_open_windows_automatically(False)
        s.set_enable_developer_extras(True)  # "Inspect element" in the right-click menu
        s.set_enable_smooth_scrolling(True)
        web.connect("notify::title", lambda w, _p: self._changed(tab))
        web.connect("notify::uri", lambda w, _p: self._changed(tab))
        web.connect("load-changed", lambda w, ev: self._loaded(tab, ev, WebKit2))
        web.connect("create", self._create)
        web.connect("notify::favicon", lambda w, _p: self._favicon(tab))
        web.connect("enter-fullscreen", self._enter_fullscreen)
        web.connect("leave-fullscreen", self._leave_fullscreen)
        web.connect("close", lambda w: self._closed_by_page(w))
        web.connect("context-menu", lambda w, menu, ev, hit: self._web_menu(tab, w, ev, hit))
        web.connect("scroll-event", lambda w, ev: self._wheel_zoom(ev))
        web.connect("resource-load-started", lambda w, res, req: self._res_started(tab, res, req))
        web.connect("authenticate", self._authenticate)
        web.connect("load-failed", lambda w, ev, uri, err: self._load_failed(tab, uri, err))
        web.connect("load-failed-with-tls-errors", lambda w, uri, cert, errs: self._tls_failed(tab, uri, errs))
        web.connect("web-process-terminated", lambda w, reason: self._crashed(tab, reason))
        web.connect("notify::is-loading", lambda w, _p: self._loading(tab))
        web.connect("notify::estimated-load-progress", lambda w, _p: self._loading(tab))
        web.connect("permission-request", self._permission)
        web.connect("decide-policy", self._policy, WebKit2)
        tab.web = web
        web.stack_name = str(id(tab))
        if shown:  # each page view sits in a holder box, so a device size can centre it at an exact width
            holder = Holder()
            holder.add(web)
            web.holder = holder
            web.viewport = None
            web.show()
            holder.show()
            self.stack.add_named(holder, web.stack_name)
        return web

    def _show_web(self, web):
        self.stack.set_visible_child(getattr(web, "holder", None) or web)

    def _drop_web(self, web):
        holder = getattr(web, "holder", None)
        if holder is not None and holder.get_parent() is self.stack:
            self.stack.remove(holder)
        elif web.get_parent() is self.stack:
            self.stack.remove(web)
        web.destroy()

    # --- tabs ----------------------------------------------------------------------------------------------
    def new_tab(self, url="", title="", focus=False, select=True):
        tab = Tab(url or HOME, title)
        tab.profile = self.profile
        row = Gtk.ListBoxRow()
        tab.row, row.tab = row, tab
        box = Gtk.Box(spacing=2)
        box.set_margin_start(5)
        tab.icon = Gtk.Image.new_from_pixbuf(self._site_icon(self.profile, url))
        box.pack_start(tab.icon, False, False, 0)
        tab.spin = Gtk.Spinner()
        tab.spin.set_no_show_all(True)
        box.pack_start(tab.spin, False, False, 0)
        lab = fit(bl.tab_title(title, url, 20), "tab", 18)
        lab.set_no_show_all(True)
        box.pack_start(lab, True, True, 0)
        close = Gtk.Button()
        img = Gtk.Image.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        img.set_pixel_size(10)
        close.set_image(img)
        close.set_relief(Gtk.ReliefStyle.NONE)
        close.get_style_context().add_class("compact")
        close.connect("clicked", lambda _b, t=tab: self.close_tab(t))
        close.set_no_show_all(True)
        tab.close = close
        box.pack_end(close, False, False, 0)
        row.add(box)
        row.connect("button-press-event", lambda _r, ev, t=tab: ev.button == 2 and (self.close_tab(t), True)[1])  # middle click closes
        row.show_all()
        tab.label = lab
        lab.set_visible(not self.collapsed)
        close.set_visible(not self.collapsed)
        row.set_tooltip_text("%s\n%s" % (title, url) if url else "New tab")
        tab.row_ref = row
        self.tabs.append(tab)
        self.list.add(row)
        if select:
            self.list.select_row(row)
        if focus:
            self.addr.grab_focus()
        return tab

    def _row_selected(self, row):
        if row is None:
            self.cur = None
            self.stack.set_visible_child_name("empty")
            self.addr.set_text("")
            return
        tab = row.tab
        g = self.st.groups.get(tab.group)
        if g is not None and g["collapsed"]:  # going to a tab inside a collapsed group opens the group
            g["collapsed"] = False
            self._refresh_groups(save=False)
        self._hide_fill()
        if self.find_bar.get_visible():
            self._find_close()
        self.cur, tab.last_used = tab, time.time()
        if tab.web is None and tab.url and tab.embed is None:
            self._wake(tab)
        self._enforce()
        if tab.embed is not None:
            self.stack.set_visible_child(tab.embed)
        elif tab.web is not None:
            self._show_web(tab.web)
        else:
            self.stack.set_visible_child_name("empty")
        self.addr.set_text("" if bl.is_internal(tab.url) else tab.url)
        self._nav_state()

    def _wake(self, tab):
        """Reload an unloaded tab where it was: its history and scroll position come back, not just its address."""
        web = self._make_web(tab)
        self.set_viewport(tab, tab.viewport)
        tab.icon.set_opacity(1.0)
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
        w.stop_loading()
        self._drop_web(w)
        tab.web = None
        tab.icon.set_opacity(0.45)
        tab.label.set_markup("<span alpha='55%%'>%s</span>" % GLib.markup_escape_text(bl.tab_title(tab.title, tab.url, 20)))

    def _busy(self, tab):
        w = tab.web
        return bool(w and (w.is_playing_audio() or w.get_camera_capture_state() != 0 or w.get_microphone_capture_state() != 0 or w.get_display_capture_state() != 0))

    def _enforce(self):
        """At most LIVE tabs keep a page engine (150 MB to 1 GB each); the least recently used are unloaded and wake
        instantly with their history. The open tab and any call or playing audio are never unloaded."""
        live = [(t, t.last_used, t is self.cur or self._busy(t)) for t in self._all_tabs() if t.web is not None]
        for t in bl.lru_to_suspend(live, self.LIVE or bs.settings()["live_tabs"]):
            self._suspend(t)

    LIVE = None  # tests set this; normally the setting decides

    def close_tab(self, tab, save=True):
        if tab.embed is not None:  # a call: ask Chrome to hang up and leave
            tab.embed.close_child()
            self.stack.remove(tab.embed)
            tab.embed.destroy()
            tab.embed = None
        elif bl.may_open_in_tab(tab.url):
            self.closed.append((tab.title, tab.url))
            del self.closed[:-20]
        i = self.tabs.index(tab)
        self.tabs.remove(tab)
        if tab.web is not None:
            self._drop_web(tab.web)
        self.list.remove(tab.row)
        if self.cur is tab:
            self.cur = None
            if self.tabs:  # the tab you were last on, like Chrome, not whichever happens to sit next to it
                self.list.select_row(max(self.tabs, key=lambda t: t.last_used).row)
            else:
                self.stack.set_visible_child_name("empty")
                self.addr.set_text("")
        self._refresh_groups(save=False)
        if save:
            self._save()
        self._refresh_empty()

    def _go(self, text):
        url = bl.normalize(text, bs.ENGINES[bs.settings()["search"]])
        if not url:
            self._say("That is not an address xerm opens here.")
            return
        if bl.needs_chrome(url) and self._chrome(url):
            return
        if self.cur is None:
            self.new_tab()
        tab = self.cur
        tab.url = url
        if tab.web is None:
            self._make_web(tab)
            self._show_web(tab.web)
        tab.web.load_uri(url)
        tab.web.grab_focus()

    def _reload(self, _b):
        if self.cur and self.cur.web:
            self.cur.web.stop_loading() if self.cur.loading else self.cur.web.reload()

    def _changed(self, tab):
        if tab.web is None or tab.label is None:  # (a sign-in popup is not a tab)
            return
        tab.url, tab.title = tab.web.get_uri() or tab.url, tab.web.get_title() or tab.title  # a page still loading has no title yet
        tab.label.set_text(bl.tab_title(tab.title, tab.url, 20))
        tab.row.set_tooltip_text("%s\n%s" % (tab.title, tab.url))
        host = bl.host_of(tab.url)
        if host != getattr(tab, "icon_host", None):  # a new site: its cached icon, or a letter until its own arrives
            tab.icon_host = host
            tab.icon.set_from_pixbuf(self._site_icon(tab.profile or self.profile, tab.url))
        if tab is self.cur:
            if not self.addr.has_focus():
                self.addr.set_text("" if bl.is_internal(tab.url) else tab.url)
            self._nav_state()

    def _loaded(self, tab, ev, WebKit2):
        if ev == WebKit2.LoadEvent.STARTED:
            tab.netlog.clear()
        if ev == WebKit2.LoadEvent.COMMITTED and tab.web is not None:
            self._apply_zoom(tab)
        if ev == WebKit2.LoadEvent.FINISHED and tab.web is not None:
            tab.cancels = 0
            if tab is self.cur and not self.addr.has_focus() and not self.find_bar.get_visible():
                tab.web.grab_focus()  # so Space, Page Down and End scroll the page right away
            self._icon_fallback(tab)
            tab.url, tab.title = tab.web.get_uri() or tab.url, tab.web.get_title() or ""
            if bl.may_open_in_tab(tab.url) and not self.private:
                bs.visit(tab.profile or self.profile, tab.url, tab.title)
            self._save()
            for ms in (700, 2500):  # single-page sites draw their sign-in form a moment after loading
                GLib.timeout_add(ms, self._offer_logins, tab)

    def _vault(self):
        if getattr(self, "_vault_key", None) is None:  # a failed attempt (locked keyring) is tried again next time
            from . import browser_import as bi
            self._vault_key = bi.vault_key()
        return self._vault_key

    def _offer_logins(self, tab):
        """When the open page shows a sign-in form and there are saved logins for the site, offer them above the page.
        Nothing is filled until you pick one."""
        if self.private or tab is not self.cur or tab.web is None or not bs.has_logins(self.profile) or not bl.may_open_in_tab(tab.url):
            return False
        key = self._vault()
        creds = bs.logins_for(self.profile, bl.host_of(tab.url), key) if key else []
        if not creds:
            return False

        def got(w, res, _d):
            try:
                found = w.evaluate_javascript_finish(res).to_boolean()
            except Exception:
                found = False
            if found and tab is self.cur:
                self._show_fill(tab, creds)
        tab.web.evaluate_javascript(bl.FORM_JS, -1, None, None, None, got, None)
        return False

    def _show_fill(self, tab, creds):
        for c in self.fillbar.get_children():
            c.destroy()
        self.fillbar.pack_start(label("Saved logins", "dim"), False, False, 0)
        for user, password in creds[:5]:
            b = Gtk.Button(label=user if len(user) <= 28 else user[:27] + "\u2026")
            b.get_style_context().add_class("compact")
            b.connect("clicked", lambda _b, u=user, p=password: self._fill(tab, u, p))
            self.fillbar.pack_start(b, False, False, 0)
        x = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        x.set_relief(Gtk.ReliefStyle.NONE)
        x.get_style_context().add_class("compact")
        x.connect("clicked", lambda _b: self._hide_fill())
        self.fillbar.pack_end(x, False, False, 0)
        self.fillbar.show_all()
        self.fillbar.set_visible(True)

    def _hide_fill(self):
        self.fillbar.set_visible(False)

    def _fill(self, tab, user, password, done=None, web=None):
        self._chosen = (user, "", time.time())  # remembered for the next step of this sign-in (not the password itself)
        web = web or tab.web
        if web is not None:
            web.evaluate_javascript(bl.fill_js(user, password), -1, None, None, None, done, None)
        self._hide_fill()

    def _loading(self, tab):
        """Show that a page is loading: a spinner on its tab, a progress line under the toolbar, a stop button for reload."""
        w = tab.web
        tab.loading = bool(w and w.is_loading())
        if tab.spin is not None:
            tab.spin.set_visible(tab.loading)
            tab.spin.start() if tab.loading else tab.spin.stop()
        if tab is self.cur:
            self._progress()

    def _progress(self):
        t = self.cur
        loading = bool(t and t.loading and t.web)
        self.load.set_visible(loading)
        if loading:
            self.load.set_fraction(max(0.05, t.web.get_estimated_load_progress()))
        self.reload.set_image(Gtk.Image.new_from_icon_name("process-stop-symbolic" if loading else "view-refresh-symbolic", Gtk.IconSize.MENU))
        self.reload.set_tooltip_text("Stop" if loading else "Reload")

    def _nav_state(self):
        self._progress()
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
        if uri and bl.needs_chrome(uri) and self._chrome(uri):
            return None
        link = nav.get_navigation_type() == WebKit2.NavigationType.LINK_CLICKED
        if link:
            tab = self.new_tab(select=False)  # (selecting first would wake the tab with its own new tab page)
            web = self._make_web(tab, related=parent)
            self.list.select_row(tab.row)
            self._show_web(web)
            return web
        tab = Tab()
        web = self._make_web(tab, related=parent, shown=False)
        web.set_size_request(460, 560)
        web.show()
        card = self._card("Sign in", web, 480, on_close=lambda: setattr(tab, "web", None))
        web.popup_card = card
        web.connect("notify::title", lambda w, _p: card.title.set_text(bl.tab_title(w.get_title(), w.get_uri() or "", 40)))
        return web

    def _card(self, title, body, width=420, on_close=None):
        """A panel over the page, inside xerm (a sign-in popup, a login prompt). Esc or the close button dismisses it."""
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.get_style_context().add_class("br-card")
        card.set_halign(Gtk.Align.CENTER)
        card.set_valign(Gtk.Align.CENTER)
        card.set_size_request(width, -1)
        head = Gtk.Box(spacing=6)
        card.title = fit(title, "", 44)
        head.pack_start(card.title, True, True, 0)
        x = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        x.set_relief(Gtk.ReliefStyle.NONE)
        x.get_style_context().add_class("compact")
        x.set_tooltip_text("Close")
        head.pack_end(x, False, False, 0)
        card.pack_start(head, False, False, 0)
        card.pack_start(body, True, True, 0)
        scrim = Gtk.EventBox()
        scrim.get_style_context().add_class("br-scrim")
        card.scrim, card.on_close = scrim, on_close
        x.connect("clicked", lambda _b: self._drop_card(card))
        card.connect("key-press-event", lambda _c, ev: ev.keyval == Gdk.KEY_Escape and (self._drop_card(card), True)[1])
        self.overlay.add_overlay(scrim)
        self.overlay.add_overlay(card)
        scrim.show()
        card.show_all()
        self._cards.append(card)
        return card

    def _drop_card(self, card):
        if card not in self._cards:
            return
        self._cards.remove(card)
        if card.on_close:
            card.on_close()
        self.overlay.remove(card.scrim)
        self.overlay.remove(card)
        card.destroy()
        card.scrim.destroy()

    def _closed_by_page(self, web):
        """window.close(): a sign-in popup finishing, or a page closing its own tab."""
        card = getattr(web, "popup_card", None)
        if card is not None:
            self._drop_card(card)
            return
        for t in list(self.tabs):
            if t.web is web:
                self.close_tab(t)
                return

    def _chrome(self, uri):
        """Calls need WebRTC, which this web engine lacks, so Chrome runs the call as a bare app window on the matching
        Chrome profile (already signed in). By default that window is placed inside a tab here; if that cannot be
        done (not X11, or the setting says so) it stays a separate Chrome window."""
        import subprocess
        from . import embed
        prof = next((p.get("chrome", "") for p in bs.profiles() if p["id"] == self.profile), "")
        inside = bs.settings()["meetings"] == "embed" and embed.available()
        try:
            before = embed.client_windows() if inside else {}
            subprocess.Popen(bl.chrome_command(uri, prof), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except (OSError, subprocess.SubprocessError) as e:
            self._say("Could not start Chrome for the call: %s" % e)
            return False
        if not inside:
            self._say("Opened the call in a Chrome window.")
            return True
        tab = self.new_tab(uri, "Call \u00b7 " + bl.host_of(uri), select=True)
        tab.embed = embed.EmbedHost()
        tab.embed.show()
        self.stack.add_named(tab.embed, "call%d" % id(tab))
        self.stack.set_visible_child(tab.embed)
        self._say("Starting the call…")
        started = time.time()

        def find():
            if tab not in self.tabs:
                return False
            try:
                xid = embed.new_window(before)
            except (OSError, subprocess.SubprocessError):
                xid = 0
            if xid:
                tab.embed.attach(xid)
                tab.embed.grab_focus()
                self._say("")
                GLib.timeout_add_seconds(3, lambda: embed.alive(xid) or (self.close_tab(tab) if tab in self.tabs else None) or False)  # the call ended
                return False
            if time.time() - started > 30:
                self._say("The call is open in its own Chrome window.")
                self.close_tab(tab)
                return False
            return True
        GLib.timeout_add(500, find)
        return True

    def _policy(self, _w, decision, dtype, WebKit2):
        if dtype == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri() or ""
            if uri and bl.needs_chrome(uri) and self._chrome(uri):
                decision.ignore()
                return True
            if uri and not bl.may_open_in_tab(uri) and not bl.is_internal(uri) and not uri.startswith(("about:", "blob:", "data:")):
                decision.ignore()  # file:, javascript: and app links never navigate the tab
                return True
        return False

    # --- find in page and zoom ------------------------------------------------------------------------------------
    def find_open(self):
        if self.cur is None or self.cur.web is None:
            return
        self.find_bar.show()
        self.find_bar.show_all()
        self.find_entry.grab_focus()
        if self.find_entry.get_text():
            self._find_run(self.find_entry.get_text())

    def _find_run(self, text):
        web = self.cur.web if self.cur else None
        if web is None:
            return
        fc = web.get_find_controller()
        if not text:
            fc.search_finish()
            self.find_count.set_text("")
            return
        WebKit2, _ = _webkit()
        if not getattr(fc, "_xerm", False):
            fc._xerm = True
            fc.connect("counted-matches", lambda c, n: self.find_count.set_text("%d match%s" % (n, "" if n == 1 else "es")))
            fc.connect("failed-to-find-text", lambda c: self.find_count.set_text("No matches"))
        fc.search(text, WebKit2.FindOptions.CASE_INSENSITIVE | WebKit2.FindOptions.WRAP_AROUND, 1000)
        fc.count_matches(text, WebKit2.FindOptions.CASE_INSENSITIVE, 1000)

    def _find_step(self, d):
        web = self.cur.web if self.cur else None
        if web is not None:
            fc = web.get_find_controller()
            fc.search_next() if d > 0 else fc.search_previous()

    def _find_close(self):
        web = self.cur.web if self.cur else None
        if web is not None:
            web.get_find_controller().search_finish()
            web.grab_focus()
        self.find_count.set_text("")
        self.find_bar.hide()

    def _wheel_zoom(self, ev):
        """Ctrl + mouse wheel zooms the page."""
        if ev.state & Gdk.ModifierType.CONTROL_MASK:
            if ev.direction == Gdk.ScrollDirection.UP or (ev.direction == Gdk.ScrollDirection.SMOOTH and ev.delta_y < 0):
                self._zoom(1)
            elif ev.direction == Gdk.ScrollDirection.DOWN or (ev.direction == Gdk.ScrollDirection.SMOOTH and ev.delta_y > 0):
                self._zoom(-1)
            return True
        return False

    def _zoom(self, step):
        tab = self.cur
        if tab is None or tab.web is None:
            return
        host = bl.host_of(tab.url).split(":")[0]
        if not host:
            return
        cur = bs.settings()
        lvl = bl.next_zoom(tab.web.get_zoom_level(), step)
        cur["zoom"] = {k: v for k, v in cur["zoom"].items() if k != host}
        if lvl != 1.0:
            cur["zoom"][host] = lvl
        bs.save_settings(cur)
        for t in self._all_tabs():  # every tab of the same site follows
            if t.web is not None and bl.host_of(t.url).split(":")[0] == host:
                t.web.set_zoom_level(lvl)
        self._show_zoom(lvl)

    def _apply_zoom(self, tab):
        host = bl.host_of(tab.url).split(":")[0] if tab.web is not None else ""
        lvl = bs.settings()["zoom"].get(host, 1.0)
        if tab.web is not None and abs(tab.web.get_zoom_level() - lvl) > 0.001:
            tab.web.set_zoom_level(lvl)
        if tab is self.cur:
            self._show_zoom(lvl)

    def _show_zoom(self, lvl):
        self.zoom_btn.set_label("%d%%" % round(lvl * 100))
        self.zoom_btn.set_visible(abs(lvl - 1.0) > 0.001)

    def set_viewport(self, tab, size):
        """Show a tab's page at a phone, tablet or laptop size (centred), or fit the window again (size=None). The page
        really lays out at that width, so its responsive styles apply."""
        tab.viewport = size
        w = tab.web
        if w is None:
            return
        holder = getattr(w, "holder", None)
        if holder is None:
            return
        w.viewport = size
        room = self.stack.get_allocated_width()
        if size is None or (room > 1 and size[0] >= room):  # no device size, or one wider than the window: use the whole width
            holder.want = None
            holder.set_halign(Gtk.Align.FILL)
        else:  # exactly this wide, centred: the page lays out at that width and its responsive styles apply
            holder.want = size[0]
            holder.set_halign(Gtk.Align.CENTER)
        holder.queue_resize()
        self._nav_state()

    def _res_started(self, tab, res, req):
        """Record each request of the page (address, status, time, size) so an agent can ask what failed or was slow."""
        log = tab.netlog
        entry = {"url": res.get_uri() or "", "status": 0, "failed": False, "ms": 0, "bytes": 0}
        t0 = time.time()
        log.append(entry)
        del log[:-300]

        def finished(r):
            entry["ms"] = int((time.time() - t0) * 1000)
            resp = r.get_response()
            if resp is not None:
                entry["status"] = resp.get_status_code()
                entry["bytes"] = max(0, resp.get_content_length())
        res.connect("finished", finished)
        res.connect("failed", lambda r, e: (entry.__setitem__("failed", True), entry.__setitem__("ms", int((time.time() - t0) * 1000))))

    def _enter_fullscreen(self, web):
        """A page's video (or game) goes full screen. The page moves into its own full-screen window, so it covers the
        whole display, not just xerm's page area; Esc or the page's own button brings it back."""
        if getattr(web, "fs_window", None) is not None:
            return True
        win = Gtk.Window()
        win.set_decorated(False)
        win.get_style_context().add_class("fullscreen-page")
        in_stack = getattr(web, "holder", None) is not None and web.get_parent() is web.holder
        if web.get_parent() is not None:
            web.get_parent().remove(web)  # from its holder, or from a sign-in card
        web.fs_home = "stack" if in_stack else "other"
        win.add(web)
        web.fs_window = win
        win.connect("delete-event", lambda *_a: (web.run_javascript("document.exitFullscreen && document.exitFullscreen()", None, None, None), True)[1])
        win.fullscreen()
        win.show_all()
        web.grab_focus()
        return True

    def _leave_fullscreen(self, web):
        win = getattr(web, "fs_window", None)
        if win is None:
            return True
        win.remove(web)
        web.fs_window = None
        if web.fs_home == "stack":
            web.holder.add(web)
            web.show()
            if self.cur is not None and self.cur.web is web:
                self._show_web(web)
        win.destroy()
        return True

    # --- right-click menus ------------------------------------------------------------------------------------
    def _pin(self, url, title=""):
        cur = bs.settings()
        if bl.may_open_in_tab(url) and not any(p[1] == url for p in cur["pins"]):
            cur["pins"].append([(title or bl.host_of(url))[:40], url])
            bs.save_settings(cur)
            self._say("Pinned to the new tab page.")

    def _web_menu(self, tab, web, ev, hit):
        """The menu for what you right-clicked on a page: a link, an image, a text field, a selection, or the page itself."""
        from . import ctxmenu
        WebKit2, _ = _webkit()
        url = web.get_uri() or tab.url or ""
        page = bl.may_open_in_tab(url)
        items = []
        if hit.context_is_link():
            link = hit.get_link_uri()
            items += [("Open link in new tab", lambda: (self.new_tab(select=True), self._go(link))),
                      ("Open link in Chrome", lambda: self._chrome(link)),
                      ("Copy link address", lambda: ctxmenu.copy_text(link)), None]
        if hit.context_is_image():
            img = hit.get_image_uri()
            items += [("Open image in new tab", lambda: (self.new_tab(select=True), self._go(img))),
                      ("Save image as\u2026", lambda: web.download_uri(img)),
                      ("Copy image address", lambda: ctxmenu.copy_text(img)), None]
        if hit.context_is_editable():
            run = lambda cmd: web.execute_editing_command(cmd)
            items += [("Undo", lambda: run("Undo")), ("Redo", lambda: run("Redo")), None,
                      ("Cut", lambda: run("Cut")), ("Copy", lambda: run("Copy")), ("Paste", lambda: run("Paste")),
                      ("Select all", lambda: run("SelectAll")), None]
        elif hit.context_is_selection():
            text = (Gtk.Clipboard.get(Gdk.SELECTION_PRIMARY).wait_for_text() or "").strip()
            short = text if len(text) <= 24 else text[:23] + "\u2026"
            items += [("Copy", lambda: web.execute_editing_command("Copy"))]
            if text:
                items += [("Search for \u201c%s\u201d" % short, lambda: (self.new_tab(select=True), self._go(text)))]
            items += [None]
        items += [("Back", web.go_back, web.can_go_back()), ("Forward", web.go_forward, web.can_go_forward()),
                  ("Stop" if tab.loading else "Reload", lambda: web.stop_loading() if tab.loading else web.reload()), None]
        if page:
            marked = any(u == url for _t, u, _f in bs.bookmarks(self.profile))
            items += [("Remove bookmark" if marked else "Bookmark this page", lambda: self._bookmark(None)),
                      ("Pin to new tab page", lambda: self._pin(url, tab.title)),
                      ("Reader view", self.reader_view),
                      ("Open page in Chrome", lambda: self._chrome(url)),
                      ("Copy page address", lambda: ctxmenu.copy_text(url)), None,
                      ("Print\u2026", lambda: WebKit2.PrintOperation.new(web).run_dialog(self.get_toplevel()))]
        items += [None, ("Device size: phone", lambda: self.set_viewport(tab, bl.VIEWPORTS["phone"])),
                  ("Device size: tablet", lambda: self.set_viewport(tab, bl.VIEWPORTS["tablet"])),
                  ("Device size: laptop", lambda: self.set_viewport(tab, bl.VIEWPORTS["laptop"])),
                  ("Fit the window", lambda: self.set_viewport(tab, None), tab.viewport is not None), None,
                  ("Send to an agent as a task\u2026", lambda: self.send_to_task(tab), page and self.client is not None),
                  ("Inspect element", lambda: web.get_inspector().show())]
        return ctxmenu.show(ev, items)

    def _tab_menu(self, ev, row):
        from . import ctxmenu
        tab = row.tab
        i = self.tabs.index(tab)
        page = bl.may_open_in_tab(tab.url)
        return ctxmenu.show(ev, [
            ("Reload", lambda: tab.web.reload(), tab.web is not None),
            ("Duplicate tab", lambda: self.new_tab(tab.url, tab.title, select=True), page),
            None,
            ("Copy address", lambda: ctxmenu.copy_text(tab.url), page),
            ("Open in Chrome", lambda: self._chrome(tab.url), page),
            ("Pin to new tab page", lambda: self._pin(tab.url, tab.title), page),
            None,
            *[("Add to group: %s" % g, lambda g=g: self.set_tab_group(tab, g)) for g in self.st.groups if g != tab.group],
            ("New group\u2026", lambda: self._group_dialog(tab)),
            ("Group tabs of this site", lambda: self.group_by_site(tab), page),
            ("Remove from group", lambda: self.set_tab_group(tab, ""), bool(tab.group)),
            None,
            ("Close tab", lambda: self.close_tab(tab)),
            ("Close other tabs", lambda: [self.close_tab(t) for t in list(self.tabs) if t is not tab], len(self.tabs) > 1),
            ("Close tabs below", lambda: [self.close_tab(t) for t in list(self.tabs[i + 1:])], i < len(self.tabs) - 1),
            ("Reopen closed tab", self._reopen, bool(self.closed))])

    def _blank_menu(self, ev):
        from . import ctxmenu
        return ctxmenu.show(ev, [("New tab", lambda: self.new_tab(focus=True)), ("Reopen closed tab", self._reopen, bool(self.closed)), None,
                                 ("Show icons only" if not self.collapsed else "Show tab names", lambda: self.set_collapsed(not self.collapsed))])

    def _reopen(self):
        if self.closed:
            title, url = self.closed.pop()
            self.new_tab(url, title)

    # --- pages xerm draws -------------------------------------------------------------------------------------
    def _status(self):
        try:
            import json
            c = json.load(open(os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "xerm-status.json"))).get("counts", {})
            return {"working": c.get("working", 0), "waiting": c.get("waiting", 0)}
        except (OSError, ValueError):
            return None

    def _scheme(self, req, _d):
        """xerm://home (new tab), xerm://icon/<host> (a site's saved icon), xerm://preview/<file> (files xerm shows you)."""
        from urllib.parse import unquote, urlparse
        u = urlparse(req.get_uri())
        s = bs.settings()
        mime, data = "text/html", b""
        if u.netloc == "home":
            data = bp.home_html(s["theme"], [tuple(p) for p in s["pins"]], bs.recent(self.profile, "", 8), self._status(), s["search"],
                                bg=s["home_bg"], has_image=bool(bs.home_image(s))).encode()
        elif u.netloc == "file":  # a file you chose to preview, and the files beside it (its images, styles)
            full = os.path.realpath(unquote(u.path))
            if os.path.isfile(full) and any(full.startswith(r + os.sep) for r in self._file_roots) and os.path.getsize(full) < 40 << 20:
                import mimetypes
                ext = os.path.splitext(full)[1].lower()
                if ext in (".md", ".markdown"):
                    from . import md_render
                    folder = os.path.dirname(full)
                    text = open(full, encoding="utf-8", errors="replace").read()
                    data = (md_render.render_page(text, folder, None) if md_render.AVAILABLE else "<pre>%s</pre>" % GLib.markup_escape_text(text)).encode()
                else:
                    data = open(full, "rb").read()
                    mime = mimetypes.guess_type(full)[0] or ("text/plain" if ext in (".log", ".txt", ".py", ".go", ".sh", ".toml", ".yaml", ".yml", ".json", ".csv") else "application/octet-stream")
        elif u.netloc == "doc":  # a converted document (made by docs_logic), by its cache name only
            name = os.path.basename(unquote(u.path))
            path = os.path.join(bs.docs_dir(), name)
            if re.fullmatch(r"[0-9a-f]{20}\.html", name) and os.path.isfile(path):
                data = open(path, "rb").read()
            elif name == "opening":
                data = b"<!doctype html><meta charset=utf-8><title>Opening...</title><body style='font:15px system-ui;color:#6b7580;display:grid;place-items:center;height:90vh'>Opening the document...</body>"
        elif u.netloc == "wallpaper":  # only the image chosen for the home page, never a path from the address
            img = bs.home_image(s)
            if img and os.path.getsize(img) < 40 << 20:
                data = open(img, "rb").read()
                mime = {".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}.get(os.path.splitext(img)[1].lower(), "image/jpeg")
        elif u.netloc == "icon":
            try:
                data, mime = open(bs.icon_path(self.profile, unquote(u.path.strip("/"))), "rb").read(), "image/png"
            except OSError:
                data, mime = b"", "image/png"
        elif u.netloc == "preview":
            root = bs.preview_dir()
            name = os.path.basename(unquote(u.path))
            path = os.path.join(root, name)
            if name and os.path.isfile(path) and os.path.realpath(path).startswith(os.path.realpath(root) + os.sep):
                data = open(path, "rb").read()
                mime = {".html": "text/html", ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
                        ".css": "text/css", ".md": "text/plain", ".txt": "text/plain", ".json": "application/json"}.get(os.path.splitext(name)[1].lower(), "application/octet-stream")
        stream = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data))
        req.finish(stream, len(data), mime)

    def _message(self, tab, value):
        """A page xerm drew asked for something (open this, pin that, try again). Only xerm's own pages, and the error
        page for the address that failed, are listened to; a web page calling this does nothing."""
        import json
        w = tab.web
        if w is None:
            return
        uri = w.get_uri() or ""
        try:  # this WebKit hands over a JavascriptResult; newer ones hand over the value itself
            raw = value.get_js_value().to_string() if hasattr(value, "get_js_value") else value.to_string()
            m = json.loads(raw)
        except (ValueError, AttributeError, TypeError):
            return
        internal = bl.is_internal(uri)
        error_page = uri == getattr(tab, "error_uri", None)
        act = m.get("a")
        if act == "saveLogin":
            return self._offer_save_login(tab, m)
        if act in ("field", "fieldout"):  # any page: you clicked into a sign-in field; offer saved logins there
            self._field(tab, m) if act == "field" else GLib.timeout_add(200, self._hide_field)
            return
        if not (internal or (error_page and act in ("retry", "back", "chrome"))):
            return
        if act == "go":
            if self.cur is not tab:
                self.list.select_row(tab.row)
            self._go(str(m.get("q", "")))
        elif act in ("pin", "unpin"):
            cur = bs.settings()
            pins = [p for p in cur["pins"] if p[1] != m.get("url")]
            if act == "pin":
                url = bl.normalize(str(m.get("url", "")))
                if url.startswith(("http://", "https://")):
                    pins.append([str(m.get("name") or bl.host_of(url)).strip()[:40], url])
            cur["pins"] = pins
            bs.save_settings(cur)
            w.reload()
        elif act == "retry":
            tab.error_uri = None
            w.load_uri(uri)
        elif act == "back":
            w.go_back() if w.can_go_back() else w.load_uri(HOME)
        elif act == "chrome":
            self._chrome(str(m.get("url") or uri))
        elif act == "board":
            btn = getattr(self.get_toplevel(), "buttons", {}).get("board")
            if btn is not None:
                btn.set_active(True)

    def _field_target(self, tab, href):
        """The web view the message came from: the tab's page, or a sign-in card opened from it (they share one message
        handler, so the address the page reports tells them apart)."""
        from urllib.parse import urlparse
        host = urlparse(href if isinstance(href, str) else "").netloc  # (a page can send anything)
        for card in reversed(self._cards):
            kids = card.get_children()
            web = kids[1] if len(kids) > 1 else None
            if web is not None and hasattr(web, "get_uri") and host and urlparse(web.get_uri() or "").netloc == host:
                return web
        return tab.web

    def _field(self, tab, m):
        """Saved logins for this site, as a small list under the field you clicked. Nothing fills until you pick one.
        Once you picked an account, the password step of the same sign-in (a second page) is filled for you."""
        web = self._field_target(tab, m.get("h")) if tab.web is not None else None
        if tab is not self.cur or web is None:
            return
        url = web.get_uri() or tab.url
        if not bl.may_open_in_tab(url):
            return
        if not bs.has_logins(self.profile):
            self._offer_import()
            return
        key = self._vault()
        host = bl.host_of(url).split(":")[0]
        creds = bs.logins_for(self.profile, host, key) if key else []
        self._hide_field()
        chosen = getattr(self, "_chosen", None)
        if m.get("t") == "password" and chosen and time.time() - chosen[2] < 180 and any(c[0] == chosen[0] for c in creds):
            self._fill(tab, chosen[0], next(c[1] for c in creds if c[0] == chosen[0]), web=web)
            return
        if not creds:
            return
        pop = Gtk.Popover.new(web)
        pop.get_style_context().add_class("br-pop")
        pop.set_modal(False)
        pop.set_position(Gtk.PositionType.BOTTOM)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(m.get("x", 0)), int(m.get("y", 0)), max(1, int(m.get("w", 1))), max(1, int(m.get("ht", 1)))
        pop.set_pointing_to(rect)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for m_ in ("start", "end", "top", "bottom"):
            getattr(box, "set_margin_" + m_)(4)
        box.pack_start(label("Saved logins", "faint"), False, False, 2)
        for user, password in creds[:6]:
            b = Gtk.Button(label=user if len(user) <= 40 else user[:39] + "\u2026")
            b.set_relief(Gtk.ReliefStyle.NONE)
            b.get_child().set_xalign(0)
            b.connect("clicked", lambda _b, u=user, p=password: (self._hide_field(), self._fill(tab, u, p, web=web)))
            box.pack_start(b, False, False, 0)
        box.show_all()
        pop.add(box)
        pop.show()
        self._field_pop = pop

    def _offer_import(self):
        """No saved logins yet: offer once per run to bring them over from Chrome."""
        if getattr(self, "_offered", False):
            return
        self._offered = True
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        msg = fit("Bring your saved Chrome logins into xerm, so signing in is one click?", "dim", 48)
        msg.set_line_wrap(True)
        msg.set_single_line_mode(False)
        msg.set_max_width_chars(46)
        box.pack_start(msg, False, False, 0)
        row = Gtk.Box(spacing=6)
        yes, no = Gtk.Button(label="Import logins"), Gtk.Button(label="Not now")
        row.pack_end(yes, False, False, 0)
        row.pack_end(no, False, False, 0)
        box.pack_start(row, False, False, 0)
        card = self._card("Saved logins", box, 380)
        no.connect("clicked", lambda _b: self._drop_card(card))
        yes.connect("clicked", lambda _b: (self._drop_card(card), self.import_logins()))

    def import_logins(self):
        import threading

        def work():
            try:
                res = bs.import_logins(progress=lambda s: GLib.idle_add(self._say, s))
                n = sum(res.values())
                GLib.idle_add(self._say, "Imported %d saved logins. Click into a sign-in field to use them." % n)
            except Exception as e:  # no keyring, a locked keyring, no Chrome folder
                GLib.idle_add(self._say, "Could not import logins: %s" % e)
        self._say("Reading Chrome\u2026 (your desktop may ask to unlock the keyring)")
        threading.Thread(target=work, daemon=True).start()

    def _hide_field(self):
        pop = getattr(self, "_field_pop", None)
        if pop is not None and not pop.get_children()[0].get_focus_child() and not self._pointer_in(pop):
            pop.destroy()
            self._field_pop = None
        return False

    @staticmethod
    def _pointer_in(pop):
        win = pop.get_window()
        if win is None:
            return False
        _w, x, y, _m = win.get_pointer()
        return 0 <= x < win.get_width() and 0 <= y < win.get_height()

    def _show_error(self, tab, uri, raw):
        """Replace a page that could not load with xerm's own page: what failed, what was checked, what to try. The
        address stays, so Try again reloads the real page. The checks take a moment, so they run off the main thread."""
        import threading
        from urllib.parse import urlparse
        host = urlparse(uri).hostname or ""  # without the port: it is a name to look up

        def work():
            diag = bp.diagnose(host)
            html = bp.error_html(bs.settings()["theme"], bp.build_info(uri, raw, diag))
            GLib.idle_add(show, html)

        def show(html):
            if tab.web is not None:
                tab.error_uri = uri
                tab.web.load_alternate_html(html, uri, None)
            return False
        threading.Thread(target=work, daemon=True).start()

    def _load_failed(self, tab, uri, err):
        msg = str(getattr(err, "message", err))
        low = (getattr(err, "domain", "") + msg).lower()
        if not uri.startswith(("http://", "https://")):
            return False
        if "policy" in low or "interrupted" in low:  # a download or a link handed elsewhere, not a failure
            return False
        if "cancel" in low:
            # a newer navigation replaced this one (fine), or the connection stalled and was cut. Wait a moment: if nothing
            # else took over, try once more, then say so instead of leaving WebKit's bare "Operation was cancelled".
            def check():
                w = tab.web
                if w is None or w.is_loading() or (w.get_uri() or uri) != uri or tab.error_uri == uri:
                    return False
                tab.cancels = getattr(tab, "cancels", 0) + 1
                if tab.cancels <= 1:
                    w.load_uri(uri)
                else:
                    self._show_error(tab, uri, "The connection timed out and was cancelled")
                return False
            GLib.timeout_add(500, check)
            return True
        self._show_error(tab, uri, msg)
        return True

    def _tls_failed(self, tab, uri, errors):
        self._show_error(tab, uri, "TLS certificate problem: %s" % getattr(errors, "value_nicks", errors))
        return True

    def open_file(self, path):
        """Show a file from your disk in a tab (html, markdown, images, pdf, text). Its folder is readable by that tab only
        for the files you open this way, so a page you browse can never read your disk."""
        from urllib.parse import quote
        from . import docs_logic as dl
        full = os.path.realpath(path)
        if not os.path.isfile(full):
            self._say("That file is not there any more.")
            return
        kind = dl.kind(full)
        if kind == "unknown":
            self._say("xerm cannot show %s here. It opens with the system's app instead." % os.path.basename(full))
            subprocess.Popen(["xdg-open", full], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        for t in self._all_tabs():  # already open: show that tab, not a second copy
            if getattr(t, "doc_path", None) == full and t.profile == self.profile:
                self.list.select_row(t.row)
                return
        tab = self.new_tab(url="xerm://doc/opening", title=os.path.basename(full), select=True)  # always its own tab, never one an agent uses
        tab.doc, tab.doc_path = True, full
        if kind == "native":
            self._file_roots.add(os.path.dirname(full))
            return self._doc_load(tab, "xerm://file" + quote(full))
        self._doc_load(tab, "xerm://doc/opening")
        self._say("Opening %s..." % os.path.basename(full))

        def work():
            name, err = dl.convert(full, bs.docs_dir())
            GLib.idle_add(self._doc_ready, tab, name, err)
        threading.Thread(target=work, daemon=True).start()

    def _doc_ready(self, tab, name, err):
        if not any(tab in st.tabs for st in self.states.values()):  # closed while it was being made
            return False
        if err:
            self._say(err)
            return False
        self._doc_load(tab, "xerm://doc/" + name)
        return False

    def _doc_load(self, tab, url):
        """Load an address into one particular tab (the user may have moved on to another while a document was being made)."""
        tab.url = url
        if tab.web is None:
            self._make_web(tab)
            if tab is self.cur:
                self._show_web(tab.web)
        tab.web.load_uri(url)

    def open_url(self, url):
        """Open an address (from a link anywhere in xerm, another app, or an agent) in a tab of this browser."""
        u = bl.normalize(url)
        if not u:
            return
        if self.cur is not None and self.cur.url == HOME and self.cur.embed is None:
            self._go(u)
        else:
            self.new_tab(select=True)
            self._go(u)

    def _crashed(self, tab, reason):
        """The page's engine process died (a WebKit crash or out of memory). Reload the page once; say so."""
        import sys
        print("xerm browser: page engine ended (%s) on %s" % (reason.value_nick if hasattr(reason, "value_nick") else reason, bl.host_of(tab.url)), file=sys.stderr)
        tab.crashes = getattr(tab, "crashes", 0) + 1
        if tab.web is not None and tab.crashes <= 2:
            self._say("A page stopped working (%s); reloading it." % bl.host_of(tab.url))
            GLib.idle_add(lambda: (tab.web.reload() if tab.web is not None else None, False)[1])
        else:
            self._say("This page keeps crashing: %s. Try Open in Chrome (Ctrl+Shift+O)." % bl.host_of(tab.url))

    def _authenticate(self, web, req):
        """A site (or proxy) asks for a username and password with the browser's own prompt (HTTP sign-in). The prompt
        is a card over the page, so it appears inside xerm and the page keeps waiting for the answer."""
        WebKit2, _ = _webkit()
        host, realm = req.get_host(), req.get_realm() or ""
        prefill = ("", "")
        if bs.has_logins(self.profile) and self._vault():
            saved = bs.logins_for(self.profile, host.lower(), self._vault())
            prefill = saved[0] if saved else prefill

        def done(creds):
            if creds is None:
                req.cancel()
            else:
                req.authenticate(WebKit2.Credential.new(creds[0], creds[1], WebKit2.CredentialPersistence.FOR_SESSION))
        self._ask_login(host, realm, prefill, req.is_retry(), done)
        return True

    def _ask_login(self, host, realm, prefill=("", ""), retry=False, done=None):
        """Show the sign-in card; done((user, password)) on Sign in, done(None) when it is dismissed."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        head = "%s asks you to sign in" % host + (" (%s)" % realm if realm else "") + (". The last try was wrong." if retry else "")
        msg = label(head, "dim")
        msg.set_line_wrap(True)
        msg.set_max_width_chars(44)
        box.pack_start(msg, False, False, 0)
        user = Gtk.Entry(placeholder_text="Username", text=prefill[0])
        pw = Gtk.Entry(placeholder_text="Password", text=prefill[1], visibility=False)
        box.pack_start(user, False, False, 0)
        box.pack_start(pw, False, False, 0)
        row = Gtk.Box(spacing=6)
        ok = Gtk.Button(label="Sign in")
        cancel = Gtk.Button(label="Cancel")
        row.pack_end(ok, False, False, 0)
        row.pack_end(cancel, False, False, 0)
        box.pack_start(row, False, False, 0)
        answered = []

        def finish(creds):
            if not answered:
                answered.append(1)
                done and done(creds)
        card = self._card("Sign in \u00b7 " + host, box, 380, on_close=lambda: finish(None))
        ok.connect("clicked", lambda _b: (finish((user.get_text(), pw.get_text())), self._drop_card(card)))
        cancel.connect("clicked", lambda _b: self._drop_card(card))
        for e in (user, pw):
            e.connect("activate", lambda _e: ok.clicked())
        (pw if prefill[0] else user).grab_focus()
        return card

    def _permission(self, web, req):
        """Camera, microphone, screen sharing, location and notifications are asked about, once per site, and remembered
        while xerm runs. A camera or microphone request means a call, which this engine cannot run, so the page can be
        opened in Chrome (shown inside a tab) instead."""
        WebKit2, _ = _webkit()
        host = bl.host_of(web.get_uri())
        call = isinstance(req, WebKit2.UserMediaPermissionRequest)
        if call:
            what = []
            if WebKit2.UserMediaPermissionRequest.is_for_video_device(req):
                what.append("camera")
            if WebKit2.UserMediaPermissionRequest.is_for_audio_device(req):
                what.append("microphone")
            what = " and ".join(what) or "screen"
        elif isinstance(req, WebKit2.GeolocationPermissionRequest):
            what = "location"
        elif isinstance(req, WebKit2.NotificationPermissionRequest):
            what = "notifications"
        else:
            return False
        key = (host, what)
        if key not in self._granted:
            dlg = Gtk.MessageDialog(transient_for=self.get_toplevel(), message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.NONE,
                                    text="Allow %s to use your %s?" % (host or "this page", what) if what != "notifications" else "Allow %s to send notifications?" % (host or "this page"))
            if call:
                dlg.format_secondary_text("If this is a call, open it in Chrome: xerm's own engine cannot run calls.")
                dlg.add_button("Open in Chrome", Gtk.ResponseType.APPLY)
            dlg.add_buttons("Block", Gtk.ResponseType.NO, "Allow", Gtk.ResponseType.YES)
            ans = dlg.run()
            dlg.destroy()
            self._granted[key] = {Gtk.ResponseType.YES: "allow", Gtk.ResponseType.APPLY: "chrome"}.get(ans, "deny")
        choice = self._granted[key]
        if choice == "chrome":
            self._granted.pop(key)  # asked again next time: it is a one-off action
            GLib.idle_add(lambda: (self._chrome(web.get_uri()), False)[1])
        (req.allow if choice == "allow" else req.deny)()
        return True

    def open_in_chrome(self):
        """The open page, run by Chrome inside a tab (for anything this engine cannot handle)."""
        if self.cur and bl.may_open_in_tab(self.cur.url):
            self._chrome(self.cur.url)

    _squeezed = 0

    def _pressure_tick(self):
        """Keep the machine usable: when memory is tight, unload background tabs before the system starts swapping and freezing.
        One small read of two kernel files every 5 seconds; nothing happens while memory is fine."""
        level = bl.memory_level(*bl.read_memory())
        if level and self._all_tabs():
            keep = 2 if level == 1 else 1
            live = [(t, t.last_used, t is self.cur or self._busy(t)) for t in self._all_tabs() if t.web is not None]
            drop = bl.lru_to_suspend(live, keep)
            for t in drop:
                self._suspend(t)
            if drop and level > self._squeezed:
                self._say("Memory is low: %d background tab%s unloaded to keep the computer responsive." % (len(drop), "" if len(drop) == 1 else "s"))
            if level == 2 and self.ctx is not None:
                try:
                    WebKit2, _ = _webkit()
                    self.ctx.get_website_data_manager().clear(WebKit2.WebsiteDataTypes.MEMORY_CACHE | WebKit2.WebsiteDataTypes.DISK_CACHE, 0, None, None, None)
                except Exception:
                    pass
        self._squeezed = level
        return True

    def _sweep(self):
        try:  # hand freed memory back to the system (python keeps freed pages otherwise, and the window slowly grows)
            import ctypes
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except OSError:
            pass
        self._update_memory()
        """Unload tabs nobody has used for a while (never the open one, never one with a call or music playing)."""
        limit = bs.settings()["idle_minutes"] * 60
        if self._squeezed:
            limit = min(limit, 120)  # while memory is tight, tabs idle for two minutes go
        for tab in self._all_tabs():
            if tab.web is not None and not tab.loading and bl.should_suspend(time.time() - tab.last_used, tab is self.cur, self._busy(tab), limit=limit):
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
        self.pop.get_style_context().add_class("br-pop")
        self.pop.set_modal(False)
        self.pop.set_position(Gtk.PositionType.BOTTOM)
        width = max(320, min(entry.get_allocated_width(), 720))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.set_size_request(width, -1)
        for title, url, marked in items:
            b = Gtk.Button()
            b.set_relief(Gtk.ReliefStyle.NONE)
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            chars = max(24, width // 8)
            inner.pack_start(fit(("\u2605 " if marked else "") + bl.tab_title(title, url, 80), "", chars), False, False, 0)
            inner.pack_start(fit(url, "faint", chars), False, False, 0)
            b.add(inner)
            b.get_child().set_halign(Gtk.Align.START)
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
        plist = bs.profiles()
        cur = next((p for p in plist if p["id"] == self.profile), plist[0])
        if not self.private:
            self.profile = cur["id"]
        self.who.set_image(Gtk.Image.new_from_pixbuf(avatar_icon(bs.avatar(cur), cur["name"], 20)))
        self.who.set_tooltip_text("%s %s" % (cur["name"], cur.get("email", "")))
        pop = Gtk.Popover()
        pop.get_style_context().add_class("br-pop")
        names = {}
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for m in ("start", "end", "top", "bottom"):
            getattr(box, "set_margin_" + m)(6)
        for p in plist:
            b = Gtk.Button()
            b.set_relief(Gtk.ReliefStyle.NONE)
            row = Gtk.Box(spacing=8)
            row.pack_start(Gtk.Image.new_from_pixbuf(avatar_icon(bs.avatar(p), p["name"], 24)), False, False, 0)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            nm = fit("", "", 28)
            names[p["id"]] = (nm, p["name"])
            col.pack_start(nm, False, False, 0)
            if p.get("email"):
                col.pack_start(label(p["email"], "faint", ellipsize=True), False, False, 0)
            row.pack_start(col, True, True, 0)
            b.add(row)
            b.connect("clicked", lambda _b, pid=p["id"]: (pop.popdown(), self._switch_profile(pid)))
            box.pack_start(b, False, False, 0)
        box.show_all()
        pop.add(box)
        def counts(*_a):  # how many tabs each profile has open, and which one you are in
            for pid, (lab, name) in names.items():
                n = len(self.states[pid].tabs) if pid in self.states else len(bs.get_tabs(pid))
                lab.set_text(name + ("  \u2713" if pid == self.profile else "") + ("   \u00b7 %d tab%s" % (n, "" if n == 1 else "s") if n else ""))
        counts()
        pop.connect("show", counts)
        self.who.set_popover(pop)

    @property
    def private(self):
        return self.profile == bs.PRIVATE

    def _private_ui(self):
        priv = self.profile == bs.PRIVATE
        self.privbtn.set_image(Gtk.Image.new_from_icon_name("changes-prevent-symbolic", Gtk.IconSize.MENU))
        self.privbtn.set_label("Private \u00b7 leave" if priv else "")
        self.privbtn.set_tooltip_text("Leave the private window and delete everything it kept (Ctrl+Shift+N)" if priv else
                                   "Private window: no history, logins, cookies or saved tabs; all of it is deleted when you leave (Ctrl+Shift+N)")
        ctx = self.get_style_context()
        ctx.add_class("private") if priv else ctx.remove_class("private")
        self.privbtn.get_style_context().add_class("private-chip") if priv else self.privbtn.get_style_context().remove_class("private-chip")

    def toggle_private(self):
        self.leave_private() if self.private else self.enter_private()

    def enter_private(self):
        """A private window: its own tabs and its own in-memory engine. History, saved logins, cookies, icons and the
        list of open tabs are not kept, and agents do not use it."""
        if self.private:
            return
        self._save()
        self._back = self.profile
        self._use(bs.PRIVATE)
        self.st.restored = True
        self._private_ui()
        self.new_tab(select=True)
        self._refresh_empty()

    def leave_private(self):
        if not self.private:
            return
        back = getattr(self, "_back", None) or bs.profiles()[0]["id"]
        for t in list(self.tabs):
            self.close_tab(t, save=False)
        st = self.st
        self._show_profile(back)
        self.lists.remove(st.list)
        self.states.pop(bs.PRIVATE, None)
        st.ctx = None
        import shutil
        shutil.rmtree(bs.private_dir(), ignore_errors=True)
        self._private_ui()

    def _switch_profile(self, pid):
        """Show another profile's tabs. The tabs of the profile you leave stay as they are."""
        if pid == self.profile:
            return
        if self.private:  # picking a profile ends the private window
            back = getattr(self, "_back", pid)
            self.leave_private()
            if pid == back:
                return
        self._show_profile(pid)

    def _show_profile(self, pid):
        if pid == self.profile:
            return
        self._save()
        self._use(pid)  # the profile you leave keeps its tabs, its open page and its place in the list
        if not self.st.restored:
            self.st.restored = True
            self._restore()
        self._fill_profiles()
        if self.cur is not None:
            self._row_selected(self.cur.row)
        else:
            self._refresh_empty()
            self._row_selected(None)

    def _history_popover(self):
        pop = Gtk.Popover()
        pop.get_style_context().add_class("br-pop")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        for m in ("start", "end", "top", "bottom"):
            getattr(box, "set_margin_" + m)(8)
        search = Gtk.SearchEntry(placeholder_text="Search history")
        box.pack_start(search, False, False, 0)
        lst = Gtk.ListBox()
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_min_content_height(320)
        sw.set_min_content_width(380)
        sw.add(lst)
        box.pack_start(sw, True, True, 0)

        def fill(*_a):
            for r in lst.get_children():
                r.destroy()
            for title, url, ts in bs.recent(self.profile, search.get_text(), 50):
                row = Gtk.ListBoxRow()
                inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                inner.pack_start(fit(bl.tab_title(title, url, 80), "", 52), False, False, 0)
                inner.pack_start(fit("%s  \u00b7  %s" % (bl.host_of(url), time.strftime("%d %b %H:%M", time.localtime(ts))), "faint", 52), False, False, 0)
                row.add(inner)
                row.url = url
                lst.add(row)
            lst.show_all()
        search.connect("search-changed", fill)
        lst.connect("row-activated", lambda _l, row: (pop.popdown(), self._go(row.url)))
        pop.connect("show", fill)
        box.show_all()
        pop.add(box)
        return pop

    def _settings_popover(self):
        s = bs.settings()
        pop = Gtk.Popover()
        pop.get_style_context().add_class("br-pop")
        grid = Gtk.Grid(row_spacing=6, column_spacing=10)
        for m in ("start", "end", "top", "bottom"):
            getattr(grid, "set_margin_" + m)(10)

        def save(key, value):
            cur = bs.settings()
            cur[key] = value
            bs.save_settings(cur)
        live = Gtk.SpinButton.new_with_range(1, 12, 1)
        live.set_value(s["live_tabs"])
        live.connect("value-changed", lambda w: (save("live_tabs", int(w.get_value())), self._enforce()))
        idle = Gtk.SpinButton.new_with_range(1, 240, 5)
        idle.set_value(s["idle_minutes"])
        idle.connect("value-changed", lambda w: save("idle_minutes", int(w.get_value())))
        eng = Gtk.ComboBoxText()
        for name in bs.ENGINES:
            eng.append(name, name)
        eng.set_active_id(s["search"])
        eng.connect("changed", lambda w: save("search", w.get_active_id()))
        meet = Gtk.ComboBoxText()
        meet.append("embed", "Inside xerm")
        meet.append("chrome", "Chrome window")
        meet.set_active_id(s["meetings"])
        meet.connect("changed", lambda w: save("meetings", w.get_active_id()))
        theme = Gtk.ComboBoxText()
        for key, t in bt.THEMES.items():
            theme.append(key, t["label"])
        theme.set_active_id(s["theme"])
        theme.connect("changed", lambda w: self.set_theme(w.get_active_id()))
        bgc = Gtk.ComboBoxText()
        for key, text in bs.HOME_BGS.items():
            bgc.append(key, text)
        bgc.set_active_id(s["home_bg"])
        bgc.connect("changed", lambda w: (save("home_bg", w.get_active_id()), self.reload_homes()))
        for r, (text, w) in enumerate((("Theme", theme), ("New tab background", bgc), ("Tabs kept loaded", live), ("Unload idle tabs after (min)", idle), ("Search with", eng), ("Calls open", meet))):
            grid.attach(label(text, "dim"), 0, r, 1, 1)
            grid.attach(w, 1, r, 1, 1)
        imp = Gtk.Button(label="Import from Chrome")
        imp.set_tooltip_text("History, bookmarks, logins and open pages from every Chrome profile")
        imp.connect("clicked", lambda b: (pop.popdown(), self._import(b)))
        grid.attach(imp, 0, 6, 2, 1)
        oc = Gtk.Button(label="Open this page in Chrome")
        oc.set_tooltip_text("For a page this browser cannot run (calls, DRM video). Ctrl+Shift+O")
        oc.connect("clicked", lambda b: (pop.popdown(), self.open_in_chrome()))
        grid.attach(oc, 0, 7, 2, 1)
        self._always_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        grid.attach(label("Agents allowed or blocked", "dim"), 0, 11, 2, 1)
        grid.attach(self._always_box, 0, 12, 2, 1)
        pop.connect("show", lambda _p: self._fill_always())
        ads = Gtk.CheckButton(label="Block ads and trackers")
        ads.set_active(s["block_ads"])
        ads.connect("toggled", lambda w: self.set_block_ads(w.get_active()))
        grid.attach(ads, 0, 10, 2, 1)
        il = Gtk.Button(label="Import saved logins")
        il.set_tooltip_text("Bring your saved Chrome logins over, kept encrypted with a key in your desktop keyring")
        il.connect("clicked", lambda b: (pop.popdown(), self.import_logins()))
        grid.attach(il, 0, 9, 2, 1)
        clr = Gtk.Button(label="Sign out of all sites")
        clr.set_tooltip_text("Clears this profile's cookies and site data")
        clr.connect("clicked", lambda b: (pop.popdown(), self._clear_data()))
        grid.attach(clr, 0, 8, 2, 1)
        grid.show_all()
        pop.add(grid)
        return pop

    def _fill_always(self):
        """The agents you chose Always allow or Never allow for, each with a Remove button (they are asked again afterwards)."""
        for c in self._always_box.get_children():
            c.destroy()
        cur = bs.settings()
        rows = [(a, "always allowed") for a in cur["agents_always"]] + [(a, "blocked") for a in cur["agents_never"]]
        if not rows:
            self._always_box.pack_start(label("None. Each agent is asked the first time it uses the browser.", "faint"), False, False, 0)
        for a, state in rows:
            row = Gtk.Box(spacing=6)
            row.pack_start(label("%s  \u00b7  %s" % (a, state), ""), True, True, 0)
            b = Gtk.Button(label="Remove")
            b.get_style_context().add_class("compact")
            b.connect("clicked", lambda _b, n=a: self._remove_always(n))
            row.pack_end(b, False, False, 0)
            self._always_box.pack_start(row, False, False, 0)
        self._always_box.show_all()

    def _remove_always(self, name):
        cur = bs.settings()
        for k in ("agents_always", "agents_never"):
            cur[k] = [a for a in cur[k] if a != name]
        bs.save_settings(cur)
        if self.bridge is not None:
            self.bridge.allowed.pop(name, None)
        self._fill_always()

    def _clear_data(self):
        dlg = Gtk.MessageDialog(transient_for=self.get_toplevel(), message_type=Gtk.MessageType.WARNING, buttons=Gtk.ButtonsType.NONE,
                                text="Sign out of every site in this profile?")
        dlg.format_secondary_text("Cookies, saved site data and caches are deleted. History and bookmarks stay.")
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Sign out", Gtk.ResponseType.OK)
        ok = dlg.run() == Gtk.ResponseType.OK
        dlg.destroy()
        if ok:
            WebKit2, _ = _webkit()
            self._context().get_website_data_manager().clear(WebKit2.WebsiteDataTypes.ALL, 0, None, lambda *_a: self._say("Signed out of every site."), None)

    def _refresh_empty(self):
        """The page shown when no tab is selected: the logo and a way back in, instead of a blank screen. It costs no page
        engine, so the tabs you had stay unloaded until you pick one."""
        from . import logo
        for c in self.empty.get_children():
            c.destroy()
        scheme = bt.get(bs.settings()["theme"])["scheme"]
        pb = logo.pixbuf("lockup", 28, scheme)
        if pb is not None:
            self.empty.pack_start(Gtk.Image.new_from_pixbuf(pb), False, False, 0)
        tabs = self.tabs
        self.empty.pack_start(label("Pick up where you left off" if tabs else "No tabs open", "dim", xalign=0.5), False, False, 4)
        for t in tabs[:8]:
            b = Gtk.Button()
            b.set_relief(Gtk.ReliefStyle.NONE)
            row = Gtk.Box(spacing=8)
            row.pack_start(Gtk.Image.new_from_pixbuf(self._site_icon(t.profile or self.profile, t.url)), False, False, 0)
            row.pack_start(fit(bl.tab_title(t.title, t.url, 60), "", 40), False, False, 0)
            b.add(row)
            b.set_size_request(320, -1)
            b.get_child().set_halign(Gtk.Align.START)
            b.connect("clicked", lambda _b, tab=t: self.list.select_row(tab.row))
            self.empty.pack_start(b, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.set_halign(Gtk.Align.CENTER)
        new = Gtk.Button(label="New tab")
        new.connect("clicked", lambda _b: self.new_tab(focus=True))
        imp = Gtk.Button(label="Import from Chrome")
        imp.connect("clicked", self._import)
        row.pack_start(new, False, False, 0)
        row.pack_start(imp, False, False, 0)
        self.empty.pack_start(row, False, False, 10)
        self.empty.show_all()

    def _restore(self):
        self.st.restored = True
        self.st.groups = bs.get_groups(self.profile)
        tabs = bs.get_tabs(self.profile)
        for entry in tabs[:30]:  # opened as suspended tabs: nothing loads until you choose one
            tab = self.new_tab(entry[1], entry[0], select=False)
            if len(entry) > 2 and entry[2] in self.st.groups:
                tab.group = entry[2]
        self._refresh_groups(save=False)
        # nothing is selected, so nothing loads (a page engine process costs 150-300 MB): pick a tab to wake it

    def _save(self):
        if self.private:
            return
        bs.save_tabs(self.profile, [(t.title, t.url, t.group) if t.group else (t.title, t.url) for t in self.tabs if t.embed is None and not t.doc and bl.may_open_in_tab(t.url)])
        bs.save_groups(self.profile, self.st.groups)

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
        self._say("Imported %d profile%s: %d pages of history, %d bookmarks, %d site sessions, %d saved logins, %d open tabs." % (
            len(res), "" if len(res) == 1 else "s", total("history"), total("bookmarks"), total("cookies"), total("logins"), total("tabs")))
        for st in list(self.states.values()):  # the import replaced every profile's saved tabs: start from those
            self.st = st
            for t in list(st.tabs):
                self.close_tab(t, save=False)
            st.ctx, st.closed, st.restored = None, [], False
        self.profile = bs.profiles()[0]["id"]
        self._use(self.profile)
        self._fill_profiles()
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
        if ctrl and shift and k.lower() == "n":
            self.toggle_private()
            return True
        if ctrl and shift and k.lower() == "r":
            self.reader_view()
            return True
        if ctrl and not alt and k.lower() == "f":
            self.find_open()
            return True
        if ctrl and k in ("plus", "equal", "KP_Add"):
            self._zoom(1)
            return True
        if ctrl and k in ("minus", "KP_Subtract"):
            self._zoom(-1)
            return True
        if ctrl and k in ("0", "KP_0") and not alt:
            self._zoom(0)
            return True
        if ctrl and not alt and k.lower() == "l":
            self.addr.grab_focus()
            return True
        if ctrl and not alt and k.lower() == "t" and not shift:
            self.new_tab(focus=True)
            return True
        if ctrl and shift and k.lower() == "o":
            self.open_in_chrome()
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
