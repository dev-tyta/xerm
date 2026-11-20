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

CAPS = """(async () => {
  const r = {};
  r.webrtc = typeof RTCPeerConnection !== 'undefined';
  r.getUserMedia = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  r.getDisplayMedia = !!(navigator.mediaDevices && navigator.mediaDevices.getDisplayMedia);
  try { r.videoCodecs = [...new Set(RTCRtpSender.getCapabilities('video').codecs.map(c => c.mimeType.replace('video/','')))].join(','); } catch (e) { r.videoCodecs = 'n/a'; }
  try { r.audioCodecs = [...new Set(RTCRtpSender.getCapabilities('audio').codecs.map(c => c.mimeType.replace('audio/','')))].join(','); } catch (e) { r.audioCodecs = 'n/a'; }
  r.mediaSource = typeof MediaSource !== 'undefined';
  r.h264 = typeof MediaSource !== 'undefined' && MediaSource.isTypeSupported('video/mp4; codecs="avc1.42E01E"');
  r.vp9 = typeof MediaSource !== 'undefined' && MediaSource.isTypeSupported('video/webm; codecs="vp9"');
  r.webgl = !!document.createElement('canvas').getContext('webgl');
  r.wasm = typeof WebAssembly !== 'undefined';
  r.serviceWorker = 'serviceWorker' in navigator;
  r.webSocket = typeof WebSocket !== 'undefined';
  r.clipboard = !!navigator.clipboard;
  r.ua = navigator.userAgent;
  return JSON.stringify(r);
})()"""
SITES = ["https://meet.google.com/", "https://www.figma.com/login", "https://console.cloud.google.com/", "https://console.aws.amazon.com/", "https://web.whatsapp.com/", "https://mail.google.com/"]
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
        GLib.timeout_add(14000, lambda: self.report(url))
        return False

    def report(self, url):
        self.run_js(TEXT, lambda v: (print("SITE", url, "->", v[:230], flush=True), GLib.timeout_add(100, self.next)))
        return False


Probe()
GLib.timeout_add(150000, Gtk.main_quit)
Gtk.main()
