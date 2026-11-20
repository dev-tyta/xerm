"""Hub (xerm's tool server) display decisions without GTK (unit-tested)."""
import time


def ago(ts, now=None):
    if not ts:
        return "never"
    sec = max(0, int((now or time.time()) - ts))
    for size, unit in ((86400, "d"), (3600, "h"), (60, "m")):
        if sec >= size:
            return "%d%s ago" % (sec // size, unit)
    return "just now"


def headline(reply):
    r = reply or {}
    calls = sum(t.get("calls", 0) for t in r.get("tools") or [])
    n = len(r.get("problems") or [])
    mem = r.get("memory") or {}
    return "%d tool call%s since start · %d client%s · %d shared note%s in %d project%s · %s" % (
        calls, "" if calls == 1 else "s", len(r.get("clients") or []), "" if len(r.get("clients") or []) == 1 else "s",
        mem.get("notes", 0), "" if mem.get("notes", 0) == 1 else "s", mem.get("projects", 0), "" if mem.get("projects", 0) == 1 else "s",
        "%d thing%s to look at" % (n, "" if n == 1 else "s") if n else "all good")


def tool_row(t, now=None):
    """(name, detail, level) for one tool; level is ok / warn / faint."""
    calls, errs = t.get("calls", 0), t.get("errors", 0)
    if not calls:
        return t["name"], "not used yet", "faint"
    detail = "%d call%s · %d ms avg · last %s" % (calls, "" if calls == 1 else "s", t.get("avg_ms", 0), ago(t.get("last_ts"), now))
    if errs:
        detail += " · %d failed" % errs
    return t["name"], detail, "warn" if errs and errs * 100 // calls >= 30 else "ok"


def call_row(c, now=None):
    where = (c.get("project") or "").rstrip("/").rsplit("/", 1)[-1] or "?"
    left = "%s · %s · %s" % (c.get("tool", "?"), c.get("agent", "?"), where)
    right = "%s · %d ms" % (ago(c.get("ts"), now), c.get("ms", 0))
    return left, right + ("" if c.get("ok") else " · failed"), "ok" if c.get("ok") else "warn"


def client_row(c, now=None):
    where = (c.get("project") or "").rstrip("/").rsplit("/", 1)[-1] or "?"
    return "%s in %s" % (c.get("agent", "?"), where), "%d call%s · last %s" % (c.get("calls", 0), "" if c.get("calls", 0) == 1 else "s", ago(c.get("last_ts"), now))


def call_error(c):
    """The full error text of a failed call (empty when it worked): it is shown in full under the call."""
    return "" if c.get("ok") else (c.get("err") or "failed")


def note_row(n, now=None):
    """(text, meta, css, body) for a shared note: the note in full, and who wrote it, where and when."""
    where = (n.get("project") or "").rstrip("/").rsplit("/", 1)[-1] or "everywhere"
    meta = "%s \u00b7 %s \u00b7 %s \u00b7 %s" % (n.get("kind", "note"), n.get("agent", "?"), where, ago(n.get("ts"), now))
    return n.get("text", ""), "", "faint", meta
