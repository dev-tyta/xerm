"""Toolbox display decisions without GTK (unit-tested)."""


def seconds(ms):
    ms = int(ms or 0)
    return "%d ms" % ms if ms < 1000 else "%.1f s" % (ms / 1000)


def hook_line(h):
    """'12 runs · 38.0 s total · slowest 6.1 s' plus failures when there are any."""
    runs = h.get("runs", 0)
    out = "%d run%s · %s total · slowest %s" % (runs, "" if runs == 1 else "s", seconds(h.get("total_ms")), seconds(h.get("max_ms")))
    if h.get("failed"):
        out += " · %d failed" % h["failed"]
    if h.get("timeouts"):
        out += " · %d timed out" % h["timeouts"]
    return out


def mcp_line(m):
    kind = {"stdio": "local process", "http": "remote", "sse": "remote"}.get(m.get("kind"), m.get("kind") or "")
    if m.get("kind") != "stdio":
        return "%s · %s" % (kind, m.get("source", ""))
    if m.get("running"):
        return "%s · %s · running, %d MB" % (kind, m.get("source", ""), m.get("rss_mb", 0))
    return "%s · %s · not running (starts when a session needs it)" % (kind, m.get("source", ""))


def mcp_level(m):
    return "warn" if m.get("rss_mb", 0) >= 150 else ("ok" if m.get("running") else "faint")


def total_mcp_mb(servers):
    return sum(m.get("rss_mb", 0) for m in servers or [])


def plugin_line(p):
    """'default · 286 skills · 68 agents · 94 commands · hooks · MCP'."""
    bits = [p.get("account", "")]
    for key, word in (("skills", "skill"), ("agents", "agent"), ("commands", "command")):
        n = p.get(key) or 0
        if n:
            bits.append("%d %s%s" % (n, word, "" if n == 1 else "s"))
    if p.get("hooks"):
        bits.append("hooks")
    if p.get("mcp"):
        bits.append("MCP")
    return " \u00b7 ".join(b for b in bits if b)


def plugin_level(p):
    return "dim" if p.get("enabled") else "faint"  # enabled is the normal state: plain text, not a wall of green


def plugin_name(p):
    return p.get("name", "") + ("" if p.get("enabled") else "  (installed, switched off)")


def hook_name(h):
    where = h.get("source")
    return h.get("name", "") + ("  \u00b7  " + where if where else "") + ("  \u00b7  " + h["flag"] if h.get("flag") else "")


def hook_detail(h):
    return hook_line(h) if h.get("runs") else "no runs in the recent sessions"


def ago(ts, now=None):
    import time
    sec = max(0, int((now or time.time()) - ts))
    for size, unit in ((86400, "d"), (3600, "h"), (60, "m")):
        if sec >= size:
            return "%d%s ago" % (sec // size, unit)
    return "just now"


def skill_detail(s, now=None):
    n = s.get("uses") or 0
    if n:
        out = "%d use%s" % (n, "" if n == 1 else "s")
        return out + (" \u00b7 last " + ago(s["last_used"], now) if s.get("last_used") else "")
    return "installed, never used" if s.get("installed") else "no longer installed"


def summary(reply):
    """One headline line for the top of the page."""
    reply = reply or {}
    hooks = reply.get("hooks") or []
    flagged = sum(1 for h in hooks if h.get("flag"))
    mb = total_mcp_mb(reply.get("mcp"))
    plugins = [p for p in reply.get("plugins") or [] if p.get("enabled")]
    parts = ["%d plugin%s on" % (len(plugins), "" if len(plugins) == 1 else "s"),
             "%d skills (%d never used)" % (reply.get("skills_total", 0), reply.get("skills_unused", 0)),
             "%d MB held by running MCP servers" % mb,
             "%d hook%s flagged" % (flagged, "" if flagged == 1 else "s") if flagged else "no slow or failing hooks"]
    return " \u00b7 ".join(parts)
