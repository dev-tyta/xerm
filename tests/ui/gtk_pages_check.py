"""Headless check of xerm's own pages: the new tab page loads and hides its address, its buttons (pin, search) reach the
browser, a page that cannot load becomes the error page and Try again works, previews open inside xerm, themes switch."""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
os.environ["XERM_DATA"] = tempfile.mkdtemp()
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import browser as br
from xerm_ui import browser_store as bs

r = {}


class Val:
    def __init__(self, d): self.d = d
    def to_string(self): return json.dumps(self.d)


class Probe:
    def __init__(self):
        self.win = Gtk.Window(); self.win.set_default_size(1000, 700)
        self.v = br.BrowserView(); self.win.add(self.v); self.win.show_all()
        self.tab = self.v.new_tab(select=True)
        GLib.timeout_add(2500, self.home)

    def js(self, script, cb):
        self.tab.web.evaluate_javascript(script, -1, None, None, None, lambda w, res, _d: cb(w.evaluate_javascript_finish(res).to_string()), None)

    def home(self):
        v, t = self.v, self.tab
        r["home_title"] = t.web.get_title() == "New tab"
        r["home_addr_blank"] = v.addr.get_text() == ""
        before = len(bs.settings()["pins"])
        # the real chain: the page posts a message, the browser acts on it
        t.web.evaluate_javascript("send({a:'pin',name:'Example',url:'example.org'})", -1, None, None, None, None, None)
        GLib.timeout_add(900, lambda: self.pin_check(before))
        return False

    def pin_check(self, before):
        v, t = self.v, self.tab
        r["real_message_pin"] = len(bs.settings()["pins"]) == before + 1
        v._message(t, Val({"a": "unpin", "url": "https://example.org"}))
        v._message(t, Val({"a": "pin", "name": "Example", "url": "example.org"}))
        r["pinned"] = len(bs.settings()["pins"]) == before + 1 and bs.settings()["pins"][-1][1] == "https://example.org"
        v._message(t, Val({"a": "unpin", "url": "https://example.org"}))
        r["unpinned"] = len(bs.settings()["pins"]) == before
        # a web page must not be able to drive the browser through the bridge
        t.web.load_html("<p>x</p>", "https://evil.test/")
        GLib.timeout_add(1200, self.evil)
        return False

    def evil(self):
        before = len(bs.settings()["pins"])
        self.v._message(self.tab, Val({"a": "pin", "name": "Bad", "url": "https://bad.example"}))
        r["web_page_ignored"] = len(bs.settings()["pins"]) == before
        self.tab.web.load_uri("http://127.0.0.1:54321/")
        GLib.timeout_add(9000, self.error)
        return False

    def error(self):
        t = self.tab
        r["error_page"] = t.error_uri == "http://127.0.0.1:54321/" and (t.web.get_title() or "") != ""
        r["error_title"] = t.web.get_title()
        r["refused_is_not_dns"] = "refused" in (t.web.get_title() or "") or "offline" in (t.web.get_title() or "")
        t.web.evaluate_javascript("document.getElementById('retry').click()", -1, None, None, None, None, None)  # the real button
        GLib.timeout_add(8000, self.retried)
        return False

    def retried(self):
        r["retried"] = self.tab.error_uri == "http://127.0.0.1:54321/" and (self.tab.web.get_title() or "") == r["error_title"]
        with open(os.path.join(bs.preview_dir(), "sample.html"), "w") as f:
            f.write("<title>sample preview</title><p>hello</p>")
        self.v.open_url("xerm://preview/sample.html")
        GLib.timeout_add(2500, self.preview)
        return False

    def preview(self):
        t = self.v.cur
        r["preview"] = (t.web.get_title() or "") == "sample preview"
        self.v.set_theme("daylight")
        r["theme"] = bs.settings()["theme"] == "daylight"
        d = tempfile.mkdtemp()
        open(os.path.join(d, "page.html"), "w").write("<title>file preview ok</title><p>x</p>")
        open(os.path.join(d, "notes.md"), "w").write("# Heading here\n\nbody")
        self.v.open_file(os.path.join(d, "page.html"))
        GLib.timeout_add(2500, lambda: self.file_stage(d))
        return False

    def file_stage(self, d):
        t = self.v.cur
        r["file_preview"] = (t.web.get_title() or "") == "file preview ok"
        self.v.open_file(os.path.join(d, "notes.md"))
        GLib.timeout_add(2500, self.md_stage)
        return False

    def md_stage(self):
        self.tab = self.v.cur
        self.js("document.body.innerText", lambda v: self.md_done(v))
        return False

    def md_done(self, text):
        r["md_preview"] = "Heading here" in text
        # a file nobody opened through "Preview in xerm" is never served
        self.v.open_url("xerm://file/etc/hostname")
        GLib.timeout_add(2000, self.denied)

    def denied(self):
        t = self.v.cur
        self.tab = t
        self.js("document.body ? document.body.innerText : ''", lambda v: self.finish_pages(v))
        return False

    def finish_pages(self, text):
        r["file_denied"] = os.uname().nodename not in text
        self.login_stage()

    def login_stage(self):
        """Saved logins: the list appears under the field, picking one fills it, and the password step of the same
        sign-in is filled without asking again."""
        from cryptography.fernet import Fernet
        v = self.v
        key = Fernet.generate_key()
        bs.save_logins(v.profile, [{"origin": "https://login.test/", "user": "ada@x.com", "password": "pw-9"},
                                   {"origin": "https://login.test/", "user": "bob@x.com", "password": "pw-8"}], key)
        v._vault_key = key
        tab = v.new_tab("https://login.test/", "Login", select=True)
        web = tab.web
        web.load_html("<input id=u type=email><input id=p type=password>", "https://login.test/")
        self.ltab = tab
        GLib.timeout_add(1800, self.login_go)

    def login_go(self):
        v, tab = self.v, self.ltab
        tab.url = "https://login.test/"
        # the real chain: the page focuses its field, the injected script reports it, the browser shows the list
        tab.web.evaluate_javascript("document.getElementById('u').focus()", -1, None, None, None, None, None)
        GLib.timeout_add(1200, self.login_list)
        return False

    def login_list(self):
        v, tab = self.v, self.ltab
        pop = getattr(v, "_field_pop", None)
        labels = []
        def walk(w):
            if isinstance(w, Gtk.Button) and w.get_label():
                labels.append(w.get_label())
            if isinstance(w, Gtk.Container):
                for c in w.get_children():
                    walk(c)
        if pop is not None:
            walk(pop)
        r["login_list"] = "ada@x.com" in labels and "bob@x.com" in labels
        r["login_list_from_focus"] = pop is not None
        v._hide_field()
        v._fill(tab, "ada@x.com", "pw-9")
        v._field(tab, {"t": "password", "x": 10, "y": 40, "w": 100, "ht": 20, "h": "https://login.test/"})  # step two: filled without a click
        GLib.timeout_add(900, lambda: tab.web.evaluate_javascript("document.getElementById('u').value + '|' + document.getElementById('p').value", -1, None, None, None, self.login_done, None))
        return False

    def login_done(self, w, res, _d):
        r["login_filled"] = w.evaluate_javascript_finish(res).to_string() == "ada@x.com|pw-9"
        self.rest()

    def rest(self):
        # a very long address or title must not make the suggestion list (or anything else) wide
        bs.add_history(self.v.profile, [("T" * 3000, "https://long.example/" + "p" * 3000, 5, 100), ("Short long", "https://long.example/short", 9, 200)])
        self.v.addr.grab_focus()
        self.v.addr.set_text("long")
        self.v._suggest(self.v.addr)
        w = self.v.pop.get_preferred_width()[1] if self.v.pop else 99999
        r["suggest_narrow"] = 0 < w <= 800
        r["suggest_width"] = w
        self.v._hide_pop()
        self.v.msg.set_text("M" * 5000)
        r["message_narrow"] = self.v.msg.get_preferred_width()[1] < 1500
        from xerm_ui import ctxmenu
        shown = []
        ctxmenu.show = lambda ev, items: (shown.append([i[0] if i else None for i in items]), True)[1]
        v = self.v
        t = v.new_tab("https://a.example/", "A", select=True)
        v.new_tab("https://b.example/", "B", select=False)
        v._tab_menu(None, t.row)
        r["tab_menu"] = shown[-1][:2] == ["Reload", "Duplicate tab"] and "Close other tabs" in shown[-1] and "Reopen closed tab" in shown[-1]
        v._blank_menu(None)
        r["blank_menu"] = shown[-1][0] == "New tab"

        class Hit:
            def __init__(s, **k): s.k = k
            def context_is_link(s): return s.k.get("link", False)
            def context_is_image(s): return s.k.get("image", False)
            def context_is_editable(s): return s.k.get("edit", False)
            def context_is_selection(s): return s.k.get("sel", False)
            def get_link_uri(s): return "https://l.example/"
            def get_image_uri(s): return "https://i.example/x.png"
        w = v.cur.web or v._make_web(v.cur)
        v._web_menu(v.cur, w, None, Hit(link=True))
        r["link_menu"] = shown[-1][:3] == ["Open link in new tab", "Open link in Chrome", "Copy link address"]
        v._web_menu(v.cur, w, None, Hit(image=True))
        r["image_menu"] = "Save image as\u2026" in shown[-1]
        v._web_menu(v.cur, w, None, Hit(edit=True))
        r["edit_menu"] = all(x in shown[-1] for x in ("Cut", "Copy", "Paste", "Select all"))
        v._web_menu(v.cur, w, None, Hit())
        r["page_menu"] = all(x in shown[-1] for x in ("Back", "Forward", "Bookmark this page", "Pin to new tab page", "Open page in Chrome", "Inspect element")) and ("Reload" in shown[-1] or "Stop" in shown[-1])
        for tt in list(v.tabs):
            v.close_tab(tt)
        got = []
        card = self.v._ask_login("site.example", "lab", ("ada", "pw"), False, got.append)
        r["login_card_shown"] = card in self.v._cards and card.get_parent() is self.v.overlay
        def buttons(w, out):
            if isinstance(w, Gtk.Button) and w.get_label():
                out[w.get_label()] = w
            if isinstance(w, Gtk.Container):
                for c in w.get_children():
                    buttons(c, out)
            return out
        btns = buttons(card, {})
        btns["Sign in"].clicked()
        r["login_submitted"] = got == [("ada", "pw")] and card not in self.v._cards
        got2 = []
        card2 = self.v._ask_login("site.example", "", ("", ""), True, got2.append)
        buttons(card2, {})["Cancel"].clicked()
        r["login_cancelled"] = got2 == [None] and not self.v._cards
        ok = all(v for k, v in r.items() if k != "error_title")
        print("pages ok=%s %s" % (ok, r), flush=True)
        Gtk.main_quit()
        return False


Probe()
GLib.timeout_add(90000, Gtk.main_quit)
Gtk.main()
