"""Pure view-model helpers for the board (no GTK, unit-tested)."""

GLYPH = {"working": "●", "waiting": "◐", "done": "✓", "idle": "○"}
WORD = {"working": "Working", "waiting": "Needs you", "done": "Finished", "idle": "Idle"}
ORDER = [("Needs you", "waiting"), ("Working", "working"), ("Finished", "done"), ("Idle", "idle")]


def glyph(status):
    return GLYPH.get(status, "○")


def age_text(sec):
    sec = int(sec or 0)
    if sec < 60:
        return "%ds" % sec
    if sec < 3600:
        return "%dm" % (sec // 60)
    return "%dh" % (sec // 3600)


def group_sessions(sessions):
    """[(title, [views])] in display order; empty groups omitted; longest-waiting first within a group."""
    out = []
    for title, status in ORDER:
        rows = [v for v in sessions if v.get("status") == status]
        if not rows:
            continue
        rows.sort(key=lambda v: -int(v.get("age") or 0))
        out.append((title, rows))
    return out


def status_text(v):
    """Always words, never colour alone: 'Working', 'Needs you · Bash: rm -rf x (42s)'."""
    st = v.get("status", "idle")
    word = WORD.get(st, "Idle")
    now = v.get("now")
    if now and st in ("waiting", "working"):
        extra = now.get("summary", "")
        secs = v.get("now_secs") or 0
        if extra:
            return "%s · %s%s" % (word, extra, " (%s)" % age_text(secs) if secs else "")
    return word


def chips(v):
    m = v.get("method") or {}
    out = []
    if m.get("mode"):
        out.append(m["mode"])
    for name, n in sorted((m.get("skills") or {}).items()):
        out.append("skill %s ×%d" % (name, n))
    for server, tools in sorted((m.get("mcp") or {}).items()):
        out.append("mcp %s ×%d" % (server, sum(tools.values())))
    for name, n in sorted((m.get("sub_agents") or {}).items()):
        out.append("agent %s ×%d" % (name, n))
    return out


def plan_progress(v):
    tasks = v.get("tasks") or []
    return (sum(1 for t in tasks if t.get("status") == "completed"), len(tasks))
