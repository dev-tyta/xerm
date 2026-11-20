"""Browser decisions without GTK (unit-tested): what the address bar means, which pages may open, tab titles."""
import re
from urllib.parse import quote, urlparse

SEARCH = "https://duckduckgo.com/?q="
_SCHEMES = ("http", "https")
_HOST = re.compile(r"^(localhost|(\d{1,3}\.){3}\d{1,3}|[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+)(:\d+)?(/.*)?$")


def normalize(text, search=SEARCH):
    """What the address bar text means: an address, a local address (localhost:5173), or a search."""
    t = (text or "").strip()
    if not t:
        return ""
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", t):
        return t if urlparse(t).scheme in _SCHEMES else ""  # no file:, javascript:, data: typed into the bar
    if t.startswith(("javascript:", "data:", "file:", "about:", "view-source:")):
        return ""
    if " " not in t and _HOST.match(t):
        scheme = "http" if t.startswith(("localhost", "127.", "0.0.0.0")) or re.match(r"^(\d{1,3}\.){3}\d{1,3}", t) else "https"
        return "%s://%s" % (scheme, t)
    return search + quote(t)


def may_open_in_tab(uri):
    """Only web pages open in a tab; anything else is handed to the system or refused."""
    return urlparse(uri or "").scheme in _SCHEMES


def tab_title(title, uri, limit=26):
    t = (title or "").strip()
    if not t:
        host = urlparse(uri or "").netloc
        t = host or "New tab"
    return t if len(t) <= limit else t[: limit - 1] + "\u2026"


def host_of(uri):
    return urlparse(uri or "").netloc.lower()


def should_suspend(idle_seconds, is_current, has_media, limit=900):
    """A background tab nobody has looked at for `limit` seconds is unloaded to free its memory, unless it is
    playing or capturing audio/video (a call must never be cut)."""
    return not is_current and not has_media and idle_seconds >= limit


# YouTube renders an empty page when a WebKit engine says it is Chrome, so sites get the engine's own user agent.
# shortcut: Meet needs a Chrome string but also WebRTC, which this WebKit build lacks; add a per-site override then.
