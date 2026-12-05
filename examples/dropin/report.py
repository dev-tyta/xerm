#!/usr/bin/env python3
"""The same thing in Python: import report() from your own agent wrapper."""
import json
import os
import time


def report(id_, cwd, status, now="", title="", agent="agent", tasks=()):
    """status: working | waiting | done | idle. Call it whenever the state changes."""
    dir_ = os.environ.get("XERM_DROPINS", os.path.expanduser("~/.agent-tracker"))
    os.makedirs(dir_, exist_ok=True)
    path = os.path.join(dir_, id_ + ".json")
    doc = {"agent": agent, "id": id_, "cwd": os.path.abspath(cwd), "status": status, "now": now, "title": title,
           "updated": time.time(), "tasks": [{"subject": s, "status": st} for s, st in tasks]}
    json.dump(doc, open(path + ".tmp", "w"))
    os.replace(path + ".tmp", path)


if __name__ == "__main__":
    report("example", ".", "waiting", now="Run the migration?", title="Example agent", agent="my-agent",
           tasks=[("Write the migration", "completed"), ("Run it", "in_progress")])
