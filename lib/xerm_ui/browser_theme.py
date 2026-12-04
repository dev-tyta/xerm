"""Browser themes: one palette drives the browser's own chrome (toolbar, tabs) and the pages xerm draws (new tab,
error page). Pure data and string building, no GTK, so it is unit-tested."""

THEMES = {
    "xerm": {"label": "xerm", "scheme": "dark", "bg": "#0f141a", "panel": "#151a20", "raised": "#1b222b", "line": "#262e38",
             "text": "#e7ecf2", "dim": "#8d9aa9", "faint": "#6a7786", "accent": "#5aa9ff", "on_accent": "#07121f", "danger": "#ff8a7a", "ok": "#6fd39a"},
    "graphite": {"label": "Graphite", "scheme": "dark", "bg": "#121212", "panel": "#181818", "raised": "#212121", "line": "#2e2e2e",
                 "text": "#ececec", "dim": "#9c9c9c", "faint": "#767676", "accent": "#b8a4ff", "on_accent": "#14101f", "danger": "#ff8f8f", "ok": "#7ed6a0"},
    "moss": {"label": "Moss", "scheme": "dark", "bg": "#0e1411", "panel": "#131b17", "raised": "#19231e", "line": "#25322b",
             "text": "#e3ece7", "dim": "#86998f", "faint": "#65776d", "accent": "#5fd0a0", "on_accent": "#06170f", "danger": "#ff9a88", "ok": "#5fd0a0"},
    "ember": {"label": "Ember", "scheme": "dark", "bg": "#16120e", "panel": "#1c1713", "raised": "#251f19", "line": "#352c23",
              "text": "#f1e8dd", "dim": "#a29383", "faint": "#7d6f61", "accent": "#ff9d4d", "on_accent": "#1f1203", "danger": "#ff8470", "ok": "#9ed67e"},
    "aurora": {"label": "Aurora \u00b7 motion", "scheme": "dark", "motion": "aurora", "bg": "#0b1017", "panel": "#111823", "raised": "#18212e", "line": "#233044",
               "text": "#e8eef6", "dim": "#8fa0b4", "faint": "#6d7d92", "accent": "#6cb8ff", "on_accent": "#06121f", "danger": "#ff8c7c", "ok": "#6fd39a"},
    "grid": {"label": "Grid drift \u00b7 motion", "scheme": "dark", "motion": "grid", "bg": "#0d1014", "panel": "#13171d", "raised": "#1a1f27", "line": "#262d38",
             "text": "#e6ebf1", "dim": "#8e99a8", "faint": "#6b7685", "accent": "#7ee0c3", "on_accent": "#04170f", "danger": "#ff8f80", "ok": "#7ee0c3"},
    "daylight": {"label": "Daylight", "scheme": "light", "bg": "#f4f6f9", "panel": "#ffffff", "raised": "#eceff4", "line": "#d6dce4",
                 "text": "#16202b", "dim": "#566577", "faint": "#7a8797", "accent": "#1760d6", "on_accent": "#ffffff", "danger": "#b3261e", "ok": "#1b7f4b"},
    "contrast": {"label": "High contrast", "scheme": "dark", "bg": "#000000", "panel": "#0a0a0a", "raised": "#141414", "line": "#8a8a8a",
                 "text": "#ffffff", "dim": "#d4d4d4", "faint": "#b0b0b0", "accent": "#ffd84a", "on_accent": "#000000", "danger": "#ff7b7b", "ok": "#7dff9e"},
}


def _lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in c]
    return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]


def contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + .05) / (lo + .05)


def _toward(a, b, f):
    pa, pb = [int(a[i:i + 2], 16) for i in (1, 3, 5)], [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * f) for x, y in zip(pa, pb))


def _legible(t):
    """Nudge secondary text and status colours toward the main text colour until each reads at 4.5:1 on every surface
    (accessibility.md: text up to 17 pt needs 4.5:1). Keeps each palette's character, only fixes what falls short."""
    for role in ("dim", "faint", "accent", "danger", "ok", "warn", "private"):
        f = 0.0
        while f < 1 and min(contrast(_toward(t[role], t["text"], f), t[s]) for s in ("bg", "panel", "raised")) < 4.6:
            f += .02
        t[role] = _toward(t[role], t["text"], f)
    f = 0.0
    far = "#000000" if _lum(t["accent"]) > .3 else "#ffffff"
    while f < 1 and contrast(_toward(t["on_accent"], far, f), t["accent"]) < 4.6:
        f += .05
    t["on_accent"] = _toward(t["on_accent"], far, f)


