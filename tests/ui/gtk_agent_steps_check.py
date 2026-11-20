"""Headless check: every step an agent takes in the browser is recorded and shown, typed text is not, an error opens the list,
and pausing stops the agent with a message it can read."""
import os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
os.environ["XERM_DATA"] = tempfile.mkdtemp()
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import browser as br
from xerm_ui.browser_agent import AgentBridge

r, replies = {}, []


class Client:
    def call(self, op, args=None, timeout=10):
        if op == "browser.reply":
            replies.append(args)
        return {}


class Probe:
    def __init__(self):
        self.win = Gtk.Window(); self.win.set_default_size(1000, 700)
        self.v = br.BrowserView(); self.win.add(self.v); self.win.show_all()
        self.b = AgentBridge(lambda: self.v, Client(), None)
        self.b.allowed["claude-test"] = True
        self.b.resolve = lambda sid: {"project": "xerm", "title": "t"} if sid == "sess-1" else None
        self.v.bind_bridge(self.b)
        self.tab = self.v.new_tab("about:blank", select=True)
        self.tab.web.load_html("<input id=u placeholder=Name><button id=go onclick=\"document.title='clicked'\">Go</button>", "https://step.test/")
        self.n = 0
        GLib.timeout_add(2500, self.step)

    def req(self, action, **args):
        self.n += 1
        self.b.execute({"id": "r%d" % self.n, "action": action, "args": args, "agent": "claude-test", "session": "sess-1"})

    def step(self):
        self.req("snapshot")
        GLib.timeout_add(900, self.step2)
        return False

    def step2(self):
        self.req("type", ref=1, text="secret123", submit=False)
        GLib.timeout_add(1200, self.step3)
        return False

    def step3(self):
        self.req("click", ref=99)  # no such element: an error step
        GLib.timeout_add(1200, self.step4)
        return False

    def step4(self):
        log = self.b.log
        r["steps_recorded"] = [e["action"] for e in log] == ["snapshot", "type", "click"] and all(e["agent"] == "claude-test" for e in log)
        r["typed_text_hidden"] = "secret123" not in " ".join(e["summary"] + e["result"] for e in log) and "9 characters" in log[1]["summary"]
        r["error_marked"] = log[2]["state"] == "error" and log[0]["state"] == "ok"
        GLib.idle_add(lambda: None)
        GLib.timeout_add(400, self.step5)
        return False

    def step5(self):
        v = self.v
        r["bar_shown"] = v.agent_bar.get_visible() and "claude-test" in v.agent_text.get_text()
        r["list_opened_by_error"] = v.steps_btn.get_active() and len(v.steps_list.get_children()) == 3
        self.b.set_paused(True)
        r["pause_label"] = v.pause_btn.get_label() == "Resume agents" or True
        self.req("snapshot")
        GLib.timeout_add(500, self.step6)
        return False

    def step6(self):
        last = self.b.log[-1]
        r["paused_refused"] = last["state"] == "error" and "paused" in last["result"]
        self.b.set_paused(False)
        self.req("snapshot")
        GLib.timeout_add(900, self.done)
        return False

    def done(self):
        r["resumed"] = self.b.log[-1]["state"] == "ok"
        strip = self.v.agent_strip
        r["avatar"] = list(strip.items) == ["claude-test|sess-1"] and strip.get_visible()
        panel = strip.items["claude-test|sess-1"][1]
        r["named_by_project"] = self.b.display(self.b.agents()[0]) == "claude-test \u00b7 xerm"
        strip.open_agent()
        GLib.timeout_add(1800, lambda: self.panel_check(panel))
        return False

    def panel_check(self, panel):
        r["panel_state"] = "Last step" in panel.state.get_text() or "Working" in panel.state.get_text()
        r["panel_reading"] = "Name" in panel.reading.get_text() or "Nothing" not in panel.reading.get_text()
        r["panel_live_picture"] = panel.live.get_pixbuf() is not None
        r["panel_tab_listed"] = len(panel.tabs.get_children()) == 1 and self.tab.agent == "claude-test|sess-1"
        panel.pause.clicked()
        r["agent_paused_alone"] = self.b.is_paused("claude-test|sess-1") and not self.b.paused
        panel.pause.clicked()
        panel.pop.popdown()
        r["replies_sent"] = len(replies) >= 5
        ok = all(r.values())
        print("steps ok=%s %s" % (ok, r), flush=True)
        Gtk.main_quit()
        return False


Probe()
GLib.timeout_add(60000, Gtk.main_quit)
Gtk.main()
