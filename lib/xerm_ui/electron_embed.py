"""The Chromium browser inside the xerm window (X11): Electron runs as its own process with no frame and reports its window id;
a Gtk.Socket on the Browser page takes that window over. Where that cannot work (Wayland, no Electron) the caller opens the
separate window instead."""
import ctypes
import subprocess
import threading

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import electron_browser as eb  # noqa: E402


def supported():
    """True on an X11 session with Electron installed."""
    try:
        gi.require_version("GdkX11", "3.0")
        from gi.repository import Gdk, GdkX11
        return eb.app_dir() is not None and isinstance(Gdk.Display.get_default(), GdkX11.X11Display)
    except (ValueError, ImportError):
        return False


class ElectronEmbed(Gtk.Stack):
    """Page 'view' is the embedded browser; page 'down' says it stopped and offers a restart."""

    def __init__(self):
        super().__init__()
        self.proc = None
        self.socket = Gtk.Socket()
        self.socket.connect("plug-removed", lambda _s: True)  # keep the socket for the next plug
        self.socket.connect("size-allocate", lambda _s, a: self._fit(a.width, a.height))
        self.add_named(self.socket, "view")
        down = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.msg = Gtk.Label(label="The browser stopped.")
        self.msg.get_style_context().add_class("dim")
        btn = Gtk.Button(label="Restart Browser")
        btn.connect("clicked", lambda _b: self.start())
        down.pack_start(self.msg, False, False, 0)
        down.pack_start(btn, False, False, 0)
        self.add_named(down, "down")
        self.show_all()
        self.set_visible_child_name("view")

    # Keyboard focus. A window moved into another application's window never gets X input focus by itself, so keys would
    # still go to the xerm window. Pressing the mouse over the browser, or coming back to the xerm window while the browser
    # is showing, hands the focus to it (X11: XSetInputFocus; there is no XEmbed support in Chromium to do this for us).
    def _x(self):
        if not hasattr(self, "_xlib"):
            try:
                self._xlib = ctypes.CDLL("libX11.so.6")
                self._xlib.XOpenDisplay.restype = ctypes.c_void_p
                self._xdpy = self._xlib.XOpenDisplay(None)
            except OSError:
                self._xlib, self._xdpy = None, None
        return self._xlib, self._xdpy

    def _fit(self, w, h):
        """Chromium is not an XEmbed client, so the socket does not size its window: do it on every resize."""
        lib, dpy = self._x()
        xid = getattr(self, "xid", 0)
        if lib and dpy and xid and w > 1 and h > 1:
            lib.XMoveResizeWindow(ctypes.c_void_p(dpy), ctypes.c_ulong(xid), 0, 0, ctypes.c_uint(w), ctypes.c_uint(h))
            lib.XFlush(ctypes.c_void_p(dpy))

    def focus_browser(self):
        lib, dpy = self._x()
        xid = getattr(self, "xid", 0)
        if lib and dpy and xid:
            lib.XSetInputFocus(ctypes.c_void_p(dpy), ctypes.c_ulong(xid), 2, 0)
            lib.XFlush(ctypes.c_void_p(dpy))

    def _pointer_pressed_inside(self):
        """True on the moment the left button goes down over the browser area."""
        lib, dpy = self._x()
        win = self.socket.get_window()
        if not (lib and dpy and win):
            return False
        root, child = ctypes.c_ulong(), ctypes.c_ulong()
        rx, ry, wx, wy, mask = ctypes.c_int(), ctypes.c_int(), ctypes.c_int(), ctypes.c_int(), ctypes.c_uint()
        screen_root = lib.XDefaultRootWindow(ctypes.c_void_p(dpy))
        lib.XQueryPointer(ctypes.c_void_p(dpy), ctypes.c_ulong(screen_root), ctypes.byref(root), ctypes.byref(child), ctypes.byref(rx), ctypes.byref(ry), ctypes.byref(wx), ctypes.byref(wy), ctypes.byref(mask))
        down = bool(mask.value & 0x100)
        _ok, ox, oy = win.get_origin()
        a = self.socket.get_allocation()
        inside = ox <= rx.value < ox + a.width and oy <= ry.value < oy + a.height
        pressed = down and not getattr(self, "_was_down", False)
        self._was_down = down
        if pressed and not inside:
            self._focus_window()  # a click on the rest of the xerm window takes the keyboard back
        return pressed and inside

    def _focus_window(self):
        lib, dpy = self._x()
        top = self.get_toplevel().get_window()
        if lib and dpy and top and hasattr(top, "get_xid"):
            lib.XSetInputFocus(ctypes.c_void_p(dpy), ctypes.c_ulong(top.get_xid()), 2, 0)
            lib.XFlush(ctypes.c_void_p(dpy))

    def _watch(self):
        if not self.get_mapped():
            self._tick = None
            return False
        if self._pointer_pressed_inside():
            self.focus_browser()
        return True

    def do_map(self):
        Gtk.Stack.do_map(self)
        if getattr(self, "_tick", None) is None:
            self._tick = GLib.timeout_add(90, self._watch)
        top = self.get_toplevel()
        if isinstance(top, Gtk.Window) and not getattr(self, "_act_id", 0):
            self._act_id = top.connect("notify::is-active", lambda w, _p: w.is_active() and self.get_mapped() and self.get_visible_child_name() == "view" and self.focus_browser())

    def do_unmap(self):
        Gtk.Stack.do_unmap(self)
        self._focus_window()  # leaving the Browser page: keys belong to the xerm window again

    @staticmethod
    def _log():
        """The browser's errors go to a small log next to the daemon socket, for when something misbehaves."""
        import os
        try:
            return open(os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "xerm-browser.log"), "w")
        except OSError:
            return subprocess.DEVNULL

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, urls=()):
        """Start the browser (or, when it is running, hand it addresses to open as tabs)."""
        if self.running():
            if urls:
                eb.launch(urls)  # the running instance takes the addresses (single instance)
            return
        cmd = eb.command(urls, embed=True)
        if cmd is None:
            self._down("Electron is not installed.")
            return
        self.set_visible_child_name("view")
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=self._log(), stdin=subprocess.PIPE, text=True, env=eb.environment())
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()

    def _read(self, proc):
        for line in proc.stdout:
            if line.startswith("XERM-XID "):
                try:
                    GLib.idle_add(self._plug, proc, int(line.split()[1]))
                except ValueError:
                    pass
        proc.wait()
        GLib.idle_add(self._exited, proc)

    def _plug(self, proc, xid):
        if proc is not self.proc:
            return False
        if not self.socket.get_realized():
            self.socket.realize()
        self.xid = xid
        self.socket.add_id(xid)
        a = self.socket.get_allocation()
        self._fit(a.width, a.height)
        try:
            proc.stdin.write("embedded\n")
            proc.stdin.flush()
        except (OSError, ValueError):
            pass
        return False

    def _exited(self, proc):
        if proc is self.proc:
            self._down("The browser stopped.")
        return False

    def _down(self, text):
        self.msg.set_text(text)
        self.set_visible_child_name("down")

    def send_theme(self, name):
        """Re-colour the running browser's chrome in a xerm theme."""
        import json
        from . import browser_theme as bt
        if self.running():
            try:
                self.proc.stdin.write("theme " + json.dumps(bt.get(name)) + "\n")
                self.proc.stdin.flush()
            except (OSError, ValueError):
                pass

    def stop(self):
        if self.running():
            self.proc.terminate()
