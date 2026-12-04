import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango
import subprocess
import threading
import time

from . import accounts_logic
from . import agent_logic as al
from . import model
from .files import FileBrowser, Preview
from .shell_dock import ShellDock


def _label(text, css=None):
    l = Gtk.Label(label=text, xalign=0.0)
    l.set_line_wrap(True)
    l.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    l.set_max_width_chars(36)  # a long line wraps; it never makes the side panel wider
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
        self.panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.panel.get_style_context().add_class("panel")
        self.panel.set_size_request(240, -1)
        # The side panel and the terminal share a divider only the user moves: the panel keeps its width when
        # the window or its contents change, and the window never resizes it by itself.
        self.side = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.side.set_wide_handle(True)
        self.side.pack1(self.panel, False, False)
        self.pack_start(self.side, True, True, 0)
        self._side_set = False
        self.panel.connect("size-allocate", self._first_side_size)
        self.head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.panel.pack_start(self.head, False, False, 0)
        self.tabs = Gtk.Notebook()
        self.tabs.set_show_border(False)
        self.files = FileBrowser(self._open_in_documents, self._open_file)
        self.tabs.append_page(self.files, Gtk.Label(label="Files"))
        dsw = Gtk.ScrolledWindow()
        dsw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.det = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.det.set_margin_top(8)
        dsw.add(self.det)
        self.tabs.append_page(dsw, Gtk.Label(label="Details"))
        # the notebook above, a plain terminal below: one divider only the user moves
        self.vsplit = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        self.vsplit.set_wide_handle(True)
        self.vsplit.pack1(self.tabs, True, False)
        self.dock = ShellDock()
        self.dock.set_no_show_all(True)
        self.dock.set_size_request(-1, 150)
        self.vsplit.pack2(self.dock, False, False)
        self.panel.pack_start(self.vsplit, True, True, 0)
        self.term_btn = Gtk.ToggleButton(label="Terminal")
        self.term_btn.set_image(Gtk.Image.new_from_icon_name("utilities-terminal-symbolic", Gtk.IconSize.MENU))
        self.term_btn.set_always_show_image(True)
        self.term_btn.set_tooltip_text("A plain terminal in this agent's folder, for commits and scripts (virtual environment switched on)")
        self.term_btn.connect("toggled", self._toggle_dock)
        self.panel.pack_end(self.term_btn, False, False, 0)
        self.right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.right.set_margin_start(12); self.right.set_margin_end(12); self.right.set_margin_top(8); self.right.set_margin_bottom(8)
        self.side.pack2(self.right, True, False)
        self.back_cb = self.switch_cb = self.close_cb = None  # set by the window
        self._reply = {}
        self.right.pack_start(self._build_bar(), False, False, 0)
        self.strip = Gtk.Box(spacing=16)
        self.strip.get_style_context().add_class("strip")
        self.right.pack_start(self.strip, False, False, 0)
        self.pick = Gtk.Box(spacing=8)  # shown only while the session is new: choose a different agent instead
        self.right.pack_start(self.pick, False, False, 0)
        self.stage = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        # the file preview sits beside the terminal, so you can read a file while the agent keeps working
        self.preview = Preview(self._close_preview, self._edit_file)
        self.preview.set_no_show_all(True)
        self.split = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.split.set_wide_handle(True)
        self.split.pack1(self.stage, True, False)    # the terminal takes whatever the window gains or loses
        self.split.pack2(self.preview, False, False)  # the preview keeps the width you gave it
        self.right.pack_start(self.split, True, True, 0)

        self.approve = Gtk.Button()
        self.approve.set_no_show_all(True)
        self.approve.connect("clicked", self._approve)
        self.right.pack_start(self.approve, False, False, 0)
        self._readonly = False
        self.feed_box = None
        self.status = _label("", "faint")
        self.right.pack_start(self.status, False, False, 0)
        self._term = None
        self._inspection = None
        GLib.timeout_add(1500, self._tick)

    # --- the session toolbar: the things you do to an agent while you work with it --------------------------------
    def _bar_button(self, text, icon, tip, fn):
        b = Gtk.Button(label=text)
        b.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU))
        b.set_always_show_image(True)
        b.set_tooltip_text(tip)
        b.connect("clicked", fn)
        return b

    def _build_bar(self):
        bar = Gtk.Box(spacing=6)
        bar.set_margin_bottom(2)
        back = self._bar_button("Board", "go-previous-symbolic", "Back to the board (Ctrl+Alt+Left)", lambda _b: self.back_cb and self.back_cb())
        bar.pack_start(back, False, False, 0)
        self.bar_title = _label("", "proj")
        self.bar_title.set_ellipsize(Pango.EllipsizeMode.END)
        self.bar_title.set_margin_start(6)
        bar.pack_start(self.bar_title, True, True, 0)
        self.agents_btn = self._bar_button("Agents", "view-list-symbolic", "Jump to another running agent (Ctrl+Alt+Up and Down)", self._agents_menu)
        self.prompts_btn = self._bar_button("Prompts", "mail-send-symbolic", "Send a ready-made instruction to this agent", self._prompts_menu)
        self.stop_btn = self._bar_button("Interrupt", "media-playback-stop-symbolic", "Stop what the agent is doing right now. The conversation stays.", self._interrupt)
        more = Gtk.Button.new_from_icon_name("view-more-symbolic", Gtk.IconSize.MENU)
        more.get_style_context().add_class("ghost")
        more.set_tooltip_text("More actions for this agent")
        more.connect("clicked", self._more_menu)
        for w in (more, self.stop_btn, self.prompts_btn, self.agents_btn):
            bar.pack_end(w, False, False, 0)
        self.stop_btn.set_no_show_all(True)
        self.bar_more = more
        return bar

    def _live(self):
        return bool(self.sid) and not self._readonly and self._term is not None

    def _agents_menu(self, btn):
        from . import ctxmenu
        rows = al.agent_choices(self._reply, self.sid)
        items = [(label, lambda s=sid: self.switch_cb and self.switch_cb(s)) for sid, label in rows]
        if not items:
            items = [("No other agent is running", lambda: None, False)]
        ctxmenu.popup_at(btn, items)

    def _prompts_menu(self, btn):
        from . import ctxmenu
        ok = self._live()
        items = [(label, lambda x=text: self.send_prompt(x), ok) for label, text in al.QUICK_PROMPTS]
        items += [None, ("Write Your Own\u2026", self._write_prompt, ok)]
        ctxmenu.popup_at(btn, items)

    def _write_prompt(self):
        d = Gtk.Dialog(title="Send to Agent", transient_for=self.get_toplevel(), modal=True)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        send = d.add_button("Send", Gtk.ResponseType.OK)
        send.get_style_context().add_class("suggested")
        d.set_default_response(Gtk.ResponseType.OK)
        box = d.get_content_area()
        box.set_spacing(8)
        box.set_margin_start(12); box.set_margin_end(12); box.set_margin_top(12); box.set_margin_bottom(8)
        box.pack_start(_label("What should the agent do?", "dim"), False, False, 0)
        tv = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD)
        tv.get_style_context().add_class("note-box")
        sw = Gtk.ScrolledWindow(min_content_height=110, min_content_width=420, shadow_type=Gtk.ShadowType.IN)
        sw.add(tv)
        box.pack_start(sw, True, True, 0)
        d.show_all()
        if d.run() == Gtk.ResponseType.OK:
            b = tv.get_buffer()
            text = b.get_text(b.get_start_iter(), b.get_end_iter(), False).strip()
            if text:
                self.send_prompt(text)
        d.destroy()

    def send_prompt(self, text):
        """Type an instruction into this agent's terminal, as if you had written it and pressed Enter."""
        sid = self.sid

        def work():
            try:
                self.client.call("send", {"sid": sid, "text": text})
                msg = "Sent: %s" % (text if len(text) <= 60 else text[:59] + "\u2026")
            except RuntimeError as e:
                msg = str(e)
            GLib.idle_add(self._set_status, msg)
        threading.Thread(target=work, daemon=True).start()

    def _interrupt(self, _b=None):
        sid = self.sid

        def work():
            try:
                self.client.call("interrupt", {"sid": sid})
                msg = "Interrupted. The conversation is still there."
            except RuntimeError as e:
                msg = str(e)
            GLib.idle_add(self._set_status, msg)
        threading.Thread(target=work, daemon=True).start()

    def _more_menu(self, btn):
        from . import ctxmenu
        v = self.view or {}
        cwd = v.get("cwd") or ""
        items = []
        if cwd:
            items += [("Open Folder", lambda: subprocess.Popen(["xdg-open", cwd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)),
                      ("Copy Folder Path", lambda: ctxmenu.copy_text(cwd))]
        if self.sid:
            items.append(("Copy Session ID", lambda: ctxmenu.copy_text(self.sid)))
        items += [None, ("Hide Side Panel" if self.panel.get_visible() else "Show Side Panel", self._toggle_panel)]
        from . import close_logic as cl
        if v and cl.can_close(v) and self.close_cb:
            items += [None, (cl.close_label(v, False) + "\u2026", lambda: self.close_cb(v))]
        ctxmenu.popup_at(btn, items)

    def _toggle_panel(self):
        self.panel.set_visible(not self.panel.get_visible())

    # --- data in -------------------------------------------------------------------------------
    def show_agent(self, sid, reply):
        self.sid = sid
        self.update(reply)
        self._load_terminal()

    def attach_session(self, tmux_name):
        """Show a terminal attached to a tmux session we just started (no transcript exists yet)."""
        self.sid = None
        for c in self.strip.get_children():
            self.strip.remove(c)
        self._set_head("New session", "Started by xerm. It joins the board after your first message.", "dim")
        self.files.set_root(None)
        self._attach({"mode": "attach", "argv": ["tmux", "attach-session", "-t", "=" + tmux_name]})
        self.status.set_text("")

    def _render_strip(self, reply, v):
        """The live line above the terminal: status, current action, context, cost and limit."""
        usage = (reply.get("account_usage") or {}).get(v.get("account") or "Default") or reply.get("usage")
        parts = al.live_strip(v, usage)
        if parts == getattr(self, "_strip_sig", None):
            return  # nothing visible changed: do not rebuild the labels
        self._strip_sig = parts
        for c in self.strip.get_children():
            self.strip.remove(c)
        css = {"status": "proj", "now": "mono", "ctx": "dim", "cost": "dim", "usage": "dim", "age": "faint"}
        for kind, text in parts:
            l = _label(text, css.get(kind, "dim"))
            l.set_ellipsize(Pango.EllipsizeMode.END)
            if kind == "ctx" and v.get("context_pct"):  # a determinate bar: how full the conversation is (progress-indicators.md)
                pct = max(0.0, min(100.0, float(v["context_pct"])))
                box = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
                pb = Gtk.ProgressBar(fraction=pct / 100.0, valign=Gtk.Align.CENTER)
                pb.set_size_request(70, -1)
                pb.set_tooltip_text("The conversation fills %d%% of the model's context window. Near 100%% it forgets the start." % round(pct))
                box.pack_start(pb, False, False, 0)
                box.pack_start(l, False, False, 0)
                self.strip.pack_start(box, False, False, 0)
                continue
            self.strip.pack_start(l, kind == "now", kind == "now", 0)
        self.strip.show_all()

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
        self.move_btn = Gtk.Button(label="Move into xerm")
        self.move_btn.get_style_context().add_class("suggested")
        self.move_btn.set_tooltip_text("Make this session editable from xerm: the Claude running outside is closed and the same conversation resumes in a xerm terminal")
        self.move_btn.connect("clicked", self._move_in)
        self.move_btn.set_no_show_all(True)
        top.pack_end(self.move_btn, False, False, 0)
        self.free_btn = Gtk.Button(label="Continue free (OpenCode)")
        self.free_btn.set_tooltip_text("Hand this session's task to OpenCode with a free model (deepseek v4.1 flash), "
                                       "for when your Claude usage limit is used up. Nothing is lost: it gets the task and the recent conversation.")
        self.free_btn.connect("clicked", lambda _b: self._switch("agent.switch", "Continuing with OpenCode…"))
        self.free_btn.set_no_show_all(True)
        top.pack_end(self.free_btn, False, False, 0)
        self.back_btn = Gtk.Button(label="Back to Claude + review")
        self.back_btn.get_style_context().add_class("suggested")
        self.back_btn.set_tooltip_text("Resume the original Claude conversation and have it review and fix what the free model changed")
        self.back_btn.connect("clicked", lambda _b: self._switch("agent.return", "Claude is reviewing…"))
        self.back_btn.set_no_show_all(True)
        top.pack_end(self.back_btn, False, False, 0)
        self.under = Gtk.ComboBoxText()
        self.under.set_tooltip_text("Continue this session under which account? It stays on that account until you are done.")
        self.under.set_no_show_all(True)
        top.pack_end(self.under, False, False, 0)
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
            self.free_btn.set_visible(al.can_hand_over(self.view))
            self._fill_accounts(False)
            sid = self.view.get("sid")

            def look():
                try:
                    handed = sid in (self.client.call("agent.switches", None) or [])
                except RuntimeError:
                    handed = False
                GLib.idle_add(lambda: ((self.back_btn.show() if handed else self.back_btn.hide()), False)[1])
            threading.Thread(target=look, daemon=True).start()
        else:
            self.resume_btn.hide()
        self.move_btn.set_visible(al.can_move_in(self.view))
        return False

    def _move_in(self, _b):
        v = self.view
        if not v or not al.can_move_in(v):
            return
        dlg = Gtk.MessageDialog(transient_for=self.get_toplevel(), modal=True, message_type=Gtk.MessageType.QUESTION,
                                text="Move %s into xerm?" % (v.get("project") or "this session"))
        dlg.format_secondary_text("The Claude running outside xerm is closed (anything it is doing right now stops) and the same conversation resumes in a "
                                  "xerm terminal where you can type to it. If it is waiting on a prompt, answer that first.")
        dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dlg.add_button("Move into xerm", Gtk.ResponseType.ACCEPT)
        ok = dlg.run() == Gtk.ResponseType.ACCEPT
        dlg.destroy()
        if not ok:
            return
        self.move_btn.set_sensitive(False)
        self.status.set_text("Moving into xerm…")
        args = {"project": v["cwd"], "resume": v["sid"]}
        if v.get("account"):
            args["account"] = v["account"]

        def work():
            try:
                self.client.call("session.close", {"sid": v["sid"], "force": True}, timeout=30)
                time.sleep(1.5)
                res, err = self.client.call("agent.start", args, timeout=45), ""
            except RuntimeError as e:
                res, err = None, str(e)
            GLib.idle_add(self._moved, res, err)
        threading.Thread(target=work, daemon=True).start()

    def _moved(self, res, err):
        self.move_btn.set_sensitive(True)
        if err:
            self.status.set_text("Could not move it: %s" % err)
        else:
            self.attach_session(res["tmux"])
        return False

    def _switch(self, op, msg):
        sid = (self.view or {}).get("sid")
        if not sid:
            return
        self.status.set_text(msg)
        self.free_btn.set_sensitive(False)
        self.back_btn.set_sensitive(False)

        def work():
            try:
                res, err = self.client.call(op, {"sid": sid}, timeout=60), ""
            except RuntimeError as e:
                res, err = None, str(e)
            GLib.idle_add(self._switched, res, err)
        threading.Thread(target=work, daemon=True).start()

    def _switched(self, res, err):
        self.free_btn.set_sensitive(True)
        self.back_btn.set_sensitive(True)
        self.status.set_text(err or "Started. It appears on the Board in a few seconds.")
        if err:  # the reason must be readable, not a one-line status
            m = Gtk.MessageDialog(transient_for=self.get_toplevel(), message_type=Gtk.MessageType.INFO, buttons=Gtk.ButtonsType.CLOSE,
                                  text="Could not hand this over")
            m.format_secondary_text(err)
            m.run()
            m.destroy()
        return False

    def _fill_accounts(self, force=True):
        import time
        key = (self.view or {}).get("sid")
        if not force and getattr(self, "_filled", None) == (key, int(time.time() // 30)):
            return  # once per session (and at most every 30 s): never reset what the user picked
        self._filled = (key, int(time.time() // 30))

        def work():
            try:
                accts = self.client.call("accounts.list", None) or []
            except RuntimeError:
                accts = []
            GLib.idle_add(self._set_accounts, accts)
        threading.Thread(target=work, daemon=True).start()

    def _set_accounts(self, accts):
        if len(accts) < 2 or not self.view:
            self.under.hide()
            return False
        keep = self.under.get_active_id()
        choices = accounts_logic.choices(accts, self.view.get("account"))
        if keep and [c[0] for c in choices] == getattr(self, "_choice_ids", None):
            self.under.show()
            return False  # same list: keep the user's selection exactly as it is
        self._choice_ids = [c[0] for c in choices]
        self.under.remove_all()
        for aid, lab in choices:
            self.under.append(aid, lab)
        self.under.set_active_id(keep if keep in self._choice_ids else choices[0][0])  # own account first: sticky by default
        self.under.show()
        return False

    def _resume(self, _b):
        v = self.view
        if not v or not al.can_resume(v):
            return
        self.resume_btn.set_sensitive(False)
        args = {"project": v["cwd"], "resume": v["sid"]}
        if self.under.get_visible() and self.under.get_active_id():  # read widgets here, on the main thread
            args["account"] = self.under.get_active_id()

        def work():
            try:
                res, err = self.client.call("agent.start", args, timeout=45), ""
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
        self._reply = reply
        self.bar_title.set_text(v.get("project") or "")
        self.stop_btn.set_visible(v.get("status") == "working" and not self._readonly)
        self._render_strip(reply, v)
        self._render_pick(v)
        self._set_head(v.get("project") or "?", model.status_text(v), "st-" + v["status"])
        self.files.set_root(v.get("cwd") or None, v.get("files") or [])
        if v.get("cwd") and v.get("cwd") != self.dock.cwd:
            self.dock.set_cwd(v["cwd"])  # follows the agent you are looking at
        d = al.details(v)
        sig = repr(d)
        if sig != getattr(self, "_det_sig", None):
            self._det_sig = sig
            self._render_details(d)
        if self._readonly:
            self._render_feed()

    def _first_side_size(self, _w, _alloc):
        if not self._side_set:  # the default width, once; from then on only a drag changes it
            self._side_set = True
            GLib.idle_add(lambda: (self.side.set_position(300), False)[1])

    def _render_pick(self, v):
        sig = (v.get("sid"), al.is_empty_session(v), v.get("agent"))
        if sig == getattr(self, "_pick_sig", None):
            return
        self._pick_sig = sig
        for c in self.pick.get_children():
            self.pick.remove(c)
        if not al.is_empty_session(v):
            self.pick.hide()
            return
        self.pick.pack_start(_label("New session. Use another agent instead:", "faint"), False, False, 0)
        for agent, text in al.other_agents(v):
            b = Gtk.Button(label=text)
            b.connect("clicked", lambda _b, a=agent, sid=v["sid"]: self._restart(sid, a))
            self.pick.pack_start(b, False, False, 0)
        self.pick.show_all()

    def _restart(self, sid, agent):
        self.status.set_text("Switching agent…")

        def work():
            try:
                res, err = self.client.call("agent.restart", {"sid": sid, "agent": agent}, timeout=60), ""
            except RuntimeError as e:
                res, err = None, str(e)
            GLib.idle_add(lambda: (self.status.set_text(err or "Started. It appears on the Board in a few seconds."), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def _toggle_dock(self, btn):
        on = btn.get_active()
        if on:
            self.dock.set_no_show_all(False)
            self.dock.show_all()
            self.vsplit.set_position(max(120, self.vsplit.get_allocated_height() - 260))  # first open; after that it is yours
            self.dock.set_cwd((self.view or {}).get("cwd") or self.dock.cwd)
            GLib.idle_add(self.dock.focus_shell)
        else:
            self.dock.hide()

    def _set_head(self, title, line, css):
        for c in self.head.get_children():
            self.head.remove(c)
        t = _label(title, "proj")
        t.set_ellipsize(Pango.EllipsizeMode.END)
        self.head.pack_start(t, False, False, 0)
        l = _label(line, css)
        l.set_line_wrap(False)  # one line: the full text is in the tooltip
        l.set_ellipsize(Pango.EllipsizeMode.END)
        l.set_tooltip_text(line)
        self.head.pack_start(l, False, False, 0)
        self.head.show_all()

    def _render_details(self, d):
        for c in self.det.get_children():
            self.det.remove(c)
        for key, val in d["glance"]:
            row = Gtk.Box(spacing=8)
            row.pack_start(_label(key, "faint"), True, True, 0)
            row.pack_end(_label(val, "dim"), False, False, 0)
            self.det.pack_start(row, False, False, 0)
            if key == "Context":
                bar = Gtk.ProgressBar(fraction=min(1.0, d["context_pct"] / 100.0))
                self.det.pack_start(bar, False, False, 2)
        for s in d["sections"]:
            head = "%s  \u00b7  %d" % (s["title"], s["total"]) if s["total"] else s["title"]
            self.det.pack_start(_label(head.upper(), "panel-h"), False, False, 0)
            if not s["total"]:
                self.det.pack_start(_label("none", "faint"), False, False, 0)
            for line in s["top"]:
                self.det.pack_start(_label(line, "dim"), False, False, 0)
            if s["rest"]:
                exp = Gtk.Expander(label="%d more" % len(s["rest"]))
                inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                for line in s["rest"]:
                    inner.pack_start(_label(line, "dim"), False, False, 0)
                exp.add(inner)
                self.det.pack_start(exp, False, False, 0)
        self.det.show_all()

    def _open_in_documents(self, path):
        """Double-clicking a file opens it on the Documents page, where it can be read and edited."""
        from . import openurl
        openurl.open_file(path)

    def _open_file(self, path):
        first = not self.preview.get_visible()
        self.preview.set_no_show_all(False)  # show_all skips a no_show_all widget, itself included
        self.preview.show_all()
        self.preview.show(path)
        if first:
            self.split.set_position(max(360, int(self.split.get_allocated_width() * 0.5)))  # first open only; after that it is yours

    def _close_preview(self):
        self.preview.clear()
        self.preview.hide()

    def _edit_file(self, path):
        try:
            subprocess.Popen(["subl", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self.status.set_text("subl is not installed")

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
        self._readonly = not managed
        if not managed:
            self.stage.pack_start(self._feed_widget(), True, True, 0)
            self.status.set_text("")
        else:
            gi.require_version("Vte", "2.91")  # loaded on first use: keeps the idle window small
            from gi.repository import Vte
            term = Vte.Terminal()
            term.set_font(Pango.FontDescription("Ubuntu Sans Mono 11"))
            term.set_scrollback_lines(2000)
            from . import browser_store
            from .style import term_colors
            fg, bg, cur = (_rgba(c) for c in term_colors(browser_store.settings()["theme"]))
            term.set_color_foreground(fg)
            term.set_color_background(bg)
            term.set_color_cursor(cur)
            term.set_mouse_autohide(True)
            from . import openurl
            openurl.link_terminal(term)
            term.connect("key-press-event", self._term_key)
            term.connect("child-exited", lambda _t, _s: self.status.set_text("This session has ended. Go back to the Board."))
            threading.Thread(target=self._prepare_tmux, args=(plan["argv"],), daemon=True).start()  # never block the UI
            term.spawn_async(Vte.PtyFlags.DEFAULT, None, plan["argv"], None, GLib.SpawnFlags.SEARCH_PATH, None, None, -1, None, None)
            self.stage.pack_start(term, True, True, 0)
            self.feed_box = None
            self._term = term
            GLib.idle_add(term.grab_focus)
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

    def _prepare_tmux(self, argv):
        for cmd in al.tmux_prepare_cmds(argv):
            try:
                subprocess.run(cmd, capture_output=True, timeout=2)
            except (OSError, subprocess.SubprocessError):
                pass

    def _term_key(self, term, ev):
        """Ctrl+C copies a selection (and still interrupts when nothing is selected); Ctrl+V and Ctrl+Shift+V paste;
        every other key goes to the terminal untouched."""
        from . import termkeys
        return termkeys.handle(term, ev)


def _rgba(hexs):
    c = Gdk.RGBA()
    c.parse(hexs)
    return c
