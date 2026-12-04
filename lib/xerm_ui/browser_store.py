"""The xerm browser's own data, one folder per profile under ~/.local/share/xerm/browser (private to the user):
history, bookmarks, the pages to restore, and the website data of the web engine. No GTK."""
import json
import os
import shutil
import re
import sqlite3
import time
from urllib.parse import urlparse

from . import browser_import as bi


def root():
    data = os.environ.get("XERM_DATA") or os.path.join(os.path.expanduser("~"), ".local", "share", "xerm")
    return os.path.join(data, "browser")


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "profile"


PRIVATE = "private"  # the private window: its files live in memory-backed storage and are deleted when it closes


def private_dir():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "xerm-private-%d" % os.getuid())


def profile_dir(pid):
    d = private_dir() if pid == PRIVATE else os.path.join(root(), pid)
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def profiles():
    """The profiles that exist: [{id, name, email}], default first."""
    try:
        meta = json.load(open(os.path.join(root(), "profiles.json")))
    except (OSError, ValueError):
        meta = []
    return meta or [{"id": "default", "name": "Default", "email": ""}]


def save_profiles(plist):
    os.makedirs(root(), mode=0o700, exist_ok=True)
    tmp = os.path.join(root(), "profiles.json.tmp")
    with open(tmp, "w") as f:
        json.dump(plist, f)
    os.replace(tmp, os.path.join(root(), "profiles.json"))


def _db(pid):
    c = sqlite3.connect(os.path.join(profile_dir(pid), "history.db"))
    c.execute("create table if not exists h (url text primary key, title text, visits int, last int)")
    c.execute("create index if not exists h_last on h(last desc)")
    return c


def add_history(pid, rows):
    """rows: (url, title, visit_count, last_visit_unix). Existing pages keep the larger counts and later times."""
    c = _db(pid)
    c.executemany("insert into h values (?,?,?,?) on conflict(url) do update set title=case when excluded.title != '' then excluded.title else title end, "
                  "visits=max(visits, excluded.visits), last=max(last, excluded.last)", rows)
    c.commit()
    c.close()


def visit(pid, url, title):
    c = _db(pid)
    c.execute("insert into h values (?,?,1,?) on conflict(url) do update set visits=visits+1, last=excluded.last, title=case when excluded.title != '' then excluded.title else title end",
              (url, title or "", int(time.time())))
    c.commit()
    c.close()


def suggest(pid, text, limit=8):
    """Pages the address bar can offer for what was typed: titles or addresses containing every word, most used and
    most recent first. Bookmarks come first."""
    words = [w for w in text.lower().split() if w][:4]
    if not words:
        return []
    out, seen = [], set()
    for title, url, _f in bookmarks(pid):
        if all(w in (title + " " + url).lower() for w in words):
            out.append((title or url, url, True))
            seen.add(url)
    c = _db(pid)
    cond = " and ".join("(lower(url) like ? or lower(title) like ?)" for _ in words)
    args = [x for w in words for x in ("%" + w + "%", "%" + w + "%")]
    for url, title, _v, _l in c.execute("select url, title, visits, last from h where " + cond + " order by visits desc, last desc limit ?", args + [limit * 2]):
        if url not in seen:
            out.append((title or url, url, False))
            seen.add(url)
    c.close()
    return out[:limit]


def recent(pid, text="", limit=40):
    """[(title, url, last_visit_unix)] newest first, optionally only pages matching every word typed."""
    words = [w for w in text.lower().split() if w][:4]
    cond = " and ".join("(lower(url) like ? or lower(title) like ?)" for _ in words) or "1"
    args = [x for w in words for x in ("%" + w + "%", "%" + w + "%")]
    c = _db(pid)
    rows = c.execute("select title, url, last from h where " + cond + " order by last desc limit ?", args + [limit]).fetchall()
    c.close()
    return [(t or u, u, l) for t, u, l in rows]


def icon_path(pid, host):
    """Where a site's small icon is kept: one PNG per host, so tabs show it even while unloaded or after a restart."""
    safe = re.sub(r"[^a-z0-9.-]", "_", (host or "").lower())[:80] or "unknown"
    d = os.path.join(profile_dir(pid), "icons")
    os.makedirs(d, mode=0o700, exist_ok=True)
    return os.path.join(d, safe.lstrip(".") + ".png")


