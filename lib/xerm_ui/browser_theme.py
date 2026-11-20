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
    "daylight": {"label": "Daylight", "scheme": "light", "bg": "#f4f6f9", "panel": "#ffffff", "raised": "#eceff4", "line": "#d6dce4",
                 "text": "#16202b", "dim": "#566577", "faint": "#7a8797", "accent": "#1760d6", "on_accent": "#ffffff", "danger": "#b3261e", "ok": "#1b7f4b"},
    "contrast": {"label": "High contrast", "scheme": "dark", "bg": "#000000", "panel": "#0a0a0a", "raised": "#141414", "line": "#8a8a8a",
                 "text": "#ffffff", "dim": "#d4d4d4", "faint": "#b0b0b0", "accent": "#ffd84a", "on_accent": "#000000", "danger": "#ff7b7b", "ok": "#7dff9e"},
}
DEFAULT = "xerm"


def get(name):
    return THEMES.get(name) or THEMES[DEFAULT]


def page_vars(name):
    """CSS custom properties for the pages xerm draws."""
    t = get(name)
    props = "".join("--%s:%s;" % (k.replace("_", "-"), v) for k, v in t.items() if k not in ("label", "scheme"))
    return ":root{%scolor-scheme:%s}" % (props, t["scheme"])


def chrome_css(name):
    """GTK CSS for the browser's own toolbar and tab list. Scoped to the .br class so the rest of xerm is untouched."""
    t = get(name)
    return ("""
.br { background-color: %(bg)s; color: %(text)s; }
.br .tabbar { background-color: %(panel)s; border-right: 1px solid %(line)s; padding: 2px; }
.br .tabbar list, .br .tabbar scrolledwindow, .br .tabbar row { background-color: transparent; color: %(text)s; }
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
