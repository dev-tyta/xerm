import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from . import toolbox_logic as tl
from .board import label


class ToolboxView(Gtk.ScrolledWindow):
    """What your agent toolchain costs: MCP servers (memory), hooks (time and failures), skills (use).
    Read-only: it never changes Claude's settings."""

    def __init__(self, client):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.client, self._sig = client, None
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for m in ("start", "end"):
            getattr(page, "set_margin_" + m)(32)
        page.set_margin_top(20)
        page.set_margin_bottom(24)
        page.pack_start(label("Toolbox", "title"), False, False, 0)
        self.head = label("Reading your setup…", "subtitle")
        page.pack_start(self.head, False, False, 0)
        self.sections = {}
        for key, title in (("plugins", "Plugins"), ("mcp", "MCP servers"), ("hooks", "Hooks, costliest first"), ("skills", "Skills")):
            page.pack_start(label(title, "section"), False, False, 8)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            box.get_style_context().add_class("card")
            page.pack_start(box, False, False, 0)
            self.sections[key] = box
        self.add(page)
        self.refresh()
        GLib.timeout_add_seconds(30, lambda: (self.refresh() if self.get_mapped() else None) or True)

    def refresh(self):
        def work():
            try:
                res = self.client.call("toolbox.get", None, timeout=10)
            except RuntimeError as e:
                res = {"error": str(e)}
            GLib.idle_add(self._render, res)
        threading.Thread(target=work, daemon=True).start()

    def _fill(self, key, rows, empty):
        box = self.sections[key]
        for c in box.get_children():
            box.remove(c)
        for left, right, css in rows or [(empty, "", "faint")]:
            r = Gtk.Box(spacing=12)
            r.set_margin_top(7)
            r.set_margin_bottom(7)
            r.set_margin_start(14)
            r.set_margin_end(14)
            r.pack_start(label(left, "", ellipsize=True), True, True, 0)
            r.pack_end(label(right, css, ellipsize=True, xalign=1.0), False, False, 0)
            box.pack_start(r, False, False, 0)
        box.show_all()

    def _render(self, res):
        if res.get("error"):
            self.head.set_text(res["error"])
            return False
        sig = repr(res)
        if sig == self._sig:
            return False
        self._sig = sig
        if res.get("building") and "mcp" not in res:  # first scan still running: look again in a moment
            GLib.timeout_add_seconds(2, lambda: (self.refresh(), False)[1])
        self.head.set_text("Reading your setup…" if res.get("building") and "mcp" not in res else tl.summary(res))
        self._fill("plugins", [(tl.plugin_name(p), tl.plugin_line(p), tl.plugin_level(p)) for p in res.get("plugins") or []], "No plugins installed")
        self._fill("mcp", [(m["name"], tl.mcp_line(m), tl.mcp_level(m)) for m in res.get("mcp") or []], "No MCP servers configured")
        self._fill("hooks", [(tl.hook_name(h), tl.hook_detail(h), "warn" if h.get("flag") else "faint") for h in res.get("hooks") or []],
                   "No hooks configured")
        self._fill("skills", [(s["name"], tl.skill_detail(s), "" if s.get("uses") else "faint") for s in res.get("skills") or []],
                   "No skills installed")
        return False
