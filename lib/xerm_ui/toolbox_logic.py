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


def summary(reply):
    """One headline line for the top of the page."""
    reply = reply or {}
    hooks = reply.get("hooks") or []
    flagged = sum(1 for h in hooks if h.get("flag"))
    mb = total_mcp_mb(reply.get("mcp"))
    parts = ["%d MB held by running MCP servers" % mb]
    parts.append("%d hook%s flagged" % (flagged, "" if flagged == 1 else "s") if flagged else "no slow or failing hooks")
    n = reply.get("sessions_scanned")
    if n is not None:
        parts.append("from the last %d session%s" % (n, "" if n == 1 else "s"))
    return " · ".join(parts)
