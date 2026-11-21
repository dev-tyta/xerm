"""Screenshots and screen recordings: where they go, the commands that make them, and what is said to an agent (no GTK)."""
import os
import time

MAX_RECORD_SECONDS = 600  # a recording stops by itself after ten minutes


def folder(home=None):
    return os.path.join(home or os.path.expanduser("~"), "Pictures", "xerm-captures")


def path_for(kind, now=None, home=None):
    """A new file name: xerm-shot-2026-11-21_15-30-12.png or xerm-rec-....mp4 (never overwrites: a number is added if it exists)."""
    ext = "png" if kind == "shot" else "mp4"
    stem = os.path.join(folder(home), time.strftime("xerm-%s-%%Y-%%m-%%d_%%H-%%M-%%S" % ("shot" if kind == "shot" else "rec"), time.localtime(now)))
    p, n = "%s.%s" % (stem, ext), 1
    while os.path.exists(p):
        n += 1
        p = "%s-%d.%s" % (stem, n, ext)
    return p


def even(n):
    """Video sizes must be even for H.264."""
    return max(2, int(n) // 2 * 2)


def screenshot_cmd(mode, out):
    """gnome-screenshot: 'area' (drag a region), 'window' (click a window) or 'screen' (everything)."""
    flag = {"area": "-a", "window": "-w", "screen": ""}[mode]
    return ["gnome-screenshot"] + ([flag] if flag else []) + ["-f", out]


def audio_sources(listing):
    """(microphone, computer_sound) source names from `pactl list short sources` text: the real input, and the monitor of the speakers."""
    mic = mon = None
    for line in listing.splitlines():
        f = line.split("\t")
        if len(f) < 2:
            continue
        name = f[1]
        if name.endswith(".monitor"):
            if mon is None and not name.startswith("effect_"):  # a filter's monitor is not what you hear
                mon = name
        elif mic is None and name.startswith(("alsa_input", "bluez_input", "usb")) or (mic is None and "input" in name):
            mic = name
    return mic, mon


def record_cmd(x, y, w, h, out, display=":0", fps=15, audio=(), seconds=MAX_RECORD_SECONDS):
    """ffmpeg grabbing one rectangle of the screen, small and quick to encode (it competes with the agents for the CPU).
    `audio` is a list of pulse source names (microphone, computer sound); two are mixed into one track."""
    cmd = ["nice", "-n", "10", "ffmpeg", "-y", "-loglevel", "error", "-f", "x11grab", "-framerate", str(fps), "-video_size", "%dx%d" % (even(w), even(h)),
           "-i", "%s+%d,%d" % (display, max(0, int(x)), max(0, int(y)))]
    for src in audio:
        cmd += ["-f", "pulse", "-i", src]
    if len(audio) == 2:
        cmd += ["-filter_complex", "[1:a][2:a]amix=inputs=2:duration=longest:normalize=0[a]", "-map", "0:v", "-map", "[a]"]
    elif len(audio) == 1:
        cmd += ["-map", "0:v", "-map", "1:a"]
    cmd += ["-t", str(int(seconds)), "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", "-pix_fmt", "yuv420p"]
    if audio:
        cmd += ["-c:a", "aac", "-b:a", "96k"]
    return cmd + [out]


def agent_message(path, note=""):
    """What is typed to an agent so it can look at the capture."""
    kind = "recording" if path.endswith(".mp4") else "screenshot"
    base = "I captured a %s. Please look at it: %s" % (kind, path)
    return base + (". " + note.strip() if note and note.strip() else "") if kind == "screenshot" else base + " (a video file: its path is for reference)"
