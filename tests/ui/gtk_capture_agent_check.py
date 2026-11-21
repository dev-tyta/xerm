"""Headless check: an agent can screenshot, record (start and stop) and list captures through the window's bridge; a refusal is passed on."""
import os, sys, tempfile, time
os.environ["XERM_DATA"] = tempfile.mkdtemp()
os.environ["HOME"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import app as xa
from xerm_ui import browser_store as bs

a = xa.App("/tmp/xerm-none.sock")
res = {}


def pump(n=30):
    for _ in range(n):
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.03)


def call(w, action, args):
    out = []
    w.bridge._capture(action, args, lambda r=None, err="": out.append((r, err)))
    for _ in range(200):
        pump(5)
        if out:
            break
    return out[0] if out else (None, "timeout")


def go():
    a.do_activate()
    w = a.win
    pump(60)
    r1, e1 = call(w, "capture_screenshot", {"target": "xerm"})
    res["shot"] = bool(r1) and os.path.getsize(r1["path"]) > 1000
    r2, e2 = call(w, "capture_record_start", {"target": "xerm", "max_seconds": 20})
    pump(40); time.sleep(1.5); pump(10)
    r3, e3 = call(w, "capture_record_stop", {})
    res["rec"] = bool(r3) and r3["path"].endswith(".mp4") and os.path.getsize(r3["path"]) > 1000
    _r, e4 = call(w, "capture_record_stop", {})
    res["stop_twice_refused"] = "no recording" in e4
    r5, _ = call(w, "capture_list", {"limit": 5})
    res["list"] = bool(r5) and len(r5["files"]) == 2 and r5["files"][0].endswith(".mp4")
    # the permission: a "never" agent is refused before anything happens
    cur = bs.settings(); cur["capture_never"] = ["badbot"]; bs.save_settings(cur)
    res["never_refused"] = w.bridge._permitted_capture("badbot") is False
    cur = bs.settings(); cur["capture_always"] = ["goodbot"]; bs.save_settings(cur)
    res["always_ok"] = w.bridge._permitted_capture("goodbot") is True
    ok = all(res.values())
    print("capture-agent ok=%s %s" % (ok, {k: v for k, v in res.items() if not v} or "all"), flush=True)
    a.quit()
    return False


GLib.timeout_add(500, go)
a.run([])
