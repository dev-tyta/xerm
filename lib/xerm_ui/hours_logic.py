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


TOP, BOTTOM = 34, 26


def bar_rects(week, width, height):
    """[(day_index, project, x, y, w, h)] for every stack segment, y from the top. Shared by draw and hover."""
    days = week["days"]
    peak = max([d["total"] for d in days] + [60])
    slot = width / 7.0
    bw = min(64.0, slot * 0.5)
    out = []
    for i, d in enumerate(days):
        x = i * slot + (slot - bw) / 2
        y = height - BOTTOM
        for proj, mins in bar_segments(d, {}):
            h = (height - TOP - BOTTOM) * mins / float(peak)
            out.append((i, proj, x, y - h, bw, h))
            y -= h
    return out


def hit_test(week, width, height, px, py):
    """(day_index, project or None) under the pointer. The whole column counts, so hovering near a bar works."""
    slot = width / 7.0
    if not (0 <= px < width and 0 <= py < height):
        return None
    day = int(px // slot)
    for i, proj, x, y, w, h in bar_rects(week, width, height):
        if i == day and x <= px <= x + w and y <= py <= y + h:
            return (day, proj)
    return (day, None)


def tooltip(week, hit):
    if not hit:
        return ""
    day, proj = hit
    d = week["days"][day]
    head = "%s %s" % (DAYS[day], d["date"][5:])
    if proj:
        return "%s\n%s: %s" % (head, proj, hm(d["projects"][proj]))
    if not d["total"]:
        return "%s\nNo agent time" % head
    lines = ["%s: %s" % (p, hm(m)) for p, m in bar_segments(d, {})]
    return "%s \u00b7 %s\n%s" % (head, hm(d["total"]), "\n".join(lines))


def leaderboard_rows(board):
    """[(rank, name, total 'Hh Mm', daily average 'Hh Mm')] sorted by rank."""
    rows = sorted(board.get("rows") or [], key=lambda r: r.get("rank", 999))
    return [(r.get("rank", 0), r.get("name", "?"), compact(r.get("seconds", 0) // 60), compact(r.get("daily_avg", 0) // 60)) for r in rows]


def ease_out(t):
    t = min(max(t, 0.0), 1.0)
    return 1 - (1 - t) ** 3


def timeline_range(today, hands, settings, default_lo=6 * 60, hi=24 * 60):
    """(lo, hi) minutes for the Today timeline: starts at 06:00 but earlier if there is earlier activity or the
    working day starts earlier, rounded down to the hour."""
    starts = [s for ivs in (today or {}).values() for s, _e in ivs] + [s for s, _e in hands or []]
    starts.append(int(settings.get("start_hour", 9)) * 60)
    lo = min([default_lo] + starts)
    return (lo // 60 * 60, hi)


def clean_today(today):
    """Today's intervals without projects that have none (the daemon sends null for those, which broke the timeline) and without
    the helper sessions the week view already hides."""
    return {p: [tuple(iv) for iv in ivs] for p, ivs in (today or {}).items() if ivs and not p.startswith(NOISE)}


def now_minute(now=None):
    import time
    t = time.localtime(now)
    return t.tm_hour * 60 + t.tm_min


NOISE = ("remember-summarizer",)


def clean_week(week):
    """The week without helper sessions (the remember plugin's temporary summarizer runs), totals recomputed."""
    if not week:
        return week

    def keep(p):
        return not p.startswith(NOISE)
    w = dict(week)
    days = []
    for d in week.get("days") or []:
        d = dict(d)
        d["projects"] = {p: m for p, m in (d.get("projects") or {}).items() if keep(p)}
        d["total"] = sum(d["projects"].values())
        days.append(d)
    w["days"] = days
    w["projects"] = {p: m for p, m in (week.get("projects") or {}).items() if keep(p)}
    w["agent_minutes"] = sum(w["projects"].values())
    return w


def legend_names(cmap, projects, limit=10):
    """The projects named in the chart legend: the biggest ones, then how many more there are."""
    names = sorted(cmap, key=lambda p: -(projects or {}).get(p, 0))
    return names[:limit], max(0, len(names) - limit)


def today_line(today, hands, usage_text=""):
    """One line for the Board: agent time and your own hands-on time so far today (each interval is [start_minute, end_minute])."""
    def mins(ivs):
        return sum(max(0, e - s) for s, e in ivs)
    agent = sum(mins(v) for v in clean_today(today).values())
    own = mins(hands or [])

    def hm(m):
        return "%d h %02d m" % (m // 60, m % 60) if m >= 60 else "%d m" % m
    parts = ["Today: %s of agent work" % hm(agent) if agent else "Today: no agent work yet"]
    if own:
        parts.append("%s hands-on" % hm(own))
    if usage_text:
        parts.append(usage_text)
    return "  \u00b7  ".join(parts)


def stats(week, hands_minutes):
    """[(label, value text)] for the strip under the title: what the week adds up to, in plain words."""
    days = week.get("days") or []
    busiest = max(days, key=lambda d: d.get("total", 0), default=None)
    active = sum(1 for d in days if d.get("total", 0) > 0)
    return [("Agent time", compact(week["agent_minutes"])), ("Your hands-on time", compact(hands_minutes)),
            ("Outside your hours", compact(week.get("outside_minutes", 0))),
            ("Busiest day", "%s \u00b7 %s" % (DAYS[days.index(busiest)] if busiest in days and days.index(busiest) < 7 else "", compact(busiest["total"])) if busiest and busiest.get("total") else "None yet"),
            ("Days with agent work", "%d of 7" % active)]


def csv_text(week):
    """The week as CSV (day, project, minutes), for a spreadsheet or an invoice."""
    import csv
    import io
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Day", "Project", "Minutes"])
    for i, d in enumerate(week.get("days") or []):
        for p, m in sorted((d.get("projects") or {}).items(), key=lambda kv: -kv[1]):
            w.writerow([DAYS[i] if i < 7 else i, p, m])
    return out.getvalue()


def summary_text(week, hands_minutes):
    """A short plain-text summary to paste into a message or a status report."""
    lines = ["Agent time this week: %s" % compact(week["agent_minutes"]), "Hands-on time: %s" % compact(hands_minutes)]
    if week.get("outside_minutes"):
        lines.append("Outside working hours: %s" % compact(week["outside_minutes"]))
    lines += ["  %s: %s (%d%%)" % (p, compact(m), pct) for p, m, pct in table(week)]
    return "\n".join(lines)
