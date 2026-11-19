"""Hours screen decisions without GTK (unit-tested)."""
PALETTE = ["#6ea8ff", "#52c28b", "#c9a0ff", "#f0b54a", "#ff7a70", "#5fd0d6"]
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def hm(minutes):
    return "%d h %02d m" % (minutes // 60, minutes % 60)


def compact(minutes):
    h, m = divmod(minutes, 60)
    parts = (["%d h" % h] if h else []) + (["%d m" % m] if m else [])
    return " ".join(parts) or "0 m"


def hours_label(minutes):
    return "%.1fh" % (minutes / 60.0)


def colors(projects):
    """Stable colour per project, biggest first."""
    order = sorted(projects, key=lambda p: -projects[p])
    return {p: PALETTE[i % len(PALETTE)] for i, p in enumerate(order)}


def headline(week):
    total, out = week["agent_minutes"], week["outside_minutes"]
    if total == 0:
        return "No agent time recorded this week yet"
    return "%s this week, %s outside your hours" % (compact(total), compact(out))


def subtitle(settings, hands):
    days = settings.get("days") or list(range(7))
    names = {0: "Sun", 1: "Mon", 2: "Tue", 3: "Wed", 4: "Thu", 5: "Fri", 6: "Sat"}
    ds = [names[d] for d in sorted(days, key=lambda d: (d + 6) % 7)]
    span = ("%s to %s" % (ds[0], ds[-1])) if len(ds) > 1 else ds[0]
    return "Agent time and your own hands-on time (%s). Hours: %s, %02d:00 to %02d:00." % (
        hm(hands), span, settings["start_hour"], settings["end_hour"])


def table(week):
    rows = sorted(week["projects"].items(), key=lambda kv: -kv[1])
    total = week["agent_minutes"] or 1
    return [(p, m, round(100 * m / total)) for p, m in rows]


def bar_segments(day, cmap):
    """[(project, minutes)] bottom-up, biggest project first so the stack order is stable."""
    return sorted(day["projects"].items(), key=lambda kv: -kv[1])
