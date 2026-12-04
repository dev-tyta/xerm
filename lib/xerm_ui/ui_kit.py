"""Pieces every page shares, so they look and behave the same everywhere: a segmented switch, an empty state that says what to do next."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

from .board import label


def segmented(items, on_change, active=None):
    """A row of mutually exclusive choices (segmented-controls.md). items: [(key, text)]. Returns (box, buttons by key); on_change(key) runs when the choice changes."""
    box = Gtk.Box()
    box.get_style_context().add_class("seg")
    buttons, group = {}, None
    for key, text in items:
        b = Gtk.RadioButton.new_from_widget(group)
        b.set_mode(False)
        b.set_label(text)
        b.get_style_context().add_class("segbtn")
        b.connect("toggled", lambda w, k=key: w.get_active() and on_change(k))
        group = group or b
        buttons[key] = b
        box.pack_start(b, False, False, 0)
    if active in buttons:
        buttons[active].set_active(True)
    return box, buttons


def empty_state(title, text, button=None, on_click=None):
    """What a page shows when it has nothing yet: say why and offer the next step (feedback.md, writing.md)."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    box.get_style_context().add_class("notice")
    if title:
        box.pack_start(label(title, "sect"), False, False, 0)
    t = label(text, "dim")
    t.set_line_wrap(True)
    t.set_max_width_chars(80)
    box.pack_start(t, False, False, 0)
    if button and on_click:
        b = Gtk.Button(label=button)
        b.get_style_context().add_class("suggested")
        b.set_halign(Gtk.Align.START)
        b.connect("clicked", lambda _b: on_click())
        box.pack_start(b, False, False, 0)
    return box


def ghost_more(tooltip, on_click):
    """The quiet ⋯ button at the end of a row; it opens the row's menu."""
    b = Gtk.Button.new_from_icon_name("view-more-symbolic", Gtk.IconSize.MENU)
    b.get_style_context().add_class("ghost")
    b.set_valign(Gtk.Align.CENTER)
    b.set_tooltip_text(tooltip)
    b.get_accessible().set_name(tooltip)
    b.connect("clicked", lambda w: on_click(w))
    return b


def icon_px(base):
    """An icon size that grows with the desktop's text size, so icons stay as readable as the words beside them (typography.md)."""
    from . import browser_theme as bt
    return int(round(base * bt.desktop_prefs()[3]))
