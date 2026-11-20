"""Hold another program's window inside an xerm tab (X11 only), so a call in Chrome's app window feels like part of
xerm. The web engine inside xerm has no WebRTC; Chrome does, so the call runs in Chrome and its window is placed
into the tab. Nothing here needs GTK except EmbedHost."""
import ctypes
import re
import subprocess
import time

_x = None


class _ClientMessage(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int), ("display", ctypes.c_void_p),
                ("window", ctypes.c_ulong), ("message_type", ctypes.c_ulong), ("format", ctypes.c_int), ("data", ctypes.c_long * 5)]


class _Event(ctypes.Union):
    _fields_ = [("client", _ClientMessage), ("pad", ctypes.c_long * 24)]


_HANDLER = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)


def _ignore(_d, _e):
    return 0  # a window that vanished must not kill xerm (Xlib's default handler exits the process)


_keep = _HANDLER(_ignore)


def _lib():
    global _x
    if _x is None:
        lib = ctypes.CDLL("libX11.so.6")
        lib.XOpenDisplay.restype = ctypes.c_void_p
        lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        for fn in ("XReparentWindow",):
            getattr(lib, fn).argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_int, ctypes.c_int]
        lib.XMoveResizeWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
        lib.XMapWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        lib.XSetInputFocus.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        lib.XInternAtom.restype = ctypes.c_ulong
        lib.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        lib.XSendEvent.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_long, ctypes.c_void_p]
        lib.XDefaultRootWindow.restype = ctypes.c_ulong
        lib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        lib.XFlush.argtypes = [ctypes.c_void_p]
        lib.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.XSetErrorHandler.argtypes = [_HANDLER]
        lib.XSetErrorHandler(_keep)
        lib.dpy = lib.XOpenDisplay(None)
        if not lib.dpy:
            raise OSError("cannot open the X display")
        _x = lib
    return _x


def available():
    try:
        _lib()
        return True
    except Exception:  # no X11 library or no X display (Wayland): calls stay in a separate Chrome window
        return False


def client_windows():
    """{window id: WM_CLASS text} of the windows the window manager lists."""
    out = subprocess.run(["xprop", "-root", "_NET_CLIENT_LIST"], capture_output=True, text=True, timeout=5).stdout
    ids = [int(h, 16) for h in re.findall(r"0x[0-9a-fA-F]+", out)]
    res = {}
    for w in ids:
        cls = subprocess.run(["xprop", "-id", hex(w), "WM_CLASS"], capture_output=True, text=True, timeout=5).stdout
        res[w] = cls.split("=", 1)[-1].strip().lower()
    return res


def new_window(before, match="chrome"):
    """The window that appeared since `before` (a client_windows() result) and looks like `match`, or 0."""
    for w, cls in client_windows().items():
        if w not in before and match in cls:
            return w
    return 0


def reparent(child, parent, w, h):
    x = _lib()
    x.XUnmapWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    x.XUnmapWindow(x.dpy, child)  # withdrawn first, so the window manager lets go of it (it takes it back otherwise)
    x.XSync(x.dpy, 0)
    time.sleep(0.15)
    x.XReparentWindow(x.dpy, child, parent, 0, 0)
    x.XMoveResizeWindow(x.dpy, child, 0, 0, max(1, w), max(1, h))
    x.XMapWindow(x.dpy, child)
    x.XSync(x.dpy, 0)


def resize(child, w, h):
    x = _lib()
    x.XMoveResizeWindow(x.dpy, child, 0, 0, max(1, w), max(1, h))
    x.XFlush(x.dpy)


def focus(child):
    x = _lib()
    x.XSetInputFocus(x.dpy, child, 2, 0)  # RevertToParent, CurrentTime
    x.XFlush(x.dpy)


def close(child):
    """Ask the program to close its window the polite way (WM_DELETE_WINDOW), like the close button does."""
    x = _lib()
    ev = _Event()
    ev.client.type, ev.client.window, ev.client.format = 33, child, 32  # ClientMessage
    ev.client.message_type = x.XInternAtom(x.dpy, b"WM_PROTOCOLS", 0)
    ev.client.data[0] = x.XInternAtom(x.dpy, b"WM_DELETE_WINDOW", 0)
    ev.client.data[1] = int(time.time()) & 0x7FFFFFFF
    x.XSendEvent(x.dpy, child, 0, 0, ctypes.byref(ev))
    x.XFlush(x.dpy)


def alive(child):
    x = _lib()
    x.XGetWindowAttributes.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p]
    buf = ctypes.create_string_buffer(256)
    return bool(x.XGetWindowAttributes(x.dpy, child, buf))


class EmbedHost:
    """A tab body that holds a foreign window. Built lazily so embed.py loads without GTK in tests."""

    def __new__(cls):
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("GdkX11", "3.0")
        from gi.repository import Gtk

        class Host(Gtk.EventBox):
            def __init__(self):
                super().__init__()
                self.child = 0
                self.set_can_focus(True)
                self.connect("size-allocate", lambda _w, a: self.child and resize(self.child, a.width, a.height))
                self.connect("button-press-event", lambda *_a: (self.child and focus(self.child), False)[1])
                self.connect("focus-in-event", lambda *_a: (self.child and focus(self.child), False)[1])

            def attach(self, xid):
                """Place the window `xid` inside this widget. Needs the widget on screen (realized)."""
                self.realize()
                a = self.get_allocation()
                reparent(xid, self.get_window().get_xid(), a.width, a.height)
                self.child = xid

            def close_child(self):
                if self.child:
                    close(self.child)
                    self.child = 0

        return Host()
