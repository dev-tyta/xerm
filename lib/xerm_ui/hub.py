import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from . import hub_logic as hl
from .board import label


class HubView(Gtk.ScrolledWindow):
    """The tool hub: what xerm's tool server offers to every agent, how it is being used, and what looks wrong.
    Problems come first; the rest is for looking things up. Updates only while it is on screen."""

    def __init__(self, client):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.client, self._sig = client, None
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for m in ("start", "end"):
            getattr(page, "set_margin_" + m)(32)
        page.set_margin_top(20)
        page.set_margin_bottom(24)
        page.pack_start(label("Hub", "title"), False, False, 0)
        self.head = label("Reading…", "subtitle")
        page.pack_start(self.head, False, False, 0)
        self.boxes = {}
        for key, title in (("problems", "Needs a look"), ("tools", "Tools every agent can use"), ("recent", "Recent calls"),
                           ("clients", "Agents using them"), ("memory", "Shared memory (latest notes)")):
            page.pack_start(label(title, "section"), False, False, 8)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            box.get_style_context().add_class("card")
            page.pack_start(box, False, False, 0)
            self.boxes[key] = box
        self.add(page)
        self.refresh()
        GLib.timeout_add_seconds(5, lambda: (self.refresh() if self.get_mapped() else None) or True)

    def refresh(self):
        def work():
            try:
                res = self.client.call("mcp.status", None) or {}
                notes = (self.client.call("memory.recall", {"project": "*", "limit": 8}) or {}).get("notes") or []
            except RuntimeError as e:
                res, notes = {"error": str(e)}, []
            GLib.idle_add(self._render, res, notes)
        threading.Thread(target=work, daemon=True).start()

    def _fill(self, key, rows, empty):
        box = self.boxes[key]
        for c in box.get_children():
            box.remove(c)
        for left, right, css in rows or [(empty, "", "faint")]:
            r = Gtk.Box(spacing=12)
            for m in ("top", "bottom"):
                getattr(r, "set_margin_" + m)(7)
            r.set_margin_start(14)
            r.set_margin_end(14)
            l = label(left, "warn" if css == "warn" and key == "problems" else "", ellipsize=True)
            r.pack_start(l, True, True, 0)
            if right:
                r.pack_end(label(right, css, ellipsize=True, xalign=1.0), False, False, 0)
            box.pack_start(r, False, False, 0)
        box.show_all()

    def _render(self, res, notes):
        if res.get("error"):
            self.head.set_text(res["error"])
            return False
        sig = repr((res, notes))
        if sig == self._sig:
            return False
        self._sig = sig
        self.head.set_text(hl.headline(res))
        self._fill("problems", [(p, "", "warn") for p in res.get("problems") or []], "Nothing to fix")
        self._fill("tools", [(n, d, c) for n, d, c in (hl.tool_row(t) for t in res.get("tools") or [])], "No tools")
        self._fill("recent", [hl.call_row(c) for c in res.get("recent") or []], "No calls yet")
        self._fill("clients", [hl.client_row(c) + ("",) for c in res.get("clients") or []], "No agent has connected yet")
        self._fill("memory", [("%s  (%s)" % (n.get("text", "")[:140], n.get("agent", "?")), hl.ago(n.get("ts")), "faint") for n in notes], "No shared notes yet")
        return False
