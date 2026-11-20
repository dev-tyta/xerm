"""Headless check: an agent can read a page, type into a field, click a button and see the result, scroll, run a
script and take a screenshot, through the same bridge the daemon feeds. No network needed (a local page)."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
os.environ["XERM_DATA"] = tempfile.mkdtemp()
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import browser as br
from xerm_ui.browser_agent import AgentBridge

PAGE = """<html><head><title>Login test</title></head><body>
<h1>Welcome</h1>
<form onsubmit="event.preventDefault(); document.getElementById('out').textContent = 'hello ' + document.getElementById('u').value;">
<input id="u" placeholder="Your name"><input id="pw" type="password" placeholder="Password">
<button id="go" type="submit">Sign in</button></form>
<a href="#more">More</a><p id="out">nothing yet</p><div style="height:3000px">tall</div></body></html>"""
r = {}


class Probe:
    def __init__(self):
        self.win = Gtk.Window()
        self.win.set_default_size(900, 600)
        self.view = br.BrowserView()
        stack = Gtk.Stack()  # the browser page is NOT the visible one: agents must work in the background
        stack.add_named(Gtk.Label(label="board"), "board")
        stack.add_named(self.view, "browser")
        stack.set_visible_child_name("board")
        self.win.add(stack)
        self.win.show_all()
        self.bridge = AgentBridge(lambda: self.view, None)
        self.bridge.allowed["probe"] = True
        self.tab = self.view.new_tab("about:blank")
        self.web = self.view._make_web(self.tab)
        self.view.stack.set_visible_child(self.web)
        self.web.load_html(PAGE, "https://local.test/")
        self.steps = [("snapshot", {}), ("type", None), ("click", None), ("snapshot2", {}), ("scroll", {"dy": 900}), ("eval", {"script": "document.getElementById('out').textContent"}),
                      ("screenshot", {}), ("tabs", {})]
        GLib.timeout_add(2500, self.step)

    def step(self):
        if not self.steps:
            ok = ("hello Ada" in r.get("eval", "")) and r.get("shot", 0) > 1000 and '"Your name"' in r.get("snap", "") and "unchecked" not in r.get("snap", "") and "Sign in" in r.get("snap", "") and r.get("scrolled", 0) > 0 and r.get("tabs") == 1
            print("agent ok=%s %s" % (bool(ok), {k: (v if not isinstance(v, str) else v[:60]) for k, v in r.items()}), flush=True)
            Gtk.main_quit()
            return False
        name, args = self.steps.pop(0)
        if name == "type":
            ref = self.ref("Your name")
            args = {"ref": ref, "text": "Ada"}
        if name == "click":
            args = {"ref": self.ref("Sign in")}
        action = name.rstrip("2")
        self.bridge.run(action, args, lambda res=None, err="": self.got(name, res, err))
        return False

    def ref(self, name):
        for line in r.get("snap", "").splitlines():
            if name in line:
                return int(line.split("]")[0].strip("["))
        raise SystemExit("no control named " + name)

    def got(self, name, res, err):
        if err:
            r["error_" + name] = err
        if name == "snapshot":
            r["snap"] = res
        elif name == "snapshot2":
            r["snap2"] = res
        elif name == "scroll":
            r["scrolled"] = res.get("scrollY", 0)
        elif name == "eval":
            r["eval"] = res or ""
        elif name == "screenshot":
            r["shot"] = len(res.get("png", "")) if res else 0
            r["shot_size"] = "%sx%s" % (res.get("width"), res.get("height")) if res else ""
        elif name == "tabs":
            r["tabs"] = len(res)
        GLib.timeout_add(500, self.step)


Probe()
GLib.timeout_add(60000, Gtk.main_quit)
Gtk.main()
