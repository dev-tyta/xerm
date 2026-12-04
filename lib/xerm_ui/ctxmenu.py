"""Right-click menus for the whole window. One helper builds the menu; each page says what goes in it."""
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk


def copy_text(text):
    Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text or "", -1)


def _build(items):
    menu = Gtk.Menu()
    n = 0
    for it in items:
        if it is None:
            if n and not isinstance(menu.get_children()[-1], Gtk.SeparatorMenuItem):
                menu.append(Gtk.SeparatorMenuItem())
            continue
        mi = Gtk.MenuItem(label=it[0])
        mi.set_sensitive(it[2] if len(it) > 2 else True)
        mi.connect("activate", lambda _m, f=it[1]: f())
        menu.append(mi)
        n += 1
    kids = menu.get_children()
    if kids and isinstance(kids[-1], Gtk.SeparatorMenuItem):
        menu.remove(kids[-1])
    return menu, n


def popup_at(widget, items):
    """The same menu as a right-click, opened under a button (a More button), so every action is reachable without the right mouse button."""
    menu, n = _build(items)
    if not n:
        return False
    menu.show_all()
    menu.popup_at_widget(widget, Gdk.Gravity.SOUTH_EAST, Gdk.Gravity.NORTH_EAST, None)
    return True


def show(event, items):
    """items: (label, callback) / (label, callback, enabled) tuples, or None for a separator. Empty menus are not shown."""
    menu = Gtk.Menu()
    n = 0
    for it in items:
        if it is None:
            if n and not isinstance(menu.get_children()[-1], Gtk.SeparatorMenuItem):
                menu.append(Gtk.SeparatorMenuItem())
            continue
        label, fn = it[0], it[1]
        mi = Gtk.MenuItem(label=label)
        mi.set_sensitive(it[2] if len(it) > 2 else True)
        mi.connect("activate", lambda _m, f=fn: f())
        menu.append(mi)
        n += 1
    kids = menu.get_children()
    if kids and isinstance(kids[-1], Gtk.SeparatorMenuItem):
        menu.remove(kids[-1])
    if not n:
        return False
    menu.show_all()
    menu.popup_at_pointer(event)
    return True


def is_right_click(ev):
    return ev.type == Gdk.EventType.BUTTON_PRESS and ev.button == 3


def bind_listbox(lb, builder):
    """Right-click a row of a ListBox: select it and show builder(row)'s items."""
    def pressed(_w, ev):
        if not is_right_click(ev):
            return False
        row = lb.get_row_at_y(int(ev.y))
        if row is None:
            return False
        lb.select_row(row)
        return show(ev, builder(row))
    lb.connect("button-press-event", pressed)


def bind_tree(tree, builder):
    """Right-click a row of a TreeView: select it and show builder(path)'s items."""
    def pressed(_w, ev):
        if not is_right_click(ev):
            return False
        hit = tree.get_path_at_pos(int(ev.x), int(ev.y))
        if not hit:
            return False
        tree.set_cursor(hit[0])
        return show(ev, builder(hit[0]))
    tree.connect("button-press-event", pressed)
