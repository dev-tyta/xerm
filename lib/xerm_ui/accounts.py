import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from . import accounts_logic as al
from .board import label


class AccountsView(Gtk.ScrolledWindow):
    """Your Claude accounts: who is signed in, add one, start work under one. Switching is always a choice
    you make for the next session; a running session never changes account."""

    def __init__(self, client, on_terminal, on_new_agent):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.client, self.on_terminal, self.on_new_agent = client, on_terminal, on_new_agent
        self.usage, self._accounts, self._sig = {}, [], None
        self._usage_widgets = {}
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for m in ("start", "end"):
            getattr(page, "set_margin_" + m)(32)
        page.set_margin_top(20)
        page.set_margin_bottom(24)
        page.pack_start(label("Accounts", "title"), False, False, 0)
        page.pack_start(label("Each account keeps its own login and history. A session stays on its account until the work is done; "
                              "switching only applies to the next session you start.", "subtitle"), False, False, 0)
        self.msg = label("", "faint")
        page.pack_start(self.msg, False, False, 6)
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.list.get_style_context().add_class("card")
        page.pack_start(self.list, False, False, 8)
        add = Gtk.Box(spacing=8)
        self.name = Gtk.Entry(placeholder_text="Add an account (e.g. Work)")
        btn = Gtk.Button(label="Add and sign in")
        btn.connect("clicked", self._add)
        add.pack_start(self.name, True, True, 0)
        add.pack_start(btn, False, False, 0)
        page.pack_start(add, False, False, 10)
        hint = label("Adding an account opens a Claude terminal inside xerm. Choose \"Log in\" there and finish in your browser. "
                     "xerm never sees your password or tokens.", "faint")
        hint.set_line_wrap(True)
        hint.set_max_width_chars(100)
        page.pack_start(hint, False, False, 2)
        self.add(page)
        self.refresh()
        GLib.timeout_add_seconds(10, lambda: (self.refresh() if self.get_mapped() else None) or True)

    def _bg(self, op, args, done, timeout=10):
        def work():
            try:
                res, err = self.client.call(op, args, timeout=timeout), ""
            except RuntimeError as e:
                res, err = None, str(e)
            GLib.idle_add(self._after, res, err, done)
        threading.Thread(target=work, daemon=True).start()

    def _after(self, res, err, done):
        self.msg.set_text(err)
        if done and not err:
            done(res)
        return False

    def update(self, reply):
        """Called on every daemon update so the usage bars stay live."""
        self.usage = reply.get("account_usage") or {}
        self._apply_usage()  # in place: rebuilding the rows would destroy an open Edit popover

    def _apply_usage(self):
        for name, (lbl, bar) in self._usage_widgets.items():
            line, level, frac = al.usage_line(self.usage.get(name))
            lbl.set_text(line)
            ctx = lbl.get_style_context()
            for c in ("usage-ok", "usage-warn", "usage-crit"):
                ctx.remove_class(c)
            ctx.add_class("usage-" + level)
            bar.set_fraction(frac)

    def refresh(self):
        self._bg("accounts.list", None, self._render)

    def _render(self, accounts):
        self._accounts = accounts or []
        sig = [(a["id"], a["name"], a.get("signed_in"), a.get("sessions"), a.get("active")) for a in self._accounts]
        if sig == self._sig:
            return  # nothing visible changed: leave the rows (and any open popover) alone
        self._sig = sig
        self._usage_widgets = {}
        for c in self.list.get_children():
            self.list.remove(c)
        for a in accounts or []:
            row = Gtk.Box(spacing=12)
            row.set_margin_top(10)
            row.set_margin_bottom(10)
            row.set_margin_start(14)
            row.set_margin_end(10)
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            info.pack_start(label(a["name"], "proj"), False, False, 0)
            n = a.get("sessions", 0)
            info.pack_start(label("%s · %d session%s" % (al.status_text(a), n, "" if n == 1 else "s"),
                                  "faint" if a.get("signed_in") else "st-waiting"), False, False, 0)
            line, level, frac = al.usage_line(self.usage.get(a["name"]))
            bar = Gtk.ProgressBar(fraction=frac, valign=Gtk.Align.CENTER)
            bar.set_size_request(120, -1)
            bar.set_tooltip_text("Claude 5-hour usage limit for this account")
            ul = label(line, "usage-" + level)
            self._usage_widgets[a["name"]] = (ul, bar)
            ub = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, valign=Gtk.Align.CENTER)
            ub.pack_start(ul, False, False, 0)
            ub.pack_start(bar, False, False, 0)
            row.pack_start(info, True, True, 0)
            row.pack_start(ub, False, False, 14)
            more = Gtk.MenuButton(label="Edit")
            more.set_popover(self._editor(a))
            b2 = Gtk.Button(label="New agent here")
            b2.set_sensitive(bool(a.get("signed_in")))
            b2.connect("clicked", lambda _b, a=a: self.on_new_agent(a["id"]))
            row.pack_end(more, False, False, 0)
            row.pack_end(b2, False, False, 0)
            if al.needs_login(a):
                b1 = Gtk.Button(label="Sign in")
                b1.get_style_context().add_class("suggested")
                b1.connect("clicked", lambda _b, a=a: self._login(a["id"]))
                row.pack_end(b1, False, False, 0)
            self.list.pack_start(row, False, False, 0)
        self.list.show_all()

    def _call_into(self, op, args, err_label, done):
        def work():
            try:
                res, err = self.client.call(op, args), ""
            except RuntimeError as e:
                res, err = None, str(e)
            GLib.idle_add(lambda: ((err_label.set_text(err), done(res) if not err else None), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def _editor(self, a):
        """A small dark panel: change the name, or remove the account (asks twice)."""
        pop = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for m in ("start", "end", "top", "bottom"):
            getattr(box, "set_margin_" + m)(12)
        box.pack_start(label("Account name", "faint"), False, False, 0)
        entry = Gtk.Entry(text=a["name"])
        entry.set_width_chars(26)
        box.pack_start(entry, False, False, 0)
        err = label("", "usage-crit")
        box.pack_start(err, False, False, 0)
        row = Gtk.Box(spacing=8)
        save = Gtk.Button(label="Save")
        save.get_style_context().add_class("suggested")

        def do_save(_w):
            name = entry.get_text().strip()
            if not name or name == a["name"]:
                pop.popdown()
                return
            self._call_into("accounts.rename", {"id": a["id"], "name": name}, err, lambda _r: (pop.popdown(), self.refresh()))
        save.connect("clicked", do_save)
        entry.connect("activate", do_save)
        row.pack_start(save, False, False, 0)
        if a["id"] != "default":
            rm = Gtk.Button(label="Remove from xerm")
            state = {"armed": False}

            def do_remove(_w):
                if not state["armed"]:
                    state["armed"] = True
                    rm.set_label("Click again to confirm")
                    err.set_text("Its login and history stay on disk. xerm just stops using it.")
                    return
                self._call_into("accounts.remove", {"id": a["id"]}, err, lambda _r: (pop.popdown(), self.refresh()))
            rm.connect("clicked", do_remove)
            pop.connect("closed", lambda _p: (state.update(armed=False), rm.set_label("Remove from xerm"), err.set_text("")))
            row.pack_end(rm, False, False, 0)
        box.pack_start(row, False, False, 2)
        box.show_all()
        pop.add(box)
        return pop

    def _login(self, acct_id):
        self._bg("accounts.login", {"id": acct_id}, lambda res: self.on_terminal(res["tmux"]), timeout=45)

    def _add(self, _b):
        name = self.name.get_text().strip()
        if not name:
            return

        def added(res):
            self.name.set_text("")
            self.refresh()
            self._login(res["id"])
        self._bg("accounts.add", {"name": name}, added)
