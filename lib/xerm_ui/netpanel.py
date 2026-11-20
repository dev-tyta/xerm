import threading
import time

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from . import netpanel_logic as nl
from .board import label


class NetButton(Gtk.MenuButton):
    """Live download/upload rates in the window header; click for a speed test (latency, download, upload)."""

    def __init__(self, client):
        super().__init__()
        self.client = client
        self.set_relief(Gtk.ReliefStyle.NONE)
        self.get_style_context().add_class("compact")
        self.live = Gtk.Label(label="↓ –  ↑ –")
        self.live.get_style_context().add_class("sys")
        self.add(self.live)
        self.set_tooltip_text("Network speed. Click to test.")
        pop = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for m in ("start", "end", "top", "bottom"):
            getattr(box, "set_margin_" + m)(12)
        box.set_size_request(260, -1)
        self.now = label("", "")
        box.pack_start(label("Right now", "dim"), False, False, 0)
        box.pack_start(self.now, False, False, 0)
        box.pack_start(label("Speed test", "dim"), False, False, 0)
        self.rows = {}
        for key, name in (("ping", "Latency"), ("down", "Download"), ("up", "Upload")):
            row = Gtk.Box()
            row.pack_start(label(name, "dim"), True, True, 0)
            self.rows[key] = label("–", "", xalign=1.0)
            row.pack_end(self.rows[key], False, False, 0)
            box.pack_start(row, False, False, 0)
        self.status = label("Not run yet", "faint")
        box.pack_start(self.status, False, False, 0)
        self.run = Gtk.Button(label="Run test")
        self.run.connect("clicked", lambda _b: self._start())
        box.pack_start(self.run, False, False, 0)
        box.show_all()
        pop.add(box)
        self.set_popover(pop)
        self._polling = False

    def update(self, reply):
        """Called with each daemon reply: refresh the live numbers."""
        net = ((reply or {}).get("sys") or {}).get("net") or {}
        text = nl.live_text(net)
        self.live.set_text(text)
        self.now.set_text(text)

    def _start(self):
        self.run.set_sensitive(False)
        self.status.set_text(nl.phase_text({"phase": "ping"}))
        threading.Thread(target=self._call, args=("net.test",), daemon=True).start()
        if not self._polling:
            self._polling = True
            GLib.timeout_add(700, self._poll)

    def _call(self, op):
        try:
            res = self.client.call(op, None, timeout=10)
        except RuntimeError as e:
            res = {"phase": "done", "err": str(e)}
        GLib.idle_add(self._show, res)

    def _poll(self):
        threading.Thread(target=self._call, args=("net.status",), daemon=True).start()
        return self._polling

    def _show(self, res):
        res = res or {}
        done = res.get("phase") == "done"
        self.rows["ping"].set_text("%.0f ms" % res["ping_ms"] if res.get("ping_ms") else "–")
        self.rows["down"].set_text(nl.fmt_mbps(res["down_mbps"]) if res.get("down_mbps") else "–")
        self.rows["up"].set_text(nl.fmt_mbps(res["up_mbps"]) if res.get("up_mbps") else "–")
        self.status.set_text(nl.phase_text(res))
        if done or not nl.running(res):
            self.run.set_sensitive(True)
            if done:
                self._polling = False
        return False
