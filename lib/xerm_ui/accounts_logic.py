"""Account display decisions without GTK (unit-tested)."""


def status_text(a):
    if a.get("signed_in"):
        return "Signed in"
    return {"sign in again": "Sign in again", "not signed in": "Not signed in"}.get(a.get("reason"), "Not signed in")


def needs_login(a):
    return not a.get("signed_in")


def show_account_chip(sessions):
    """Only label sessions with their account once more than one account is actually in use."""
    return any((v.get("account") or "Default") != "Default" for v in sessions)


def account_chip(v):
    return v.get("account") or "Default"


def choices(accounts, current=None):
    """[(id, label)] for 'run under…' pickers; the session's own account first."""
    items = [(a["id"], a["name"] + ("" if a.get("signed_in") else "  (sign in first)")) for a in accounts]
    items.sort(key=lambda it: 0 if it[1].split("  ")[0] == current else 1)
    return items


def warn_text(a):
    if needs_login(a):
        return "%s needs you to sign in before new sessions can start." % a["name"]
    return ""


def usage_line(u):
    """('5h 48% \u00b7 resets in 1h 09m \u00b7 7-day 81%', 'ok|warn|crit', fraction) for one account's usage summary."""
    from . import model
    if not u or not u.get("known"):
        return ("No usage reported yet. Start a session on this account.", "ok", 0.0)
    pct = u.get("five_hour_pct", 0)
    parts = ["5h %d%%" % round(pct)]
    if u.get("five_hour_resets_in"):
        parts.append("resets in %s" % model._dur(u["five_hour_resets_in"]))
    if u.get("seven_day_pct"):
        parts.append("7-day %d%%" % round(u["seven_day_pct"]))
    level = "crit" if pct >= 90 else "warn" if pct >= 80 else "ok"
    return (" \u00b7 ".join(parts), level, min(max(pct / 100.0, 0.0), 1.0))


def switcher_items(accounts, usage):
    """[(id, label, active, signed_in)] for the top-bar switcher."""
    out = []
    for a in accounts:
        u = (usage or {}).get(a["name"]) or {}
        pct = " %d%%" % round(u["five_hour_pct"]) if u.get("known") else ""
        out.append((a["id"], a["name"] + pct, bool(a.get("active")), bool(a.get("signed_in"))))
    return out


def limit_used_up(accounts, usage):
    """When the active account has used (nearly) all of its 5-hour limit and no other signed-in account has room,
    offer to keep working with OpenCode (a free model). It never switches anything by itself."""
    active = next((a for a in accounts if a.get("active")), None)
    if not active:
        return None
    u = (usage or {}).get(active["name"]) or {}
    if not u.get("known") or u.get("five_hour_pct", 0) < 95:
        return None
    for a in accounts:
        if a is not active and a.get("signed_in") and ((usage or {}).get(a["name"]) or {}).get("five_hour_pct", 100) < 80:
            return None  # another account can take over: that offer is the better one
    mins = int((u.get("five_hour_resets_in") or 0) // 60)
    when = " It resets in %s." % ("%dh %02dm" % (mins // 60, mins % 60) if mins >= 60 else "%d min" % mins) if mins > 0 else ""
    return {"text": "%s has used its 5-hour limit.%s Keep working with OpenCode (free)? Your tasks and the project's conversations carry over." % (active["name"], when)}


def limit_suggestion(accounts, usage):
    """When the active account is nearly out of its 5-hour limit and another signed-in account has room,
    offer a one-click switch for NEW sessions. Never switches by itself."""
    active = next((a for a in accounts if a.get("active")), None)
    if not active:
        return None
    u = (usage or {}).get(active["name"]) or {}
    if not u.get("known") or u.get("five_hour_pct", 0) < 90:
        return None
    best = None
    for a in accounts:
        if a is active or not a.get("signed_in"):
            continue
        pct = ((usage or {}).get(a["name"]) or {}).get("five_hour_pct", 0)
        if pct < 80 and (best is None or pct < best[1]):
            best = (a, pct)
    if not best:
        return None
    a, pct = best
    return {"to_id": a["id"], "to_name": a["name"],
            "text": "%s is at %d%% of its 5-hour limit. Start new sessions on %s (%d%% used)?" % (active["name"], round(u["five_hour_pct"]), a["name"], round(pct))}
