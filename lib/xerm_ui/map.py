import subprocess
import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from . import map_logic as ml
from .board import label


def _rgb(hexs):
    c = Gdk.RGBA()
    c.parse(hexs)
    return c.red, c.green, c.blue


class Canvas(Gtk.DrawingArea):
    """The graph: dots coloured by cluster, edges by kind. Drag to pan, scroll to zoom, click to select."""

    def __init__(self, on_select):
        super().__init__()
        self.on_select = on_select
        self.nodes, self.edges, self.byid = [], [], {}
        self.kinds = set(ml.KINDS[:4])  # "edited together" is off by default: it is the noisiest layer
        self.text, self.projects = "", None
        self.sel = self.hover = None
        self.tf = ml.Transform(800, 600)
        self._drag = None
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.POINTER_MOTION_MASK
                        | Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("draw", self._draw)
        self.connect("button-press-event", self._press)
        self.connect("button-release-event", self._release)
        self.connect("motion-notify-event", self._motion)
        self.connect("scroll-event", self._scroll)
        self.connect("size-allocate", lambda _w, a: setattr(self.tf, "w", a.width) or setattr(self.tf, "h", a.height))

    def set_graph(self, nodes, edges):
        self.nodes, self.edges = nodes, edges
        self.byid = {n["id"]: n for n in nodes}
        self.queue_draw()

    def fit(self):
        self.tf = ml.Transform(self.tf.w, self.tf.h)
        self.queue_draw()

    def zoom(self, f):
        """Zoom about the middle of the view (the buttons and the + and - keys)."""
        self.tf = self.tf.zoom_at(self.tf.w / 2, self.tf.h / 2, f)
        self.queue_draw()

    def _press(self, w, ev):
        self._drag = (ev.x, ev.y, self.tf.pan, False)
        return True

    def _release(self, w, ev):
        if self._drag and not self._drag[3]:
            hit = ml.hit_node(self.nodes, self.tf, ev.x, ev.y)
            self.sel = hit
            self.on_select(hit)
            self.queue_draw()
        self._drag = None
        return True

    def _motion(self, w, ev):
        if self._drag:
            x0, y0, pan, moved = self._drag
            if moved or abs(ev.x - x0) + abs(ev.y - y0) > 4:
                self.tf.pan = (pan[0] + ev.x - x0, pan[1] + ev.y - y0)
                self._drag = (x0, y0, pan, True)
                self.queue_draw()
            return True
        hit = ml.hit_node(self.nodes, self.tf, ev.x, ev.y)
        if hit != self.hover:
            self.hover = hit
            self.set_tooltip_text((self.byid[hit]["label"] + "\n" + self.byid[hit]["project"]) if hit else None)
            self.queue_draw()
        return False

    def _scroll(self, w, ev):
        f = 1.15 if ev.direction == Gdk.ScrollDirection.UP else 1 / 1.15
        self.tf = self.tf.zoom_at(ev.x, ev.y, f)
        self.queue_draw()
        return True

    def _draw(self, w, cr):
        al = self.get_allocation()
        from . import browser_store as bs, browser_theme as bt
        th = bt.get(bs.settings()["theme"])  # the canvas follows light or dark like the rest of the window
        light = th["scheme"] == "light"
        cr.set_source_rgb(*_rgb(th["panel"] if light else th["bg"]))
        cr.paint()
        ids, active = ml.visible_nodes(self.nodes, self.text, self.projects)
        focus = self.sel or self.hover
        out, inn = ml.neighbors_of(self.edges, focus) if focus else (set(), set())
        pos = {n["id"]: self.tf.to_screen(n["x"], n["y"]) for n in self.nodes}
        cr.set_line_width(1.0)
        for e in self.edges:
            if not ml.edge_visible(e, self.kinds) or e["from"] not in pos or e["to"] not in pos:
                continue
            hot = focus in (e["from"], e["to"])
            dim = (active and not (e["from"] in ids and e["to"] in ids)) or (focus and not hot)
            r, g, b = _rgb(ml.EDGE_COLOR.get(e["kind"], "#3a4655"))
            cr.set_source_rgba(r, g, b, 0.9 if hot else (0.07 if dim else 0.35))
            (x1, y1), (x2, y2) = pos[e["from"]], pos[e["to"]]
            cr.move_to(x1, y1)
            cr.line_to(x2, y2)
            cr.stroke()
        for n in self.nodes:
            x, y = pos[n["id"]]
            if x < -20 or y < -20 or x > al.width + 20 or y > al.height + 20:
                continue
            r, g, b = _rgb(ml.color_for(n.get("community", 0)))
            near = n["id"] == focus or n["id"] in out or n["id"] in inn
            dim = (active and n["id"] not in ids) or (focus and not near)
            cr.set_source_rgba(r, g, b, 0.18 if dim else 1.0)
            cr.arc(x, y, ml.radius(n.get("degree", 0)) * (1.5 if n["id"] == focus else 1.0), 0, 6.2832)
            cr.fill()
            if n["id"] == self.sel:
                cr.set_source_rgb(*_rgb(th["text"]))
                cr.set_line_width(2)
                cr.arc(x, y, ml.radius(n.get("degree", 0)) * 1.5 + 2, 0, 6.2832)
                cr.stroke()
        cr.select_font_face("Inter")
        cr.set_font_size(11)
        labelled = [n for n in self.nodes if n["id"] == focus or n["id"] in out or n["id"] in inn or (self.tf.zoom > 2.2 and n.get("degree", 0) >= 3)]
        for n in labelled[:60]:
            x, y = pos[n["id"]]
            cr.set_source_rgb(*_rgb(th["text"] if n["id"] == focus else th["dim"]))
            cr.move_to(x + ml.radius(n.get("degree", 0)) + 4, y + 4)
            cr.show_text(n["label"].rsplit("/", 1)[-1])


