"""Probe (needs network and a display): can the xerm browser's engine do what meetings and web apps need?
Prints a capability report, then loads real sites and reports each one's title and the first words it shows.
Run:  xvfb-run -a python3 -B tests/ui/browser_probe.py"""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
os.environ["XERM_DATA"] = tempfile.mkdtemp()
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import browser as br

CAPS = """(() => { const r = {};
  r.webrtc = typeof RTCPeerConnection !== 'undefined';
  r.gum = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  r.mse = typeof MediaSource !== 'undefined';
  const t = (m) => typeof MediaSource !== 'undefined' && MediaSource.isTypeSupported(m);
  r.h264 = t('video/mp4; codecs="avc1.42E01E"'); r.vp9 = t('video/webm; codecs="vp9"'); r.vp8 = t('video/webm; codecs="vp8"');
  r.av1 = t('video/mp4; codecs="av01.0.05M.08"'); r.aac = t('audio/mp4; codecs="mp4a.40.2"'); r.opus = t('audio/webm; codecs="opus"');
  const v = document.createElement('video');
  r.canH264 = v.canPlayType('video/mp4; codecs="avc1.42E01E"'); r.canVp9 = v.canPlayType('video/webm; codecs="vp9"');
  r.webgl = !!document.createElement('canvas').getContext('webgl'); r.ua = navigator.userAgent;
  return JSON.stringify(r); })()"""
SITES = ["https://www.youtube.com/watch?v=jNQXAC9IVRw", "https://meet.google.com/", "https://www.figma.com/login", "https://console.cloud.google.com/", "https://console.aws.amazon.com/", "https://web.whatsapp.com/", "https://mail.google.com/"]
if os.environ.get("PROBE_SITES"):
    SITES = os.environ["PROBE_SITES"].split()
TEXT = "document.title + ' | ' + (document.body ? document.body.innerText.replace(/\\s+/g,' ').slice(0,160) : '')"


class Probe:
    def __init__(self):
        self.win = Gtk.Window()
        self.win.set_default_size(1100, 700)
        self.view = br.BrowserView()
        self.win.add(self.view)
        self.win.show_all()
        self.i = -1
        self.tab = self.view.new_tab("about:blank")
        self.web = self.view._make_web(self.tab)
        self.view.stack.set_visible_child(self.web)
        if os.environ.get('PROBE_UA'): self.web.get_settings().set_user_agent(os.environ['PROBE_UA'] if os.environ['PROBE_UA'] != 'default' else None)
        self.web.load_html("<html><body>probe</body></html>", "https://probe.example/")
        GLib.timeout_add(2500, self.caps)

    def run_js(self, js, cb):
        self.web.evaluate_javascript(js, -1, None, None, None, lambda w, res, _d: cb(self._val(w, res)), None)

    def _val(self, w, res):
        try:
            return w.evaluate_javascript_finish(res).to_string()
        except Exception as e:
            return "error: %s" % e

    def caps(self):
        def got(v):
            print("CAPABILITIES", v, flush=True)
            GLib.timeout_add(100, self.next)
        self.run_js(CAPS, got)
        return False

    def next(self):
        self.i += 1
        if self.i >= len(SITES):
            Gtk.main_quit()
            return False
        url = SITES[self.i]
        self.web.load_uri(url)
        GLib.timeout_add(int(os.environ.get('PROBE_WAIT', '14000')), lambda: self.report(url))
        return False

    def shot(self):
        import cairo
        WK = br._webkit()[0]
        def fin(w, res, _d):
            w.get_snapshot_finish(res).write_to_png("/tmp/xerm-probe.png"); print("SHOT written", flush=True)
        self.web.get_snapshot(WK.SnapshotRegion.VISIBLE, WK.SnapshotOptions.NONE, None, fin, None)

    def report(self, url):
        self.shot()
        self.run_js(TEXT, lambda v: (print("SITE", url, "->", v[:230], flush=True), GLib.timeout_add(100, self.next)))
        return False


Probe()
GLib.timeout_add(150000, Gtk.main_quit)
Gtk.main()
