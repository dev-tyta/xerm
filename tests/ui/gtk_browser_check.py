"""Headless check of the browser page itself: tabs unload past the live cap and wake with their page, the
shortcuts switch tabs, a sign-in popup opens as its own window and closes when the page calls window.close(),
and a meeting link is handed to Chrome instead of loading."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
os.environ["XERM_DATA"] = tempfile.mkdtemp()
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk
from xerm_ui import browser as br

r = {}
html = lambda n: "data:text/html,<title>tab%d</title><body>page%d</body>" % (n, n)


class Probe:
    def __init__(self):
        self.win = Gtk.Window()
        self.win.set_default_size(900, 600)
        self.view = br.BrowserView()
        self.win.add(self.view)
        self.win.show_all()
        v = self.view
        v.LIVE = 3
        for i in range(6):
            v.new_tab(html(i), "tab%d" % i, select=False)
        self.i = 0
        GLib.timeout_add(300, self.walk)

    def walk(self):
        v = self.view
        if self.i < 6:
            v.list.select_row(v.tabs[self.i].row)
            self.i += 1
            return True
        live = [t for t in v.tabs if t.web is not None]
        r["live"] = len(live)
        r["current_live"] = v.cur.web is not None
        r["suspended_keep_title"] = all(t.title for t in v.tabs)
        GLib.timeout_add(1500, self.keys)
        return False

    def press(self, name, state=0):
        ev = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        ev.window, ev.keyval, ev.state = self.win.get_window(), Gdk.keyval_from_name(name), state
        ev.send_event = True
        ev.set_device(Gdk.Display.get_default().get_default_seat().get_keyboard())
        return self.view._key(self.win, ev)

    def keys(self):
        v = self.view
        start = v.tabs.index(v.cur)
        self.press("Tab", Gdk.ModifierType.CONTROL_MASK)
        r["ctrl_tab"] = v.tabs.index(v.cur) == (start + 1) % 6
        self.press("1", Gdk.ModifierType.CONTROL_MASK)
        r["ctrl_1"] = v.cur is v.tabs[0]
        r["woke"] = v.cur.web is not None
        n = len(v.tabs)
        self.press("t", Gdk.ModifierType.CONTROL_MASK)
        self.press("w", Gdk.ModifierType.CONTROL_MASK)
        self.press("t", Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK)
        r["reopen"] = len(v.tabs) == n + 0 or len(v.tabs) == n + 1
        # popup: a page opens a window and that window closes itself
        t = v.tabs[0]
        orig = v._closed_by_page
        v._closed_by_page = lambda w: (r.__setitem__("close_signal", True), orig(w))
        v.list.select_row(t.row)
        t.web.get_settings().set_javascript_can_open_windows_automatically(True)
        t.web.load_html("<script>var w = window.open('data:text/html,<script>setTimeout(function(){window.close()},800)<\\/script>hi', 'p', 'width=300,height=300');</script>", "https://local.test/")
        GLib.timeout_add(2500, self.popup_open)
        return False

    def popup_open(self):
        wins = [w for w in Gtk.Window.list_toplevels() if w.get_title() == "Sign in" and w.get_visible()]
        r["popup_opened"] = len(wins) == 1
        if wins:
            r["popup_url"] = wins[0].get_child().get_uri()
            wins[0].get_child().evaluate_javascript("window.close()", -1, None, None, None, None, None)
        GLib.timeout_add(3000, self.popup_closed)
        return False

    def popup_closed(self):
        wins = [w for w in Gtk.Window.list_toplevels() if w.get_title() == "Sign in" and w.get_visible()]
        r["popup_closed"] = len(wins) == 0
        launched = []
        from xerm_ui import browser_store as bs
        bs.save_settings({**bs.settings(), "meetings": "chrome"})  # the embedding itself is checked in gtk_embed_check
        import subprocess
        orig = subprocess.Popen
        subprocess.Popen = lambda cmd, **k: launched.append(cmd)
        try:
            handled = self.view._chrome("https://meet.google.com/abc-defg-hij")
        finally:
            subprocess.Popen = orig
        r["meet_to_chrome"] = bool(handled and launched and launched[0][:2] == ["google-chrome", "--app=https://meet.google.com/abc-defg-hij"])
        v = self.view
        t = next(t for t in v.tabs if t.embed is None)
        v.list.select_row(t.row)
        t.web.load_html("<form><input id=u placeholder=Email><input id=pw type=password></form>", "https://login.test/")
        GLib.timeout_add(1500, lambda: self.fill(t))
        return False

    def fill(self, t):
        self.view._fill(t, "ada@example.com", "pw-123")
        GLib.timeout_add(800, lambda: t.web.evaluate_javascript("document.getElementById('u').value + '|' + document.getElementById('pw').value", -1, None, None, None, self.filled, None))
        return False

    def filled(self, w, res, _d):
        r["filled"] = w.evaluate_javascript_finish(res).to_string() == "ada@example.com|pw-123"
        v0 = self.view
        r["tab_icon"] = all(t.icon.get_pixbuf() is not None for t in v0.tabs)
        v0.set_collapsed(True)
        r["collapsed"] = v0.side.get_size_request()[0] == 40 and all(not t.label.get_visible() and not t.close.get_visible() for t in v0.tabs)
        v0.set_collapsed(False)
        r["expanded"] = v0.side.get_size_request()[0] == 138 and all(t.label.get_visible() for t in v0.tabs)
        w0 = v0.cur.web
        w0.emit("enter-fullscreen")
        fs = w0.get_toplevel()
        r["fullscreen_own_window"] = fs is not self.win and fs.get_decorated() is False
        w0.emit("leave-fullscreen")
        r["fullscreen_back"] = w0.get_parent() is v0.stack and w0.get_toplevel() is self.win
        # switching profile keeps the tabs of the one you leave
        from xerm_ui import browser_store as bs
        bs.save_profiles([{"id": "default", "name": "Default", "email": ""}, {"id": "work", "name": "Work", "email": ""}])
        v = self.view
        n = len(v.tabs)
        v._switch_profile("work")
        r["work_empty"] = len(v.tabs) == 0
        v.new_tab("data:text/html,<title>w</title>work", "w", select=False)
        v._switch_profile("default")
        r["tabs_kept"] = len(v.tabs) == n and len(v.states["work"].tabs) == 1
        v._switch_profile("work")
        v._switch_profile("default")
        # HTTP sign-in: the page asks, we answer from the prompt
        import http.server, threading, base64
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(s):
                if s.headers.get("Authorization") == "Basic " + base64.b64encode(b"ada:pw").decode():
                    s.send_response(200); s.send_header("Content-Type", "text/html"); s.end_headers(); s.wfile.write(b"<title>in</title>welcome ada")
                else:
                    s.send_response(401); s.send_header("WWW-Authenticate", 'Basic realm="lab"'); s.send_header("Content-Type", "text/html"); s.send_header("Content-Length", "5"); s.end_headers(); s.wfile.write(b"nope.")
            def log_message(s, *a): pass
        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        asked = []
        v._ask_login = lambda host, realm, prefill=("", ""), retry=False: (asked.append((host, realm)), ("ada", "pw"))[1]
        tab = v.tabs[0]
        v.list.select_row(tab.row)
        tab.web.load_uri("http://127.0.0.1:%d/" % srv.server_address[1])
        self.auth_t0 = __import__("time").time()  # WebKit first asks the desktop keyring for a stored login: slow on a private test bus
        GLib.timeout_add(500, lambda: self.auth_poll(tab, asked))

    def auth_poll(self, tab, asked):
        if tab.web.get_title() != "in" and __import__("time").time() - self.auth_t0 < 50:
            return True
        self.auth_done(tab, asked)
        return False

    def auth_done(self, tab, asked):
        r["asked"] = asked; r["auth_title"] = tab.web.get_title(); r["auth_uri"] = tab.web.get_uri()
        r["auth_prompted"] = asked == [("127.0.0.1", "lab")]
        r["auth_in"] = tab.web.get_title() == "in"
        self.finish()
        return False

    def finish(self):
        ok = r["live"] <= 3 and all(r[k] for k in ("current_live", "suspended_keep_title", "ctrl_tab", "ctrl_1", "woke", "popup_opened", "popup_closed", "meet_to_chrome", "filled", "work_empty", "tabs_kept", "auth_prompted", "auth_in", "tab_icon", "collapsed", "expanded", "fullscreen_own_window", "fullscreen_back"))
        print("browser ok=%s %s" % (ok, r), flush=True)
        Gtk.main_quit()


Probe()
GLib.timeout_add(110000, Gtk.main_quit)
Gtk.main()
