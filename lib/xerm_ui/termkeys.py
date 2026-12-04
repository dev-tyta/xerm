"""Copy and paste keys for the embedded terminals, so Ctrl+C and Ctrl+V behave the way they do everywhere else without
breaking the terminal: Ctrl+C still interrupts when nothing is selected, and Ctrl+V still reaches an agent that wants
to read a pasted image."""
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk


def clipboard_kind(cb=None):
    """"image", "text" or "" for what the system clipboard holds (an image wins: it is what an agent pastes with Ctrl+V)."""
    cb = cb or Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    if cb.wait_is_image_available():
        return "image"
    if cb.wait_is_uris_available():  # files copied in a file manager: paste their paths
        return "files"
    return "text" if cb.wait_is_text_available() else ""


def handle(term, ev, kind=clipboard_kind, paste_files=None):
    """True when the key was a copy or paste and is done; False to let the terminal have it."""
    ctrl = bool(ev.state & Gdk.ModifierType.CONTROL_MASK)
    shift = bool(ev.state & Gdk.ModifierType.SHIFT_MASK)
    alt = bool(ev.state & Gdk.ModifierType.MOD1_MASK)
    if not ctrl or alt:
        return False
    key = Gdk.keyval_name(Gdk.keyval_to_lower(ev.keyval)) or ""
    if key == "c" and (shift or term.get_has_selection()):
        if term.get_has_selection():
            term.copy_clipboard_format(0) if hasattr(term, "copy_clipboard_format") else term.copy_clipboard()
            term.unselect_all()
        return True
    if key == "v":
        if shift:
            term.paste_clipboard()
            return True
        k = kind()
        if k == "files" and paste_files:
            paste_files()
            return True
        if k == "text":  # plain Ctrl+V pastes text; with an image on the clipboard the key goes to the agent
            term.paste_clipboard()
            return True
    return False
