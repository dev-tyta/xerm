"""Headless GTK check (needs WebKit and a Mermaid build, given in $MERMAID_JS): Markdown shows a table and a
rendered Mermaid diagram, and an HTML page's script runs only when Scripts is switched on."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import app as xapp, vendor

mj = os.environ.get("MERMAID_JS")
if not mj or not os.path.isfile(mj):
    print("web ok=skip no mermaid build")
    sys.exit(0)
vendor.have_mermaid = lambda sha=None: mj  # use the local build instead of the pinned download

root = tempfile.mkdtemp()
open(os.path.join(root, "doc.md"), "w").write("# Doc\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```mermaid\ngraph TD; A-->B;\n```\n")
open(os.path.join(root, "page.html"), "w").write("<html><head><title>off</title></head><body><script>document.title='ran'</script></body></html>")
r = {}


class A(xapp.App):
    def do_activate(self):
        super().do_activate()
        self.w = self.win
        self.w.buttons["agent"].set_active(True)
        self.w.agent._open_file(os.path.join(root, "doc.md"))
        GLib.timeout_add(5000, self.check_md)

    def check_md(self):
        web = self.w.agent.preview._web
        r["md_web"] = web is not None
        web.run_javascript("[document.querySelectorAll('table').length, document.querySelectorAll('.mermaid svg').length].join(',')", None, self.md_done, None)
        return False

    def md_done(self, web, res, _d):
        try:
            v = web.run_javascript_finish(res).get_js_value().to_string()
        except Exception as e:
            v = "err %s" % e
        r["md"] = v
        self.w.agent._open_file(os.path.join(root, "page.html"))
        GLib.timeout_add(2500, self.check_off)

    def check_off(self):
        r["off"] = self.w.agent.preview._web.get_title()
        self.w.agent.preview.js.set_active(True)
        GLib.timeout_add(2500, self.check_on)
        return False

    def check_on(self):
        r["on"] = self.w.agent.preview._web.get_title()
        ok = r.get("md_web") and r.get("md") == "1,1" and r.get("off") == "off" and r.get("on") == "ran"
        print("web ok=%s %r" % (bool(ok), r))
        self.w.agent._close_preview()
        r["closed"] = self.w.agent.preview._web is None
        self.quit()
        return False


a = A(os.path.join(tempfile.mkdtemp(), "none.sock"))
a.run(["xerm-ui"])
sys.exit(0 if r.get("on") == "ran" and r.get("closed") else 1)
