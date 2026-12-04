import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from . import conv_logic as cl
from .board import label, wrap


class ConversationsView(Gtk.Box):
    """Conversation list (with search), the selected thread, and 'What it did'."""

    def __init__(self, client):
        super().__init__()
        self.client = client
        self.sid, self.turns, self.has_more, self._sessions, self._sig = None, [], False, [], None

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        left.set_size_request(330, -1)
        left.get_style_context().add_class("panel")
        self.q = Gtk.SearchEntry(placeholder_text="Search every conversation")
        self.q.connect("activate", self._search)
        self.q.connect("search-changed", lambda e: self._clear_search() if not e.get_text().strip() else None)
        left.pack_start(self.q, False, False, 0)
        self.list = Gtk.ListBox()
        self.list.connect("row-activated", lambda _l, r: self.open(r.sid, r.before))
        from . import ctxmenu
        ctxmenu.bind_listbox(self.list, lambda r: [("Open Conversation", lambda: self.open(r.sid, r.before)), ("Open the Agent", lambda: self.open_agent_cb(r.sid), bool(self.open_agent_cb)), None, ("Copy Session ID", lambda: ctxmenu.copy_text(r.sid))])
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.add(self.list)
        left.pack_start(sw, True, True, 0)
        self.pack_start(left, False, False, 0)

        center = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.open_agent_cb = None  # set by the window: jump to the live agent for this conversation
        bar = Gtk.Box(spacing=6)
        bar.get_style_context().add_class("doc-bar")
        for m in ("start", "end"):
            getattr(bar, "set_margin_" + m)(16)
        bar.set_margin_top(8)
        bar.set_margin_bottom(8)
        self.thread_title = label("", "proj", True)
        bar.pack_start(self.thread_title, True, True, 0)
        more = Gtk.Button(label="Actions")
        more.set_image(Gtk.Image.new_from_icon_name("view-more-symbolic", Gtk.IconSize.MENU))
        more.set_always_show_image(True)
        more.set_tooltip_text("Open the agent, copy or save this conversation")
        more.connect("clicked", self._actions_menu)
        bar.pack_end(more, False, False, 0)
        center.pack_start(bar, False, False, 0)
        mid = Gtk.ScrolledWindow()
        mid.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.thread = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        for m in ("start", "end"):
            getattr(self.thread, "set_margin_" + m)(28)
        self.thread.set_margin_top(20)
        self.thread.set_margin_bottom(24)
        mid.add(self.thread)
        self.mid = mid
        center.pack_start(mid, True, True, 0)
        self.pack_start(center, True, True, 0)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        right.set_size_request(260, -1)
        right.get_style_context().add_class("panel")
        right.pack_start(label("WHAT IT DID", "panel-h"), False, False, 0)
        self.did = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        rsw = Gtk.ScrolledWindow()
        rsw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        rsw.add(self.did)
        right.pack_start(rsw, True, True, 0)
        self.pack_start(right, False, False, 0)
        self._empty("Pick a conversation on the left.")

    # --- data in ----------------------------------------------------------------------------
    def update(self, reply):
        sessions = reply.get("sessions") or []
        sig = [(v["sid"], v.get("age", 0) // 60, v.get("status")) for v in sessions]
        if sig == self._sig or self.q.get_text().strip():
            return
        self._sig = sig
        rows = cl.list_items(sessions)
        if self.sid is None and rows:
            self.open(rows[0]["sid"])  # land on the most recent conversation instead of an empty pane
        self._show_list([(r["title"], "%s · %s%s" % (r["project"], r["status"], (" · " + r["account"]) if r["account"] else ""),
                          r["sid"], 0) for r in cl.list_items(sessions)])

    def _show_list(self, items):
        sel = self.sid
        for c in self.list.get_children():
            self.list.remove(c)
        for title, sub, sid, before in items:
            row = Gtk.ListBoxRow()
            row.sid, row.before, row.title_text = sid, before, title
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            box.set_margin_top(7)
            box.set_margin_bottom(7)
            box.set_margin_start(6)
            box.pack_start(label(title, "proj", True), False, False, 0)
            l = label(sub, "faint", True)
            box.pack_start(l, False, False, 0)
            row.add(box)
            self.list.add(row)
            if sid == sel:
                self.list.select_row(row)
        self.list.show_all()

    # --- search ---------------------------------------------------------------------------------
    def _search(self, entry):
        text = entry.get_text().strip()
        if not text:
            return
        self._bg("convo.search", {"q": text}, self._hits)

    def _hits(self, hits):
        items = [("%s — %s" % (h["title"], h["role"]), "%s  %s" % (h["when"], h["snippet"]), h["sid"], 0) for h in cl.hit_items(hits)]
        self._show_list(items or [("No matches", "Try other words", "", 0)])

    def _clear_search(self):
        self._sig = None

    # --- thread -------------------------------------------------------------------------------
    def open(self, sid, before=0):
        if not sid:
            return
        self.sid = sid
        self.thread_title.set_text(self._title_of())
        self._bg("convo.get", {"sid": sid, "limit": 40}, lambda th: self._render(th, sid))

    def _bg(self, op, args, done):
        def work():
            try:
                res, err = self.client.call(op, args), ""
            except RuntimeError as e:
                res, err = None, str(e)
            GLib.idle_add(self._done, res, err, done)
        threading.Thread(target=work, daemon=True).start()

    def _done(self, res, err, done):
        if err:
            self._empty(err)
        else:
            done(res)
        return False

    def _empty(self, text):
        for c in self.thread.get_children():
            self.thread.remove(c)
        self.thread.pack_start(wrap(label(text, "dim")), False, False, 0)
        self.thread.show_all()

    def _render(self, th, sid):
        if sid != self.sid:
            return
        for c in self.thread.get_children():
            self.thread.remove(c)
        self.turns, self.has_more = th.get("turns") or [], th.get("has_more")
        if self.has_more:
            older = Gtk.Button(label="Load earlier messages")
            older.set_halign(Gtk.Align.CENTER)
            older.connect("clicked", self._load_older)
            self.thread.pack_start(older, False, False, 0)
        for t in self.turns:
            self.thread.pack_start(self._turn(t), False, False, 0)
        if not self.turns:
            self.thread.pack_start(label("Nothing in this conversation yet.", "dim"), False, False, 0)
        self.thread.show_all()
        self._summary(th.get("summary") or {})
        GLib.idle_add(lambda: self.mid.get_vadjustment().set_value(self.mid.get_vadjustment().get_upper()) or False)

    def _turn(self, t):
        if cl.is_system(t):  # collapsed to one quiet line; the full text opens on demand
            ex = Gtk.Expander(label="automatic \u00b7 " + cl.system_label(t.get("text")))
            ex.get_style_context().add_class("faint")
            body = label(t.get("text") or "", "faint")
            wrap(body)
            body.set_selectable(True)
            ex.add(body)
            return ex
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.pack_start(label(cl.turn_header(t), "faint"), False, False, 0)
        if t.get("text"):
            body = label(t["text"], "proj" if t.get("role") == "user" else "")
            wrap(body)
            body.set_selectable(True)
            box.pack_start(body, False, False, 0)
        chips = cl.tool_chips(t)
        if chips:
            row = Gtk.Box(spacing=4)
            for c in chips:
                row.pack_start(label(c, "chip"), False, False, 0)
            box.pack_start(row, False, False, 2)
        return box

    def _title_of(self):
        for r in self.list.get_children():
            if getattr(r, "sid", None) == self.sid:
                return r.title_text
        return ""

    def _actions_menu(self, btn):
        from . import ctxmenu
        if not self.sid:
            return
        items = [("Open the Agent", lambda: self.open_agent_cb(self.sid), bool(self.open_agent_cb)), None,
                 ("Copy as Markdown", lambda: (ctxmenu.copy_text(cl.markdown(self.turns, self._title_of())), self._note("Copied the conversation."))),
                 ("Save as Markdown\u2026", self._save_md), None,
                 ("Copy Session ID", lambda: ctxmenu.copy_text(self.sid))]
        ctxmenu.popup_at(btn, items)

    def _note(self, text):
        self.thread_title.set_text(text)
        GLib.timeout_add_seconds(3, lambda: (self.thread_title.set_text(self._title_of()), False)[1])

    def _save_md(self):
        import re
        title = self._title_of() or "conversation"
        dlg = Gtk.FileChooserDialog(title="Save Conversation", transient_for=self.get_toplevel(), action=Gtk.FileChooserAction.SAVE)
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
        dlg.set_do_overwrite_confirmation(True)
        dlg.set_current_name(re.sub(r"[^A-Za-z0-9._ -]+", "", title).strip()[:50].replace(" ", "-") + ".md" if title else "conversation.md")
        if dlg.run() == Gtk.ResponseType.OK:
            try:
                with open(dlg.get_filename(), "w") as f:
                    f.write(cl.markdown(self.turns, title))
                self._note("Saved.")
            except OSError as e:
                self._note("Could not save: %s" % e.strerror)
        dlg.destroy()

    def _load_older(self, _b):
        if not self.turns or not self.sid:
            return
        sid, first = self.sid, self.turns[0]["ts"]

        def older(th):
            if sid != self.sid:
                return
            self.turns = (th.get("turns") or []) + self.turns
            self._render({"turns": self.turns, "has_more": th.get("has_more"), "summary": th.get("summary")}, sid)
        self._bg("convo.get", {"sid": sid, "limit": 40, "before": first}, older)

    def _summary(self, s):
        for c in self.did.get_children():
            self.did.remove(c)
        for kind, text in cl.summary_lines(s):
            l = label(text, {"file": "mono", "method": "dim", "question": "st-waiting", "meta": "faint"}.get(kind, ""))
            wrap(l, 40)
            l.set_selectable(True)
            self.did.pack_start(l, False, False, 0)
        self.did.show_all()
