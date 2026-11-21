import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango

from . import agent_logic as al
from . import close_logic as cl
from . import model

W_STATUS, W_AGENT, W_METHOD, W_PLAN, W_LAST, W_CLOSE = 32, 200, 270, 130, 92, 190
ICON = {"working": "emblem-synchronizing-symbolic", "waiting": "dialog-warning-symbolic",
        "done": "emblem-ok-symbolic", "idle": "media-record-symbolic"}


def label(text, css=None, ellipsize=False, xalign=0.0):
    l = Gtk.Label(label=text, xalign=xalign)
    for c in (css or "").split():
        l.get_style_context().add_class(c)
    if ellipsize:
        l.set_ellipsize(Pango.EllipsizeMode.END)
    return l


def wrap(l, chars=95):
    """Let a label wrap at any character when a word is too long (a path, a URL), and never ask for more width
    than `chars` characters: long text must not make the window wider."""
    l.set_line_wrap(True)
    l.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    l.set_max_width_chars(chars)
    return l


def sized(w, widget):
    widget.set_size_request(w, -1)
    return widget


class Board(Gtk.ScrolledWindow):
    """Live board in the mockup's table layout. Status is an icon plus words, never colour alone."""

    def __init__(self, on_open, on_new=None):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.on_open = on_open
        self.filter = ""
        self.flat = False
        self.show_account = False
        self.close_cb = None  # set by the window: close_cb(sid, force)
        self.inspect_cb = self.approve_cb = None  # set by the window: inspect_cb(sid, done(result)), approve_cb(sid, command)
        self._reply = {}
        self._sig = None
        self.page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for m in ("start", "end"):
            getattr(self.page, "set_margin_" + m)(32)
        self.page.set_margin_top(20)
        self.page.set_margin_bottom(24)
        self.title = label("", "title")
        self.sub = label("", "subtitle")
        head = Gtk.Box()
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        titles.pack_start(self.title, False, False, 0)
        titles.pack_start(self.sub, False, False, 2)
        head.pack_start(titles, True, True, 0)
        self.approve_btn = Gtk.Button()
        self.approve_btn.get_style_context().add_class("suggested")
        self.approve_btn.set_valign(Gtk.Align.CENTER)
        self.approve_btn.set_no_show_all(True)
        self.approve_btn.set_tooltip_text("Review every waiting permission prompt, then approve the safe ones together")
        head.pack_end(self.approve_btn, False, False, 8)
        self.idle_btn = Gtk.Button()
        self.idle_btn.set_valign(Gtk.Align.CENTER)
        self.idle_btn.set_no_show_all(True)
        self._idle_armed = 0
        head.pack_end(self.idle_btn, False, False, 8)
        order = Gtk.ToggleButton(label="Group by status")
        order.set_active(True)
        order.set_valign(Gtk.Align.CENTER)
        order.set_tooltip_text("Off: one list, most recently worked on first")
        order.connect("toggled", self._order_toggled)
        head.pack_end(order, False, False, 8)
        if on_new:
            new = Gtk.Button(label="+  New agent")
            new.set_valign(Gtk.Align.CENTER)
            new.set_tooltip_text("Start Claude Code in a folder you choose, inside xerm")
            new.connect("clicked", lambda _b: on_new())
            head.pack_end(new, False, False, 0)
        self.page.pack_start(head, False, False, 0)
        self.groups = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.page.pack_start(self.groups, False, False, 0)
        self.dev = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)  # local dev servers, under the agents
        self.page.pack_start(self.dev, False, False, 16)
        self.add(self.page)
        self.lists = []

    def set_dev(self, devs, sessions, tab_info, open_cb):
        """The local dev servers: port, project, the agent working in it, the open tab and its console errors, and a way in."""
        from . import devservers as dv
        for c in self.dev.get_children():
            c.destroy()
        if not devs:
            return
        head = Gtk.Box(spacing=8)
        head.pack_start(label("Dev servers", "sect"), False, False, 0)
        head.pack_start(label(str(len(devs)), "sect-n"), False, False, 0)
        self.dev.pack_start(head, False, False, 6)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.get_style_context().add_class("card")
        for d in devs:
            row = Gtk.Box(spacing=12)
            row.set_margin_top(8)
            row.set_margin_bottom(8)
            row.set_margin_start(14)
            row.set_margin_end(14)
            row.pack_start(sized(70, label(":%d" % d["port"], "mono")), False, False, 0)
            row.pack_start(sized(160, label(d["project"], "proj", True)), False, False, 0)
            agent = dv.agent_for(d, sessions)
            row.pack_start(sized(190, label(("%s \u00b7 %s" % (agent.get("agent") or "agent", "working here" if agent.get("status") == "working" else agent.get("status", ""))) if agent else "", "faint", True)), False, False, 0)
            info = tab_info.get(d["port"])
            txt = ""
            if info:
                txt = "open: %s" % (info["title"] or "tab")
                if info["errors"]:
                    txt += "  \u00b7  %d console error%s" % (info["errors"], "" if info["errors"] == 1 else "s")
            row.pack_start(label(txt, "dim" if not (info and info["errors"]) else "agent-error", True), True, True, 0)
            b = Gtk.Button(label="Open in xerm" if not info else "Show tab")
            b.connect("clicked", lambda _b, dd=d: open_cb(dv.url_for(dd)))
            row.pack_end(b, False, False, 0)
            card.pack_start(row, False, False, 0)
        self.dev.pack_start(card, False, False, 0)
        self.dev.show_all()

    def set_approvals(self, items):
        text = al.bulk_button_text(items)
        self.approve_btn.set_label(text)
        self.approve_btn.set_visible(bool(text))

    def set_idle(self, info):
        """Header control: the close-idle button (its numbers come from the daemon)."""
        text = cl.idle_button_text(info)
        if text != self.idle_btn.get_label() or not self._idle_armed:
            self.idle_btn.set_label(text)
        self.idle_btn.set_visible(bool(text))
        self.idle_info = info

    def idle_clicked(self):
        """First click arms the button, a second one within 4 s closes every idle session."""
        if self._idle_armed:
            GLib.source_remove(self._idle_armed)
            self._idle_armed = 0
            return True
        self.idle_btn.set_label("Sure? Click again")

        def reset():
            self._idle_armed = 0
            self.idle_btn.set_label(cl.idle_button_text(getattr(self, "idle_info", None)))
            return False
        self._idle_armed = GLib.timeout_add_seconds(4, reset)
        return False

    def _order_toggled(self, btn):
        self.flat = not btn.get_active()
        self._sig = None
        self.update(self._reply)

    def set_filter(self, text):
        self.filter = text.strip().lower()
        self._sig = None
        self.update(self._reply)

    def _visible(self, sessions):
        f = self.filter
        if not f:
            return sessions
        return [v for v in sessions if f in " ".join(str(v.get(k, "")) for k in ("project", "branch", "title", "prompt", "agent")).lower()]

    def update(self, reply):
        self._reply = reply
        all_s = reply.get("sessions") or []
        sessions = self._visible(all_s)
        sig = (self.filter, self.flat, self.show_account, [(v["sid"], v["status"], bool(v.get("live")), v.get("age", 0) // 30, (v.get("now") or {}).get("summary"),
                              len(v.get("tasks") or []), sum(1 for t in v.get("tasks") or [] if t.get("status") == "completed")) for v in sessions])
        self.title.set_text(model.headline(all_s))
        self.sub.set_text(model.subtitle(all_s))
        if sig == self._sig:
            return
        self._sig = sig
        sel = next((getattr(lb.get_selected_row(), "sid", None) for lb in self.lists if lb.get_selected_row()), None)
        for c in self.groups.get_children():
            self.groups.remove(c)
        self.lists = []
        if not sessions:
            self.groups.pack_start(label("Nothing matches." if self.filter else "Start Claude Code in a project and it appears here.", "dim"), False, False, 16)
        for title, rows in model.group_sessions(sessions, self.flat):
            head = Gtk.Box(spacing=8)
            head.pack_start(label(title, "sect"), False, False, 0)
            head.pack_start(label(str(len(rows)), "sect-n"), False, False, 0)
            self.groups.pack_start(head, False, False, 6)
            self.groups.pack_start(self._card(rows, sel), False, False, 0)
        self.groups.show_all()

    def _card(self, rows, sel):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.get_style_context().add_class("card")
        th = Gtk.Box()
        th.get_style_context().add_class("thead")
        th.pack_start(sized(W_STATUS, Gtk.Box()), False, False, 0)
        th.pack_start(sized(W_AGENT, label("Agent", "th")), False, False, 0)
        th.pack_start(label("Doing now", "th"), True, True, 0)
        th.pack_start(sized(W_METHOD, label("Method", "th")), False, False, 0)
        th.pack_start(sized(W_PLAN, label("Plan", "th")), False, False, 0)
        th.pack_start(sized(W_LAST, label("Last move", "th")), False, False, 0)
        th.pack_start(sized(W_CLOSE, Gtk.Box()), False, False, 0)
        th.pack_start(sized(28, Gtk.Box()), False, False, 0)
        card.pack_start(th, False, False, 0)
        lb = Gtk.ListBox()
        lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
        lb.set_activate_on_single_click(True)
        lb.connect("row-activated", lambda _l, r: self.on_open(r.sid))
        lb.connect("keynav-failed", self._keynav)
        from . import ctxmenu
        ctxmenu.bind_listbox(lb, lambda r: [("Open agent", lambda: self.on_open(r.sid)), None, ("Copy session id", lambda: ctxmenu.copy_text(r.sid))])
        for v in rows:
            r = self._row(v)
            lb.add(r)
            if v["sid"] == sel:
                lb.select_row(r)
        self.lists.append(lb)
        card.pack_start(lb, False, False, 0)
        return card

    def _keynav(self, lb, direction):
        i = self.lists.index(lb)
        j = i + (1 if direction == Gtk.DirectionType.DOWN else -1 if direction == Gtk.DirectionType.UP else 0)
        if 0 <= j < len(self.lists) and j != i:
            kids = self.lists[j].get_children()
            if kids:
                row = kids[0] if j > i else kids[-1]
                self.lists[j].select_row(row)
                row.grab_focus()
                return True
        return False

    def _approve_button(self, v):
        """Approve right on the row. The first click reads what the agent is asking and shows it on the button; a second click within
        a few seconds approves exactly that. Anything dangerous or unreadable opens the agent instead."""
        btn = Gtk.Button(label="Approve")
        btn.get_style_context().add_class("suggested")
        btn.set_valign(Gtk.Align.CENTER)
        btn.set_tooltip_text("Show what it is asking, then confirm")
        state = {"timer": 0, "cmd": ""}

        def reset():
            state["timer"], state["cmd"] = 0, ""
            btn.set_label("Approve")
            btn.set_sensitive(True)
            return False

        def got(res):
            insp = res or {}
            prompt = insp.get("Prompt") or {}
            cmd = prompt.get("Command") or ""
            if not insp.get("OK") or not cmd or insp.get("Class") not in (0, "normal"):
                self.on_open(v["sid"])  # not something to approve in one click: look at it in the terminal
                return reset()
            state["cmd"] = cmd
            short = " ".join(cmd.split())
            btn.set_label("Approve \u201c%s\u201d?" % (short if len(short) <= 18 else short[:17] + "\u2026"))
            btn.set_tooltip_text(cmd)
            btn.set_sensitive(True)
            state["timer"] = GLib.timeout_add_seconds(7, reset)

        def clicked(_b):
            if state["cmd"]:
                GLib.source_remove(state["timer"])
                cmd, state["cmd"], state["timer"] = state["cmd"], "", 0
                btn.set_sensitive(False)
                btn.set_label("Approving\u2026")
                self.approve_cb(v["sid"], cmd)
                return
            btn.set_sensitive(False)
            btn.set_label("Reading\u2026")
            self.inspect_cb(v["sid"], got)
        btn.connect("clicked", clicked)
        return btn

    def _close_button(self, v):
        btn = Gtk.Button(label=cl.close_label(v, False))
        btn.set_valign(Gtk.Align.CENTER)
        btn.set_tooltip_text(cl.close_tooltip(v))
        state = {"timer": 0}

        def reset():
            state["timer"] = 0
            btn.set_label(cl.close_label(v, False))
            return False

        def clicked(_b):
            if state["timer"]:  # second click: do it
                GLib.source_remove(state["timer"])
                state["timer"] = 0
                btn.set_sensitive(False)
                btn.set_label("Closing\u2026")
                if self.close_cb:
                    self.close_cb(v["sid"], v.get("status") == "working")
                return
            btn.set_label(cl.close_label(v, True))
            state["timer"] = GLib.timeout_add_seconds(4, reset)
        btn.connect("clicked", clicked)
        return btn

    def _row(self, v):
        row = Gtk.ListBoxRow()
        row.get_style_context().add_class("agent")
        row.sid = v["sid"]
        st = v["status"]
        box = Gtk.Box()
        ic = Gtk.Image.new_from_icon_name(ICON.get(st, ICON["idle"]), Gtk.IconSize.MENU)
        ic.set_pixel_size(13)
        ic.get_style_context().add_class("ic-" + st)
        ic.set_tooltip_text(model.WORD.get(st, ""))
        box.pack_start(sized(W_STATUS, ic), False, False, 0)
        who = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        who.pack_start(label(v.get("project") or "?", "proj", True), False, False, 0)
        who.pack_start(label(("⑂ " + v["branch"]) if v.get("branch") else "", "faint", True), False, False, 0)
        box.pack_start(sized(W_AGENT, who), False, False, 0)
        plain, mono = model.doing_now(v)
        now = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, valign=Gtk.Align.CENTER)
        if plain:
            now.pack_start(label(plain, "", True), False, False, 0)
        if mono:
            now.pack_start(label(mono, "mono", True), False, False, 0)
        box.pack_start(now, True, True, 4)
        chips = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER)
        for c in model.chips(v, self.show_account)[:5]:
            chips.pack_start(label(c, "chip" + (" chip-ask" if c.startswith("asks") else "")), False, False, 0)
        box.pack_start(sized(W_METHOD, chips), False, False, 0)
        done, total = model.plan_progress(v)
        plan = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
        if total:
            pb = Gtk.ProgressBar(fraction=done / total, valign=Gtk.Align.CENTER)
            pb.set_tooltip_text("%d of %d plan steps done" % (done, total))
            plan.pack_start(pb, False, False, 0)
            plan.pack_start(label("%d/%d" % (done, total), "dim"), False, False, 0)
        else:
            plan.pack_start(label("no plan", "faint"), False, False, 0)
        box.pack_start(sized(W_PLAN, plan), False, False, 0)
        box.pack_start(sized(W_LAST, label(model.last_move(v), "dim")), False, False, 0)
        slot = Gtk.Box()  # the Close column is always there, so the columns line up whether or not a row has the button
        slot.set_size_request(W_CLOSE, -1)
        if st == "waiting" and self.inspect_cb:
            slot.pack_start(self._approve_button(v), False, False, 0)
        if cl.can_close(v):
            slot.pack_end(self._close_button(v), False, False, 6)
        box.pack_start(slot, False, False, 0)
        chev = Gtk.Image.new_from_icon_name("go-next-symbolic", Gtk.IconSize.MENU)
        chev.set_pixel_size(11)
        box.pack_start(sized(28, chev), False, False, 0)
        row.add(box)
        return row
