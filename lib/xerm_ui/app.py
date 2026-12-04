import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk, Gdk, Pango
import os
import signal
import sys
import threading

from .accounts import AccountsView
from .toolbox import ToolboxView
from .hub import HubView
from .browser import BrowserView
from .browser_agent import AgentBridge
from .settings import SettingsDialog
from .conversations import ConversationsView
from .map import MapView
from .agent_view import AgentView
from .board import Board, label
from . import accounts_logic as acl
from . import agent_logic as al
from . import model
from .client import Client
from .style import CSS
from .hours import HoursView
from .tasks import TasksView


def _parse(hexs):
    c = Gdk.RGBA()
    c.parse(hexs)
    return c


def rss_mb():
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024
    except (OSError, ValueError, IndexError):
        return 0.0


SECTIONS = (("board", "Board", "view-grid-symbolic"), ("agent", "Agent", "utilities-terminal-symbolic"), ("tasks", "Tasks", "view-list-symbolic"),
            ("hours", "Hours", "preferences-system-time-symbolic"), ("chats", "Conversations", "chat-message-new-symbolic"), ("map", "Map", "network-workgroup-symbolic"),
            ("tools", "Tools", "applications-utilities-symbolic"),
            ("browser", "Browser", "web-browser-symbolic"), ("docs", "Documents", "text-x-generic-symbolic"),
            )
GROUP_STARTS = ("hours", "tools", "browser")  # a thin divider before each: work | review | tools | web and files | account


