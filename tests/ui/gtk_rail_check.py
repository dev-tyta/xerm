"""Headless check: the sidebar can hide and reorder pages, hide entirely, keeps Board, numbers shortcuts by what shows, and remembers."""
import os, sys, tempfile
os.environ["XERM_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import app as xa, browser_store as bs

a = xa.App("/tmp/xerm-none.sock")
r = {}


def go():
    a.register(None) if False else None
    a.do_activate()
    w = a.win
    r["all_shown_at_first"] = all(b.get_visible() for b in (w._rail_items[k] for k in w._rail_items))
    w._save_rail(rail_hidden=["tasks", "map", "board"], rail_order=["hub", "docs"])
    r["hidden_gone"] = not w._rail_items["tasks"].get_visible() and not w._rail_items["map"].get_visible()
    r["board_stays"] = w._rail_items["board"].get_visible()
    kids = w.rail.get_children()
    r["order_applied"] = kids.index(w._rail_items["hub"]) < kids.index(w._rail_items["docs"]) < kids.index(w._rail_items["board"])
    r["digits_follow_order"] = w._rail_shown[0] == "hub" and w._rail_shown[1] == "docs" and "tasks" not in w._rail_shown
    r["tooltip_renumbered"] = w.buttons["hub"].get_tooltip_text() == "Hub (1)"
    w.show_all()  # show_all must not bring hidden entries back
    r["stay_hidden_after_show_all"] = not w._rail_items["tasks"].get_visible()
    w.toggle_rail()
    r["rail_hidden"] = not w.rail.get_visible() and bs.settings()["rail_off"]
    w.toggle_rail()
    r["rail_back"] = w.rail.get_visible()
    r["saved"] = bs.settings()["rail_hidden"] == ["tasks", "map", "board"] and bs.settings()["rail_order"] == ["hub", "docs"]
    ok = all(r.values())
    print("rail ok=%s %s" % (ok, {k: v for k, v in r.items() if not v} or "all"), flush=True)
    a.quit()
    return False


GLib.timeout_add(500, go)
a.run([])
