"""The Documents page: open, read and edit files inside xerm. Code and text are edited with colours (GtkSource), Markdown, HTML and SVG
show a live preview beside the editor, images zoom, and pdf, Word, Excel, PowerPoint and similar are shown as pages (docs_logic),
with a button to edit them in LibreOffice. Nothing here touches the browser tabs agents use."""
import json
import os
import subprocess
import threading

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GtkSource", "4")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, GtkSource, Pango

from . import browser_store as bs
from . import browser_theme as bt
from . import docs_logic as dl
from .board import label
from .files import FileBrowser

MAX_EDIT = 25 << 20
MAX_PREVIEW = 1 << 20
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".tif", ".tiff", ".avif"}
PREVIEW_EXT = {".md", ".markdown", ".mdx", ".html", ".htm", ".svg", ".tex", ".latex"}
MATH_PREVIEW = {".md", ".markdown", ".mdx", ".tex", ".latex"}
TABS_EXT = {"Makefile", "makefile", "go.mod"}


def _webkit():
    try:
        gi.require_version("WebKit2", "4.1")
        from gi.repository import WebKit2
        return WebKit2
    except (ValueError, ImportError):
        return None


def state_path():
    return os.path.join(os.path.dirname(bs.root()), "docs.json")


def load_state():
    try:
        return json.load(open(state_path()))
    except (OSError, ValueError):
        return {}


def save_state(st):
    try:
        os.makedirs(os.path.dirname(state_path()), exist_ok=True)
        json.dump(st, open(state_path(), "w"))
    except OSError:
        pass


def scheme_id(dark):
    mgr = GtkSource.StyleSchemeManager.get_default()
    for sid in (("oblivion", "solarized-dark", "cobalt") if dark else ("classic", "solarized-light", "tango")):
        if mgr.get_scheme(sid):
            return sid
    return mgr.get_scheme_ids()[0]


def preview_web(scripts=False):
    """A page view that shares nothing with the browser: in-memory storage, no file reads, web links go to the xerm browser."""
    WebKit2 = _webkit()
    if WebKit2 is None:
        return None
    web = WebKit2.WebView.new_with_context(WebKit2.WebContext.new_ephemeral())
    s = web.get_settings()
    s.set_enable_javascript(scripts)
    s.set_allow_file_access_from_file_urls(False)
    s.set_allow_universal_access_from_file_urls(False)
    s.set_enable_developer_extras(False)

    def policy(_w, decision, dtype):
        if dtype == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            nav = decision.get_navigation_action()
            uri = nav.get_request().get_uri() or ""
            if uri.startswith(("http://", "https://")):
                if nav.get_navigation_type() == WebKit2.NavigationType.LINK_CLICKED:
                    from . import openurl
                    openurl.open_url(uri)
                decision.ignore()
                return True
        return False
    web.connect("decide-policy", policy)
    return web


class Disc(Gtk.DrawingArea):
    """The small coloured square with a letter that the browser's new tab page uses for sites, here for files and folders."""

    def __init__(self, text, size=32):
        super().__init__()
        import colorsys
        from .browser_pages import _hue
        self.letter = (text or "?").strip()[:1].upper() or "?"
        self.rgb = colorsys.hls_to_rgb(_hue(text or "?") / 360.0, 0.38, 0.42)
        self.size = size
        self.set_size_request(size, size)
        self.set_valign(Gtk.Align.CENTER)
        self.connect("draw", self._draw)

    def _draw(self, w, cr):
        import math
        s, r = self.size, 9
        cr.new_sub_path()
        for cx, cy, a in ((s - r, r, -90), (s - r, s - r, 0), (r, s - r, 90), (r, r, 180)):
            cr.arc(cx, cy, r, math.radians(a), math.radians(a + 90))
        cr.close_path()
        cr.set_source_rgb(*self.rgb)
        cr.fill()
        cr.set_source_rgb(1, 1, 1)
        cr.select_font_face("sans", 0, 1)
        cr.set_font_size(s * 0.42)
        ext = cr.text_extents(self.letter)
        cr.move_to((s - ext.width) / 2 - ext.x_bearing, (s - ext.height) / 2 - ext.y_bearing)
        cr.show_text(self.letter)


def ago(ts):
    from .browser_pages import _ago
    return _ago(ts)