class Window(Gtk.ApplicationWindow):
    def __init__(self, app, socket_path):
        super().__init__(application=app, title="xerm")
        # never open larger than the screen, and never smaller than the layout needs
        geo = Gdk.Display.get_default().get_primary_monitor().get_workarea() if Gdk.Display.get_default().get_primary_monitor() else None
        w, h = (min(1280, geo.width - 40), min(800, geo.height - 40)) if geo else (1280, 800)
        self.set_default_size(max(w, 900), max(h, 560))
        self.set_size_request(900, 560)
        self.connect("delete-event", self._on_delete)
        if geo:  # the window manager will not let it be dragged or grown past the screen's usable area
            hints = Gdk.Geometry()
            hints.max_width, hints.max_height = geo.width, geo.height
            self.set_geometry_hints(None, hints, Gdk.WindowHints.MAX_SIZE)
        self.reply = {}
        self.accounts = []
        self.client = Client(socket_path, self._on_reply, self._on_state)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.get_style_context().add_class("app")
        top = Gtk.Box(spacing=16)
        top.get_style_context().add_class("top")
        foot = Gtk.Box(spacing=14)  # the status bar: usage, network, VPN, memory, messages
        foot.get_style_context().add_class("foot")
        brand = Gtk.Label(label="xerm"); brand.get_style_context().add_class("brand")
        self.brand = Gtk.Image()  # the xerm logo; the text label is the fallback when SVG pictures cannot be loaded
        self.brand.set_tooltip_text("xerm")
        top.pack_start(self.brand, False, False, 0)
        top.pack_start(brand, False, False, 0)
        self._brand_text = brand
        self.set_brand()
        self.switcher = Gtk.Box()
        self.switcher.get_style_context().add_class("seg")
        self.switcher.set_valign(Gtk.Align.CENTER)
        self.switcher.set_no_show_all(True)
        top.pack_start(self.switcher, False, False, 0)
        self._sw_sig = None
        self._sw_block = False
        self._toggle = None
        self.search = Gtk.SearchEntry(placeholder_text="Search agents, tasks, files, skills")
        self.search.set_size_request(460, -1)
        self.search.set_valign(Gtk.Align.CENTER)
        self.search.connect("search-changed", self._on_search)
        top.set_center_widget(self.search)
        cmds = Gtk.Button.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.SMALL_TOOLBAR)  # the-menu-bar.md: every command in one menu
        cmds.set_label("Commands"); cmds.set_always_show_image(True)
        cmds.set_tooltip_text("Every command, by menu (the command palette is Ctrl+Shift+P)")
        cmds.set_valign(Gtk.Align.CENTER)
        cmds.connect("clicked", lambda b: __import__("xerm_ui.appmenu", fromlist=["x"]).popup(self, b))
        top.pack_end(cmds, False, False, 0)
        self.sysline = Gtk.Label(label="connecting\u2026", xalign=1.0, use_markup=True)
        self.sysline.get_style_context().add_class("sys")
        # Text in the top bar may be long (a warning, a usage line). It is cut with an ellipsis and never widens
        # the window: the full text is in the tooltip.
        for lab in (self.sysline,):
            lab.set_ellipsize(Pango.EllipsizeMode.END)
            lab.set_max_width_chars(48)
        foot.pack_end(self.sysline, False, False, 0)
        self.agent_chip = Gtk.Button()  # shown while an agent works in the browser: click to see every step
        self.agent_chip.set_relief(Gtk.ReliefStyle.NONE)
        self.agent_chip.get_style_context().add_class("compact")
        self.agent_chip.get_style_context().add_class("agent-chip")
        self.agent_chip.set_no_show_all(True)
        self.agent_chip.connect("clicked", lambda _b: self.show_agent_steps())
        foot.pack_start(self.agent_chip, False, False, 0)
        self.vpn_chip = Gtk.Button()  # shown while the VPN is connected: click to open the browser's VPN menu
        self.vpn_chip.set_relief(Gtk.ReliefStyle.NONE)
        self.vpn_chip.get_style_context().add_class("compact")
        self.vpn_chip.get_style_context().add_class("vpn-chip")
        self.vpn_chip.set_no_show_all(True)
        self.vpn_chip.connect("clicked", lambda _b: self.open_vpn())
        foot.pack_start(self.vpn_chip, False, False, 0)
        from .netpanel import NetButton
        self.net = NetButton(self.client)
        foot.pack_start(self.net, False, False, 0)
        self.usage = Gtk.Label(label="")
        self.usage.set_ellipsize(Pango.EllipsizeMode.END)
        self.usage.set_max_width_chars(34)
        foot.pack_start(self.usage, False, False, 0)
        from .capture import CaptureButton
        self.capture = CaptureButton(self)
        foot.pack_start(self.capture, False, False, 0)
        root.pack_start(top, False, False, 0)
        self.banner = Gtk.Box(spacing=12)
        self.banner.get_style_context().add_class("banner")
        self.banner_text = Gtk.Label(xalign=0.0)
        self.banner_text.set_line_wrap(True)
        self.banner_text.set_max_width_chars(90)
        self.banner.pack_start(self.banner_text, True, True, 0)
        self.banner_text.show()
        self.banner_btn = Gtk.Button(label="Switch")
        self.banner_btn.get_style_context().add_class("suggested")
        self.banner_btn.connect("clicked", self._banner_switch)
        self.banner.pack_end(self.banner_btn, False, False, 0)
        dismiss = Gtk.Button(label="Not now")
        dismiss.connect("clicked", lambda _b: (setattr(self, "_dismissed", self._banner_target), self.banner.hide()))
        dismiss.show()
        self.banner_btn.show()
        self.banner.pack_end(dismiss, False, False, 0)
        self.banner.set_no_show_all(True)
        self._banner_target, self._dismissed = None, None
        root.pack_start(self.banner, False, False, 0)
        body = Gtk.Box()
        rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        rail.get_style_context().add_class("rail")
        self.rail, self._rail_items, self._rail_seps = rail, {}, []
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(160)
        self.board = Board(self.open_agent, self.new_agent)
        self.board.approve_btn.connect("clicked", lambda _b: self._approve_all())
        self.board.inspect_cb, self.board.approve_cb = self._inspect_async, self._approve_single
        self.board.close_cb = self._close_session
        self.board.interrupt_cb = self._interrupt
        self.board.idle_btn.connect("clicked", lambda _b: self.board.idle_clicked() and self._close_idle())
        self._approvals = {"items": [], "bulk_enabled": False}
        self.agent = AgentView(self.client)
        self.stack.add_named(self.board, "board")
        self.stack.add_named(self.agent, "agent")
        self.agent.back_cb = lambda: self.buttons["board"].set_active(True)
        self.agent.switch_cb = lambda sid: self.open_agent(sid)
        self.agent.close_cb = lambda v: self.board._confirm_close(v)
        # The other screens are built the first time you open them: a window you only use for the board stays
        # small, and the daemon is not asked to scan graphs or toolboxes nobody looked at.
        self.conv = self.accounts_view = None
        self._lazy = {"tasks": lambda: TasksView(self.client), "hours": lambda: HoursView(self.client),
                      "chats": lambda: ConversationsView(self.client), "map": lambda: MapView(self.client),
                      "tools": self._make_tools, "browser": self._make_browser,
                      "docs": self._make_docs}
        for key in self._lazy:
            self.stack.add_named(Gtk.Box(), key)
        self.bridge = AgentBridge(self.agent_browser, self.client, self)  # agents can use the browser whether or not its page is open
        self.bridge.resolve = self._session_info
        self.bridge.listeners.append(lambda: GLib.idle_add(self._agent_chip))
        if not self._chromium():  # with Chromium, its own window answers the agents
            self.bridge.start()
        self.buttons = {}
        group = None
        for i, (key, text, icon) in enumerate(SECTIONS, 1):
            b = Gtk.RadioButton.new_from_widget(group)
            b.set_mode(False)
            img = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.SMALL_TOOLBAR)
            from .ui_kit import icon_px
            img.set_pixel_size(icon_px(16))
            b.set_image(img)
            b.set_label(text)  # tab-bars.md: include labels; they also name the control for screen readers
            b.set_image_position(Gtk.PositionType.LEFT)
            b.set_always_show_image(True)
            b.get_child().set_halign(Gtk.Align.START)
            b.get_style_context().add_class("railbtn")
            b.set_tooltip_text("%s (%d)" % (text, i))
            b.connect("toggled", lambda w, k=key: w.get_active() and self._show_page(k))
            group = group or b
            self.buttons[key] = b
            b.connect("button-press-event", lambda w, ev, k=key: self._rail_menu(ev, k) if ev.button == 3 else False)
            if key in GROUP_STARTS:
                sep = Gtk.Separator()
                sep.get_style_context().add_class("rail-sep")
                sep.set_margin_top(2)
                sep.set_margin_bottom(2)
                rail.pack_start(sep, False, False, 0)
                self._rail_seps.append((sep, key))
            if key == "board":
                ov = Gtk.Overlay()
                ov.add(b)
                self.badge = Gtk.Label(label="")
                self.badge.get_style_context().add_class("badge")
                self.badge.set_halign(Gtk.Align.END); self.badge.set_valign(Gtk.Align.START)
                self.badge.set_no_show_all(True)
                ov.add_overlay(self.badge)
                self.badge.set_size_request(16, 16)
                self.badge.set_margin_top(3); self.badge.set_margin_end(3)
                rail.pack_start(ov, False, False, 0)
                self._rail_items[key] = ov
            else:
                rail.pack_start(b, False, False, 0)
                self._rail_items[key] = b
        gear = Gtk.Button()
        gear.set_image(Gtk.Image.new_from_icon_name("emblem-system-symbolic", Gtk.IconSize.SMALL_TOOLBAR))
        gear.set_label("Settings")
        gear.set_image_position(Gtk.PositionType.LEFT)
        gear.set_always_show_image(True)
        gear.get_child().set_halign(Gtk.Align.START)
        gear.get_style_context().add_class("railbtn")
        gear.set_tooltip_text("Settings (,)")
        gear.connect("clicked", lambda _b: self._open_settings())
        rail.pack_end(gear, False, False, 0)
        rail.connect("button-press-event", lambda w, ev: self._rail_menu(ev, None) if ev.button == 3 else False)
        self._rail_drag_setup()
        body.pack_start(rail, False, False, 0)
        body.pack_start(self.stack, True, True, 0)
        root.pack_start(body, True, True, 0)
        root.pack_end(foot, False, False, 0)
        self.add(root)
        self.connect("key-press-event", self._key)
        self._arrange_rail()
        from .a11y import name_controls
        name_controls(root)
        self.connect("destroy", lambda *_: self.client.stop())
        self.client.start()
        GLib.timeout_add_seconds(5, self._tick_rss)
        GLib.timeout_add_seconds(10, self._poll_accounts)
        GLib.timeout_add_seconds(6, self._poll_dev)
        GLib.timeout_add_seconds(30, self._poll_today)
        GLib.timeout_add_seconds(2, lambda: (self._poll_today(), False)[1])
        GLib.timeout_add_seconds(3, self._poll_approvals)
        self._poll_accounts()
        GLib.timeout_add_seconds(4, self._warm_browser)

    def _warm_browser(self):
        """Start the Chromium browser in the background so the Browser page opens at once (Settings > Browser can turn this off)."""
        from . import browser_store
        if self._embedded() and browser_store.settings().get("browser_warm", True):
            self._build_page("browser")
            view = self.stack.get_child_by_name("browser")
            if hasattr(view, "start"):
                view.start()
        return False

    def _key(self, _w, ev):
        if (ev.state & Gdk.ModifierType.CONTROL_MASK) and (ev.state & Gdk.ModifierType.SHIFT_MASK) and ev.keyval in (Gdk.KEY_P, Gdk.KEY_p):
            self.open_palette()
            return True
        if (ev.state & Gdk.ModifierType.CONTROL_MASK) and ev.keyval in (Gdk.KEY_b, Gdk.KEY_B) and not (ev.state & Gdk.ModifierType.SHIFT_MASK):
            self.toggle_rail()
            return True
        if (ev.state & Gdk.ModifierType.CONTROL_MASK) and not ev.state & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.MOD1_MASK) and ev.keyval in (Gdk.KEY_n, Gdk.KEY_N) and self.stack.get_visible_child_name() == "tasks":
            view = self.stack.get_child_by_name("tasks")
            if hasattr(view, "new_item"):
                view.new_item()
                return True
        if (ev.state & Gdk.ModifierType.CONTROL_MASK) and (ev.state & Gdk.ModifierType.MOD1_MASK) and self.stack.get_visible_child_name() == "agent":
            step = {Gdk.KEY_Down: 1, Gdk.KEY_Up: -1}.get(ev.keyval)
            if ev.keyval == Gdk.KEY_Left:
                self.buttons["board"].set_active(True)
                return True
            if step and self.agent.sid:
                nxt = al.neighbour(self.reply or {}, self.agent.sid, step)
                if nxt:
                    self.open_agent(nxt)
                return True
        if (ev.state & Gdk.ModifierType.CONTROL_MASK) and ev.keyval in (Gdk.KEY_q, Gdk.KEY_Q) and not ev.state & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.MOD1_MASK):
            self.get_application().quit()  # the window only: the daemon and every agent keep running
            return True
        if not al.shortcuts_active(self.get_focus()):
            return False
        if ev.keyval == Gdk.KEY_slash or (ev.keyval == Gdk.KEY_k and ev.state & Gdk.ModifierType.CONTROL_MASK):
            self.search.grab_focus(); return True
        if ev.keyval == Gdk.KEY_comma and not ev.state & Gdk.ModifierType.CONTROL_MASK:
            self._open_settings(); return True
        for i, key in enumerate(self._rail_shown[:9], 1):  # digits follow what the sidebar shows, in its order; they stop at 9
            if ev.keyval == getattr(Gdk, "KEY_%d" % i):
                self.buttons[key].set_active(True); return True
        return False

    # --- sidebar: hide, show, reorder, or hide it all --------------------------------------------------------------
    _rail_shown = [k for k, _t, _i in SECTIONS]

    def _arrange_rail(self):
        from . import browser_store, rail_logic
        s = browser_store.settings()
        titles = {k: t for k, t, _i in SECTIONS}
        shown, seq = rail_logic.arrange([k for k, _t, _i in SECTIONS], s["rail_order"], s["rail_hidden"])
        self._rail_shown = shown
        for pos, k in enumerate(seq):
            self.rail.reorder_child(self._rail_items[k], pos)
        custom = bool(s["rail_order"]) or bool(s["rail_hidden"])
        for sep, before in self._rail_seps:  # dividers belong to the default grouping; once you arrange the sidebar yourself they step aside
            sep.set_no_show_all(True)
            sep.set_visible(not custom and before in shown)
            if not custom:
                self.rail.reorder_child(sep, max(0, list(self.rail.get_children()).index(self._rail_items[before])))
        for k, w in self._rail_items.items():
            w.show_all()  # the Board entry is an overlay: its button must be shown before the overlay is told to stay put
            w.set_no_show_all(True)  # show_all must not bring a hidden entry back
            w.set_visible(k in shown)
        for i, k in enumerate(shown, 1):
            self.buttons[k].set_tooltip_text("%s (%d)" % (titles[k], i) if i <= 9 else titles[k])
        for c in self.rail.get_children():
            if c not in self._rail_items.values():
                c.show_all()  # the settings button: with the rail marked no-show-all, show_all would never reach it
        self.rail.set_no_show_all(True)
        self.rail.set_visible(not s["rail_off"])

    # drag a sidebar icon to where you want it
    def _rail_drag_setup(self):
        targets = [Gtk.TargetEntry.new("xerm/rail", Gtk.TargetFlags.SAME_APP, 0)]
        for key, b in self.buttons.items():
            b.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, targets, Gdk.DragAction.MOVE)
            b.connect("drag-data-get", lambda w, ctx, data, info, t, k=key: data.set(data.get_target(), 8, k.encode()))  # a custom target carries bytes, not text
            b.connect("drag-begin", lambda w, ctx, k=key: setattr(self, "_rail_dragging", k))
            b.connect("drag-end", lambda w, ctx: (setattr(self, "_rail_dragging", None), self._rail_mark(None)))
        self.rail.drag_dest_set(Gtk.DestDefaults.ALL, targets, Gdk.DragAction.MOVE)
        self.rail.connect("drag-motion", lambda w, ctx, x, y, t: (self._rail_mark(self._rail_index(y)), Gdk.drag_status(ctx, Gdk.DragAction.MOVE, t), True)[2])
        self.rail.connect("drag-leave", lambda *_a: self._rail_mark(None))
        self.rail.connect("drag-data-received", lambda w, ctx, x, y, data, info, t: self._rail_dropped((data.get_data() or b"").decode(), y))

    _rail_dragging = None

    def _rail_index(self, y, skip=None):
        """Where a drop at height y lands among the other entries that are showing: after every icon whose middle is above it."""
        n = 0
        for k in (k for k in self._rail_shown if k != (skip or self._rail_dragging)):
            a = self._rail_items[k].get_allocation()
            if a.y + a.height / 2 < y:
                n += 1
        return n

    def _rail_mark(self, index):
        for k in self._rail_shown:
            ctx = self._rail_items[k].get_style_context()
            ctx.remove_class("rail-drop-above")
            ctx.remove_class("rail-drop-below")
        rest = [k for k in self._rail_shown if k != self._rail_dragging]
        if index is not None and rest:
            if index < len(rest):
                self._rail_items[rest[index]].get_style_context().add_class("rail-drop-above")
            else:
                self._rail_items[rest[-1]].get_style_context().add_class("rail-drop-below")

    def _rail_dropped(self, key, y):
        from . import browser_store, rail_logic
        self._rail_mark(None)
        if key not in self._rail_items:
            return
        s = browser_store.settings()
        _shown, seq = rail_logic.arrange([k for k, _t, _i in SECTIONS], s["rail_order"], s["rail_hidden"])
        hidden = [k for k in seq if k not in self._rail_shown]
        idx = self._rail_index(y, skip=key)
        self._rail_dragging = None
        self._save_rail(rail_order=rail_logic.place(self._rail_shown, hidden, key, idx))

    def _save_rail(self, **kw):
        from . import browser_store
        s = browser_store.settings()
        s.update(kw)
        browser_store.save_settings(s)
        self._arrange_rail()

    def toggle_rail(self):
        """Hide or show the whole sidebar (Ctrl+B). Pages stay reachable from the command palette (Ctrl+Shift+P)."""
        from . import browser_store
        self._save_rail(rail_off=not browser_store.settings()["rail_off"])

    def _rail_menu(self, ev, key):
        from . import browser_store, ctxmenu, rail_logic
        s = browser_store.settings()
        _shown, seq = rail_logic.arrange([k for k, _t, _i in SECTIONS], s["rail_order"], s["rail_hidden"])
        title = {k: t for k, t, _i in SECTIONS}.get(key, "")
        items = []
        if key:
            items += [("Move up", lambda: self._save_rail(rail_order=rail_logic.move(seq, key, -1)), seq.index(key) > 0),
                      ("Move down", lambda: self._save_rail(rail_order=rail_logic.move(seq, key, 1)), seq.index(key) < len(seq) - 1),
                      ("Hide %s from the sidebar" % title, lambda: self._save_rail(rail_hidden=sorted(set(s["rail_hidden"]) | {key})), key != rail_logic.ALWAYS), None]
        items += [("Customize sidebar…", self._customize_rail, True), ("Hide the whole sidebar (Ctrl+B)", self.toggle_rail, True)]
        return ctxmenu.show(ev, items)

    def _customize_rail(self):
        """A list of every page with a switch to show or hide it and arrows to move it. Changes apply at once."""
        from . import browser_store, rail_logic
        dlg = Gtk.Dialog(title="Sidebar", transient_for=self, modal=True)
        dlg.add_button("Done", Gtk.ResponseType.OK)
        box = dlg.get_content_area()
        box.set_spacing(6)
        for m in ("start", "end", "top", "bottom"):
            getattr(box, "set_margin_" + m)(12)
        box.pack_start(label("Show the pages you use, in the order you want. Board always stays. Right-click the sidebar for the same options; Ctrl+B hides all of it.", "dim"), False, False, 0)
        lst = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.pack_start(lst, True, True, 0)
        titles = {k: t for k, t, _i in SECTIONS}

        def fill():
            for c in lst.get_children():
                c.destroy()
            s = browser_store.settings()
            _shown, seq = rail_logic.arrange([k for k, _t, _i in SECTIONS], s["rail_order"], s["rail_hidden"])
            for k in seq:
                row = Gtk.Box(spacing=6)
                sw = Gtk.Switch()
                sw.set_active(k == rail_logic.ALWAYS or k not in s["rail_hidden"])
                sw.set_sensitive(k != rail_logic.ALWAYS)
                sw.connect("notify::active", lambda w, _p, k=k: (self._save_rail(rail_hidden=sorted((set(browser_store.settings()["rail_hidden"]) - {k}) if w.get_active() else (set(browser_store.settings()["rail_hidden"]) | {k}))), None)[1])
                row.pack_start(sw, False, False, 0)
                row.pack_start(label(titles[k], ""), True, True, 0)
                for arrow, d in (("go-up-symbolic", -1), ("go-down-symbolic", 1)):
                    b = Gtk.Button.new_from_icon_name(arrow, Gtk.IconSize.MENU)
                    b.connect("clicked", lambda _b, k=k, d=d: (self._save_rail(rail_order=rail_logic.move(seq, k, d)), fill()))
                    row.pack_end(b, False, False, 0)
                lst.pack_start(row, False, False, 0)
            lst.show_all()
        fill()
        off = Gtk.CheckButton(label="Hide the whole sidebar")
        off.set_active(browser_store.settings()["rail_off"])
        off.connect("toggled", lambda w: self._save_rail(rail_off=w.get_active()))
        box.pack_start(off, False, False, 4)
        box.show_all()
        dlg.run()
        dlg.destroy()

    def _on_search(self, entry):
        self.board.set_filter(entry.get_text())
        if entry.get_text().strip():
            self.buttons["board"].set_active(True)  # search only filters the Board

    def open_terminal(self, tmux_name):
        self.buttons["agent"].set_active(True)
        self.agent.attach_session(tmux_name)

    def _activate(self, acct_id):
        def work():
            try:
                self.client.call("accounts.activate", {"id": acct_id})
                err = ""
            except RuntimeError as e:
                err = str(e)
            GLib.idle_add(self._activated, err)
        threading.Thread(target=work, daemon=True).start()

    def _activated(self, err):
        if err:
            self.banner_text.set_text(err)
            self.banner_btn.hide()
            self.banner.show()
            self._sw_sig = None  # rebuild the switcher from the real state: the slider must not lie
        self._poll_accounts()
        return False

    def _banner_switch(self, _b):
        if self._banner_target == "opencode":
            self.banner.hide()
            self.new_agent(preset="opencode")
            return
        if self._banner_target:
            self._activate(self._banner_target)
            self.banner.hide()

    def _refresh_switcher(self):
        items = acl.switcher_items(self.accounts, self.reply.get("account_usage"))
        sig = (items, len(self.accounts))
        if sig != self._sw_sig:
            self._sw_sig = sig
            for c in self.switcher.get_children():
                self.switcher.remove(c)
            if len(items) == 2:
                self._build_toggle(items)
            else:
                self._build_segments(items)
            self.switcher.set_visible(len(items) > 1)
        sug = acl.limit_suggestion(self.accounts, self.reply.get("account_usage"))
        if sug and sug["to_id"] != self._dismissed:
            self._banner_target = sug["to_id"]
            self.banner_text.set_text(sug["text"])
            self.banner_btn.set_label("Use %s" % sug["to_name"])
            self.banner_btn.show()
            self.banner.show()
        elif not sug:
            self._banner_target = None
            used = acl.limit_used_up(self.accounts, self.reply.get("account_usage"))
            if used and self._dismissed != "opencode":
                self._banner_target = "opencode"
                self.banner_text.set_text(used["text"])
                self.banner_btn.set_label("Start OpenCode")
                self.banner_btn.show()
                self.banner.show()
            else:
                self.banner.hide()

    def _build_toggle(self, items):
        """Two accounts: one slider, an account on each side. Off = first, on = second."""
        (id1, text1, act1, _s1), (id2, text2, act2, _s2) = items
        left, right = Gtk.Label(label=text1), Gtk.Label(label=text2)
        sw = Gtk.Switch()
        sw.set_valign(Gtk.Align.CENTER)
        sw.set_tooltip_text("Switch the account new sessions start on. Running sessions are never changed.")
        self._sw_block = True
        sw.set_active(act2)
        self._sw_block = False

        def dim():
            on = sw.get_active()
            for lab, hot in ((left, not on), (right, on)):
                ctx = lab.get_style_context()
                ctx.remove_class("acct-on")
                ctx.remove_class("acct-off")
                ctx.add_class("acct-on" if hot else "acct-off")
        dim()

        def toggled(w, _p):
            dim()
            if not self._sw_block:
                self._activate(id2 if w.get_active() else id1)
        sw.connect("notify::active", toggled)
        for w in (left, sw, right):
            w.show()
        self.switcher.set_spacing(8)
        self.switcher.pack_start(left, False, False, 0)
        self.switcher.pack_start(sw, False, False, 0)
        self.switcher.pack_start(right, False, False, 0)
        self._toggle = sw

    def _build_segments(self, items):
        self.switcher.set_spacing(0)
        group = None
        for aid, text, active, signed in items:
            b = Gtk.RadioButton.new_with_label_from_widget(group, text)
            b.set_mode(False)
            b.set_active(active)
            b.set_tooltip_text("New sessions start on this account" if signed else "Sign in to this account first (Accounts)")
            b.connect("toggled", lambda w, aid=aid: w.get_active() and not self._is_active(aid) and self._activate(aid))
            group = group or b
            b.get_style_context().add_class("segbtn")
            b.show()
            self.switcher.pack_start(b, False, False, 0)

    def _is_active(self, aid):
        return any(a["id"] == aid and a.get("active") for a in self.accounts)

    def _poll_today(self):
        if self.stack.get_visible_child_name() != "board":
            return True

        def work():
            try:
                res = self.client.call("hours.week", None) or {}
            except RuntimeError:
                res = {}
            from . import hours_logic as hl
            line = hl.today_line(res.get("today"), res.get("hands"))
            GLib.idle_add(lambda: (self.board.today.set_text(line), False)[1])
        threading.Thread(target=work, daemon=True).start()
        return True

    def _poll_dev(self):
        """Look for local dev servers every few seconds (cheap: one ss call in a thread) and show them on the Board."""
        import threading
        from . import devservers
        if self.stack.get_visible_child_name() not in ("board", "browser"):
            return True  # the list is only shown on the Board (and offered in the palette): no need to look while you are elsewhere

        def work():
            devs = devservers.scan()
            GLib.idle_add(self._show_dev, devs)
        threading.Thread(target=work, daemon=True).start()
        return True

    def _show_dev(self, devs):
        self._devs = devs
        web = self.stack.get_child_by_name("browser")
        info = web.dev_info() if web is not None and hasattr(web, "dev_info") else {}
        if web is not None and hasattr(web, "poll_dev_errors"):
            web.poll_dev_errors()
        self.board.set_dev(devs, (self.reply or {}).get("sessions") or [], info, self._open_in_browser)
        return False

    def _poll_approvals(self):
        def work():
            try:
                res = self.client.call("approve.list", None) or {}
            except RuntimeError:
                res = None
            if res is not None:
                GLib.idle_add(self._got_approvals, res)
            try:
                idle = self.client.call("session.idle", None) or {}
                GLib.idle_add(lambda: (self.board.set_idle(idle), False)[1])
            except RuntimeError:
                pass
        if self.get_mapped() and self.stack.get_visible_child_name() == "board":
            threading.Thread(target=work, daemon=True).start()
        return True

    def _got_approvals(self, res):
        self._approvals = res
        self.board.set_approvals(res.get("items") or [])
        return False

    def agent_browser(self):
        """The browser an agent drives. It is built on first use without switching the window to it, so agents
        work in the background while you stay on whatever page you are on."""
        self._build_page("browser")
        view = self.stack.get_child_by_name("browser")
        if getattr(view, "bridge", 1) is None:  # first time: let the browser page follow the agents' steps
            view.bind_bridge(self.bridge)
        return view

    def _make_browser(self):
        if self._embedded():
            from .electron_embed import ElectronEmbed
            view = ElectronEmbed()
            self.connect("destroy", lambda *_: view.stop())
            return view
        return BrowserView(self.client)

    def _embedded(self):
        """Chromium hosted inside this window (X11 with Electron installed)."""
        from . import electron_embed
        return self._chromium() and electron_embed.supported()

    def _open_in_browser(self, url=""):
        """An address in the browser: Chromium (inside this window, else its own window) when installed, else the built-in WebKit page."""
        if self._chromium():
            if self._embedded():
                self.buttons["browser"].set_active(True)
                self.stack.get_child_by_name("browser").start([url] if url else [])
                return
            from . import electron_browser
            electron_browser.launch([url] if url else [])
            return
        self.buttons["browser"].set_active(True)
        view = self.agent_browser()
        view.open_url(url) if url else view.new_tab(focus=True)

    def _chromium(self):
        from . import browser_store, electron_browser
        return electron_browser.engine(browser_store.settings().get("browser_engine", "auto")) == "electron"

    def _show_page(self, key):
        if key == "browser" and self._embedded():
            self._prev_section = key
            self.set_title("Browser")
            self._build_page(key)
            self.stack.set_visible_child_name(key)
            self.stack.get_child_by_name(key).start()
            return
        if key == "browser" and self._chromium():  # no X11 to host it: the browser is its own window; this window keeps the page you were on
            from . import electron_browser
            electron_browser.launch()
            prev = getattr(self, "_prev_section", "board")
            GLib.idle_add(lambda: (self.buttons[prev].set_active(True), False)[1])
            return
        self._prev_section = key
        self.set_title(next((x[1] for x in SECTIONS if x[0] == key), "xerm"))  # windows.md: title the window by its content
        self._build_page(key)
        self.stack.set_visible_child_name(key)
        if key in ("tasks", "accounts", "map", "chats", "tools", "hours"):  # the browser keeps its own focus
            # no field grabs the keyboard on arrival: its hint stays visible and the number shortcuts keep working
            GLib.idle_add(lambda: (self.set_focus(None), False)[1])

    def _build_page(self, key):
        make = self._lazy.pop(key, None)
        if make:
            old = self.stack.get_child_by_name(key)
            if old:
                self.stack.remove(old)
            view = make()
            from .a11y import name_controls
            name_controls(view)
            if key == "chats":
                self.conv = view
                view.open_agent_cb = self.open_agent
            elif key == "accounts":
                self.accounts_view = view
            self.stack.add_named(view, key)
            view.show_all()
            if self.reply:
                getattr(view, "update", lambda _r: None)(self.reply)

    def palette_items(self):
        """Everything the command palette can do right now."""
        from . import browser_theme as bt
        items = [{"title": "Go to %s" % title, "hint": "page", "run": lambda k=key: self.buttons[k].set_active(True)} for key, title, _i in SECTIONS]
        web = None if self._chromium() else self.stack.get_child_by_name("browser")
        if web is not None and hasattr(web, "_all_tabs"):
            for t in web._all_tabs():
                items.append({"title": "Tab: %s" % (t.title or t.url or "New tab"), "hint": (t.url or "")[:40], "run": lambda t=t: (self.buttons["browser"].set_active(True), web.show_tab(t))})
        items.append({"title": "New browser tab", "hint": "browser", "keywords": "open page",
                      "run": lambda: self._open_in_browser("")})
        # work you do every day, reachable from one place
        def tasks_page():
            self.buttons["tasks"].set_active(True)
            return self.stack.get_child_by_name("tasks")

        def docs_page():
            self.buttons["docs"].set_active(True)
            return self.stack.get_child_by_name("docs")
        items += [
            {"title": "New agent", "hint": "agents", "keywords": "start claude session", "run": self.new_agent},
            {"title": "New task", "hint": "tasks", "keywords": "queue draft schedule", "run": lambda: (tasks_page(), self.stack.get_child_by_name("tasks").new_item())},
            {"title": "New note", "hint": "tasks", "keywords": "memory remember", "run": lambda: (tasks_page().tab_btns["notes"].set_active(True), self.stack.get_child_by_name("tasks").new_item())},
            {"title": "Go to file in Documents", "hint": "documents", "keywords": "open quick", "run": lambda: docs_page().quick_open()},
            {"title": "Search in files", "hint": "documents", "keywords": "find grep text", "run": lambda: docs_page().search_in_files()},
            {"title": "Show or hide hidden files", "hint": "documents", "keywords": "dotfiles env", "run": lambda: docs_page().hidden_btn.set_active(not docs_page().hidden_btn.get_active())},
            {"title": "Settings: Browser", "hint": "settings", "keywords": "engine chromium", "run": lambda: self._open_settings(None, "browser")},
            {"title": "Settings: Appearance", "hint": "settings", "keywords": "theme dark light", "run": lambda: self._open_settings(None, "appearance")},
            {"title": "Settings: Notifications", "hint": "settings", "run": lambda: self._open_settings(None, "notifications")},
        ]
        for v in (self.reply or {}).get("sessions") or []:
            if v.get("sid") and v.get("status") in ("working", "waiting", "done", "idle") and (v.get("live") or v.get("status") in ("working", "waiting")):
                items.append({"title": "Agent: %s" % (v.get("project") or v["sid"][:8]), "hint": "%s \u00b7 %s" % (v.get("agent", ""), v.get("status", "")), "run": lambda s=v["sid"]: self.open_agent(s)})
        for key, t in bt.THEMES.items():
            items.append({"title": "Theme: %s" % t["label"], "hint": "appearance", "keywords": "colour color dark light", "run": lambda k=key: self.apply_theme(k)})
        items += [{"title": "Screenshot: choose an area", "hint": "capture", "keywords": "screen shot", "run": lambda: self.capture.shot("area")},
                  {"title": "Screenshot: this xerm window", "hint": "capture", "run": self.capture.shot_xerm},
                  {"title": "Stop recording" if self.capture.proc else "Record the screen", "hint": "capture", "keywords": "video screencast",
                   "run": self.capture.stop_recording if self.capture.proc else (lambda: self.capture.record(False))},
                  {"title": "Glance: small always-on-top window", "hint": "xerm", "keywords": "mini widget floating", "run": self.open_glance},
                  {"title": "Customize sidebar", "hint": "xerm", "keywords": "hide show reorder pages rail", "run": self._customize_rail},
                  {"title": "Hide or show the sidebar", "hint": "Ctrl+B", "run": self.toggle_rail},
                  {"title": "Open settings", "hint": "xerm", "run": self._open_settings},
                  {"title": "Run a network speed test", "hint": "network", "keywords": "internet download upload", "run": self.net.clicked}]
        if not self._chromium():  # the built-in browser's own features
            items += [{"title": "Private window (leave)" if getattr(web, "private", False) else "New private window", "hint": "browser", "keywords": "incognito",
                       "run": lambda: (self.buttons["browser"].set_active(True), self.agent_browser().toggle_private())},
                      {"title": "Open the VPN menu", "hint": "browser", "keywords": "tor nordvpn wireguard location", "run": self.open_vpn},
                      {"title": "Show what agents are doing in the browser", "hint": "agents", "keywords": "steps activity", "run": self.show_agent_steps}]
        for d in getattr(self, "_devs", []):
            items.append({"title": "Dev server :%d (%s)" % (d["port"], d["project"]), "hint": "open in xerm", "keywords": "localhost",
                          "run": lambda d=d: self._open_in_browser("http://localhost:%d/" % d["port"])})
        return items

    def palette_run(self, title):
        """Run a command-palette entry by its title (the menu reuses what the palette can already do)."""
        for it in self.palette_items():
            if it["title"] == title:
                return it["run"]()

    def show_about(self):
        d = Gtk.AboutDialog(transient_for=self, modal=True, program_name="xerm", comments="A command center for AI coding agents.",
                            website="https://github.com/dev-tyta/xerm", license_type=Gtk.License.MIT_X11, copyright="\u00a9 2026 Testimony Adekoya")
        d.run()
        d.destroy()

    def show_shortcuts(self):
        from .appmenu import shortcuts_dialog
        shortcuts_dialog(self)

    def open_palette(self):
        from .palette import Palette
        Palette(self, self.palette_items(), self._open_in_browser)

    def _agent_chip(self):
        b = self.bridge
        if b.log and (b.paused or b.active()):
            last = b.log[-1]
            self.agent_chip.set_label("\u25cf %s in the browser%s" % (last["agent"], " (paused)" if b.paused else ""))
            self.agent_chip.set_tooltip_text(last["summary"])
            self.agent_chip.show()
        else:
            self.agent_chip.hide()
        GLib.timeout_add_seconds(9, lambda: (self._agent_chip(), False)[1]) if b.log and b.active() else None
        return False

    def _session_info(self, sid):
        for v in (self.reply or {}).get("sessions") or []:
            if v.get("sid") == sid:
                return {"project": v.get("project"), "title": v.get("title")}
        return None

    def show_agent_steps(self):
        """Open the browser with the panel of the agent that worked there last."""
        self.buttons["browser"].set_active(True)
        view = self.agent_browser()
        last = self.bridge.log[-1]["key"] if self.bridge.log else None
        GLib.idle_add(lambda: (view.agent_strip.open_agent(last), False)[1])

    def _show_vpn(self, vpn):
        """The VPN chip in the top bar: a shield and the location while connected, so you can always see it."""
        if not vpn:
            self.vpn_chip.hide()
            return
        box = Gtk.Box(spacing=5)
        box.pack_start(Gtk.Image.new_from_icon_name("security-high-symbolic" if vpn.get("state") == "on" else "security-medium-symbolic", Gtk.IconSize.MENU), False, False, 0)
        box.pack_start(Gtk.Label(label=(vpn.get("name") or "VPN") if vpn.get("state") == "on" else "VPN\u2026"), False, False, 0)
        old = self.vpn_chip.get_child()
        if old is not None:
            self.vpn_chip.remove(old)
        self.vpn_chip.add(box)
        self.vpn_chip.set_tooltip_text("VPN %s: %s. Click for the VPN menu." % ("connected" if vpn.get("state") == "on" else "connecting", vpn.get("name", "")))
        self.vpn_chip.show_all()

    def open_vpn(self):
        """Show the browser's VPN menu."""
        self.buttons["browser"].set_active(True)
        view = self.agent_browser()
        GLib.idle_add(lambda: (view.shield.clicked(), False)[1])

    def open_glance(self):
        from .glance import Glance
        if getattr(self, "_glance", None) is not None:
            self._glance.present()
            return
        self._glance = Glance(self)
        self._glance.connect("destroy", lambda *_: setattr(self, "_glance", None))

    def _make_tools(self):
        """Toolbox (what is installed and what it costs) and Hub (what agents did with xerm's tools) as two tabs of one page."""
        book = Gtk.Notebook()
        book.set_show_border(False)
        book.append_page(ToolboxView(self.client), Gtk.Label(label="Toolbox"))
        book.append_page(HubView(self.client), Gtk.Label(label="Hub"))
        return book

    def _make_docs(self):
        from .docs_page import DocsView  # GtkSource loads only when you open Documents
        return DocsView(self.client)

    def _on_delete(self, _w, _ev):
        """Closing the window with unsaved edits asks first; False lets it close."""
        docs = self.stack.get_child_by_name("docs")
        return bool(docs is not None and hasattr(docs, "confirm_quit") and not docs.confirm_quit())

    def open_file(self, path):
        """Show a file (or folder) on the Documents page: read it, edit it, save it."""
        self.buttons["docs"].set_active(True)
        self._build_page("docs")
        self.stack.get_child_by_name("docs").open(path)

    def open_url(self, url):
        """Show the browser and open `url` in it, without disturbing the page of any other tab."""
        self._open_in_browser(url)

    def set_brand(self, name=None):
        """The logo in the top bar, in the artwork that suits the theme (light or dark)."""
        from . import browser_store, browser_theme, logo
        name = name or browser_store.settings()["theme"]
        pb = logo.pixbuf("lockup", 20, browser_theme.get(name)["scheme"])
        if pb is not None:
            self.brand.set_from_pixbuf(pb)
            self.brand.show()
            self._brand_text.hide()
            self._brand_text.set_no_show_all(True)
        else:
            self.brand.hide()

    def retheme(self, name):
        """Colour the terminals and the browser to match the theme (the stylesheet already changed)."""
        from .style import term_colors
        fg, bg, cur = (_parse(c) for c in term_colors(name))
        terms = [getattr(self.agent, "_term", None)] + list(getattr(getattr(self.agent, "dock", None), "_terms", {}).values())
        for t in terms:
            if t is not None:
                t.set_color_foreground(fg)
                t.set_color_background(bg)
                t.set_color_cursor(cur)
        self.set_brand(name)
        web = self.stack.get_child_by_name("browser")
        if web is not None and hasattr(web, "set_theme"):
            web.set_theme(name)
        docs = self.stack.get_child_by_name("docs")
        if docs is not None and hasattr(docs, "retheme"):
            from . import browser_theme
            docs.retheme(browser_theme.get(name)["scheme"] == "dark")

    def _open_settings(self, _arg=None, pane=None):
        """Ctrl+, / the gear: Settings opens on the pane you used last, or on `pane` when a command asks for one."""
        self._settings_tab(pane)

    def _settings_tab(self, page=None):
        """Settings: General and Accounts (the logins, usage and switching) as two tabs of one dialog."""
        def leave(fn):  # a button inside Accounts that opens an agent: close the dialog first
            return lambda *a: (self._sdlg.response(Gtk.ResponseType.CLOSE), fn(*a))
        if self.accounts_view is None:
            self.accounts_view = AccountsView(self.client, leave(self.open_terminal), leave(self.new_agent))
            if self.reply:
                self.accounts_view.update(self.reply)
        dlg = self._sdlg = SettingsDialog(self, self.client, lambda: dlg.book.set_current_page(1), accounts=self.accounts_view)
        dlg.show_all()
        if page is not None:
            dlg.book.set_current_page(page)
        dlg.run()
        par = self.accounts_view.get_parent()
        if par is not None:
            par.remove(self.accounts_view)  # it outlives the dialog: the window keeps updating it
        dlg.destroy()

    def _say(self, text):
        GLib.idle_add(lambda: (self.sysline.set_text(text), False)[1])

    def _close_session(self, sid, force):
        def work():
            try:
                self.client.call("session.close", {"sid": sid, "force": force})
                self._say("Session closed")
            except RuntimeError as e:
                self._say(str(e))
            GLib.idle_add(lambda: (self._poll_approvals(), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def _interrupt(self, sid):
        """Stop what an agent is doing right now (Escape in its terminal); the conversation stays."""
        def work():
            try:
                self.client.call("interrupt", {"sid": sid})
                self._say("Interrupted")
            except RuntimeError as e:
                self._say(str(e))
        threading.Thread(target=work, daemon=True).start()

    def _close_idle(self):
        def work():
            n = 0
            try:
                for s in (self.client.call("session.idle", None) or {}).get("sessions") or []:
                    self.client.call("session.close", {"sid": s["sid"]})
                    n += 1
                self._say("Closed %d idle session%s" % (n, "" if n == 1 else "s"))
            except RuntimeError as e:
                self._say(str(e))
            GLib.idle_add(lambda: (self._poll_approvals(), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def _inspect_async(self, sid, done):
        def work():
            try:
                res = self.client.call("inspect", {"sid": sid})
            except RuntimeError:
                res = None
            GLib.idle_add(lambda: (done(res), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def _approve_single(self, sid, command):
        def work():
            try:
                r = self.client.call("approve", {"sid": sid, "expect": command, "mode": "single"}) or {}
                msg = "" if r.get("Sent") else (r.get("Reason") or "not approved")
            except RuntimeError as e:
                msg = str(e)
            GLib.idle_add(lambda: (self.sysline.set_markup(GLib.markup_escape_text(msg)) if msg else None, self.board.update(self.reply) if False else None, False)[2])
        threading.Thread(target=work, daemon=True).start()

    def _approve_all(self):
        """Show exactly what would be approved, keep dangerous prompts out, and only act on an explicit click."""
        items = (self._approvals.get("items") or [])
        ok, blocked = al.bulk_split(items)
        dlg = Gtk.Dialog(title="Approve waiting prompts", transient_for=self, modal=True)
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL)
        box = dlg.get_content_area()
        box.set_spacing(8)
        for m in ("start", "end", "top", "bottom"):
            getattr(box, "set_margin_" + m)(16)
        enable = None
        if not self._approvals.get("bulk_enabled"):
            enable = Gtk.CheckButton(label="Turn on \u201cApprove all\u201d (you can turn it off again any time)")
            box.pack_start(enable, False, False, 0)
        checks = []
        for i in ok:
            cb = Gtk.CheckButton(label="%s  \u2014  %s" % (i["project"], i["command"].replace("\n", " \u23ce ")[:140]))
            cb.set_active(True)
            checks.append((cb, i))
            box.pack_start(cb, False, False, 0)
        for i in blocked:
            l = Gtk.Label(label="%s  \u2014  %s\nNeeds your individual approval (%s)" % (i["project"], i["command"].replace("\n", " \u23ce ")[:140], i.get("reason") or "not a recognised safe prompt"), xalign=0.0)
            l.get_style_context().add_class("usage-warn")
            box.pack_start(l, False, False, 4)
        go = dlg.add_button("Approve selected", Gtk.ResponseType.OK)
        go.get_style_context().add_class("suggested")
        go.set_sensitive(bool(ok))
        dlg.show_all()
        if dlg.run() == Gtk.ResponseType.OK:
            picks = [i for cb, i in checks if cb.get_active()]
            turn_on = bool(enable and enable.get_active())
            dlg.destroy()
            threading.Thread(target=self._do_approve_all, args=(picks, turn_on), daemon=True).start()
        else:
            dlg.destroy()

    def _do_approve_all(self, picks, turn_on):
        results = []
        try:
            if turn_on:
                self.client.call("approve.setting", {"bulk": True})
            for i in picks:
                try:
                    r = self.client.call("approve", {"sid": i["sid"], "expect": i["command"], "mode": "bulk"}) or {}
                    results.append((i["project"], bool(r.get("Sent")), r.get("Reason", "")))
                except RuntimeError as e:
                    results.append((i["project"], False, str(e)))
        except RuntimeError as e:
            results.append(("setting", False, str(e)))
        GLib.idle_add(lambda: (self.sysline.set_markup(GLib.markup_escape_text(al.bulk_summary(results))), False)[1])

    def _poll_accounts(self):
        def work():
            try:
                accts = self.client.call("accounts.list", None) or []
            except RuntimeError:
                accts = None
            if accts is not None:
                self.accounts = accts
                GLib.idle_add(self._refresh_switcher)
        threading.Thread(target=work, daemon=True).start()
        return True

    def new_agent(self, account=None, preset=None):
        dlg = Gtk.FileChooserDialog(title="Where should the agent work?", parent=self, action=Gtk.FileChooserAction.SELECT_FOLDER)
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Start", Gtk.ResponseType.OK)
        combo = None
        row = Gtk.Box(spacing=8)
        row.pack_start(Gtk.Label(label="Start with"), False, False, 0)
        which = Gtk.ComboBoxText()
        which.append("claude", "Claude Code")
        which.append("opencode", "OpenCode (free deepseek v4.1)")
        which.set_active_id(preset or "claude")
        row.pack_start(which, False, False, 0)
        if len(self.accounts) > 1:
            box = row
            box.pack_start(Gtk.Label(label="  Run under"), False, False, 0)
            combo = Gtk.ComboBoxText()
            for aid, lab in acl.choices(self.accounts):
                combo.append(aid, lab)
            combo.set_active_id(account or "default")
            box.pack_start(combo, False, False, 0)
        row.show_all()
        dlg.set_extra_widget(row)
        if dlg.run() == Gtk.ResponseType.OK:
            folder = dlg.get_filename()
            acct = (combo.get_active_id() if combo else None) or account
            agent = which.get_active_id() or "claude"
            dlg.destroy()

            def work():
                try:
                    res, err = self.client.call("agent.start", {"project": folder, "account": acct, "agent": agent}, timeout=45), ""
                except RuntimeError as e:
                    res, err = None, str(e)
                GLib.idle_add(self._started, res, err)
            threading.Thread(target=work, daemon=True).start()
        else:
            dlg.destroy()

    def _started(self, res, err):
        if err:
            m = Gtk.MessageDialog(parent=self, message_type=Gtk.MessageType.ERROR, buttons=Gtk.ButtonsType.CLOSE, text="Could not start the agent")
            m.format_secondary_text(err)
            m.run()
            m.destroy()
        else:
            self.buttons["agent"].set_active(True)
            self.agent.attach_session(res["tmux"])
        return False

    def open_agent(self, sid):
        self.buttons["agent"].set_active(True)
        self.agent.show_agent(sid, self.reply)

    def _on_reply(self, reply):
        GLib.idle_add(self._apply, reply)

    def _on_state(self, state):
        if state == "offline":
            GLib.idle_add(self._offline)

    def _offline(self):
        self.sysline.set_text("daemon not running — start it with: xerm daemon")
        self.sysline.get_style_context().add_class("offline")
        return False

    def _apply(self, reply):
        self.reply = reply
        self.sysline.get_style_context().remove_class("offline")
        self.board.show_account = acl.show_account_chip(reply.get("sessions") or [])
        self.board.update(reply)
        if self.conv:
            self.conv.update(reply)
        if self.accounts_view:
            self.accounts_view.update(reply)
        self._refresh_switcher()
        if self.stack.get_visible_child_name() == "agent":  # the agent screen is rebuilt when you open it
            self.agent.update(reply)
        self._tick_rss()
        return False

    def _tick_rss(self):
        sys_ = self.reply.get("sys") or {}
        parts = ["xerm <b>%.0f MB</b>" % rss_mb()]
        mem = sys_.get("mem") or {}
        if mem.get("total_mb"):
            parts.append("RAM <b>%.1f</b> / %.1f GB" % (mem["used_mb"] / 1024.0, mem["total_mb"] / 1024.0))
        txt, level = model.usage_text(self.reply.get("usage"), with_account=len(self.accounts) > 1)
        ctx = self.usage.get_style_context()
        for c in ("usage-ok", "usage-warn", "usage-crit"):
            ctx.remove_class(c)
        ctx.add_class("usage-" + level)
        self.usage.set_text(txt)
        self.usage.set_tooltip_text("Claude 5-hour usage limit (from the status-line tap)")
        if self.reply:
            self.net.update(self.reply)
            self._show_vpn(self.reply.get("vpn"))
            self.sysline.set_markup("   ".join(parts))
            n = (self.reply.get("counts") or {}).get("waiting", 0)
            self.badge.set_text(str(n))
            self.badge.set_visible(n > 0)
        return True


class App(Gtk.Application):
    def __init__(self, socket_path, agent=None, section=None):
        super().__init__(application_id="dev.xerm.Window", flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.socket_path, self.first_agent, self.section, self.win = socket_path, agent, section, None
        act = Gio.SimpleAction.new("show-agent", GLib.VariantType("s"))
        act.connect("activate", lambda _a, p: self._show(p.get_string()))
        self.add_action(act)

    def _css(self):
        from . import browser_store
        from .style import css_for
        self._provider = Gtk.CssProvider()
        self._provider.load_from_data(css_for(browser_store.settings()["theme"]))
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self._provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def apply_theme(self, name):
        """Re-colour the whole window (and its terminals and browser) in a theme, right now."""
        from . import browser_store
        from .style import css_for
        s = browser_store.settings()
        s["theme"] = name
        browser_store.save_settings(s)
        self._provider.load_from_data(css_for(name))
        if self.win:
            self.win.retheme(name)
            view = self.win.stack.get_child_by_name("browser")
            if hasattr(view, "send_theme"):
                view.send_theme(name)

    def do_activate(self):
        if not self.win:
            s = Gtk.Settings.get_default()
            if s.get_property("gtk-double-click-time") < 400:  # some systems ship 100-150 ms, which almost nobody can hit; double-click in xerm needs a human speed
                s.set_property("gtk-double-click-time", 400)
            Gtk.Window.set_default_icon_name("xerm")  # the xerm logo in the window, the dock and the task switcher
            self._css()
            self.win = Window(self, self.socket_path)
            if self.first_agent:
                GLib.timeout_add(600, lambda: self._show(self.first_agent) and False)
        self.win.show_all()
        self.win.set_focus(None)  # the search box must not grab the keyboard (and the 1-4 shortcuts) on open
        if self.section in self.win.buttons:
            self.win.buttons[self.section].set_active(True)
            self.section = None
        self.win.present()

    def do_open(self, files, _n, _hint):
        """Links handed to xerm (from other apps, `xdg-open`, or a second `xerm-ui <url>`) open in the browser."""
        self.do_activate()
        for f in files:
            if f.get_uri().startswith("file://"):  # a file handed over by the file manager's "Open with" or its right-click menu
                self.win.open_file(f.get_path())
            else:
                self.win.open_url(f.get_uri())

    def _show(self, sid):
        self.do_activate()
        self.win.open_agent(sid)
        return True


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    agent = None
    if "--agent" in argv:
        i = argv.index("--agent")
        agent = argv[i + 1] if i + 1 < len(argv) else None
    sock = os.environ.get("XERM_SOCKET") or (os.path.join(os.environ["XDG_RUNTIME_DIR"], "xerm.sock") if os.environ.get("XDG_RUNTIME_DIR") else "/tmp/xerm-%d.sock" % os.getuid())
    section = argv[argv.index("--section") + 1] if "--section" in argv and argv.index("--section") + 1 < len(argv) else None
    app = App(sock, agent, section)

    def quit_cleanly():
        """Logout, reboot or a closed terminal: close the window and stop the socket thread. Agents live in
        tmux and the daemon is a separate service, so neither is touched."""
        import shutil
        from . import browser_store
        shutil.rmtree(browser_store.private_dir(), ignore_errors=True)  # a private window never outlives the app
        if app.win:
            app.win.destroy()
        app.quit()
        return GLib.SOURCE_REMOVE
    import faulthandler  # kill -USR1 <pid> prints where the window is busy (to stderr); a support aid
    faulthandler.register(signal.SIGUSR1, all_threads=True)
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, quit_cleanly)
    from . import openurl
    openurl.handler = lambda url: app.win.open_url(url) if app.win else None
    openurl.file_handler = lambda path: app.win.open_file(path) if app.win else None
    urls = [a for a in argv if a.startswith(("http://", "https://", "xerm://", "file://")) or (not a.startswith("-") and os.path.exists(a))]
    return app.run(["xerm-ui"] + urls)
