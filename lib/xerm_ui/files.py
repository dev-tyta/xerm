import os
import subprocess
import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GdkPixbuf, Gio, GLib, Gtk, Pango

from . import preview_logic as pl
from . import vendor
from .board import label


_CHANGES = {Gio.FileMonitorEvent.CREATED, Gio.FileMonitorEvent.DELETED, Gio.FileMonitorEvent.MOVED_IN, Gio.FileMonitorEvent.MOVED_OUT,
            Gio.FileMonitorEvent.RENAMED, Gio.FileMonitorEvent.MOVED}


class FileBrowser(Gtk.Box):
    """The project's files as a tree, like an editor sidebar. Folders load when opened, files the agent
    changed are marked, and choosing a file calls on_open(path)."""

    def __init__(self, on_open, on_preview=None, on_new=None, on_moved=None, on_gone=None, show_hidden=False):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.on_open, self.on_preview, self.on_new, self.root, self._changed = on_open, on_preview, on_new, None, set()
        self.on_moved, self.on_gone, self.show_hidden = on_moved, on_gone, show_hidden
        self.on_remove_root, self._multi_roots = None, []
        self._mons, self._pending = {}, {}  # folder -> its watcher; folder -> the refresh waiting to run
        self.title = label("", "panel-h")
        self.title.set_ellipsize(Pango.EllipsizeMode.START)
        self.pack_start(self.title, False, False, 2)
        # columns: markup, path, is_dir, loaded
        self.store = Gtk.TreeStore(str, str, bool, bool)
        self.tree = Gtk.TreeView(model=self.store)
        self.tree.set_headers_visible(False)
        self.tree.set_enable_search(True)
        self.tree.set_search_column(0)
        col = Gtk.TreeViewColumn()
        icon = Gtk.CellRendererPixbuf()
        text = Gtk.CellRendererText()
        text.set_property("ellipsize", Pango.EllipsizeMode.END)
        col.pack_start(icon, False)
        col.pack_start(text, True)
        col.set_cell_data_func(icon, self._icon)
        col.add_attribute(text, "markup", 0)
        self.tree.append_column(col)
        self.tree.connect("row-expanded", self._expanded)
        self.tree.connect("row-activated", self._activated)
        from . import ctxmenu

        def items(path):
            row = self.store[path]
            full = row[1]
            if row[2]:
                return [("Expand" if not self.tree.row_expanded(path) else "Collapse", lambda: self._activated(self.tree, path, None))] + \
                       ([("New File Here\u2026", lambda: self.on_new(full))] if self.on_new and full else []) + \
                       ([("New Folder Here\u2026", lambda: self.new_folder(full))] if full else []) + \
                       ([("Remove Folder from Workspace", lambda: self.on_remove_root(full))] if self.on_remove_root and full in self._multi_roots else []) + \
                       [None, ("Rename\u2026", lambda: self.rename(full), bool(full) and full not in self._multi_roots), ("Duplicate", lambda: self.duplicate(full), bool(full)), ("Move to Trash\u2026", lambda: self.trash(full), bool(full)),
                        None, ("Show in Files", lambda: self._reveal(full), bool(full)), ("Copy folder path", lambda: ctxmenu.copy_text(full or ""), bool(full))]
            return [("Open", lambda: self._activated(self.tree, path, None)),
                    ("Preview beside the terminal", lambda: self.on_preview(full), bool(full and self.on_preview)), None,
                    ("Open with Default App", lambda: self._open_default(full), bool(full)), None,
                    ("Rename\u2026", lambda: self.rename(full), bool(full)), ("Duplicate", lambda: self.duplicate(full), bool(full)), ("Move to Trash\u2026", lambda: self.trash(full), bool(full)), None,
                    ("Show in Files", lambda: self._reveal(os.path.dirname(full)), bool(full)),
                    ("Copy path", lambda: ctxmenu.copy_text(full or ""), bool(full)),
                    ("Copy file name", lambda: ctxmenu.copy_text(os.path.basename(full or "")), bool(full))]
        ctxmenu.bind_tree(self.tree, items)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        sw.add(self.tree)
        self.pack_start(sw, True, True, 0)

    def set_roots(self, roots):
        """One folder shows its files directly. Several show each folder as a top-level row, so a project and its docs sit side by side."""
        roots = [r for r in roots if r and os.path.isdir(r)]
        if len(roots) <= 1:
            self._multi_roots = []
            self.root = None
            self.set_root(roots[0] if roots else None)
            return
        self._multi_roots, self.root, self._changed = list(roots), None, set()
        self._unwatch_all()
        self.store.clear()
        self.title.set_text("%d FOLDERS" % len(roots))
        for r in roots:
            it = self.store.append(None, ["<b>%s</b>" % GLib.markup_escape_text(os.path.basename(r.rstrip("/")) or r), r, True, False])
            self.store.append(it, ["", "", False, True])

    def set_show_hidden(self, on):
        """Dot files and folders (.env, .github, .gitignore) appear in the tree. Heavy folders such as .git and node_modules stay out."""
        if on == self.show_hidden:
            return
        self.show_hidden = on
        if self._multi_roots:
            self.set_roots(self._multi_roots)
            return
        root, changed = self.root, self._changed
        self.root = None
        self.set_root(root, changed)

    # file operations: the tree watches folders, so the result shows up by itself
    def _ask_name(self, title, label_text, initial=""):
        d = Gtk.Dialog(title=title, transient_for=self.get_toplevel(), modal=True)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        ok = d.add_button(title.split()[0], Gtk.ResponseType.OK)
        ok.get_style_context().add_class("suggested")
        d.set_default_response(Gtk.ResponseType.OK)
        box = d.get_content_area()
        box.set_spacing(6)
        box.set_margin_start(12); box.set_margin_end(12); box.set_margin_top(12); box.set_margin_bottom(8)
        box.pack_start(Gtk.Label(label=label_text, xalign=0), False, False, 0)
        e = Gtk.Entry(text=initial, activates_default=True)
        e.set_width_chars(36)
        box.pack_start(e, False, False, 0)
        d.show_all()
        if initial:
            stem = os.path.splitext(initial)[0]
            e.select_region(0, len(stem))
        name = e.get_text().strip() if d.run() == Gtk.ResponseType.OK else ""
        d.destroy()
        return name

    def _error(self, text):
        m = Gtk.MessageDialog(transient_for=self.get_toplevel(), modal=True, message_type=Gtk.MessageType.ERROR, text=text)
        m.add_button("OK", Gtk.ResponseType.OK)
        m.run()
        m.destroy()

    def rename(self, full):
        name = self._ask_name("Rename File", "New name", os.path.basename(full))
        if not name or name == os.path.basename(full):
            return
        if "/" in name:
            return self._error("A name cannot contain a slash.")
        new = os.path.join(os.path.dirname(full), name)
        if os.path.exists(new):
            return self._error("%s already exists in this folder." % name)
        try:
            os.rename(full, new)
        except OSError as e:
            return self._error("Could not rename: %s" % e.strerror)
        if self.on_moved:
            self.on_moved(full, new)

    def new_folder(self, parent):
        name = self._ask_name("Create Folder", "Folder name", "New Folder")
        if not name:
            return
        if "/" in name:
            return self._error("A name cannot contain a slash.")
        try:
            os.makedirs(os.path.join(parent, name), exist_ok=False)
        except OSError as e:
            self._error("Could not create the folder: %s" % e.strerror)

    def duplicate(self, full):
        import shutil
        base, ext = os.path.splitext(full)
        new, n = "%s copy%s" % (base, ext), 2
        while os.path.exists(new):
            new, n = "%s copy %d%s" % (base, n, ext), n + 1
        try:
            shutil.copytree(full, new) if os.path.isdir(full) else shutil.copy2(full, new)
        except OSError as e:
            self._error("Could not duplicate: %s" % e.strerror)

    def trash(self, full):
        """To the Trash, never deleted outright, so Undo is one click in Files (alerts.md: warn before an irreversible loss; this is reversible)."""
        d = Gtk.MessageDialog(transient_for=self.get_toplevel(), modal=True, message_type=Gtk.MessageType.QUESTION, text="Move %s to the Trash?" % os.path.basename(full),
                              secondary_text="You can restore it from the Trash.")
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        b = d.add_button("Move to Trash", Gtk.ResponseType.OK)
        b.get_style_context().add_class("warn")
        d.set_default_response(Gtk.ResponseType.CANCEL)
        ok = d.run() == Gtk.ResponseType.OK
        d.destroy()
        if not ok:
            return
        try:
            Gio.File.new_for_path(full).trash(None)
        except GLib.Error as e:
            return self._error("Could not move it to the Trash: %s" % e.message)
        if self.on_gone:
            self.on_gone(full)

    def _open_default(self, full):
        import subprocess
        try:
            subprocess.Popen(["xdg-open", full], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    def _reveal(self, folder):
        import subprocess
        try:
            subprocess.Popen(["xdg-open", folder], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    def _icon(self, _col, cell, model, it, _data):
        cell.set_property("icon-name", "folder-symbolic" if model[it][2] else "text-x-generic-symbolic")

    def set_root(self, root, changed=()):
        """Show root's files. changed lists the files the agent edited (shown first and marked)."""
        changed = {c for c in changed or [] if c.startswith(root or "\0")}
        if root == self.root and changed == self._changed:
            return
        self.root, self._changed = root, changed
        self._unwatch_all()
        self.store.clear()
        if not root or not os.path.isdir(root):
            self.title.set_text("")
            return
        self.title.set_text(root.replace(os.path.expanduser("~"), "~").upper())
        if changed:
            head = self.store.append(None, ["<b>Changed by this agent</b>  <span foreground='#f0b54a'>%d</span>" % len(changed), "", True, True])
            for p in sorted(changed):
                self.store.append(head, [GLib.markup_escape_text(os.path.relpath(p, root)), p, False, True])
            self.tree.expand_row(self.store.get_path(head), False)
        self._fill(None, root)
        self._watch(root)

    # --- live updates: a folder you can see is watched, so files created, renamed or deleted anywhere show up by themselves ----------
    def _watch(self, path):
        if path in self._mons or len(self._mons) >= 80:
            return
        try:
            mon = Gio.File.new_for_path(path).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
        except GLib.Error:
            return
        mon.connect("changed", lambda _m, _f, _o, ev, p=path: ev in _CHANGES and self._soon(p))
        self._mons[path] = mon

    def _unwatch_all(self):
        for m in self._mons.values():
            m.cancel()
        self._mons.clear()
        for src in self._pending.values():
            GLib.source_remove(src)
        self._pending.clear()

    def _soon(self, path):
        if path not in self._pending:  # a burst of events (a build, a checkout) is one refresh
            self._pending[path] = GLib.timeout_add(350, self._refresh, path)

    def _find(self, path):
        """The tree row of a folder, or None (the root has no row of its own)."""
        if path == self.root:
            return None
        found = []
        self.store.foreach(lambda m, p, it: found.append(it) if m[it][1] == path and m[it][2] else False)
        return found[0] if found else False

    def _refresh(self, path):
        self._pending.pop(path, None)
        if not os.path.isdir(path):
            m = self._mons.pop(path, None)
            if m:
                m.cancel()
            return False
        parent = self._find(path)
        if parent is False or (parent is not None and not self.store[parent][3]):
            return False  # not on screen, or never opened: it is read fresh when it is opened
        want = pl.list_dir(path, self.show_hidden)
        have = {}
        child = self.store.iter_children(parent)
        head = 0
        while child:
            if self.store[child][1]:
                have[self.store[child][1]] = child
            else:
                head += 1  # the "Changed by this agent" heading is not a file
            child = self.store.iter_next(child)
        names = {os.path.join(path, n) for n, _d in want}
        for full, it in have.items():
            if full not in names:
                self.store.remove(it)
        for i, (name, is_dir) in enumerate(want):
            full = os.path.join(path, name)
            if full in have:
                continue
            it = self.store.insert(parent, head + i, [GLib.markup_escape_text(name), full, is_dir, False])
            if is_dir:
                self.store.append(it, ["", "", False, True])
        return False

    def _fill(self, parent, path):
        if parent is not None:
            self._watch(path)
        for name, is_dir in pl.list_dir(path, self.show_hidden):
            full = os.path.join(path, name)
            mark = GLib.markup_escape_text(name)
            if full in self._changed:
                mark = "<span foreground='#f0b54a'>%s</span>" % mark
            it = self.store.append(parent, [mark, full, is_dir, False])
            if is_dir:
                self.store.append(it, ["", "", False, True])  # placeholder so the arrow shows

    def _expanded(self, _tree, it, _path):
        if self.store[it][3] or not self.store[it][1]:
            return
        child = self.store.iter_children(it)
        while child:
            nxt = self.store.iter_next(child)
            self.store.remove(child)
            child = nxt
        self.store[it][3] = True
        self._fill(it, self.store[it][1])
        self.tree.expand_row(self.store.get_path(it), False)  # removing the placeholder collapsed the row; open it again now it has files

    def _activated(self, tree, path, _col):
        row = self.store[path]
        if row[2]:
            tree.collapse_row(path) if tree.row_expanded(path) else tree.expand_row(path, False)
        elif row[1]:
            self.on_open(row[1])


def _webkit():
    """The WebKit module, or None when it is not installed."""
    try:
        gi.require_version("WebKit2", "4.1")
        from gi.repository import WebKit2
        return WebKit2
    except (ValueError, ImportError):
        return None


class Preview(Gtk.Box):
    """The panel beside the terminal that shows one file. Markdown is drawn as a page (tables, code colours,
    task lists, Mermaid diagrams); HTML opens in a web view whose scripts you can switch on. The web view is
    created only while such a file is open and destroyed when it is closed, so it costs nothing otherwise."""

    def __init__(self, on_back, on_edit):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.path, self._web, self._gen = None, None, 0
        bar = Gtk.Box(spacing=8)
        back = Gtk.Button(label="Close")
        back.set_image(Gtk.Image.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU))
        back.set_always_show_image(True)
        back.connect("clicked", lambda _b: (self.clear(), on_back()))
        bar.pack_start(back, False, False, 0)
        self.name = label("", "proj", ellipsize=True)
        bar.pack_start(self.name, True, True, 0)
        self.src = Gtk.ToggleButton(label="Source")
        self.src.set_no_show_all(True)
        self.src.connect("toggled", lambda _b: self.path and self.show(self.path))
        bar.pack_end(self.src, False, False, 0)
        self.js = Gtk.ToggleButton(label="Scripts")
        self.js.set_no_show_all(True)
        self.js.set_tooltip_text("Run this page's scripts. Off by default: a page with scripts can do anything a web page can, "
                                 "including loading things from the internet. It cannot read other local files.")
        self._js_toggled = lambda _b: self.path and self.show(self.path)
        self.js.connect("toggled", self._js_toggled)
        bar.pack_end(self.js, False, False, 0)
        edit = Gtk.Button(label="Open in Sublime")
        edit.connect("clicked", lambda _b: self.path and on_edit(self.path))
        bar.pack_end(edit, False, False, 0)
        self.pack_start(bar, False, False, 0)
        self.stack = Gtk.Stack()
        self.pack_start(self.stack, True, True, 0)
        self.text = Gtk.TextView(editable=False, cursor_visible=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.text.set_left_margin(14)
        self.text.set_right_margin(14)
        self.md = Gtk.Label(xalign=0.0, yalign=0.0, use_markup=True, wrap=True, selectable=True)  # fallback without WebKit
        self.md.set_margin_start(24)
        self.md.set_margin_end(24)
        self.md.set_margin_top(16)
        self.md.set_max_width_chars(110)
        self.md.connect("activate-link", self._link)
        self.img = Gtk.Image()
        self.note = label("", "dim")
        for name, w in (("text", self.text), ("md", self.md), ("image", self.img)):
            sw = Gtk.ScrolledWindow()
            sw.add(w)
            self.stack.add_named(sw, name)
        self.stack.add_named(self.note, "note")

    def clear(self):
        self.path = None
        self._gen += 1
        self._drop_web()

    def _drop_web(self):
        if self._web is not None:  # the web view is the heavy part: free it as soon as it is not needed
            parent = self._web.get_parent()
            web, self._web = self._web, None
            if parent is not None:
                self.stack.remove(parent)
            web.destroy()

    def _link(self, _label, uri):
        if uri.startswith(("http://", "https://")):
            subprocess.Popen(["xdg-open", uri], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True

    def show(self, path):
        if path != self.path and self.js.get_active():
            self.js.handler_block_by_func(self._js_toggled)
            self.js.set_active(False)  # scripts are allowed for one page at a time, never carried to the next
            self.js.handler_unblock_by_func(self._js_toggled)
        self.path = path
        self._gen += 1
        self._drop_web()
        self.name.set_text(os.path.basename(path))
        kind = pl.classify(path)
        rendered = kind in ("markdown", "html")
        self.src.set_visible(rendered)
        self.js.set_visible(kind == "html")
        if rendered and self.src.get_active():
            kind = "text"
        if kind == "markdown":
            self._show_markdown(path)
        elif kind == "html":
            self._show_html(path)
        elif kind == "image":
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 1400, 1000, True)
                self.img.set_from_pixbuf(pb)
                self.stack.set_visible_child_name("image")
            except GLib.Error:
                self._say("This image could not be read.")
        elif kind == "text":
            with open(path, encoding="utf-8", errors="replace") as f:
                self.text.get_buffer().set_text(f.read())
            self.stack.set_visible_child_name("text")
        else:
            self._say({"large": "This file is too large to preview here.", "binary": "This file is not text."}.get(kind, ""))

    def _say(self, text):
        self.note.set_text(text)
        self.stack.set_visible_child_name("note")

    # --- web ---------------------------------------------------------------------------------------
    def _make_web(self, WebKit2, scripts):
        ctx = WebKit2.WebContext.new_ephemeral()  # nothing is written to disk
        web = WebKit2.WebView.new_with_context(ctx)
        s = web.get_settings()
        s.set_enable_javascript(scripts)
        s.set_allow_file_access_from_file_urls(False)  # a page must not read other local files (pictures and styles still load)
        s.set_allow_universal_access_from_file_urls(False)  # but a page can never read other local files
        s.set_enable_developer_extras(False)
        web.connect("decide-policy", self._policy, WebKit2)
        sw = Gtk.ScrolledWindow()
        sw.add(web)
        sw.show_all()
        self.stack.add_named(sw, "web")
        self._web = web
        return web

    def _policy(self, _web, decision, dtype, WebKit2):
        """Links to the internet open in the xerm browser, never inside the preview."""
        if dtype == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            nav = decision.get_navigation_action()
            uri = nav.get_request().get_uri() or ""
            if uri.startswith(("http://", "https://", "mailto:")):
                # only a link you clicked opens your browser; frames, redirects and scripts never do
                if nav.get_navigation_type() == WebKit2.NavigationType.LINK_CLICKED and nav.is_user_gesture():
                    if uri.startswith("mailto:"):
                        subprocess.Popen(["xdg-open", uri], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    else:
                        from . import openurl
                        openurl.open_url(uri)  # web links open in the xerm browser
                decision.ignore()
                return True
        return False

    def _show_markdown(self, path):
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        WebKit2 = _webkit()
        from . import md_render  # markdown-it and pygments are only loaded once a Markdown file is opened
        if not (WebKit2 and md_render.AVAILABLE):
            self.md.set_markup(pl.md_to_pango(text))  # plain fallback: headings, lists, code, tables
            self.stack.set_visible_child_name("md")
            return
        gen = self._gen
        mj = vendor.have_mermaid() if md_render.has_mermaid(text) else None
        if md_render.has_mermaid(text) and not mj:
            threading.Thread(target=self._fetch_mermaid, args=(path, gen), daemon=True).start()
        web = self._make_web(WebKit2, scripts=bool(mj))  # the only script is Mermaid, and only for a diagram
        folder = os.path.dirname(path)
        web.load_html(md_render.render_page(text, folder, mj), GLib.filename_to_uri(folder + "/", None))
        self.stack.set_visible_child_name("web")

    def _fetch_mermaid(self, path, gen):
        ok = vendor.ensure_mermaid()
        GLib.idle_add(lambda: (self.show(path) if ok and gen == self._gen and self.path == path else None, False)[1])

    def _show_html(self, path):
        WebKit2 = _webkit()
        if not WebKit2:
            self._say("HTML preview needs WebKit (gir1.2-webkit2-4.1). Use Source to read it.")
            return
        web = self._make_web(WebKit2, scripts=self.js.get_active())
        web.load_uri(GLib.filename_to_uri(path, None))
        self.stack.set_visible_child_name("web")
