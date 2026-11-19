import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from . import tasks_logic as tl


class TasksView(Gtk.Box):
    """Queue list with per-task actions, a draft form and a capacity line."""

    def __init__(self, client):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.client = client
        for m in ("start", "end", "top", "bottom"):
            getattr(self, "set_margin_" + m)(16)
        self.cap = Gtk.Label(xalign=0.0)
        self.cap.get_style_context().add_class("dim")
        self.pack_start(self.cap, False, False, 0)
        form = Gtk.Box(spacing=8)
        self.title, self.prompt, self.project = (Gtk.Entry(placeholder_text=p) for p in ("Title", "Prompt", "Project directory"))
        add = Gtk.Button(label="Add draft")
        add.get_style_context().add_class("suggested")
        add.connect("clicked", self._add)
        for w in (self.title, self.prompt, self.project):
            form.pack_start(w, True, True, 0)
        form.pack_start(add, False, False, 0)
        self.pack_start(form, False, False, 0)
        self.msg = Gtk.Label(xalign=0.0)
        self.msg.get_style_context().add_class("faint")
        self.pack_start(self.msg, False, False, 0)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        sw = Gtk.ScrolledWindow()
        sw.add(self.list)
        self.pack_start(sw, True, True, 0)
        self.refresh()
        GLib.timeout_add_seconds(5, lambda: (self.refresh() if self.get_mapped() else None) or True)

    def _bg(self, op, args, done=None):
        def work():
            try:
                res, err = self.client.call(op, args), ""
            except RuntimeError as e:
                res, err = None, str(e)
            GLib.idle_add(self._after, res, err, done)
        threading.Thread(target=work, daemon=True).start()

    def _after(self, res, err, done):
        self.msg.set_text(err)
        if done and not err:
            done(res)
        if not done or err:
            self.refresh()
        return False

    def refresh(self):
        self._bg("task.list", None, self._render)

    def _render(self, res):
        self.cap.set_text(tl.capacity_line((res or {}).get("capacity", 0)))
        for c in self.list.get_children():
            self.list.remove(c)
        for t in tl.sort_tasks((res or {}).get("tasks") or []):
            row = Gtk.ListBoxRow(selectable=False)
            box = Gtk.Box(spacing=8)
            box.pack_start(Gtk.Label(label=t["state"].capitalize(), xalign=0.0, width_chars=10), False, False, 0)
            box.pack_start(Gtk.Label(label=t["title"], xalign=0.0), True, True, 0)
            for label, op in tl.actions(t):
                b = Gtk.Button(label=label)
                b.connect("clicked", lambda _b, op=op, t=t: self._bg(op, {"id": t["id"]}, lambda _r: self.refresh()))
                box.pack_end(b, False, False, 0)
            row.add(box)
            self.list.add(row)
        self.list.show_all()

    def _add(self, _b):
        t = {"title": self.title.get_text(), "prompt": self.prompt.get_text(), "project": self.project.get_text()}
        self._bg("task.add", t, lambda _r: (self.title.set_text(""), self.prompt.set_text(""), self.refresh()))
