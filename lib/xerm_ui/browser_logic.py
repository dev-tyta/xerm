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


def lru_to_suspend(tabs, keep):
    """tabs: [(key, last_used, protected)] of loaded tabs. Returns the keys to unload so at most `keep` stay loaded:
    the least recently used first, never a protected one (current tab, or one on a call or playing audio)."""
    loaded = sorted(tabs, key=lambda t: t[1])
    over = len(loaded) - keep
    return [k for k, _u, prot in loaded if not prot][:max(0, over)]


def cycle(order, cur, step):
    """The tab after (step=1) or before (step=-1) `cur` in a list, wrapping around."""
    return order[(order.index(cur) + step) % len(order)] if cur in order else (order[0] if order else None)


_MEET = re.compile(r"^/([a-z]{3}-[a-z]{4}-[a-z]{3}|lookup/.+|new)(/|$|\?)", re.I)


def is_meeting(uri):
    """A video-call link. The web engine inside xerm has no WebRTC, so these open in Chrome's app window."""
    u = urlparse(uri or "")
    h = (u.hostname or "").lower()
    if h == "meet.google.com":
        return bool(_MEET.match(u.path or "/"))
    if h.endswith(".zoom.us") or h == "zoom.us":
        return u.path.startswith(("/j/", "/wc/", "/s/"))
    return h in ("teams.microsoft.com", "teams.live.com") and ("meetup-join" in u.path or u.path.startswith("/meet"))


def chrome_command(uri, chrome_profile=""):
    """Chrome as a bare app window (no tabs, no address bar) on the user's own Chrome profile, so they are already signed in."""
    cmd = ["google-chrome", "--app=" + uri]
    return cmd + ["--profile-directory=" + chrome_profile] if chrome_profile else cmd