def desktop_wallpaper():
    """Path of the desktop's current wallpaper image, or ''."""
    import subprocess
    from urllib.parse import unquote, urlparse
    for schema in ("org.cinnamon.desktop.background", "org.gnome.desktop.background"):
        try:
            out = subprocess.run(["gsettings", "get", schema, "picture-uri"], capture_output=True, text=True, timeout=1.5).stdout.strip().strip("'")
        except (OSError, subprocess.SubprocessError):
            continue
        if out.startswith("file://"):
            p = unquote(urlparse(out).path)
            if os.path.isfile(p):
                return p
    return ""


def home_image(settings):
    """The image behind the new tab page for these settings, or ''."""
    if settings["home_bg"] == "wallpaper":
        return desktop_wallpaper()
    if settings["home_bg"] == "image" and os.path.isfile(settings.get("home_image", "")):
        return settings["home_image"]
    return ""


def preview_dir():
    """Files xerm shows inside its own browser (xerm://preview/<name>): concept sheets, mock-ups, reports."""
    d = os.path.join(root(), "..", "preview")
    d = os.path.normpath(d)
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def docs_dir():
    """Converted documents: pages made from pdf, Word, Excel and the rest, kept so a reopened document is instant."""
    d = os.path.normpath(os.path.join(root(), "..", "docs-cache"))
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def history_count(pid):
    c = _db(pid)
    n = c.execute("select count(*) from h").fetchone()[0]
    c.close()
    return n


def bookmarks(pid):
    try:
        return [tuple(b) for b in json.load(open(os.path.join(profile_dir(pid), "bookmarks.json")))]
    except (OSError, ValueError):
        return []


def save_bookmarks(pid, rows):
    with open(os.path.join(profile_dir(pid), "bookmarks.json"), "w") as f:
        json.dump([list(r) for r in rows], f)


def get_tabs(pid):
    try:
        return [tuple(t) for t in json.load(open(os.path.join(profile_dir(pid), "tabs.json")))]
    except (OSError, ValueError):
        return []


def save_tabs(pid, tabs):
    """tabs: (title, url) or (title, url, group)."""
    with open(os.path.join(profile_dir(pid), "tabs.json"), "w") as f:
        json.dump([list(t) for t in tabs], f)


GROUP_COLORS = ["#5aa9ff", "#6fcf97", "#f0b54a", "#ff7a70", "#b48cff", "#4fd1c5", "#f58fb0"]


def get_groups(pid):
    """{name: {"color": "#rrggbb", "collapsed": bool}} in the order the groups were made."""
    try:
        raw = json.load(open(os.path.join(profile_dir(pid), "groups.json")))
    except (OSError, ValueError):
        return {}
    return {str(k)[:30]: {"color": v.get("color") if v.get("color") in GROUP_COLORS else GROUP_COLORS[0], "collapsed": bool(v.get("collapsed"))}
            for k, v in raw.items() if isinstance(v, dict)}


def save_groups(pid, groups):
    with open(os.path.join(profile_dir(pid), "groups.json"), "w") as f:
        json.dump(groups, f)


def stage_cookies(pid, cookies):
    """Chrome's logins wait here (private file) until the web engine has taken them over, then the file is deleted."""
    p = os.path.join(profile_dir(pid), "staged-cookies.json")
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(cookies, f)
    return len(cookies)


def take_staged_cookies(pid):
    p = os.path.join(profile_dir(pid), "staged-cookies.json")
    try:
        cookies = json.load(open(p))
    except (OSError, ValueError):
        return []
    try:
        size = os.path.getsize(p)
        with open(p, "r+b") as f:  # overwrite before unlinking: the values were secrets
            f.write(b"\0" * size)
            f.flush()
            os.fsync(f.fileno())
    except OSError:
        pass
    os.remove(p)
    return cookies


DEFAULT_PINS = [["Figma", "https://www.figma.com/"], ["Google Meet", "https://meet.google.com/"], ["Google Cloud", "https://console.cloud.google.com/"],
                ["AWS", "https://console.aws.amazon.com/"], ["Gmail", "https://mail.google.com/"], ["GitHub", "https://github.com/"]]
