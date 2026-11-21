"""Headless check: a window screenshot and a short recording are saved, and the Capture menu offers to send the last one to an agent."""
import os,sys,tempfile,time
os.environ["XERM_DATA"]=tempfile.mkdtemp(); sys.path.insert(0,"lib")
home=tempfile.mkdtemp(); os.environ["HOME"]=home
import gi; gi.require_version("Gtk","3.0")
from gi.repository import Gtk,GLib
from xerm_ui import app as xa
a=xa.App("/tmp/none.sock")
def pump(n=30):
    for _ in range(n):
        while Gtk.events_pending(): Gtk.main_iteration_do(False)
        time.sleep(0.03)
def go():
    a.do_activate(); w=a.win; pump(60); c=w.capture
    c.shot_xerm(); shot_ok = bool(c.last) and os.path.getsize(c.last) > 1000
    c.record(True); pump(40); time.sleep(2); pump(20); c.stop_recording(); 
    for _ in range(120):
        pump(5); 
        if c.last and c.last.endswith(".mp4"): break
    rec_ok = bool(c.last) and c.last.endswith(".mp4") and os.path.getsize(c.last) > 1000
    menu = c._build(); labels = [i.get_label() for i in menu.get_children() if isinstance(i, Gtk.MenuItem)]
    c.clicked()  # the real button: it must open the menu without raising
    pump(10)
    menu_ok = "Send to an agent" in labels and "Open in Documents" in labels and any("microphone" in (l or "") for l in labels)
    print("capture ok=%s shot=%s rec=%s menu=%s" % (shot_ok and rec_ok and menu_ok, shot_ok, rec_ok, menu_ok), flush=True)
    a.quit(); return False
GLib.timeout_add(500,go); a.run([])
