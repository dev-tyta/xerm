"""The xerm browser's own data, one folder per profile under ~/.local/share/xerm/browser (private to the user):
history, bookmarks, the pages to restore, and the website data of the web engine. No GTK."""
import json
import os
import re
import sqlite3
import time

from . import browser_import as bi


def root():
    data = os.environ.get("XERM_DATA") or os.path.join(os.path.expanduser("~"), ".local", "share", "xerm")
    return os.path.join(data, "browser")


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "profile"


def profile_dir(pid):
    d = os.path.join(root(), pid)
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
    with open(os.path.join(profile_dir(pid), "tabs.json"), "w") as f:
        json.dump([list(t) for t in tabs], f)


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


def import_chrome(chrome_dir=None, key=None, progress=None):
    """Bring every Chrome profile over. Returns [{id, name, email, history, bookmarks, cookies, tabs}]. Cookies are
    only staged here; the browser view hands them to the engine the next time it opens that profile."""
    chrome_dir = chrome_dir or bi.CHROME_DIR
    key = key or bi.chrome_key()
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
        tabs = bi.open_tabs(src)
        save_tabs(pid, tabs)
        plist.append({"id": pid, "name": p["name"], "email": p["email"], "chrome": p["id"]})
        results.append({"id": pid, "name": p["name"], "email": p["email"], "history": len(hist), "bookmarks": len(marks), "cookies": len(cookies), "tabs": len(tabs)})
    save_profiles(plist)
    return results
