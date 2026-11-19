import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk, Gdk
import os
import sys

from .agent_view import AgentView
from .board import Board
from .client import Client
from .style import CSS
from .tasks import TasksView


def rss_mb():
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024
    except (OSError, ValueError, IndexError):
        return 0.0


class Window(Gtk.ApplicationWindow):
    def __init__(self, app, socket_path):
        super().__init__(application=app, title="xerm")
        self.set_default_size(1180, 760)
        self.reply = {}
        self.client = Client(socket_path, self._on_reply, self._on_state)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.get_style_context().add_class("app")
        top = Gtk.Box(spacing=16)
        top.get_style_context().add_class("top")
        brand = Gtk.Label(label="xerm"); brand.get_style_context().add_class("brand")
        top.pack_start(brand, False, False, 0)
        self.sysline = Gtk.Label(label="connecting…", xalign=1.0)
        self.sysline.get_style_context().add_class("sys")
        top.pack_end(self.sysline, False, False, 0)
        root.pack_start(top, False, False, 0)
        body = Gtk.Box()
        rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        rail.get_style_context().add_class("rail")
        self.stack = Gtk.Stack()
        self.board = Board(self.open_agent)
        self.agent = AgentView(self.client)
        self.stack.add_named(self.board, "board")
        self.stack.add_named(self.agent, "agent")
        self.stack.add_named(TasksView(self.client), "tasks")
        self.buttons = {}
        group = None
        for i, (key, label) in enumerate((("board", "Board"), ("agent", "Agent"), ("tasks", "Tasks")), 1):
            b = Gtk.RadioButton.new_with_label_from_widget(group, label)
            b.set_mode(False)
            b.get_style_context().add_class("railbtn")
            b.set_tooltip_text("%s (%d)" % (label, i))
            b.connect("toggled", lambda w, k=key: w.get_active() and self.stack.set_visible_child_name(k))
            group = group or b
            self.buttons[key] = b
            rail.pack_start(b, False, False, 0)
        body.pack_start(rail, False, False, 0)
        body.pack_start(self.stack, True, True, 0)
        root.pack_start(body, True, True, 0)
        self.add(root)
        self.connect("key-press-event", self._key)
        self.connect("destroy", lambda *_: self.client.stop())
        self.client.start()
        GLib.timeout_add_seconds(5, self._tick_rss)

    def _key(self, _w, ev):
        if isinstance(self.get_focus(), Gtk.Entry):
            return False
        if ev.keyval == Gdk.KEY_1:
            self.buttons["board"].set_active(True); return True
        if ev.keyval == Gdk.KEY_2:
            self.buttons["agent"].set_active(True); return True
        if ev.keyval == Gdk.KEY_3:
            self.buttons["tasks"].set_active(True); return True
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
        self.board.update(reply)
        self.agent.update(reply)
        self._tick_rss()
        return False

    def _tick_rss(self):
        sys_ = self.reply.get("sys") or {}
        parts = []
        pct = (sys_.get("mem") or {}).get("pct")
        if pct is not None:
            parts.append("RAM %d%%" % pct)
        c = self.reply.get("counts") or {}
        parts.append("%d need you · %d working" % (c.get("waiting", 0), c.get("working", 0)))
        parts.append("xerm ui %.0f MB" % rss_mb())
        if self.reply:
            self.sysline.set_text("  ·  ".join(parts))
        return True


class App(Gtk.Application):
    def __init__(self, socket_path, agent=None):
        super().__init__(application_id="dev.xerm.Window", flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.socket_path, self.first_agent, self.win = socket_path, agent, None
        act = Gio.SimpleAction.new("show-agent", GLib.VariantType("s"))
        act.connect("activate", lambda _a, p: self._show(p.get_string()))
        self.add_action(act)

    def _css(self):
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def do_activate(self):
        if not self.win:
            self._css()
            self.win = Window(self, self.socket_path)
            if self.first_agent:
                GLib.timeout_add(600, lambda: self._show(self.first_agent) and False)
        self.win.show_all()
        self.win.present()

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
    sock = os.environ.get("XERM_SOCKET") or os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "xerm.sock")
    return App(sock, agent).run([])
