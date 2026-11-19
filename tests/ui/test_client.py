import json, os, socket, sys, tempfile, threading, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui.client import Client


class FakeDaemon:
    """Unix-socket server speaking the xerm protocol; can be stopped and restarted."""
    def __init__(self, path):
        self.path, self.srv, self.conns, self.gen = path, None, [], 0

    def start(self):
        if os.path.exists(self.path):
            os.unlink(self.path)
        self.srv = socket.socket(socket.AF_UNIX); self.srv.bind(self.path); self.srv.listen(4)
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        srv = self.srv
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            self.conns.append(c)
            threading.Thread(target=self._serve, args=(c,), daemon=True).start()

    def _serve(self, c):
        f = c.makefile("rwb")
        for line in f:
            req = json.loads(line)
            if req["op"] == "subscribe":
                self.gen += 1
                f.write((json.dumps({"ts": self.gen, "counts": {}, "sessions": []}) + "\n").encode()); f.flush()
            elif req["op"] == "echo":
                f.write((json.dumps({"result": req.get("args")}) + "\n").encode()); f.flush()
            elif req["op"] == "hang":
                time.sleep(2)
            elif req["op"] == "boom":
                f.write((json.dumps({"error": "nope"}) + "\n").encode()); f.flush()

    def stop(self):
        try:
            self.srv.shutdown(socket.SHUT_RDWR)  # wakes the blocked accept(); close() alone leaves it listening
        except OSError:
            pass
        self.srv.close()
        if os.path.exists(self.path):
            os.unlink(self.path)
        for c in self.conns:
            try: c.shutdown(socket.SHUT_RDWR)
            except OSError: pass
            c.close()
        self.conns = []


def wait(cond, secs=3):
    end = time.time() + secs
    while time.time() < end:
        if cond(): return True
        time.sleep(0.02)
    return False


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(); self.path = os.path.join(self.dir, "x.sock")
        self.d = FakeDaemon(self.path); self.d.start()

    def tearDown(self):
        self.d.stop()

    def test_client_reconnects(self):
        got, states = [], []
        c = Client(self.path, on_reply=got.append, on_state=states.append, retry=0.05)
        c.start()
        self.assertTrue(wait(lambda: len(got) >= 1))
        self.d.stop(); time.sleep(0.1)
        self.assertTrue(wait(lambda: "offline" in states))
        self.d.start()
        self.assertTrue(wait(lambda: len(got) >= 2), "no reply after the daemon came back")
        self.assertEqual(states[-1], "online")
        c.stop()

    def test_call_returns_result_and_raises_on_error(self):
        c = Client(self.path, on_reply=lambda r: None, on_state=lambda s: None, retry=0.05)
        self.assertEqual(c.call("echo", {"a": 1}), {"a": 1})
        with self.assertRaises(RuntimeError):
            c.call("boom", {})

    def test_a_slow_daemon_is_reported_as_slow_not_unreachable(self):
        c = Client(self.path, on_reply=lambda r: None, on_state=lambda s: None, retry=0.05)
        with self.assertRaises(RuntimeError) as cm:
            c.call("hang", {}, timeout=0.3)
        self.assertIn("too long", str(cm.exception))

    def test_call_when_daemon_down_raises(self):
        self.d.stop()
        c = Client(self.path, on_reply=lambda r: None, on_state=lambda s: None, retry=0.05)
        with self.assertRaises(RuntimeError):
            c.call("echo", {})


if __name__ == "__main__":
    unittest.main()
