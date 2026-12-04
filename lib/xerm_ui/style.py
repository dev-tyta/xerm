"""Dark, calm, dense styling. Tokens come from the approved mockup (mockups/index.html)."""

CSS = b"""
* { font-family: Inter, "Cantarell", sans-serif; font-size: 13px; font-weight: 400; }
label { color: #e7ecf2; text-shadow: none; }
image { color: #7f8c9b; }
window, .app { background: #0f1216; color: #e7ecf2; }
.foot { background-color: #0b0d10; border-top: 1px solid #262e38; padding: 3px 14px; min-height: 26px; font-size: 12px; color: #9aa7b6; }
.foot label, .foot button { font-size: 12px; }
.recording { color: #f06b6b; }
.rail-sep { background-color: #262e38; min-height: 1px; margin-left: 8px; margin-right: 8px; }
.top { background: #0b0d10; border-bottom: 1px solid #262e38; padding: 0 16px; min-height: 44px; }
.brand { font-weight: 600; font-size: 15px; letter-spacing: -0.3px; }
.sys { color: #9aa7b6; font-size: 12px; }
.sys b { color: #e7ecf2; font-weight: 500; }
.usage-ok { color: #9aa7b6; } .usage-warn { color: #f0b54a; font-weight: 600; } .usage-crit { color: #ff7a70; font-weight: 700; }
.st-working { color: #6ea8ff; } .st-waiting { color: #f0b54a; font-weight: 500; }
menu, .menu { background-color: #151a20; color: #e7ecf2; border: 1px solid #262e38; border-radius: 8px; padding: 4px 0; }
menuitem { padding: 5px 14px; color: #e7ecf2; }
menuitem:hover { background-color: #1b222b; }
menuitem:disabled { color: #5f6c7a; }
menu separator { background-color: #262e38; margin: 4px 0; min-height: 1px; }
popover, popover.background { background: #151a20; border: 1px solid #262e38; border-radius: 10px; box-shadow: 0 8px 24px rgba(0,0,0,0.5); }
menu, .menu, menu menuitem { background: #151a20; color: #e7ecf2; }
menuitem:hover { background: #1b2128; }
.banner { background: #2a2418; border-bottom: 1px solid #3d3320; padding: 6px 16px; }
.banner > label { color: #f0b54a; }
.segbtn { border-radius: 0; margin: 0; padding: 2px 10px; background: #151a20; color: #9aa7b6; border: 1px solid #262e38; }
.segbtn:first-child { border-top-left-radius: 6px; border-bottom-left-radius: 6px; }
.segbtn:last-child { border-top-right-radius: 6px; border-bottom-right-radius: 6px; }
.segbtn:checked { background: #1b2128; color: #e7ecf2; border-color: #3a4655; }
.strip { background: #12171c; border: 1px solid #262e38; border-radius: 8px; padding: 6px 12px; margin-bottom: 6px; }
switch { background: #262e38; border: 1px solid #3a4655; border-radius: 12px; min-width: 40px; min-height: 20px; }
switch:checked { background: #6ea8ff; border-color: #6ea8ff; }
switch slider { background: #e7ecf2; border: 0; border-radius: 50%; min-width: 16px; min-height: 16px; margin: 1px; }
.acct-on { color: #e7ecf2; font-weight: 500; }
.acct-off { color: #7f8c9b; }
.offline { color: #ff7a70; font-weight: 600; }
searchentry, entry { background: #151a20; color: #e7ecf2; border: 1px solid #262e38; border-radius: 6px; min-height: 28px; box-shadow: none; }
searchentry image { color: #7f8c9b; }
.rail { background: #0b0d10; border-right: 1px solid #262e38; padding: 12px 8px; }
.railbtn { background: transparent; border: 0; border-radius: 8px; color: #9aa7b6; padding: 0 12px 0 10px; min-width: 148px; min-height: 32px; box-shadow: none; text-shadow: none; }
.railbtn label { color: inherit; }
.railbtn image { margin-right: 8px; }
.railbtn { transition: background 140ms ease-out, color 140ms ease-out; }
.railbtn:hover { background: #151a20; color: #e7ecf2; }
.rail-drop-above { box-shadow: inset 0 2px 0 #4f9dff; }
.rail-drop-below { box-shadow: inset 0 -2px 0 #4f9dff; }
.railbtn:checked { background: #1b2128; color: #e7ecf2; }
.badge { background: #f0b54a; color: #0f1216; border-radius: 8px; font-size: 11px; font-weight: 700; padding: 0 5px; min-width: 8px; margin: 2px 2px 0 0; }
.pagehead { padding-bottom: 12px; margin-bottom: 14px; border-bottom: 1px solid #1d242c; }
.title { font-size: 19px; font-weight: 600; letter-spacing: -0.4px; }
.subtitle { color: #9aa7b6; font-size: 13px; }
.sect { font-weight: 600; font-size: 13px; letter-spacing: -0.1px; color: #e7ecf2; margin-top: 18px; }
.sect-n { color: #7f8c9b; margin-top: 18px; }
.card { background: #12171c; border: 1px solid #262e38; border-radius: 10px; }
.thead { border-bottom: 1px solid #262e38; padding: 8px 0; }
.th { color: #7f8c9b; font-size: 11px; font-weight: 500; letter-spacing: 0.2px; }
list, row { background: transparent; }
row.agent { border-bottom: 1px solid #1e252d; padding: 0; }
row.agent.needs { box-shadow: inset 3px 0 0 #f0b54a; }
row.agent:last-child { border-bottom: 0; }
row.agent { transition: background 140ms ease-out; }
row.agent:hover { background: #151a20; }
row.agent:selected { background: #1b2128; color: #e7ecf2; }
.proj { font-weight: 600; font-size: 13px; letter-spacing: -0.1px; color: #e7ecf2; }
label.section { color: #cfd8e3; font-weight: 600; font-size: 13px; } label.warn { color: #f0b54a; } label.ok { color: #6fcf97; }
.dim { color: #9aa7b6; } .faint { color: #7f8c9b; font-size: 11px; }
.mono { font-family: "Ubuntu Sans Mono", "DejaVu Sans Mono", monospace; font-size: 12px; color: #e7ecf2; }
.ic-working { color: #6ea8ff; } .ic-waiting { color: #f0b54a; } .ic-done { color: #52c28b; } .ic-idle { color: #8693a3; }
.chip { background: #1b2128; border: 1px solid #262e38; border-radius: 10px; padding: 0 7px; color: #9aa7b6; font-size: 11px; font-weight: 500; }
.chip-ask { color: #f0b54a; background: #2a2418; border-color: #3d3320; }
progressbar trough { background: #262e38; min-height: 4px; min-width: 90px; border-radius: 2px; border: 0; }
progressbar progress { background: #6ea8ff; min-height: 4px; border-radius: 2px; border: 0; }
treeview, treeview.view { background-color: #151a20; color: #d7dde5; }
treeview.view:hover { background-color: #1b2128; }
treeview.view:selected, treeview.view:selected:focus { background-color: #242d38; color: #ffffff; }
treeview.view:disabled { color: #7f8c9b; }
notebook, notebook > stack, notebook > stack > *, .panel scrolledwindow { background-color: #151a20; }
dialog, dialog > box, dialog scrolledwindow, dialog viewport { background-color: #0f1216; color: #e7ecf2; }
dialog .dialog-action-area, dialog .dialog-action-box, dialog actionbar { background-color: #0f1216; border-top: 1px solid #262e38; padding: 8px 12px; }
notebook > header { background-color: #12171c; border: 0; }
notebook > header > tabs > tab { color: #9aa7b6; padding: 2px 8px; min-height: 0; border: 0; }
notebook > header > tabs > tab:checked { color: #e7ecf2; }
.tabbar { background: #151a20; border-right: 1px solid #262e38; padding: 2px; }
.tabbar scrolledwindow, .tabbar list { background-color: #151a20; }
popover, popover.background { background-color: #151a20; color: #e7ecf2; border: 1px solid #262e38; border-radius: 10px; box-shadow: 0 10px 30px rgba(0,0,0,0.45); }
popover button { background-image: none; background-color: transparent; color: #e7ecf2; border: 1px solid transparent; box-shadow: none; text-shadow: none; }
popover button:hover { background-color: #1b222b; border-color: #262e38; }
.private { background-color: #1b1426; }
.private-chip { color: #d9b8ff; }
.palette { background-color: #151a20; border: 1px solid #262e38; border-radius: 12px; }
.tab { font-size: 11px; }
.dsearch { min-height: 40px; padding: 0 14px; border-radius: 14px; background: #151a20; border: 1px solid #262e38; color: #e7ecf2; }
.dsearch:focus { border-color: #6ea8ff; }
.dsec { margin-top: 36px; margin-bottom: 10px; font-size: 13px; font-weight: 600; color: #9aa7b6; }
.dtile { padding: 14px; border-radius: 14px; background: #151a20; border: 1px solid #262e38; }
.dtile:hover { background: #1b2128; border-color: #6ea8ff; }
.drow { padding: 8px 10px; border-radius: 8px; border: 0; background: transparent; }
.drow:hover { background: #151a20; }
.note-box, .note-box text { background-color: #151a20; color: #e7ecf2; }
.doc-bar { border-bottom: 1px solid #1d242c; }
.doc-status { font-size: 11px; }
.vpn-on { color: #6fcf97; }
.agent-chip, .agent-chip label { color: #5aa9ff; font-weight: 600; }
.agentdot { color: #5aa9ff; }
.agent-live { box-shadow: 0 0 0 2px #5aa9ff; border-radius: 12px; }
.agent-paused { box-shadow: 0 0 0 2px #f0b54a; border-radius: 12px; }
.agent-ok { color: #6fcf97; } .agent-error { color: #ff7a70; font-weight: 700; } .agent-running { color: #f0b54a; }
.vpn-chip, .vpn-chip label, .vpn-chip image { color: #6fcf97; font-weight: 600; }
.fillbar { background: #1b222b; border-bottom: 1px solid #262e38; padding: 2px 6px; }
progressbar.load trough, progressbar.load progress { min-height: 2px; }
progressbar.load progress { background: #5aa9ff; border-radius: 0; }
progressbar.load trough { background: transparent; border: none; }
.compact { padding: 1px 4px; min-height: 0; min-width: 0; }
.panel { background: #151a20; border-right: 1px solid #262e38; padding: 16px; }
.panel-h { color: #7f8c9b; font-size: 11px; font-weight: 600; letter-spacing: 0.6px; margin-top: 12px; }
.notice { background: #151a20; border: 1px solid #262e38; border-radius: 10px; padding: 24px; color: #9aa7b6; }
button { background: #151a20; color: #e7ecf2; border: 1px solid #262e38; border-radius: 6px; box-shadow: none; text-shadow: none; padding: 3px 11px; min-height: 22px; font-weight: 500; font-size: 13px; }
button { transition: background 120ms ease-out; }
button:hover { background: #1b2128; }
button.ghost { background: transparent; border-color: transparent; padding: 3px 6px; }
button.ghost:hover { background: #1b2128; border-color: #262e38; }
button.suggested label, button.suggested image { color: #0f1216; }
button.suggested { background: #6ea8ff; color: #0f1216; border: 0; font-weight: 600; }
button.warn { background: #3a2a1a; color: #f0b54a; border: 1px solid #5a4425; }
combobox button, spinbutton, spinbutton button { background: #151a20; color: #e7ecf2; border: 1px solid #262e38; border-radius: 6px; box-shadow: none; min-height: 28px; }
combobox button:hover { background: #1b2128; }
textview, textview text, textview.view { background-color: #151a20; color: #e7ecf2; }
scrolledwindow.frame, frame > border { border-color: #262e38; border-radius: 6px; }
*:focus { outline: 2px solid #6ea8ff; outline-offset: -2px; }
"""


