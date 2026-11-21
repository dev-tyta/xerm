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



# Records what the page complains about (errors, warnings, files that failed to load) so an agent reviewing a front end can
# read it. It starts before the page's own scripts and keeps the last 100 entries.
LOG_JS = r"""(() => { if (window.__xermLog) return; window.__xermLog = [];
  const push = (k, m) => { const l = window.__xermLog; l.push({k: k, m: String(m).slice(0, 300)}); if (l.length > 100) l.shift(); };
  for (const k of ['error', 'warn']) { const o = console[k];
    console[k] = function () { push(k, Array.from(arguments).map((x) => { try { return typeof x === 'string' ? x : JSON.stringify(x); } catch (e) { return String(x); } }).join(' ')); return o.apply(this, arguments); }; }
  window.addEventListener('error', (e) => { if (e.target && e.target !== window) push('resource', (e.target.tagName || '') + ' ' + (e.target.src || e.target.href || '') + ' failed to load');
    else push('error', e.message + ' (' + (e.filename || '').split('/').pop() + ':' + e.lineno + ')'); }, true);
  window.addEventListener('unhandledrejection', (e) => push('error', 'unhandled rejection: ' + ((e.reason && e.reason.message) || e.reason))); })();"""

CONSOLE_JS = "(() => { const l = window.__xermLog || []; window.__xermLog = []; return JSON.stringify(l); })()"

# A quick front-end review of the open page: layout overflow, images, names for controls, labels, contrast, tap size, document basics.
AUDIT_JS = r"""(() => {
  const out = []; const add = (type, detail, el) => out.push({type, detail, at: el ? sel(el) : ''});
  const sel = (e) => { if (!e || !e.tagName) return ''; let s = e.tagName.toLowerCase(); if (e.id) s += '#' + e.id; else if (e.className && typeof e.className === 'string') s += '.' + e.className.trim().split(/\s+/).slice(0, 2).join('.'); return s; };
  const vis = (e) => { const r = e.getBoundingClientRect(); const c = getComputedStyle(e); return r.width > 0 && r.height > 0 && c.visibility !== 'hidden' && c.display !== 'none'; };
  const W = document.documentElement.clientWidth;
  if (document.documentElement.scrollWidth > W + 1) {
    add('overflow', 'page scrolls sideways: content is ' + document.documentElement.scrollWidth + 'px wide in a ' + W + 'px window');
    let n = 0; for (const e of document.body.querySelectorAll('*')) { const r = e.getBoundingClientRect(); if (r.right > W + 1 && vis(e) && n < 5) { add('overflow', 'extends ' + Math.round(r.right - W) + 'px past the right edge', e); n++; } } }
  for (const i of document.images) { if (!i.hasAttribute('alt')) add('image', 'no alt text (' + (i.currentSrc || i.src).split('/').pop() + ')', i);
    else if (i.complete && i.naturalWidth === 0) add('image', 'failed to load (' + (i.currentSrc || i.src).split('/').pop() + ')', i); }
  const name = (e) => (e.getAttribute('aria-label') || e.getAttribute('aria-labelledby') || e.innerText || e.value || e.title || (e.querySelector && e.querySelector('img[alt]') && e.querySelector('img[alt]').alt) || '').trim();
  for (const e of document.querySelectorAll('button, a[href], [role=button]')) { if (vis(e) && !name(e)) add('name', 'control has no accessible name', e); }
  for (const e of document.querySelectorAll('input:not([type=hidden]):not([type=submit]):not([type=button]), select, textarea')) {
    if (vis(e) && !e.getAttribute('aria-label') && !e.getAttribute('aria-labelledby') && !(e.id && document.querySelector('label[for="' + e.id + '"]')) && !e.closest('label')) add('label', 'field has no label' + (e.placeholder ? ' (only a placeholder)' : ''), e); }
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
  const rgba = (s) => { const m = s.match(/[\d.]+/g); return m ? m.map(Number) : [0, 0, 0, 0]; };
  const bgOf = (e) => { while (e) { const b = rgba(getComputedStyle(e).backgroundColor); if (b.length >= 3 && (b[3] === undefined || b[3] > 0.5)) return b; e = e.parentElement; } return [255, 255, 255, 1]; };
  let low = 0; for (const e of document.body.querySelectorAll('p, span, a, li, button, label, h1, h2, h3, h4, td, th, div')) {
    if (low >= 6 || !vis(e) || ![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
    const c = rgba(getComputedStyle(e).color), b = bgOf(e); const l1 = lum(c), l2 = lum(b); const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    const size = parseFloat(getComputedStyle(e).fontSize), bold = parseInt(getComputedStyle(e).fontWeight) >= 700; const need = (size >= 24 || (size >= 18.66 && bold)) ? 3 : 4.5;
    if (ratio < need) { add('contrast', 'text contrast ' + ratio.toFixed(2) + ':1 (needs ' + need + ':1): "' + (e.innerText || '').trim().slice(0, 40) + '"', e); low++; } }
  let small = 0; for (const e of document.querySelectorAll('button, a[href], input[type=checkbox], input[type=radio], [role=button]')) { const r = e.getBoundingClientRect(); if (vis(e) && (r.width < 24 || r.height < 24) && small < 5) { add('tap-target', 'only ' + Math.round(r.width) + 'x' + Math.round(r.height) + 'px', e); small++; } }
  if (!document.title.trim()) add('document', 'page has no title');
  if (!document.documentElement.lang) add('document', 'html has no lang attribute');
  if (!document.querySelector('meta[name=viewport]')) add('document', 'no viewport meta tag (bad on small screens)');
  const h1 = document.querySelectorAll('h1').length; if (h1 !== 1) add('document', h1 + ' h1 headings (expected 1)');
  const ids = {}; for (const e of document.querySelectorAll('[id]')) { if (ids[e.id]) add('document', 'duplicate id "' + e.id + '"', e); ids[e.id] = 1; }
  return JSON.stringify(out); })()"""


