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
        self.usage, self._accounts = {}, []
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

    def _bg(self, op, args, done):
        def work():
            try:
                res, err = self.client.call(op, args), ""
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
        u = reply.get("account_usage") or {}
        if u != self.usage:
            self.usage = u
            if self._accounts:
                self._render(self._accounts)

    def refresh(self):
        self._bg("accounts.list", None, self._render)

    def _render(self, accounts):
        self._accounts = accounts or []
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
            ub = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, valign=Gtk.Align.CENTER)
            ub.pack_start(ul, False, False, 0)
            ub.pack_start(bar, False, False, 0)
            row.pack_start(info, True, True, 0)
            row.pack_start(ub, False, False, 14)
            more = Gtk.MenuButton(label="Edit")
            menu = Gtk.Menu()
            ren = Gtk.MenuItem(label="Rename\u2026")
            ren.connect("activate", lambda _i, a=a: self._rename(a))
            menu.append(ren)
            if a["id"] != "default":
                rem = Gtk.MenuItem(label="Remove from xerm\u2026")
                rem.connect("activate", lambda _i, a=a: self._remove(a))
                menu.append(rem)
            menu.show_all()
            more.set_popup(menu)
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

    def _rename(self, a):
        dlg = Gtk.Dialog(title="Rename account", transient_for=self.get_toplevel(), modal=True)
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Rename", Gtk.ResponseType.OK)
        entry = Gtk.Entry(text=a["name"])
        entry.set_activates_default(True)
        dlg.get_content_area().pack_start(entry, True, True, 12)
        dlg.set_default_response(Gtk.ResponseType.OK)
        dlg.show_all()
        if dlg.run() == Gtk.ResponseType.OK and entry.get_text().strip():
            self._bg("accounts.rename", {"id": a["id"], "name": entry.get_text().strip()}, lambda _r: self.refresh())
        dlg.destroy()

    def _remove(self, a):
        m = Gtk.MessageDialog(transient_for=self.get_toplevel(), modal=True, message_type=Gtk.MessageType.QUESTION,
                              buttons=Gtk.ButtonsType.NONE, text="Remove \u201c%s\u201d from xerm?" % a["name"])
        m.format_secondary_text("Its login and conversation history stay on disk. xerm just stops listing and using it.")
        m.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Remove", Gtk.ResponseType.OK)
        if m.run() == Gtk.ResponseType.OK:
            self._bg("accounts.remove", {"id": a["id"]}, lambda _r: self.refresh())
        m.destroy()

    def _login(self, acct_id):
        self._bg("accounts.login", {"id": acct_id}, lambda res: self.on_terminal(res["tmux"]))

    def _add(self, _b):
        name = self.name.get_text().strip()
        if not name:
            return

        def added(res):
            self.name.set_text("")
            self.refresh()
            self._login(res["id"])
        self._bg("accounts.add", {"name": name}, added)
