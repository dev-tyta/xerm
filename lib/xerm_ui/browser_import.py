"""Bring a Chrome profile into the xerm browser: history, bookmarks, logins (cookies) and the pages that were open.
Pure Python (sqlite3, hashlib, cryptography); nothing here touches GTK. Chrome's files are only ever read, and
only from a copy, because Chrome keeps them locked while it runs."""
import base64
import hashlib
import json
import os
import re
import shutil
import sqlite3
import struct
import tempfile

CHROME_DIR = os.path.expanduser("~/.config/google-chrome")
WEBKIT_EPOCH = 11644473600  # seconds between 1601-01-01 (Chrome's clock) and 1970-01-01


def list_profiles(chrome_dir=CHROME_DIR):
    """[{id, name, email}] for every Chrome profile, as Chrome names them."""
    try:
        info = json.load(open(os.path.join(chrome_dir, "Local State"))).get("profile", {}).get("info_cache", {})
    except (OSError, ValueError):
        return []
    out = [{"id": k, "name": v.get("name") or k, "email": v.get("user_name") or ""} for k, v in info.items() if os.path.isdir(os.path.join(chrome_dir, k))]
    return sorted(out, key=lambda p: (p["id"] != "Default", p["id"]))


def _copy(path):
    """A private copy of a file Chrome may have locked (plus its journal), in a temp folder the caller removes."""
    d = tempfile.mkdtemp(prefix="xerm-chrome-")
    os.chmod(d, 0o700)
    dst = os.path.join(d, os.path.basename(path))
    shutil.copy2(path, dst)
    for ext in ("-wal", "-journal"):
        if os.path.exists(path + ext):
            shutil.copy2(path + ext, dst + ext)
    return d, dst


def read_history(profile_dir):
    """[(url, title, visit_count, last_visit_unix)] newest first, http(s) only."""
    src = os.path.join(profile_dir, "History")
    if not os.path.exists(src):
        return []
    tmp, db = _copy(src)
    try:
        c = sqlite3.connect(db)
        rows = c.execute("select url, title, visit_count, last_visit_time from urls where hidden = 0 order by last_visit_time desc").fetchall()
        c.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    out = []
    for url, title, n, t in rows:
        if url.startswith(("http://", "https://")):
            out.append((url, title or "", n or 1, max(0, int(t / 1e6) - WEBKIT_EPOCH) if t else 0))
    return out


def read_bookmarks(profile_dir):
    """[(title, url, folder)] from the bookmark bar, other bookmarks and mobile bookmarks."""
    try:
        roots = json.load(open(os.path.join(profile_dir, "Bookmarks"))).get("roots", {})
    except (OSError, ValueError):
        return []
    out = []

    def walk(node, path):  # path is the folder this node lives in (for a folder: the folder itself)
        for ch in node.get("children") or []:
            if ch.get("type") == "url" and ch.get("url", "").startswith(("http://", "https://")):
                out.append((ch.get("name", ""), ch["url"], path))
            elif ch.get("type") == "folder":
                walk(ch, path + "/" + ch.get("name", ""))
    for key in ("bookmark_bar", "other", "synced"):
        if isinstance(roots.get(key), dict):
            walk(roots[key], roots[key].get("name", key))
    return out


# --- logins ---------------------------------------------------------------------------------------------------

def chrome_key(password=None):
    """The AES key Chrome encrypts cookies with on Linux. The password comes from the desktop keyring
    ("Chrome Safe Storage"), the same place Chrome reads it from; with no keyring entry Chrome falls back to
    the fixed password 'peanuts'."""
    if password is None:
        password = _keyring_password() or b"peanuts"
    return hashlib.pbkdf2_hmac("sha1", password, b"saltysalt", 1, 16)


def _keyring_password():
    try:
        import secretstorage
        conn = secretstorage.dbus_init()
        for item in secretstorage.get_default_collection(conn).search_items({"application": "chrome"}):
            if "Safe Storage" in (item.get_label() or ""):
                return item.get_secret()
    except Exception:
        return None
    return None


def decrypt_value(blob, key, host_key="", db_version=24):
    """The plain cookie value from Chrome's encrypted blob ('' when it cannot be read)."""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    if not blob[:3] in (b"v10", b"v11"):
        return blob.decode("utf-8", "ignore")  # an old, unencrypted value
    try:
        dec = Cipher(algorithms.AES(key), modes.CBC(b" " * 16)).decryptor()
        raw = dec.update(blob[3:]) + dec.finalize()
        raw = raw[: -raw[-1]] if 1 <= raw[-1] <= 16 else raw  # PKCS7
    except Exception:
        return ""
    if db_version >= 24 and len(raw) >= 32:  # newer Chrome puts SHA-256(host) in front of the value
        if raw[:32] == hashlib.sha256(host_key.encode()).digest():
            raw = raw[32:]
    return raw.decode("utf-8", "ignore")


