import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango

from . import agent_logic as al
from . import close_logic as cl
from . import model

W_STATUS, W_AGENT, W_METHOD, W_PLAN, W_LAST = 32, 200, 290, 150, 92
ICON = {"working": "emblem-synchronizing-symbolic", "waiting": "dialog-warning-symbolic",
        "done": "emblem-ok-symbolic", "idle": "media-record-symbolic"}


def label(text, css=None, ellipsize=False, xalign=0.0):
    l = Gtk.Label(label=text, xalign=xalign)
    for c in (css or "").split():
        l.get_style_context().add_class(c)
    if ellipsize:
        l.set_ellipsize(Pango.EllipsizeMode.END)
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
        self.reap = Gtk.ComboBoxText()
        for cid, text in cl.REAP_CHOICES:
            self.reap.append(cid, text)
        self.reap.set_active_id("120")
        self.reap.set_valign(Gtk.Align.CENTER)
        self._reap_cb = None  # set by the window: _reap_cb(minutes)
        self._reap_quiet = False
        self.reap.connect("changed", self._reap_changed)
        head.pack_end(self.reap, False, False, 0)
        head.pack_end(label("Auto-close idle:", "faint"), False, False, 4)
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
        self.add(self.page)
        self.lists = []

    def set_approvals(self, items):
        text = al.bulk_button_text(items)
        self.approve_btn.set_label(text)
        self.approve_btn.set_visible(bool(text))

    def set_idle(self, info, minutes):
        """Header controls: the close-idle button and the auto-close choice (both come from the daemon)."""
        text = cl.idle_button_text(info)
        if text != self.idle_btn.get_label() or not self._idle_armed:
            self.idle_btn.set_label(text)
        self.idle_btn.set_visible(bool(text))
        self.idle_info = info
        want = cl.reap_active_id(minutes)
        if self.reap.get_active_id() != want:
            self._reap_quiet = True
            self.reap.set_active_id(want)
            self._reap_quiet = False
        self.reap.set_tooltip_text(cl.reap_tooltip(minutes))

    def _reap_changed(self, combo):
        if not self._reap_quiet and self._reap_cb:
            self._reap_cb(int(combo.get_active_id() or 0))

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
        th.pack_start(sized(28, Gtk.Box()), False, False, 0)
        card.pack_start(th, False, False, 0)
        lb = Gtk.ListBox()
        lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
        lb.set_activate_on_single_click(True)
        lb.connect("row-activated", lambda _l, r: self.on_open(r.sid))
        lb.connect("keynav-failed", self._keynav)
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
        if cl.can_close(v):
            box.pack_start(self._close_button(v), False, False, 6)
        chev = Gtk.Image.new_from_icon_name("go-next-symbolic", Gtk.IconSize.MENU)
        chev.set_pixel_size(11)
        box.pack_start(sized(28, chev), False, False, 0)
        row.add(box)
        return row
