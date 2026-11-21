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
        from .pagehead import page_header
        _hb, _t, self.head = page_header("Toolbox", "Reading your setup…")
        page.pack_start(_hb, False, False, 0)
        self.sections = {}
        for key, title in (("hooks", "Hooks, costliest first"), ("mcp", "MCP servers, heaviest first"), ("skills", "Skills, unused ones noted"), ("plugins", "Plugins")):  # what costs you something comes first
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

    @staticmethod
    def _row(left, right, css):
        r = Gtk.Box(spacing=12)
        r.set_margin_top(7)
        r.set_margin_bottom(7)
        r.set_margin_start(14)
        r.set_margin_end(14)
        a = label(left, "", ellipsize=True)
        a.set_tooltip_text(left)
        r.pack_start(a, True, True, 0)
        b = label(right, css, ellipsize=True, xalign=1.0)
        b.set_tooltip_text(right)  # the full text, when the row is too narrow to show it
        r.pack_end(b, False, False, 0)
        return r

    def _fill(self, key, rows, empty, folded=(), folded_title=""):
        """rows are always visible; folded rows (the long tail nobody needs every day) sit in an expander."""
        box = self.sections[key]
        for c in box.get_children():
            box.remove(c)
        for left, right, css in rows or ([] if folded else [(empty, "", "faint")]):
            box.pack_start(self._row(left, right, css), False, False, 0)
        if folded:
            exp = Gtk.Expander(label="%d %s" % (len(folded), folded_title))
            exp.set_margin_start(14)
            exp.set_margin_top(6)
            exp.set_margin_bottom(6)
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            for left, right, css in folded:
                inner.pack_start(self._row(left, right, css), False, False, 0)
            exp.add(inner)
            box.pack_start(exp, False, False, 0)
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
        self._fill("mcp", [(m["name"], tl.mcp_line(m), tl.mcp_level(m)) for m in sorted(res.get("mcp") or [], key=lambda m: (-m.get("rss_mb", 0), not m.get("running"), m.get("name", "")))], "No MCP servers configured")
        hooks = res.get("hooks") or []
        ran = [(tl.hook_name(h), tl.hook_detail(h), "warn" if h.get("flag") else "faint") for h in hooks if h.get("runs")]
        idle = [(tl.hook_name(h), tl.hook_detail(h), "faint") for h in hooks if not h.get("runs")]
        self._fill("hooks", ran, "No hooks configured", idle, "more hooks with no recent runs")
        skills = res.get("skills") or []
        used = [(s["name"], tl.skill_detail(s), "") for s in skills if s.get("uses")]
        never = [(s["name"], tl.skill_detail(s), "faint") for s in skills if not s.get("uses")]
        self._fill("skills", used, "No skills installed", never, "installed skills never used")
        return False
