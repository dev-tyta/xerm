"""The built-in shell: which shell to start, in which folder, with which virtual environment (no GTK)."""
import os

# Sourced by an interactive bash started from xerm. It runs the user's own ~/.bashrc first, then switches on the
# project's virtual environment when there is one in this folder or a parent (three levels up).
RC = r'''# written by xerm
[ -f "$HOME/.bashrc" ] && . "$HOME/.bashrc"
__xerm_dir="$PWD"
for __xerm_i in 1 2 3 4; do
  for __xerm_v in .venv venv env; do
    if [ -f "$__xerm_dir/$__xerm_v/bin/activate" ]; then
      . "$__xerm_dir/$__xerm_v/bin/activate"
      printf '\033[2mvirtual environment: %s\033[0m\n' "${__xerm_dir/#$HOME/~}/$__xerm_v"
      break 2
    fi
  done
  __xerm_dir="$(dirname "$__xerm_dir")"
done
unset __xerm_dir __xerm_i __xerm_v
'''


def find_venv(cwd, levels=4):
    """The virtual environment folder for cwd (looking up to `levels` folders up), or None."""
    d = os.path.abspath(cwd or "")
    for _ in range(levels):
        for name in (".venv", "venv", "env"):
            if os.path.isfile(os.path.join(d, name, "bin", "activate")):
                return os.path.join(d, name)
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return None


def rc_path():
    run = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
    return os.path.join(run, "xerm-shell-rc-%d" % os.getuid())


def ensure_rc():
    """Write the rc file (private to the user, in the runtime tmpfs) and return its path."""
    p = rc_path()
    if not os.path.isfile(p) or open(p).read() != RC:
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(RC)
    return p


def shell_argv(shell=None):
    """The command that starts an interactive shell. Bash gets the venv-aware rc file; others start plainly."""
    sh = shell or os.environ.get("SHELL") or "/bin/bash"
    if not os.path.isfile(sh):
        sh = "/bin/bash"
    if os.path.basename(sh) == "bash":
        return [sh, "--rcfile", ensure_rc(), "-i"]
    return [sh, "-i"]


def start_dir(cwd):
    return cwd if cwd and os.path.isdir(cwd) else os.path.expanduser("~")


def title(cwd):
    home = os.path.expanduser("~")
    c = cwd or home
    return "~" + c[len(home):] if c == home or c.startswith(home + "/") else c


def trim_order(order, keep=4):
    """Which shells to close when more than `keep` are open: the oldest ones."""
    return order[:-keep] if len(order) > keep else []
