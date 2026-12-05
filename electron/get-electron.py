#!/usr/bin/env python3
"""Fetch the Electron the browser runs on, without npm or Node (Electron 41+ needs Node 22 just to install through npm).

Usage: get-electron.py [APP_DIR]     APP_DIR holds package-lock.json (default: this file's folder).
Downloads electron-v<version>-linux-<arch>.zip from the official GitHub release, checks it against the release's
SHASUMS256.txt, and unpacks it to APP_DIR/node_modules/electron/dist, with APP_DIR/node_modules/.bin/electron pointing at it.
"""
import hashlib
import json
import os
import platform
import sys
import urllib.request
import zipfile

app = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__)))
lock = json.load(open(os.path.join(app, "package-lock.json")))
ver = lock["packages"]["node_modules/electron"]["version"]
arch = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().lower())
if not arch:
    sys.exit("get-electron: no Electron build for %s" % platform.machine())
base = "https://github.com/electron/electron/releases/download/v%s/" % ver
name = "electron-v%s-linux-%s.zip" % (ver, arch)
dist = os.path.join(app, "node_modules", "electron", "dist")
if os.path.exists(os.path.join(dist, "electron")) and open(os.path.join(dist, "version")).read().strip() in (ver, "v" + ver):
    print("Electron %s is already there" % ver)
    sys.exit(0)


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "xerm-get-electron"}), timeout=60) as r:
        return r.read()


print("Fetching Electron %s (%s) ..." % (ver, arch))
sums = {l.split()[1].lstrip("*"): l.split()[0] for l in get(base + "SHASUMS256.txt").decode().splitlines() if len(l.split()) == 2}
data = get(base + name)
if hashlib.sha256(data).hexdigest() != sums.get(name):
    sys.exit("get-electron: checksum of %s does not match the release; not installing it" % name)
tmp = dist + ".part"
os.makedirs(tmp, exist_ok=True)
zpath = os.path.join(tmp, name)
open(zpath, "wb").write(data)
with zipfile.ZipFile(zpath) as z:
    root = os.path.realpath(tmp)
    for m in z.infolist():
        target = os.path.realpath(os.path.join(tmp, m.filename))
        if not target.startswith(root + os.sep):
            sys.exit("get-electron: unsafe path in the archive")
        z.extract(m, tmp)
        mode = (m.external_attr >> 16) & 0o777
        if mode:
            os.chmod(target, mode)
os.remove(zpath)
if os.path.isdir(dist):
    import shutil
    shutil.rmtree(dist)
os.rename(tmp, dist)
os.makedirs(os.path.join(app, "node_modules", ".bin"), exist_ok=True)
link = os.path.join(app, "node_modules", ".bin", "electron")
if os.path.lexists(link):
    os.remove(link)
os.symlink(os.path.join("..", "electron", "dist", "electron"), link)
open(os.path.join(app, "node_modules", "electron", "path.txt"), "w").write("electron")
print("Electron %s installed" % ver)
