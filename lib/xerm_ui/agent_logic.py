"""Decisions behind the Agent view, kept free of GTK so they can be tested."""


def tmux_prepare_cmds(argv):
    """tmux settings applied to a session before xerm attaches: no tmux status bar (xerm shows its own live
    strip) and the window follows the client in use, so Sublime and xerm do not shrink each other."""
    if argv and argv[:2] == ["tmux", "attach-session"] and "-t" in argv:
        t = argv[argv.index("-t") + 1]
        return [["tmux", "set-option", "-t", t, "status", "off"], ["tmux", "set-option", "-t", t, "window-size", "latest"]] + tmux_clipboard_cmds()
    return []


def tmux_clipboard_cmds(env=None):
    """tmux settings that make what you copy in a pane land on the system clipboard (and back): the server learns the
    display, mouse selection and `y`/Enter/Ctrl+C in copy mode copy with xclip, and the wheel scrolls the history."""
    import os
    env = os.environ if env is None else env
    cmds = []
    for k in ("DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY"):
        if env.get(k):
            cmds.append(["tmux", "set-environment", "-g", k, env[k]])
    pipe = "xclip -selection clipboard -in"
    cmds.append(["tmux", "set-option", "-g", "mouse", "on"])
    cmds.append(["tmux", "set-option", "-g", "set-clipboard", "on"])
    cmds.append(["tmux", "set-option", "-s", "copy-command", pipe])
    for table in ("copy-mode", "copy-mode-vi"):
        for key in ("MouseDragEnd1Pane", "C-c", "y", "Enter"):
            cmds.append(["tmux", "bind-key", "-T", table, key, "send-keys", "-X", "copy-pipe-and-cancel", pipe])
    return cmds


