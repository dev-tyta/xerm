"""The xerm logo for the window and the pages xerm draws. The artwork is in logo_art.py (generated from docs/logo/kit)."""
import base64

from . import logo_art as art


def svg(which, scheme="dark"):
    """SVG text: which is mark, lockup (mark and wordmark) or icon (the small-size app icon); scheme is dark or light
    (the logo for dark backgrounds, or for light ones)."""
    light = scheme == "light"
    return {"mark": art.MARK_LIGHT if light else art.MARK_DARK, "lockup": art.LOCKUP_LIGHT if light else art.LOCKUP_DARK, "icon": art.ICON}[which]


def data_uri(which, scheme="dark"):
    return "data:image/svg+xml;base64," + base64.b64encode(svg(which, scheme).encode()).decode()


def pixbuf(which, height, scheme="dark"):
    """The logo as a GdkPixbuf `height` pixels tall, or None when SVG pictures cannot be loaded here."""
    try:
        import gi
        from gi.repository import GdkPixbuf, Gio, GLib
        data = svg(which, scheme).encode()
        # the artwork is square (mark, icon) or wider (lockup): ask for the height and keep the proportions
        probe = GdkPixbuf.Pixbuf.new_from_stream(Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data)), None)
        width = max(1, round(probe.get_width() * height / probe.get_height()))
        return GdkPixbuf.Pixbuf.new_from_stream_at_scale(Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data)), width, height, True, None)
    except Exception:
        return None
