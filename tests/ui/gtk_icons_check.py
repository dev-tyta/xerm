"""Headless check: a page's own icon or logo ends up on its tab, from <link> icons, the favicon, or the page's logo image."""
import http.server, os, sys, tempfile, threading
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
os.environ["XERM_DATA"] = tempfile.mkdtemp()
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, GdkPixbuf, Gtk
from xerm_ui import browser as br
from xerm_ui import browser_store as bs

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" fill="#c0392b"/></svg>'
PAGES = {
    "/linked": b'<title>A</title><link rel="icon" type="image/svg+xml" href="/icon.svg"><p>x</p>',
    "/logo": b'<title>B</title><header><img class="site-logo" src="/icon.svg"></header><p>no icon link here</p>',
    "/og": b'<title>C</title><meta property="og:image" content="/icon.svg"><p>x</p>',
}


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(s):
        body, ctype = (SVG, "image/svg+xml") if s.path == "/icon.svg" else (PAGES.get(s.path), "text/html")
        if body is None:
            s.send_response(404); s.send_header("Content-Length", "0"); s.end_headers(); return
        s.send_response(200); s.send_header("Content-Type", ctype); s.send_header("Content-Length", str(len(body))); s.end_headers(); s.wfile.write(body)
    def log_message(s, *a): pass


srv = http.server.HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
port = srv.server_address[1]
r = {}


class Probe:
    def __init__(self):
        self.win = Gtk.Window(); self.win.set_default_size(900, 600)
        self.v = br.BrowserView(); self.win.add(self.v); self.win.show_all()
        self.tabs = {}
        for name in PAGES:
            t = self.v.new_tab("http://127.0.0.1:%d%s" % (port, name), name, select=True)
            self.tabs[name] = t
        GLib.timeout_add(14000, self.check)

    def check(self):
        path = bs.icon_path(self.v.profile, "127.0.0.1:%d" % port)
        # all three pages share a host, so the first icon found is kept; remove it and test each page's route on its own
        out = {}
        for name, t in self.tabs.items():
            host = "127.0.0.1"
            p = bs.icon_path(self.v.profile, host)
            out[name] = os.path.exists(p)
        r["any_icon_saved"] = any(out.values())
        for name in PAGES:
            p = bs.icon_path(self.v.profile, "127.0.0.1")
            if os.path.exists(p):
                os.remove(p)
            t = self.tabs[name]
            self.v.list.select_row(t.row)
            self.v._icon_fallback(t)
            self.pending = getattr(self, "pending", [])
            self.pending.append(name)
            break
        GLib.timeout_add(100, self.run_each)
        return False

    def run_each(self):
        self.results = {}
        self.queue = list(PAGES)
        self.next_page()
        return False

    def next_page(self):
        if not self.queue:
            ok = all(self.results.values()) and len(self.results) == 3
            print("icons ok=%s %s" % (ok, self.results), flush=True)
            Gtk.main_quit()
            return False
        name = self.queue.pop(0)
        p = bs.icon_path(self.v.profile, "127.0.0.1")
        if os.path.exists(p):
            os.remove(p)
        t = self.tabs[name]
        self.v.list.select_row(t.row)
        self.cur_name = name
        GLib.timeout_add(1500, lambda: (setattr(self, "x", self.v._icon_fallback(t)), False)[1])
        GLib.timeout_add(7500, self.collect)
        return False

    def collect(self):
        p = bs.icon_path(self.v.profile, "127.0.0.1")
        ok = False
        if os.path.exists(p):
            pb = GdkPixbuf.Pixbuf.new_from_file(p)
            ok = pb.get_width() == 32 and pb.get_pixels()[0] > 150  # the red square
        self.results[self.cur_name] = ok
        self.next_page()
        return False


Probe()
GLib.timeout_add(120000, Gtk.main_quit)
Gtk.main()
