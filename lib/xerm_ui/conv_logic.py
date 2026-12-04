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


import re as _re

_SYSTEM = _re.compile(r"^\s*(<task-notification|<system-reminder|<command-(name|message|args)|<local-command|<user-prompt-submit-hook|\[Request interrupted)", _re.I)


def is_system(turn):
    """A 'message from you' that is really the program talking: a background-task notice, a hook, an interruption marker."""
    return turn.get("role") == "user" and bool(_SYSTEM.match(turn.get("text") or ""))


def system_label(text):
    """A short human name for such a message."""
    t = text or ""
    if "[Request interrupted" in t:
        return "you interrupted the agent"
    m = _re.search(r"<summary>(.*?)</summary>", t, _re.S)
    if m:
        return " ".join(m.group(1).split())[:90]
    if "<command-name>" in t:
        return "command " + (_re.search(r"<command-name>(.*?)</command-name>", t, _re.S).group(1).strip())
    return "automatic message"


def markdown(turns, title=""):
    """The conversation as Markdown, for a note, a bug report or a hand-over. Automatic messages (hooks, notices) are left out."""
    out = ["# %s" % (title or "Conversation"), ""]
    for t in turns or []:
        if is_system(t) or not (t.get("text") or "").strip():
            continue
        who = "You" if t.get("role") == "user" else "Agent"
        out += ["**%s**" % who, "", (t.get("text") or "").strip(), ""]
    return "\n".join(out).rstrip() + "\n"
