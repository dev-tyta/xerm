"""Headless check: the sidebar can hide and reorder pages, hide entirely, keeps Board, numbers shortcuts by what shows, and remembers."""
import os, sys, tempfile, time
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
    r["board_button_really_shown"] = w.buttons["board"].get_visible() and w.buttons["board"].get_allocated_height() > 20 and w.buttons["board"].get_mapped()
    gear = [c for c in w.rail.get_children() if c not in w._rail_items.values() and not isinstance(c, Gtk.Separator)]
    r["settings_button_shown"] = len(gear) == 1 and gear[0].get_visible() and gear[0].get_mapped()
    r["double_click_usable"] = Gtk.Settings.get_default().get_property("gtk-double-click-time") >= 400
    r["all_shown_at_first"] = all(b.get_visible() for b in (w._rail_items[k] for k in w._rail_items))
    w._save_rail(rail_hidden=["tasks", "map", "board"], rail_order=["tools", "docs"])
    r["hidden_gone"] = not w._rail_items["tasks"].get_visible() and not w._rail_items["map"].get_visible()
    r["board_stays"] = w._rail_items["board"].get_visible()
    kids = w.rail.get_children()
    r["order_applied"] = kids.index(w._rail_items["tools"]) < kids.index(w._rail_items["docs"]) < kids.index(w._rail_items["board"])
    r["digits_follow_order"] = w._rail_shown[0] == "tools" and w._rail_shown[1] == "docs" and "tasks" not in w._rail_shown
    r["tooltip_renumbered"] = w.buttons["tools"].get_tooltip_text() == "Tools (1)"
    # drag and drop: dropping Hub's icon below Docs' middle puts it after Docs
    for _ in range(60):
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.01)  # let the new order be laid out: a drop is placed by where the icons are
    docs_a = w._rail_items["docs"].get_allocation()
    w._rail_dropped("tools", docs_a.y + docs_a.height + 2)
    r["drop_reorders"] = w._rail_shown.index("tools") > w._rail_shown.index("docs") and bs.settings()["rail_order"][:2] == ["docs", "tools"]
    r["drop_marker_clears"] = not w._rail_items["tools"].get_style_context().has_class("rail-drop-above")
    r["drag_sources_set"] = all(b.drag_source_get_target_list() is not None for b in w.buttons.values())
    w._save_rail(rail_order=["tools", "docs"])
    w.show_all()  # show_all must not bring hidden entries back
    r["stay_hidden_after_show_all"] = not w._rail_items["tasks"].get_visible()
    w.toggle_rail()
    r["rail_hidden"] = not w.rail.get_visible() and bs.settings()["rail_off"]
    w.toggle_rail()
    r["rail_back"] = w.rail.get_visible()
    r["saved"] = bs.settings()["rail_hidden"] == ["tasks", "map", "board"] and bs.settings()["rail_order"] == ["tools", "docs"]
    ok = all(r.values())
    print("rail ok=%s %s" % (ok, {k: v for k, v in r.items() if not v} or "all"), flush=True)
    a.quit()
    return False


GLib.timeout_add(500, go)
a.run([])
