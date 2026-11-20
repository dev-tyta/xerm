"""Local dev servers: what is listening on this machine's loopback, who started it, and which project it belongs to. No GTK."""
import os
import re
import subprocess

# Programs that listen locally but are not something you develop.
SKIP = {"sshd", "systemd", "systemd-resolve", "cupsd", "avahi-daemon", "tor", "wireproxy", "xerm", "xerm-ui", "claude", "sublime_text", "chrome",
        "google-chrome", "firefox", "docker-proxy", "dockerd", "containerd", "postgres", "mysqld", "redis-server", "mongod", "nginx", "gdm", "cinnamon",
        "gnome-shell", "dnsmasq", "NetworkManager", "opencode", "node-red", "code", "Xvfb", "dbus-daemon"}
LINE = re.compile(r"LISTEN\s+\d+\s+\d+\s+(\S+):(\d+)\s+\S+\s*(?:users:\(\((.*)\)\))?")


def parse(text, home, cwd_of=lambda pid: ""):
    """[{port, proc, pid, cwd, project}] from `ss -ltnpH` output: loopback or all-interface ports of your own processes that run
    from somewhere under your home folder."""
    seen, out = set(), []
    for line in text.splitlines():
        m = LINE.search(line)
        if not m:
            continue
        host, port, users = m.group(1), int(m.group(2)), m.group(3) or ""
        if host not in ("127.0.0.1", "0.0.0.0", "*", "[::]", "[::1]", "::", "::1") or port < 1024 or port in seen:
            continue
        pm = re.search(r'"([^"]+)",pid=(\d+)', users)
        if not pm:
            continue  # not one of your own processes
        proc, pid = pm.group(1), int(pm.group(2))
        if proc in SKIP:
            continue
        cwd = cwd_of(pid)
        if not cwd or not cwd.startswith(home.rstrip("/") + "/"):
            continue
        seen.add(port)
        out.append({"port": port, "proc": proc, "pid": pid, "cwd": cwd, "project": os.path.basename(cwd.rstrip("/"))})
    return sorted(out, key=lambda d: d["port"])


def scan(home=None):
    home = home or os.path.expanduser("~")
    try:
        text = subprocess.run(["ss", "-ltnpH"], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return []

    def cwd_of(pid):
        try:
            return os.readlink("/proc/%d/cwd" % pid)
        except OSError:
            return ""
    return parse(text, home, cwd_of)


def url_for(d):
    return "http://localhost:%d/" % d["port"]


def agent_for(dev, sessions):
    """The session working in this server's project (its cwd is the server's folder or inside it), or None."""
    best = None
    for s in sessions or []:
        c = s.get("cwd") or ""
        if c and (dev["cwd"] == c or dev["cwd"].startswith(c.rstrip("/") + "/") or c.startswith(dev["cwd"].rstrip("/") + "/")):
            if s.get("status") in ("working", "waiting") or best is None:
                best = s
    return best
