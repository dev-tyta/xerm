"""Settings window decisions without GTK (unit-tested)."""


def profile_lines(reply):
    """(headline, detail) for the profile card from settings.get."""
    p = (reply or {}).get("profile") or {}
    who = p.get("profile") or {}
    name = who.get("name") or p.get("account") or "Not signed in"
    bits = []
    if who.get("email"):
        bits.append(who["email"])
    bits.append(p.get("account", ""))
    if who.get("plan"):
        bits.append(who["plan"])
    bits.append("Signed in" if p.get("signed_in") else (p.get("reason") or "Not signed in").capitalize())
    return name, " · ".join(b for b in bits if b)


def waka_text(connected):
    return "Connected" if connected else "Not connected. In a terminal: xerm waka set-key (your key) or xerm waka login"


def hours_args(settings, start, end):
    """The full hours settings to save when the window changes start or end; end is always after start."""
    s = dict(settings or {})
    start = max(0, min(23, int(start)))
    end = max(start + 1, min(24, int(end)))
    s["start_hour"], s["end_hour"] = start, end
    return s


def hours_text(settings):
    s = settings or {}
    return "%02d:00 – %02d:00" % (s.get("start_hour", 9), s.get("end_hour", 18))