SETTINGS = {"agents_never": [], "browser_engine": "auto", "restore_tabs": True, "search_custom": "", "settings_pane": "general", "term_copy_on_select": True, "browser_warm": True, "last_profile": "", "capture_always": [], "capture_never": [], "agents_always": [], "block_ads": True, "login_never": [], "zoom": {}, "vpn_profiles": [], "home_bg": "theme", "home_image": "", "theme": "system", "pins": DEFAULT_PINS, "tabs_collapsed": False, "rail_order": [], "rail_hidden": [], "rail_off": False, "live_tabs": 4, "idle_minutes": 10, "search": "DuckDuckGo", "meetings": "embed"}
HOME_BGS = {"theme": "Theme default", "aurora": "Aurora (animated)", "grid": "Grid drift (animated)", "none": "Plain",
            "wallpaper": "Desktop wallpaper", "image": "My image\u2026"}
ENGINES = {"DuckDuckGo": "https://duckduckgo.com/?q=", "Google": "https://www.google.com/search?q=", "Bing": "https://www.bing.com/search?q=", "Brave": "https://search.brave.com/search?q=", "Ecosia": "https://www.ecosia.org/search?q=",
           "Startpage": "https://www.startpage.com/do/search?q=", "Yahoo": "https://search.yahoo.com/search?p=", "Kagi": "https://kagi.com/search?q="}


def settings():
    try:
        got = json.load(open(os.path.join(root(), "settings.json")))
    except (OSError, ValueError):
        got = {}
    out = dict(SETTINGS)
    out.update({k: v for k, v in got.items() if k in SETTINGS and type(v) is type(SETTINGS[k])})
    out["live_tabs"] = max(1, min(out["live_tabs"], 12))
    out["idle_minutes"] = max(1, min(out["idle_minutes"], 240))
    if out["search"] not in ENGINES and out["search"] != "Custom":
        out["search"] = "DuckDuckGo"
    from . import browser_theme
    if out["theme"] not in browser_theme.THEMES:
        out["theme"] = browser_theme.DEFAULT
    for k in ("agents_always", "agents_never"):
        out[k] = [str(a)[:40] for a in out[k] if isinstance(a, str) and a][:20]
    out["zoom"] = {str(k): float(v) for k, v in out["zoom"].items() if isinstance(v, (int, float)) and 0.25 <= v <= 5}
    if out["home_bg"] not in HOME_BGS:
        out["home_bg"] = "theme"
    out["pins"] = [[str(p[0]), str(p[1])] for p in out["pins"] if isinstance(p, (list, tuple)) and len(p) == 2 and str(p[1]).startswith(("http://", "https://"))][:24]
    return out


def save_settings(s):
    os.makedirs(root(), mode=0o700, exist_ok=True)
    with open(os.path.join(root(), "settings.json"), "w") as f:
        json.dump({k: s[k] for k in SETTINGS if k in s}, f)


def search_base(s=None):
    """The address words are appended to: a built-in engine, or the user's own when it ends in %s (the Chromium browser accepts %s anywhere)."""
    s = s or settings()
    if s.get("search") == "Custom" and str(s.get("search_custom", "")).startswith(("http://", "https://")) and str(s["search_custom"]).endswith("%s"):
        return s["search_custom"][:-2]
    return ENGINES.get(s.get("search"), ENGINES["DuckDuckGo"])


def avatar(p, chrome_dir=None):
    """Path of a profile's picture (the Google account photo Chrome kept), copied into xerm's folder; '' if there is none."""
    mine = os.path.join(profile_dir(p["id"]), "avatar.png")
    if os.path.exists(mine):
        return mine
    src = os.path.join(chrome_dir or bi.CHROME_DIR, p.get("chrome", ""), "Google Profile Picture.png")
    if p.get("chrome") and os.path.exists(src):
        shutil.copyfile(src, mine)
        return mine
    return ""


def save_logins(pid, logins, key):
    """Imported logins, encrypted with the keyring key (Fernet) in a 0600 file; the plain text never touches the disk."""
    from cryptography.fernet import Fernet
    p = os.path.join(profile_dir(pid), "logins.enc")
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(Fernet(key).encrypt(json.dumps(logins).encode()))
    _LOGINS.pop(pid, None)
    return len(logins)


_LOGINS = {}


