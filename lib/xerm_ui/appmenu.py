"""xerm's menu: every command in one place, in the usual order (the-menu-bar.md). Linux has no global menu bar, so the Commands
button opens this. `tree(app)` is plain data (title, [(label, shortcut, callback, enabled)] or None for a separator) so it is testable."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

SHORTCUTS = (
    ("Commands", (("Command palette", "Ctrl+Shift+P"), ("Find anything", "Ctrl+K or /"), ("Settings", "Ctrl+,"), ("Hide or show the sidebar", "Ctrl+B"))),
    ("Pages", (("Go to page 1 to 9", "1 to 9"), ("Back to the Board from an agent", "Ctrl+Alt+Left"), ("Next or previous agent", "Ctrl+Alt+Down / Up"))),
    ("Tasks and Documents", (("New task or note", "Ctrl+N"), ("Go to file", "Ctrl+P"), ("Search in files", "Ctrl+Shift+F"), ("Go to symbol", "Ctrl+Shift+O"), ("Show hidden files", "Ctrl+H"), ("Reopen closed tab", "Ctrl+Shift+T"))),
    ("Terminal", (("Copy", "Ctrl+C with a selection"), ("Paste", "Ctrl+V"), ("Find in terminal", "Ctrl+Shift+F"), ("Zoom", "Ctrl+Plus / Minus / 0"))),
    ("Browser", (("New tab", "Ctrl+T"), ("New private tab", "Ctrl+Shift+N"), ("Address bar", "Ctrl+L"), ("Find in page", "Ctrl+F"), ("Bookmark", "Ctrl+D"), ("History", "Ctrl+H"), ("Next tab", "Ctrl+Tab"))),
)


def tree(app):
    from . import browser_theme as bt
    pages = [(key, title) for key, title, _i in __import__("xerm_ui.app", fromlist=["SECTIONS"]).SECTIONS]
    shown = getattr(app, "_rail_shown", [k for k, _t in pages])
    titles = dict(pages)
    on_agent = app.stack.get_visible_child_name() == "agent"
    live = on_agent and getattr(app.agent, "sid", None)
    go = [(titles[k], str(i) if i <= 9 else "", lambda k=k: app.buttons[k].set_active(True), True) for i, k in enumerate(shown, 1) if k in titles]
    return [
        ("xerm", [("About xerm", "", app.show_about, True), None, ("Settings…", "Ctrl+,", app._open_settings, True), None, ("Quit xerm", "Ctrl+Q", app.get_application().quit, True)]),
        ("File", [("New Agent…", "", app.new_agent, True), ("New Task…", "Ctrl+N", lambda: app.palette_run("New task"), True), ("New Note…", "", lambda: app.palette_run("New note"), True),
                  ("New Browser Tab", "", lambda: app._open_in_browser(""), True), None,
                  ("Go to File…", "Ctrl+P", lambda: app.palette_run("Go to file in Documents"), True)]),
        ("Edit", [("Find Anything…", "Ctrl+K", app.search.grab_focus, True), ("Command Palette…", "Ctrl+Shift+P", app.open_palette, True),
                  ("Search in Files…", "Ctrl+Shift+F", lambda: app.palette_run("Search in files"), True)]),
        ("View", [("Hide or Show Sidebar", "Ctrl+B", app.toggle_rail, True), ("Glance Window", "", app.open_glance, True), None]
         + [("Appearance: %s" % t["label"], "", lambda k=k: app.apply_theme(k), True) for k, t in bt.THEMES.items()]),
        ("Go", go + [None, ("Back to the Board", "Ctrl+Alt+Left", lambda: app.buttons["board"].set_active(True), True)]),
        ("Agent", [("Interrupt", "", lambda: app.agent._interrupt(), bool(live)), ("Approve All Waiting…", "", app._approve_all, True),
                   ("Close Idle Agents…", "", lambda: app.board.idle_btn.emit("clicked"), app.board.idle_btn.get_visible()), None,
                   ("Copy Session ID", "", lambda: __import__("xerm_ui.ctxmenu", fromlist=["x"]).copy_text(app.agent.sid), bool(live))]),
        ("Help", [("Keyboard Shortcuts", "", app.show_shortcuts, True), ("xerm on GitHub", "", lambda: app.open_url("https://github.com/dev-tyta/xerm"), True)]),
    ]


def popup(app, widget):
    """Open the menu under `widget`: top-level titles with their commands in submenus."""
    menu = Gtk.Menu()
    for title, items in tree(app):
        head = Gtk.MenuItem(label=title)
        sub = Gtk.Menu()
        for it in items:
            if it is None:
                sub.append(Gtk.SeparatorMenuItem())
                continue
            label, accel, fn, enabled = it
            mi = Gtk.MenuItem()
            box = Gtk.Box(spacing=24)
            box.pack_start(Gtk.Label(label=label, xalign=0.0), True, True, 0)
            if accel:
                a = Gtk.Label(label=accel, xalign=1.0)
                a.get_style_context().add_class("faint")
                box.pack_end(a, False, False, 0)
            mi.add(box)
            mi.set_sensitive(enabled)
            mi.connect("activate", lambda _m, f=fn: f())
            sub.append(mi)
        head.set_submenu(sub)
        menu.append(head)
    menu.show_all()
    menu.popup_at_widget(widget, 8, 6, None)  # below the button, aligned to its right edge


def shortcuts_dialog(parent):
    d = Gtk.Dialog(title="Keyboard Shortcuts", transient_for=parent, modal=True)
    d.add_button("Close", Gtk.ResponseType.CLOSE)
    d.set_default_size(520, 560)
    sw = Gtk.ScrolledWindow()
    sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    for m in ("start", "end", "top", "bottom"):
        getattr(box, "set_margin_" + m)(18)
    from .board import label
    for group, rows in SHORTCUTS:
        h = label(group, "sect")
        h.set_margin_top(10)
        box.pack_start(h, False, False, 2)
        for what, keys in rows:
            row = Gtk.Box(spacing=12)
            row.pack_start(label(what, ""), True, True, 0)
            row.pack_end(label(keys, "dim"), False, False, 0)
            box.pack_start(row, False, False, 0)
    sw.add(box)
    d.get_content_area().pack_start(sw, True, True, 0)
    d.show_all()
    d.run()
    d.destroy()
