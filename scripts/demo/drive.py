#!/usr/bin/env python3
"""Drive the staged xerm window with a real (virtual) mouse, so a recording shows genuine clicks.
Usage: drive.py [script]   Script lines: move X Y | click | wait S | shot FILE      (DISPLAY must be the staged display)
"""
import os
import sys
import time

from Xlib import X, display
from Xlib.ext import xtest

d = display.Display(os.environ.get("DISPLAY", ":77"))
root = d.screen().root


def pos():
    p = root.query_pointer()
    return p.root_x, p.root_y


def move(x, y, secs=0.6):
    x0, y0 = pos()
    n = max(2, int(secs * 60))
    for i in range(1, n + 1):
        t = i / n
        t = t * t * (3 - 2 * t)  # ease in and out, so the pointer reads as a hand, not a teleport
        xtest.fake_input(d, X.MotionNotify, x=int(x0 + (x - x0) * t), y=int(y0 + (y - y0) * t))
        d.sync()
        time.sleep(secs / n)


def click():
    xtest.fake_input(d, X.ButtonPress, 1)
    d.sync()
    time.sleep(0.08)
    xtest.fake_input(d, X.ButtonRelease, 1)
    d.sync()


def shot(path):
    os.system("ffmpeg -loglevel error -y -f x11grab -video_size 1160x680 -i %s -frames:v 1 %s" % (os.environ.get("DISPLAY", ":77"), path))


if __name__ == "__main__":
    for line in open(sys.argv[1]) if len(sys.argv) > 1 else sys.stdin:
        w = line.split()
        if not w or w[0].startswith("#"):
            continue
        if w[0] == "move":
            move(int(w[1]), int(w[2]), float(w[3]) if len(w) > 3 else 0.6)
        elif w[0] == "click":
            click()
        elif w[0] == "wait":
            time.sleep(float(w[1]))
        elif w[0] == "shot":
            shot(w[1])