for _t in THEMES.values():
    _t.setdefault("warn", "#f0b54a" if _t["scheme"] == "dark" else "#8a5a00")
    _t.setdefault("private", "#d9b8ff" if _t["scheme"] == "dark" else "#6a3fb8")
    _legible(_t)

THEMES["system"] = dict(THEMES["xerm"], label="Match system")
DEFAULT = "system"


def desktop_prefs():
    """What the desktop asks for: (scheme 'dark'|'light', high_contrast, reduce_motion, text_scale). XERM_SCHEME overrides
    the scheme for tests. Falls back to dark, no extras, when GTK is not there (unit tests, a server)."""
    import os
    scheme, hc, still, scale = None, False, False, 1.0
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk
        s = Gtk.Settings.get_default()
        if s:
            name = (s.get_property("gtk-theme-name") or "").lower()
            hc = "highcontrast" in name.replace("-", "").replace(" ", "")
            scheme = "dark" if s.get_property("gtk-application-prefer-dark-theme") or "dark" in name else "light"
            still = not s.get_property("gtk-enable-animations")
            scale = max(1.0, min(3.0, s.get_property("gtk-xft-dpi") / 1024.0 / 96.0))
    except Exception:
        pass
    if os.environ.get("XERM_TEXT_SCALE"):  # tests and people without a desktop setting: 1 to 3
        try:
            scale = max(1.0, min(3.0, float(os.environ["XERM_TEXT_SCALE"])))
        except ValueError:
            pass
    return os.environ.get("XERM_SCHEME") or scheme or "dark", hc, still, scale


def resolve(name):
    """The real theme name behind 'system': high contrast, daylight or xerm, as the desktop asks."""
    if name != "system":
        return name if name in THEMES else "xerm"
    scheme, hc, _s, _x = desktop_prefs()
    return "contrast" if (hc or scheme == "contrast") else ("daylight" if scheme == "light" else "xerm")


def get(name):
    return THEMES[resolve(name)] if name in THEMES or name is None else THEMES["xerm"]


def page_vars(name):
    """CSS custom properties for the pages xerm draws."""
    t = get(name)
    props = "".join("--%s:%s;" % (k.replace("_", "-"), v) for k, v in t.items() if k not in ("label", "scheme", "motion"))
    return ":root{%scolor-scheme:%s}" % (props, t["scheme"])


def chrome_css(name):
    """GTK CSS for the browser's own toolbar and tab list. Scoped to the .br class so the rest of xerm is untouched."""
    t = get(name)
    return ("""
.br { background-color: %(bg)s; color: %(text)s; }
.br .tabbar { background-color: %(panel)s; border-right: 1px solid %(line)s; padding: 2px; }
.br .tabbar list, .br .tabbar scrolledwindow, .br .tabbar row { background-color: transparent; color: %(text)s; }
.br .tabbar row { padding: 0; min-height: 0; }
.br .tabbar row button { padding: 0; min-height: 14px; min-width: 14px; margin: 0; }
.br .tabbar row:hover { background-color: %(raised)s; }
.br .tabbar row:selected { background-color: %(raised)s; box-shadow: inset 2px 0 0 %(accent)s; color: %(text)s; }
.br .tab { font-size: 11px; color: %(text)s; }
.br entry { background-color: %(panel)s; color: %(text)s; border: 1px solid %(line)s; border-radius: 6px; caret-color: %(accent)s; }
.br entry:focus { border-color: %(accent)s; }
.br entry selection, .br label selection { background-color: %(accent)s; color: %(on_accent)s; }
.br button { background-image: none; background-color: transparent; color: %(text)s; border: 1px solid transparent; box-shadow: none; text-shadow: none; }
.br button:hover { background-color: %(raised)s; border-color: %(line)s; }
.br button:disabled { color: %(faint)s; }
.br .fillbar { background-color: %(raised)s; border-bottom: 1px solid %(line)s; padding: 2px 6px; }
.br progressbar.load trough { background: transparent; border: none; min-height: 2px; }
.br progressbar.load progress { background: %(accent)s; border-radius: 0; min-height: 2px; }
.br .agent-live { box-shadow: 0 0 0 2px %(accent)s; border-radius: 12px; }
.br .agent-paused { box-shadow: 0 0 0 2px %(danger)s; border-radius: 12px; }
.br .agentdot { color: %(accent)s; }
.br .agent-ok { color: %(ok)s; }
.br .agent-error { color: %(danger)s; font-weight: 700; }
.br .agent-running { color: %(dim)s; }
.br .dim { color: %(dim)s; }
.br .faint { color: %(faint)s; }
.br-card { background-color: %(panel)s; color: %(text)s; border: 1px solid %(line)s; border-radius: 12px; padding: 10px; box-shadow: 0 14px 44px rgba(0,0,0,0.5); }
.br-card label { color: %(text)s; }
.br-scrim { background-color: rgba(0,0,0,0.5); }
.br-pop, .br-pop box, .br-pop grid { background-color: %(panel)s; color: %(text)s; }
.br-pop label { color: %(text)s; }
.br-pop button { background-image: none; background-color: transparent; color: %(text)s; border: 1px solid transparent; box-shadow: none; }
.br-pop button:hover { background-color: %(raised)s; border-color: %(line)s; }
.br-pop entry, .br-pop spinbutton, .br-pop combobox button { background-color: %(bg)s; color: %(text)s; border: 1px solid %(line)s; }
.br-pop list, .br-pop row { background-color: transparent; color: %(text)s; }
.br-pop row:hover { background-color: %(raised)s; }
""" % t).encode()


