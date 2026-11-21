"""The Mermaid diagram renderer and the MathJax formula renderer, each fetched once and kept (hash-checked) in xerm's data folder, without GTK."""
import hashlib
import os
import urllib.request

VERSION = "11.4.1"
URL = "https://cdn.jsdelivr.net/npm/mermaid@%s/dist/mermaid.min.js" % VERSION
SHA256 = "a43bc1afd446f9c4cc66ac5dd45d02e8d65e26fc5344ec0ef787f88d6ddb6f9e"
MAX_BYTES = 8 * 1024 * 1024
MATHJAX_VERSION = "3.2.2"
MATHJAX_URL = "https://cdn.jsdelivr.net/npm/mathjax@%s/es5/tex-svg.js" % MATHJAX_VERSION  # one file, draws formulas as SVG: no font files
MATHJAX_SHA256 = "d4295dc33744836935c1399feece5159577b34c5c8ffb9f1c6324cd82e03a882"


def vendor_dir():
    data = os.environ.get("XERM_DATA") or os.path.join(os.path.expanduser("~"), ".local", "share", "xerm")
    return os.path.join(data, "vendor")


def mermaid_path():
    return os.path.join(vendor_dir(), "mermaid-%s.min.js" % VERSION)


def _ok(path, sha):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest() == sha
    except OSError:
        return False


def have_mermaid(sha=SHA256):
    """The path of a verified renderer file, or None."""
    p = mermaid_path()
    return p if _ok(p, sha) else None


def _fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "xerm"}), timeout=30) as r:
        return r.read(MAX_BYTES + 1)


def _ensure(url, path, sha, fetch):
    if _ok(path, sha):
        return path
    try:
        data = fetch(url)
    except Exception:
        return None
    if len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != sha:
        return None
    os.makedirs(vendor_dir(), exist_ok=True)
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.replace(path + ".part", path)
    return path


def ensure_mermaid(fetch=_fetch, sha=SHA256):
    """Download the renderer if it is missing. The file is only kept when its SHA-256 matches the pinned build,
    so a changed or tampered file is never run. Returns the path, or None when it could not be had."""
    return _ensure(URL, mermaid_path(), sha, fetch)


def mathjax_path():
    return os.path.join(vendor_dir(), "mathjax-%s-tex-svg.js" % MATHJAX_VERSION)


def have_mathjax():
    p = mathjax_path()
    return p if _ok(p, MATHJAX_SHA256) else None


def ensure_mathjax(fetch=_fetch):
    return _ensure(MATHJAX_URL, mathjax_path(), MATHJAX_SHA256, fetch)
