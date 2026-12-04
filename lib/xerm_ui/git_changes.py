"""What changed in an agent's folder, for the session's Changes tab (no GTK; the parsing is unit-tested)."""
import os
import subprocess

WORD = {"M": "Modified", "A": "Added", "D": "Deleted", "R": "Renamed", "C": "Copied", "U": "Conflict", "?": "New"}


def parse_status(text):
    """`git status --porcelain=v1 -b` -> {"branch", "ahead", "behind", "files": [(code, path)]}; code is one letter from WORD."""
    out = {"branch": "", "ahead": 0, "behind": 0, "files": []}
    for line in (text or "").splitlines():
        if line.startswith("## "):
            head = line[3:]
            out["branch"] = head.split("...")[0].split(" ")[0]
            if "[" in head:
                for part in head[head.index("[") + 1:head.rindex("]")].split(","):
                    k, _, n = part.strip().partition(" ")
                    if k in ("ahead", "behind") and n.isdigit():
                        out[k] = int(n)
            continue
        if len(line) < 4:
            continue
        xy, path = line[:2], line[3:]
        if " -> " in path:
            path = path.split(" -> ")[-1]
        code = "?" if xy == "??" else "U" if "U" in xy or xy in ("AA", "DD") else (xy[1] if xy[1] != " " else xy[0])
        out["files"].append((code if code in WORD else "M", path.strip('"')))
    return out


def read(cwd, timeout=4):
    """The status of the git repository at `cwd`, or None when it is not one (or git is missing, or it took too long)."""
    if not cwd or not os.path.isdir(cwd):
        return None
    try:
        r = subprocess.run(["git", "-C", cwd, "status", "--porcelain=v1", "-b", "--untracked-files=normal"], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_status(r.stdout) if r.returncode == 0 else None


def diff(cwd, path=None, timeout=6):
    """The unstaged and staged diff as text (one file when `path` is given); '' when there is none."""
    args = ["git", "-C", cwd, "diff", "HEAD"] + (["--", path] if path else [])
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
