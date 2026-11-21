import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango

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
        # what people read and act on first; the long, rarely-changing tool list goes last
        for key, title in (("problems", "Needs a look"), ("memory", "Shared notes (newest first)"), ("sessions", "Session summaries (written automatically)"), ("recent", "Recent calls"),
                           ("clients", "Agents using the tools"), ("tools", "Tools every agent can use")):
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
                notes = (self.client.call("memory.recall", {"project": "*", "limit": 30}) or {}).get("notes") or []
            except RuntimeError as e:
                res, notes = {"error": str(e)}, []
            GLib.idle_add(self._render, res, notes)
        threading.Thread(target=work, daemon=True).start()

    def _fill(self, key, rows, empty):
        """rows are (title, meta, css, body): the title and body wrap in full and can be selected and copied,
        so nothing on this page is cut off."""
        box = self.boxes[key]
        for c in box.get_children():
            box.remove(c)
        for row in rows or [(empty, "", "faint", "")]:
            title, meta, css, body = (tuple(row) + ("",))[:4]
            r = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            for m in ("top", "bottom"):
                getattr(r, "set_margin_" + m)(8)
            r.set_margin_start(14)
            r.set_margin_end(14)
            head = Gtk.Box(spacing=12)
            head.pack_start(self._text(title, "warn" if css == "warn" and key == "problems" else "", True), True, True, 0)
            if meta:
                head.pack_end(self._text(meta, css if css != "warn" or key != "problems" else "faint", False), False, False, 0)
            r.pack_start(head, False, False, 0)
            if body:
                r.pack_start(self._text(body, "dim", True), False, False, 0)
            box.pack_start(r, False, False, 0)
            box.pack_start(Gtk.Separator(), False, False, 0)
        box.show_all()

    @staticmethod
    def _text(text, css, wrap):
        l = label(text, css)
        l.set_selectable(True)  # select and copy any of it
        if wrap:
            l.set_line_wrap(True)
            l.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            l.set_max_width_chars(110)
            l.set_xalign(0.0)
        return l

    def _render(self, res, notes):
        if res.get("error"):
            self.head.set_text(res["error"])
            return False
        sig = repr((res, notes))
        if sig == self._sig:
            return False
        self._sig = sig
        self.head.set_text(hl.headline(res))
        self._fill("problems", [(p, "", "warn", "") for p in res.get("problems") or []], "Nothing to fix")
        self._fill("tools", [(n, d, c, desc) for (n, d, c), desc in ((hl.tool_row(t), t.get("description", "")) for t in res.get("tools") or [])], "No tools")
        self._fill("recent", [(l, r, c, hl.call_error(x)) for (l, r, c), x in ((hl.call_row(x), x) for x in res.get("recent") or [])], "No calls yet")
        self._fill("clients", [hl.client_row(c) + ("faint", "") for c in res.get("clients") or []], "No agent has connected yet")
        mine = [n for n in notes if n.get("kind") != "session"]
        self._fill("memory", [hl.note_row(n) for n in mine][:10], "No shared notes yet")
        self._fill("sessions", [hl.note_row(n) for n in notes if n.get("kind") == "session"][:8], "None yet")
        return False
