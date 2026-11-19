"""Socket client for the xerm daemon: a reconnecting subscriber plus one-shot calls."""
import json
import socket
import threading
import time


class Client:
    def __init__(self, path, on_reply, on_state, retry=2.0):
        self.path, self.on_reply, self.on_state, self.retry = path, on_reply, on_state, retry
        self._halt = threading.Event()
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._halt.set()

    def _connect(self, timeout=2.0):
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(timeout)
        s.connect(self.path)
        return s

    def _loop(self):
        state = None
        while not self._halt.is_set():
            try:
                s = self._connect()
                s.settimeout(None)
                f = s.makefile("rwb")
                f.write(b'{"op":"subscribe"}\n')
                f.flush()
                for line in f:
                    if self._halt.is_set():
                        break
                    if state != "online":
                        state = "online"
                        self.on_state(state)
                    try:
                        rep = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(rep, dict):
                        self.on_reply(rep)
                s.close()
            except OSError:
                pass
            if state != "offline":
                state = "offline"
                self.on_state(state)
            self._halt.wait(self.retry)

    def call(self, op, args=None, timeout=10):
        """One request on its own connection. Raises RuntimeError with the daemon's message."""
        try:
            s = self._connect()
            s.settimeout(timeout)
            f = s.makefile("rwb")
            f.write((json.dumps({"op": op, "args": args}) + "\n").encode())
            f.flush()
            line = f.readline()
            s.close()
        except socket.timeout:
            raise RuntimeError("xerm took too long to answer (the daemon may be busy)")
        except OSError as e:
            raise RuntimeError("daemon not reachable: %s" % e)
        if not line:
            raise RuntimeError("daemon closed the connection")
        rep = json.loads(line)
        if rep.get("error"):
            raise RuntimeError(rep["error"])
        return rep.get("result")
