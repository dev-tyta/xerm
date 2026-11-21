"""The one page header every xerm page uses: a title, a one-line summary under it, optional actions on the right, a hairline beneath."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Pango


def page_header(title, sub=None, actions=()):
    """Returns (box, title_label, sub_label). `title` and `sub` are text or ready labels; `actions` are widgets packed to the right."""
    def lab(x, css):
        if isinstance(x, Gtk.Label):
            return x
        l = Gtk.Label(label=x or "", xalign=0.0)
        l.get_style_context().add_class(css)
        l.set_ellipsize(Pango.EllipsizeMode.END)
        return l
    t, s = lab(title, "title"), lab(sub, "subtitle")
    for l, css in ((t, "title"), (s, "subtitle")):
        if not l.get_style_context().has_class(css):
            l.get_style_context().add_class(css)
    box = Gtk.Box(spacing=8)
    box.get_style_context().add_class("pagehead")
    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    col.pack_start(t, False, False, 0)
    col.pack_start(s, False, False, 0)
    box.pack_start(col, True, True, 0)
    for a in actions:
        a.set_valign(Gtk.Align.CENTER)
        box.pack_end(a, False, False, 4)
    return box, t, s
