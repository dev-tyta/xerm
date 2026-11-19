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
