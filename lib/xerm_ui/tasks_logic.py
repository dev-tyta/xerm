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
