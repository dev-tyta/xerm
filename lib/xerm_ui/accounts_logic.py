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
