"""Headless check with REAL mouse events (X test extension): dragging a sidebar icon onto another position reorders the sidebar."""
import os, sys, tempfile, time
os.environ["XERM_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
try:
    from Xlib import X, display
    from Xlib.ext import xtest
except ImportError:
    print("rail-drag ok=True skipped (python-xlib missing)")
    sys.exit(0)
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib
from xerm_ui import app as xa, browser_store as bs

a = xa.App("/tmp/xerm-none.sock")
dpy = display.Display()


def move(x, y):
    xtest.fake_input(dpy, X.MotionNotify, x=x, y=y); dpy.sync()


def btn(down):
    xtest.fake_input(dpy, X.ButtonPress if down else X.ButtonRelease, 1); dpy.sync()


def pump(n=60):
    for _ in range(n):
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.01)


def center(w):
    x, y = w.translate_coordinates(a.win, 0, 0)
    ox, oy = a.win.get_window().get_origin()[1:]
    al = w.get_allocation()
    return ox + x + al.width // 2, oy + y + al.height // 2


def go():
    a.do_activate()
    w = a.win
    w.move(0, 0)
    pump(80)
    before = list(w._rail_shown)
    sx, sy = center(w._rail_items["tools"])
    tx, ty = center(w._rail_items["agent"])
    move(sx, sy); pump(5); btn(True); pump(5)
    for i in range(1, 21):
        move(sx + (tx - sx) * i // 20, sy + (ty + 12 - sy) * i // 20); pump(3)
    pump(10); btn(False); pump(60)
    after = list(w._rail_shown)
    ok = before.index("tools") > before.index("agent") and after.index("tools") <= after.index("agent") + 1 and after != before and bs.settings()["rail_order"][:len(after)] == after
    print("rail-drag ok=%s %s -> %s" % (ok, before[:4], after[:4]), flush=True)
    a.quit()
    return False


GLib.timeout_add(800, go)
a.run([])
