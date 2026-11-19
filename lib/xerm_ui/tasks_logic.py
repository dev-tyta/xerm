"""Task view decisions without GTK (unit-tested)."""
ORDER = ["running", "queued", "draft", "done", "cancelled"]


def actions(task):
    """Buttons offered for a task: (label, op). Starting always needs an explicit Approve."""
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


def groups(tasks):
    """[(title, [tasks])] in display order, empty groups omitted."""
    out = []
    for s in ORDER:
        rows = [t for t in sort_tasks(tasks) if t.get("state") == s]
        if rows:
            out.append((TITLES[s], rows))
    return out


def action_label(label):
    return "Discard" if label == "Cancel" else label
