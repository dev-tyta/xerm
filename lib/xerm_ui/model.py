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


def group_sessions(sessions, flat=False):
    """[(title, [views])]. Grouped by status (empty groups omitted) or, with flat=True, one list. Either way
    the agent worked on most recently comes first."""
    if flat:
        return [("Recently worked on", sorted(sessions, key=lambda v: int(v.get("age") or 0)))] if sessions else []
    out = []
    for title, status in ORDER:
        rows = [v for v in sessions if v.get("status") == status]
        if not rows:
            continue
        rows.sort(key=lambda v: int(v.get("age") or 0))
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


MODE = {"default": "asks first", "": "asks first", "plan": "plan mode", "acceptEdits": "accept edits",
        "bypassPermissions": "auto mode", "auto": "auto mode"}


def chips(v, show_account=False):
    m = v.get("method") or {}
    if v.get("agent") == "opencode":  # another tool: say which one and which model, nothing Claude-specific
        mod = m.get("model") or ""
        return ["OpenCode"] + ([mod] if mod else []) + (["free"] if mod.endswith("-free") else [])
    out = [v.get("account") or "Default"] if show_account else []
    out.append(MODE.get(m.get("mode") or "", m.get("mode")))
    skills = sum((m.get("skills") or {}).values())
    mcp = len(m.get("mcp") or {})
    subs = sum((m.get("sub_agents") or {}).values())
    if skills:
        out.append("%d skill%s" % (len(m["skills"]), "" if len(m["skills"]) == 1 else "s"))
    if mcp:
        out.append("%d MCP" % mcp)
    if subs:
        out.append("%d sub-agent%s" % (subs, "" if subs == 1 else "s"))
    return out


def plan_progress(v):
    tasks = v.get("tasks") or []
    return (sum(1 for t in tasks if t.get("status") == "completed"), len(tasks))


def _n(n, one, many):
    return "%d %s" % (n, one if n == 1 else many)


def headline(sessions):
    w = sum(1 for v in sessions if v.get("status") == "waiting")
    k = sum(1 for v in sessions if v.get("status") == "working")
    if not sessions:
        return "No agents yet"
    need = ("1 agent needs you" if w == 1 else "%d agents need you" % w) if w else ""
    work = ("1 is working" if k == 1 else "%d are working" % k) if k else ""
    if need and work:
        return "%s, %s" % (need, work)
    if need:
        return need
    if work:
        return "1 agent is working" if k == 1 else "%d agents are working" % k
    return "Nothing needs you"


def subtitle(sessions):
    done = sum(1 for v in sessions if v.get("status") == "done")
    calls = sum(sum((v.get("activity") or [])[-6:]) for v in sessions)
    return "%d finished today \u00b7 %s in the last hour" % (done, _n(calls, "tool call", "tool calls"))


def doing_now(v):
    """(plain line, monospace line) for the 'Doing now' column."""
    st, now = v.get("status"), v.get("now")
    mono = ""
    if now and now.get("summary"):
        tool, _, arg = now["summary"].partition(": ")
        mono = "%s \u00b7 %s" % (tool, arg) if arg else tool
    if st == "waiting":
        return ("Waiting for your approval", mono)
    n = v.get("subagents") or 0
    if st == "working":
        if n and not mono:  # the main turn is over; background agents are still working
            return ("%d background agent%s running" % (n, "" if n == 1 else "s"), "")
        return ("", mono or "Thinking")
    text = (v.get("text") or "").strip().split("\n")[0]
    return (text[:110] if text else "No activity yet", "")


def last_move(v):
    return "working" if v.get("status") == "working" else age_text(v.get("age")) + " ago"


def _dur(sec):
    sec = int(sec)
    return "%dh %02dm" % (sec // 3600, sec % 3600 // 60) if sec >= 3600 else "%dm" % max(sec // 60, 0)


def usage_text(u, with_account=False):
    """(text, level) for the header chip; level is ok|warn|crit. Empty text when the tap has no data."""
    if not u or not u.get("known"):
        return ("", "ok")
    pct = u.get("five_hour_pct", 0)
    txt = ("%s \u00b7 " % u["account"] if with_account and u.get("account") else "") + "5h limit %d%%" % round(pct)
    if u.get("five_hour_resets_in"):
        txt += " \u00b7 resets in %s" % _dur(u["five_hour_resets_in"])
    eta = u.get("eta_seconds", -1)
    if eta and eta > 0 and pct < 100 and u.get("rate_per_hour", 0) > 0:
        txt += " \u00b7 full in ~%s" % _dur(eta)
    if u.get("seven_day_pct"):
        txt += " \u00b7 7-day %d%%" % round(u["seven_day_pct"])
    level = "crit" if pct >= 90 else "warn" if pct >= 80 else "ok"
    return (txt, level)
