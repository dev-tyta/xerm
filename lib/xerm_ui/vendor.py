"""The Mermaid diagram renderer, fetched once and kept (hash-checked) in xerm's data folder, without GTK."""
import hashlib
import os
import urllib.request

VERSION = "11.4.1"
URL = "https://cdn.jsdelivr.net/npm/mermaid@%s/dist/mermaid.min.js" % VERSION
SHA256 = "a43bc1afd446f9c4cc66ac5dd45d02e8d65e26fc5344ec0ef787f88d6ddb6f9e"
MAX_BYTES = 8 * 1024 * 1024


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


def ensure_mermaid(fetch=_fetch, sha=SHA256):
    """Download the renderer if it is missing. The file is only kept when its SHA-256 matches the pinned build,
    so a changed or tampered file is never run. Returns the path, or None when it could not be had."""
    p = have_mermaid(sha)
    if p:
        return p
    try:
        data = fetch(URL)
    except Exception:
        return None
    if len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != sha:
        return None
    os.makedirs(vendor_dir(), exist_ok=True)
    tmp = mermaid_path() + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, mermaid_path())
    return mermaid_path()