# --- themes for the whole window ----------------------------------------------------------------------------------
import re


def _mix(a, b, t):
    """Blend colour a toward b by t (0..1); both are #rrggbb."""
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(pa, pb))


def palette_map(t):
    """Which colour of the original stylesheet becomes which colour of theme `t` (a browser_theme palette)."""
    dark = t["scheme"] == "dark"
    return {
        "#0f1216": t["bg"],
        "#0b0d10": _mix(t["bg"], "#000000", 0.35) if dark else t["panel"],
        "#12171c": _mix(t["bg"], t["panel"], 0.5),
        "#151a20": t["panel"],
        "#1b222b": t["raised"], "#1b2128": t["raised"], "#1e252d": t["raised"],
        "#242d38": _mix(t["raised"], t["line"], 0.5),
        "#262e38": t["line"], "#3a4655": _mix(t["line"], t["text"], 0.15),
        "#e7ecf2": t["text"], "#cfd8e3": t["text"], "#d7dde5": t["text"],
        "#9aa7b6": t["dim"], "#8693a3": t["dim"], "#7f8c9b": _mix(t["dim"], t["faint"], 0.5), "#5f6c7a": t["faint"],
        "#6ea8ff": t["accent"], "#5aa9ff": t["accent"],
        "#ff7a70": t["danger"], "#f06b6b": t["danger"], "#6fcf97": t["ok"], "#52c28b": t["ok"],
        "#f0b54a": t["warn"], "#2a2418": _mix(t["bg"], t["warn"], 0.14), "#3d3320": _mix(t["bg"], t["warn"], 0.28),
        "#3a2a1a": _mix(t["bg"], t["warn"], 0.16), "#5a4425": _mix(t["bg"], t["warn"], 0.32),
        "#1b1426": _mix(t["bg"], t["private"], 0.12), "#d9b8ff": t["private"], "#4f9dff": t["accent"], "#ffffff": t["text"], "#1d242c": _mix(t["bg"], t["line"], 0.6),
    }


def css_for(theme_name):
    """The window stylesheet in a theme's colours, sized for the desktop's text scale, without transitions when the desktop
    asks for no animation."""
    from . import browser_theme as bt
    _scheme, _hc, still, scale = bt.desktop_prefs()
    mapping = palette_map(bt.get(theme_name))
    text = CSS.decode()
    text = re.sub(r"#[0-9a-fA-F]{6}\b", lambda m: mapping.get(m.group(0).lower(), m.group(0)), text)
    if scale > 1.01:
        text = re.sub(r"font-size: ([0-9.]+)px", lambda m: "font-size: %gpx" % round(float(m.group(1)) * scale, 1), text)
    if still:
        text = re.sub(r"^.*\btransition:.*$\n?", "", text, flags=re.M)
    return text.encode()


def term_colors(theme_name):
    """(foreground, background, cursor) for the embedded terminals in a theme."""
    from . import browser_theme as bt
    t = bt.get(theme_name)
    return t["text"], t["bg"], t["accent"]