# Background motion for the pages xerm draws. Only transforms are animated (cheap, no repaint), it pauses when the page is
# hidden, and it is off for people who ask their system for reduced motion.
MOTION_CSS = """
.fx{position:fixed;inset:0;z-index:0;overflow:hidden;pointer-events:none}
main{position:relative;z-index:1}
.fx-aurora::before,.fx-aurora::after{content:"";position:absolute;width:62vmax;height:62vmax;border-radius:50%;filter:blur(110px);opacity:.30;will-change:transform}
.fx-aurora::before{background:var(--accent);left:-18vmax;top:-26vmax;animation:aur1 34s ease-in-out infinite alternate}
.fx-aurora::after{background:color-mix(in srgb,var(--accent) 35%,#b070ff);right:-24vmax;bottom:-32vmax;animation:aur2 42s ease-in-out infinite alternate}
@keyframes aur1{to{transform:translate(18vmax,10vmax) scale(1.15)}}
@keyframes aur2{to{transform:translate(-16vmax,-9vmax) scale(.9)}}
.fx-grid::before{content:"";position:absolute;inset:-72px;background-image:linear-gradient(var(--line) 1px,transparent 1px),linear-gradient(90deg,var(--line) 1px,transparent 1px);background-size:72px 72px;opacity:.55;will-change:transform;animation:gridmove 28s linear infinite;-webkit-mask-image:radial-gradient(ellipse 80% 70% at 50% 25%,#000 0,transparent 75%);mask-image:radial-gradient(ellipse 80% 70% at 50% 25%,#000 0,transparent 75%)}
@keyframes gridmove{to{transform:translate(72px,72px)}}
.paused .fx::before,.paused .fx::after{animation-play-state:paused}
@media (prefers-reduced-motion:reduce){.fx::before,.fx::after{animation:none!important}}
"""


WALLPAPER_CSS = """
.wall{position:fixed;inset:0;z-index:0;pointer-events:none;background:linear-gradient(to bottom,color-mix(in srgb,var(--bg) 50%,transparent),color-mix(in srgb,var(--bg) 86%,transparent)),url(xerm://wallpaper) center/cover no-repeat}
main{position:relative;z-index:1}
"""


def motion_layer(name, bg="theme", has_image=False):
    """(css, html) for the page background: the theme's motion, a chosen motion, a wallpaper, or nothing.
    bg is one of theme, aurora, grid, none, wallpaper, image."""
    if bg in ("wallpaper", "image") and has_image:
        return WALLPAPER_CSS, '<div class="wall" aria-hidden="true"></div>'
    if bg == "none" or bg in ("wallpaper", "image") or desktop_prefs()[2]:  # the desktop asks for no animation
        return "", ""
    m = bg if bg in ("aurora", "grid") else get(name).get("motion")
    return (MOTION_CSS, '<div class="fx fx-%s" aria-hidden="true"></div>' % m) if m else ("", "")
