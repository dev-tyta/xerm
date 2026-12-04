"""Helpers for pasting into the embedded agent terminal: file paths, images saved as files, find (no GTK except where stated)."""
import os
import shlex
import time


def quote_paths(paths):
    """Paths as one pasteable line, each quoted so spaces and symbols survive."""
    return " ".join(shlex.quote(p) for p in paths)


def uris_to_paths(uris):
    """Local file:// addresses (what a file manager copies) as paths; other addresses are dropped."""
    from urllib.parse import unquote, urlparse
    out = []
    for u in uris or []:
        p = urlparse(u)
        if p.scheme == "file":
            out.append(unquote(p.path))
    return out


def image_path(directory=None):
    """A fresh file name for a pasted image, in a private folder."""
    d = directory or os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "xerm", "clipboard")
    os.makedirs(d, mode=0o700, exist_ok=True)
    prune(d)
    return os.path.join(d, time.strftime("pasted-%Y%m%d-%H%M%S.png"))


def prune(d, keep=30):
    """Old pasted images do not pile up: keep the newest `keep`."""
    try:
        files = sorted((os.path.join(d, f) for f in os.listdir(d)), key=os.path.getmtime)
    except OSError:
        return
    for f in files[:-keep]:
        try:
            os.remove(f)
        except OSError:
            pass
