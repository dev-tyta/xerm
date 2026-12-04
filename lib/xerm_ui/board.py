import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango

from . import agent_logic as al
from . import close_logic as cl
from . import model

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


FILTERS = (("all", "All"), ("waiting", "Needs You"), ("working", "Working"), ("done", "Finished"))


class Board(Gtk.ScrolledWindow):
    """The board answers one question: who needs me? Agents that need you come first, each row says what it is doing and offers the
    next step; every row action is also in its right-click menu and in the More menu. Status is an icon plus words, never colour alone."""

    def __init__(self, on_open, on_new=None):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.on_open = on_open
        self.filter = ""
        self.status_filter = "all"
        self.flat = False
        self.show_account = False
        self.close_cb = None  # set by the window: close_cb(sid, force)
        self.inspect_cb = self.approve_cb = self.interrupt_cb = None  # inspect_cb(sid, done(result)), approve_cb(sid, command), interrupt_cb(sid)
        self._reply = {}
        self._sig = None
        self._btns = {}
        self.page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for m in ("start", "end"):
            getattr(self.page, "set_margin_" + m)(32)
        self.page.set_margin_top(20)
        self.page.set_margin_bottom(24)
        from .pagehead import page_header
        head, self.title, self.sub = page_header("", "")
        # the bulk-approve and close-idle controls keep their buttons (the window wires them); the More menu can trigger them too
        self.approve_btn = Gtk.Button()
        self.approve_btn.get_style_context().add_class("suggested")
        self.approve_btn.set_valign(Gtk.Align.CENTER)
        self.approve_btn.set_no_show_all(True)
        self.approve_btn.set_tooltip_text("Review every waiting permission prompt, then approve the safe ones together")
        head.pack_end(self.approve_btn, False, False, 8)
        self.idle_btn = Gtk.Button()
        self.idle_btn.set_no_show_all(True)
        self._idle_armed = 0
        self.more = Gtk.Button(label="More")
        self.more.set_image(Gtk.Image.new_from_icon_name("view-more-symbolic", Gtk.IconSize.MENU))
        self.more.set_always_show_image(True)
        self.more.set_valign(Gtk.Align.CENTER)
        self.more.set_tooltip_text("Grouping, approve all, close idle agents")
        self.more.connect("clicked", self._more_menu)
        head.pack_end(self.more, False, False, 8)
        if on_new:
            new = Gtk.Button(label="New Agent")
            new.set_image(Gtk.Image.new_from_icon_name("list-add-symbolic", Gtk.IconSize.MENU))
            new.set_always_show_image(True)
            new.set_valign(Gtk.Align.CENTER)
            new.set_tooltip_text("Start Claude Code in a folder you choose, inside xerm")
            new.connect("clicked", lambda _b: on_new())
            head.pack_end(new, False, False, 0)
        self.page.pack_start(head, False, False, 0)
        # one row of filters that double as the count of each status
        bar = Gtk.Box(spacing=0)
        bar.set_margin_bottom(6)
        self.seg = {}
        group = None
        seg = Gtk.Box()
        seg.get_style_context().add_class("seg")
        for key, text in FILTERS:
            b = Gtk.RadioButton.new_from_widget(group)
            b.set_mode(False)
            b.set_label(text)
            b.get_style_context().add_class("segbtn")
            b.connect("toggled", self._status_toggled, key)
            group = group or b
            self.seg[key] = (b, text)
            seg.pack_start(b, False, False, 0)
        bar.pack_start(seg, False, False, 0)
        self.today = label("", "dim")  # agent time and hands-on time so far today
        self.today.set_margin_start(16)
        bar.pack_start(self.today, False, False, 0)
        self.page.pack_start(bar, False, False, 0)
        self.groups = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.page.pack_start(self.groups, False, False, 0)
        self.dev = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)  # local dev servers, under the agents
        self.page.pack_start(self.dev, False, False, 16)
        self.add(self.page)
        self.lists = []
        self._new = on_new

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

    def _more_menu(self, btn):
        """Everything that is not a daily action: grouping, bulk approve, close idle."""
        from . import ctxmenu
        flat = self.flat
        items = [("Group by Status" if flat else "List by Recent Activity", lambda: self._set_flat(not flat))]
        if self.approve_btn.get_visible():
            items += [None, (self.approve_btn.get_label() + "\u2026", lambda: self.approve_btn.emit("clicked"))]
        if self.idle_btn.get_visible() and self.idle_btn.get_label():
            items += [(self.idle_btn.get_label(), lambda: self.idle_btn.emit("clicked"))]
        ctxmenu.popup_at(btn, items)

    def _set_flat(self, flat):
        self.flat = flat
        self._sig = None
        self.update(self._reply)

    def _status_toggled(self, btn, key):
        if btn.get_active() and key != self.status_filter:
            self.status_filter = key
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
        found = self._visible(all_s)
        counts = {"all": len(found)}
        for k in ("waiting", "working", "done"):
            counts[k] = sum(1 for v in found if v.get("status") == k)
        sessions = found if self.status_filter == "all" else [v for v in found if v.get("status") == self.status_filter]
        sig = (self.filter, self.status_filter, self.flat, self.show_account, [(v["sid"], v["status"], bool(v.get("live")), v.get("age", 0) // 30, (v.get("now") or {}).get("summary"),
                              len(v.get("tasks") or []), sum(1 for t in v.get("tasks") or [] if t.get("status") == "completed"), v.get("branch")) for v in sessions])
        self.title.set_text(model.headline(all_s))
        self.sub.set_text(model.subtitle(all_s))
        for key, (b, text) in self.seg.items():
            want = "%s  %d" % (text, counts[key]) if counts[key] or key == "all" else text
            if b.get_label() != want:
                b.set_label(want)
        if sig == self._sig:
            return
        self._sig = sig
        sel = next((getattr(lb.get_selected_row(), "sid", None) for lb in self.lists if lb.get_selected_row()), None)
        for c in self.groups.get_children():
            self.groups.remove(c)
        self.lists, self._btns = [], {}
        if not sessions:
            self.groups.pack_start(self._empty(bool(all_s)), False, False, 16)
        for title, rows in model.group_sessions(sessions, self.flat or self.status_filter != "all"):
            head = Gtk.Box(spacing=8)
            head.pack_start(label(title, "sect"), False, False, 0)
            head.pack_start(label(str(len(rows)), "sect-n"), False, False, 0)
            self.groups.pack_start(head, False, False, 6)
            self.groups.pack_start(self._card(rows, sel), False, False, 0)
        self.groups.show_all()

    def _empty(self, have_agents):
        """An empty board says what to do next (feedback.md, writing.md)."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.get_style_context().add_class("notice")
        if have_agents:
            text = "No agents match." if self.filter else {"waiting": "Nothing needs you right now.", "working": "No agent is working at the moment.", "done": "Nothing has finished yet."}.get(self.status_filter, "Nothing here.")
            box.pack_start(label(text, "dim"), False, False, 0)
        else:
            box.pack_start(label("No agents yet", "sect"), False, False, 0)
            box.pack_start(label("Start Claude Code in a project, or begin one here. It appears on this board as soon as it runs.", "dim"), False, False, 0)
            if self._new:
                b = Gtk.Button(label="New Agent")
                b.get_style_context().add_class("suggested")
                b.set_halign(Gtk.Align.START)
                b.connect("clicked", lambda _b: self._new())
                box.pack_start(b, False, False, 0)
        return box

    def _card(self, rows, sel):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.get_style_context().add_class("card")
        lb = Gtk.ListBox()
        lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
        lb.set_activate_on_single_click(True)
        lb.connect("row-activated", lambda _l, r: self.on_open(r.sid))
        lb.connect("keynav-failed", self._keynav)
        lb.connect("key-press-event", self._row_key)
        from . import ctxmenu
        ctxmenu.bind_listbox(lb, lambda r: self._items(r.view))
        for v in rows:
            r = self._row(v)
            lb.add(r)
            if v["sid"] == sel:
                lb.select_row(r)
        self.lists.append(lb)
        card.pack_start(lb, False, False, 0)
        return card

    def _items(self, v):
        """The actions for one agent. The same list is the row's right-click menu and its More button; unavailable ones are left out."""
        from . import ctxmenu
        sid, cwd, st = v["sid"], v.get("cwd") or "", v.get("status")
        items = [("Open Agent", lambda: self.on_open(sid))]
        if st == "waiting" and self.inspect_cb and sid in self._btns:
            items.append(("Review and Approve\u2026", lambda: self._btns[sid].emit("clicked")))
        if st == "working" and v.get("live") and self.interrupt_cb:
            items.append(("Interrupt", lambda: self.interrupt_cb(sid)))
        items.append(None)
        if cwd:
            items += [("Open Folder", lambda: self._open_folder(cwd)), ("Copy Folder Path", lambda: ctxmenu.copy_text(cwd))]
        items.append(("Copy Session ID", lambda: ctxmenu.copy_text(sid)))
        if cl.can_close(v) and self.close_cb:
            items += [None, (cl.close_label(v, False) + "\u2026", lambda: self._confirm_close(v))]
        return items

    def _open_folder(self, path):
        import subprocess
        try:
            subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    def _confirm_close(self, v):
        """Closing ends the running session: ask first, and say what happens (alerts.md: warn before an unexpected, irreversible loss)."""
        working = v.get("status") == "working"
        d = Gtk.MessageDialog(transient_for=self.get_toplevel(), modal=True, message_type=Gtk.MessageType.WARNING,
                              text="Close %s?" % (v.get("project") or "this agent"),
                              secondary_text=("It is working right now. Closing stops it; the conversation stays and can be resumed." if working
                                              else "The session ends. The conversation stays and can be resumed."))
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        b = d.add_button("Close Agent", Gtk.ResponseType.OK)
        b.get_style_context().add_class("warn")
        d.set_default_response(Gtk.ResponseType.CANCEL)
        ok = d.run() == Gtk.ResponseType.OK
        d.destroy()
        if ok:
            self.close_cb(v["sid"], working)

    def _row_key(self, lb, ev):
        """On the focused list: Enter opens (built in), A approves the selected waiting agent, I interrupts a working one, Delete closes."""
        from gi.repository import Gdk
        if ev.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK):
            return False
        row = lb.get_selected_row()
        if row is None:
            return False
        v = row.view
        if ev.keyval in (Gdk.KEY_a, Gdk.KEY_A) and v.get("status") == "waiting" and v["sid"] in self._btns:
            self._btns[v["sid"]].emit("clicked")
            return True
        if ev.keyval in (Gdk.KEY_i, Gdk.KEY_I) and v.get("status") == "working" and self.interrupt_cb:
            self.interrupt_cb(v["sid"])
            return True
        if ev.keyval == Gdk.KEY_Delete and cl.can_close(v) and self.close_cb:
            self._confirm_close(v)
            return True
        return False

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
        """Two lines: who and what state on top, what it is doing under it; on the right the plan, the time and the next step."""
        row = Gtk.ListBoxRow()
        row.get_style_context().add_class("agent")
        row.sid, row.view = v["sid"], v
        st = v["status"]
        if st == "waiting":
            row.get_style_context().add_class("needs")
        grid = Gtk.Grid(column_spacing=12, row_spacing=3)
        for m in ("top", "bottom"):
            getattr(grid, "set_margin_" + m)(10)
        grid.set_margin_start(14)
        grid.set_margin_end(10)
        ic = Gtk.Image.new_from_icon_name(ICON.get(st, ICON["idle"]), Gtk.IconSize.MENU)
        ic.set_pixel_size(16)
        ic.set_valign(Gtk.Align.START)
        ic.set_margin_top(3)
        ic.get_style_context().add_class("ic-" + st)
        ic.set_tooltip_text(model.WORD.get(st, ""))
        grid.attach(ic, 0, 0, 1, 2)
        top = Gtk.Box(spacing=8)
        top.pack_start(label(v.get("project") or "?", "proj", True), False, False, 0)
        if v.get("branch"):
            top.pack_start(label("\u2442 " + v["branch"], "faint", True), False, False, 0)
        word = label(model.WORD.get(st, ""), "chip" + (" chip-ask" if st == "waiting" else ""))  # the status in words as well as the icon
        top.pack_start(word, False, False, 0)
        for c in model.chips(v, self.show_account)[:3]:
            top.pack_start(label(c, "chip" + (" chip-ask" if c.startswith("asks") else "")), False, False, 0)
        top.set_hexpand(True)
        grid.attach(top, 1, 0, 1, 1)
        plain, mono = model.doing_now(v)
        now = Gtk.Box(spacing=8)
        if plain:
            now.pack_start(label(plain, "dim", True), False, False, 0)
        if mono:
            now.pack_start(label(mono, "mono", True), True, True, 0)
        grid.attach(now, 1, 1, 1, 1)
        side = Gtk.Box(spacing=10, valign=Gtk.Align.CENTER)
        done, total = model.plan_progress(v)
        if total:
            pb = Gtk.ProgressBar(fraction=done / total, valign=Gtk.Align.CENTER)
            pb.set_tooltip_text("%d of %d plan steps done" % (done, total))
            side.pack_start(pb, False, False, 0)
            side.pack_start(label("%d/%d" % (done, total), "dim"), False, False, 0)
        side.pack_start(sized(64, label(model.last_move(v), "dim", xalign=1.0)), False, False, 0)
        grid.attach(side, 2, 0, 1, 2)
        acts = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
        if st == "waiting" and self.inspect_cb:
            btn = self._approve_button(v)
            self._btns[v["sid"]] = btn
            acts.pack_start(btn, False, False, 0)
        more = Gtk.Button.new_from_icon_name("view-more-symbolic", Gtk.IconSize.MENU)
        more.get_style_context().add_class("ghost")
        more.set_tooltip_text("Actions for %s" % (v.get("project") or "this agent"))
        more.connect("clicked", lambda b, vv=v: self._popup_items(b, vv))
        acts.pack_start(more, False, False, 0)
        grid.attach(acts, 3, 0, 1, 2)
        row.add(grid)
        return row

    def _popup_items(self, btn, v):
        from . import ctxmenu
        ctxmenu.popup_at(btn, self._items(v))
