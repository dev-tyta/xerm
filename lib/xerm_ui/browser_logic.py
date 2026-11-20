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
    if t.startswith("xerm://"):  # xerm's own pages (new tab, previews); never a lookalike or a path out of the preview folder
        return t if re.match(r"^xerm://(home|preview/[A-Za-z0-9._-]+|file/[^?#]+)$", t) and ".." not in t else ""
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
        host = "" if is_internal(uri) else urlparse(uri or "").netloc
        t = host or "New tab"
    return t if len(t) <= limit else t[: limit - 1] + "\u2026"


def is_internal(uri):
    """A page xerm draws itself (new tab, error page, previews)."""
    return (uri or "").startswith("xerm://")


def host_of(uri):
    return "" if is_internal(uri) else urlparse(uri or "").netloc.lower()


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


def _host_is(h, *names):
    return any(h == n or h.endswith("." + n) for n in names)


def is_meeting(uri):
    """A call platform: its home page and its meeting links. The web engine inside xerm has no WebRTC, so these run in
    Chrome (shown inside a tab). Marketing pages of the big names (zoom.us/pricing) stay in the browser."""
    u = urlparse(uri or "")
    h, p = (u.hostname or "").lower(), u.path or "/"
    if h in ("meet.google.com", "teams.microsoft.com", "teams.live.com", "meet.jit.si", "8x8.vc", "whereby.com", "riverside.fm",
             "streamyard.com", "app.gather.town", "around.co") or _host_is(h, "daily.co"):
        return True
    if _host_is(h, "zoom.us", "zoomgov.com"):
        if h in ("zoom.us", "www.zoom.us"):
            return p in ("/", "/join", "/signin", "/start") or p.startswith(("/j/", "/wc/", "/s/", "/my/"))
        return True  # us02web.zoom.us, app.zoom.us ...
    if _host_is(h, "webex.com"):
        return h not in ("webex.com", "www.webex.com") or p == "/"
    return False


# Streaming sites that need a DRM module (Widevine), which this web engine does not have.
_DRM = ("netflix.com", "disneyplus.com", "max.com", "primevideo.com", "open.spotify.com", "tv.apple.com", "hulu.com")


def needs_chrome(uri):
    """Pages this web engine cannot run at all: calls (WebRTC) and DRM-protected streaming."""
    h = (urlparse(uri or "").hostname or "").lower()
    return is_meeting(uri) or (_host_is(h, *_DRM) and (urlparse(uri).path or "/") not in ("", "/"))


def chrome_command(uri, chrome_profile=""):
    """Chrome as a bare app window (no tabs, no address bar) on the user's own Chrome profile, so they are already signed in."""
    cmd = ["google-chrome", "--app=" + uri]
    return cmd + ["--profile-directory=" + chrome_profile] if chrome_profile else cmd


# --- saved logins: finding a sign-in form and filling it (the user picks the login; nothing fills by itself) ---
FORM_JS = r"""(() => { const vis = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden'; };
  return Array.from(document.querySelectorAll('input')).some(e => vis(e) && (e.type === 'password' || e.type === 'email' || /username|email/i.test(e.autocomplete || ''))); })()"""

FILL_JS = r"""(() => {
  const vis = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden'; };
  const set = (e, v) => { const d = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value'); d.set.call(e, v);
    e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); };
  const inputs = Array.from(document.querySelectorAll('input')).filter(vis);
  const pw = inputs.find(e => e.type === 'password');
  const before = pw ? inputs.slice(0, inputs.indexOf(pw)) : inputs;
  const user = before.reverse().find(e => ['text', 'email', 'tel', ''].includes(e.type) && !e.value) || before.find(e => ['text', 'email', 'tel', ''].includes(e.type));
  if (user) set(user, %(user)s);
  if (pw) set(pw, %(password)s);
  return JSON.stringify({user: !!user, password: !!pw});
})()"""


def fill_js(user, password):
    import json
    return FILL_JS % {"user": json.dumps(user), "password": json.dumps(password)}


# Runs in every page: tells the browser when you click into a sign-in field, so saved logins can be offered right there.
FIELD_WATCH_JS = r"""(() => { if (window.__xermFields) return; window.__xermFields = 1;
  const post = (m) => { try { window.webkit.messageHandlers.xerm.postMessage(JSON.stringify(m)); } catch (e) {} };
  const isLogin = (t) => t instanceof HTMLInputElement && (t.type === 'password' || t.type === 'email' || /user|email|login/i.test((t.autocomplete || '') + (t.name || '') + (t.id || '')));
  const announce = (t) => { if (!isLogin(t)) return; const r = t.getBoundingClientRect();
    post({a: 'field', t: t.type, h: location.href, x: r.left, y: r.top, w: r.width, ht: r.height}); };
  document.addEventListener('focusin', (e) => announce(e.target), true);
  document.addEventListener('click', (e) => announce(e.target), true);   // a click into a field that already had focus
  document.addEventListener('focusout', () => post({a: 'fieldout'}), true);
  setTimeout(() => announce(document.activeElement), 400);               // a page that focuses its field before this script ran
  new MutationObserver(() => { const a = document.activeElement; if (isLogin(a) && a !== window.__xermLast) { window.__xermLast = a; announce(a); } })
    .observe(document.documentElement, {childList: true, subtree: true}); })();"""

