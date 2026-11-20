"""Headless GTK check: the Terminal opens in the agent's folder with its virtual environment switched on, and
typed commands run there."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
os.environ["XDG_RUNTIME_DIR"] = os.environ.get("XDG_RUNTIME_DIR") or tempfile.mkdtemp()
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import app as xapp

proj = tempfile.mkdtemp()
os.makedirs(os.path.join(proj, ".venv", "bin"))
open(os.path.join(proj, ".venv", "bin", "activate"), "w").write('export VIRTUAL_ENV="%s/.venv"\n' % proj)
out = os.path.join(tempfile.mkdtemp(), "out")
r = {}


class A(xapp.App):
    def do_activate(self):
        super().do_activate()
        w = self.win
        w.buttons["agent"].set_active(True)
        w.agent.view = {"cwd": proj}
        w.agent.term_btn.set_active(True)
        GLib.timeout_add(1500, self.type)

    def type(self):
        term = self.win.agent.dock._terms.get(proj)
        r["started"] = term is not None
        if term is not None:
            term.feed_child(('echo "$PWD|$VIRTUAL_ENV" > %s\n' % out).encode())
        GLib.timeout_add(1500, self.done)
        return False

    def done(self):
        got = open(out).read().strip() if os.path.exists(out) else None
        ok = got == "%s|%s/.venv" % (proj, proj)
        print("shell ok=%s %r" % (ok, got))
        r["ok"] = ok
        self.quit()
        return False


a = A(os.path.join(tempfile.mkdtemp(), "none.sock"))
a.run(["xerm-ui"])
sys.exit(0 if r.get("ok") else 1)
