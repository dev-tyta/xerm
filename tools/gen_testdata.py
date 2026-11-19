#!/usr/bin/env python3
"""Generate synthetic transcript fixtures plus golden outputs from the Python reference tracker.

The Go port (internal/store) must reproduce these goldens exactly. Re-run only when the
reference behaviour is deliberately changed:  python3 tools/gen_testdata.py
Reference: ~/.config/sublime-text/tools/claude_tracker.py. Clock is fixed so output is deterministic.
"""
import calendar
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.expanduser("~/.config/sublime-text/tools"))
import claude_tracker as ct  # noqa: E402

NOW = calendar.timegm((2026, 11, 19, 10, 10, 0))  # fixed "now" shared with the Go tests
PROJ = os.path.join(ROOT, "testdata", "transcripts")
GOLD = os.path.join(ROOT, "testdata", "golden")


def ts(hh, mm, ss=0):
    return "2026-11-19T%02d:%02d:%02d.000Z" % (hh, mm, ss)


def user(t, text, cwd, branch="main", **kw):
    d = {"type": "user", "timestamp": t, "cwd": cwd, "gitBranch": branch, "isSidechain": False,
         "message": {"role": "user", "content": text}}
    d.update(kw)
    return d


def tool(t, tid, name, inp, stop="tool_use"):
    return {"type": "assistant", "timestamp": t, "isSidechain": False,
            "message": {"stop_reason": stop, "content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]}}


def result(t, tid):
    return {"type": "user", "timestamp": t, "isSidechain": False,
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": "ok"}]}}


def end(t, text):
    return {"type": "assistant", "timestamp": t, "isSidechain": False,
            "message": {"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}}


def say(t, text):
    return {"type": "assistant", "timestamp": t, "isSidechain": False,
            "message": {"content": [{"type": "text", "text": text}]}}


SESSIONS = {
    "work": ("/home/u/work", "11111111-aaaa-4aaa-8aaa-000000000001", [
        {"type": "ai-title", "aiTitle": "Fix the upload timeout"},
        user(ts(10, 0), "fix the upload timeout", "/home/u/work", "feat/upload"),
        tool(ts(10, 1), "t0", "TaskCreate", {"subject": "Reproduce the bug"}),
        tool(ts(10, 1, 5), "t0b", "TaskCreate", {"subject": "Write the fix"}),
        result(ts(10, 1, 6), "t0b"),
        tool(ts(10, 2), "t0c", "TaskUpdate", {"taskId": "1", "status": "completed"}),
        result(ts(10, 2, 1), "t0c"),
        tool(ts(10, 3), "t1", "Read", {"file_path": "/home/u/work/app.py"}),
        result(ts(10, 3, 1), "t1"),
        {"type": "user", "isSidechain": True, "timestamp": ts(10, 4), "message": {"content": "sub-agent chatter"}},
        "this line is not json",
        {"type": "api-request", "blob": "x" * 50},
        tool(ts(10, 9, 55), "t2", "Bash", {"command": "pytest -q\n  --maxfail=1"}),
    ]),
    "wait": ("/home/u/wait", "22222222-bbbb-4bbb-8bbb-000000000002", [
        user(ts(10, 0), "refactor config loading", "/home/u/wait"),
        tool(ts(10, 5), "w1", "Edit", {"file_path": "/home/u/wait/config.py"}),
    ]),
    "done": ("/home/u/done", "33333333-cccc-4ccc-8ccc-000000000003", [
        user(ts(9, 0), "write the report", "/home/u/done", "HEAD"),
        tool(ts(9, 5), "d1", "TodoWrite", {"todos": [{"content": "draft", "status": "completed"}, {"content": "review", "status": "pending"}]}),
        result(ts(9, 5, 1), "d1"),
        tool(ts(9, 10), "d2", "mcp__figma__get_design_context", {"fileKey": "x"}),
        result(ts(9, 10, 1), "d2"),
        tool(ts(9, 15), "d3", "Grep", {"pattern": "TODO"}),
        result(ts(9, 15, 1), "d3"),
        end(ts(9, 30), "Report written."),
    ]),
    "silent": ("/home/u/silent", "44444444-dddd-4ddd-8ddd-000000000004", [
        user(ts(10, 0), "think about it", "/home/u/silent"),
        say(ts(10, 1), "Let me think."),
    ]),
    "nocwd": ("", "66666666-ffff-4fff-8fff-000000000006", [
        {"type": "user", "timestamp": ts(10, 0), "isSidechain": False, "message": {"role": "user", "content": "prompt but no cwd"}},
    ]),
    "cwdonly": ("/home/u/cwdonly", "77777777-9999-4999-8999-000000000007", [
        {"type": "assistant", "timestamp": ts(10, 0), "cwd": "/home/u/cwdonly", "isSidechain": False,
         "message": {"content": [{"type": "text", "text": "cwd but no prompt"}]}},
    ]),
    "noprompt": ("/home/u/noprompt", "55555555-eeee-4eee-8eee-000000000005", [
        say(ts(10, 0), "orphan assistant text"),
    ]),
}


def write_fixtures():
    shutil.rmtree(PROJ, ignore_errors=True)
    for name, (cwd, sid, records) in SESSIONS.items():
        d = os.path.join(PROJ, "-home-u-" + name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, sid + ".jsonl"), "w") as f:
            for r in records:
                f.write((r if isinstance(r, str) else json.dumps(r)) + "\n")


def write_goldens():
    shutil.rmtree(GOLD, ignore_errors=True)
    os.makedirs(GOLD)
    ct.ROOT = PROJ
    ct.DROP_DIR = tempfile.mkdtemp()
    ct.time.time = lambda: NOW
    ct._cache.clear()
    keep = ("sid", "agent", "project", "cwd", "branch", "title", "status", "tool_calls", "tasks",
            "now", "activity", "first_ts", "last_ts", "age")
    for s in ct.public(ct.scan(12)):
        with open(os.path.join(GOLD, s["sid"] + ".json"), "w") as f:
            json.dump({k: s[k] for k in keep}, f, indent=1, sort_keys=True)
    print("fixtures:", len(SESSIONS), "goldens:", len(os.listdir(GOLD)))


if __name__ == "__main__":
    write_fixtures()
    write_goldens()
