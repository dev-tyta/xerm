"""Headless check: the Board lists local dev servers with their agent, open tab and console errors, and opening one works."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
from xerm_ui.board import Board

opened = []
b = Board(lambda sid: None)
win = Gtk.Window(); win.add(b); win.show_all()
devs = [{"port": 5173, "proc": "node", "pid": 1, "cwd": "/home/u/app/web", "project": "web"}, {"port": 8000, "proc": "python3", "pid": 2, "cwd": "/home/u/api", "project": "api"}]
sessions = [{"sid": "c", "agent": "claude", "cwd": "/home/u/app/web", "status": "working"}]
b.set_dev(devs, sessions, {5173: {"title": "Vite App", "errors": 2}}, opened.append)


def walk(w, texts, btns):
    if isinstance(w, Gtk.Label):
        texts.append(w.get_text())
    if isinstance(w, Gtk.Button):
        btns.append(w)
    if isinstance(w, Gtk.Container):
        for c in w.get_children():
            walk(c, texts, btns)


texts, btns = [], []
walk(b.dev, texts, btns)
joined = " | ".join(texts)
ok = all(s in joined for s in (":5173", ":8000", "web", "api", "claude · working here", "open: Vite App", "2 console errors", "Dev servers"))
labels = [x.get_label() for x in btns]
ok = ok and labels == ["Show tab", "Open in xerm"]
btns[1].clicked()
ok = ok and opened == ["http://localhost:8000/"]
b.set_dev([], [], {}, opened.append)
ok = ok and not b.dev.get_children()
print("dev ok=%s" % ok, flush=True)
