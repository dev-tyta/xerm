"""Names for screen readers (accessibility.md: every icon-only control needs a text label). GTK buttons that show only an icon are
named from their tooltip, and search fields from their placeholder, so the Orca screen reader says what they do."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk


def label_for(widget):
    """The name a control should have, or '' when it already has one or none can be found."""
    if isinstance(widget, Gtk.Button) and not isinstance(widget, (Gtk.RadioButton, Gtk.CheckButton)):
        if (widget.get_label() or "").strip():
            return ""
        return (widget.get_tooltip_text() or "").strip()
    if isinstance(widget, (Gtk.SearchEntry, Gtk.Entry)):
        return (widget.get_placeholder_text() or "").strip() if hasattr(widget, "get_placeholder_text") else ""
    return ""


def name_controls(root):
    """Walk a widget tree and name every unnamed icon-only button and search field. Returns how many were named."""
    n = 0
    stack = [root]
    while stack:
        w = stack.pop()
        name = label_for(w)
        if name:
            acc = w.get_accessible()
            if acc is not None and (acc.get_name() or "") != name:  # GTK names an icon button after its icon file; the tooltip says what it does
                acc.set_name(name)
                n += 1
        if isinstance(w, Gtk.Container):
            stack.extend(w.get_children())
    return n
