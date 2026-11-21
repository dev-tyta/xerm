"""Headless check: the Tasks page saves a note as a shared memory note (kind, project, text) and lists the notes."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui.tasks import TasksView

calls, notes = [], []


class Fake:
    def call(self, op, args=None):
        calls.append((op, args))
        if op == "memory.add":
            notes.insert(0, {"agent": args["agent"], "kind": args["kind"], "project": args["project"], "text": args["text"], "ts": int(time.time())})
            return {}
        if op == "memory.recall":
            return {"notes": list(notes)}
        return {"tasks": [], "capacity": 1}


v = TasksView(Fake())
win = Gtk.Window(); win.add(v); win.set_default_size(1000, 700); win.show_all()
r = {}


def go():
    r["empty_note_refused"] = (v._add_note(None) or True) and not any(c[0] == "memory.add" for c in calls)
    v.note_text.get_buffer().set_text("Never run migrations on prod without a backup")
    v.note_kind.set_active_id("warning")
    v._add_note(None)
    GLib.timeout_add(800, check)
    return False


def check():
    add = [c for c in calls if c[0] == "memory.add"]
    r["saved_args"] = bool(add) and add[0][1] == {"agent": "you", "kind": "warning", "project": "", "text": "Never run migrations on prod without a backup"}
    r["textbox_cleared"] = v.note_text.get_buffer().get_char_count() == 0
    texts = []
    def walk(w):
        if isinstance(w, Gtk.Label): texts.append(w.get_text())
        if isinstance(w, Gtk.Container):
            for c in w.get_children(): walk(c)
    walk(v.notes_list)
    r["listed"] = any("Never run migrations" in t for t in texts) and any("warning" in t and "you" in t and "everywhere" in t for t in texts)
    ok = all(r.values())
    print("notes ok=%s %s" % (ok, {k: x for k, x in r.items() if not x} or "all"), flush=True)
    Gtk.main_quit()
    return False


GLib.timeout_add(700, go)
Gtk.main()
