"""xerm status-bar client for Sublime Text.

Subscribes to the xerm daemon over its Unix socket in a worker thread and shows
"Agents: ▶n ⚠n ✔n" in every window's status bar (key: xerm_agents). Nothing here blocks the UI
thread: the socket lives in the worker and results reach Sublime only through set_timeout.
Requires the daemon (`systemctl --user start xerm`). Install by copying into Packages/User.
"""
import json
import os
import socket
import subprocess
import threading
import time

import sublime
import sublime_plugin

STATUS_KEY = "xerm_agents"
_state = {"sub": None, "text": "xerm not running"}


def socket_path():
    if os.environ.get("XERM_SOCKET"):
        return os.environ["XERM_SOCKET"]
    run = os.environ.get("XDG_RUNTIME_DIR")
    if run:
        return os.path.join(run, "xerm.sock")
    return "/tmp/xerm-%d.sock" % os.getuid()


def format_summary(reply):
    """Status-bar text for a daemon reply (None = daemon not running)."""
    if reply is None:
        return "xerm not running"
    c = reply.get("counts", {})
    text = "Agents: ▶%d ⚠%d ✔%d" % (c.get("working", 0), c.get("waiting", 0), c.get("done", 0))
    u = reply.get("usage") or {}
    if u.get("known") and u.get("warnings"):
        text += "  ·  limit %d%%" % round(u.get("five_hour_pct", 0))
    return text


def _unix_connect():
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(5)
    s.connect(socket_path())
    s.settimeout(None)
    return s


class Subscriber(threading.Thread):
    """Reads subscribe updates from the daemon and calls on_reply(reply_or_None) from this thread."""

    def __init__(self, on_reply, connect=_unix_connect, backoff=(1, 2, 5, 10)):
        super().__init__(daemon=True)
        self.on_reply, self.connect, self.backoff = on_reply, connect, backoff
        self._halt = threading.Event()
        self._conn = None

    def stop(self):
        self._halt.set()
        try:
            if self._conn:
                self._conn.close()
        except Exception:
            pass

    def run(self):
        attempt = 0
        while not self._halt.is_set():
            try:
                self._conn = self.connect()
                self._conn.sendall(b'{"op":"subscribe"}\n')
                attempt = 0
                for line in self._conn.makefile("r", encoding="utf-8"):
                    if self._halt.is_set():
                        return
                    if line.strip():
                        self.on_reply(json.loads(line))
            except Exception:
                pass
            if self._halt.is_set():
                return
            self.on_reply(None)  # daemon down or connection lost
            self._halt.wait(self.backoff[min(attempt, len(self.backoff) - 1)])
            attempt += 1


def _paint(text):
    _state["text"] = text
    for w in sublime.windows():
        v = w.active_view()
        if v:
            v.set_status(STATUS_KEY, text)


def on_reply(reply):
    """Called from the worker thread; hands the text to the UI thread."""
    text = format_summary(reply)
    sublime.set_timeout(lambda: _paint(text), 0)


def plugin_loaded():
    sub = Subscriber(on_reply)
    _state["sub"] = sub
    sub.start()


def plugin_unloaded():
    sub = _state.get("sub")
    if sub:
        sub.stop()
        _state["sub"] = None


class XermFocusCommand(sublime_plugin.WindowCommand):
    """Open the xerm window (`xerm focus` arrives with the window in Plan 2)."""

    def run(self):
        try:
            subprocess.Popen(["xerm", "focus"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            sublime.status_message("xerm is not installed")
