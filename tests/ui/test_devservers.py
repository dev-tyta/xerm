import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import devservers as dv

SS = """LISTEN 0 511 127.0.0.1:5173 0.0.0.0:* users:(("node",pid=101,fd=20))
LISTEN 0 5 0.0.0.0:8000 0.0.0.0:* users:(("python3",pid=102,fd=3))
LISTEN 0 128 127.0.0.1:22 0.0.0.0:* users:(("sshd",pid=1,fd=3))
LISTEN 0 200 127.0.0.1:5432 0.0.0.0:*
LISTEN 0 4096 127.0.0.1:19050 0.0.0.0:* users:(("tor",pid=103,fd=6))
LISTEN 0 5 [::]:3000 [::]:* users:(("node",pid=104,fd=9))
LISTEN 0 5 192.168.0.5:9999 0.0.0.0:* users:(("python3",pid=105,fd=3))
LISTEN 0 5 127.0.0.1:8080 0.0.0.0:* users:(("java",pid=106,fd=3))
"""
CWD = {101: "/home/u/app/web", 102: "/home/u/api", 104: "/home/u/app/web", 106: "/opt/tools/x"}


class Dev(unittest.TestCase):
    def test_only_your_dev_servers_under_home_are_listed(self):
        got = dv.parse(SS, "/home/u", lambda pid: CWD.get(pid, ""))
        self.assertEqual([(d["port"], d["project"]) for d in got], [(3000, "web"), (5173, "web"), (8000, "api")])  # no ssh, db, tor, other-host, or outside-home
        self.assertEqual(dv.url_for(got[0]), "http://localhost:3000/")

    def test_a_server_is_matched_to_the_agent_working_in_its_project(self):
        dev = {"cwd": "/home/u/app/web", "project": "web", "port": 5173}
        sessions = [{"sid": "a", "cwd": "/home/u/other", "status": "working"}, {"sid": "b", "cwd": "/home/u/app", "status": "idle"},
                    {"sid": "c", "cwd": "/home/u/app/web", "status": "working"}]
        self.assertEqual(dv.agent_for(dev, sessions)["sid"], "c")
        self.assertIsNone(dv.agent_for(dev, [{"sid": "a", "cwd": "/home/u/other", "status": "working"}]))
        self.assertEqual(dv.agent_for(dev, [{"sid": "b", "cwd": "/home/u/app", "status": "idle"}])["sid"], "b")


if __name__ == "__main__":
    unittest.main()
