"""Headless check: hidden files can be shown, replace-all works and undoes in one step, a renamed file's tab follows it, search opens at a line."""
import os
import sys
import tempfile
import time

os.environ["XERM_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui.docs_page import DocsView

d = tempfile.mkdtemp()
open(os.path.join(d, "a.txt"), "w").write("hello needle\nsecond needle\nthird\n")
open(os.path.join(d, ".env"), "w").write("X=1\n")


def pump(sec=0.4):
    end = time.time() + sec
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration()
        time.sleep(0.02)


v = DocsView()
win = Gtk.Window()
win.set_default_size(1000, 700)
win.add(v)
win.show_all()
v.open(d)
pump()


def names():
    return [r[0] for r in v.files.store]


hidden_off = not any(".env" in n for n in names())
v._set_hidden(True)
pump()
hidden_on = any(".env" in n for n in names())

path = os.path.join(d, "a.txt")
v.open(path, 2)
pump()
tab = v.tabs[os.path.realpath(path)]
sel = tab.buf.get_selection_bounds()
jump_ok = bool(sel) and tab.buf.get_text(sel[0], sel[1], False) == "second needle"
tab.entry.set_text("needle")
pump()
tab.rep_entry.set_text("pin")
tab._replace(True)
text = tab.buf.get_text(tab.buf.get_start_iter(), tab.buf.get_end_iter(), False)
replace_ok = text.count("pin") == 2 and "needle" not in text
tab.buf.undo() if hasattr(tab.buf, "undo") else None
undone = "needle" in tab.buf.get_text(tab.buf.get_start_iter(), tab.buf.get_end_iter(), False)

new = os.path.join(d, "b.txt")
os.rename(path, new)
v._file_moved(os.path.realpath(path), os.path.realpath(new))
moved_ok = os.path.realpath(new) in v.tabs and tab.path == os.path.realpath(new) and tab.head_label.get_text() == "b.txt"
d2 = tempfile.mkdtemp()
open(os.path.join(d2, "doc.md"), "w").write("# Heading\ntext\n## Sub\n")
v.add_folder(d2)
pump()
multi_ok = len(v.files.store) == 2 and v.files.title.get_text() == "2 FOLDERS"
v.open(os.path.join(d2, "doc.md"))
pump()
mt = v.tabs[os.path.realpath(os.path.join(d2, "doc.md"))]
sym_ok = [i["hint"] for i in mt.outline_items()] == ["line 1", "line 3"]
v.remove_folder(os.path.realpath(d2))
pump()
single_back = len(v._roots()) == 1
second = os.path.join(d, ".env")
v.open(second)
pump()
t2 = v.tabs[os.path.realpath(second)]
v.move_to_other_side(t2)
pump()
split_ok = t2.get_parent() is v.book2 and v.book2.get_visible()
v.close(t2, ask=False)
pump()
split_back = not v.book2.get_visible()
ok = split_ok and split_back and multi_ok and sym_ok and single_back and hidden_off and hidden_on and jump_ok and replace_ok and undone and moved_ok
print("docs-tools ok=%s split=%s/%s multi=%s symbols=%s back=%s hidden=%s/%s jump=%s replace=%s undo=%s moved=%s" % (ok, split_ok, split_back, multi_ok, sym_ok, single_back, hidden_off, hidden_on, jump_ok, replace_ok, undone, moved_ok))
