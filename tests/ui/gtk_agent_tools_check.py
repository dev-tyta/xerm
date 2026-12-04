"""Headless check: the agent sidebar shows what changed (git) and the plan, the terminal can be searched and its text copied."""
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui.agent_view import AgentView


class Stub:
    def call(self, *a, **k): return {}


repo = tempfile.mkdtemp()
subprocess.run(["git", "-C", repo, "init", "-q", "-b", "main"], check=True)
open(os.path.join(repo, "a.txt"), "w").write("one\n")
subprocess.run(["git", "-C", repo, "add", "."], check=True)
subprocess.run(["git", "-C", repo, "-c", "user.email=a@b.c", "-c", "user.name=t", "commit", "-qm", "first"], check=True)
open(os.path.join(repo, "a.txt"), "w").write("two\n")
open(os.path.join(repo, "new.md"), "w").write("x\n")

v = AgentView(Stub())
v.sid = "s1"
v.view = {"sid": "s1", "cwd": repo, "project": "demo", "status": "working", "tasks": [{"subject": "Write tests", "status": "completed"}, {"subject": "Ship", "status": "in_progress"}]}
win = Gtk.Window()
win.set_default_size(900, 600)
win.add(v)
win.show_all()
v._render_plan(v.view)
plan_ok = v.plan_label.get_text() == "Plan  1/2" and len(v.plan_box.get_children()) >= 4
v._refresh_changes()
end = time.time() + 8
while time.time() < end and not v.ch_list.get_children():
    while Gtk.events_pending():
        Gtk.main_iteration()
    time.sleep(0.05)
rows = [(r.path) for r in v.ch_list.get_children()]
changes_ok = sorted(rows) == ["a.txt", "new.md"] and v.changes_label.get_text() == "Changes  2" and "main" in v.ch_branch.get_text()

gi.require_version("Vte", "2.91")
v._attach({"mode": "attach", "argv": ["bash", "-c", "echo hello-find-me; sleep 5"]})
end = time.time() + 4
while time.time() < end:
    while Gtk.events_pending():
        Gtk.main_iteration()
    time.sleep(0.05)
text = v._screen_text(v._term)
v._show_find(True)
find_ok = v.find_bar.get_visible() and "hello-find-me" in text
v._find("find-me", True)
print("agent-tools ok=%s plan=%s changes=%s find=%s" % (plan_ok and changes_ok and find_ok, plan_ok, changes_ok, find_ok))
