"""Decisions behind the Agent view, kept free of GTK so they can be tested."""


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


def can_send(text):
    return bool((text or "").strip())
