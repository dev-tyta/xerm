"""Conversation screen decisions without GTK (unit-tested)."""
import time


def clock(ts, now=None):
    now = now or time.time()
    t = time.localtime(ts)
    if now - ts < 86400:
        return time.strftime("%H:%M", t)
    return time.strftime("%b %d", t)


def list_items(sessions):
    """Most recently worked on first; the title falls back to the first prompt."""
    rows = []
    for v in sorted(sessions, key=lambda v: int(v.get("age") or 0)):
        title = (v.get("title") or v.get("prompt") or "Untitled").strip().split("\n")[0]
        rows.append({"sid": v["sid"], "title": title[:90], "project": v.get("project", ""), "status": v.get("status", ""),
                     "account": v.get("account", ""), "age": int(v.get("age") or 0)})
    return rows


def turn_header(turn, now=None):
    who = "You" if turn.get("role") == "user" else "Claude"
    return "%s  ·  %s" % (who, clock(turn.get("ts", 0), now))


def tool_chips(turn):
    return [g.get("label") or g.get("kind", "") for g in turn.get("tools") or []]


def summary_lines(s):
    """[(kind, text)] for the 'What it did' panel."""
    out = []
    files = s.get("files") or []
    for f in files[:15]:
        out.append(("file", "%s  +%d −%d" % (f["path"].rsplit("/", 1)[-1], f.get("added", 0), f.get("removed", 0))))
    if len(files) > 15:
        out.append(("meta", "and %d more files" % (len(files) - 15)))
    if not files:
        out.append(("meta", "No files changed"))
    method = []
    if s.get("tool_calls"):
        method.append("%d tool calls" % s["tool_calls"])
    if s.get("sub_agents"):
        method.append("%d sub-agent%s" % (s["sub_agents"], "" if s["sub_agents"] == 1 else "s"))
    for k, n in sorted((s.get("skills") or {}).items()):
        method.append("skill %s ×%d" % (k, n))
    for k, n in sorted((s.get("mcp") or {}).items()):
        method.append("MCP %s ×%d" % (k, n))
    out += [("method", m) for m in method]
    for q in s.get("open_questions") or []:
        out.append(("question", q))
    return out


def hit_items(hits):
    return [{"sid": h["sid"], "title": h.get("project", ""), "snippet": h.get("snippet", ""),
             "when": clock(h.get("ts", 0)), "role": "You" if h.get("role") == "user" else "Claude"} for h in hits or []]
