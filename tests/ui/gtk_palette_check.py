"""Headless check: the palette lists actions, filters as you type, runs the chosen one, and offers an address as a page to open."""
import os, sys, tempfile
os.environ["XERM_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui.palette import Palette

ran = []
items = [{"title": "Go to Board", "hint": "page", "run": lambda: ran.append("board")}, {"title": "Theme: Daylight", "hint": "appearance", "run": lambda: ran.append("daylight")},
         {"title": "Tab: Figma", "hint": "https://figma.com", "run": lambda: ran.append("figma")}]
win = Gtk.Window(); win.show_all()
r = {}
p = Palette(win, items, lambda u: ran.append("url:" + u))
r["lists_all"] = len(p.list.get_children()) == 3
p.entry.set_text("figm"); p._fill()
r["filters"] = [x.item["title"] for x in p.list.get_children()] == ["Tab: Figma"]
p.entry.set_text("example.com"); p._fill()
r["address_first"] = p.list.get_children()[0].item["title"] == "Open example.com in the browser"
p.entry.set_text("theme"); p._fill()
p._run()


def done():
    r["ran_chosen"] = ran == ["daylight"]
    r["closed"] = not p.get_visible() or p.get_window() is None
    ok = all(r.values())
    print("palette ok=%s %s" % (ok, r), flush=True)
    Gtk.main_quit()
    return False


GLib.timeout_add(500, done)
Gtk.main()