def read_cookies(profile_dir, key):
    """[{host, name, value, path, secure, httponly, expires, samesite}] with decrypted values. Expired and
    unreadable cookies are skipped. Values are never printed or logged by this module."""
    src = os.path.join(profile_dir, "Cookies")
    if not os.path.exists(src):
        src = os.path.join(profile_dir, "Network", "Cookies")
    if not os.path.exists(src):
        return []
    import time
    tmp, db = _copy(src)
    try:
        c = sqlite3.connect(db)
        ver = c.execute("select value from meta where key='version'").fetchone()
        ver = int(ver[0]) if ver else 0
        rows = c.execute("select host_key, name, value, encrypted_value, path, is_secure, is_httponly, expires_utc, samesite from cookies").fetchall()
        c.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    now, out = time.time(), []
    for host, name, value, enc, path, secure, httponly, exp, same in rows:
        expires = int(exp / 1e6) - WEBKIT_EPOCH if exp else 0  # 0 = a session cookie
        if expires and expires < now:
            continue
        val = value or (decrypt_value(bytes(enc), key, host, ver) if enc else "")
        if val == "" and enc:
            continue
        out.append({"host": host, "name": name, "value": val, "path": path or "/", "secure": bool(secure), "httponly": bool(httponly),
                    "expires": expires, "samesite": same})
    return out


# --- saved logins ---------------------------------------------------------------------------------------------

def read_logins(profile_dir, key):
    """[{origin, user, password}] from Chrome's saved logins (the local store and the one tied to your Google account),
    decrypted. Passwords are never printed or logged here."""
    out, seen = [], set()
    for name in ("Login Data", "Login Data For Account"):
        src = os.path.join(profile_dir, name)
        if not os.path.exists(src):
            continue
        tmp, db = _copy(src)
        try:
            c = sqlite3.connect(db)
            rows = c.execute("select origin_url, username_value, password_value from logins where blacklisted_by_user = 0 and username_value != ''").fetchall()
            c.close()
        except sqlite3.Error:
            rows = []
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        for origin, user, blob in rows:
            pw = decrypt_value(bytes(blob), key, "", 0) if blob else ""
            if pw and origin.startswith(("http://", "https://")) and (origin, user) not in seen:
                seen.add((origin, user))
                out.append({"origin": origin, "user": user, "password": pw})
    return out


def vault_key():
    """The key xerm encrypts imported logins with. It lives in the desktop keyring, never in a file next to them.
    Returns None when there is no keyring to hold it (then logins are not stored)."""
    try:
        import secretstorage
        conn = secretstorage.dbus_init()
        coll = secretstorage.get_default_collection(conn)
        if coll.is_locked():
            coll.unlock()
        for item in coll.search_items({"application": "xerm-browser"}):
            return item.get_secret()
        secret = base64.urlsafe_b64encode(os.urandom(32))
        coll.create_item("xerm browser vault key", {"application": "xerm-browser"}, secret)
        return secret
    except Exception:
        return None


# --- open tabs ------------------------------------------------------------------------------------------------

def open_tabs(profile_dir):
    """The pages that were open when Chrome last ran: [(title, url)], read from its newest session file. Chrome's
    session files list every navigation of every tab, so this picks, for each tab that was not closed, the page
    it was showing."""
    sess = os.path.join(profile_dir, "Sessions")
    files = sorted(f for f in os.listdir(sess) if f.startswith("Session_")) if os.path.isdir(sess) else []
    if not files:
        return []
    with open(os.path.join(sess, files[-1]), "rb") as f:
        data = f.read()
    return parse_session(data)


def parse_session(data):
    if data[:4] != b"SNSS" or len(data) < 8:
        return []
    pos = 8
    navs, selected, closed, order = {}, {}, set(), []
    while pos + 3 <= len(data):
        size, cmd = struct.unpack_from("<HB", data, pos)
        body = data[pos + 3: pos + 2 + size]
        pos += 2 + size
        if size < 1:
            break
        try:
            if cmd == 6 and len(body) >= 16:  # tab navigation: pickle of tab id, index, url, title
                tab, idx, ulen = struct.unpack_from("<iii", body, 4)
                url = body[16:16 + ulen].decode("utf-8", "ignore")
                p = 16 + ((ulen + 3) & ~3)
                tlen = struct.unpack_from("<i", body, p)[0]
                title = body[p + 4:p + 4 + tlen * 2].decode("utf-16-le", "ignore") if 0 <= tlen < 4096 else ""
                navs[(tab, idx)] = (title, url)
                if tab not in order:
                    order.append(tab)
            elif cmd == 7 and len(body) >= 8:  # which navigation entry a tab is showing
                tab, idx = struct.unpack_from("<ii", body, 0)
                selected[tab] = idx
            elif cmd == 16 and len(body) >= 4:  # tab closed
                closed.add(struct.unpack_from("<i", body, 0)[0])
        except (struct.error, ValueError):
            continue
    out, seen = [], set()
    for tab in order:
        if tab in closed:
            continue
        idx = selected.get(tab)
        entry = navs.get((tab, idx)) if idx is not None else None
        if entry is None:
            entry = max(((i, e) for (t, i), e in navs.items() if t == tab), key=lambda x: x[0], default=(0, None))[1]
        if entry and entry[1].startswith(("http://", "https://")) and entry[1] not in seen:
            seen.add(entry[1])
            out.append(entry)
    return out