ZOOMS = (0.5, 0.67, 0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 3.0)


def next_zoom(cur, step):
    """The zoom level one step up (step=1) or down (step=-1) from `cur`; step=0 resets to 100%."""
    if step == 0:
        return 1.0
    i = min(range(len(ZOOMS)), key=lambda k: abs(ZOOMS[k] - cur))
    return ZOOMS[max(0, min(len(ZOOMS) - 1, i + step))]


def download_name(dest_dir, name, exists):
    """A file name that does not overwrite anything: 'a.pdf', then 'a (1).pdf', 'a (2).pdf'."""
    base, ext = name.rsplit(".", 1) if "." in name.strip(".") else (name, "")
    ext = "." + ext if ext else ""
    n, out = 1, name
    while exists(dest_dir + "/" + out):
        out, n = "%s (%d)%s" % (base, n, ext), n + 1
    return out


# The sizes a front-end review looks at (width, height).
VIEWPORTS = {"phone": (390, 844), "tablet": (820, 1180), "laptop": (1280, 800)}


def viewport_arg(a):
    """(width, height) from an agent's arguments: a preset name, or width and height. None means the full window."""
    preset = str(a.get("preset", "")).lower()
    if preset in ("fit", "full", "reset"):
        return None
    if preset in VIEWPORTS:
        return VIEWPORTS[preset]
    w, h = int(a.get("width", 0)), int(a.get("height", 0))
    if not (200 <= w <= 4000 and 200 <= h <= 4000):
        raise ValueError("width and height must be between 200 and 4000, or use preset: phone, tablet, laptop, fit")
    return (w, h)


def network_lines(entries, only_problems=False, slow_ms=800):
    """A request log as text: failures and slow requests first."""
    def problem(e):
        return e["failed"] or (e["status"] or 0) >= 400 or e["ms"] >= slow_ms
    rows = sorted(entries, key=lambda e: (not problem(e), -e["ms"]))
    out = []
    for e in rows:
        if only_problems and not problem(e):
            continue
        status = "FAILED" if e["failed"] else str(e["status"] or "...")
        out.append("%s  %4d ms  %s%s" % (status.ljust(6), e["ms"], e["url"][:140], "  (%d KB)" % (e["bytes"] // 1024) if e["bytes"] >= 1024 else ""))
    return out


SCROLL_FIX_CSS = "html, body, * { overscroll-behavior: auto !important; }"


def memory_level(avail_mb, psi_some10):
    """How tight memory is: 0 fine, 1 tight (keep few tabs loaded), 2 critical (keep one). Pressure is the share of time
    the system spent waiting for memory, which is what a hang feels like; free memory alone is not."""
    if avail_mb < 700 or psi_some10 > 50:
        return 2
    if avail_mb < 1500 or psi_some10 > 25:
        return 1
    return 0


def read_memory():
    """(available MB, memory pressure avg10) from the kernel; (big, 0) where unavailable."""
    avail, psi = 10 ** 6, 0.0
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemAvailable:"):
                avail = int(line.split()[1]) // 1024
                break
        psi = float(open("/proc/pressure/memory").readline().split("avg10=")[1].split()[0])
    except (OSError, IndexError, ValueError):
        pass
    return avail, psi


PASSKEY_JS = r"""(() => { if (window.__xermPasskey) return; window.__xermPasskey = 1;
  const tell = k => { try { window.webkit.messageHandlers.xerm.postMessage(JSON.stringify({a: "passkey", kind: k, href: location.href})); } catch (e) {} };
  const refuse = () => { return Promise.reject(new DOMException("Passkeys are not available in this browser.", "NotAllowedError")); };
  let c = navigator.credentials;
  if (!c) {  // this web engine has no Credential Management at all: give pages one that answers "nothing stored" and refuses passkeys
    c = { get: () => Promise.resolve(null), create: () => Promise.resolve(null), store: v => Promise.resolve(v), preventSilentAccess: () => Promise.resolve() };
    try { Object.defineProperty(navigator, "credentials", { value: c, configurable: true }); } catch (e) { return; }
  }
  for (const k of ["get", "create"]) {
    const old = c[k] && c[k].bind(c);
    c[k] = function (opts) {
      if (opts && opts.publicKey) { tell(k); return refuse(); }
      return old ? old(opts) : Promise.resolve(null);
    };
  }
})()"""
