"""Builds the xerm logo kit (status stack mark) into this folder. Run with a Python that has fontTools:
    python3 build.py        (wordmark outlined from Inter SemiBold, OFL licence)"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.expanduser("~/.local/share/fonts/Inter/Inter-SemiBold.ttf")
DARK_BG, TEXT, ACCENT = "#0f141a", "#e7ecf2", "#5aa9ff"
LIGHT_INK, LIGHT_ACCENT = "#0f141a", "#1760d6"


def clip(pts, k, side):
    """Part of a convex polygon where side*(x+y-k) >= 0."""
    f = lambda p: side * (p[0] + p[1] - k)
    out = []
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        fa, fb = f(a), f(b)
        if fa >= 0:
            out.append(a)
        if (fa >= 0) != (fb >= 0):
            t = fa / (fa - fb)
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def d(poly):
    return "M" + " L".join("%.2f %.2f" % p for p in poly) + " Z"


def stack(bars, x0=30, x1=226, g=15):
    """(bar path, slash path): three bars cut by a '/' gap of half-width g; the gap is returned as its own path."""
    bar, slash = [], []
    for y0, y1 in bars:
        rect = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        for side, k in ((-1, 256 - g), (1, 256 + g)):
            p = clip(rect, k, side)
            if len(p) >= 3:
                bar.append(d(p))
        mid = clip(clip(rect, 256 - g, 1), 256 + g, -1)
        if len(mid) >= 3:
            slash.append(d(mid))
    return " ".join(bar), " ".join(slash)


BARS = [(48, 90), (107, 149), (166, 208)]
BARS_SMALL = [(40, 90), (103, 153), (166, 216)]  # thicker bars and a wider slash so 16 px keeps the idea


def svg(w, h, body, title, vb=None):
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="%s" width="%s" height="%s"><title>%s</title>%s</svg>\n' % (vb or "0 0 %s %s" % (w, h), w, h, title, body)


def mark(ink, accent, bars=BARS, g=15, transform=""):
    b, s = stack(bars, g=g)
    t = ' transform="%s"' % transform if transform else ""
    return '<g%s><path d="%s" fill="%s"/>%s</g>' % (t, b, ink, ('<path d="%s" fill="%s"/>' % (s, accent)) if accent else "")


def write(name, text):
    open(os.path.join(HERE, name), "w").write(text)


# --- the mark ----------------------------------------------------------------------------------------------------
write("mark-black.svg", svg(256, 256, mark("#000", None), "xerm mark, black"))
write("mark-white.svg", svg(256, 256, mark("#fff", None), "xerm mark, white"))
write("mark-color-dark.svg", svg(256, 256, mark(TEXT, ACCENT), "xerm mark for dark backgrounds"))
write("mark-color-light.svg", svg(256, 256, mark(LIGHT_INK, LIGHT_ACCENT), "xerm mark for light backgrounds"))
write("mark-small.svg", svg(256, 256, mark("#000", None, BARS_SMALL, 19), "xerm mark, small-size cut"))

# --- the app icon: the mark on a dark rounded tile -------------------------------------------------------------
def tile(bars, g, scale):
    off = 128 * (1 - scale)
    return ('<rect x="8" y="8" width="240" height="240" rx="56" fill="%s"/>' % DARK_BG) + mark(TEXT, ACCENT, bars, g, "translate(%.1f %.1f) scale(%.3f)" % (off, off, scale))


write("icon.svg", svg(256, 256, tile(BARS, 15, 0.64), "xerm app icon"))
write("icon-small.svg", svg(256, 256, tile(BARS_SMALL, 19, 0.72), "xerm app icon, small-size cut"))

# --- the wordmark, outlined from the font so it needs no font at use --------------------------------------------
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

font = TTFont(FONT)
gs, cmap, hmtx = font.getGlyphSet(), font.getBestCmap(), font["hmtx"]
upm, xh = font["head"].unitsPerEm, font["OS/2"].sxHeight
TARGET_XH = 104.0                      # x-height of the wordmark in mark units (the mark is 256 tall)
sc = TARGET_XH / xh
TRACK = -0.012 * upm                   # tight, optical
x = 0.0
paths = []
for ch in "xerm":
    name = cmap[ord(ch)]
    pen = SVGPathPen(gs)
    gs[name].draw(TransformPen(pen, (sc, 0, 0, -sc, x * sc, 0)))
    paths.append(pen.getCommands())
    x += hmtx[name][0] + TRACK
word_w = (x - TRACK) * sc
word_d = " ".join(paths)
# bounding box of the outlined word to place it exactly
from fontTools.pens.boundsPen import BoundsPen
bp = BoundsPen(gs)
x = 0.0
minx = miny = 1e9
maxx = maxy = -1e9
for ch in "xerm":
    name = cmap[ord(ch)]
    b = BoundsPen(gs)
    gs[name].draw(TransformPen(b, (sc, 0, 0, -sc, x * sc, 0)))
    if b.bounds:
        minx, miny, maxx, maxy = min(minx, b.bounds[0]), min(miny, b.bounds[1]), max(maxx, b.bounds[2]), max(maxy, b.bounds[3])
    x += hmtx[name][0] + TRACK
ww, wh = maxx - minx, maxy - miny


def word(fill, tx, ty):
    return '<path transform="translate(%.2f %.2f)" d="%s" fill="%s"/>' % (tx - minx, ty - miny, word_d, fill)


GAP = 64
horiz_w = 256 + GAP + ww
ty = 128 - wh / 2
write("lockup-horizontal-dark.svg", svg(round(horiz_w), 256, mark(TEXT, ACCENT) + word(TEXT, 256 + GAP, ty), "xerm logo, horizontal, for dark backgrounds"))
write("lockup-horizontal-light.svg", svg(round(horiz_w), 256, mark(LIGHT_INK, LIGHT_ACCENT) + word(LIGHT_INK, 256 + GAP, ty), "xerm logo, horizontal, for light backgrounds"))
write("lockup-horizontal-black.svg", svg(round(horiz_w), 256, mark("#000", None) + word("#000", 256 + GAP, ty), "xerm logo, horizontal, black"))
write("lockup-horizontal-white.svg", svg(round(horiz_w), 256, mark("#fff", None) + word("#fff", 256 + GAP, ty), "xerm logo, horizontal, white"))
stack_w = max(256, ww)
stack_h = 256 + 52 + wh
write("lockup-stacked-dark.svg", svg(round(stack_w), round(stack_h), '<g transform="translate(%.1f 0)">%s</g>' % ((stack_w - 256) / 2, mark(TEXT, ACCENT)) + word(TEXT, (stack_w - ww) / 2, 256 + 52), "xerm logo, stacked, for dark backgrounds"))
write("lockup-stacked-light.svg", svg(round(stack_w), round(stack_h), '<g transform="translate(%.1f 0)">%s</g>' % ((stack_w - 256) / 2, mark(LIGHT_INK, LIGHT_ACCENT)) + word(LIGHT_INK, (stack_w - ww) / 2, 256 + 52), "xerm logo, stacked, for light backgrounds"))
write("wordmark-black.svg", svg(round(ww), round(wh), word("#000", 0, 0), "xerm wordmark"))
print("built", round(horiz_w), "x 256 lockup; wordmark", round(ww), "x", round(wh))

# --- the logo as Python strings, so the window and the pages carry it without extra files ---------------------------
def read(name):
    return open(os.path.join(HERE, name)).read().strip()


mod = os.path.join(HERE, "..", "..", "..", "lib", "xerm_ui", "logo_art.py")
with open(mod, "w") as f:
    f.write('"""The xerm logo as SVG text (generated by docs/logo/kit/build.py; do not edit)."""\n')
    for const, name in (("MARK_DARK", "mark-color-dark.svg"), ("MARK_LIGHT", "mark-color-light.svg"), ("LOCKUP_DARK", "lockup-horizontal-dark.svg"),
                        ("LOCKUP_LIGHT", "lockup-horizontal-light.svg"), ("ICON", "icon-small.svg")):
        f.write("%s = %r\n" % (const, read(name)))
print("wrote lib/xerm_ui/logo_art.py")
