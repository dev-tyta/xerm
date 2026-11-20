"""The agents using the browser, as avatars in its toolbar. Click one to see what it is doing and what it is looking at, whether
or not the browser page is on screen."""
import time

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

from .board import label


def fit(text, css="", chars=40):
    l = label(text, css, ellipsize=True)
    l.set_max_width_chars(chars)
    l.set_width_chars(min(chars, 6))
    l.set_single_line_mode(True)
    return l


class Panel:
    """What one agent is doing: its current step, a live picture of its tab, what it last read, its steps and its tabs."""

    def __init__(self, view, bridge, key):
        self.view, self.bridge, self.key = view, bridge, key
        self.pop = Gtk.Popover()
        self.pop.get_style_context().add_class("br-pop")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for m in ("start", "end", "top", "bottom"):
            getattr(box, "set_margin_" + m)(10)
        box.set_size_request(380, -1)
        self.title = fit("", "", 44)
        self.state = fit("", "dim", 48)
        self.live = Gtk.Image()
        self.live_note = label("", "faint")
        refresh = Gtk.Button(label="Refresh picture")
        refresh.connect("clicked", lambda _b: self.refresh_live())
        self.reading = label("", "dim")
        self.reading.set_line_wrap(True)
        self.reading.set_max_width_chars(48)
        self.reading.set_xalign(0)
        self.reading.set_selectable(True)
        self.steps = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        self.tabs = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        self.pause = Gtk.Button()
        self.pause.connect("clicked", lambda _b: self.bridge.set_paused(not self.bridge.is_paused(self.key), self.key))
        box.pack_start(self.title, False, False, 0)
        box.pack_start(self.state, False, False, 0)
        box.pack_start(self.live, False, False, 4)
        row = Gtk.Box(spacing=6)
        row.pack_start(self.live_note, True, True, 0)
        row.pack_end(refresh, False, False, 0)
        box.pack_start(row, False, False, 0)
        box.pack_start(label("What it last read", "faint"), False, False, 2)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_min_content_height(70)
        sw.set_max_content_height(110)
        sw.add(self.reading)
        box.pack_start(sw, False, False, 0)
        box.pack_start(label("Steps", "faint"), False, False, 2)
        box.pack_start(self.steps, False, False, 0)
        box.pack_start(label("Its tabs", "faint"), False, False, 2)
        box.pack_start(self.tabs, False, False, 0)
        box.pack_start(self.pause, False, False, 4)
        box.show_all()
        self.pop.add(box)
        self.pop.connect("show", lambda _p: (self.update(), self.refresh_live()))

    def info(self):
        return next((a for a in self.bridge.agents() if a["key"] == self.key), None)

    def update(self):
        a = self.info()
        if a is None:
            return
        last = a["last"]
        self.title.set_text(self.bridge.display(a))
        running = last["state"] == "running"
        self.state.set_text(("Working: " if running else "Last step: ") + last["summary"] + ("" if running else "  (%s)" % ("failed: " + last["result"] if last["state"] == "error" else "%d ms" % last["ms"])))
        self.reading.set_text(a["text"] or "Nothing read yet.")
        for c in self.steps.get_children():
            c.destroy()
        for e in a["steps"][-8:]:
            r = Gtk.Box(spacing=6)
            r.pack_start(label(time.strftime("%H:%M:%S", time.localtime(e["t"])), "faint"), False, False, 0)
            r.pack_start(label({"running": "…", "ok": "✓", "error": "✕"}[e["state"]], "agent-" + e["state"]), False, False, 0)
            r.pack_start(fit(e["summary"], "", 44), True, True, 0)
            self.steps.pack_start(r, False, False, 0)
        for c in self.tabs.get_children():
            c.destroy()
        for t in a["tabs"]:
            b = Gtk.Button()
            b.set_relief(Gtk.ReliefStyle.NONE)
            b.add(fit(t.title or t.url or "New tab", "", 46))
            b.get_child().set_halign(Gtk.Align.START)
            b.connect("clicked", lambda _b, tab=t: (self.pop.popdown(), self.view.show_tab(tab)))
            self.tabs.pack_start(b, False, False, 0)
        if not a["tabs"]:
            self.tabs.pack_start(label("No open tab.", "faint"), False, False, 0)
        self.pause.set_label("Resume this agent" if self.bridge.is_paused(self.key) else "Pause this agent")
        self.steps.show_all()
        self.tabs.show_all()

    def refresh_live(self):
        a = self.info()
        tab = a["tabs"][-1] if a and a["tabs"] else None
        if tab is None:
            self.live.clear()
            self.live_note.set_text("No tab to show.")
            return

        def got(pb):
            if pb is None:
                self.live.clear()
                self.live_note.set_text("The tab is unloaded, so there is no picture. It loads when the agent uses it.")
            else:
                self.live.set_from_pixbuf(pb)
                self.live_note.set_text("%s · %s" % (time.strftime("%H:%M:%S"), (tab.url or "")[:50]))
        self.view.tab_snapshot(tab, got)


class Strip(Gtk.Box):
    """One avatar per agent that has used the browser recently."""

    def __init__(self, view, bridge):
        super().__init__(spacing=3)
        self.view, self.bridge = view, bridge
        self.items = {}  # key -> (button, panel)
        bridge.listeners.append(lambda: GLib.idle_add(self.refresh))

    def refresh(self):
        from .browser import avatar_icon
        agents = self.bridge.agents()
        live = {a["key"] for a in agents}
        for key in list(self.items):
            if key not in live:
                btn, panel = self.items.pop(key)
                btn.destroy()
        for a in agents:
            key = a["key"]
            running = a["last"]["state"] == "running"
            if key not in self.items:
                btn = Gtk.MenuButton()
                btn.set_relief(Gtk.ReliefStyle.NONE)
                btn.get_style_context().add_class("compact")
                panel = Panel(self.view, self.bridge, key)
                btn.set_popover(panel.pop)
                self.pack_start(btn, False, False, 0)
                self.items[key] = (btn, panel)
            btn, panel = self.items[key]
            name = self.bridge.display(a)
            btn.set_image(Gtk.Image.new_from_pixbuf(avatar_icon("", a["agent"], 22)))
            ctx = btn.get_style_context()
            for cls, on in (("agent-live", running), ("agent-paused", self.bridge.is_paused(key))):
                (ctx.add_class if on else ctx.remove_class)(cls)
            btn.set_tooltip_text("%s: %s" % (name, a["last"]["summary"]))
            btn.show_all()
            if panel.pop.get_visible():
                panel.update()
                if not running:
                    panel.refresh_live()
        self.set_visible(bool(agents))
        return False

    def open_agent(self, key=None):
        """Open the panel of an agent (the most recent one by default)."""
        if not self.items:
            return
        key = key if key in self.items else list(self.items)[-1]
        self.items[key][0].clicked()
