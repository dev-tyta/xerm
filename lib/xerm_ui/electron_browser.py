"""The Chromium browser (Electron) that runs beside the GTK window: where it is, how to start it, how to ask it to open an address (no GTK)."""
import json
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
CANDIDATES = (
    os.path.join(HERE, "..", "..", "electron"),                               # a repo checkout
    os.path.join(os.path.expanduser("~"), ".local", "share", "xerm", "electron"),  # an install
    "/usr/share/xerm/electron",                                                    # the .deb
)


def app_dir():
    """The folder with main.js and an installed Electron, or None."""
    for d in CANDIDATES:
        d = os.path.normpath(d)
        if os.path.exists(os.path.join(d, "main.js")) and os.path.exists(os.path.join(d, "node_modules", ".bin", "electron")):
            return d
    return None


def engine(setting="auto"):
    """'electron' or 'webkit': the setting wins when it names an engine that is there; auto picks Chromium when it is installed."""
    have = app_dir() is not None
    if setting == "webkit":
        return "webkit"
    return "electron" if have else "webkit"


def environment():
    """The environment for the browser: xerm's colours (so its chrome and New Tab page match the window) and the desktop's scheme."""
    from . import browser_store, browser_theme as bt
    env = dict(os.environ)
    try:
        env["XERM_THEME"] = json.dumps(bt.get(browser_store.settings()["theme"]))
    except Exception:
        pass
    return env


def command(urls=(), d=None, embed=False):
    d = d or app_dir()
    if d is None:
        return None
    flags = ["--enable-features=WebRTCPipeWireCapturer"] + (["--xerm-embed"] if embed else [])
    return ["nice", "-n", "5", os.path.join(d, "node_modules", ".bin", "electron")] + flags + [d] + [u for u in urls if u.startswith(("http://", "https://", "file://"))]


def launch(urls=()):
    """Start it, or (it keeps a single instance) pass the addresses to the running one. Returns the process or None."""
    cmd = command(urls)
    if cmd is None:
        return None
    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, start_new_session=True, env=environment())
