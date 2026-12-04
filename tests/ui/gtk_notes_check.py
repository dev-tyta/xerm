"""Headless check: the Tasks page lists tasks with their next step and lists notes saved as shared memory notes (kind, project, text)."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import tasks_logic as tl
from xerm_ui.tasks import TasksView

calls, notes = [], []
TASKS = [{"id": "t1", "title": "Fix login", "state": "queued", "prompt": "do it", "project": "/p", "created_at": 1},
         {"id": "t2", "title": "Nightly", "state": "draft", "schedule": "every 1d at 02:00", "prompt": "x", "created_at": 2}]


class Fake:
    def call(self, op, args=None):
        calls.append((op, args))
        if op == "memory.add":
            notes.insert(0, {"agent": args["agent"], "kind": args["kind"], "project": args["project"], "text": args["text"], "ts": int(time.time())})
            return {}
        if op == "memory.recall":
            return {"notes": list(notes)}
        return {"tasks": TASKS, "capacity": 1}


v = TasksView(Fake())
win = Gtk.Window(); win.add(v); win.set_default_size(1000, 700); win.show_all()
r = {}


def texts(root):
    out = []
    def walk(w):
        if isinstance(w, Gtk.Label): out.append(w.get_text())
        if isinstance(w, Gtk.Button) and w.get_label(): out.append(w.get_label())
        if isinstance(w, Gtk.Container):
            for c in w.get_children(): walk(c)
    walk(root)
    return out


def go():
    ts = texts(v.task_list[1])
    r["tasks_listed"] = "Fix login" in ts and "Needs approval" in ts and "Approve & start" in ts and "Nightly" in ts
    args = tl.note_args("Never run migrations on prod without a backup", "warning", None)
    r["args"] = args == {"agent": "you", "kind": "warning", "project": "", "text": "Never run migrations on prod without a backup"}
    v._bg("memory.add", args, lambda _r: v.refresh_notes())
    GLib.timeout_add(800, check)
    return False


def check():
    ns = texts(v.note_list[1])
    r["note_listed"] = any("Never run migrations" in t for t in ns) and any("warning" in t and "you" in t and "everywhere" in t for t in ns)
    ok = all(r.values())
    print("notes ok=%s %s" % (ok, {k: x for k, x in r.items() if not x} or "all"), flush=True)
    Gtk.main_quit()
    return False


GLib.timeout_add(900, go)
Gtk.main()