def _same_site(a, b):
    return a == b or a.endswith("." + b) or b.endswith("." + a)


def logins_for(pid, host, key):
    """[(username, password)] saved for a site (its own host or a sibling such as accounts.example.com)."""
    from cryptography.fernet import Fernet, InvalidToken
    if pid not in _LOGINS:
        try:
            _LOGINS[pid] = json.loads(Fernet(key).decrypt(open(os.path.join(profile_dir(pid), "logins.enc"), "rb").read()))
        except (OSError, ValueError, InvalidToken):
            _LOGINS[pid] = []
    seen, out = set(), []
    for l in _LOGINS[pid]:
        h = (urlparse(l["origin"]).hostname or "").lower()
        if h and _same_site(h, host) and (l["user"], l["password"]) not in seen:
            seen.add((l["user"], l["password"]))
            out.append((l["user"], l["password"]))
    return out


def add_login(pid, origin, user, password, key):
    """Add or update one saved login (encrypted with the keyring key). Returns True when it was new or changed."""
    from cryptography.fernet import Fernet, InvalidToken
    p = os.path.join(profile_dir(pid), "logins.enc")
    try:
        items = json.loads(Fernet(key).decrypt(open(p, "rb").read()))
    except (OSError, ValueError, InvalidToken):
        items = []
    host = (urlparse(origin).hostname or "").lower()
    for l in items:
        if (urlparse(l["origin"]).hostname or "").lower() == host and l["user"] == user:
            if l["password"] == password:
                return False
            l["password"] = password
            break
    else:
        items.append({"origin": origin.split("?")[0].split("#")[0], "user": user, "password": password})
    save_logins(pid, items, key)
    return True


def has_logins(pid):
    return os.path.exists(os.path.join(profile_dir(pid), "logins.enc"))


def import_logins(chrome_dir=None, vault_key=None, progress=None):
    """Bring only the saved logins over from every Chrome profile already imported. Returns {profile id: count}."""
    chrome_dir = chrome_dir or bi.CHROME_DIR
    key = bi.chrome_key()
    vault = bi.vault_key() if vault_key is None else vault_key
    if not vault:
        raise RuntimeError("the desktop keyring is not available to keep the logins safe")
    out = {}
    for p in profiles():
        if not p.get("chrome"):
            continue
        if progress:
            progress("Reading logins of %s\u2026" % p["name"])
        logins = bi.read_logins(os.path.join(chrome_dir, p["chrome"]), key)
        if logins:
            save_logins(p["id"], logins, vault)
        out[p["id"]] = len(logins)
    return out


def import_chrome(chrome_dir=None, key=None, progress=None, vault_key=None):
    """Bring every Chrome profile over. Returns [{id, name, email, history, bookmarks, cookies, tabs}]. Cookies are
    only staged here; the browser view hands them to the engine the next time it opens that profile."""
    chrome_dir = chrome_dir or bi.CHROME_DIR
    key = key or bi.chrome_key()
    chrome_key = key
    vault = bi.vault_key() if vault_key is None else (vault_key or None)  # False: no vault (tests)
    results, plist = [], []
    for p in bi.list_profiles(chrome_dir):
        pid = slug(p["name"] + ("-" + p["email"].split("@")[0] if p["email"] and p["name"] == "Testimony" else ""))
        while any(x["id"] == pid for x in plist):
            pid += "-2"
        src = os.path.join(chrome_dir, p["id"])
        if progress:
            progress("Reading %s…" % p["name"])
        hist = bi.read_history(src)
        add_history(pid, hist)
        marks = bi.read_bookmarks(src)
        save_bookmarks(pid, marks)
        cookies = bi.read_cookies(src, key)
        stage_cookies(pid, cookies)
        logins = bi.read_logins(src, chrome_key) if vault else []
        if logins:
            save_logins(pid, logins, vault)
        tabs = bi.open_tabs(src)
        save_tabs(pid, tabs)
        plist.append({"id": pid, "name": p["name"], "email": p["email"], "chrome": p["id"]})
        avatar(plist[-1], chrome_dir)
        results.append({"id": pid, "name": p["name"], "email": p["email"], "history": len(hist), "bookmarks": len(marks), "cookies": len(cookies), "logins": len(logins), "tabs": len(tabs)})
    save_profiles(plist)
    return results
