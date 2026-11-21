"""The Capture button in the status bar: screenshots and screen recordings saved to ~/Pictures/xerm-captures, ready to send to an agent."""
import os
import subprocess
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from . import capture_logic as cl


class CaptureButton(Gtk.Button):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.last, self.proc, self.t0, self._tick = None, None, 0, 0
        self.set_relief(Gtk.ReliefStyle.NONE)
        self.get_style_context().add_class("compact")
        self.set_image(Gtk.Image.new_from_icon_name("camera-photo-symbolic", Gtk.IconSize.MENU))
        self.set_always_show_image(True)
        self.set_label("Capture")
        self.set_tooltip_text("Screenshot or record the screen, then send it to an agent")
        self.mic = self.sound = False  # recording options, kept for the session
        self.connect("clicked", lambda _b: self._open())

    # --- menu ---------------------------------------------------------------------------------------------
    def _item(self, menu, text, fn, enabled=True):
        it = Gtk.MenuItem(label=text)
        it.set_sensitive(enabled)
        it.connect("activate", lambda _i: fn())
        menu.append(it)
        return it

    def _open(self):
        m = self._build()
        m.popup_at_widget(self, Gdk.Gravity.NORTH_WEST, Gdk.Gravity.SOUTH_WEST, None)  # the button is in the bottom bar: the menu opens upwards

    def _toggle(self, menu, text, attr):
        it = Gtk.CheckMenuItem(label=text)
        it.set_active(getattr(self, attr))
        it.connect("toggled", lambda i: setattr(self, attr, i.get_active()))
        menu.append(it)

    def _build(self):
        m = Gtk.Menu()
        if self.proc is not None:
            self._item(m, "Stop recording", self.stop_recording)
        else:
            self._item(m, "Screenshot: choose an area", lambda: self.shot("area"))
            self._item(m, "Screenshot: click a window", lambda: self.shot("window"))
            self._item(m, "Screenshot: whole screen", lambda: self.shot("screen"))
            self._item(m, "Screenshot: this xerm window", self.shot_xerm)
            m.append(Gtk.SeparatorMenuItem())
            self._item(m, "Record: this xerm window", lambda: self.record(True))
            self._item(m, "Record: whole screen", lambda: self.record(False))
            self._toggle(m, "  with my voice (microphone)", "mic")
            self._toggle(m, "  with the computer's sound", "sound")
        if self.last and os.path.exists(self.last):
            m.append(Gtk.SeparatorMenuItem())
            head = Gtk.MenuItem(label="Last: %s" % os.path.basename(self.last))
            head.set_sensitive(False)
            m.append(head)
            sub = Gtk.Menu()
            agents = [v for v in (self.win.reply or {}).get("sessions") or [] if v.get("live") and v.get("agent") in ("claude", "opencode")]
            for v in agents[:8]:
                self._item(sub, v.get("project") or v["sid"][:8], lambda sid=v["sid"]: self.send(sid))
            if not agents:
                self._item(sub, "No agent is running", lambda: None, False)
            to = Gtk.MenuItem(label="Send to an agent")
            to.set_submenu(sub)
            m.append(to)
            self._item(m, "Open in Documents", lambda: self.win.open_file(self.last))
            self._item(m, "Copy file path", lambda: Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.last, -1))
            self._item(m, "Show the folder", lambda: subprocess.Popen(["xdg-open", os.path.dirname(self.last)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        m.show_all()
        return m

    # --- screenshots ----------------------------------------------------------------------------------------
    def _saved(self, path, ok):
        if ok and os.path.exists(path) and os.path.getsize(path) > 0:
            self.last = path
            self.win._say("Saved %s. Open the Capture menu to send it to an agent." % os.path.basename(path))
        elif not ok:
            self.win._say("The capture was cancelled or failed.")
        return False

    def shot(self, mode, done=None):
        os.makedirs(cl.folder(), exist_ok=True)
        out = cl.path_for("shot")

        def work():
            try:
                ok = subprocess.run(cl.screenshot_cmd(mode, out), timeout=120, stdin=subprocess.DEVNULL, capture_output=True).returncode == 0
            except (OSError, subprocess.SubprocessError):
                ok = False
            GLib.idle_add(self._saved, out, ok)
            if done:
                GLib.idle_add(lambda: (done(out if ok and os.path.exists(out) else None), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def shot_xerm(self):
        os.makedirs(cl.folder(), exist_ok=True)
        out = cl.path_for("shot")
        gw = self.win.get_window()
        pb = Gdk.pixbuf_get_from_window(gw, 0, 0, gw.get_width(), gw.get_height()) if gw else None
        ok = False
        if pb is not None:
            try:
                ok = pb.savev(out, "png", [], [])
            except GLib.Error:
                ok = False
        self._saved(out, ok)
        return out if ok and os.path.exists(out) else None

    # --- recordings -----------------------------------------------------------------------------------------
    def record(self, xerm_window, limit=None):
        if self.proc is not None:
            return
        os.makedirs(cl.folder(), exist_ok=True)
        out = cl.path_for("rec")
        if xerm_window and self.win.get_window() is not None:
            gw = self.win.get_window()
            _ok, x, y = gw.get_origin()
            w, h = gw.get_width(), gw.get_height()
        else:
            geo = Gdk.Display.get_default().get_primary_monitor().get_geometry()
            x, y, w, h = geo.x, geo.y, geo.width, geo.height
        audio = []
        if self.mic or self.sound:
            try:
                mic, mon = cl.audio_sources(subprocess.run(["pactl", "list", "short", "sources"], capture_output=True, text=True, timeout=5).stdout)
            except (OSError, subprocess.SubprocessError):
                mic = mon = None
            if self.mic and mic:
                audio.append(mic)
            elif self.mic:
                self.win._say("No microphone was found, so this recording has no voice.")
            if self.sound and mon:
                audio.append(mon)
            elif self.sound:
                self.win._say("No sound output was found to record.")
        try:
            self.proc = subprocess.Popen(cl.record_cmd(x, y, w, h, out, os.environ.get("DISPLAY", ":0"), audio=audio, seconds=limit or cl.MAX_RECORD_SECONDS), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self.win._say("Recording needs ffmpeg, and it could not be started.")
            return
        self.out, self.t0 = out, time.time()
        self.set_image(Gtk.Image.new_from_icon_name("media-record-symbolic", Gtk.IconSize.MENU))
        self.get_style_context().add_class("recording")
        self._tick = GLib.timeout_add_seconds(1, self._clock)

    def _clock(self):
        if self.proc is None:
            return False
        if self.proc.poll() is not None:  # ffmpeg ended by itself (the time limit, or an error)
            self.stop_recording()
            return False
        s = int(time.time() - self.t0)
        self.set_label("Stop %d:%02d" % (s // 60, s % 60))
        return True

    def stop_recording(self, done=None):
        p, self.proc = self.proc, None
        if p is None:
            return
        if self._tick:
            GLib.source_remove(self._tick)
            self._tick = 0
        self.set_label("Capture")
        self.set_image(Gtk.Image.new_from_icon_name("camera-photo-symbolic", Gtk.IconSize.MENU))
        self.get_style_context().remove_class("recording")
        out = self.out

        def work():
            try:
                if p.poll() is None:
                    p.stdin.write(b"q")  # ffmpeg finishes the file properly when it is told to quit
                    p.stdin.flush()
                p.wait(timeout=15)
            except (OSError, subprocess.SubprocessError):
                p.kill()
            GLib.idle_add(self._saved, out, True)
            if done:
                GLib.idle_add(lambda: (done(out if os.path.exists(out) and os.path.getsize(out) > 0 else None), False)[1])
        threading.Thread(target=work, daemon=True).start()

    # --- to an agent ----------------------------------------------------------------------------------------
    def send(self, sid):
        path = self.last
        text = cl.agent_message(path)

        def work():
            try:
                self.win.client.call("send", {"sid": sid, "text": text})
                msg = "Sent the path to the agent."
            except RuntimeError as e:
                msg = "Not sent: %s" % e
            GLib.idle_add(lambda: (self.win._say(msg), False)[1])
        threading.Thread(target=work, daemon=True).start()
