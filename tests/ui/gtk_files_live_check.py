"""Headless check: the file tree follows the disk (new, renamed and deleted files and folders, also inside opened folders),
and double-clicking a file opens it."""
import os, sys, tempfile, shutil
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui.files import FileBrowser

d = tempfile.mkdtemp()
os.makedirs(os.path.join(d, "sub")); open(os.path.join(d, "a.txt"), "w").write("a"); open(os.path.join(d, "sub", "inner.txt"), "w").write("i")
opened = []
fb = FileBrowser(opened.append)
win = Gtk.Window(); win.add(fb); win.show_all()
fb.set_root(d)
r = {}


def names(parent=None):
    out, it = [], fb.store.iter_children(parent)
    while it:
        out.append(fb.store[it][1] and os.path.basename(fb.store[it][1]))
        it = fb.store.iter_next(it)
    return out


def step1():
    r["initial"] = names() == ["sub", "a.txt"]
    sub_it = fb.store.get_iter_first()
    fb.tree.expand_row(fb.store.get_path(sub_it), False)
    r["sub_loaded"] = names(sub_it) == ["inner.txt"]
    open(os.path.join(d, "new.py"), "w").write("x")          # a file created at the top
    os.makedirs(os.path.join(d, "zdir"))                      # a folder
    open(os.path.join(d, "sub", "deep.md"), "w").write("y")   # a file created inside an opened folder
    GLib.timeout_add(1200, step2)
    return False


def step2():
    sub_it = fb.store.get_iter_first()
    r["new_file_appears"] = names() == ["sub", "zdir", "a.txt", "new.py"]
    r["new_file_in_open_folder"] = names(sub_it) == ["deep.md", "inner.txt"]
    r["subfolder_kept_open"] = fb.tree.row_expanded(fb.store.get_path(sub_it))
    os.remove(os.path.join(d, "a.txt"))
    os.rename(os.path.join(d, "new.py"), os.path.join(d, "renamed.py"))
    shutil.rmtree(os.path.join(d, "zdir"))
    GLib.timeout_add(1200, step3)
    return False


def step3():
    r["delete_rename_follow"] = names() == ["sub", "renamed.py"]
    # double click = row-activated on a file opens it; on a folder it only expands
    it = fb.store.iter_next(fb.store.get_iter_first())
    fb._activated(fb.tree, fb.store.get_path(it), None)
    r["double_click_opens"] = opened == [os.path.join(d, "renamed.py")]
    fb.set_root(None)
    r["watchers_released"] = not fb._mons
    ok = all(r.values())
    print("files ok=%s %s" % (ok, {k: v for k, v in r.items() if not v} or "all"), flush=True)
    Gtk.main_quit()
    return False


GLib.timeout_add(500, step1)
Gtk.main()
