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
        self._notes_ui(page)
        self.add(page)
        self.refresh()
        self.refresh_notes()
        GLib.timeout_add_seconds(5, lambda: (self.refresh() if self.get_mapped() else None) or True)

    # --- notes: whatever you want agents (and you) to remember, in your own words ---------------------------------------------
    def _notes_ui(self, page):
        head = Gtk.Box(spacing=8)
        head.set_margin_top(28)
        head.pack_start(label("Notes", "sect"), False, False, 0)
        page.pack_start(head, False, False, 4)
        page.pack_start(label("Write down anything worth keeping: a decision, a warning, something to do later. Every agent working in that project can read it.", "dim"), False, False, 0)
        self.note_text = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.note_text.set_size_request(-1, 70)
        self.note_text.get_style_context().add_class("note-box")
        self.note_text.set_left_margin(8)
        self.note_text.set_right_margin(8)
        self.note_text.set_top_margin(6)
        self.note_text.connect("key-press-event", self._note_key)
        frame = Gtk.Frame()
        frame.add(self.note_text)
        frame.set_margin_top(8)
        page.pack_start(frame, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.set_margin_top(6)
        self.note_kind = Gtk.ComboBoxText()
        for k, text in tl.NOTE_KINDS:
            self.note_kind.append(k, text)
        self.note_kind.set_active(0)
        self.note_folder = Gtk.FileChooserButton(title="Project folder (leave empty for everywhere)", action=Gtk.FileChooserAction.SELECT_FOLDER)
        self.note_folder.set_size_request(220, -1)
        self.note_folder.set_tooltip_text("Which project this note is about. None chosen: it applies everywhere.")
        clear = Gtk.Button.new_from_icon_name("edit-clear-symbolic", Gtk.IconSize.BUTTON)
        clear.set_tooltip_text("Everywhere (no project)")
        clear.connect("clicked", lambda _b: self.note_folder.unselect_all())
        save = Gtk.Button(label="Add note")
        save.get_style_context().add_class("suggested")
        save.connect("clicked", self._add_note)
        row.pack_start(self.note_kind, False, False, 0)
        row.pack_start(self.note_folder, False, False, 0)
        row.pack_start(clear, False, False, 0)
        row.pack_end(save, False, False, 0)
        row.pack_end(label("Ctrl+Enter adds it", "faint"), False, False, 8)
        page.pack_start(row, False, False, 0)
        self.notes_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.notes_list.set_margin_top(10)
        page.pack_start(self.notes_list, False, False, 0)

    def _note_key(self, _w, ev):
        from gi.repository import Gdk
        if ev.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and ev.state & Gdk.ModifierType.CONTROL_MASK:
            self._add_note(None)
            return True
        return False

    def _add_note(self, _b):
        buf = self.note_text.get_buffer()
        args = tl.note_args(buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True), self.note_kind.get_active_id(), self.note_folder.get_filename())
        if args is None:
            self.msg.set_text("Write the note first.")
            return
        self._bg("memory.add", args, lambda _r: (buf.set_text(""), self.refresh_notes()))

    def refresh_notes(self):
        self._bg("memory.recall", {"project": "*", "limit": 12, "kinds": [k for k, _t in tl.NOTE_KINDS]}, self._render_notes)  # yours, not the automatic session summaries

    def _render_notes(self, res):
        from . import hub_logic as hl
        for c in self.notes_list.get_children():
            c.destroy()
        for n in (res or {}).get("notes") or []:
            text, _x, _css, meta = hl.note_row(n)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            box.set_margin_top(4)
            box.set_margin_bottom(4)
            t = Gtk.Label(label=text, xalign=0.0, wrap=True, selectable=True)
            t.set_max_width_chars(110)
            box.pack_start(t, False, False, 0)
            box.pack_start(label(meta, "faint", ellipsize=True), False, False, 0)
            self.notes_list.pack_start(box, False, False, 0)
        if not self.notes_list.get_children():
            self.notes_list.pack_start(label("No notes yet.", "dim"), False, False, 0)
        self.notes_list.show_all()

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
        if (not done or err):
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
                info.pack_start(label(tl.detail_text(t), "faint", True), False, False, 0)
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
