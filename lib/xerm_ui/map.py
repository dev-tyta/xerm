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
        cr.set_source_rgb(*_rgb("#0f1216"))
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
                cr.set_source_rgb(1, 1, 1)
                cr.set_line_width(2)
                cr.arc(x, y, ml.radius(n.get("degree", 0)) * 1.5 + 2, 0, 6.2832)
                cr.stroke()
        cr.select_font_face("Inter")
        cr.set_font_size(11)
        labelled = [n for n in self.nodes if n["id"] == focus or n["id"] in out or n["id"] in inn or (self.tf.zoom > 2.2 and n.get("degree", 0) >= 3)]
        for n in labelled[:60]:
            x, y = pos[n["id"]]
            cr.set_source_rgb(*_rgb("#e7ecf2" if n["id"] == focus else "#9aa7b6"))
            cr.move_to(x + ml.radius(n.get("degree", 0)) + 4, y + 4)
            cr.show_text(n["label"].rsplit("/", 1)[-1])


class MapView(Gtk.Box):
    def __init__(self, client):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.client = client
        self.data = {}
        bar = Gtk.Box(spacing=10)
        bar.set_margin_start(16)
        bar.set_margin_end(16)
        bar.set_margin_top(12)
        bar.set_margin_bottom(10)
        self.title = label("Map", "title")
        bar.pack_start(self.title, False, False, 0)
        self.sub = label("", "faint")
        bar.pack_start(self.sub, False, False, 8)
        self.find = Gtk.SearchEntry(placeholder_text="Filter files")
        self.find.set_size_request(240, -1)
        self.find.connect("search-changed", self._filter)
        bar.pack_end(self.find, False, False, 0)
        fit = Gtk.Button(label="Fit")
        fit.connect("clicked", lambda _b: self.canvas.fit())
        bar.pack_end(fit, False, False, 0)
        for k in ml.KINDS:
            cb = Gtk.CheckButton(label=ml.KIND_LABEL[k])
            cb.set_active(k in ("import", "uses", "link", "concept"))
            cb.connect("toggled", lambda w, k=k: self._kind(k, w.get_active()))
            bar.pack_end(cb, False, False, 4)
        self.pack_start(bar, False, False, 0)
        body = Gtk.Box()
        self.canvas = Canvas(self._select)
        body.pack_start(self.canvas, True, True, 0)
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        side.set_size_request(300, -1)
        side.get_style_context().add_class("panel")
        self.side_title = label("Click a dot to see what it is connected to.", "dim")
        self.side_title.set_line_wrap(True)
        side.pack_start(self.side_title, False, False, 0)
        self.open_btn = Gtk.Button(label="Open in Sublime")
        self.open_btn.set_no_show_all(True)
        self.open_btn.connect("clicked", self._open)
        side.pack_start(self.open_btn, False, False, 6)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.detail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        sw.add(self.detail)
        side.pack_start(sw, True, True, 0)
        body.pack_start(side, False, False, 0)
        self.pack_start(body, True, True, 0)
        self.sel_path, self.sel_line = None, None
        self.refresh()
        GLib.timeout_add_seconds(30, lambda: (self.refresh() if self.get_mapped() else None) or True)
        self.connect("map", lambda _w: self.refresh())

    def _kind(self, k, on):
        (self.canvas.kinds.add if on else self.canvas.kinds.discard)(k)
        self.canvas.queue_draw()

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
            return
        if res.get("building"):
            self.sub.set_text("Mapping your projects…")
            GLib.timeout_add_seconds(2, lambda: (self.refresh(), False)[1])
            return
        nodes, edges = res.get("nodes") or [], res.get("edges") or []
        self.canvas.set_graph(nodes, edges)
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
            self.open_btn.hide()
            return
        self._bg("graph.node", {"id": nid}, self._node)

    def _node(self, res, err):
        if err or not res:
            self.side_title.set_text(err or "")
            return
        n = res["node"]
        self.side_title.set_text("%s\n%s" % (n["label"], n["project"]))
        self.side_title.get_style_context().add_class("proj")
        self.open_btn.show()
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

    def _open(self, _b):
        if self.sel_path:
            try:
                subprocess.Popen(["subl", ml.subl_arg(self.sel_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                self.sub.set_text("Sublime's subl command was not found")
