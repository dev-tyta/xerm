import os

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango

from . import shell_logic as sl
from .board import label


class ShellDock(Gtk.Box):
    """A plain terminal for the folder you are working in (commits, scripts). One shell per folder, kept while you
    move between agents, with the project's virtual environment switched on. Nothing is started until it is opened,
    so it costs nothing while closed; shells are closed when more than four are open."""

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.cwd, self._order, self._terms = None, [], {}
        head = Gtk.Box(spacing=6)
        self.where = label("", "faint", ellipsize=True)
        head.pack_start(self.where, True, True, 0)
        close = Gtk.Button()
        close.set_image(Gtk.Image.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU))
        close.set_relief(Gtk.ReliefStyle.NONE)
        close.set_tooltip_text("Hide the terminal (it keeps running)")
        close.connect("clicked", lambda _b: self.hide())
        head.pack_end(close, False, False, 0)
        self.pack_start(head, False, False, 0)
        self.stack = Gtk.Stack()
        self.pack_start(self.stack, True, True, 0)

    def set_cwd(self, cwd):
        """Show (and start, if needed) the shell of this folder."""
        cwd = sl.start_dir(cwd)
        self.cwd = cwd
        self.where.set_text("Terminal · " + sl.title(cwd))
        if not self.get_visible():
            return  # only the open dock does any work
        if cwd not in self._terms:
            self._start(cwd)
        self.stack.set_visible_child_name(cwd)

    def _start(self, cwd):
        gi.require_version("Vte", "2.91")  # loaded on first use: keeps the window small until you open it
        from gi.repository import Vte
        term = Vte.Terminal()
        term.set_font(Pango.FontDescription("Ubuntu Sans Mono 10"))
        term.set_scrollback_lines(3000)
        from . import browser_store
        from .style import term_colors
        fg, bg, cur = (self._rgba(c) for c in term_colors(browser_store.settings()["theme"]))
        term.set_color_foreground(fg)
        term.set_color_background(bg)
        term.set_color_cursor(cur)
        term.set_mouse_autohide(True)
        from . import termkeys
        term.connect("key-press-event", lambda t, ev: termkeys.handle(t, ev))
        from . import openurl
        openurl.link_terminal(term)
        term.set_audible_bell(False)
        term.connect("child-exited", lambda _t, _s, c=cwd: self._exited(c))
        term.spawn_async(Vte.PtyFlags.DEFAULT, cwd, sl.shell_argv(), None, GLib.SpawnFlags.DEFAULT, None, None, -1, None, None)
        term.show()
        self.stack.add_named(term, cwd)
        self._terms[cwd] = term
        self._order.append(cwd)
        for old in sl.trim_order(self._order):
            self._drop(old)

    def _drop(self, cwd):
        t = self._terms.pop(cwd, None)
        if t is not None:
            self.stack.remove(t)
            t.destroy()
        if cwd in self._order:
            self._order.remove(cwd)

    def _exited(self, cwd):
        self._drop(cwd)  # `exit` closes that shell; opening the dock again starts a new one
        if cwd == self.cwd and self.get_visible():
            self.set_cwd(cwd)

    def focus_shell(self):
        t = self._terms.get(self.cwd)
        if t is not None:
            t.grab_focus()

    @staticmethod
    def _rgba(hexs):
        from gi.repository import Gdk
        c = Gdk.RGBA()
        c.parse(hexs)
        return c
