"""Map screen geometry and filtering without GTK (unit-tested)."""
import math

PALETTE = ["#6ea8ff", "#52c28b", "#c9a0ff", "#f0b54a", "#ff7a70", "#5fd0d6", "#9aa7b6", "#e58bd0"]
EDGE_COLOR = {"import": "#4b6a99", "uses": "#3f7a62", "link": "#8a7340", "concept": "#a0607a", "edited": "#6e5a92"}
KINDS = ["import", "uses", "link", "concept", "edited"]
KIND_LABEL = {"import": "Imports", "uses": "Uses", "link": "Links", "concept": "Concepts", "edited": "Edited together"}


def color_for(community):
    return PALETTE[int(community) % len(PALETTE)]


def radius(degree):
    """Bigger dot for better-connected files, capped so hubs do not hide their neighbours."""
    return 3.0 + min(math.sqrt(max(degree, 0)) * 1.4, 9.0)


class Transform:
    """World (0..1) -> screen. zoom 1.0 fits the canvas; pan in pixels."""

    def __init__(self, width, height, zoom=1.0, pan=(0.0, 0.0)):
        self.w, self.h, self.zoom, self.pan = width, height, zoom, pan

    def to_screen(self, x, y):
        s = min(self.w, self.h) * 0.9 * self.zoom
        return ((x - 0.5) * s + self.w / 2 + self.pan[0], (y - 0.5) * s + self.h / 2 + self.pan[1])

    def to_world(self, px, py):
        s = min(self.w, self.h) * 0.9 * self.zoom
        return ((px - self.w / 2 - self.pan[0]) / s + 0.5, (py - self.h / 2 - self.pan[1]) / s + 0.5)

    def zoom_at(self, px, py, factor):
        """New transform zoomed by factor keeping the world point under (px, py) fixed."""
        wx, wy = self.to_world(px, py)
        z = min(max(self.zoom * factor, 0.3), 12.0)
        t = Transform(self.w, self.h, z, self.pan)
        sx, sy = t.to_screen(wx, wy)
        t.pan = (self.pan[0] + px - sx, self.pan[1] + py - sy)
        return t


def hit_node(nodes, tf, px, py, slack=3.0):
    """Id of the node under the pointer (the smallest distance wins), or None."""
    best, bd = None, None
    for n in nodes:
        sx, sy = tf.to_screen(n["x"], n["y"])
        d = math.hypot(sx - px, sy - py)
        if d <= radius(n.get("degree", 0)) + slack and (bd is None or d < bd):
            best, bd = n["id"], d
    return best


def visible_nodes(nodes, text="", projects=None):
    """(set of ids that match, True when a filter is active). Matching is on the path, case-insensitive."""
    t = (text or "").strip().lower()
    ids = set()
    for n in nodes:
        if projects and n.get("project") not in projects:
            continue
        if not t or t in n["label"].lower():
            ids.add(n["id"])
    active = bool(t) or bool(projects)
    return ids, active


def edge_visible(edge, kinds):
    return edge.get("kind") in kinds


def neighbors_of(edges, node_id):
    """(ids this node points to, ids pointing at it) for highlighting the selection."""
    out = {e["to"] for e in edges if e["from"] == node_id}
    inn = {e["from"] for e in edges if e["to"] == node_id}
    return out, inn


def subl_arg(path, line=None):
    return "%s:%d" % (path, line) if line else path
