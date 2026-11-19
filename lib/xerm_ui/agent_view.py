import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango
import threading

from . import agent_logic as al
from . import model


def _label(text, css=None):
    l = Gtk.Label(label=text, xalign=0.0)
    l.set_line_wrap(True)
    if css:
        l.get_style_context().add_class(css)
    return l


class AgentView(Gtk.Box):
    """Method panel on the left; terminal (tmux attach) or read-only notice on the right."""

    def __init__(self, client):
        super().__init__()
        self.client = client
        self.sid = None
        self.view = None
        self._poll = 0
        self.panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.panel.get_style_context().add_class("panel")
        self.panel.set_size_request(260, -1)
        self.pack_start(self.panel, False, False, 0)
        self.right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.right.set_margin_start(12); self.right.set_margin_end(12); self.right.set_margin_top(8); self.right.set_margin_bottom(8)
        self.pack_start(self.right, True, True, 0)
        self.stage = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.right.pack_start(self.stage, True, True, 0)

        self.approve = Gtk.Button()
        self.approve.set_no_show_all(True)
        self.approve.connect("clicked", self._approve)
        self.right.pack_start(self.approve, False, False, 0)
        row = self.row = Gtk.Box(spacing=8)
        self._readonly = False
        self.feed_box = None
        self.entry = Gtk.Entry(placeholder_text="Correct or redirect this agent…")
        self.entry.connect("activate", self._send)
        self.send_btn = Gtk.Button(label="Send now")
        self.send_btn.get_style_context().add_class("suggested")
        self.send_btn.connect("clicked", self._send)
        row.pack_start(self.entry, True, True, 0)
        row.pack_start(self.send_btn, False, False, 0)
        self.right.pack_start(row, False, False, 0)
        self.status = _label("", "faint")
        self.right.pack_start(self.status, False, False, 0)
        self._term = None
        self._inspection = None
        GLib.timeout_add(1500, self._tick)

    # --- data in -------------------------------------------------------------------------------
    def show_agent(self, sid, reply):
        self.sid = sid
        self.update(reply)
        self._load_terminal()

    def attach_session(self, tmux_name):
        """Show a terminal attached to a tmux session we just started (no transcript exists yet)."""
        self.sid = None
        for c in self.panel.get_children():
            self.panel.remove(c)
        self.panel.pack_start(_label("New session", "proj"), False, False, 0)
        self.panel.pack_start(_label("Started by xerm. It joins the board after your first message.", "dim"), False, False, 0)
        self.panel.show_all()
        self._attach({"mode": "attach", "argv": ["tmux", "attach-session", "-t", "=" + tmux_name]})
        self.entry.set_sensitive(False)
        self.send_btn.set_sensitive(False)
        self.status.set_text("Type in the terminal. The correction box is for agents already on the board.")

    def _feed_widget(self):
        """What xerm can show for an agent it cannot type into: a live feed from its transcript."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        top = Gtk.Box(spacing=8)
        top.pack_start(_label("Live view \u00b7 this session is running outside xerm, so it is read-only here.", "faint"), True, True, 0)
        self.resume_btn = Gtk.Button(label="Resume in xerm")
        self.resume_btn.get_style_context().add_class("suggested")
        self.resume_btn.set_tooltip_text("Open this finished session in a real Claude terminal inside xerm")
        self.resume_btn.connect("clicked", self._resume)
        self.resume_btn.set_no_show_all(True)
        top.pack_end(self.resume_btn, False, False, 0)
        box.pack_start(top, False, False, 0)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.feed_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.feed_box.get_style_context().add_class("notice")
        sw.add(self.feed_box)
        box.pack_start(sw, True, True, 0)
        if self.view:
            GLib.idle_add(self._render_feed)
        return box

    def _render_feed(self):
        if not self._readonly or not self.feed_box or not self.view:
            return False
        for c in self.feed_box.get_children():
            self.feed_box.remove(c)
        css = {"prompt": "dim", "text": "", "now": "st-working", "task": "mono", "file": "faint", "meta": "faint"}
        for kind, text in al.feed_lines(self.view):
            l = _label(text, css.get(kind, ""))
            if kind in ("task", "file", "now"):
                l.get_style_context().add_class("mono")
            l.set_selectable(True)
            self.feed_box.pack_start(l, False, False, 0)
        self.feed_box.show_all()
        if al.can_resume(self.view):
            self.resume_btn.show()
        else:
            self.resume_btn.hide()
        return False

    def _resume(self, _b):
        v = self.view
        if not v or not al.can_resume(v):
            return
        self.resume_btn.set_sensitive(False)

        def work():
            try:
                res, err = self.client.call("agent.start", {"project": v["cwd"], "resume": v["sid"]}), ""
            except RuntimeError as e:
                res, err = None, str(e)
            GLib.idle_add(self._resumed, res, err)
        threading.Thread(target=work, daemon=True).start()

    def _resumed(self, res, err):
        self.resume_btn.set_sensitive(True)
        if err:
            self.status.set_text(err)
        else:
            self.attach_session(res["tmux"])
        return False

    def update(self, reply):
        v = next((s for s in (reply.get("sessions") or []) if s["sid"] == self.sid), None)
        if v is None:
            return
        self.view = v
        for c in self.panel.get_children():
            self.panel.remove(c)
        self.panel.pack_start(_label(v.get("project") or "?", "proj"), False, False, 0)
        self.panel.pack_start(_label(model.status_text(v), "st-" + v["status"]), False, False, 0)
        m = v.get("method") or {}
        self._section("Approach", [m.get("mode") or "default", m.get("model") or ""])
        self._section("Skills", ["%s ×%d" % kv for kv in sorted((m.get("skills") or {}).items())])
        self._section("MCP", ["%s ×%d" % (s, sum(t.values())) for s, t in sorted((m.get("mcp") or {}).items())])
        self._section("Sub-agents", ["%s ×%d" % kv for kv in sorted((m.get("sub_agents") or {}).items())])
        self._section("Hooks", ["%s ×%d" % kv for kv in sorted((m.get("hooks") or {}).items())])
        if m.get("context_tokens"):
            self._section("Context", ["%dk tokens" % (m["context_tokens"] // 1000)])
        self.panel.show_all()
        if self._readonly:
            self._render_feed()

    def _section(self, title, items):
        items = [i for i in items if i]
        self.panel.pack_start(_label(title.upper(), "panel-h"), False, False, 0)
        if not items:
            self.panel.pack_start(_label("none", "faint"), False, False, 0)
        for i in items:
            self.panel.pack_start(_label(i, "dim"), False, False, 0)

    # --- terminal --------------------------------------------------------------------------------
    def _load_terminal(self):
        for c in self.stage.get_children():
            self.stage.remove(c)
        self._term = None
        self.approve.hide()
        self.status.set_text("Looking for this agent's terminal…")

        def work():
            try:
                panes = self.client.call("panes", None) or {}
            except RuntimeError as e:
                GLib.idle_add(self._set_status, str(e))
                return
            GLib.idle_add(self._attach, al.terminal_plan(panes, self.sid))

        threading.Thread(target=work, daemon=True).start()

    def _attach(self, plan):
        for c in self.stage.get_children():
            self.stage.remove(c)
        managed = plan["mode"] == "attach"
        self.entry.set_sensitive(managed)
        self.send_btn.set_sensitive(managed)
        self._readonly = not managed
        if not managed:
            self.row.hide()
            self.row.set_no_show_all(True)
            self.stage.pack_start(self._feed_widget(), True, True, 0)
            self.status.set_text("")
        else:
            gi.require_version("Vte", "2.91")  # loaded on first use: keeps the idle window small
            from gi.repository import Vte
            term = Vte.Terminal()
            term.set_font(Pango.FontDescription("monospace 10"))
            term.set_scrollback_lines(2000)
            term.spawn_async(Vte.PtyFlags.DEFAULT, None, plan["argv"], None, GLib.SpawnFlags.SEARCH_PATH, None, None, -1, None, None)
            self.stage.pack_start(term, True, True, 0)
            self.feed_box = None
            self.row.set_no_show_all(False)
            self.row.show_all()
            self._term = term
            self.status.set_text("")
        self.stage.show_all()

    def _set_status(self, text):
        self.status.set_text(text)
        return False

    # --- approve / send ------------------------------------------------------------------------
    def _tick(self):
        if self.sid and self._term is not None and self.get_mapped():
            def work():
                try:
                    ins = self.client.call("inspect", {"sid": self.sid})
                except RuntimeError:
                    ins = None
                GLib.idle_add(self._set_inspection, ins)
            threading.Thread(target=work, daemon=True).start()
        return True

    def _set_inspection(self, ins):
        self._inspection = ins
        if al.show_approve(ins):
            self.approve.set_label(al.approve_label(ins))
            ctx = self.approve.get_style_context()
            ctx.remove_class("suggested"); ctx.remove_class("warn")
            ctx.add_class("warn" if al.is_destructive(ins) else "suggested")
            self.approve.show()
        else:
            self.approve.hide()
        return False

    def _approve(self, _b):
        ins = self._inspection
        if not al.show_approve(ins):
            return
        cmd = (ins.get("Prompt") or {}).get("Command", "")
        sid = self.sid

        def work():
            try:
                res = self.client.call("approve", {"sid": sid, "expect": cmd, "mode": "single"})
                msg = "Approved." if res and res.get("Sent") else (res or {}).get("Reason", "Not sent.")
            except RuntimeError as e:
                msg = str(e)
            GLib.idle_add(self._set_status, msg)

        threading.Thread(target=work, daemon=True).start()

    def _send(self, _w):
        text = self.entry.get_text()
        if not al.can_send(text) or not self.sid:
            return
        sid = self.sid
        self.entry.set_text("")

        def work():
            try:
                self.client.call("send", {"sid": sid, "text": text})
                msg = "Sent."
            except RuntimeError as e:
                msg = str(e)
            GLib.idle_add(self._set_status, msg)

        threading.Thread(target=work, daemon=True).start()
