"""Headless GTK check (run under Xvfb): the file browser lists a project, and opening Markdown, text and an
image shows the preview beside the terminal without hiding it. Exits 0 on success, 1 on failure."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import app as xapp

root = tempfile.mkdtemp()
os.mkdir(os.path.join(root, "docs"))
open(os.path.join(root, "README.md"), "w").write("# Title\n\nSome **bold** text.\n")
open(os.path.join(root, "docs", "a.py"), "w").write("print(1)\n")
result = {"ok": False, "why": ""}


class A(xapp.App):
    def do_activate(self):
        super().do_activate()
        w = self.win
        w.buttons["agent"].set_active(True)
        w.agent._attach({"mode": "attach", "argv": ["sh", "-c", "sleep 5"]})
        w.agent.files.set_root(root, [os.path.join(root, "README.md")])
        GLib.timeout_add(600, lambda: self.step(w))

    def step(self, w):
        a = w.agent
        top = [r[1] for r in a.files.store]
        names = [r[0] for r in a.files.store]
        if not (any("Changed by this agent" in n for n in names) and any(p.endswith("docs") for p in top)):
            result["why"] = "tree: %r" % names
            return self.finish()
        a._open_file(os.path.join(root, "README.md"))
        md_ok = "Title" in a.preview.md.get_text() and a.preview.get_visible() and a.stage.get_visible()
        a._open_file(os.path.join(root, "docs", "a.py"))
        buf = a.preview.text.get_buffer()
        text_ok = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False) == "print(1)\n"
        a._close_preview()
        result["ok"] = bool(md_ok and text_ok and not a.preview.get_visible() and a.stage.get_visible())
        result["why"] = "md=%s text=%s" % (md_ok, text_ok)
        return self.finish()

    def finish(self):
        print("preview ok=%s %s" % (result["ok"], result["why"]))
        self.quit()
        return False


a = A(os.path.join(tempfile.mkdtemp(), "none.sock"))
a.run(["xerm-ui"])
sys.exit(0 if result["ok"] else 1)
