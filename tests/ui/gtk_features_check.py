"""Headless check of the everyday browser features: find in page, zoom, downloads list, ad blocking filter, reading view,
saving a login after sign-in, sending a page to an agent as a task, and the memory tooltip."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
os.environ["XERM_DATA"] = tempfile.mkdtemp()
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import browser as br
from xerm_ui import browser_store as bs

ARTICLE = "<title>Raw</title><nav>menu menu</nav><article><h1>A real headline</h1>" + "".join("<p>%s</p>" % ("Paragraph %d of the story. " % i * 12) for i in range(8)) + "</article><footer>footer</footer>"
r, tasks = {}, []


class Client:
    def call(self, op, args=None, timeout=10):
        if op == "task.add":
            tasks.append(args)
        if op == "status":
            return {"sessions": [{"cwd": tempfile.gettempdir()}]}
        return {}


def buttons(w, out):
    if isinstance(w, Gtk.Button) and w.get_label():
        out[w.get_label()] = w
    if isinstance(w, Gtk.Container):
        for c in w.get_children():
            buttons(c, out)
    return out


class Probe:
    def __init__(self):
        self.win = Gtk.Window(); self.win.set_default_size(1000, 700)
        self.v = br.BrowserView(Client()); self.win.add(self.v); self.win.show_all()
        self.tab = self.v.new_tab("about:blank", select=True)
        self.tab.url = "https://feature.test/a"
        self.tab.web.load_html(ARTICLE, "https://feature.test/a")
        GLib.timeout_add(2500, self.s1)

    def s1(self):
        v = self.v
        v.find_open()
        v.find_entry.set_text("Paragraph")
        GLib.timeout_add(1200, self.s2)
        return False

    def s2(self):
        v = self.v
        r["find_counts"] = "match" in v.find_count.get_text() and v.find_count.get_text() != "No matches"
        v._find_close()
        v._zoom(1)
        r["zoom_shown"] = v.zoom_btn.get_visible() and v.zoom_btn.get_label() == "110%" and abs(self.tab.web.get_zoom_level() - 1.1) < 0.01
        v._zoom(0)
        r["zoom_reset"] = not v.zoom_btn.get_visible()
        # downloads list
        class DL:
            def cancel(s): pass
        v._dls.insert(0, {"dl": DL(), "name": "report.pdf", "dest": "/tmp/report.pdf", "state": "done", "progress": 1.0})
        v._dls.insert(0, {"dl": DL(), "name": "big.zip", "dest": "/tmp/big.zip", "state": "running", "progress": 0.4})
        v._dl_refresh()
        b = buttons(v._dl_box, {})
        r["downloads_listed"] = "Open" in b and "Show in folder" in b and "Cancel" in b and "Clear list" in b
        r["ad_filter_compiled"] = v._ad_filter is not None
        v.reader_view()
        GLib.timeout_add(1800, self.s3)
        return False

    def s3(self):
        r["reader_view"] = (self.tab.web.get_title() or "") == "A real headline"
        self.tab.web.evaluate_javascript("document.body.innerText", -1, None, None, None, lambda w, res, _d: self.s4(w.evaluate_javascript_finish(res).to_string()), None)
        return False

    def s4(self, text):
        r["reader_clean"] = "Paragraph 1" in text and "menu menu" not in text and "footer" not in text and "min read" in text
        # sign in on a page: the browser offers to save it
        from cryptography.fernet import Fernet
        key = Fernet.generate_key()
        self.v._vault_key = key
        self.v._message(self.tab, type("V", (), {"to_string": lambda s: '{"a":"saveLogin","h":"https://feature.test/login","user":"ada@x.com","pw":"pw-1"}'})())
        card = self.v._cards[-1] if self.v._cards else None
        r["save_login_offered"] = card is not None
        if card:
            buttons(card, {})["Save"].clicked()
        r["login_saved"] = bs.logins_for(self.v.profile, "feature.test", key) == [("ada@x.com", "pw-1")]
        # never for this site
        self.v._message(self.tab, type("V", (), {"to_string": lambda s: '{"a":"saveLogin","h":"https://other.test/login","user":"bob","pw":"x"}'})())
        buttons(self.v._cards[-1], {})["Never for this site"].clicked()
        n = len(self.v._cards)
        self.v._message(self.tab, type("V", (), {"to_string": lambda s: '{"a":"saveLogin","h":"https://other.test/login","user":"bob","pw":"x"}'})())
        r["never_respected"] = "other.test" in bs.settings()["login_never"] and len(self.v._cards) == n
        # page to task
        self.v.send_to_task(self.tab)
        GLib.timeout_add(1500, self.s5)
        return False

    def s5(self):
        card = self.v._cards[-1]
        b = buttons(card, {})
        b["Queue task"].clicked()
        GLib.timeout_add(800, self.s6)
        return False

    def s6(self):
        r["task_queued"] = len(tasks) == 1 and tasks[0]["project"] == tempfile.gettempdir() and "https://feature.test/a" in tasks[0]["prompt"] and "Review this page" in tasks[0]["prompt"]
        self.v._update_memory()
        r["memory_tooltip"] = "Page engines use" in self.v.newtab.get_tooltip_text()
        # a site's own overscroll rule must not stop the mouse wheel (it did on clipxt): our user style sheet overrides it
        self.tab.web.load_html("<style>div{overscroll-behavior:contain !important;overflow-y:auto}</style><div id=d style='height:50px'>x</div>", "https://scroll.test/")
        GLib.timeout_add(1500, self.s7)
        return False

    def s7(self):
        self.tab.web.evaluate_javascript("getComputedStyle(document.getElementById('d')).overscrollBehaviorY", -1, None, None, None, self.s8, None)

    def s8(self, w, res, _d):
        r["overscroll_neutralised"] = w.evaluate_javascript_finish(res).to_string() == "auto"
        ok = all(r.values())
        print("features ok=%s %s" % (ok, r), flush=True)
        Gtk.main_quit()
        return False


Probe()
GLib.timeout_add(90000, Gtk.main_quit)
Gtk.main()
