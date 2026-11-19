"""Decisions behind the Agent view, kept free of GTK so they can be tested."""


def hide_status_cmd(argv):
    """tmux command that turns off tmux's own status bar for the session being attached, so the embedded
    terminal shows only Claude (the bar costs a row and repeats what the xerm window already shows)."""
    if argv and argv[:2] == ["tmux", "attach-session"] and "-t" in argv:
        return ["tmux", "set-option", "-t", argv[argv.index("-t") + 1], "status", "off"]
    return None


def terminal_plan(panes, sid):
    """How to show an agent's terminal. Agents outside tmux are read-only: we never type into them."""
    p = (panes or {}).get(sid) or {}
    name = p.get("tmux") or p.get("Tmux") or ""
    if not name:
        return {"mode": "readonly", "argv": None}
    return {"mode": "attach", "argv": ["tmux", "attach-session", "-t", "=" + name]}


def show_approve(inspection):
    return bool(inspection) and bool(inspection.get("OK"))


def is_destructive(inspection):
    return show_approve(inspection) and inspection.get("Class") == 1


def approve_label(inspection):
    if not show_approve(inspection):
        return ""
    cmd = (inspection.get("Prompt") or {}).get("Command", "")
    if is_destructive(inspection):
        return "Approve (%s): %s" % (inspection.get("Reason", "destructive"), cmd)
    return "Approve: %s" % cmd


TYPING_WIDGETS = {"Entry", "SearchEntry", "TextView", "Terminal", "Editable", "SpinButton"}


def shortcuts_active(focus):
    """Window shortcuts (1-4, /, Ctrl+K) must never steal keys from anything the user types into."""
    return not any(c.__name__ in TYPING_WIDGETS for c in type(focus).__mro__)


def feed_lines(v):
    """[(kind, text)] shown for agents xerm cannot type into: the latest of everything the transcript knows."""
    out = []
    if v.get("prompt"):
        out.append(("prompt", "› " + v["prompt"].strip()[:400]))
    text = (v.get("text") or "").strip()
    if text:
        out.append(("text", text[:1800]))
    now = v.get("now")
    if now and now.get("summary"):
        secs = v.get("now_secs") or 0
        out.append(("now", "▸ %s%s" % (now["summary"], " (%ds)" % secs if secs else "")))
    mark = {"completed": "[x]", "in_progress": "[~]"}
    for t in (v.get("tasks") or [])[:12]:
        out.append(("task", "%s %s" % (mark.get(t.get("status"), "[ ]"), t.get("subject", ""))))
    for f in (v.get("files") or [])[-8:]:
        out.append(("file", "edited  " + f))
    out.append(("meta", "%d tool calls · last activity %ds ago" % (v.get("tool_calls", 0), v.get("age", 0))))
    return out


def can_resume(v):
    """Only a finished session can be resumed: resuming a running one would fork it."""
    return v.get("status") in ("done", "idle") and bool(v.get("cwd")) and bool(v.get("sid"))