class DocsHome(Gtk.ScrolledWindow):
    """What Documents shows with nothing open: the same layout as the browser's new tab page. A search box that opens files and
    folders, tiles for the folders you use, and the files you were last working on."""

    def __init__(self, view):
        super().__init__()
        self.view = view
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.set_halign(Gtk.Align.CENTER)
        outer.set_size_request(640, -1)
        outer.set_margin_top(48)
        outer.set_margin_bottom(48)
        self.add(outer)
        from . import logo
        pb = logo.pixbuf("lockup", 30, "dark" if view.dark else "light")
        if pb is not None:
            img = Gtk.Image.new_from_pixbuf(pb)
            img.set_halign(Gtk.Align.START)
            img.set_margin_bottom(22)
            outer.pack_start(img, False, False, 0)
        self.entry = Gtk.SearchEntry(placeholder_text="Open a file or folder, or search the files you were working on")
        self.entry.get_style_context().add_class("dsearch")
        self.entry.connect("search-changed", lambda _e: self.fill())
        self.entry.connect("activate", self._go)
        outer.pack_start(self.entry, False, False, 0)
        self.folders_title = label("Folders", "dsec")
        outer.pack_start(self.folders_title, False, False, 0)
        self.tiles = Gtk.FlowBox()
        self.tiles.set_selection_mode(Gtk.SelectionMode.NONE)
        self.tiles.set_max_children_per_line(4)
        self.tiles.set_min_children_per_line(2)
        self.tiles.set_column_spacing(10)
        self.tiles.set_row_spacing(10)
        self.tiles.set_homogeneous(True)
        outer.pack_start(self.tiles, False, False, 0)
        self.recent_title = label("Pick up where you left off", "dsec")
        outer.pack_start(self.recent_title, False, False, 0)
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        outer.pack_start(self.rows, False, False, 0)
        self.fill()

    def _folders(self):
        out, seen = [], set()
        home = os.path.expanduser("~")
        cands = [("Home", home)]
        for name, d in (("Documents", GLib.UserDirectory.DIRECTORY_DOCUMENTS), ("Downloads", GLib.UserDirectory.DIRECTORY_DOWNLOAD),
                        ("Desktop", GLib.UserDirectory.DIRECTORY_DESKTOP), ("Pictures", GLib.UserDirectory.DIRECTORY_PICTURES)):
            cands.append((name, GLib.get_user_special_dir(d)))
        root = self.view.st.get("root")
        if root:
            cands.append((os.path.basename(root.rstrip("/")) or "Folder", root))
        for name, p in cands:
            if p and os.path.isdir(p) and p not in seen:
                seen.add(p)
                out.append((name, p))
        return out

    def fill(self):
        q = self.entry.get_text().strip().lower()
        for c in self.tiles.get_children():
            c.destroy()
        for c in self.rows.get_children():
            c.destroy()
        folders = [(n, p) for n, p in self._folders() if not q or q in n.lower() or q in p.lower()]
        for name, p in folders:
            b = Gtk.Button()
            b.get_style_context().add_class("dtile")
            b.set_relief(Gtk.ReliefStyle.NONE)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            box.pack_start(Disc(name), False, False, 0)
            box.pack_start(label(name, "proj", ellipsize=True), False, False, 0)
            box.pack_start(label(p.replace(os.path.expanduser("~"), "~"), "faint", ellipsize=True), False, False, 0)
            b.add(box)
            b.set_size_request(140, 100)
            b.connect("clicked", lambda _b, p=p: self.view.open(p))
            self.tiles.add(b)
        self.folders_title.set_visible(bool(folders))
        stamps = self.view.st.get("recent_ts", {})
        recent = [p for p in self.view.st.get("recent", []) if (not q or q in os.path.basename(p).lower() or q in p.lower())][:10]
        recent = [p for p in recent if os.path.exists(p)]  # (checked for the ten shown, not for the whole list on every keystroke)
        for p in recent:
            b = Gtk.Button()
            b.get_style_context().add_class("drow")
            b.set_relief(Gtk.ReliefStyle.NONE)
            row = Gtk.Box(spacing=12)
            row.pack_start(Disc(os.path.splitext(p)[1].lstrip(".") or os.path.basename(p)), False, False, 0)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            col.pack_start(label(os.path.basename(p), "proj", ellipsize=True), False, False, 0)
            col.pack_start(label("%s \u00b7 %s" % (os.path.dirname(p).replace(os.path.expanduser("~"), "~"), ago(stamps[p])) if p in stamps else
                                 os.path.dirname(p).replace(os.path.expanduser("~"), "~"), "faint", ellipsize=True), False, False, 0)
            row.pack_start(col, True, True, 0)
            b.add(row)
            b.connect("clicked", lambda _b, p=p: self.view.open(p))
            self.rows.pack_start(b, False, False, 0)
        self.recent_title.set_no_show_all(True)
        self.recent_title.set_visible(bool(recent))
        if not q and not recent:
            self.rows.pack_start(label("Files you open appear here. Press Ctrl+P to jump to a file by name, Ctrl+N to start a new one, or drop files onto this page.", "faint"), False, False, 8)
        if q and not folders and not recent:
            self.rows.pack_start(label("Nothing matches. Press Enter to open that path.", "dim"), False, False, 8)
        self.tiles.show_all()
        self.rows.show_all()

    def _go(self, entry):
        t = os.path.expanduser(entry.get_text().strip())
        if t and os.path.exists(t):
            self.view.open(t)
            return
        first = next((c.get_child() for c in self.rows.get_children() if isinstance(c, Gtk.Button)), None)
        if first is not None:
            self.rows.get_children()[0].clicked()


class DocTab(Gtk.Box):
    """One open file. Subclasses show it; `dirty`, `save()` and `reload()` are what the page needs from every kind."""
    dirty = False

    def __init__(self, path, say):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.path, self.say = path, say

    def save(self):
        return True

    def reload(self):
        pass

    def retheme(self, dark):
        pass

    def find(self):
        pass


