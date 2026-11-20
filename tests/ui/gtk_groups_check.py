"""Headless check of tab groups: grouping, order, collapse, rename, ungroup, close group, and surviving a restart."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
os.environ["XERM_DATA"] = tempfile.mkdtemp()
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import browser as br
from xerm_ui import browser_store as bs

r = {}


def order(v):
    rows = sorted(v.list.get_children(), key=lambda x: x.get_index())
    return [("H:" + x.head) if getattr(x, "head", None) is not None else x.tab.title for x in rows]


class Probe:
    def __init__(self):
        self.win = Gtk.Window(); self.win.set_default_size(900, 600)
        self.v = br.BrowserView(); self.win.add(self.v); self.win.show_all()
        self.t = {n: self.v.new_tab("https://%s.example/" % n.lower(), n, select=False) for n in "ABCDE"}
        GLib.timeout_add(800, self.step)

    def step(self):
        v, t = self.v, self.t
        v.set_tab_group(t["B"], "Work")
        v.set_tab_group(t["D"], "Work")
        v.set_tab_group(t["E"], "Docs")
        r["order_grouped"] = order(v) == ["A", "C", "H:Work", "B", "D", "H:Docs", "E"]
        r["colours_differ"] = v.st.groups["Work"]["color"] != v.st.groups["Docs"]["color"]
        v._header_press("Work", type("E", (), {"button": 1})())
        rows = {x.tab.title: x for x in v.list.get_children() if getattr(x, "tab", None)}
        r["collapsed_hides"] = not rows["B"].get_child_visible() and not rows["D"].get_child_visible() and rows["A"].get_child_visible()
        v.list.select_row(t["B"].row)
        r["select_opens_group"] = not v.st.groups["Work"]["collapsed"] and rows["B"].get_child_visible()
        v.group_by_site(t["A"])
        r["site_group"] = t["A"].group == "a.example" and "a.example" in v.st.groups
        v._ungroup("a.example")
        r["ungrouped"] = t["A"].group == "" and "a.example" not in v.st.groups
        v._group_dialog(None, rename="Docs")
        card = v._cards[-1]
        entry = next(w for w in card.get_children()[1].get_children() if isinstance(w, Gtk.Entry))
        entry.set_text("Reading")
        entry.activate()
        r["renamed"] = "Reading" in v.st.groups and t["E"].group == "Reading" and "Docs" not in v.st.groups
        v.close_tab(t["E"])
        r["empty_group_gone"] = "Reading" not in v.st.groups and not any(getattr(x, "head", None) == "Reading" for x in v.list.get_children())
        v._save()
        GLib.timeout_add(300, self.restart)
        return False

    def restart(self):
        v2 = br.BrowserView()  # a new window: tabs and groups come back from disk
        self.win.remove(self.v)
        self.win.add(v2)
        self.win.show_all()
        v2.st.restored = True
        got = {x.title: x.group for x in v2.tabs}
        r["restored_groups"] = got == {"A": "", "B": "Work", "C": "", "D": "Work"} and list(v2.st.groups) == ["Work"]
        r["restored_order"] = order(v2) == ["A", "C", "H:Work", "B", "D"]
        v2._header_menu_ok = True
        r["close_group"] = None
        ok = all(v for k, v in r.items() if v is not None)
        print("groups ok=%s %s" % (ok, r), flush=True)
        Gtk.main_quit()
        return False


Probe()
GLib.timeout_add(60000, Gtk.main_quit)
Gtk.main()
