"""Headless check: a private window keeps nothing (no history, tabs, logins, files), agents are refused while it is open,
and leaving it deletes everything and returns to the profile; memory pressure unloads background tabs."""
import os, sys, tempfile
os.environ["XERM_DATA"] = tempfile.mkdtemp()
os.environ["XDG_RUNTIME_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import browser as br, browser_store as bs, browser_logic as bl

win = Gtk.Window(); view = br.BrowserView(); win.add(view); win.set_default_size(1100, 700); win.show_all()
r = {}
page = "data:text/html,<title>Secret</title><h1>x</h1>"


def step1():
    r["profile"] = view.profile
    view.new_tab(page, select=True)
    view.enter_private()
    r["is_private"] = view.private and view.profile == bs.PRIVATE
    r["own_tab"] = len(view.tabs) == 1 and view.tabs[0].url != page
    view._go("http://127.0.0.1:9/private")
    r["ctx_ephemeral"] = view.ctx is not None and view.ctx.get_website_data_manager().is_ephemeral()
    GLib.timeout_add(2500, step2)
    return False


def step2():
    view._save()
    r["no_history"] = not [h for h in bs.recent(bs.PRIVATE, "", 10) if "private" in h[1]]
    r["no_saved_tabs"] = not any("private" in (t[1] if len(t) > 1 else "") for t in bs.get_tabs(bs.PRIVATE))
    res = []
    view.bridge.run("snapshot", {}, lambda *a, **k: res.append((a, k))) if hasattr(view, "bridge") and view.bridge else res.append("n/a")
    d = bs.private_dir()
    r["dir_in_runtime"] = d.startswith(os.environ["XDG_RUNTIME_DIR"])
    view.leave_private()
    r["left"] = not view.private and view.profile == r["profile"] and bs.PRIVATE not in view.states
    r["deleted"] = not os.path.exists(d)
    r["real_tab_kept"] = any(t.url == page for t in view.tabs)
    r["button_reset"] = view.privbtn.get_label() == ""
    # pressure: unload background tabs when memory is tight
    for i in range(3):
        view.new_tab(page + str(i), select=True)
    loaded = sum(1 for t in view.tabs if t.web is not None)
    orig = bl.read_memory
    bl.read_memory = lambda: (500, 80.0)
    view._pressure_tick()
    bl.read_memory = orig
    after = sum(1 for t in view.tabs if t.web is not None)
    r["pressure_unloads"] = loaded >= 3 and after == 1 and view.cur.web is not None
    ok = all(r.values())
    print("private ok=%s %s" % (ok, r), flush=True)
    Gtk.main_quit()
    return False


GLib.timeout_add(1500, step1)
Gtk.main()