class EditorTab(DocTab):
    def __init__(self, path, say, dark):
        super().__init__(path, say)
        self.mtime, self.readonly, self._prev_id, self._sy = 0, False, 0, 0
        ext = os.path.splitext(path)[1].lower()
        self.ext = ext
        bar = Gtk.Box(spacing=8)
        bar.set_margin_start(8)
        bar.set_margin_end(8)
        bar.set_margin_top(4)
        bar.set_margin_bottom(4)
        bar.get_style_context().add_class("doc-bar")
        self.title = label(os.path.basename(path), "proj", ellipsize=True)
        where = label(os.path.dirname(path).replace(os.path.expanduser("~"), "~"), "faint", ellipsize=True)
        where.set_ellipsize(1)  # shorten the start: the end of a path is the part that matters
        bar.pack_start(self.title, False, False, 0)
        bar.pack_start(where, True, True, 0)
        self.state = label("", "faint")
        bar.pack_start(self.state, False, False, 0)
        self.wrap = Gtk.ToggleButton(label="Wrap")
        self.wrap.connect("toggled", lambda b: self.view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR if b.get_active() else Gtk.WrapMode.NONE))
        bar.pack_end(self.wrap, False, False, 0)
        self.prev = Gtk.ToggleButton(label="Preview")
        self.prev.set_no_show_all(True)
        bar.pack_end(self.prev, False, False, 0)
        self.save_btn = Gtk.Button(label="Save")
        self.save_btn.connect("clicked", lambda _b: self.save())
        bar.pack_end(self.save_btn, False, False, 0)
        self.pack_start(bar, False, False, 0)
        self.notice = Gtk.InfoBar()
        self.notice.set_no_show_all(True)
        self.notice_label = Gtk.Label(xalign=0, wrap=True)
        self.notice.get_content_area().add(self.notice_label)
        self.notice.add_button("Reload", 1)
        self.notice.add_button("Keep mine", 2)
        self.notice.connect("response", self._notice_response)
        self.pack_start(self.notice, False, False, 0)
        self.buf = GtkSource.Buffer()
        lang = GtkSource.LanguageManager.get_default().guess_language(os.path.basename(path), None)
        self.buf.set_language(lang)
        self.buf.set_highlight_syntax(True)
        self.buf.set_highlight_matching_brackets(True)
        self.view = GtkSource.View.new_with_buffer(self.buf)
        self.view.set_show_line_numbers(True)
        self.view.set_highlight_current_line(True)
        self.view.set_auto_indent(True)
        self.view.set_indent_on_tab(True)
        self.view.set_tab_width(4)
        self.view.set_insert_spaces_instead_of_tabs(ext not in (".go",) and os.path.basename(path) not in TABS_EXT)
        self.view.set_smart_home_end(GtkSource.SmartHomeEndType.BEFORE)
        self.view.set_monospace(True)
        self.view.set_left_margin(8)
        self.view.set_show_right_margin(True)
        self.view.set_right_margin_position(110)
        self.retheme(dark)
        sw = Gtk.ScrolledWindow()
        sw.add(self.view)
        self.paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.paned.pack1(sw, True, False)
        self.pack_start(self.paned, True, True, 0)
        # find bar (Ctrl+F)
        self.ss = GtkSource.SearchSettings()
        self.ss.set_wrap_around(True)
        self.sc = GtkSource.SearchContext.new(self.buf, self.ss)
        self.findbar = Gtk.SearchBar()
        self.entry = Gtk.SearchEntry(placeholder_text="Find")
        self.entry.connect("search-changed", lambda e: (self.ss.set_search_text(e.get_text()), self._next(False)))
        self.entry.connect("activate", lambda _e: self._next(True))
        self.entry.connect("stop-search", lambda _e: self.findbar.set_search_mode(False))
        self.findbar.add(self.entry)
        self.findbar.connect_entry(self.entry)
        self.pack_start(self.findbar, False, False, 0)
        self.status = label("", "faint")
        self.status.set_halign(Gtk.Align.END)
        self.status.set_margin_end(10)
        self.status.get_style_context().add_class("doc-status")
        self.pack_start(self.status, False, False, 2)
        self.buf.connect("notify::cursor-position", lambda *_a: self._status())
        self.buf.connect("changed", lambda *_a: self._status())
        self.web = None
        self.prev.connect("toggled", self._toggle_preview)
        self.reload()
        self.buf.connect("modified-changed", lambda _b: self._marks())
        self.buf.connect("changed", lambda _b: self._schedule_preview())
        self.view.connect("focus-in-event", lambda *_a: GLib.idle_add(self._check_disk) and False)
        self.view.connect("key-press-event", self._editor_key)
        if ext in PREVIEW_EXT:
            self.prev.set_no_show_all(False)
            self.prev.show()
            self.prev.set_active(True)

    # --- file ----------------------------------------------------------------------------------------------
    def reload(self):
        try:
            st = os.stat(self.path)
            if st.st_size > MAX_EDIT:
                self.readonly = True
                raw = open(self.path, "rb").read(MAX_EDIT)
                self.say("%s is large: showing the first %d MB, read-only." % (os.path.basename(self.path), MAX_EDIT >> 20))
            else:
                raw = open(self.path, "rb").read()
                self.readonly = False
        except OSError as ex:
            self.say("Cannot read %s (%s)." % (os.path.basename(self.path), ex.strerror))
            return
        self.enc = "utf-8"
        if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
            self.enc = "utf-16"
        elif raw[:3] == b"\xef\xbb\xbf":
            self.enc = "utf-8-sig"
        try:
            text = raw.decode(self.enc)
        except UnicodeDecodeError:
            self.enc = "cp1252"  # an older Windows or Latin file: read and written back in the same encoding, so it stays editable
            try:
                text = raw.decode(self.enc)
            except UnicodeDecodeError:
                self.enc = "latin-1"
                text = raw.decode(self.enc)
            self.say("%s is not UTF-8: editing it as %s and saving it back the same way." % (os.path.basename(self.path), self.enc))
        self.crlf = "\r\n" in text[:20000]
        self.mtime = os.stat(self.path).st_mtime_ns
        self.buf.begin_not_undoable_action()
        self.buf.set_text(text.replace("\r\n", "\n"))
        self.buf.end_not_undoable_action()
        self.buf.set_modified(False)
        self.buf.place_cursor(self.buf.get_start_iter())
        self.view.set_editable(not self.readonly)
        self.save_btn.set_sensitive(not self.readonly)
        self.notice.hide()
        self._marks()
        self._status()
        self._preview()

    @property
    def dirty(self):
        return self.buf.get_modified()

    def save(self):
        if self.readonly:
            return False
        text = self.buf.get_text(self.buf.get_start_iter(), self.buf.get_end_iter(), True)
        if self.crlf:
            text = text.replace("\n", "\r\n")
        tmp = self.path + ".xerm-tmp"
        try:
            st = os.stat(self.path)
            mode = st.st_mode & 0o7777
            linked = st.st_nlink > 1
        except OSError:
            mode, linked = 0o644, False
        if linked:  # swapping in a new file would split a hard-linked file in two: write through it instead
            try:
                with open(self.path, "w", encoding=getattr(self, "enc", "utf-8"), newline="") as f:
                    f.write(text)
            except OSError as ex:
                self.say("Could not save: %s" % ex.strerror)
                return False
            self.mtime = os.stat(self.path).st_mtime_ns
            self.buf.set_modified(False)
            self.notice.hide()
            self.say("Saved %s" % os.path.basename(self.path))
            self._preview()
            return True
        try:
            with open(tmp, "w", encoding=getattr(self, "enc", "utf-8"), newline="") as f:
                f.write(text)
            os.chmod(tmp, mode)
            os.replace(tmp, self.path)  # a crash mid-save leaves the old file, never half of the new one
        except OSError as ex:
            self.say("Could not save: %s" % ex.strerror)
            try:
                os.unlink(tmp)
            except OSError:
                pass
            return False
        self.mtime = os.stat(self.path).st_mtime_ns
        self.buf.set_modified(False)
        self.notice.hide()
        self.say("Saved %s" % os.path.basename(self.path))
        self._preview()
        return True

    def _marks(self):
        self.state.set_text(("read-only" if self.readonly else "") if not self.dirty else "unsaved changes")
        self.save_btn.set_sensitive(self.dirty and not self.readonly)
        self.emit_changed()

    def _status(self):
        it = self.buf.get_iter_at_mark(self.buf.get_insert())
        lang = self.buf.get_language()
        self.status.set_text("Ln %d, Col %d   \u00b7   %d lines   \u00b7   %s   \u00b7   UTF-8   \u00b7   %s" % (
            it.get_line() + 1, it.get_line_offset() + 1, self.buf.get_line_count(), lang.get_name() if lang else "Plain text", "CRLF" if self.crlf else "LF"))

    def emit_changed(self):
        cb = getattr(self, "on_state", None)
        if cb:
            cb(self)

    def _check_disk(self):
        try:
            m = os.stat(self.path).st_mtime_ns
        except OSError:
            return False
        if m != self.mtime:
            if not self.dirty:
                self.reload()
                self.say("%s changed on disk and was reloaded." % os.path.basename(self.path))
            else:
                self.notice_label.set_text("This file changed on disk while you have unsaved edits.")
                self.notice.set_no_show_all(False)
                self.notice.show_all()
                self.mtime = m
        return False

    def _notice_response(self, _bar, rid):
        if rid == 1:
            self.reload()
        self.notice.hide()

    # --- go to line, text size ---------------------------------------------------------------------------------
    def _editor_key(self, _v, ev):
        ctrl = bool(ev.state & Gdk.ModifierType.CONTROL_MASK)
        k = Gdk.keyval_name(Gdk.keyval_to_lower(ev.keyval)) or ""
        if ctrl and k == "g":
            self.goto_line()
            return True
        if ctrl and k in ("equal", "plus", "minus", "0"):
            self._zoom_text({"minus": -1, "0": 0}.get(k, 1))
            return True
        return False

    def goto_line(self):
        d = Gtk.Dialog(title="Go to Line", transient_for=self.get_toplevel(), modal=True)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        go = d.add_button("Go", Gtk.ResponseType.OK)
        go.get_style_context().add_class("suggested")
        d.set_default_response(Gtk.ResponseType.OK)
        box = d.get_content_area()
        box.set_margin_start(12); box.set_margin_end(12); box.set_margin_top(12); box.set_margin_bottom(8)
        spin = Gtk.SpinButton.new_with_range(1, max(1, self.buf.get_line_count()), 1)
        spin.set_activates_default(True)
        box.pack_start(label("Line number (1 to %d)" % self.buf.get_line_count(), "dim"), False, False, 4)
        box.pack_start(spin, False, False, 0)
        d.show_all()
        if d.run() == Gtk.ResponseType.OK:
            it = self.buf.get_iter_at_line(int(spin.get_value()) - 1)
            self.buf.place_cursor(it)
            self.view.scroll_to_iter(it, 0.2, True, 0, 0.4)
        d.destroy()
        self.view.grab_focus()

    def _zoom_text(self, step):
        self._size = 11 if step == 0 else max(7, min(32, getattr(self, "_size", 11) + step))
        self.view.override_font(Pango.FontDescription("Ubuntu Sans Mono %d" % self._size))

    # --- find ----------------------------------------------------------------------------------------------
    def find(self):
        self.findbar.set_search_mode(True)
        self.entry.grab_focus()

    def _next(self, forward):
        if not self.ss.get_search_text():
            return
        sel = self.buf.get_selection_bounds()
        start = sel[1] if sel else self.buf.get_iter_at_mark(self.buf.get_insert())
        ok, a, b, _w = self.sc.forward2(start)
        if ok:
            self.buf.select_range(a, b)
            self.view.scroll_to_iter(a, 0.1, False, 0, 0)

    # --- preview ---------------------------------------------------------------------------------------------
    def _toggle_preview(self, btn):
        if btn.get_active() and self.web is None:
            self.web = preview_web(scripts=False)
            if self.web is None:
                self.say("Preview needs WebKit (gir1.2-webkit2-4.1).")
                return
            sw = Gtk.ScrolledWindow()
            sw.add(self.web)
            sw.set_size_request(320, -1)
            self.paned.pack2(sw, True, False)
            self.paned.show_all()
            self.paned.set_position(max(360, self.get_allocated_width() // 2))
            self.web.connect("load-changed", self._restore_scroll)
            self._preview()
        elif self.web is not None:
            self.paned.get_child2().set_visible(btn.get_active())

    def _schedule_preview(self):
        if self.web is None or not self.prev.get_active() or (self.ext in (".tex", ".latex") and dl.tex_engine()):
            return  # (a TeX build is made on open and on save, not on every key)
        if self._prev_id:
            GLib.source_remove(self._prev_id)
        self._prev_id = GLib.timeout_add(500, lambda: (self._preview(), False)[1])

    def _preview(self):
        self._prev_id = 0
        if self.web is None or not self.prev.get_active():
            return
        text = self.buf.get_text(self.buf.get_start_iter(), self.buf.get_end_iter(), True)
        folder = os.path.dirname(self.path)
        base = GLib.filename_to_uri(folder + "/", None)
        if len(text) > MAX_PREVIEW:  # building a page from megabytes of text would freeze the window
            self.web.load_html(dl.message(os.path.basename(self.path), "Too large for a live preview (over %d MB). Edit here; open the rendered file elsewhere." % (MAX_PREVIEW >> 20)), base)
            return
        # Markdown is rendered with raw HTML escaped, so scripts are safe to allow (for scroll position and Mermaid); a web page or svg
        # you are editing runs no scripts at all.
        self.web.get_settings().set_enable_javascript(self.ext in MATH_PREVIEW)
        if self.ext in (".tex", ".latex") and dl.tex_engine(text):
            self._compile_tex(text)  # a real TeX engine is installed: the preview is the compiled document, made on open and on save
            return
        if self.ext in (".tex", ".latex"):
            from . import latex_render, vendor
            page = latex_render.render_page(text, folder, vendor.have_mathjax())
            if "\\(" in page or "\\[" in page:
                self._fetch_math()
        elif self.ext in (".md", ".markdown", ".mdx"):
            from . import md_render, vendor
            if not md_render.AVAILABLE:
                page = "<pre>%s</pre>" % dl.e(text)
            else:
                mj = vendor.have_mermaid() if md_render.has_mermaid(text) else None
                page = md_render.render_page(text, folder, mj, vendor.have_mathjax())
                if md_render.has_math(text):
                    self._fetch_math()
        elif self.ext == ".svg":
            page = "<!doctype html><body style='margin:0;display:grid;place-items:center;min-height:100vh;background:#fff'>%s" % text
        else:
            page = text
        self.web.evaluate_javascript("window.scrollY", -1, None, None, None, lambda w, res, _d: self._remember(w, res, page, base), None)

    _compiling = False

    def _compile_tex(self, text):
        if self._compiling:
            return
        self._compiling = True
        self.state.set_text("compiling...")
        base = GLib.filename_to_uri(os.path.dirname(self.path) + "/", None)

        def work():
            try:
                page = dl.compile_tex(self.path, text)
            except Exception as ex:
                page = dl.message(os.path.basename(self.path), "Could not run TeX (%s)." % ex)
            GLib.idle_add(self._compiled, page, base)
        threading.Thread(target=work, daemon=True).start()

    def _compiled(self, page, base):
        self._compiling = False
        self._marks()
        if self.web is not None and page:
            self.web.load_html(page, base)
        return False

    _math_asked = False

    def _fetch_math(self):
        """Formulas need the MathJax file (kept after the first download, checked against a pinned hash). Fetch it once, then redraw."""
        from . import vendor
        if vendor.have_mathjax() or EditorTab._math_asked:
            return
        EditorTab._math_asked = True

        def work():
            ok = vendor.ensure_mathjax()
            EditorTab._math_asked = bool(ok)  # offline now: ask again next time
            GLib.idle_add(lambda: (self._preview() if ok else self.say("Formulas could not be drawn: the formula renderer could not be downloaded."), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def _remember(self, w, res, page, base):
        try:
            self._sy = int(w.evaluate_javascript_finish(res).to_double())
        except Exception:
            self._sy = 0
        self.web.load_html(page, base)

    def _restore_scroll(self, w, ev):
        WebKit2 = _webkit()
        if ev == WebKit2.LoadEvent.FINISHED and self._sy:
            w.evaluate_javascript("window.scrollTo(0, %d)" % self._sy, -1, None, None, None, None, None)

    def retheme(self, dark):
        self.buf.set_style_scheme(GtkSource.StyleSchemeManager.get_default().get_scheme(scheme_id(dark)))


class ImageTab(DocTab):
    def __init__(self, path, say):
        super().__init__(path, say)
        bar = Gtk.Box(spacing=8)
        bar.set_margin_start(8)
        bar.set_margin_end(8)
        bar.set_margin_top(4)
        bar.set_margin_bottom(4)
        self.info = label("", "dim")
        bar.pack_start(label(os.path.basename(path), "proj", ellipsize=True), True, True, 0)
        bar.pack_start(self.info, False, False, 0)
        for text, cb in (("Fit", lambda _b: self._zoom(0)), ("100%", lambda _b: self._zoom(1.0)), ("+", lambda _b: self._zoom(self.scale * 1.25)), ("−", lambda _b: self._zoom(self.scale / 1.25))):
            b = Gtk.Button(label=text)
            b.connect("clicked", cb)
            bar.pack_end(b, False, False, 0)
        self.pack_start(bar, False, False, 0)
        self.img = Gtk.Image()
        self.sw = Gtk.ScrolledWindow()
        self.sw.add(self.img)
        self.pack_start(self.sw, True, True, 0)
        self.scale, self.pb, self.anim = 0, None, None
        self.reload()
        self.sw.connect("size-allocate", lambda *_a: self.scale == 0 and self._fit())

    def reload(self):
        try:
            if self.path.lower().endswith(".gif"):
                self.anim = GdkPixbuf.PixbufAnimation.new_from_file(self.path)
                self.pb = self.anim.get_static_image()
            else:
                self.pb = GdkPixbuf.Pixbuf.new_from_file(self.path)
        except GLib.Error as ex:
            self.say("This image could not be read (%s)." % ex.message)
            return
        self.info.set_text("%d × %d" % (self.pb.get_width(), self.pb.get_height()))
        self._zoom(0)

    def _fit(self):
        if self.pb is None:
            return
        w, h = self.sw.get_allocated_width() - 4, self.sw.get_allocated_height() - 4
        if w > 50 and h > 50:
            self._show(min(1.0, w / self.pb.get_width(), h / self.pb.get_height()))

    def _zoom(self, s):
        self.scale = s
        if s == 0:
            self._fit()
        else:
            self._show(max(0.05, min(s, 8.0)))

    def _show(self, s):
        if self.anim is not None and not self.anim.is_static_image() and abs(s - 1.0) < 0.01:
            self.img.set_from_animation(self.anim)
            return
        w, h = max(1, int(self.pb.get_width() * s)), max(1, int(self.pb.get_height() * s))
        self.img.set_from_pixbuf(self.pb.scale_simple(w, h, GdkPixbuf.InterpType.BILINEAR))


class ViewTab(DocTab):
    """A document xerm reads but cannot edit as text (pdf, Word, Excel, PowerPoint, OpenDocument...): shown as a page."""

    def __init__(self, path, say):
        super().__init__(path, say)
        bar = Gtk.Box(spacing=8)
        bar.set_margin_start(8)
        bar.set_margin_end(8)
        bar.set_margin_top(4)
        bar.set_margin_bottom(4)
        bar.pack_start(label(os.path.basename(path), "proj", ellipsize=True), True, True, 0)
        self.state = label("opening...", "faint")
        bar.pack_start(self.state, False, False, 0)
        edit = Gtk.Button(label="Edit in LibreOffice" if os.path.splitext(path)[1].lower() != ".pdf" else "Open in system viewer")
        edit.connect("clicked", self._edit_outside)
        bar.pack_end(edit, False, False, 0)
        self.pack_start(bar, False, False, 0)
        self.web = preview_web(scripts=True)  # converted pages block their own scripts (policy in the page); the host needs JS for nothing but scrolling
        if self.web is None:
            self.pack_start(label("Reading documents needs WebKit (gir1.2-webkit2-4.1).", "dim"), True, True, 0)
            return
        sw = Gtk.ScrolledWindow()
        sw.add(self.web)
        self.pack_start(sw, True, True, 0)
        self.reload()

    def _edit_outside(self, _b):
        """Open the file in the system's editor (LibreOffice for office files) and show your changes here as soon as you save them there."""
        subprocess.Popen(["xdg-open", self.path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.say("Opened in your office program. Save there and this page updates by itself.")
        if getattr(self, "_watch", None):
            return
        try:
            self._seen = os.stat(self.path).st_mtime_ns
        except OSError:
            return

        def look():
            try:
                m = os.stat(self.path).st_mtime_ns
            except OSError:
                return True
            if m != self._seen:
                self._seen = m
                self.reload()
            return self.get_toplevel() is not None and self.get_parent() is not None
        self._watch = GLib.timeout_add_seconds(2, look)

    def reload(self):
        self.state.set_text("opening...")

        def work():
            name, err = dl.convert(self.path, bs.docs_dir())
            GLib.idle_add(self._ready, name, err)
        threading.Thread(target=work, daemon=True).start()

    def _ready(self, name, err):
        if self.web is None:
            return False
        if err:
            self.say(err)
            self.state.set_text("")
            return False
        try:
            page = open(os.path.join(bs.docs_dir(), name), encoding="utf-8").read()
        except OSError:
            self.state.set_text("could not open")
            return False
        self.web.load_html(page, "about:blank")
        self.state.set_text("read-only")
        return False


class DocsView(Gtk.Box):
    def __init__(self, client=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self._closed = []
        self.st = load_state()
        self.dark = bt.get(bs.settings()["theme"])["scheme"] == "dark"
        self.side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        side = self.side
        side.set_size_request(250, -1)
        side.set_margin_start(8)
        side.set_margin_top(8)
        side.set_margin_bottom(8)
        self.files = FileBrowser(self.open, on_new=self._new_file)
        side.pack_start(self.files, True, True, 0)
        self.pack_start(self._build_toolbar(), False, False, 0)
        self.pack_start(self.body, True, True, 0)
        self.body.pack_start(side, False, False, 0)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.book = Gtk.Notebook()
        self.book.set_scrollable(True)
        self.book.set_show_border(False)
        self.empty = DocsHome(self)
        self.stack = Gtk.Stack()
        self.stack.add_named(self.empty, "empty")
        self.stack.add_named(self.book, "book")
        right.pack_start(self.stack, True, True, 0)
        self.msg = label("", "faint", ellipsize=True)
        self.msg.set_margin_start(8)
        right.pack_end(self.msg, False, False, 2)
        self.body.pack_start(right, True, True, 0)
        self.tabs = {}
        self.drag_dest_set(Gtk.DestDefaults.ALL, [Gtk.TargetEntry.new("text/uri-list", 0, 0)], Gdk.DragAction.COPY)
        self.connect("drag-data-received", self._dropped)
        self._fill_recent()
        root = self.st.get("root") or os.path.expanduser("~")
        self.files.set_root(root if os.path.isdir(root) else os.path.expanduser("~"))
        self.root_label.set_text(os.path.basename(root.rstrip("/")) or root)
        self.connect("key-press-event", self._key)

    # --- the page toolbar (toolbars.md): where you are and the things you do to files --------------------------------
    def _tool(self, text, icon, tip, fn):
        b = Gtk.Button(label=text)
        b.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU))
        b.set_always_show_image(True)
        b.set_tooltip_text(tip)
        b.connect("clicked", lambda _b: fn())
        return b

    def _build_toolbar(self):
        bar = Gtk.Box(spacing=6)
        bar.get_style_context().add_class("doc-bar")
        for m in ("start", "end"):
            getattr(bar, "set_margin_" + m)(10)
        bar.set_margin_top(6)
        bar.set_margin_bottom(6)
        self.side_btn = Gtk.ToggleButton()
        self.side_btn.set_image(Gtk.Image.new_from_icon_name("view-list-symbolic", Gtk.IconSize.MENU))
        self.side_btn.set_active(True)
        self.side_btn.set_tooltip_text("Show or hide the file list (Ctrl+Shift+E)")
        self.side_btn.connect("toggled", lambda b: self.side.set_visible(b.get_active()))
        bar.pack_start(self.side_btn, False, False, 0)
        self.root_label = label("", "proj", ellipsize=True)
        self.root_label.set_margin_start(8)
        bar.pack_start(self.root_label, True, True, 0)
        bar.pack_end(self._tool("More", "view-more-symbolic", "Recent files, reload, close all", lambda: self._more_menu(self._more_btn)), False, False, 0)
        self._more_btn = bar.get_children()[-1]
        bar.pack_end(self._tool("Go to File", "edit-find-symbolic", "Jump to any file in this folder by name (Ctrl+P)", self.quick_open), False, False, 0)
        bar.pack_end(self._tool("New", "document-new-symbolic", "Create a new file (Ctrl+N)", lambda: self._new_file(None)), False, False, 0)
        self._open_btn = self._tool("Open", "document-open-symbolic", "Open a file or folder (Ctrl+O)", lambda: self._open_menu(self._open_btn))
        bar.pack_end(self._open_btn, False, False, 0)
        return bar

    def _open_menu(self, btn):
        from . import ctxmenu
        items = [("Open File\u2026", lambda: self._choose_file(None)), ("Open Folder\u2026", lambda: self._choose_folder(None))]
        rec = [p for p in self.st.get("recent", []) if os.path.isfile(p)][:8]
        if rec:
            items.append(None)
            items += [("%s   \u00b7   %s" % (os.path.basename(p), os.path.dirname(p).replace(os.path.expanduser("~"), "~")), lambda x=p: self.open(x)) for p in rec]
        ctxmenu.popup_at(btn, items)

    def _more_menu(self, btn):
        from . import ctxmenu
        items = [("Reopen Closed Tab", self._reopen, bool(self._closed)), ("Close All Tabs", self.close_all, bool(self.tabs))]
        root = self.st.get("root")
        if root:
            items += [None, ("Show Folder in Files", lambda: subprocess.Popen(["xdg-open", root], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)),
                      ("Copy Folder Path", lambda: ctxmenu.copy_text(root))]
        ctxmenu.popup_at(btn, items)

    def quick_open(self):
        """Ctrl+P: type part of a file name and open it, anywhere under the folder."""
        root = self.st.get("root") or os.path.expanduser("~")
        from .palette import Palette
        home = os.path.expanduser("~")
        items = [{"title": os.path.basename(rel), "hint": os.path.dirname(rel) or "", "keywords": rel, "run": lambda f=full: self.open(f)} for rel, full in dl.project_files(root)]
        for p in self.st.get("recent", [])[:10]:
            if os.path.isfile(p):
                items.insert(0, {"title": os.path.basename(p), "hint": "recent \u00b7 " + os.path.dirname(p).replace(home, "~"), "keywords": p, "run": lambda f=p: self.open(f)})
        Palette(self.get_toplevel(), items, lambda _u: None, placeholder="Go to file in %s" % os.path.basename(root.rstrip("/")) or root)

    def _new_file(self, folder):
        dlg = Gtk.FileChooserDialog(title="New File", transient_for=self.get_toplevel(), action=Gtk.FileChooserAction.SAVE)
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Create", Gtk.ResponseType.OK)
        dlg.set_do_overwrite_confirmation(True)
        dlg.set_current_folder(folder or self.st.get("root") or os.path.expanduser("~"))
        dlg.set_current_name("untitled.md")
        if dlg.run() == Gtk.ResponseType.OK:
            path = dlg.get_filename()
            try:
                if not os.path.exists(path):
                    open(path, "w").close()
                self.open(path)
            except OSError as e:
                self.say("Could not create the file: %s" % e.strerror)
        dlg.destroy()

    def _dropped(self, _w, _ctx, _x, _y, data, _info, _time):
        from urllib.parse import unquote, urlparse
        for u in data.get_uris():
            p = urlparse(u)
            if p.scheme == "file":
                self.open(unquote(p.path))

    def close_all(self):
        for t in list(self.tabs.values()):
            if not self.close(t):
                break

    def _reopen(self):
        while self._closed:
            p = self._closed.pop(0)
            if os.path.isfile(p) and p not in self.tabs:
                self.open(p)
                return

    def _tab_menu(self, tab, ev):
        from . import ctxmenu
        pages = list(self.tabs.values())
        pages.sort(key=lambda t: self.book.page_num(t))
        i = pages.index(tab)
        items = [("Close", lambda: self.close(tab)),
                 ("Close Other Tabs", lambda: [self.close(t) for t in pages if t is not tab], len(pages) > 1),
                 ("Close Tabs to the Right", lambda: [self.close(t) for t in pages[i + 1:]], i < len(pages) - 1), None,
                 ("Copy Path", lambda: ctxmenu.copy_text(tab.path)), ("Show in Files", lambda: subprocess.Popen(["xdg-open", os.path.dirname(tab.path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))]
        return ctxmenu.show(ev, items)

    def _step_tab(self, d):
        n = self.book.get_n_pages()
        if n > 1:
            self.book.set_current_page((self.book.get_current_page() + d) % n)

    # --- opening ----------------------------------------------------------------------------------------------
    def say(self, text):
        self.msg.set_text(text)
        GLib.timeout_add_seconds(6, lambda: (self.msg.set_text("") if self.msg.get_text() == text else None, False)[1])

    def open(self, path):
        path = os.path.realpath(path)
        if os.path.isdir(path):
            self.st["root"] = path
            save_state(self.st)
            self.files.set_root(path)
            self.root_label.set_text(os.path.basename(path.rstrip("/")) or path)
            return
        if not os.path.isfile(path):
            self.say("That file is not there any more.")
            return
        if path in self.tabs:
            self.book.set_current_page(self.book.page_num(self.tabs[path]))
            return
        ext = os.path.splitext(path)[1].lower()
        kind = dl.kind(path)
        if ext in IMAGE_EXT:
            tab = ImageTab(path, self.say)
        elif kind == "convert" and ext not in (".csv", ".tsv", ".json", ".jsonl", ".ndjson", ".ipynb"):
            tab = ViewTab(path, self.say)
        elif kind == "unknown":
            self.say("xerm cannot show %s. Opening it with the system's app." % os.path.basename(path))
            subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        else:
            tab = EditorTab(path, self.say, self.dark)
            tab.on_state = self._retitle
        self.tabs[path] = tab
        lab = Gtk.Label(label=os.path.basename(path))
        lab.set_width_chars(8)
        lab.set_max_width_chars(24)
        lab.set_ellipsize(3)
        close = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        close.set_relief(Gtk.ReliefStyle.NONE)
        close.get_style_context().add_class("compact")
        head = Gtk.Box(spacing=4)
        head.pack_start(lab, True, True, 0)
        head.pack_start(close, False, False, 0)
        head.show_all()
        head.set_tooltip_text(path)
        ev = Gtk.EventBox()
        ev.add(head)
        ev.connect("button-press-event", lambda _w, e, t=tab: self._tab_menu(t, e) if e.button == 3 else (self.close(t) if e.button == 2 else False))
        ev.show_all()
        head = ev
        tab.head_label = lab
        close.connect("clicked", lambda _b, t=tab: self.close(t))
        i = self.book.append_page(tab, head)
        self.book.set_tab_reorderable(tab, True)
        tab.show_all()
        self.book.set_current_page(i)
        self.stack.set_visible_child_name("book")
        self.st["root"] = self.st.get("root") or os.path.dirname(path)
        rec = [p for p in self.st.get("recent", []) if p != path]
        self.st["recent"] = ([path] + rec)[:20]
        self.st.setdefault("recent_ts", {})[path] = int(__import__("time").time())
        save_state(self.st)
        self._fill_recent()
        if isinstance(tab, EditorTab):
            GLib.idle_add(tab.view.grab_focus)

    def _retitle(self, tab):
        tab.head_label.set_text(("● " if tab.dirty else "") + os.path.basename(tab.path))

    def close(self, tab, ask=True):
        if ask and tab.dirty:
            r = self._ask_save(tab)
            if r == "cancel":
                return False
            if r == "save" and not tab.save():
                return False
        self._closed.insert(0, tab.path)
        del self._closed[10:]
        self.book.remove_page(self.book.page_num(tab))
        self.tabs.pop(tab.path, None)
        if not self.tabs:
            self.stack.set_visible_child_name("empty")
        return True

    def _ask_save(self, tab):
        dlg = Gtk.MessageDialog(transient_for=self.get_toplevel(), modal=True, message_type=Gtk.MessageType.QUESTION,
                                text="Save changes to %s?" % os.path.basename(tab.path))
        dlg.format_secondary_text("Your changes are lost if you do not save them.")
        dlg.add_button("Discard", Gtk.ResponseType.REJECT)
        dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dlg.add_button("Save", Gtk.ResponseType.ACCEPT)
        dlg.set_default_response(Gtk.ResponseType.ACCEPT)
        r = dlg.run()
        dlg.destroy()
        return {Gtk.ResponseType.ACCEPT: "save", Gtk.ResponseType.REJECT: "discard"}.get(r, "cancel")

    def dirty_tabs(self):
        return [t for t in self.tabs.values() if t.dirty]

    def confirm_quit(self):
        """True when the window may close: every unsaved file was saved or deliberately discarded."""
        for t in self.dirty_tabs():
            self.book.set_current_page(self.book.page_num(t))
            r = self._ask_save(t)
            if r == "cancel" or (r == "save" and not t.save()):
                return False
        return True

    # --- chooser, recent, keys -----------------------------------------------------------------------------------
    def _choose_file(self, _b):
        dlg = Gtk.FileChooserDialog(title="Open file", transient_for=self.get_toplevel(), action=Gtk.FileChooserAction.OPEN)
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Open", Gtk.ResponseType.OK)
        dlg.set_select_multiple(True)
        if self.st.get("root"):
            dlg.set_current_folder(self.st["root"])
        if dlg.run() == Gtk.ResponseType.OK:
            for f in dlg.get_filenames():
                self.open(f)
        dlg.destroy()

    def _choose_folder(self, _b):
        dlg = Gtk.FileChooserDialog(title="Open folder", transient_for=self.get_toplevel(), action=Gtk.FileChooserAction.SELECT_FOLDER)
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Open", Gtk.ResponseType.OK)
        if dlg.run() == Gtk.ResponseType.OK:
            self.open(dlg.get_filename())
        dlg.destroy()

    def _fill_recent(self):
        self.empty.fill()

    def _key(self, _w, ev):
        ctrl = bool(ev.state & Gdk.ModifierType.CONTROL_MASK)
        tab = self.book.get_nth_page(self.book.get_current_page()) if self.tabs else None
        k = Gdk.keyval_name(ev.keyval) or ""
        if ctrl and k.lower() == "s" and tab is not None:
            tab.save()
            return True
        if ctrl and k.lower() == "f" and tab is not None:
            tab.find()
            return True
        if ctrl and k.lower() == "w" and tab is not None:
            self.close(tab)
            return True
        if ctrl and k.lower() == "o":
            self._choose_file(None)
            return True
        shift = bool(ev.state & Gdk.ModifierType.SHIFT_MASK)
        if ctrl and k.lower() == "p" and not shift:
            self.quick_open()
            return True
        if ctrl and k.lower() == "n" and not shift:
            self._new_file(None)
            return True
        if ctrl and shift and k.lower() == "e":
            self.side_btn.set_active(not self.side_btn.get_active())
            return True
        if ctrl and shift and k.lower() == "t":
            self._reopen()
            return True
        if ctrl and k in ("Tab", "ISO_Left_Tab", "Page_Down", "Page_Up"):
            self._step_tab(-1 if (shift or k in ("ISO_Left_Tab", "Page_Up")) else 1)
            return True
        if ev.state & Gdk.ModifierType.MOD1_MASK and k in "123456789" and len(k) == 1 and self.tabs:
            n = min(int(k), self.book.get_n_pages()) - 1
            self.book.set_current_page(n)
            return True
        return False

    def retheme(self, dark):
        self.dark = dark
        for t in self.tabs.values():
            t.retheme(dark)
