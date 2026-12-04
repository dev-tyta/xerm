"""Task view decisions without GTK (unit-tested)."""
ORDER = ["running", "queued", "draft", "done", "cancelled"]


def actions(task):
    """Buttons offered for a task: (label, op). Starting always needs an explicit Approve."""
    if task.get("schedule"):
        return [("Cancel", "task.cancel")]  # a recurring template is never started itself
    return {
        "draft": [("Queue", "task.queue"), ("Cancel", "task.cancel")],
        "queued": [("Approve & start", "task.approve"), ("Cancel", "task.cancel")],
        "running": [("Cancel", "task.cancel")],
    }.get(task.get("state"), [])


def sort_tasks(tasks):
    return sorted(tasks, key=lambda t: (ORDER.index(t["state"]) if t.get("state") in ORDER else 9, -(t.get("created_at") or 0)))


def capacity_line(n):
    return "Room for %d more agent%s at current free memory" % (n, "" if n == 1 else "s") if n > 0 else "No room for another agent right now"


TITLES = {"running": "Running", "queued": "Queued", "draft": "Drafts", "done": "Finished", "cancelled": "Cancelled"}


def headline(tasks):
    n = {s: sum(1 for t in tasks if t.get("state") == s) for s in ORDER}
    if not tasks:
        return "No tasks yet"
    bits = []
    if n["running"]:
        bits.append("%d running" % n["running"])
    if n["queued"]:
        bits.append("%d waiting for your approval" % n["queued"])
    if n["draft"]:
        bits.append("%d draft%s" % (n["draft"], "" if n["draft"] == 1 else "s"))
    return ", ".join(bits) if bits else "Nothing is waiting"


def is_recurring(t):
    return bool(t.get("schedule"))


def groups(tasks):
    """[(title, [tasks])] in display order, empty groups omitted."""
    out = []
    rec = [t for t in sort_tasks(tasks) if is_recurring(t) and t.get("state") != "cancelled"]
    if rec:
        out.append(("Recurring", rec))
    tasks = [t for t in tasks if not is_recurring(t)]
    for s in ORDER:
        rows = [t for t in sort_tasks(tasks) if t.get("state") == s]
        if rows:
            out.append((TITLES[s], rows))
    return out


def action_label(label):
    return "Discard" if label == "Cancel" else label


def detail_text(t):
    """Second line of a task row: the agent's latest progress note, a recurrence, or the project."""
    if t.get("state") == "running" and t.get("progress"):
        return t["progress"]
    return next_run_text(t) or t.get("project", "")


def next_run_text(t, now=None):
    import time
    if not t.get("next_run"):
        return ""
    return "%s \u00b7 next run %s" % (t.get("schedule", ""), time.strftime("%a %H:%M", time.localtime(t["next_run"])))


NOTE_KINDS = (("fact", "Note"), ("decision", "Decision"), ("todo", "To-do"), ("warning", "Warning"))


def note_args(text, kind, project):
    """The memory.add arguments for a note you wrote, or None when there is nothing to save. The note is shared with agents,
    so every agent working in that project (or everywhere, with no folder) can read it."""
    text = (text or "").strip()
    if not text:
        return None
    return {"agent": "you", "kind": kind if kind in dict(NOTE_KINDS) else "fact", "project": project or "", "text": text}


# Repeat choices in the New Task sheet: (label, schedule text the daemon understands). "" is a one-off task.
REPEATS = (("Once", ""), ("Every hour", "every 1h"), ("Every day at 02:00", "every 1d at 02:00"), ("Every day at 09:00", "every 1d at 09:00"),
           ("Every week at 09:00", "every 1w at 09:00"), ("Custom\u2026", None))
STATE_WORD = {"draft": "Draft", "queued": "Needs approval", "running": "Running", "done": "Finished", "cancelled": "Discarded"}


def primary_action(task):
    """(label, op) of the one button a row shows; the rest go in its menu. None when there is nothing to do."""
    acts = actions(task)
    return acts[0] if acts else None


def duplicate_args(task):
    """What task.add needs to make a copy of a task (a recurring template is copied as a template)."""
    return {"title": (task.get("title") or "") + " (copy)", "prompt": task.get("prompt") or "", "project": task.get("project") or "", "schedule": task.get("schedule") or ""}


def valid_new(title, prompt, schedule_choice, custom):
    """(ok, message) for the New Task sheet's Add button: say what is missing instead of failing later."""
    if not (title or "").strip():
        return False, "Give the task a short title."
    if not (prompt or "").strip():
        return False, "Say what the agent should do."
    if schedule_choice is None and not (custom or "").strip():
        return False, "Write the repeat, for example: every 1d at 02:00"
    return True, ""
