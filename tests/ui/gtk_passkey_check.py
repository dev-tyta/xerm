"""Headless check: a page that asks for a passkey gets a refusal it can handle, and xerm offers Chrome in a card."""
import os, sys, tempfile
os.environ["XERM_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import browser as br

win = Gtk.Window(); view = br.BrowserView(); win.add(view); win.set_default_size(1000, 700); win.show_all()
r = {}


def step1():
    t = view.new_tab("https://login.test/", "Login", select=True)
    t.web.load_html("<body>x<script>window.__r='pending';navigator.credentials.get({publicKey:{challenge:new Uint8Array(4)}}).catch(e=>{window.__r=e.name});</script>", "https://login.test/")
    GLib.timeout_add(2500, lambda: step2(t))
    return False


def step2(t):
    t.web.evaluate_javascript("window.__r", -1, None, None, None, lambda w, res, _d: step3(w.evaluate_javascript_finish(res).to_string()), None)
    return False


def step3(rejected):
    r["page_gets_NotAllowedError"] = rejected == "NotAllowedError"
    r["card_offered"] = len(view._cards) == 1
    ok = all(r.values())
    print("passkey ok=%s %s" % (ok, {k: v for k, v in r.items() if not v} or "all"), flush=True)
    Gtk.main_quit()


GLib.timeout_add(1500, step1)
Gtk.main()
