import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from . import tasks_logic as tl
from .board import label


class TasksView(Gtk.ScrolledWindow):
    """Tasks: a page title, a draft form with a folder picker, and the queue grouped by state."""

    def __init__(self, client):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.client = client
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for m in ("start", "end"):
            getattr(page, "set_margin_" + m)(32)
        page.set_margin_top(20)
        page.set_margin_bottom(24)
        self.title, self.sub = label("Tasks", "title"), label("", "subtitle")
        page.pack_start(self.title, False, False, 0)
        page.pack_start(self.sub, False, False, 0)
        self.cap = label("", "faint")
        page.pack_start(self.cap, False, False, 2)

        form = Gtk.Box(spacing=8)
        form.set_margin_top(14)
        self.title_e = Gtk.Entry(placeholder_text="What should the agent do? (short title)")
        self.prompt_e = Gtk.Entry(placeholder_text="Instructions for the agent")
        self.folder = Gtk.FileChooserButton(title="Project folder", action=Gtk.FileChooserAction.SELECT_FOLDER)
        self.folder.set_size_request(200, -1)
        self.repeat_e = Gtk.Entry(placeholder_text="Repeat? e.g. every 1d at 02:00")
        self.repeat_e.set_size_request(190, -1)
        add = Gtk.Button(label="Add draft")
        add.connect("clicked", self._add)
        form.pack_start(self.title_e, True, True, 0)
        form.pack_start(self.prompt_e, True, True, 0)
        form.pack_start(self.folder, False, False, 0)
        form.pack_start(self.repeat_e, False, False, 0)
        form.pack_start(add, False, False, 0)
        page.pack_start(form, False, False, 0)
        self.msg = label("", "faint")
        page.pack_start(self.msg, False, False, 2)

        self.groups = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        page.pack_start(self.groups, False, False, 0)
        self.add(page)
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
        tasks = (res or {}).get("tasks") or []
        self.sub.set_text(tl.headline(tasks))
        self.cap.set_text(tl.capacity_line((res or {}).get("capacity", 0)))
        for c in self.groups.get_children():
            self.groups.remove(c)
        if not tasks:
            self.groups.pack_start(label("Draft a task above. Nothing starts until you approve it.", "dim"), False, False, 16)
        for title, rows in tl.groups(tasks):
            head = Gtk.Box(spacing=8)
            head.set_margin_top(14)
            head.pack_start(label(title, "sect"), False, False, 0)
            head.pack_start(label(str(len(rows)), "sect-n"), False, False, 0)
            self.groups.pack_start(head, False, False, 4)
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            card.get_style_context().add_class("card")
            for t in rows:
                row = Gtk.Box(spacing=10)
                row.set_margin_top(8)
                row.set_margin_bottom(8)
                row.set_margin_start(14)
                row.set_margin_end(10)
                info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                info.pack_start(label(t["title"], "proj", True), False, False, 0)
                info.pack_start(label(tl.next_run_text(t) or t.get("project", ""), "faint", True), False, False, 0)
                row.pack_start(info, True, True, 0)
                for lab, op in tl.actions(t):
                    b = Gtk.Button(label=tl.action_label(lab))
                    if op == "task.approve":
                        b.get_style_context().add_class("suggested")
                    b.connect("clicked", lambda _b, op=op, t=t: self._bg(op, {"id": t["id"]}, lambda _r: self.refresh()))
                    row.pack_end(b, False, False, 0)
                card.pack_start(row, False, False, 0)
            self.groups.pack_start(card, False, False, 0)
        self.groups.show_all()

    def _add(self, _b):
        t = {"title": self.title_e.get_text().strip(), "prompt": self.prompt_e.get_text().strip(),
             "project": self.folder.get_filename() or "", "schedule": self.repeat_e.get_text().strip()}
        self._bg("task.add", t, lambda _r: (self.title_e.set_text(""), self.prompt_e.set_text(""), self.repeat_e.set_text(""), self.refresh()))
