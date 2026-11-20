"""Headless check: a foreign window is placed inside an xerm tab body, follows its size, and is asked to close.
The 'call' is a small separate GTK program standing in for Chrome's app window."""
import ctypes, os, subprocess, sys, tempfile, textwrap, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import embed

CHILD = textwrap.dedent("""
    import gi; gi.require_version('Gtk','3.0'); gi.require_version('GdkX11','3.0')
    from gi.repository import Gtk, GLib
    w = Gtk.Window(); w.set_default_size(300, 200); w.connect('destroy', Gtk.main_quit); w.show_all()
    print(w.get_window().get_xid(), flush=True)
    GLib.timeout_add(15000, Gtk.main_quit); Gtk.main()
""")
p = subprocess.Popen([sys.executable, "-c", CHILD], stdout=subprocess.PIPE, text=True)
xid = int(p.stdout.readline())
win = Gtk.Window()
win.set_default_size(800, 500)
host = embed.EmbedHost()
win.add(host)
win.show_all()
r = {"available": embed.available()}


def parent_and_size(child):
    x = embed._lib()
    root, par, kids, n = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_void_p(), ctypes.c_uint()
    x.XQueryTree.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    x.XQueryTree(x.dpy, child, ctypes.byref(root), ctypes.byref(par), ctypes.byref(kids), ctypes.byref(n))
    return par.value


def go():
    host.attach(xid)
    r["inside"] = parent_and_size(xid) == host.get_window().get_xid()
    r["alive"] = embed.alive(xid)
    win.resize(500, 400)
    GLib.timeout_add(800, after_resize)
    return False


def after_resize():
    x = embed._lib()
    x.XGetGeometry.argtypes = [ctypes.c_void_p, ctypes.c_ulong] + [ctypes.c_void_p] * 7
    vals = [ctypes.c_ulong() if i in (0,) else ctypes.c_int() for i in range(7)]
    root = ctypes.c_ulong(); xx, yy = ctypes.c_int(), ctypes.c_int(); w, h, b, d = (ctypes.c_uint() for _ in range(4))
    x.XGetGeometry(x.dpy, xid, ctypes.byref(root), ctypes.byref(xx), ctypes.byref(yy), ctypes.byref(w), ctypes.byref(h), ctypes.byref(b), ctypes.byref(d))
    r["follows_size"] = abs(w.value - host.get_allocation().width) < 3 and w.value < 800
    host.close_child()
    GLib.timeout_add(1500, finish)
    return False


def finish():
    r["closed_politely"] = p.poll() is not None
    ok = r["available"] and r["inside"] and r["alive"] and r["follows_size"] and r["closed_politely"]
    print("embed ok=%s %s" % (ok, r), flush=True)
    p.kill()
    Gtk.main_quit()
    return False


GLib.timeout_add(1000, go)
GLib.timeout_add(30000, Gtk.main_quit)
Gtk.main()