def live_strip(v, usage=None):
    """[(kind, text)] for the live strip above the terminal: status, what it is doing now, context, cost, limit."""
    if not v:
        return []
    from . import model
    out = [("status", model.glyph(v.get("status", "idle")) + " " + model.WORD.get(v.get("status", "idle"), "Idle"))]
    plain, mono = model.doing_now(v)
    doing = mono or plain
    if doing:
        out.append(("now", doing))
    if v.get("context_pct"):
        out.append(("ctx", "context %d%%" % round(v["context_pct"])))
    elif (v.get("method") or {}).get("context_tokens"):
        out.append(("ctx", "context %dk tokens" % (v["method"]["context_tokens"] // 1000)))
    if v.get("cost_usd"):
        out.append(("cost", "$%.2f" % v["cost_usd"]))
    if usage and usage.get("known"):
        out.append(("usage", "5h %d%%" % round(usage.get("five_hour_pct", 0))))
    out.append(("age", model.last_move(v)))
    return out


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


TYPING_WIDGETS = {"WebView", "Entry", "SearchEntry", "TextView", "Terminal", "Editable", "SpinButton"}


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


_UUID = __import__("re").compile(r"^[0-9a-fA-F-]{8,64}$")


def is_empty_session(v):
    """A running terminal that has had no conversation yet: a fresh agent waiting at its first screen."""
    sid, title = v.get("sid") or "", v.get("title") or ""
    return bool(v.get("live")) and (sid.startswith("pane:") or title.startswith(("No transcript yet", "Not started")))


def other_agents(v):
    """[(agent id, button text)] the user can switch an empty session to (never the one already running)."""
    cur = v.get("agent") or "claude"
    return [(a, t) for a, t in (("claude", "Claude Code"), ("opencode", "OpenCode (free)")) if a != cur]


def can_hand_over(v):
    """The 'Continue free' button only makes sense for a real, finished Claude conversation (not a bare terminal
    or a session xerm only watches), because that is what has something to hand over."""
    return can_resume(v) and bool(_UUID.match(v.get("sid") or ""))


def can_resume(v):
    """Only a finished session can be resumed: resuming a running one would fork it."""
    return v.get("agent", "claude") == "claude" and v.get("status") in ("done", "idle") and bool(v.get("cwd")) and bool(v.get("sid"))


def can_move_in(v):
    """A Claude session that is running outside xerm (so xerm cannot type into it): it can be moved into a xerm terminal, which
    ends the outside process and resumes the same conversation here."""
    return (v.get("agent", "claude") == "claude" and bool(v.get("live")) and v.get("status") in ("working", "waiting", "idle", "done")
            and bool(v.get("cwd")) and bool(v.get("sid")) and not str(v.get("sid")).startswith("pane:"))


def bulk_split(items):
    """(approvable, needs_individual): destructive or unrecognised prompts never join 'approve all'."""
    ok = [i for i in items or [] if i.get("class") == "normal"]
    blocked = [i for i in items or [] if i.get("class") != "normal"]
    return ok, blocked


def bulk_button_text(items):
    n = len(items or [])
    return "Approve all (%d)" % n if n else ""


def bulk_summary(results):
    """results: [(project, ok, message)] -> one line for the status text."""
    sent = sum(1 for _p, ok, _m in results if ok)
    fails = [("%s: %s" % (p, m)) for p, ok, m in results if not ok]
    out = "Approved %d" % sent
    return out + (". Not sent: " + "; ".join(fails) if fails else ".")


def _ranked(counts):
    return [("%s \u00d7%d" % (k, n)) for k, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


def details(v):
    """What the Details tab shows: a few facts at a glance, then the lists (skills, MCP, sub-agents, hooks)
    most-used first, each cut to five lines with the rest kept for an expander."""
    m = v.get("method") or {}
    glance = []
    if v.get("context_pct"):
        glance.append(("Context", "%d%%" % round(v["context_pct"])))
    elif m.get("context_tokens"):
        glance.append(("Context", "%dk tokens" % (m["context_tokens"] // 1000)))
    if v.get("cost_usd"):
        glance.append(("Cost", "$%.2f" % v["cost_usd"]))
    if v.get("mem_mb"):
        glance.append(("Memory", "%d MB" % v["mem_mb"]))
    if v.get("tool_calls"):
        glance.append(("Tool calls", str(v["tool_calls"])))
    n = v.get("subagents") or 0
    if n:
        glance.append(("Background agents", "%d running" % n))
    if v.get("account"):
        glance.append(("Account", v["account"]))
    mode = " \u00b7 ".join(x for x in (m.get("mode"), m.get("model")) if x)
    if mode:
        glance.append(("Approach", mode))
    mcp = {s: sum(t.values()) for s, t in (m.get("mcp") or {}).items()}
    sections = []
    for title, counts in (("Skills", m.get("skills") or {}), ("MCP", mcp), ("Sub-agents", m.get("sub_agents") or {}), ("Hooks", m.get("hooks") or {})):
        lines = _ranked(counts)
        sections.append({"title": title, "total": len(lines), "top": lines[:5], "rest": lines[5:]})
    return {"glance": glance, "context_pct": v.get("context_pct") or 0, "sections": sections}


# Prompts people send again and again, one click away in the session's Prompts menu. (label, text sent to the agent)
QUICK_PROMPTS = (
    ("Continue", "Continue."),
    ("Run the Tests", "Run the tests and fix any failures you find."),
    ("Review My Changes", "Review the uncommitted changes and point out bugs, risks and anything missing."),
    ("Commit", "Commit the current changes with a clear message."),
    ("Summarize Progress", "Summarize what you have done so far and what is left."),
    ("Explain Last Step", "Explain what you just did and why."),
    ("Undo Last Change", "Undo your last change and tell me what you reverted."),
)


def agent_choices(reply, current_sid):
    """[(sid, label)] of the other agents you can jump to: needs-you first, then working, then the rest of the live ones."""
    order = {"waiting": 0, "working": 1, "done": 2, "idle": 3}
    rows = [v for v in (reply.get("sessions") or []) if v.get("sid") != current_sid and (v.get("live") or v.get("status") in ("waiting", "working"))]
    rows.sort(key=lambda v: (order.get(v.get("status"), 9), int(v.get("age") or 0)))
    word = {"waiting": "needs you", "working": "working", "done": "finished", "idle": "idle"}
    return [(v["sid"], "%s \u00b7 %s" % (v.get("project") or v["sid"][:8], word.get(v.get("status"), ""))) for v in rows[:12]]


def neighbour(reply, current_sid, step):
    """The sid of the next (step=1) or previous (step=-1) live agent in the board's order, wrapping; None when there is no other."""
    rows = [v["sid"] for v in (reply.get("sessions") or []) if v.get("live") or v.get("status") in ("waiting", "working")]
    if current_sid not in rows or len(rows) < 2:
        return None
    return rows[(rows.index(current_sid) + step) % len(rows)]
