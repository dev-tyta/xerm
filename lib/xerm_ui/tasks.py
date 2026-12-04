import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from . import tasks_logic as tl
from .board import label


class TasksView(Gtk.Box):
    """Tasks and Notes. Work you want an agent to do later (nothing starts until you approve it), and what you want remembered.
    New items are made in a small sheet with the fields in order; each row offers its next step and keeps the rest in a menu."""

    def __init__(self, client):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.client = client
        self._tasks = []
        self._last_folder = ""
        head_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for m in ("start", "end"):
            getattr(head_box, "set_margin_" + m)(32)
        head_box.set_margin_top(20)
        from .pagehead import page_header
        head, self.title, self.sub = page_header("Tasks", "")
        self.new_btn = Gtk.Button(label="New Task")
        self.new_btn.set_image(Gtk.Image.new_from_icon_name("list-add-symbolic", Gtk.IconSize.MENU))
        self.new_btn.set_always_show_image(True)
        self.new_btn.get_style_context().add_class("suggested")
        self.new_btn.set_valign(Gtk.Align.CENTER)
        self.new_btn.set_tooltip_text("Write a task for an agent (Ctrl+N)")
        self.new_btn.connect("clicked", lambda _b: self.new_item())
        head.pack_end(self.new_btn, False, False, 0)
        head_box.pack_start(head, False, False, 0)
        bar = Gtk.Box(spacing=0)
        bar.set_margin_bottom(6)
        seg = Gtk.Box()
        seg.get_style_context().add_class("seg")
        self.tab_btns, group = {}, None
        for key, text in (("tasks", "Tasks"), ("notes", "Notes")):
            b = Gtk.RadioButton.new_from_widget(group)
            b.set_mode(False)
            b.set_label(text)
            b.get_style_context().add_class("segbtn")
            b.connect("toggled", self._switched, key)
            group = group or b
            self.tab_btns[key] = b
            seg.pack_start(b, False, False, 0)
        bar.pack_start(seg, False, False, 0)
        self.cap = label("", "dim")
        self.cap.set_margin_start(16)
        bar.pack_start(self.cap, False, False, 0)
        head_box.pack_start(bar, False, False, 0)
        self.msg = label("", "faint")
        head_box.pack_start(self.msg, False, False, 2)
        self.pack_start(head_box, False, False, 0)
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.pack_start(self.stack, True, True, 0)
        self.task_list = self._scroller()
        self.note_list = self._scroller()
        self.stack.add_named(self.task_list[0], "tasks")
        self.stack.add_named(self.note_list[0], "notes")
        self.refresh()
        self.refresh_notes()
        GLib.timeout_add_seconds(5, lambda: (self.refresh() if self.get_mapped() else None) or True)

    def _scroller(self):
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for m in ("start", "end"):
            getattr(box, "set_margin_" + m)(32)
        box.set_margin_bottom(24)
        sw.add(box)
        return sw, box

    def _switched(self, btn, key):
        if not btn.get_active():
            return
        self.stack.set_visible_child_name(key)
        self.title.set_text("Tasks" if key == "tasks" else "Notes")
        self.new_btn.set_label("New Task" if key == "tasks" else "New Note")
        self.msg.set_text("")

    def new_item(self):
        """Ctrl+N: a new task or a new note, whichever tab you are on."""
        (self._note_sheet if self.stack.get_visible_child_name() == "notes" else self._task_sheet)()

    # --- the sheets -----------------------------------------------------------------------------------------------------------
    def _sheet(self, title, action):
        d = Gtk.Dialog(title=title, transient_for=self.get_toplevel(), modal=True)
        d.set_default_size(520, -1)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        ok = d.add_button(action, Gtk.ResponseType.OK)
        ok.get_style_context().add_class("suggested")
        ok.set_sensitive(False)
        d.set_default_response(Gtk.ResponseType.OK)
        box = d.get_content_area()
        box.set_spacing(8)
        for m in ("start", "end", "top", "bottom"):
            getattr(box, "set_margin_" + m)(16)
        return d, box, ok

    def _field(self, box, text, widget, hint=None):
        box.pack_start(label(text, "dim"), False, False, 0)
        box.pack_start(widget, False, False, 0)
        if hint:
            box.pack_start(label(hint, "faint"), False, False, 0)

    def _textbox(self, height=90):
        tv = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
        tv.get_style_context().add_class("note-box")
        for side in ("left", "right", "top", "bottom"):
            getattr(tv, "set_%s_margin" % side)(8 if side in ("left", "right") else 6)
        sw = Gtk.ScrolledWindow(shadow_type=Gtk.ShadowType.IN, min_content_height=height)
        sw.add(tv)
        return tv, sw

    def _text(self, tv):
        b = tv.get_buffer()
        return b.get_text(b.get_start_iter(), b.get_end_iter(), True).strip()

    def _folder_button(self, title):
        fb = Gtk.FileChooserButton(title=title, action=Gtk.FileChooserAction.SELECT_FOLDER)
        if self._last_folder:
            fb.set_filename(self._last_folder)
        return fb

    def _task_sheet(self):
        d, box, ok = self._sheet("New Task", "Add Task")
        title = Gtk.Entry(placeholder_text="A short name, e.g. Fix the login bug")
        self._field(box, "Title", title)
        prompt, psw = self._textbox(110)
        self._field(box, "What should the agent do?", psw, "Be specific: the agent starts with only this. Nothing runs until you approve it.")
        folder = self._folder_button("Project folder")
        self._field(box, "Project folder", folder)
        rep = Gtk.ComboBoxText()
        for text, _v in tl.REPEATS:
            rep.append_text(text)
        rep.set_active(0)
        custom = Gtk.Entry(placeholder_text="every 1d at 02:00, every 2h, every 30m")
        custom.set_no_show_all(True)
        self._field(box, "Repeat", rep)
        box.pack_start(custom, False, False, 0)
        problem = label("", "faint")
        box.pack_start(problem, False, False, 0)

        def check(*_a):
            choice = tl.REPEATS[rep.get_active()][1]
            custom.set_visible(choice is None)
            good, why = tl.valid_new(title.get_text(), self._text(prompt), choice, custom.get_text())
            ok.set_sensitive(good)
            problem.set_text("" if good or not (title.get_text() or self._text(prompt)) else why)
        for w in (title, custom):
            w.connect("changed", check)
        rep.connect("changed", check)
        prompt.get_buffer().connect("changed", check)
        d.show_all()
        custom.hide()
        if d.run() == Gtk.ResponseType.OK:
            choice = tl.REPEATS[rep.get_active()][1]
            self._last_folder = folder.get_filename() or self._last_folder
            t = {"title": title.get_text().strip(), "prompt": self._text(prompt), "project": folder.get_filename() or "",
                 "schedule": (custom.get_text().strip() if choice is None else choice)}
            d.destroy()
            self._bg("task.add", t, lambda _r: (self.msg.set_text("Task added as a draft. Queue it when you are ready."), self.refresh()))
        else:
            d.destroy()

    def _note_sheet(self):
        d, box, ok = self._sheet("New Note", "Add Note")
        text, sw = self._textbox(120)
        self._field(box, "Note", sw, "Every agent working in the project can read it. Ctrl+Enter adds it.")
        kind = Gtk.ComboBoxText()
        for k, label_text in tl.NOTE_KINDS:
            kind.append(k, label_text)
        kind.set_active(0)
        self._field(box, "Kind", kind)
        folder = self._folder_button("Project folder (leave empty for everywhere)")
        clear = Gtk.Button.new_from_icon_name("edit-clear-symbolic", Gtk.IconSize.BUTTON)
        clear.set_tooltip_text("Everywhere (no project)")
        clear.connect("clicked", lambda _b: folder.unselect_all())
        row = Gtk.Box(spacing=6)
        row.pack_start(folder, True, True, 0)
        row.pack_start(clear, False, False, 0)
        self._field(box, "Project", row, "No project chosen: the note applies everywhere.")
        text.get_buffer().connect("changed", lambda *_a: ok.set_sensitive(bool(self._text(text))))
        text.connect("key-press-event", lambda _w, ev: (d.response(Gtk.ResponseType.OK), True)[1] if ev.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and ev.state & Gdk.ModifierType.CONTROL_MASK and ok.get_sensitive() else False)
        d.show_all()
        if d.run() == Gtk.ResponseType.OK:
            args = tl.note_args(self._text(text), kind.get_active_id(), folder.get_filename())
            self._last_folder = folder.get_filename() or self._last_folder
            d.destroy()
            if args:
                self._bg("memory.add", args, lambda _r: (self.msg.set_text("Note saved."), self.refresh_notes()))
        else:
            d.destroy()

    # --- data -----------------------------------------------------------------------------------------------------------------
    def _bg(self, op, args, done=None):
        def work():
            try:
                res, err = self.client.call(op, args), ""
            except RuntimeError as e:
                res, err = None, str(e)
            GLib.idle_add(self._after, res, err, done)
        threading.Thread(target=work, daemon=True).start()

    def _after(self, res, err, done):
        if err:
            self.msg.set_text(err)
        if done and not err:
            done(res)
        if (not done or err):
            self.refresh()
        return False

    def refresh(self):
        self._bg("task.list", None, self._render)

    def refresh_notes(self):
        self._bg("memory.recall", {"project": "*", "limit": 30, "kinds": [k for k, _t in tl.NOTE_KINDS]}, self._render_notes)  # yours, not the automatic session summaries

    # --- tasks list -------------------------------------------------------------------------------------------------------------
    def _render(self, res):
        tasks = (res or {}).get("tasks") or []
        self._tasks = tasks
        self.sub.set_text(tl.headline(tasks) if self.stack.get_visible_child_name() == "tasks" else self.sub.get_text())
        self.cap.set_text(tl.capacity_line((res or {}).get("capacity", 0)))
        box = self.task_list[1]
        for c in box.get_children():
            box.remove(c)
        if not tasks:
            box.pack_start(self._empty("No tasks yet", "Write a task for an agent to do later, or on a schedule. Nothing starts until you approve it.", "New Task", self._task_sheet), False, False, 16)
        for title, rows in tl.groups(tasks):
            head = Gtk.Box(spacing=8)
            head.set_margin_top(14)
            head.pack_start(label(title, "sect"), False, False, 0)
            head.pack_start(label(str(len(rows)), "sect-n"), False, False, 0)
            box.pack_start(head, False, False, 4)
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            card.get_style_context().add_class("card")
            lb = Gtk.ListBox()
            lb.set_selection_mode(Gtk.SelectionMode.NONE)
            for t in rows:
                lb.add(self._task_row(t))
            from . import ctxmenu
            ctxmenu.bind_listbox(lb, lambda r: self._task_items(r.task))
            card.pack_start(lb, False, False, 0)
            box.pack_start(card, False, False, 0)
        box.show_all()

    def _empty(self, head, text, button, fn):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.get_style_context().add_class("notice")
        box.pack_start(label(head, "sect"), False, False, 0)
        box.pack_start(label(text, "dim"), False, False, 0)
        b = Gtk.Button(label=button)
        b.get_style_context().add_class("suggested")
        b.set_halign(Gtk.Align.START)
        b.connect("clicked", lambda _b: fn())
        box.pack_start(b, False, False, 0)
        return box

    def _task_row(self, t):
        row = Gtk.ListBoxRow()
        row.get_style_context().add_class("agent")
        row.task = t
        if t.get("state") == "queued":
            row.get_style_context().add_class("needs")
        g = Gtk.Box(spacing=10)
        for m in ("top", "bottom"):
            getattr(g, "set_margin_" + m)(10)
        g.set_margin_start(14)
        g.set_margin_end(10)
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        top = Gtk.Box(spacing=8)
        top.pack_start(label(t["title"], "proj", True), False, False, 0)
        top.pack_start(label(tl.STATE_WORD.get(t.get("state"), t.get("state", "")), "chip" + (" chip-ask" if t.get("state") == "queued" else "")), False, False, 0)
        if t.get("schedule"):
            top.pack_start(label("↻ " + t["schedule"], "chip"), False, False, 0)
        info.pack_start(top, False, False, 0)
        info.pack_start(label(tl.detail_text(t), "dim", True), False, False, 0)
        g.pack_start(info, True, True, 0)
        prim = tl.primary_action(t)
        if prim:
            lab, op = prim
            b = Gtk.Button(label=tl.action_label(lab))
            b.set_valign(Gtk.Align.CENTER)
            if op == "task.approve":
                b.get_style_context().add_class("suggested")
            b.connect("clicked", lambda _b, op=op, t=t: self._bg(op, {"id": t["id"]}, lambda _r: self.refresh()))
            g.pack_end(b, False, False, 0)
        more = Gtk.Button.new_from_icon_name("view-more-symbolic", Gtk.IconSize.MENU)
        more.get_style_context().add_class("ghost")
        more.set_valign(Gtk.Align.CENTER)
        more.set_tooltip_text("More for this task")
        more.connect("clicked", lambda b, t=t: self._popup(b, t))
        g.pack_end(more, False, False, 0)
        row.add(g)
        return row

    def _task_items(self, t):
        from . import ctxmenu
        items = []
        for lab, op in tl.actions(t):
            items.append((tl.action_label(lab), lambda op=op: self._bg(op, {"id": t["id"]}, lambda _r: self.refresh())))
        items += [None, ("Duplicate", lambda: self._bg("task.add", tl.duplicate_args(t), lambda _r: self.refresh()), bool(t.get("prompt") is not None)),
                  ("Copy Instructions", lambda: ctxmenu.copy_text(t.get("prompt") or ""), bool(t.get("prompt")))]
        return items

    def _popup(self, btn, t):
        from . import ctxmenu
        ctxmenu.popup_at(btn, self._task_items(t))

    # --- notes list -------------------------------------------------------------------------------------------------------------
    def _render_notes(self, res):
        from . import hub_logic as hl
        from . import ctxmenu
        box = self.note_list[1]
        for c in box.get_children():
            box.remove(c)
        notes = (res or {}).get("notes") or []
        if not notes:
            box.pack_start(self._empty("No notes yet", "Write down anything worth keeping: a decision, a warning, something to do later. Every agent working in that project can read it.", "New Note", self._note_sheet), False, False, 16)
        else:
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            card.get_style_context().add_class("card")
            lb = Gtk.ListBox()
            lb.set_selection_mode(Gtk.SelectionMode.NONE)
            for n in notes:
                text, _x, _css, meta = hl.note_row(n)
                row = Gtk.ListBoxRow()
                row.get_style_context().add_class("agent")
                row.note_text = text
                b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
                for m in ("top", "bottom"):
                    getattr(b, "set_margin_" + m)(10)
                b.set_margin_start(14)
                b.set_margin_end(14)
                t = Gtk.Label(label=text, xalign=0.0, wrap=True, selectable=True)
                t.set_max_width_chars(110)
                b.pack_start(t, False, False, 0)
                b.pack_start(label(meta, "faint", ellipsize=True), False, False, 0)
                row.add(b)
                lb.add(row)
            ctxmenu.bind_listbox(lb, lambda r: [("Copy Note", lambda: ctxmenu.copy_text(r.note_text))])
            card.pack_start(lb, False, False, 0)
            box.pack_start(card, False, False, 0)
        if self.stack.get_visible_child_name() == "notes":
            self.sub.set_text("%d note%s" % (len(notes), "" if len(notes) == 1 else "s"))
        box.show_all()