class MapView(Gtk.Box):
    """How your files connect: dots are files (coloured by cluster), lines are imports, uses, links and shared concepts.
    Click a dot to see what it touches; filter by name; choose which kinds of connection to show."""

    def __init__(self, client):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.client = client
        self.data = {}
        top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for m in ("start", "end"):
            getattr(top, "set_margin_" + m)(32)
        top.set_margin_top(20)
        from .pagehead import page_header
        head, self.title, self.sub = page_header("Map", "")
        self.canvas = Canvas(self._select)
        show = Gtk.Button(label="Show")
        show.set_image(Gtk.Image.new_from_icon_name("view-list-symbolic", Gtk.IconSize.MENU))
        show.set_always_show_image(True)
        show.set_valign(Gtk.Align.CENTER)
        show.set_tooltip_text("Choose which kinds of connection to draw")
        show.connect("clicked", self._show_menu)
        zin = Gtk.Button.new_from_icon_name("zoom-in-symbolic", Gtk.IconSize.MENU)
        zout = Gtk.Button.new_from_icon_name("zoom-out-symbolic", Gtk.IconSize.MENU)
        fit = Gtk.Button(label="Fit")
        for b, tip, fn in ((zin, "Zoom in (+)", lambda: self.canvas.zoom(1.25)), (zout, "Zoom out (\u2212)", lambda: self.canvas.zoom(0.8)), (fit, "Show everything (0)", self.canvas.fit)):
            b.set_valign(Gtk.Align.CENTER)
            b.set_tooltip_text(tip)
            b.connect("clicked", lambda _b, f=fn: f())
        for b in (show, zin, zout, fit):
            head.pack_end(b, False, False, 2)
        top.pack_start(head, False, False, 0)
        row = Gtk.Box(spacing=14)
        row.set_margin_bottom(8)
        self.find = Gtk.SearchEntry(placeholder_text="Filter files by name")
        self.find.set_size_request(260, -1)
        self.find.connect("search-changed", self._filter)
        row.pack_start(self.find, False, False, 0)
        self.legend = Gtk.Box(spacing=12)  # what each line colour means, in words as well as colour
        row.pack_start(self.legend, False, False, 0)
        top.pack_start(row, False, False, 0)
        self.pack_start(top, False, False, 0)
        body = Gtk.Box()
        over = Gtk.Overlay()
        over.add(self.canvas)
        self.empty = label("Mapping your projects\u2026", "dim")
        self.empty.set_halign(Gtk.Align.CENTER)
        self.empty.set_valign(Gtk.Align.CENTER)
        self.empty.set_line_wrap(True)
        self.empty.set_max_width_chars(48)
        over.add_overlay(self.empty)
        body.pack_start(over, True, True, 0)
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        side.set_size_request(300, -1)
        side.get_style_context().add_class("panel")
        self.side_title = label("Click a dot to see what it is connected to.", "dim")
        self.side_title.set_line_wrap(True)
        side.pack_start(self.side_title, False, False, 0)
        self.actions = Gtk.Box(spacing=6)
        self.actions.set_no_show_all(True)
        self.doc_btn = Gtk.Button(label="Open")
        self.doc_btn.set_tooltip_text("Open this file in xerm (Documents)")
        self.doc_btn.get_style_context().add_class("suggested")
        self.doc_btn.connect("clicked", self._open_doc)
        self.open_btn = Gtk.Button(label="Sublime")
        self.open_btn.set_tooltip_text("Open this file in Sublime Text at its first symbol")
        self.open_btn.connect("clicked", self._open)
        copy = Gtk.Button(label="Copy Path")
        copy.connect("clicked", lambda _b: self.sel_path and __import__("xerm_ui.ctxmenu", fromlist=["x"]).copy_text(self.sel_path))
        for b in (self.doc_btn, self.open_btn, copy):
            self.actions.pack_start(b, False, False, 0)
        side.pack_start(self.actions, False, False, 6)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.detail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        sw.add(self.detail)
        side.pack_start(sw, True, True, 0)
        body.pack_start(side, False, False, 0)
        self.pack_start(body, True, True, 0)
        self.sel_path, self.sel_line = None, None
        self._legend()
        self.connect("key-press-event", self._key)
        self.refresh()
        GLib.timeout_add_seconds(30, lambda: (self.refresh() if self.get_mapped() else None) or True)
        self.connect("map", lambda _w: self.refresh())

    def _legend(self):
        for c in self.legend.get_children():
            self.legend.remove(c)
        for k in ml.KINDS:
            if k in self.canvas.kinds:
                dot = Gtk.Label(label="\u25a0")
                from .hours import _rgba
                dot.override_color(Gtk.StateFlags.NORMAL, _rgba(ml.EDGE_COLOR[k]))
                item = Gtk.Box(spacing=4)
                item.pack_start(dot, False, False, 0)
                item.pack_start(label(ml.KIND_LABEL[k], "dim"), False, False, 0)
                self.legend.pack_start(item, False, False, 0)
        self.legend.show_all()

    def _show_menu(self, btn):
        pop = Gtk.Popover.new(btn)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        for m in ("start", "end", "top", "bottom"):
            getattr(box, "set_margin_" + m)(10)
        box.pack_start(label("Show connections", "panel-h"), False, False, 0)
        for k in ml.KINDS:
            cb = Gtk.CheckButton(label=ml.KIND_LABEL[k])
            cb.set_active(k in self.canvas.kinds)
            cb.connect("toggled", lambda w, k=k: self._kind(k, w.get_active()))
            box.pack_start(cb, False, False, 0)
        box.pack_start(label("\u201cEdited together\u201d is the busiest layer, so it starts off.", "faint"), False, False, 4)
        pop.add(box)
        box.show_all()
        pop.popup()

    def _key(self, _w, ev):
        k = Gdk.keyval_name(ev.keyval) or ""
        if k in ("plus", "equal", "KP_Add"):
            self.canvas.zoom(1.25)
        elif k in ("minus", "KP_Subtract"):
            self.canvas.zoom(0.8)
        elif k in ("0", "KP_0"):
            self.canvas.fit()
        else:
            return False
        return True

    def _kind(self, k, on):
        (self.canvas.kinds.add if on else self.canvas.kinds.discard)(k)
        self.canvas.queue_draw()
        self._legend()

    def _filter(self, e):
        self.canvas.text = e.get_text()
        self.canvas.queue_draw()

    def _bg(self, op, args, done):
        def work():
            try:
                res, err = self.client.call(op, args), ""
            except RuntimeError as e:
                res, err = None, str(e)
            GLib.idle_add(lambda: (done(res, err), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def refresh(self):
        self._bg("graph.get", None, self._got)

    def _got(self, res, err):
        if err or not res:
            self.sub.set_text(err or "")
            self.empty.set_text(err or "The map is not available right now.")
            self.empty.show()
            return
        if res.get("building"):
            self.sub.set_text("Mapping your projects…")
            self.empty.set_text("Mapping your projects\u2026 this takes a few seconds the first time.")
            self.empty.show()
            GLib.timeout_add_seconds(2, lambda: (self.refresh(), False)[1])
            return
        nodes, edges = res.get("nodes") or [], res.get("edges") or []
        self.canvas.set_graph(nodes, edges)
        self.empty.set_visible(not nodes)
        self.empty.set_text("No files mapped yet. Start an agent in a project and its files appear here, joined by what imports what.")
        cl = res.get("communities") or []
        big = [c for c in cl if c["size"] > 1]
        txt = "%d files · %d connections · %d clusters" % (len(nodes), len(edges), len(big))
        if res.get("truncated"):
            txt += " · showing the first 2,000 files"
        self.sub.set_text(txt)

    def _select(self, nid):
        for c in self.detail.get_children():
            self.detail.remove(c)
        self.sel_path = nid
        if not nid:
            self.side_title.set_text("Click a dot to see what it is connected to.")
            self.actions.hide()
            return
        self._bg("graph.node", {"id": nid}, self._node)

    def _node(self, res, err):
        if err or not res:
            self.side_title.set_text(err or "")
            return
        n = res["node"]
        self.side_title.set_text("%s\n%s" % (n["label"], n["project"]))
        self.side_title.get_style_context().add_class("proj")
        self.actions.set_no_show_all(False)
        self.actions.show_all()
        self.sel_line = None

        def section(title, rows, css="mono", click=False):
            if not rows:
                return
            self.detail.pack_start(label(title, "panel-h"), False, False, 0)
            for text, target in rows[:40]:
                l = label(text, css, True)
                if click and target:
                    b = Gtk.Button(label=text)
                    b.set_relief(Gtk.ReliefStyle.NONE)
                    b.get_child().set_xalign(0.0)
                    b.connect("clicked", lambda _b, t=target: self._jump(t))
                    self.detail.pack_start(b, False, False, 0)
                else:
                    self.detail.pack_start(l, False, False, 0)
        syms = n.get("symbols") or []
        section("SYMBOLS", [("%d  %s %s" % (s["line"], s["kind"], s["name"]), None) for s in syms])
        short = lambda p: p.replace(n["project"] + "/", "", 1) if False else p.rsplit("/", 2)[-2] + "/" + p.rsplit("/", 1)[-1]
        section("USED BY", [("%s  (%s)" % (short(e["other"]), e["kind"]), e["other"]) for e in res.get("in") or []], "dim", True)
        section("USES", [("%s  (%s)" % (short(e["other"]), e["kind"]), e["other"]) for e in res.get("out") or []], "dim", True)
        imp = res.get("impact") or []
        if imp:
            self.detail.pack_start(label("A change here may affect %d file%s" % (len(imp), "" if len(imp) == 1 else "s"), "faint"), False, False, 8)
        if syms:
            self.sel_line = syms[0]["line"]
        self.detail.show_all()

    def _jump(self, nid):
        self.canvas.sel = nid
        self.canvas.queue_draw()
        self._select(nid)

    def _open_doc(self, _b):
        if self.sel_path and str(self.sel_path).startswith("/"):
            from . import openurl
            openurl.open_file(self.sel_path)

    def _open(self, _b):
        if self.sel_path:
            try:
                subprocess.Popen(["subl", ml.subl_arg(self.sel_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                self.sub.set_text("Sublime's subl command was not found")
